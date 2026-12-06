// Clip.cpp: implementations of the Clip interfaces
//
//////////////////////////////////////////////////////////////////////

#include "stdafx.h"
#include "CP_Main.h"
#include "Clip.h"
#include "DatabaseUtilities.h"
#include "Crc32Dynamic.h"
#include "sqlite\CppSQLite3.h"
#include "..\Shared\TextConvert.h"
#include "zlib.h"
#include "Misc.h"
#include "Md5.h"
#include "ChaiScriptOnCopy.h"
#include "DittoChaiScript.h"
#include "ImageHelper.h"

#include <Mmsystem.h>
#include <memory>
#include <cmath>
#include <climits>
#include <vector>

#include "Path.h"
#include <set>

#ifdef _DEBUG
#undef THIS_FILE
static char THIS_FILE[]=__FILE__;
#define new DEBUG_NEW
#endif


/*----------------------------------------------------------------------------*\
COleDataObjectEx
\*----------------------------------------------------------------------------*/

HGLOBAL COleDataObjectEx::GetGlobalData(CLIPFORMAT cfFormat, LPFORMATETC lpFormatEtc)
{
    HGLOBAL hGlobal = COleDataObject::GetGlobalData(cfFormat, lpFormatEtc);
	if(hGlobal)
	{
		if(!::IsValid(hGlobal))
		{
			Log( StrF(
				_T("COleDataObjectEx::GetGlobalData(\"%s\"): ERROR: Invalid (NULL) data returned."),
				GetFormatName(cfFormat) ) );
			::GlobalFree( hGlobal );
			hGlobal = NULL;
		}
		return hGlobal;
	}
	
	// The data isn't in global memory, so try getting an IStream interface to it.
	STGMEDIUM stg;
	
	if(!GetData(cfFormat, &stg))
	{
		return 0;
	}
	
	switch(stg.tymed)
	{
	case TYMED_HGLOBAL:
		hGlobal = stg.hGlobal;
		break;
		
	case TYMED_ISTREAM:
		{
			UINT            uDataSize;
			LARGE_INTEGER	li;
			ULARGE_INTEGER	uli;
			
			li.HighPart = li.LowPart = 0;
			
			if ( SUCCEEDED( stg.pstm->Seek ( li, STREAM_SEEK_END, &uli )))
			{
				hGlobal = GlobalAlloc(GMEM_MOVEABLE | GMEM_SHARE, uli.LowPart );
				
				void* pv = GlobalLock(hGlobal);
				stg.pstm->Seek(li, STREAM_SEEK_SET, NULL);
				HRESULT result = stg.pstm->Read(pv, uli.LowPart, (PULONG)&uDataSize);
				GlobalUnlock(hGlobal);
				
				if( FAILED(result) )
					hGlobal = GlobalFree(hGlobal);
			}
			break;  // case TYMED_ISTREAM
		}
	} // end switch
	
	ReleaseStgMedium(&stg);
	
	if(hGlobal && !::IsValid(hGlobal))
	{
		Log( StrF(
			_T("COleDataObjectEx::GetGlobalData(\"%s\"): ERROR: Invalid (NULL) data returned."),
			GetFormatName(cfFormat)));
		::GlobalFree(hGlobal);
		hGlobal = NULL;
	}
	
	return hGlobal;
}

std::shared_ptr<CClipTypes> COleDataObjectEx::GetAvailableTypes()
{
	std::shared_ptr<CClipTypes> types = std::make_shared<CClipTypes>();

	// GetNextFormat API has a bug that cannot find avaliable formats correctly. (ex. CF_DIB)
	// So, Use EnumClipboardFormats API.
	if (!OpenClipboard(theApp.m_MainhWnd))
		return types;

	int format = 0;
	do
	{
		format = EnumClipboardFormats(format);
		// Currently CF_MAX is not valid format
		// See https://learn.microsoft.com/en-us/windows/win32/dataxchg/standard-clipboard-formats
		if (format == 0 || format == CF_MAX)
			continue;
		types->Add(format);
	} while (format != 0);

	CloseClipboard();
	return types;
}

/*----------------------------------------------------------------------------*\
CClipFormat - holds the data of one clip format.
\*----------------------------------------------------------------------------*/
CClipFormat::CClipFormat(CLIPFORMAT cfType, HGLOBAL hgData, int parentId)
{
	m_cfType = cfType;
	m_hgData = hgData;
	m_autoDeleteData = true;
	m_parentId = parentId;
}

CClipFormat::~CClipFormat() 
{ 
	Free(); 
}

void CClipFormat::Clear()
{
	m_cfType = 0;
	m_hgData = 0;
	m_dataId = -1;
	m_parentId = -1;
}

void CClipFormat::Free()
{
	if(m_autoDeleteData && m_hgData)
	{
		m_hgData = ::GlobalFree( m_hgData );
		m_hgData = NULL;
	}
}

Gdiplus::Bitmap *CClipFormat::CreateGdiplusBitmap()
{
	if (this->m_cfType != CF_DIB && this->m_cfType != theApp.m_PNG_Format)
		return NULL;

	Gdiplus::Bitmap *gdipBitmap;
	if (this->m_cfType == theApp.m_PNG_Format)
		gdipBitmap = PNGImageHelper::GdipImageFromHGLOBAL(this->m_hgData);
	else
		gdipBitmap = DIBImageHelper::GdipImageFromHGLOBAL(this->m_hgData);

	return gdipBitmap;
}

/*----------------------------------------------------------------------------*\
CClipFormats - holds an array of CClipFormat
\*----------------------------------------------------------------------------*/
// returns a pointer to the CClipFormat in this array which matches the given type
//  or NULL if that type doesn't exist in this array.
CClipFormat* CClipFormats::FindFormat(UINT cfType)
{
	CClipFormat* pCF;
	INT_PTR count = GetSize();

	for(int i=0; i < count; i++)
	{
		pCF = &ElementAt(i);
		if(pCF->m_cfType == cfType)
			return pCF;
	}
	return NULL;
}

bool CClipFormats::RemoveFormat(CLIPFORMAT cfType)
{
	bool removed = false;
	CClipFormat* pCF;
	INT_PTR count = GetSize();

	for (int i = 0; i < count; i++)
	{
		pCF = &ElementAt(i);
		if (pCF->m_cfType == cfType)
		{
			this->RemoveAt(i);
			removed = true;
			break;
		}
	}
	return removed;
}




/*----------------------------------------------------------------------------*\
CClip - holds multiple CClipFormats and CopyClipboard() statistics
\*----------------------------------------------------------------------------*/

DWORD CClip::m_LastAddedCRC = 0;
int CClip::m_lastAddedID = -1;

CClip::CClip() : 
	m_id(-1), 
	m_CRC(0),
	m_parentId(-1),
	m_dontAutoDelete(FALSE),
	m_shortCut(0),
	m_bIsGroup(FALSE),
	m_param1(0),
	m_clipOrder(0),
	m_stickyClipOrder(INVALID_STICKY),
	m_stickyClipGroupOrder(INVALID_STICKY),
	m_clipGroupOrder(0),
	m_globalShortCut(FALSE),
	m_moveToGroupShortCut(0),
	m_globalMoveToGroupShortCut(FALSE)
{
	m_copyReason = CopyReasonEnum::COPY_TO_UNKOWN;
	m_addToDbStickyEnum = AddToDbStickyEnum::INVALID;
}

CClip::~CClip()
{
	EmptyFormats();
}

void CClip::Clear()
{
	m_id = -1;
	m_Time = 0;
	m_Desc = "";
	m_CRC = 0;
	m_parentId = -1;
	m_dontAutoDelete = FALSE;
	m_shortCut = 0;
	m_bIsGroup = FALSE;
	m_csQuickPaste = "";
	m_param1 = 0;
	m_globalShortCut = FALSE;
	m_moveToGroupShortCut = 0;
	m_globalMoveToGroupShortCut = 0;
	
	EmptyFormats();
}

const CClip& CClip::operator=(const CClip &clip)
{
	const CClipFormat* pCF;

	m_id = clip.m_id;
	m_Time = clip.m_Time;
	m_lastPasteDate = clip.m_lastPasteDate;
	m_CRC = clip.m_CRC;
	m_parentId = clip.m_parentId;
	m_dontAutoDelete = clip.m_dontAutoDelete;
	m_shortCut = clip.m_shortCut;
	m_bIsGroup = clip.m_bIsGroup;
	m_csQuickPaste = clip.m_csQuickPaste;
	m_moveToGroupShortCut = clip.m_moveToGroupShortCut;
	m_globalMoveToGroupShortCut = clip.m_globalMoveToGroupShortCut;

	INT_PTR nCount = clip.m_Formats.GetSize();
	
	for(int i = 0; i < nCount; i++)
	{
		pCF = &clip.m_Formats.GetData()[i];

		LPVOID pvData = GlobalLock(pCF->m_hgData);
		if(pvData)
		{
			AddFormat(pCF->m_cfType, pvData, (UINT)GlobalSize(pCF->m_hgData));
		}
		GlobalUnlock(pCF->m_hgData);
	}

	//Set this after since in could get the wrong description in AddFormat
	m_Desc = clip.m_Desc;

	return *this;
}

void CClip::EmptyFormats()
{
	// free global memory in m_Formats
	for(INT_PTR i = m_Formats.GetSize()-1; i >= 0; i--)
	{
		m_Formats[i].Free();
		m_Formats.RemoveAt(i);
	}
}

