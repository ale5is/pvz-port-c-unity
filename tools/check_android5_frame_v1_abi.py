#!/usr/bin/env python3
"""Keep the native Frame v1 ABI tables synchronized with the authoritative wire schema."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = ROOT / "patches/horizon-078/android5-frame-v1-wire-schema.json"
HEADER = ROOT / "tools/gles2-hud-prototype/app/src/main/cpp/horizon_gles2_frame_v1.h"
RUST_ABI_PATCHER = ROOT / "patches/horizon-078/renderer-frame-v1-abi.py"
SCREEN_PASS_PATCHER = ROOT / "patches/horizon-078/gles2-screen-pass.py"
NATIVE_BUILD_PATCHER = ROOT / "patches/horizon-078/gles2-native-build.py"
NATIVE_GAME_BRIDGE = ROOT / "upstream/horizon-078/crates/horizon-android/gles2_native.rs"
CPP_ABI_TEST = ROOT / "tools/gles2-hud-prototype/app/src/test/cpp/horizon_gles2_frame_v1_test.cpp"
CPP_RUST_FIXTURE_TEST = ROOT / "tools/gles2-hud-prototype/app/src/test/cpp/horizon_gles2_frame_v1_rust_fixture_test.cpp"
CPP_HUD_RENDERER = ROOT / "tools/gles2-hud-prototype/app/src/main/cpp/gles2_hud_renderer.cpp"
FRAME_V1_WORKFLOW = ROOT / ".github/workflows/pavohorizon-078-android22-diagnostic.yml"
UPSTREAM_GFX = ROOT / "upstream/horizon-078/crates/horizon-client-render/src/gfx.rs"
UPSTREAM_FRAME = ROOT / "upstream/horizon-078/crates/horizon-client-render/src/frame.rs"
UPSTREAM_PACK_UNIFORMS = ROOT / "upstream/horizon-078/crates/horizon-client-render/src/gfx/pack_uniforms.rs"
UPSTREAM_HUD_OVERLAYS = ROOT / "upstream/horizon-078/crates/horizon-client-render/src/hud_overlays.rs"
UPSTREAM_GAME = ROOT / "upstream/horizon-078/crates/horizon-client/src/game.rs"
UPSTREAM_TOTEM = ROOT / "upstream/horizon-078/crates/horizon-client/src/game/totem.rs"
UPSTREAM_RESIDENT = ROOT / "upstream/horizon-078/crates/horizon-client-render/src/gfx/resident.rs"
UPSTREAM_STREAMING = ROOT / "upstream/horizon-078/crates/horizon-client-render/src/streaming.rs"
UPSTREAM_OCCLUSION = ROOT / "upstream/horizon-078/crates/horizon-client-render/src/gfx/occlusion.rs"
UPSTREAM_MESHER = ROOT / "upstream/horizon-078/crates/horizon-client-render/src/mesher.rs"

SIZE = {
    "F32": 4, "F64": 8, "U32": 4, "I32": 4, "U64": 8, "BOOL32": 4,
    "F32X2": 8, "F32X3": 12, "F32X4": 16, "F32X8": 32, "F32X16": 64,
    "F64X3": 24, "U64X2": 16, "MAT4_F32_COL_MAJOR": 64, "SKY_F32X32": 128,
    "OPTIONAL_F32": 4, "OPTIONAL_F32X2": 8, "OPTIONAL_F32X4": 16,
    "OPTIONAL_FOGDATA_V1": 40, "SLICE_F64X6": 48, "SLICE_F32X8": 32,
    "HUD_BATCH_V1": 84, "SLICE_ENTITY_VERTEX_V1": 44, "SLICE_ENTITY_SPAN_V1": 28,
    "SLICE_WEATHER_VERTEX_V1": 80, "WEATHER_TIME_V1": 16, "SLICE_F32X4": 16,
    "SLICE_COLORED_LIGHT_V1": 32, "SLICE_U32X4": 16,
    "OPTIONAL_CLOUDS_INPUT_V1": 88, "LIGHTNING_INPUT_V1": 16,
    "OPTIONAL_STARS_V1": 68, "SLICE_SCREEN_QUAD_V1": 200,
    "PACK_INPUTS_V1": 208, "OPTIONAL_BORDER_DRAW_V1": 364, "POST_REQUEST_V1": 52,
}


def array(name: str, source: str) -> list[str]:
    match = re.search(rf"{name}.*?=\s*\{{([^}}]*)\}}", source, re.S)
    if not match:
        raise SystemExit(f"missing ABI table {name}")
    return [item.strip() for item in match.group(1).split(",") if item.strip()]


def main() -> None:
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    header = HEADER.read_text(encoding="utf-8")
    upstream_gfx = UPSTREAM_GFX.read_text(encoding="utf-8")
    upstream_frame = UPSTREAM_FRAME.read_text(encoding="utf-8") if UPSTREAM_FRAME.is_file() else ""
    upstream_pack_uniforms = UPSTREAM_PACK_UNIFORMS.read_text(encoding="utf-8")
    upstream_hud_overlays = UPSTREAM_HUD_OVERLAYS.read_text(encoding="utf-8")
    upstream_game = UPSTREAM_GAME.read_text(encoding="utf-8")
    upstream_totem = UPSTREAM_TOTEM.read_text(encoding="utf-8")
    upstream_resident = UPSTREAM_RESIDENT.read_text(encoding="utf-8")
    upstream_streaming = UPSTREAM_STREAMING.read_text(encoding="utf-8")
    upstream_occlusion = UPSTREAM_OCCLUSION.read_text(encoding="utf-8")
    upstream_mesher = UPSTREAM_MESHER.read_text(encoding="utf-8")
    fields = schema["fields"]
    screen_field = next((field for field in fields if field.get("id") == 56), None)
    max_screen_quads = screen_field.get("max_count") if screen_field else None
    if not isinstance(max_screen_quads, int) or max_screen_quads <= 0:
        raise SystemExit("Frame v1 field 56 must define a positive max_count")
    dynamic_lights_field = next((field for field in fields if field.get("id") == 44), None)
    if not dynamic_lights_field or dynamic_lights_field.get("max_count") != 16:
        raise SystemExit("Frame v1 field 44 must define max_count=16")
    colored_lights_field = next((field for field in fields if field.get("id") == 45), None)
    if not colored_lights_field or colored_lights_field.get("max_count") != 16:
        raise SystemExit("Frame v1 field 45 must define max_count=16")
    emissive_layers_field = next((field for field in fields if field.get("id") == 46), None)
    if not emissive_layers_field or emissive_layers_field.get("max_count") != 32:
        raise SystemExit("Frame v1 field 46 must define max_count=32")
    for collection_id in (44, 45, 46):
        collection_field = next((field for field in fields if field.get("id") == collection_id), None)
        if not collection_field or collection_field.get("optional") is not False or collection_field.get("empty_count_means_none") is not False:
            raise SystemExit(f"Frame v1 slice field {collection_id} must preserve the required empty-slice contract")
    rust_abi_patcher = RUST_ABI_PATCHER.read_text(encoding="utf-8")
    screen_pass_patcher = SCREEN_PASS_PATCHER.read_text(encoding="utf-8")
    native_build_patcher = NATIVE_BUILD_PATCHER.read_text(encoding="utf-8")
    native_game_bridge = NATIVE_GAME_BRIDGE.read_text(encoding="utf-8")
    native_hud_renderer = CPP_HUD_RENDERER.read_text(encoding="utf-8")
    if "{{" in native_game_bridge or "}}" in native_game_bridge:
        raise SystemExit("GLES2 native Rust bridge contains unresolved escaped braces")
    for marker in (
        "pub(crate) struct FrameV1PlayerCamera {",
        "Ok(FrameV1PlayerCamera {",
        "pub(crate) struct FrameV1Clouds {",
        "Ok(Some(FrameV1Clouds {",
    ):
        if marker not in native_game_bridge:
            raise SystemExit("GLES2 native Rust bridge is missing valid Frame v1 syntax: " + marker)
    for marker in (
        'rust_source = rust_source.replace("{{", "{").replace("}}", "}")',
        'existing_rust = existing_rust.replace("{{", "{").replace("}}", "}")',
        "Generated gles2_native.rs contains unresolved escaped Rust braces",
    ):
        if marker not in native_build_patcher:
            raise SystemExit("GLES2 native Rust generator is missing brace normalization: " + marker)
    if (
        'screen_field = next((field for field in fields if field.get("id") == 56), None)' not in rust_abi_patcher
        or 'max_screen_quads = screen_field.get("max_count") if screen_field else None' not in rust_abi_patcher
        or "pub const MAX_SCREEN_QUADS: usize = {max_screen_quads};" not in rust_abi_patcher
    ):
        raise SystemExit("Rust Frame v1 encoder cap is not generated from field 56 max_count")
    if (
        'dynamic_lights_field = next((field for field in fields if field.get("id") == 44), None)' not in rust_abi_patcher
        or 'max_dynamic_lights = dynamic_lights_field.get("max_count") if dynamic_lights_field else None' not in rust_abi_patcher
        or "pub const MAX_DYNAMIC_LIGHTS: usize = {max_dynamic_lights};" not in rust_abi_patcher
        or "fn preflight_dynamic_light_count(count: usize)" not in rust_abi_patcher
        or "preflight_dynamic_light_count(frame.dynamic_lights.len())?;" not in rust_abi_patcher
    ):
        raise SystemExit("Rust Frame v1 field-44 encoder cap is not generated from schema max_count")
    screen_preflight = "if frame.screen.len() > MAX_SCREEN_QUADS {{ return Err(FrameError::InvalidCount); }}"
    screen_write = "push_frame_generated(&mut fields, &mut accumulated_payload_bytes, 56, frame.screen.len(), 200, |out| {{"
    screen_encode = "encode_screen_quad_into(&mut destination, quad)?;"
    if not (screen_preflight in rust_abi_patcher and screen_write in rust_abi_patcher and screen_encode in rust_abi_patcher):
        raise SystemExit("Rust Frame v1 field-56 direct-slice preflight/serialization path is incomplete")
    frame_fields_start = rust_abi_patcher.index("fn encode_frame_fields<")
    frame_fields_end = rust_abi_patcher.index("fn encode_frame_legacy(", frame_fields_start)
    frame_fields_source = rust_abi_patcher[frame_fields_start:frame_fields_end]
    if not (frame_fields_source.index(screen_preflight) < frame_fields_source.index(screen_write) < frame_fields_source.index(screen_encode)):
        raise SystemExit("Rust Frame v1 field-56 encoder must reject oversized quads before writing into the final arena")
    if (
        'screen_field = next((field for field in schema.get("fields", []) if field.get("id") == 56), None)' not in screen_pass_patcher
        or
        'max_screen_quads = screen_field.get("max_count") if screen_field else None' not in screen_pass_patcher
        or "if field.element_count > __MAX_SCREEN_QUADS__" not in screen_pass_patcher
        or 'decoder = decoder.replace("__MAX_SCREEN_QUADS__", str(max_screen_quads))' not in screen_pass_patcher
    ):
        raise SystemExit("Rust Frame v1 screen decoder cap differs from field 56 max_count")
    if f"n / 200u > {max_screen_quads}u" not in header:
        raise SystemExit("native Frame v1 validator screen-quad cap differs from field 56 max_count")
    if "kMaxFrameV1EmissiveLayers = 32u" not in header or "expected_id == 46u && payload.element_count > kMaxFrameV1EmissiveLayers" not in header:
        raise SystemExit("native Frame v1 validator emissive-layer cap differs from field 46 max_count")
    if f"quad_count > {max_screen_quads}u" not in native_hud_renderer:
        raise SystemExit("native GLES2 screen renderer cap differs from field 56 max_count")
    composite_ids = schema.get("arena_rules", {}).get("composite_field_ids", [])
    if composite_ids != [35, 47, 48, 58, 71]:
        raise SystemExit("composite field IDs differ from the nested wire schema")
    composite_block = re.search(r"const bool composite = \((.*?)\);", header, re.S)
    if not composite_block:
        raise SystemExit("native composite payload extent policy is missing")
    native_composite_ids = [int(value) for value in re.findall(r"expected_id == (\d+)u", composite_block.group(1))]
    if native_composite_ids != composite_ids:
        raise SystemExit("native composite payload IDs differ from wire schema")
    if any(f"numeric_id == {field_id}u" not in header for field_id in composite_ids):
        raise SystemExit("native composite view access differs from wire schema")
    native_dispatch = re.search(
        r"inline bool validate_composite_payload\(.*?\) noexcept \{(.*?)\n\}",
        header, re.S
    )
    if not native_dispatch:
        raise SystemExit("native composite validator dispatch is missing")
    dispatch_ids = [int(value) for value in re.findall(r"case (\d+):", native_dispatch.group(1))]
    if dispatch_ids != composite_ids:
        raise SystemExit("native composite validator dispatch differs from wire schema")
    nested = schema.get("nested_slice_layout", {})
    if nested.get("size_armv7") != 8 or nested.get("align_armv7") != 4:
        raise SystemExit("NestedSliceRefV1 must be an 8-byte ARMv7 wire header")
    descriptor_layout = schema.get("descriptor_layout", {})
    if descriptor_layout.get("PavoSliceV1", {}).get("size_x86") != 20:
        raise SystemExit("PavoSliceV1 must remain 20 bytes on i686")
    if descriptor_layout.get("PavoFrameFieldV1", {}).get("size_x86") != 28:
        raise SystemExit("PavoFrameFieldV1 must remain 28 bytes on i686")
    x86_descriptor = descriptor_layout.get("PavoGles2FrameV1", {})
    expected_x86_fields = [
        ["struct_size", "u32", 0], ["abi_version", "u32", 4],
        ["window_generation", "u32", 8], ["frame_id", "u64", 12],
        ["drawable_width", "u32", 20], ["drawable_height", "u32", 24],
        ["field_count", "u32", 28], ["frame_flags", "u32", 32],
        ["fields", "pointer", 36],
    ]
    if x86_descriptor.get("size_x86") != 40 or x86_descriptor.get("align_x86") != 8:
        raise SystemExit("PavoGles2FrameV1 must be a 40-byte, 8-byte-aligned i686 descriptor")
    if x86_descriptor.get("fields_x86") != expected_x86_fields:
        raise SystemExit("PavoGles2FrameV1 i686 field offsets differ from the native C++ contract")
    layouts = schema.get("composite_record_layouts", {})
    required_layouts = {
        "HudBatchV1": 84, "CloudsInputV1": 88, "LightningInputV1": 16,
        "BorderDrawV1": 364, "PostRequestV1": 52, "ScreenQuadV1": 200,
        "FontPatchV1": 24, "HudBlendRunV1": 28, "HudBlendV1": 20,
        "LightningBoltV1": 32, "Utf8RefV1": 8, "PostGlobalsV1": 36,
    }
    if {name: layouts.get(name, {}).get("bytes") for name in required_layouts} != required_layouts:
        raise SystemExit("composite record byte sizes differ from the authoritative nested wire schema")
    for name, record in layouts.items():
        ranges = []
        for field in record["fields"]:
            if len(field) < 4:
                raise SystemExit(f"{name}.{field[0]} has no explicit offset and byte size")
            _, _, offset, size, *_ = field
            if offset < 0 or size <= 0 or offset + size > record["bytes"]:
                raise SystemExit(f"{name}.{field[0]} exceeds its record bounds")
            ranges.append((offset, offset + size, field[0]))
        cursor = 0
        for start, end, field_name in sorted(ranges):
            if start < cursor:
                raise SystemExit(f"{name} fields overlap at {field_name}")
            if start != cursor:
                raise SystemExit(f"{name} has an undefined byte gap before {field_name}")
            cursor = end
        if cursor != record["bytes"]:
            raise SystemExit(f"{name} layout ends at {cursor}, expected {record['bytes']}")
    if len(fields) != 71 or [f["id"] for f in fields] != list(range(1, 72)):
        raise SystemExit("wire schema must contain the contiguous 71 field IDs")
    if not {f["value_type"] for f in fields} <= set(SIZE):
        raise SystemExit("stride-size map is missing one or more schema value types")

    expected_types = ["0"] + [str(f["value_type_id"]) for f in fields]
    expected_strides = ["0"] + [str(SIZE[f["value_type"]]) for f in fields]
    expected_optional = ["0"] + ["1" if f["optional"] else "0" for f in fields]
    actual_types = array("kExpectedValueTypes", header)
    actual_strides = array("kExpectedStrides", header)
    actual_optional = array("kOptionalFields", header)
    actual_names = array("kFieldNames", header)

    def check(label: str, actual: list[str], expected: list[str]) -> None:
        if actual != expected:
            raise SystemExit(f"{label} differs from wire schema: expected {len(expected)} entries, got {len(actual)}")

    check("value type IDs", actual_types, expected_types)
    check("payload strides", actual_strides, expected_strides)
    check("optional flags", actual_optional, expected_optional)
    check("field names", actual_names, ["nullptr"] + [f'"{f["name"]}"' for f in fields])

    def pascal(name: str) -> str:
        return "".join(part[:1].upper() + part[1:] for part in name.split("_"))

    enum_match = re.search(r"enum class FrameFieldId[^{]*\{([^}]*)\}", header, re.S)
    if not enum_match:
        raise SystemExit("missing FrameFieldId enum")
    actual_enum = re.findall(r"([A-Z][A-Za-z0-9]*)\s*=\s*(\d+)", enum_match.group(1))
    expected_enum = [(pascal(f["name"]), str(f["id"])) for f in fields]
    if actual_enum != expected_enum:
        raise SystemExit("FrameFieldId enum differs from the 71-field wire schema")
    for marker in (
        "class FrameViewV1", "FrameValidation bind(", "read_scalar(",
        "read_optional_value_typed(", "read_optional_composite(", "struct FogDataV1",
        "value->payload.payload_bytes != sizeof(T)",
        "sizeof(FogDataV1) == 40", "offsetof(FogDataV1, environmental_start) == 16",
        "kExpectedValueTypes[expected_id] == 6u",
        "FrameError::InvalidFrameFlags", "frame->frame_flags != 0u",
        "FrameError::MisalignedDescriptor", "alignof(PavoGles2FrameV1)",
        "alignof(PavoFrameFieldV1)", "read_array_bytes(", "read_array_element_typed(",
        "read_composite(", "read_composite_header(", "read_nested_span(",
        "read_nested_element(", "struct NestedSliceRefV1",
        "struct HudBatchV1", "struct CloudsInputV1", "struct LightningInputV1",
        "struct ScreenQuadV1", "struct BorderDrawV1", "struct PostRequestV1",
        "sizeof(HudBatchV1) == 84", "sizeof(CloudsInputV1) == 88",
        "sizeof(LightningInputV1) == 16", "sizeof(ScreenQuadV1) == 200",
        "sizeof(BorderDrawV1) == 364", "sizeof(PostRequestV1) == 52",
        "offsetof(HudBatchV1, end_portal) == 36",
        "offsetof(CloudsInputV1, camera) == 24",
        "offsetof(BorderDrawV1, transforms) == 324",
        "offsetof(PostRequestV1, globals) == 16",
    ):
        if marker not in header:
            raise SystemExit(f"native Frame view is missing {marker}")

    if "reinterpret_cast<const T*>" in header or "const T** output" in header:
        raise SystemExit("native Frame view must copy Rust wire bytes instead of exposing aliased C++ object pointers")

    for marker in (
        "sizeof(PavoSliceV1) == 20",
        "alignof(PavoSliceV1) == 4",
        "offsetof(PavoSliceV1, data) == 0",
        "offsetof(PavoSliceV1, element_count) == 4",
        "offsetof(PavoSliceV1, element_stride) == 8",
        "offsetof(PavoSliceV1, element_type) == 12",
        "offsetof(PavoSliceV1, payload_bytes) == 16",
        "sizeof(PavoFrameFieldV1) == 28",
        "alignof(PavoFrameFieldV1) == 4",
        "offsetof(PavoFrameFieldV1, field_id) == 0",
        "offsetof(PavoFrameFieldV1, value_type) == 4",
        "offsetof(PavoFrameFieldV1, payload) == 8",
        "sizeof(PavoGles2FrameV1) == 48",
        "alignof(PavoGles2FrameV1) == 8",
        "offsetof(PavoGles2FrameV1, struct_size) == 0",
        "offsetof(PavoGles2FrameV1, abi_version) == 4",
        "offsetof(PavoGles2FrameV1, window_generation) == 8",
        "offsetof(PavoGles2FrameV1, frame_id) == 16",
        "offsetof(PavoGles2FrameV1, drawable_width) == 24",
        "offsetof(PavoGles2FrameV1, drawable_height) == 28",
        "offsetof(PavoGles2FrameV1, field_count) == 32",
        "offsetof(PavoGles2FrameV1, frame_flags) == 36",
        "offsetof(PavoGles2FrameV1, fields) == 40",
    ):
        if marker not in header:
            raise SystemExit(f"missing ARMv7 ABI assertion: {marker}")

    for marker in (
        "sizeof(PavoGles2FrameV1) == 40",
        "alignof(PavoGles2FrameV1) == 8",
        "offsetof(PavoGles2FrameV1, struct_size) == 0",
        "offsetof(PavoGles2FrameV1, abi_version) == 4",
        "offsetof(PavoGles2FrameV1, window_generation) == 8",
        "offsetof(PavoGles2FrameV1, frame_id) == 12",
        "offsetof(PavoGles2FrameV1, drawable_width) == 20",
        "offsetof(PavoGles2FrameV1, drawable_height) == 24",
        "offsetof(PavoGles2FrameV1, field_count) == 28",
        "offsetof(PavoGles2FrameV1, frame_flags) == 32",
        "offsetof(PavoGles2FrameV1, fields) == 36",
    ):
        if marker not in header:
            raise SystemExit(f"missing i686 ABI assertion: {marker}")

    bridge_h = (ROOT / "tools/gles2-hud-prototype/app/src/main/cpp/horizon_gles2_bridge.h").read_text(encoding="utf-8")
    bridge_cpp = (ROOT / "tools/gles2-hud-prototype/app/src/main/cpp/horizon_gles2_bridge.cpp").read_text(encoding="utf-8")
    for marker in (
        "*output = nullptr;", "*count = 0u;", "*stride = 0u;",
        "*byte_count = 0u;",
    ):
        if marker not in header:
            raise SystemExit(f"native FrameView output reset is missing {marker}")
    for marker in (
        "validate_composite_payload(expected_id, bytes_ptr, payload.payload_bytes)",
        "validate_hud_arena(", "validate_clouds_arena(",
        "validate_lightning_arena(", "validate_border_arena(",
        "validate_post_arena(", "validate_screen_quads(",
    ):
        if marker not in header:
            raise SystemExit(f"native nested Frame validation is missing {marker}")
    if "pavo_gles2_validate_frame_v1" not in bridge_h or "validate_frame(frame, expected_window_generation)" not in bridge_cpp:
        raise SystemExit("Frame v1 validator is not exposed through the native bridge")
    rust_patcher = RUST_ABI_PATCHER.read_text(encoding="utf-8")
    rust_patcher_test = (ROOT / "tools/test_android5_frame_v1_abi_patcher.py").read_text(encoding="utf-8")
    if "unsafe" in rust_patcher or "validate_frame(" in rust_patcher or "#![forbid(unsafe_code)]" not in rust_patcher_test:
        raise SystemExit("Rust FrameArena must stay safe and compile under forbid(unsafe_code)")
    cpp_test = CPP_ABI_TEST.read_text(encoding="utf-8")
    for marker in (
        "fn nested_slice_rejects_noncanonical_empty_and_unaligned_references()",
        "fn frame_v1_rejects_noncanonical_bool32_fields()",
        "payload.value_type == 6 &&\n                read_u32_le(&payload.bytes, 0).map_or(true, |value| value > 1)",
        "if payload.element_count == 0 && !payload.bytes.is_empty()",
        "nested_bytes(&[0u8; 16], 8, 0, 4)",
        "nested_bytes(&[0u8; 16], 4, 1, 4)",
    ):
        if marker not in rust_patcher:
            raise SystemExit(f"Rust Frame v1 regression coverage is missing {marker}")
    if "offsets.try_reserve_exact(FIELD_COUNT)" in rust_patcher:
        raise SystemExit("FrameArena offsets must remain a fixed stack array, not another heap allocation")
    for marker in (
        "#[cfg(test)]\n    offsets: [usize; FIELD_COUNT]",
        "fn write_test_fixture(&self, path: &std::path::Path)",
        "output.write_all(b\"PAVOFV1\\\\0\")?;",
        "output.write_all(&self.descriptor.struct_size.to_le_bytes())?;",
        "output.write_all(&self.descriptor.abi_version.to_le_bytes())?;",
        "output.write_all(&self.descriptor.frame_flags.to_le_bytes())?;",
        "for chunk in &self._storage {{ output.write_all(&chunk.0)?; }}",
        "let Ok(path) = std::env::var(\"PAVO_FRAME_V1_FIXTURE\") else {{ return; }};",
        "use crate::frame::Frame;",
        "fn preflight_colored_light_count(count: usize) -> Result<(), FrameError>",
        "preflight_colored_light_count(frame.colored_lights.len())?;",
        "pub const MAX_EMISSIVE_LAYERS: usize = {max_emissive_layers};",
        "fn preflight_emissive_layer_count(count: usize) -> Result<(), FrameError>",
        "preflight_emissive_layer_count(frame.emissive_layers.len())?;",
        "emissive_layer_encoder_accepts_thirty_two_and_rejects_thirty_three",
        "OwnedFrameField::new(46, 32, vec![0u8; 32 * 16]).is_ok()",
        "OwnedFrameField::new(46, 33, vec![0u8; 33 * 16])",
        "fn colored_light_encoder_accepts_sixteen_and_rejects_seventeen()",
        "let colored_lights = [[",
        "colored_lights: &colored_lights",
        "let lightning_bolts = [crate::gfx::lightning::Bolt",
        "let cloud_texture = (2u32, 1u32, vec![true, false]);",
        "let clouds = crate::clouds::Input",
        "clouds: Some(clouds), lightning, additive: &additive_vertices",
        "let mut hud = HudBatch",
        "hud.vertices.push(crate::hud::HudVertex",
        "hud.patches.push(crate::font::Patch",
        "hud.blends.push((0..1, crate::hud::Blend::Depth",
        "hud: &hud",
        "let effects = vec![String::from(\"minecraft:foo\"), String::from(\"minecraft:bar\")];",
        "menu_blur_radius: 1.5,",
        "camera_block_pos: [1, 2, 3], glint_alpha: 0.25,",
        "lightning, additive: &additive_vertices",
        "see_through: &see_through_vertices",
        "celestial: &celestial_vertices",
        "hand: &hand_vertices",
        "pack: crate::gfx::pack_uniforms::PackInputs::default()",
        "use glam::{{DVec3, Mat4}};",
        "let arena = encode_frame(&frame, 19, 0x1020_3040_5060_7080, 320, 240, 1).unwrap();",
        "arena.write_test_fixture(Path::new(&path)).unwrap();",
    ):
        if marker not in rust_patcher:
            raise SystemExit(f"real Rust Frame v1 cross-language fixture is missing {marker}")
    if "pub use crate::gfx::Frame;" not in rust_patcher_test:
        raise SystemExit("Frame v1 patcher fixture must compile the crate::frame::Frame re-export")
    for marker in ("pub mod dynamic_light {", "pub const MAX: usize = 16;", "pub type Colored = [[f32; 4]; 2];"):
        if marker not in rust_patcher_test:
            raise SystemExit(f"Frame v1 patcher mock crate is missing the colored-light type contract: {marker}")
    if 'fixture_env.pop("PAVO_FRAME_V1_FIXTURE", None)' not in rust_patcher_test:
        raise SystemExit("Mock Frame patcher tests must never emit the cross-language fixture")
    cpp_fixture = CPP_RUST_FIXTURE_TEST.read_text(encoding="utf-8")
    for marker in (
        "FrameViewV1 view;", "view.bind(&descriptor, generation)",
        "read_scalar_typed(id, type, &actual)",
        "struct_size != sizeof(PavoGles2FrameV1) || abi_version != kAbiVersion",
        "storage_size > kMaxFrameBytes || (storage_size & 7u) != 0u",
        "std::vector<std::uint64_t> storage_words((storage_size + 7u) / 8u)",
        "record.offset < previous_end",
        "FrameFieldId::Camera, 12u", "FrameFieldId::Yaw, 1u",
        "FrameFieldId::Pitch, 1u", "FrameFieldId::FovDegrees, 1u",
        "FrameFieldId::Eye, 12u", "FrameFieldId::EyeRotation, 7u",
        "FrameFieldId::FirstPerson, 6u", "FrameFieldId::Bob, 14u",
        "FrameFieldId::Spin, 14u", "FrameFieldId::Sky, 15u",
        "std::memcmp(actual.data(), expected.data(), sizeof(actual))",
        "const auto& colored_lights = records[44];",
        "expected_colored_light",
        "field 35 direct HUD composite shape",
        "field 29 direct outline record shape",
        "debug field direct record shape",
        "direct entity-group quad bytes differ from the expected 44-byte vertex",
        "field 41 direct entity-span record shape",
        "field 42 complete weather quad shape",
        "field 42 weather quad vertex differs from the expected 80-byte record",
        "field 47 direct clouds composite shape",
        "field 48 direct lightning composite shape",
        "field 56 direct screen-quad record shape",
        "field 58 direct border composite shape",
        "field 71 direct post-effects composite shape",
        "validate_resource_case(9u, 0u, 0u, valid_portal_rects",
        "End Portal preflight must reject atlas rectangles extending beyond normalized bounds",
        "crumbling preflight must reject a missing destroy-stage sprite rectangle",
        "Energy Swirl preflight must fail closed when the live atlas cannot be sampled exactly",
        "Energy Swirl preflight must accept valid packed atlas metadata when capability is available",
        "malformed_descriptor.field_count = kFieldCount - 1u",
        "malformed_fields[0].payload.payload_bytes = 23u",
        "malformed_fields[0].payload.element_count = std::numeric_limits<std::uint32_t>::max()",
    ):
        if marker not in cpp_fixture:
            raise SystemExit(f"C++ FrameViewV1 Rust fixture test is missing {marker}")
    frame_workflow = FRAME_V1_WORKFLOW.read_text(encoding="utf-8")
    for marker in (
        "PAVO_FRAME_V1_FIXTURE: ${{ runner.temp }}/pavo-frame-v1-rust.bin",
        "tools/gles2-hud-prototype/app/src/test/cpp/horizon_gles2_frame_v1_rust_fixture_test.cpp",
        '"$RUNNER_TEMP/frame-v1-rust-cpp-test" "$RUNNER_TEMP/pavo-frame-v1-rust.bin"',
    ):
        if marker not in frame_workflow:
            raise SystemExit(f"Frame v1 cross-language test is not connected to host CI: {marker}")
    for marker in (
        "colored_lights.payload.element_count = 0u",
        "colored_lights.payload.element_count = 16u",
        "colored_lights.payload.element_count = 17u",
        "too_many_colored_lights.error == FrameError::FieldTooLarge",
        "too_many_colored_lights.field_id == 45u",
        "emissive_layers.payload.element_count = 32u",
        "emissive_layers.payload.element_count = 33u",
        "too_many_emissive_layers.error == FrameError::FieldTooLarge",
        "too_many_emissive_layers.field_id == 46u",
        "frame.frame_flags = 1u;",
        "fields[1].payload.payload_bytes += sizeof(std::uint32_t)",
        "fields[17].payload.payload_bytes += sizeof(std::uint32_t)",
        "const std::array<std::uint32_t, 14> boolean_fields",
        "invalid_bool = 2u",
        "FrameError::InvalidFrameFlags",
        "assert(!view.bind(&invalid_rebind, 9u));",
        "assert(view.field(FrameFieldId::Yaw) == nullptr);",
        "assert(hud_arena == nullptr && hud_arena_bytes == 0u);",
        "nullptr, &hud_arena_bytes",
        "nullptr, &nested_bytes",
        "nullptr,",
        "assert(nested_vertices == nullptr && nested_bytes == 0u);",
        "assert(outline_bytes == nullptr && outline_count == 0u && outline_stride == 0u);",
        "assert(dynamic_light_count == 0u);",
        "FrameError::MisalignedDescriptor",
        "unaligned_descriptor + 1u",
        "misaligned_fields_frame.fields",
        "nested_span(payload, sizeof(payload), 8u, 0u, 4u",
        "nested_span(payload, sizeof(payload), 4u, 1u, 4u",
        "nested_span(payload, sizeof(payload), 8u, 1u, 4u",
        "noncanonical_gap",
        "dirty_border_padding",
    ):
        if marker not in cpp_test:
            raise SystemExit(f"native C++ Frame v1 regression coverage is missing {marker}")

    native_build = (ROOT / "patches/horizon-078/gles2-native-build.py").read_text(encoding="utf-8")
    for marker in (
        "pub fn decode_lightning(",
        "const MAX_LIGHTNING_BOLTS: usize = 32",
        "nested_bytes(bytes, offset, count, 32)",
        "lightning_decoder_reads_seeded_bolts_and_white_uv_from_nested_frame_field",
        "lightning_decoder_rejects_bad_counts_uvs_and_unbounded_bolt_lists",
    ):
        if marker not in rust_patcher:
            raise SystemExit(f"Rust Frame v1 lightning decoder is missing {marker}")
    for marker in (
        "decode_frame_v1_lightning(",
        "native_frame_fields.field(48)?, 48",
        "build_lightning_triangles(",
        "lightning_scratch: Vec<super::gles2_native::Gles2EntityVertex>",
    ):
        if marker not in native_build:
            raise SystemExit(f"Native Frame v1 lightning consumer is missing {marker}")
    for marker in (
        "pub fn decode_border_draw(",
        "typed_border_decoder_preserves_vertex_transforms_and_ordered_sides",
        "if offset != 368 || (offset & 7) != 0",
        "bytes[364..368].iter().any(|byte| *byte != 0)",
        "let end = (offset as usize).checked_add((count as usize).checked_mul(4)",
    ):
        if marker not in rust_patcher:
            raise SystemExit(f"Host-testable typed Frame v1 border decoder is missing {marker}")
    for marker in ("if (offset != 368u || (offset & 7u))", "if (b[364] || b[365] || b[366] || b[367])"):
        if marker not in header:
            raise SystemExit(f"Native C++ Frame v1 border validator is missing {marker}")
    for marker in (
        "pub(crate) struct FrameV1Border",
        "pub(crate) fn decode_frame_v1_border(",
        "gles2_frame_v1::decode_border_draw(bytes, field.element_count)",
        "border_decoder_preserves_vertices_transforms_and_unique_side_order",
        "border_decoder_accepts_canonical_empty_sides_and_absent_field",
        "border_decoder_rejects_bad_metadata_non_finite_values_and_noncanonical_sides",
        "native_frame_fields.field(58)?",
        "self.renderer.prepare_border(&border.vertices, border.rebuilt)?;",
        "self.renderer.draw_border(",
        "horizon_client_render::gles2_frame_v1::decode_border_draw(bytes, field.element_count)",
        "field.payload_bytes > 384",
        "forcefield_mip_chain_tests",
    ):
        if marker not in native_build:
            raise SystemExit(f"Native Frame v1 border decoder/consumer is missing {marker}")
    lightning_installer = (ROOT / "patches/horizon-078/gles2-lightning-module.py").read_text(encoding="utf-8")
    lightning_module = (ROOT / "patches/horizon-078/gles2_lightning.rs").read_text(encoding="utf-8")
    if ("pub mod gles2_lightning;" not in lightning_installer
            or "pub const MAX_LIGHTNING_BOLTS: usize = 32" not in lightning_module
            or "build_triangle_positions" not in lightning_module):
        raise SystemExit("CPU-only host-testable GLES2 lightning geometry module is missing")
    view_start = native_build.find("pub(crate) struct NativeFrameFieldViewV1 {")
    view_end = native_build.find("\n}", view_start)
    if view_start < 0 or view_end < 0:
        raise SystemExit("Native Frame v1 field-view declaration is missing")
    view_prefix = native_build[max(0, view_start - 96):view_start]
    view_decl = native_build[view_start:view_end]
    if "#[derive(Clone, Copy)]" in view_prefix or "pub(crate) data:" in view_decl:
        raise SystemExit("Native Frame v1 borrowed field views must not be Copy or expose raw pointers outside their owner module")
    if "fields: [NativeFrameFieldViewV1; 71]" not in native_build or "std::array::from_fn(|_| NativeFrameFieldViewV1 {" not in native_build:
        raise SystemExit("Native Frame v1 field-view table must own non-Copy entries tied to FrameArena")
    native_renderer_cpp = (ROOT / "tools/gles2-hud-prototype/app/src/main/cpp/gles2_terrain_renderer.cpp").read_text(encoding="utf-8")
    for marker in (
        "glDepthFunc((see_through || celestial) ? GL_ALWAYS : GL_GEQUAL);",
        "glDepthMask(!additive && !see_through && !entity_shadow && !translucent_item && !celestial && !crumbling && !has_energy_swirl);",
        "glEnable(GL_BLEND);",
    ):
        if marker not in native_renderer_cpp:
            raise SystemExit(f"Native see-through depth/blend semantics changed: {marker}")
    translucent_at = native_renderer_cpp.find("const char* kTranslucentFragmentShader")
    translucent_end = native_renderer_cpp.find(')GLSL";', translucent_at)
    if translucent_at < 0 or translucent_end < 0:
        raise SystemExit("Native entity fragment shader source is missing")
    translucent_shader = native_renderer_cpp[translucent_at:translucent_end]
    if "overlay == 2.0" not in translucent_shader or "light = vec3(1.0);" not in translucent_shader:
        raise SystemExit("TEXT_SEE_THROUGH layer 2 must remain unlit in the native entity shader")
    for marker in (
        "if (overlay == 1.0 || overlay == 8.0)",
        "if (overlay >= 16.0 && overlay < 32.0)",
        "white_overlay_alpha(overlay - 16.0)",
        "color.rgb = mix(overlay_color.rgb, color.rgb, overlay_color.a);",
    ):
        if marker not in native_renderer_cpp:
            raise SystemExit(f"Native entity shader no longer implements vanilla hand hurt/white-flash overlays: {marker}")
    shader_pack_source = (ROOT / "upstream/horizon-078/crates/horizon-client/src/game/shader_packs.rs").read_text(encoding="utf-8")
    name_tag_source = (ROOT / "upstream/horizon-078/crates/horizon-client/src/game/names.rs").read_text(encoding="utf-8")
    for marker in (
        "FADED,\n                true,\n                2,\n                0,\n                NAME_TAG_UNIT,\n                see_through,",
        "layer: text_layer,",
    ):
        if marker not in name_tag_source:
            raise SystemExit(f"Pinned name-tag see-through layer contract changed: {marker}")
    for marker in (
        "if picked.is_empty() {",
        "return PackInputs::default();",
        "biome: biome.map_or(-1, i32::from)",
        "biome_known: biome.is_some()",
    ):
        if marker not in shader_pack_source:
            raise SystemExit(f"Pinned shader-pack activity sentinel changed: {marker}")
    hud_adapter = (ROOT / "patches/horizon-078/gles2-hud-adapter.py").read_text(encoding="utf-8")
    for marker in (
        "pub has_custom_text_shader: bool",
        "has_custom_text_shader: atlas.text_shader.is_some()",
        "assert_eq!(frame.has_custom_text_shader, atlas.text_shader.is_some());",
        "pub fn rebind_frame_v1<'a, 'b>(",
        "pub base_patch_count: usize",
        "pub animation_state_count: usize",
        "frame_v1_rebind_uses_wire_vertices_and_explicit_blend_runs",
        "frame_v1_rebind_rejects_base_patch_count_drift",
    ):
        if marker not in hud_adapter:
            raise SystemExit(f"GLES2 HUD adapter loses custom text shader capability: {marker}")
    for marker in (
        "pub(crate) fn decode_frame_v1_entity_vertices(",
        "pub(crate) fn decode_frame_v1_dynamic_lights(",
        "decode_frame_v1_entity_vertices(native_frame_fields.field(39)?, 39)",
        "decode_frame_v1_entity_vertices(native_frame_fields.field(49)?, 49)",
        "decode_frame_v1_entity_vertices(native_frame_fields.field(50)?, 50)",
        "decode_frame_v1_dynamic_lights(native_frame_fields.field(44)?)",
        "horizon_client_render::gles2_frame_v1::decode_entity_vertices(bytes, field.element_count)",
        "horizon_client_render::gles2_frame_v1::decode_dynamic_lights(bytes, field.element_count)",
    ):
        if marker not in native_build:
            raise SystemExit(f"Frame v1 native entity decoder is missing {marker}")
    for marker in (
        "pub(crate) fn decode_frame_v1_f64x3(",
        "pub(crate) struct FrameV1PlayerCamera",
        "#[allow(dead_code)]\n#[derive(Clone, Copy, Debug, PartialEq)]\npub(crate) struct FrameV1PlayerCamera",
        "pub(crate) fn decode_frame_v1_player_camera(",
        "eye: decode_frame_v1_f64x3(eye, 5)",
        "eye_rotation: decode_frame_v1_f32x2(eye_rotation, 6)",
        "first_person: decode_frame_v1_bool32(first_person, 7)",
        "decode_frame_v1_player_camera(\n            native_frame_fields.field(5)?, native_frame_fields.field(6)?, native_frame_fields.field(7)?,",
        "player_camera: Option<super::gles2_native::FrameV1PlayerCamera>",
        "#[allow(dead_code)]\n    player_camera: Option<super::gles2_native::FrameV1PlayerCamera>",
        "self.player_camera = Some(frame_player_camera)",
        "if !frame_hand.is_empty() {",
        "decode_frame_v1_f64x3(native_frame_fields.field(1)?, 1)",
        "decode_frame_v1_f32(native_frame_fields.field(2)?, 2)",
        "decode_frame_v1_f32(native_frame_fields.field(3)?, 3)",
        "decode_frame_v1_f32(native_frame_fields.field(4)?, 4)",
        "decode_frame_v1_f32_array::<16>(native_frame_fields.field(8)?, 8)",
        "decode_frame_v1_f32_array::<16>(native_frame_fields.field(9)?, 9)",
        "decode_frame_v1_f32(native_frame_fields.field(14)?, 14)",
        "decode_frame_v1_f32(native_frame_fields.field(16)?, 16)",
        "decode_frame_v1_bool32(native_frame_fields.field(20)?, 20)",
        "horizon_client_render::gfx::View::screen(",
        "frame_view.view_proj(frame_bob * frame_spin)",
        "frame_sky.fog_color, frame_distance,",
        "let resolved_frame_fog = native_frame_fog(",
        "let native_fog_range = resolved_frame_fog.range;",
        "let native_fog_color = resolved_frame_fog.color;",
    ):
        if marker not in native_build:
            raise SystemExit(f"Frame v1 camera/projection consumer is missing {marker}")
    for marker in (
        "fn player_camera_decoder_preserves_eye_rotation_and_first_person()",
        "fn player_camera_decoder_rejects_malformed_fields_instead_of_defaulting()",
    ):
        if marker not in native_build:
            raise SystemExit(f"Frame v1 player-camera regression coverage is missing {marker}")
    for source, markers, label in (
        (upstream_gfx + "\n" + upstream_frame, ("pub eye: DVec3", "pub eye_rotation: [f32; 2]", "pub first_person: bool"), "pinned Frame camera fields"),
        (upstream_pack_uniforms, ("let [yaw, pitch] = frame.eye_rotation.map(f32::to_radians)", '"eyePosition" => v3(frame.eye.as_vec3())', '"relativeEyePosition" => v3((frame.camera - frame.eye).as_vec3())', '"firstPersonCamera" => Value::i(&[i32::from(frame.first_person)])'), "pinned shader-pack camera uniforms"),
        (upstream_hud_overlays, ("if i.first_person {", "out.extend(spyglass(w, h, *scope_scale));"), "pinned first-person camera overlays"),
        (upstream_game, ("|| !self.camera_type.first_person()", "self.hand_geometry(camera_alpha)", "self.item_activation_geometry(camera_alpha as f32, view, aspect, &mut hand)"), "pinned Game hand batch construction"),
        (upstream_totem, ("if self.ui.hide_gui {", "self.item_activation.active()", "self.submit_item_lit(&state, to_world * pose, vertex_light(0xFF), lights, out);"), "pinned third-person item-activation geometry"),
    ):
        for marker in markers:
            if marker not in source:
                raise SystemExit(f"{label} no longer contains {marker}")

    # Field 19 must reuse Horizon's exact SectionOcclusionGraph and carry the
    # same SectionKey visibility set through the native GLES2 draw path.
    cave_field = next((field for field in fields if field["id"] == 19), None)
    if cave_field is None or cave_field["name"] != "cave_culling" or cave_field["value_type"] != "BOOL32":
        raise SystemExit("Frame v1 field 19 must remain the cave_culling BOOL32 toggle")
    for marker in (
        "pub visibility: u64,",
        "VisGraph: bit `a * 6 + b` is set when faces `a` and `b`",
    ):
        if marker not in upstream_mesher:
            raise SystemExit(f"upstream SectionMesh cave metadata contract is missing {marker}")
    for marker in (
        "let cave_culling = self.settings.horizon.cave_culling",
        "&& !self",
        "cave_culling,",
    ):
        if marker not in upstream_game:
            raise SystemExit(f"Game::frame cave-culling construction is missing {marker}")
    game_object_patcher = (ROOT / "patches/horizon-078/renderer-game-object.py").read_text(encoding="utf-8")
    for marker in (
        "GameRendererBackend::update_occlusion(",
        "camera.to_array(),",
        "(self.streaming.radius * 16) as f32,",
        "Game cave-occlusion backend dispatch",
    ):
        if marker not in game_object_patcher:
            raise SystemExit(f"Game cave-culling backend migration is missing {marker}")
    for marker in (
        "self.occlusion.set(key, mesh.visibility)",
        "let culling = !frame.title && frame.cave_culling",
        "self.start_occlusion(camera, frame.detail_distance)",
        "|k| !culling || reachable.contains(k)",
    ):
        if marker not in upstream_gfx:
            raise SystemExit(f"upstream renderer cave graph consumption is missing {marker}")
    for marker in (
        "const STEPS: [(i32, i32, i32); 6]",
        "const DISTANT_SECTIONS: i32 = 60 >> 4",
        "const DISTANT_SQR: f64 = 3600.0",
        "fn seed_outside(",
        "fn propagate(",
        "fn sees_camera(",
        "fn walk(",
        "pub fn update(&mut self, camera: DVec3, radius: i32)",
        "fn propagate_changes(&mut self, camera: DVec3)",
        "pub fn contains(&self, key: SectionKey)",
        "self.graph.as_ref().is_none_or(|g| g.contains(key))",
    ):
        if marker not in upstream_occlusion:
            raise SystemExit(f"upstream cave-occlusion traversal contract is missing {marker}")

    game_backend_patcher = (ROOT / "patches/horizon-078/renderer-gles2-game-backend.py").read_text(encoding="utf-8")
    stream_adapter_patcher = (ROOT / "patches/horizon-078/gles2-native-stream-adapter.py").read_text(encoding="utf-8")
    lod_cutout_patcher = (ROOT / "patches/horizon-078/gles2-native-lod-cutout.py").read_text(encoding="utf-8")
    native_renderer_header = (ROOT / "tools/gles2-hud-prototype/app/src/main/cpp/gles2_terrain_renderer.h").read_text(encoding="utf-8")
    visibility_header = (ROOT / "tools/gles2-hud-prototype/app/src/main/cpp/gles2_section_visibility.h").read_text(encoding="utf-8")
    for marker in (
        "visibility: u64,",
        "horizon_client_render::gfx::occlusion::Occlusion",
        "occlusion: Option<horizon_client_render::gfx::occlusion::Occlusion>",
        "Occlusion::new(\n                min_y, sections as i32,",
        "occlusion.set((key[0], key[1], key[2]), replacement.visibility);",
        "occlusion.update(glam::DVec3::from_array(camera), (distance / 16.0) as i32 + 2);",
        "if occlusion.contains((key[0], key[1], key[2]))",
        "let y = i64::from(key[1]);",
        "let offset = i64::from(key[1]);",
        "let frame_cave_culling = super::gles2_native::decode_frame_v1_bool32(native_frame_fields.field(19)?, 19)?;",
        "self.prepare_visible_sections(frame_cave_culling)?;",
        "visible_keys_ptr, visible_keys.len(), i32::from(apply_visibility)",
        "&self.visible_section_keys, self.apply_occlusion,",
        "world_min_y: i32,",
        "self.detail_min_y,",
        "world_min_y,",
        "checked_add(std::mem::size_of::<u64>())",
    ):
        if marker not in native_build:
            raise SystemExit(f"GLES2 Runtime cave-occlusion handoff is missing {marker}")
    cached_section = re.search(r"struct CachedSection\s*\{(.*?)\n\}", native_build, re.S)
    upload_mesh = re.search(
        r"pub\(crate\) fn upload_horizon_section\(.*?\n    \}\n",
        native_build,
        re.S,
    )
    if not cached_section or "visibility: u64" not in cached_section.group(1):
        raise SystemExit("GLES2 CachedSection must retain the exact SectionMesh VisGraph mask")
    if not upload_mesh or "mesh.visibility" not in upload_mesh.group(0):
        raise SystemExit("GLES2 section upload must forward SectionMesh.visibility into the recovery cache")
    if 'Some("the chunk visibility graph and cave-occlusion traversal")' in native_build or "else if frame.cave_culling {" in native_build:
        raise SystemExit("GLES2 field19 must no longer be rejected by the preflight gate")
    render_start = native_build.index("pub(crate) fn render_terrain_and_hud(")
    prepare_position = native_build.find("self.prepare_visible_sections(frame_cave_culling)?;", render_start)
    clear_position = native_build.find("self.begin_frame(generation, frame_clear)?;", render_start)
    if prepare_position < 0 or clear_position < 0 or prepare_position > clear_position:
        raise SystemExit("GLES2 cave-occlusion visible set must be prepared before framebuffer clear")

    for marker in (
        '"pub mod occlusion;\\n"',
        "Expose Horizon's exact cave-occlusion graph to the native Runtime",
    ):
        if marker not in game_backend_patcher:
            raise SystemExit(f"native backend must expose and reuse upstream Occlusion: {marker}")
    for marker in (
        "fn update_native_occlusion(",
        "self.update_occlusion(generation, camera, distance)",
        "block-space minimum Y and section count",
        "zero-based section index from this minimum",
    ):
        if marker not in stream_adapter_patcher:
            raise SystemExit(f"native terrain adapter does not forward cave-occlusion updates: {marker}")
    for marker in (
        "occlusion.remove_column(x, z);",
        "occlusion.clear();",
        "horizon_client_render::mesher::ALL_VISIBLE",
    ):
        if marker not in lod_cutout_patcher:
            raise SystemExit(f"LOD retirement must keep the vanilla cave graph synchronized: {marker}")
    for marker in (
        "const std::int32_t (*visible_keys)[3]",
        "std::size_t visible_key_count",
        "bool apply_visibility",
        "std::int32_t world_min_y",
    ):
        if marker not in native_renderer_header or marker not in native_renderer_cpp:
            raise SystemExit(f"native GLES2 draw contract is missing visible-key filtering: {marker}")
    for marker in (
        "pavo::section_key_is_visible(",
        "if (!section_is_visible(entry.first)) continue;",
        "static_cast<double>(world_min_y) + static_cast<double>(entry.first[1]) * kSectionSize",
    ):
        if marker not in native_renderer_cpp:
            raise SystemExit(f"native GLES2 terrain loop is not applying the vanilla visible set: {marker}")
    for marker in (
        "inline bool section_key_is_visible(",
        "while (low < high)",
        "candidate[0] == key[0] && candidate[1] == key[1] && candidate[2] == key[2]",
    ):
        if marker not in visibility_header:
            raise SystemExit(f"native sorted visible-key lookup is incomplete: {marker}")
    for marker in (
        "section_key_is_visible(visible_sections, 3u, visible_first)",
        "section_key_is_visible(visible_sections, 3u, hidden_section)",
        "section_key_is_visible(nullptr, 0u, visible_first)",
    ):
        if marker not in CPP_ABI_TEST.read_text(encoding="utf-8"):
            raise SystemExit(f"native visible-key regression test is missing {marker}")

    game_backend_template = (ROOT / "patches/horizon-078/game/gles2_game_backend.rs").read_text(encoding="utf-8")
    if "layout.min_y(), layout.sections() as u32" not in game_backend_template:
        raise SystemExit("GLES2 Game backend must use the public ColumnLayout min_y()/sections() accessors")
    native_game_backend_patcher = (ROOT / "patches/horizon-078/renderer-native-game-backend.py").read_text(encoding="utf-8")
    if "backend, generation, -64, 24," not in native_game_backend_patcher:
        raise SystemExit("native world-layout contract test must use block-space min_y and 24 section slots")

    render_end = native_build.index("pub(crate) fn update_lightmap(", render_start)
    render_method = native_build[render_start:render_end]
    for duplicate_input in (
        "mvp: &[f32; 16]", "camera: &[f64; 3]", "fog_color: &[f32; 4]",
        "fog_range: &[f32; 2]", "max_distance: f32",
    ):
        if duplicate_input in render_method:
            raise SystemExit(f"render_terrain_and_hud still accepts duplicate external Frame input {duplicate_input}")
    for marker in (
        "decode_frame_v1_f32(native_frame_fields.field(36)?, 36)",
        "decode_frame_v1_f32(native_frame_fields.field(37)?, 37)",
        "decode_frame_v1_bool32(native_frame_fields.field(38)?, 38)",
        "decode_frame_v1_bool32(native_frame_fields.field(23)?, 23)",
        "decode_frame_v1_optional_f32x4(native_frame_fields.field(24)?, 24)",
        "decode_frame_v1_f32(native_frame_fields.field(13)?, 13)",
        "decode_frame_v1_bool32(native_frame_fields.field(15)?, 15)",
        "let frame_distant_terrain =",
        "decode_frame_v1_bool32(native_frame_fields.field(21)?, 21)",
        "decode_frame_v1_bool32(native_frame_fields.field(22)?, 22)",
        "gles2_fog_culled_section_distance(",
        "frame_skybox, frame_end_sky, frame_distant_terrain",
        "!self.cached_lods.is_empty() || !self.retiring_lods.is_empty()",
        "frame_section_distance, chunk_fade_ms, true, false",
        "frame_section_distance, chunk_fade_ms, false, true",
        "decode_frame_v1_bool32(native_frame_fields.field(17)?, 17)",
        "decode_frame_v1_optional_f32x2(native_frame_fields.field(25)?, 25)",
        "decode_frame_v1_f32x3(native_frame_fields.field(26)?, 26)",
        "decode_frame_v1_optional_fogdata(native_frame_fields.field(27)?, 27)",
        "decode_frame_v1_sky(native_frame_fields.field(10)?, 10)",
        "decode_frame_v1_f32x2(native_frame_fields.field(64)?, 64)",
        "decode_frame_v1_f32(native_frame_fields.field(65)?, 65)",
        "decode_frame_v1_f32(native_frame_fields.field(66)?, 66)",
        "decode_frame_v1_f32(native_frame_fields.field(67)?, 67)",
        "size_of::<Gles2WeatherVertex>() == 56",
        "offset_of!(Gles2WeatherVertex, light_color) == 40",
        "let frame_lightmap = horizon_client_render::gles2_lightmap::build(",
        "&frame_sky, frame_darkness[1], (gamma - frame_darkness[0]).max(0.0), frame_night_vision,",
        "decode_frame_v1_weather_vertices_into(",
        "self.update_lightmap(generation, &frame_lightmap)?;",
        "frame_glint_alpha, frame_glint_ticks",
        "frame_nether_lighting",
        "if frame_end_sky",
        "if let Some(uv) = frame_end_sky_sprite",
    ):
        if marker not in native_build:
            raise SystemExit(f"Frame v1 scalar field consumer is missing {marker}")
    lightmap_build_at = native_build.find("let frame_lightmap = horizon_client_render::gles2_lightmap::build(")
    weather_stage_at = native_build.find("decode_frame_v1_weather_vertices_into(", lightmap_build_at)
    weather_prepare_at = native_build.find("self.renderer.prepare_weather(&self.weather_scratch)?;", weather_stage_at)
    lightmap_upload_at = native_build.find("self.update_lightmap(generation, &frame_lightmap)?;", weather_prepare_at)
    frame_clear_at = native_build.find("self.begin_frame(generation, frame_clear)?;", lightmap_upload_at)
    if not (0 <= lightmap_build_at < weather_stage_at < weather_prepare_at < lightmap_upload_at < frame_clear_at):
        raise SystemExit("Frame v1 weather lightmap staging/upload must finish before framebuffer clear")
    for marker in (
        "fn native_frame_fog(",
        "if let Some(fog) = fog",
        "fog.environmental_start, fog.environmental_end, fog.render_distance_start, fog.render_distance_end",
        "else if underwater",
        "[water_fog[0], water_fog[1], water_fog[2], 1.0]",
        "[sky_fog[0], sky_fog[1], sky_fog[2], 1.0]",
        "fn underwater_frames_use_water_fog_without_requiring_a_water_plane()",
        "fn explicit_fog_data_takes_precedence_over_underwater_defaults()",
        "fn dry_frames_use_environment_and_render_distance_fog()",
        "fn gles2_fog_culled_section_distance(",
        "fn opaque_nether_fog_reduces_near_section_distance_conservatively()",
        "fn distant_terrain_or_live_lod_tiles_keep_the_full_radius()",
        "fn non_nether_non_atmospheric_or_sky_passes_keep_the_full_radius()",
        "fn translucent_or_disabled_fog_and_unknown_vertical_bounds_fail_closed()",
        "&native_fog_color, &native_fog_range",
    ):
        if marker not in native_build:
            raise SystemExit(f"Frame v1 fog semantics or renderer consumption is missing {marker}")
    for source, markers, label in (
        (upstream_gfx, ("fn fog_culled_radius(", "struct FogCullCover", "distant_terrain: frame.distant_terrain", "fn fog_is_only_cover(", "fog_culled_radius(frame.detail_distance, frame.fog.as_ref(), own_fog)"), "pinned fog-culling policy"),
        (upstream_game, ("distant_terrain: self.lod.is_some()", "skybox: self.dim == Dim::Overworld && self.settings.horizon.sky", "environment_fog: (self.dim == Dim::Nether).then_some((sky.fog_start, sky.fog_end))", "fog: Some(self.frame_fog(camera, &sky, biome, water_fog))"), "Game::frame distant-terrain/fog construction"),
        (upstream_resident, ("pub fn visible(", "let near = in_view_distance(from, radius, column.x, column.z);"), "resident horizontal section visibility"),
        (upstream_streaming, ("pub fn in_view_distance(", "dx * dx + dz * dz < i64::from(radius) * i64::from(radius)"), "horizontal chunk-radius contract"),
    ):
        for marker in markers:
            if marker not in source:
                raise SystemExit(f"{label} no longer contains {marker}")
    frame_abi_source = RUST_ABI_PATCHER.read_text(encoding="utf-8")
    for marker in (
        "pub fn decode_entity_vertices(",
        "const STRIDE: usize = 44;",
        "pub fn decode_dynamic_lights(",
        "pub fn decode_colored_lights_into(",
        "colored_light_decoder_preserves_camera_relative_vec4_pairs_without_allocating",
        "colored_light_decoder_rejects_wrong_stride_oversized_count_and_invalid_values",
        "pub fn decode_f32_scalar(",
        "pub fn decode_bool32(",
        "pub fn decode_optional_f32x4(",
        "frame_v1_scalar_decoders_validate_finite_values_and_canonical_bool32",
        "frame_v1_optional_f32x4_decoder_preserves_absent_and_present_values",
        "pub fn decode_optional_f32x2(",
        "pub fn decode_f32x3(",
        "pub fn decode_f64x3(",
        "f64_camera_decoder_preserves_world_precision_and_rejects_invalid_values",
        "pub fn decode_optional_fogdata(",
        "fog_wire_decoders_preserve_optional_and_fixed_values",
        "fog_wire_decoders_reject_bad_lengths_and_non_finite_values",
        "pub fn decode_f32x2(",
        "pub fn decode_sky_v1(",
        "sky_v1_decoder_maps_all_32_values_to_the_upstream_sky_record",
        "sky_v1_and_f32x2_decoders_reject_bad_lengths_and_non_finite_values",
        "const STRIDE: usize = 16;",
        "entity_vertex_decoder_round_trips_the_complete_wire_record",
        "entity_vertex_decoder_rejects_wrong_count_and_truncated_records",
        "dynamic_light_decoder_rejects_more_than_the_native_sixteen_light_limit",
        "pub const MAX_DYNAMIC_LIGHTS: usize = {max_dynamic_lights};",
        "fn preflight_dynamic_light_count(count: usize)",
        "fn checked_wire_count(count: usize)",
        "fn checked_wire_bytes(count: usize, stride: usize)",
        "pub const MAX_SCREEN_QUADS: usize = {max_screen_quads};",
        "fn reserve_wire_bytes(out: &mut Vec<u8>, additional: usize)",
        "fn reserve_wire_records(out: &mut Vec<u8>, count: usize, stride: usize)",
        "fn preflight_screen_quads(total_payload_bytes: usize, count: usize)",
        "if count > MAX_SCREEN_QUADS {{ return Err(FrameError::InvalidCount); }}",
        "if bytes.len() / 200 > MAX_SCREEN_QUADS {{ return Err(FrameError::InvalidCount); }}",
        "out.try_reserve_exact(additional)",
        "self.bytes.try_reserve_exact(aligned - self.bytes.len())",
        "self.bytes.try_reserve_exact(bytes.len())",
        "storage.try_reserve_exact(storage_len)",
        "let mut offsets = [0usize; FIELD_COUNT];",
        "fields.try_reserve_exact(FIELD_COUNT)",
        "push_frame_generated(&mut fields, &mut accumulated_payload_bytes, 29, frame.outline.len(), 48, |out| {{",
        "push_frame_generated(&mut fields, &mut accumulated_payload_bytes, 41, frame.entity_spans.len(), 28, |out| {{",
        "push_frame_generated(&mut fields, &mut accumulated_payload_bytes, 42, frame.weather.len(), 80, |out| {{",
        "encode_frame_vertex_into(&mut destination, vertex)?;",
        "encode_weather_vertex_into(&mut destination, vertex)?;",
        "preflight_dynamic_light_count(frame.dynamic_lights.len())?;",
        "let dynamic_light_count = frame.dynamic_lights.len();",
        "preflight_wire_records(accumulated_payload_bytes, dynamic_light_count, 16)?;",
        "let mut dynamic_light_bytes = [0u8; 256];",
        "push_frame_bytes(&mut fields, &mut accumulated_payload_bytes, 44, dynamic_light_count as u32, &dynamic_light_bytes[..dynamic_light_offset])?;",
        "let colored_light_count = frame.colored_lights.len();",
        "preflight_wire_records(accumulated_payload_bytes, colored_light_count, 32)?;",
        "let mut colored_light_bytes = [0u8; 512];",
        "push_frame_bytes(&mut fields, &mut accumulated_payload_bytes, 45, colored_light_count as u32, &colored_light_bytes[..colored_light_offset])?;",
        "let emissive_layer_count = frame.emissive_layers.len();",
        "preflight_wire_records(accumulated_payload_bytes, emissive_layer_count, 16)?;",
        "let mut emissive_layer_bytes = [0u8; 512];",
        "push_frame_bytes(&mut fields, &mut accumulated_payload_bytes, 46, emissive_layer_count as u32, &emissive_layer_bytes[..emissive_layer_offset])?;",
        "push_frame_generated(&mut fields, &mut accumulated_payload_bytes, 54, frame.hand.len(), 44, |out| {{",
        "push_frame_generated(&mut fields, &mut accumulated_payload_bytes, 56, frame.screen.len(), 200, |out| {{",
        "encode_screen_quad_into(&mut destination, quad)?;",
        "fn push_frame_generated<S: FrameFieldSink, F>(",
        "fn write_field_generated<F>(",
        "FramePayloadWriter::arena(&mut self.storage, expected.offset, payload_bytes)",
        "fn validate_frame_field_storage(",
        "fn push_frame_generated_payload<S: FrameFieldSink, F>(",
        "fn encode_lightning_into(",
        "push_frame_generated_payload(\n        &mut fields, &mut accumulated_payload_bytes, 48, 1,",
        "fn encode_border_into(",
        "border_payload_layout(frame.border.as_ref())?",
        "direct border nested writer changed the legacy wire bytes",
        "fn encode_clouds_into(",
        "clouds_payload_layout(frame.clouds.as_ref())?",
        "direct clouds nested writer changed the legacy wire bytes",
        "fn encode_hud_batch_into(",
        "hud_payload_len(frame.hud)?",
        "direct HUD nested writer changed the legacy wire bytes",
        "fn encode_post_effects_into(",
        "post_payload_len(&frame.post_effects)?",
        "direct post-effects nested writer changed the legacy wire bytes",
        "if input.bolts.len() > 32 {{ return Err(FrameError::FieldTooLarge); }}",
        "lightning nested writer changed the legacy wire bytes",
        "fn frame_payload_writer_copies_across_aligned_arena_chunks_without_touching_neighbors()",
        "weather_vertex_direct_slice_matches_the_legacy_wire_encoder",
        "encode_frame_vertex_into(&mut direct, &vertex).unwrap();",
        "encode_weather_vertex_into(&mut direct, &vertex).unwrap();",
        "encode_screen_quad_into(&mut direct, &quad).unwrap();",
        "let make_entity_vertices = |layer, color, light, normal, uv, glint_uv| -> [crate::mesher::Vertex; 4]",
        "let additive_vertices = make_entity_vertices(",
        "let see_through_vertices = make_entity_vertices(",
        "let celestial_vertices = make_entity_vertices(",
        "let hand_vertices = make_entity_vertices(",
        "let debug_records = [[1.0f32, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0]];",
        "let entity_spans = [crate::gfx::pack_draw::EntitySpan",
        "let weather_records = [crate::weather::Vertex",
        "let lightning_bolts = [crate::gfx::lightning::Bolt",
        "let screen_records = [crate::screen_effects::ScreenQuad",
        "fn write_field_generated<F>(",
        "FramePayloadWriter::arena(&mut self.storage, expected.offset, payload_bytes)",
        "fn validate_frame_field_storage(",
        "checked_wire_counts_and_byte_lengths_reject_overflow_and_caps",
        "screen_quad_count_is_capped_before_wire_reservation",
        "frame_arena_rejects_257_screen_quads_before_payload_storage",
        "pub fn decode_hud_batch_payload(bytes: &[u8])",
        "fn encode_hud_batch(hud: &crate::hud::HudBatch)",
        "hud_v1_nested(bytes, 0, 36)",
        "hud_v1_nested(bytes, 20, 24)",
        "hud_v1_nested(bytes, 28, 28)",
        "hud_batch_decoder_owns_vertices_patches_and_blend_runs",
        "hud_batch_encoder_round_trips_multiple_patches_and_ordered_blend_runs",
        "hud_batch_decoder_rejects_truncated_misaligned_and_non_finite_payloads",
        "fn hud_v1_track_span(",
        "const MAX_HUD_PATCH_COUNT: usize = 65_536",
        "total_patch_rgba_bytes as u64 > MAX_FIELD_BYTES",
        "hud_batch_decoder_rejects_overlapping_and_over_budget_nested_spans",
        "hud_batch_decoder_rejects_invalid_portal_atlas_rectangles",
        "end_sky_mesh_matches_upstream_full_vertex_snapshots",
    ):
        if marker not in frame_abi_source:
            raise SystemExit(f"Safe tested Frame v1 wire decoder is missing {marker}")
    for marker in (
        "pub(crate) fn entity_quad_metadata_is_valid(",
        "pub(crate) fn see_through_layers_supported(",
        "pub(crate) fn hand_layers_supported(",
        "pub(crate) fn celestial_layers_supported(",
        "pub(crate) fn crumbling_sprite_supported(",
        "pub(crate) fn crumbling_layers_supported(",
        "pub(crate) fn end_sky_uv_supported(",
        "see_through_accepts_only_the_name_tag_overlay_without_hdr_or_oit",
        "hand_materials_accept_vanilla_hurt_white_flash_and_glint_overlays",
        "celestial_materials_accept_only_sky_body_overlay_and_known_tiers",
        "&& vertex.light == 0",
        "let invalid_light = horizon_client_render::mesher::Vertex { light: 0x0f0f, ..valid };",
        "end_sky_atlas_uv_must_be_a_finite_normalized_rectangle",
        "crumbling_converter_preserves_stage_light_origin_and_drops_block_light_semantics",
        "normal: [1, -1, 64, -64]",
        "source[2].normal[0] = 1;",
        "assert_eq!(vertex.atlas_origin, [0.0; 2]);",
        "crumbling_metadata_rejects_mixed_stage_origins_and_non_vanilla_payloads",
        "layer & 0xfe00_0000 == 0",
        "entity_quad_metadata_requires_complete_uniform_quads_and_known_bits",
        "entity_scratch_capacity_for_batches(",
        "counts: [usize; 6]",
        "entity_scratch_capacity_is_checked_before_frame_clear",
        "partial entity/celestial/glowing quads, mixed per-quad material metadata, or reserved entity layer bits",
        "&frame_see_through, &frame_dynamic_lights, &mut self.entity_scratch",
        "frame_glint_alpha, frame_glint_ticks, false, true, false, false, false,",


        "else if frame.hud.blur_at != 0",
        'Some("HUD background blur boundary")',
        "else if frame_hud.has_custom_text_shader",
        'Some("resource-pack core/text shader")',
        "fn shader_pack_inputs_unsupported(pack: &horizon_client_render::frame::PackInputs) -> bool",
        "else if shader_pack_inputs_unsupported(&frame.pack)",
        "fn shader_pack_inputs_fail_closed_before_frame_clear()",
        'Some("active shader-pack uniforms and custom render stages")',
        "!super::gles2_native::entity_quad_metadata_is_valid(frame.entities)",
        "!super::gles2_native::entity_quad_metadata_is_valid(frame.additive)",
        "!super::gles2_native::entity_quad_metadata_is_valid(frame.see_through)",
        "!super::gles2_native::entity_quad_metadata_is_valid(frame.hand)",
        "!super::gles2_native::entity_quad_metadata_is_valid(frame.celestial)",
        "!super::gles2_native::entity_quad_metadata_is_valid(frame.glowing)",
        "frame.glowing.len() > super::gles2_native::MAX_GLOWING_OUTLINE_VERTICES",
        "|| !super::gles2_native::see_through_layers_supported(frame.see_through)",
        "!super::gles2_native::hand_layers_supported(frame.hand)",
        "frame.end_sky && frame.end_sky_sprite.is_none() && !frame.celestial.is_empty()",
        "if !frame_underwater && !frame_sky_blocked && !frame_celestial.is_empty()",
        "!super::gles2_native::celestial_layers_supported(frame.celestial)",
        "!super::gles2_native::crumbling_layers_supported(frame.entities)",
        "decode_frame_v1_atlas_rects::<4>(native_frame_fields.field(62)?, 62)",
        "crumbling_sprite_supported(frame_crumbling_sprite)",
        "self.renderer.prepare_crumbling_atlas(\n                &self.entity_scratch, &frame_crumbling_sprite_size,",
        "if has_opaque_crumbling {",
        "if has_translucent_crumbling {",
        "self.renderer.draw_crumbling_batch(",
        "decode_frame_v1_entity_vertices(native_frame_fields.field(54)?, 54)",
        "decode_frame_v1_entity_vertices(native_frame_fields.field(52)?, 52)",
        "let hand_mvp = (hand_projection * frame_bob * frame_view.view).to_cols_array();",
        "self.prepare_end_sky(uv)?;",
        "vertex.layer != 2 || vertex.light != 0 || vertex.normal != [0; 4]",
        "self.end_sky_cache = None;",
        "end_sky_source_vertices,",
        "frame_entities.len(), frame_additive.len(), frame_see_through.len(), frame_hand.len(),",
        "frame_celestial.len(), end_sky_source_vertices,",
        "self.renderer.draw_celestial_batch(",
        "self.renderer.draw_celestial_batch(vertices, mvp, &[0.0; 3], false)",
        "self.renderer.clear_depth_for_hand()?;",
    ):
        if marker not in native_build:
            raise SystemExit(f"GLES2 entity quad preflight is missing {marker}")
    unsupported_at = native_build.find("let unsupported = if frame.title")
    entity_preflight_at = native_build.find("!super::gles2_native::entity_quad_metadata_is_valid(frame.entities)")
    portal_layers_preflight_at = native_build.find(
        "!super::gles2_native::end_portal_layers_supported(&frame_entities)", unsupported_at
    )
    finite_vertices_preflight_at = native_build.find(
        "!super::gles2_native::entity_vertices_are_finite(vertices)", portal_layers_preflight_at
    )
    clear_at = native_build.find("self.begin_frame(generation, frame_clear)?", unsupported_at)
    if (
        unsupported_at < 0
        or entity_preflight_at < unsupported_at
        or portal_layers_preflight_at < entity_preflight_at
        or finite_vertices_preflight_at < portal_layers_preflight_at
        or clear_at < 0
        or finite_vertices_preflight_at > clear_at
    ):
        raise SystemExit("GLES2 entity metadata, End portal layers and finite vertex payloads must be validated before the first framebuffer clear")
    finite_helper_at = native_build.find("pub(crate) fn entity_vertices_are_finite(")
    finite_helper_end = native_build.find("\npub(crate) fn dynamic_lights_are_finite(", finite_helper_at)
    if finite_helper_at < 0 or finite_helper_end < 0:
        raise SystemExit("GLES2 finite entity vertex validator is missing")
    finite_helper = native_build[finite_helper_at:finite_helper_end]
    for marker in (
        "vertex.pos.iter()",
        "vertex.uv.iter()",
        "vertex.glint_uv.iter()",
        ".all(|value| value.is_finite())",
    ):
        if marker not in finite_helper:
            raise SystemExit(f"GLES2 finite entity vertex validator is missing {marker}")
    portal_sprite_at = native_build.find("pub(crate) fn end_portal_sprites_supported(")
    portal_layers_at = native_build.find("pub(crate) fn end_portal_layers_supported(", portal_sprite_at)
    if portal_sprite_at < 0 or portal_layers_at < 0:
        raise SystemExit("GLES2 End portal sprite/layer validators are missing")
    portal_sprite_helper = native_build[portal_sprite_at:portal_layers_at]
    for marker in (
        "rect[2] * (atlas_width as f32) < 1.0",
        "rect[3] * (atlas_height as f32) < 1.0",
    ):
        if marker not in portal_sprite_helper:
            raise SystemExit(f"GLES2 End portal sprite validator is missing {marker}")
    portal_layers_end = native_build.find("\npub(crate) fn shader_game_time_supported(", portal_layers_at)
    if portal_layers_end < 0 or "vertex.pos.iter().all(|value| value.is_finite())" not in native_build[portal_layers_at:portal_layers_end]:
        raise SystemExit("GLES2 End portal layer validation must reject non-finite vertex positions")
    capacity_helper_at = native_build.find("pub(crate) fn entity_scratch_capacity_for_batches(")
    capacity_test_at = native_build.find("fn entity_scratch_capacity_is_checked_before_frame_clear()")
    capacity_reserve_at = native_build.find("let required_entity_capacity = super::gles2_native::entity_scratch_capacity_for_batches([")
    hud_init_at = native_build.find("self.renderer.ensure_hud_initialized(&frame_hud)?", unsupported_at)
    if min(capacity_helper_at, capacity_test_at, capacity_reserve_at, hud_init_at, clear_at) < 0:
        raise SystemExit("GLES2 entity staging capacity helper, test, reservation or frame boundary is missing")
    if not capacity_helper_at < capacity_reserve_at < hud_init_at < clear_at:
        raise SystemExit("GLES2 entity CPU staging must be reserved before HUD GL initialization and framebuffer clear")
    end_sky_prepare_at = native_build.find("self.prepare_end_sky(uv)?")
    end_sky_draw_at = native_build.find("self.draw_end_sky(uv, &native_mvp)?")
    celestial_draw_at = native_build.find("self.renderer.draw_celestial_batch(", end_sky_draw_at)
    terrain_draw_at = native_build.find("self.draw_sections(generation, &native_mvp", celestial_draw_at)
    if min(end_sky_prepare_at, end_sky_draw_at, celestial_draw_at, terrain_draw_at) < 0 or not end_sky_prepare_at < capacity_reserve_at < clear_at < end_sky_draw_at < celestial_draw_at < terrain_draw_at:
        raise SystemExit("End sky cache must be prepared/reserved before clear and draw before End flash and terrain")
    opaque_items_at = native_build.find("&frame_entities, &frame_dynamic_lights, &mut self.entity_scratch, &[32, 33]")
    opaque_crumbling_at = native_build.find("if has_opaque_crumbling {")
    entity_shadow_at = native_build.find("&frame_entities, &frame_dynamic_lights, &mut self.entity_scratch, &[14]")
    water_mask_at = native_build.find("&frame_entities, &frame_dynamic_lights, &mut self.entity_scratch, &[13]")
    if min(opaque_items_at, opaque_crumbling_at, entity_shadow_at, water_mask_at) < 0 or not opaque_items_at < opaque_crumbling_at < entity_shadow_at < water_mask_at:
        raise SystemExit("Opaque crumbling must draw after translucent items and before entity shadows/water mask")
    translucent_terrain_at = native_build.find("self.draw_sections(generation, &native_mvp, &frame_camera, &native_fog_color, &native_fog_range, frame_section_distance, chunk_fade_ms, false, true)?;")
    deferred_outline_at = native_build.find("if frame_outline_after_terrain && !outline_primary.is_empty()", translucent_terrain_at)
    translucent_crumbling_at = native_build.find("if has_translucent_crumbling {", deferred_outline_at)
    weather_at = native_build.find("if !self.weather_scratch.is_empty()", translucent_crumbling_at)
    if min(translucent_terrain_at, deferred_outline_at, translucent_crumbling_at, weather_at) < 0 or not translucent_terrain_at < deferred_outline_at < translucent_crumbling_at < weather_at:
        raise SystemExit("Translucent crumbling must draw after translucent terrain/outlines and before weather")
    see_through_copy_at = native_build.find("&frame_see_through, &frame_dynamic_lights, &mut self.entity_scratch")
    see_through_draw_at = native_build.find("frame_glint_alpha, frame_glint_ticks, false, true, false, false, false,", see_through_copy_at)
    hand_draw_at = native_build.find("if !frame_hand.is_empty()", see_through_draw_at)
    hand_clear_at = native_build.find("self.renderer.clear_depth_for_hand()?;", hand_draw_at)
    hand_mvp_at = native_build.find("&self.entity_scratch, &hand_mvp", hand_clear_at)
    hud_draw_at = native_build.find("self.draw_hud(generation, &frame_hud, framebuffer_size)?", hand_mvp_at)
    if min(see_through_copy_at, see_through_draw_at, hand_draw_at, hand_clear_at, hand_mvp_at, hud_draw_at) < 0 or not see_through_copy_at < see_through_draw_at < hand_draw_at < hand_clear_at < hand_mvp_at < hud_draw_at:
        raise SystemExit("GLES2 must draw validated see-through text, the supported hand pass, and HUD in vanilla order")

    print("PASS: Frame v1 native ABI metadata matches all 71 schema fields and ARMv7/i686 descriptor assertions.")


if __name__ == "__main__":
    main()
