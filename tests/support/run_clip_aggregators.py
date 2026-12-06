#!/usr/bin/env python3
"""Compile real aggregator bodies against an explicitly simulated OS boundary.

Usage: python3 tests/support/run_clip_aggregators.py [--source-dir DIR] [--sanitize]
--source-dir may point at an unchanged pre-refactor src snapshot. Fixture bytes
are checked in; this runner never generates or updates expected output.
"""
import argparse
from pathlib import Path
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]
NAMES = [
    "CF_TextAggregator",
    "CF_UnicodeTextAggregator",
    "RichTextAggregator",
    "HTMLFormatAggregator",
    "CF_HDropAggregator",
    "ImageFormatAggregator",
]


def without_includes(text):
    return re.sub(r"^\s*#\s*(?:include|pragma once)[^\n]*", "", text, flags=re.M)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-dir", type=Path, default=ROOT / "src")
    parser.add_argument("--sanitize", action="store_true")
    args = parser.parse_args()

    with tempfile.TemporaryDirectory(prefix="ditto-aggregators-") as directory:
        temp = Path(directory)
        helper = ROOT / "src/ClipAggregatorBuffer.h"
        interface = ROOT / "src/IClipAggregator.h"
        parts = [
            '#include "clip_aggregator_shim.h"',
            f'#include "{helper}"',
            without_includes(interface.read_text()),
        ]
        for name in NAMES:
            header = ROOT / "src" / (name + ".h")
            parts.append(without_includes(header.read_text()))
        for name in NAMES:
            source = args.source_dir / (name + ".cpp")
            parts.append(f'#line 1 "{source}"\n' + without_includes(source.read_text()))

        # These two real methods own HDROP serialization; receive/network/UI
        # code elsewhere in FileRecieve.cpp is outside this test's boundary.
        receive = (ROOT / "src/FileRecieve.cpp").read_text()
        start = receive.index("HGLOBAL CFileRecieve::CreateCF_HDROPBufferAsString()")
        buffer_start = receive.index("HGLOBAL CFileRecieve::CreateCF_HDROPBuffer()", start)
        end = receive.index("\n}", buffer_start) + 2
        parts.append(receive[start:end])
        (temp / "aggregator_implementations.h").write_text("\n".join(parts))

        exe = temp / "test_clip_aggregators"
        command = [
            "g++", "-std=c++17", "-Wall", "-Wextra", "-Wno-unused-parameter",
            "-Wno-conversion-null", "-fshort-wchar", "-I" + str(temp),
            "-I" + str(ROOT / "tests/support"),
            str(ROOT / "tests/test_clip_aggregators.cpp"), "-o", str(exe),
        ]
        if args.source_dir.resolve() != (ROOT / "src").resolve():
            command.insert(1, "-DCLIP_AGGREGATOR_LEGACY_SOURCE")
        if args.sanitize:
            command[1:1] = [
                "-fsanitize=address,undefined", "-fno-sanitize-recover=undefined", "-fno-omit-frame-pointer", "-g",
            ]
        subprocess.run(command, check=True, cwd=ROOT)
        fixtures = ROOT / "tests/fixtures/refactor/clipboard"
        subprocess.run([str(exe), str(fixtures)], check=True, cwd=ROOT)


if __name__ == "__main__":
    main()