// Adds a new Format to this Clip by copying the given data.
bool CClip::AddFormat(CLIPFORMAT cfType, void* pData, UINT nLen, bool setDesc)
{
	ASSERT(pData && nLen);
	HGLOBAL hGlobal = ::NewGlobalP(pData, nLen);
	ASSERT(hGlobal);

	// update the Clip statistics
	m_Time = m_Time.GetCurrentTime();

	if (setDesc)
	{
		if (cfType != CF_UNICODETEXT || !SetDescFromText(hGlobal, true))
			SetDescFromType();
	}
	
	CClipFormat format(cfType,hGlobal);
	CClipFormat *pFormat;
	
	pFormat = m_Formats.FindFormat(cfType);
	// if the format type already exists as part of this clip, replace the data
	if(pFormat)
	{
		pFormat->Free();
		pFormat->m_hgData = format.m_hgData;
	}
	else
	{
		m_Formats.Add(format);
	}
	
	format.m_hgData = 0; // now owned by m_Formats
	return true;
}

// Fills this CClip with the contents of the clipboard.
int CClip::LoadFromClipboard(CClipTypes* pClipTypes, bool checkClipboardIgnore, CString activeApp, CString activeAppTitle)
{
	if(pClipTypes == NULL || pClipTypes->GetSize() == 0)
	{
		ASSERT(0); // this feature is not currently used... it is an error if it is.
		Log(_T("no types were given to accept, skipping this clipboard change"));
		return FALSE;
	}

	COleDataObjectEx oleData;
	CClipTypes* pTypes = pClipTypes;

	// m_Formats should be empty when this is called.
	ASSERT(m_Formats.GetSize() == 0);

	// If the data is supposed to be private, then return
	if (::IsClipboardFormatAvailable(theApp.m_cfIgnoreClipboard))
	{
		Log(_T("Clipboard ignore type is on the clipboard, skipping this clipboard change"));
		return FALSE;
	}
	
	if (CGetSetOptions::m_enforceClipboardIgnoreFormats)
	{
		//https://learn.microsoft.com/en-us/windows/win32/dataxchg/clipboard-formats
		if (::IsClipboardFormatAvailable(theApp.m_excludeClipboardContentFromMonitorProcessing))
		{
			Log(_T("ExcludeClipboardContentFromMonitorProcessing type is on the clipboard, skipping this clipboard change"));
			return FALSE;
		}
	}

	//If we are saving a multi paste then delay us connecting to the clipboard
	//to allow the ctrl-v to do a paste
	if(::IsClipboardFormatAvailable(theApp.m_cfDelaySavingData))
	{
		Log(_T("Delay clipboard type is on the clipboard, delaying 1500 ms to allow ctrl-v to work"));
		Sleep(1500);
	}

	//Attach to the clipboard
	if(!oleData.AttachClipboard())
	{
		Log(_T("failed to attache to clipboard, skipping this clipboard change"));
		ASSERT(0); // does this ever happen?
		return FALSE;
	}
	
	oleData.EnsureClipboardObject();

	//https://learn.microsoft.com/en-us/windows/win32/dataxchg/clipboard-formats
	if (CGetSetOptions::m_enforceClipboardIgnoreFormats &&
		oleData.IsDataAvailable(theApp.m_canIncludeInClipboardHistory))
	{
		HGLOBAL includeInHistory = oleData.GetGlobalData(theApp.m_canIncludeInClipboardHistory);
		if (includeInHistory != nullptr)
		{
			bool doReturn = false;

			DWORD* data = static_cast<DWORD*>(GlobalLock(includeInHistory));
			if (data != nullptr)
			{			
				if(*data == 0)
				{
					Log(_T("CanIncludeInClipboardHistory is 0, skipping this clipboard change"));
					doReturn = true;
				}

				GlobalUnlock(includeInHistory);				
			}

			GlobalFree(includeInHistory);
			if (doReturn)
			{
				oleData.Release();
				return FALSE;
			}
		}
	}
		
	m_Desc = "[Ditto Error] BAD DESCRIPTION";
	
	// Get Description String
	// NOTE: We make sure that the description always corresponds to the
	//  data saved by using the exact same globalmem instance as the source
	//  for both... i.e. we only fetch the description format type once.
	CClipFormat cfDesc;
	bool bIsDescSet = false;

	cfDesc.m_cfType = CF_UNICODETEXT;	
	if(oleData.IsDataAvailable(cfDesc.m_cfType))
	{
		for (int i = 0; i < 10; i++)
		{
			cfDesc.m_hgData = oleData.GetGlobalData(cfDesc.m_cfType);
			if (cfDesc.m_hgData == NULL)
			{
				Log(StrF(_T("Tried to set description from cf_unicode, data is NULL, try: %d"), i+1));
			}
			else
			{
				break;
			}
			Sleep(10);
		}
		bIsDescSet = SetDescFromText(cfDesc.m_hgData, true);

		Log(StrF(_T("Tried to set description from cf_unicode text, Set: %d, Desc: [%s]"), bIsDescSet, m_Desc.Left(30)));
	}

	if(bIsDescSet == false)
	{
		cfDesc.m_cfType = CF_TEXT;	
		if(oleData.IsDataAvailable(cfDesc.m_cfType))
		{
			for (int i = 0; i < 10; i++)
			{
				cfDesc.m_hgData = oleData.GetGlobalData(cfDesc.m_cfType);
				if (cfDesc.m_hgData == NULL)
				{
					Log(StrF(_T("Tried to set description from cf_text, data is NULL, try: %d"), i + 1));
				}
				else
				{
					break;
				}
				Sleep(10);
			}

			bIsDescSet = SetDescFromText(cfDesc.m_hgData, false);

			Log(StrF(_T("Tried to set description from cf_text text, Set: %d, Desc: [%s]"), bIsDescSet, m_Desc.Left(30)));
		}
	}

	INT_PTR nSize;
	CClipFormat cf;
	INT_PTR numTypes = pTypes->GetSize();

	Log(StrF(_T("Begin enumerating over supported types, Count: %d"), numTypes));

	for(int i = 0; i < numTypes; i++)
	{
		cf.m_cfType = pTypes->ElementAt(i);

		if (cf.m_cfType == CF_DIB &&
			oleData.IsDataAvailable(CF_TEXT) &&
			CGetSetOptions::GetIgnoreAnnoyingCFDIBSet(TRUE).count(activeApp.MakeLower()))
		{
			Log(StrF(_T("Ignore CF_DIB from %s"), activeApp));
			continue;
		}

		BOOL bSuccess = false;
		Log(StrF(_T("Begin try and load type %s"), GetFormatName(cf.m_cfType)));
		
		// is this the description we already fetched?
		if(cf.m_cfType == cfDesc.m_cfType)
		{
			cf = cfDesc;
			cfDesc.m_hgData = 0; // cf owns it now (to go into m_Formats)
		}
		else if(!oleData.IsDataAvailable(cf.m_cfType))
		{
			Log(StrF(_T("End of load - Data is not available for type %s"), GetFormatName(cf.m_cfType)));
			continue;
		}
		else
		{
			for (int tries = 0; tries < 2; tries++)
			{
				cf.m_hgData = oleData.GetGlobalData(cf.m_cfType);
				if (cf.m_hgData != NULL)
					break;

				Log(StrF(_T("Tried to get data for type: %s, data is NULL, try: %d"), GetFormatName(cf.m_cfType), tries + 1));
				Sleep(5);
			}
		}
		
		if(cf.m_hgData)
		{
			nSize = GlobalSize(cf.m_hgData);
			if(nSize > 0)
			{
				if(CGetSetOptions::m_lMaxClipSizeInBytes > 0 && (int)nSize > CGetSetOptions::m_lMaxClipSizeInBytes)
				{
					CString cs;
					cs.Format(_T("Maximum clip size reached max size = %d, clip size = %d"), CGetSetOptions::m_lMaxClipSizeInBytes, nSize);
					Log(cs);

					oleData.Release();
					return -1;
				}

				ASSERT(::IsValid(cf.m_hgData));
				
				m_Formats.Add(cf);
				bSuccess = true;
			}
			else
			{
				ASSERT(FALSE); // a valid GlobalMem with 0 size is strange
				cf.Free();
				Log(StrF(_T("Data length is 0 for type %s"), GetFormatName(cf.m_cfType)));
			}
			cf.m_hgData = 0; // m_Formats owns it now
		}

		Log(StrF(_T("End of load - type %s, Success: %d"), GetFormatName(cf.m_cfType), bSuccess));
	}

	Log(StrF(_T("End enumerating over supported types, Count: %d"), numTypes));
	
	m_Time = CTime::GetCurrentTime();
			
	if(!bIsDescSet)
	{
		SetDescFromType();

		Log(StrF(_T("Setting description from type, Desc: [%s]"), m_Desc.Left(30)));
	}
	
	// if the description was in a type that is not supported,
	//we have to free it since it wasn't added to m_Formats
	if(cfDesc.m_hgData)
	{
		cfDesc.Free();
	}
	
	oleData.Release();
	
	if(m_Formats.GetSize() == 0)
	{
		Log(_T("No clip types were in supported types array"));
		return FALSE;
	}

	bool calledOnCopyScript = false;
	try
	{
		for (auto & listItem : CGetSetOptions::m_copyScripts.m_list)
		{
			if (listItem.m_active)
			{
				Log(StrF(_T("Start of process copy name: %s, script: %s"), listItem.m_name, listItem.m_script));

				ChaiScriptOnCopy onCopy;
				CDittoChaiScript clipData(this, (LPCSTR)CTextConvert::UnicodeToAnsi(activeApp), (LPCSTR)CTextConvert::UnicodeToAnsi(activeAppTitle));
				if (onCopy.ProcessScript(clipData, (LPCSTR)CTextConvert::UnicodeToAnsi(listItem.m_script)) == false)
				{
					Log(StrF(_T("End of process copy name: %s, returned false, not saving this copy to Ditto, last Error: %s"), listItem.m_name, onCopy.m_lastError));

					return -1;
				}

				calledOnCopyScript = true;

				Log(StrF(_T("End of process copy name: %s, returned true, last Error: %s"), listItem.m_name, onCopy.m_lastError));
			}
			else
			{
				Log(StrF(_T("Script is not active, not processing name: %s, script: %s"), listItem.m_name, listItem.m_script));
			}
		}
	}
	catch (CException *ex)
	{
		TCHAR szCause[255];
		ex->GetErrorMessage(szCause, 255);
		CString cs;
		cs.Format(_T("save copy exception: %s"), szCause);
		Log(cs);
	}
	catch (...)
	{
		Log(_T("save copy exception 2"));	
	}

	//copy script could have changed the data, make sure the description matches
	if (calledOnCopyScript)
	{
		auto uString = this->GetUnicodeTextFormat();
		if (uString != _T(""))
		{
			if (uString.GetLength() > CGetSetOptions::m_bDescTextSize)
			{
				m_Desc = uString.Left(CGetSetOptions::m_bDescTextSize);
			}
			else
			{
				m_Desc = uString;
			}
		}
		else
		{
			auto aString = this->GetCFTextTextFormat();
			if (aString != "")
			{
				if (aString.GetLength() > CGetSetOptions::m_bDescTextSize)
				{
					m_Desc = aString.Left(CGetSetOptions::m_bDescTextSize);
				}
				else
				{
					m_Desc = aString;
				}
			}
			else
			{
				SetDescFromType();
			}
		}

		Log(StrF(_T("Called on copy script, this could change the description, regenerated desc: %s"), m_Desc));
	}

	if (this->m_Desc != _T(""))
	{
		std::wstring stringData(this->m_Desc);
		if (CGetSetOptions::m_regexHelper.TextMatchFilters(activeApp, stringData))
		{
			return -1;
		}
	}

	return TRUE;
}

