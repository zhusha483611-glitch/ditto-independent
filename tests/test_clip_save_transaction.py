#!/usr/bin/env python3
"""Verify production save/replace orchestration with SQLite failure injection.

Uses portable string/database adapters from the ordering harness. Clipboard data
insertion and sticky-key allocation are small boundary stubs; AddToDB,
AddToMainTable, MakeStickyTop/Last and RemoveStickySetting execute production code.
"""
import ctypes.util
from pathlib import Path
import subprocess
import tempfile

from test_clip_order_behavior import PRELUDE, ROOT, definition


EXTRA = r'''
using DWORD = unsigned int;
constexpr int SND_FILENAME = 1, SND_ASYNC = 2;
void PlaySound(const CString&, void*, int) {}
struct CGetSetOptions { static CString m_csPlaySoundOnCopy; };
CString CGetSetOptions::m_csPlaySoundOnCopy;
namespace AddToDbStickyEnum { enum AddToDbSticky { NONE, MAKE_TOP_STICKY, MAKE_LAST_STICKY, REPLACE_TOP_STICKY }; }
'''

MEMBERS = r'''
    AddToDbStickyEnum::AddToDbSticky m_addToDbStickyEnum = AddToDbStickyEnum::NONE;
    bool failData = false;
    DWORD GenerateCRC() { return 123; }
    int FindDuplicate() { return -1; }
    void MakeLatestOrder() { m_clipOrder = 100; }
    void MakeLatestGroupOrder() { m_clipGroupOrder = 100; }
    static double GetNewTopSticky(int parent,int) { return parent<0 ? 10 : 20; }
    static double GetNewLastSticky(int parent,int) { return parent<0 ? -10 : -20; }
    static int GetExistingTopStickyClipId(int) { return 1; }
    bool AddToDataTable() {
        if (failData) return false;
        theApp.m_db.execDML(StrF("INSERT INTO Data(lParentID) VALUES(%d)",m_id));
        return true;
    }
    bool AddToDB(bool check = true);
    void MakeStickyTop(int parent);
    void MakeStickyLast(int parent);
    static bool RemoveStickySetting(int clipId,int parentId);
'''

TESTS = r'''
void Check(bool ok,const char* message) { if(!ok) throw std::runtime_error(message); }
void Reset() {
    theApp.m_db.execDML("DROP TABLE IF EXISTS Main; DROP TABLE IF EXISTS Data; CREATE TABLE Main(lID INTEGER PRIMARY KEY,lDate INTEGER,mText TEXT,lShortCut INTEGER,lDontAutoDelete INTEGER,CRC INTEGER,bIsGroup INTEGER,lParentID INTEGER,QuickPasteText TEXT,clipOrder REAL,clipGroupOrder REAL,globalShortCut INTEGER,lastPasteDate INTEGER,stickyClipOrder REAL,stickyClipGroupOrder REAL,MoveToGroupShortCut INTEGER,GlobalMoveToGroupShortCut INTEGER); CREATE TABLE Data(lID INTEGER PRIMARY KEY,lParentID INTEGER)");
    CClip existing;existing.m_stickyClipOrder=5;existing.m_stickyClipGroupOrder=6;
    Check(existing.AddToMainTable(),"seed old sticky");
    CClip::m_LastAddedCRC=987;CClip::m_lastAddedID=1;
}
int Count(const char* table) {
    auto q=theApp.m_db.execQuery(StrF("SELECT count(*) AS n FROM %s",table));return q.getIntField("n");
}
double Sticky(int id,const char* column) {
    auto q=theApp.m_db.execQuery(StrF("SELECT %s FROM Main WHERE lID=%d",column,id));return q.getFloatField(column);
}
void FailedSave(const char* trigger,bool failData) {
    Reset();if(trigger)theApp.m_db.execDML(trigger);
    CClip clip;clip.m_addToDbStickyEnum=AddToDbStickyEnum::REPLACE_TOP_STICKY;clip.failData=failData;
    Check(!clip.AddToDB(false),"injected save fails");
    Check(Count("Main")==1 && Count("Data")==0,"no partial Main or Data survives");
    Check(Sticky(1,"stickyClipOrder")==5,"old sticky remains on rollback");
    Check(clip.m_id==-1 && CClip::m_LastAddedCRC==987 && CClip::m_lastAddedID==1,"rollback restores last-added identity");
}
int main() {
    try {
        FailedSave("CREATE TRIGGER reject_insert BEFORE INSERT ON Main BEGIN SELECT RAISE(ABORT,'main failure'); END",false);
        FailedSave(nullptr,true);
        FailedSave("CREATE TRIGGER reject_unpin BEFORE UPDATE ON Main WHEN NEW.lID=1 BEGIN SELECT RAISE(ABORT,'unpin failure'); END",false);
        for(int parent:{-1,10}) {
            Reset();
            theApp.m_db.execDML("SAVEPOINT CallerTransaction");
            CClip clip;clip.m_parentId=parent;clip.m_addToDbStickyEnum=AddToDbStickyEnum::REPLACE_TOP_STICKY;
            Check(clip.AddToDB(false),"replace save succeeds inside caller transaction");
            const char* column=parent<0?"stickyClipOrder":"stickyClipGroupOrder";
            Check(Count("Main")==2 && Count("Data")==1,"Main and Data saved together");
            Check(Sticky(1,column)==INVALID_STICKY,"old sticky removed in matching domain");
            Check(Sticky(clip.m_id,column)==(parent<0?10:20),"new sticky uses matching domain");
            const char* other=parent<0?"stickyClipGroupOrder":"stickyClipOrder";
            Check(Sticky(clip.m_id,other)==INVALID_STICKY,"other sticky domain remains untouched");
            theApp.m_db.execDML("ROLLBACK TO CallerTransaction; RELEASE CallerTransaction");
            Check(Count("Main")==1 && Count("Data")==0 && Sticky(1,column)==(parent<0?5:6),"caller rollback includes nested savepoint");
        }
    } catch(const std::exception& e) { std::cerr<<e.what()<<'\n'; return 1; }
    std::cout<<"production clip save/replace SQLite transaction checks passed\n";
}
'''


