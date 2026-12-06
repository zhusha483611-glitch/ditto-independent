#include <array>
#include <cstdlib>
#include <fstream>
#include <iostream>
#include <map>
#include <regex>
#include <sstream>
#include <stdexcept>
#include <string>
#include <string_view>
#include <vector>

#define POS_AT_CARET 1
#define CAPTION_RIGHT 1
#define TOGGLES_ALLWAYS_ON_TOP 1
using BOOL = int;

#define OPTION_LONG_GET(name, key, defaultValue) static long name();
#define OPTION_LONG_SET_VOID(name, parameter, key) static void name(long parameter);
#define OPTION_LONG_SET_BOOL(name, parameter, key) static BOOL name(long parameter);
#define OPTION_LONG_GET_SET_VOID(getter, setter, parameter, key, defaultValue) \
	static long getter(); \
	static void setter(long parameter);
#define OPTION_LONG_GET_SET_BOOL(getter, setter, parameter, key, defaultValue) \
	static long getter(); \
	static BOOL setter(long parameter);

class OptionManifestProbe
{
public:
	static long GetProfileLong(const char* key, long defaultValue);
	static BOOL SetProfileLong(const char* key, long value);
	static std::map<std::string, long> profileValues;

#include "../src/OptionsProfileLongAccessors.inl"
};

#undef OPTION_LONG_GET
#undef OPTION_LONG_SET_VOID
#undef OPTION_LONG_SET_BOOL
#undef OPTION_LONG_GET_SET_VOID
#undef OPTION_LONG_GET_SET_BOOL

std::map<std::string, long> OptionManifestProbe::profileValues;

long OptionManifestProbe::GetProfileLong(const char* key, long defaultValue)
{
	const auto value = profileValues.find(key);
	return value == profileValues.end() ? defaultValue : value->second;
}

BOOL OptionManifestProbe::SetProfileLong(const char* key, long value)
{
	profileValues[key] = value;
	return 1;
}

#define OPTION_LONG_GET(name, key, defaultValue) \
	long OptionManifestProbe::name() { return GetProfileLong(key, defaultValue); }
#define OPTION_LONG_SET_VOID(name, parameter, key) \
	void OptionManifestProbe::name(long parameter) { SetProfileLong(key, parameter); }
#define OPTION_LONG_SET_BOOL(name, parameter, key) \
	BOOL OptionManifestProbe::name(long parameter) { return SetProfileLong(key, parameter); }
#define OPTION_LONG_GET_SET_VOID(getter, setter, parameter, key, defaultValue) \
	long OptionManifestProbe::getter() { return GetProfileLong(key, defaultValue); } \
	void OptionManifestProbe::setter(long parameter) { SetProfileLong(key, parameter); }
#define OPTION_LONG_GET_SET_BOOL(getter, setter, parameter, key, defaultValue) \
	long OptionManifestProbe::getter() { return GetProfileLong(key, defaultValue); } \
	BOOL OptionManifestProbe::setter(long parameter) { return SetProfileLong(key, parameter); }

#include "../src/OptionsProfileLongAccessors.inl"

#undef OPTION_LONG_GET
#undef OPTION_LONG_SET_VOID
#undef OPTION_LONG_SET_BOOL
#undef OPTION_LONG_GET_SET_VOID
#undef OPTION_LONG_GET_SET_BOOL

