#!/usr/bin/env python3
"""Verify API-80 JourneyMap settings are consumed by the injected game bridge.

Kept outside mod/atlas.rs because Horizon's mixin packager requires every
support module to be self-contained and rejects include_str!/external sources.
"""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
MOD = ROOT / "mod"

SOURCES = (
    "atlas_bridge.rs",
    "atlas_native_hud.rs",
    "atlas_native_minimap.rs",
)
source = "\n".join((MOD / name).read_text(encoding="utf-8") for name in SOURCES)

EXPECTED = {
    "server_folder": "settings.server_folder",
    "auto_cave": "settings.auto_cave",
    "cave_nether": "settings.cave_nether",
    "cave_depth": "settings.cave_depth",
    "always_map_caves": "settings.always_map_caves",
    "always_map_surface": "settings.always_map_surface",
    "surface_above_caves": "state.settings().surface_above_caves",
    "layer": "settings.layer_y",
    "hide_under_screen": "settings.hide_under_screen",
    "hide_under_f3": "settings.hide_under_f3",
    "hide_invisible": "settings.hide_invisible",
    "entity_limit": "settings.entity_limit",
    "minimap": "settings.minimap",
    "corner": "settings.corner",
    "color_mode": "settings.color_mode",
    "info_coordinates": "settings.coords",
    "info_biome": "settings.biome",
    "info_scale": "settings.info_scale",
    "info_facing": "settings.facing",
    "info_dimension": "settings.dimension_line",
    "info_chunk": "settings.chunk_line",
    "info_light": "settings.light_line",
    "info_weather": "settings.weather_line",
    "info_background": "settings.info_bg",
    "info_alignment": "settings.info_align",
}
missing = [f"{key}: {marker}" for key, marker in EXPECTED.items() if marker not in source]
for key, marker in EXPECTED.items():
    print(("PASS: " if marker in source else "FAIL: ") + f"{key} -> {marker}")

# These options are consumed by the portable scanner core, not directly by
# the API-80 adapter. Check the actual helper source rather than requiring
# their fields to be redundantly copied into atlas_bridge.rs.
core = (MOD / "atlas.rs").read_text(encoding="utf-8")
upstream_core = (MOD / "atlas-upstream" / "core.rs").read_text(encoding="utf-8")

# All shared settings must retain the upstream JourneyMap defaults. The port
# adds twelve Android/API-80 fields, but must not silently change upstream UX.
import re
def parse_setting_defaults(source):
    start = source.index("settings! {")
    end = source.index("\n}", start)
    block = source[start:end]
    return {
        name: default.strip()
        for name, default in re.findall(
            r'^\s+(\w+):\s+(.+?),\s+"[^"]+",\s+\w+,',
            block,
            re.MULTILINE,
        )
    }

active_defaults = parse_setting_defaults(core)
upstream_defaults = parse_setting_defaults(upstream_core)
default_differences = {
    key: (upstream_defaults[key], active_defaults.get(key))
    for key in upstream_defaults
    if active_defaults.get(key) != upstream_defaults[key]
}
if default_differences:
    missing.append("upstream defaults differ: " + repr(default_differences))
print(("PASS: " if not default_differences else "FAIL: ") + "shared JourneyMap defaults match upstream")

CORE_EXPECTED = {
    "flowers": "settings.flowers",
    "plants": "settings.plants",
    "leaves": "settings.leaves",
    "stained_glass": "settings.stained_glass",
    "obsidian_roof": "settings.obsidian_roof",
    "roof_y": "settings.roof_y",
    "blend_grass": "settings.blend_grass",
    "blend_foliage": "settings.blend_foliage",
    "blend_water": "settings.blend_water",
    "show_water": "settings.show_water",
    "cave_biome_map": "settings.cave_biome_map",
    "show_crops": "settings.show_crops",
}
for key, marker in CORE_EXPECTED.items():
    if marker not in core:
        missing.append(f"scanner core {key}: {marker}")
    print(("PASS: " if marker in core else "FAIL: ") + f"scanner core {key} -> {marker}")

bridge = (MOD / "atlas_bridge.rs").read_text(encoding="utf-8")

# World identity must use the API-80 world-icon folder, suspend scans while it is unavailable, and clear both CPU/GPU minimap images on a world change.
WORLD_ID_EXPECTED = (
    "fn world_key(game: &Game<'_>, settings: m::Settings)",
    "icon.path.parent()?.file_name()",
    "static LOCAL_WORLD_KEY: RefCell<Option<(String, String)>>",
    "cached_name == &name",
    "if game.integrated.is_none()",
    "LOCAL_WORLD_KEY.with(|key| *key.borrow_mut() = None)",
    "server_key(&remote.session.address, settings.server_folder)",
    "horizon_protocol::servers::load(",
    "if game.integrated.is_some() && key.is_none()",
    "state.load_world(key.clone(), dir.clone())",
    "state.mini_image.clear()",
    "state.mini_ready = false",
    "clear_minimap_sprite(game)",
    "state.track_death(dead, &here)",
    "check_new_chunks(game);",
)
for marker in WORLD_ID_EXPECTED:
    if marker not in bridge:
        missing.append(f"world identity: {marker}")
    print(("PASS: " if marker in bridge else "FAIL: ") + f"world identity -> {marker}")

