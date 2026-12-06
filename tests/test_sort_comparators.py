#!/usr/bin/env python3
"""Compare production list comparators with production ORDER BY in real SQLite.

Only CString/__int64 are substituted for the extracted CMainTable. The SQL
builder header is compiled unchanged. Covers finite, initialized sorting keys;
Windows virtual-list and threading integration require separate checks.
"""
import argparse
import math
from pathlib import Path
import random
import re
import sqlite3
import subprocess
import tempfile


def extract_class(text):
    match = re.search(r"class\s+CMainTable\s*\{", text)
    if match is None:
        raise ValueError("CMainTable definition not found")
    tokens = re.compile(r'//[^\n]*|/\*[\s\S]*?\*/|"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'|[{}]')
    depth = 0
    for token in tokens.finditer(text, match.end() - 1):
        if token.group() == "{":
            depth += 1
        elif token.group() == "}":
            depth -= 1
            if depth == 0:
                return text[match.start():token.end()] + ";"
    raise ValueError("unclosed CMainTable definition")


PROGRAM = r'''
#include <algorithm>
#include <cstring>
#include <iostream>
#include <new>
#include <string>
#include <vector>
#include "ListQueryBuilder.h"
using CString = std::wstring;
#define __int64 long long
@TABLE@

bool DefaultsInitialized() {
    // Inspect representation without reading indeterminate doubles on old code.
    alignas(CMainTable) unsigned char storage[sizeof(CMainTable)];
    std::memset(storage, 0xa5, sizeof(storage));
    auto* table = new (storage) CMainTable;
    const double zero = 0.0, invalidSticky = -2147483647.0;
    const bool valid =
        std::memcmp(&table->m_clipOrder, &zero, sizeof(double)) == 0 &&
        std::memcmp(&table->m_clipGroupOrder, &zero, sizeof(double)) == 0 &&
        std::memcmp(&table->m_stickyClipOrder, &invalidSticky, sizeof(double)) == 0 &&
        std::memcmp(&table->m_stickyClipGroupOrder, &invalidSticky, sizeof(double)) == 0;
    table->~CMainTable();
    return valid;
}

template<typename Compare>
bool StrictWeakOrder(const std::vector<CMainTable>& rows, Compare less) {
    std::vector<CMainTable> sample;
    for (size_t i = 0; i < std::min<size_t>(40, rows.size()); ++i)
        sample.push_back(rows[(i * 13) % rows.size()]);
    if (!sample.empty()) {
        sample.push_back(sample.front());
        sample.push_back(sample.front());
    }
    for (const auto& a : sample) {
        if (less(a, a)) return false;
        for (const auto& b : sample) {
            if (less(a, b) && less(b, a)) return false;
            for (const auto& c : sample) {
                if (less(a, b) && less(b, c) && !less(a, c)) return false;
                const bool ab = !less(a, b) && !less(b, a);
                const bool bc = !less(b, c) && !less(c, b);
                if (ab && bc && (less(a, c) || less(c, a))) return false;
            }
        }
    }
    return true;
}

void PrintSql(const char* name, const std::wstring& sql) {
    std::cout << name << ' ' << std::string(sql.begin(), sql.end()) << '\n';
}

template<typename Compare>
void PrintSorted(const char* name, std::vector<CMainTable> rows, Compare less) {
    std::sort(rows.begin(), rows.end(), less);
    std::cout << name;
    for (const auto& row : rows) std::cout << ' ' << row.m_lID;
    std::cout << '\n';
}

int main() {
    size_t count = 0;
    if (!(std::cin >> count)) return 2;
    std::vector<CMainTable> rows;
    for (size_t i = 0; i < count; ++i) {
        CMainTable row;
        int group = 0;
        if (!(std::cin >> row.m_lID >> group >> row.m_clipOrder >> row.m_clipGroupOrder
            >> row.m_stickyClipOrder >> row.m_stickyClipGroupOrder)) return 3;
        row.m_bIsGroup = group != 0;
        rows.push_back(row);
    }
    std::cout << "INIT " << DefaultsInitialized() << '\n';
    std::cout << "WEAK " << (StrictWeakOrder(rows, CMainTable::SortDesc) &&
        StrictWeakOrder(rows, CMainTable::GroupSortDesc)) << '\n';
    PrintSql("MAIN_SQL", ListQuery::MainSortSql());
    PrintSql("GROUP_SQL", ListQuery::GroupSortSql());
    PrintSorted("MAIN", rows, CMainTable::SortDesc);
    PrintSorted("GROUP", rows, CMainTable::GroupSortDesc);
}
'''


def fixture():
    invalid = -2147483647.0
    # Equal full keys must still have deterministic descending identities.
    rows = [(index, 0, 7.5, -2.25, invalid, invalid) for index in range(1, 33)]
    ordinary = [-1e100, -100.0, -0.5, -0.0, 0.0, 1 / 3, 0.5, 1.0,
                math.nextafter(1.0, 2.0), 100.0, 1e100]
    sticky = [invalid, -4.5, -1.0, -0.0, 0.0, 0.25, 1.0, 10.0]
    generator = random.Random(20261206)
    for index in range(33, 433):
        rows.append((index, generator.randrange(2), generator.choice(ordinary),
                     generator.choice(ordinary), generator.choice(sticky),
                     generator.choice(sticky)))
    # Input order must not accidentally supply either SQL or comparator tie order.
    generator.shuffle(rows)
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args()
    source_root = args.source_root.resolve()
    table = extract_class((source_root / "src/QPasteWnd.h").read_text(encoding="utf-8-sig"))
    rows = fixture()
    payload = str(len(rows)) + "\n" + "\n".join(" ".join(map(str, row)) for row in rows) + "\n"
    with tempfile.TemporaryDirectory(prefix="ditto-sort-comparators-") as directory:
        cpp = Path(directory) / "test.cpp"
        binary = Path(directory) / "test"
        cpp.write_text(PROGRAM.replace("@TABLE@", table), encoding="utf-8")
        subprocess.run(["g++", "-std=c++17", "-Wall", "-Wextra", "-Werror", "-I",
                        str(source_root / "src"), str(cpp), "-o", str(binary)], check=True)
        output = subprocess.run([str(binary)], input=payload, capture_output=True, text=True, check=True).stdout
    results = dict(line.split(" ", 1) for line in output.splitlines())
    errors = []
    if results["INIT"] != "1":
        errors.append("constructor leaves sorting fields uninitialized or with incorrect defaults")
    if results["WEAK"] != "1":
        errors.append("comparator violates strict weak ordering on finite initialized data")
    with sqlite3.connect(":memory:") as database:
        database.execute("CREATE TABLE Main(lID INTEGER PRIMARY KEY, bIsGroup INTEGER, "
                         "clipOrder REAL, clipGroupOrder REAL, stickyClipOrder REAL, stickyClipGroupOrder REAL)")
        database.executemany("INSERT INTO Main VALUES(?,?,?,?,?,?)", rows)
        for name in ("MAIN", "GROUP"):
            expected = [row[0] for row in database.execute("SELECT Main.lID FROM Main ORDER BY " + results[name + "_SQL"])]
            actual = list(map(int, results[name].split()))
            if actual != expected:
                position = next(i for i, pair in enumerate(zip(actual, expected)) if pair[0] != pair[1])
                errors.append(f"{name}: C++/SQLite ID sequences differ at {position}: "
                              f"C++={actual[position]}, SQLite={expected[position]}")
            tied = [clip_id for clip_id in actual if 1 <= clip_id <= 32]
            if tied != list(range(32, 0, -1)):
                errors.append(f"{name}: equal full keys do not use descending unique ID tie-break")
    if errors:
        raise AssertionError("\n".join(errors))
    print(f"production comparators match SQLite ID order for {len(rows)} rows in both domains; "
          "defaults, strict weak ordering and equal-key determinism passed")


if __name__ == "__main__":
    main()
