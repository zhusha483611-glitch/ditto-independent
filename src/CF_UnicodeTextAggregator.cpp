#include "stdafx.h"
#include ".\cf_unicodetextaggregator.h"
#include "Misc.h"
#include "ClipAggregatorBuffer.h"

CCF_UnicodeTextAggregator::CCF_UnicodeTextAggregator(CStringW csSeparator) :
	m_csSeparator(csSeparator)
{
}

CCF_UnicodeTextAggregator::~CCF_UnicodeTextAggregator(void)
{
}

bool CCF_UnicodeTextAggregator::AddClip(LPVOID lpData, int nDataSize, int nPos, int nCount, UINT cfType)
{
	if (cfType == CF_HDROP)
	{
		CString hDropFiles = _T("");
		HDROP drop = (HDROP)GlobalLock((HDROP)lpData);
		int nNumFiles = DragQueryFile(drop, -1, NULL, 0);
		TCHAR file[MAX_PATH];

		for (int nFile = 0; nFile < nNumFiles; nFile++)
		{
			if (DragQueryFile(drop, nFile, file, sizeof(file) / sizeof(file[0])) > 0)
			{
				ClipAggregatorBuffer::AppendHDropPath(hDropFiles, file);
			}
		}

		if (hDropFiles != _T(""))
		{
			ClipAggregatorBuffer::AppendSeparatedText(m_csNewText, hDropFiles,
				nPos, nCount, m_csSeparator);

			return true;
		}
		return false;
	}

	return ClipAggregatorBuffer::AppendTerminatedText(m_csNewText,
		(LPCWSTR)lpData, nDataSize, nPos, nCount, m_csSeparator);
}

HGLOBAL CCF_UnicodeTextAggregator::GetHGlobal()
{
	long lLen = m_csNewText.GetLength() * sizeof(wchar_t);
	HGLOBAL hGlobal = NewGlobalP(m_csNewText.GetBuffer(lLen), lLen+sizeof(wchar_t));
	m_csNewText.ReleaseBuffer();

	return hGlobal;
}
