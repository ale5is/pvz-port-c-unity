#!/usr/bin/env python3
"""Migrate WGPU LOD cutout-column residency to the GLES2 Runtime."""
import argparse
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("source", type=Path)
root = parser.parse_args().source.resolve()

paths = {
    "runtime": root / "crates/horizon-client/src/android/gles2_egl.rs",
    "native_rs": root / "crates/horizon-android/gles2_native.rs",
    "native_h": root / "crates/horizon-android/gles2-native/gles2_terrain_renderer.h",
    "native_cpp": root / "crates/horizon-android/gles2-native/gles2_terrain_renderer.cpp",
    "bridge_h": root / "crates/horizon-android/gles2-native/horizon_gles2_bridge.h",
    "bridge_cpp": root / "crates/horizon-android/gles2-native/horizon_gles2_bridge.cpp",
    "backend": root / "crates/horizon-client/src/android/gles2_game_backend.rs",
}
for name, path in paths.items():
    if not path.is_file():
        raise SystemExit(f"Missing {name} source for GLES2 LOD cutout migration: {path}")

sources = {name: path.read_text(encoding="utf-8") for name, path in paths.items()}


def keep_first_function(name, signature):
    """Repair duplicate function insertions from an early non-idempotent draft."""
    source = sources[name]
    first = source.find(signature)
    if first < 0:
        return
    while True:
        duplicate = source.find(signature, first + len(signature))
        if duplicate < 0:
            break
        opening = source.find("{", duplicate + len(signature) - 1)
        if opening < 0:
            raise SystemExit(f"Could not isolate duplicate {signature.strip()} in {name}")
        depth = 0
        closing = -1
        for index in range(opening, len(source)):
            if source[index] == "{":
                depth += 1
            elif source[index] == "}":
                depth -= 1
                if depth == 0:
                    closing = index + 1
                    break
        if closing < 0:
            raise SystemExit(f"Could not find function end for duplicate {signature.strip()} in {name}")
        while closing < len(source) and source[closing] == "\n":
            closing += 1
        source = source[:duplicate] + source[closing:]
    sources[name] = source


def keep_first_line(name, line):
    source_lines = sources[name].splitlines(keepends=True)
    seen = False
    result = []
    for source_line in source_lines:
        if source_line == line:
            if seen:
                continue
            seen = True
        result.append(source_line)
    sources[name] = "".join(result)


for declaration in (
    "#include <set>\n",
    "    bool set_lod_cutout(const std::int32_t* columns, std::size_t count);\n",
    "    bool set_section_lod_retiring(const std::int32_t key[3], bool retiring);\n",
    "    std::set<std::pair<std::int32_t, std::int32_t>> lod_cutout_;\n",
):
    keep_first_line("native_h", declaration)
for declaration in (
    "void pavo_gles2_remove_section(PavoGles2Handle* handle, const std::int32_t key[3]);\n",
    "int pavo_gles2_set_lod_cutout(PavoGles2Handle* handle, const std::int32_t* columns, std::size_t count);\n",
    "int pavo_gles2_set_section_lod_retiring(PavoGles2Handle* handle, const std::int32_t key[3], int retiring);\n",
):
    keep_first_line("bridge_h", declaration)
for declaration in (
    "    fn pavo_gles2_remove_section(handle: *mut c_void, key: *const i32);\n",
    "    fn pavo_gles2_set_lod_cutout(handle: *mut c_void, columns: *const i32, count: usize) -> i32;\n",
    "    fn pavo_gles2_set_section_lod_retiring(handle: *mut c_void, key: *const i32, retiring: i32) -> i32;\n",
):
    keep_first_line("native_rs", declaration)



keep_first_function(
    "native_cpp",
    "bool Gles2TerrainRenderer::set_lod_cutout(const std::int32_t* columns, std::size_t count) {\n",
)
keep_first_function(
    "native_cpp",
    "bool Gles2TerrainRenderer::set_section_lod_retiring(const std::int32_t key[3], bool retiring) {\n",
)
keep_first_function(
    "native_rs",
    "    pub(crate) fn set_lod_cutout(&mut self, columns: &[(i32, i32)]) -> Result<(), String> {\n",
)
keep_first_function(
    "native_rs",
    "    pub(crate) fn set_section_lod_retiring(&mut self, key: [i32; 3], retiring: bool) -> Result<(), String> {\n",
)
keep_first_function(
    "native_rs",
    "    pub(crate) fn remove_section(&mut self, key: [i32; 3]) -> Result<(), String> {\n",
)
keep_first_function(
    "bridge_cpp",
    "extern \"C\" int pavo_gles2_set_lod_cutout(PavoGles2Handle* handle, const std::int32_t* columns, std::size_t count) {\n",
)
keep_first_function(
    "bridge_cpp",
    "extern \"C\" int pavo_gles2_set_section_lod_retiring(PavoGles2Handle* handle, const std::int32_t key[3], int retiring) {\n",
)
keep_first_function(
    "bridge_cpp",
    "extern \"C\" void pavo_gles2_remove_section(PavoGles2Handle* handle, const std::int32_t key[3]) {\n",
)


def replace_once(name, old, new, label):
    source = sources[name]
    if new in source:
        return
    if old in source:
        if source.count(old) != 1:
            raise SystemExit(f"Expected one {label} anchor in {name}")
        sources[name] = source.replace(old, new, 1)
    elif new not in source:
        raise SystemExit(f"Could not locate {label} anchor in {name}")


def rust_section_visibility_ffi_ready(source):
    start = source.find("fn pavo_gles2_draw_sections(")
    end = source.find(") -> i32;", start)
    if start < 0 or end < 0:
        return False
    signature = source[start:end]
    markers = (
        "handle: *mut c_void", "mvp: *const f32", "camera: *const f64",
        "fog_color: *const f32", "fog_range: *const f32", "max_section_distance: f32",
        "chunk_fade_ms: u64", "world_min_y: i32",
        "visible_keys: *const [i32; 3]", "visible_key_count: usize",
        "apply_visibility: i32", "draw_solid: i32", "draw_translucent: i32",
    )
    positions = [signature.find(marker) for marker in markers]
    return all(position >= 0 for position in positions) and positions == sorted(positions)


