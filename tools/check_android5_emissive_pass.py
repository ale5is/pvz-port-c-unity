#!/usr/bin/env python3
"""Verify the bounded Frame v1 field-46 GLES2 terrain emissive pass."""
import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from android5_glsl_contract import prepare_fragment_shader, prepare_precision_shader

ROOT = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser()
parser.add_argument("upstream_root", type=Path)
parser.add_argument("--require-glslang", action="store_true")
args = parser.parse_args()
upstream = args.upstream_root.resolve()


def read(base: Path, relative: str) -> str:
    path = base / relative
    if not path.is_file():
        raise SystemExit(f"BLOCKED: required emissive source is missing: {path}")
    return path.read_text(encoding="utf-8")


def require(source: str, markers: tuple[str, ...], label: str) -> None:
    for marker in markers:
        if marker not in source:
            raise SystemExit(f"BLOCKED: {label} is missing {marker}")


def raw_glsl(source: str, name: str) -> str:
    match = re.search(
        rf"const char\s*\*\s*{re.escape(name)}\s*=\s*R\"GLSL\((.*?)\)GLSL\";",
        source,
        re.DOTALL,
    )
    if not match:
        raise SystemExit(f"BLOCKED: cannot extract GLES2 shader {name}")
    shader = match.group(1).strip()
    return shader if shader.startswith("#version") else "#version 100\n" + shader + "\n"


schema = json.loads(read(ROOT, "patches/horizon-078/android5-frame-v1-wire-schema.json"))
field = next((item for item in schema.get("fields", []) if item.get("id") == 46), None)
if not field or field.get("name") != "emissive_layers" or field.get("value_type") != "SLICE_U32X4" \
        or field.get("value_type_id") != 29 or field.get("max_count") != 32 \
        or field.get("optional") is not False or field.get("empty_count_means_none") is not False:
    raise SystemExit("BLOCKED: field 46 schema must be required-empty-legal SLICE_U32X4/type 29/max_count 32")

abi_generator = read(ROOT, "patches/horizon-078/renderer-frame-v1-abi.py")
native_generator = read(ROOT, "patches/horizon-078/gles2-native-build.py")
field46_native_patch = read(ROOT, "patches/horizon-078/android5-field46-native.patch")
abi = read(upstream, "crates/horizon-client-render/src/gles2_frame_v1.rs")
native_emissive = read(upstream, "crates/horizon-client-render/src/native_emissive.rs")
upstream_terrain_shader = read(upstream, "crates/horizon-client-render/src/terrain.wgsl")
native = read(upstream, "crates/horizon-android/gles2_native.rs")
egl = read(upstream, "crates/horizon-client/src/android/gles2_egl.rs")
frame_abi_h = read(ROOT, "tools/gles2-hud-prototype/app/src/main/cpp/horizon_gles2_frame_v1.h")
frame_abi_test = read(ROOT, "tools/gles2-hud-prototype/app/src/test/cpp/horizon_gles2_frame_v1_test.cpp")
terrain_h = read(ROOT, "tools/gles2-hud-prototype/app/src/main/cpp/gles2_terrain_renderer.h")
terrain_cpp = read(ROOT, "tools/gles2-hud-prototype/app/src/main/cpp/gles2_terrain_renderer.cpp")
native_terrain_cpp = read(upstream, "crates/horizon-android/gles2-native/gles2_terrain_renderer.cpp")
native_terrain_h = read(upstream, "crates/horizon-android/gles2-native/gles2_terrain_renderer.h")
native_bridge_h = read(upstream, "crates/horizon-android/gles2-native/horizon_gles2_bridge.h")
native_bridge_cpp = read(upstream, "crates/horizon-android/gles2-native/horizon_gles2_bridge.cpp")
bridge_h = read(ROOT, "tools/gles2-hud-prototype/app/src/main/cpp/horizon_gles2_bridge.h")
bridge_cpp = read(ROOT, "tools/gles2-hud-prototype/app/src/main/cpp/horizon_gles2_bridge.cpp")
cpp_test = read(ROOT, "tools/gles2-hud-prototype/app/src/test/cpp/gles2_emissive_layer_contract_test.cpp")
rust_cpp_fixture_test = read(ROOT, "tools/gles2-hud-prototype/app/src/test/cpp/horizon_gles2_frame_v1_rust_fixture_test.cpp")
native_cpp_root = upstream / "crates/horizon-android/gles2-native"
native_frame_abi_h = read(upstream, "crates/horizon-android/gles2-native/horizon_gles2_frame_v1.h")
for label, source in (("prototype Frame v1 validator", frame_abi_h), ("native Frame v1 validator", native_frame_abi_h)):
    for marker in (
        "kMaxFrameV1EmissiveLayers = 32u",
        "payload.element_count > kMaxFrameV1EmissiveLayers",
        "validate_emissive_layers",
        "expected_id == 46u && !validate_emissive_layers",
    ):
        if marker not in source:
            raise SystemExit(f"BLOCKED: {label} is missing field-46 record validation: {marker}")

