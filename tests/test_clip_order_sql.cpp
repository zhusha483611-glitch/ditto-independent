// Freeze the legacy SQL templates used by CClip persistence and ordering.
// Expected fragments live in tests/fixtures/refactor/clip-order.sql and were
// copied from the pre-refactor Clip.cpp call sites. This source-level test is
// portable; it does not execute MFC or replace the Windows DB integration
// procedure documented beside the fixture.
//
// Build & run from the repository root:
//   g++ -std=c++17 -Wall -Wextra -Werror tests/test_clip_order_sql.cpp -o /tmp/test_clip_order_sql
//   /tmp/test_clip_order_sql
//   cl /nologo /std:c++17 /W4 /WX /EHsc tests\test_clip_order_sql.cpp /Fe:test_clip_order_sql.exe
//   .\test_clip_order_sql.exe

#include <cstdio>
#include <cctype>
#include <fstream>
#include <iterator>
#include <map>
#include <string>
#include <vector>

static int g_failures = 0;

#define CHECK_TRUE(cond) do { \
	if (!(cond)) { \
		g_failures++; \
		std::printf("FAIL %s:%ld  %s\n", __FILE__, (long)__LINE__, #cond); \
	} \
} while (0)

struct FrozenQuery
{
	std::string label;
	std::string method;
	std::vector<std::string> fragments;
};

struct FrozenArguments
{
	std::string method;
	std::string arguments;
};

static bool ReadFile(const char* path, std::string& contents)
{
	std::ifstream file(path, std::ios::binary);
	if (!file)
		return false;

	contents.assign(std::istreambuf_iterator<char>(file), std::istreambuf_iterator<char>());
	return true;
}

static bool StartsWith(const std::string& value, const char* prefix)
{
	return value.compare(0, std::string(prefix).size(), prefix) == 0;
}

static std::vector<FrozenQuery> ReadFrozenQueries(const std::string& fixture)
{
	std::vector<FrozenQuery> queries;
	FrozenQuery current;
	bool hasCurrent = false;
	size_t offset = 0;

	while (offset <= fixture.size())
	{
		const size_t end = fixture.find('\n', offset);
		std::string line = fixture.substr(offset, end == std::string::npos ? std::string::npos : end - offset);
		if (!line.empty() && line.back() == '\r')
			line.pop_back();

		if (StartsWith(line, "-- @query "))
		{
			if (hasCurrent)
				queries.push_back(current);

			current = FrozenQuery();
			current.label = line.substr(10);
			const size_t dot = current.label.find('.');
			current.method = current.label.substr(0, dot);
			hasCurrent = true;
		}
		else if (hasCurrent && StartsWith(line, "-- |"))
		{
			std::string fragment = line.substr(4);
			if (fragment.size() >= 2 && fragment.compare(fragment.size() - 2, 2, "\\s") == 0)
			{
				fragment.erase(fragment.size() - 2);
				fragment.push_back(' ');
			}
			current.fragments.push_back(fragment);
		}
		else if (hasCurrent)
		{
			queries.push_back(current);
			current = FrozenQuery();
			hasCurrent = false;
		}

		if (end == std::string::npos)
			break;
		offset = end + 1;
	}

	if (hasCurrent)
		queries.push_back(current);
	return queries;
}

static std::vector<FrozenArguments> ReadFrozenArguments(const std::string& fixture)
{
	std::vector<FrozenArguments> arguments;
	size_t offset = 0;
	while (offset <= fixture.size())
	{
		const size_t end = fixture.find('\n', offset);
		std::string line = fixture.substr(offset, end == std::string::npos ? std::string::npos : end - offset);
		if (!line.empty() && line.back() == '\r')
			line.pop_back();

		if (StartsWith(line, "-- @args "))
		{
			const size_t methodStart = 9;
			const size_t separator = line.find(' ', methodStart);
			if (separator != std::string::npos)
			{
				FrozenArguments item;
				item.method = line.substr(methodStart, separator - methodStart);
				item.arguments = line.substr(separator + 1);
				arguments.push_back(item);
			}
		}

		if (end == std::string::npos)
			break;
		offset = end + 1;
	}
	return arguments;
}

