#!/usr/bin/env python3
"""Bind the live GLES2 HUD stream to the validated Frame v1 HUD payload."""
import argparse
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("source", type=Path)
root = parser.parse_args().source.resolve()
native = root / "crates/horizon-android/gles2_native.rs"
runtime = root / "crates/horizon-client/src/android/gles2_egl.rs"
if not native.is_file() or not runtime.is_file():
    raise SystemExit("Native GLES2 backend must be installed before the Frame v1 HUD consumer")

def once(source: str, old: str, new: str, label: str) -> str:
    if new in source:
        if source.count(new) != 1:
            raise SystemExit(f"{label}: duplicate installed block")
        return source
    count = source.count(old)
    if count != 1:
        raise SystemExit(f"{label}: expected one insertion anchor, found {count}")
    return source.replace(old, new, 1)

native_source = native.read_text(encoding="utf-8")
runtime_source = runtime.read_text(encoding="utf-8")

consumer = r'''
fn frame_v1_hud_read_u32(bytes: &[u8], offset: usize) -> Result<u32, String> {
    let end = offset.checked_add(4).ok_or_else(|| "Frame v1 HUD offset overflow".to_owned())?;
    let raw: [u8; 4] = bytes.get(offset..end)
        .ok_or_else(|| "Frame v1 HUD header is truncated".to_owned())?
        .try_into().map_err(|_| "Frame v1 HUD u32 decode failed".to_owned())?;
    Ok(u32::from_le_bytes(raw))
}

fn frame_v1_hud_read_f32(bytes: &[u8], offset: usize) -> Result<f32, String> {
    let value = f32::from_bits(frame_v1_hud_read_u32(bytes, offset)?);
    if !value.is_finite() {
        return Err("Frame v1 HUD contains a non-finite float".to_owned());
    }
    Ok(value)
}

fn frame_v1_hud_nested<'a>(
    bytes: &'a [u8], ref_offset: usize, stride: usize,
) -> Result<&'a [u8], String> {
    let offset = frame_v1_hud_read_u32(bytes, ref_offset)? as usize;
    let count = frame_v1_hud_read_u32(bytes, ref_offset + 4)? as usize;
    if stride == 0 {
        return Err("Frame v1 HUD nested stride is zero".to_owned());
    }
    if count == 0 {
        return if offset == 0 { Ok(&[]) }
            else { Err("Empty Frame v1 HUD nested reference has a non-zero offset".to_owned()) };
    }
    if offset < 84 || offset & 7 != 0 {
        return Err("Frame v1 HUD nested reference is not aligned or overlaps its header".to_owned());
    }
    let length = count.checked_mul(stride)
        .ok_or_else(|| "Frame v1 HUD nested byte count overflow".to_owned())?;
    let end = offset.checked_add(length)
        .ok_or_else(|| "Frame v1 HUD nested range overflow".to_owned())?;
    bytes.get(offset..end)
        .ok_or_else(|| "Frame v1 HUD nested range exceeds its payload".to_owned())
}

fn frame_v1_hud_float_matches(bytes: &[u8], offset: usize, expected: f32) -> Result<(), String> {
    let actual = frame_v1_hud_read_f32(bytes, offset)?;
    if actual.to_bits() != expected.to_bits() {
        return Err(format!("Frame v1 HUD float mismatch at byte {offset}"));
    }
    Ok(())
}

/// Decode the complete HUD batch from Frame v1 into owned Horizon render data.
/// The returned batch owns every glyph byte; no pointer into FrameArena escapes.
pub(crate) fn decode_frame_v1_hud_batch(
    field: &NativeFrameFieldViewV1,
) -> Result<horizon_client_render::hud::HudBatch, String> {
    use horizon_client_render::hud::{Blend, EndPortalFill, HudBatch, HudVertex};

    const MAX_HUD_FIELD_BYTES: usize = 8 * 1024 * 1024;
    if field.field_id != 35 || field.element_count != 1 || field.element_stride != 84
        || field.payload_bytes < 84 || field.payload_bytes as usize > MAX_HUD_FIELD_BYTES
        || field.data.is_null()
    {
        return Err("Frame v1 HUD field 35 has an invalid composite descriptor".to_owned());
    }
    let bytes = unsafe { std::slice::from_raw_parts(field.data, field.payload_bytes as usize) };
    let scale = frame_v1_hud_read_f32(bytes, 8)?;
    let width = frame_v1_hud_read_f32(bytes, 12)?;
    let height = frame_v1_hud_read_f32(bytes, 16)?;
    let glint_alpha = frame_v1_hud_read_f32(bytes, 72)?;
    let game_time = frame_v1_hud_read_f32(bytes, 76)?;
    if scale <= 0.0 || width <= 0.0 || height <= 0.0 {
        return Err("Frame v1 HUD dimensions or scale are not positive".to_owned());
    }
    let end_portal = EndPortalFill {
        sprites: [
            [
                frame_v1_hud_read_f32(bytes, 36)?,
                frame_v1_hud_read_f32(bytes, 40)?,
                frame_v1_hud_read_f32(bytes, 44)?,
                frame_v1_hud_read_f32(bytes, 48)?,
            ],
            [
                frame_v1_hud_read_f32(bytes, 52)?,
                frame_v1_hud_read_f32(bytes, 56)?,
                frame_v1_hud_read_f32(bytes, 60)?,
                frame_v1_hud_read_f32(bytes, 64)?,
            ],
        ],
        game_time: frame_v1_hud_read_f32(bytes, 68)?,
    };

    let vertex_count = frame_v1_hud_read_u32(bytes, 4)? as usize;
    let vertex_bytes = frame_v1_hud_nested(bytes, 0, 36)?;
    let expected_vertex_bytes = vertex_count.checked_mul(36)
        .ok_or_else(|| "Frame v1 HUD vertex byte count overflow".to_owned())?;
    if vertex_bytes.len() != expected_vertex_bytes {
        return Err("Frame v1 HUD vertex slice length is not canonical".to_owned());
    }
    let mut vertices = Vec::new();
    vertices.try_reserve_exact(vertex_count)
        .map_err(|_| "Not enough memory to decode Frame v1 HUD vertices".to_owned())?;
    for index in 0..vertex_count {
        let at = index.checked_mul(36)
            .ok_or_else(|| "Frame v1 HUD vertex offset overflow".to_owned())?;
        let text = match frame_v1_hud_read_u32(vertex_bytes, at + 32)? {
            0 => 0,
            1 => 1,
            _ => return Err(format!("Frame v1 HUD text flag is not canonical at vertex {index}")),
        };
        vertices.push(HudVertex {
            pos: [
                frame_v1_hud_read_f32(vertex_bytes, at)?,
                frame_v1_hud_read_f32(vertex_bytes, at + 4)?,
            ],
            uv: [
                frame_v1_hud_read_f32(vertex_bytes, at + 8)?,
                frame_v1_hud_read_f32(vertex_bytes, at + 12)?,
            ],
            color: frame_v1_hud_read_u32(vertex_bytes, at + 16)?,
            depth: frame_v1_hud_read_f32(vertex_bytes, at + 20)?,
            glint_uv: [
                frame_v1_hud_read_f32(vertex_bytes, at + 24)?,
                frame_v1_hud_read_f32(vertex_bytes, at + 28)?,
            ],
            text,
        });
    }

    let patch_count = frame_v1_hud_read_u32(bytes, 24)? as usize;
    let patch_bytes = frame_v1_hud_nested(bytes, 20, 24)?;
    let expected_patch_bytes = patch_count.checked_mul(24)
        .ok_or_else(|| "Frame v1 HUD patch header byte count overflow".to_owned())?;
    if patch_bytes.len() != expected_patch_bytes {
        return Err("Frame v1 HUD patch header slice length is not canonical".to_owned());
    }
    let mut patches = Vec::new();
    patches.try_reserve_exact(patch_count)
        .map_err(|_| "Not enough memory to decode Frame v1 HUD patches".to_owned())?;
    for index in 0..patch_count {
        let at = index.checked_mul(24)
            .ok_or_else(|| "Frame v1 HUD patch header offset overflow".to_owned())?;
        let x = frame_v1_hud_read_u32(patch_bytes, at)?;
        let y = frame_v1_hud_read_u32(patch_bytes, at + 4)?;
        let width = frame_v1_hud_read_u32(patch_bytes, at + 8)?;
        let height = frame_v1_hud_read_u32(patch_bytes, at + 12)?;
        if width == 0 || height == 0 {
            return Err(format!("Frame v1 HUD glyph patch is empty at patch {index}"));
        }
        x.checked_add(width).ok_or_else(|| "Frame v1 HUD patch x extent overflow".to_owned())?;
        y.checked_add(height).ok_or_else(|| "Frame v1 HUD patch y extent overflow".to_owned())?;
        let expected_rgba = (width as usize).checked_mul(height as usize)
            .and_then(|pixels| pixels.checked_mul(4))
            .ok_or_else(|| "Frame v1 HUD glyph pixel count overflow".to_owned())?;
        let rgba_offset = frame_v1_hud_read_u32(patch_bytes, at + 16)? as usize;
        let rgba_count = frame_v1_hud_read_u32(patch_bytes, at + 20)? as usize;
        if rgba_count != expected_rgba || rgba_offset < 84 || rgba_offset & 7 != 0 {
            return Err(format!("Frame v1 HUD glyph pixel reference is invalid at patch {index}"));
        }
        let rgba_end = rgba_offset.checked_add(rgba_count)
            .ok_or_else(|| "Frame v1 HUD glyph pixel range overflow".to_owned())?;
        let rgba_source = bytes.get(rgba_offset..rgba_end)
            .ok_or_else(|| format!("Frame v1 HUD glyph pixels exceed field 35 at patch {index}"))?;
        let mut rgba = Vec::new();
        rgba.try_reserve_exact(expected_rgba)
            .map_err(|_| "Not enough memory to own Frame v1 HUD glyph pixels".to_owned())?;
        rgba.extend_from_slice(rgba_source);
        patches.push(horizon_client_render::font::Patch { x, y, width, height, rgba });
    }

    let run_count = frame_v1_hud_read_u32(bytes, 32)? as usize;
    let run_bytes = frame_v1_hud_nested(bytes, 28, 28)?;
    let expected_run_bytes = run_count.checked_mul(28)
        .ok_or_else(|| "Frame v1 HUD blend byte count overflow".to_owned())?;
    if run_bytes.len() != expected_run_bytes || run_count > vertex_count {
        return Err("Frame v1 HUD blend slice length or count is invalid".to_owned());
    }
    let mut blends = Vec::new();
    blends.try_reserve_exact(run_count)
        .map_err(|_| "Not enough memory to decode Frame v1 HUD blend runs".to_owned())?;
    let mut previous_end = 0u32;
    for index in 0..run_count {
        let at = index.checked_mul(28)
            .ok_or_else(|| "Frame v1 HUD blend offset overflow".to_owned())?;
        let start = frame_v1_hud_read_u32(run_bytes, at)?;
        let end = frame_v1_hud_read_u32(run_bytes, at + 4)?;
        if start >= end || end as usize > vertex_count || (index != 0 && start < previous_end) {
            return Err(format!("Frame v1 HUD blend range is invalid at run {index}"));
        }
        previous_end = end;
        let tag = frame_v1_hud_read_u32(run_bytes, at + 8)?;
        let scissor = [
            frame_v1_hud_read_u32(run_bytes, at + 12)?,
            frame_v1_hud_read_u32(run_bytes, at + 16)?,
            frame_v1_hud_read_u32(run_bytes, at + 20)?,
            frame_v1_hud_read_u32(run_bytes, at + 24)?,
        ];
        let blend = match tag {
            0 => Blend::Alpha,
            1 => Blend::Invert,
            2 => Blend::Additive,
            3 => Blend::Depth(scissor),
            4 => Blend::Vignette,
            5 => Blend::EndPortal,
            _ => return Err(format!("Frame v1 HUD blend tag is invalid at run {index}")),
        };
        blends.push((start..end, blend));
    }

    let blur_at = frame_v1_hud_read_u32(bytes, 80)?;
    if blur_at as usize > vertex_count {
        return Err("Frame v1 HUD blur boundary exceeds the vertex stream".to_owned());
    }
    Ok(HudBatch {
        vertices,
        scale,
        width,
        height,
        patches,
        blends,
        end_portal,
        glint_alpha,
        game_time,
        blur_at,
        inline_profiles: Vec::new(),
    })
}

/// Check the exact HUD batch serialized into Frame v1 against the vertex/run/patch
/// stream that will be submitted to GLES2. Animated atlas patches may follow the
/// serialized base patches; the base prefix must match byte-for-byte.
pub(crate) fn validate_frame_v1_hud_payload(
    field: &NativeFrameFieldViewV1,
    hud: &horizon_client_render::gles2_hud::Gles2HudFrame<'_>,
) -> Result<(), String> {
    if field.field_id != 35 || field.element_count != 1 || field.element_stride != 84
        || field.payload_bytes < 84 || field.data.is_null()
    {
        return Err("Frame v1 HUD field 35 has an invalid composite descriptor".to_owned());
    }
    let bytes = unsafe { std::slice::from_raw_parts(field.data, field.payload_bytes as usize) };
    frame_v1_hud_float_matches(bytes, 8, hud.scale)?;
    frame_v1_hud_float_matches(bytes, 12, hud.width)?;
    frame_v1_hud_float_matches(bytes, 16, hud.height)?;
    for (index, value) in hud.end_portal.sprites.iter().flatten().enumerate() {
        frame_v1_hud_float_matches(bytes, 36 + index * 4, *value)?;
    }
    frame_v1_hud_float_matches(bytes, 68, hud.end_portal.game_time)?;
    frame_v1_hud_float_matches(bytes, 72, hud.glint_alpha)?;
    frame_v1_hud_float_matches(bytes, 76, hud.game_time)?;
    if frame_v1_hud_read_u32(bytes, 80)? != hud.blur_at {
        return Err("Frame v1 HUD blur boundary does not match the submitted HUD".to_owned());
    }

    let vertices = frame_v1_hud_nested(bytes, 0, 36)?;
    let vertex_count = frame_v1_hud_read_u32(bytes, 4)? as usize;
    let expected_vertex_bytes = vertex_count.checked_mul(36)
        .ok_or_else(|| "Frame v1 HUD vertex byte count overflow".to_owned())?;
    if vertex_count != hud.vertices.len() || vertices.len() != expected_vertex_bytes {
        return Err("Frame v1 HUD vertex count differs from the submitted GLES2 batch".to_owned());
    }
    for (index, vertex) in hud.vertices.iter().enumerate() {
        let at = index * 36;
        for (component, value) in vertex.position.iter().chain(vertex.uv.iter()).enumerate() {
            frame_v1_hud_float_matches(vertices, at + component * 4, *value)?;
        }
        if vertices[at + 16..at + 20] != vertex.color {
            return Err(format!("Frame v1 HUD vertex color mismatch at vertex {index}"));
        }
        frame_v1_hud_float_matches(vertices, at + 20, vertex.depth)?;
        frame_v1_hud_float_matches(vertices, at + 24, vertex.glint_uv[0])?;
        frame_v1_hud_float_matches(vertices, at + 28, vertex.glint_uv[1])?;
        let expected_text = if vertex.text == 0.0 {
            0
        } else if vertex.text == 1.0 {
            1
        } else {
            return Err(format!("GLES2 HUD text attribute is not canonical at vertex {index}"));
        };
        if frame_v1_hud_read_u32(vertices, at + 32)? != expected_text {
            return Err(format!("Frame v1 HUD text flag mismatch at vertex {index}"));
        }
    }

    let runs = frame_v1_hud_nested(bytes, 28, 28)?;
    let run_count = frame_v1_hud_read_u32(bytes, 32)? as usize;
    // Horizon stores only non-Alpha overrides in HudBatch::blends. The GLES2
    // adapter expands the gaps into explicit Alpha runs for drawing.
    let expected_run_bytes = run_count.checked_mul(28)
        .ok_or_else(|| "Frame v1 HUD run byte count overflow".to_owned())?;
    if run_count != hud.wire_blends.len() || runs.len() != expected_run_bytes {
        return Err("Frame v1 HUD serialized blend-run count differs from the submitted batch".to_owned());
    }
    let mut previous_run_end = 0u32;
    for (index, run) in hud.wire_blends.iter().enumerate() {
        let at = index * 28;
        let serialized_start = frame_v1_hud_read_u32(runs, at)?;
        let serialized_end = frame_v1_hud_read_u32(runs, at + 4)?;
        if serialized_start >= serialized_end || serialized_end > vertex_count as u32
            || (index != 0 && serialized_start < previous_run_end)
        {
            return Err(format!("Frame v1 HUD blend range is invalid at run {index}"));
        }
        previous_run_end = serialized_end;
        let end = run.first_vertex.checked_add(run.vertex_count)
            .ok_or_else(|| "GLES2 HUD run range overflow".to_owned())?;
        if frame_v1_hud_read_u32(runs, at)? != run.first_vertex
            || frame_v1_hud_read_u32(runs, at + 4)? != end
            || frame_v1_hud_read_u32(runs, at + 8)? != run.blend
        {
            return Err(format!("Frame v1 HUD draw-run mismatch at run {index}"));
        }
        for (component, expected) in run.scissor_top_left.iter().enumerate() {
            if frame_v1_hud_read_u32(runs, at + 12 + component * 4)? != *expected {
                return Err(format!("Frame v1 HUD scissor mismatch at run {index}"));
            }
        }
    }

    let patches = frame_v1_hud_nested(bytes, 20, 24)?;
    let patch_count = frame_v1_hud_read_u32(bytes, 24)? as usize;
    let expected_patch_bytes = patch_count.checked_mul(24)
        .ok_or_else(|| "Frame v1 HUD patch byte count overflow".to_owned())?;
    if patch_count != hud.base_patch_count || patch_count > hud.patches.len() || patches.len() != expected_patch_bytes {
        return Err("Frame v1 HUD base-patch count differs from the submitted GLES2 batch".to_owned());
    }
    for index in 0..patch_count {
        let at = index * 24;
        let patch = &hud.patches[index];
        let x = frame_v1_hud_read_u32(patches, at)?;
        let y = frame_v1_hud_read_u32(patches, at + 4)?;
        let width = frame_v1_hud_read_u32(patches, at + 8)?;
        let height = frame_v1_hud_read_u32(patches, at + 12)?;
        if width == 0 || height == 0 {
            return Err(format!("Frame v1 HUD patch has an empty rectangle at patch {index}"));
        }
        let x_end = x.checked_add(width)
            .ok_or_else(|| "Frame v1 HUD patch x extent overflow".to_owned())?;
        let y_end = y.checked_add(height)
            .ok_or_else(|| "Frame v1 HUD patch y extent overflow".to_owned())?;
        if x_end > hud.atlas_width || y_end > hud.atlas_height {
            return Err(format!("Frame v1 HUD patch exceeds atlas bounds at patch {index}"));
        }
        if (x, y, width, height) != (patch.x, patch.y, patch.width, patch.height) {
            return Err(format!("Frame v1 HUD patch rectangle mismatch at patch {index}"));
        }
        let rgba_offset = frame_v1_hud_read_u32(patches, at + 16)? as usize;
        let rgba_count = frame_v1_hud_read_u32(patches, at + 20)? as usize;
        let expected = (width as usize).checked_mul(height as usize)
            .and_then(|pixels| pixels.checked_mul(4))
            .ok_or_else(|| "Frame v1 HUD patch pixel count overflow".to_owned())?;
        if rgba_count != expected || (rgba_count != 0 && patch.rgba.is_null()) {
            return Err(format!("Frame v1 HUD patch byte count is invalid at patch {index}"));
        }
        if rgba_count == 0 {
            if rgba_offset != 0 {
                return Err("Empty Frame v1 HUD patch has a non-zero pixel offset".to_owned());
            }
            continue;
        }
        if rgba_offset < 84 || rgba_offset & 7 != 0 {
            return Err(format!("Frame v1 HUD patch pixels are misaligned at patch {index}"));
        }
        let end = rgba_offset.checked_add(rgba_count)
            .ok_or_else(|| "Frame v1 HUD patch range overflow".to_owned())?;
        let source = bytes.get(rgba_offset..end)
            .ok_or_else(|| format!("Frame v1 HUD patch pixels exceed field 35 at patch {index}"))?;
        let submitted = unsafe { std::slice::from_raw_parts(patch.rgba, rgba_count) };
        if source != submitted {
            return Err(format!("Frame v1 HUD patch pixels differ at patch {index}"));
        }
    }
    Ok(())
}
'''
native_anchor = "pub(crate) fn decode_frame_v1_entity_vertices("
if "pub(crate) fn validate_frame_v1_hud_payload(" not in native_source:
    if native_source.count(native_anchor) != 1:
        raise SystemExit("Could not uniquely locate Frame v1 decoder insertion point")
    native_source = native_source.replace(native_anchor, consumer + "\n" + native_anchor, 1)

