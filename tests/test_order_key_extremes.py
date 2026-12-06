#!/usr/bin/env python3
"""Exercise production order allocation against SQLite at numeric boundaries.

Portable adapters cover SQL execution and persistence; Windows/MFC integration
remain outside this test; allocation repair and failure rollback are exercised.
"""
from pathlib import Path
import ctypes.util
import subprocess
import tempfile

from test_clip_duplicates import function
from test_clip_order_behavior import PRELUDE, TESTS as ORDER_TESTS, definition

ROOT = Path(__file__).resolve().parents[1]

BATCH_ADAPTER = r'''
using BOOL=int;using UINT=unsigned;using DWORD=unsigned;using LPVOID=void*;
#define TRUE 1
#define FALSE 0
#define UPDATE_AFTER_PASTE_SELECT_CLIP 1
DWORD GetTickCount(){return 0;}
struct CEvent { CEvent(bool,bool,const char*,void*){} void ResetEvent(){} void SetEvent(){} };
struct CClipIDs {
    std::vector<int> values;
    int GetSize()const{return static_cast<int>(values.size());}
    int GetCount()const{return GetSize();}
    int ElementAt(int i)const{return values[i];}
    BOOL MoveTo(long parent,double first,double increment);
};
struct CGetSetOptions {static bool m_bUpdateTimeOnPaste;static bool m_refreshViewAfterPasting;};
bool CGetSetOptions::m_bUpdateTimeOnPaste=true;bool CGetSetOptions::m_refreshViewAfterPasting=false;
struct CProcessPaste {
    struct MarkAsPastedData {CClipIDs ids;bool pastedFromGroup;bool updateClipOrder;};
    static UINT MarkAsPastedThread(LPVOID param);
};
'''

