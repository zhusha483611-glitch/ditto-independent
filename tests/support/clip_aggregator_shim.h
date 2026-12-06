#pragma once
// Narrow test doubles for the Windows/MFC boundary. Production aggregator bodies
// are compiled unchanged; this is not a Windows API compatibility layer.
#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <map>
#include <stdexcept>
#include <string>
#include <vector>
using UINT = unsigned;
using BOOL = int;
using DWORD = std::uint32_t;
using CHAR = char;
using TCHAR = wchar_t;
using LPVOID = void *;
using LPSTR = char *;
using LPCSTR = const char *;
using LPWSTR = wchar_t *;
using LPCWSTR = const wchar_t *;
using LPCTSTR = const wchar_t *;
using LPBYTE = unsigned char *;
using HGLOBAL = void *;
using HDROP = void *;
using HPALETTE = void *;
using HBITMAP = void *;
constexpr int TRUE = 1, FALSE = 0, MAX_PATH = 260, BI_RGB = 0;
constexpr UINT CF_TEXT = 1, CF_DIB = 8, CF_UNICODETEXT = 13, CF_HDROP = 15;
#define _T(x) L##x
#define ZeroMemory(p, n) std::memset(p, 0, n)
inline std::map<void *, std::size_t> allocations;
inline bool failAllocation = false;
inline unsigned lockCalls = 0, unlockCalls = 0;
inline HGLOBAL NewGlobalP(const void *p, std::size_t n)
{
	if (failAllocation)
		return nullptr;
	void *out = std::malloc(n);
	if (!out)
		return nullptr;
	std::memcpy(out, p, n);
	allocations[out] = n;
	return out;
}
inline void *GlobalLock(void *p)
{
	++lockCalls;
	return p;
}
inline BOOL GlobalUnlock(void *)
{
	++unlockCalls;
	return TRUE;
}
inline std::size_t GlobalSize(void *p)
{
	return allocations.at(p);
}
inline void GlobalFree(void *p)
{
	if (p)
	{
		if (!allocations.erase(p))
			throw std::runtime_error("double/unowned free");
		std::free(p);
	}
}
template <class C> class TestString
{
	std::vector<C> chars{C{}};
	template <class D> void assign(const D *p)
	{
		chars.clear();
		if (p)
			while (*p)
				chars.push_back(static_cast<C>(static_cast<unsigned long>(*p++)));
		chars.push_back(C{});
	}

  public:
	TestString() = default;
	TestString(const C *p, int length)
	{
		chars.assign(p, p + length);
		chars.push_back(C{});
	}
	template <class D> TestString(const D *p)
	{
		assign(p);
	}
	template <class D> TestString(const TestString<D> &p)
	{
		assign(p.data());
	}
	const C *data() const
	{
		return chars.data();
	}
	operator const C *() const
	{
		return data();
	}
	int GetLength() const
	{
		return static_cast<int>(chars.size() - 1);
	}
	bool IsEmpty() const
	{
		return chars.size() == 1;
	}
	C &operator[](int i)
	{
		return chars.at(i);
	}
	C operator[](int i) const
	{
		return chars.at(i);
	}
	template <class D> TestString &operator=(const D *p)
	{
		assign(p);
		return *this;
	}
	template <class D> TestString &operator=(const TestString<D> &p)
	{
		assign(p.data());
		return *this;
	}
	template <class D> TestString &operator+=(const D *p)
	{
		chars.pop_back();
		while (*p)
			chars.push_back(static_cast<C>(*p++));
		chars.push_back(C{});
		return *this;
	}
	TestString &operator+=(const TestString &p)
	{
		chars.insert(chars.end() - 1, p.chars.begin(), p.chars.end() - 1);
		return *this;
	}
	template <class D> TestString &operator+=(const TestString<D> &p)
	{
		return *this += p.data();
	}
	template <class D> bool operator==(const D *p) const
	{
		return *this == TestString(p);
	}
	bool operator==(const TestString &p) const
	{
		return chars == p.chars;
	}
	template <class D> bool operator!=(const D *p) const
	{
		return !(*this == p);
	}
	TestString operator+(const TestString &p) const
	{
		TestString out(*this);
		out += p;
		return out;
	}
	template <class D> TestString operator+(const D *p) const
	{
		return *this + TestString(p);
	}
	C *GetBuffer(int = 0)
	{
		return chars.data();
	}
	void ReleaseBuffer()
	{
		std::size_t i = 0;
		while (i < chars.size() && chars[i])
			++i;
		chars.resize(i + 1);
		chars.back() = C{};
	}
	void Empty()
	{
		chars.assign(1, C{});
	}
	TestString Mid(int start, int count = 2147483647) const
	{
		TestString out;
		if (start < 0 || start >= GetLength())
			return out;
		int end = static_cast<int>(
			std::min<long long>(GetLength(), static_cast<long long>(start) + count));
		out.chars.assign(chars.begin() + start, chars.begin() + end);
		out.chars.push_back(C{});
		return out;
	}
	TestString Left(int n) const
	{
		return Mid(0, n);
	}
	TestString &Trim()
	{
		auto blank = [](C c) { return c == ' ' || c == '\r' || c == '\n' || c == '\t'; };
		int a = 0, b = GetLength();
		while (a < b && blank(chars[a]))
			++a;
		while (b > a && blank(chars[b - 1]))
			--b;
		*this = Mid(a, b - a);
		return *this;
	}
	void Replace(const C *from, const C *to)
	{
		TestString f(from), t(to), result;
		for (int i = 0; i < GetLength();)
		{
			bool hit = f.GetLength() > 0 && i + f.GetLength() <= GetLength() &&
					   std::equal(f.chars.begin(), f.chars.end() - 1, chars.begin() + i);
			if (hit)
			{
				result += t;
				i += f.GetLength();
			}
			else
			{
				C one[]{chars[i++], C{}};
				result += one;
			}
		}
		*this = result;
	}
	template <class D> static const D *formatArg(const TestString<D> &v)
	{
		return v.data();
	}
	static std::int32_t formatArg(long v)
	{
		return static_cast<std::int32_t>(v);
	}
	template <class D> static D formatArg(D v)
	{
		return v;
	}
	template <class... Args> void Format(const char *fmt, const Args &...args)
	{
		char buff[4096];
		std::snprintf(buff, sizeof(buff), fmt, formatArg(args)...);
		assign(buff);
	}
};
using CStringA = TestString<char>;
using CStringW = TestString<wchar_t>;
using CString = CStringW;
inline int ATOI(const CString &s)
{
	return std::atoi(CStringA(s).data());
}
inline void STRCPY(wchar_t *dest, const wchar_t *src)
{
	while ((*dest++ = *src++))
	{
	}
}
class CTokenizer
{
	CString delim;
	int pos = 0;
	bool isDelim(wchar_t c) const
	{
		for (int i = 0; i < delim.GetLength(); ++i)
			if (delim[i] == c)
				return true;
		return false;
	}