def main():
    adapter = PRELUDE.replace("struct CTime {", "struct CTime { CTime& operator=(long long) { return *this; }")
    exception = r'''
struct CppSQLite3Exception : std::runtime_error {
    using std::runtime_error::runtime_error;
    const char* errorMessage() const { return what(); }
};
'''
    adapter = adapter.replace('using Handle =', exception + '\nusing Handle =')
    adapter = adapter.replace('throw std::runtime_error(sqlite3_errmsg(db))',
                              'throw CppSQLite3Exception(sqlite3_errmsg(db))')
    adapter = adapter.replace('void execDML() { if (sqlite3_step(statement.get()) != SQLITE_DONE) throw CppSQLite3Exception(sqlite3_errmsg(db)); }',
                              'int execDML() { if (sqlite3_step(statement.get()) != SQLITE_DONE) throw CppSQLite3Exception(sqlite3_errmsg(db)); return sqlite3_changes(db); }')
    adapter = adapter.replace('struct CClip {', EXTRA + '\nstruct CClip {' + MEMBERS)
    adapter = adapter.replace('int m_LastAddedCRC = 0, m_lastAddedID = 0;',
                              'static DWORD m_LastAddedCRC; static int m_lastAddedID;')
    adapter += '\nDWORD CClip::m_LastAddedCRC=0; int CClip::m_lastAddedID=-1;\n'
    source = (ROOT / 'src/Clip.cpp').read_text()
    names = ['EscapeSqlLiteral', 'CClip::AddToMainTable', 'CClip::AddToDB',
             'CClip::MakeStickyTop', 'CClip::MakeStickyLast']
    code = adapter + '\n'.join(definition(source, name) for name in names)
    # This overload has the same name as the instance unpin method.
    code += '\n' + definition(source[source.index('bool CClip::RemoveStickySetting(int clipId,'):],
                              'CClip::RemoveStickySetting') + TESTS
    library = ctypes.util.find_library('sqlite3')
    if not library:
        raise RuntimeError('SQLite shared library unavailable')
    with tempfile.TemporaryDirectory(prefix='ditto-save-transaction-') as temp:
        cpp, binary = Path(temp) / 'test.cpp', Path(temp) / 'test'
        cpp.write_text(code)
        subprocess.run(['g++', '-std=c++17', '-Wall', '-Wextra', '-Werror', '-pedantic',
                        '-I', str(ROOT / 'src'), str(cpp), '-l:' + library, '-o', str(binary)], check=True)
        subprocess.run([str(binary)], check=True)


if __name__ == '__main__':
    main()