bool CClip::SetDescFromText(HGLOBAL hgData, bool unicode)
{
	if(hgData == 0)
		return false;
	
	bool bRet = false;
	INT_PTR bufLen = 0;

	if(unicode)
	{
		TCHAR* text = (TCHAR *) GlobalLock(hgData);
		bufLen = GlobalSize(hgData);

		m_Desc = CString(text, (int)(bufLen/(sizeof(wchar_t))));
		bRet = true;
	}
	else
	{
		char* text = (char *) GlobalLock(hgData);
		bufLen = GlobalSize(hgData);
	
		m_Desc = CString(text, (int)bufLen);
		bRet = true;
	}
		
	if(bufLen > CGetSetOptions::m_bDescTextSize)
	{
		m_Desc = m_Desc.Left(CGetSetOptions::m_bDescTextSize);
	}
	
	//Unlock the data
	GlobalUnlock(hgData);
	
	return bRet;
}

bool CClip::SetDescFromType()
{
	INT_PTR size = m_Formats.GetSize();
	if(size <= 0)
	{
		return false;
	}

	int nCF_HDROPIndex = -1;
	for(int i = 0; i < size; i++)
	{
		if(m_Formats[i].m_cfType == CF_HDROP)
		{
			nCF_HDROPIndex = i;
		}
	}

	if(nCF_HDROPIndex >= 0)
	{
		using namespace nsPath;

		HDROP drop = (HDROP)GlobalLock(m_Formats[nCF_HDROPIndex].m_hgData);
		int nNumFiles = min(5, DragQueryFile(drop, -1, NULL, 0));

		if(nNumFiles > 1)
			m_Desc = "Copied Files - ";
		else
			m_Desc = "Copied File - ";

		TCHAR file[MAX_PATH];
		
		for(int nFile = 0; nFile < nNumFiles; nFile++)
		{
			if(DragQueryFile(drop, nFile, file, sizeof(file) / sizeof(file[0])) > 0)
			{
				CPath path(file);
				m_Desc += path.GetName();
				m_Desc += " - ";
				m_Desc += file;
				m_Desc += "\n";
			}
		}
		
		GlobalUnlock(m_Formats[nCF_HDROPIndex].m_hgData);
	}
	else
	{
		m_Desc = GetFormatName(m_Formats[0].m_cfType);
	}

	return m_Desc.GetLength() > 0;
}

bool CClip::AddToDB(bool bCheckForDuplicates)
{
	m_Time = CTime::GetCurrentTime().GetTime();
	m_CRC = GenerateCRC();

	CppSQLite3DB::ScopedLock dbLock(theApp.m_db);
	bool bResult;
	try
	{
		if(bCheckForDuplicates &&
			m_parentId < 0)
		{	
			int nID = FindDuplicate();
			if(nID >= 0)
			{
				MakeLatestOrder();
				MakeLatestGroupOrder();

				CString sql;
				
				sql = _T("UPDATE Main SET clipOrder = ? where lID = ?;");
				CppSQLite3Statement update = theApp.m_db.compileStatement(sql);
				update.bind(1, m_clipOrder);
				update.bind(2, nID);
				int ret = update.execDML();

				int groupRet = -1;

				if(m_parentId > -1)
				{
					sql = _T("UPDATE Main SET clipGroupOrder = ? where lID = ?;");
					CppSQLite3Statement groupUpdate = theApp.m_db.compileStatement(sql);
					groupUpdate.bind(1, m_clipGroupOrder);
					groupUpdate.bind(2, nID);
					groupRet = groupUpdate.execDML();
				}


				m_id = nID;

				Log(StrF(_T("Found duplicate clip in db, Id: %d, ParentId: %d crc: %d, NewOrder: %f, GroupOrder %f, Ret: %d, GroupRet: %d, SQL: %s"), 
										nID, m_parentId, m_CRC, m_clipOrder, m_clipGroupOrder, ret, groupRet, sql));

				return true;
			}
		}
	}
	CATCH_SQLITE_EXCEPTION_AND_RETURN(false)

	int removeStickySettingClipId = -1;

	const DWORD previousCRC = m_LastAddedCRC;
	const int previousLastId = m_lastAddedID;
	const long previousId = m_id;
	bResult = false;
	try
	{
		theApp.m_db.execDML(_T("SAVEPOINT Ditto_AddClip"));
		try
		{
			if (m_addToDbStickyEnum == AddToDbStickyEnum::MAKE_TOP_STICKY)
			{
				MakeStickyTop(m_parentId);
			}
			else if (m_addToDbStickyEnum == AddToDbStickyEnum::MAKE_LAST_STICKY)
			{
				MakeStickyLast(m_parentId);
			}
			else if (m_addToDbStickyEnum == AddToDbStickyEnum::REPLACE_TOP_STICKY)
			{
				MakeStickyTop(m_parentId);
				removeStickySettingClipId = GetExistingTopStickyClipId(m_parentId);
			}

			bResult = AddToMainTable() && AddToDataTable();
			if (bResult && removeStickySettingClipId > 0)
				bResult = RemoveStickySetting(removeStickySettingClipId, m_parentId);
			if (!bResult)
				theApp.m_db.execDML(_T("ROLLBACK TO Ditto_AddClip"));
			theApp.m_db.execDML(_T("RELEASE Ditto_AddClip"));
		}
		catch (...)
		{
			theApp.m_db.execDML(_T("ROLLBACK TO Ditto_AddClip"));
			theApp.m_db.execDML(_T("RELEASE Ditto_AddClip"));
			throw;
		}
	}
	catch (CppSQLite3Exception& e)
	{
		Log(StrF(_T("Add clip transaction failed - %s"), e.errorMessage()));
		bResult = false;
	}
	if (!bResult)
	{
		m_LastAddedCRC = previousCRC;
		m_lastAddedID = previousLastId;
		m_id = previousId;
	}
	else if (!CGetSetOptions::m_csPlaySoundOnCopy.IsEmpty())
	{
		PlaySound(CGetSetOptions::m_csPlaySoundOnCopy, NULL, SND_FILENAME|SND_ASYNC);
	}

	// should be emptied by AddToDataTable

	return bResult;
}

// Compare the same normalized bytes used by GenerateCRC, but do not treat
// a 32-bit checksum collision (or different format boundaries) as identity.
static bool GetComparableFormatData(const CClipFormat& format, std::vector<BYTE>& bytes)
{
	const BYTE* data = static_cast<const BYTE*>(GlobalLock(format.m_hgData));
	if (data == NULL)
		return false;

	size_t length = GlobalSize(format.m_hgData);
	if (CGetSetOptions::GetAdjustClipsForCRC() && format.m_cfType == theApp.m_RTFFormat)
	{
		const void* end = memchr(data, 0, length);
		size_t textLength = end ? static_cast<const BYTE*>(end) - data : length;
		if (textLength > INT_MAX)
		{
			GlobalUnlock(format.m_hgData);
			return false;
		}
		CStringA text(reinterpret_cast<const char*>(data), static_cast<int>(textLength));
		RemoveRTFSection(text, "{\\*\\datastore");
		DeleteParamFromRTF(text, "\\rsid", true);
		DeleteParamFromRTF(text, "\\insrsid", true);
		DeleteParamFromRTF(text, "\\mdispDef1", false);
		const BYTE* normalized = reinterpret_cast<const BYTE*>(static_cast<LPCSTR>(text));
		bytes.assign(normalized, normalized + text.GetLength());
	}
	else
	{
		if (CGetSetOptions::GetAdjustClipsForCRC())
		{
			if (format.m_cfType == CF_TEXT)
			{
				const void* end = memchr(data, 0, length);
				if (end)
					length = static_cast<const BYTE*>(end) - data + 1;
			}
			else if (format.m_cfType == CF_UNICODETEXT)
			{
				for (size_t i = 0; i + 1 < length; i += 2)
				{
					if (data[i] == 0 && data[i + 1] == 0)
					{
						length = i + 2;
						break;
					}
				}
			}
		}
		bytes.assign(data, data + length);
	}
	GlobalUnlock(format.m_hgData);
	return true;
}

