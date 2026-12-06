#!/usr/bin/env python3
"""Run production worker methods against SQLite with deterministic query barriers.

MFC/message boundaries are substitutes; Windows UI integration remains required.
DITTO_WORKER_SOURCE permits proving regressions against a saved worktree baseline.
"""
from pathlib import Path
import os
import ctypes.util
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def method(source, name):
    start = source.index(name)
    brace = source.index("{", start)
    depth = 1
    end = brace + 1
    while depth:
        depth += (source[end] == "{") - (source[end] == "}")
        end += 1
    return source[start:end]


worker = Path(os.environ.get("DITTO_WORKER_SOURCE", ROOT / "src/QPasteWndThread.cpp")).read_text(encoding="utf-8")
ui = (ROOT / "src/QPasteWnd.cpp").read_text(encoding="utf-8")
thread_header = (ROOT / "src/QPasteWndThread.h").read_text(encoding="utf-8")
assert "std::atomic<ULONG_PTR> m_cancelEpoch" in thread_header
assert "CString m_dbPath" in thread_header
names = ["void CQPasteWndThread::SetSearchSql(", "void CQPasteWndThread::ResumeSearch(",
         "void CQPasteWndThread::OnSetListCount(", "void CQPasteWndThread::OnLoadItems("]
if "bool CQPasteWndThread::EnsureOrderedIds(" in worker:
    names.insert(2, "bool CQPasteWndThread::EnsureOrderedIds(")
helper = worker[worker.index("namespace\n{"):worker.index("bool CQPasteWndThread::EnsureOrderedIds(")] if "bool CQPasteWndThread::EnsureOrderedIds(" in worker else ""
methods = helper + "\n\n".join(method(worker, name) for name in names)
wrapper = (ROOT / "src/sqlite/CppSQLite3.cpp").read_text()
methods = method(wrapper, "void CppSQLite3DB::openReadOnly(") + "\n" + methods
methods = methods.replace("readDb.openReadOnly(dbPath);", "readDb.openReadOnly(dbPath.c_str());")
methods += "\n" + method(ui, "LRESULT CQPasteWnd::OnRefeshRow(")
methods += "\n" + method(ui, "LRESULT CQPasteWnd::OnRefreshExtraDataRow(")

