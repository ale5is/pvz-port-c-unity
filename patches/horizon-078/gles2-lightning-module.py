#!/usr/bin/env python3
"""Install the host-testable CPU-only GLES2 lightning geometry module."""
from __future__ import annotations

import argparse
from pathlib import Path

HERE = Path(__file__).resolve().parent


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("upstream_root", type=Path)
    root = parser.parse_args().upstream_root.resolve()
    lib = root / "crates/horizon-client-render/src/lib.rs"
    target = root / "crates/horizon-client-render/src/gles2_lightning.rs"
    frame_module = root / "crates/horizon-client-render/src/gles2_frame_v1.rs"
    if not lib.is_file() or not frame_module.is_file():
        raise SystemExit("Run renderer-frame-v1-abi.py before installing the GLES2 lightning module")

    content = (HERE / "gles2_lightning.rs").read_text(encoding="utf-8")
    if target.exists() and target.read_text(encoding="utf-8") != content:
        raise SystemExit("Refusing to overwrite a different gles2_lightning.rs implementation")
    target.write_text(content, encoding="utf-8")

    source = lib.read_text(encoding="utf-8")
    if "pub mod gles2_lightning;" not in source:
        anchor = "pub mod gles2_frame_v1;"
        if source.count(anchor) != 1:
            raise SystemExit("Expected one generated gles2_frame_v1 module declaration")
        source = source.replace(anchor, anchor + "\npub mod gles2_lightning;", 1)
        lib.write_text(source, encoding="utf-8")

    print("Installed CPU-only GLES2 lightning geometry module and host-test entry point.")


if __name__ == "__main__":
    main()
