#!/usr/bin/env python3
"""Check Frame v1 aggregate allocation accounting and preallocation rejection."""
import importlib.util
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True


WORKSPACE = Path(__file__).resolve().parents[1]
PATCHER = WORKSPACE / "patches/horizon-078/renderer-frame-v1-abi.py"
SCHEMA = WORKSPACE / "patches/horizon-078/android5-frame-v1-wire-schema.json"
MAX_FRAME_BYTES = 16 * 1024 * 1024
MAX_FIELD_BYTES = 8 * 1024 * 1024


def require(condition: bool, message: str) -> None:
    if not condition:
        raise SystemExit(f"FAIL: {message}")


spec = importlib.util.spec_from_file_location("renderer_frame_v1_abi", PATCHER)
if spec is None or spec.loader is None:
    raise SystemExit("FAIL: cannot load Frame v1 ABI patcher")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
generated = module.rust_source(json.loads(SCHEMA.read_text(encoding="utf-8")))
rustfmt = shutil.which("rustfmt")
require(rustfmt is not None, "rustfmt is required to parse-check the generated Frame v1 Rust module")
with tempfile.TemporaryDirectory(prefix="frame-v1-layout-rustfmt-") as temporary:
    generated_path = Path(temporary) / "gles2_frame_v1.rs"
    generated_path.write_text(generated, encoding="utf-8")
    subprocess.run(
        [rustfmt, "--emit", "stdout", "--edition", "2024", "--config", "skip_children=true", str(generated_path)],
        check=True,
        stdout=subprocess.DEVNULL,
    )

require("let mut offsets = [0usize; FIELD_COUNT];" in generated,
        "offset bookkeeping must not allocate before aggregate preflight")
require("size_of::<PavoFrameFieldV1>()\n            .checked_mul(FIELD_COUNT)" in generated,
        "aggregate budget must include every field descriptor")
require(".checked_add(size_of::<PavoGles2FrameV1>())" in generated,
        "aggregate budget must include the top-level frame descriptor")
require("let logical_payload_bytes = logical_total.checked_add(7).ok_or(FrameError::FrameTooLarge)? & !7;" in generated
        and "let storage_bytes = storage_total.checked_add(7).ok_or(FrameError::FrameTooLarge)? & !7;" in generated,
        "logical payload accounting and compact owned storage must both retain final 8-byte alignment")

require("fn preflight_frame_payload(total_payload_bytes: usize, next_payload_bytes: usize)" in generated,
        "encode_frame must have an incremental aggregate preflight")
require("fn preflight_screen_quads(total_payload_bytes: usize, count: usize)" in generated
        and "if count > MAX_SCREEN_QUADS" in generated
        and "preflight_wire_records(total_payload_bytes, count, 200)" in generated,
        "field 56 must apply its schema-derived quad cap and then the aggregate byte preflight")
require("fn push_frame_field<" in generated and "*total_payload_bytes = next_total;" in generated,
        "a field must be budget-checked before it is retained")
require("fn push_frame_generated<S: FrameFieldSink, F>" in generated
        and "fields.push_generated(field_id, element_count_u32, payload_bytes, fill)?;" in generated,
        "large record collections must use the bounded direct-generated sink instead of a reusable scratch Vec")
require("fn push_frame_generated_payload<S: FrameFieldSink, F>" in generated,
        "nested composites must have an explicit-size direct-generated field writer")
encode_start = generated.index("pub fn encode_frame<'frame, 'data: 'frame>(")
encode_end = generated.index("fn encode_frame_fields<", encode_start)
encode_body = generated[encode_start:encode_end]
layout_preflight = encode_body.index("let layout = frame_layout_for_frame(frame)?;")
writer_allocation = encode_body.index("FrameArenaWriter::new_with_borrowed(")
field_encoder = encode_body.index("encode_frame_fields(frame, &mut writer, post_root_token)?;")
require(layout_preflight < writer_allocation < field_encoder,
        "the allocation-free 71-field layout must preflight before the final arena is allocated and payload encoding starts")
require("let mut fields = Vec::new();" not in encode_body and "FrameArena::new(" not in encode_body,
        "production encode_frame must not retain Vec<OwnedFrameField> or rebuild a second arena")