bool CClip::HasSameFormats(int clipId)
{
	CClip candidate;
	if (!candidate.LoadFormats(clipId) || candidate.m_Formats.GetSize() != m_Formats.GetSize())
		return false;

	std::vector<bool> matched(candidate.m_Formats.GetSize(), false);
	for (INT_PTR i = 0; i < m_Formats.GetSize(); i++)
	{
		std::vector<BYTE> bytes;
		if (!GetComparableFormatData(m_Formats[i], bytes))
			return false;

		bool found = false;
		for (INT_PTR j = 0; j < candidate.m_Formats.GetSize(); j++)
		{
			if (!matched[j] && candidate.m_Formats[j].m_cfType == m_Formats[i].m_cfType)
			{
				std::vector<BYTE> existing;
				if (GetComparableFormatData(candidate.m_Formats[j], existing) && bytes == existing)
				{
					matched[j] = true;
					found = true;
					break;
				}
			}
		}
		if (!found)
			return false;
	}
	return true;
}

int CClip::FindDuplicate()
{
	try
	{
		if (CGetSetOptions::m_bAllowDuplicates)
		{
			if (!CGetSetOptions::m_allowBackToBackDuplicates &&
				m_CRC == m_LastAddedCRC && HasSameFormats(m_lastAddedID))
				return m_lastAddedID;
		}
		else
		{
			CppSQLite3Query q = theApp.m_db.execQueryEx(_T("SELECT lID FROM Main WHERE CRC = %d ORDER BY lID DESC"), m_CRC);
			while (!q.eof())
			{
				int id = q.getIntField(_T("lID"));
				if (HasSameFormats(id))
					return id;
				q.nextRow();
			}
		}
	}
	CATCH_SQLITE_EXCEPTION

	return -1;
}


DWORD CClip::GenerateCRC()
{
	CClipFormat* pCF;
	DWORD dwCRC = 0xFFFFFFFF;

	CCrc32Dynamic *pCrc32 = new CCrc32Dynamic;
	if(pCrc32)
	{
		auto addBytes = [&](const unsigned char* data, size_t length)
		{
			while (length > 0)
			{
				DWORD count = length > static_cast<DWORD>(-1) ? static_cast<DWORD>(-1) : static_cast<DWORD>(length);
				pCrc32->GenerateCrc32(const_cast<LPBYTE>(data), count, dwCRC);
				data += count;
				length -= count;
			}
		};
		//Generate a CRC value for all copied data

		INT_PTR size = m_Formats.GetSize();
		for(int i = 0; i < size ; i++)
		{
			pCF = & m_Formats.ElementAt(i);
			
			const unsigned char *Data = (const unsigned char *)GlobalLock(pCF->m_hgData);
			if(Data)
			{
				if (CGetSetOptions::GetAdjustClipsForCRC())
				{
					//Try and remove known things that change in rtf (word and outlook)
					if (pCF->m_cfType == theApp.m_RTFFormat)
					{
						size_t length = GlobalSize(pCF->m_hgData);
						const void* end = memchr(Data, 0, length);
						size_t textLength = end ? static_cast<const unsigned char*>(end) - Data : length;
						// CString uses int lengths; oversized RTF is hashed without normalization.
						if (textLength > INT_MAX)
						{
							addBytes(Data, length);
							GlobalUnlock(pCF->m_hgData);
							continue;
						}
						CStringA CStringData(reinterpret_cast<const char*>(Data),
							static_cast<int>(textLength));

						//In word and outlook I was finding that data in the \\datastore section was always changing, remove this for the crc check
						RemoveRTFSection(CStringData, "{\\*\\datastore");

						//In word and outlook rsid values are always changing, remove these for the crc check
						DeleteParamFromRTF(CStringData, "\\rsid", true);
						DeleteParamFromRTF(CStringData, "\\insrsid", true);
						DeleteParamFromRTF(CStringData, "\\mdispDef1", false);

						addBytes(reinterpret_cast<const unsigned char*>(CStringData.GetBuffer()), CStringData.GetLength());
					}
					else
					{
						//i've seen examble where the text size was 10 but the data size was 20, leading to random crc values
						//try and only check the crc for the actual text
						size_t dataLength = GlobalSize(pCF->m_hgData);
						if (pCF->m_cfType == CF_TEXT)
						{
							const void* end = memchr(Data, 0, dataLength);
							if (end)
								dataLength = static_cast<const unsigned char*>(end) - Data + 1;
						}
						else if (pCF->m_cfType == CF_UNICODETEXT)
						{
							for (size_t offset = 0; offset + 1 < dataLength; offset += 2)
							{
								if (Data[offset] == 0 && Data[offset + 1] == 0)
								{
									dataLength = offset + 2;
									break;
								}
							}
						}
						addBytes(Data, dataLength);
					}
				}
				else
				{
					addBytes(Data, GlobalSize(pCF->m_hgData));
				}
			}
			GlobalUnlock(pCF->m_hgData);
		}

		dwCRC = ~dwCRC;

		delete pCrc32;
	}

	return dwCRC;
}

// These values are embedded in quoted SQL literals by the legacy formatter.
static void EscapeSqlLiteral(CString& value)
{
	value.Replace(_T("'"), _T("''"));
}

// assigns m_ID
bool CClip::AddToMainTable()
{
	try
	{
		EscapeSqlLiteral(m_Desc);
		EscapeSqlLiteral(m_csQuickPaste);

		CString cs;
		cs.Format(_T("INSERT into Main (lDate, mText, lShortCut, lDontAutoDelete, CRC, bIsGroup, lParentID, QuickPasteText, clipOrder, clipGroupOrder, globalShortCut, lastPasteDate, stickyClipOrder, stickyClipGroupOrder, MoveToGroupShortCut, GlobalMoveToGroupShortCut) ")
						_T("values(%lld, '%s', %d, %d, %d, %d, %d, '%s', ?, ?, %d, %lld, ?, ?, %d, %d);"),
							m_Time.GetTime(),
							m_Desc,
							m_shortCut,
							m_dontAutoDelete,
							m_CRC,
							m_bIsGroup,
							m_parentId,
							m_csQuickPaste,
							m_globalShortCut,
							CTime::GetCurrentTime().GetTime(),
							m_moveToGroupShortCut,
							m_globalMoveToGroupShortCut);

		CppSQLite3Statement insert = theApp.m_db.compileStatement(cs);
		insert.bind(1, m_clipOrder);
		insert.bind(2, m_clipGroupOrder);
		insert.bind(3, m_stickyClipOrder);
		insert.bind(4, m_stickyClipGroupOrder);
		insert.execDML();

		m_id = (long)theApp.m_db.lastRowId();

		Log(StrF(_T("Added clip to main table, Id: %d, ParentId: %d Desc: %s, Order: %f, GroupOrder: %f"), m_id, m_parentId, m_Desc, m_clipOrder, m_clipGroupOrder));

		m_LastAddedCRC = m_CRC;
		m_lastAddedID = m_id;
	}
	CATCH_SQLITE_EXCEPTION_AND_RETURN(false)
	
	return true;
}

bool CClip::ModifyMainTable()
{
	bool bRet = false;
	try
	{
		EscapeSqlLiteral(m_Desc);
		EscapeSqlLiteral(m_csQuickPaste);

		CString sql;
		sql.Format(_T("UPDATE Main SET lShortCut = %d, ")
			_T("mText = '%s', ")
			_T("lParentID = %d, ")
			_T("lDontAutoDelete = %d, ")
			_T("QuickPasteText = '%s', ")
			_T("clipOrder = ?, ")
			_T("clipGroupOrder = ?, ")
			_T("globalShortCut = %d, ")
			_T("stickyClipOrder = ?, ")
			_T("stickyClipGroupOrder = ?, ")
			_T("MoveToGroupShortCut = %d, ")
			_T("GlobalMoveToGroupShortCut = %d ")
			_T("WHERE lID = %d;"), 
			m_shortCut, 
			m_Desc, 
			m_parentId, 
			m_dontAutoDelete, 
			m_csQuickPaste,
			m_globalShortCut,
			m_moveToGroupShortCut,
			m_globalMoveToGroupShortCut,
			m_id);

		CppSQLite3Statement update = theApp.m_db.compileStatement(sql);
		update.bind(1, m_clipOrder);
		update.bind(2, m_clipGroupOrder);
		update.bind(3, m_stickyClipOrder);
		update.bind(4, m_stickyClipGroupOrder);
		update.execDML();

		bRet = true;
	}
	CATCH_SQLITE_EXCEPTION_AND_RETURN(false)

	return bRet;
}

bool CClip::ModifyDescription()
{
	bool bRet = false;
	try
	{
		m_Desc.Replace(_T("'"), _T("''"));

		theApp.m_db.execDMLEx(_T("UPDATE Main SET mText = '%s' ")
			_T("WHERE lID = %d;"),
			m_Desc,
			m_id);

		bRet = true;
	}
	CATCH_SQLITE_EXCEPTION_AND_RETURN(false)

		return bRet;
}

