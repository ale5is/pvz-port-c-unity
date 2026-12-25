#!/usr/bin/env python3
"""Check that the one-shot Horizon patcher installed the Rust Frame v1 ABI."""
from pathlib import Path
import re
import json
import sys

if len(sys.argv) != 2:
    raise SystemExit("usage: check_android5_frame_v1_abi_patch.py <horizon-source-root>")
root = Path(sys.argv[1])
repo_root = Path(__file__).resolve().parents[1]
schema_path = repo_root / "patches/horizon-078/android5-frame-v1-wire-schema.json"
schema = json.loads(schema_path.read_text(encoding="utf-8"))
finite_contract = schema.get("finite_validation", {})
finite = finite_contract.get("fields")
if not isinstance(finite, dict):
    raise SystemExit("Frame v1 schema is missing finite_validation.fields")
if finite_contract.get("error_code") != "NonFinite" or finite_contract.get("error_ordinal") != 16:
    raise SystemExit("Frame v1 schema NonFinite error code/ordinal mismatch")
if finite_contract.get("scalar_encoding") != "little-endian IEEE-754 F32/F64":
    raise SystemExit("Frame v1 finite scalar encoding is not canonical little-endian IEEE-754")
stride_by_type = {
    "F32": 4, "F64": 8, "U32": 4, "I32": 4, "U64": 8, "BOOL32": 4,
    "F32X2": 8, "F32X3": 12, "F32X4": 16, "F32X8": 32, "F32X16": 64,
    "F64X3": 24, "U64X2": 16, "MAT4_F32_COL_MAJOR": 64, "SKY_F32X32": 128,
    "OPTIONAL_F32": 4, "OPTIONAL_F32X2": 8, "OPTIONAL_F32X4": 16,
    "OPTIONAL_FOGDATA_V1": 40, "SLICE_F64X6": 48, "SLICE_F32X8": 32,
    "HUD_BATCH_V1": 84, "SLICE_ENTITY_VERTEX_V1": 44, "SLICE_ENTITY_SPAN_V1": 28,
    "SLICE_WEATHER_VERTEX_V1": 80, "WEATHER_TIME_V1": 16, "SLICE_F32X4": 16,
    "SLICE_COLORED_LIGHT_V1": 32, "SLICE_U32X4": 16, "OPTIONAL_CLOUDS_INPUT_V1": 88,
    "LIGHTNING_INPUT_V1": 16, "OPTIONAL_STARS_V1": 68, "SLICE_SCREEN_QUAD_V1": 200,
    "PACK_INPUTS_V1": 208, "OPTIONAL_BORDER_DRAW_V1": 364, "POST_REQUEST_V1": 52,
}
collection_ids = {29, 32, 33, 34, 39, 40, 41, 42, 44, 45, 46, 49, 50, 51, 52, 54, 56}
nested_ids = {35, 47, 48, 58, 71, 56}
float_bearing = {
    1, 2, 3, 4, 5, 6, 8, 9, 10, 13, 14, 16, 18, 24, 25, 26, 27,
    29, 32, 33, 34, 36, 37, 39, 40, 42, 43, 44, 45, 49, 50, 51,
    52, 53, 54, 55, 57, 59, 60, 61, 62, 64, 65, 66, 67, 68, 70,
}
expected_table_ids = float_bearing - nested_ids
actual_table_ids = {int(field_id) for field_id in finite}
actual_span_count = sum(len(entry.get("spans", [])) for entry in finite.values())
if finite_contract.get("field_count") != len(finite) or finite_contract.get("span_count") != actual_span_count:
    raise SystemExit("Frame v1 finite-span field/span count metadata mismatch")
if actual_table_ids != expected_table_ids:
    raise SystemExit(
        "Finite-span schema coverage mismatch: "
        f"missing={sorted(expected_table_ids - actual_table_ids)}, "
        f"unexpected={sorted(actual_table_ids - expected_table_ids)}"
    )
fields_by_id = {field["id"]: field for field in schema["fields"]}
screen_max_count = fields_by_id.get(56, {}).get("max_count")
if not isinstance(screen_max_count, int) or screen_max_count <= 0:
    raise SystemExit("Frame v1 field 56 must define a positive max_count")
