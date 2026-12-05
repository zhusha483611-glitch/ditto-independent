#!/usr/bin/env python3
"""Guard required Windows build inputs and the shipped XML asset inventory.

This checks source availability, not native compilation or XML loader behavior.
Windows path casing is respected when checking resource references on Linux.
"""

from pathlib import Path
import re
import unittest
import xml.etree.ElementTree as ET


ROOT = Path(__file__).resolve().parents[1]
SDK_RESOURCES = {"afxres.h", "afxres.rc", "afxprint.rc", "verrsrc.h"}


def windows_file(base, name):
    path = base
    for part in name.replace("\\", "/").split("/"):
        if part in {"", "."}:
            continue
        if part == "..":
            path = path.parent
            continue
        direct = path / part
        if direct.exists():
            path = direct
        else:
            matches = [p for p in path.iterdir() if p.name.casefold() == part.casefold()] if path.is_dir() else []
            if len(matches) != 1:
                return direct
            path = matches[0]
    return path


class RequiredInputsTest(unittest.TestCase):
    def test_packaging_inputs(self):
        for name in ("LICENSE", "DittoSetup/portable"):
            path = ROOT / name
            self.assertTrue(path.is_file(), f"missing portable package input: {name}")
        self.assertGreater((ROOT / "LICENSE").stat().st_size, 0, "empty license text")

    def test_solution_compiled_inputs(self):
        solution = (ROOT / "CP_Main_10.sln").read_text(encoding="utf-8-sig")
        projects = re.findall(r'^Project\([^\n]+?= "[^"]+", "([^"]+\.vcxproj)"', solution, re.M)
        self.assertTrue(projects, "solution must reference its C++ projects")
        for name in projects:
            project = windows_file(ROOT, name)
            with self.subTest(project=name):
                self.assertTrue(project.is_file(), f"missing solution project: {name}")
                tree = ET.parse(project)
                for node in tree.getroot().iter():
                    kind = node.tag.rsplit("}", 1)[-1]
                    if kind not in {"ClCompile", "ResourceCompile", "Midl", "ProjectReference"}:
                        continue
                    source = node.get("Include")
                    if source is None or "$" in source:
                        continue  # MSBuild properties need the native toolchain.
                    self.assertTrue(windows_file(project.parent, source).is_file(),
                                    f"{name}: missing {kind} input {source}")
        for name in ("Shared/ArrayEx.h", "Shared/IClip.h", "resource.h",
                     "CP_Main.rgs", "DeclareDPIAware.manifest"):
            self.assertTrue((ROOT / name).is_file(), f"missing application input: {name}")

    def test_resource_payloads(self):
        # Only actual RC payload directives are build requirements; stale IDE
        # None/Image entries are intentionally outside this regression check.
        pending = [ROOT / "CP_Main.rc", ROOT / "Addins/DittoUtil/DittoUtil.rc",
                   ROOT / "focusdll/focus.rc", ROOT / "FocusHighlight/FocusHighlight.rc"]
        seen = set()
        payload = re.compile(r'^\s*\w+\s+(?:ICON|BITMAP|CURSOR|PNG|AVI|RCDATA|REGISTRY|RT_MANIFEST|\d+)\s+"([^"]+)"', re.M)
        include = re.compile(r'^\s*#include\s+"([^"]+)"', re.M)
        checked = 0
        while pending:
            resource = pending.pop()
            if resource in seen:
                continue
            seen.add(resource)
            self.assertTrue(resource.is_file(), f"missing resource definition: {resource}")
            data = resource.read_bytes()
            text = data.decode("utf-16" if data.startswith((b"\xff\xfe", b"\xfe\xff")) else "cp1252")
            for name in payload.findall(text) + include.findall(text):
                if name in SDK_RESOURCES:
                    continue
                file = windows_file(resource.parent, name)
                self.assertTrue(file.is_file(), f"{resource.relative_to(ROOT)}: missing resource {name}")
                checked += 1
                if file.suffix.casefold() in {".rc", ".rc2"}:
                    pending.append(file)
        self.assertGreater(checked, 20, "must inspect the application resource payloads")

    def test_shipped_language_and_theme_inventory(self):
        manifest = ROOT / "tests/fixtures/required-runtime-xml.txt"
        names = [line for line in manifest.read_text(encoding="utf-8").splitlines()
                 if line and not line.startswith("#")]
        self.assertEqual(len(names), len(set(names)))
        self.assertIn("Debug/Themes/Fluent Light.xml", names)
        self.assertIn("Debug/Themes/Fluent Dark.xml", names)
        for name in names:
            with self.subTest(asset=name):
                path = ROOT / name
                self.assertTrue(path.is_file(), f"missing shipped XML: {name}")
                text = path.read_bytes()
                tag = "Ditto_Language_File" if "/Language/" in name else "Ditto_Theme_File"
                # Legacy language XML is consumed by the project's tolerant
                # parser; this inventory test does not impose strict XML rules.
                self.assertIn(("<" + tag).encode("ascii"), text)
                self.assertIn(("</" + tag + ">").encode("ascii"), text)


if __name__ == "__main__":
    unittest.main()