def rust_section_visibility_wrapper_ready(source):
    start = source.find("pub(crate) fn draw_sections(")
    if start < 0:
        return False
    end = source.find("\n    pub(crate) fn ", start + 1)
    wrapper = source[start:end] if end > start else source[start:]
    markers = (
        "&mut self, mvp: &[f32; 16], camera: &[f64; 3]",
        "fog_color: &[f32; 4]", "fog_range: &[f32; 4]",
        "max_section_distance: f32", "chunk_fade_ms: u64",
        "world_min_y: i32", "visible_keys: &[[i32; 3]]", "apply_visibility: bool",
        "let visible_keys_ptr = if visible_keys.is_empty()", "world_min_y,",
        "visible_keys_ptr, visible_keys.len()", "i32::from(apply_visibility)",
    )
    positions = [wrapper.find(marker) for marker in markers]
    return all(position >= 0 for position in positions) and positions == sorted(positions)


# The Rust FFI must mirror the C++ draw signature exactly. Frame visibility is
# precomputed on the EGL owner thread and passed as a sorted borrowed slice.
if not rust_section_visibility_ffi_ready(sources["native_rs"]):
    replace_once(
        "native_rs",
        """    fn pavo_gles2_draw_sections(
        handle: *mut c_void, mvp: *const f32, camera: *const f64,
        fog_color: *const f32, fog_range: *const f32, max_section_distance: f32,
        chunk_fade_ms: u64,
        draw_solid: i32, draw_translucent: i32,
    ) -> i32;""",
        """    fn pavo_gles2_draw_sections(
        handle: *mut c_void, mvp: *const f32, camera: *const f64,
        fog_color: *const f32, fog_range: *const f32, max_section_distance: f32,
        chunk_fade_ms: u64, world_min_y: i32,
        visible_keys: *const [i32; 3], visible_key_count: usize, apply_visibility: i32,
        draw_solid: i32, draw_translucent: i32,
    ) -> i32;""",
        "native Rust FFI section-visibility descriptor",
    )

if not rust_section_visibility_wrapper_ready(sources["native_rs"]):
    replace_once(
        "native_rs",
        """    pub(crate) fn draw_sections(
        &mut self, mvp: &[f32; 16], camera: &[f64; 3],
        fog_color: &[f32; 4], fog_range: &[f32; 4], max_section_distance: f32,
        chunk_fade_ms: u64,
        draw_solid: bool, draw_translucent: bool,
    ) -> Result<(), String> {
        let handle = self.check_owner()?;
        let ok = unsafe {
            pavo_gles2_draw_sections(
                handle, mvp.as_ptr(), camera.as_ptr(), fog_color.as_ptr(),
                fog_range.as_ptr(), max_section_distance, chunk_fade_ms,
                i32::from(draw_solid),
                i32::from(draw_translucent),
            )
        };""",
        """    pub(crate) fn draw_sections(
        &mut self, mvp: &[f32; 16], camera: &[f64; 3],
        fog_color: &[f32; 4], fog_range: &[f32; 4], max_section_distance: f32,
        chunk_fade_ms: u64, world_min_y: i32,
        visible_keys: &[[i32; 3]], apply_visibility: bool,
        draw_solid: bool, draw_translucent: bool,
    ) -> Result<(), String> {
        let handle = self.check_owner()?;
        let ok = unsafe {
            pavo_gles2_draw_sections(
                handle, mvp.as_ptr(), camera.as_ptr(), fog_color.as_ptr(),
                fog_range.as_ptr(), max_section_distance, chunk_fade_ms, world_min_y,
                visible_keys.as_ptr(), visible_keys.len(), i32::from(apply_visibility),
                i32::from(draw_solid),
                i32::from(draw_translucent),
            )
        };""",
        "native Rust FFI cave-visibility handoff",
    )

# Native renderer state: active cutout columns hide full-detail sections. A
# retained section is dither-faded only after its column leaves the cutout.
if "#include <set>" not in sources["native_h"]:
    replace_once("native_h", "#include <map>\n", "#include <map>\n#include <set>\n", "native set include")
if "bool set_lod_cutout(" not in sources["native_h"]:
    replace_once(
        "native_h",
        "    void remove_column(std::int32_t section_x, std::int32_t section_z);\n",
        "    void remove_column(std::int32_t section_x, std::int32_t section_z);\n"
        "    bool set_lod_cutout(const std::int32_t* columns, std::size_t count);\n"
        "    bool set_section_lod_retiring(const std::int32_t key[3], bool retiring);\n",
        "native cutout methods",
    )
if "lod_cutout_;" not in sources["native_h"]:
    replace_once(
        "native_h",
        "    std::map<std::array<std::int32_t, 3>, SectionBuffers> lods_;\n",
        "    std::map<std::array<std::int32_t, 3>, SectionBuffers> lods_;\n"
        "    std::set<std::pair<std::int32_t, std::int32_t>> lod_cutout_;\n",
        "native cutout state",
    )
