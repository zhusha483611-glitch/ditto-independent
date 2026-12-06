#include "stdafx.h"
#include "QPasteWndThread.h"
#include "Misc.h"
#include "Options.h"
#include "QPasteWnd.h"
#include "cp_main.h"
#include <vector>
#include <algorithm>
#include "DatabaseUtilities.h"

CQPasteWndThread::CQPasteWndThread(void)
{
	m_rowHeight = 0;
	m_threadName = "CQPasteWndThread";
    m_waitTimeout = ONE_HOUR * 12;

    m_SearchingEvent = CreateEvent(NULL, TRUE, FALSE, _T(""));

    for(int eventEnum = 0; eventEnum < ECQPASTEWNDTHREADEVENTS_COUNT; eventEnum++)
    {
        AddEvent(eventEnum);
    }
}

CQPasteWndThread::~CQPasteWndThread(void)
{
    CloseHandle(m_SearchingEvent);
}

void CQPasteWndThread::OnTimeOut(void *param)
{
}

void CQPasteWndThread::OnEvent(int eventId, void *param)
{
	DWORD startTick = GetTickCount();
	Log(StrF(_T("Start of OnEvent, eventId: %s"), EnumName((eCQPasteWndThreadEvents)eventId)));

    switch((eCQPasteWndThreadEvents)eventId)
    {
        case DO_SET_LIST_COUNT:
            OnSetListCount(param);
            break;
        case LOAD_ACCELERATORS:
            OnLoadAccelerators(param);
            break;
        case UNLOAD_ACCELERATORS:
            OnUnloadAccelerators(param);
            break;
        case LOAD_ITEMS:
            OnLoadItems(param);
            break;
        case LOAD_EXTRA_DATA:
            OnLoadExtraData(param);
            break;
    }

	DWORD length = GetTickCount() - startTick;
	Log(StrF(_T("End of OnEvent, eventId: %s, Time: %d(ms)"), EnumName((eCQPasteWndThreadEvents)eventId), length));
}

void CQPasteWndThread::SetSearchSql(const CString& sql, const CString& /*countSql*/, ULONG_PTR generation)
{
	ATL::CCritSecLock csLock(m_queryLock.m_sect);
	++m_cancelEpoch;
	m_dbPath = GetDBName();
	m_sql = sql;
	m_sqlGeneration = generation;
}

void CQPasteWndThread::ResumeSearch(ULONG_PTR generation, bool needsCount)
{
	++m_cancelEpoch;
	ATL::CCritSecLock csLock(m_queryLock.m_sect);
	m_sqlGeneration = generation;
	if (needsCount)
	{
		m_countGeneration = generation;
		m_countPending = true;
		ResetEvent(m_SearchingEvent);
		FireSetListCount();
	}
}

namespace
{
struct SnapshotCancellation
{
	const std::atomic<ULONG_PTR>* epoch;
	ULONG_PTR expected;
	static int Busy(void* context, int attempts)
	{
		if (Check(context) || attempts >= 100)
			return 0;
		Sleep(10);
		return 1;
	}

	static int Check(void* context)
	{
		auto* cancellation = static_cast<SnapshotCancellation*>(context);
		return cancellation->epoch->load() != cancellation->expected;
	}
};
}

bool CQPasteWndThread::EnsureOrderedIds(CQPasteWnd* pasteWnd, const CString& sql,
	const CString& dbPath, ULONG_PTR generation, ULONG_PTR epoch)
{
	{
		ATL::CCritSecLock csLock(pasteWnd->m_CritSection.m_sect);
		if (generation != pasteWnd->m_queryGeneration || pasteWnd->m_bStopQuery ||
			m_cancelEpoch.load() != epoch || dbPath != GetDBName())
			return false;
		if (pasteWnd->m_orderedIdsReady)
			return true;
	}

	std::vector<int> ids;
	std::map<int, int> positions;
	{
		// This cursor owns a separate read-only connection: its read snapshot
		// cannot hold the shared connection mutex needed by UI writes.
		SnapshotCancellation cancellation{&m_cancelEpoch, epoch};
		CppSQLite3DB readDb;
		readDb.openReadOnly(dbPath);
		readDb.SetProgressHandler(&SnapshotCancellation::Check, &cancellation);
		readDb.SetBusyHandler(&SnapshotCancellation::Busy, &cancellation);
		CppSQLite3Query q = readDb.execQuery(_T("SELECT lID FROM (") + sql + _T(")"));
		while (!q.eof())
		{
			if (m_cancelEpoch.load() != epoch)
				return false;
			int id = q.getIntField(_T("lID"));
			positions.emplace(id, (int)ids.size());
			ids.push_back(id);
			q.nextRow();
		}
	}

	ATL::CCritSecLock csLock(pasteWnd->m_CritSection.m_sect);
	if (generation != pasteWnd->m_queryGeneration || pasteWnd->m_bStopQuery ||
			m_cancelEpoch.load() != epoch || dbPath != GetDBName())
		return false;
	pasteWnd->m_orderedIds.swap(ids);
	pasteWnd->m_orderedIdPositions.swap(positions);
	pasteWnd->m_orderedIdsReady = true;
	return true;
}

