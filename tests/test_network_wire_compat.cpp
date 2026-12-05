// WP7 byte/layout/parser characterization. The Python harness generates the
// wp7_wire_under_test.h include from actual production declarations/functions.
// Linux adapts Windows wire widths; native Windows ABI/integration is separate.
#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <map>
#include <sstream>
#include <string>
#include <type_traits>
#include <vector>

#include "wp7_wire_under_test.h"

#ifdef WP7_WITH_SOCKET_TESTS
extern void RunNetworkSocketTests();
#endif

static_assert(sizeof(int) == 4 && sizeof(short) == 2 && sizeof(CHAR) == 1,
	"wire primitive width changed");
static_assert(sizeof(MyEnums::eSendType) == 4, "wire enum width changed");
static_assert(sizeof(CSendInfoV1) == 360 && alignof(CSendInfoV1) == 4,
	"V1 fixed wire size/alignment changed");
static_assert(sizeof(CSendInfo) == 424 && alignof(CSendInfo) == 4,
	"V2 fixed wire size/alignment changed");
static_assert(std::is_standard_layout<CSendInfo>::value &&
	std::is_standard_layout<CSendInfoV1>::value &&
	std::is_trivially_copyable<CSendInfo>::value &&
	std::is_trivially_copyable<CSendInfoV1>::value, "wire objects must remain raw-copyable");
