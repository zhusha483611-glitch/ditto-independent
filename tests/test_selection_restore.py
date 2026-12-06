#!/usr/bin/env python3
"""Exercise actual delayed selection helpers with authoritative ordered snapshots.

Only list controls, page scheduling and CString/SQLite wrappers are adapters.
Pages arrive deterministically, without sleeps or Windows message-loop claims.
"""
from pathlib import Path
import ctypes.util
import subprocess
import tempfile

from test_clip_order_behavior import PRELUDE, definition

ROOT = Path(__file__).resolve().parents[1]

ADAPTERS = r'''
#include "ListQueryBuilder.h"
#include <map>
using INT_PTR=long;
using LPCTSTR=const wchar_t*;
using std::min;
using std::max;
struct ARRAY {
    std::vector<int> values;
    int GetCount() const {return static_cast<int>(values.size());}
    int operator[](int index) const {return values[index];}
    void Add(int id) {values.push_back(id);}
    void Copy(const ARRAY& other) {values=other.values;}
    void SortAscending() {std::sort(values.begin(),values.end());}
    bool Find(int id) const {return std::find(values.begin(),values.end(),id)!=values.end();}
    void RemoveAll() {values.clear();}
};
std::function<void()> duringDelete;
struct CClipIDs : ARRAY {
    bool DeleteIDs(bool,Database& db) {
        if(duringDelete) {auto fn=duringDelete;duringDelete={};fn();}
        for(int id:values)db.execDML(StrF("DELETE FROM Main WHERE lID=%d",id));
        return true;
    }
};
int CClip::m_LastAddedCRC=1;
namespace CHotKey {constexpr int PASTE_OPEN_CLIP=0;}
struct Hotkeys {void Remove(int,int){}}g_HotKeys;
#define FALSE 0
struct CPoint {int x,y;CPoint(int a,int b):x(a),y(b){}};
struct CMainTable {int m_lID=-1;};
namespace ATL {struct CCritSecLock {explicit CCritSecLock(int&) {}};}
struct CQPasteWnd {
    struct Lock {int m_sect=0;}m_CritSection;
    struct Header {
        int count=120,top=0,caret=-1,selectionMark=-1;
        std::vector<int> selected;
        int GetCountPerPage() const {return 10;}
        int GetTopIndex() const {return top;}
        bool IsToolTipWindowVisible() const {return false;}
        void ShowFullDescription(bool,bool) {}
        int GetItemCount() const {return count;}
        void SetListPos(int row) {selected={row};caret=row;selectionMark=row;}
        void SetSelection(int row) {selected.push_back(row);}
        int GetCaret() const {return caret;}
        void SetCaret(int row,bool focus=true) {if(focus)caret=row;else if(caret==row)caret=-1;}
        void SetSelectionMark(int row) {selectionMark=row;}
    }m_lstHeader;
    struct Thread {
        int fired=0,accelerators=0,resumes=0;
        void FireLoadItems(bool) {++fired;}
        void CancelSearch() {}
        void FireLoadAccelerators() {++accelerators;}
        void ResumeSearch(unsigned long,bool) {++resumes;}
    }m_thread,m_extraDataThread;
    struct Search {void GetWindowText(CString& out){out="";}}m_search;
    bool m_bStopQuery=false,m_queryCountReady=true;
    std::vector<int> m_orderedIds;
    std::map<int,int> m_orderedIdPositions;
    bool m_orderedIdsReady=false;
    CQPasteWnd() {Snapshot();}
    void Snapshot() {
        m_orderedIds.clear();m_orderedIdPositions.clear();
        const bool group=!m_bShowStarredClips && theApp.m_GroupID>=0;
        auto sql="SELECT Main.lID FROM Main WHERE "+m_activeListFilter.value+" ORDER BY ";
        auto sort=group ? ListQuery::GroupSortSql() : ListQuery::MainSortSql();
        sql+=std::string(sort.begin(),sort.end());
        auto q=theApp.m_db.execQuery(sql.c_str());
        while(!q.eof()) {int id=q.getIntField("lID");m_orderedIdPositions[id]=m_orderedIds.size();m_orderedIds.push_back(id);q.nextRow();}
        m_orderedIdsReady=true;
    }
    unsigned long m_queryGeneration=1;
    int removedCaches=0;
    void RemoveFromImageRtfCache(int,int){++removedCaches;}
    void UpdateStatus() {}
    void MoveControls() {}
    void FillList(const CString&) {
        ++m_queryGeneration;m_bStopQuery=false;m_queryCountReady=false;
        m_orderedIds.clear();m_orderedIdPositions.clear();m_orderedIdsReady=false;
        m_listItems.clear();m_loadItems.clear();m_loadItems.push_back(CPoint(-1,12));
        m_pendingSelectionIds.RemoveAll();m_pendingFocusId=-1;m_preserveSelection=false;m_lstHeader.count=0;
    }
    bool DeleteClips(CClipIDs&,ARRAY&);
    void ResumeRetainedView();
    bool m_bShowStarredClips=false,m_preserveSelection=false;
    int m_pendingFocusId=-1;
    CString m_activeListFilter="1";
    ARRAY m_pendingSelectionIds;
    std::vector<CMainTable> m_listItems;
    std::vector<CPoint> m_loadItems;
    bool SelectIds(ARRAY& ids);
    bool RestorePendingSelection();
    void UserInput(bool);
    void SortListItems();
};
'''

