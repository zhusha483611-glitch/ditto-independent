// DatabaseUtilites.cpp: implementation of the CDatabaseUtilites class.
//
//////////////////////////////////////////////////////////////////////

#include "stdafx.h"
#include "CP_Main.h"
#include "DatabaseUtilities.h"
#include "ProcessPaste.h"
#include <io.h>
#include "Path.h"
#include "zlib.h"
#include "..\Shared\TextConvert.h"
using namespace nsPath;

//////////////////////////////////////////////////////////////////////
// Construction/Destruction
//////////////////////////////////////////////////////////////////////


CString GetDBName()
{
	return CGetSetOptions::GetDBPath();
}

CString GetDefaultDBName()
{
	CString csDefaultPath = _T("c:\\program files\\Ditto\\");

	//If portable then default to the running path
	if (CGetSetOptions::GetIsPortableDitto())
	{
		csDefaultPath.Empty();
	}
	else
	{
		csDefaultPath = CGetSetOptions::GetAppDataPath();
	}

	CString csTempName = csDefaultPath + "Ditto.db";
	int i = 1;
	while (FileExists(csTempName))
	{
		csTempName.Format(_T("%sDitto_%d.db"), csDefaultPath, i);
		i++;
	}
	csDefaultPath = csTempName;

	return csDefaultPath;
}

BOOL CheckDBExists(CString csDBPath)
{
	CPath path(csDBPath);

	//If this is the first time running this version then convert the old database to the new db
	if (csDBPath.IsEmpty())
	{
		csDBPath = GetDefaultDBName();
		CGetSetOptions::SetDBPath(csDBPath);
	}

	BOOL bRet = FALSE;
	if (FileExists(csDBPath) == FALSE)
	{
		//if the database is on a shared drive, network share or anything other than C:\ than don't create a new db
		//Ditto will wait until that drive is available
		int len = 0;
		auto rootType = path.GetRootType(&len);
		auto driveLetter = path.GetDriveLetter();

		if (rootType == ERootType::rtServerShare ||
			((rootType == ERootType::rtDriveCur || rootType == rtDriveRoot) && driveLetter >= 'A' && driveLetter != 'C'))
		{
			return FALSE;
		}

		//first try and create create a db at the same path that was selectd
		bRet = CreateDB(csDBPath);

		//if that didn't work then go back to the default location
		if (FileExists(csDBPath) == FALSE)
		{
			csDBPath = GetDefaultDBName();

			nsPath::CPath FullPath(csDBPath);
			CString csPath = FullPath.GetPath().GetStr();
			if (csPath.IsEmpty() == false && FileExists(csDBPath) == FALSE)
			{
				CreateDirectory(csPath, NULL);
			}

			CGetSetOptions::SetDBPath(csDBPath);

			bRet = CreateDB(csDBPath);
		}
	}
	else
	{
		if (ValidDB(csDBPath) == FALSE)
		{
			// An upgrade or its safety backup can fail on a valid database.
			// Never rename or replace that database as if its format were corrupt.
			if (ValidDB(csDBPath, FALSE))
			{
				Log(_T("Database upgrade failed; the original database is retained"));
				return FALSE;
			}

			//Db existed but was bad
			CString csMarkAsBad;

			csMarkAsBad = csDBPath;
			csMarkAsBad.Replace(_T("."), _T("_BAD."));

			CString csPath = GetDefaultDBName();

			CString cs;
			cs.Format(_T("%s \"%s\",\n")
				_T("%s \"%s\",\n")
				_T("%s,\n")
				_T("\"%s\""),
				theApp.m_Language.GetString("Database_Format", "Unrecognized Database Format"),
				csDBPath,
				theApp.m_Language.GetString("File_Renamed", "the file will be renamed"),
				csMarkAsBad,
				theApp.m_Language.GetString("New_Database", "and a new database will be created"),
				csPath);

			AfxMessageBox(cs);

			CFile::Rename(csDBPath, csMarkAsBad);

			csDBPath = csPath;

			bRet = CreateDB(csDBPath);

			CGetSetOptions::SetDBPath(csDBPath);
		}
		else
		{
			bRet = TRUE;
		}
	}

	if (bRet)
	{
		bRet = OpenDatabase(csDBPath);
	}

	return bRet;
}

BOOL IsDatabaseOpen()
{
	return theApp.m_db.IsDatabaseOpen();
}

BOOL OpenDatabase(CString dbPath)
{
	try
	{
		CPath path(dbPath);

		int len = 0;
		auto rootType = path.GetRootType(&len);
		auto driveLetter = path.GetDriveLetter();

		theApp.m_databaseOnNetworkShare = false;
		if (rootType == ERootType::rtServerShare ||
			((rootType == ERootType::rtDriveCur || rootType == rtDriveRoot) && driveLetter >= 'A' && driveLetter != 'C'))
		{
			theApp.m_databaseOnNetworkShare = true;
		}


		theApp.m_db.close();
		theApp.m_db.open(dbPath);

		theApp.m_db.setBusyTimeout(CGetSetOptions::GetDbTimeout());
		theApp.m_db.SetRegexCaseInsensitive(CGetSetOptions::GetRegexCaseInsensitive());

		return TRUE;
	}
	CATCH_SQLITE_EXCEPTION

		return FALSE;
}

