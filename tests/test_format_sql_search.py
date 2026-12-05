#!/usr/bin/env python3
"""Run the production search formatter against SQLite with portable MFC adapters.

The generated C++ compiles FormatSQL.cpp and FormatSQL.h unchanged except for
platform includes. CString and the two option accessors are the only adapters;
Python's SQLite executes the resulting predicates against independent fixtures.
"""

import argparse
from pathlib import Path
import re
import sqlite3
import subprocess
import tempfile


PRELUDE = r'''
#include <algorithm>
#include <cctype>
#include <cstdio>
#include <iostream>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>
#define _T(text) text

class CString {
public:
    std::string text;
    CString(const char* value = "") : text(value) {}
    CString(std::string value) : text(std::move(value)) {}
    int GetLength() const { return static_cast<int>(text.size()); }
    char operator[](int index) const { return text.at(index); }
    int Find(const char* value) const {
        auto position = text.find(value);
        return position == std::string::npos ? -1 : static_cast<int>(position);
    }
    void Replace(const char* before, const char* after) {
        const std::string oldValue(before), newValue(after);
        std::size_t position = 0;
        while ((position = text.find(oldValue, position)) != std::string::npos) {
            text.replace(position, oldValue.size(), newValue);
            position += newValue.size();
        }
    }
    void TrimLeft() {
        text.erase(text.begin(), std::find_if_not(text.begin(), text.end(),
            [](unsigned char c) { return std::isspace(c); }));
    }
    void TrimRight() {
        text.erase(std::find_if_not(text.rbegin(), text.rend(),
            [](unsigned char c) { return std::isspace(c); }).base(), text.end());
    }
    void MakeUpper() {
        for (char& c : text) c = static_cast<char>(std::toupper(static_cast<unsigned char>(c)));
    }
    CString& operator+=(const CString& value) { text += value.text; return *this; }
    CString& operator+=(char value) { text += value; return *this; }
    friend CString operator+(const CString& a, const CString& b) { return a.text + b.text; }
    friend bool operator==(const CString& a, const CString& b) { return a.text == b.text; }
    template<typename... Args>
    void Format(const char* pattern, const Args&... args) {
        int size = std::snprintf(nullptr, 0, pattern, args.text.c_str()...);
        if (size < 0) throw std::runtime_error("CString::Format failed");
        std::vector<char> buffer(static_cast<std::size_t>(size) + 1);
        std::snprintf(buffer.data(), buffer.size(), pattern, args.text.c_str()...);
        text.assign(buffer.data(), static_cast<std::size_t>(size));
    }
};

struct CGetSetOptions {
    static inline bool simple = true, regex = false;
    static bool GetSimpleTextSearch() { return simple; }
    static bool GetRegExTextSearch() { return regex; }
};
'''

MAIN = r'''
int main(int argc, char** argv) {
    if (argc != 4) return 2;
    CGetSetOptions::simple = std::string(argv[1]) == "1";
    CGetSetOptions::regex = std::string(argv[2]) == "1";
    CFormatSQL formatter;
    formatter.SetVariable("Main.mText");
    formatter.Parse(argv[3]);
    std::cout << formatter.GetSQLString().text;
}
'''


def check_search(executable):
    rows = [
        (1, r"C:\temp\notes"),
        (2, "C:tempnotes"),
        (3, "alpha_beta"),
        (4, "alphaXbeta"),
        (5, "100% complete"),
        (6, "1000 complete"),
        (7, "O'Brien"),
        (8, "ordinary text"),
        (9, "ordinary extra text"),
        (10, "a*b"),
        (11, "axb"),
        (12, r"C:\100%_O'Brien" + "\\"),
    ]
    connection = sqlite3.connect(":memory:")
    connection.execute("CREATE TABLE Main(lID INTEGER PRIMARY KEY, mText TEXT)")
    connection.executemany("INSERT INTO Main VALUES (?, ?)", rows)
    connection.create_function("regexp", 2, lambda pattern, text: bool(re.search(pattern, text)))
    failures = []

    def matches(term, expected, simple=True, regex=False):
        predicate = subprocess.run(
            [str(executable), str(int(simple)), str(int(regex)), term],
            capture_output=True, text=True, check=True,
        ).stdout
        actual = [row[0] for row in connection.execute(
            "SELECT lID FROM Main WHERE " + predicate + " ORDER BY lID"
        )]
        if actual != expected:
            failures.append(f"{term!r}: expected {expected}, got {actual}; {predicate}")

    for term in [r"C:\temp\notes", "C:\\", "alpha_beta", "100%", "O'Brien",
                 "ordinary text", "ordinary", "a*b", "C:\\100%_O'Brien\\"]:
        expected = [row_id for row_id, text in rows if term in text]
        matches(term, expected)

    # Changing contains-text escaping must preserve the separate wildcard and
    # regex modes, including their quote handling and boolean term parsing.
    matches("alpha_beta", [3, 4], simple=False)
    matches("ordinary AND text", [8, 9], simple=False)
    matches("ordinary NOT extra", [8], simple=False)
    matches("O'Brien", [7, 12], simple=False)
    matches("alpha.*beta", [3, 4], simple=False, regex=True)
    matches("O'B.*", [7, 12], simple=False, regex=True)
    connection.close()
    if failures:
        raise AssertionError("\n".join(failures))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--compiler", default="g++")
    args = parser.parse_args()
    root = args.source_root.resolve()
    header = (root / "src/FormatSQL.h").read_text()
    source = (root / "src/FormatSQL.cpp").read_text()
    source = re.sub(r'^#include[^\n]*$', '', source, flags=re.MULTILINE)
    with tempfile.TemporaryDirectory(prefix="ditto-format-sql-") as directory:
        generated = Path(directory) / "format_sql_test.cpp"
        executable = Path(directory) / "format_sql_test"
        generated.write_text(PRELUDE + header + source + MAIN)
        subprocess.run([args.compiler, "-std=c++17", "-Wall", "-Wextra", "-pedantic",
                        str(generated), "-o", str(executable)], check=True)
        check_search(executable)
    print("production search formatter SQLite regressions passed")


if __name__ == "__main__":
    main()
