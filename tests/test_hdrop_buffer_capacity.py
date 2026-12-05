#!/usr/bin/env python3
"""Check production HDROP buffers and Unicode filename truncation safely.

Compiles both complete aggregator implementations plus the actual TCHAR buffer
declarations/API calls from Clip, ClipboardSaveRestore and FileSend. The API adapter rejects
an advertised count larger than the array before copying. Use --contract-only on
old sources to demonstrate the contract defect without an over-length input.
"""

import argparse
from pathlib import Path
import re
import subprocess
import tempfile


ROOT = Path(__file__).resolve().parents[1]
NAMES = ["CF_UnicodeTextAggregator", "CF_HDropAggregator"]

PRELUDE = r'''
#include "clip_aggregator_shim.h"
#include <iostream>
#include <type_traits>
#include <utility>
static int failures = 0;
static unsigned bufferCalls = 0;
static void Check(bool condition, const char* message) {
    if (!condition) { ++failures; std::cerr << "FAIL: " << message << '\n'; }
}
template<class Buffer>
static UINT CheckedDragQueryFile(HDROP drop, UINT index, Buffer&& buffer, UINT count) {
    using Array = std::remove_reference_t<Buffer>;
    if constexpr (std::is_array_v<Array>) {
        constexpr auto actual = std::extent_v<Array>;
        ++bufferCalls;
        if (count != actual) {
            ++failures;
            std::cerr << "FAIL: DragQueryFile advertised " << count
                      << " characters for a " << actual << "-character array\n";
        }
        if (count > actual) {
            // Diagnose the original contract safely before any API copy.
            buffer[0] = 0;
            return 0;
        }
        return ::DragQueryFile(drop, index, buffer, count);
    } else {
        Check(count == 0, "file-count query has no output buffer");
        return ::DragQueryFile(drop, index, nullptr, count);
    }
}
#define DragQueryFile CheckedDragQueryFile
'''

MAIN = r'''
static CStringW Prefix(const std::vector<wchar_t>& path) {
    return CStringW(path.data(), static_cast<int>(std::min<std::size_t>(path.size() - 1, MAX_PATH - 1)));
}
static void TestAggregators(HDROP input, const CStringW& expected) {
    CCF_UnicodeTextAggregator text(CStringW(L"|"));
    Check(text.AddClip(input, static_cast<int>(GlobalSize(input)), 0, 1, CF_HDROP),
          "Unicode aggregator accepts filename");
    auto output = text.GetHGlobal();
    Check(CStringW(static_cast<const wchar_t*>(output)) == expected + L"\r\n",
          "Unicode aggregator retains bounded filename and CRLF");
    GlobalFree(output);
    CCF_HDropAggregator files;
    Check(files.AddClip(input, static_cast<int>(GlobalSize(input)), 0, 1, CF_HDROP),
          "HDROP aggregator accepts filename");
    output = files.GetHGlobal();
    const auto paths = DropPaths(output);
    Check(paths.size() == 1, "HDROP output contains one filename");
    if (paths.size() == 1) Check(paths[0] == expected, "HDROP output filename is bounded");
    GlobalFree(output);
}

int main(int argc, char**) {
    static_assert(sizeof(wchar_t) == 2, "Use -fshort-wchar for Windows UTF-16");
    const bool contractOnly = argc > 1;
    const std::size_t sizes[] = {18, MAX_PATH - 1, MAX_PATH, MAX_PATH + 83};
    for (auto size : sizes) {
        if (contractOnly && size != sizes[0]) break;
        // Include non-ASCII UTF-16 code units in every filename.
        std::vector<wchar_t> path(size, L'中');
        path[0] = L'C'; path[1] = L':'; path[2] = L'\\';
        path.push_back(0);
        const auto expected = Prefix(path);
        CFileRecieve builder;
        builder.AddFile(CStringW(path.data()));
        auto input = builder.CreateCF_HDROPBuffer();
        const auto before = bufferCalls;
        TestAggregators(input, expected);
        // Call sites from CClip, RestoreTextOnly and CFileSend.
        for (auto site : {Site0, Site1, Site2, Site3}) {
            Check(site(input) == expected, "production local buffer keeps bounded filename");
        }
        Check(bufferCalls == before + 6, "all six production API calls were exercised");
        GlobalFree(input);
    }
    Check(allocations.empty(), "all test clipboard allocations released");
    if (failures) return 1;
    std::cout << "six production HDROP sites: Unicode path capacity/truncation passed\n";
}
'''