replace_once(
    "native_cpp",
    "void Gles2TerrainRenderer::clear_sections() {\n"
    "    if (!check_owner_thread(\"clear_sections\")) return;\n",
    "void Gles2TerrainRenderer::clear_sections() {\n"
    "    if (!check_owner_thread(\"clear_sections\")) return;\n"
    "    lod_cutout_.clear();\n",
    "clear section cutout reset",
)
if "bool Gles2TerrainRenderer::set_lod_cutout(" not in sources["native_cpp"]:
    replace_once(
        "native_cpp",
        "void Gles2TerrainRenderer::remove_column(std::int32_t section_x, std::int32_t section_z) {\n",
    "bool Gles2TerrainRenderer::set_lod_cutout(const std::int32_t* columns, std::size_t count) {\n"
    "    if (!check_owner_thread(\"set_lod_cutout\")) return false;\n"
    "    if (count && !columns) {\n"
    "        std::snprintf(error_, sizeof(error_), \"LOD cutout columns require x/z pairs\");\n"
    "        return false;\n"
    "    }\n"
    "    std::set<std::pair<std::int32_t, std::int32_t>> replacement;\n"
    "    try {\n"
    "        for (std::size_t i = 0; i < count; ++i) replacement.emplace(columns[i * 2], columns[i * 2 + 1]);\n"
    "    } catch (const std::bad_alloc&) {\n"
    "        std::snprintf(error_, sizeof(error_), \"Not enough memory to retain LOD cutout columns\");\n"
    "        return false;\n"
    "    } catch (const std::length_error&) {\n"
    "        std::snprintf(error_, sizeof(error_), \"LOD cutout column set exceeds its allocation limit\");\n"
    "        return false;\n"
    "    }\n"
    "    lod_cutout_.swap(replacement);\n"
    "    error_[0] = '\\0';\n"
    "    return true;\n"
    "}\n\n"
    "bool Gles2TerrainRenderer::set_section_lod_retiring(const std::int32_t key[3], bool retiring) {\n"
    "    if (!check_owner_thread(\"set_section_lod_retiring\")) return false;\n"
    "    if (!key) {\n"
    "        std::snprintf(error_, sizeof(error_), \"Retiring section key is required\");\n"
    "        return false;\n"
    "    }\n"
    "    const std::array<std::int32_t, 3> section_key{{key[0], key[1], key[2]}};\n"
    "    const auto it = sections_.find(section_key);\n"
    "    if (it == sections_.end()) {\n"
    "        std::snprintf(error_, sizeof(error_), \"Cannot retire a nonresident GLES2 section\");\n"
    "        return false;\n"
    "    }\n"
    "    if (retiring) {\n"
    "        it->second.lod_dying = true;\n"
    "        it->second.lod_dying_at = Gles2LodFade::Clock::now();\n"
    "    } else {\n"
    "        it->second.lod_dying = false;\n"
    "        it->second.lod_dying_at = Gles2LodFade::TimePoint{};\n"
    "        it->second.lod_shown_at = Gles2LodFade::Clock::now();\n"
    "    }\n"
    "    error_[0] = '\\0';\n"
    "    return true;\n"
    "}\n\n"
    "void Gles2TerrainRenderer::remove_column(std::int32_t section_x, std::int32_t section_z) {\n",
        "native cutout methods implementation",
    )
replace_once(
    "native_cpp",
    "    it->second.lod_dying = retiring;\n"
    "    it->second.lod_dying_at = retiring ? Gles2LodFade::Clock::now() : Gles2LodFade::TimePoint{};\n",
    "    if (retiring) {\n"
    "        it->second.lod_dying = true;\n"
    "        it->second.lod_dying_at = Gles2LodFade::Clock::now();\n"
    "    } else {\n"
    "        it->second.lod_dying = false;\n"
    "        it->second.lod_dying_at = Gles2LodFade::TimePoint{};\n"
    "        it->second.lod_shown_at = Gles2LodFade::Clock::now();\n"
    "    }\n",
    "near-section fade-in state",
)
native_cpp = sources["native_cpp"]
cutout_gate = "        if (lod_cutout_.find({entry.first[0], entry.first[2]}) != lod_cutout_.end()) continue;\n"
if native_cpp.count(cutout_gate) == 0:
    loop_anchor = "    for (const auto& entry : sections_) {\n"
    visibility_gate = "        if (!section_is_visible(entry.first)) continue;\n"
    if native_cpp.count(loop_anchor) != 1:
        raise SystemExit("Could not uniquely locate full-detail section loop for LOD cutout")
    loop_start = native_cpp.index(loop_anchor)
    visibility_at = native_cpp.find(visibility_gate, loop_start)
    if visibility_at < 0:
        comment = "        // Keep world coordinates in double until after subtracting the f64 Frame camera.\n"
        if native_cpp.count(comment) != 1:
            raise SystemExit("Could not locate full-detail section visibility/camera anchor")
        native_cpp = native_cpp.replace(comment, cutout_gate + comment, 1)
    else:
        insert_at = visibility_at + len(visibility_gate)
        native_cpp = native_cpp[:insert_at] + cutout_gate + native_cpp[insert_at:]
    sources["native_cpp"] = native_cpp
elif native_cpp.count(cutout_gate) != 1:
    raise SystemExit("Duplicate LOD cutout visibility gate in native renderer")
native_cpp = sources["native_cpp"]
near_fade_old = (
    "        const std::uint32_t fade_code = entry.second.lod_dying\n"
    "            ? Gles2LodFade::fade_out(entry.second.lod_dying_at, 0u, lod_now) : 0u;\n"
    "        visible.push_back({distance_squared, &entry.second,\n"
    "                           {relative_origin[0], relative_origin[1], relative_origin[2]},\n"
    "                           entry.first, fade_code, 0u, visibility, false});\n"
)
near_fade_new = (
    "        const std::uint32_t fade_code = entry.second.lod_dying\n"
    "            ? Gles2LodFade::fade_out(entry.second.lod_dying_at, 0u, lod_now)\n"
    "            : (entry.second.lod_shown_at != Gles2LodFade::TimePoint{}\n"
    "                ? Gles2LodFade::fade_in(entry.second.lod_shown_at, 0u, lod_now) : 0u);\n"
    "        visible.push_back({distance_squared, &entry.second,\n"
    "                           {relative_origin[0], relative_origin[1], relative_origin[2]},\n"
    "                           entry.first, fade_code, 0u, visibility, false});\n"
)
near_fade_original = (
    "        visible.push_back({distance_squared, &entry.second,\n"
    "                           {relative_origin[0], relative_origin[1], relative_origin[2]},\n"
    "                           entry.first, 0u, 0u, visibility, false});\n"
)
if near_fade_new not in native_cpp:
    if near_fade_old in native_cpp:
        replace_once("native_cpp", near_fade_old, near_fade_new, "near-section fade-in/fade-out transition")
    elif near_fade_original in native_cpp:
        replace_once("native_cpp", near_fade_original, near_fade_new, "near-section fade-in/fade-out transition")
    else:
        raise SystemExit("Could not locate near-section fade transition in native_cpp")