// Empties m_Formats as it saves them to the Data Table.
bool CClip::AddToDataTable()
{
	CClipFormat* pCF;

	try
	{
		CppSQLite3Statement stmt = theApp.m_db.compileStatement(_T("insert into Data values (NULL, ?, ?, ?);"));
		
		for(INT_PTR i = m_Formats.GetSize()-1; i >= 0 ; i--)
		{
			pCF = &m_Formats.ElementAt(i);

			CString formatName = GetFormatName(pCF->m_cfType);
			int clipSize = 0;
			
			stmt.bind(1, m_id);
			stmt.bind(2, formatName);

			const unsigned char *Data = (const unsigned char *)GlobalLock(pCF->m_hgData);
			if(Data)
			{
				clipSize = (int)GlobalSize(pCF->m_hgData);
				stmt.bind(3, Data, clipSize);
			}
			GlobalUnlock(pCF->m_hgData);
			
			stmt.execDML();
			stmt.reset();

			pCF->m_dataId = (long)theApp.m_db.lastRowId();

			Log(StrF(_T("Added ClipData to DB, Id: %d, ParentId: %d Type: %s, size: %d"), pCF->m_dataId, m_id, formatName, clipSize));
		}
	}
	CATCH_SQLITE_EXCEPTION_AND_RETURN(false)
		
	return true;
}

// Rebase only the affected order domain, preserving its complete visible order.
// The caller owns a savepoint so partial writes cannot escape on failure.
static void NormalizeOrderDomain(int parentId, bool sticky)
{
	const bool inGroup = parentId >= 0;
	const CString column = sticky ?
		(inGroup ? _T("stickyClipGroupOrder") : _T("stickyClipOrder")) :
		(inGroup ? _T("clipGroupOrder") : _T("clipOrder"));
	const CString normal = inGroup ? _T("clipGroupOrder") : _T("clipOrder");
	CString domain = inGroup ? StrF(_T("lParentID = %d"), parentId) : _T("1");
	if (sticky)
		domain += StrF(_T(" AND %s <> %d"), column, INVALID_STICKY);
	const CString ordering = sticky ?
		StrF(_T("%s DESC, bIsGroup ASC, %s DESC, lID DESC"), column, normal) :
		StrF(_T("%s DESC, lID DESC"), column);
	CString sql;
	sql.Format(_T("WITH ranked AS MATERIALIZED (SELECT lID, COUNT(*) OVER () - ROW_NUMBER() OVER (ORDER BY %s) + 1 AS newOrder FROM Main WHERE %s) ")
		_T("UPDATE Main SET %s = (SELECT newOrder FROM ranked WHERE ranked.lID = Main.lID) WHERE lID IN (SELECT lID FROM ranked)"),
		ordering, domain, column);
	theApp.m_db.execDML(sql);
}

bool CClip::MoveOrder(int parentId, const CString& filter, bool moveUp, const ARRAY* selectedIds)
{
	CppSQLite3DB::ScopedLock dbLock(theApp.m_db);
	bool changed = false;
	const bool inGroup = parentId >= 0;
	const bool sticky = (inGroup ? m_stickyClipGroupOrder : m_stickyClipOrder) != INVALID_STICKY;
	const CString orderColumn = sticky ?
		(inGroup ? _T("stickyClipGroupOrder") : _T("stickyClipOrder")) :
		(inGroup ? _T("clipGroupOrder") : _T("clipOrder"));
	const CString normalColumn = inGroup ? _T("clipGroupOrder") : _T("clipOrder");
	double& currentOrder = sticky ? (inGroup ? m_stickyClipGroupOrder : m_stickyClipOrder) :
		(inGroup ? m_clipGroupOrder : m_clipOrder);
	const double previousOrder = currentOrder;
	double& normalOrder = inGroup ? m_clipGroupOrder : m_clipOrder;
	const double previousNormalOrder = normalOrder;

	CString domain;
	domain.Format(_T("%s %s %d"), inGroup ? _T("stickyClipGroupOrder") : _T("stickyClipOrder"),
		sticky ? _T("<>") : _T("="), INVALID_STICKY);
	if (inGroup)
		domain += StrF(_T(" AND lParentID = %d"), parentId);
	if (!sticky)
		domain += StrF(_T(" AND bIsGroup = %d"), m_bIsGroup);

	CString visible = domain;
	if (!filter.IsEmpty())
		visible += _T(" AND (") + filter + _T(")");

	// Swapping adjacent keys does not consume fractional key precision. If
	// tied keys cannot be swapped, normalize the complete ordering domain
	// first, including hidden rows, and retry with the same visible filter.
	theApp.m_db.execDML(_T("SAVEPOINT Ditto_MoveOrder"));
	try
	{
		bool hasNullOrder = false;
		{
			CppSQLite3Query q = theApp.m_db.execQuery(StrF(
				_T("SELECT lID FROM Main WHERE %s AND (%s IS NULL OR %s IS NULL) LIMIT 1"), domain, orderColumn, normalColumn));
			hasNullOrder = !q.eof();
		}
		if (hasNullOrder)
		{
			NormalizeOrderDomain(parentId, false);
			if (sticky)
				NormalizeOrderDomain(parentId, true);
			CppSQLite3Query q = theApp.m_db.execQuery(StrF(_T("SELECT %s, %s FROM Main WHERE lID = %d"), orderColumn, normalColumn, m_id));
			if (!q.eof())
			{
				currentOrder = q.getFloatField(orderColumn);
				normalOrder = q.getFloatField(normalColumn);
			}
		}
		for (int attempt = 0; attempt < 2; attempt++)
		{
			CString sql;
			const TCHAR* direction = moveUp ? _T("ASC") : _T("DESC");
			const TCHAR* relation = moveUp ? _T(">") : _T("<");
			if (sticky)
			{
				sql.Format(_T("SELECT lID, %s FROM Main WHERE %s AND (%s, -bIsGroup, %s, lID) %s (?, ?, ?, ?) ORDER BY %s %s, bIsGroup %s, %s %s, lID %s LIMIT 1"),
					orderColumn, visible, orderColumn, normalColumn, relation,
					orderColumn, direction, moveUp ? _T("DESC") : _T("ASC"), normalColumn, direction, direction);
			}
			else
			{
				sql.Format(_T("SELECT lID, %s FROM Main WHERE %s AND (%s, lID) %s (?, ?) ORDER BY %s %s, lID %s LIMIT 1"),
					orderColumn, visible, orderColumn, relation, orderColumn, direction, direction);
			}

			int neighborId = -1;
			double neighborOrder = 0;
			{
				CppSQLite3Statement statement = theApp.m_db.compileStatement(sql);
				statement.bind(1, currentOrder);
				if (sticky)
				{
					statement.bind(2, -static_cast<int>(m_bIsGroup));
					statement.bind(3, normalOrder);
					statement.bind(4, m_id);
				}
				else
					statement.bind(2, m_id);
				CppSQLite3Query q = statement.execQuery();
				if (!q.eof())
				{
					neighborId = q.getIntField(_T("lID"));
					neighborOrder = q.getFloatField(orderColumn);
				}
			}
			if (neighborId < 0)
				break;

			// A blocked selection block must not exchange its own members.
			bool selectedNeighbor = false;
			if (selectedIds != NULL)
			{
				for (INT_PTR i = 0; i < selectedIds->GetCount(); i++)
				{
					if ((*selectedIds)[static_cast<int>(i)] == neighborId)
					{
						selectedNeighbor = true;
						break;
					}
				}
			}
			if (selectedNeighbor)
				break;

			// Swapping a key shared by another row can cross a whole tie block.
			bool uniqueKeys = false;
			{
				sql.Format(_T("SELECT lID FROM Main WHERE %s AND %s IN (?, ?) AND lID NOT IN (?, ?) LIMIT 1"),
					domain, orderColumn);
				CppSQLite3Statement statement = theApp.m_db.compileStatement(sql);
				statement.bind(1, currentOrder);
				statement.bind(2, neighborOrder);
				statement.bind(3, m_id);
				statement.bind(4, neighborId);
				CppSQLite3Query q = statement.execQuery();
				uniqueKeys = q.eof();
			}
			if (uniqueKeys && currentOrder != neighborOrder && std::isfinite(currentOrder) && std::isfinite(neighborOrder))
			{
				sql.Format(_T("UPDATE Main SET %s = ? WHERE lID = ?"), orderColumn);
				CppSQLite3Statement update = theApp.m_db.compileStatement(sql);
				update.bind(1, currentOrder);
				update.bind(2, neighborId);
				update.execDML();
				update.reset();
				update.bind(1, neighborOrder);
				update.bind(2, m_id);
				update.execDML();
				currentOrder = neighborOrder;
				changed = true;
				break;
			}

			std::vector<int> ids;
			{
				sql.Format(_T("SELECT lID FROM Main WHERE %s ORDER BY %s DESC, bIsGroup ASC, %s DESC, lID DESC"),
					domain, orderColumn, normalColumn);
				CppSQLite3Query q = theApp.m_db.execQuery(sql);
				while (!q.eof())
				{
					ids.push_back(q.getIntField(_T("lID")));
					q.nextRow();
				}
			}
			sql.Format(_T("UPDATE Main SET %s = ? WHERE lID = ?"), orderColumn);
			CppSQLite3Statement update = theApp.m_db.compileStatement(sql);
			for (size_t i = 0; i < ids.size(); i++)
			{
				double order = static_cast<double>(ids.size() - i);
				update.bind(1, order);
				update.bind(2, ids[i]);
				update.execDML();
				update.reset();
				if (ids[i] == m_id)
					currentOrder = order;
			}
		}
		theApp.m_db.execDML(_T("RELEASE Ditto_MoveOrder"));
		return changed;
	}
	catch (...)
	{
		currentOrder = previousOrder;
		normalOrder = previousNormalOrder;
		theApp.m_db.execDML(_T("ROLLBACK TO Ditto_MoveOrder"));
		theApp.m_db.execDML(_T("RELEASE Ditto_MoveOrder"));
		throw;
	}
}