CASES = r'''
double Allocate(int parent, bool sticky, bool higher) {
    CClip c;
    if(sticky)return higher?CClip::GetNewTopSticky(parent,1):CClip::GetNewLastSticky(parent,1);
    return higher?CClip::GetNewOrder(parent,1):c.GetNewLastOrder(parent,1);
}
void TestFiniteAllocation() {
    for(int parent:{-1,10})for(bool sticky:{false,true})for(bool higher:{false,true}) {
        const double sign=higher?1.0:-1.0;
        for(double magnitude:{10.0,9007199254740992.0,1.0e300}) {
            Reset();double edge=sign*magnitude;
            Add(10,parent,edge-sign*4,sticky);Add(20,parent,edge,sticky);
            // A different group must not affect a group-local allocation.
            if(parent>=0)Add(30,20,sign*1.0e301,sticky);
            const double allocated=Allocate(parent,sticky,higher);
            Check(std::isfinite(allocated),"allocated key stays finite");
            if(!sticky || edge>INVALID_STICKY)Check(higher?allocated>edge:allocated<edge,"allocation advances beyond finite endpoint");
            Check(!sticky || allocated!=INVALID_STICKY,"sticky allocation never uses unpinned sentinel");
            if(magnitude==10.0)Check(allocated==edge+sign,"ordinary integer spacing preserved");
            Add(1,parent,allocated,sticky);
            auto ids=Ids(parent,sticky,parent<0?"lParentID=-1":"1");
            Check(higher?ids.front()==1:ids.back()==1,"persisted newly allocated key reaches requested end");
            auto c=Load(1);
            double persisted=sticky?(parent<0?c.m_stickyClipOrder:c.m_stickyClipGroupOrder):(parent<0?c.m_clipOrder:c.m_clipGroupOrder);
            Check(persisted==allocated,"allocated representable key survives persistence");
        }
    }
}
void TestStickySentinelAndZero() {
    for(int parent:{-1,10})for(bool higher:{false,true}) {
        Reset();double edge=INVALID_STICKY+(higher?-1.0:1.0);
        Add(10,parent,edge,true);
        double allocated=Allocate(parent,true,higher);
        Check(allocated!=INVALID_STICKY,"sticky sentinel skipped in both directions");
        Check(allocated>INVALID_STICKY,"allocated sticky key stays above unpinned sentinel");
        Add(1,parent,allocated,true);Add(99,parent,100,false);auto ids=Ids(parent,true);
        auto visible=theApp.m_db.execQuery(StrF("SELECT lID FROM Main WHERE lParentID=%d ORDER BY %s DESC,bIsGroup ASC,%s DESC,lID DESC",parent,parent<0?"stickyClipOrder":"stickyClipGroupOrder",parent<0?"clipOrder":"clipGroupOrder"));
        std::vector<int> full;while(!visible.eof()){full.push_back(visible.getIntField("lID"));visible.nextRow();}
        Check(full.back()==99,"all pinned items precede unpinned items after repair");
        Check(ids.size()==2 && (higher?ids.front()==1:ids.back()==1),"new sticky remains pinned at requested end");
        Reset();Add(10,parent,higher?-1.0:1.0,true);
        allocated=Allocate(parent,true,higher);
        Check(allocated==(higher?1.0:-1.0),"legacy sticky zero skip preserved");
    }
}
void TestBatchPersistenceAndFailure() {
    for(int parent:{-1,10}) {
        Reset();Add(1,parent,1.9999996);Add(2,parent,1.0);Add(3,20,parent>=0?1.0e300:0.5);
        theApp.notifications.clear();
        auto data=new CProcessPaste::MarkAsPastedData{{{2}},parent>=0,true};
        Check(CProcessPaste::MarkAsPastedThread(data)==TRUE,"paste order update succeeds");
        const double key=parent<0?Load(2).m_clipOrder:Load(2).m_clipGroupOrder;
        Check(key==1.9999996+1.0,"paste writes precise allocated double in actual parent domain");
        Check(theApp.notifications==std::vector<int>({2}),"paste notifies after success");
        Check(Load(3).m_clipGroupOrder==(parent>=0?1.0e300:0.5),"unrelated group key untouched");
        theApp.m_db.execDML("CREATE TRIGGER reject_batch BEFORE UPDATE ON Main WHEN NEW.lID=2 BEGIN SELECT RAISE(ABORT,'paste failure'); END");
        theApp.notifications.clear();auto before1=Load(1),before2=Load(2);
        data=new CProcessPaste::MarkAsPastedData{{{1,2}},parent>=0,true};
        Check(CProcessPaste::MarkAsPastedThread(data)==FALSE,"paste batch failure reported");
        Check(Load(1).m_clipOrder==before1.m_clipOrder && Load(1).m_clipGroupOrder==before1.m_clipGroupOrder && Load(2).m_clipOrder==before2.m_clipOrder && Load(2).m_clipGroupOrder==before2.m_clipGroupOrder,"paste batch rollback includes earlier item");
        Check(theApp.notifications.empty(),"failed batch never notifies success");
    }
    Reset();Add(1,10,1.9999996);Add(2,-1,1.0);
    CClipIDs ids{{2}};Check(ids.MoveTo(10,0,1)==TRUE,"move to group succeeds");
    Check(Load(2).m_clipGroupOrder==1.9999996+1.0,"group move binds precise double");
    Reset();Add(1,-1,1);Add(2,-1,2);Add(3,10,3);
    theApp.m_db.execDML("CREATE TRIGGER reject_move BEFORE UPDATE ON Main WHEN NEW.lID=1 BEGIN SELECT RAISE(ABORT,'move failure'); END");
    ids.values={1,2};Check(ids.MoveTo(10,0,1)==FALSE,"group move batch failure reported");
    Check(Load(1).m_parentId==-1 && Load(2).m_parentId==-1,"group move rolls back whole batch");
}
void TestEndpointAndNormalizationRollback() {
    for(int parent:{-1,10})for(bool sticky:{false,true})for(bool higher:{false,true}) {
        Reset();Add(20,parent,higher?std::numeric_limits<double>::max():-std::numeric_limits<double>::max(),sticky);Add(1,parent,1,sticky);
        auto c=Load(1);Check(c.SetOrderEndpoint(parent,sticky,higher),"endpoint allocation plus persistence succeeds");
        auto ids=Ids(parent,sticky);Check(higher?ids.front()==1:ids.back()==1,"atomic endpoint reaches requested visible end");
        Reset();Add(20,parent,higher?std::numeric_limits<double>::max():-std::numeric_limits<double>::max(),sticky);Add(1,parent,1,sticky);
        auto before=Load(20);c=Load(1);
        const char* column=sticky?(parent<0?"stickyClipOrder":"stickyClipGroupOrder"):(parent<0?"clipOrder":"clipGroupOrder");
        const double rejected=higher?3.0:(sticky?-1.0:0.0);
        theApp.m_db.execDML(StrF("CREATE TRIGGER reject_endpoint BEFORE UPDATE ON Main WHEN NEW.lID=1 AND NEW.%s=%.0f BEGIN SELECT RAISE(ABORT,'endpoint failure'); END",column,rejected));
        Check(!c.SetOrderEndpoint(parent,sticky,higher),"endpoint rebase failure surfaced");
        auto after=Load(20);Check(before.m_clipOrder==after.m_clipOrder && before.m_clipGroupOrder==after.m_clipGroupOrder && before.m_stickyClipOrder==after.m_stickyClipOrder && before.m_stickyClipGroupOrder==after.m_stickyClipGroupOrder,"failed endpoint rolls back other domain keys");
    }
}
void TestNullAllocation() {
    for(int parent:{-1,10})for(bool higher:{false,true}) {
        Reset();Add(1,parent,1);Add(2,parent,2);
        const char* column=parent<0?"clipOrder":"clipGroupOrder";
        theApp.m_db.execDML(StrF("UPDATE Main SET %s=NULL WHERE lID=1",column));
        const double allocated=Allocate(parent,false,higher);Add(3,parent,allocated);
        const auto ids=Ids(parent,false);
        Check(higher?ids.front()==3:ids.back()==3,"new normal endpoint crosses historical NULL rows");
    }
}
void TestEmptyAndExhaustedEndpoints() {
    for(int parent:{-1,10})for(bool sticky:{false,true})for(bool higher:{false,true}) {
        Reset();Check(Allocate(parent,sticky,higher)==(sticky?1.0:0.0),"empty defaults preserved");
        double edge=higher?std::numeric_limits<double>::max():-std::numeric_limits<double>::max();
        Add(10,parent,edge,sticky);
        double allocated=Allocate(parent,sticky,higher);
        Check(std::isfinite(allocated),"exhausted endpoint allocation stays finite");
        Add(1,parent,allocated,sticky);auto ids=Ids(parent,sticky);
        Check(higher?ids.front()==1:ids.back()==1,"exhausted endpoint operation reaches visible requested end");
    }
}
int main() {
    try {TestFiniteAllocation();TestStickySentinelAndZero();TestEmptyAndExhaustedEndpoints();TestEndpointAndNormalizationRollback();TestBatchPersistenceAndFailure();TestNullAllocation();}
    catch(const std::exception& e) {std::cerr<<"FAIL "<<e.what()<<'\n';return 1;}
    std::cout<<"production SQLite key allocation passed (four domains, sentinel/zero, 2^53, large finite, persistence); exhausted endpoints repaired transactionally\n";
}
'''


