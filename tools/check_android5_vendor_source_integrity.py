#!/usr/bin/env python3
"""Reject a known invalid escaped-newline suffix in the vendored Horizon source."""

from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
GFX_RS = ROOT / "upstream/horizon-078/crates/horizon-client-render/src/gfx.rs"


def main() -> None:
    if not GFX_RS.is_file():
        raise SystemExit(f"Missing vendored Horizon renderer source: {GFX_RS}")

    source = GFX_RS.read_bytes()
    trimmed = source.rstrip(b" \t\r\n")
    if trimmed.endswith(b"}\\n"):
        raise SystemExit(
            "Vendored horizon-client-render/src/gfx.rs ends with the literal "
            "characters '}\\n'; replace them with a real newline before Cargo builds."
        )
    if not trimmed.endswith(b"}"):
        raise SystemExit(
            "Vendored horizon-client-render/src/gfx.rs does not end at a Rust block boundary."
        )

    print("PASS: vendored Horizon gfx.rs ends at a valid Rust block boundary.")


if __name__ == "__main__":
    main()