native_cpp = sources["native_cpp"]
if near_fade_new not in native_cpp:
    raise SystemExit("Native near sections do not preserve both Horizon fade-in and fade-out states")

# C ABI bridge.
if "int pavo_gles2_set_lod_cutout(" not in sources["bridge_h"]:
    replace_once(
        "bridge_h",
        "void pavo_gles2_remove_column(PavoGles2Handle* handle, std::int32_t x, std::int32_t z);\n",
        "void pavo_gles2_remove_column(PavoGles2Handle* handle, std::int32_t x, std::int32_t z);\n"
        "void pavo_gles2_remove_section(PavoGles2Handle* handle, const std::int32_t key[3]);\n"
        "int pavo_gles2_set_lod_cutout(PavoGles2Handle* handle, const std::int32_t* columns, std::size_t count);\n"
        "int pavo_gles2_set_section_lod_retiring(PavoGles2Handle* handle, const std::int32_t key[3], int retiring);\n",
        "bridge cutout declarations",
    )
bridge_cutout_functions = (
    "extern \"C\" int pavo_gles2_set_lod_cutout(PavoGles2Handle* handle, const std::int32_t* columns, std::size_t count) {\n"
    "    if (!handle || !handle->initialized || (count && !columns)) {\n"
    "        set_error(handle, \"Invalid GLES2 LOD cutout update\");\n"
    "        return 0;\n"
    "    }\n"
    "    if (!handle->renderer.set_lod_cutout(columns, count)) {\n"
    "        set_error(handle, handle->renderer.last_error());\n"
    "        return 0;\n"
    "    }\n"
    "    handle->error.clear();\n"
    "    return 1;\n"
    "}\n\n"
    "extern \"C\" int pavo_gles2_set_section_lod_retiring(PavoGles2Handle* handle, const std::int32_t key[3], int retiring) {\n"
    "    if (!handle || !handle->initialized || !key) {\n"
    "        set_error(handle, \"Invalid GLES2 retiring section update\");\n"
    "        return 0;\n"
    "    }\n"
    "    if (!handle->renderer.set_section_lod_retiring(key, retiring != 0)) {\n"
    "        set_error(handle, handle->renderer.last_error());\n"
    "        return 0;\n"
    "    }\n"
    "    handle->error.clear();\n"
    "    return 1;\n"
    "}\n\n"
    "extern \"C\" void pavo_gles2_remove_section(PavoGles2Handle* handle, const std::int32_t key[3]) {\n"
    "    if (!handle || !handle->initialized || !key) return;\n"
    "    handle->renderer.remove_section(key);\n"
    "}\n\n"
)
bridge_cpp = sources["bridge_cpp"]
if "extern \"C\" int pavo_gles2_set_lod_cutout(" not in bridge_cpp:
    replace_once(
        "bridge_cpp",
        "extern \"C\" void pavo_gles2_remove_column(PavoGles2Handle* handle, std::int32_t x, std::int32_t z) {\n",
        bridge_cutout_functions + "extern \"C\" void pavo_gles2_remove_column(PavoGles2Handle* handle, std::int32_t x, std::int32_t z) {\n",
        "bridge cutout implementation",
    )
else:
    if "extern \"C\" int pavo_gles2_set_section_lod_retiring(" not in bridge_cpp:
        replace_once(
            "bridge_cpp",
            "extern \"C\" void pavo_gles2_remove_column(PavoGles2Handle* handle, std::int32_t x, std::int32_t z) {\n",
            "extern \"C\" int pavo_gles2_set_section_lod_retiring(PavoGles2Handle* handle, const std::int32_t key[3], int retiring) {\n"
            "    if (!handle || !handle->initialized || !key) {\n"
            "        set_error(handle, \"Invalid GLES2 retiring section update\");\n"
            "        return 0;\n"
            "    }\n"
            "    if (!handle->renderer.set_section_lod_retiring(key, retiring != 0)) {\n"
            "        set_error(handle, handle->renderer.last_error());\n"
            "        return 0;\n"
            "    }\n"
            "    handle->error.clear();\n"
            "    return 1;\n"
            "}\n\n"
            "extern \"C\" void pavo_gles2_remove_column(PavoGles2Handle* handle, std::int32_t x, std::int32_t z) {\n",
            "bridge retiring-section function",
        )
    if "extern \"C\" void pavo_gles2_remove_section(" not in sources["bridge_cpp"]:
        replace_once(
            "bridge_cpp",
            "extern \"C\" void pavo_gles2_remove_column(PavoGles2Handle* handle, std::int32_t x, std::int32_t z) {\n",
            "extern \"C\" void pavo_gles2_remove_section(PavoGles2Handle* handle, const std::int32_t key[3]) {\n"
            "    if (!handle || !handle->initialized || !key) return;\n"
            "    handle->renderer.remove_section(key);\n"
            "}\n\n"
            "extern \"C\" void pavo_gles2_remove_column(PavoGles2Handle* handle, std::int32_t x, std::int32_t z) {\n",
            "bridge section-removal function",
        )

# Rust FFI declarations and owner-thread wrappers.
if "fn pavo_gles2_set_lod_cutout(" not in sources["native_rs"]:
    replace_once(
        "native_rs",
        "    fn pavo_gles2_remove_column(handle: *mut c_void, x: i32, z: i32);\n",
        "    fn pavo_gles2_remove_column(handle: *mut c_void, x: i32, z: i32);\n"
        "    fn pavo_gles2_remove_section(handle: *mut c_void, key: *const i32);\n"
        "    fn pavo_gles2_set_lod_cutout(handle: *mut c_void, columns: *const i32, count: usize) -> i32;\n"
        "    fn pavo_gles2_set_section_lod_retiring(handle: *mut c_void, key: *const i32, retiring: i32) -> i32;\n",
        "Rust cutout FFI declarations",
    )