TESTS = r'''
void Check(bool condition,const char* label) {if(!condition)throw std::runtime_error(label);}
void Seed() {
    theApp.m_db.execDML("CREATE TABLE Main(lID INTEGER PRIMARY KEY,lParentID INTEGER,bIsGroup INTEGER,clipOrder REAL,clipGroupOrder REAL,stickyClipOrder REAL,stickyClipGroupOrder REAL)");
    for(int id=1;id<=120;++id)theApp.m_db.execDML(StrF("INSERT INTO Main VALUES(%d,-1,0,%d,%d,-2147483647,-2147483647)",id,121-id,id));
}
void Load(CQPasteWnd& w,int start,int end) {
    w.m_listItems.resize(120);
    for(int row=start;row<end;++row)w.m_listItems[row].m_lID=row+1;
}
std::vector<int> SelectedIds(const CQPasteWnd& w) {
    std::vector<int> ids;for(int row:w.m_lstHeader.selected)ids.push_back(w.m_listItems[row].m_lID);return ids;
}
void TestHideResumePages() {
    CQPasteWnd w;Load(w,0,1);w.m_lstHeader.count=0;
    w.m_bStopQuery=true;w.m_queryCountReady=false;
    w.m_pendingSelectionIds.values={1,51,102};w.m_preserveSelection=true;
    w.ResumeRetainedView();
    Check(!w.m_bStopQuery && w.m_thread.resumes==1,"retained query resumed");
    Check(w.m_loadItems.size()==3,"partial first page plus two selected pages requeued");
    Check(w.m_loadItems[0].x==-1,"first page completion notification will be regenerated");
    Check(w.m_pendingSelectionIds.GetCount()==3,"selected identities retained across hidden cancellation");
    w=CQPasteWnd{};w.m_listItems.resize(120);w.m_lstHeader.top=48;
    w.m_bStopQuery=true;w.m_queryCountReady=true;w.ResumeRetainedView();
    Check(w.m_loadItems.size()==1 && w.m_loadItems[0].x==48,"retained deep visible page requeued");
}
void TestDeleteInvalidatesPages() {
    CQPasteWnd w;Load(w,0,12);w.m_loadItems.push_back(CPoint(12,24));
    const auto oldGeneration=w.m_queryGeneration;
    CClipIDs ids;ids.values={1};ARRAY indexes;indexes.values={0};
    duringDelete=[&] {
        Check(w.m_bStopQuery && w.m_queryGeneration!=oldGeneration,"old page commits rejected before DB deletion");
        Check(w.m_loadItems.empty(),"old OFFSET requests discarded before deletion");
    };
    Check(w.DeleteClips(ids,indexes),"delete succeeded");
    Check(!w.m_orderedIdsReady,"delete replacement snapshot is asynchronous");
    Check(w.m_pendingSelectionIds.values==std::vector<int>({2}),"next row restored by actual post-delete identity");
    Check(w.m_listItems.empty() && w.m_loadItems[0].x==-1,"no locally shifted cache survives deletion");
    // Deleting the last two rows keeps the preceding row even when unloaded.
    w=CQPasteWnd{};ids.values={119,120};indexes.values={117,118};
    Check(w.DeleteClips(ids,indexes),"last rows deleted");
    Check(w.m_pendingSelectionIds.values==std::vector<int>({118}),"unloaded last survivor selected by ID");
    theApp.m_db.execDML("DELETE FROM Main");
}
void TestSeveralPages() {
    CQPasteWnd w;Load(w,0,12);ARRAY ids;ids.values={102,1,51};
    Check(w.SelectIds(ids),"existing targets accepted");
    Check(w.m_thread.fired==1,"all missing target pages scheduled in one wakeup");
    Check(w.m_loadItems.size()==2,"only unloaded target pages queued");
    Check(SelectedIds(w)==std::vector<int>({1}),"only loaded requested identity selected");
    Check(w.m_pendingSelectionIds.GetCount()==3,"pending identities retained until all pages arrive");
    Load(w,48,60);Check(w.RestorePendingSelection(),"pending protocol suppresses automatic count selection");
    Check(SelectedIds(w)==std::vector<int>({1,51}),"second page adds correct target identity");
    Load(w,96,108);w.RestorePendingSelection();
    Check(SelectedIds(w)==std::vector<int>({1,51,102}),"all three page identities restored");
    Check(w.m_pendingSelectionIds.GetCount()==0,"completed pending request consumed");
    Check(theApp.m_FocusID==1,"focus follows first target in actual row order");
    w.m_lstHeader.selected={9};w.RestorePendingSelection();
    Check(SelectedIds(w)==std::vector<int>({10}),"late row notification does not replay completed selection");
}
void TestFocusedIdentity() {
    CQPasteWnd w;Load(w,0,120);
    w.m_lstHeader.selected={0,50,101};w.m_lstHeader.caret=101;
    w.SortListItems();
    Check(w.m_pendingFocusId==102,"sort captures later focused identity before clearing cache");
    ARRAY ids;ids.values={1,51,102};w.SelectIds(ids);
    w.Snapshot();w.SelectIds(ids);w.m_lstHeader.count=120;Load(w,0,12);w.RestorePendingSelection();
    Check(w.m_pendingFocusId==102,"focused identity retained until late page arrives");
    Load(w,96,108);w.RestorePendingSelection();
    Check(w.m_lstHeader.caret==101 && w.m_lstHeader.selectionMark==101 && theApp.m_FocusID==102,
          "focused later selected identity restored independently of first selection");
    Load(w,48,60);w.RestorePendingSelection();
    Check(SelectedIds(w)==std::vector<int>({1,51,102}) && w.m_lstHeader.caret==101,
          "later page completion keeps full selection and original caret");
    Check(w.m_pendingFocusId==-1,"completed focus request consumed");
    w.m_lstHeader.caret=50;w.RestorePendingSelection();
    Check(w.m_lstHeader.caret==50,"late message does not replay completed focus");
    w.m_pendingFocusId=102;w.m_activeListFilter="Main.lID < 5";w.Snapshot();
    ids.values={1,102};w.SelectIds(ids);
    Check(w.m_lstHeader.caret==0 && w.m_pendingFocusId==-1,
          "filtered-out focus falls back to surviving selection");
}
void TestFilteredAndStarredDomains() {
    CQPasteWnd w;Load(w,0,12);w.m_activeListFilter="Main.lID < 5";w.Snapshot();
    ARRAY ids;ids.values={51,999};Check(!w.SelectIds(ids),"missing and filtered-out IDs rejected");
    Check(w.m_pendingSelectionIds.GetCount()==0 && w.m_loadItems.empty(),"excluded targets queue no pages");
    Check(w.m_lstHeader.selected==std::vector<int>({0}),"all excluded targets fall back to first result");
    w=CQPasteWnd{};w.m_listItems.resize(120);w.m_listItems[119].m_lID=1;
    theApp.m_GroupID=10;theApp.m_db.execDML("UPDATE Main SET lParentID=10");
    w.m_activeListFilter="Main.lParentID=10";w.Snapshot();ids.values={1};w.SelectIds(ids);
    Check(w.m_loadItems.empty() && SelectedIds(w)==std::vector<int>({1}),"group position uses group order");
    w=CQPasteWnd{};Load(w,0,12);w.m_bShowStarredClips=true;w.Snapshot();ids.values={1};w.SelectIds(ids);
    Check(w.m_loadItems.empty() && SelectedIds(w)==std::vector<int>({1}),"starred uses global order despite retained group ID");
}
void TestSparseSnapshotAndAsyncRestore() {
    CQPasteWnd w;Load(w,0,12);Load(w,108,120);
    Check(w.m_listItems[50].m_lID==-1,"display cache deliberately sparse");
    Check(w.m_orderedIds.size()==120 && w.m_orderedIds[50]==51,"all snapshot identities known independently of content");
    // Updating the live rank must not reorder a retained snapshot.
    theApp.m_db.execDML("UPDATE Main SET clipOrder=999 WHERE lID=102");
    ARRAY ids;ids.values={102};w.SelectIds(ids);
    Check(w.m_loadItems.size()==1 && w.m_loadItems[0].x==96,"retained snapshot rank, not live COUNT rank");
    theApp.m_db.execDML("UPDATE Main SET clipOrder=19 WHERE lID=102");
    w.FillList("");ids.values={1,51,102};
    Check(w.SelectIds(ids) && w.m_pendingSelectionIds.GetCount()==3,"targets retained before snapshot is ready");
    Check(w.m_thread.fired==1,"waiting for snapshot schedules no speculative rank pages");
    w.Snapshot();w.SelectIds(ids);
    Check(w.m_loadItems.size()==3,"one snapshot resolves all pending target positions");
}
void TestExplicitInputCancelsRestore() {
    CQPasteWnd w;Load(w,0,12);ARRAY ids;ids.values={1,51};w.SelectIds(ids);
    Check(w.m_pendingSelectionIds.GetCount()==2,"pending selection exists before user input");
    w.UserInput(true);w.m_lstHeader.selected={9};w.m_lstHeader.caret=9;
    Load(w,48,60);w.RestorePendingSelection();
    Check(w.m_pendingSelectionIds.GetCount()==0 && w.m_pendingFocusId==-1,"real input cancels pending IDs and focus");
    Check(SelectedIds(w)==std::vector<int>({10}) && w.m_lstHeader.caret==9,"late page cannot steal explicit user selection");
}
int main() {try {Seed();TestExplicitInputCancelsRestore();TestSparseSnapshotAndAsyncRestore();TestHideResumePages();TestSeveralPages();TestFocusedIdentity();TestFilteredAndStarredDomains();
    theApp.m_GroupID=-1;theApp.m_db.execDML("UPDATE Main SET lParentID=-1");TestDeleteInvalidatesPages();}
    catch(const std::exception& e) {std::cerr<<"FAIL "<<e.what()<<'\n';return 1;}
    std::cout<<"production selection, hide/resume and deletion checks passed (page scheduling, IDs, filters, stale generations)\n";
}
'''


