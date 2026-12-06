#!/usr/bin/env python3
"""Export the current working tree into a new Git repository without old history."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys


SOURCE = Path(__file__).resolve().parents[1]
PRIVATE_SUFFIXES = {".pfx", ".p12", ".pem", ".key"}
LOCAL_ROOTS = {".omx", ".omx-state-locks", ".ci", "build", "artifacts"}
BUILD_INPUT_PREFIXES = (
    "Addins/", "EncryptDecrypt/", "focusdll/", "FocusHighlight/", "ICU_Loader/",
    "Shared/", "res/", "Debug/Language/", "Debug/Themes/", "DittoSetup/",
)
BUILD_INPUT_FILES = {
    "CP_Main.idl", "CP_Main.rc", "CP_Main.rgs", "DeclareDPIAware.manifest",
    "resource.h", "scripts/check-vcxproj-consistency.ps1", "scripts/check-resource-ids.ps1",
    "vcpkg.json", "LICENSE", "ReadMe.md", "ditto.gif", "packages.config",
}
SECRET_PATTERN = re.compile(
    rb"gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,}"
    rb"|AKIA[0-9A-Z]{16}|-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"
)


def git(root: Path, *args: str, data: bytes | None = None) -> bytes:
    result = subprocess.run(
        ["git", "-C", str(root), *args], input=data,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False,
    )
    if result.returncode:
        detail = (result.stderr or result.stdout).decode(errors="replace").strip()
        raise RuntimeError(detail[:3000] or f"Git command failed with exit code {result.returncode}.")
    return result.stdout


def exclusion(path: Path) -> str | None:
    if path.suffix.lower() in PRIVATE_SUFFIXES:
        return "credential or signing material"
    if path.suffix.lower() in {".user", ".suo"}:
        return "IDE user settings"
    if path.name == ".env" or path.name.startswith(".env."):
        if path.name != ".env.example":
            return "local environment file"
    if path.parts[0] in LOCAL_ROOTS or path.name == ".omx-state-locks.identity.json":
        return "local runtime state or generated output"
    return None


def is_build_input(name: str) -> bool:
    return name in BUILD_INPUT_FILES or name.startswith(BUILD_INPUT_PREFIXES)


def reject_symbolic_links(relative: Path) -> None:
    source = SOURCE
    for component in relative.parts:
        source = source / component
        if source.is_symlink():
            raise RuntimeError(f"Review symbolic links before public export: {relative}")


def inventory(
    restore_build_inputs: bool = False, source_head: str | None = None,
) -> tuple[list[Path], list[dict[str, str]], dict[Path, tuple[str, str]]]:
    root = Path(git(SOURCE, "rev-parse", "--show-toplevel").decode().strip()).resolve()
    if root != SOURCE:
        raise RuntimeError("The exporter must be inside the source repository root.")
    if git(SOURCE, "ls-files", "--unmerged"):
        raise RuntimeError("Resolve Git merge conflicts before exporting.")
    names = set(git(SOURCE, "ls-files", "--cached", "--others", "--exclude-standard", "-z")
                .decode("utf-8").split("\0")) - {""}
    head_files: dict[str, tuple[str, str]] = {}
    if restore_build_inputs:
        if source_head is None:
            source_head = git(SOURCE, "rev-parse", "--verify", "HEAD").decode().strip()
        for entry in git(SOURCE, "ls-tree", "-r", "-z", source_head).split(b"\0"):
            if not entry:
                continue
            metadata, raw_name = entry.split(b"\t", 1)
            mode, kind, object_id = metadata.decode("ascii").split()
            name = raw_name.decode("utf-8")
            if kind == "blob" and is_build_input(name):
                head_files[name] = (mode, object_id)
                if not (SOURCE / name).exists():
                    names.add(name)  # Also handle an explicitly staged deletion.
    included: list[Path] = []
    excluded: list[dict[str, str]] = []
    restored: dict[Path, tuple[str, str]] = {}
    for name in sorted(names):
        relative = Path(name)
        if relative.is_absolute() or ".." in relative.parts:
            raise RuntimeError(f"Unsafe repository path: {name}")
        source = SOURCE / relative
        reason = exclusion(relative)
        if reason:
            excluded.append({"path": name, "reason": reason})
            continue
        reject_symbolic_links(relative)
        if source.is_file():
            payload = source.read_bytes()
        elif restore_build_inputs and name in head_files and not source.exists():
            mode, object_id = head_files[name]
            if mode not in {"100644", "100755"}:
                raise RuntimeError(f"Review a non-regular historical build input: {name}")
            payload = git(SOURCE, "cat-file", "blob", object_id)
            restored[relative] = (mode, object_id)
        else:
            continue  # Never restore src/ or other intentional working-tree deletions.
        if len(payload) >= 100 * 1024 * 1024:
            raise RuntimeError(f"File needs explicit Git LFS handling: {name}")
        if SECRET_PATTERN.search(payload):
            raise RuntimeError(f"Review a potential credential before public export: {name}")
        included.append(relative)
    return included, excluded, restored


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--destination", type=Path, default=SOURCE.with_name("Ditto-independent"))
    parser.add_argument("--dry-run", action="store_true", help="Inspect the exact export without creating files.")
    parser.add_argument(
        "--restore-build-inputs", action="store_true",
        help="Restore only missing allowlisted build inputs from source HEAD into the export, never the source.",
    )
    args = parser.parse_args()
    destination = args.destination.expanduser().resolve()
    try:
        if destination == SOURCE or SOURCE in destination.parents or destination in SOURCE.parents:
            raise RuntimeError("Choose a separate sibling directory, not the source or its parent/child.")
        if destination.exists():
            raise RuntimeError(f"Destination already exists; it will not be overwritten: {destination}")
        source_head = git(SOURCE, "rev-parse", "--verify", "HEAD").decode().strip()
        included, excluded, restored = inventory(args.restore_build_inputs, source_head)
        required = {
            Path("LICENSE"), Path("vcpkg.json"), Path("CP_Main_10.sln"),
            Path(".github/workflows/ci.yml"), Path("scripts/run-tests.py"),
        }
        missing = required - set(included)
        if missing:
            message = "The export is missing required inputs: " + ", ".join(sorted(p.as_posix() for p in missing)) + "."
            if not args.restore_build_inputs and any(is_build_input(p.as_posix()) for p in missing):
                message += " Use --restore-build-inputs to explicitly restore allowlisted inputs into the export only."
            raise RuntimeError(message)
        print(f"Source: {SOURCE}\nDestination: {destination}")
        print(f"Include {len(included)} files; exclude {len(excluded)} sensitive/local tracked files.")
        for item in excluded:
            print(f"EXCLUDE {item['path']}: {item['reason']}")
        print(f"Restore {len(restored)} missing build inputs from {source_head} into the export only.")
        if args.dry_run:
            print("Dry run: no files, Git refs, commits, or remotes were changed.")
            return 0
        destination.mkdir(parents=True)
        hashes = {}
        for relative in included:
            source = SOURCE / relative
            reject_symbolic_links(relative)
            historical = restored.get(relative)
            if historical:
                if source.exists() or source.is_symlink():
                    raise RuntimeError(f"Missing build input reappeared during export; review it before retrying: {relative}")
                payload = git(SOURCE, "cat-file", "blob", historical[1])
            else:
                payload = source.read_bytes()
            if len(payload) >= 100 * 1024 * 1024 or SECRET_PATTERN.search(payload):
                raise RuntimeError(f"Source needs review after changing during export: {relative}")
            target = destination / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            # Scan, write and hash the same bytes, even if another editor saves the source.
            target.write_bytes(payload)
            if historical:
                target.chmod(int(historical[0], 8) & 0o777)
            else:
                shutil.copystat(source, target)
            original = hashlib.sha256(payload).hexdigest()
            if hashlib.sha256(target.read_bytes()).hexdigest() != original:
                raise RuntimeError(f"Export changed while copying: {relative}")
            hashes[relative.as_posix()] = original
        git(destination, "init", "--initial-branch=main")
        # Preserve intentional tracked source exceptions such as *.def and *.asm.
        # Only this inspected, filtered inventory is force-added, never an entire directory.
        pathspec = b"".join(p.as_posix().encode("utf-8") + b"\0" for p in included)
        git(destination, "--literal-pathspecs", "add", "--force", "--pathspec-from-file=-", "--pathspec-file-nul", data=pathspec)
        staged = set(git(destination, "ls-files", "-z").decode("utf-8").split("\0")) - {""}
        if staged != set(hashes):
            raise RuntimeError("Staged inventory does not match the verified export.")
        if git(destination, "remote"):
            raise RuntimeError("A new export must not have inherited any remote.")
        audit = {
            "source": str(SOURCE),
            "source_head": source_head,
            "restored_build_inputs": sorted(p.as_posix() for p in restored),
            "excluded": excluded,
            "sha256": hashes,
        }
        (destination / ".git/ditto-export.json").write_text(json.dumps(audit, indent=2) + "\n")
        # An initial commit contains upstream source with existing formatting.
        # Check the migration configuration without rewriting the whole codebase.
        git(destination, "-c", "core.whitespace=cr-at-eol", "diff", "--cached", "--check", "--",
            ".github", "scripts", ".gitignore", ".gitattributes", "docs/repository-migration.md")
        print("Verified: every exported file matches its inspected source bytes; no old history or remote was copied.")
        print("New main branch is staged, awaiting the authenticated author's initial commit and push.")
        return 0
    except (OSError, RuntimeError, UnicodeError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
