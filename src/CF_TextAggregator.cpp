#include "stdafx.h"
#include ".\cf_textaggregator.h"
#include "Misc.h"
#include "ClipAggregatorBuffer.h"

CCF_TextAggregator::CCF_TextAggregator(CStringA csSepator) :
	m_csSeparator(csSepator)
{
}

CCF_TextAggregator::~CCF_TextAggregator(void)
{
}

bool CCF_TextAggregator::AddClip(LPVOID lpData, int nDataSize, int nPos, int nCount, UINT cfType)
{
	if (cfType == CF_HDROP)
	{
		CStringA hDropFiles = _T("");
		HDROP drop = (HDROP)GlobalLock((HDROP)lpData);
		int nNumFiles = DragQueryFileA(drop, -1, NULL, 0);
		CHAR file[MAX_PATH];

		for (int nFile = 0; nFile < nNumFiles; nFile++)
		{
			if (DragQueryFileA(drop, nFile, file, sizeof(file)) > 0)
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
		(LPCSTR)lpData, nDataSize, nPos, nCount, m_csSeparator);
}

HGLOBAL CCF_TextAggregator::GetHGlobal()
{
	long lLen = m_csNewText.GetLength();
	HGLOBAL hGlobal = NewGlobalP(m_csNewText.GetBuffer(lLen), lLen+sizeof(char));
	m_csNewText.ReleaseBuffer();

	return hGlobal;
}
