#!/usr/bin/env python3
"""Run the real WP7 wire/parser and socket bodies against frozen fixtures.

Linux tests emulate only the Windows wire-field widths; they do not prove the
MSVC ABI, CryptoAPI ciphertext, Winsock, or MFC/thread integration. Windows runs
include the real ServerDefines.h for the wire/layout translation unit.
The runner never generates expected fixture bytes.
"""
import argparse
import hashlib
import os
from pathlib import Path
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def block(text, pattern):
    """Return one complete source block, ignoring comments and string braces."""
    match = re.search(pattern, text, re.M)
    if not match:
        raise ValueError(f"source definition not found: {pattern}")
    tokens = re.compile(r'//[^\n]*|/\*[\s\S]*?\*/|"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'|[{}]')
    depth = 0
    for token in tokens.finditer(text, match.end() - 1):
        if token.group() == "{":
            depth += 1
        elif token.group() == "}":
            depth -= 1
            if depth == 0:
                return text[match.start():token.end()]
    raise ValueError("source block did not close")


def definition(text, name):
    return block(text, r"^[ \t]*(?:static\s+)?(?:BOOL|bool|void|int|long|LPVOID|UINT)\s+" + re.escape(name) + r"\s*\([^;]*?\)\s*\{")


def make_header(source_root):
    source_root = Path(source_root)
    header = (source_root / "src/ServerDefines.h").read_text()
    receive = (source_root / "src/RecieveSocket.cpp").read_text()
    parts = ["#pragma once", "#include <cstdint>", "#include <cstring>", "#include <cstddef>"]
    if os.name == "nt":
        path = (source_root / "src/ServerDefines.h").resolve().as_posix()
        parts.append(f'#include "{path}"')
    else:
        parts += ["// Simulated LLP64 field widths; not native Windows ABI evidence.",
                  "using BOOL = int; using LPVOID = void*; using CHAR = char;",
                  "#define TRUE 1", "#define FALSE 0", "#define MAX_COMPUTERNAME_LENGTH 15"]
        parts += re.findall(r"^#define SEND_INFO_[^\n]+", header, re.M)
        for name in ("MyEnums", "CSendInfo", "CSendInfoV1", "CDittoCF_HDROP"):
            declaration = block(header, r"\bclass\s+" + name + r"\s*\{") + ";"
            parts.append(re.sub(r"\blong\b", "std::int32_t", declaration))
        parts += re.findall(r"static_assert\s*\([\s\S]*?\);", header)
    size_v1 = re.search(r"^#define ENCRYPTED_SIZE_CSENDINFO[^\n]+", receive, re.M)
    size_v2 = re.search(r"static const int kEncryptedSizeV2\s*=[\s\S]*?;", receive)
    if not size_v1 or not size_v2:
        raise ValueError("production encrypted frame length constants not found")
    parts += [size_v1.group(), size_v2.group(), definition(receive, "AcceptSendInfo")]
    return "\n".join(parts) + "\n"


def socket_program(source_root):
    path = ROOT / "tests/test_network_socket_io.py"
    namespace = {"__name__": "wp7_socket_tests", "__file__": str(path)}
    # Compile directly so loading this companion creates no repository pycache.
    exec(compile(path.read_text(), str(path), "exec"), namespace)
    return namespace["build_program"](Path(source_root))



def check_fixture_hashes(directory):
    listed = set()
    for line in (directory / "SHA256SUMS").read_text().splitlines():
        digest, name = line.split(maxsplit=1)
        name = name.strip()
        if name in listed or Path(name).name != name:
            raise ValueError(f"duplicate or nonlocal fixture path: {name}")
        listed.add(name)
        if hashlib.sha256((directory / name).read_bytes()).hexdigest() != digest:
            raise ValueError(f"fixture checksum mismatch: {name}")
    if listed != {path.name for path in directory.glob("*.bin")}:
        raise ValueError("binary fixture list differs from SHA256SUMS")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", type=Path, default=ROOT)
    parser.add_argument("--fixtures", type=Path, default=ROOT / "tests/fixtures/refactor/network")
    parser.add_argument("--compiler", default="cl" if os.name == "nt" else "g++")
    parser.add_argument("--wire-only", action="store_true", help="run only layout/parser cases")
    parser.add_argument("--sanitize", action="store_true", help="use ASan/UBSan with a GNU-compatible compiler")
    args = parser.parse_args()
    check_fixture_hashes(args.fixtures)
    with tempfile.TemporaryDirectory(prefix="ditto-wp7-wire-") as directory:
        temp = Path(directory)
        (temp / "wp7_wire_under_test.h").write_text(make_header(args.source_root))
        sources = [str(ROOT / "tests/test_network_wire_compat.cpp")]
        definitions = []
        if not args.wire_only:
            io = temp / "network_socket_cases.cpp"
            io.write_text(socket_program(args.source_root))
            sources.append(str(io))
            definitions = ["WP7_WITH_SOCKET_TESTS", "WP7_SOCKET_NO_MAIN"]
        binary = temp / ("network_wire_compat.exe" if os.name == "nt" else "network_wire_compat")
        if Path(args.compiler).name.lower() in ("cl", "cl.exe"):
            if args.sanitize:
                parser.error("--sanitize requires a GNU-compatible compiler")
            command = [args.compiler, "/nologo", "/std:c++17", "/W4", "/WX", "/EHsc", "/I" + str(temp)]
            command += ["/D" + item for item in definitions]
            command += sources + ["/Fe:" + str(binary)]
        else:
            command = [args.compiler, "-std=c++17", "-Wall", "-Wextra", "-Werror", "-pedantic", "-I" + str(temp)]
            command += ["-D" + item for item in definitions]
            if args.sanitize:
                command += ["-fsanitize=address,undefined", "-fno-sanitize-recover=undefined", "-fno-omit-frame-pointer", "-g"]
            command += sources + ["-o", str(binary)]
        subprocess.run(command, check=True, cwd=temp)
        subprocess.run([str(binary), str(args.fixtures.resolve())], check=True, cwd=temp)


if __name__ == "__main__":
    main()