for field_id_text, entry in finite.items():
    field_id = int(field_id_text)
    field = fields_by_id.get(field_id)
    if field is None:
        raise SystemExit(f"Finite-span entry references unknown field {field_id}")
    expected_stride = stride_by_type.get(field["value_type"])
    if expected_stride is None or entry.get("element_stride") != expected_stride:
        raise SystemExit(f"Finite-span stride mismatch for field {field_id}")
    expected_repeat = "optional" if field["optional"] else ("elements" if field_id in collection_ids else "one")
    if entry.get("repeat") != expected_repeat:
        raise SystemExit(f"Finite-span repeat mode mismatch for field {field_id}")
    spans = entry.get("spans")
    if not isinstance(spans, list) or not spans:
        raise SystemExit(f"Finite-span entry has no spans for field {field_id}")
    for span in spans:
        kind = span.get("kind")
        scalar = {"f32": 4, "f64": 8}.get(kind)
        offset, width = span.get("offset"), span.get("width")
        if scalar is None or not isinstance(offset, int) or not isinstance(width, int):
            raise SystemExit(f"Invalid finite-span descriptor for field {field_id}")
        if offset < 0 or width <= 0 or offset + width > expected_stride or width % scalar:
            raise SystemExit(f"Out-of-bounds finite span for field {field_id}")
lib = root / "crates/horizon-client-render/src/lib.rs"
module = root / "crates/horizon-client-render/src/gles2_frame_v1.rs"
if not lib.is_file() or not module.is_file():
    raise SystemExit("Frame v1 Rust module or render crate root is missing")
lib_text = lib.read_text(encoding="utf-8")
source = module.read_text(encoding="utf-8")
native_header_path = repo_root / "tools/gles2-hud-prototype/app/src/main/cpp/horizon_gles2_frame_v1.h"
native_header = native_header_path.read_text(encoding="utf-8")
native_test_path = repo_root / "tools/gles2-hud-prototype/app/src/test/cpp/horizon_gles2_frame_v1_test.cpp"
native_test = native_test_path.read_text(encoding="utf-8")
native_hud_renderer_path = repo_root / "tools/gles2-hud-prototype/app/src/main/cpp/gles2_hud_renderer.cpp"
native_hud_renderer = native_hud_renderer_path.read_text(encoding="utf-8")
if f"n / 200u > {screen_max_count}u" not in native_header:
    raise SystemExit("native Frame v1 validator screen-quad cap differs from field 56 max_count")
if f"quad_count > {screen_max_count}u" not in native_hud_renderer:
    raise SystemExit("native GLES2 screen renderer cap differs from field 56 max_count")
schema_spans = []
for field_id_text, entry in sorted(finite.items(), key=lambda item: int(item[0])):
    for span in entry["spans"]:
        scalar_bytes = 4 if span["kind"] == "f32" else 8
        schema_spans.append((int(field_id_text), span["offset"], span["width"], scalar_bytes))
header_block = re.search(r"kFiniteSpans\[\] = \{(.*?)\};", native_header, re.S)
if not header_block:
    raise SystemExit("Native Frame v1 finite-span table is missing")
native_spans = [
    tuple(map(int, values))
    for values in re.findall(r"\{(\d+)u, (\d+)u, (\d+)u, (\d+)u\}", header_block.group(1))
]
if native_spans != schema_spans:
    raise SystemExit("Native C++ finite-span table differs from canonical JSON schema")
for marker in (
    "FrameError::NonFinite", "max_finite64", "max_finite32",
    "repeated_outline_payload", "entity_payload", "weather_payload",
    "pack_payload", "clouds_payload", "lightning_payload",
    "hud_payload", "screen_payload", "border_payload", "post_payload",
):
    if marker not in native_test:
        raise SystemExit(f"Native Frame v1 finite-value fixture is missing: {marker}")
for marker in (
    "FINITE_SPANS:", "fn validate_finite_spans(", "FrameError::NonFinite",
    "finite_span_table_rejects_nan_and_both_infinities_for_every_field_family",
    "finite_span_scanner_handles_repeated_and_empty_optional_records",
    "nested_composite_and_screen_validators_preserve_nonfinite_error",
    "finite_span_scanner_does_not_interpret_mixed_integer_bytes_as_floats",
    "frame_arena_rejects_nonfinite_owned_payloads",
    "FrameError::NonFinite as u32 == 16",
):
    if marker not in source:
        raise SystemExit(f"Generated Rust Frame v1 module is missing finite validation: {marker}")