fields_start = generated.index("fn encode_frame_fields<")
fields_end = generated.index("fn encode_frame_legacy(", fields_start)
encode_fields_body = generated[fields_start:fields_end]
require("OwnedFrameField::new" not in encode_fields_body,
        "production Frame encoding must not allocate an OwnedFrameField Vec for any field")
require("let mut fields = [FrameFieldLayout::default(); FIELD_COUNT];" in generated
        and "fn frame_layout_for_frame(frame: &crate::gfx::Frame<'_>)" in generated,
        "the first pass must use fixed-size stack metadata for all 71 fields")
require("fn hud_payload_len(" in generated and "fn clouds_payload_layout(" in generated
        and "fn lightning_payload_len(" in generated and "fn border_payload_layout(" in generated
        and "fn post_payload_len(" in generated,
        "the first pass must calculate exact nested lengths for all five composite fields")
require("let aggregate_bytes = logical_payload_bytes.checked_add(descriptor_bytes)" in generated,
        "the first pass must include every aligned payload, including borrowed entity bytes, and both descriptor allocations")
require("verify_frame_arena_layout(&arena, &layout)?;" in generated,
        "the first pass layout must be checked against the encoded packet metadata")
require("let mut accumulated_payload_bytes = 0usize;" in encode_fields_body,
        "encode_frame must track the accepted payload aggregate")
budgeted_pushes = (
    encode_fields_body.count("push_frame_field(&mut fields, &mut accumulated_payload_bytes,")
    + encode_fields_body.count("push_frame_bytes(&mut fields, &mut accumulated_payload_bytes,")
    + encode_fields_body.count("push_frame_generated(&mut fields, &mut accumulated_payload_bytes,")
    + encode_fields_body.count("push_frame_generated_payload(\n        &mut fields, &mut accumulated_payload_bytes,")
    + encode_fields_body.count("push_frame_entity_vertices(&mut fields, &mut accumulated_payload_bytes,")
)
require(budgeted_pushes == 69,
        "all 71 fields (including grouped fields) must use budgeted owned, borrowed-vertex or direct-generated pushes")
generated_pushes = list(re.finditer(r"push_frame_generated\(&mut fields, &mut accumulated_payload_bytes, (\d+),", encode_fields_body))
require(len(generated_pushes) == 4
        and "[(32u32, frame.debug_lines), (33, frame.debug_lines_on_top), (34, frame.debug_crosshair)]" in encode_fields_body
        and all(f"push_frame_entity_vertices(&mut fields, &mut accumulated_payload_bytes, {field_id}," in encode_fields_body
                for field_id in (39, 40, 49, 50, 51, 52, 54)),
        "all seven entity fields must use the dedicated borrowed-vertex path while other unbounded records keep direct writers")
require("fn push_generated<F>" in generated and "fn write_field_generated<F>" in generated,
        "the production FrameArenaWriter must expose a checked direct-slice fill path while the legacy oracle keeps its owned adapter")
require("encode_lightning_into(out, &frame.lightning)" in encode_fields_body
        and "fn lightning_payload_len(" in generated
        and "encode_border_into(out, border)" in encode_fields_body
        and "fn border_payload_layout(" in generated
        and "encode_clouds_into(out, input)" in encode_fields_body
        and "fn clouds_payload_layout(" in generated
        and "encode_hud_batch_into(out, frame.hud)" in encode_fields_body
        and "fn hud_payload_len(" in generated
        and "encode_post_effects_into(out, &frame.post_effects, post_root_token)" in encode_fields_body
        and "fn post_payload_len(" in generated,
        "fields 35 HUD, 47 clouds, 48 lightning, 58 border and 71 post effects must stream their bounded nested records into the final arena")
require("let mut bytes = Vec::new();" not in encode_fields_body,
        "production and legacy field encoders must not allocate a shared scratch Vec")

dynamic_reservations = list(re.finditer(r"reserve_wire_records\(&mut bytes, (.+), (\d+|MAX_DYNAMIC_LIGHTS)\)\?;", encode_fields_body))
require(not dynamic_reservations,
        "the production field encoder must not reserve or materialize per-field Vec payloads")
