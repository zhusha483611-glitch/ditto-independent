// Static deletion-safety checks for the WP2 dead-code cleanup.
//
// The pre-change candidate inventory and active boundaries are frozen in
// tests/fixtures/refactor/wp2-dead-code.tsv. This test checks source absence,
// project registration consistency, and preservation of named live seams;
// it does not validate Windows/MFC integration or runtime behavior.
//
// Build and run from the repository root:
//   g++ -std=c++17 -Wall -Wextra tests/test_wp2_receive_shell_removal.cpp -o /tmp/test_wp2_dead_code
//   /tmp/test_wp2_dead_code

#include <cctype>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <string>
#include <system_error>
#include <vector>

namespace {

struct Requirement
{
	std::string kind;
	std::string value;
};

int failures = 0;

void Check(bool condition, const std::string& description)
{
	if (!condition)
	{
		++failures;
		std::cerr << "FAIL: " << description << '\n';
	}
}

bool ReadFile(const std::filesystem::path& path, std::string& contents)
{
	std::ifstream file(path, std::ios::binary);
	if (!file)
	{
		return false;
	}
	contents.assign(std::istreambuf_iterator<char>(file), std::istreambuf_iterator<char>());
	return true;
}

std::string NormalizeProjectText(std::string contents)
{
	for (char& character : contents)
	{
		const unsigned char value = static_cast<unsigned char>(character);
		character = value == '/' ? '\\' : static_cast<char>(std::tolower(value));
	}
	return contents;
}

std::string NormalizeProjectPath(std::string path)
{
	return NormalizeProjectText(path);
}

bool HasProjectInclude(const std::string& normalizedContents, const std::string& path)
{
	return normalizedContents.find("include=\"" + NormalizeProjectPath(path) + "\"") != std::string::npos;
}

bool IsSourceFile(const std::filesystem::path& path)
{
	const std::string extension = path.extension().string();
	return extension == ".c" || extension == ".cc" || extension == ".cpp" ||
		extension == ".h" || extension == ".hpp" || extension == ".inl";
}

bool IsSkippedDirectory(const std::filesystem::path& path)
{
	const std::string directory = path.filename().string();
	return directory == ".git" || directory == ".omx" || directory == ".codex" ||
		directory == ".vs" || directory == "build" || directory == "out";
}

bool LoadManifest(std::vector<Requirement>& requirements)
{
	std::ifstream file("tests/fixtures/refactor/wp2-dead-code.tsv", std::ios::binary);
	if (!file)
	{
		Check(false, "WP2 structural fixture can be read");
		return false;
	}

	std::string line;
	std::size_t lineNumber = 0;
	while (std::getline(file, line))
	{
		++lineNumber;
		if (!line.empty() && line.back() == '\r')
		{
			line.pop_back();
		}
		if (line.empty() || line[0] == '#')
		{
			continue;
		}

		const std::size_t separator = line.find('\t');
		if (separator == std::string::npos || separator == 0 || separator + 1 >= line.size())
		{
			Check(false, "fixture line " + std::to_string(lineNumber) + " has kind and value columns");
			continue;
		}
		requirements.push_back({line.substr(0, separator), line.substr(separator + 1)});
	}
	Check(!requirements.empty(), "WP2 structural fixture contains checks");
	return !requirements.empty();
}

bool LoadSourceCorpus(std::string& corpus)
{
	std::error_code error;
	const std::filesystem::path root = std::filesystem::current_path();
	const std::filesystem::path selfTestPath =
		(root / "tests/test_wp2_receive_shell_removal.cpp").lexically_normal();
	std::filesystem::recursive_directory_iterator it(root, error);
	std::filesystem::recursive_directory_iterator end;
	for (; !error && it != end; it.increment(error))
	{
		const bool isDirectory = it->is_directory(error);
		if (error)
		{
			Check(false, "source tree entries can be classified");
			return false;
		}
		if (isDirectory)
		{
			if (IsSkippedDirectory(it->path()))
			{
				it.disable_recursion_pending();
			}
			continue;
		}
		const bool isRegularFile = it->is_regular_file(error);
		if (error)
		{
			Check(false, "source tree entries can be classified");
			return false;
		}
		if (!isRegularFile || !IsSourceFile(it->path()) ||
			it->path().lexically_normal() == selfTestPath)
		{
			continue;
		}

		std::string contents;
		if (!ReadFile(it->path(), contents))
		{
			Check(false, "source file can be read: " + it->path().string());
			continue;
		}
		corpus.append(contents);
		corpus.push_back('\n');
	}
	Check(!error, "production and test source trees can be scanned");
	return !error;
}

void CheckManifestRequirements(const std::vector<Requirement>& requirements)
{
	std::string sourceCorpus;
	LoadSourceCorpus(sourceCorpus);
	std::string projectContents;
	std::string filtersContents;
	const bool haveProject = ReadFile("CP_Main.vcxproj", projectContents);
	const bool haveFilters = ReadFile("CP_Main.vcxproj.filters", filtersContents);
	Check(haveProject, "CP_Main.vcxproj can be read");
	Check(haveFilters, "CP_Main.vcxproj.filters can be read");
	projectContents = NormalizeProjectText(projectContents);
	filtersContents = NormalizeProjectText(filtersContents);

	for (const Requirement& requirement : requirements)
	{
		if (requirement.kind == "remove_file")
		{
			Check(!std::filesystem::exists(requirement.value),
				"removed candidate file is absent: " + requirement.value);
		}
		else if (requirement.kind == "remove_source_token")
		{
			Check(sourceCorpus.find(requirement.value) == std::string::npos,
				"removed source reference is absent: " + requirement.value);
		}
		else if (requirement.kind == "remove_project_include")
		{
			Check(haveProject && !HasProjectInclude(projectContents, requirement.value),
				"removed project Include is absent: " + requirement.value);
			Check(haveFilters && !HasProjectInclude(filtersContents, requirement.value),
				"removed filter Include is absent: " + requirement.value);
		}
		else if (requirement.kind == "keep_file")
		{
			Check(std::filesystem::exists(requirement.value),
				"active boundary file remains: " + requirement.value);
		}
		else if (requirement.kind == "keep_source_token")
		{
			Check(sourceCorpus.find(requirement.value) != std::string::npos,
				"active boundary source reference remains: " + requirement.value);
		}
		else if (requirement.kind == "keep_project_include")
		{
			Check(haveProject && HasProjectInclude(projectContents, requirement.value),
				"active project Include remains: " + requirement.value);
			Check(haveFilters && HasProjectInclude(filtersContents, requirement.value),
				"active filter Include remains: " + requirement.value);
		}
		else
		{
			Check(false, "fixture kind is recognized: " + requirement.kind);
		}
	}
}

} // namespace

int main()
{
	std::vector<Requirement> requirements;
	if (LoadManifest(requirements))
	{
		CheckManifestRequirements(requirements);
	}
	if (failures != 0)
	{
		std::cerr << failures << " failure(s)\n";
		return 1;
	}
	std::cout << "WP2 dead-code structural checks passed (static deletion-safety only)\n";
	return 0;
}