require(abi_generator, (
    "max_emissive_layers = emissive_layers_field.get(\"max_count\")",
    "pub const MAX_EMISSIVE_LAYERS: usize = {max_emissive_layers};",
    "fn preflight_emissive_layer_count(count: usize)",
    "preflight_emissive_layer_count(frame.emissive_layers.len())?;",
    "emissive_layer_encoder_accepts_thirty_two_and_rejects_thirty_three",
    "if field_id == 46 && element_count as usize > MAX_EMISSIVE_LAYERS",
    "let emissive_layers = [[3u32, 9u32, 0u32, 0u32]];",
    "emissive_layers: &emissive_layers",
), "Frame v1 ABI generator")
require(rust_cpp_fixture_test, (
    "const auto& emissive_layers = records[45];",
    "emissive_layers.count == 1u && emissive_layers.stride == 16u",
    "expected_emissive_layer{{3u, 9u, 0u, 0u}}",
    "Frame v1 field 46 encoder bytes differ from base/overlay/reserved words",
), "Rust-to-C++ Frame v1 field-46 fixture")
require(abi, (
    "pub const MAX_EMISSIVE_LAYERS: usize = 32;",
    "fn preflight_emissive_layer_count(count: usize)",
    "preflight_emissive_layer_count(frame.emissive_layers.len())?;",
    "emissive_layer_encoder_accepts_thirty_two_and_rejects_thirty_three",
), "generated Frame v1 ABI")
require(native_emissive, (
    "pub const MAX: usize = 32;",
    "pairs.entry(b).or_insert(o);",
    "pairs.into_iter().map(|(b, o)| [b, o, 0, 0]).collect()",
), "upstream native emissive mapping contract")
require(upstream_terrain_shader, (
    "globals.emissive_layers[i].x == (layer & 0x7fffu)",
    "out.emissive_layer = globals.emissive_layers[i].y;",
    "let mask = sprite(in.uv, in.emissive_layer);",
    "mix(color.rgb, mask.rgb, mask.a)",
    "return apply_fog(vec4(mix(color.rgb, mask.rgb, mask.a), mix(emissive, 0.1, mask.a)), in.spherical, in.cylindrical);",
), "upstream terrain emissive shader contract")
require(frame_abi_h, (
    "kMaxFrameV1EmissiveLayers = 32u",
    "expected_id == 46u && payload.element_count > kMaxFrameV1EmissiveLayers",
    "field.field_id != expected_id",
    "field.value_type != kExpectedValueTypes[expected_id]",
    "payload.element_stride != kExpectedStrides[expected_id]",
    "case 46u: // emissive_layers",
    "inline bool validate_emissive_layers(const std::uint8_t* bytes, std::uint32_t count)",
    "reserved_0 != 0u || reserved_1 != 0u",
    "index != 0u && base_layer <= previous_base",
    "expected_id == 46u && !validate_emissive_layers(bytes_ptr, payload.element_count)",
), "native Frame v1 validator")
value_types_match = re.search(
    r"kExpectedValueTypes\[kFieldCount \+ 1\]\s*=\s*\{([^}]*)\}", frame_abi_h
)
strides_match = re.search(
    r"kExpectedStrides\[kFieldCount \+ 1\]\s*=\s*\{([^}]*)\}", frame_abi_h
)
if not value_types_match or not strides_match:
    raise SystemExit("BLOCKED: cannot read native Frame v1 value-type/stride tables")