# World identity must be resolved while the player entity is absent during
# title-screen and world-loading transitions; an early native_player()? would
# bypass the cache invalidation below and risk reusing the previous save key.
world_key_start = bridge.index("fn world_key(")
world_key_end = bridge.index("\n}\n", world_key_start)
world_key_body = bridge[world_key_start:world_key_end]
if "game.native_player()?" in world_key_body:
    missing.append("world identity: player readiness must not gate world-key lifecycle")
    print("FAIL: world identity -> key lifecycle independent of player readiness")
else:
    print("PASS: world identity -> key lifecycle independent of player readiness")
if "let current = m::with(|state| state.world.clone())" in bridge:
    missing.append("world identity: stale previous-world fallback is still active")
    print("FAIL: world identity -> stale previous-world fallback")
else:
    print("PASS: world identity -> no stale previous-world fallback")
if "pub(super) fn share_server_start" not in bridge or "pub(super) fn share_server_stop" not in bridge:
    missing.append("world identity: integrated-server lifecycle must clear the cached local save key")

if "remote.save_folder" in bridge:
    missing.append("world identity: API-80 Remote has no save_folder field")
    print("FAIL: world identity -> unsupported Remote::save_folder reference")
else:
    print("PASS: world identity -> no unsupported Remote::save_folder reference")

# The active bridge must not accidentally include the old upstream bridge
# a second time: duplicate entry points compile ambiguously and can call
# unavailable newer Horizon APIs.
import re
for name in ("world_key", "server_key", "frame", "upload_minimap", "upload_map_tiles", "paint", "here"):
    count = len(re.findall(rf"(?m)^(?:pub(?:\([^)]*\))?\s+)?fn\s+{name}\b", bridge))
    if count != 1:
        missing.append(f"bridge entry point {name}: expected one definition, found {count}")
    print(("PASS: " if count == 1 else "FAIL: ") + f"bridge entry point {name}: {count}")

# Keep the mobile minimap controls real and exposed: all four corners,
# square/round shape, plus JourneyMap's top-left new-install default.
corner_options = (
    '("top_left", "Top Left")',
    '("top_right", "Top Right")',
    '("bottom_left", "Bottom Left")',
    '("bottom_right", "Bottom Right")',
)
for marker in corner_options + (
    '("square", "Square")',
    '("round", "Round")',
    'corner: usize = 0, "corner", "Position"',
    'round: bool = false, "shape", "Shape"',
    'names: usize = 0, "names", "Display Names"',
    'arrow_color: usize = 0, "arrow_color", "Arrow Color"',
):
    if marker not in core:
        missing.append(f"minimap option: {marker}")
    print(("PASS: " if marker in core else "FAIL: ") + f"minimap option -> {marker}")
for marker in (
    "scan_loaded_chunks(game, cut, settings,",
    "scan_portals(game, settings,",
    "PORTAL_KINDS",
    "wants_portal_scan(*key, revision, 5.0)",
    "if cut_y > top",
    "m::scan_block_is_filtered",
    "m::scan_block_color",
):
    if marker not in bridge:
        missing.append(f"scanner wiring: {marker}")
    print(("PASS: " if marker in bridge else "FAIL: ") + marker)

for marker in (
    "portal_scans: HashMap<(i32, i32), (u64, Instant)>",
    "portal_scans.clear()",
    "portal_scans\n            .retain(",
    "pub fn wants_portal_scan(",
    "pub fn mark_portal_scan(",
    "portal_scans.remember_empty_chunks",
):
    present = marker in core or (marker == "portal_scans.remember_empty_chunks" and "portal_scans_remember_empty_chunks" in core)
    if not present:
        missing.append(f"portal discovery: {marker}")
    print(("PASS: " if present else "FAIL: ") + f"portal discovery -> {marker}")

if 'always_map_caves: bool = true, "always_map_caves", "Always Map Height Layers"' not in core:
    missing.append("default height layers: fresh installs must map independent 16-block altitude bands")
    print("FAIL: default height layers -> independent altitude bands disabled on fresh installs")
else:
    print("PASS: default height layers -> independent altitude bands enabled on fresh installs")

if "Auto mode still selects the surface or current cave slice" not in (ROOT / "PORTING_STATUS.md").read_text(encoding="utf-8"):
    missing.append("cave-mode documentation: surface/underground selection behaviour is undocumented")

if missing:
    raise SystemExit("JourneyMap API-80 bridge settings are not wired: " + "; ".join(missing))
print("JourneyMap API-80 bridge settings checks passed.")