static bool SkipQuoted(const std::string& source, size_t& offset, char quote, std::string* value)
{
	if (offset >= source.size() || source[offset] != quote)
		return false;

	++offset;
	while (offset < source.size())
	{
		const char ch = source[offset++];
		if (ch == quote)
			return true;
		if (ch == '\\' && offset < source.size())
		{
			const char escaped = source[offset++];
			if (value)
			{
				switch (escaped)
				{
				case 'n': value->push_back('\n'); break;
				case 'r': value->push_back('\r'); break;
				case 't': value->push_back('\t'); break;
				default: value->push_back(escaped); break;
				}
			}
		}
		else if (value)
		{
			value->push_back(ch);
		}
	}
	return false;
}

static bool SkipComment(const std::string& source, size_t& offset)
{
	if (offset + 1 >= source.size() || source[offset] != '/')
		return false;

	if (source[offset + 1] == '/')
	{
		offset += 2;
		while (offset < source.size() && source[offset] != '\n')
			++offset;
		return true;
	}
	if (source[offset + 1] == '*')
	{
		offset += 2;
		while (offset + 1 < source.size() && !(source[offset] == '*' && source[offset + 1] == '/'))
			++offset;
		if (offset + 1 < source.size())
			offset += 2;
		return true;
	}
	return false;
}

static bool ExtractFunctionLiterals(const std::string& source, const std::string& name,
	std::vector<std::string>& literals, std::string* body = nullptr)
{
	const std::string signature = "CClip::" + name + "(";
	const size_t signatureAt = source.find(signature);
	if (signatureAt == std::string::npos)
		return false;

	size_t open = source.find('{', signatureAt + signature.size());
	if (open == std::string::npos)
		return false;

	int depth = 1;
	size_t offset = open + 1;
	while (offset < source.size() && depth > 0)
	{
		if (SkipComment(source, offset))
			continue;

		if (source[offset] == '"')
		{
			std::string literal;
			if (!SkipQuoted(source, offset, '"', &literal))
				return false;
			literals.push_back(literal);
			continue;
		}
		if (source[offset] == '\'')
		{
			if (!SkipQuoted(source, offset, '\'', nullptr))
				return false;
			continue;
		}
		if (source[offset] == '{')
			++depth;
		else if (source[offset] == '}')
			--depth;
		++offset;
	}

	if (depth != 0)
		return false;
	if (body)
		*body = source.substr(open + 1, offset - open - 2);
	return true;
}

static void CheckFrozenQueries(const std::string& clipSource, const std::string& fixture)
{
	const std::vector<FrozenQuery> queries = ReadFrozenQueries(fixture);
	CHECK_TRUE(queries.size() == 26);

	std::map<std::string, std::vector<std::string>> methodLiterals;
	std::map<std::string, size_t> methodCursors;
	for (const FrozenQuery& query : queries)
	{
		CHECK_TRUE(!query.fragments.empty());
		if (methodLiterals.find(query.method) == methodLiterals.end())
		{
			std::vector<std::string> literals;
			CHECK_TRUE(ExtractFunctionLiterals(clipSource, query.method, literals));
			methodLiterals[query.method] = literals;
			methodCursors[query.method] = 0;
		}

		const std::vector<std::string>& actual = methodLiterals[query.method];
		size_t cursor = methodCursors[query.method];
		for (const std::string& fragment : query.fragments)
		{
			while (cursor < actual.size() && actual[cursor] != fragment)
				++cursor;
			if (cursor == actual.size())
			{
				++g_failures;
				std::printf("FAIL missing frozen SQL fragment in %s: [%s]\n",
					query.label.c_str(), fragment.c_str());
				break;
			}
			++cursor;
		}
		methodCursors[query.method] = cursor;
	}
}

static std::string CompactWhitespace(const std::string& value)
{
	std::string compact;
	for (char ch : value)
	{
		if (!std::isspace(static_cast<unsigned char>(ch)))
			compact.push_back(ch);
	}
	return compact;
}

static void CheckFrozenArguments(const std::string& clipSource, const std::string& fixture)
{
	const std::vector<FrozenArguments> arguments = ReadFrozenArguments(fixture);
	CHECK_TRUE(arguments.size() == 22);
	std::map<std::string, std::string> compactBodies;
	std::map<std::string, size_t> cursors;
	for (const FrozenArguments& item : arguments)
	{
		if (compactBodies.find(item.method) == compactBodies.end())
		{
			std::vector<std::string> literals;
			std::string body;
			CHECK_TRUE(ExtractFunctionLiterals(clipSource, item.method, literals, &body));
			compactBodies[item.method] = CompactWhitespace(body);
			cursors[item.method] = 0;
		}

		const std::string& body = compactBodies[item.method];
		const std::string expected = CompactWhitespace(item.arguments);
		const size_t at = body.find(expected, cursors[item.method]);
		if (at == std::string::npos)
		{
			++g_failures;
			std::printf("FAIL missing frozen SQL arguments in %s: [%s]\n",
				item.method.c_str(), item.arguments.c_str());
		}
		else
		{
			cursors[item.method] = at + expected.size();
		}
	}
}