value_types = [int(value.strip().rstrip("uU")) for value in value_types_match.group(1).split(",")]
strides = [int(value.strip().rstrip("uU")) for value in strides_match.group(1).split(",")]
if len(value_types) <= 46 or value_types[46] != 29 or len(strides) <= 46 or strides[46] != 16:
    raise SystemExit("BLOCKED: native Frame v1 field 46 must remain type 29 with 16-byte stride")
require(frame_abi_test, (
    "emissive_layers.payload.element_count = 0u",
    "emissive_layers.payload.element_count = 32u",
    "emissive_layers.payload.element_count = 33u",
    "too_many_emissive_layers.error == FrameError::FieldTooLarge",
    "too_many_emissive_layers.field_id == 46u",
    "emissive_records[2] = 1u",
    "emissive_records[4] = 2u",
    "full_emissive_records[index * 4u] = index;",
    "emissive_layers.payload.data = full_emissive_records;",
    "emissive_layers.value_type = 28u",
    "emissive_layers.payload.element_stride = 8u",
    "FrameError::FieldOrder",
), "C++ Frame v1 ABI regression test")

require(native_generator, (
    "decode_frame_v1_emissive_layers_into(",
    "field.value_type != VALUE_TYPE || field.element_type != VALUE_TYPE",
    "frame_v1_field_bytes(field, FIELD_ID, STRIDE)",
    "Frame v1 emissive layer count exceeds 32",
    "words[2] != 0 || words[3] != 0",
    "words[0] > 0x7fff || words[1] > 0x7fff",
    "previous_base.is_some_and(|previous| words[0] <= previous)",
    "pavo_gles2_set_emissive_layers",
    "static WARNED_EMISSIVE_LAYERS_DISABLED: AtomicBool",
    "WARNED_EMISSIVE_LAYERS_DISABLED.swap(true, Ordering::Relaxed)",
    "warn_emissive_layers_disabled(&error)",
    "self.renderer.set_emissive_layers(&[])?;",
    "if let Err(error) = self.renderer.set_emissive_layers(",
    "SELECTIVE_NATIVE_FILES = {",
    '"gles2_terrain_renderer.cpp"',
    '"gles2_terrain_renderer.h"',
    '"horizon_gles2_bridge.cpp"',
    '"horizon_gles2_bridge.h"',
    '"horizon_gles2_frame_v1.h"',
    "if name in SELECTIVE_NATIVE_FILES:",
    '"git", "apply", "-p1"',
    "android5-field46-native.patch",
), "native GLES2 Rust generator")
patch_paths = set(re.findall(r"^diff --git a/(.*?) b/", field46_native_patch, re.MULTILINE))
expected_patch_paths = {
    "crates/horizon-android/gles2-native/gles2_terrain_renderer.cpp",
    "crates/horizon-android/gles2-native/gles2_terrain_renderer.h",
    "crates/horizon-android/gles2-native/horizon_gles2_bridge.cpp",
    "crates/horizon-android/gles2-native/horizon_gles2_bridge.h",
    "crates/horizon-android/gles2-native/horizon_gles2_frame_v1.h",
}
if patch_paths != expected_patch_paths:
    raise SystemExit("BLOCKED: field-46 patch must contain only the five reviewed native ABI/terrain bridge files")
