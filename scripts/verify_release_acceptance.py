#!/usr/bin/env python3
"""Validate an operator's clean-Windows acceptance attestation, fail closed."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import re

CHECKS = ("clean_machine", "standard_user", "launch", "unicode_capture", "paste",
          "theme_language", "normal_exit", "restart_persistence", "unicode_space_path")


def validate(report: dict, manifest: dict) -> None:
    if not isinstance(report, dict) or not isinstance(manifest, dict):
        raise ValueError("Acceptance report and manifest must be JSON objects")
    for field in ("tag", "commit", "run_id", "run_attempt"):
        expected = manifest.get(field)
        if not isinstance(expected, str) or not expected or report.get(field) != expected:
            raise ValueError(f"Acceptance {field} does not match the built payload")
    package = manifest.get("package", {})
    if not isinstance(package, dict):
        raise ValueError("Manifest package must be an object")
    digest = package.get("sha256")
    if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise ValueError("Manifest has no valid package SHA256")
    if report.get("package_sha256") != digest:
        raise ValueError("Acceptance package SHA256 does not match")
    if not re.fullmatch(r"[0-9a-f]{40}", manifest["commit"]):
        raise ValueError("Expected a full source commit")
    if not re.fullmatch(r"v\d+\.\d+\.\d+\.\d+(?:-rc\.[1-9]\d*)?", manifest["tag"]):
        raise ValueError("Acceptance requires a version tag build")
    if report.get("schema_version") != 1:
        raise ValueError("Unsupported acceptance schema")
    if not isinstance(report.get("tester"), str) or not report["tester"].strip():
        raise ValueError("Acceptance must identify the operator")
    systems = report.get("systems")
    if not isinstance(systems, list) or len(systems) != 2:
        raise ValueError("Exactly Windows 10 and Windows 11 results are required")
    names = set()
    for system in systems:
        if not isinstance(system, dict):
            raise ValueError("Invalid system result")
        name = system.get("os")
        if name not in ("windows-10-22h2-x64", "windows-11-x64") or name in names:
            raise ValueError("Missing, duplicate or unsupported OS result")
        names.add(name)
        for field in ("os_build", "tested_at", "evidence"):
            if not isinstance(system.get(field), str) or not system[field].strip():
                raise ValueError(f"{name}: {field} must document the test")
        checks = system.get("checks")
        if not isinstance(checks, dict) or any(checks.get(check) is not True for check in CHECKS):
            raise ValueError(f"{name}: all clean-machine checks must explicitly pass")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    args = parser.parse_args()
    try:
        validate(json.loads(args.report.read_text(encoding="utf-8-sig")), json.loads(args.manifest.read_text(encoding="utf-8-sig")))
    except (ValueError, OSError, TypeError, KeyError) as error:
        parser.exit(1, f"Acceptance rejected: {error}\n")
    print("Operator clean-Windows attestation matches the verified package; all checks passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