void ReOrderStickyClips(int parentID, CppSQLite3DB& db)
{
	try
	{
		CppSQLite3DB::ScopedLock dbLock(db);
		Log(StrF(_T("Start of ReOrderStickyClips, ParentId %d"), parentID));

		db.execDML(_T("SAVEPOINT ReOrderStickyClips"));
		try
		{
			if (parentID < 0)
			{
				// Global sticky order is shared by root clips and clips in groups.
				// Materialize the old order before updating any of its keys.
				const LPCTSTR globalSql =
					_T("WITH ranked AS MATERIALIZED (")
					_T("SELECT lID, COUNT(*) OVER () - ROW_NUMBER() OVER (")
					_T("ORDER BY stickyClipOrder DESC, bIsGroup ASC, clipOrder DESC, lID DESC) + 1 AS newOrder ")
					_T("FROM Main WHERE stickyClipOrder <> -(2147483647)) ")
					_T("UPDATE Main SET stickyClipOrder = (SELECT newOrder FROM ranked WHERE ranked.lID = Main.lID) ")
					_T("WHERE lID IN (SELECT lID FROM ranked)");
				db.execDML(globalSql);
			}

			// Each parent has an independent group order. Include leaf groups,
			// and preserve zero: it is a valid sticky key, not a migration flag.
			const LPCTSTR groupSql =
				_T("WITH RECURSIVE groups(lID) AS (")
				_T("SELECT lID FROM Main WHERE lID = %d ")
				_T("UNION SELECT Main.lID FROM Main JOIN groups ON Main.lParentID = groups.lID WHERE Main.bIsGroup = 1), ")
				_T("ranked AS MATERIALIZED (")
				_T("SELECT lID, COUNT(*) OVER (PARTITION BY lParentID) - ROW_NUMBER() OVER (")
				_T("PARTITION BY lParentID ORDER BY stickyClipGroupOrder DESC, bIsGroup ASC, clipGroupOrder DESC, lID DESC) + 1 AS newOrder ")
				_T("FROM Main WHERE stickyClipGroupOrder <> -(2147483647) AND lParentID >= 0 ")
				_T("AND (%d < 0 OR lParentID IN (SELECT lID FROM groups))) ")
				_T("UPDATE Main SET stickyClipGroupOrder = (SELECT newOrder FROM ranked WHERE ranked.lID = Main.lID) ")
				_T("WHERE lID IN (SELECT lID FROM ranked)");
			db.execDMLEx(groupSql, parentID, parentID);
			db.execDML(_T("RELEASE SAVEPOINT ReOrderStickyClips"));
		}
		catch (...)
		{
			try
			{
				db.execDML(_T("ROLLBACK TO SAVEPOINT ReOrderStickyClips"));
				db.execDML(_T("RELEASE SAVEPOINT ReOrderStickyClips"));
			}
			CATCH_SQLITE_EXCEPTION
			throw;
		}

		Log(StrF(_T("End of ReOrderStickyClips, ParentId %d"), parentID));
	}
	CATCH_SQLITE_EXCEPTION
}

static void EnsureListSortIndexes(CppSQLite3DB& db)
{
	CppSQLite3DB::ScopedLock dbLock(db);
	db.execDML(_T("SAVEPOINT ListSortIndexes"));
	try
	{
		// Include the unique tie-break key so equal order values do not
		// require a temporary sort or retain SQLite's implicit rowid ASC.
		db.execDML(_T("CREATE INDEX IF NOT EXISTS Main_TopLevelParentID_V2 ON Main(lParentId ASC, stickyClipOrder DESC, bIsGroup ASC, clipOrder DESC, lID DESC);"));
		db.execDML(_T("CREATE INDEX IF NOT EXISTS Main_TopLevel_V2 ON Main(stickyClipOrder DESC, bIsGroup ASC, clipOrder DESC, lID DESC);"));
		db.execDML(_T("CREATE INDEX IF NOT EXISTS Main_InGroup2_V2 ON Main(lParentId ASC, stickyClipGroupOrder DESC, bIsGroup ASC, clipGroupOrder DESC, lID DESC);"));
		db.execDML(_T("CREATE INDEX IF NOT EXISTS Main_NoGroup_V2 ON Main(bIsGroup ASC, stickyClipOrder DESC, clipOrder DESC, lID DESC);"));
		db.execDML(_T("DROP INDEX IF EXISTS Main_TopLevelParentID"));
		db.execDML(_T("DROP INDEX IF EXISTS Main_TopLevel"));
		db.execDML(_T("DROP INDEX IF EXISTS Main_InGroup2"));
		db.execDML(_T("RELEASE SAVEPOINT ListSortIndexes"));
	}
	catch (...)
	{
		try
		{
			db.execDML(_T("ROLLBACK TO SAVEPOINT ListSortIndexes"));
			db.execDML(_T("RELEASE SAVEPOINT ListSortIndexes"));
		}
		CATCH_SQLITE_EXCEPTION
		throw;
	}
}


// This marker is independent of optional indexes: deleting an index must never
// rerun a destructive historical conversion or reinterpret a valid zero key.
static int ListSortVersion(CppSQLite3DB& db)
{
	if (!db.tableExists(_T("DittoSchemaVersions")))
		return 0;
	return db.execScalar(_T("SELECT COALESCE(MAX(version), 0) FROM DittoSchemaVersions WHERE component = 'list-sort'"));
}