native_wrapper_functions = (
    "    pub(crate) fn set_lod_cutout(&mut self, columns: &[(i32, i32)]) -> Result<(), String> {\n"
    "        let handle = self.check_owner()?;\n"
    "        let mut packed = Vec::with_capacity(columns.len().checked_mul(2).ok_or_else(|| \"LOD cutout pair count overflow\".to_owned())?);\n"
    "        for &(x, z) in columns { packed.extend_from_slice(&[x, z]); }\n"
    "        let ok = unsafe { pavo_gles2_set_lod_cutout(handle, packed.as_ptr(), columns.len()) };\n"
    "        if ok == 1 { Ok(()) } else { Err(self.native_error()) }\n"
    "    }\n\n"
    "    pub(crate) fn set_section_lod_retiring(&mut self, key: [i32; 3], retiring: bool) -> Result<(), String> {\n"
    "        let handle = self.check_owner()?;\n"
    "        let ok = unsafe { pavo_gles2_set_section_lod_retiring(handle, key.as_ptr(), i32::from(retiring)) };\n"
    "        if ok == 1 { Ok(()) } else { Err(self.native_error()) }\n"
    "    }\n\n"
    "    pub(crate) fn remove_section(&mut self, key: [i32; 3]) -> Result<(), String> {\n"
    "        let handle = self.check_owner()?;\n"
    "        unsafe { pavo_gles2_remove_section(handle, key.as_ptr()) };\n"
    "        Ok(())\n"
    "    }\n\n"
)
native_rs = sources["native_rs"]
if "pub(crate) fn set_lod_cutout(&mut self, columns: &[(i32, i32)])" not in native_rs:
    replace_once(
        "native_rs",
        "    pub(crate) fn remove_column(&mut self, x: i32, z: i32) -> Result<(), String> {\n",
        native_wrapper_functions + "    pub(crate) fn remove_column(&mut self, x: i32, z: i32) -> Result<(), String> {\n",
        "Rust owner-thread cutout wrappers",
    )
else:
    if "pub(crate) fn set_section_lod_retiring(" not in native_rs:
        raise SystemExit("Runtime cutout wrapper exists without section-retirement wrapper")
    if "pub(crate) fn remove_section(&mut self, key: [i32; 3])" not in native_rs:
        replace_once(
            "native_rs",
            "    pub(crate) fn remove_column(&mut self, x: i32, z: i32) -> Result<(), String> {\n",
            "    pub(crate) fn remove_section(&mut self, key: [i32; 3]) -> Result<(), String> {\n"
            "        let handle = self.check_owner()?;\n"
            "        unsafe { pavo_gles2_remove_section(handle, key.as_ptr()) };\n"
            "        Ok(())\n"
            "    }\n\n"
            "    pub(crate) fn remove_column(&mut self, x: i32, z: i32) -> Result<(), String> {\n",
            "Rust section-removal wrapper",
        )

# Runtime state and lifecycle.
replace_once(
    "runtime",
    "    retiring_lods: std::collections::HashMap<[i32; 3], (CachedLod, Instant)>,\n",
    "    retiring_lods: std::collections::HashMap<[i32; 3], (CachedLod, Instant)>,\n"
    "    /// Active full-detail columns omitted from far-terrain tiles.\n"
    "    lod_cutout: std::collections::HashSet<(i32, i32)>,\n"
    "    /// Unloaded section meshes retained until their LOD cutout is withdrawn.\n"
    "    lod_retiring_sections: std::collections::HashSet<[i32; 3]>,\n"
    "    /// Sections released from cutout and fading out for the upstream 600 ms interval.\n"
    "    fading_sections: std::collections::HashMap<[i32; 3], Instant>,\n"
    "    /// Cutout is committed only after the queued replacement LOD batch drains.\n"
    "    pending_lod_cutout: Option<Option<std::collections::HashSet<(i32, i32)>>>,\n",
    "Runtime cutout state",
)
replace_once(
    "runtime",
    "            retiring_lods: std::collections::HashMap::new(),\n",
    "            retiring_lods: std::collections::HashMap::new(),\n"
    "            lod_cutout: std::collections::HashSet::new(),\n"
    "            lod_retiring_sections: std::collections::HashSet::new(),\n"
    "            fading_sections: std::collections::HashMap::new(),\n"
    "            pending_lod_cutout: None,\n",
    "Runtime cutout initialization",
)

# The WGPU-facing Game trait uses the common LodStreamBackend API. The native
# adapter owns the stricter queue admission contract so rejected meshes remain
# with Game and the cutout is staged only after every upload/removal is admitted.
backend = sources["backend"]
if "fn queue_native_lods(" not in backend:
    helper = '''\n#[cfg(target_os = "android")]\nimpl Gles2GameBackend {\n    fn queue_native_lods(\n        &mut self,\n        meshes: Vec<(horizon_render_api::LodTileKey, horizon_client::mesher::SectionMesh)>,\n        removed: Vec<horizon_render_api::LodTileKey>,\n        cutout: Option<Vec<(i32, i32)>>,\n    ) -> std::result::Result<(), GameLodQueueFailure> {\n        let generation = self.runtime.window_generation();\n        if !horizon_render_api::NativeLodStreamBackend::supports_cutout_columns(&self.runtime) {\n            return Err(GameLodQueueFailure {\n                error: horizon_render_api::RenderBackendError::new(\n                    "Native LOD backend must preserve cutout-column residency",\n                ),\n                meshes,\n                removed,\n                cutout,\n            });\n        }\n        let revision = horizon_render_api::NativeTerrainStreamBackend::native_lod_detail_revision(&self.runtime);\n        let mut pending_meshes = meshes.into_iter();\n        while let Some((tile, mesh)) = pending_meshes.next() {\n            let key = (tile.x, tile.z, i32::from(tile.level));\n            if let Err((error, rejected_mesh)) = horizon_render_api::NativeLodStreamBackend::queue_native_lod(\n                &mut self.runtime, generation, revision, key, mesh,\n            ) {\n                let mut remaining = vec![(tile, rejected_mesh)];\n                remaining.extend(pending_meshes);\n                return Err(GameLodQueueFailure { error, meshes: remaining, removed, cutout });\n            }\n        }\n        let mut pending_removals = removed.into_iter();\n        while let Some(tile) = pending_removals.next() {\n            if let Err(error) = horizon_render_api::NativeLodStreamBackend::queue_native_lod_removal(\n                &mut self.runtime, generation, (tile.x, tile.z, i32::from(tile.level)),\n            ) {\n                return Err(GameLodQueueFailure {\n                    error,\n                    meshes: Vec::new(),\n                    removed: std::iter::once(tile).chain(pending_removals).collect(),\n                    cutout,\n                });\n            }\n        }\n        if let Err(error) = horizon_render_api::NativeLodStreamBackend::set_native_cutout_columns(\n            &mut self.runtime, generation, cutout.clone(),\n        ) {\n            return Err(GameLodQueueFailure { error, meshes: Vec::new(), removed: Vec::new(), cutout });\n        }\n        Ok(())\n    }\n}\n'''
    backend += helper
