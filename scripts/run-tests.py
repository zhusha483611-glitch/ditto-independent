#!/usr/bin/env python3
"""Discover and run Ditto's standalone tests from the repository root.

Linux runs portable C++ tests and the production-body Python harnesses. Windows
runs the portable tests, Windows-dependent tests and the native wire-layout
harness using an MSVC developer environment. The two platforms together cover every test source;
the harnesses do not replace interactive MFC/clipboard integration testing.
"""

import argparse
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile
import time


ROOT = Path(__file__).resolve().parents[1]
WINDOWS = os.name == "nt"
XML_TESTS = {"test_xml_file_load.cpp", "test_xml_parity.cpp"}
WINDOWS_TESTS = XML_TESTS | {"test_theme_colors.cpp", "test_theme_tokens.cpp"}
HARNESSES = {
    "test_clip_aggregators.cpp": "tests/support/run_clip_aggregators.py",
    "test_network_wire_compat.cpp": "tests/run_network_wire_compat.py",
}


def discover():
    """Default new C++ tests to standalone compilation and Python tests to Linux."""
    sources = sorted((ROOT / "tests").glob("test_*.cpp"))
    sources += sorted((ROOT / "tests").glob("test_*.py"))
    if not sources:
        raise RuntimeError("No tests/test_*.cpp or tests/test_*.py files found")
    cases = []
    for source in sources:
        name = source.name
        if name in WINDOWS_TESTS:
            mode = "native Windows C++" if WINDOWS else "deferred-to-windows"
        elif name == "test_clip_aggregators.cpp":
            mode = "deferred-to-linux" if WINDOWS else "clipboard harness"
        elif name == "test_network_wire_compat.cpp":
            mode = "native wire harness" if WINDOWS else "wire/socket harness"
        elif source.suffix == ".py":
            mode = "deferred-to-linux" if WINDOWS else "Python harness"
        else:
            mode = "standalone C++"
        cases.append((source, mode))
    return cases


def run(command, env=None):
    display = subprocess.list2cmdline(command) if WINDOWS else shlex.join(command)
    print("  + " + display, flush=True)
    subprocess.run(command, cwd=ROOT, env=env, check=True)


def run_cpp(source, args):
    directory = args.build_dir / source.stem
    directory.mkdir(parents=True, exist_ok=True)
    binary = directory / (source.stem + (".exe" if WINDOWS else ""))
    if WINDOWS:
        command = [
            "cl", "/nologo", "/std:c++17", "/W4", "/EHsc", "/utf-8",
            "/I" + str(ROOT / "src"),
            "/Fo" + str(directory / (source.stem + ".obj")),
            "/Fd" + str(directory / (source.stem + ".pdb")),
            str(source), "/Fe:" + str(binary),
        ]
    else:
        command = ["g++", "-std=c++17", "-Wall", "-Wextra", "-I", str(ROOT / "src")]
        if args.sanitize:
            command += ["-fsanitize=address,undefined", "-fno-omit-frame-pointer", "-g"]
        command += [str(source), "-o", str(binary)]

    environment = None
    test_args = []
    if source.name == "test_xml_parity.cpp":
        triplet = args.vcpkg_installed_dir / "x64-windows"
        include = triplet / "include"
        library = triplet / "lib" / "tinyxml2.lib"
        dll = triplet / "bin" / "tinyxml2.dll"
        for required in (include / "tinyxml2.h", library, dll):
            if not required.is_file():
                raise RuntimeError("Missing tinyxml2 dependency: " + str(required))
        for corpus in (ROOT / "Debug/Language", ROOT / "Debug/Themes"):
            if not any(corpus.glob("*.xml")):
                raise RuntimeError("Missing XML test corpus: " + str(corpus))
        command += ["/I" + str(include), "/link", str(library)]
        environment = os.environ.copy()
        environment["PATH"] = str(triplet / "bin") + os.pathsep + environment.get("PATH", "")
        output = tempfile.mkdtemp(prefix="parity-", dir=directory)
        test_args = [str(ROOT / "Debug/Language"), str(ROOT / "Debug/Themes"), output]
    run(command)
    run([str(binary)] + test_args, env=environment)


def run_case(source, args):
    if source.name in HARNESSES:
        runner = ROOT / HARNESSES[source.name]
        if not runner.is_file():
            raise RuntimeError("Missing harness: " + str(runner))
        command = [sys.executable, str(runner)]
        if WINDOWS:
            command.append("--wire-only")
        elif args.sanitize:
            command.append("--sanitize")
        run(command)
    elif source.suffix == ".py":
        # These scripts compile their own extracted C++ bodies. They currently
        # have no sanitizer CLI; do not pretend --sanitize instruments them.
        run([sys.executable, str(source)])
    else:
        run_cpp(source, args)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--list", action="store_true", help="list every test and its platform assignment")
    parser.add_argument("--sanitize", action="store_true", help="enable ASan/UBSan in Linux C++ and dedicated harness builds")
    parser.add_argument("--build-dir", type=Path, default=ROOT / "build/tests")
    parser.add_argument("--vcpkg-installed-dir", type=Path, default=ROOT / "vcpkg_installed",
                        help="vcpkg installed root containing x64-windows (Windows XML tests)")
    args = parser.parse_args()
    if WINDOWS and args.sanitize:
        parser.error("--sanitize is supported by the Linux job only")
    args.build_dir = args.build_dir.resolve()
    args.vcpkg_installed_dir = args.vcpkg_installed_dir.resolve()
    try:
        cases = discover()
        if args.list:
            for source, mode in cases:
                print(f"{source.relative_to(ROOT)}: {mode}")
            print(f"Discovered {len(cases)} test sources; platform: {'Windows' if WINDOWS else 'Linux'}")
            return 0
        compiler = "cl" if WINDOWS else "g++"
        if not shutil.which(compiler):
            raise RuntimeError(f"Compiler not found: {compiler}; initialize an MSVC developer environment on Windows")
        args.build_dir.mkdir(parents=True, exist_ok=True)
        print(f"Running tests on {'Windows' if WINDOWS else 'Linux'} from {ROOT}", flush=True)
        if args.sanitize:
            print("ASan/UBSan enabled for C++ tests and clipboard/wire harnesses; standalone Python harnesses retain their own compiler flags.", flush=True)
        results = []
        start = time.monotonic()
        for source, mode in cases:
            label = str(source.relative_to(ROOT))
            if mode.startswith("deferred-to-"):
                print(f"DEFERRED {label}: {mode} (covered by the other CI platform)", flush=True)
                results.append((label, "DEFERRED"))
                continue
            print(f"\nRUN {label}: {mode}", flush=True)
            try:
                run_case(source, args)
            except (OSError, RuntimeError, subprocess.CalledProcessError) as error:
                print(f"FAIL {label}: {error}", file=sys.stderr, flush=True)
                results.append((label, "FAIL"))
            else:
                print(f"PASS {label}", flush=True)
                results.append((label, "PASS"))
        print("\nTest summary", flush=True)
        for label, result in results:
            print(f"{result:8} {label}", flush=True)
        failed = sum(result == "FAIL" for _, result in results)
        passed = sum(result == "PASS" for _, result in results)
        deferred = sum(result == "DEFERRED" for _, result in results)
        print(f"{passed} passed, {failed} failed, {deferred} deferred; {time.monotonic() - start:.1f}s", flush=True)
        return 1 if failed else 0
    except (OSError, RuntimeError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