static void BackupBeforeListSortMigration(CppSQLite3DB& db, const CString& dbPath)
{
	CString backupPath = dbPath + _T(".sort-v1-backup.db");
	int suffix = 0;
	while (FileExists(backupPath))
		backupPath.Format(_T("%s.sort-v1-backup-%d.db"), dbPath, ++suffix);

	// VACUUM INTO reads a consistent SQLite snapshot, including committed WAL
	// pages. A raw file copy (the older compressed backup) does not guarantee it.
	CppSQLite3Statement backup = db.compileStatement(_T("VACUUM main INTO ?"));
	backup.bind(1, backupPath);
	backup.execDML();
	backup.finalize();
	CppSQLite3DB restored;
	restored.open(backupPath);
	CppSQLite3Query check = restored.execQuery(_T("PRAGMA quick_check"));
	if (check.eof() || CString(check.getStringField(0)) != _T("ok"))
		throw CppSQLite3Exception(CPPSQLITE_ERROR, _T("List sort backup verification failed"), false);
	Log(StrF(_T("Verified pre-sort-migration database backup: %s"), backupPath));
}

static void MigrateListSortKeys(CppSQLite3DB& db)
{
	CppSQLite3DB::ScopedLock dbLock(db);
	db.execDML(_T("SAVEPOINT ListSortKeys"));
	try
	{
		db.execDML(_T("CREATE TABLE IF NOT EXISTS DittoSchemaVersions(component TEXT PRIMARY KEY, version INTEGER NOT NULL)"));
		if (ListSortVersion(db) < 1)
		{
			if (db.execScalar(_T("SELECT COUNT(*) FROM Main WHERE typeof(clipOrder) NOT IN ('null','integer','real') OR typeof(clipGroupOrder) NOT IN ('null','integer','real') OR typeof(stickyClipOrder) NOT IN ('null','integer','real') OR typeof(stickyClipGroupOrder) NOT IN ('null','integer','real')")) != 0)
				throw CppSQLite3Exception(CPPSQLITE_ERROR, _T("Invalid non-numeric list sort keys; migration cancelled"), false);
			Log(StrF(_T("List sort migration v1: invalid normal keys global=%d group=%d; NULL sticky global=%d group=%d; out-of-range sticky global=%d group=%d"),
				db.execScalar(_T("SELECT COUNT(*) FROM Main WHERE clipOrder IS NULL OR ABS(clipOrder) > 1.7976931348623157e308")),
				db.execScalar(_T("SELECT COUNT(*) FROM Main WHERE clipGroupOrder IS NULL OR ABS(clipGroupOrder) > 1.7976931348623157e308")),
				db.execScalar(_T("SELECT COUNT(*) FROM Main WHERE stickyClipOrder IS NULL")),
				db.execScalar(_T("SELECT COUNT(*) FROM Main WHERE stickyClipGroupOrder IS NULL")),
				db.execScalar(_T("SELECT COUNT(*) FROM Main WHERE stickyClipOrder < -(2147483647) OR ABS(stickyClipOrder) > 1.7976931348623157e308")),
				db.execScalar(_T("SELECT COUNT(*) FROM Main WHERE stickyClipGroupOrder < -(2147483647) OR ABS(stickyClipGroupOrder) > 1.7976931348623157e308"))));
			// Rank normal keys alone: sticky and bIsGroup precede these keys in
			// every view, so this preserves the order inside each of their ties.
			const LPCTSTR normalSql =
				_T("WITH bad AS MATERIALIZED (SELECT lID FROM Main WHERE clipOrder IS NULL OR ABS(clipOrder) > 1.7976931348623157e308), ")
				_T("ranked AS MATERIALIZED (SELECT lID, COUNT(*) OVER () - ROW_NUMBER() OVER (")
				_T("ORDER BY clipOrder DESC, lID DESC) + 1 AS newOrder FROM Main) ")
				_T("UPDATE Main SET clipOrder = (SELECT newOrder FROM ranked WHERE ranked.lID = Main.lID) ")
				_T("WHERE EXISTS (SELECT 1 FROM bad)");
			db.execDML(normalSql);
			const LPCTSTR groupNormalSql =
				_T("WITH badParents AS MATERIALIZED (SELECT DISTINCT lParentID FROM Main WHERE clipGroupOrder IS NULL OR ABS(clipGroupOrder) > 1.7976931348623157e308), ")
				_T("ranked AS MATERIALIZED (SELECT lID, COUNT(*) OVER (PARTITION BY lParentID) - ROW_NUMBER() OVER (")
				_T("PARTITION BY lParentID ORDER BY clipGroupOrder DESC, lID DESC) + 1 AS newOrder FROM Main) ")
				_T("UPDATE Main SET clipGroupOrder = (SELECT newOrder FROM ranked WHERE ranked.lID = Main.lID) ")
				_T("WHERE EXISTS (SELECT 1 FROM badParents WHERE badParents.lParentID IS Main.lParentID)");
			db.execDML(groupNormalSql);
			// NULL sticky means unpinned; keys below the sentinel still mean
			// pinned. Correcting these invalid identities may intentionally move
			// rows relative to the old raw SQL order. The verified backup and
			// counts above preserve evidence of this exception to normal-key order.
			db.execDML(_T("UPDATE Main SET stickyClipOrder = -(2147483647) WHERE stickyClipOrder IS NULL"));
			db.execDML(_T("UPDATE Main SET stickyClipGroupOrder = -(2147483647) WHERE stickyClipGroupOrder IS NULL"));
			const LPCTSTR stickySql =
				_T("WITH bad AS MATERIALIZED (SELECT lID FROM Main WHERE stickyClipOrder < -(2147483647) OR ABS(stickyClipOrder) > 1.7976931348623157e308), ")
				_T("ranked AS MATERIALIZED (SELECT lID, COUNT(*) OVER () - ROW_NUMBER() OVER (")
				_T("ORDER BY stickyClipOrder DESC, bIsGroup ASC, clipOrder DESC, lID DESC) + 1 AS newOrder ")
				_T("FROM Main WHERE stickyClipOrder <> -(2147483647)) ")
				_T("UPDATE Main SET stickyClipOrder = (SELECT newOrder FROM ranked WHERE ranked.lID = Main.lID) ")
				_T("WHERE lID IN (SELECT lID FROM ranked) AND EXISTS (SELECT 1 FROM bad)");
			db.execDML(stickySql);
			const LPCTSTR groupStickySql =
				_T("WITH bad AS MATERIALIZED (SELECT lID FROM Main WHERE stickyClipGroupOrder < -(2147483647) OR ABS(stickyClipGroupOrder) > 1.7976931348623157e308), ")
				_T("ranked AS MATERIALIZED (SELECT lID, COUNT(*) OVER (PARTITION BY lParentID) - ROW_NUMBER() OVER (")
				_T("PARTITION BY lParentID ORDER BY stickyClipGroupOrder DESC, bIsGroup ASC, clipGroupOrder DESC, lID DESC) + 1 AS newOrder ")
				_T("FROM Main WHERE stickyClipGroupOrder <> -(2147483647)) ")
				_T("UPDATE Main SET stickyClipGroupOrder = (SELECT newOrder FROM ranked WHERE ranked.lID = Main.lID) ")
				_T("WHERE lID IN (SELECT lID FROM ranked) AND EXISTS (SELECT 1 FROM bad)");
			db.execDML(groupStickySql);
			EnsureListSortIndexes(db);
			db.execDML(_T("INSERT OR REPLACE INTO DittoSchemaVersions(component, version) VALUES ('list-sort', 1)"));
			Log(_T("List sort migration v1 completed"));
		}
		db.execDML(_T("RELEASE SAVEPOINT ListSortKeys"));
	}
	catch (...)
	{
		db.execDML(_T("ROLLBACK TO SAVEPOINT ListSortKeys"));
		db.execDML(_T("RELEASE SAVEPOINT ListSortKeys"));
		throw;
	}
}