for field_id, marker in (
    (44, "preflight_wire_records(accumulated_payload_bytes, dynamic_light_count, 16)?;"),
    (45, "preflight_wire_records(accumulated_payload_bytes, colored_light_count, 32)?;"),
    (46, "preflight_wire_records(accumulated_payload_bytes, emissive_layer_count, 16)?;"),
):
    require(marker in encode_fields_body,
            f"bounded field {field_id} must preflight its complete stack-backed payload before writing")
field_41_push = encode_fields_body.index("push_frame_generated(&mut fields, &mut accumulated_payload_bytes, 41,")
field_42_push = encode_fields_body.index("push_frame_generated(&mut fields, &mut accumulated_payload_bytes, 42,", field_41_push)
require(field_41_push < field_42_push,
        "field 41's checked direct-slice writer must finish before field 42 encoding begins")
require("struct FrameArenaWriter" in generated
        and "fn write_field(&mut self, field: OwnedFrameField)" in generated
        and "fields.try_reserve_exact(FIELD_COUNT)" in generated
        and "storage.try_reserve_exact(storage_len)" in generated
        and "bytes.chunks(size_of::<AlignedBytes>())" in generated
        and "destination[..source.len()].copy_from_slice(source)" in generated,
        "FrameArenaWriter must reserve the descriptor/final aligned arena once and copy each field into its preflighted span")
require("fn new_with_storage_gate<F>(" in generated
        and "before_payload_storage(" in generated
        and "checked_mul(size_of::<AlignedBytes>())" in generated,
        "the direct writer must expose the exact aligned payload reservation request after budget validation and before final arena reservation")
require("fn push_bytes(&mut self, field_id: u32, element_count: u32, bytes: &[u8])" in generated
        and "fn write_field_bytes(&mut self, field_id: u32, element_count: u32, bytes: &[u8])" in generated,
        "the live FrameArenaWriter must accept borrowed field bytes without first constructing OwnedFrameField")
require("fn write_borrowed_vertices(" in generated
        and "data: if count == 0 { ptr::null() } else { retained.as_ptr().cast::<c_void>() }" in generated
        and "borrowed_vertices: [Option<&'frame [crate::mesher::Vertex]>; FIELD_COUNT]" in generated,
        "entity vertex descriptors must borrow and retain the original Frame slices without copying into storage")
for field_id, expression in (
    (2, "frame.yaw.to_le_bytes()"),
    (3, "frame.pitch.to_le_bytes()"),
    (4, "frame.fov_degrees.to_le_bytes()"),
    (7, "u32::from(frame.first_person).to_le_bytes()"),
    (12, "u32::from(frame.shadow_cache).to_le_bytes()"),
    (13, "frame.distance.to_le_bytes()"),
    (14, "frame.detail_distance.to_le_bytes()"),
    (15, "u32::from(frame.distant_terrain).to_le_bytes()"),
    (16, "frame.depth_far.to_le_bytes()"),
    (17, "u32::from(frame.underwater).to_le_bytes()"),
    (19, "u32::from(frame.cave_culling).to_le_bytes()"),
    (20, "u32::from(frame.title).to_le_bytes()"),
    (21, "u32::from(frame.sky_blocked).to_le_bytes()"),
    (22, "u32::from(frame.skybox).to_le_bytes()"),
    (23, "u32::from(frame.end_sky).to_le_bytes()"),
    (28, "u32::from(frame.dark_disc).to_le_bytes()"),
    (30, "u32::from(frame.outline_after_terrain).to_le_bytes()"),
    (31, "u32::from(frame.outline_high_contrast).to_le_bytes()"),
    (36, "frame.glint_alpha.to_le_bytes()"),
    (37, "frame.glint_ticks.to_le_bytes()"),
    (38, "u32::from(frame.nether_lighting).to_le_bytes()"),
    (55, "frame.hand_fov_degrees.to_le_bytes()"),
    (59, "frame.game_time.to_le_bytes()"),
    (60, "frame.shader_game_time.to_le_bytes()"),
    (63, "frame.ticks.to_le_bytes()"),
    (65, "frame.night_vision.to_le_bytes()"),
    (66, "frame.block_flicker.to_le_bytes()"),
    (67, "frame.boss_darken.to_le_bytes()"),
    (69, "u32::from(frame.menu_blur_cache).to_le_bytes()"),
    (70, "frame.chunk_fade.to_le_bytes()"),
):
    require(f"push_frame_bytes(&mut fields, &mut accumulated_payload_bytes, {field_id}, 1, &{expression})?;" in encode_fields_body,
            f"fixed scalar Frame field {field_id} must write its stack byte array directly into the final arena")
