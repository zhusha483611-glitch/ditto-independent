#!/usr/bin/env python3
"""Exercise production duplicate matching with portable clipboard/DB adapters.

The production normalization, format matching and candidate-selection bodies are
compiled unchanged. The adapters replace HGLOBAL, MFC strings and format loading;
Windows clipboard/SQLite integration remains a separate validation step.
"""
from pathlib import Path
import argparse
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def function(source, signature):
    start = source.index(signature)
    opening = source.index("{", start)
    depth = 0
    state = "code"
    quote = ""
    i = opening
    while i < len(source):
        c = source[i]
        pair = source[i:i + 2]
        if state == "line":
            if c == "\n":
                state = "code"
        elif state == "comment":
            if pair == "*/":
                state = "code"
                i += 1
        elif state == "string":
            if c == "\\":
                i += 1
            elif c == quote:
                state = "code"
        elif pair == "//":
            state = "line"
            i += 1
        elif pair == "/*":
            state = "comment"
            i += 1
        elif c in "\"'":
            quote = c
            state = "string"
        elif c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return source[start:i + 1]
        i += 1
    raise AssertionError("Unclosed function " + signature)


ADAPTER = r'''
#include <algorithm>
#include <cassert>
#include <cctype>
#include <climits>
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <deque>
#include <iostream>
#include <map>
#include <string>
#include <vector>
using BYTE = unsigned char;
using DWORD = std::uint32_t;
using LPBYTE = BYTE*;
constexpr DWORD NO_ERROR = 0, ERROR_CRC = 23;
#include "Crc32Dynamic.h"
using INT_PTR = std::ptrdiff_t;
using LPCSTR = const char*;
#define _T(value) value
#define CATCH_SQLITE_EXCEPTION catch (const std::exception&) { throw; }
struct CStringA {
    std::string value;
    CStringA(const char* text) : value(text) {}
    CStringA(const char* text, int length) : value(text, length) {}
    operator LPCSTR() const { return value.c_str(); }
    int GetLength() const { return static_cast<int>(value.size()); }
    char* GetBuffer() { return value.data(); }
    int Find(const CStringA& needle, int start) const {
        auto pos = value.find(needle.value, start);
        return pos == std::string::npos ? -1 : static_cast<int>(pos);
    }
    char operator[](int i) const { return value.at(i); }
    void Delete(int start, int count) { value.erase(start, count); }
};
struct Memory { std::vector<BYTE> bytes; };
std::deque<Memory> allocations;
void* GlobalLock(Memory* memory) { return memory ? memory->bytes.data() : nullptr; }
std::size_t GlobalSize(Memory* memory) { return memory ? memory->bytes.size() : 0; }
void GlobalUnlock(Memory*) {}
constexpr int CF_TEXT = 1;
constexpr int CF_UNICODETEXT = 13;
struct CClipFormat { int m_cfType; Memory* m_hgData; };
struct Formats : std::vector<CClipFormat> {
    using std::vector<CClipFormat>::vector;
    using std::vector<CClipFormat>::operator=;
    INT_PTR GetSize() const { return static_cast<INT_PTR>(size()); }
    CClipFormat& ElementAt(int index) { return at(index); }
};
struct CGetSetOptions {
    static bool adjust, m_bAllowDuplicates, m_allowBackToBackDuplicates;
    static bool GetAdjustClipsForCRC() { return adjust; }
};
bool CGetSetOptions::adjust = true;
bool CGetSetOptions::m_bAllowDuplicates = false;
bool CGetSetOptions::m_allowBackToBackDuplicates = false;
struct Stored { std::uint32_t crc; Formats formats; };
std::map<int, Stored> records;
struct CppSQLite3Query {
    std::vector<int> ids;
    std::size_t pos = 0;
    bool eof() const { return pos == ids.size(); }
    int getIntField(const char*) const { return ids.at(pos); }
    void nextRow() { ++pos; }
};
struct Database {
    CppSQLite3Query execQueryEx(const char*, std::uint32_t crc) {
        CppSQLite3Query query;
        for (auto it = records.rbegin(); it != records.rend(); ++it)
            if (it->second.crc == crc) query.ids.push_back(it->first);
        return query;
    }
};
struct Application { int m_RTFFormat = 100; Database m_db; } theApp;
class CClip {
public:
    Formats m_Formats;
    std::uint32_t m_CRC = 0;
    static std::uint32_t m_LastAddedCRC;
    static int m_lastAddedID;
    bool LoadFormats(int id) {
        auto it = records.find(id);
        if (it == records.end()) return false;
        m_Formats = it->second.formats;
        return !m_Formats.empty();
    }
    bool HasSameFormats(int clipId);
    int FindDuplicate();
    DWORD GenerateCRC();
};
std::uint32_t CClip::m_LastAddedCRC = 0;
int CClip::m_lastAddedID = -1;
'''

