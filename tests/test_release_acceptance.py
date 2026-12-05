#!/usr/bin/env python3
import copy
import importlib.util
import json
import subprocess
import sys
import tempfile
from pathlib import Path
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/verify_release_acceptance.py"
SPEC = importlib.util.spec_from_file_location("release_acceptance", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class AcceptanceTests(unittest.TestCase):
    def setUp(self):
        self.manifest = dict(tag="v3.24.238.3", commit="a" * 40, run_id="123", run_attempt="1",
                             package={"sha256": "b" * 64})
        self.report = {**{k: self.manifest[k] for k in ("tag", "commit", "run_id", "run_attempt")},
                       "package_sha256": "b" * 64, "schema_version": 1, "tester": "operator",
                       "systems": [{"os": name, "os_build": "test build", "tested_at": "2026-12-05",
                                    "evidence": "recorded screenshot and logs",
                                    "checks": {c: True for c in MODULE.CHECKS}}
                                   for name in ("windows-10-22h2-x64", "windows-11-x64")]}

    def test_windows_powershell_bom_json_cli(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            report = root / 'acceptance.json'
            manifest = root / 'manifest.json'
            report.write_text(json.dumps(self.report), encoding='utf-8-sig')
            manifest.write_text(json.dumps(self.manifest), encoding='utf-8-sig')
            subprocess.run([sys.executable, str(SCRIPT), '--report', str(report),
                            '--manifest', str(manifest)], check=True, capture_output=True)

    def test_complete_attestation_passes(self):
        MODULE.validate(self.report, self.manifest)

    def test_unbound_or_missing_fields_fail(self):
        for key in ("tag", "commit", "run_id", "run_attempt", "package_sha256", "systems", "tester"):
            report = copy.deepcopy(self.report)
            del report[key]
            with self.subTest(key=key), self.assertRaises(ValueError):
                MODULE.validate(report, self.manifest)

    def test_failed_or_skipped_checks_fail(self):
        for state in (False, None, "true", "skipped", "cancelled", 1):
            report = copy.deepcopy(self.report)
            report["systems"][0]["checks"]["launch"] = state
            with self.subTest(state=state), self.assertRaises(ValueError):
                MODULE.validate(report, self.manifest)

    def test_wrong_hash_source_or_system_fails(self):
        for key in ("package_sha256", "tag", "commit", "run_id", "run_attempt"):
            report = copy.deepcopy(self.report)
            report[key] = "different"
            with self.subTest(key=key), self.assertRaises(ValueError):
                MODULE.validate(report, self.manifest)
        report = copy.deepcopy(self.report)
        report["systems"][1] = report["systems"][0]
        with self.assertRaises(ValueError):
            MODULE.validate(report, self.manifest)


if __name__ == "__main__":
    unittest.main()