require(field46_native_patch, (
    "for (int step = 0; step < 6; ++step)",
    "if (u_direct_uv < 0.5 && u_emissive_layer_count > 0",
    "uniform float u_direct_uv;",
    "glGetIntegerv(GL_MAX_VARYING_VECTORS, &max_varying_vectors);",
    "max_varying_vectors < 12",
    "Frame v1 emissive layers disabled: fragment highp unavailable for atlas %ux%u (mediump limit 512 px)",
    "require 12 varying vectors",
    "varying highp vec2 v_atlas_origin;",
    "varying highp vec2 v_atlas_scale;",
    "varying mediump vec2 v_atlas_origin;",
    "varying mediump vec2 v_atlas_scale;",
    "u_emissive_layers[middle].x < base_layer",
    "float candidate_layer = u_emissive_layers[low].x",
    "at most 74 vertex-uniform vectors",
), "bounded field-46 native shader patch")
require(native, (
    "decode_frame_v1_emissive_layers_into(",
    "MAX_EMISSIVE_LAYERS",
    "pavo_gles2_set_emissive_layers",
    "pub(crate) fn set_emissive_layers(",
), "generated native GLES2 Rust bridge")
if "native_frame_fields.field(46)?" in egl:
    raise SystemExit("BLOCKED: optional field 46 decode must not abort the whole GLES2 frame")
require(egl, (
    "decode_frame_v1_emissive_layers_into(",
    "match native_frame_fields.field(46).and_then(|field|",
    "static WARNED_EMISSIVE_LAYERS_DISABLED: AtomicBool",
    "WARNED_EMISSIVE_LAYERS_DISABLED.swap(true, Ordering::Relaxed)",
    "warn_emissive_layers_disabled(&error)",
    "if let Err(error) = self.renderer.set_emissive_layers(",
    "self.renderer.set_emissive_layers(&[])?;",
), "Game Frame v1 runtime")
decode_at = egl.find("decode_frame_v1_emissive_layers_into(")
set_at = egl.find("self.renderer.set_emissive_layers(")
clear_at = egl.find("self.begin_frame(generation, frame_clear)", set_at)
if min(decode_at, set_at, clear_at) < 0 or not decode_at < set_at < clear_at:
    raise SystemExit("BLOCKED: field 46 must decode and commit native state before begin_frame clears the surface")
if "Some(\"emissive resource-pack layers\")" in native_generator or "!frame.emissive_layers.is_empty()" in native_generator:
    raise SystemExit("BLOCKED: runtime still rejects non-empty Frame v1 field 46")

for label, header, implementation in (("native bridge", bridge_h, bridge_cpp),):
    require(header, ("pavo_gles2_set_emissive_layers",), label + " header")
    require(implementation, (
        "pavo_gles2_set_emissive_layers(",
        "handle->atlas.layer_count",
        "handle->renderer.set_emissive_layers(records, count, handle->atlas.layer_count)",
    ), label + " implementation")

