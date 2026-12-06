#!/usr/bin/env python3
"""Run real refresh-action definitions against SQLite and deterministic dialogs.

The MFC dialog/message-loop and FillList data-loading boundary are adapters. The
production ShowProperties, menu move, reload notification and SortListItems bodies
choose when to query and which visible search text to pass. No Windows UI claim.
"""
import argparse
import ctypes.util
from pathlib import Path
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def definition(text, name):
    start = text.index(name)
    opening = text.index("{", start)
    tokens = re.compile(r'//[^\n]*|/\*[\s\S]*?\*/|"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'|[{}]')
    depth = 0
    for token in tokens.finditer(text, opening):
        if token.group() == "{":
            depth += 1
        elif token.group() == "}":
            depth -= 1
            if not depth:
                return text[start:token.end()]
    raise AssertionError("Unclosed production definition: " + name)


ADAPTERS = r'''
#include "sqlite/sqlite3mc_amalgamation.h"
#include <algorithm>
#include <cassert>
#include <cstdarg>
#include <cstdio>
#include <cstdint>
#include <functional>
#include <memory>
#include <stdexcept>
#include <string>
#include <vector>
using CString = std::string;
using INT_PTR = long;
using WPARAM = uintptr_t;
using LPARAM = intptr_t;
using LRESULT = intptr_t;
using BOOL = int;
#define _T(x) x
#define TRUE 1
#define FALSE 0
constexpr int IDOK=1, IDCANCEL=2;
constexpr int UPDATE_AFTER_PASTE_SELECT_CLIP=1, UPDATE_CLIP_DESCRIPTION=2;
CString StrF(const char* fmt,int id) {char b[512];std::snprintf(b,sizeof(b),fmt,id);return b;}
void Log(const CString&) {}
namespace ATL {struct CCritSecLock {explicit CCritSecLock(int&) {}};}
using Handle=std::shared_ptr<sqlite3_stmt>;
struct CppSQLite3Query {
    Handle statement;int status;
    explicit CppSQLite3Query(Handle s):statement(std::move(s)){nextRow();}
    void nextRow(){status=sqlite3_step(statement.get());if(status!=SQLITE_ROW&&status!=SQLITE_DONE)throw std::runtime_error("query failed");}
    bool eof() const{return status==SQLITE_DONE;}
    int index(const char* name) const {for(int i=0;i<sqlite3_column_count(statement.get());++i)if(std::string(name)==sqlite3_column_name(statement.get(),i))return i;throw std::runtime_error("missing column");}
    int getIntField(const char* name)const{return sqlite3_column_int(statement.get(),index(name));}
    CString getStringField(const char* name)const {auto p=sqlite3_column_text(statement.get(),index(name));return p?reinterpret_cast<const char*>(p):"";}
};
struct Database {
    sqlite3* db=nullptr;
    Database(){if(sqlite3_open(":memory:",&db)!=SQLITE_OK)throw std::runtime_error("open failed");}
    ~Database(){sqlite3_close(db);}
    void execDML(const CString& sql){if(sqlite3_exec(db,sql.c_str(),nullptr,nullptr,nullptr)!=SQLITE_OK)throw std::runtime_error(sqlite3_errmsg(db));}
    CppSQLite3Query execQuery(const CString& sql){sqlite3_stmt* s=nullptr;if(sqlite3_prepare_v2(db,sql.c_str(),-1,&s,nullptr)!=SQLITE_OK)throw std::runtime_error(sqlite3_errmsg(db));return CppSQLite3Query(Handle(s,sqlite3_finalize));}
    CppSQLite3Query execQueryEx(const char* sql,int id){return execQuery(StrF(sql,id));}
};
struct App {Database m_db;}theApp;
struct ARRAY {std::vector<int> values;void Add(int id){values.push_back(id);}int GetCount()const{return static_cast<int>(values.size());}int operator[](int i)const{return values[i];}};
struct CClipIDs:ARRAY {void MoveTo(int group){for(int id:values)theApp.m_db.execDML("UPDATE Main SET lParentID="+std::to_string(group)+" WHERE lID="+std::to_string(id));}};
struct CMainTable {int m_lID=-1;CString m_Desc;};
void FillMainTable(CMainTable& item,CppSQLite3Query& q){item.m_lID=q.getIntField("lID");item.m_Desc=q.getStringField("mText");}
struct CGetSetOptions {static inline bool m_maintainSearchView=false;};
struct CSpecialPasteOptions {};
int focus=9;
int GetFocus(){return focus;}
int modalResult=IDOK,targetGroup=8;
std::function<void()> dialogSave;
struct CDimWnd {template<class T>explicit CDimWnd(T*){}};
struct CCopyProperties {
    int m_lGroupChangedTo=-1;
    template<class T>CCopyProperties(int,T*){}
    INT_PTR DoModal(){if(modalResult==IDOK&&dialogSave)dialogSave();return modalResult;}
};
struct CMoveToGroupDlg {INT_PTR DoModal(){return modalResult;}int GetSelectedGroup(){return targetGroup;}};
struct CQPasteWnd {
    struct {int m_sect=0;}m_CritSection;
    struct Header {
        std::vector<int> selected;
        int caret=0;
        void GetSelectionItemData(ARRAY& ids){ids.values=selected;}
        int GetCaret(){return caret;}
        int GetSafeHwnd(){return 9;}
        void RefreshVisibleRows(){}
        void RedrawWindow(){}
        void SetFocus(){}
    }m_lstHeader;
    struct {int requests=0;void FireLoadAccelerators(){++requests;}}m_extraDataThread;
    struct {CString text="needle";void GetWindowText(CString& out){out=text;}}m_search;
    bool m_bHideWnd=true;
    CString m_strSearch="needle";
    int m_pendingFocusId=-1, parent=7,queries=0;
    std::vector<CMainTable> m_listItems;
    std::vector<int> members,restoreRequested;
    void RemoveFromImageRtfCache(int,int=-1){}
    void OpenID(int,CSpecialPasteOptions&){}
    void SelectIds(ARRAY& ids){restoreRequested=ids.values;}
    // Real SQLite boundary: a refresh must re-evaluate membership and count.
    void FillList(const CString& search="") {
        ++queries;m_strSearch=search;members.clear();m_listItems.clear();
        auto statement=theApp.m_db.execQuery("SELECT * FROM Main WHERE lParentID="+std::to_string(parent)+" ORDER BY clipOrder DESC,lID DESC");
        while(!statement.eof()) {
            auto text=statement.getStringField("mText");
            if(search.empty()||text.find(search)!=CString::npos) {
                members.push_back(statement.getIntField("lID"));
                CMainTable item;FillMainTable(item,statement);m_listItems.push_back(item);
            }
            statement.nextRow();
        }
    }
    bool ShowProperties(int,int);
    bool DoActionMoveClipToGroup();
    LRESULT OnReloadClipInUI(WPARAM,LPARAM);
    void SortListItems();
};
'''

TESTS = r'''
void Require(bool pass,const char* why){if(!pass)throw std::runtime_error(why);}
void Reset(){
 theApp.m_db.execDML("DROP TABLE IF EXISTS Main; CREATE TABLE Main(lID INTEGER PRIMARY KEY,mText TEXT,lParentID INTEGER,clipOrder REAL); INSERT INTO Main VALUES(1,'needle one',7,3),(2,'needle two',7,2),(3,'outside',7,1),(4,'needle other group',8,4)");
 modalResult=IDOK;targetGroup=8;dialogSave={};CGetSetOptions::m_maintainSearchView=false;focus=9;
}
void PropertiesMembership(){
 Reset();CQPasteWnd pane;pane.FillList("needle");pane.m_lstHeader.selected={1};
 dialogSave=[] {theApp.m_db.execDML("UPDATE Main SET lParentID=8 WHERE lID=1");};
 Require(pane.ShowProperties(1,0),"properties action succeeds");
 Require(pane.members==std::vector<int>{2},"properties changing parent must remove row from source group and update count");
 Require(pane.m_search.text=="needle"&&pane.m_strSearch=="needle","properties must retain visible search predicate");
 Require(pane.restoreRequested==std::vector<int>{1},"properties recovery uses saved ID, not stale index");
}
void PropertiesSearch(){
 Reset();CQPasteWnd pane;pane.FillList("needle");
 dialogSave=[] {theApp.m_db.execDML("UPDATE Main SET mText='no longer a match' WHERE lID=1");};
 pane.ShowProperties(1,0);
 Require(pane.members==std::vector<int>{2},"properties description editing must re-evaluate search membership");
}
void PropertiesCancel(){
 Reset();CQPasteWnd pane;pane.FillList("needle");int before=pane.queries;modalResult=IDCANCEL;
 pane.ShowProperties(1,0);
 Require(pane.queries==before,"cancelled properties must not start a new query");
 Require(pane.m_bHideWnd,"properties restores hide state after dialog");
}
void MenuMove(){
 Reset();CQPasteWnd pane;pane.FillList("needle");pane.m_lstHeader.selected={1};
 Require(pane.DoActionMoveClipToGroup(),"focused menu move succeeds");
 Require(pane.members==std::vector<int>{2},"menu move must preserve search, not expose nonmatching remaining rows");
 Require(pane.m_strSearch==pane.m_search.text,"menu move's internal and visible search must agree");
}
void ExternalEdit(){
 Reset();CQPasteWnd pane;pane.FillList("needle");pane.m_lstHeader.selected={2};
 theApp.m_db.execDML("UPDATE Main SET mText='outside' WHERE lID=1");
 Require(pane.OnReloadClipInUI(1,UPDATE_CLIP_DESCRIPTION),"external content edit handled");
 Require(pane.members==std::vector<int>{2},"external edit leaving search removes membership/count");
 theApp.m_db.execDML("UPDATE Main SET mText='needle newly matched' WHERE lID=3");
 Require(pane.OnReloadClipInUI(3,UPDATE_CLIP_DESCRIPTION),"previously absent content edit handled");
 Require(pane.members==std::vector<int>({2,3}),"external edit entering search inserts membership/count");
 Require(pane.restoreRequested==std::vector<int>{2},"external edit preserves selection identity");
}
void PreservePasteView(){
 Reset();CQPasteWnd pane;pane.FillList("needle");CGetSetOptions::m_maintainSearchView=true;
 int before=pane.queries;theApp.m_db.execDML("UPDATE Main SET clipOrder=5 WHERE lID=2");
 pane.OnReloadClipInUI(2,UPDATE_AFTER_PASTE_SELECT_CLIP);
 Require(pane.queries==before&&pane.members==std::vector<int>({1,2}),"maintain-search paste must retain ordered view");
 // Content invalidation must still win when maintain-search is enabled.
 theApp.m_db.execDML("UPDATE Main SET mText='outside' WHERE lID=1");
 pane.OnReloadClipInUI(1,UPDATE_CLIP_DESCRIPTION);
 Require(pane.members==std::vector<int>{2},"maintain-search cannot suppress content membership invalidation");
}
int main(int argc,char** argv){
 Require(argc==2,"one scenario required");std::string name=argv[1];
 if(name=="properties-parent")PropertiesMembership();
 else if(name=="properties-search")PropertiesSearch();
 else if(name=="properties-cancel")PropertiesCancel();
 else if(name=="menu-move")MenuMove();
 else if(name=="external-edit")ExternalEdit();
 else if(name=="preserve-paste-view")PreservePasteView();
 else throw std::runtime_error("unknown scenario");
}
'''



def batch_identity_program(source_root):
    # Execute real Ctrl+A, virtual identity and batch extraction production paths.
    control = (source_root / "src/QListCtrl.cpp").read_text(encoding="utf-8")
    pane = (source_root / "src/QPasteWnd.cpp").read_text(encoding="utf-8")
    start = control.index("\tcase 'A': // Ctrl-A = Select All")
    end = control.index("\n\tcase VK_HOME:", start)
    select_all = "bool CQListCtrl::SelectAllKey() { switch('A') {\n" + control[start:end] + "\n} return false; }"
    start = pane.index("\tif (pItem->mask & LVIF_PARAM)")
    end = pane.index("\n\tif (pItem->mask & LVIF_CF_DIB", start)
    get_identity = "void CQPasteWnd::GetIdentity(LVITEM* pItem) {\n" + pane[start:end] + "\n}"
    adapters = r'''
#include <algorithm>
#include <cstdint>
#include <stdexcept>
#include <vector>
using INT_PTR = intptr_t;
using DWORD_PTR = uintptr_t;
using POSITION = unsigned long;
constexpr int LVIF_PARAM=1;
constexpr bool CONTROL_PRESSED=true, TRUE=true;
namespace ATL {struct CCritSecLock {explicit CCritSecLock(int&) {}};}
struct ARRAY {std::vector<int> values;void RemoveAll(){values.clear();}void Add(int id){values.push_back(id);}};
struct CMainTable {int m_lID=-1;};
struct LVITEM {int mask=LVIF_PARAM,iSubItem=0,iItem=0;intptr_t lParam=-1;};
struct CQPasteWnd {
 struct {int m_sect=0;}m_CritSection;
 bool m_orderedIdsReady=true;
 std::vector<int> m_orderedIds;
 std::vector<CMainTable> m_listItems;
 void GetIdentity(LVITEM*);
};
struct CQListCtrl {
 CQPasteWnd& pane;std::vector<int> selected;int count=120;
 explicit CQListCtrl(CQPasteWnd& p):pane(p){}
 int GetItemCount(){return count;}
 void SetSelection(int row){selected.push_back(row);}
 POSITION GetFirstSelectedItemPosition(){return selected.empty()?0:1;}
 int GetNextSelectedItem(POSITION& position){int row=selected.at(position-1);position=position<selected.size()?position+1:0;return row;}
 DWORD_PTR GetItemData(int row){LVITEM item;item.iItem=row;pane.GetIdentity(&item);return static_cast<DWORD_PTR>(item.lParam);}
 bool SelectAllKey();
 void GetSelectionItemData(ARRAY&);
};
'''
    tests = r'''
int main(){
 CQPasteWnd pane;pane.m_listItems.resize(120);
 for(int i=0;i<120;++i){pane.m_orderedIds.push_back(120-i);if(i<12||i>=108)pane.m_listItems[i].m_lID=120-i;}
 if(pane.m_listItems[50].m_lID!=-1)throw std::runtime_error("fixture must retain unloaded holes");
 CQListCtrl list(pane);if(!list.SelectAllKey())throw std::runtime_error("Ctrl+A must be handled");
 ARRAY targets;list.GetSelectionItemData(targets);
 if(targets.values!=pane.m_orderedIds)throw std::runtime_error("immediate Ctrl+A batch targets must equal all snapshot IDs despite sparse content cache");
 if(std::any_of(targets.values.begin(),targets.values.end(),[](int id){return id<=0;}))throw std::runtime_error("batch targets cannot contain placeholder IDs");
 LVITEM invalid;invalid.iItem=120;pane.GetIdentity(&invalid);
 if(invalid.lParam!=-1)throw std::runtime_error("out-of-range virtual item must not resolve identity");
}
'''
    return adapters + get_identity + select_all + definition(control, "void CQListCtrl::GetSelectionItemData(") + tests


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", type=Path, default=ROOT)
    args = parser.parse_args()
    text = (args.source_root / "src/QPasteWnd.cpp").read_text(encoding="utf-8")
    methods = "\n".join(definition(text, name) for name in (
        "bool CQPasteWnd::ShowProperties(",
        "bool CQPasteWnd::DoActionMoveClipToGroup(",
        "LRESULT CQPasteWnd::OnReloadClipInUI(",
        "void CQPasteWnd::SortListItems(",
    ))
    with tempfile.TemporaryDirectory(prefix="ditto-sort-refresh-") as temporary:
        source = Path(temporary) / "refresh.cpp"
        binary = Path(temporary) / "refresh"
        source.write_text(ADAPTERS + methods + TESTS)
        library = ctypes.util.find_library("sqlite3")
        if not library:
            raise RuntimeError("SQLite runtime library not found")
        subprocess.run(["g++", "-std=c++17", "-Wall", "-Wextra", "-I", str(ROOT / "src"),
                        str(source), "-o", str(binary), "-l:" + library], check=True)
        failed = []
        for scenario in ("properties-parent", "properties-search", "properties-cancel",
                         "menu-move", "external-edit", "preserve-paste-view"):
            result = subprocess.run([str(binary), scenario], capture_output=True, text=True)
            if result.returncode:
                failed.append(scenario)
                print(f"FAIL {scenario}: {result.stderr.strip()}")
            else:
                print(f"PASS {scenario}")
        if failed:
            raise AssertionError("Refresh integration failures: " + ", ".join(failed))
        source.write_text(batch_identity_program(args.source_root))
        subprocess.run(["g++", "-std=c++17", "-Wall", "-Wextra", str(source), "-o", str(binary)], check=True)
        subprocess.run([str(binary)], check=True)
        print("PASS sparse-Ctrl+A-immediate-batch-identities")
    print("production refresh-action/SQLite membership and batch identity integration: 7 scenarios passed")


if __name__ == "__main__":
    main()