for marker in (
    "kFiniteSpans[]", "validate_finite_spans(", "FrameError::NonFinite",
    "finite_f64_range(", "composite_has_nonfinite(", "screen_has_nonfinite(",
    "static_cast<std::uint32_t>(FrameError::NonFinite) == 16u",
):
    if marker not in native_header:
        raise SystemExit(f"Native C++ Frame v1 validator is missing finite validation: {marker}")
if not ("#![deny(unsafe_code)]" in lib_text or "#![forbid(unsafe_code)]" in lib_text) or "unsafe" in source or "validate_frame(" in source:
    raise SystemExit("Rust Frame v1 arena must remain safe; raw pointer validation belongs to C++")
for marker in (
    "struct AlignedBytes", "base.wrapping_add(offsets[index])",
    "payload.value_type == 6", "frame_arena_rejects_noncanonical_empty_optional_payloads",
    f"pub const MAX_SCREEN_QUADS: usize = {screen_max_count};",
    "fn preflight_screen_quads(", "fn validate_screen_quads(",
    "screen_quad_count_is_capped_before_wire_reservation",
    "frame_arena_rejects_257_screen_quads_before_payload_storage",
):
    if marker not in source:
        raise SystemExit(f"Safe Rust Frame v1 arena is missing {marker}")
if native_header.index("total_bytes += payload.payload_bytes") > native_header.index("// Validate every descriptor and the aggregate byte cap"):
    raise SystemExit("Native Frame v1 payload scanning occurs before aggregate extent validation")
if lib_text.count("pub mod gles2_frame_v1;") != 1:
    raise SystemExit("Frame v1 Rust module must be exported exactly once")

native_patcher = (Path(__file__).resolve().parents[1] / "patches/horizon-078/gles2-native-build.py").read_text(encoding="utf-8")
# Audit the actual encoder body, not just the 71-entry schema tables. Some
# consecutive fields are emitted by compact loops, so collect both direct
# OwnedFrameField::new IDs, borrowed-byte writes and the field IDs in loops.
frame_abi_patcher = (Path(__file__).resolve().parents[1] / "patches/horizon-078/renderer-frame-v1-abi.py").read_text(encoding="utf-8")
for marker in (
    '#[cfg(any(target_arch = "arm", target_pointer_width = "64"))]',
    '#[cfg(target_arch = "x86")]',
    "assert!(size_of::<PavoGles2FrameV1>() == 48);",
    "assert!(size_of::<PavoGles2FrameV1>() == 40);",
    "assert!(offset_of!(PavoGles2FrameV1, frame_id) == 12);",
    "assert!(offset_of!(PavoGles2FrameV1, fields) == 36);",
    'let is_x86 = cfg!(target_arch = "x86");',
    "if is_x86 {{ 40 }} else {{ 48 }}",
):
    if marker not in frame_abi_patcher:
        raise SystemExit(f"Frame v1 generator is missing architecture-specific ABI layout: {marker}")
encoder_start = frame_abi_patcher.find("pub fn encode_frame<'frame, 'data: 'frame>(")
encoder_end = frame_abi_patcher.find("FrameArena::new(", encoder_start)
if encoder_start < 0 or encoder_end < 0:
    raise SystemExit("Frame v1 source encoder body is missing or unterminated")
encoder = frame_abi_patcher[encoder_start:encoder_end]
screen_preflight_at = encoder.find("if frame.screen.len() > MAX_SCREEN_QUADS")
screen_write_at = encoder.find("push_frame_generated(&mut fields, &mut accumulated_payload_bytes, 56,")
if screen_preflight_at < 0 or screen_write_at < 0 or screen_preflight_at > screen_write_at:
    raise SystemExit("Frame v1 field-56 count cap must run before writing into the final arena")
direct_ids = [int(value) for value in re.findall(r"OwnedFrameField::new\((\d+),", encoder)]
borrowed_ids = [int(value) for value in re.findall(r"push_frame_bytes\(&mut fields, &mut accumulated_payload_bytes, (\d+),", encoder)]
generated_ids = [int(value) for value in re.findall(r"push_frame_generated\(&mut fields, &mut accumulated_payload_bytes, (\d+),", encoder)]
generated_payload_ids = [int(value) for value in re.findall(r"push_frame_generated_payload\(\s*&mut fields, &mut accumulated_payload_bytes, (\d+),", encoder)]
borrowed_vertex_ids = [int(value) for value in re.findall(r"push_frame_entity_vertices\(&mut fields, &mut accumulated_payload_bytes, (\d+),", encoder)]
loop_ids = [int(value) for value in re.findall(r"\((\d+)(?:u32)?,\s*frame\.\w+\)", encoder)]
encoded_ids = direct_ids + borrowed_ids + generated_ids + generated_payload_ids + borrowed_vertex_ids + loop_ids
if sorted(encoded_ids) != list(range(1, 72)) or len(encoded_ids) != 71:
    missing = sorted(set(range(1, 72)) - set(encoded_ids))
    duplicates = sorted({value for value in encoded_ids if encoded_ids.count(value) > 1})
    raise SystemExit(
        "Frame v1 encoder must serialize every field ID 1..71 exactly once; "
        f"missing={missing}, duplicates={duplicates}"
    )
