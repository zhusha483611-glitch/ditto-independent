#!/usr/bin/env python3
"""Compile actual WP6 action definitions against observable MFC/DB boundary stubs.

Run from any directory; --source-root can point at a pre-change source snapshot.
This checks action orchestration, not Windows/MFC integration or rendered pixels.
No permanent C++ compilation unit or project registration is needed.
"""
import argparse
from pathlib import Path
import re
import subprocess
import tempfile


def definition(text, name):
    """Extract one whole definition, ignoring braces inside comments and literals."""
    match = re.search(r"(?:static\s+)?(?:bool|void|BOOL)\s+" + re.escape(name) + r"\s*\([^;]*?\)\s*\{", text)
    if not match:
        raise ValueError(f"definition not found: {name}")
    start = match.end() - 1
    tokens = re.compile(r'//[^\n]*|/\*[\s\S]*?\*/|"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'|[{}]')
    depth = 0
    for token in tokens.finditer(text, start):
        if token.group() == "{":
            depth += 1
        elif token.group() == "}":
            depth -= 1
            if depth == 0:
                return text[match.start():token.end()]
    raise ValueError(f"unclosed definition: {name}")


PRELUDE = r'''
#include <algorithm>
#include <cstddef>
#include <cstdlib>
#include <iostream>
#include <map>
#include <sstream>
#include <string>
#include <vector>
using BOOL = int;
using INT_PTR = long;
#define TRUE 1
#define FALSE 0
#define _T(x) x
constexpr int FORCE_MIN = 1, TIMER_ERROR_MSG = 2;
std::vector<std::string> events;
void Record(const std::string& e) { events.push_back(e); }
std::string Join(const std::vector<int>& ids) {
    std::string s; for (int id : ids) { if (!s.empty()) s += ","; s += std::to_string(id); } return s;
}
struct CString {
    std::string text;
    void Format(const char*, const CString& error) { text = "Paste Error - " + error.text; }
};
struct ARRAY {
    std::vector<int> values;
    int GetCount() const { return static_cast<int>(values.size()); }
    INT_PTR GetSize() const { return static_cast<INT_PTR>(values.size()); }
    int operator[](int n) const { return values[n]; }
    void Add(int id) { values.push_back(id); }
    void Copy(const ARRAY& other) { values = other.values; }
};
void Log(const char* s) { Record(std::string("log:") + s); }
std::string StrF(const char* fmt, int id, const char*) { return std::string(fmt).substr(0, 3) + ":" + std::to_string(id); }
void Log(const std::string& s) { Record("log:" + s); }
struct CPoint { CPoint(int, int) {} };
struct CSpecialPasteOptions { void* m_pPasteFormats = nullptr; const char* ToString() const { return "options"; } };
struct CGetSetOptions {
    static inline int m_bSendPasteMessageAfterSelection = TRUE;
    static inline bool m_bShowPersistent = false, autoHide = false;
    static bool GetAutoHide() { Record("autoHide?"); return autoHide; }
    static int GetErrorMsgPopupTimeout() { return 750; }
};
struct App {
    int m_GroupID = -1;
    bool enterGroup = false;
    struct Active { void ActivateTarget() { Record("activate"); } } m_activeWnd;
    bool EnterGroupID(int id, int, int) { Record("enter:" + std::to_string(id)); return enterGroup; }
    void OnPasteCompleted() { Record("completed"); }
} theApp;
struct CProcessPaste {
    bool m_bSendPaste = false, m_pastedFromGroup = false;
    CSpecialPasteOptions m_pasteOptions;
    CString m_lastErrorMessage{"broken"};
    ARRAY ids;
    static inline bool success = true;
    ARRAY& GetClipIDs() { return ids; }
    bool DoPaste() {
        Record("paste:" + Join(ids.values) + ":" + (m_bSendPaste ? "send" : "copy") + ":" + (m_pastedFromGroup ? "group" : "root") + ":" + (m_pasteOptions.m_pPasteFormats ? "formats" : "default"));
        return success;
    }
};
struct CMainTable {
    long m_lID = -1;
    bool m_bIsGroup = false;
    double m_clipOrder = 0, m_clipGroupOrder = 0, m_stickyClipOrder = 0, m_stickyClipGroupOrder = 0;
    @COMPARATORS@
};
std::map<int, bool> syncResults, removeResults;
std::vector<int> missing;
struct CClip {
    int id = -1;
    double m_stickyClipOrder = -100, m_stickyClipGroupOrder = -100;
    bool LoadMainTable(int value) { id = value; Record("load:" + std::to_string(id)); return std::find(missing.begin(), missing.end(), id) == missing.end(); }
    void Action(const std::string& action) { Record(action + ":" + std::to_string(id)); }
    void MoveDown(int) { Action("down"); }
    void MoveUp(int) { Action("up"); }
    void MakeLastGroupOrder() { Action("lastGroup"); }
    void MakeLastOrder() { Action("last"); }
    void MakeLatestGroupOrder() { Action("topGroup"); }
    void MakeLatestOrder() { Action("top"); }
    void MakeStickyTop(int) { Action("stickyTop"); }
    void MakeStickyLast(int) { Action("stickyLast"); }
    bool RemoveStickySetting(int) { Action("unstick"); return removeResults.count(id) ? removeResults[id] : true; }
    void ModifyMainTable() { Action("modify"); }
    int ID() const { return id; }
};
struct Header {
    ARRAY selection;
    std::size_t count = 3;
    void GetSelectionItemData(ARRAY& ids) { ids = selection; Record("selection"); }
    std::size_t GetItemCount() const { return count; }
    void RefreshVisibleRows() { Record("refresh"); }
    void RedrawWindow() { Record("redraw"); }
};
struct CQPasteWnd {
    std::vector<CMainTable> m_listItems;
    Header m_lstHeader;
    struct Actions { bool m_handleRepeatKeys = false; } m_actions;
    struct Popup { void Show(const CString& s, CPoint, bool) { Record("popup:" + s.text); } } m_popupMsg;
    int focus = 41;
    void SetTimer(int timer, int timeout, void*) { Record("timer:" + std::to_string(timer) + ":" + std::to_string(timeout)); }
    void MinMaxWindow(int) { Record("hide"); }
    bool SyncClipDataToArrayData(CClip& clip) { clip.Action("sync"); return syncResults.count(clip.id) ? syncResults[clip.id] : true; }
    void SelectIds(const ARRAY& ids) { Record("select:" + Join(ids.values)); }
    void SortListItems();
    void PasteClips(CProcessPaste& paste);
    bool DoMoveClipDown(); bool DoMoveClipUp(); bool DoMoveClipLast(); bool DoMoveClipTOP();
    bool OnMakeTopSticky(bool forceSort); bool OnMakeLastSticky(); bool OnRemoveStickySetting();
    void RemoveStickyInternal(int id, bool& sort);
    BOOL OpenID(int id, CSpecialPasteOptions pasteOptions);
    BOOL OpenSelection(CSpecialPasteOptions pasteOptions);
};
'''

TESTS = r'''
void Check(bool result, const std::string& what) {
    if (!result) { std::cerr << "FAIL " << what << '\n'; for (const auto& e : events) std::cerr << e << '\n'; std::exit(1); }
}
void Expect(const std::vector<std::string>& expected, const std::string& what) { Check(events == expected, what); }
CQPasteWnd Reset() {
    events.clear(); missing.clear(); syncResults.clear(); removeResults.clear(); theApp = App{};
    CGetSetOptions::m_bSendPasteMessageAfterSelection = TRUE;
    CGetSetOptions::m_bShowPersistent = false; CGetSetOptions::autoHide = false; CProcessPaste::success = true;
    CQPasteWnd w;
    // Root order 2,1,3; group order 1,2,3. Sticky order precedes clip/group type.
    w.m_listItems = {{1,false,10,10,0,5}, {2,false,20,20,5,0}, {3,true,99,99,0,0}};
    return w;
}
std::vector<int> Ids(const CQPasteWnd& w) { std::vector<int> ids; for (const auto& row : w.m_listItems) ids.push_back(static_cast<int>(row.m_lID)); return ids; }
void Sorted(const CQPasteWnd& w, bool group) { Check(Ids(w) == (group ? std::vector<int>{1,2,3} : std::vector<int>{2,1,3}), "root/group comparator output"); }
void Action(int action, CQPasteWnd& w, bool force = false) {
    bool result = false;
    switch (action) {
      case 0: result = w.DoMoveClipDown(); break;
      case 1: result = w.DoMoveClipUp(); break;
      case 2: result = w.DoMoveClipLast(); break;
      case 3: result = w.DoMoveClipTOP(); break;
      case 4: result = w.OnMakeTopSticky(force); break;
      case 5: result = w.OnMakeLastSticky(); break;
      case 6: result = w.OnRemoveStickySetting(); break;
    }
    Check(result, "action return remains true"); Check(w.focus == 41, "action focus unchanged at boundary");
}
void TestActions() {
    for (int action = 0; action < 7; ++action) {
      for (int groupId : {-1, 0, 8}) {
        const bool group = groupId > 0;
        auto w = Reset(); theApp.m_GroupID = groupId; w.m_lstHeader.selection.values = {1,2};
        Action(action, w);
        std::vector<std::string> expected{"selection"};
        const bool reverse = action == 0 || action >= 4;
        const std::vector<int> order = reverse ? std::vector<int>{2,1} : std::vector<int>{1,2};
        const std::string operation = action == 0 ? "down" : action == 1 ? "up" : action == 2 ? (group ? "lastGroup" : "last") : action == 3 ? (group ? "topGroup" : "top") : action == 4 ? "stickyTop" : action == 5 ? "stickyLast" : "unstick";
        for (int id : order) {
          expected.push_back("load:" + std::to_string(id)); expected.push_back(operation + ":" + std::to_string(id)); expected.push_back("modify:" + std::to_string(id));
          if (action != 6) expected.push_back("sync:" + std::to_string(id));
        }
        if (action != 6) expected.push_back("select:1,2");
        expected.push_back("refresh"); expected.push_back("redraw");
        Expect(expected, "multi-selection operation/selection/redraw order");
        if (action != 6) Sorted(w, group);
        Check(w.m_actions.m_handleRepeatKeys == (action <= 1), "repeat flag only up/down");
        if (action == 6) {
          Check(Ids(w) == std::vector<int>({3,2,1}), "unstuck items sorted after remaining sticky/order rows");
          for (const auto& row : w.m_listItems) if (row.m_lID != 3) {
            Check((group ? row.m_stickyClipGroupOrder : row.m_stickyClipOrder) == -100, "active-view sticky updated");
            const double oldOther = group ? (row.m_lID == 2 ? 5 : 0) : (row.m_lID == 1 ? 5 : 0);
            Check((group ? row.m_stickyClipOrder : row.m_stickyClipGroupOrder) == oldOther, "other-view sticky preserved");
          }
        }
      }
      auto w = Reset(); w.m_lstHeader.selection.values = {2}; Action(action, w);
      const std::string operation = action == 0 ? "down" : action == 1 ? "up" : action == 2 ? "last" : action == 3 ? "top" : action == 4 ? "stickyTop" : action == 5 ? "stickyLast" : "unstick";
      std::vector<std::string> singleExpected{"selection", "load:2", operation + ":2", "modify:2"};
      if (action != 6) { singleExpected.push_back("sync:2"); singleExpected.push_back("select:2"); }
      singleExpected.push_back("refresh"); singleExpected.push_back("redraw");
      Expect(singleExpected, "single selection action sequence");
      Check(Ids(w) == (action == 6 ? std::vector<int>{1,3,2} : std::vector<int>{2,1,3}), "single selection final order");
      w = Reset(); Action(action, w); Expect({"selection"}, "empty selection has no UI effects");
      w = Reset(); missing = {99}; w.m_lstHeader.selection.values = {99}; Action(action, w);
      Expect(action == 2 ? std::vector<std::string>{"selection","load:99","refresh","redraw"} : std::vector<std::string>{"selection","load:99"}, "missing ID branch");
      if (action != 6) {
        w = Reset(); w.m_lstHeader.selection.values = {1,2}; syncResults = {{1, action == 0 || action >= 4 ? false : true}, {2, action == 0 || action >= 4 ? true : false}};
        Action(action, w, true);
        Check(std::find(events.begin(), events.end(), "select:1,2") == events.end(), "last sync false overrides earlier true and forceSort");
        Check((std::find(events.begin(), events.end(), "refresh") != events.end()) == (action == 2), "only move-last refreshes when final sync false");
        Check(Ids(w) == std::vector<int>({1,2,3}), "sort skipped when final sync false");
      }
    }
    auto w = Reset(); w.m_lstHeader.selection.values = {1,2}; w.m_lstHeader.count = 8; w.DoMoveClipLast();
    Expect({"selection","load:1","last:1","modify:1","load:2","last:2","modify:2","refresh","redraw"}, "partial load erases without sync or selection restore");
    Check(Ids(w) == std::vector<int>({3}), "partial-load moved IDs erased");
    w = Reset(); missing = {99}; w.m_lstHeader.selection.values = {99}; w.OnMakeTopSticky(true);
    Expect({"selection","load:99","select:99","refresh","redraw"}, "forceSort survives no loaded clips"); Sorted(w, false);
    w = Reset(); w.OnMakeTopSticky(true); Expect({"selection"}, "forceSort does not bypass empty selection");
    w = Reset(); w.m_lstHeader.selection.values = {2}; removeResults[2] = false; w.OnRemoveStickySetting();
    Expect({"selection","load:2","unstick:2"}, "unchanged sticky setting does not persist or refresh");
    Check(Ids(w) == std::vector<int>({1,2,3}), "unchanged sticky setting preserves list order");
    w = Reset(); w.m_lstHeader.selection.values = {99}; w.OnRemoveStickySetting();
    Expect({"selection","load:99","unstick:99","modify:99"}, "uncached sticky removal persists without UI refresh");
    Check(Ids(w) == std::vector<int>({1,2,3}), "uncached sticky removal preserves cached rows");
}
void TestPaste() {
    auto w = Reset(); Check(!w.OpenSelection({}), "empty paste returns false"); Expect({"log:Start Open Selection","selection"}, "empty paste log");
    w = Reset(); w.m_lstHeader.selection.values = {7}; theApp.enterGroup = true;
    Check(w.OpenSelection({}), "group selection true");
    Expect({"log:Start Open Selection","selection","log:Sta:7","enter:7","log:Entered group"}, "single selection delegates and group short-circuits");
    for (bool multi : {false,true}) for (bool success : {false,true}) for (bool send : {false,true}) for (bool persistent : {false,true}) for (bool hide : {false,true}) for (bool group : {false,true}) {
      w = Reset(); theApp.m_GroupID = group ? 8 : -1; w.m_lstHeader.selection.values = {7,9};
      CGetSetOptions::m_bSendPasteMessageAfterSelection = send; CGetSetOptions::m_bShowPersistent = persistent; CGetSetOptions::autoHide = hide; CProcessPaste::success = success;
      Check(multi ? w.OpenSelection({}) : w.OpenID(7, {}), "paste returns true even failure");
      std::vector<std::string> expected = multi ? std::vector<std::string>{"log:Start Open Selection","selection"} : std::vector<std::string>{"log:Sta:7","enter:7"};
      expected.push_back(std::string("paste:") + (multi ? "7,9" : "7") + ":" + (send ? "send" : "copy") + ":" + (group ? "group" : "root") + ":default");
      if (success) { expected.push_back("completed"); if (!send) expected.push_back("activate"); if (persistent) { expected.push_back("autoHide?"); if (hide) expected.push_back("hide"); } }
      else { expected.push_back("popup:Paste Error - broken"); expected.push_back("timer:2:750"); }
      expected.push_back(multi ? "log:End Open Selection" : "log:End:7"); Expect(expected, "paste completion/error sequence");
    }
    w = Reset(); theApp.enterGroup = true; CSpecialPasteOptions options; options.m_pPasteFormats = &w;
    Check(w.OpenID(7, options), "explicit formats paste true");
    Expect({"log:Sta:7","paste:7:send:root:formats","completed","log:End:7"}, "explicit formats bypass group entry");
    w = Reset(); w.m_lstHeader.selection.values = {7}; Check(w.OpenSelection({}), "single clip delegates true");
    Expect({"log:Start Open Selection","selection","log:Sta:7","enter:7","paste:7:send:root:default","completed","log:End:7"}, "single clip has no multi completion log");
}
int main() { TestActions(); TestPaste(); std::cout << "WP6 production action orchestration checks passed (MFC boundaries stubbed)\n"; }
'''


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args()
    cpp = (args.source_root / "src/QPasteWnd.cpp").read_text()
    header = (args.source_root / "src/QPasteWnd.h").read_text()
    comparators = "\n".join(definition(header, name) for name in ("SortDesc", "GroupSortDesc"))
    functions = ["DoMoveClipDown", "DoMoveClipUp", "DoMoveClipLast", "DoMoveClipTOP", "OnMakeTopSticky", "OnMakeLastSticky", "OnRemoveStickySetting", "RemoveStickyInternal", "OpenID", "OpenSelection"]
    for optional in ("SortListItems", "PasteClips"):
        if re.search(r"void\s+CQPasteWnd::" + optional + r"\s*\(", cpp):
            functions.insert(0, optional)
    program = PRELUDE.replace("@COMPARATORS@", comparators) + "\n".join(definition(cpp, "CQPasteWnd::" + name) for name in functions) + TESTS
    with tempfile.TemporaryDirectory(prefix="ditto-wp6-actions-") as temp:
        source = Path(temp) / "actions.cpp"
        binary = Path(temp) / "actions"
        source.write_text(program)
        subprocess.run(["g++", "-std=c++17", "-Wall", "-Wextra", "-Werror", "-pedantic", str(source), "-o", str(binary)], check=True)
        subprocess.run([str(binary)], check=True)


if __name__ == "__main__":
    main()