def without_includes(text):
    return re.sub(r"^\s*#\s*(?:include|pragma once)[^\n]*", "", text, flags=re.MULTILINE)


def local_buffer_sites(source):
    """Keep the exact local declaration and complete balanced API expression."""
    sites = []
    pattern = r"\bDragQueryFile\s*\(\s*drop\s*,\s*nFile\s*,\s*(\w+)\s*,"
    for match in re.finditer(pattern, source):
        name = match.group(1)
        declarations = list(re.finditer(
            r"\bTCHAR\s+" + re.escape(name) + r"\s*\[\s*MAX_PATH\s*\]\s*;",
            source[:match.start()],
        ))
        if not declarations:
            raise ValueError(f"missing local TCHAR array for {name}")
        opening = source.index("(", match.start())
        depth = 1
        end = opening + 1
        while depth and end < len(source):
            depth += (source[end] == "(") - (source[end] == ")")
            end += 1
        if depth:
            raise ValueError("unclosed DragQueryFile call")
        sites.append((declarations[-1].group(), source[match.start():end], name))
    return sites


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-dir", type=Path, default=ROOT / "src")
    parser.add_argument("--contract-only", action="store_true")
    parser.add_argument("--sanitize", action="store_true")
    args = parser.parse_args()
    parts = [PRELUDE, f'#include "{ROOT / "src/ClipAggregatorBuffer.h"}"',
             without_includes((ROOT / "src/IClipAggregator.h").read_text())]
    for name in NAMES:
        parts.append(without_includes((ROOT / "src" / (name + ".h")).read_text()))
    for name in NAMES:
        parts.append(without_includes((args.source_dir / (name + ".cpp")).read_text()))
    receive = (ROOT / "src/FileRecieve.cpp").read_text()
    start = receive.index("HGLOBAL CFileRecieve::CreateCF_HDROPBufferAsString()")
    buffer_start = receive.index("HGLOBAL CFileRecieve::CreateCF_HDROPBuffer()", start)
    parts.append(receive[start:receive.index("\n}", buffer_start) + 2])

    sites = []
    for name, count in [("Clip.cpp", 2), ("ClipboardSaveRestore.cpp", 1), ("FileSend.cpp", 1)]:
        found = local_buffer_sites((args.source_dir / name).read_text())
        if len(found) != count:
            raise ValueError(f"expected {count} local API sites in {name}, got {len(found)}")
        sites.extend(found)
    for index, (declaration, call, buffer) in enumerate(sites):
        parts.append(f'''static CStringW Site{index}(HDROP drop) {{
            int nFile = 0;
            {declaration}
            UINT copied = {call};
            Check(copied < MAX_PATH, "result fits actual local array");
            Check({buffer}[copied] == 0, "API result is terminated within array");
            return CStringW({buffer}, copied);
        }}''')
    parts.append(MAIN)
    with tempfile.TemporaryDirectory(prefix="ditto-hdrop-capacity-") as directory:
        cpp = Path(directory) / "hdrop_capacity.cpp"
        exe = Path(directory) / "hdrop_capacity"
        cpp.write_text("\n".join(parts))
        command = ["g++", "-std=c++17", "-Wall", "-Wextra", "-Wno-unused-parameter",
                   "-Wno-conversion-null", "-fshort-wchar", "-I" + str(ROOT / "tests/support"),
                   str(cpp), "-o", str(exe)]
        if args.sanitize:
            command[1:1] = ["-fsanitize=address,undefined", "-fno-sanitize-recover=undefined",
                            "-fno-omit-frame-pointer", "-g"]
        subprocess.run(command, check=True)
        subprocess.run([str(exe)] + (["--contract-only"] if args.contract_only else []), check=True)


if __name__ == "__main__":
    main()