BOOL ValidDB(CString csPath, BOOL bUpgrade)
{
	try
	{
		CppSQLite3DB db;
		db.open(csPath);

		db.execQuery(_T("SELECT lID, lDate, mText, lShortCut, lDontAutoDelete, ")
			_T("CRC, bIsGroup, lParentID, QuickPasteText ")
			_T("FROM Main"));

		db.execQuery(_T("SELECT lID, lParentID, strClipBoardFormat, ooData FROM Data"));

		db.execQuery(_T("SELECT lID, TypeText FROM Types"));

		if (!bUpgrade)
			return TRUE;

		if (ListSortVersion(db) < 1)
			BackupBeforeListSortMigration(db, csPath);

		try
		{
			db.execDML(_T("DROP TRIGGER delete_data_trigger"));
		}
		catch (CppSQLite3Exception& e)
		{
			e.errorCode();
		}

		try
		{
			db.execDML(_T("DROP TRIGGER delete_copy_buffer_trigger"));
		}
		catch (CppSQLite3Exception& e)
		{
			e.errorCode();
		}

		//This was added later so try to add each time and catch the exception here
		try
		{
			db.execDML(_T("CREATE TRIGGER delete_data_trigger BEFORE DELETE ON Main FOR EACH ROW\n")
				_T("BEGIN\n")
				_T("INSERT INTO MainDeletes VALUES(old.lID, datetime('now'));\n")
				_T("END\n"));
		}
		catch (CppSQLite3Exception& e)
		{
			e.errorCode();
		}

		//This was added later so try to add each time and catch the exception here
		try
		{
			db.execQuery(_T("SELECT lID, lClipID, lCopyBuffer FROM CopyBuffers"));
		}
		catch (CppSQLite3Exception& e)
		{
			e.errorCode();

			db.execDML(_T("CREATE TABLE CopyBuffers(")
				_T("lID INTEGER PRIMARY KEY AUTOINCREMENT, ")
				_T("lClipID INTEGER,")
				_T("lCopyBuffer INTEGER)"));
		}

		//This was added later so try to add each time and catch the exception here
		try
		{
			db.execQuery(_T("SELECT clipId FROM MainDeletes"));
		}
		catch (CppSQLite3Exception& e)
		{
			e.errorCode();

			db.execDML(_T("CREATE TABLE MainDeletes(")
				_T("clipID INTEGER,")
				_T("modifiedDate)"));

			db.execDML(_T("CREATE TRIGGER MainDeletes_delete_data_trigger BEFORE DELETE ON MainDeletes FOR EACH ROW\n")
				_T("BEGIN\n")
				_T("DELETE FROM CopyBuffers WHERE lClipID = old.clipID;\n")
				_T("DELETE FROM Data WHERE lParentID = old.clipID;\n")
				_T("END\n"));
		}

		try
		{
			db.execDML(_T("CREATE INDEX Main_ParentId on Main(lParentID DESC)"));
			db.execDML(_T("CREATE INDEX Main_IsGroup on Main(bIsGroup DESC)"));
			db.execDML(_T("CREATE INDEX Main_ShortCut on Main(lShortCut DESC)"));
		}
		catch (CppSQLite3Exception& e)
		{
			e.errorCode();
		}

		try
		{
			db.execQuery(_T("SELECT clipOrder, clipGroupOrder FROM Main"));
		}
		catch (CppSQLite3Exception& e)
		{
			db.execDML(_T("ALTER TABLE Main ADD clipOrder REAL"));
			db.execDML(_T("ALTER TABLE Main ADD clipGroupOrder REAL"));

			db.execDML(_T("Update Main set clipOrder = lDate, clipGroupOrder = lDate"));

			db.execDML(_T("CREATE INDEX Main_ClipOrder on Main(clipOrder DESC)"));
			db.execDML(_T("CREATE INDEX Main_ClipGroupOrder on Main(clipGroupOrder DESC)"));

			db.execDML(_T("DROP INDEX Main_Date"));

			e.errorCode();
		}

		try
		{
			db.execQuery(_T("SELECT globalShortCut FROM Main"));
		}
		catch (CppSQLite3Exception& e)
		{
			db.execDML(_T("ALTER TABLE Main ADD globalShortCut INTEGER"));

			e.errorCode();
		}

		try
		{
			db.execQuery(_T("SELECT lastPasteDate FROM Main"));
		}
		catch (CppSQLite3Exception& e)
		{
			db.execDML(_T("ALTER TABLE Main ADD lastPasteDate INTEGER"));
			db.execDML(_T("Update Main set lastPasteDate = lDate"));
			db.execDMLEx(_T("Update Main set lastPasteDate = %d where lastPasteDate <= 0"), (int)CTime::GetCurrentTime().GetTime());

			e.errorCode();
		}

		try
		{
			db.execQuery(_T("SELECT stickyClipOrder FROM Main"));
		}
		catch (CppSQLite3Exception& e)
		{
			db.execDML(_T("ALTER TABLE Main ADD stickyClipOrder REAL"));
			db.execDML(_T("ALTER TABLE Main ADD stickyClipGroupOrder REAL"));

			e.errorCode();
		}

		// A zero sticky key is valid. Index presence cannot distinguish a
		// historical zero default from a user's intentional sticky position.
		MigrateListSortKeys(db);
		db.execDML(_T("CREATE INDEX IF NOT EXISTS Data_ParentId_Format ON Data(lParentID COLLATE BINARY ASC, strClipBoardFormat COLLATE NOCASE ASC);"));

		try
		{
			db.execQuery(_T("SELECT MoveToGroupShortCut FROM Main"));
			db.execQuery(_T("SELECT GlobalMoveToGroupShortCut FROM Main"));
		}
		catch (CppSQLite3Exception& e)
		{
			db.execDML(_T("ALTER TABLE Main ADD MoveToGroupShortCut INTEGER"));
			db.execDML(_T("ALTER TABLE Main ADD GlobalMoveToGroupShortCut INTEGER"));

			e.errorCode();
		}

		db.execDML(_T("DROP INDEX IF EXISTS Main_NoGroup"));
		db.execDML(_T("DROP INDEX IF EXISTS Main_InGroup"));
		db.execDML(_T("DROP INDEX IF EXISTS Main_ShortCut"));

		EnsureListSortIndexes(db);

		db.execDML(_T("CREATE INDEX IF NOT EXISTS Main_ShortCut2 on Main(lShortCut DESC, globalShortCut DESC)"));
		db.execDML(_T("CREATE INDEX IF NOT EXISTS Main_MoveToGroup on Main(MoveToGroupShortCut DESC, GlobalMoveToGroupShortCut DESC)"));
		db.execDML(_T("CREATE INDEX IF NOT EXISTS Main_CRC on Main(CRC ASC)"));
	}
	CATCH_SQLITE_EXCEPTION_AND_RETURN(FALSE)

		return TRUE;
}

