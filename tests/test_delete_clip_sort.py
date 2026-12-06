#!/usr/bin/env python3
"""Compile the production delete-data sort handler with small MFC boundary stubs.

Checks actual comparator/handler/constructor code, including per-dialog state;
this is not a Windows ListView integration test. Compilation stays in /tmp.
"""
from pathlib import Path
import argparse
import re
import sqlite3
import subprocess
import tempfile


def block(text, start):
    opening = text.index("{", start)
    tokens = re.compile(r'//[^\n]*|/\*[\s\S]*?\*/|"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'|[{}]')
    depth = 0
    for token in tokens.finditer(text, opening):
        if token.group() == "{":
            depth += 1
        elif token.group() == "}":
            depth -= 1
            if depth == 0:
                return text[start:token.end()]
    raise ValueError("unclosed C++ definition")


PRELUDE = r'''
#include <algorithm>
#include <cstdlib>
#include <iostream>
#include <set>
#include <string>
#include <vector>
using CString = std::string;
using CTime = long long;
using DWORD = unsigned long;
using BOOL = int;
using LRESULT = long;
#define FALSE 0
#define _T(value) value
struct CWnd {};
struct CFluentDialog { CFluentDialog(int, CWnd*) {} };
struct COleDateTime { static int GetCurrentTime() { return 0; } };
struct NMHDR { int iItem; };
using HD_NOTIFY = NMHDR;
constexpr int LVNI_SELECTED = 1, LVNI_FOCUSED = 2;
constexpr int LVIS_SELECTED = 1, LVIS_FOCUSED = 2;
struct List {
    int count = -1;
    int updates = 0;
    std::set<int> selected;
    int focused = -1, mark = -1;
    void SetItemCountEx(int value, int) { count = value; ++updates; }
    int GetNextItem(int after, int flag) const {
        if (flag == LVNI_FOCUSED) return focused > after ? focused : -1;
        auto next = selected.upper_bound(after);
        return next == selected.end() ? -1 : *next;
    }
    int GetSelectionMark() const { return mark; }
    void SetSelectionMark(int value) { mark = value; }
    void SetItemState(int row, int state, int mask) {
        if (mask & LVIS_SELECTED) {
            if (row == -1) selected.clear();
            else if (state & LVIS_SELECTED) selected.insert(row);
            else selected.erase(row);
        }
        if (mask & LVIS_FOCUSED) {
            if (row == -1 || !(state & LVIS_FOCUSED)) focused = -1;
            else focused = row;
        }
    }
};
@DATA@
struct CDeleteClipData : CFluentDialog {
    enum { IDD = 1 };
    bool m_applyingDelete, m_cancelDelete;
    int m_sortColumn;
    bool m_sortDescending;
    void* m_pDescriptionWindow;
    CString m_clipTitle;
    BOOL m_filterByClipTitle, m_filterByCreatedDate, m_filterByLastUsedDate, m_filterByClipboardFormat;
    int m_createdDateStart, m_createdDateEnd, m_createdTimeStart, m_createdTimeEnd;
    int m_usedTimeStart, m_usedTimeEnd, m_usedDateStart, m_usedDateEnd;
    CString m_databaseSize, m_selectedSize, m_selectedCount;
    std::vector<CDeleteData> m_data;
    List m_clipList;
    CDeleteClipData(CWnd* pParent = nullptr);
    void OnLvnColumnclickList2(NMHDR*, LRESULT*);
};
@CONSTRUCTOR@
@SORTING@
void Check(bool condition, const char* message) {
    if (!condition) { std::cerr << message << '\n'; std::exit(1); }
}
std::vector<CDeleteData> Fixture() {
    std::vector<CDeleteData> rows(3);
    rows[0].m_lID = 20; rows[1].m_lID = 10; rows[2].m_lID = 30;
    rows[0].m_Desc = "a"; rows[1].m_Desc = "c"; rows[2].m_Desc = "b";
    rows[0].m_quickPasteText = "c"; rows[1].m_quickPasteText = "b"; rows[2].m_quickPasteText = "a";
    rows[0].m_createdDateTime = 300; rows[1].m_createdDateTime = 100; rows[2].m_createdDateTime = 200;
    rows[0].m_lastUsedDateTime = 100; rows[1].m_lastUsedDateTime = 300; rows[2].m_lastUsedDateTime = 200;
    rows[0].m_clipboardFormat = "b"; rows[1].m_clipboardFormat = "c"; rows[2].m_clipboardFormat = "a";
    rows[0].m_dataSize = 200; rows[1].m_dataSize = 100; rows[2].m_dataSize = 300;
    for (auto& row : rows) row.m_DatalID = row.m_lID;
    return rows;
}
void Click(CDeleteClipData& dialog, int column) {
    NMHDR header{column}; LRESULT result = 99;
    dialog.OnLvnColumnclickList2(&header, &result);
    Check(result == 0, "notification result must be initialized");
}
void Expect(const CDeleteClipData& dialog, const std::vector<long>& ids) {
    Check(dialog.m_data.size() == ids.size(), "row count changed");
    for (size_t i = 0; i < ids.size(); ++i)
        Check(dialog.m_data[i].m_lID == ids[i], "wrong column order");
}
int main() {
    const std::vector<std::vector<long>> descending = {
        {30,20,10}, {10,30,20}, {20,10,30}, {20,30,10}, {10,30,20}, {10,20,30}, {30,20,10}
    };
    for (int column = 0; column < 7; ++column) {
        CDeleteClipData dialog;
        dialog.m_data = Fixture();
        Click(dialog, column);
        Expect(dialog, descending[column]);
        auto ascending = descending[column]; std::reverse(ascending.begin(), ascending.end());
        Click(dialog, column); Expect(dialog, ascending);
        Click(dialog, column); Expect(dialog, descending[column]);
        Check(dialog.m_clipList.count == 3 && dialog.m_clipList.updates == 3,
            "handler must publish sorted row count");
        for (int next = 0; next < 7; ++next) {
            if (next == column) continue;
            CDeleteClipData switched;
            switched.m_data = Fixture();
            Click(switched, column); Click(switched, next);
            Expect(switched, descending[next]);
        }
    }
    CDeleteClipData first; first.m_data = Fixture();
    Click(first, 2); Click(first, 2);
    CDeleteClipData second; second.m_data = Fixture();
    Click(second, 2); Expect(second, descending[2]);
    first.m_data = Fixture(); Click(first, -1); Click(first, 7);
    Expect(first, {20,10,30});
    Check(first.m_sortColumn == 2 && !first.m_sortDescending,
        "invalid columns must not change sort state");
    CDeleteClipData empty; Click(empty, 2); Click(empty, 2);
    Check(empty.m_data.empty(), "empty list sort changed row count");
    CDeleteData blank; blank.m_lID = 40; blank.m_DatalID = 40;
    blank.m_createdDateTime = 0; blank.m_lastUsedDateTime = 0;
    second.m_data = Fixture(); second.m_data.push_back(blank);
    Click(second, 2);
    Check(second.m_data.front().m_lID == 40, "empty quick-paste text must sort first ascending");
    CDeleteClipData identity;
    identity.m_data = Fixture();
    // Two formats of the same clip must retain their distinct Data identities.
    identity.m_data[0].m_lID = identity.m_data[1].m_lID = 99;
    identity.m_clipList.selected = {0, 2};
    identity.m_clipList.focused = 0; identity.m_clipList.mark = 2;
    Click(identity, 1);
    std::set<long> selectedIds;
    for (int row : identity.m_clipList.selected) selectedIds.insert(identity.m_data[row].m_DatalID);
    Check(selectedIds == std::set<long>{20,30}, "sort changed selected Data identities");
    Check(identity.m_data[identity.m_clipList.focused].m_DatalID == 20,
        "sort changed focused Data identity");
    Check(identity.m_data[identity.m_clipList.mark].m_DatalID == 30,
        "sort changed selection anchor Data identity");
    const auto previousIds = std::vector<long>{99,30,99};
    const int previousColumn = identity.m_sortColumn;
    const bool previousDirection = identity.m_sortDescending;
    const int previousUpdates = identity.m_clipList.updates;
    identity.m_applyingDelete = true;
    Click(identity, 2); Expect(identity, previousIds);
    Check(identity.m_sortColumn == previousColumn && identity.m_sortDescending == previousDirection &&
        identity.m_clipList.updates == previousUpdates, "sort changed state while deleting");
    // Every visible key can tie: even clip IDs repeat across Data formats.
    // The unique Data ID must then determine the complete row order.
    for (int column = 0; column < 7; ++column) {
        CDeleteClipData ties;
        for (int i = 0; i < 32; ++i) {
            CDeleteData row;
            row.m_lID = 99;
            row.m_DatalID = (i * 13) % 32 + 1;
            row.m_Desc = "same"; row.m_quickPasteText = "same";
            row.m_createdDateTime = 100; row.m_lastUsedDateTime = 200;
            row.m_clipboardFormat = "same"; row.m_dataSize = 300;
            ties.m_data.push_back(row);
        }
        for (int click = 0; click < 3; ++click) {
            Click(ties, column);
            for (int row = 0; row < 32; ++row)
                Check(ties.m_data[row].m_DatalID == (click == 1 ? row + 1 : 32 - row),
                    "equal keys must have deterministic unique Data ID order");
        }
    }
    std::cout << "delete data sort columns, toggles and dialog isolation passed\n";
}
'''


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args()
    source = (args.source_root / "src/DeleteClipData.cpp").read_text(encoding="utf-8-sig")
    header = (args.source_root / "src/DeleteClipData.h").read_text(encoding="utf-8-sig")
    query_start = source.index('CppSQLite3Query q = theApp.m_db.execQueryEx(_T("SELECT Main.lID')
    query_end = source.index("));", query_start)
    query = "".join(re.findall(r'_T\("([^"\n]*)"\)', source[query_start:query_end + 2]))
    with sqlite3.connect(":memory:") as database:
        database.executescript("""
            CREATE TABLE Main(lID INTEGER PRIMARY KEY, mText TEXT, lDate INTEGER,
                lastPasteDate INTEGER, QuickPasteText TEXT);
            CREATE TABLE Data(lID INTEGER PRIMARY KEY, lParentID INTEGER,
                strClipBoardFormat TEXT, ooData BLOB);
            INSERT INTO Main VALUES(1, 'same', 1, 1, '');
            INSERT INTO Data VALUES(1, 1, 'a', x'01'), (2, 1, 'b', x'02'), (3, 1, 'c', x'03');
        """)
        ids = [row[5] for row in database.execute(query)]
        assert ids == [3, 2, 1], "initial equal-size rows must use descending unique Data ID order"
    data = block(header, header.index("class CDeleteData\n")) + ";"
    constructor = block(source, source.index("CDeleteClipData::CDeleteClipData("))
    sorting = source[source.index("static bool SortByIDDesc("):source.index("BOOL CDeleteClipData::PreTranslateMessage(")]
    program = PRELUDE.replace("@DATA@", data).replace("@CONSTRUCTOR@", constructor).replace("@SORTING@", sorting)
    with tempfile.TemporaryDirectory(prefix="ditto-delete-sort-") as directory:
        cpp = Path(directory) / "test.cpp"
        binary = Path(directory) / "test"
        cpp.write_text(program, encoding="utf-8")
        subprocess.run(["g++", "-std=c++17", "-Wall", "-Wextra", "-Werror", str(cpp), "-o", str(binary)], check=True)
        subprocess.run([str(binary)], check=True)


if __name__ == "__main__":
    main()