require(terrain_h, (
    "kMaxEmissiveLayers = 32",
    "decode_gles2_emissive_layer_records(",
    "gles2_emissive_layers_changed(",
    "gles2_emissive_layers_highp_supported(",
    "set_emissive_layers(const std::uint32_t* records, std::size_t count,",
    "Gles2EmissiveLayerArray emissive_layers_",
    "emissive_layers_revision_",
    "emissive_layer_count = -1",
    "static_assert(sizeof(Gles2TerrainVertex) == 60);",
    "offsetof(Gles2TerrainVertex, glint_uv) == 52",
), "GLES2 terrain renderer header")
require(terrain_cpp, (
    "u_emissive_layers[32]",
    "u_emissive_layer_count",
    "if (u_direct_uv < 0.5 && u_emissive_layer_count > 0",
    "uniform float u_direct_uv;",
    "glGetIntegerv(GL_MAX_VARYING_VECTORS, &max_varying_vectors);",
    "max_varying_vectors < 12",
    "require 12 varying vectors",
    "varying highp vec2 v_atlas_origin;",
    "varying highp vec2 v_atlas_scale;",
    "varying mediump vec2 v_atlas_origin;",
    "varying mediump vec2 v_atlas_scale;",
    "// Field 46 is strictly sorted by base layer. A fixed six-step",
    "for (int step = 0; step < 6; ++step)",
    "u_emissive_layers[middle].x < base_layer",
    "float candidate_layer = u_emissive_layers[low].x",
    "at most 92 vertex-uniform vectors",
    "v_emissive_origin",
    "base_layer = base_cell.y * columns + base_cell.x",
    "glUniform2fv(uniforms.emissive_layers",
    "uniforms.emissive_layers_revision != emissive_layers_revision_",
    "Gles2TerrainRenderer::set_emissive_layers(",
    "decode_gles2_emissive_layer_records(",
    "if (!gles2_emissive_layers_changed(emissive_layer_count_, emissive_layers_, count, next))",
    "mix(color.rgb, emissive_mask.rgb, emissive_mask.a)",
    "v_emissive_origin + vec2(u_sprite_size) / u_atlas_size - half_texel",
    "vec2 emissive_uv = clamp(v_emissive_origin + tile_uv,",
    "texture2D(u_terrain_atlas, emissive_uv)",
    "gles2_emissive_layers_highp_supported(\n            count, atlas_width_, atlas_height_, fragment_highp_available_)",
    "#if PAVO_FRAGMENT_HIGHP\nvarying highp vec2 v_emissive_origin;\n#else\nvarying mediump vec2 v_emissive_origin;\n#endif",
    "glGetShaderPrecisionFormat(GL_FRAGMENT_SHADER, GL_HIGH_FLOAT",
    "fragment_highp_available_ = precision_query_error == GL_NO_ERROR && fragment_highp_precision > 0;",
    "Frame v1 emissive layers disabled: fragment highp unavailable for atlas %ux%u (mediump limit 512 px)",
    "#define PAVO_FRAGMENT_HIGHP 1\\n",
    "#define PAVO_FRAGMENT_HIGHP 0\\n",
), "GLES2 terrain renderer implementation")
require(native_terrain_cpp, (
    "u_emissive_layers[32]",
    "PAVO_FRAGMENT_HIGHP",
    "if (u_direct_uv < 0.5 && u_emissive_layer_count > 0",
    "uniform float u_direct_uv;",
    "glGetIntegerv(GL_MAX_VARYING_VECTORS, &max_varying_vectors);",
    "max_varying_vectors < 12",
    "Frame v1 emissive layers disabled: fragment highp unavailable for atlas %ux%u (mediump limit 512 px)",
    "require 12 varying vectors",
    "varying highp vec2 v_atlas_origin;",
    "varying highp vec2 v_atlas_scale;",
    "varying mediump vec2 v_atlas_origin;",
    "varying mediump vec2 v_atlas_scale;",
    "// Field 46 is strictly sorted by base layer. A fixed six-step",
    "for (int step = 0; step < 6; ++step)",
    "u_emissive_layers[middle].x < base_layer",
    "float candidate_layer = u_emissive_layers[low].x",
    "Gles2TerrainRenderer::set_emissive_layers(",
    "decode_gles2_emissive_layer_records(",
    "glUniform2fv(uniforms.emissive_layers",
    "mix(color.rgb, emissive_mask.rgb, emissive_mask.a)",
), "generated Android native terrain renderer")
if "for (int i = 0; i < 32; ++i)" in terrain_cpp or "u_emissive_layers[i]" in terrain_cpp or "for (int i = 0; i < 32; ++i)" in native_terrain_cpp or "u_emissive_layers[i]" in native_terrain_cpp:
    raise SystemExit("BLOCKED: field 46 lookup must stay a fixed six-step binary search, not a 32-entry per-vertex scan")
for count in range(1, 33):
    keys = [index * 3 + 7 for index in range(count)]
    queries = keys + [keys[0] - 1, keys[-1] + 1, 0, 1, 10000]
    for query in queries:
        low = 0
        high = count
        for _ in range(6):
            if low < high:
                middle = low + (high - low) // 2
                if keys[middle] < query:
                    low = middle + 1
                else:
                    high = middle
        found = low < count and keys[low] == query
        if found != (query in keys):
            raise SystemExit(f"BLOCKED: six-step field-46 search failed count={count} query={query}")
print("PASS: six-step field-46 binary search covers all table sizes 1..32 and misses.")
shader_sources = [("prototype", terrain_cpp)]
if native_terrain_cpp != terrain_cpp:
    shader_sources.append(("native", native_terrain_cpp))