for marker in (
    "struct NativeFrameFieldViewV1 {",
    "fn pavo_gles2_frame_v1_read_fields(",
    "pub(crate) fn validate_frame_v1<'frame>(",
    "horizon_client_render::gles2_frame_v1::PavoGles2FrameV1",
    "self.check_owner()?",
    "self.active_generation != Some(generation)", "u32::try_from(generation.get())",
    "native_fields.as_mut_ptr()",
    "pub(crate) struct NativeFrameFieldViews<'frame>",
    "std::marker::PhantomData<&'frame horizon_client_render::gles2_frame_v1::PavoGles2FrameV1>",
    "native_frame_fields.field(40)?, &mut self.glowing_scratch",
    "NativeFrameEntityPassV1::Default",
    "NativeFrameEntityPassV1::SeeThrough",
    "NativeFrameEntityPassV1::Celestial",
    "NativeFrameEntityPassV1::Hand",
    "prepare_frame_crumbling_atlas_v1(&native_frame_fields)?",
    "native_frame_fields.field(44)?",
    "native_frame_fields.field(36)?",
    "native_frame_fields.field(37)?",
    "native_frame_fields.field(38)?",
    "native_frame_fields.field(23)?",
    "native_frame_fields.field(24)?",
    "native_frame_fields.field(13)?",
    "native_frame_fields.field(17)?",
    "native_frame_fields.field(25)?",
    "native_frame_fields.field(26)?",
    "native_frame_fields.field(27)?",
    "native_frame_fields.field(10)?",
    "native_frame_fields.field(64)?",
    "native_frame_fields.field(65)?",
    "native_frame_fields.field(66)?",
    "native_frame_fields.field(67)?",
    "frame.fields.add(index)",
    "native.field_id != expected.field_id",
    "native.value_type != expected.value_type",
    "native.element_count != expected.payload.element_count",
    "native.element_stride != expected.payload.element_stride",
    "native.element_type != expected.payload.element_type",
    "native.payload_bytes != expected.payload.payload_bytes",
    "native.data != expected.payload.data.cast::<u8>()",
    "pub(crate) fn render_terrain_and_hud(",
    "frame_sequence: u64",
    "fn next_frame_sequence(current: u64) -> Result<u64, String>",
    "current.checked_add(1)",
    "let next_sequence = next_frame_sequence(frame_id)?;",
    "self.frame_sequence = next_sequence;",
    "let drawable_size = self.egl.resize()?;",
    "let packet = horizon_client_render::gles2_frame_v1::encode_frame(",
    "self.renderer.validate_frame_v1(packet.descriptor(), generation)?;",
):
    if marker not in native_patcher:
        raise SystemExit(f"Rust native backend is missing Frame v1 validation bridge: {marker}")
render_start = native_patcher.find("pub(crate) fn render_terrain_and_hud(")
if render_start < 0:
    raise SystemExit("GLES2 Runtime frame entry point is missing")
render_end = native_patcher.find("pub(crate) fn update_lightmap(", render_start)
render_body = native_patcher[render_start:render_end]
encode_at = render_body.find("horizon_client_render::gles2_frame_v1::encode_frame(")
validate_at = render_body.find("self.renderer.validate_frame_v1(packet.descriptor(), generation)?;")
clear_at = render_body.find("self.begin_frame(generation, frame_clear)?")
if min(encode_at, validate_at, clear_at) < 0 or not encode_at < validate_at < clear_at:
    raise SystemExit("Frame v1 encode/native validation must complete before the EGL back-buffer clear")