  public:
	CString m_cs;
	CTokenizer(const CString &s, const CString &d) : delim(d), m_cs(s)
	{
	}
	bool Next(CString &out)
	{
		out.Empty();
		while (pos < m_cs.GetLength() && isDelim(m_cs[pos]))
			++pos;
		if (pos == m_cs.GetLength())
			return false;
		int start = pos;
		while (pos < m_cs.GetLength() && !isDelim(m_cs[pos]))
			++pos;
		out = m_cs.Mid(start, pos - start);
		return true;
	}
	CString Tail()
	{
		int start = pos;
		while (start < m_cs.GetLength() && isDelim(m_cs[start]))
			++start;
		return m_cs.Mid(start);
	}
};
struct DROPFILES
{
	DWORD pFiles;
	struct
	{
		std::int32_t x, y;
	} pt;
	std::int32_t fNC, fWide;
};
static_assert(sizeof(DROPFILES) == 20, "Windows DROPFILES layout");
inline std::vector<CStringW> DropPaths(void *p)
{
	std::vector<CStringW> paths;
	if (!p)
		return paths;
	auto *head = static_cast<DROPFILES *>(p);
	auto *bytes = static_cast<unsigned char *>(p) + head->pFiles;
	if (head->fWide)
	{
		auto *s = reinterpret_cast<wchar_t *>(bytes);
		while (*s)
		{
			paths.emplace_back(s);
			while (*s++)
			{
			}
		}
	}
	else
	{
		auto *s = reinterpret_cast<char *>(bytes);
		while (*s)
		{
			paths.emplace_back(s);
			while (*s++)
			{
			}
		}
	}
	return paths;
}
template <class C> UINT QueryFile(void *p, UINT i, C *dest, UINT capacity)
{
	auto paths = DropPaths(p);
	if (i == static_cast<UINT>(-1))
		return static_cast<UINT>(paths.size());
	if (i >= paths.size())
		return 0;
	TestString<C> s(paths[i]);
	if (!dest)
		return s.GetLength();
	UINT n = std::min<UINT>(s.GetLength(), capacity ? capacity - 1 : 0);
	for (UINT j = 0; j < n; ++j)
		dest[j] = s[j];
	if (capacity)
		dest[n] = 0;
	return n;
}
inline UINT DragQueryFileA(HDROP p, UINT i, char *dest, UINT n)
{
	return QueryFile(p, i, dest, n);
}
inline UINT DragQueryFile(HDROP p, UINT i, wchar_t *dest, UINT n)
{
	return QueryFile(p, i, dest, n);
}
class CStringArray
{
	std::vector<CString> values;