queue_impl = "impl GameRendererBackend for Gles2GameBackend {"
queue_method = '''    fn queue_lods(\n        &mut self,\n        meshes: Vec<(horizon_render_api::LodTileKey, horizon_client::mesher::SectionMesh)>,\n        removed: Vec<horizon_render_api::LodTileKey>,\n        cutout: Option<Vec<(i32, i32)>>,\n    ) -> std::result::Result<(), GameLodQueueFailure> {\n        self.queue_native_lods(meshes, removed, cutout)\n    }\n\n'''
if backend.count(queue_impl) != 1:
    raise SystemExit("Could not locate Gles2GameBackend GameRendererBackend impl")
impl_start = backend.find(queue_impl)
next_impl = backend.find("\n#[cfg(target_os = \"android\")]\nimpl horizon_render_api::TerrainStreamBackend", impl_start)
if next_impl < 0:
    # Some intermediate generated trees expose only the GameRendererBackend
    # implementation. In that shape it is the final item in the adapter file.
    next_impl = len(backend)
game_impl = backend[impl_start:next_impl]
if "fn queue_lods(" not in game_impl:
    upload_anchor = "    fn upload_lods(\n"
    if game_impl.count(upload_anchor) != 1:
        raise SystemExit("Could not locate Gles2GameBackend upload_lods insertion point")
    game_impl = game_impl.replace(upload_anchor, queue_method + upload_anchor, 1)
    backend = backend[:impl_start] + game_impl + backend[next_impl:]
elif "self.queue_native_lods(meshes, removed, cutout)" not in game_impl:
    raise SystemExit("Existing GLES2 GameRendererBackend queue_lods must delegate to queue_native_lods")
# Older generated sources already contain both methods but used the
# horizon_client::Result alias, whose single generic parameter cannot express
# GameLodQueueFailure. Normalize those existing definitions as well as new ones.
backend = backend.replace(
    "-> Result<(), GameLodQueueFailure>",
    "-> std::result::Result<(), GameLodQueueFailure>",
)
sources["backend"] = backend
# Runtime cutout state transitions and section retirement helpers.
method_anchor = "    pub(crate) fn window_generation(&self) -> WindowGeneration {\n"
methods = '''    fn apply_pending_lod_cutout(&mut self, generation: WindowGeneration) -> Result<(), String> {
        self.ensure_window_generation(generation)?;
        self.ensure_surface_attached()?;
        self.ensure_context_current()?;
        let Some(next) = self.pending_lod_cutout.take() else { return Ok(()); };
        let next = next.unwrap_or_default();
        let columns: Vec<_> = next.iter().copied().collect();
        if let Err(error) = self.renderer.set_lod_cutout(&columns) {
            self.pending_lod_cutout = Some(Some(next));
            return Err(error);
        }
        let release: Vec<_> = self.lod_retiring_sections.iter()
            .filter(|key| !next.contains(&(key[0], key[2])))
            .copied().collect();
        let mut immediate_bytes = 0usize;
        let has_lods = !self.cached_lods.is_empty() || !self.retiring_lods.is_empty();
        for key in &release {
            if has_lods {
                self.renderer.set_section_lod_retiring(*key, true)?;
            } else if let Some(section) = self.cached_sections.get(key) {
                immediate_bytes = immediate_bytes.checked_add(section_recovery_bytes(section)
                    .ok_or_else(|| "Retiring GLES2 section recovery size overflow".to_owned())?)
                    .ok_or_else(|| "Retiring GLES2 section recovery accounting overflow".to_owned())?;
            }
        }
        if !has_lods {
            let remaining = self.recovery_cache_bytes.checked_sub(immediate_bytes)
                .ok_or_else(|| "GLES2 section recovery-cache accounting underflow".to_owned())?;
            for key in &release {
                self.renderer.remove_section(*key)?;
                if let Some(occlusion) = self.occlusion.as_mut() {
                    occlusion.set((key[0], key[1], key[2]), horizon_client_render::mesher::ALL_VISIBLE);
                }
                self.cached_sections.remove(key);
            }
            self.recovery_cache_bytes = remaining;
        } else {
            let now = Instant::now();
            for key in &release {
                self.lod_retiring_sections.remove(key);
                self.fading_sections.insert(*key, now);
            }
        }
        self.lod_cutout = next;
        Ok(())
    }

    fn expire_fading_sections(&mut self) -> Result<(), String> {
        let expired: Vec<_> = self.fading_sections.iter()
            .filter(|(_, started)| started.elapsed() >= Duration::from_millis(600))
            .map(|(key, _)| *key).collect();
        let expired_bytes = expired.iter().try_fold(0usize, |total, key| {
            let bytes = self.cached_sections.get(key).and_then(section_recovery_bytes)
                .ok_or_else(|| "Retiring GLES2 section cache entry disappeared".to_owned())?;
            total.checked_add(bytes).ok_or_else(|| "Retiring GLES2 section byte total overflow".to_owned())
        })?;
        let remaining = self.recovery_cache_bytes.checked_sub(expired_bytes)
            .ok_or_else(|| "GLES2 section recovery-cache accounting underflow".to_owned())?;
        for key in expired {
            self.renderer.remove_section(key)?;
            if let Some(occlusion) = self.occlusion.as_mut() {
                occlusion.set((key[0], key[1], key[2]), horizon_client_render::mesher::ALL_VISIBLE);
            }
            self.cached_sections.remove(&key);
            self.fading_sections.remove(&key);
        }
        self.recovery_cache_bytes = remaining;
        Ok(())
    }

'''
runtime = sources["runtime"]
if methods not in runtime:
    if runtime.count(method_anchor) != 1:
        raise SystemExit("Could not uniquely locate Runtime helper insertion point")
    sources["runtime"] = runtime.replace(method_anchor, methods + method_anchor, 1)

