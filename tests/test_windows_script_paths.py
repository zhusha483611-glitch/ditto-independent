#!/usr/bin/env python3
"""Execute production PowerShell parameter defaults and path-resolution blocks.

Build/package side effects and the native Windows toolchain are outside scope.
"""

import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


class WindowsScriptPathsTest(unittest.TestCase):
    def test_repository_relative_defaults_and_overrides(self):
        shell = shutil.which("pwsh") or shutil.which("powershell")
        if shell is None:
            if os.name == "nt":
                self.fail("PowerShell is required to validate Windows script paths")
            self.skipTest("PowerShell is unavailable; Windows CI executes this probe")
        with tempfile.TemporaryDirectory(prefix="ditto-path-probe-") as directory:
            subprocess.run(
                [shell, "-NoProfile", "-NonInteractive", "-File",
                 str(ROOT / "tests/support/check_windows_script_paths.ps1"),
                 "-Repository", str(ROOT), "-WorkingDirectory", directory],
                check=True,
            )


if __name__ == "__main__":
    unittest.main()