bool CClip::MoveUp(int parentId, const CString& filter, const ARRAY* selectedIds)
{
	try
	{
		return MoveOrder(parentId, filter, true, selectedIds);
	}
	CATCH_SQLITE_EXCEPTION_AND_RETURN(false)
}

bool CClip::MoveDown(int parentId, const CString& filter, const ARRAY* selectedIds)
{
	try
	{
		return MoveOrder(parentId, filter, false, selectedIds);
	}
	CATCH_SQLITE_EXCEPTION_AND_RETURN(false)
}

void CClip::MakeStickyTop(int parentId)
{
	if (parentId < 0)
	{
		m_stickyClipOrder = GetNewTopSticky(parentId, m_id);
	}
	else
	{
		m_stickyClipGroupOrder = GetNewTopSticky(parentId, m_id);
	}
}

void CClip::MakeStickyLast(int parentId)
{
	if (parentId < 0)
	{
		m_stickyClipOrder = GetNewLastSticky(parentId, m_id);
	}
	else
	{
		m_stickyClipGroupOrder = GetNewLastSticky(parentId, m_id);
	}
}

bool CClip::RemoveStickySetting(int parentId)
{
	bool reset = false;
	if (parentId < 0)
	{
		if (m_stickyClipOrder != INVALID_STICKY)
		{
			m_stickyClipOrder = INVALID_STICKY;
			reset = true;
		}
	}
	else
	{
		if (m_stickyClipGroupOrder != INVALID_STICKY)
		{
			m_stickyClipGroupOrder = INVALID_STICKY;
			reset = true;
		}
	}

	return reset;
}

bool CClip::RemoveStickySetting(int clipId, int parentId)
{
	CppSQLite3Statement update = theApp.m_db.compileStatement(parentId < 0 ?
		_T("UPDATE Main SET stickyClipOrder = ? WHERE lID = ?") :
		_T("UPDATE Main SET stickyClipGroupOrder = ? WHERE lID = ?"));
	update.bind(1, static_cast<double>(INVALID_STICKY));
	update.bind(2, clipId);
	return update.execDML() > 0;
}

int CClip::GetExistingTopStickyClipId(int parentId)
{
	int existingTopClipId = -1;

	try
	{
		if (parentId < 0)
		{
			CppSQLite3Query q = theApp.m_db.execQuery(_T("SELECT lID FROM Main WHERE stickyClipOrder <> -(2147483647) ORDER BY stickyClipOrder DESC LIMIT 1"));
			if (q.eof() == false)
			{
				existingTopClipId = q.getIntField(_T("lID"));
			}
		}
		else
		{
			CppSQLite3Query q = theApp.m_db.execQueryEx(_T("SELECT lID FROM Main WHERE lParentID = %d AND stickyClipGroupOrder <> -(2147483647) ORDER BY stickyClipGroupOrder DESC LIMIT 1"), parentId);
			if (q.eof() == false)
			{
				existingTopClipId = q.getIntField(_T("lID"));
			}
		}

	}
	CATCH_SQLITE_EXCEPTION

	return existingTopClipId;
}

// Rebase when there is no finite key at the requested end, or a sticky
// allocation would cross the unpinned sentinel. Never return an unchanged end.
static double AllocateOrderKey(int parentId, bool sticky, bool higher)
{
	CppSQLite3DB::ScopedLock dbLock(theApp.m_db);
	const bool inGroup = parentId >= 0;
	const CString column = sticky ?
		(inGroup ? _T("stickyClipGroupOrder") : _T("stickyClipOrder")) :
		(inGroup ? _T("clipGroupOrder") : _T("clipOrder"));
	CString domain = inGroup ? StrF(_T("lParentID = %d"), parentId) : _T("1");
	if (sticky)
		domain += StrF(_T(" AND %s <> %d"), column, INVALID_STICKY);
	theApp.m_db.execDML(_T("SAVEPOINT Ditto_AllocateOrder"));
	try
	{
		// NULL sorts last in SQLite DESC. Rebase before allocating a new
		// bottom key, otherwise that NULL row would remain below the new key.
		bool normalize = false;
		{
			CppSQLite3Query q = theApp.m_db.execQuery(StrF(
				_T("SELECT lID FROM Main WHERE %s AND %s IS NULL LIMIT 1"), domain, column));
			normalize = !q.eof();
		}
		if (normalize)
			NormalizeOrderDomain(parentId, sticky);
		for (int attempt = 0; attempt < 2; ++attempt)
		{
			double next = sticky ? 1.0 : 0.0;
			bool valid = true;
			{
				CppSQLite3Query q = theApp.m_db.execQuery(StrF(
					_T("SELECT %s FROM Main WHERE %s ORDER BY %s %s LIMIT 1"),
					column, domain, column, higher ? _T("DESC") : _T("ASC")));
				if (!q.eof())
				{
					const double edge = q.getFloatField(column);
					const double step = higher ? 1.0 : -1.0;
					next = edge + step;
					if (next == edge)
						next = std::nextafter(edge, higher ? HUGE_VAL : -HUGE_VAL);
					if (sticky && next == 0.0)
						next += step;
					valid = std::isfinite(next) && (higher ? next > edge : next < edge);
				}
			}
			// An invalid historical sticky key can be at the other endpoint.
			if (sticky)
			{
				CppSQLite3Query q = theApp.m_db.execQuery(StrF(
					_T("SELECT lID FROM Main WHERE %s AND %s <= %d LIMIT 1"), domain, column, INVALID_STICKY));
				valid = valid && next > INVALID_STICKY && q.eof();
			}
			if (valid)
			{
				theApp.m_db.execDML(_T("RELEASE Ditto_AllocateOrder"));
				return next;
			}
			NormalizeOrderDomain(parentId, sticky);
		}
		// With finite integral rebasing this is unreachable for a SQLite-sized
		// domain; surface failure instead of silently returning a stale key.
		throw CppSQLite3Exception(CPPSQLITE_ERROR, const_cast<TCHAR*>(_T("Cannot allocate clip order")), false);
	}
	catch (...)
	{
		theApp.m_db.execDML(_T("ROLLBACK TO Ditto_AllocateOrder"));
		theApp.m_db.execDML(_T("RELEASE Ditto_AllocateOrder"));
		throw;
	}
}

double CClip::GetNewTopSticky(int parentId, int clipId)
{
	(void)clipId;
	return AllocateOrderKey(parentId, true, true);
}

double CClip::GetNewLastSticky(int parentId, int clipId)
{
	(void)clipId;
	return AllocateOrderKey(parentId, true, false);
}

void CClip::MakeLatestOrder()
{
	m_clipOrder = GetNewOrder(-1, m_id);
}

void CClip::MakeLatestGroupOrder()
{
	if(m_parentId > -1)
	{
		m_clipGroupOrder = GetNewOrder(m_parentId, m_id);
	}
}

void CClip::MakeLastOrder()
{
	m_clipOrder = GetNewLastOrder(-1, m_id);
}

void CClip::MakeLastGroupOrder()
{
	if (m_parentId > -1)
	{
		m_clipGroupOrder = GetNewLastOrder(m_parentId, m_id);
	}
}

double CClip::GetNewOrder(int parentId, int clipId)
{
	(void)clipId;
	return AllocateOrderKey(parentId, false, true);
}

double CClip::GetNewLastOrder(int parentId, int clipId)
{
	(void)clipId;
	return AllocateOrderKey(parentId, false, false);
}

// UI endpoint actions allocate and persist under the same lock/savepoint.
// This also rolls back a domain rebase when persisting the target fails.
bool CClip::SetOrderEndpoint(int parentId, bool sticky, bool first)
{
	CppSQLite3DB::ScopedLock dbLock(theApp.m_db);
	double& order = sticky ? (parentId < 0 ? m_stickyClipOrder : m_stickyClipGroupOrder) :
		(parentId < 0 ? m_clipOrder : m_clipGroupOrder);
	const double previousOrder = order;
	try
	{
		theApp.m_db.execDML(_T("SAVEPOINT Ditto_SetOrderEndpoint"));
		try
		{
			order = AllocateOrderKey(parentId, sticky, first);
			const bool saved = ModifyMainTable();
			if (!saved)
			{
				theApp.m_db.execDML(_T("ROLLBACK TO Ditto_SetOrderEndpoint"));
				order = previousOrder;
			}
			theApp.m_db.execDML(_T("RELEASE Ditto_SetOrderEndpoint"));
			return saved;
		}
		catch (...)
		{
			order = previousOrder;
			theApp.m_db.execDML(_T("ROLLBACK TO Ditto_SetOrderEndpoint"));
			theApp.m_db.execDML(_T("RELEASE Ditto_SetOrderEndpoint"));
			throw;
		}
	}
	CATCH_SQLITE_EXCEPTION_AND_RETURN(false)
}