BOOL BackupDB(CString dbPath, CString backupPath)
{
	CRect r = DefaultMonitorRect();
	CPopup status((r.right - 500), r.bottom - 100, ::GetForegroundWindow());

	CString msg = theApp.m_Language.GetString("BackupDbMsg", "Backing up database");

	status.Show(StrF(_T("Ditto - %s - %s"), msg, backupPath));

	BOOL ret = FALSE;

	Log(StrF(_T("Start backing up db, from: %s to %s"), dbPath, backupPath));

	CString errorMessage = _T("");

	try
	{
		CFile file;
		CFileException ex;
		if (file.Open(dbPath, CFile::modeRead | CFile::typeBinary | CFile::shareDenyNone, &ex))
		{
			ULONGLONG fileSize = file.GetLength();
			ULONGLONG totalReadSize = 0;
			int percentageComplete = 0;
			UINT readBytes = 0;
			char* pBuffer = new char[65536];
			if (pBuffer != NULL)
			{
				gzFile f = gzopen(CTextConvert::UnicodeToAnsi(backupPath), "w");

				if (f != NULL)
				{
					do
					{
						readBytes = file.Read(pBuffer, 65536);
						gzwrite(f, pBuffer, readBytes);
						totalReadSize += readBytes;

						int percent = (int)((totalReadSize * 100) / fileSize);
						if (percent != percentageComplete)
						{
							percentageComplete = percent;
							Log(StrF(_T("backing up db percent done: %d"), percentageComplete));

							status.Show(StrF(_T("Ditto - %02d%% %s - %s"), percentageComplete, msg, backupPath));
						}

					} while (readBytes >= 65536);

					gzclose(f);

					ret = TRUE;
				}
			}

			file.Close();
		}
		else
		{
			TCHAR szCause[255];
			ex.GetErrorMessage(szCause, 255);
			errorMessage = szCause;
		}
	}
	catch (...)
	{
		// This left errorMessage empty and the caller only reports when it is
		// non-empty, so any non-CException failure restored silently and the
		// user was never told their database was not restored.
		if (errorMessage.IsEmpty())
			errorMessage = _T("unhandled exception during restore");
	}

	if (errorMessage != _T(""))
	{
		CString cs;
		cs.Format(_T("Restore ERROR: %s"), errorMessage);
		::SendMessage(theApp.m_MainhWnd, WM_SHOW_ERROR_MSG, (WPARAM)cs.GetBuffer(cs.GetLength()), 0);
		cs.ReleaseBuffer();
	}

	Log(StrF(_T("Done restoring db, from: %s, errors: %s"), backupPath, errorMessage));

	return ret;
}