def main():
    prelude = '#include <functional>\n' + PRELUDE.replace('struct App { Database m_db; } theApp;',
                              'struct App { Database m_db; int m_GroupID=-1,m_FocusID=-1; } theApp;')
    prelude = prelude.replace('int m_LastAddedCRC = 0, m_lastAddedID = 0;', 'static int m_LastAddedCRC; int m_lastAddedID = 0;')
    prelude = prelude.replace('    long long lastRowId()', '    int execScalar(const char* sql) {auto q=execQuery(sql);return sqlite3_column_int(q.statement.get(),0); }\n    long long lastRowId()')
    prelude = prelude.replace('    std::string value;', '    std::string value;\n    mutable std::wstring wide;')
    prelude = prelude.replace('    CString() = default;', '''    CString() = default;
    CString(const wchar_t* text) { while(*text) value += static_cast<char>(*text++); }
    operator const wchar_t*() const {wide.assign(value.begin(),value.end());return wide.c_str();}''')
    cpp = (ROOT / 'src/QPasteWnd.cpp').read_text()
    # Compile the actual retained-view scheduling block; all window decoration
    # around it belongs to MFC and has no bearing on the canceled page protocol.
    show = definition(cpp.replace('BOOL CQPasteWnd::ShowQPasteWindow', 'bool CQPasteWnd::ShowQPasteWindow'), 'CQPasteWnd::ShowQPasteWindow')
    resume = show[show.index('ARRAY pendingSelection;'):show.index('\n\t\tMoveControls();')]
    resume = 'void CQPasteWnd::ResumeRetainedView() {\n' + resume + '\n}'
    deletion = definition(cpp, 'CQPasteWnd::DeleteClips')
    translate = cpp[cpp.index('BOOL CQPasteWnd::PreTranslateMessage('):]
    block = translate[translate.index('// Explicit user input wins'):translate.index('\n\t}',translate.index('// Explicit user input wins'))]
    user_input = 'void CQPasteWnd::UserInput(bool explicitInput) { if(explicitInput) {\n' + block + '\n} }' 
    program = (prelude + ADAPTERS + definition(cpp, 'CQPasteWnd::SortListItems') + definition(cpp, 'CQPasteWnd::SelectIds') +
               definition(cpp, 'CQPasteWnd::RestorePendingSelection') + deletion + resume + user_input + TESTS)
    library = ctypes.util.find_library('sqlite3')
    if not library:
        raise RuntimeError('SQLite shared library unavailable')
    with tempfile.TemporaryDirectory(prefix='ditto-selection-') as temp:
        source,binary=Path(temp)/'selection.cpp',Path(temp)/'selection'
        source.write_text(program)
        subprocess.run(['g++','-std=c++17','-Wall','-Wextra','-Werror','-pedantic','-I',str(ROOT/'src'),str(source),'-l:'+library,'-o',str(binary)],check=True)
        subprocess.run([str(binary)],check=True)


if __name__ == '__main__':
    main()
