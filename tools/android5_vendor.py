#!/usr/bin/env python3
"""Verify the pinned upstream clone and the tracked port-overlay source snapshot."""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PIN_FILE = ROOT / "patches/horizon-078/android5-upstream-vendor.json"


def _git_executable() -> str:
    found = shutil.which("git")
    if found:
        return found
    candidates = (
        ROOT.parent / "PortableGit/cmd/git.exe",
        ROOT.parent / "PortableGit/bin/git.exe",
    )
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    raise RuntimeError("Git executable not found (PATH or sibling PortableGit)")


def _git(args: list[str], *, cwd: Path = ROOT) -> str:
    result = subprocess.run(
        [_git_executable(), *args],
        cwd=cwd,
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout.strip()


def load_vendor_pin() -> dict:
    try:
        data = json.loads(PIN_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"invalid upstream vendor pin manifest: {exc}") from exc
    required = (
        "repository", "commit", "upstream_git_tree", "vendored_path", "vendored_mode",
        "vendored_git_tree", "vendored_file_count",
    )
    missing = [key for key in required if key not in data]
    if missing:
        raise RuntimeError(f"upstream vendor pin manifest missing keys: {missing}")
    return data


def verify_upstream_source(source_root: Path, expected_commit: str) -> str:
    """Verify an exact upstream clone or the committed port-overlay snapshot.

    A vendored source directory is not itself a Git checkout. It is a tracked
    port working snapshot with local additions/edits, so verify its subtree
    object and file count separately. The clean upstream clone is the authority
    for the exact upstream commit and root tree. `git -C upstream/... HEAD`
    would incorrectly return the parent repository's HEAD.
    """
    pin = load_vendor_pin()
    if expected_commit != pin["commit"]:
        raise RuntimeError(
            f"checker pin {expected_commit} != canonical upstream pin {pin['commit']}"
        )
    source = source_root.resolve()
    vendored = (ROOT / pin["vendored_path"]).resolve()

    if source == vendored:
        tree_spec = f"HEAD:{pin['vendored_path']}"
        tree = _git(["rev-parse", tree_spec])
        if tree != pin["vendored_git_tree"]:
            raise RuntimeError(
                f"vendored Horizon tree {tree} != pinned tree {pin['vendored_git_tree']}"
            )
        dirty = _git([
            "status", "--porcelain", "--untracked-files=all", "--", pin["vendored_path"]
        ])
        if dirty:
            raise RuntimeError(
                "vendored Horizon source has local modifications/untracked files; "
                "refusing to validate a source tree different from the pinned tree"
            )
        tracked = _git(["ls-files", "--", pin["vendored_path"]]).splitlines()
        if len(tracked) != pin["vendored_file_count"]:
            raise RuntimeError(
                f"vendored Horizon file count {len(tracked)} != "
                f"pinned {pin['vendored_file_count']}"
            )
        return f"vendored port snapshot {tree} ({len(tracked)} tracked files); upstream pin {expected_commit}"

    try:
        actual = _git(["-C", str(source), "rev-parse", "HEAD"])
    except (OSError, subprocess.CalledProcessError) as exc:
        raise RuntimeError(f"cannot resolve upstream clone HEAD at {source}: {exc}") from exc
    if actual != expected_commit:
        raise RuntimeError(f"upstream clone HEAD {actual} != pinned {expected_commit}")
    tree = _git(["-C", str(source), "rev-parse", "HEAD^{tree}"])
    if tree != pin["upstream_git_tree"]:
        raise RuntimeError(
            f"upstream clone tree {tree} != pinned upstream tree {pin['upstream_git_tree']}"
        )
    dirty = _git(["-C", str(source), "status", "--porcelain", "--untracked-files=all"])
    if dirty:
        raise RuntimeError(
            f"upstream clone at {source} has local modifications/untracked files; "
            "refusing to validate a source tree different from the pinned commit"
        )
    return f"clean upstream checkout {actual} (tree {tree}) at {source}"