  public:
	int GetSize() const
	{
		return static_cast<int>(values.size());
	}
	void Add(const CString &s)
	{
		values.push_back(s);
	}
	const CString &operator[](int i) const
	{
		return values.at(i);
	}
};
inline CString StrF(const wchar_t *, const wchar_t *)
{
	return {};
}
inline void LogSendRecieveInfo(const CString &)
{
}
class CFileRecieve
{
	CStringArray m_RecievedFiles;

  public:
	void AddFile(const CString &p)
	{
		m_RecievedFiles.Add(p);
	}
	HGLOBAL CreateCF_HDROPBuffer();
	HGLOBAL CreateCF_HDROPBufferAsString();
};
class CClipFormat
{
  public:
	UINT m_cfType;
	HGLOBAL m_hgData;
	bool own = true;
	CClipFormat(UINT f, HGLOBAL p) : m_cfType(f), m_hgData(p)
	{
	}
	~CClipFormat()
	{
		if (own && m_hgData)
			GlobalFree(m_hgData);
	}
	void AutoDeleteData(bool o)
	{
		own = o;
	}
	void Free()
	{
		if (own && m_hgData)
		{
			GlobalFree(m_hgData);
			m_hgData = nullptr;
		}
	}
};
class CClipFormats
{
	std::vector<CClipFormat> clips;

  public:
	void Add(CClipFormat &c)
	{
		clips.push_back(c);
	}
	std::size_t GetCount() const
	{
		return clips.size();
	}
	CClipFormat &operator[](int i)
	{
		return clips.at(i);
	}
};
inline std::vector<UINT> bitmapFormats;
inline std::vector<std::vector<unsigned char>> bitmapPayloads;
inline bool bitmapSuccess = true;
inline std::vector<unsigned char> bitmapOutput;
class CBitmap
{
  public:
	operator HBITMAP()
	{
		return this;
	}
	void DeleteObject()
	{
	}
};
class CDC
{
  public:
	static CDC *FromHandle(void *)
	{
		static CDC c;
		return &c;
	}
};
inline void *GetActiveWindow()
{
	return nullptr;
}
inline void *GetDC(void *)
{
	return nullptr;
}
class CBitmapHelper
{
  public:
	static BOOL GetCBitmap(CClipFormats &clips, CDC *, CBitmap *, BOOL)
	{
		bitmapFormats.clear();
		bitmapPayloads.clear();
		for (int i = 0; i < static_cast<int>(clips.GetCount()); ++i)
		{
			auto &clip = clips[i];
			bitmapFormats.push_back(clip.m_cfType);
			auto *bytes = static_cast<unsigned char *>(clip.m_hgData);
			bitmapPayloads.emplace_back(bytes, bytes + GlobalSize(clip.m_hgData));
		}
		return bitmapSuccess;
	}
	static HGLOBAL hBitmapToDIB(HBITMAP, int, HPALETTE)
	{
		return NewGlobalP(bitmapOutput.data(), bitmapOutput.size());
	}
};
