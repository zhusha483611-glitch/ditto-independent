// Real production aggregator method regression tests, with a narrow simulated
// Windows/MFC boundary. Run: python3 tests/support/run_clip_aggregators.py
// The runner compiles .cpp bodies without their host-only includes. See fixture
// README.md for native Windows/GDI/ANSI and baseline-capture limitations.
#include "aggregator_implementations.h"
#include <fstream>
#include <iostream>
#include <sstream>

static int failures = 0;
static std::string currentCase;
#define CHECK(condition)                                                                           \
	do                                                                                             \
	{                                                                                              \
		if (!(condition))                                                                          \
		{                                                                                          \
			++failures;                                                                            \
			std::cerr << "FAIL " << currentCase << ":" << __LINE__ << ": " << #condition << '\n';  \
		}                                                                                          \
	} while (0)
using Bytes = std::vector<unsigned char>;

static std::vector<std::string> Split(const std::string &text, char delimiter)
{
	std::vector<std::string> result;
	std::istringstream input(text);
	std::string item;
	while (std::getline(input, item, delimiter))
		result.push_back(item);
	return result;
}

static Bytes Read(const std::string &path)
{
	std::ifstream input(path, std::ios::binary);
	if (!input)
		throw std::runtime_error("Cannot open " + path);
	return Bytes(std::istreambuf_iterator<char>(input), {});
}

static CStringW Wide(const Bytes &bytes)
{
	std::vector<wchar_t> chars;
	for (std::size_t i = 0; i + 1 < bytes.size(); i += 2)
		chars.push_back(static_cast<wchar_t>(bytes[i] | bytes[i + 1] << 8));
	chars.push_back(0);
	return CStringW(chars.data(), static_cast<int>(chars.size() - 1));
}

static CStringA Narrow(const Bytes &bytes)
{
	Bytes copy(bytes);
	copy.push_back(0);
	return CStringA(reinterpret_cast<char *>(copy.data()), static_cast<int>(bytes.size()));
}

static void CompareOutput(HGLOBAL output, const Bytes &expected, bool nullExpected)
{
	CHECK((output == nullptr) == nullExpected);
	if (!output)
		return;
	CHECK(GlobalSize(output) == expected.size());
	if (GlobalSize(output) == expected.size())
		CHECK(std::memcmp(output, expected.data(), expected.size()) == 0);
	GlobalFree(output);
}

template <class T>
static void Run(T &aggregator, const std::vector<std::string> &fields, const std::string &root)
{
	const auto inputs = Split(fields[3], ',');
	const auto formats = Split(fields[4], ',');
	const auto returns = Split(fields[5], ',');
	const std::size_t count = fields[3] == "-" ? 0 : inputs.size();
	if (count > 0 && (formats.size() != count || returns.size() != count))
		throw std::runtime_error("Input/format/return count mismatch: " + fields[0]);
	CHECK(count > 0 || (fields[4] == "-" && fields[5] == "-"));
	const auto beforeAllocations = allocations.size();
	std::vector<Bytes> original;
	lockCalls = unlockCalls = 0;
	unsigned expectedLocks = 0;
	bitmapSuccess = fields[1] != "image-fail";
	bitmapOutput = fields[6] == "NULL" ? Bytes{} : Read(root + "/" + fields[6]);

	for (std::size_t i = 0; i < count; ++i)
	{
		auto input = Read(root + "/" + inputs[i]);
		original.push_back(input);
		const UINT format = static_cast<UINT>(std::stoul(formats[i]));
		if (format == CF_HDROP)
			++expectedLocks;
		const bool result =
			aggregator.AddClip(input.data(), static_cast<int>(input.size()), static_cast<int>(i),
							   static_cast<int>(count), format);
		CHECK(result == (returns[i] == "1"));
		// RTF and HTML intentionally mutate source bytes in the original code.
		if (fields[1] == "text" || fields[1] == "unicode" || fields[1] == "hdrop")
			CHECK(input == original.back());
	}

	CHECK(lockCalls == expectedLocks);
	CHECK(unlockCalls == 0);
	CompareOutput(aggregator.GetHGlobal(), bitmapOutput, fields[6] == "NULL");
	if (fields[0].find("embedded-separator") != std::string::npos)
	{
		const char *file =
			fields[1] == "text" ? "out-embedded-repeat-a.bin" : "out-embedded-repeat-w.bin";
		CompareOutput(aggregator.GetHGlobal(), Read(root + "/" + file), false);
	}

	if (fields[1] == "image" || fields[1] == "image-fail")
	{
		CHECK(bitmapFormats.size() == count);
		CHECK(bitmapPayloads == original);
		for (std::size_t i = 0; i < count && i < bitmapFormats.size(); ++i)
			CHECK(bitmapFormats[i] == static_cast<UINT>(std::stoul(formats[i])));
	}
	if (fields[1] == "image-fail")
	{
		// Baseline defect: GetHGlobal failure leaves image copies allocated.
		// Observe that contract, then release the test-owned leaked blocks.
		CHECK(allocations.size() == beforeAllocations + count);
		const auto leaked = allocations;
		for (const auto &pair : leaked)
			GlobalFree(pair.first);
	}
	else
	{
		CHECK(allocations.size() == beforeAllocations);
	}
}

