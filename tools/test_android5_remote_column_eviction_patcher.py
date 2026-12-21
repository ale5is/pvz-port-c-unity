#!/usr/bin/env python3
"""Run the terrain/backend patcher again and require byte-for-byte idempotence."""
from __future__ import annotations

import argparse
import hashlib
import subprocess
import sys
from pathlib import Path


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("source_root", type=Path)
    root = parser.parse_args().source_root.resolve()
    repo = Path(__file__).resolve().parents[1]
    patcher = repo / "patches/horizon-078/renderer-terrain-api.py"
    paths = (
        root / "crates/horizon-render-api/src/lib.rs",
        root / "crates/horizon-render-api/Cargo.toml",
        root / "crates/horizon-client-render/src/gfx.rs",
        root / "crates/horizon-client/src/game.rs",
        root / "crates/horizon-client/src/game/remote.rs",
        root / "crates/horizon-client/Cargo.toml",
    )
    missing = [str(path) for path in paths if not path.is_file()]
    if missing:
        raise SystemExit("Remote eviction patcher fixture is incomplete: " + ", ".join(missing))
    before = {path: digest(path) for path in paths}
    subprocess.run([sys.executable, str(patcher), str(root)], check=True)
    after = {path: digest(path) for path in paths}
    changed = [str(path.relative_to(root)) for path in paths if before[path] != after[path]]
    if changed:
        raise SystemExit("Terrain/backend patcher is not idempotent: " + ", ".join(changed))
    print("PASS: terrain/backend and remote column eviction patcher is byte-for-byte idempotent.")


if __name__ == "__main__":
    main()