BOOL CClip::LoadMainTable(int id)
{
	bool bRet = false;
	try
	{
		CppSQLite3Query q = theApp.m_db.execQueryEx(_T("SELECT * FROM Main WHERE lID = %d"), id);

		if(q.eof() == false)
		{
			m_Time = q.getInt64Field(_T("lDate"));
			m_Desc = q.getStringField(_T("mText"));
			m_CRC = q.getIntField(_T("CRC"));
			m_parentId = q.getIntField(_T("lParentID"));
			m_dontAutoDelete = q.getIntField(_T("lDontAutoDelete"));
			m_shortCut = q.getIntField(_T("lShortCut"));
			m_bIsGroup = q.getIntField(_T("bIsGroup"));
			m_csQuickPaste = q.getStringField(_T("QuickPasteText"));
			m_clipOrder = q.getFloatField(_T("clipOrder"));
			m_clipGroupOrder = q.getFloatField(_T("clipGroupOrder"));
			m_globalShortCut = q.getIntField(_T("globalShortCut"));
			m_lastPasteDate = q.getInt64Field(_T("lastPasteDate"));
			m_stickyClipOrder = q.getFloatField(_T("stickyClipOrder"));
			m_stickyClipGroupOrder = q.getFloatField(_T("stickyClipGroupOrder"));
			m_moveToGroupShortCut = q.getIntField(_T("MoveToGroupShortCut"));
			m_globalMoveToGroupShortCut = q.getIntField(_T("GlobalMoveToGroupShortCut"));

			m_id = id;

			bRet = true;
		}
	}
	CATCH_SQLITE_EXCEPTION_AND_RETURN(FALSE)

	return bRet;
}

// STATICS

// Allocates a Global containing the requested Clip Format Data
HGLOBAL CClip::LoadFormat(int id, UINT cfType)
{
	HGLOBAL hGlobal = 0;
	try
	{
		CString csSQL;
		
		csSQL.Format(
			_T("SELECT Data.ooData FROM Data ")
			_T("INNER JOIN Main ON Main.lID = Data.lParentID ")
			_T("WHERE Main.lID = %d ")
			_T("AND Data.strClipBoardFormat = \'%s\'"),
			id,
			GetFormatName(cfType));

		CppSQLite3Query q = theApp.m_db.execQuery(csSQL);

		if(q.eof() == false)
		{
			int nDataLen = 0;
			const unsigned char *cData = q.getBlobField(0, nDataLen);
			if(cData == NULL)
			{
				return false;
			}

			hGlobal = NewGlobalP((LPVOID)cData, nDataLen);
		}
	}
	CATCH_SQLITE_EXCEPTION
		
	return hGlobal;
}

bool CClip::LoadFormats(int id, bool bOnlyLoad_CF_TEXT, bool includeRichTextForTextOnly, int dataId)
{
	DWORD startTick = GetTickCount();
	CClipFormat cf;
	HGLOBAL hGlobal = 0;
	m_Formats.RemoveAll();

	try
	{	
		//Open the data table for all that have the parent id

		//Order by Data.lID so that when generating CRC it's always in the same order as the first time
		//we generated it
		CString csSQL;

		CString textFilter = _T("");
		if(bOnlyLoad_CF_TEXT)
		{
			textFilter = _T("(strClipBoardFormat = 'CF_TEXT' OR strClipBoardFormat = 'CF_UNICODETEXT' OR strClipBoardFormat = 'CF_HDROP'");

			if(includeRichTextForTextOnly)
			{
				textFilter = textFilter + _T(" OR strClipBoardFormat = 'Rich Text Format') AND ");
			}
			else
			{
				textFilter = textFilter + _T(") AND ");
			}
		}

		CString dataIdFilter = _T("");
		if (dataId >= 0)
		{
			dataIdFilter.Format(_T("AND lID = %d "), dataId);


		}

		csSQL.Format(
			_T("SELECT lID, lParentID, strClipBoardFormat, ooData FROM Data ")
			_T("WHERE %s lParentID = %d %s ORDER BY Data.lID desc"), textFilter, id, dataIdFilter);

		CppSQLite3Query q = theApp.m_db.execQuery(csSQL);

		while(q.eof() == false)
		{
			cf.m_dataId = q.getIntField(_T("lID"));
			cf.m_parentId = q.getIntField(_T("lParentID"));
			cf.m_cfType = GetFormatID(q.getStringField(_T("strClipBoardFormat")));
			
			if(bOnlyLoad_CF_TEXT)
			{
				if(cf.m_cfType != CF_TEXT && 
					cf.m_cfType != CF_UNICODETEXT &&
					cf.m_cfType != CF_HDROP &&
					(cf.m_cfType != theApp.m_RTFFormat && !includeRichTextForTextOnly))
				{
					q.nextRow();
					continue;
				}
			}

			int nDataLen = 0;
			const unsigned char *cData = q.getBlobField(_T("ooData"), nDataLen);
			if(cData != NULL)
			{
				hGlobal = NewGlobalP((LPVOID)cData, nDataLen);
			}
			
			cf.m_hgData = hGlobal;
			m_Formats.Add(cf);

			q.nextRow();
		}

		// formats owns all the data
		cf.m_hgData = 0;
	}
	CATCH_SQLITE_EXCEPTION_AND_RETURN(false)
		
	DWORD endTick = GetTickCount();
	if((endTick-startTick) > 150)
		Log(StrF(_T("Paste Timing LoadFormats: %d, ClipId: %d"), endTick-startTick, id));

	return m_Formats.GetSize() > 0;
}

void CClip::LoadTypes(int id, CClipTypes& types)
{
	types.RemoveAll();
	try
	{
		CString csSQL;
		// get formats for Clip "lID" (Main.lID) using the corresponding Main.lDataID
		
		//Order by Data.lID so that when generating CRC it's always in the same order as the first time
		//we generated it
		csSQL.Format(
			_T("SELECT strClipBoardFormat FROM Data ")
			_T("INNER JOIN Main ON Main.lID = Data.lParentID ")
			_T("WHERE Main.lID = %d ORDER BY Data.lID desc"), id);

		CppSQLite3Query q = theApp.m_db.execQuery(csSQL);			

		while(q.eof() == false)
		{		
			types.Add(GetFormatID(q.getStringField(0)));
			q.nextRow();
		}
	}
	CATCH_SQLITE_EXCEPTION
}

CStringW CClip::GetUnicodeTextFormat()
{
	IClipFormat *pFormat = this->Clips()->FindFormatEx(CF_UNICODETEXT);
	if(pFormat != NULL)
	{
		return pFormat->GetAsCString();
	}

	return _T("");
}

CStringA CClip::GetCFTextTextFormat()
{
	IClipFormat *pFormat = this->Clips()->FindFormatEx(CF_TEXT);
	if(pFormat != NULL)
	{
		return pFormat->GetAsCStringA();
	}

	return _T("");
}

CStringA CClip::GetRTFTextFormat()
{
	IClipFormat* pFormat = this->Clips()->FindFormatEx(theApp.m_RTFFormat);
	if (pFormat != NULL)
	{
		return pFormat->GetAsCStringA();
	}

	return _T("");
}

BOOL CClip::ContainsClipFormat(CLIPFORMAT clipFormat)
{
	return this->Clips()->FindFormatEx(clipFormat) != NULL;
}

BOOL CClip::WriteTextToFile(CString path, BOOL unicode, BOOL asci, BOOL rtf, BOOL forceUnicode, BOOL utf8)
{
	BOOL ret = false;

	CFile f;
	if(f.Open(path, CFile::modeWrite|CFile::modeCreate))
	{
		CStringW w = GetUnicodeTextFormat();
		CStringA a = GetCFTextTextFormat();
		CStringA rtfA = GetRTFTextFormat();		

		if (utf8 && w != _T(""))
		{
			CStringA utf8Data = CTextConvert::UnicodeToUTF8(w);
			f.Write(utf8Data.GetBuffer(), utf8Data.GetLength());

			ret = true;
		}
		else if(unicode && (w != _T("") || forceUnicode))
		{
			std::byte header[2];
			header[0] = (std::byte)0xFF;
			header[1] = (std::byte)0xFE;
			f.Write(&header, 2);
			f.Write(w.GetBuffer(), w.GetLength() * sizeof(wchar_t));

			ret = true;
		}
		else if(asci && a != _T(""))
		{
			f.Write(a.GetBuffer(), a.GetLength());

			ret = true;
		}
		else if (rtf && rtfA != _T(""))
		{
			f.Write(rtfA.GetBuffer(), rtfA.GetLength());

			ret = true;
		}

		f.Close();
	}

	return ret;
}

BOOL CClip::WriteTextToHtmlFile(CString path)
{
	BOOL ret = false;

	CFile f;
	if (f.Open(path, CFile::modeWrite | CFile::modeCreate))
	{
		IClipFormat *pFormat = this->Clips()->FindFormatEx(theApp.m_HTML_Format);
		if (pFormat != NULL)
		{
			CStringA html = pFormat->GetAsCStringA();

			int pos = html.Find("<html");
			if (pos >= 0)
			{
				html = html.Mid(pos);
			}
			else
			{
				html = html;
			}

			f.Write(html.GetBuffer(), html.GetLength());			
		}

		f.Close();
	}

	return ret;
}