preamble = r'''
#include <algorithm>
#include <cassert>
#include <cstdarg>
#include <cstdint>
#include <cwchar>
#include <functional>
#include <list>
#include <map>
#include <memory>
#include <mutex>
#include <stdexcept>
#include <string>
#include <vector>
#include "sqlite/sqlite3mc_amalgamation.h"
#include <atomic>
#include <cstdio>
#include <thread>
#include <chrono>
using CString = std::wstring;
struct CStringA : std::string { using std::string::string; CStringA(std::string value):std::string(value) {} operator const char*() const { return c_str(); } };
using TCHAR = wchar_t;
const bool DONT_DELETE_MSG=false;
#define SQLITE3_ERRMSG(db) const TCHAR* szError=L"sqlite error"
CString fixturePath;
CString GetDBName() { return fixturePath; }
struct CTextConvert { static std::string UnicodeToUTF8(const wchar_t* p) { std::wstring s=p;return {s.begin(),s.end()}; } };
using ULONG_PTR = uintptr_t;
using WPARAM = uintptr_t;
using LPARAM = intptr_t;
using LRESULT = intptr_t;
#define _T(x) L##x
#define TRUE 1
#define FALSE 0
#define NM_SET_LIST_COUNT 1
#define NM_REFRESH_ROW 2
#define NM_REFRESH_ROW_EXTRA_DATA 3
using std::max;
using std::min;
struct CCriticalSection { std::recursive_mutex m_sect; };
namespace ATL {
struct CCritSecLock {
    std::unique_lock<std::recursive_mutex> lock;
    explicit CCritSecLock(std::recursive_mutex& mutex) : lock(mutex) {}
};
}
struct Event { bool signaled = false; };
using HANDLE = Event*;
struct CEvent {
    Event event;
    CEvent(bool signaled, bool, const wchar_t*, void*) { event.signaled = signaled; }
    operator HANDLE() { return &event; }
};
void SetEvent(HANDLE e) { e->signaled = true; }
void ResetEvent(HANDLE e) { e->signaled = false; }
int WaitForSingleObject(HANDLE, int) { return 0; }
CString StrF(const wchar_t* format, ...) {
    wchar_t text[256];
    va_list args;
    va_start(args, format);
    vswprintf(text, 256, format, args);
    va_end(args);
    return text;
}
void Log(const CString&) {}
void Sleep(int ms) { std::this_thread::sleep_for(std::chrono::milliseconds(ms)); }
struct CPoint { int x = 0, y = 0; CPoint() = default; CPoint(int a, int b) : x(a), y(b) {} };
struct CMainTable { int m_lID = -1; };
struct CppSQLite3Exception {
    CppSQLite3Exception()=default;
    CppSQLite3Exception(int,wchar_t*,bool) {}
    int errorCode() { return 1; }
    const wchar_t* errorMessage() { return L"fixture error"; }
};
#define CATCH_SQLITE_EXCEPTION catch (CppSQLite3Exception&) {}
std::string Narrow(const CString& value) { return {value.begin(),value.end()}; }
struct CppSQLite3Query {
    std::shared_ptr<sqlite3_stmt> stmt;
    int result = SQLITE_DONE;
    explicit CppSQLite3Query(sqlite3_stmt* value) : stmt(value, sqlite3_finalize) { nextRow(); }
    bool eof() const { return result == SQLITE_DONE; }
    void nextRow() {
        result=sqlite3_step(stmt.get());
        if (result != SQLITE_ROW && result != SQLITE_DONE) throw CppSQLite3Exception{};
    }
    int getIntField(const wchar_t* name) {
        std::string column=Narrow(name);
        for (int i=0;i<sqlite3_column_count(stmt.get());++i)
            if (column==sqlite3_column_name(stmt.get(),i)) return sqlite3_column_int(stmt.get(),i);
        throw CppSQLite3Exception{};
    }
};
struct Message { int type; WPARAM w; LPARAM l; };
std::vector<Message> messages;
void PostMessage(int, int type, WPARAM w, LPARAM l) { messages.push_back({type,w,l}); }
struct CppSQLite3DB {
    union { sqlite3* db=nullptr; sqlite3* mpDB; };
    std::recursive_mutex mutex;
    inline static std::function<void()> beforeQuery, beforeCount, beforeStep;
    inline static bool failQuery=false;
    inline static int queries=0;
    CString m_dbFile;
    void ConfigureConnection() {}
    void openReadOnly(const TCHAR*);
    void SetBusyHandler(int (*callback)(void*,int),void* context) { sqlite3_busy_handler(db,callback,context); }
    void SetProgressHandler(int (*callback)(void*),void* context) { sqlite3_progress_handler(db,1000,callback,context); }
    struct ScopedLock {
        std::unique_lock<std::recursive_mutex> lock;
        explicit ScopedLock(CppSQLite3DB& owner):lock(owner.mutex) {}
    };
    CppSQLite3DB()=default;
    void open(const char* path) { assert(sqlite3_open(path,&db)==SQLITE_OK); }
    ~CppSQLite3DB() { sqlite3_close(db); }
    void execDML(const char* sql) {
        if (sqlite3_exec(db,sql,nullptr,nullptr,nullptr)!=SQLITE_OK) throw CppSQLite3Exception{};
    }
    CppSQLite3Query execQuery(const CString& sql) {
        ++queries;
        if (beforeQuery) { auto fn=beforeQuery; beforeQuery={}; fn(); }
        if (failQuery) throw CppSQLite3Exception{};
        sqlite3_stmt* stmt=nullptr;
        if (sqlite3_prepare_v2(db,Narrow(sql).c_str(),-1,&stmt,nullptr)!=SQLITE_OK) throw CppSQLite3Exception{};
        if (beforeStep) { auto fn=beforeStep;beforeStep={};fn(); }
        return CppSQLite3Query(stmt);
    }
    long execScalar(const CString& sql) {
        if (beforeCount) { auto fn=beforeCount; beforeCount={}; fn(); }
        sqlite3_stmt* stmt=nullptr;
        if (sqlite3_prepare_v2(db,Narrow(sql).c_str(),-1,&stmt,nullptr)!=SQLITE_OK) throw CppSQLite3Exception{};
        assert(sqlite3_step(stmt)==SQLITE_ROW);
        long n=sqlite3_column_int(stmt,0);sqlite3_finalize(stmt);return n;
    }
};
struct App { CppSQLite3DB m_db; } theApp;
struct ARRAY {};
struct ListCtrl {
    int count=0, refreshes=0;
    int GetTopIndex() { return 0; }
    int GetCountPerPage() { return 12; }
    int GetItemCount() { return count; }
    void SetItemCountEx(int n, int) { count=n; }
    void Invalidate() {}
    void RedrawWindow() {}
    void RefreshVisibleRows() {}
    void RefreshRow(int) { ++refreshes; }
    void PostEventLoadedCheckDescription(int) {}
    void GetSelectionItemData(ARRAY&) {}
};
struct CQPasteWnd;
struct CQPasteWndThread {
    Event event;
    HANDLE m_SearchingEvent=&event;
    CString m_sql,m_countSql,m_pendingCountSql,m_dbPath;
    std::atomic<ULONG_PTR> m_cancelEpoch{0};
    void CancelSearch() { ++m_cancelEpoch; }
    ULONG_PTR m_sqlGeneration=0,m_countGeneration=0;
    bool m_countPending=false;
    CCriticalSection m_queryLock;
    int countsQueued=0;
    void FireSetListCount() { ++countsQueued; }
    void FireLoadAccelerators() {}
    void SetSearchSql(const CString&, const CString&, ULONG_PTR);
    void ResumeSearch(ULONG_PTR,bool);
    bool EnsureOrderedIds(CQPasteWnd*,const CString&,const CString&,ULONG_PTR,ULONG_PTR);
    void OnSetListCount(void*);
    void OnLoadItems(void*);
};
struct CQPasteWnd {
    int m_hWnd=0;
    ULONG_PTR m_queryGeneration=0;
    bool m_bStopQuery=false,m_orderedIdsReady=false;
    std::list<CPoint> m_loadItems;
    std::vector<CMainTable> m_listItems;
    std::vector<int> m_orderedIds;
    std::map<int,int> m_orderedIdPositions;
    CCriticalSection m_CritSection;
    ListCtrl m_lstHeader;
    int restores=0, rebuilds=0;
    static void FillMainTable(CMainTable& table,CppSQLite3Query& q) { table.m_lID=q.getIntField(L"lID"); }
    bool RestorePendingSelection() { ++restores;return false; }
    void SortListItems() { ++rebuilds; }
    void SelectIds(ARRAY&) {}
    LRESULT OnRefeshRow(WPARAM,LPARAM);
    LRESULT OnRefreshExtraDataRow(WPARAM,LPARAM);
};
void Begin(CQPasteWnd& pane,CQPasteWndThread& worker,ULONG_PTR generation,int bucket=0,int pageEnd=4) {
    ATL::CCritSecLock lock(pane.m_CritSection.m_sect);
    pane.m_bStopQuery=false;pane.m_queryGeneration=generation;
    pane.m_loadItems.clear();pane.m_listItems.clear();
    pane.m_orderedIds.clear();pane.m_orderedIdPositions.clear();pane.m_orderedIdsReady=false;
    pane.m_loadItems.push_back(CPoint(-1,pageEnd));
    CString sql=L"SELECT * FROM Main WHERE bucket="+std::to_wstring(bucket)+L" ORDER BY clipOrder DESC,lID DESC";
    worker.SetSearchSql(sql,L"SELECT COUNT(*) FROM Main WHERE bucket="+std::to_wstring(bucket),generation);
    ResetEvent(worker.m_SearchingEvent);
}
'''
checks = r'''
int main(int argc,char** argv) {
    assert(argc==2);
    fixturePath=CString(argv[1],argv[1]+std::char_traits<char>::length(argv[1]));
    auto& db=theApp.m_db;
    db.open(argv[1]);
    db.execDML("CREATE TABLE Main(lID INTEGER PRIMARY KEY,clipOrder REAL,bucket INTEGER);");
    for (int i=1;i<=12;++i) {
        std::string sql="INSERT INTO Main VALUES("+std::to_string(i)+","+std::to_string(i)+",0)";
        db.execDML(sql.c_str());
    }
    db.execDML("INSERT INTO Main VALUES(101,1,1),(102,2,1),(103,3,1)");
    CQPasteWnd pane;CQPasteWndThread worker;
    Begin(pane,worker,1);
    db.beforeQuery=[&] { Begin(pane,worker,2,1,3); };
    worker.OnLoadItems(&pane);
    assert(pane.m_loadItems.empty() && pane.m_orderedIdsReady);
    assert((pane.m_orderedIds==std::vector<int>{103,102,101}));
    assert(pane.m_listItems.size()==3 && pane.m_listItems[0].m_lID==103);
    assert(worker.m_countGeneration==2 && !worker.event.signaled);
    worker.OnLoadItems(&pane);assert(!worker.event.signaled);
    for (auto m:messages) assert((ULONG_PTR)m.l==2);
    int queries=db.queries;
    db.execDML("INSERT INTO Main VALUES(104,4,1)");
    worker.OnSetListCount(&pane);
    assert(db.queries==queries); // count belongs to the ID snapshot, not the live DB
    assert(worker.event.signaled && messages.back().type==NM_SET_LIST_COUNT && messages.back().w==3);

    pane.m_lstHeader.count=0;
    assert(!pane.OnRefeshRow((WPARAM)-2,1));assert(pane.m_lstHeader.count==0);
    assert(pane.OnRefeshRow((WPARAM)-2,2));assert(pane.m_lstHeader.count==3);
    assert(!pane.OnRefreshExtraDataRow(999,0));
    assert(pane.OnRefreshExtraDataRow(103,0));
    assert(!pane.OnRefeshRow((WPARAM)-3,1) && pane.rebuilds==0);
    assert(pane.OnRefeshRow((WPARAM)-3,2) && pane.rebuilds==1);

    // Freeze first/last pages, write an old member to the front, then visit
    // a never-loaded middle page. Every ID remains in its original slot.
    messages.clear();Begin(pane,worker,3);worker.OnLoadItems(&pane);worker.OnSetListCount(&pane);
    pane.m_loadItems.emplace_back(8,12);worker.OnLoadItems(&pane);
    db.execDML("UPDATE Main SET clipOrder=100 WHERE lID=1");
    db.execDML("INSERT INTO Main VALUES(13,101,0)");
    pane.m_loadItems.emplace_back(4,8);worker.OnLoadItems(&pane);
    assert(pane.m_orderedIds.size()==12 && pane.m_listItems.size()==12);
    for (int i=0;i<12;++i) {
        assert(pane.m_listItems[i].m_lID==12-i);
        assert(pane.m_orderedIdPositions.at(12-i)==i);
    }
    assert(pane.m_orderedIdPositions.count(13)==0);
    // Hidden views retain the same sequence but messages use the new epoch.
    ++pane.m_queryGeneration;worker.ResumeSearch(pane.m_queryGeneration,true);
    worker.OnSetListCount(&pane);
    assert(messages.back().w==12 && (ULONG_PTR)messages.back().l==pane.m_queryGeneration);

    // A row deleted outside the view must invalidate, not shift the page or
    // leave a placeholder represented as a valid member.
    db.execDML("DELETE FROM Main WHERE lID=7");messages.clear();
    pane.m_loadItems.emplace_back(4,8);worker.OnLoadItems(&pane);
    assert(messages.size()==1 && (int)messages[0].w==-3);

    // Cancel while a snapshot query is in flight: nothing may be published.
    messages.clear();Begin(pane,worker,6);
    db.beforeQuery=[&] {++pane.m_queryGeneration;pane.m_bStopQuery=true;pane.m_loadItems.clear();};
    worker.OnLoadItems(&pane);
    assert(!pane.m_orderedIdsReady && pane.m_listItems.empty() && messages.empty());
    assert(worker.event.signaled);

    // Query failures release waiters and never publish an empty-success view.
    Begin(pane,worker,8);db.failQuery=true;worker.OnLoadItems(&pane);
    assert(worker.event.signaled && !pane.m_orderedIdsReady);
    db.failQuery=false;
    // A private read connection never creates a missing DB and rejects writes.
    { CppSQLite3DB readDb;readDb.openReadOnly(fixturePath.c_str());
      bool rejected=false;try { readDb.execDML("INSERT INTO Main VALUES(999,0,0)"); } catch(CppSQLite3Exception&) { rejected=true; }
      assert(rejected);
    }
    { CppSQLite3DB readDb;bool rejected=false;
      try { readDb.openReadOnly((fixturePath+L".missing").c_str()); } catch(CppSQLite3Exception&) { rejected=true; }
      assert(rejected);
    }
    // Progress cancellation covers VM work before the first result row.
    Begin(pane,worker,9);
    worker.m_sql=L"WITH RECURSIVE n(x) AS (VALUES(1) UNION ALL SELECT x+1 FROM n WHERE x<100000000) SELECT sum(x) AS lID FROM n";
    messages.clear();
    db.beforeStep=[&] { worker.CancelSearch(); };
    auto started=std::chrono::steady_clock::now();
    worker.OnLoadItems(&pane);
    assert(std::chrono::steady_clock::now()-started<std::chrono::seconds(2));
    assert(!pane.m_orderedIdsReady && messages.empty() && worker.event.signaled);

    // A long page emits one completion notification, never one per member.
    db.execDML("BEGIN");
    for(int i=2000;i<3000;++i) db.execDML(("INSERT INTO Main VALUES("+std::to_string(i)+","+std::to_string(i)+",2)").c_str());
    db.execDML("COMMIT");
    Begin(pane,worker,10,2,3);worker.OnLoadItems(&pane);worker.OnSetListCount(&pane);
    messages.clear();pane.m_loadItems.emplace_back(3,1000);worker.OnLoadItems(&pane);
    assert(pane.m_listItems.size()==1000 && messages.size()==1 && (int)messages[0].w==-1);
    assert(pane.m_listItems[999].m_lID==2000);

    // First page can be retried without losing the generation.
    Begin(pane,worker,11);
    pane.m_loadItems.emplace_back(-1,4);worker.OnLoadItems(&pane);worker.OnSetListCount(&pane);
    assert(pane.m_orderedIdsReady && worker.event.signaled);
}
'''
with tempfile.TemporaryDirectory(prefix="ditto-query-generation-") as tmp:
    source=Path(tmp)/"test.cpp"
    binary=Path(tmp)/"test"
    source.write_text(preamble+methods+checks,encoding="utf-8")
    command=[os.environ.get("CXX","g++"),"-std=c++17","-Wall","-Wextra","-Werror","-I",str(ROOT/"src"),str(source),"-l:"+ctypes.util.find_library("sqlite3"),"-o",str(binary)]
    subprocess.run(command,check=True)
    subprocess.run([str(binary),str(Path(tmp)/"snapshot.db")],check=True)
    assert not (Path(tmp)/"snapshot.db.missing").exists()
print("production worker SQLite snapshots passed (stale epochs, frozen pagination, count, deletion, resume, retry)")