BOOL RestoreDB(CString backupPath)
{
	CRect r = DefaultMonitorRect();
	CPopup status((r.right - 500), r.bottom - 100, ::GetForegroundWindow());

	CString msg = theApp.m_Language.GetString("RestoreDbMsg", "Restoring database");
	status.Show(StrF(_T("Ditto - %s - %s"), msg, backupPath));

	BOOL ret = FALSE;

	Log(StrF(_T("Start restoring db, from: %s"), backupPath));

	CString errorMessage = _T("");

	using namespace nsPath;
	CPath backupPathPath(backupPath);

	CString tempPath = CGetSetOptions::GetPath(PATH_RESTORE_TEMP);

	tempPath += backupPathPath.GetName();

	try
	{
		gzFile f = gzopen(CTextConvert::UnicodeToAnsi(backupPath), "r");
		if (f != NULL)
		{
			CFile file;
			CFileException ex;
			if (file.Open(tempPath, CFile::bufferWrite | CFile::modeCreate, &ex))
			{
				ULONGLONG totalReadSize = 0;
				int readBytes = 0;
				char* pBuffer = new char[65536];
				int percentageComplete = 0;

				do
				{
					readBytes = gzread(f, pBuffer, 65536);
					file.Write(pBuffer, readBytes);

					totalReadSize += readBytes;

					Log(StrF(_T("restoring db uncompressed bytes read: %d"), readBytes));

				} while (readBytes >= 65536);

				file.Close();
			}
			else
			{
				//errorMessage.Format(_T("Failed to open temp file %s, exception: %s"), tempPath, ex.GetErrorMessage());
			}

			gzclose(f);

			if (ValidDB(tempPath, true))
			{
				CString defaultDbPath = GetDefaultDBName();
				CPath defaultDbPathPath(defaultDbPath);

				CString path = defaultDbPathPath.GetPath();

				backupPathPath.RenameExtension(_T("db"));
				CString newFullPath = path + backupPathPath.GetName();

				int i = 1;
				while (FileExists(newFullPath))
				{
					newFullPath.Format(_T("%s%s_%d.db"), path, backupPathPath.GetTitle(), i);
					i++;
				}

				if (MoveFile(tempPath, newFullPath))
				{
					CGetSetOptions::SetDBPath(newFullPath);
					OpenDatabase(newFullPath);

					ret = TRUE;
				}
				else
				{
					errorMessage.Format(_T("Failed to copy file %s to %s"), tempPath, newFullPath);
				}
			}
			else
			{
				errorMessage.Format(_T("Unpacked database is not a valid Ditto database"));
			}
		}
		else
		{
			errorMessage.Format(_T("Failed to open file %s"), tempPath);
		}
	}
	catch (CFileException* pEx)
	{
		TCHAR cause[255];
		pEx->GetErrorMessage(cause, 255);
		errorMessage.Format(_T("Exception: %s"), cause);
	}
	catch (...)
	{
		errorMessage.Format(_T("Exception: ... catch"));
	}

	if (errorMessage != _T(""))
	{
		CString cs;
		cs.Format(_T("Restore ERROR: %s"), errorMessage);
		::SendMessage(theApp.m_MainhWnd, WM_SHOW_ERROR_MSG, (WPARAM)cs.GetBuffer(cs.GetLength()), 0);
		cs.ReleaseBuffer();
	}

	Log(StrF(_T("Done restoring db, from: %s, error: %s"), backupPath, errorMessage));

	theApp.RefreshView();

	return ret;
}

