#pragma once
#include "EventThread.h"
#include "sqlite/CppSQLite3.h"
#include <atomic>

class CQPasteWnd;

class CQPasteWndThread: public CEventThread
{
public:
    CQPasteWndThread(void);
    ~CQPasteWndThread(void);

    enum eCQPasteWndThreadEvents
    {
		DO_SET_LIST_COUNT, 
		LOAD_ACCELERATORS, 
		UNLOAD_ACCELERATORS, 
		LOAD_ITEMS, 
		LOAD_EXTRA_DATA, 

        ECQPASTEWNDTHREADEVENTS_COUNT  //must be last

    };

    void FireSetListCount()
    {
        FireEvent(DO_SET_LIST_COUNT);
    }
    void FireLoadItems(bool firstLoad)
    {
        FireEvent(LOAD_ITEMS);
    }
    void FireLoadExtraData(int rowHeight)
    {
		m_rowHeight = rowHeight;
        FireEvent(LOAD_EXTRA_DATA);
    }
    void FireLoadAccelerators()
    {
        FireEvent(LOAD_ACCELERATORS);
    }
    void FireUnloadAccelerators()
    {
        FireEvent(UNLOAD_ACCELERATORS);
    }

    HANDLE m_SearchingEvent;

	void SetRowHeight(int height) { m_rowHeight = height; }
    void CancelSearch() { ++m_cancelEpoch; }
    void SetSearchSql(const CString& sql, const CString& countSql, ULONG_PTR generation);
	void ResumeSearch(ULONG_PTR generation, bool needsCount);

protected:
    virtual void OnEvent(int eventId, void *param);
    virtual void OnTimeOut(void *param);

    bool EnsureOrderedIds(CQPasteWnd* pasteWnd, const CString& sql, const CString& dbPath, ULONG_PTR generation, ULONG_PTR epoch);
    void OnSetListCount(void *param);
    void OnLoadItems(void *param);
    void OnLoadExtraData(void *param);
	//void ReduceMapItems(CF_DibTypeMap mapItem, CCriticalSection &critSection, CString mapName);
    void OnLoadAccelerators(void *param);
    void OnUnloadAccelerators(void *param);

	CString EnumName(eCQPasteWndThreadEvents e);

	int m_rowHeight;

    std::atomic<ULONG_PTR> m_cancelEpoch{0};
    CString m_dbPath;
    CString m_sql;
	CCriticalSection m_queryLock;
	ULONG_PTR m_sqlGeneration = 0;
	ULONG_PTR m_countGeneration = 0;
	bool m_countPending = false;
};
