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

    text = source.decode("utf-8")
    required_screenshot_result = (
        "pub fn take_screenshot_result(&mut self) -> "
        "Option<std::result::Result<[u32; 2], String>>"
    )
    if required_screenshot_result not in text:
        raise SystemExit(
            "Vendored Renderer::take_screenshot_result must use the two-parameter "
            "std::result::Result type, matching the screenshot_result field and backend trait."
        )
    if "pub fn take_screenshot_result(&mut self) -> Option<Result<[u32; 2], String>>" in text:
        raise SystemExit(
            "Vendored Renderer::take_screenshot_result still resolves Result through the one-parameter Horizon alias."
        )

    print("PASS: vendored Horizon gfx.rs has a valid block ending and screenshot result signature.")


if __name__ == "__main__":
    main()
