#!/usr/bin/env python3
"""Run production migration/backup/ValidDB bodies with real SQLite boundaries.

The adapter replaces MFC strings/files only. This is not a Windows UI test.
"""
from pathlib import Path
import ctypes.util
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SOURCE = (ROOT / 'src/DatabaseUtilities.cpp').read_text(encoding='utf-8')


def definition(name):
    start = re.search(r'(?:static\s+)?(?:int|void|BOOL)\s+' + name + r'\([^;]*?\)\s*\{', SOURCE)
    assert start, 'production helper: ' + name
    tokens = re.compile(r'//[^\n]*|/\*[\s\S]*?\*/|"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'|[{}]')
    depth = 0
    for token in tokens.finditer(SOURCE, start.end()-1):
        if token.group() == '{': depth += 1
        elif token.group() == '}':
            depth -= 1
            if depth == 0: return SOURCE[start.start():token.end()]
    raise AssertionError('unclosed helper ' + name)


PRELUDE = r'''
#include "sqlite/sqlite3mc_amalgamation.h"
#include <cstdio>
#include <filesystem>
#include <iostream>
#include <memory>
#include <stdexcept>
#include <string>
#include <vector>
#define _T(x) x
#define TRUE true
#define FALSE false
#define CPPSQLITE_ERROR 1000
#define CATCH_SQLITE_EXCEPTION catch (CppSQLite3Exception&) {}
#define CATCH_SQLITE_EXCEPTION_AND_RETURN(value) catch (CppSQLite3Exception&) { return value; }
using LPCTSTR = const char*;
using BOOL = bool;
struct CppSQLite3Exception : std::runtime_error {
 CppSQLite3Exception(int,const char* s,bool=false):std::runtime_error(s) {}
 int errorCode() { return 1; }
};
void Check(bool ok,const char* s) { if(!ok) throw std::runtime_error(s); }
struct CString {
 std::string value;
 CString() = default;
 CString(const char* s):value(s) {}
 CString(std::string s):value(std::move(s)) {}
 operator const char*() const { return value.c_str(); }
 static const char* Arg(const CString& s) { return s.value.c_str(); }
 template<class T> static T Arg(T v) { return v; }
 template<class... T> void Format(const char* fmt,T... v) {
  const int n=std::snprintf(nullptr,0,fmt,Arg(v)...); std::vector<char> b(n+1);
  std::snprintf(b.data(),b.size(),fmt,Arg(v)...); value.assign(b.data());
 }
 bool operator!=(const char* s) const { return value!=s; }
};
CString operator+(const CString& s,const char* other) { return CString(s.value+other); }
template<class... T> CString StrF(const char* fmt,T... v) { CString s;s.Format(fmt,v...);return s; }
void Log(const CString&) {}
bool FileExists(const CString& s) { return std::filesystem::exists(s.value); }
struct CTime { long long GetTime() const { return 100; } static CTime GetCurrentTime() { return {}; } };
using Handle = std::shared_ptr<sqlite3_stmt>;
struct CppSQLite3Query {
 Handle stmt; int state;
 explicit CppSQLite3Query(Handle s):stmt(std::move(s)),state(sqlite3_step(stmt.get())) {
  if(state!=SQLITE_DONE && state!=SQLITE_ROW) throw CppSQLite3Exception(1,"step query failed");
 }
 bool eof() const { return state==SQLITE_DONE; }
 const char* getStringField(int i) { return reinterpret_cast<const char*>(sqlite3_column_text(stmt.get(),i)); }
};
struct CppSQLite3Statement {
 sqlite3* db; Handle stmt;
 void bind(int i,const char* s) { if(sqlite3_bind_text(stmt.get(),i,s,-1,SQLITE_TRANSIENT)!=SQLITE_OK) throw CppSQLite3Exception(1,"bind failed"); }
 int execDML() { if(sqlite3_step(stmt.get())!=SQLITE_DONE) throw CppSQLite3Exception(1,sqlite3_errmsg(db)); return sqlite3_changes(db); }
 CppSQLite3Query execQuery() { return CppSQLite3Query(stmt); }
 void finalize() { stmt.reset(); }
};
struct CppSQLite3DB {
 sqlite3* db=nullptr;
 struct ScopedLock {
  sqlite3_mutex* m;
  explicit ScopedLock(CppSQLite3DB& d):m(sqlite3_db_mutex(d.db)) { sqlite3_mutex_enter(m); }
  ~ScopedLock() { sqlite3_mutex_leave(m); }
 };
 ~CppSQLite3DB() { if(db) sqlite3_close(db); }
 void open(const char* path) { if(sqlite3_open(path,&db)!=SQLITE_OK) throw CppSQLite3Exception(1,"open failed"); }
 int execDML(const char* sql) { if(sqlite3_exec(db,sql,nullptr,nullptr,nullptr)!=SQLITE_OK) throw CppSQLite3Exception(1,sqlite3_errmsg(db)); return sqlite3_changes(db); }
 template<class... T> int execDMLEx(const char* sql,T... v) { return execDML(StrF(sql,v...)); }
 CppSQLite3Statement compileStatement(const char* sql) {
  sqlite3_stmt* s=nullptr;
  if(sqlite3_prepare_v2(db,sql,-1,&s,nullptr)!=SQLITE_OK) throw CppSQLite3Exception(1,sqlite3_errmsg(db));
  return {db,Handle(s,sqlite3_finalize)};
 }
 CppSQLite3Query execQuery(const char* sql) { return compileStatement(sql).execQuery(); }
 int execScalar(const char* sql) { auto q=execQuery(sql);if(q.eof()) throw CppSQLite3Exception(1,"empty scalar");return sqlite3_column_int(q.stmt.get(),0); }
 bool tableExists(const char* name) { auto q=compileStatement("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?");q.bind(1,name);return !q.execQuery().eof(); }
};
'''

TESTS = r'''
void Fixture(CppSQLite3DB& db) {
 db.execDML("CREATE TABLE Main(lID INTEGER PRIMARY KEY,lDate INTEGER,mText TEXT,lShortCut INTEGER,lDontAutoDelete INTEGER,CRC INTEGER,bIsGroup INTEGER,lParentID INTEGER,QuickPasteText TEXT,clipOrder REAL,clipGroupOrder REAL,globalShortCut INTEGER,lastPasteDate INTEGER,stickyClipOrder REAL,stickyClipGroupOrder REAL,MoveToGroupShortCut INTEGER,GlobalMoveToGroupShortCut INTEGER); CREATE TABLE Data(lID INTEGER,lParentID INTEGER,strClipBoardFormat TEXT,ooData BLOB); CREATE TABLE Types(lID INTEGER,TypeText TEXT); CREATE TABLE CopyBuffers(lID INTEGER,lClipID INTEGER,lCopyBuffer INTEGER); CREATE TABLE MainDeletes(clipID INTEGER,modifiedDate)");
 db.execDML("INSERT INTO Main(lID,lParentID,bIsGroup,clipOrder,clipGroupOrder,stickyClipOrder,stickyClipGroupOrder,mText) VALUES (1,-1,0,NULL,NULL,-2147483647,-2147483647,'alpha'),(2,-1,0,3,3,0,0,'beta'),(3,-1,0,3,3,-2147483647,-2147483647,'gamma'),(4,10,1,7,NULL,-2147483647,-2147483647,'group'); INSERT INTO Data VALUES(1,1,'CF_TEXT',X'010203')");
}
std::vector<int> Ids(CppSQLite3DB& db,const char* query) {
 auto s=db.compileStatement(query); std::vector<int> ids;int rc;
 while((rc=sqlite3_step(s.stmt.get()))==SQLITE_ROW) ids.push_back(sqlite3_column_int(s.stmt.get(),0));
 Check(rc==SQLITE_DONE,"id query finishes");return ids;
}
int main(int argc,char** argv) {
 try {
  Check(argc==2,"temp path argument");
  const char* global="SELECT lID FROM Main ORDER BY stickyClipOrder DESC,bIsGroup ASC,clipOrder DESC,lID DESC";
  const char* group="SELECT lID FROM Main WHERE lParentID=-1 ORDER BY stickyClipGroupOrder DESC,bIsGroup ASC,clipGroupOrder DESC,lID DESC";
  CppSQLite3DB db;db.open(":memory:");Fixture(db);
  const auto before=Ids(db,global);const auto beforeGroup=Ids(db,group);
  MigrateListSortKeys(db);
  Check(Ids(db,global)==before && Ids(db,group)==beforeGroup,"NULL normalization preserves visible order");
  Check(db.execScalar("SELECT stickyClipOrder=0 FROM Main WHERE lID=2")==1,"legal zero retained");
  Check(ListSortVersion(db)==1,"explicit marker written");
  const auto normalized=Ids(db,"SELECT clipOrder FROM Main ORDER BY lID");
  db.execDML("DROP INDEX Main_TopLevel_V2; DROP INDEX Main_TopLevelParentID_V2; DROP INDEX Main_InGroup2_V2; DROP INDEX Main_NoGroup_V2");
  MigrateListSortKeys(db);EnsureListSortIndexes(db);
  Check(Ids(db,"SELECT clipOrder FROM Main ORDER BY lID")==normalized,"reopen does not reassign keys");
  Check(db.execScalar("SELECT stickyClipOrder=0 FROM Main WHERE lID=2")==1,"all indexes missing cannot clear zero");
  // Repair a below-sentinel sticky value without losing its sticky identity.
  CppSQLite3DB extreme;extreme.open(":memory:");Fixture(extreme);
  extreme.execDML("UPDATE Main SET stickyClipOrder=-2147483648,stickyClipGroupOrder=-2147483648 WHERE lID=1");
  MigrateListSortKeys(extreme);
  Check(extreme.execScalar("SELECT stickyClipOrder>0 AND stickyClipGroupOrder>0 FROM Main WHERE lID=1")==1,"out-of-range sticky moved above normal sentinel");
  // Invalid sticky identities are explicit exceptions to raw visible order:
  // NULL merges into unpinned, while below-sentinel values remain pinned.
  CppSQLite3DB identities;identities.open(":memory:");Fixture(identities);
  identities.execDML("DELETE FROM Main; INSERT INTO Main(lID,lParentID,bIsGroup,clipOrder,clipGroupOrder,stickyClipOrder,stickyClipGroupOrder) VALUES (1,-1,0,100,100,NULL,NULL),(2,-1,1,1,1,-2147483647,-2147483647),(3,-1,0,0,0,-2147483648,-2147483648)");
  Check(Ids(identities,global)==std::vector<int>({2,3,1}),"record invalid original raw order");
  MigrateListSortKeys(identities);
  Check(Ids(identities,global)==std::vector<int>({3,1,2}),"correct sticky identities with mixed group/null/sentinel");
  Check(Ids(identities,group)==std::vector<int>({3,1,2}),"same identity contract in group domain");
  // Any failure must roll back both key domains, metadata, and new indexes.
  CppSQLite3DB failing;failing.open(":memory:");Fixture(failing);
  failing.execDML("CREATE TRIGGER fail_sort BEFORE UPDATE OF clipGroupOrder ON Main BEGIN SELECT RAISE(ABORT,'injected failure'); END");
  bool failed=false;try {MigrateListSortKeys(failing);} catch(CppSQLite3Exception&) {failed=true;}
  Check(failed && ListSortVersion(failing)==0,"failed data update leaves no migration marker");
  Check(failing.execScalar("SELECT clipOrder IS NULL FROM Main WHERE lID=1")==1,"failed migration restores first-domain writes");
  Check(!failing.tableExists("DittoSchemaVersions"),"metadata DDL rolls back");
  CppSQLite3DB badIndex;badIndex.open(":memory:");Fixture(badIndex);
  badIndex.execDML("CREATE TABLE Main_NoGroup_V2(conflict INTEGER)");
  failed=false;try {MigrateListSortKeys(badIndex);} catch(CppSQLite3Exception&) {failed=true;}
  Check(failed && ListSortVersion(badIndex)==0,"index creation failure rolls back marker");
  Check(badIndex.execScalar("SELECT clipOrder IS NULL FROM Main WHERE lID=1")==1,"index failure rolls back key repair too");
  Check(badIndex.execScalar("SELECT COUNT(*) FROM sqlite_master WHERE type='index' AND name='Main_TopLevel_V2'")==0,"index failure rolls back other new indexes");
  CppSQLite3DB nested;nested.open(":memory:");Fixture(nested);
  nested.execDML("BEGIN; UPDATE Main SET mText='caller edit' WHERE lID=1");MigrateListSortKeys(nested);
  Check(sqlite3_get_autocommit(nested.db)==0,"migration preserves caller-owned transaction");
  nested.execDML("ROLLBACK");Check(ListSortVersion(nested)==0,"outer rollback removes marker");
  Check(nested.execScalar("SELECT mText='alpha' AND clipOrder IS NULL FROM Main WHERE lID=1")==1,"outer rollback restores both caller edits and migration");
  CppSQLite3DB typed;typed.open(":memory:");Fixture(typed);typed.execDML("UPDATE Main SET clipOrder='damaged' WHERE lID=1");
  failed=false;try {MigrateListSortKeys(typed);} catch(CppSQLite3Exception&) {failed=true;}
  Check(failed && ListSortVersion(typed)==0,"unknown key type fails safely");
  const CString path=argv[1];
  {CppSQLite3DB disk;disk.open(path);Fixture(disk);disk.execDML("PRAGMA journal_mode=WAL");
   BackupBeforeListSortMigration(disk,path);
   // Repeating backup chooses a fresh name and never overwrites the first one.
   disk.execDML("UPDATE Main SET mText='new value' WHERE lID=1");
   BackupBeforeListSortMigration(disk,path);
   Check(FileExists(path+".sort-v1-backup-1.db"),"nonempty backup never overwritten");
   CppSQLite3DB restore;restore.open(path+".sort-v1-backup.db");
   Check(restore.execScalar("SELECT mText='alpha' FROM Main WHERE lID=1")==1,"backup reopens and retains original content");
   Check(restore.execScalar("SELECT hex(ooData)='010203' FROM Data")==1,"backup includes payloads");
   Check(restore.execScalar("SELECT clipOrder IS NULL FROM Main WHERE lID=1")==1,"backup precedes normalization");
   Check(ValidDB(path,FALSE),"format-only check accepts original");
   disk.execDML("CREATE TRIGGER fail_sort BEFORE UPDATE OF clipGroupOrder ON Main BEGIN SELECT RAISE(ABORT,'injected failure'); END");
  }
  Check(!ValidDB(path,TRUE),"upgrade failure reported");
  Check(ValidDB(path,FALSE),"upgrade failure is not corrupt database format");
  {CppSQLite3DB disk;disk.open(path);disk.execDML("DROP TRIGGER fail_sort");}
  Check(ValidDB(path,TRUE),"real upgrade entry succeeds after failure removed");
  Check(ValidDB(path,TRUE),"real upgrade entry idempotent");
  CppSQLite3DB blocked;blocked.open(":memory:");Fixture(blocked);
  failed=false;try {BackupBeforeListSortMigration(blocked,CString(std::string(argv[1])+"/missing/db"));} catch(CppSQLite3Exception&) {failed=true;}
  Check(failed && ListSortVersion(blocked)==0,"backup failure leaves version and keys untouched");
  Check(blocked.execScalar("SELECT clipOrder IS NULL FROM Main WHERE lID=1")==1,"backup failure does not alter source");
  std::cout << "production sort migration/backup/ValidDB checks passed" << std::endl;
 } catch(const std::exception& e) {std::cerr << e.what() << std::endl;return 1;}
}
'''


def main():
    names = ['EnsureListSortIndexes', 'ListSortVersion', 'BackupBeforeListSortMigration', 'MigrateListSortKeys', 'ValidDB']
    source = PRELUDE + '\n'.join(definition(n) for n in names) + TESTS
    # The application must distinguish a failed upgrade from a corrupt format.
    guarded = SOURCE[SOURCE.index('if (ValidDB(csDBPath) == FALSE)'):SOURCE.index('BOOL IsDatabaseOpen')]
    assert guarded.index('ValidDB(csDBPath, FALSE)') < guarded.index('CFile::Rename')
    with tempfile.TemporaryDirectory(prefix='ditto-sort-migration-') as tmp:
        cpp = Path(tmp) / 'test.cpp'; exe = Path(tmp) / 'test'
        cpp.write_text(source)
        subprocess.run(['g++', '-std=c++17', '-Wall', '-Wextra', '-Werror', '-Isrc', str(cpp), '-l:' + ctypes.util.find_library('sqlite3'), '-o', str(exe)], cwd=ROOT, check=True)
        subprocess.run([str(exe), str(Path(tmp) / "db's unicode-测试.db")], cwd=ROOT, check=True)


if __name__ == '__main__':
    main()