def varying_vector_count(vertex_shader):
    declarations = re.findall(
        r"varying\s+(?:highp|mediump|lowp)\s+(vec[234]|mat[234])\s+(\w+)(?:\[(\d+)\])?\s*;",
        vertex_shader,
    )
    slots = {}
    for shader_type, name, array_count in declarations:
        vectors_per_value = int(shader_type[-1]) if shader_type.startswith("mat") else 1
        slots[name] = vectors_per_value * int(array_count or "1")
    return sum(slots.values())

for source_label, shader_source in shader_sources:
    varying_count = varying_vector_count(raw_glsl(shader_source, "kVertexShader"))
    if varying_count > 12:
        raise SystemExit(
            f"BLOCKED: {source_label} GLES2 terrain vertex shader uses {varying_count} varying vectors; Mali GLES2 budget is 12"
        )
    print(f"PASS: {source_label} GLES2 terrain shader uses {varying_count}/12 varying vectors.")
if "kEnergySwirlFragmentShader" in native_terrain_cpp:
    require(native_terrain_cpp, (
        "// 93 vectors: 10 core (including crumbling) + 32 colored + 16 dynamic",
        "+ 32 emissive + 3 counts.",
        "u_dynamic_light_count",
        "u_dynamic_lights[16]",
        "kEnergySwirlFragmentShader",
        "u_end_portal_sprites[2]",
        "u_shader_game_time",
    ), "native renderer with field44/45/46, dual fog, EnergySwirl and EndPortal")
    require(native_terrain_h, (
        "kGles2TerrainVertexUniformVectors == 93u",
        "kGles2TerrainVertexUniformVectors <= kGles2MinimumVertexUniformVectors",
        "kGles2MinimumVertexUniformVectors = 128u",
    ), "native renderer field-44/45/46 uniform budget")
elif "u_dynamic_light_count" in native_terrain_cpp:
    require(native_terrain_cpp, (
        "u_dynamic_light_count",
        "u_dynamic_lights[16]",
        "native_dynamic_block_light",
    ), "native renderer with the selective field-44 dynamic-light port")
    require(native_terrain_h, (
        "kGles2TerrainVertexUniformVectors == 93u",
        "kGles2TerrainVertexUniformVectors <= kGles2MinimumVertexUniformVectors",
        "kGles2MinimumVertexUniformVectors = 128u",
    ), "native renderer field-44 uniform budget")
else:
    require(native_terrain_cpp, ("at most 74 vertex-uniform vectors",), "vendored native renderer baseline")
require(native_terrain_h, (
    "kMaxEmissiveLayers = 32",
    "decode_gles2_emissive_layer_records(",
    "set_emissive_layers(const std::uint32_t* records, std::size_t count,",
    "Gles2EmissiveLayerArray emissive_layers_",
), "generated Android native terrain renderer header")
require(native_bridge_h, ("pavo_gles2_set_emissive_layers",), "generated Android native bridge header")
require(native_bridge_cpp, (
    "pavo_gles2_set_emissive_layers(",
    "handle->atlas.layer_count",
    "handle->renderer.set_emissive_layers(records, count, handle->atlas.layer_count)",
), "generated Android native bridge implementation")
setter_start = terrain_cpp.find("bool Gles2TerrainRenderer::set_emissive_layers(")
setter_end = terrain_cpp.find("\n}\n", setter_start)
setter = terrain_cpp[setter_start:setter_end] if setter_start >= 0 and setter_end > setter_start else ""
if any(marker in setter for marker in ("std::vector", "new ", "malloc(", "realloc(")):
    raise SystemExit("BLOCKED: field-46 mapping update must stay fixed-storage/allocation-free")
setter_order = [
    setter.find("decode_gles2_emissive_layer_records("),
    setter.find("gles2_emissive_layers_highp_supported("),
    setter.find("gles2_emissive_layers_changed("),
    setter.find("emissive_layers_ = next;"),
]
if any(index < 0 for index in setter_order) or setter_order != sorted(setter_order):
    raise SystemExit("BLOCKED: field-46 decode/highp validation/change detection must precede the atomic renderer-state commit")
