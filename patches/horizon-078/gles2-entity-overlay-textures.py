#!/usr/bin/env python3
"""Enable vanilla hurt/TNT/creeper/Beacon OverlayTexture materials in GLES2 entities."""
import os
import sys
import tempfile
from pathlib import Path

if len(sys.argv) != 2:
    raise SystemExit("usage: gles2-entity-overlay-textures.py <horizon-source-root>")

game_path = Path(sys.argv[1]).resolve() / "crates/horizon-client/src/android/gles2_egl.rs"
if not game_path.is_file():
    raise SystemExit("Missing generated GLES2 Runtime source: " + str(game_path))

source = game_path.read_text(encoding="utf-8")
old_guard = "(overlay != 0 && overlay != 7 && overlay != 8 && overlay != 9 && overlay != 10 && overlay != 11 && overlay != 12 && overlay != 13 && overlay != 14 && overlay != 15 && overlay != 32 && overlay != 33 && overlay != 34 && overlay != 35 && overlay != 36) || tier_or_oit != 0"
new_guard = "!matches!(overlay, 0 | 1 | 5 | 6 | 7 | 8 | 9 | 10 | 11 | 12 | 13 | 14 | 15 | 16..=31 | 32 | 33 | 34 | 35 | 36) || tier_or_oit != 0"
old_filter = "&[0, 7, 8, 9, 10, 36]"
new_filter = "&[0, 1, 5, 6, 7, 8, 9, 10, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 36]"
old_error = "entity overlays other than item-glint, armor-glint, vanilla End portals, water mask, entity shadows, translucent-layer particles, translucent items, polygon-offset text, breaking cracks and vanilla energy swirls; HDR tiers or OIT materials"
new_error = "entity overlays outside vanilla default, hurt-red, TNT-flash, creeper-swell, beacon beam, item-glint, armor-glint, End portal, water-mask, shadow, particle, translucent-item, text, breaking-crack or EnergySwirl materials; HDR tiers or OIT materials"

for old, new, label in (
    (old_guard, new_guard, "supported entity overlay guard"),
    (old_filter, new_filter, "default entity overlay filter"),
    (old_error, new_error, "unsupported overlay diagnostic"),
):
    old_count = source.count(old)
    new_count = source.count(new)
    if old_count == 1 and new_count == 0:
        source = source.replace(old, new, 1)
    elif old_count == 0 and new_count == 1:
        continue
    else:
        raise SystemExit(f"Could not uniquely install {label}: old={old_count}, new={new_count}")

original = game_path.read_text(encoding="utf-8")
if source != original:
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", newline="", dir=game_path.parent,
        prefix=game_path.name + ".", suffix=".tmp", delete=False,
    ) as temporary:
        temporary.write(source)
        temporary_path = Path(temporary.name)
    os.replace(temporary_path, game_path)

print("GLES2 Runtime admits and batches vanilla hurt-red, TNT-flash, creeper-swell and beacon entity overlays.")
