#!/usr/bin/env python3
"""Fetch an original CI payload and require a source/hash-bound operator attestation."""
from __future__ import annotations
import argparse
import json
import os
from pathlib import Path
import re
import subprocess

from verify_release_acceptance import validate as validate_acceptance

TAG = re.compile(r"v(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)(?:-rc\.([1-9]\d*))?")


def gh(*args: str):
    result = subprocess.run(["gh", *args], check=True, capture_output=True, text=True)
    return json.loads(result.stdout)


def resolve_tag(repo: str, tag: str) -> str:
    ref = gh("api", f"repos/{repo}/git/ref/tags/{tag}")["object"]
    for _ in range(8):
        if ref["type"] == "commit":
            return ref["sha"]
        if ref["type"] != "tag":
            break
        ref = gh("api", f"repos/{repo}/git/tags/{ref['sha']}")["object"]
    raise ValueError("Version tag does not resolve to a commit")


def validate_run(run: dict, tag: str, commit: str, repo: str) -> None:
    if (run.get("conclusion") != "success" or run.get("status") != "completed"
            or run.get("event") != "push" or run.get("head_branch") != tag
            or run.get("head_sha") != commit or run.get("path") != ".github/workflows/ci.yml"
            or run.get("repository", {}).get("full_name") != repo):
        raise ValueError("Expected a successful original tag CI run in this repository")


def validate_tag_order(tags: list[str], tag: str) -> None:
    match = TAG.fullmatch(tag)
    if not match:
        raise ValueError("Invalid candidate version tag")
    numeric = tuple(map(int, match.groups()[:4]))
    for previous_tag in tags:
        previous = TAG.fullmatch(previous_tag)
        if previous_tag != tag and previous and tuple(map(int, previous.groups()[:4])) >= numeric:
            raise ValueError("Version tuple is already used or would roll back an existing tag")


def check_version_order(repo: str, tag: str) -> None:
    pages = gh("api", "--paginate", "--slurp", f"repos/{repo}/git/matching-refs/tags/")
    validate_tag_order([ref["ref"].removeprefix("refs/tags/") for page in pages for ref in page], tag)
    releases = gh("api", "--paginate", "--slurp", f"repos/{repo}/releases?per_page=100")
    numeric = tuple(map(int, TAG.fullmatch(tag).groups()[:4]))
    for page in releases:
        for release in page:
            previous = TAG.fullmatch(release["tag_name"])
            if release["tag_name"] == tag or (previous and tuple(map(int, previous.groups()[:4])) >= numeric):
                raise ValueError("Release already exists or version would not advance")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-directory", type=Path, required=True)
    parser.add_argument("--github-output", type=Path)
    args = parser.parse_args()
    try:
        repo, tag, run_id = (os.environ[k] for k in ("GH_REPO", "RELEASE_TAG", "BUILD_RUN_ID"))
        match = TAG.fullmatch(tag)
        if not match or any(int(x) > 65535 for x in match.groups()[:4]) or not re.fullmatch(r"[1-9]\d*", run_id):
            raise ValueError("Invalid version tag or build run ID")
        numeric = tuple(map(int, match.groups()[:4]))
        check_version_order(repo, tag)
        commit = resolve_tag(repo, tag)
        run = gh("api", f"repos/{repo}/actions/runs/{run_id}")
        validate_run(run, tag, commit, repo)
        artifact_pages = gh("api", "--paginate", "--slurp", f"repos/{repo}/actions/runs/{run_id}/artifacts?per_page=100")
        candidates = [a for page in artifact_pages for a in page["artifacts"]
                      if a["name"] == f"Ditto-{tag[1:]}-windows-x64-portable" and not a["expired"]]
        if len(candidates) != 1:
            raise ValueError("Exactly one unexpired versioned product artifact is required")
        output = args.output_directory
        if output.exists():
            raise ValueError("Refusing to mix a release with an existing output directory")
        product = output / "product"
        subprocess.run(["gh", "run", "download", run_id, "--repo", repo, "--name", candidates[0]["name"],
                        "--dir", str(product)], check=True)
        # Consumer verification has already checked this run; repeat after downloading.
        subprocess.run(["python", str(Path(__file__).with_name("verify_windows_package.py")),
                        "--directory", str(product), "--expected-commit", commit,
                        "--expected-run-id", run_id, "--expected-run-attempt", str(run["run_attempt"])], check=True)
        manifest = json.loads((product / "release-manifest.json").read_text(encoding="utf-8-sig"))
        if manifest.get("tag") != tag or manifest.get("display_version") != tag[1:]:
            raise ValueError("Payload version does not match requested tag")
        channel = "rc" if match[5] else "stable"
        if manifest.get("channel") != channel or manifest.get("numeric_version") != ".".join(map(str, numeric)):
            raise ValueError("Payload channel or Windows numeric version does not match tag")
        report = json.loads(os.environ["ACCEPTANCE_JSON"])
        validate_acceptance(report, manifest)
        (output / "acceptance.json").write_text(json.dumps(report, indent=2) + "\n")
        if resolve_tag(repo, tag) != commit:
            raise ValueError("Tag moved during acceptance validation")
        if args.github_output:
            with args.github_output.open("a") as stream:
                stream.write(f"tag={tag}\nchannel={channel}\n")
        print(f"Verified original CI payload and operator attestation for {tag} at {commit}")
    except (ValueError, OSError, KeyError, TypeError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"Release blocked: {error}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
