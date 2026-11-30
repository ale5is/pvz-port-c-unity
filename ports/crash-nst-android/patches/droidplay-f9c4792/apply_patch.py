#!/usr/bin/env python3
"""Apply the Crash NST SAF export integration to the pinned DroidPlay source tree.

Run from the DroidPlay Core checkout at f9c4792d9a86ba67381562739c069f40d037943f:
  python3 apply_patch.py /path/to/droidplay-core
The patch refuses a different upstream revision or a modified Launcher.java.
"""
from __future__ import annotations
import hashlib
import shutil
import subprocess
import sys
from pathlib import Path

UPSTREAM_COMMIT = "f9c4792d9a86ba67381562739c069f40d037943f"
LAUNCHER_BLOB_SHA = "98277ec6df05816028859829c6131c9066d1a2b0"
TITLE = "Crash NST"

def git(root: Path, *args: str) -> str:
    return subprocess.check_output(["git", "-C", str(root), *args], text=True).strip()

def replace_once(text: str, old: str, new: str, label: str) -> str:
    count = text.count(old)
    if count != 1:
        raise SystemExit(f"Refusing patch: expected one {label} anchor, found {count}")
    return text.replace(old, new, 1)

def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    root = Path(sys.argv[1]).resolve()
    if git(root, "rev-parse", "HEAD") != UPSTREAM_COMMIT:
        raise SystemExit("Refusing patch: checkout HEAD is not the pinned DroidPlay commit")
    launcher = root / "dm/android/java/org/nxnative/android/Launcher.java"
    if not launcher.is_file():
        raise SystemExit(f"Missing upstream file: {launcher}")
    raw = launcher.read_bytes()
    blob = hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\\0" + raw).hexdigest()
    if blob != LAUNCHER_BLOB_SHA:
        raise SystemExit("Refusing patch: Launcher.java blob SHA does not match the audited upstream file")

    source = Path(__file__).with_name("crash") / "LauncherShaderCaptures.java"
    if not source.is_file():
        raise SystemExit(f"Missing patch source: {source}")
    target = launcher.parent / "LauncherShaderCaptures.java"
    if target.exists():
        raise SystemExit(f"Refusing to overwrite existing file: {target}")

    text = raw.decode("utf-8")
    text = replace_once(
        text,
        "    LauncherSaves saves; LauncherRemove remove;\\n",
        "    LauncherSaves saves; LauncherRemove remove; LauncherShaderCaptures shaderCaptures;\\n",
        "launcher helper fields",
    )
    text = replace_once(
        text,
        "games = new File(ext, \"games\"); internal = getFilesDir(); saves = new LauncherSaves(this); remove = new LauncherRemove(this);",
        "games = new File(ext, \"games\"); internal = getFilesDir(); saves = new LauncherSaves(this); remove = new LauncherRemove(this); shaderCaptures = new LauncherShaderCaptures(this);",
        "launcher helper initialization",
    )
    text = replace_once(
        text,
        "    @Override protected void onActivityResult(int req, int res, Intent data) { if (!saves.result(req, res, data)) super.onActivityResult(req, res, data); }",
        "    @Override protected void onActivityResult(int req, int res, Intent data) { if (!saves.result(req, res, data) && !shaderCaptures.result(req, res, data)) super.onActivityResult(req, res, data); }",
        "activity result dispatch",
    )
    text = replace_once(
        text,
        "        list.addView(saves.rows(game));",
        "        View shaderRows = shaderCaptures.rows(game); if (shaderRows != null) list.addView(shaderRows);\\n        list.addView(saves.rows(game));",
        "Crash-only settings row",
    )

    # All validation is complete before either file is written.
    target.write_bytes(source.read_bytes())
    launcher.write_text(text, encoding="utf-8", newline="")
    print(f"Applied {TITLE} SAF export patch to {root}")
    print(f"Added: {target}")
    print(f"Modified: {launcher}")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
