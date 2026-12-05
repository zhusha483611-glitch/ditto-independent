#!/usr/bin/env python3
"""Check the public export policy against explicitly tracked local files."""

import importlib.util
from pathlib import Path
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts/export-independent-repository.py"
SPEC = importlib.util.spec_from_file_location("repository_export", SCRIPT)
EXPORTER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(EXPORTER)


class RepositoryExportTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix="ditto-export-test-")
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        original_source = EXPORTER.SOURCE
        EXPORTER.SOURCE = self.root
        self.addCleanup(setattr, EXPORTER, "SOURCE", original_source)
        files = {
            ".gitignore": "*.vcxproj.user\n*.suo\n*.def\n*.asm\n",
            "Addins/DittoUtil/DittoUtil.vcxproj.user": "<Project />\n",
            "ICU_Loader/ICU_Loader.vcxproj.user": "<Project />\n",
            "workspace.suo": "IDE state fixture\n",
            "Addins/DittoUtil/Exports.def": "EXPORTS\n",
            "EncryptDecrypt/code.asm": "; assembler fixture\n",
            "DittoSetup/appx/test.pfx": "certificate fixture\n",
            ".env": "SETTING=fixture\n",
            "build/generated.obj": "build output fixture\n",
        }
        for name, content in files.items():
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
        EXPORTER.git(self.root, "init", "--quiet")
        EXPORTER.git(self.root, "add", "--force", ".")

    def test_tracked_ide_settings_are_excluded(self):
        included, excluded, _ = EXPORTER.inventory()
        paths = {path.as_posix() for path in included}
        reasons = {entry["path"]: entry["reason"] for entry in excluded}
        for name in (
            "Addins/DittoUtil/DittoUtil.vcxproj.user",
            "ICU_Loader/ICU_Loader.vcxproj.user",
            "workspace.suo",
        ):
            with self.subTest(path=name):
                self.assertNotIn(name, paths)
                self.assertEqual(reasons[name], "IDE user settings")

    def test_required_inputs_survive_but_private_and_generated_files_do_not(self):
        included, excluded, _ = EXPORTER.inventory()
        paths = {path.as_posix() for path in included}
        self.assertEqual(paths, {
            ".gitignore", "Addins/DittoUtil/Exports.def", "EncryptDecrypt/code.asm",
        })
        self.assertTrue({".env", "DittoSetup/appx/test.pfx", "build/generated.obj"}
                        .issubset({entry["path"] for entry in excluded}))


if __name__ == "__main__":
    unittest.main()
