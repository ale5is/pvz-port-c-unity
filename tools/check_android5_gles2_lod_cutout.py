#!/usr/bin/env python3
"""Check the generated GLES2 LOD cutout/retirement contract."""
import argparse
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("source", type=Path)
root = parser.parse_args().source.resolve()

files = {
    "runtime": root / "crates/horizon-client/src/android/gles2_egl.rs",
    "native_rs": root / "crates/horizon-android/gles2_native.rs",
    "native_h": root / "crates/horizon-android/gles2-native/gles2_terrain_renderer.h",
    "native_cpp": root / "crates/horizon-android/gles2-native/gles2_terrain_renderer.cpp",
    "bridge_h": root / "crates/horizon-android/gles2-native/horizon_gles2_bridge.h",
    "bridge_cpp": root / "crates/horizon-android/gles2-native/horizon_gles2_bridge.cpp",
    "backend": root / "crates/horizon-client/src/android/gles2_game_backend.rs",
}
for name, path in files.items():
    if not path.is_file():
        raise SystemExit(f"Missing generated {name} source: {path}")
text = {name: path.read_text(encoding="utf-8") for name, path in files.items()}


def require(name, fragments, label):
    missing = [fragment for fragment in fragments if fragment not in text[name]]
    if missing:
        raise SystemExit(f"{label} is incomplete in {name}: {missing}")


require("runtime", [
    "lod_cutout: std::collections::HashSet<(i32, i32)>",
    "lod_retiring_sections: std::collections::HashSet<[i32; 3]>",
    "fading_sections: std::collections::HashMap<[i32; 3], Instant>",
    "pending_lod_cutout: Option<Option<std::collections::HashSet<(i32, i32)>>>",
    "fn apply_pending_lod_cutout(&mut self, generation: WindowGeneration)",
    "self.pending_lods.is_empty()",
    "self.ensure_window_generation(generation)?;",
    "self.renderer.set_lod_cutout(&columns)",
    "fn expire_fading_sections(&mut self) -> Result<(), String>",
    "self.lod_cutout.contains(&(x, z))",
    "occlusion.remove_column(x, z);",
    "self.visible_section_keys.retain(|key| key[0] != x || key[2] != z);",
    "occlusion.set((key[0], key[1], key[2]), horizon_client_render::mesher::ALL_VISIBLE);",
    "self.renderer.set_section_lod_retiring(key, true)?;",
    "self.renderer.set_lod_cutout(&cutout)?;",
], "Runtime cutout/retirement state")
remove_column_start = text["runtime"].find("    pub(crate) fn remove_column(")
clear_sections_start = text["runtime"].find("    pub(crate) fn clear_sections(", remove_column_start)
if remove_column_start < 0 or clear_sections_start <= remove_column_start:
    raise SystemExit("Could not isolate Runtime column eviction for queue invalidation")
remove_column = text["runtime"][remove_column_start:clear_sections_start]
if remove_column.count("if next_revision != self.detail_revision {") != 1:
    raise SystemExit("Column eviction must invalidate LOD work only when the detail revision changes")
for marker in (
    "self.pending_lods.clear();",
    "self.pending_lod_bytes = 0;",
    "self.in_flight_lod_bytes = 0;",
    "self.in_flight_lod_operations = 0;",
):
    if remove_column.count(marker) != 1:
        raise SystemExit(f"Column eviction must reset exactly one queued/in-flight LOD counter: {marker}")

clear_lods_start = text["runtime"].find("    pub(crate) fn clear_lods(")
remove_column_start = text["runtime"].find("    pub(crate) fn remove_column(", clear_lods_start)
if clear_lods_start < 0 or remove_column_start <= clear_lods_start:
    raise SystemExit("Could not isolate Runtime LOD clearing for queue invalidation")
clear_lods = text["runtime"][clear_lods_start:remove_column_start]
for marker in (
    "self.pending_lods.clear();",
    "self.pending_lod_bytes = 0;",
    "self.in_flight_lod_bytes = 0;",
    "self.in_flight_lod_operations = 0;",
):
    if clear_lods.count(marker) != 1:
        raise SystemExit(f"LOD clearing must reset exactly one queued/in-flight counter: {marker}")
