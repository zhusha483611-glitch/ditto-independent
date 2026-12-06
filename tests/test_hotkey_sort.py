#!/usr/bin/env python3
"""Compare actual global-position hotkey queries with list-view SQLite ordering.

Compiles the production MainFrm method against narrow MFC boundary adapters.
This verifies SQL selection/order, not Windows hotkey delivery or clipboard paste.
"""
from pathlib import Path
import sqlite3
import subprocess
import tempfile

from test_wp6_ui_actions import definition

ROOT = Path(__file__).resolve().parents[1]

PRELUDE = r'''
#include "ListQueryBuilder.h"
#include <cstdio>
#include <iostream>
#include <string>
#define _T(x) x
#define FALSE false
#define CATCH_SQLITE_EXCEPTION catch (...) { throw; }
struct CString {
    std::string text;
    CString(const char* value = "") : text(value) {}
    CString(const wchar_t* value) : text(value, value + std::wcslen(value)) {}
    void Format(const char* format, int value) { char out[128]; std::snprintf(out, sizeof(out), format, value); text = out; }
};
CString StrF(const char*, const CString& filter, const CString& order, int position) {
    return CString(("SELECT lID, bIsGroup FROM Main WHERE " + filter.text + " ORDER BY " + order.text + " LIMIT 1 OFFSET " + std::to_string(position)).c_str());
}
CString StrF(const char*, int, const CString&) { return CString(); }
void Log(const CString&) {}
struct CGetSetOptions {
    static inline bool m_bShowAllClipsInMainList = false, m_bSendPasteOnFirstTenHotKeys = false;
    static inline bool useGroup = false, showGroups = false;
    static bool GetUseUISelectedGroupForLastTenCopies() { return useGroup; }
    static bool GetShowGroupsInMainList() { return showGroups; }
    static bool GetMoveClipsOnGlobal10() { return false; }
};
struct CppSQLite3Query { bool eof() const { return true; } int getIntField(const char*) const { return 0; } };
struct App {
    int m_GroupID = -1;
    struct Database {
        std::string lastQuery;
        CppSQLite3Query execQueryEx(const CString& query) { lastQuery = query.text; return {}; }
    } m_db;
} theApp;
struct CMainFrame {
    void DoFirstTenPositionsPaste(int position);
    void PasteOrShowGroup(int, bool, bool, bool, bool) {}
};
'''


def main():
    body = definition((ROOT / "src/MainFrm.cpp").read_text(), "CMainFrame::DoFirstTenPositionsPaste")
    program = PRELUDE + body + r'''
int main() {
    CMainFrame frame;
    for (int group : {-1, 10}) for (bool useGroup : {false, true})
    for (bool showAll : {false, true}) for (bool showGroups : {false, true}) {
        theApp.m_GroupID = group;
        CGetSetOptions::useGroup = useGroup;
        CGetSetOptions::m_bShowAllClipsInMainList = showAll;
        CGetSetOptions::showGroups = showGroups;
        int targetGroup = group >= 0 && useGroup ? group : -1;
        auto view = ListQuery::BaseViewSql(false, targetGroup, showAll, showGroups);
        std::wstring expected = L"SELECT lID, bIsGroup FROM Main WHERE " + view.filter + L" ORDER BY " + view.sort;
        for (int position = 0; position < 10; ++position) {
            frame.DoFirstTenPositionsPaste(position);
            std::cout << theApp.m_db.lastQuery << '\n';
            std::cout << std::string(expected.begin(), expected.end()) << " LIMIT 1 OFFSET " << position << '\n';
        }
    }
}
'''
    with tempfile.TemporaryDirectory(prefix="ditto-hotkey-sort-") as temp:
        source, binary = Path(temp) / "hotkeys.cpp", Path(temp) / "hotkeys"
        source.write_text(program)
        subprocess.run(["g++", "-std=c++17", "-Wall", "-Wextra", "-Werror", "-I", str(ROOT / "src"),
                        str(source), "-o", str(binary)], check=True)
        queries = subprocess.check_output([str(binary)], text=True).splitlines()
    db = sqlite3.connect(":memory:")
    db.execute("CREATE TABLE Main(lID INTEGER PRIMARY KEY, bIsGroup INTEGER, lParentID INTEGER, "
               "stickyClipOrder REAL, stickyClipGroupOrder REAL, clipOrder REAL, clipGroupOrder REAL)")
    invalid = -2147483647
    # Pinned groups must precede ordinary clips; complete ties sort by ID DESC.
    rows = [(1, 0, -1, invalid, invalid, 100, 100),
            (2, 1, -1, 10, 10, 10, 10), (3, 0, -1, invalid, invalid, 100, 100),
            (4, 0, 10, invalid, invalid, 200, 200), (5, 1, 10, 20, 20, 1, 1),
            (6, 0, 10, invalid, invalid, 200, 200)]
    db.executemany("INSERT INTO Main VALUES(?,?,?,?,?,?,?)", rows)
    checked = 0
    for index in (False, True):
        if index:
            # Index choice must not change the tie winner.
            db.execute("CREATE INDEX legacy_main ON Main(bIsGroup,stickyClipOrder DESC,clipOrder DESC)")
            db.execute("CREATE INDEX legacy_group ON Main(lParentID,bIsGroup,stickyClipGroupOrder DESC,clipGroupOrder DESC)")
        for actual, expected in zip(queries[::2], queries[1::2]):
            got = db.execute(actual).fetchall()
            want = db.execute(expected).fetchall()
            assert got == want, (actual, expected, got, want)
            checked += 1
    assert len(queries) == 320
    print(f"production global-position/list ordering parity passed ({checked} SQLite cases)")


if __name__ == "__main__":
    main()
