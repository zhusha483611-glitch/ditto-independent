#!/usr/bin/env python3
"""Discover and run Ditto's standalone tests from the repository root.

Linux runs portable C++ tests and the production-body Python harnesses. Windows
runs the portable tests, Windows-dependent tests and the native wire-layout
harness using an MSVC developer environment. The two platforms together cover every test source;
the harnesses do not replace interactive MFC/clipboard integration testing.
"""

import argparse
from concurrent.futures import ThreadPoolExecutor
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


def run(command, env=None, captured_output=None):
    display = subprocess.list2cmdline(command) if WINDOWS else shlex.join(command)
    if captured_output is None:
        print("  + " + display, flush=True)
        subprocess.run(command, cwd=ROOT, env=env, check=True)
        return

    captured_output.append("  + " + display + "\n")
    completed = subprocess.run(
        command, cwd=ROOT, env=env, stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT, text=True, errors="replace", check=False,
    )
    if completed.stdout:
        captured_output.append(completed.stdout)
    if completed.returncode:
        raise subprocess.CalledProcessError(completed.returncode, command, output=completed.stdout)


def run_cpp(source, args, captured_output=None):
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
            command += ["-fsanitize=address,undefined", "-fno-sanitize-recover=undefined", "-fno-omit-frame-pointer", "-g"]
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
    run(command, captured_output=captured_output)
    run([str(binary)] + test_args, env=environment, captured_output=captured_output)


def run_case(source, args, captured_output=None):
    if source.name in HARNESSES:
        runner = ROOT / HARNESSES[source.name]
        if not runner.is_file():
            raise RuntimeError("Missing harness: " + str(runner))
        command = [sys.executable, str(runner)]
        if WINDOWS:
            command.append("--wire-only")
        elif args.sanitize:
            command.append("--sanitize")
        run(command, captured_output=captured_output)
    elif source.suffix == ".py":
        # Only explicitly supported extracted-body harnesses accept sanitizer flags.
        command = [sys.executable, str(source)]
        if args.sanitize and source.name == "test_clip_duplicates.py":
            command.append("--sanitize")
        run(command, captured_output=captured_output)
    else:
        run_cpp(source, args, captured_output=captured_output)


def execute_case(source, args, capture_output):
    output = [] if capture_output else None
    started = time.monotonic()
    try:
        run_case(source, args, captured_output=output)
    except (OSError, RuntimeError, subprocess.CalledProcessError) as error:
        return "FAIL", time.monotonic() - started, output or [], error
    return "PASS", time.monotonic() - started, output or [], None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--list", action="store_true", help="list every test and its platform assignment")
    parser.add_argument("--sanitize", action="store_true", help="enable ASan/UBSan in Linux C++ and dedicated harness builds")
    parser.add_argument("--build-dir", type=Path, default=ROOT / "build/tests")
    parser.add_argument("--jobs", type=int, default=1,
                        help="run up to this many independent test cases concurrently (default: 1)")
    parser.add_argument("--vcpkg-installed-dir", type=Path, default=ROOT / "vcpkg_installed",
                        help="vcpkg installed root containing x64-windows (Windows XML tests)")
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error("--jobs must be at least 1")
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
        results = {}
        start = time.monotonic()
        if args.jobs == 1:
            for source, mode in cases:
                label = str(source.relative_to(ROOT))
                if mode.startswith("deferred-to-"):
                    print(f"DEFERRED {label}: {mode} (covered by the other CI platform)", flush=True)
                    results[label] = ("DEFERRED", None)
                    continue
                print(f"\nRUN {label}: {mode}", flush=True)
                result, duration, _, error = execute_case(source, args, capture_output=False)
                if error:
                    print(f"FAIL {label}: {error} ({duration:.1f}s)", file=sys.stderr, flush=True)
                else:
                    print(f"PASS {label} ({duration:.1f}s)", flush=True)
                results[label] = (result, duration)
        else:
            futures = {}
            with ThreadPoolExecutor(max_workers=args.jobs) as executor:
                for source, mode in cases:
                    label = str(source.relative_to(ROOT))
                    if mode.startswith("deferred-to-"):
                        results[label] = ("DEFERRED", None)
                        continue
                    print(f"\nRUN {label}: {mode}", flush=True)
                    futures[label] = executor.submit(execute_case, source, args, True)

                # Consume results in discovery order for stable logs and summaries.
                for source, mode in cases:
                    label = str(source.relative_to(ROOT))
                    if mode.startswith("deferred-to-"):
                        print(f"DEFERRED {label}: {mode} (covered by the other CI platform)", flush=True)
                        continue
                    result, duration, output, error = futures[label].result()
                    for chunk in output:
                        print(chunk, end="" if chunk.endswith("\n") else "\n", flush=True)
                    if error:
                        print(f"FAIL {label}: {error} ({duration:.1f}s)", file=sys.stderr, flush=True)
                    else:
                        print(f"PASS {label} ({duration:.1f}s)", flush=True)
                    results[label] = (result, duration)
        print("\nTest summary", flush=True)
        for source, _ in cases:
            label = str(source.relative_to(ROOT))
            result, duration = results[label]
            timing = f" ({duration:.1f}s)" if duration is not None else ""
            print(f"{result:8} {label}{timing}", flush=True)
        failed = sum(result == "FAIL" for result, _ in results.values())
        passed = sum(result == "PASS" for result, _ in results.values())
        deferred = sum(result == "DEFERRED" for result, _ in results.values())
        print(f"{passed} passed, {failed} failed, {deferred} deferred; {time.monotonic() - start:.1f}s", flush=True)
        return 1 if failed else 0
    except (OSError, RuntimeError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
