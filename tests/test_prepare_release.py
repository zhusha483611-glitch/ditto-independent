#!/usr/bin/env python3
import importlib.util
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
SPEC = importlib.util.spec_from_file_location("prepare_release", ROOT / "scripts/prepare_release.py")
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class ReleaseRunTests(unittest.TestCase):
    def setUp(self):
        self.run = dict(conclusion="success", status="completed", event="push", head_branch="v3.24.238.3",
                        head_sha="a" * 40, path=".github/workflows/ci.yml",
                        repository={"full_name": "owner/repo"})

    def test_used_candidate_tuple_or_rollback_tags_rejected(self):
        for tags in (['v3.24.238.3-rc.1'], ['v3.24.238.4'], ['v4.0.0.0-rc.2']):
            with self.subTest(tags=tags), self.assertRaises(ValueError):
                MODULE.validate_tag_order(tags, 'v3.24.238.3')
        MODULE.validate_tag_order(['unrelated', 'v3.24.238.2', 'v3.24.238.3'], 'v3.24.238.3')

    def test_valid_tag_run(self):
        MODULE.validate_run(self.run, "v3.24.238.3", "a" * 40, "owner/repo")

    def test_branch_fork_other_workflow_and_failure_rejected(self):
        for key, value in (("conclusion", "failure"), ("conclusion", "cancelled"),
                           ("conclusion", "skipped"), ("status", "in_progress"),
                           ("event", "pull_request"), ("head_branch", "main"),
                           ("head_sha", "b" * 40), ("path", ".github/workflows/other.yml"),
                           ("repository", {"full_name": "fork/repo"})):
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                MODULE.validate_run({**self.run, key: value}, "v3.24.238.3", "a" * 40, "owner/repo")


if __name__ == "__main__":
    unittest.main()