void CQPasteWndThread::OnSetListCount(void *param)
{
	CQPasteWnd* pasteWnd = (CQPasteWnd*)param;
	CString sql;
	CString dbPath;
	ULONG_PTR epoch;
	ULONG_PTR generation;
	{
		ATL::CCritSecLock csLock(m_queryLock.m_sect);
		sql = m_sql;
		dbPath = m_dbPath;
		epoch = m_cancelEpoch.load();
		generation = m_countGeneration;
	}

	try
	{
		if (EnsureOrderedIds(pasteWnd, sql, dbPath, generation, epoch))
		{
			ATL::CCritSecLock csLock(pasteWnd->m_CritSection.m_sect);
			if (generation == pasteWnd->m_queryGeneration && !pasteWnd->m_bStopQuery &&
				m_cancelEpoch.load() == epoch && dbPath == GetDBName())
				::PostMessage(pasteWnd->m_hWnd, NM_SET_LIST_COUNT,
					(WPARAM)pasteWnd->m_orderedIds.size(), (LPARAM)generation);
		}
	}
	CATCH_SQLITE_EXCEPTION

	// A stale count cannot release a waiter for a newer queued query.
	ATL::CCritSecLock csLock(pasteWnd->m_CritSection.m_sect);
	ATL::CCritSecLock queryLock(m_queryLock.m_sect);
	if (m_countGeneration == generation)
		m_countPending = false;
	if (pasteWnd->m_loadItems.empty() &&
		(generation == pasteWnd->m_queryGeneration || pasteWnd->m_bStopQuery))
		SetEvent(m_SearchingEvent);
}

