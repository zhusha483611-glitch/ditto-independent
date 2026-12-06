#!/usr/bin/env python3
"""Run actual CClip move and persistence bodies against an in-memory SQLite DB.

CString/CppSQLite3 are narrow portable boundary adapters. The SQL and transaction
logic are production bodies; this does not replace Windows/MFC integration.
"""
from pathlib import Path
import ctypes.util
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def definition(text, name):
    match = re.search(r'(?:static\s+)?(?:bool|void)\s+' + re.escape(name) + r'\s*\([^;]*?\)\s*\{', text)
    if not match:
        raise AssertionError('Missing production definition: ' + name)
    tokens = re.compile(r'//[^\n]*|/\*[\s\S]*?\*/|"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'|[{}]')
    depth = 0
    for token in tokens.finditer(text, match.end() - 1):
        if token.group() == '{':
            depth += 1
        elif token.group() == '}':
            depth -= 1
            if depth == 0:
                return text[match.start():token.end()]
    raise AssertionError('Unclosed production definition: ' + name)


PRELUDE = r'''
#include "sqlite/sqlite3mc_amalgamation.h"
#include <algorithm>
#include <cmath>
#include <cstdio>
#include <iostream>
#include <memory>
#include <stdexcept>
#include <string>
#include <vector>
#define _T(x) x
#define INVALID_STICKY (-2147483647)
#define CATCH_SQLITE_EXCEPTION catch (...) {}
#define CATCH_SQLITE_EXCEPTION_AND_RETURN(value) catch (...) { return value; }
using TCHAR = char;
struct CString {
    std::string value;
    CString() = default;
    CString(const char* s): value(s) {}
    CString(std::string s): value(std::move(s)) {}
    operator const char*() const { return value.c_str(); }
    bool IsEmpty() const { return value.empty(); }
    CString& operator+=(const CString& s) { value += s.value; return *this; }
    void Replace(const char* from, const char* to) {
        std::size_t start = 0;
        while ((start = value.find(from, start)) != std::string::npos) {
            value.replace(start, std::string(from).size(), to); start += std::string(to).size();
        }
    }
    static const char* Argument(const CString& s) { return s.value.c_str(); }
    template<class T> static T Argument(T value) { return value; }
    template<class... Args> void Format(const char* format, Args... args) {
        int n = std::snprintf(nullptr, 0, format, Argument(args)...);
        if (n < 0) throw std::runtime_error("format failed");
        std::vector<char> data(static_cast<std::size_t>(n) + 1);
        std::snprintf(data.data(), data.size(), format, Argument(args)...); value.assign(data.data());
    }
};
CString operator+(const CString& a, const CString& b) { return CString(a.value + b.value); }
template<class... Args> CString StrF(const char* fmt, Args... args) { CString s; s.Format(fmt,args...); return s; }
void Log(const CString&) {}
struct CTime { long long GetTime() const { return 100; } static CTime GetCurrentTime() { return {}; } };
using Handle = std::shared_ptr<sqlite3_stmt>;
void SqlCheck(int rc, sqlite3* db) { if (rc != SQLITE_OK) throw std::runtime_error(sqlite3_errmsg(db)); }
struct CppSQLite3Query {
    Handle statement;
    int status = SQLITE_DONE;
    explicit CppSQLite3Query(Handle handle): statement(std::move(handle)) { nextRow(); }
    bool eof() const { return status == SQLITE_DONE; }
    void nextRow() { status = sqlite3_step(statement.get()); if (status != SQLITE_ROW && status != SQLITE_DONE) throw std::runtime_error("query step failed"); }
    int Index(const char* name) const {
        for (int i = 0; i < sqlite3_column_count(statement.get()); ++i)
            if (std::string(name) == sqlite3_column_name(statement.get(),i)) return i;
        throw std::runtime_error("missing column");
    }
    int getIntField(const char* name) const { return sqlite3_column_int(statement.get(),Index(name)); }
    double getFloatField(const char* name) const { return sqlite3_column_double(statement.get(),Index(name)); }
};
struct CppSQLite3Statement {
    sqlite3* db;
    Handle statement;
    void bind(int index, int value) { SqlCheck(sqlite3_bind_int(statement.get(),index,value),db); }
    void bind(int index, double value) { SqlCheck(sqlite3_bind_double(statement.get(),index,value),db); }
    void execDML() { if (sqlite3_step(statement.get()) != SQLITE_DONE) throw std::runtime_error(sqlite3_errmsg(db)); }
    CppSQLite3Query execQuery() { return CppSQLite3Query(statement); }
    void reset() { SqlCheck(sqlite3_reset(statement.get()),db); }
};
struct Database {
    sqlite3* db = nullptr;
    Database() { SqlCheck(sqlite3_open(":memory:",&db),db); }
    ~Database() { sqlite3_close(db); }
    CppSQLite3Statement compileStatement(const char* sql) {
        sqlite3_stmt* statement = nullptr; SqlCheck(sqlite3_prepare_v2(db,sql,-1,&statement,nullptr),db);
        return {db,Handle(statement,sqlite3_finalize)};
    }
    int execDML(const char* sql) { SqlCheck(sqlite3_exec(db,sql,nullptr,nullptr,nullptr),db); return sqlite3_changes(db); }
    CppSQLite3Query execQuery(const char* sql) { return compileStatement(sql).execQuery(); }
    long long lastRowId() const { return sqlite3_last_insert_rowid(db); }
} ;
struct CppSQLite3DB { struct ScopedLock { explicit ScopedLock(Database&) {} }; };
struct App { Database m_db; } theApp;
using INT_PTR = long;
struct ARRAY;
struct CClip {
    int m_id = -1, m_parentId = -1, m_bIsGroup = 0;
    int m_shortCut = 0, m_dontAutoDelete = 0, m_CRC = 0, m_globalShortCut = 0;
    int m_moveToGroupShortCut = 0, m_globalMoveToGroupShortCut = 0;
    int m_LastAddedCRC = 0, m_lastAddedID = 0;
    CTime m_Time;
    CString m_Desc, m_csQuickPaste;
    double m_clipOrder = 0, m_clipGroupOrder = 0;
    double m_stickyClipOrder = INVALID_STICKY, m_stickyClipGroupOrder = INVALID_STICKY;
    bool MoveOrder(int parentId,const CString& filter,bool up,const ARRAY* selectedIds = NULL);
    bool MoveUp(int parentId,const CString& filter = _T(""),const ARRAY* selectedIds = NULL);
    bool MoveDown(int parentId,const CString& filter = _T(""),const ARRAY* selectedIds = NULL);
    bool AddToMainTable();
    bool ModifyMainTable();
};
'''

ARRAY_ADAPTER = r'''
struct ARRAY {
    std::vector<int> values;
    int GetCount() const { return static_cast<int>(values.size()); }
    int operator[](int i) const { return values[i]; }
};
'''

TESTS = r'''
void Check(bool ok,const char* message) { if(!ok) throw std::runtime_error(message); }
void Reset() { theApp.m_db.execDML("DROP TABLE IF EXISTS Main; CREATE TABLE Main(lID INTEGER PRIMARY KEY,lDate INTEGER,mText TEXT,lShortCut INTEGER,lDontAutoDelete INTEGER,CRC INTEGER,bIsGroup INTEGER,lParentID INTEGER,QuickPasteText TEXT,clipOrder REAL,clipGroupOrder REAL,globalShortCut INTEGER,lastPasteDate INTEGER,stickyClipOrder REAL,stickyClipGroupOrder REAL,MoveToGroupShortCut INTEGER,GlobalMoveToGroupShortCut INTEGER)"); }
CClip Load(int id) {
    auto q=theApp.m_db.execQuery(StrF("SELECT * FROM Main WHERE lID=%d",id));
    Check(!q.eof(),"load target exists"); CClip c; c.m_id=id;
    c.m_parentId=q.getIntField("lParentID");c.m_bIsGroup=q.getIntField("bIsGroup");
    c.m_clipOrder=q.getFloatField("clipOrder");c.m_clipGroupOrder=q.getFloatField("clipGroupOrder");
    c.m_stickyClipOrder=q.getFloatField("stickyClipOrder");c.m_stickyClipGroupOrder=q.getFloatField("stickyClipGroupOrder");return c;
}
void Add(int id,int parent,double order,bool sticky=false,int isGroup=0) {
    CClip c;c.m_parentId=parent;c.m_bIsGroup=isGroup;c.m_clipOrder=order;c.m_clipGroupOrder=order;
    if(sticky) {c.m_stickyClipOrder=order;c.m_stickyClipGroupOrder=order;}
    Check(c.AddToMainTable(),"insert succeeds");
    if(c.m_id!=id) theApp.m_db.execDML(StrF("UPDATE Main SET lID=%d WHERE lID=%d",id,c.m_id));
}
std::vector<int> Ids(int parent,bool sticky,const char* extra="1") {
    const bool group=parent>=0;
    CString where=StrF("%s %s %d AND bIsGroup=0 AND (%s)",group?"stickyClipGroupOrder":"stickyClipOrder",sticky?"<>":"=",INVALID_STICKY,extra);
    if(group) where+=StrF(" AND lParentID=%d",parent);
    CString order=sticky?(group?"stickyClipGroupOrder":"stickyClipOrder"):(group?"clipGroupOrder":"clipOrder");
    auto q=theApp.m_db.execQuery(StrF("SELECT lID FROM Main WHERE %s ORDER BY %s DESC,lID DESC",where,order));
    std::vector<int> ids;while(!q.eof()) {ids.push_back(q.getIntField("lID"));q.nextRow();}return ids;
}
void TestFourDomains() {
    for(int parent:{-1,10}) for(bool sticky:{false,true}) {
        Reset();Add(1,parent,3,sticky);Add(2,parent,2,sticky);Add(3,parent,1,sticky);
        auto c=Load(2);c.MoveUp(parent);Check(c.ModifyMainTable(),"persist moved clip");
        Check(Ids(parent,sticky)==std::vector<int>({2,1,3}),"up exchanges adjacent identity");
        c=Load(2);c.MoveDown(parent);Check(c.ModifyMainTable(),"persist restored clip");
        Check(Ids(parent,sticky)==std::vector<int>({1,2,3}),"down reverses up");
        c=Load(1);c.MoveUp(parent);Check(Ids(parent,sticky)==std::vector<int>({1,2,3}),"top boundary unchanged");
        c=Load(3);c.MoveDown(parent);Check(Ids(parent,sticky)==std::vector<int>({1,2,3}),"bottom boundary unchanged");
    }
}
void TestVisibleNeighbor() {
    Reset();Add(1,-1,100);Add(2,-1,90);Add(3,10,95);Add(4,-1,110,false,1);
    auto c=Load(1);c.MoveDown(-1,"Main.lParentID=-1");c.ModifyMainTable();
    Check(Ids(-1,false,"lParentID=-1")==std::vector<int>({2,1}),"hidden child does not absorb move");
    Check(Load(3).m_clipOrder==95,"hidden child key unchanged");
    Check(Load(4).m_clipOrder==110,"different type is not ordinary neighbor");
    Reset();Add(1,10,10);Add(2,10,9);Add(3,20,9.5);
    c=Load(1);c.MoveDown(10);c.ModifyMainTable();
    Check(Ids(10,false)==std::vector<int>({2,1}),"group move ignores other parent");
    Check(Load(3).m_clipGroupOrder==9.5,"other group key unchanged");
}
void TestTiesAndRepeatedMoves() {
    for(int parent:{-1,10}) for(bool sticky:{false,true}) {
        Reset();Add(1,parent,2,sticky);Add(2,parent,2,sticky);Add(3,parent,1,sticky);
        Check(Ids(parent,sticky)==std::vector<int>({2,1,3}),"tie uses descending identity");
        auto c=Load(1);c.MoveUp(parent);c.ModifyMainTable();
        Check(Ids(parent,sticky)==std::vector<int>({1,2,3}),"equal keys can be moved");
        for(int i=0;i<100;++i) {
            auto before=Ids(parent,sticky);c=Load(before.back());c.MoveUp(parent);c.ModifyMainTable();
            std::swap(before[1],before[2]);Check(Ids(parent,sticky)==before,"repeated move exchanges exactly one neighbor");
        }
    }
}
void TestStickyMixedTypes() {
    for(int parent:{-1,10}) {
        Reset();Add(1,parent,2,true);Add(2,parent,2,true,1);Add(3,parent,1,true);
        auto c=Load(2);Check(c.MoveUp(parent),"sticky group can move above equal-key ordinary row");
        const char* sticky=parent<0?"stickyClipOrder":"stickyClipGroupOrder";
        const char* normal=parent<0?"clipOrder":"clipGroupOrder";
        auto q=theApp.m_db.execQuery(StrF("SELECT lID FROM Main ORDER BY %s DESC,bIsGroup ASC,%s DESC,lID DESC",sticky,normal));
        std::vector<int> ids;while(!q.eof()) {ids.push_back(q.getIntField("lID"));q.nextRow();}
        Check(ids==std::vector<int>({2,1,3}),"tied sticky normalization preserves complete mixed-type domain");
    }
}
void MoveBatch(const ARRAY& selection, int parent, bool up) {
    for(int i=0;i<selection.GetCount();++i) {
        auto c=Load(selection[up?i:selection.GetCount()-1-i]);
        if(up)c.MoveUp(parent,"",&selection);else c.MoveDown(parent,"",&selection);
    }
}
void TestBatchBoundariesAndTieEndpoints() {
    for(int parent:{-1,10}) for(bool sticky:{false,true}) {
        for(bool up:{false,true}) {
            Reset();for(int id=1;id<=6;++id)Add(id,parent,7-id,sticky);
            ARRAY selected{{up?1:5,up?2:6}};MoveBatch(selected,parent,up);
            Check(Ids(parent,sticky)==std::vector<int>({1,2,3,4,5,6}),"blocked batch retains relative order");
            selected.values=up?std::vector<int>{2,3,5}:std::vector<int>{2,4,5};MoveBatch(selected,parent,up);
            Check(Ids(parent,sticky)==(up?std::vector<int>{2,3,1,5,4,6}:std::vector<int>{1,3,2,6,4,5}),"continuous and disjoint selected blocks cross only nonselected rows");
            Reset();for(int id=1;id<=6;++id)Add(id,parent,7-id,sticky);
            selected.values=up?std::vector<int>{1,2,4,5}:std::vector<int>{2,3,5,6};MoveBatch(selected,parent,up);
            Check(Ids(parent,sticky)==(up?std::vector<int>{1,2,4,5,3,6}:std::vector<int>{1,4,2,3,5,6}),"blocked block does not prevent disjoint block movement");
        }
        Reset();Add(1,parent,3,sticky);Add(2,parent,2,sticky);Add(3,parent,2,sticky);
        auto c=Load(1);Check(c.MoveDown(parent),"move toward tied neighbor succeeds");
        Check(Ids(parent,sticky)==std::vector<int>({3,1,2}),"down crosses one row at tied endpoint");
        Reset();Add(1,parent,3,sticky);Add(2,parent,3,sticky);Add(3,parent,2,sticky);
        c=Load(3);Check(c.MoveUp(parent),"move toward upper tied neighbor succeeds");
        Check(Ids(parent,sticky)==std::vector<int>({2,3,1}),"up crosses one row at tied endpoint");
    }
}
void TestPrecisionAndEscaping() {
    Reset();CClip c;c.m_Desc="a'b";c.m_csQuickPaste="q'v";
    c.m_clipOrder=2.9999985;c.m_clipGroupOrder=std::nextafter(3.0,0.0);
    c.m_stickyClipOrder=0.123456789012345;c.m_stickyClipGroupOrder=-0.123456789012345;
    Check(c.AddToMainTable(),"fractional insert");auto stored=Load(c.m_id);
    Check(stored.m_clipOrder==c.m_clipOrder && stored.m_clipGroupOrder==c.m_clipGroupOrder &&
        stored.m_stickyClipOrder==c.m_stickyClipOrder && stored.m_stickyClipGroupOrder==c.m_stickyClipGroupOrder,"all four inserted REAL keys retain double precision");
    auto q=theApp.m_db.execQuery("SELECT lID FROM Main WHERE mText='a''b' AND QuickPasteText='q''v'");Check(!q.eof(),"quoted text roundtrips");
    c.m_Desc="modified'clip";c.m_csQuickPaste="modified'quick";c.m_clipOrder=std::nextafter(4.0,5.0);
    c.m_clipGroupOrder=1.000000000001;c.m_stickyClipOrder=std::nextafter(2.0,3.0);c.m_stickyClipGroupOrder=-1.000000000001;
    Check(c.ModifyMainTable(),"fractional update");stored=Load(c.m_id);
    Check(stored.m_clipOrder==c.m_clipOrder && stored.m_clipGroupOrder==c.m_clipGroupOrder &&
        stored.m_stickyClipOrder==c.m_stickyClipOrder && stored.m_stickyClipGroupOrder==c.m_stickyClipGroupOrder,"all four updated REAL keys retain double precision");
}
void TestNullVisibleNeighbors() {
    for(int parent:{-1,10}) {
        const char* col=parent<0?"clipOrder":"clipGroupOrder";
        Reset();Add(1,parent,1);Add(2,parent,2);
        theApp.m_db.execDML(StrF("UPDATE Main SET %s=NULL WHERE lID=1",col));
        auto c=Load(2);Check(c.MoveDown(parent),"normal item crosses NULL neighbor");
        Check(Ids(parent,false)==std::vector<int>({1,2}),"NULL neighbor normalized in visible order");
        c=Load(2);Check(c.MoveUp(parent),"reverse across repaired NULL neighbor");
        Check(Ids(parent,false)==std::vector<int>({2,1}),"NULL neighbor move reversible");
        Reset();Add(1,parent,1);Add(2,parent,2);
        theApp.m_db.execDML(StrF("UPDATE Main SET %s=NULL WHERE lID=1",col));
        c=Load(1);Check(c.MoveUp(parent),"NULL item itself moves up");
        Check(Ids(parent,false)==std::vector<int>({1,2}),"NULL source normalized before finding neighbor");
    }
}
void TestRollbackAndEmpty() {
    Reset();auto empty=CClip{};empty.MoveUp(-1);empty.MoveDown(-1);Check(Ids(-1,false).empty(),"empty move remains empty");
    Add(1,-1,2);Add(2,-1,1);auto c=Load(1);
    theApp.m_db.execDML("CREATE TRIGGER reject_target BEFORE UPDATE ON Main WHEN NEW.lID=1 BEGIN SELECT RAISE(ABORT,'injected write failure'); END");
    bool failed=false;try {c.MoveOrder(-1,"",false);}catch(...) {failed=true;}
    Check(failed,"write failure observed");Check(Load(1).m_clipOrder==2 && Load(2).m_clipOrder==1,"neighbor and target rollback together");
    Check(c.m_clipOrder==2,"in-memory key restored after rollback");
}
int main() {
    try {TestFourDomains();TestVisibleNeighbor();TestTiesAndRepeatedMoves();TestStickyMixedTypes();TestBatchBoundariesAndTieEndpoints();TestPrecisionAndEscaping();TestNullVisibleNeighbors();TestRollbackAndEmpty();}
    catch(const std::exception& e) {std::cerr<<"FAIL "<<e.what()<<'\n';return 1;}
    std::cout<<"production CClip move/persistence SQLite checks passed (four domains, batch boundaries, tie endpoints, 100 repeated moves, precision, rollback)\n";
}
'''


def main():
    cpp = (ROOT / "src/Clip.cpp").read_text()
    functions = ["NormalizeOrderDomain", "EscapeSqlLiteral", "CClip::AddToMainTable", "CClip::ModifyMainTable",
                 "CClip::MoveOrder", "CClip::MoveUp", "CClip::MoveDown"]
    program = PRELUDE + ARRAY_ADAPTER + '\n'.join(definition(cpp, name) for name in functions) + TESTS
    library = ctypes.util.find_library("sqlite3")
    if not library:
        raise RuntimeError("SQLite shared library unavailable")
    with tempfile.TemporaryDirectory(prefix="ditto-clip-order-") as temp:
        source, binary = Path(temp) / "clip_order.cpp", Path(temp) / "clip_order"
        source.write_text(program)
        subprocess.run(["g++", "-std=c++17", "-Wall", "-Wextra", "-Werror", "-pedantic",
                        "-I", str(ROOT / "src"), str(source), "-l:" + library,
                        "-o", str(binary)], check=True)
        subprocess.run([str(binary)], check=True)


if __name__ == "__main__":
    main()