runtime_anchor = "        let native_frame_fields = self.renderer.validate_frame_v1(packet.descriptor(), generation)?;\n"
runtime_call = runtime_anchor + "        let hud_field = native_frame_fields.field(35)?;\n        let frame_hud_batch = super::gles2_native::decode_frame_v1_hud_batch(hud_field)?;\n        if frame_hud_batch.blur_at != 0 {\n            return Err(\"GLES2 partial frame cannot render HUD background blur boundary yet\".to_owned());\n        }\n        let frame_hud = horizon_client_render::gles2_hud::rebind_frame_v1(frame_hud_batch, hud)?;\n        super::gles2_native::validate_frame_v1_hud_payload(hud_field, &frame_hud)?;\n"
runtime_source = once(runtime_source, runtime_anchor, runtime_call, "Live Frame v1 HUD validation")

blur_gate = "        } else if frame.hud.blur_at != 0 {\n            Some(\"HUD background blur boundary\")\n"
if blur_gate in runtime_source:
    runtime_source = runtime_source.replace(blur_gate, "", 1)
runtime_source = once(
    runtime_source,
    "        self.renderer.ensure_hud_initialized(hud)?;\n",
    "        self.renderer.ensure_hud_initialized(&frame_hud)?;\n",
    "Frame v1 HUD resource initialization",
)
runtime_source = once(
    runtime_source,
    "        self.draw_hud(generation, hud, framebuffer_size)?;\n",
    "        self.draw_hud(generation, &frame_hud, framebuffer_size)?;\n",
    "Frame v1 HUD draw submission",
)

for marker in (
    "pub(crate) fn validate_frame_v1_hud_payload(",
    "pub(crate) fn decode_frame_v1_hud_batch(",
    "decode_frame_v1_hud_batch(hud_field)?;",
    "rebind_frame_v1(frame_hud_batch, hud)?;",
    "self.renderer.ensure_hud_initialized(&frame_hud)?;",
    "self.draw_hud(generation, &frame_hud, framebuffer_size)?;",
    "frame_v1_hud_nested(bytes, 0, 36)?",
    "frame_v1_hud_nested(bytes, 28, 28)?",
    "frame_v1_hud_nested(bytes, 20, 24)?",
    "validate_frame_v1_hud_payload(hud_field, &frame_hud)?;",
):
    if marker not in native_source + runtime_source:
        raise SystemExit("Frame v1 HUD consumer postcondition missing: " + marker)

native.write_text(native_source, encoding="utf-8")
runtime.write_text(runtime_source, encoding="utf-8")
print("Installed Frame v1 field-35 validation against the live GLES2 HUD vertex, run and patch stream.")