BOOL CreateDB(CString csFile)
{
	try
	{
		CppSQLite3DB db;
		db.open(csFile);

		db.execDML(_T("PRAGMA auto_vacuum = 1"));

		db.execDML(_T("CREATE TABLE Main(")
			_T("lID INTEGER PRIMARY KEY AUTOINCREMENT, ")
			_T("lDate INTEGER, ")
			_T("mText TEXT, ")
			_T("lShortCut INTEGER, ")
			_T("lDontAutoDelete INTEGER, ")
			_T("CRC INTEGER, ")
			_T("bIsGroup INTEGER, ")
			_T("lParentID INTEGER, ")
			_T("QuickPasteText TEXT, ")
			_T("clipOrder REAL, ")
			_T("clipGroupOrder REAL, ")
			_T("globalShortCut INTEGER, ")
			_T("lastPasteDate INTEGER, ")
			_T("stickyClipOrder REAL, ")
			_T("stickyClipGroupOrder REAL, ")
			_T("MoveToGroupShortCut INTEGER, ")
			_T("GlobalMoveToGroupShortCut INTEGER);"));

		db.execDML(_T("CREATE TABLE Data(")
			_T("lID INTEGER PRIMARY KEY AUTOINCREMENT, ")
			_T("lParentID INTEGER, ")
			_T("strClipBoardFormat TEXT, ")
			_T("ooData BLOB);"));

		db.execDML(_T("CREATE TABLE Types(")
			_T("lID INTEGER PRIMARY KEY AUTOINCREMENT, ")
			_T("TypeText TEXT);"));

		db.execDML(_T("CREATE UNIQUE INDEX Main_ID on Main(lID ASC)"));
		db.execDML(_T("CREATE UNIQUE INDEX Data_ID on Data(lID ASC)"));
		db.execDML(_T("CREATE INDEX Main_ClipOrder on Main(clipOrder DESC)"));
		db.execDML(_T("CREATE INDEX Main_ClipGroupOrder on Main(clipGroupOrder DESC)"));
		db.execDML(_T("CREATE INDEX Main_ParentId on Main(lParentID DESC)"));
		db.execDML(_T("CREATE INDEX Main_IsGroup on Main(bIsGroup DESC)"));

		db.execDML(_T("CREATE TRIGGER delete_data_trigger BEFORE DELETE ON Main FOR EACH ROW\n")
			_T("BEGIN\n")
			_T("INSERT INTO MainDeletes VALUES(old.lID, datetime('now'));\n")
			_T("END\n"));

		db.execDML(_T("CREATE TABLE CopyBuffers(")
			_T("lID INTEGER PRIMARY KEY AUTOINCREMENT, ")
			_T("lClipID INTEGER, ")
			_T("lCopyBuffer INTEGER)"));

		db.execDML(_T("CREATE TABLE MainDeletes(")
			_T("clipID INTEGER,")
			_T("modifiedDate)"));

		db.execDML(_T("CREATE TRIGGER MainDeletes_delete_data_trigger BEFORE DELETE ON MainDeletes FOR EACH ROW\n")
			_T("BEGIN\n")
			_T("DELETE FROM CopyBuffers WHERE lClipID = old.clipID;\n")
			_T("DELETE FROM Data WHERE lParentID = old.clipID;\n")
			_T("END\n"));

		db.execDML(_T("CREATE INDEX Data_ParentId_Format ON Data(lParentID COLLATE BINARY ASC, strClipBoardFormat COLLATE NOCASE ASC);"));

		MigrateListSortKeys(db);
		EnsureListSortIndexes(db);

		db.execDML(_T("CREATE INDEX IF NOT EXISTS Main_ShortCut2 on Main(lShortCut DESC, globalShortCut DESC)"));
		db.execDML(_T("CREATE INDEX IF NOT EXISTS Main_MoveToGroup on Main(MoveToGroupShortCut DESC, GlobalMoveToGroupShortCut DESC)"));
		db.execDML(_T("CREATE INDEX IF NOT EXISTS Main_CRC on Main(CRC ASC)"));

		db.close();
	}
	CATCH_SQLITE_EXCEPTION_AND_RETURN(FALSE)

		return TRUE;
}

BOOL CompactDatabase()
{
	//	if(!theApp.CloseDB())
	//		return FALSE;
	//
	//	CString csDBName = GetDBName();
	//	CString csTempDBName = csDBName;
	//	csTempDBName.Replace(".mdb", "TempDBName.mdb");
	//	
	//	//Compact the database			
	//	try
	//	{
	//		CDaoWorkspace::CompactDatabase(csDBName, csTempDBName);//, dbLangGeneral, 0, "andrew");//DATABASE_PASSWORD);
	//	}
	//	catch(CDaoException* e)
	//	{
	//		AfxMessageBox(e->m_pErrorInfo->m_strDescription);
	//		DeleteFile(csTempDBName);
	//		e->Delete();
	//		return FALSE;
	//	}
	//	catch(CMemoryException* e) 
	//	{
	//		AfxMessageBox("Memory Exception");
	//		DeleteFile(csTempDBName);
	//		e->Delete();
	//		return FALSE;
	//	}
	//	
	//	//Since compacting the database creates a new db delete the old one and replace it
	//	//with the compacted db
	//	if(DeleteFile(csDBName))
	//	{
	//		try
	//		{
	//			CFile::Rename(csTempDBName, csDBName);
	//		}
	//		catch(CFileException *e)
	//		{
	//			e->ReportError();
	//			e->Delete();
	//			return FALSE;
	//		}
	//	}
	//	else
	//		AfxMessageBox("Error Compacting Database");

	return TRUE;
}

BOOL RepairDatabase()
{
	//	if(!theApp.CloseDB())
	//		return FALSE;

	//	try
	//	{
	//		CDaoWorkspace::RepairDatabase(GetDBName());
	//	}
	//	catch(CDaoException *e)
	//	{
	//		AfxMessageBox(e->m_pErrorInfo->m_strDescription);
	//		e->Delete();
	//		return FALSE;
	//	}

	return TRUE;
}