void CQPasteWndThread::OnLoadItems(void *param)
{
	CQPasteWnd* pasteWnd = (CQPasteWnd*)param;
	ResetEvent(m_SearchingEvent);

	while (true)
	{
		CString sql;
		CString dbPath;
		ULONG_PTR epoch;
		ULONG_PTR generation;
		CPoint loadItem;
		{
			// Always acquire the cache lock before the SQL snapshot lock.
			ATL::CCritSecLock csLock(pasteWnd->m_CritSection.m_sect);
			if (pasteWnd->m_bStopQuery || pasteWnd->m_loadItems.empty())
				break;
			ATL::CCritSecLock queryLock(m_queryLock.m_sect);
			generation = m_sqlGeneration;
			if (generation != pasteWnd->m_queryGeneration)
				break;
			sql = m_sql;
			dbPath = m_dbPath;
			epoch = m_cancelEpoch.load();
			loadItem = pasteWnd->m_loadItems.front();
			pasteWnd->m_loadItems.pop_front();
		}

		const bool firstLoad = loadItem.x == -1;
		bool cancelled = false;
		try
		{
			if (!EnsureOrderedIds(pasteWnd, sql, dbPath, generation, epoch))
				continue;

			std::vector<int> pageIds;
			const int start = max(loadItem.x, 0);
			{
				ATL::CCritSecLock csLock(pasteWnd->m_CritSection.m_sect);
				if (generation != pasteWnd->m_queryGeneration || pasteWnd->m_bStopQuery ||
					m_cancelEpoch.load() != epoch || dbPath != GetDBName())
					continue;
				const int end = min(max(loadItem.y, start), (int)pasteWnd->m_orderedIds.size());
				if (start < end)
					pageIds.assign(pasteWnd->m_orderedIds.begin() + start, pasteWnd->m_orderedIds.begin() + end);
			}

			// Read content in bounded batches, but place each row by the frozen
			// ID sequence, never by a new live ORDER BY/OFFSET result.
			for (size_t batch = 0; batch < pageIds.size(); batch += 256)
			{
				const size_t end = min(batch + 256, pageIds.size());
				CString pageSql = _T("SELECT * FROM Main WHERE lID IN (");
				for (size_t i = batch; i < end; i++)
					pageSql += StrF(i == batch ? _T("%d") : _T(",%d"), pageIds[i]);
				pageSql += _T(")");
				std::map<int, CMainTable> rows;
				{
					SnapshotCancellation cancellation{&m_cancelEpoch, epoch};
					CppSQLite3DB readDb;
					readDb.openReadOnly(dbPath);
					readDb.SetProgressHandler(&SnapshotCancellation::Check, &cancellation);
					readDb.SetBusyHandler(&SnapshotCancellation::Busy, &cancellation);
					CppSQLite3Query q = readDb.execQuery(pageSql);
					while (!q.eof())
					{
						CMainTable table;
						CQPasteWnd::FillMainTable(table, q);
						rows.emplace(table.m_lID, table);
						q.nextRow();
					}
				}
				ATL::CCritSecLock csLock(pasteWnd->m_CritSection.m_sect);
				if (generation != pasteWnd->m_queryGeneration || pasteWnd->m_bStopQuery ||
					m_cancelEpoch.load() != epoch || dbPath != GetDBName())
				{
					cancelled = true;
					break;
				}
				if (rows.size() != end - batch)
				{
					// A member was deleted externally. Rebuild the entire view,
					// rather than leaving an actionable row with no content.
					::PostMessage(pasteWnd->m_hWnd, NM_REFRESH_ROW, (WPARAM)-3, (LPARAM)generation);
					cancelled = true;
					break;
				}
				for (size_t i = batch; i < end; i++)
				{
					const int pos = start + (int)i;
					if (pos >= (int)pasteWnd->m_listItems.size())
						pasteWnd->m_listItems.resize(pos + 1);
					pasteWnd->m_listItems[pos] = rows.at(pageIds[i]);
				}
			}

			ATL::CCritSecLock csLock(pasteWnd->m_CritSection.m_sect);
			if (!cancelled && generation == pasteWnd->m_queryGeneration && !pasteWnd->m_bStopQuery &&
				m_cancelEpoch.load() == epoch && dbPath == GetDBName())
			{
				::PostMessage(pasteWnd->m_hWnd, NM_REFRESH_ROW, firstLoad ? -2 : -1, (LPARAM)generation);
				if (firstLoad)
				{
					{
						ATL::CCritSecLock queryLock(m_queryLock.m_sect);
						m_countGeneration = generation;
						m_countPending = true;
					}
					FireSetListCount();
					FireLoadAccelerators();
				}
			}
		}
		catch (CppSQLite3Exception& e)
		{
			Log(StrF(_T("OnLoadItems - SQLITE Exception %d - %s"), e.errorCode(), e.errorMessage()));
		}
	}

	{
		ATL::CCritSecLock csLock(pasteWnd->m_CritSection.m_sect);
		ATL::CCritSecLock queryLock(m_queryLock.m_sect);
		if (pasteWnd->m_loadItems.empty() &&
			(!m_countPending || m_countGeneration != pasteWnd->m_queryGeneration || pasteWnd->m_bStopQuery))
			SetEvent(m_SearchingEvent);
	}
}

void ReduceMapItems(CF_DibTypeMap &mapItem, CCriticalSection &critSection, CString mapName)
{
	ATL::CCritSecLock csLock(critSection.m_sect);

	int maxSize = 50;
	int reduceToSize = 30;

	if (mapItem.size() > maxSize)
	{
		//create a vector so we can sort and keep the last x number of events
		vector<INT64> counterArray;
		for (CF_DibTypeMap::iterator iterDib = mapItem.begin(); iterDib != mapItem.end(); iterDib++)
		{
			counterArray.push_back(iterDib->second.m_counter);
		}
		std::sort(counterArray.begin(), counterArray.end());
		counterArray.erase(counterArray.begin(), counterArray.end() - reduceToSize);

		//remove the oldest x number if bitmaps
		for (CF_DibTypeMap::iterator iterDib = mapItem.begin(); iterDib != mapItem.end();)
		{
			if (std::binary_search(counterArray.begin(), counterArray.end(), iterDib->second.m_counter) == false)
			{
				Log(StrF(_T("reduced size of %s cache, Id: %d, Row: %d"), mapName, iterDib->second.m_parentId, iterDib->second.m_clipRow));

				mapItem.erase(iterDib++);
			}
			else
			{
				++iterDib;
			}
		}

		Log(StrF(_T("reduced size of %s cache, count: %d"), mapName, mapItem.size()));
	}
}