static void PureBuffers()
{
	std::string text;
	const std::string separator("|", 1);
	const char early[] = {'a', 0, 'x'};
	CHECK(ClipAggregatorBuffer::AppendTerminatedText(text, early, sizeof(early), 0, 2, separator));
	CHECK(text == "a|");
	CHECK(!ClipAggregatorBuffer::AppendTerminatedText(text, "bad", 3, 1, 2, separator));
	CHECK(text == "a|");
	ClipAggregatorBuffer::AppendHDropPath(text, "C:\\a.txt");
	CHECK(text == "a|C:\\a.txt\r\n");

	std::u16string wide;
	const std::u16string wideSeparator = u"|";
	const char16_t value[] = {u'中', 0, u'x'};
	CHECK(ClipAggregatorBuffer::AppendTerminatedText(wide, value, sizeof(value), 0, 2,
													 wideSeparator));
	CHECK(wide == u"中|");
	ClipAggregatorBuffer::AppendHDropPath(wide, u"D:\\b.txt");
	CHECK(wide == u"中|D:\\b.txt\r\n");
}

static void InvalidLengths()
{
	char one = 'x';
	wchar_t wideOne = L'x';
	CHECK(!ClipAggregatorBuffer::HasTerminator(&one, 0));
	CHECK(!ClipAggregatorBuffer::HasTerminator(&one, -1));
	CHECK(!ClipAggregatorBuffer::HasTerminator(&wideOne, 1));
	CHECK(!ClipAggregatorBuffer::HasTerminator(static_cast<char *>(nullptr), 5));

	CCF_TextAggregator nullText{CStringA("|")};
	CCF_UnicodeTextAggregator nullWide{CStringW(L"|")};
	CRichTextAggregator nullRtf{CStringA("|")};
	CHTMLFormatAggregator nullHtml{CStringA("|")};
	CHECK(!nullText.AddClip(nullptr, 1, 0, 1, CF_TEXT));
	CHECK(!nullWide.AddClip(nullptr, 2, 0, 1, CF_UNICODETEXT));
	CHECK(!nullRtf.AddClip(nullptr, 1, 0, 1, 49152));
	CHECK(!nullHtml.AddClip(nullptr, 1, 0, 1, 49153));

#ifndef CLIP_AGGREGATOR_LEGACY_SOURCE
	// These byte counts previously indexed before the input; no old return
	// value exists to freeze. Only the changed implementations are exercised.
	CCF_TextAggregator text{CStringA("|")};
	CCF_UnicodeTextAggregator wide{CStringW(L"|")};
	CHECK(!text.AddClip(&one, 0, 0, 1, CF_TEXT));
	CHECK(!text.AddClip(&one, -1, 0, 1, CF_TEXT));
	CHECK(!text.AddClip(nullptr, 1, 0, 1, CF_TEXT));
	CHECK(!wide.AddClip(&wideOne, 0, 0, 1, CF_UNICODETEXT));
	CHECK(!wide.AddClip(&wideOne, -1, 0, 1, CF_UNICODETEXT));
	CHECK(!wide.AddClip(&wideOne, 1, 0, 1, CF_UNICODETEXT));
	CHECK(!wide.AddClip(nullptr, 2, 0, 1, CF_UNICODETEXT));
#endif
}

static void AllocationFailure()
{
	CCF_TextAggregator text{CStringA("|")};
	char value[] = "x";
	CHECK(text.AddClip(value, sizeof(value), 0, 1, CF_TEXT));
	failAllocation = true;
	CHECK(text.GetHGlobal() == nullptr);
	failAllocation = false;
	auto output = text.GetHGlobal();
	CHECK(output != nullptr);
	GlobalFree(output);
}

int main(int argc, char **argv)
{
	static_assert(sizeof(wchar_t) == 2, "Use -fshort-wchar for Windows UTF-16 fixtures");
	if (argc != 2)
	{
		std::cerr << "Pass fixture directory\n";
		return 2;
	}
	const std::string root = argv[1];
	std::ifstream manifest(root + "/manifest.tsv");
	if (!manifest)
		return 2;
	std::string line;
	int cases = 0;
	std::map<std::string, bool> seen;
	while (std::getline(manifest, line))
	{
		if (line.empty() || line[0] == '#')
			continue;
		const auto fields = Split(line, '\t');
		if (fields.size() != 8)
			throw std::runtime_error("Invalid manifest row");
		currentCase = fields[0];
		seen[fields[0]] = true;
		const Bytes separator = Read(root + "/" + fields[2]);
		if (fields[1] == "text")
		{
			CCF_TextAggregator aggregator{Narrow(separator)};
			Run(aggregator, fields, root);
		}
		else if (fields[1] == "unicode")
		{
			CCF_UnicodeTextAggregator aggregator{Wide(separator)};
			Run(aggregator, fields, root);
		}
		else if (fields[1] == "rtf")
		{
			CRichTextAggregator aggregator{Narrow(separator)};
			Run(aggregator, fields, root);
		}
		else if (fields[1] == "html")
		{
			CHTMLFormatAggregator aggregator{Narrow(separator)};
			Run(aggregator, fields, root);
		}
		else if (fields[1] == "hdrop")
		{
			CCF_HDropAggregator aggregator;
			Run(aggregator, fields, root);
		}
		else if (fields[1] == "image" || fields[1] == "image-fail")
		{
			CImageFormatAggregator aggregator(TRUE);
			Run(aggregator, fields, root);
		}
		else
		{
			throw std::runtime_error("Unknown format");
		}
		++cases;
	}
	CHECK(cases >= 41);
	for (const char *required :
		 {"text-zero", "unicode-zero", "rtf-many", "html-many", "hdrop-order-terminators",
		  "image-dib-png-order", "text-ansi-byte-preservation", "unicode-odd-byte-size",
		  "text-embedded-separator", "unicode-embedded-separator"})
		CHECK(seen.count(required) == 1);
	currentCase = "pure-buffers";
	PureBuffers();
	currentCase = "invalid-lengths";
	InvalidLengths();
	currentCase = "allocation-failure";
	AllocationFailure();
	CHECK(allocations.empty());
	std::cout << cases << " aggregator fixture cases, " << failures << " failures\n";
	return failures ? 1 : 0;
}