BOOL RemoveOldEntries(bool checkIdleTime)
{
	Log(StrF(_T("Beginning of RemoveOldEntries MaxEntries: %d - Keep days: %d"), CGetSetOptions::GetMaxEntries(), CGetSetOptions::GetExpiredEntries()));

	try
	{
		CppSQLite3DB db;
		CString csDbPath = CGetSetOptions::GetDBPath();
		db.open(csDbPath);

		if (CGetSetOptions::GetCheckForMaxEntries())
		{
			long lMax = CGetSetOptions::GetMaxEntries();
			if (lMax >= 0)
			{
				CClipIDs IDs;
				int clipId;

				CppSQLite3Query q = db.execQueryEx(_T("SELECT lID, lShortCut, lParentID, lDontAutoDelete, stickyClipOrder, stickyClipGroupOrder FROM Main WHERE bIsGroup = 0 ORDER BY clipOrder DESC LIMIT -1 OFFSET %d"), lMax);
				while (q.eof() == false)
				{
					int shortcut = q.getIntField(_T("lShortCut"));
					int dontDelete = q.getIntField(_T("lDontAutoDelete"));
					int parentId = q.getIntField(_T("lParentID"));
					double stickyClipOrder = q.getFloatField(_T("stickyClipOrder"));
					double stickyClipGroupOrder = q.getFloatField(_T("stickyClipGroupOrder"));

					//Only delete entries that have no shortcut and don't have the flag set and aren't in groups and 
					if (shortcut == 0 &&
						dontDelete == 0 &&
						parentId <= 0 &&
						stickyClipOrder == -(2147483647) &&
						stickyClipGroupOrder == -(2147483647))
					{
						clipId = q.getIntField(_T("lID"));
						IDs.Add(clipId);
						Log(StrF(_T("From MaxEntries - Deleting Id: %d"), clipId));
					}

					q.nextRow();
				}

				if (IDs.GetCount() > 0)
				{
					IDs.DeleteIDs(false, db);
				}
			}
		}

		if (CGetSetOptions::GetCheckForExpiredEntries())
		{
			long lExpire = CGetSetOptions::GetExpiredEntries();

			if (lExpire)
			{
				CTime now = CTime::GetCurrentTime();
				now -= CTimeSpan(lExpire, 0, 0, 0);

				CClipIDs IDs;

				CppSQLite3Query q = db.execQueryEx(_T("SELECT lID FROM Main ")
					_T("WHERE lastPasteDate < %d AND ")
					_T("bIsGroup = 0 AND lShortCut = 0 AND lParentID <= 0 AND lDontAutoDelete = 0 AND stickyClipOrder = -(2147483647) AND stickyClipGroupOrder = -(2147483647)"), (int)now.GetTime());

				while (q.eof() == false)
				{
					IDs.Add(q.getIntField(_T("lID")));

					Log(StrF(_T("From Clips Expire - Deleting Id: %d"), q.getIntField(_T("lID"))));

					q.nextRow();
				}

				if (IDs.GetCount() > 0)
				{
					IDs.DeleteIDs(false, db);
				}
			}
		}

		int toDeleteCount = db.execScalar(_T("SELECT COUNT(clipID) FROM MainDeletes"));

		Log(StrF(_T("Before Deleting emptied out data, count: %d, Idle Seconds: %f"), toDeleteCount, IdleSeconds()));

		//Only delete 1 at a time, was finding that it was taking a long time to delete clips, locking the db and causing other queries
		//to lock up
		CppSQLite3Query q = db.execQueryEx(_T("SELECT * FROM MainDeletes LIMIT %d"), CGetSetOptions::GetMainDeletesDeleteCount());
		int deleteCount = 0;

		while (q.eof() == false)
		{
			double idleSeconds = IdleSeconds();
			if (checkIdleTime == false || idleSeconds > CGetSetOptions::GetIdleSecondsBeforeDelete())
			{
				//delete any data items sitting out there that the main table data was deleted
				//this was done to speed up deleted from the main table
				deleteCount = db.execDMLEx(_T("DELETE FROM MainDeletes WHERE clipID=%d"), q.getIntField(_T("clipID")));
			}
			else
			{
				Log(StrF(_T("Computer has not been idle long enough to delete clips, Min Idle: %d, current Idle: %d"),
					CGetSetOptions::GetIdleSecondsBeforeDelete(), idleSeconds));

				break;
			}
			q.nextRow();
		}

		toDeleteCount = db.execScalar(_T("SELECT COUNT(clipID) FROM MainDeletes"));

		Log(StrF(_T("After Deleting emptied out data rows, Count: %d, toDelete: %d"), deleteCount, toDeleteCount));
	}
	CATCH_SQLITE_EXCEPTION

		Log(_T("End of RemoveOldEntries"));

	return TRUE;
}

BOOL DeleteNonUsedClips(bool fromAppWindow)
{
	Log(_T("Start of delete all non used clips"));
	CClipIDs IDs;

	CppSQLite3Query q = theApp.m_db.execQueryEx(_T("SELECT lID FROM Main WHERE bIsGroup = 0 AND lShortCut = 0 AND lParentID <= 0 AND lDontAutoDelete = 0 AND stickyClipOrder = -(2147483647) AND stickyClipGroupOrder = -(2147483647)"));

	while (q.eof() == false)
	{
		IDs.Add(q.getIntField(_T("lID")));

		Log(StrF(_T("From Clips DeleteNonUsedClips - Deleting Id: %d"), q.getIntField(_T("lID"))));

		q.nextRow();
	}

	int clipsDeleted = (int)IDs.GetCount();
	int deletedTableCount = 0;

	if (IDs.GetCount() > 0)
	{
		IDs.DeleteIDs(fromAppWindow, theApp.m_db);

		deletedTableCount = theApp.m_db.execDMLEx(_T("DELETE FROM MainDeletes"));
	}

	Log(StrF(_T("End of delete all non used clips, clips deleted: %d, delete table delted: %d"), clipsDeleted, deletedTableCount));

	return TRUE;
}

BOOL EnsureDirectory(CString csPath)
{
	TCHAR drive[_MAX_DRIVE];
	TCHAR dir[_MAX_DIR];
	TCHAR fname[_MAX_FNAME];
	TCHAR ext[_MAX_EXT];

	SPLITPATH(csPath, drive, dir, fname, ext);

	CString csDir(drive);
	csDir += dir;

	if (FileExists(csDir) == FALSE)
	{
		if (CreateDirectory(csDir, NULL))
			return TRUE;
	}
	else
		return TRUE;

	return FALSE;
}