#define CHECK_COMMON_FIELD(member, offset, width) \
	static_assert(offsetof(CSendInfoV1, member) == offset && \
		sizeof(CSendInfoV1::member) == width, "V1 " #member " layout changed"); \
	static_assert(offsetof(CSendInfo, member) == offset && \
		sizeof(CSendInfo::member) == width, "V2 " #member " layout changed")
CHECK_COMMON_FIELD(m_nSize, 0, 4);
CHECK_COMMON_FIELD(m_Type, 4, 4);
CHECK_COMMON_FIELD(m_nVersion, 8, 4);
CHECK_COMMON_FIELD(m_cIP, 12, 20);
CHECK_COMMON_FIELD(m_cComputerName, 32, 16);
CHECK_COMMON_FIELD(m_cDesc, 48, 250);
CHECK_COMMON_FIELD(m_lParameter1, 300, 4);
CHECK_COMMON_FIELD(m_lParameter2, 304, 4);
CHECK_COMMON_FIELD(m_md5, 308, 32);
CHECK_COMMON_FIELD(m_manualSend, 340, 1);
CHECK_COMMON_FIELD(m_respondPort, 342, 2);
CHECK_COMMON_FIELD(m_cExtra, 344, 15);
#undef CHECK_COMMON_FIELD
static_assert(sizeof(CSendInfo::m_lParameter1) == 4 && sizeof(CSendInfoV1::m_lParameter2) == 4,
	"Windows long fields must remain 32 bits");
static_assert(offsetof(CSendInfo, m_sha256) == 359 && sizeof(CSendInfo::m_sha256) == 65,
	"SHA tail position/width changed");
static_assert(sizeof(CDittoCF_HDROP) == 44 && alignof(CDittoCF_HDROP) == 2 &&
	offsetof(CDittoCF_HDROP, m_cIP) == 0 &&
	offsetof(CDittoCF_HDROP, m_cComputerName) == 25 &&
	offsetof(CDittoCF_HDROP, respondPort) == 42, "HDROP layout changed");
static_assert(MyEnums::START == 0 && MyEnums::DATA == 1 && MyEnums::DATA_START == 2 &&
	MyEnums::DATA_END == 3 && MyEnums::END == 4 && MyEnums::EXIT == 5 &&
	MyEnums::REQUEST_FILES == 6, "send type numeric values changed");
static_assert(SEND_INFO_VERSION_1 == 1 && SEND_INFO_VERSION_2 == 2 &&
	SEND_INFO_SHA256_HEX_LEN == 64 && SEND_INFO_SHA256_BUF_LEN == 65,
	"protocol version/hash constants changed");
static_assert(ENCRYPTED_SIZE_CSENDINFO == 508 && kEncryptedSizeV2 == 572,
	"encrypted frame size calculation changed");
#ifdef _WIN32
static_assert(sizeof(long) == 4, "native Windows long must be 32 bits");
#endif

namespace {
using Bytes = std::vector<unsigned char>;
int failures = 0;

void Check(bool condition, const std::string& description)
{
	if (!condition)
	{
		++failures;
		std::cerr << "FAIL: " << description << '\n';
	}
}

Bytes Read(const std::string& path)
{
	std::ifstream file(path, std::ios::binary);
	Check(static_cast<bool>(file), "fixture readable: " + path);
	return Bytes(std::istreambuf_iterator<char>(file), std::istreambuf_iterator<char>());
}

template<typename T>
Bytes ObjectBytes(const T& value)
{
	const auto* start = reinterpret_cast<const unsigned char*>(&value);
	return Bytes(start, start + sizeof(value));
}

template<std::size_t Size>
std::string Text(const char (&value)[Size])
{
	const auto end = std::find(value, value + Size, '\0');
	return std::string(value, end);
}

template<std::size_t Size>
std::string Hex(const char (&value)[Size])
{
	std::ostringstream out;
	out << std::hex << std::setfill('0');
	for (unsigned char byte : value)
		out << std::setw(2) << static_cast<unsigned int>(byte);
	return out.str();
}

std::string Summary(const CSendInfo& info)
{
	std::ostringstream out;
	out << "size=" << info.m_nSize << ";version=" << info.m_nVersion
		<< ";type=" << static_cast<int>(info.m_Type)
		<< ";ip=" << Text(info.m_cIP) << ";computer=" << Text(info.m_cComputerName)
		<< ";description=" << Text(info.m_cDesc)
		<< ";parameter1=" << info.m_lParameter1 << ";parameter2=" << info.m_lParameter2
		<< ";md5=" << Text(info.m_md5) << ";manual=" << static_cast<int>(info.m_manualSend)
		<< ";respond_port=" << info.m_respondPort << ";extra_hex=" << Hex(info.m_cExtra)
		<< ";sha256_hex=" << Hex(info.m_sha256);
	return out.str();
}

template<typename T>
void FillPacket(T& info)
{
	info.m_Type = MyEnums::DATA_START;
	std::memcpy(info.m_cIP, "192.0.2.10", 10);
	std::memcpy(info.m_cComputerName, "WP7-PEER", 8);
	std::memcpy(info.m_cDesc, "WP7 file payload", 16);
	info.m_lParameter1 = 305419896;
	info.m_lParameter2 = -1234567;
	std::memcpy(info.m_md5, "0123456789abcdef0123456789abcdef", 32);
	info.m_manualSend = 1;
	info.m_respondPort = 23456;
	for (int i = 0; i < 15; ++i)
		info.m_cExtra[i] = static_cast<char>(i + 1);
}

void TestSerialization(const std::string& root)
{
	const std::uint32_t endian = 1;
	Check(*reinterpret_cast<const unsigned char*>(&endian) == 1, "fixture assumes little-endian peer");
	CSendInfoV1 v1;
	CSendInfo v2;
	CDittoCF_HDROP drop;
	Check(std::all_of(drop.m_cIP, drop.m_cIP + sizeof(drop.m_cIP), [](char c) { return c == 0; }) &&
		std::all_of(drop.m_cComputerName, drop.m_cComputerName + sizeof(drop.m_cComputerName),
			[](char c) { return c == 0; }) && drop.respondPort == 0,
		"HDROP constructor initializes fields (padding intentionally not asserted)");
	Check(ObjectBytes(v1) == Read(root + "/v1-default.input.bin"), "default V1 constructor bytes");
	Check(ObjectBytes(v2) == Read(root + "/v2-default.input.bin"), "default V2 constructor bytes");
	FillPacket(v1);
	FillPacket(v2);
	std::memcpy(v2.m_sha256,
		"0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef", 64);
	Check(ObjectBytes(v1) == Read(root + "/v1-filled.input.bin"), "V1 initialized field serialization");
	Check(ObjectBytes(v2) == Read(root + "/v2-filled.input.bin"), "V2 initialized field serialization");
}

void TestFixtureParsing(const std::string& root)
{
	std::ifstream manifest(root + "/manifest.tsv");
	Check(static_cast<bool>(manifest), "parsed-result manifest readable");
	std::map<std::string, bool> cases{{"v1-default", false}, {"v2-default", false},
		{"v1-filled", false}, {"v2-filled", false}, {"v1-padding", false}};
	std::string line;
	while (std::getline(manifest, line))
	{
		if (!line.empty() && line.back() == '\r')
			line.pop_back();
		if (line.empty() || line[0] == '#' || line == "case\tinput\toutput\tparsed")
			continue;
		std::vector<std::string> fields;
		std::istringstream row(line);
		std::string field;
		while (std::getline(row, field, '\t'))
			fields.push_back(field);
		Check(fields.size() == 4, "manifest has four columns");
		if (fields.size() != 4)
			continue;
		const auto found = cases.find(fields[0]);
		Check(found != cases.end(), "known fixture case: " + fields[0]);
		if (found == cases.end())
			continue;
		Check(!found->second, "fixture case appears once: " + fields[0]);
		found->second = true;
		Bytes input = Read(root + "/" + fields[1]);
		const Bytes expected = Read(root + "/" + fields[2]);
		const std::size_t size = fields[0].find("v1-") == 0 ? 360 : 424;
		Check(input.size() == size && expected.size() == 424, "fixed fixture lengths: " + fields[0]);
		CSendInfo actual;
		Check(AcceptSendInfo(input.data(), static_cast<long>(input.size()), &actual) == TRUE,
			"valid fixture accepted: " + fields[0]);
		Check(ObjectBytes(actual) == expected, "full parsed output bytes: " + fields[0]);
		Check(Summary(actual) == fields[3], "parsed fields match manifest: " + fields[0]);
	}
	for (const auto& item : cases)
		Check(item.second, "required fixture parsed: " + item.first);
}

void ExpectRejected(Bytes input, long length, const std::string& reason)
{
	CSendInfo output;
	auto* bytes = reinterpret_cast<unsigned char*>(&output);
	std::fill(bytes, bytes + sizeof(output), static_cast<unsigned char>(0x6d));
	const Bytes before = ObjectBytes(output);
	Check(AcceptSendInfo(input.data(), length, &output) == FALSE, reason);
	Check(ObjectBytes(output) == before, "rejected parse does not modify output: " + reason);
}

void TestParserBoundaries(const std::string& root)
{
	Bytes v1 = Read(root + "/v1-filled.input.bin");
	Bytes v2 = Read(root + "/v2-filled.input.bin");
	if (v1.size() != 360 || v2.size() != 424)
		return;
	CSendInfo output;
	Check(AcceptSendInfo(nullptr, 424, &output) == FALSE, "null payload rejected");
	Check(AcceptSendInfo(v2.data(), 424, nullptr) == FALSE, "null output rejected");
	for (long length : {-1L, 0L, 1L, 3L, 4L, 359L})
		ExpectRejected(v1, length, "V1 short/invalid length " + std::to_string(length));
	for (long length : {1L, 359L, 360L, 423L})
		ExpectRejected(v2, length, "V2 short length " + std::to_string(length));
	for (int size : {0, 359, 361, 423, 425, 500})
	{
		Bytes invalid = v2;
		std::memcpy(invalid.data(), &size, sizeof(size));
		ExpectRejected(invalid, 424, "invalid declared size " + std::to_string(size));
	}
	// Text fields passed to C-string conversion must terminate within each field.
	for (const auto& source : {v1, v2})
	{
		for (const auto& field : {std::make_pair(std::size_t{12}, std::size_t{20}),
			std::make_pair(std::size_t{32}, std::size_t{16}),
			std::make_pair(std::size_t{48}, std::size_t{250})})
		{
			Bytes invalid = source;
			std::fill(invalid.begin() + field.first, invalid.begin() + field.first + field.second, 'x');
			ExpectRejected(invalid, static_cast<long>(invalid.size()), "unterminated text field " + std::to_string(field.first));
			invalid[field.first + field.second - 1] = 0;
			Check(AcceptSendInfo(invalid.data(), static_cast<long>(invalid.size()), &output) == TRUE,
				"maximum-length terminated text field accepted");
		}
	}
	Bytes unknownVersion = v2;
	const int version = -7;
	std::memcpy(unknownVersion.data() + 8, &version, sizeof(version));
	Check(AcceptSendInfo(unknownVersion.data(), 424, &output) == TRUE && output.m_nVersion == version,
		"legacy parser accepts/preserves unknown version when size matches");
	Bytes extra = v2;
	extra.insert(extra.end(), {0xde, 0xad, 0xbe, 0xef});
	Check(AcceptSendInfo(extra.data(), static_cast<long>(extra.size()), &output) == TRUE,
		"legacy parser accepts trailing bytes");
	Check(ObjectBytes(output) == Read(root + "/v2-filled.output.bin"), "bytes beyond V2 size ignored");
	Bytes extendedV1 = v1;
	extendedV1.resize(424, 0x5c);
	Check(AcceptSendInfo(extendedV1.data(), 424, &output) == TRUE && output.m_nSize == 360,
		"legacy parser accepts V1 size with extended payload");
	Check(output.m_sha256[0] == 0 &&
		std::all_of(output.m_sha256 + 1, output.m_sha256 + 65, [](char c) { return c == 0x5c; }),
		"legacy V1 extended bytes are copied rather than normalized");
}
} // namespace

int main(int argc, char* argv[])
{
	const std::string root = argc > 1 ? argv[1] : "tests/fixtures/refactor/network";
	TestSerialization(root);
	TestFixtureParsing(root);
	TestParserBoundaries(root);
#ifdef WP7_WITH_SOCKET_TESTS
	RunNetworkSocketTests();
#endif
	if (failures != 0)
	{
		std::cerr << failures << " wire compatibility failure(s)\n";
		return 1;
	}
	std::cout << "WP7 fixed wire bytes, layout, constructors and parser checks passed";
#ifndef _WIN32
	std::cout << " (Win32 field-width emulation; Windows ABI/integration unverified)";
#endif
	std::cout << '\n';
	return 0;
}