for field_id, payload in (
    (1, "camera_bytes"),
    (5, "eye_bytes"),
    (6, "eye_rotation_bytes"),
    (8, "bob_bytes"),
    (9, "spin_bytes"),
    (10, "sky_bytes"),
    (11, "shadow_revision_bytes"),
    (26, "water_fog_bytes"),
    (43, "weather_time_bytes"),
    (61, "end_portal_sprite_bytes"),
    (62, "crumbling_sprite_bytes"),
    (64, "darkness_bytes"),
):
    require(f"push_frame_bytes(&mut fields, &mut accumulated_payload_bytes, {field_id}, 1, &{payload})?;" in encode_fields_body,
            f"fixed vector Frame field {field_id} must write its stack buffer directly into the final arena")
for field_id, marker in (
    (18, "push_frame_bytes(&mut fields, &mut accumulated_payload_bytes, 18, water_plane_count, &water_plane_bytes[..water_plane_count as usize * 4])?;"),
    (24, "push_frame_bytes(&mut fields, &mut accumulated_payload_bytes, 24, end_sky_sprite_count, &end_sky_sprite_bytes[..end_sky_sprite_count as usize * 16])?;"),
    (25, "push_frame_bytes(&mut fields, &mut accumulated_payload_bytes, 25, environment_fog_count, &environment_fog_bytes[..environment_fog_count as usize * 8])?;"),
    (27, "push_frame_bytes(&mut fields, &mut accumulated_payload_bytes, 27, fog_count, &fog_bytes[..fog_count as usize * 40])?;"),
    (53, "push_frame_bytes(&mut fields, &mut accumulated_payload_bytes, 53, star_count, &star_bytes[..star_count as usize * 68])?;"),
    (57, "push_frame_bytes(&mut fields, &mut accumulated_payload_bytes, 57, 1, &pack_bytes)?;"),
    (68, "push_frame_bytes(&mut fields, &mut accumulated_payload_bytes, 68, menu_blur_count, &menu_blur_bytes[..menu_blur_count as usize * 4])?;"),
):
    require(marker in encode_fields_body,
            f"optional/fixed Frame field {field_id} must write its stack payload directly into the final arena")
for field_id, marker in (
    (44, "push_frame_bytes(&mut fields, &mut accumulated_payload_bytes, 44, dynamic_light_count as u32, &dynamic_light_bytes[..dynamic_light_offset])?;"),
    (45, "push_frame_bytes(&mut fields, &mut accumulated_payload_bytes, 45, colored_light_count as u32, &colored_light_bytes[..colored_light_offset])?;"),
    (46, "push_frame_bytes(&mut fields, &mut accumulated_payload_bytes, 46, emissive_layer_count as u32, &emissive_layer_bytes[..emissive_layer_offset])?;"),
):
    require(marker in encode_fields_body,
            f"bounded dynamic Frame field {field_id} must serialize from its capped stack buffer into the final arena")
require("self.fields.as_ptr()" in generated
        and "self.storage.as_ptr().cast::<u8>()" in generated
        and "self.next_field != FIELD_COUNT" in generated,
        "the final descriptor must reference stable arena storage and exactly 71 ordered field descriptors")
require("impl FrameFieldSink for Vec<OwnedFrameField>" in generated
        and "fn encode_frame_legacy(" in generated
        and "direct FrameArenaWriter must match the legacy 71-field packet byte-for-byte" in generated,
        "the legacy Vec encoder must remain available as a byte-for-byte differential oracle")
require("fn borrowed_entity_fields_keep_original_pointers_without_payload_storage()" in generated
        and "fn borrowed_entity_fields_reject_mismatched_lengths_and_invalid_quad_counts()" in generated
        and "fn borrowed_entity_payloads_still_consume_the_logical_aggregate_budget()" in generated
        and "fn encode_frame_return_type_keeps_borrowed_slices_inside_the_frame_borrow()" in generated,
        "zero-copy regression tests must cover pointer identity, no storage allocation, bounds, budget and lifetime")

