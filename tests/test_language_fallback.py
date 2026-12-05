#!/usr/bin/env python3
"""Exercise extracted startup fallback and path construction with file adapters.

The production startup block, default option getter, and language-loader prefix
are compiled unchanged. CString, profile storage, logging and XML loading are
adapters: this proves fallback/path behavior, not MFC or actual XML integration.
"""

import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


def extract_between(source, start, end):
    begin = source.index(start)
    return source[begin:source.index(end, begin)]


def build_harness(startup=None):
    if startup is None:
        startup = extract_between(
            (ROOT / "src/CP_Main.cpp").read_text(encoding="utf-8-sig"),
            "CString csFile = CGetSetOptions::GetLanguageFile();",
            "m_icuString.Load();",
        )
    loader = extract_between(
        (ROOT / "src/MultiLanguage.cpp").read_text(encoding="utf-8-sig"),
        'm_csLastError = "";',
        "tinyxml2::XMLDocument doc;",
    )
    getter = extract_between(
        (ROOT / "src/Options.cpp").read_text(encoding="utf-8-sig"),
        "CString CGetSetOptions::GetLanguageFile()",
        "void CGetSetOptions::SetLanguageFile",
    )
    return r'''
#include <filesystem>
#include <iostream>
#include <optional>
#include <string>
#include <vector>
#define _T(text) text
constexpr int PATH_LANGUAGE = 1;

struct CString : std::string {
    using std::string::string;
    CString(std::string value) : std::string(std::move(value)) {}
    int GetLength() const { return static_cast<int>(size()); }
    template<typename... Args> void Format(const Args&...) {}
};
void Log(const CString&) {}
struct CGetSetOptions {
    static inline std::optional<std::string> configured;
    static inline std::string directory;
    static CString GetProfileString(const char*, const char* defaultValue) {
        return configured.value_or(defaultValue);
    }
    static CString GetLanguageFile();
    static CString GetPath(int) { return directory; }
};
__GETTER__
struct Language {
    CString m_csLastError;
    std::vector<std::string> attempts;
    std::string loaded;
    void ClearArrays() { loaded.clear(); }
    bool LoadLanguageFile(CString csFile) {
        attempts.push_back(csFile);
        __LOADER__
        if (!std::filesystem::is_regular_file(std::filesystem::u8path(csPath.c_str()))) {
            m_csLastError = "file missing";
            return false;
        }
        loaded = std::filesystem::u8path(csPath.c_str()).filename().u8string();
        return true;
    }
};
struct Application {
    Language m_Language;
    void Startup() {
        __STARTUP__
    }
};
int main(int argc, char** argv) {
    if (argc != 2) return 2;
    CGetSetOptions::directory = std::filesystem::path(argv[1]).u8string() + "/";
    struct Case {
        std::optional<std::string> configured;
        std::string expectedFile;
        std::vector<std::string> expectedAttempts;
    };
    const std::vector<Case> cases = {
        {std::nullopt, "English.xml", {"", "English"}},
        {"", "English.xml", {"", "English"}},
        {"MissingLanguageRegressionProbe", "English.xml", {"MissingLanguageRegressionProbe", "English"}},
        {"Dutch", "Dutch.xml", {"Dutch"}},
    };
    for (const auto& check : cases) {
        CGetSetOptions::configured = check.configured;
        Application app;
        app.Startup();
        if (app.m_Language.loaded != check.expectedFile ||
            app.m_Language.attempts != check.expectedAttempts) {
            std::cerr << "language fallback/path mismatch for "
                      << check.configured.value_or("<default>") << '\n';
            return 1;
        }
    }
    std::cout << "production language fallback/path checks passed\n";
}
'''.replace("__GETTER__", getter).replace("__LOADER__", loader).replace("__STARTUP__", startup)


def run_harness(program):
    windows = os.name == "nt"
    compiler = shutil.which("cl" if windows else "g++")
    if not compiler:
        raise RuntimeError("cl (Windows) or g++ (Linux) is required for the language fallback harness")
    with tempfile.TemporaryDirectory(prefix="ditto-language-fallback-") as temporary:
        directory = Path(temporary)
        source = directory / "language_fallback.cpp"
        binary = directory / ("language_fallback.exe" if windows else "language_fallback")
        source.write_text(program, encoding="utf-8")
        command = ([compiler, "/nologo", "/std:c++17", "/EHsc", "/W4", "/utf-8",
                    str(source), "/Fe:" + str(binary)] if windows else
                   [compiler, "-std=c++17", "-Wall", "-Wextra", "-Werror",
                    str(source), "-o", str(binary)])
        subprocess.run(command, cwd=directory, check=True)
        return subprocess.run([str(binary), str(ROOT / "Debug/Language")],
                              cwd=directory, text=True, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, check=False)


class LanguageFallbackTests(unittest.TestCase):
    def test_startup_fallback_and_valid_selection(self):
        result = run_harness(build_harness())
        self.assertEqual(result.returncode, 0, result.stdout)

    def test_language_corpus_is_utf8(self):
        files = sorted((ROOT / "Debug/Language").glob("*.xml"))
        self.assertTrue(files, "language corpus must be present")
        for path in files:
            with self.subTest(language=path.name):
                # The production text conversion explicitly uses CP_UTF8.
                path.read_bytes().decode("utf-8-sig")


if __name__ == "__main__":
    unittest.main()
