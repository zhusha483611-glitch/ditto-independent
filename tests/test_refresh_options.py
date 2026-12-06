#!/usr/bin/env python3
"""Compile production refresh-option accessors and the startup cache assignment.

Profile I/O is an in-memory boundary double for the INI and registry namespaces;
this is not an integration test of Windows profile APIs or the full LoadSettings
routine. The tested initialization and accessor statements come from Options.cpp.
"""

from pathlib import Path
import os
import re
import subprocess
import tempfile


ROOT = Path(__file__).resolve().parents[1]


def method(source: str, signature: str) -> str:
    start = source.index(signature)
    brace = source.index("{", start)
    end, depth = brace + 1, 1
    while depth:
        depth += (source[end] == "{") - (source[end] == "}")
        end += 1
    return source[start:end]


def main() -> None:
    source = (ROOT / "src/Options.cpp").read_text(encoding="utf-8")
    initializer = re.search(
        r"BOOL CGetSetOptions::m_refreshViewAfterPasting\s*=\s*[^;]+;", source
    )
    assert initializer, "missing refresh cache initializer"
    load = method(source, "void CGetSetOptions::LoadSettings()")
    # Only the refresh cache statement is compiled: backend discovery and other
    # MFC-dependent startup work are outside this harness's boundary.
    load_statements = re.findall(r"\bm_refreshViewAfterPasting\s*=\s*[^;]+;", load)
    assert len(load_statements) == 1, "LoadSettings must initialize the refresh cache exactly once"
    methods = "\n".join(
        method(source, signature)
        for signature in (
            "BOOL CGetSetOptions::GetRefreshViewAfterPasting()",
            "void CGetSetOptions::SetRefreshViewAfterPasting(BOOL val)",
            "BOOL CGetSetOptions::GetSupportAllTypes()",
            "void CGetSetOptions::SetSupportAllTypes(BOOL val)",
        )
    )
    harness = r'''
#include <cassert>
#include <map>
#include <string>
using BOOL = int;
#define FALSE 0
#define TRUE 1
class CGetSetOptions {
public:
    static BOOL m_refreshViewAfterPasting;
    static int backend;
    static std::map<std::string, long> profile[2];
    static long GetProfileLong(const char* key, long fallback) {
        const auto found = profile[backend].find(key);
        return found == profile[backend].end() ? fallback : found->second;
    }
    static void SetProfileLong(const char* key, long value) { profile[backend][key] = value; }
    static BOOL GetRefreshViewAfterPasting();
    static void SetRefreshViewAfterPasting(BOOL val);
    static BOOL GetSupportAllTypes();
    static void SetSupportAllTypes(BOOL val);
    static void LoadRefreshCache();
};
int CGetSetOptions::backend = 0;
std::map<std::string, long> CGetSetOptions::profile[2];
'''
    harness += initializer.group() + "\n" + methods
    harness += "\nvoid CGetSetOptions::LoadRefreshCache() {\n" + "\n".join(load_statements) + "\n}\n"
    harness += r'''
int main() {
    // The pre-load process default and the persisted getter agree.
    assert(CGetSetOptions::m_refreshViewAfterPasting == FALSE);
    assert(CGetSetOptions::GetRefreshViewAfterPasting() == FALSE);
    for (int backend = 0; backend < 2; ++backend) {
        CGetSetOptions::backend = backend;
        CGetSetOptions::profile[backend].clear();
        CGetSetOptions::m_refreshViewAfterPasting = TRUE;
        CGetSetOptions::LoadRefreshCache();
        assert(CGetSetOptions::m_refreshViewAfterPasting == FALSE);
        for (BOOL refresh : {FALSE, TRUE}) {
            CGetSetOptions::SetRefreshViewAfterPasting(refresh);
            assert(CGetSetOptions::m_refreshViewAfterPasting == refresh);
            assert(CGetSetOptions::GetRefreshViewAfterPasting() == refresh);
            for (BOOL support : {FALSE, TRUE}) {
                CGetSetOptions::SetSupportAllTypes(support);
                assert(CGetSetOptions::GetSupportAllTypes() == support);
                assert(CGetSetOptions::m_refreshViewAfterPasting == refresh);
                assert(CGetSetOptions::GetRefreshViewAfterPasting() == refresh);
            }
            // Simulate fresh process cache state with the same profile store.
            CGetSetOptions::m_refreshViewAfterPasting = !refresh;
            CGetSetOptions::LoadRefreshCache();
            assert(CGetSetOptions::m_refreshViewAfterPasting == refresh);
            assert(CGetSetOptions::GetRefreshViewAfterPasting() == refresh);
        }
    }
    // Stores are independent: changing the selected backend must reload it.
    CGetSetOptions::backend = 0;
    CGetSetOptions::SetRefreshViewAfterPasting(FALSE);
    CGetSetOptions::backend = 1;
    CGetSetOptions::SetRefreshViewAfterPasting(TRUE);
    CGetSetOptions::backend = 0;
    CGetSetOptions::LoadRefreshCache();
    assert(CGetSetOptions::m_refreshViewAfterPasting == FALSE);
}
'''
    with tempfile.TemporaryDirectory(prefix="ditto-refresh-options-") as temporary:
        directory = Path(temporary)
        cpp, binary = directory / "refresh.cpp", directory / "refresh"
        cpp.write_text(harness, encoding="utf-8")
        subprocess.run(
            [os.environ.get("CXX", "g++"), "-std=c++17", "-Wall", "-Wextra", "-Werror", str(cpp), "-o", str(binary)],
            cwd=ROOT, check=True,
        )
        subprocess.run([str(binary)], cwd=ROOT, check=True)
    print("production refresh cache/accessor checks passed (defaults, reload, independent settings/backends)")


if __name__ == "__main__":
    main()