namespace
{
struct FrozenRow
{
	std::string_view getter;
	std::string_view setter;
	std::string_view cppType;
	std::string_view key;
	std::string_view defaultValue;
	std::string_view conversion;
	std::string_view sideEffect;
	std::string_view generated;
};

constexpr std::array<FrozenRow, 21> kFrozenRows{{
	{"long GetLinesPerRow()", "BOOL SetLinesPerRow(long lLines)", "long / BOOL(long)", "LinesPerRow", "2", "none", "setter:cache(m_nLinesPerRow)", "getter"},
	{"long GetQuickPastePosition()", "BOOL SetQuickPastePosition(long lPosition)", "long / BOOL(long)", "ShowQuickPastePosition", "POS_AT_CARET", "none", "none", "getter+setter"},
	{"long GetCopyGap()", "void SetCopyGap(long lGap)", "long / void(long)", "CopyGap", "150", "none", "none", "getter+setter"},
	{"long GetMaxEntries()", "void SetMaxEntries(long lVal)", "long / void(long)", "MaxEntries", "dynamic(portable?100:500)", "none", "none", "setter"},
	{"long GetExpiredEntries()", "void SetExpiredEntries(long lVal)", "long / void(long)", "ExpiredEntries", "5", "none", "none", "getter+setter"},
	{"long GetTripCopyCount()", "void SetTripCopyCount(long lVal)", "long / void(long)", "TripCopies", "0", "none", "setter:relative-count,date-initialization", "getter"},
	{"long GetTripPasteCount()", "void SetTripPasteCount(long lVal)", "long / void(long)", "TripPastes", "0", "none", "setter:relative-count,date-initialization", "getter"},
	{"long GetTripDate()", "void SetTripDate(long lDate)", "long / void(long)", "TripDate", "0", "none", "setter:date-sentinel-to-timestamp", "getter"},
	{"long GetTotalCopyCount()", "void SetTotalCopyCount(long lVal)", "long / void(long)", "TotalCopies", "0", "none", "setter:relative-count,date-initialization", "getter"},
	{"long GetTotalPasteCount()", "void SetTotalPasteCount(long lVal)", "long / void(long)", "TotalPastes", "0", "none", "setter:relative-count,date-initialization", "getter"},
	{"long GetTotalDate()", "void SetTotalDate(long lDate)", "long / void(long)", "TotalDate", "0", "none", "setter:date-sentinel-to-timestamp", "getter"},
	{"long GetLastUpdate()", "long SetLastUpdate(long lValue)", "long / long(long)", "LastUpdateDay", "0", "setter:BOOL-to-long", "none", "getter"},
	{"long GetMainHWND()", "void SetMainHWND(long lhWnd)", "long / void(long)", "MainhWnd", "0", "none", "none", "getter+setter"},
	{"long GetCaptionPos()", "void SetCaptionPos(long lPos)", "long / void(long)", "CaptionPos", "CAPTION_RIGHT", "none", "none", "getter+setter"},
	{"long GetDescTextSize()", "void SetDescTextSize(long lSize)", "long / void(long)", "DescTextSize", "500", "none", "setter:cache(m_bDescTextSize)", "getter"},
	{"long GetDoubleClickingOnCaptionDoes()", "void SetDoubleClickingOnCaptionDoes(long lOption)", "long / void(long)", "DoubleClickingOnCaptionDoes", "TOGGLES_ALLWAYS_ON_TOP", "none", "setter:cache(m_bDoubleClickingOnCaptionDoes)", "getter"},
	{"long GetPort()", "void SetPort(long lPort)", "long / void(long)", "SendRecvPort", "23443", "none", "setter:cache(m_lPort)", "getter"},
	{"long GetMaxClipSizeInBytes()", "void SetMaxClipSizeInBytes(long lSize)", "long / void(long)", "MaxClipSizeInBytes", "0", "none", "setter:cache(m_lMaxClipSizeInBytes)", "getter"},
	{"long GetProcessDrawClipboardDelay()", "void SetProcessDrawClipboardDelay(long lDelay)", "long / void(long)", "ProcessDrawClipboardDelay", "100", "none", "setter:cache(m_lProcessDrawClipboardDelay)", "getter"},
	{"long GetDittoRestoreClipboardDelay()", "void SetDittoRestoreClipboardDelay(long lDelay)", "long / void(long)", "RestoreClipboardDelay", "750", "none", "none", "getter+setter"},
	{"long GetToolTipTimeout()", "void SetToolTipTimeout(int long)", "long / long", "ToolTipTimeout", "-1", "none", "setter:cache(m_tooltipTimeout)", "getter"},
}};

struct GetterCheck
{
	const char* name;
	const char* key;
	const char* defaultValue;
	long (*call)();
};

struct SetterCheck
{
	const char* name;
	const char* key;
	void (*call)(long);
};

#define OPTION_LONG_GET(name, key, defaultValue) {#name, key, #defaultValue, &OptionManifestProbe::name},
#define OPTION_LONG_SET_VOID(name, parameter, key)
#define OPTION_LONG_SET_BOOL(name, parameter, key)
#define OPTION_LONG_GET_SET_VOID(getter, setter, parameter, key, defaultValue) \
	{#getter, key, #defaultValue, &OptionManifestProbe::getter},
#define OPTION_LONG_GET_SET_BOOL OPTION_LONG_GET_SET_VOID

const GetterCheck kGetterChecks[] = {
#include "../src/OptionsProfileLongAccessors.inl"
};

#undef OPTION_LONG_GET
#undef OPTION_LONG_SET_VOID
#undef OPTION_LONG_SET_BOOL
#undef OPTION_LONG_GET_SET_VOID
#undef OPTION_LONG_GET_SET_BOOL

#define OPTION_LONG_GET(name, key, defaultValue)
#define OPTION_LONG_SET_VOID(name, parameter, key) \
	{#name, key, [](long value) { OptionManifestProbe::name(value); }},
#define OPTION_LONG_SET_BOOL(name, parameter, key) \
	{#name, key, [](long value) { (void)OptionManifestProbe::name(value); }},
#define OPTION_LONG_GET_SET_VOID(getter, setter, parameter, key, defaultValue) \
	{#setter, key, [](long value) { OptionManifestProbe::setter(value); }},
#define OPTION_LONG_GET_SET_BOOL(getter, setter, parameter, key, defaultValue) \
	{#setter, key, [](long value) { (void)OptionManifestProbe::setter(value); }},

const SetterCheck kSetterChecks[] = {
#include "../src/OptionsProfileLongAccessors.inl"
};

#undef OPTION_LONG_GET
#undef OPTION_LONG_SET_VOID
#undef OPTION_LONG_SET_BOOL
#undef OPTION_LONG_GET_SET_VOID
#undef OPTION_LONG_GET_SET_BOOL

void Require(bool condition, const std::string& message)
{
	if (!condition)
	{
		throw std::runtime_error(message);
	}
}

std::string Trim(std::string value)
{
	const auto first = value.find_first_not_of(" \t\r\n");
	if (first == std::string::npos)
	{
		return {};
	}
	const auto last = value.find_last_not_of(" \t\r\n");
	return value.substr(first, last - first + 1);
}

std::vector<std::string> SplitTabs(const std::string& line)
{
	std::vector<std::string> fields;
	std::istringstream input(line);
	std::string field;
	while (std::getline(input, field, '\t'))
	{
		fields.push_back(field);
	}
	return fields;
}

std::vector<std::vector<std::string>> ReadManifest()
{
	std::ifstream input("tests/fixtures/refactor/options-manifest.tsv");
	Require(input.good(), "Could not open options-manifest.tsv");
	std::vector<std::vector<std::string>> rows;
	std::string line;
	while (std::getline(input, line))
	{
		if (!line.empty())
		{
			rows.push_back(SplitTabs(line));
		}
	}
	return rows;
}

std::map<std::string, long> ReadLegacyIniSample()
{
	std::ifstream input("tests/fixtures/refactor/options-legacy-sample.ini");
	Require(input.good(), "Could not open options-legacy-sample.ini");
	std::map<std::string, long> values;
	std::string line;
	bool inDittoSection = false;
	while (std::getline(input, line))
	{
		line = Trim(line);
		if (line.empty() || line.front() == ';' || line.front() == '#')
		{
			continue;
		}
		if (line.front() == '[' && line.back() == ']')
		{
			inDittoSection = line == "[Ditto]";
			continue;
		}
		if (inDittoSection)
		{
			const auto equals = line.find('=');
			Require(equals != std::string::npos, "Malformed line in legacy INI fixture");
			values[Trim(line.substr(0, equals))] = std::stol(Trim(line.substr(equals + 1)));
		}
	}
	return values;
}

std::string SignatureName(const std::string& signature)
{
	const auto open = signature.find('(');
	const auto separator = signature.rfind(' ', open);
	Require(open != std::string::npos && separator != std::string::npos, "Malformed frozen method signature");
	return signature.substr(separator + 1, open - separator - 1);
}

std::string SignatureParameter(const std::string& signature)
{
	const auto open = signature.find('(');
	const auto close = signature.rfind(')');
	Require(open != std::string::npos && close != std::string::npos, "Malformed frozen setter signature");
	const auto parameter = signature.substr(open + 1, close - open - 1);
	const auto separator = parameter.rfind(' ');
	Require(separator != std::string::npos, "Malformed frozen setter parameter");
	return parameter.substr(separator + 1);
}

std::vector<std::string> ExpectedAccessorEntries()
{
	std::vector<std::string> entries;
	for (const auto& row : kFrozenRows)
	{
		const std::string getter(row.getter);
		const std::string setter(row.setter);
		const std::string key(row.key);
		const std::string defaultValue(row.defaultValue);
		const bool generateGetter = row.generated == "getter" || row.generated == "getter+setter";
		const bool generateSetter = row.generated == "setter" || row.generated == "getter+setter";
		if (generateGetter && generateSetter)
		{
			const auto setterReturnType = setter.substr(0, setter.find(' '));
			const auto macro = setterReturnType == "BOOL" ? "OPTION_LONG_GET_SET_BOOL" : "OPTION_LONG_GET_SET_VOID";
			entries.push_back(std::string(macro) + "(" + SignatureName(getter) + ", " + SignatureName(setter) + ", " + SignatureParameter(setter) + ", \"" + key + "\", " + defaultValue + ")");
		}
		else if (generateGetter)
		{
			entries.push_back("OPTION_LONG_GET(" + SignatureName(getter) + ", \"" + key + "\", " + defaultValue + ")");
		}
		else
		{
			Require(generateSetter, "Frozen row does not select an accessor");
			entries.push_back("OPTION_LONG_SET_VOID(" + SignatureName(setter) + ", " + SignatureParameter(setter) + ", \"" + key + "\")");
		}
	}
	return entries;
}

long ResolveFrozenDefault(const std::string& value)
{
	if (value == "POS_AT_CARET") return POS_AT_CARET;
	if (value == "CAPTION_RIGHT") return CAPTION_RIGHT;
	if (value == "TOGGLES_ALLWAYS_ON_TOP") return TOGGLES_ALLWAYS_ON_TOP;
	return std::stol(value);
}

long ReadHeaderConstant(const std::string& header, const std::string& name)
{
	const std::regex definePattern("#define\\s+" + name + "\\s+(-?[0-9]+)");
	std::smatch match;
	Require(std::regex_search(header, match, definePattern), "Missing frozen default constant: " + name);
	return std::stol(match[1].str());
}

void CheckManifest()
{
	const auto rows = ReadManifest();
	Require(rows.size() == kFrozenRows.size() + 1, "Manifest row count changed");
	const std::array<std::string_view, 8> expectedHeader{{"getter", "setter", "cpp_type", "ini_key", "default_value", "conversion", "side_effect", "generated"}};
	Require(rows.front().size() == expectedHeader.size(), "Manifest header column count changed");
	for (std::size_t column = 0; column < expectedHeader.size(); ++column)
	{
		Require(rows.front()[column] == expectedHeader[column], "Manifest header changed at column " + std::to_string(column));
	}
	for (std::size_t rowIndex = 0; rowIndex < kFrozenRows.size(); ++rowIndex)
	{
		const auto& actual = rows[rowIndex + 1];
		const auto& expected = kFrozenRows[rowIndex];
		Require(actual.size() == expectedHeader.size(), "Manifest row has incorrect column count: " + std::to_string(rowIndex + 2));
		const std::array<std::string_view, 8> frozen{{expected.getter, expected.setter, expected.cppType, expected.key, expected.defaultValue, expected.conversion, expected.sideEffect, expected.generated}};
		for (std::size_t column = 0; column < frozen.size(); ++column)
		{
			Require(actual[column] == frozen[column], "Frozen manifest value changed at row " + std::to_string(rowIndex + 2) + ", column " + std::to_string(column));
		}
	}
}

void CheckAccessorList()
{
	std::ifstream input("src/OptionsProfileLongAccessors.inl");
	Require(input.good(), "Could not open OptionsProfileLongAccessors.inl");
	std::vector<std::string> actual;
	std::string line;
	while (std::getline(input, line))
	{
		line = Trim(line);
		if (!line.empty()) actual.push_back(line);
	}
	const auto expected = ExpectedAccessorEntries();
	Require(actual == expected, "X-macro accessor entries differ from the frozen manifest");
}

void CheckLegacyIniValues()
{
	std::ifstream headerFile("src/Options.h");
	Require(headerFile.good(), "Could not open Options.h");
	std::ostringstream headerContents;
	headerContents << headerFile.rdbuf();
	Require(ReadHeaderConstant(headerContents.str(), "POS_AT_CARET") == POS_AT_CARET, "POS_AT_CARET default changed");
	Require(ReadHeaderConstant(headerContents.str(), "CAPTION_RIGHT") == CAPTION_RIGHT, "CAPTION_RIGHT default changed");
	Require(ReadHeaderConstant(headerContents.str(), "TOGGLES_ALLWAYS_ON_TOP") == TOGGLES_ALLWAYS_ON_TOP, "TOGGLES_ALLWAYS_ON_TOP default changed");

	OptionManifestProbe::profileValues = ReadLegacyIniSample();
	std::size_t expectedGetterIndex = 0;
	for (const auto& row : kFrozenRows)
	{
		if (row.generated != "getter" && row.generated != "getter+setter") continue;
		const auto& getter = kGetterChecks[expectedGetterIndex++];
		const std::string expectedName = SignatureName(std::string(row.getter));
		const std::string expectedDefault(row.defaultValue);
		Require(getter.name == expectedName, "Generated getter name differs from frozen signature");
		Require(getter.key == row.key, "Generated getter key differs from frozen manifest");
		Require(getter.defaultValue == expectedDefault, "Generated getter default differs from frozen manifest");
		const auto sample = OptionManifestProbe::profileValues.find(std::string(row.key));
		const long expectedValue = sample == OptionManifestProbe::profileValues.end() ? ResolveFrozenDefault(expectedDefault) : sample->second;
		Require(getter.call() == expectedValue, "Legacy INI read value changed for key " + std::string(row.key));
	}
	Require(expectedGetterIndex == std::size(kGetterChecks), "Generated getter count differs from manifest");

	std::size_t expectedSetterIndex = 0;
	for (const auto& row : kFrozenRows)
	{
		if (row.generated != "setter" && row.generated != "getter+setter") continue;
		const auto& setter = kSetterChecks[expectedSetterIndex++];
		const std::string expectedName = SignatureName(std::string(row.setter));
		const long value = 7000 + static_cast<long>(expectedSetterIndex);
		Require(setter.name == expectedName, "Generated setter name differs from frozen signature");
		Require(setter.key == row.key, "Generated setter key differs from frozen manifest");
		setter.call(value);
		Require(OptionManifestProbe::profileValues[setter.key] == value, "Generated setter wrote the wrong INI key");
	}
	Require(expectedSetterIndex == std::size(kSetterChecks), "Generated setter count differs from manifest");
}
}

int main()
{
	try
	{
		CheckManifest();
		CheckAccessorList();
		CheckLegacyIniValues();
		std::cout << "option manifest and legacy INI fixture passed\n";
		return EXIT_SUCCESS;
	}
	catch (const std::exception& error)
	{
		std::cerr << error.what() << '\n';
		return EXIT_FAILURE;
	}
}