CASES = r'''
CClipFormat makeFormat(int type, const std::vector<BYTE>& bytes) {
    allocations.push_back({bytes});
    return {type, &allocations.back()};
}
std::vector<BYTE> ascii(const std::string& text, int padding = 0) {
    std::vector<BYTE> bytes(text.begin(), text.end());
    bytes.push_back(0);
    bytes.insert(bytes.end(), padding, 42);
    return bytes;
}
std::vector<BYTE> unicode(const std::string& text, int padding = 0) {
    std::vector<BYTE> bytes;
    for (BYTE byte : text) { bytes.push_back(byte); bytes.push_back(0); }
    bytes.push_back(0); bytes.push_back(0);
    bytes.insert(bytes.end(), padding, 42);
    return bytes;
}
std::uint32_t crc(const std::vector<BYTE>& bytes) {
    std::uint32_t value = 0xffffffffU;
    for (BYTE byte : bytes) {
        value ^= byte;
        for (int bit = 0; bit < 8; ++bit)
            value = (value >> 1) ^ ((value & 1) ? 0xedb88320U : 0);
    }
    return ~value;
}
int main() {
    CClip raw;
    for (const auto& entry : std::vector<std::pair<int, std::vector<BYTE>>>{
             {CF_TEXT, {'a','b','c'}}, {CF_UNICODETEXT, {'a',0,'b',0,42}},
             {100, {'{','x','}'}}}) {
        raw.m_Formats = {makeFormat(entry.first, entry.second)};
        assert(raw.GenerateCRC() == crc(entry.second));
    }
    raw.m_Formats = {{CF_TEXT, nullptr}};
    assert(raw.GenerateCRC() == 0);
    for (int type : {CF_TEXT, CF_UNICODETEXT}) {
        auto bytes = type == CF_TEXT ? ascii("same", 8) : unicode("same", 8);
        raw.m_Formats = {makeFormat(type, bytes)};
        const auto normalized = type == CF_TEXT ? ascii("same") : unicode("same");
        assert(raw.GenerateCRC() == crc(normalized));
        CGetSetOptions::adjust = false;
        assert(raw.GenerateCRC() == crc(bytes));
        CGetSetOptions::adjust = true;
    }
    const auto a = unicode("clip-3133270792773203333");
    const auto b = unicode("clip-14906834829706131883");
    assert(a != b && crc(a) == 0x70e862c5 && crc(b) == crc(a));
    records[1] = {crc(a), {makeFormat(CF_UNICODETEXT, a)}};
    CClip clip;
    clip.m_CRC = crc(b);
    clip.m_Formats = {makeFormat(CF_UNICODETEXT, b)};
    assert(!clip.HasSameFormats(1));
    assert(clip.FindDuplicate() == -1);
    // A collision candidate must not hide a later exact-match candidate.
    records[2] = {crc(b), clip.m_Formats};
    records[3] = records[1];
    assert(clip.FindDuplicate() == 2);
    CGetSetOptions::m_bAllowDuplicates = true;
    CClip::m_LastAddedCRC = crc(a);
    CClip::m_lastAddedID = 1;
    assert(clip.FindDuplicate() == -1);
    CClip::m_lastAddedID = 2;
    assert(clip.FindDuplicate() == 2);
    CGetSetOptions::m_allowBackToBackDuplicates = true;
    assert(clip.FindDuplicate() == -1);

    records[10] = {0, {makeFormat(CF_TEXT, ascii("same", 8)),
                       makeFormat(CF_UNICODETEXT, unicode("same", 10))}};
    clip.m_Formats = {makeFormat(CF_UNICODETEXT, unicode("same")),
                      makeFormat(CF_TEXT, ascii("same"))};
    assert(clip.HasSameFormats(10)); // Padding and format enumeration order.
    CGetSetOptions::adjust = false;
    assert(!clip.HasSameFormats(10));
    CGetSetOptions::adjust = true;
    clip.m_Formats[1].m_cfType = 999;
    assert(!clip.HasSameFormats(10)); // Equal payload, different format identity.
    clip.m_Formats.pop_back();
    assert(!clip.HasSameFormats(10)); // Different format set.
    clip.m_Formats = {{CF_UNICODETEXT, nullptr}, makeFormat(CF_TEXT, ascii("same"))};
    assert(!clip.HasSameFormats(10)); // Failed memory lock is never identity.

    records[20] = {0, {makeFormat(100, ascii("{\\rtf1\\rsid123\\insrsid4\\mdispDef1 same}"))}};
    clip.m_Formats = {makeFormat(100, ascii("{\\rtf1\\rsid987\\insrsid8\\mdispDef1 same}"))};
    assert(clip.HasSameFormats(20));
    raw.m_Formats = records[20].formats;
    assert(raw.GenerateCRC() == clip.GenerateCRC());
    CGetSetOptions::adjust = false;
    assert(!clip.HasSameFormats(20));
    CGetSetOptions::adjust = true;
    records[21] = {0, {makeFormat(100, ascii("{\\rtf1{\\*\\datastore first} same}"))}};
    clip.m_Formats = {makeFormat(100, ascii("{\\rtf1{\\*\\datastore second} same}"))};
    assert(clip.HasSameFormats(21));
    raw.m_Formats = records[21].formats;
    assert(raw.GenerateCRC() == clip.GenerateCRC());
    // Equal concatenated bytes must still have equal per-format boundaries.
    records[30] = {0, {makeFormat(500, {'a', 'b'}), makeFormat(501, {'c'})}};
    clip.m_Formats = {makeFormat(500, {'a'}), makeFormat(501, {'b', 'c'})};
    assert(!clip.HasSameFormats(30));
    std::cout << "production duplicate normalization and collision checks passed\n";
}
'''


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--sanitize", action="store_true")
    args = parser.parse_args()
    compiler = shutil.which("g++") or shutil.which("clang++")
    if compiler is None:
        raise RuntimeError("This portable extracted-body test requires g++ or clang++")
    clip = (ROOT / "src/Clip.cpp").read_text()
    misc = (ROOT / "src/Misc.cpp").read_text()
    code = ADAPTER + "\n" + function(misc, "void DeleteParamFromRTF(")
    crc_source = (ROOT / "src/Crc32Dynamic.cpp").read_text()
    code += "\n" + crc_source[crc_source.index("CCrc32Dynamic::CCrc32Dynamic()"):]
    code += "\n" + function(misc, "bool RemoveRTFSection(")
    code += "\n" + function(clip, "static bool GetComparableFormatData(")
    code += "\n" + function(clip, "bool CClip::HasSameFormats(")
    code += "\n" + function(clip, "DWORD CClip::GenerateCRC(")
    code += "\n" + function(clip, "int CClip::FindDuplicate(") + "\n" + CASES
    with tempfile.TemporaryDirectory(prefix="ditto-duplicates-") as temp:
        source = Path(temp) / "test.cpp"
        binary = Path(temp) / "test"
        source.write_text(code)
        flags = ["-fsanitize=address,undefined", "-fno-sanitize-recover=undefined",
                 "-fno-omit-frame-pointer", "-g"] if args.sanitize else []
        subprocess.run([compiler, "-std=c++17", "-Wall", "-Wextra", "-Werror", "-Wno-ignored-qualifiers",
                        "-I", str(ROOT / "src"), *flags, str(source), "-o", str(binary)], check=True)
        subprocess.run([str(binary)], check=True)


if __name__ == "__main__":
    main()
