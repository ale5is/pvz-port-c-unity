#!/usr/bin/env python3
"""Verify pristine pinned Horizon source invariants before port patchers run."""

from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
GFX_RS = ROOT / "upstream/horizon-078/crates/horizon-client-render/src/gfx.rs"
GAME_RS = ROOT / "upstream/horizon-078/crates/horizon-client/src/game.rs"


def main() -> None:
    if not GFX_RS.is_file():
        raise SystemExit(f"Missing vendored Horizon renderer source: {GFX_RS}")
    if not GAME_RS.is_file():
        raise SystemExit(f"Missing vendored Horizon Game source: {GAME_RS}")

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
    required_screenshot_result_field = (
        "pub screenshot_result: "
        "Option<std::result::Result<[u32; 2], String>>"
    )
    if required_screenshot_result_field not in text:
        raise SystemExit(
            "Pinned Renderer::screenshot_result field must use the explicit two-parameter "
            "std::result::Result type required by the backend-neutral screenshot contract."
        )

    game = GAME_RS.read_text(encoding="utf-8")
    owner_start = game.find("struct Game<'a> {")
    owner_end = game.find("\n}", owner_start)
    owner = game[owner_start:owner_end] if owner_start >= 0 and owner_end > owner_start else ""
    if "renderer: Option<Renderer>," not in owner or "renderer: Option<Box<dyn GameRendererBackend>>" in owner:
        raise SystemExit(
            "Vendored Game must keep its concrete WGPU Renderer until the remaining "
            "WGPU-only diagnostics, shader-pack and split-window consumers are migrated."
        )

    print("PASS: pinned Horizon screenshot result field and concrete WGPU Game owner are valid.")


if __name__ == "__main__":
    main()