sequence_at = render_body.find("let next_sequence = next_frame_sequence(frame_id)?;")
commit_sequence_at = render_body.find("self.frame_sequence = next_sequence;")
if (sequence_at < 0 or commit_sequence_at < 0 or
        not sequence_at < encode_at < validate_at < commit_sequence_at < clear_at):
    raise SystemExit(
        "Frame v1 identity must be checked before encoding and committed only after native validation, before clear"
    )
if "wrapping_add(1)" in render_body or "wrapping_add(1)" in native_patcher:
    raise SystemExit("Frame v1 identity must never wrap around")
for marker in (
    "fn frame_sequence_is_monotonic_and_never_wraps()",
    "next_frame_sequence(u64::MAX).is_err()",
):
    if marker not in native_patcher:
        raise SystemExit(f"Frame v1 sequence regression coverage is missing: {marker}")

for marker in (
    "FrameError::InvalidFrameFlags as u32 == 17",
    "FrameError::MisalignedDescriptor as u32 == 18",
):
    if marker not in source:
        raise SystemExit(f"Frame v1 error ordinal is missing: {marker}")

if "// @generated by renderer-frame-v1-abi.py; do not edit." not in source:
    raise SystemExit("Frame v1 Rust module is not marked as patcher-owned")
for marker in (
    "pub struct PavoSliceV1", "pub struct PavoFrameFieldV1",
    "pub struct PavoGles2FrameV1", "pub struct NestedSliceV1", "pub struct OwnedFrameField", "pub struct FrameArena", "struct AlignedBytes", "pub struct NestedArenaBuilder", "pub fn append_slice(", "pub fn append_utf8_length_prefixed(", "nested_arena_aligns_slices_and_length_prefixed_utf8", "pub fn descriptor(&self)",
    "FIELD_VALUE_TYPES: [u32; FIELD_COUNT]", "FIELD_STRIDES: [u32; FIELD_COUNT]",
    "FIELD_OPTIONAL: [bool; FIELD_COUNT]",
    "FINITE_SPANS:", "fn validate_finite_spans(", "FrameError::NonFinite",
    "const COMPOSITE_FIELD_IDS: [u32; 5] = [35, 47, 48, 58, 71];",
    "pub struct NestedSliceRefV1",
    "pub struct HudBatchV1",
    "pub struct CloudsInputV1",
    "pub struct LightningInputV1",
    "pub struct LightningBoltV1",
    "pub struct ScreenQuadV1",
    "pub struct BorderDrawV1",
    "pub struct PostRequestV1",
    "fn validate_hud_arena(",
    "fn validate_clouds_arena(",
    "fn validate_lightning_arena(",
    "fn validate_border_arena(",
    "fn validate_post_arena(",
    "fn validate_screen_quads(",
    "35 => validate_hud_arena(bytes)",
    "47 => validate_clouds_arena(bytes)",
    "48 => validate_lightning_arena(bytes)",
    "58 => validate_border_arena(bytes)",
    "71 => validate_post_arena(bytes)",
    "pub fn encode_frame<'frame, 'data: 'frame>(",
    "fn encode_hud(",
    "fn encode_clouds(",
    "fn encode_lightning(",
    "fn encode_border(",
    "fn encode_post_effects(",
    "push_frame_bytes(&mut fields, &mut accumulated_payload_bytes, 1, 1, &camera_bytes)?;",
    "push_frame_generated_payload(\n        &mut fields, &mut accumulated_payload_bytes, 35, 1, hud_payload_len(frame.hud)?",
    "encode_hud_batch_into(out, frame.hud)",
    "push_frame_bytes(&mut fields, &mut accumulated_payload_bytes, 53, star_count, &star_bytes[..star_count as usize * 68])?;",
    "push_frame_entity_vertices(&mut fields, &mut accumulated_payload_bytes, 54, frame.hand)?;",
    "fn write_borrowed_vertices(",
    "borrowed_vertices: [Option<&'frame [crate::mesher::Vertex]>; FIELD_COUNT]",
    "size_of::<crate::mesher::Vertex>() == 44 && align_of::<crate::mesher::Vertex>() == 4",
    "fn finish_frame_layout(",
    "logical_payload_bytes.checked_add(descriptor_bytes)",
    "fn borrowed_entity_fields_keep_original_pointers_without_payload_storage()",
    "fn borrowed_entity_payloads_still_consume_the_logical_aggregate_budget()",
    "fn encode_frame_return_type_keeps_borrowed_slices_inside_the_frame_borrow()",
    "push_frame_generated_payload(\n        &mut fields, &mut accumulated_payload_bytes, 71, 1, post_payload_len(&frame.post_effects)?",
    "encode_post_effects_into(out, &frame.post_effects, post_root_token)",
    "FrameArena::new(window_generation, frame_id, drawable_width, drawable_height, fields)",
    "pub fn decode_entity_vertices(",
    "pub fn decode_dynamic_lights(",
    "pub fn decode_f32_array",
    "pub fn decode_atlas_rects",
    "atlas_rect_decoder_accepts_missing_and_normalized_sprites_only",
    "pub fn decode_f32_scalar(",
    "pub fn decode_bool32(",
    "pub fn decode_optional_f32x4(",
    "entity_vertex_decoder_round_trips_the_complete_wire_record",
    "dynamic_light_decoder_rejects_more_than_the_native_sixteen_light_limit",
    "frame_v1_scalar_decoders_validate_finite_values_and_canonical_bool32",
    "pub fn decode_optional_f32x2(",
    "pub fn decode_f32x3(",
    "pub fn decode_optional_fogdata(",
    "fog_wire_decoders_preserve_optional_and_fixed_values",
    "pub fn decode_f32x2(",
    "pub fn decode_sky_v1(",
    "sky_v1_decoder_maps_all_32_values_to_the_upstream_sky_record",
    "base.wrapping_add(offsets[index]).cast::<c_void>()",
    "payload.value_type == 6",
    "if payload.element_count == 0 && !payload.bytes.is_empty()",
    "validate_composite_payload(id, &payload.bytes)",
    "nested_composite_validation_rejects_out_of_bounds_and_bad_tags",
    "composite_wire_record_sizes_match_the_schema",
    "size_of::<NestedSliceRefV1>() == 8",
    "offset_of!(NestedSliceRefV1, element_count) == 4",
    "pub fn append_bytes_ref(",
    "pub fn append_utf8_ref(",
    "offset_of!(PavoSliceV1, data)", "offset_of!(PavoSliceV1, element_count)",
    "offset_of!(PavoSliceV1, element_stride)", "offset_of!(PavoSliceV1, element_type)", "offset_of!(PavoSliceV1, payload_bytes)",
    "offset_of!(PavoFrameFieldV1, field_id)", "offset_of!(PavoFrameFieldV1, value_type)",
    "offset_of!(PavoFrameFieldV1, payload)",
    "offset_of!(PavoGles2FrameV1, struct_size)", "offset_of!(PavoGles2FrameV1, abi_version)",
    "offset_of!(PavoGles2FrameV1, window_generation)", "offset_of!(PavoGles2FrameV1, frame_id)",
    "offset_of!(PavoGles2FrameV1, drawable_width)", "offset_of!(PavoGles2FrameV1, drawable_height)",
    "offset_of!(PavoGles2FrameV1, field_count)", "offset_of!(PavoGles2FrameV1, frame_flags)",
    "offset_of!(PavoGles2FrameV1, fields)",
):
    if marker not in source:
        raise SystemExit(f"Rust Frame v1 module is missing: {marker}")
