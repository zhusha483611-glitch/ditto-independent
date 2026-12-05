#!/usr/bin/env python3
"""Check installer language selections against the shipped language files.

This statically checks the simple Pascal Case mapping and registry call used by
the installers; it does not replace compiling or running Inno Setup on Windows.
"""

from pathlib import Path
import re
import unittest


ROOT = Path(__file__).resolve().parents[1]
EXPECTED_ALIASES = {
    "DittoSetup_10.iss": {
        "Italiano": "Italian",
        "ChineseSimplified": "Chinese Simplified",
        "ChineseTraditional": "Chinese Traditional",
    },
    "DittoSetup_arm64.iss": {
        "German": "Deutsch",
        "Italiano": "Italian",
        "Polish": "Polski",
        "Portuguese_Brazil": "Portuguese (Brazil)",
        "Portuguese_Portugal": "Portuguese",
        "Simplified_Chinese": "Chinese Simplified",
        "Traditional_Chinese": "Chinese Traditional",
    },
}


def section(source, name):
    match = re.search(r"^\[" + re.escape(name) + r"\]\s*$(.*?)(?=^\[|\Z)",
                      source, re.M | re.S)
    if match is None:
        raise AssertionError(f"missing [{name}] section")
    return match.group(1)


def language_aliases(source):
    code = section(source, "Code")
    function = re.search(
        r"^function\s+AdjustedLanguage\(Param:\s*String\):\s*String;"
        r"(.*?)(?=^(?:procedure|function)\s|\Z)", code, re.M | re.S | re.I)
    if function is None:
        raise AssertionError("missing AdjustedLanguage function")
    body = function.group(1)
    if not re.search(r"\bCase\s+Param\s+of\b", body, re.I):
        raise AssertionError("AdjustedLanguage must select the supplied language")
    if not re.search(r"\belse\s+Result\s*:=\s*Param\s*;", body, re.I):
        raise AssertionError("unmapped language names must pass through unchanged")
    rows = re.findall(r"'([^']+)'\s*:\s*Result\s*:=\s*'([^']+)'\s*;", body, re.I)
    if len(dict(rows)) != len(rows):
        raise AssertionError("duplicate language mapping")
    return dict(rows)


class InstallerLanguageTests(unittest.TestCase):
    def test_language_registry_uses_mapping(self):
        for name in EXPECTED_ALIASES:
            with self.subTest(installer=name):
                source = (ROOT / "DittoSetup" / name).read_text(encoding="utf-8-sig")
                registry = section(source, "Registry")
                entries = [line for line in registry.splitlines()
                           if re.search(r"\bValueName:\s*LanguageFile\s*;", line)]
                self.assertEqual(len(entries), 1)
                value = entries[0].split("ValueData:", 1)[1].strip().strip('"')
                self.assertEqual(value, "{code:AdjustedLanguage|{language}}")

    def test_known_language_aliases(self):
        for name, expected in EXPECTED_ALIASES.items():
            with self.subTest(installer=name):
                source = (ROOT / "DittoSetup" / name).read_text(encoding="utf-8-sig")
                self.assertEqual(language_aliases(source), expected)

    def test_every_installer_language_has_shipped_xml(self):
        for name in EXPECTED_ALIASES:
            source = (ROOT / "DittoSetup" / name).read_text(encoding="utf-8-sig")
            names = re.findall(r"^Name:\s*([^;\r\n]+);", section(source, "Languages"), re.M)
            self.assertTrue(names, f"{name}: no installer languages found")
            aliases = language_aliases(source)
            for language in names:
                with self.subTest(installer=name, language=language):
                    basename = aliases.get(language, language)
                    path = ROOT / "Debug" / "Language" / (basename + ".xml")
                    self.assertTrue(path.is_file(), f"missing language XML: {path.name}")
                    self.assertIn(b"<Ditto_Language_File", path.read_bytes())


if __name__ == "__main__":
    unittest.main()