budget_check = generated.index("if aggregate_bytes as u64 > MAX_FRAME_BYTES")
content_scan = generated.index("validate_composite_payload(id, &payload.bytes)?;", budget_check)
storage_gate = generated.index("before_payload_storage();", budget_check)
storage_reserve = generated.index("storage.try_reserve_exact(storage_len)", storage_gate)
payload_copy = generated.index("for (byte_index, byte) in payload.bytes.iter().copied().enumerate()", storage_reserve)
require(budget_check < content_scan < storage_gate < storage_reserve < payload_copy,
        "aggregate rejection must precede payload scans, storage reserve and copy")

test_start = generated.index("fn frame_arena_rejects_aggregate_payload_alignment_and_descriptors_before_storage()")
test_end = generated.index("#[test]", test_start)
budget_test = generated[test_start:test_end]
require("OwnedFrameField::new(\n            39, entity_count" in budget_test,
        "budget test must construct a separately valid entity payload")
require("OwnedFrameField::new(\n            41, span_count" in budget_test,
        "budget test must construct a separately valid span payload")
require("assert!(!reached_payload_storage" in budget_test,
        "budget test must prove rejection precedes storage allocation/copy")

boundary_start = generated.index(
    "fn frame_arena_writer_accepts_largest_aligned_budget_and_rejects_next_unit_before_storage()"
)
boundary_end = generated.index("#[test]", boundary_start)
boundary_test = generated[boundary_start:boundary_end]
require("largest_storage" in boundary_test and "largest_aggregate" in boundary_test,
        "direct-writer budget test must calculate the largest aligned storage and aggregate")
require(re.search(r"largest_aggregate\s*\+\s*size_of::<AlignedBytes>\(\)", boundary_test) is not None,
        "direct-writer budget test must exercise the first aligned unit above the aggregate limit")
require(re.search(r"assert!\s*\(\s*!rejected_storage_started\s*,", boundary_test) is not None,
        "direct-writer budget test must prove the over-budget frame is rejected before final storage reservation")
require("accepted_storage_bytes, largest_storage" in boundary_test
        and "peak_requested_bytes = field_descriptor_request_bytes + accepted_storage_bytes" in boundary_test
        and "aggregate_accounted_bytes = peak_requested_bytes + size_of::<PavoGles2FrameV1>()" in boundary_test
        and "aggregate_accounted_bytes, largest_aggregate" in boundary_test
        and "injected_failure_requested, largest_storage" in boundary_test
        and "allocation_failure.err(), Some(FrameError::FrameTooLarge)" in boundary_test,
        "direct-writer budget test must measure the exact single-arena request and inject a fallible reservation error")

incremental_test_start = generated.index("fn encode_frame_preflights_field_41_before_field_42_or_later_encoding()")
incremental_test_end = generated.index("#[test]", incremental_test_start)
incremental_test = generated[incremental_test_start:incremental_test_end]
require("preflight_wire_records(total_payload_bytes, span_count, 28)" in incremental_test,
        "incremental regression test must overflow at field 41 count/stride preflight")
require("field_42_encode_count, 0" in incremental_test,
        "incremental regression test must prove field 42+ encoding is skipped")
require("fields.last().unwrap().field_id, 40" in incremental_test,
        "field 41 must be rejected before being retained")

entity_bytes = 190_650 * 44
span_bytes = 299_593 * 28
raw_pair = entity_bytes + span_bytes
aligned_pair = (raw_pair + 7) & ~7
require(entity_bytes <= MAX_FIELD_BYTES and span_bytes <= MAX_FIELD_BYTES,
        "each test field must remain individually within 8 MiB")
require(raw_pair <= MAX_FRAME_BYTES,
        "raw payload pair should fit before alignment and descriptor overhead")
require(aligned_pair > raw_pair,
        "test payload pair must exercise final alignment padding")
for field_descriptor_size in (28, 32):
    descriptors = field_descriptor_size * 71 + 48
    require(aligned_pair + descriptors > MAX_FRAME_BYTES,
            f"ARM pointer-size descriptor accounting ({field_descriptor_size}) must exceed 16 MiB")

print("PASS: Frame v1 preflights all 71 fields and five nested layouts, counts borrowed entity bytes in the 16 MiB logical aggregate, and reserves only compact owned storage.")