# Publish the cutout only once the complete queued replacement/removal batch is
# accepted. A failed GL upload leaves the queue and pending cutout untouched.
replace_once(
    "runtime",
    "        Ok(completed)\n"
    "    }\n\n",
    "        if self.pending_lods.is_empty() {\n"
    "            self.apply_pending_lod_cutout(generation)?;\n"
    "        }\n"
    "        Ok(completed)\n"
    "    }\n\n",
    "commit pending cutout after LOD queue drain",
)

# Stage cutout only; owner-thread and generation validation happen now and
# again when the GL state is actually committed.
replace_once(
    "runtime",
    "    fn supports_cutout_columns(&self) -> bool { false }\n",
    "    fn supports_cutout_columns(&self) -> bool { true }\n\n"
    "    fn set_native_cutout_columns(\n"
    "        &mut self,\n"
    "        generation: WindowGeneration,\n"
    "        columns: Option<Vec<(i32, i32)>>,\n"
    "    ) -> Result<(), horizon_render_api::RenderBackendError> {\n"
    "        self.ensure_window_generation(generation)\n"
    "            .and_then(|_| self.ensure_surface_attached())\n"
    "            .map_err(horizon_render_api::RenderBackendError::new)?;\n"
    "        if let Some(columns) = columns {\n"
    "            self.pending_lod_cutout = Some(Some(columns.into_iter().collect()));\n"
    "        }\n"
    "        Ok(())\n"
    "    }\n",
    "Runtime cutout capability and staging",
)

# Preserve removed section meshes while the active LOD cutout still covers
# their column; otherwise fade them out exactly like WGPU's lod::FADE path.
remove_method_start = "    pub(crate) fn remove_column(&mut self, generation: WindowGeneration, x: i32, z: i32) -> Result<(), String> {\n"
remove_method_end = "    pub(crate) fn clear_sections(&mut self, generation: WindowGeneration) -> Result<(), String> {\n"
runtime = sources["runtime"]
start = runtime.find(remove_method_start)
end = runtime.find(remove_method_end, start)
if start < 0 or end < 0:
    raise SystemExit("Could not isolate Runtime::remove_column")
replacement = '''    pub(crate) fn remove_column(&mut self, generation: WindowGeneration, x: i32, z: i32) -> Result<(), String> {
        self.ensure_window_generation(generation)?;
        if !self.initialized { return Err("GLES2 assets must be reinitialized after EGL context loss".to_owned()); }
        self.ensure_surface_attached()?;
        self.ensure_context_current()?;
        let keys: Vec<_> = self.cached_sections.keys()
            .filter(|key| key[0] == x && key[2] == z).copied().collect();
        let was_complete = self.complete_detail_columns().binary_search(&(x, z)).is_ok();
        let next_revision = if was_complete {
            self.detail_revision.checked_add(1)
                .ok_or_else(|| "GLES2 LOD detail revision exhausted".to_owned())?
        } else { self.detail_revision };
        let retain_for_cutout = self.lod_cutout.contains(&(x, z));
        let fade_for_lod = !retain_for_cutout && (!self.cached_lods.is_empty() || !self.retiring_lods.is_empty());
        if let Some(occlusion) = self.occlusion.as_mut() {
            occlusion.remove_column(x, z);
        }
        self.visible_section_keys.retain(|key| key[0] != x || key[2] != z);
        if retain_for_cutout {
            self.lod_retiring_sections.extend(keys);
        } else if fade_for_lod {
            let now = Instant::now();
            for key in keys {
                self.renderer.set_section_lod_retiring(key, true)?;
                self.fading_sections.insert(key, now);
            }
        } else {
            let removed_bytes = keys.iter().try_fold(0usize, |total, key| {
                let section = self.cached_sections.get(key)
                    .ok_or_else(|| "GLES2 section cache entry disappeared during column eviction".to_owned())?;
                total.checked_add(section_recovery_bytes(section)
                    .ok_or_else(|| "Horizon section recovery-cache size overflow".to_owned())?)
                    .ok_or_else(|| "Horizon recovery-cache accounting overflow".to_owned())
            })?;
            let remaining_bytes = self.recovery_cache_bytes.checked_sub(removed_bytes)
                .ok_or_else(|| "Horizon section recovery-cache accounting underflow".to_owned())?;
            self.renderer.remove_column(x, z)?;
            for key in keys { self.cached_sections.remove(&key); }
            self.recovery_cache_bytes = remaining_bytes;
        }
        self.detail_columns.remove(&(x, z));
        if next_revision != self.detail_revision {
            self.pending_lods.clear();
            self.pending_lod_bytes = 0;
            self.in_flight_lod_bytes = 0;
            self.in_flight_lod_operations = 0;
        }
        self.detail_revision = next_revision;
        Ok(())
    }

'''
sources["runtime"] = runtime[:start] + replacement + runtime[end:]

