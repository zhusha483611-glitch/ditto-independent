#!/usr/bin/env python3
"""Require each sanitizer build path to fail when UBSan detects an error."""

import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]


def load_runner(relative_path):
    path = ROOT / relative_path
    spec = importlib.util.spec_from_file_location(path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@unittest.skipIf(os.name == "nt", "GNU ASan/UBSan probes run in the Linux CI job")
@unittest.skipUnless(shutil.which("g++"), "g++ is required for sanitizer runtime probes")
class SanitizerEnforcementTests(unittest.TestCase):
    def assert_undefined_behavior_fails(self, command):
        # Exercise the options emitted by the real runner, so a missing fatal
        # sanitizer option cannot be hidden by the regression's own flags.
        flags = [arg for arg in command if arg.startswith(("-fsanitize=", "-fno-sanitize", "-fno-omit-frame-pointer"))]
        with tempfile.TemporaryDirectory(prefix="ditto-ubsan-probe-") as directory:
            source = Path(directory) / "overflow.cpp"
            binary = Path(directory) / "overflow"
            source.write_text(
                "#include <climits>\n"
                "#include <cstdio>\n"
                "int main(int argc, char**) {\n"
                "  volatile int maximum = INT_MAX;\n"
                "  int result = maximum + argc;\n"
                "  std::printf(\"%d\\n\", result);\n"
                "  return 0;\n"
                "}\n", encoding="utf-8")
            subprocess.run([command[0], "-std=c++17", *flags, str(source), "-o", str(binary)], check=True)
            environment = os.environ.copy()
            # Verify compiler enforcement independently of inherited runtime
            # policy; otherwise a developer's halt_on_error can mask a defect.
            environment.pop("UBSAN_OPTIONS", None)
            result = subprocess.run([str(binary)], env=environment, capture_output=True, text=True)
            self.assertIn("signed integer overflow", result.stderr)
            self.assertNotEqual(result.returncode, 0, "UBSan reported overflow but the test process succeeded")

    def test_standalone_cpp_sanitizer_is_fatal(self):
        runner = load_runner("scripts/run-tests.py")
        with tempfile.TemporaryDirectory(prefix="ditto-runner-command-") as directory:
            args = SimpleNamespace(build_dir=Path(directory), sanitize=True)
            with mock.patch.object(runner, "WINDOWS", False), mock.patch.object(runner, "run") as run:
                runner.run_cpp(ROOT / "tests/test_list_layout_math.cpp", args)
            command = run.call_args_list[0].args[0]
        self.assert_undefined_behavior_fails(command)

    def harness_command(self, path):
        runner = load_runner(path)
        with mock.patch.object(sys, "argv", [str(ROOT / path), "--sanitize"]), \
                mock.patch.object(runner.subprocess, "run") as run:
            runner.main()
        return run.call_args_list[0].args[0]

    def test_clipboard_sanitizer_is_fatal(self):
        self.assert_undefined_behavior_fails(self.harness_command("tests/support/run_clip_aggregators.py"))

    def test_network_sanitizer_is_fatal(self):
        self.assert_undefined_behavior_fails(self.harness_command("tests/run_network_wire_compat.py"))


if __name__ == "__main__":
    unittest.main()