for marker in (
    '#[cfg(any(target_arch = "arm", target_pointer_width = "64"))]',
    '#[cfg(target_arch = "x86")]',
    "assert!(size_of::<PavoGles2FrameV1>() == 48);",
    "assert!(size_of::<PavoGles2FrameV1>() == 40);",
    "assert!(offset_of!(PavoGles2FrameV1, frame_id) == 12);",
    "assert!(offset_of!(PavoGles2FrameV1, fields) == 36);",
    'let is_x86 = cfg!(target_arch = "x86");',
    "if is_x86 { 40 } else { 48 }",
    "if is_x86 { 12 } else { 16 }",
    "if is_x86 { 36 } else { 40 }",
):
    if marker not in source:
        raise SystemExit(f"Rust Frame v1 module is missing architecture-specific ABI layout: {marker}")
for name in ("FIELD_VALUE_TYPES", "FIELD_STRIDES", "FIELD_OPTIONAL", "FIELD_NAMES"):
    match = re.search(rf"{name}: \[[^]]+; FIELD_COUNT\] = \[(.*?)\];", source, re.S)
    if not match or len([x for x in match.group(1).split(",") if x.strip()]) != 71:
        raise SystemExit(f"{name} must contain exactly 71 entries")
print("PASS: Rust Frame v1 ABI module is installed with 71 schema entries and ARMv7/i686 layout assertions.")
