#!/usr/bin/env python3
"""Exercise production keyboard-list loading and sorting with an MFC boundary stub.

ListView queries are rejected while its sort callback runs, matching the
LVM_SORTITEMS contract. This is not a Windows common-controls integration test.
"""
import argparse
from pathlib import Path
import re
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


PROGRAM = r'''
#include <algorithm>
#include <cstdint>
#include <cwctype>
#include <iostream>
#include <map>
#include <stdexcept>
#include <string>
#include <vector>
#define CALLBACK
#define _T(value) L##value
using DWORD = std::uint32_t;
using DWORD_PTR = std::uintptr_t;
using LPARAM = std::intptr_t;
using LPCTSTR = const wchar_t*;
using LPTSTR = wchar_t*;
struct CString {
    std::wstring text;
    CString() = default;
    CString(const wchar_t* value) : text(value) {}
    operator LPCTSTR() const { return text.c_str(); }
    CString& operator+=(const CString& value) { text += value.text; return *this; }
    int CompareNoCase(const CString& other) const {
        auto lower = [](std::wstring value) {
            for (auto& ch : value) ch = static_cast<wchar_t>(std::towlower(ch));
            return value;
        };
        return lower(text).compare(lower(other.text));
    }
};
struct LVITEM { unsigned mask; int iItem; int iSubItem; LPTSTR pszText; };
struct LVFINDINFO { unsigned flags; LPARAM lParam; };
constexpr unsigned LVIF_TEXT = 1, LVFI_PARAM = 1;
struct CListCtrl {
    struct Row { DWORD_PTR data = 0; CString text[2]; };
    std::vector<Row> rows;
    bool sorting = false;
    int sorts = 0;
    void QueryAllowed() const {
        if (sorting) throw std::logic_error("ListView queried during sort callback");
    }
    void DeleteAllItems() { rows.clear(); }
    int InsertItem(const LVITEM* value) {
        int index = std::min(value->iItem, static_cast<int>(rows.size()));
        Row row; row.text[0] = value->pszText;
        rows.insert(rows.begin() + index, row);
        return index;
    }
    void SetItemText(int row, int column, const CString& value) { rows.at(row).text[column] = value; }
    void SetItemData(int row, DWORD_PTR value) { rows.at(row).data = value; }
    int FindItem(const LVFINDINFO* value) const {
        QueryAllowed();
        for (size_t i = 0; i < rows.size(); ++i)
            if (static_cast<LPARAM>(rows[i].data) == value->lParam) return static_cast<int>(i);
        return -1;
    }
    CString GetItemText(int row, int column) const { QueryAllowed(); return rows.at(row).text[column]; }
    void SortItems(int (*compare)(LPARAM, LPARAM, LPARAM), LPARAM context) {
        sorting = true;
        std::sort(rows.begin(), rows.end(), [&](const Row& a, const Row& b) {
            return compare(static_cast<LPARAM>(a.data), static_cast<LPARAM>(b.data), context) < 0;
        });
        sorting = false; ++sorts;
    }
};
namespace ActionEnums {
enum ActionEnumValues { FIRST_ACTION, ZULU, ALPHA, SAME_LABEL, LAST_ACTION, PASTE_SCRIPT };
bool UserConfigurable(ActionEnumValues) { return true; }
CString EnumDescription(ActionEnumValues action) {
    if (action == ZULU) return _T("Zulu");
    if (action == ALPHA) return _T("alpha");
    if (action == SAME_LABEL) return _T("Script: Echo");
    return _T("Script");
}
}
struct Script { CString m_guid, m_name; };
struct CGetSetOptions {
    struct Scripts { std::vector<Script> m_list; };
    static Scripts m_pasteScripts;
    static int GetActionShortCutA(ActionEnums::ActionEnumValues, int, CString = {}) { return 0; }
    static int GetActionShortCutB(ActionEnums::ActionEnumValues, int, CString = {}) { return 0; }
};
CGetSetOptions::Scripts CGetSetOptions::m_pasteScripts;
struct CQuickPasteKeyboard {
    struct KeyboardAB { int A = -1, B = -1; };
    struct KeyboardArray { CString m_refData; KeyboardAB Array[10]; };
    CListCtrl m_list;
    std::map<DWORD, KeyboardArray> m_map;
    int selected = -1;
    CString GetShortCutText(KeyboardArray) { return _T("shortcut"); }
    void SelectedRow(int row) { selected = row; }
    void LoadItems();
};
@COMPARE@
@LOAD@
void Check(bool condition, const char* message) {
    if (!condition) throw std::logic_error(message);
}
int main() {
    try {
        CGetSetOptions::m_pasteScripts.m_list = {
            {_T("one"), _T("Echo")}, {_T("two"), _T("echo")}, {_T("three"), _T("中文")}
        };
        CQuickPasteKeyboard page;
        for (int reload = 0; reload < 3; ++reload) {
            page.LoadItems();
            const std::vector<LPARAM> expected{2, -2, -1, 3, -3, 1};
            Check(page.m_list.rows.size() == expected.size(), "loading lost keyboard actions");
            for (size_t i = 0; i < expected.size(); ++i)
                Check(static_cast<LPARAM>(page.m_list.rows[i].data) == expected[i],
                    "labels or signed action/script ID tie-break sorted incorrectly");
            Check(page.selected == 0, "loading did not select the first sorted row");
        }
        Check(page.m_list.sorts == 3, "reloading skipped sorting");
        CGetSetOptions::m_pasteScripts.m_list.clear();
        page.LoadItems();
        Check(page.m_list.rows.size() == 3, "reload retained removed scripts");
        std::cout << "keyboard sort uses immutable labels; case ties, signed IDs, Unicode and reloads passed\n";
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n'; return 1;
    }
}
'''


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args()
    source = (args.source_root / "src/QuickPasteKeyboard.cpp").read_text(encoding="utf-8-sig")
    compare_start = source.index("int CALLBACK MyCompareProc(")
    alias = "using KeyboardSortLabels ="
    if alias in source[:compare_start]:
        compare_start = source.index(alias)
    compare = source[compare_start:source.index("void CQuickPasteKeyboard::LoadItems()")]
    load = block(source, source.index("void CQuickPasteKeyboard::LoadItems()"))
    program = PROGRAM.replace("@COMPARE@", compare).replace("@LOAD@", load)
    with tempfile.TemporaryDirectory(prefix="ditto-keyboard-sort-") as directory:
        cpp = Path(directory) / "test.cpp"
        binary = Path(directory) / "test"
        cpp.write_text(program, encoding="utf-8")
        subprocess.run(["g++", "-std=c++17", "-Wall", "-Wextra", "-Werror",
                        "-Wno-unused-variable", str(cpp), "-o", str(binary)], check=True)
        subprocess.run([str(binary)], check=True)


if __name__ == "__main__":
    main()