def main():
    cpp = (ROOT / 'src/Clip.cpp').read_text()
    prelude = PRELUDE.replace('#include <cmath>', '#include <cmath>\n#include <limits>')
    prelude = prelude.replace('using TCHAR = char;', 'using TCHAR = char;\n#define CPPSQLITE_ERROR 1000\nstruct CppSQLite3Exception : std::runtime_error { CppSQLite3Exception(int,char* message,bool) : std::runtime_error(message) {} };')
    prelude = prelude.replace('struct App { Database m_db; } theApp;', 'struct App { Database m_db; std::vector<int> notifications; void RefreshClipInUI(int id,int){notifications.push_back(id);} } theApp;')
    prelude = prelude.replace('    int execDML(const char* sql)', '    template<class... Args> int execDMLEx(const char* sql, Args... args) { return execDML(StrF(sql,args...)); }\n    int execDML(const char* sql)')
    prelude = prelude.replace('    double getFloatField(const char* name) const', '''    const char* getStringField(const char* name) const { return reinterpret_cast<const char*>(sqlite3_column_text(statement.get(),Index(name))); }
    double getFloatField(const char* name) const''')
    prelude = prelude.replace('    long long lastRowId() const', '''    template<class... Args> CppSQLite3Query execQueryEx(const char* sql, Args... args) { return execQuery(StrF(sql,args...)); }
    long long lastRowId() const''')
    prelude = prelude.replace('    bool AddToMainTable();', '''    static double GetNewTopSticky(int parentId,int clipId);
    static double GetNewLastSticky(int parentId,int clipId);
    static double GetNewOrder(int parentId,int clipId);
    double GetNewLastOrder(int parentId,int clipId);
    bool SetOrderEndpoint(int parentId,bool sticky,bool first);
    bool AddToMainTable();''')
    production = function(cpp, 'static void NormalizeOrderDomain') + function(cpp, 'static double AllocateOrderKey')
    for name in ('GetNewTopSticky', 'GetNewLastSticky', 'GetNewOrder', 'GetNewLastOrder'):
        production += function(cpp, 'double CClip::' + name + '(')
    for name in ('EscapeSqlLiteral', 'CClip::AddToMainTable', 'CClip::ModifyMainTable', 'CClip::SetOrderEndpoint'):
        production += definition(cpp, name)
    helpers = ORDER_TESTS[:ORDER_TESTS.index('void TestFourDomains()')]
    production += function((ROOT / 'src/ClipIds.cpp').read_text(), 'BOOL CClipIDs::MoveTo(')
    production += function((ROOT / 'src/ProcessPaste.cpp').read_text(), 'UINT CProcessPaste::MarkAsPastedThread(')
    program = prelude + BATCH_ADAPTER + production + helpers + CASES
    library = ctypes.util.find_library('sqlite3')
    if not library:
        raise RuntimeError('SQLite shared library unavailable')
    with tempfile.TemporaryDirectory(prefix='ditto-order-extremes-') as temp:
        source, binary = Path(temp) / 'keys.cpp', Path(temp) / 'keys'
        source.write_text(program)
        subprocess.run(['g++', '-std=c++17', '-Wall', '-Wextra', '-Werror', '-pedantic',
                        '-I', str(ROOT / 'src'), str(source), '-l:' + library,
                        '-o', str(binary)], check=True)
        subprocess.run([str(binary)], check=True)


if __name__ == '__main__':
    main()