// NOTE (b, SKIPPED): coalescing the per-row theApp.GetClipData loop below
// into one windowed IN-query fetch was judged NOT obviously safe, so the loop
// shape is unchanged. Reasons: per-row failures are contained today (GetClipData
// catches internally per call, plus a CF_DIB->PNG fallback second query), while
// a batched cursor would need a new outer try/catch -- a new crash vector
// through CEventThread::RunThread, which has no handler. The loop also relies
// on per-item m_clipRow freshness, per-type NO-caches, and interleaved GDI
// scaling (GetDibFittingToHeight) whose redistribution is not behavior-neutral.
// Follow-up: batch only the Data fetch for visible rows behind the same
// per-row fallback/cache insertion, measured against a large DB first.
void CQPasteWndThread::OnLoadExtraData(void *param)
{
    ResetEvent(m_SearchingEvent);

    CQPasteWnd *pasteWnd = (CQPasteWnd*)param;

    Log(_T("Start of load extra data, Bitmaps/rtf"));

    std::list<CClipFormatQListCtrl> localFormats;
	{
		ATL::CCritSecLock csLock(pasteWnd->m_CritSection.m_sect);

		for (std::list<CClipFormatQListCtrl>::iterator it = pasteWnd->m_ExtraDataLoadItems.begin(); it != pasteWnd->m_ExtraDataLoadItems.end(); it++)
		{
			localFormats.push_back(*it);
		}
	    pasteWnd->m_ExtraDataLoadItems.clear();
	}
	
	for (std::list<CClipFormatQListCtrl>::iterator it = localFormats.begin(); it != localFormats.end(); it++)
    {
		bool loadClip = true;

		if (it->m_cfType == CF_DIB)
		{
			ATL::CCritSecLock csLock(pasteWnd->m_CritSection.m_sect);

			CF_DibTypeMap::iterator iterDib = pasteWnd->m_cf_dibCache.find(it->m_parentId);
			if (iterDib != pasteWnd->m_cf_dibCache.end())
			{
				loadClip = false;
			}
			else
			{
				CF_NoDibTypeMap::iterator iterNoDib = pasteWnd->m_cf_NO_dibCache.find(it->m_parentId);
				if (iterNoDib != pasteWnd->m_cf_NO_dibCache.end())
				{
					loadClip = false;
				}
			}
		}
		else if (it->m_cfType == theApp.m_RTFFormat)
		{
			ATL::CCritSecLock csLock(pasteWnd->m_CritSection.m_sect);

			CF_DibTypeMap::iterator iterDib = pasteWnd->m_cf_rtfCache.find(it->m_parentId);
			if (iterDib != pasteWnd->m_cf_rtfCache.end())
			{
				loadClip = false;
			}
			else
			{
				CF_NoDibTypeMap::iterator iterNoRtf = pasteWnd->m_cf_NO_rtfCache.find(it->m_parentId);
				if (iterNoRtf != pasteWnd->m_cf_NO_rtfCache.end())
				{
					loadClip = false;
				}
			}
		}

		if (loadClip)
		{
			DWORD startLoadClipData = GetTickCount();

			BOOL foundClipData = theApp.GetClipData(it->m_parentId, *it);
			if (foundClipData == false &&
				it->m_cfType == CF_DIB)
			{
				it->Free();
				it->m_cfType = theApp.m_PNG_Format;

				foundClipData = theApp.GetClipData(it->m_parentId, *it);
			}

			if (foundClipData)
			{
				DWORD timeTook = GetTickCount() - startLoadClipData;
				if (timeTook > 20)
				{
					Log(StrF(_T("GetClipData for clip %d, took: %d"), it->m_parentId, timeTook));
				}

				if (it->m_cfType == CF_DIB ||
					it->m_cfType == theApp.m_PNG_Format)
				{
					DWORD startConvertImage = GetTickCount();

					HDC dc = GetDC(NULL);

					it->GetDibFittingToHeight(CDC::FromHandle(dc), m_rowHeight);

					ReleaseDC(NULL, dc);

					DWORD timeTook = GetTickCount() - startConvertImage;
					if (timeTook > 20)
					{
						Log(StrF(_T("GetDibFittingToHeight for clip %d, took: %d"), it->m_parentId, GetTickCount() - startConvertImage));
					}

					{
						ATL::CCritSecLock csLock(pasteWnd->m_CritSection.m_sect);

						pasteWnd->m_cf_dibCache[it->m_parentId] = *it;
						//the cache now owns the format data, set it to delete the data in the destructor
						pasteWnd->m_cf_dibCache[it->m_parentId].m_autoDeleteData = true;

						Log(StrF(_T("Loaded, extra data for clipId: %d, Row: %d image cache count: %d"), it->m_parentId, it->m_clipRow, pasteWnd->m_cf_dibCache.size()));
					}
				}
				else if (it->m_cfType == theApp.m_RTFFormat)
				{
					ATL::CCritSecLock csLock(pasteWnd->m_CritSection.m_sect);

					pasteWnd->m_cf_rtfCache[it->m_parentId] = *it;
					it->m_autoDeleteData = false;
					//the cache now owns the format data, set it to delete the data in the destructor
					pasteWnd->m_cf_rtfCache[it->m_parentId].m_autoDeleteData = true;

					Log(StrF(_T("Loaded, extra data for clip %d, rtf cache count: %d"), it->m_parentId, pasteWnd->m_cf_rtfCache.size()));
				}

				::PostMessage(pasteWnd->m_hWnd, NM_REFRESH_ROW_EXTRA_DATA, it->m_parentId, it->m_clipRow);
			}
			else
			{
				ATL::CCritSecLock csLock(pasteWnd->m_CritSection.m_sect);

				if (it->m_cfType == CF_DIB ||
					it->m_cfType == theApp.m_PNG_Format)
				{
					pasteWnd->m_cf_NO_dibCache[it->m_parentId] = true;
				}
				else if (it->m_cfType == theApp.m_RTFFormat)
				{
					pasteWnd->m_cf_NO_rtfCache[it->m_parentId] = true;
				}
			}
		}

		if (it->m_cfType == CF_DIB)
		{
			ReduceMapItems(pasteWnd->m_cf_dibCache, pasteWnd->m_CritSection, _T("image"));
		}
		else if (it->m_cfType == theApp.m_RTFFormat)
		{
			ReduceMapItems(pasteWnd->m_cf_rtfCache, pasteWnd->m_CritSection, _T("rtf"));
		}
    }

    SetEvent(m_SearchingEvent);
    Log(_T("End of load extra data, Bitmaps/rtf"));
}