require("runtime", [
    "occlusion.clear();",
    "self.occlusion_update_valid = false;",
    "self.visible_section_keys.clear();",
    "self.apply_occlusion = false;",
], "Runtime cave-occlusion reset on section clear")
require("runtime", [
    "fn supports_cutout_columns(&self) -> bool { true }",
    "fn set_native_cutout_columns(",
    "self.pending_lod_cutout = Some(Some(columns.into_iter().collect()));",
], "Native LOD capability")
require("native_rs", [
    "fn pavo_gles2_set_lod_cutout(",
    "fn pavo_gles2_set_section_lod_retiring(",
    "fn pavo_gles2_remove_section(",
    "pub(crate) fn set_lod_cutout(&mut self, columns: &[(i32, i32)])",
    "pub(crate) fn set_section_lod_retiring(&mut self, key: [i32; 3], retiring: bool)",
    "pub(crate) fn remove_section(&mut self, key: [i32; 3])",
    "let handle = self.check_owner()?;",
], "Native FFI owner-thread wrappers")
require("native_h", [
    "bool set_lod_cutout(const std::int32_t* columns, std::size_t count);",
    "bool set_section_lod_retiring(const std::int32_t key[3], bool retiring);",
    "std::set<std::pair<std::int32_t, std::int32_t>> lod_cutout_;",
], "Native renderer contract")
require("native_cpp", [
    "bool Gles2TerrainRenderer::set_lod_cutout(",
    "if (!check_owner_thread(\"set_lod_cutout\")) return false;",
    "bool Gles2TerrainRenderer::set_section_lod_retiring(",
    "if (!check_owner_thread(\"set_section_lod_retiring\")) return false;",
    "if (lod_cutout_.find({entry.first[0], entry.first[2]}) != lod_cutout_.end()) continue;",
    "it->second.lod_shown_at = Gles2LodFade::Clock::now();",
    "Gles2LodFade::fade_out(entry.second.lod_dying_at, 0u, lod_now)",
    "Gles2LodFade::fade_in(entry.second.lod_shown_at, 0u, lod_now)",
], "Native cutout visibility and section fade")
require("bridge_h", [
    "pavo_gles2_set_lod_cutout(",
    "pavo_gles2_set_section_lod_retiring(",
], "C ABI declarations")
require("bridge_cpp", [
    "pavo_gles2_set_lod_cutout(",
    "pavo_gles2_set_section_lod_retiring(",
    "pavo_gles2_remove_section(",
    "handle->renderer.set_lod_cutout(columns, count)",
    "handle->renderer.set_section_lod_retiring(key, retiring != 0)",
    "handle->renderer.remove_section(key)",
], "C ABI forwarding")

for name, signature in [
    ("native_rs", "pub(crate) fn set_lod_cutout("),
    ("native_rs", "pub(crate) fn set_section_lod_retiring("),
    ("native_rs", "pub(crate) fn remove_section("),
    ("bridge_cpp", 'extern "C" int pavo_gles2_set_lod_cutout('),
    ("bridge_cpp", 'extern "C" int pavo_gles2_set_section_lod_retiring('),
    ("bridge_cpp", 'extern "C" void pavo_gles2_remove_section('),
    ("native_cpp", "bool Gles2TerrainRenderer::set_lod_cutout("),
    ("native_cpp", "bool Gles2TerrainRenderer::set_section_lod_retiring("),
    ("native_h", "bool set_lod_cutout("),
    ("native_h", "bool set_section_lod_retiring("),
    ("native_h", "std::set<std::pair<std::int32_t, std::int32_t>> lod_cutout_;"),
    ("bridge_h", "int pavo_gles2_set_lod_cutout("),
    ("bridge_h", "int pavo_gles2_set_section_lod_retiring("),
    ("bridge_h", "void pavo_gles2_remove_section("),
    ("native_rs", "fn pavo_gles2_set_lod_cutout("),
    ("native_rs", "fn pavo_gles2_set_section_lod_retiring("),
    ("native_rs", "fn pavo_gles2_remove_section("),
]:
    if text[name].count(signature) != 1:
        raise SystemExit(f"Expected exactly one {signature} in {name}")

queue_start = text["backend"].find("impl GameRendererBackend for Gles2GameBackend {")
queue_end = text["backend"].find("\n#[cfg(target_os = \"android\")]\nimpl horizon_render_api::TerrainStreamBackend", queue_start)
if queue_start < 0:
    raise SystemExit("Could not locate Gles2GameBackend GameRendererBackend impl")
if queue_end < 0:
    queue_end = len(text["backend"])
queue = text["backend"][queue_start:queue_end]
if queue.count("fn queue_lods(") != 1 or "self.queue_native_lods(meshes, removed, cutout)" not in queue:
    raise SystemExit("GLES2 GameRendererBackend must override queue_lods through its native queue helper")
helper_start = text["backend"].find("fn queue_native_lods(")
helper = text["backend"][helper_start:]
cutout_call = "NativeLodStreamBackend::set_native_cutout_columns("
if helper_start < 0 or helper.count(cutout_call) != 1:
    raise SystemExit("GLES2 native queue helper must stage exactly one cutout update")
if helper.find(cutout_call) < helper.find("queue_native_lod_removal("):
    raise SystemExit("GLES2 publishes cutout before all replacement mesh/removal operations are admitted")
if "return Err(GameLodQueueFailure" not in helper:
    raise SystemExit("GLES2 queue helper lost rejected-mesh ownership reporting")

print("Android 5 GLES2 native LOD cutout/retirement contract: OK")