static void CheckSharedEscaping(const std::string& clipSource)
{
	std::vector<std::string> helperLiterals;
	std::string helperBody;
	const size_t helperAt = clipSource.find("static void EscapeSqlLiteral(");
	CHECK_TRUE(helperAt != std::string::npos);
	if (helperAt == std::string::npos)
		return;

	const size_t open = clipSource.find('{', helperAt);
	const size_t close = clipSource.find('}', open);
	CHECK_TRUE(open != std::string::npos && close != std::string::npos);
	if (open != std::string::npos && close != std::string::npos)
		helperBody = clipSource.substr(open + 1, close - open - 1);
	CHECK_TRUE(helperBody.find("value.Replace(_T(\"'\"), _T(\"''\"));") != std::string::npos);

	for (const char* method : {"AddToMainTable", "ModifyMainTable"})
	{
		std::vector<std::string> literals;
		std::string body;
		CHECK_TRUE(ExtractFunctionLiterals(clipSource, method, literals, &body));
		CHECK_TRUE(body.find("EscapeSqlLiteral(m_Desc);") != std::string::npos);
		CHECK_TRUE(body.find("EscapeSqlLiteral(m_csQuickPaste);") != std::string::npos);
	}
}

static void CheckTransactionBoundaries(const std::string& clipSource)
{
	for (const char* method : {
		"AddToMainTable", "ModifyMainTable", "MoveUp", "MoveDown",
		"GetNewOrder", "GetNewLastOrder", "GetNewTopSticky", "GetNewLastSticky"})
	{
		std::vector<std::string> literals;
		std::string body;
		CHECK_TRUE(ExtractFunctionLiterals(clipSource, method, literals, &body));
		for (const char* transactionCall : {
			"BeginTransaction", "Commit", "Rollback", "BEGIN TRANSACTION", "COMMIT", "ROLLBACK"})
		{
			CHECK_TRUE(body.find(transactionCall) == std::string::npos);
		}
	}
}

static void CheckFixtureCases(const std::string& fixture)
{
	CHECK_TRUE(fixture.find("CREATE TABLE IF NOT EXISTS Main") != std::string::npos);
	CHECK_TRUE(fixture.find("INSERT INTO Main (lID") != std::string::npos);
	for (const char* marker : {
		"@sequence root_nonsticky", "@sequence root_sticky",
		"@sequence group10_nonsticky", "@sequence group10_sticky",
		"@getter GetNewOrder.root=191 GetNewOrder.group10=91",
		"@getter GetNewLastOrder.root=74 GetNewLastOrder.group10=-1",
		"@getter GetNewTopSticky.root=10 GetNewTopSticky.group10=10",
		"@getter GetNewLastSticky.root=-1 GetNewLastSticky.group10=-1",
		"@move MoveUp root_nonsticky", "@move MoveDown root_nonsticky",
		"@move MoveUp group10_nonsticky", "@move MoveDown group10_nonsticky",
		"@move MoveUp root_sticky", "@move MoveDown root_sticky",
		"@move MoveUp group10_sticky", "@move MoveDown group10_sticky",
		"@edge empty-list", "@edge single-item", "@edge missing-target",
		"@edge cross-group", "@edge reordering"})
	{
		CHECK_TRUE(fixture.find(marker) != std::string::npos);
	}
}

int main()
{
	std::string clipSource;
	std::string fixture;
	CHECK_TRUE(ReadFile("src/Clip.cpp", clipSource));
	CHECK_TRUE(ReadFile("tests/fixtures/refactor/clip-order.sql", fixture));
	if (clipSource.empty() || fixture.empty())
		return 1;

	CheckFrozenQueries(clipSource, fixture);
	CheckFrozenArguments(clipSource, fixture);
	CheckSharedEscaping(clipSource);
	CheckTransactionBoundaries(clipSource);
	CheckFixtureCases(fixture);

	if (g_failures > 0)
	{
		std::printf("%d failure(s)\n", g_failures);
		return 1;
	}
	std::printf("all clip order SQL checks passed\n");
	return 0;
}
