#!/usr/bin/env python3
"""Enable vanilla entity overlays and the End dragon's classic additive material in GLES2."""
from pathlib import Path
import os
import sys
import tempfile


def replace_known(source: str, old_values: tuple[str, ...], new: str, label: str) -> str:
    counts = [source.count(old) for old in old_values]
    total_old = sum(counts)
    new_count = source.count(new)
    if total_old == 0 and new_count == 1:
        return source
    if total_old != 1 or new_count != 0:
        raise SystemExit(
            f"Expected exactly one known old or new {label}; found old={total_old}, new={new_count}"
        )
    old = old_values[counts.index(1)]
    return source.replace(old, new)


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit("usage: gles2-entity-overlay-textures.py <horizon-source-root>")

    root = Path(sys.argv[1]).resolve()
    path = root / "crates/horizon-client/src/android/gles2_egl.rs"
    if not path.is_file():
        raise SystemExit(f"Missing GLES2 Runtime source: {path}")
    original = path.read_text(encoding="utf-8")
    source = original

    old_entity_guards = (
        "frame.entities.iter().any(|vertex| {\n            let overlay = vertex.layer & 0xffff;\n            let tier_or_oit = vertex.layer & 0x01ff_0000;\n            !matches!(overlay, 0 | 1 | 5 | 6 | 7 | 8 | 9 | 10 | 11 | 12 | 13 | 14 | 15 | 16..=31 | 32 | 33 | 34 | 35 | 36) || tier_or_oit != 0\n        })",
        "frame.entities.iter().any(|vertex| {\n            let overlay = vertex.layer & 0xffff;\n            let tier_or_oit = vertex.layer & 0x01ff_0000;\n            (overlay != 0 && overlay != 7 && overlay != 8 && overlay != 9 && overlay != 10 && overlay != 11 && overlay != 12 && overlay != 13 && overlay != 14 && overlay != 15 && overlay != 32 && overlay != 33 && overlay != 34 && overlay != 35 && overlay != 36) || tier_or_oit != 0\n        })",
    )
    new_entity_guard = "frame.entities.iter().any(|vertex| !entity_overlay_supported(vertex.layer))"
    old_additive_guards = (
        "frame.additive.iter()\n            .any(|vertex| (vertex.layer & 0x01ff_ffff) != 0)",
    )
    new_additive_guard = "frame.additive.iter().any(|vertex| !additive_entity_overlay_supported(vertex.layer))"
    old_filters = ("&[0, 7, 8, 9, 10, 36]",)
    new_filter = "&[0, 1, 5, 6, 7, 8, 9, 10, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 36]"
    old_errors = (
        "entity overlays outside vanilla default, hurt-red, TNT-flash, creeper-swell, beacon beam, item-glint, armor-glint, End portal, water-mask, shadow, particle, translucent-item, text, breaking-crack or EnergySwirl materials; HDR tiers or OIT materials",
        "entity overlays other than item-glint, armor-glint, vanilla End portals, water mask, entity shadows, translucent-layer particles, translucent items, polygon-offset text, breaking cracks and vanilla energy swirls; HDR tiers or OIT materials",
    )
    new_error = "entity overlays outside supported vanilla materials, additive geometry outside the vanilla dragon-eye overlay, or see-through geometry outside the vanilla name-tag overlay"

    source = replace_known(source, old_entity_guards, new_entity_guard, "entity overlay predicate")
    source = replace_known(source, old_additive_guards, new_additive_guard, "additive dragon-eye predicate")
    source = replace_known(source, old_filters, new_filter, "hand overlay filter")
    source = replace_known(source, old_errors, new_error, "entity material diagnostic")

    if source != original:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", newline="", dir=path.parent,
            prefix=path.name + ".", suffix=".tmp", delete=False,
        ) as temporary:
            temporary.write(source)
            temporary_path = Path(temporary.name)
        os.replace(temporary_path, path)
    print("GLES2 Runtime admits vanilla entity overlays and the End dragon's overlay-2 additive eyes/rays; inert SDR HDR/OIT metadata is preserved.")


if __name__ == "__main__":
    main()
