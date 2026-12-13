#!/usr/bin/env python3
"""Assert the extracted CPU Frame has the complete pinned upstream field inventory."""
import re
import sys
from pathlib import Path

if len(sys.argv) != 2:
    raise SystemExit("usage: check_android5_frame_field_inventory.py <horizon-source-root>")

frame_path = Path(sys.argv[1]) / "crates/horizon-client-render/src/frame.rs"
if not frame_path.is_file():
    raise SystemExit(f"Missing extracted Frame contract: {frame_path}")
source = frame_path.read_text(encoding="utf-8")
match = re.search(r"pub struct Frame<'a>\s*\{([\s\S]*?)^\}", source, re.M)
if not match:
    raise SystemExit("Cannot isolate the complete Frame<'a> declaration")
actual = re.findall(r"^\s*pub\s+([A-Za-z_]\w*)\s*:", match.group(1), re.M)
expected = [
    "camera",
    "yaw",
    "pitch",
    "fov_degrees",
    "eye",
    "eye_rotation",
    "first_person",
    "bob",
    "spin",
    "sky",
    "shadow_scene_revision",
    "shadow_cache",
    "distance",
    "detail_distance",
    "distant_terrain",
    "depth_far",
    "underwater",
    "water_plane",
    "cave_culling",
    "title",
    "sky_blocked",
    "skybox",
    "end_sky",
    "end_sky_sprite",
    "environment_fog",
    "water_fog",
    "fog",
    "dark_disc",
    "outline",
    "outline_after_terrain",
    "outline_high_contrast",
    "debug_lines",
    "debug_lines_on_top",
    "debug_crosshair",
    "hud",
    "glint_alpha",
    "glint_ticks",
    "nether_lighting",
    "entities",
    "glowing",
    "entity_spans",
    "weather",
    "weather_time",
    "dynamic_lights",
    "colored_lights",
    "emissive_layers",
    "clouds",
    "lightning",
    "additive",
    "see_through",
    "shadow_only",
    "celestial",
    "stars",
    "hand",
    "hand_fov_degrees",
    "screen",
    "pack",
    "border",
    "game_time",
    "shader_game_time",
    "end_portal_sprites",
    "crumbling_sprite",
    "ticks",
    "darkness",
    "night_vision",
    "block_flicker",
    "boss_darken",
    "menu_blur",
    "menu_blur_cache",
    "chunk_fade",
    "post_effects"
]
missing = sorted(set(expected) - set(actual))
extra = sorted(set(actual) - set(expected))
duplicates = sorted({name for name in actual if actual.count(name) > 1})
order_mismatch = actual != expected
if missing or extra or duplicates or len(actual) != len(expected) or order_mismatch:
    raise SystemExit(
        "Frame field inventory mismatch against pinned Horizon revision "
        f"(expected {len(expected)} fields, found {len(actual)}): "
        f"missing={missing}, extra={extra}, duplicates={duplicates}, "
        f"order_mismatch={order_mismatch}"
    )
print(f"PASS: all {len(expected)} pinned Horizon Frame fields are present exactly once.")
