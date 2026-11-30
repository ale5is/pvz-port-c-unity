#!/usr/bin/env python3
"""Route Android's system Back to closing only Atlas's full-screen map."""
from pathlib import Path
import sys

ANCHOR = """            self.pad.touch.clear();
            crate::platform::hide();
            if let Err(e) = self.pad_back() {
"""
MARKER = "// Pavo: Android system Back closes Atlas map without invoking pad_back()."
INSERT = f"""{MARKER}
            if self.native_on("atlas")
                && crate::game::atlas_mod::with(|state| {{
                    matches!(&state.mode, crate::game::atlas_mod::Mode::Map)
                }})
            {{
                crate::game::atlas_mod::with(|state| {{
                    state.act(crate::game::atlas_mod::Action::Close, None);
                }});
                return;
            }}
"""

def patch_text(source: str) -> tuple[str, bool]:
    if MARKER in source:
        if source.count(MARKER) != 1:
            raise SystemExit("Android Atlas Back patch marker occurs more than once.")
        return source, False
    count = source.count(ANCHOR)
    if count != 1:
        raise SystemExit(
            "Android Atlas Back patch: expected one pinned BrowserBack/pad_back anchor, "
            f"found {count}; refusing to modify another input path."
        )
    return source.replace(ANCHOR, INSERT + ANCHOR, 1), True

def self_test() -> None:
    fixture = "before\n" + ANCHOR + "after\n"
    patched, changed = patch_text(fixture)
    assert changed
    assert patched.count(MARKER) == 1
    assert patched.index(MARKER) < patched.index("self.pad_back()")
    assert "Mode::Map" in patched and "Action::Close" in patched
    again, changed_again = patch_text(patched)
    assert not changed_again and again == patched
    print("Android Atlas Back patch self-test: passed (map-only, idempotent, exact anchor).")

def main() -> None:
    if len(sys.argv) == 2 and sys.argv[1] == "--self-test":
        self_test()
        return
    if len(sys.argv) != 2:
        raise SystemExit("usage: patch_atlas_android_back.py HORIZON_SOURCE | --self-test")
    root = Path(sys.argv[1]).resolve()
    game = root / "crates/horizon-client/src/game.rs"
    if not game.is_file():
        raise SystemExit(f"Pinned Horizon game source not found: {game}")
    source = game.read_text(encoding="utf-8")
    patched, changed = patch_text(source)
    if changed:
        game.write_text(patched, encoding="utf-8")
    print(
        "Android system Back: " +
        ("Atlas map-only interception installed." if changed else "map-only interception already present.")
    )

if __name__ == "__main__":
    main()