// NOTE (c, SKIPPED): merging the two accelerator SELECTs
// (LoadAcceleratorKeys: lShortCut > 0, MoveToGroupShortCut > 0) into the main
// paged pass was judged NOT obviously safe, so this stays a separate queued
// event. Reasons: the counts/rows use different filters (accels are global,
// not search-scoped -- reloading them per search is wasteful but harmless),
// folding them into the page SQL would change SQL shapes (out of scope), and
// running them synchronously inside the page fill would re-serialize global
// hotkey loading onto first paint -- the opposite of (a). Follow-up: skip
// the reload when no shortcut-bearing row changed, or move it off first load.
void CQPasteWndThread::OnLoadAccelerators(void *param)
{
    CQPasteWnd *pasteWnd = (CQPasteWnd*)param;
    pasteWnd->RefreshListAccelerators(TRUE);
}

void CQPasteWndThread::OnUnloadAccelerators(void *param)
{
    CQPasteWnd *pasteWnd = (CQPasteWnd*)param;
    pasteWnd->RefreshListAccelerators(FALSE);
}

CString CQPasteWndThread::EnumName(eCQPasteWndThreadEvents e)
{
	switch(e)
	{
	case DO_SET_LIST_COUNT:
		return _T("Load List Count");
	case LOAD_ACCELERATORS:
		return _T("Load Accelerators");
	case UNLOAD_ACCELERATORS:
		return _T("Unload Accelerators");
	case LOAD_ITEMS:
		return _T("Load clips");
	case LOAD_EXTRA_DATA:
		return _T("Load Extra Data (rtf/bitmaps)");
	}

	return _T("");
}