visibility_mix = terrain_cpp.find("color.rgb = mix(u_fog_color.rgb, color.rgb, clamp(u_section_visibility, 0.0, 1.0));")
overlay_mix = terrain_cpp.find("mix(color.rgb, emissive_mask.rgb, emissive_mask.a)")
distance_fog_mix = terrain_cpp.find("color.rgb = mix(color.rgb, u_fog_color.rgb, fog * u_fog_color.a);")
if min(visibility_mix, overlay_mix, distance_fog_mix) < 0 or not visibility_mix < overlay_mix < distance_fog_mix:
    raise SystemExit("BLOCKED: emissive mask must follow section-visibility fade and precede the final terrain fog blend")
if "v_emissive_origin" in raw_glsl(terrain_cpp, "kTranslucentFragmentShader"):
    raise SystemExit("BLOCKED: translucent terrain must continue to bypass emissive overlays")
require(cpp_test, (
    "Gles2EmissiveLayerDecodeError::TooMany",
    "Gles2EmissiveLayerDecodeError::ReservedWords",
    "Gles2EmissiveLayerDecodeError::LayerRange",
    "Gles2EmissiveLayerDecodeError::Unsorted",
    "!gles2_emissive_layers_changed(1, output, 1, output)",
    "gles2_emissive_layers_changed(1, output, 1, changed_mapping)",
    "gles2_emissive_layers_highp_supported(0, 0, 0, false)",
    "gles2_emissive_layers_highp_supported(1, 512, 512, false)",
    "!gles2_emissive_layers_highp_supported(1, 513, 512, false)",
    "!gles2_emissive_layers_highp_supported(1, 512, 513, false)",
    "!gles2_emissive_layers_highp_supported(1, 0, 512, false)",
    "gles2_emissive_layers_highp_supported(1, 2048, 2048, true)",
    "output == preserved",
    "kMaxEmissiveLayers",
), "native field-46 setter test")

validator = shutil.which("glslangValidator")
if args.require_glslang and not validator:
    raise SystemExit("BLOCKED: glslangValidator is required for the field-46 GLES2 shader contract")
if validator:
    with tempfile.TemporaryDirectory(prefix="pavo-field46-glsl-") as temporary:
        temp = Path(temporary)
        for source_label, shader_source in shader_sources:
            for highp in (True, False):
                vertex_path = temp / f"{source_label}_emissive_{'highp' if highp else 'mediump'}.vert"
                vertex_path.write_text(
                    prepare_precision_shader(raw_glsl(shader_source, "kVertexShader"), fragment_highp=highp),
                    encoding="utf-8",
                )
                fragment_names = ["kSolidFragmentShader", "kTranslucentFragmentShader", "kWaterMaskFragmentShader", "kEntityShadowFragmentShader"]
                if "kEnergySwirlFragmentShader" in shader_source:
                    fragment_names.append("kEnergySwirlFragmentShader")
                for name in fragment_names:
                    for derivatives in (True, False):
                        variant = ("highp" if highp else "mediump") + ("_derivatives" if derivatives else "_fallback")
                        fragment_path = temp / f"{source_label}_{name}_{variant}.frag"
                        fragment = prepare_fragment_shader(
                            raw_glsl(shader_source, name), derivatives=derivatives, fragment_highp=highp
                        )
                        fragment_path.write_text(fragment, encoding="utf-8")
                        result = subprocess.run([validator, "-l", str(vertex_path), str(fragment_path)], capture_output=True, text=True)
                        if result.returncode != 0:
                            raise SystemExit(
                                f"BLOCKED: {source_label} GLES2 {name} ({variant}) does not link with the field-46 vertex shader:\\n{result.stdout}{result.stderr}"
                            )

print("PASS: Frame v1 field 46 is bounded, decoded atomically, atlas-validated and applied to solid/cutout terrain before fog; translucent terrain is unchanged.")
if validator:
    print("PASS: prototype and native GLES2 solid/translucent/water-mask/entity-shadow shader variants link with glslangValidator.")