BOOL CClip::SaveFormats(CString *unicode, CStringA *asci, CStringA *rtf, BOOL updateDescription, std::vector<BYTE> *cf_dibBytes, std::vector<BYTE>* pngBytes)
{
	ARRAY deletedData;
	for (INT_PTR i = m_Formats.GetSize() - 1; i >= 0; i--)
	{
		deletedData.Add(m_Formats[i].m_dataId);
	}

	EmptyFormats();

	if (cf_dibBytes != nullptr && cf_dibBytes->size() > 0)
	{
		AddFormat(CF_DIB, cf_dibBytes->data(), cf_dibBytes->size(), false);
	}

	if (pngBytes != nullptr && pngBytes->size() > 0)
	{
		AddFormat(theApp.m_PNG_Format, pngBytes->data(), pngBytes->size(), false);
	}

	if (rtf != nullptr)
	{
		const int nLength = rtf->GetLength() + sizeof(char);
		AddFormat(theApp.m_RTFFormat, rtf->GetBuffer(nLength), nLength, true);
	}

	if (asci != nullptr)
	{
		const int nLength = asci->GetLength() + sizeof(char);
		AddFormat(CF_TEXT, asci->GetBuffer(nLength), nLength, true);
	}

	if (unicode != nullptr)
	{
		const int nLength = unicode->GetLength() * sizeof(wchar_t) + sizeof(wchar_t);
		AddFormat(CF_UNICODETEXT, unicode->GetBuffer(nLength), nLength, true);
	}

	try
	{
		m_CRC = GenerateCRC();

		theApp.m_db.execDML(_T("begin transaction;"));

		auto count = deletedData.GetSize();
		for (int i = 0; i < count; i++)
		{
			int count = theApp.m_db.execDMLEx(_T("DELETE FROM Data WHERE lID = %d;"), deletedData[i]);
		}

		if (m_id >= 0)
		{
			if (updateDescription)
			{
				ModifyDescription();
			}
		}
		else
		{
			MakeLatestOrder();
			MakeLatestGroupOrder();
			AddToMainTable();
		}

		AddToDataTable();

		theApp.m_db.execDML(_T("commit transaction;"));
	}
	CATCH_SQLITE_EXCEPTION_AND_RETURN(false)

	return TRUE;
}

BOOL CClip::WriteImageToFile(CString path)
{
	CClipFormat *bitmap = this->m_Formats.FindFormat(CF_DIB);
	CClipFormat *png = this->m_Formats.FindFormat(theApp.m_PNG_Format);
	if (!bitmap && !png) return false;
	
	std::shared_ptr<CImage> i;
	// png is more closer to original
	if (png)
		i = PNGImageHelper::CImageFromHGLOBAL(png->m_hgData);
	else
		i = DIBImageHelper::CImageFromHGLOBAL(bitmap->m_hgData);

	return i->Save(path) == S_OK;
}

bool CClip::AddFileDataToData(CString &errorMessage)
{
	INT_PTR size = m_Formats.GetSize();
	if (size <= 0)
	{
		errorMessage = _T("No CF_HDROP formats to convert");
		return false;
	}

	bool addedFileData = false;

	int nCF_HDROPIndex = -1;
	int dittoDataIndex = -1;
	for (int i = 0; i < size; i++)
	{
		if (m_Formats[i].m_cfType == CF_HDROP)
		{
			nCF_HDROPIndex = i;
		}
		else if(m_Formats[i].m_cfType == theApp.m_DittoFileData)
		{
			dittoDataIndex = i;
		}
	}	

	if (nCF_HDROPIndex < 0)
	{
		errorMessage = _T("No CF_HDROP formats to convert");
		return false;
	}
	else if (dittoDataIndex >= 0)
	{
		return false;
	}

	using namespace nsPath;

	HDROP drop = (HDROP)GlobalLock(m_Formats[nCF_HDROPIndex].m_hgData);
	int nNumFiles = DragQueryFile(drop, -1, NULL, 0);

	TCHAR filePath[MAX_PATH];

	CString newDesc = _T("File Contents - ");
	int maxSize = CGetSetOptions::GetMaxFileContentsSize();
	for (int nFile = 0; nFile < nNumFiles; nFile++)
	{
		if (DragQueryFile(drop, nFile, filePath, sizeof(filePath) / sizeof(filePath[0])) == 0)
			continue;

		CFile file;
		CFileException ex;
		if (!file.Open(filePath, CFile::modeRead | CFile::typeBinary | CFile::shareDenyNone, &ex))
		{
			TCHAR szError[200];
			ex.GetErrorMessage(szError, 200);
			errorMessage += StrF(_T("Error opening file: %s, Error: %s\r\n"), filePath, szError);
			continue;
		}

		int fileSize = (int)file.GetLength();
		if (fileSize >= maxSize)
		{
			const int MAX_FILE_SIZE_BUFFER = 255;
			TCHAR szFileSize[MAX_FILE_SIZE_BUFFER];
			TCHAR szMaxFileSize[MAX_FILE_SIZE_BUFFER];
			StrFormatByteSize(fileSize, szFileSize, MAX_FILE_SIZE_BUFFER);
			StrFormatByteSize(maxSize, szMaxFileSize, MAX_FILE_SIZE_BUFFER);

			errorMessage += StrF(_T("File is to large: %s, Size: %s, Max Size: %s\r\n"), filePath, szFileSize, szMaxFileSize);
			continue;
		}

		CString src(filePath);
		CStringA csFilePath = CTextConvert::UnicodeToUTF8(src);

		//data contents
		//original file<null terminator>md5<null terminator>file data
		int bufferSize = (int)fileSize + csFilePath.GetLength() + 1 + md5StringLength + 1;;
		char* pBuffer = new char[bufferSize]();
		strncpy(pBuffer, csFilePath, csFilePath.GetLength());

		//move the buffer start past the file path and md5 string
		char* bufferStart = pBuffer + csFilePath.GetLength() + 1 + md5StringLength + 1;

		int readBytes = (int)file.Read(bufferStart, fileSize);

		CMd5 md5;
		CStringA md5String = md5.CalcMD5FromString(bufferStart, fileSize);

		char* bufferMd5 = pBuffer + csFilePath.GetLength() + 1;
		strncpy(bufferMd5, md5String, md5StringLength);

		AddFormat(theApp.m_DittoFileData, pBuffer, bufferSize);

		addedFileData = true;

		newDesc += filePath;
		newDesc += _T("\n");

		Log(StrF(_T("Saving file contents to Ditto Database, file: %s, size: %d, md5: %s"), filePath, fileSize, md5String));
	}

	GlobalUnlock(m_Formats[nCF_HDROPIndex].m_hgData);

	if (!addedFileData)
		return false;

	for (int i = 0; i < size; i++)
	{
		this->m_Formats.RemoveAt(i, 1);
	}

	this->m_Desc = newDesc;

	if (this->ModifyDescription())
	{
		if (this->AddToDataTable() == FALSE)
		{
			errorMessage += _T("Error saving data to database.");
		}
	}
	else
	{
		errorMessage += _T("Error saving main table to database.");
	}

	return addedFileData;
}

Gdiplus::Bitmap *CClip::CreateGdiplusBitmap()
{
	CClipFormat *png = this->m_Formats.FindFormat(GetFormatID(_T("PNG")));
	if (png != NULL)
		return png->CreateGdiplusBitmap();

	CClipFormat *dib = this->m_Formats.FindFormat(CF_DIB);
	if (dib != NULL)
		return dib->CreateGdiplusBitmap();

	return nullptr;
}

bool CClip::SaveFromEditWnd(BOOL bUpdateDesc)
{
	bool bRet = false;

	try
	{
		theApp.m_db.execDMLEx(_T("DELETE FROM Data WHERE lParentID = %d;"), m_id);

		DWORD CRC = GenerateCRC();

		AddToDataTable();

		theApp.m_db.execDMLEx(_T("UPDATE Main SET CRC = %d WHERE lID = %d"), CRC, m_id);

		if (bUpdateDesc)
		{
			m_Desc.Replace(_T("'"), _T("''"));
			theApp.m_db.execDMLEx(_T("UPDATE Main SET mText = '%s' WHERE lID = %d"), m_Desc, m_id);
		}

		bRet = true;
	}
	CATCH_SQLITE_EXCEPTION

		return bRet;
}

/*----------------------------------------------------------------------------*\
CClipList
\*----------------------------------------------------------------------------*/

CClipList::~CClipList()
{
	CClip* pClip;
	while(GetCount())
	{
		pClip = RemoveHead();
		delete pClip;
	}
}

// returns the number of clips actually saved
// while this does empty the Format Data, it does not delete the Clips.
int CClipList::AddToDB(bool bLatestOrder)
{
	Log(_T("AddToDB - Start"));

	int savedCount = 0;
	CClip* pClip;
	POSITION pos;
	bool bResult;
	
	INT_PTR remaining = GetCount();
	pos = GetHeadPosition();
	while(pos)
	{
		Log(StrF(_T("AddToDB - while(pos), Start Remaining %d"), remaining));
		remaining--;
		
		pClip = GetNext(pos);
		ASSERT(pClip);
		
		if(bLatestOrder)
		{
			pClip->MakeLatestOrder();
			pClip->MakeLatestGroupOrder();
		}

		bResult = pClip->AddToDB();
		if(bResult)
		{
			savedCount++;
		}

		Log(StrF(_T("AddToDB - while(pos), End Remaining %d, save count: %d"), remaining, savedCount));
	}

	Log(StrF(_T("AddToDB - Start, count: %d"), savedCount));
	
	return savedCount;
}

const CClipList& CClipList::operator=(const CClipList &cliplist)
{
	POSITION pos;
	CClip* pClip;
	
	pos = cliplist.GetHeadPosition();
	while(pos)
	{
		pClip = cliplist.GetNext(pos);
		ASSERT(pClip);

		CClip *pNewClip = new CClip;
		if(pNewClip)
		{
			*pNewClip = *pClip;
			
			AddTail(pNewClip);
		}
	}
	
	return *this;
}
