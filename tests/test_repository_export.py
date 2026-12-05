#!/usr/bin/env python3
"""Check the public export policy against explicitly tracked local files."""

import importlib.util
import io
from contextlib import redirect_stderr
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest import mock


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

    def prepare_parent_symlink(self):
        source = self.root / "ignored-assets"
        source.mkdir()
        (source / "data.txt").write_text("tracked source", encoding="utf-8")
        with (self.root / ".gitignore").open("a", encoding="utf-8") as ignore:
            ignore.write("ignored-assets\n")
        EXPORTER.git(self.root, "add", "--force", "ignored-assets/data.txt")
        directory = tempfile.TemporaryDirectory(prefix="ditto-export-outside-")
        self.addCleanup(directory.cleanup)
        outside = Path(directory.name)
        (outside / "data.txt").write_text("private outside content", encoding="utf-8")
        return source, outside

    def test_inventory_rejects_symlink_parent_of_ignored_tracked_file(self):
        source, outside = self.prepare_parent_symlink()
        shutil.rmtree(source)
        source.symlink_to(outside, target_is_directory=True)
        with self.assertRaisesRegex(RuntimeError, "symbolic links"):
            EXPORTER.inventory()

    def test_copy_rechecks_parent_symlinks_after_inventory(self):
        source, outside = self.prepare_parent_symlink()
        for name in ("LICENSE", "vcpkg.json", "CP_Main_10.sln",
                     ".github/workflows/ci.yml", "scripts/run-tests.py"):
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("fixture\n", encoding="utf-8")
        EXPORTER.git(self.root, "add", ".")
        EXPORTER.git(self.root, "-c", "user.name=Export Test", "-c",
                     "user.email=export@example.invalid", "commit", "--quiet", "-m", "fixture")
        inventory = EXPORTER.inventory

        def replace_parent_after_inventory(*args):
            result = inventory(*args)
            shutil.rmtree(source)
            source.symlink_to(outside, target_is_directory=True)
            return result

        destination = self.root.parent / (self.root.name + "-export")
        self.addCleanup(shutil.rmtree, destination, True)
        errors = io.StringIO()
        with mock.patch.object(EXPORTER, "inventory", side_effect=replace_parent_after_inventory), \
                mock.patch("sys.argv", [str(SCRIPT), "--destination", str(destination)]), \
                redirect_stderr(errors):
            self.assertEqual(EXPORTER.main(), 1)
        self.assertIn("symbolic links", errors.getvalue())
        self.assertFalse((destination / "ignored-assets/data.txt").exists())


if __name__ == "__main__":
    unittest.main()
