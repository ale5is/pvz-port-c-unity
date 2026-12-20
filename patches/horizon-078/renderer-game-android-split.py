#!/usr/bin/env python3
"""Keep the WGPU split compositor on desktop and use a single-window Game adapter on Android."""

from pathlib import Path
import argparse


ANDROID_MODULE = '''#[cfg(not(target_os = "android"))]
mod split;
#[cfg(target_os = "android")]
#[path = "game/split_android.rs"]
mod split;'''
DESKTOP_HUD_IMPL = "impl<'a> Split<'a> {"
GATED_HUD_IMPL = '#[cfg(not(target_os = "android"))]\n' + DESKTOP_HUD_IMPL


def replace_once(source: str, old: str, new: str, label: str) -> str:
    if new in source:
        return source
    count = source.count(old)
    if count == 1:
        return source.replace(old, new, 1)
    raise SystemExit(f"FAIL: expected exactly one {label} anchor, found {count}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("source_root", type=Path)
    args = parser.parse_args()

    root = args.source_root.resolve()
    client = root / "crates/horizon-client/src"
    game_rs = client / "game.rs"
    split_rs = client / "game/split.rs"
    split_hud = client / "game/split/hud.rs"
    split_android = client / "game/split_android.rs"
    template = Path(__file__).resolve().parent / "game/split_android.rs"

    for path in (game_rs, split_rs, split_hud, template):
        if not path.is_file():
            raise SystemExit(f"FAIL: missing Android split migration input: {path}")

    game_source = game_rs.read_text(encoding="utf-8")
    game_source = replace_once(game_source, "mod split;", ANDROID_MODULE, "Game split module declaration")
    if "split::Hud" not in game_source:
        raise SystemExit("FAIL: Game no longer exposes the shared split HUD type")
    game_rs.write_text(game_source, encoding="utf-8")

    hud_source = split_hud.read_text(encoding="utf-8")
    hud_source = replace_once(hud_source, DESKTOP_HUD_IMPL, GATED_HUD_IMPL, "Split-only HUD implementation")
    if "impl Game<'_>" not in hud_source:
        raise SystemExit("FAIL: shared Game HUD drawing implementation was lost")
    split_hud.write_text(hud_source, encoding="utf-8")

    template_source = template.read_text(encoding="utf-8")
    if split_android.exists():
        existing = split_android.read_text(encoding="utf-8")
        if existing != template_source:
            raise SystemExit("FAIL: Android split adapter already exists with different content")
    else:
        split_android.write_text(template_source, encoding="utf-8")

    if "Compositor" not in split_rs.read_text(encoding="utf-8"):
        raise SystemExit("FAIL: desktop split compositor source changed unexpectedly")
    if ANDROID_MODULE not in game_source or GATED_HUD_IMPL not in hud_source:
        raise SystemExit("FAIL: Android split adapter postconditions were not satisfied")

    print("PASS: desktop WGPU split compositor preserved; Android uses one-window Game event delegation and shared HUD")


if __name__ == "__main__":
    main()