# Clear all cutout/retirement state together with the section cache.
replace_once(
    "runtime",
    "        self.apply_occlusion = false;\n"
    "        self.cached_sections.clear();\n",
    "        self.apply_occlusion = false;\n"
    "        self.cached_sections.clear();\n"
    "        self.lod_cutout.clear();\n"
    "        self.lod_retiring_sections.clear();\n"
    "        self.fading_sections.clear();\n"
    "        self.pending_lod_cutout = None;\n",
    "clear section cutout bookkeeping",
)

# The vanilla cave graph must be reset with the native section cache when a
# world/dimension is cleared; otherwise stale visibility bits can hide the new
# world's resident sections.
clear_sections_start = sources["runtime"].find(
    "pub(crate) fn clear_sections(&mut self, generation: WindowGeneration) -> Result<(), String> {"
)
clear_sections_end = sources["runtime"].find("\n    pub(crate) fn draw_sections(", clear_sections_start)
if clear_sections_start < 0 or clear_sections_end < 0:
    raise SystemExit("Could not isolate Runtime::clear_sections cave-graph reset")
clear_sections_body = sources["runtime"][clear_sections_start:clear_sections_end]
if "if let Some(occlusion) = self.occlusion.as_mut()" not in clear_sections_body or "occlusion.clear();" not in clear_sections_body:
    raise SystemExit("Runtime::clear_sections must clear the vanilla cave-occlusion graph")

# Section retirement expiry is owner-thread work and runs before drawing.
replace_once(
    "runtime",
    "        self.ensure_context_current()?;\n"
    "        let expired_bytes = self.retiring_lods.values()\n",
    "        self.ensure_context_current()?;\n"
    "        self.expire_fading_sections()?;\n"
    "        let expired_bytes = self.retiring_lods.values()\n",
    "expire retired full-detail sections",
)

# Restore the active cutout and fading flags whenever EGL recreates its context.
restore_anchor = "                for (key, (tile, _)) in &self.retiring_lods {\n"
restore_tail = "                Ok(())\n            })();\n"
restore_code = "                let cutout: Vec<_> = self.lod_cutout.iter().copied().collect();\n"
restore_code += "                self.renderer.set_lod_cutout(&cutout)?;\n"
restore_code += "                for key in self.fading_sections.keys() { self.renderer.set_section_lod_retiring(*key, true)?; }\n"
for marker in (restore_anchor,):
    if marker not in sources["runtime"]:
        raise SystemExit("Could not locate Runtime context-recovery LOD restore loop")
    # There are two recovery paths; inject before each closure returns.
    pass
runtime = sources["runtime"]
if restore_code not in runtime:
    if runtime.count(restore_tail) < 2:
        raise SystemExit("Expected both Runtime context recovery closures")
    runtime = runtime.replace(restore_tail, restore_code + restore_tail, 2)
sources["runtime"] = runtime

# Queue clear is also a cutout reset. Keep retained section CPU/GPU ownership
# coherent by explicitly removing only sections that were retired for LOD.
clear_lods_start = "    pub(crate) fn clear_lods(&mut self, generation: WindowGeneration) -> Result<(), String> {\n"
clear_lods_end = "    pub(crate) fn remove_column(&mut self, generation: WindowGeneration, x: i32, z: i32) -> Result<(), String> {\n"
runtime = sources["runtime"]
start = runtime.find(clear_lods_start)
end = runtime.find(clear_lods_end, start)
if start < 0 or end < 0:
    raise SystemExit("Could not isolate Runtime::clear_lods")
clear_lods = '''    pub(crate) fn clear_lods(&mut self, generation: WindowGeneration) -> Result<(), String> {
        self.ensure_window_generation(generation)?;
        self.ensure_surface_attached()?;
        if !self.initialized { return Err("GLES2 assets must be reinitialized after EGL context loss".to_owned()); }
        self.ensure_context_current()?;
        let retired: Vec<_> = self.lod_retiring_sections.iter()
            .chain(self.fading_sections.keys()).copied().collect();
        let mut unique = std::collections::HashSet::new();
        let retired: Vec<_> = retired.into_iter().filter(|key| unique.insert(*key)).collect();
        let removed_bytes = retired.iter().try_fold(0usize, |total, key| {
            let bytes = self.cached_sections.get(key).and_then(section_recovery_bytes)
                .ok_or_else(|| "Retired GLES2 section cache entry disappeared".to_owned())?;
            total.checked_add(bytes).ok_or_else(|| "Retired GLES2 section byte total overflow".to_owned())
        })?;
        let _remaining_after_retired = self.recovery_cache_bytes.checked_sub(removed_bytes)
            .ok_or_else(|| "GLES2 section recovery-cache accounting underflow".to_owned())?;
        self.renderer.clear_lods()?;
        self.renderer.set_lod_cutout(&[])?;
        for key in &retired {
            self.renderer.remove_section(*key)?;
            if let Some(occlusion) = self.occlusion.as_mut() {
                occlusion.set((key[0], key[1], key[2]), horizon_client_render::mesher::ALL_VISIBLE);
            }
            self.cached_sections.remove(key);
        }
        self.lod_cutout.clear();
        self.lod_retiring_sections.clear();
        self.fading_sections.clear();
        self.pending_lod_cutout = None;
        self.cached_lods.clear();
        self.retiring_lods.clear();
        self.pending_lods.clear();
        self.pending_lod_bytes = 0;
        self.in_flight_lod_bytes = 0;
        self.in_flight_lod_operations = 0;
        self.recovery_cache_bytes = self.cached_sections.values().try_fold(0usize, |total, section| {
            total.checked_add(section_recovery_bytes(section)
                .ok_or_else(|| "Horizon section recovery-cache size overflow".to_owned())?)
                .ok_or_else(|| "Horizon section recovery-cache accounting overflow".to_owned())
        })?;
        Ok(())
    }

'''
sources["runtime"] = runtime[:start] + clear_lods + runtime[end:]

# Clear the active cutout if no cutout was supplied by a subsequent queue batch.
for name, path in paths.items():
    path.write_text(sources[name], encoding="utf-8", newline="\n")
