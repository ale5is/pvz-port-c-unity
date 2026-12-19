use std::ffi::{CStr, c_char, c_void};
use horizon_render_api::WindowGeneration;
use std::marker::PhantomData;
use std::ptr::NonNull;
use std::thread::{self, ThreadId};

const _: () = assert!(std::mem::size_of::<horizon_client_render::gles2_hud::Gles2HudVertex>() == 36);
const _: () = assert!(std::mem::size_of::<horizon_client_render::gles2_hud::Gles2DrawRun>() == 28);
const _: () = assert!(std::mem::size_of::<horizon_client_render::gles2_hud::Gles2HudPatch>() == 16 + std::mem::size_of::<usize>());

#[repr(C)]
#[derive(Clone, Copy)]
pub(crate) struct HorizonTerrainVertex {
    pub position: [f32; 3],
    pub uv: [u16; 2],
    pub layer: u16,
    pub light: u16,
    pub color: u32,
}
const _: () = assert!(std::mem::size_of::<HorizonTerrainVertex>() == 24);

#[repr(C)]
#[derive(Clone, Copy, Default)]
pub(crate) struct Gles2EntityVertex {
    pub position: [f32; 3],
    pub uv: [f32; 2],
    pub atlas_origin: [f32; 2],
    pub atlas_scale: [f32; 2],
    pub color: [u8; 4],
    pub emission: u8,
    pub material_flags: u8,
    pub light: [u8; 2],
    /// Low 16-bit overlay id; paired with entity_tier in GLES2 attribute 6.
    pub opaque_layer: f32,
    /// HDR tier packed in Vertex::layer bits 16..23; exact as an f32 integer.
    pub entity_tier: f32,
    /// Horizon Vertex::glint_uv. Bound as attribute 7 only for direct-UV entities.
    pub glint_uv: [f32; 2],
}
const _: () = assert!(std::mem::size_of::<Gles2EntityVertex>() == 60);
const _: () = assert!(std::mem::offset_of!(Gles2EntityVertex, uv) == 12);
const _: () = assert!(std::mem::offset_of!(Gles2EntityVertex, atlas_origin) == 20);
const _: () = assert!(std::mem::offset_of!(Gles2EntityVertex, atlas_scale) == 28);
const _: () = assert!(std::mem::offset_of!(Gles2EntityVertex, color) == 36);
const _: () = assert!(std::mem::offset_of!(Gles2EntityVertex, emission) == 40);
const _: () = assert!(std::mem::offset_of!(Gles2EntityVertex, light) == 42);
const _: () = assert!(std::mem::offset_of!(Gles2EntityVertex, opaque_layer) == 44);
const _: () = assert!(std::mem::offset_of!(Gles2EntityVertex, entity_tier) == 48);
const _: () = assert!(std::mem::offset_of!(Gles2EntityVertex, glint_uv) == 52);

/// Verify quad-local material identity before any frame can clear the EGL back buffer.
/// Bits 0..15 are the overlay, 16..23 the HDR tier and bit 24 the OIT tag;
/// bits 25..31 are reserved by the pinned Horizon vertex contract.
pub(crate) fn entity_quad_metadata_is_valid(
    source: &[horizon_client_render::mesher::Vertex],
) -> bool {
    source.len() % 4 == 0 && source.chunks_exact(4).all(|quad| {
        let layer = quad[0].layer;
        layer & 0xfe00_0000 == 0 && quad.iter().all(|vertex| vertex.layer == layer)
    })
}

/// Maximum reusable triangle staging capacity for the three entity batches.
/// Every converter expands four source vertices into six triangle vertices.
/// The TEXT_SEE_THROUGH pipeline emits the unlit name-tag overlay (layer 2)
/// without HDR/OIT tier bits. Other see-through materials need their own pass.
pub(crate) fn see_through_layers_supported(
    source: &[horizon_client_render::mesher::Vertex],
) -> bool {
    source.iter().all(|vertex| {
        (vertex.layer & 0xffff) == 2 && (vertex.layer & 0x01ff_0000) == 0
    })
}

pub(crate) fn entity_scratch_capacity_for_batches(
    counts: [usize; 3],
) -> Result<usize, String> {
    if counts.iter().any(|count| count % 4 != 0) {
        return Err("Horizon entity staging requires complete four-vertex quads".to_owned());
    }
    let max_quads = counts.iter().map(|count| count / 4).max().unwrap_or(0);
    max_quads.checked_mul(6)
        .ok_or_else(|| "Horizon entity staging capacity overflow".to_owned())
}

fn frame_v1_field_bytes<'a>(field: &'a NativeFrameFieldViewV1, expected_id: u32, expected_stride: u32) -> Result<&'a [u8], String> {
    if field.field_id != expected_id || field.element_stride != expected_stride {
        return Err(format!("Frame v1 field {expected_id} has an unexpected ID or stride"));
    }
    let expected_bytes = (field.element_count as usize).checked_mul(expected_stride as usize)
        .ok_or_else(|| format!("Frame v1 field {expected_id} byte count overflow"))?;
    if expected_bytes != field.payload_bytes as usize {
        return Err(format!("Frame v1 field {expected_id} payload length does not match its element count"));
    }
    if expected_bytes == 0 { return Ok(&[]); }
    if field.data.is_null() { return Err(format!("Frame v1 field {expected_id} has a null non-empty payload")); }
    Ok(unsafe { std::slice::from_raw_parts(field.data, expected_bytes) })
}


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

/// Decode field 35 through the backend-neutral CPU Frame module. The native bridge
/// owns the descriptor check; the decoder copies all nested records before returning.
pub(crate) fn decode_frame_v1_hud_batch(
    field: &NativeFrameFieldViewV1,
) -> Result<horizon_client_render::hud::HudBatch, String> {
    if field.field_id != 35 || field.element_count != 1 || field.element_stride != 84
        || field.payload_bytes < 84 || field.payload_bytes as usize > 8 * 1024 * 1024
        || field.data.is_null()
    {
        return Err("Frame v1 HUD field 35 has an invalid composite descriptor".to_owned());
    }
    let bytes = unsafe { std::slice::from_raw_parts(field.data, field.payload_bytes as usize) };
    horizon_client_render::gles2_frame_v1::decode_hud_batch_payload(bytes)
        .map_err(|error| format!("Frame v1 HUD decode failed: {error:?}"))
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

pub(crate) fn decode_frame_v1_entity_vertices(field: &NativeFrameFieldViewV1, expected_id: u32) -> Result<Vec<horizon_client_render::mesher::Vertex>, String> {
    let bytes = frame_v1_field_bytes(field, expected_id, 44)?;
    horizon_client_render::gles2_frame_v1::decode_entity_vertices(bytes, field.element_count)
        .map_err(|error| format!("Frame v1 entity field {expected_id} decode failed: {error:?}"))
}

pub(crate) fn decode_frame_v1_dynamic_lights(field: &NativeFrameFieldViewV1) -> Result<Vec<[f32; 4]>, String> {
    let bytes = frame_v1_field_bytes(field, 44, 16)?;
    horizon_client_render::gles2_frame_v1::decode_dynamic_lights(bytes, field.element_count)
        .map_err(|error| format!("Frame v1 dynamic-light decode failed: {error:?}"))
}
pub(crate) fn decode_frame_v1_f32(field: &NativeFrameFieldViewV1, expected_id: u32) -> Result<f32, String> {{
    let bytes = frame_v1_field_bytes(field, expected_id, 4)?;
    horizon_client_render::gles2_frame_v1::decode_f32_scalar(bytes, field.element_count)
        .map_err(|error| format!("Frame v1 scalar field {expected_id} decode failed: {error:?}"))
}}

pub(crate) fn decode_frame_v1_bool32(field: &NativeFrameFieldViewV1, expected_id: u32) -> Result<bool, String> {{
    let bytes = frame_v1_field_bytes(field, expected_id, 4)?;
    horizon_client_render::gles2_frame_v1::decode_bool32(bytes, field.element_count)
        .map_err(|error| format!("Frame v1 BOOL32 field {expected_id} decode failed: {error:?}"))
}}

pub(crate) fn decode_frame_v1_optional_f32x4(field: &NativeFrameFieldViewV1, expected_id: u32) -> Result<Option<[f32; 4]>, String> {{
    let bytes = frame_v1_field_bytes(field, expected_id, 16)?;
    horizon_client_render::gles2_frame_v1::decode_optional_f32x4(bytes, field.element_count)
        .map_err(|error| format!("Frame v1 optional vector field {expected_id} decode failed: {error:?}"))
}}

pub(crate) fn decode_frame_v1_optional_f32x2(field: &NativeFrameFieldViewV1, expected_id: u32) -> Result<Option<[f32; 2]>, String> {{
    let bytes = frame_v1_field_bytes(field, expected_id, 8)?;
    horizon_client_render::gles2_frame_v1::decode_optional_f32x2(bytes, field.element_count)
        .map_err(|error| format!("Frame v1 optional F32X2 field {expected_id} decode failed: {error:?}"))
}}

pub(crate) fn decode_frame_v1_f32x3(field: &NativeFrameFieldViewV1, expected_id: u32) -> Result<[f32; 3], String> {{
    let bytes = frame_v1_field_bytes(field, expected_id, 12)?;
    horizon_client_render::gles2_frame_v1::decode_f32x3(bytes, field.element_count)
        .map_err(|error| format!("Frame v1 F32X3 field {expected_id} decode failed: {error:?}"))
}}

pub(crate) fn decode_frame_v1_f64x3(field: &NativeFrameFieldViewV1, expected_id: u32) -> Result<[f64; 3], String> {{
    let bytes = frame_v1_field_bytes(field, expected_id, 24)?;
    horizon_client_render::gles2_frame_v1::decode_f64x3(bytes, field.element_count)
        .map_err(|error| format!("Frame v1 F64X3 field {expected_id} decode failed: {error:?}"))
}}

pub(crate) fn decode_frame_v1_atlas_rects<const N: usize>(field: &NativeFrameFieldViewV1, expected_id: u32) -> Result<[f32; N], String> {{
    let stride = N.checked_mul(4)
        .and_then(|value| u32::try_from(value).ok())
        .ok_or_else(|| format!("Frame v1 field {expected_id} stride overflow"))?;
    let bytes = frame_v1_field_bytes(field, expected_id, stride)?;
    horizon_client_render::gles2_frame_v1::decode_atlas_rects::<N>(bytes, field.element_count)
        .map_err(|error| format!("Frame v1 atlas rectangle field {expected_id} decode failed: {error:?}"))
}}

pub(crate) fn decode_frame_v1_f32_array<const N: usize>(field: &NativeFrameFieldViewV1, expected_id: u32) -> Result<[f32; N], String> {{
    let stride = N.checked_mul(4)
        .and_then(|value| u32::try_from(value).ok())
        .ok_or_else(|| format!("Frame v1 field {expected_id} stride overflow"))?;
    let bytes = frame_v1_field_bytes(field, expected_id, stride)?;
    horizon_client_render::gles2_frame_v1::decode_f32_array::<N>(bytes, field.element_count)
        .map_err(|error| format!("Frame v1 F32 array field {expected_id} decode failed: {error:?}"))
}}

fn validate_frame_v1_atlas_rects<const N: usize>(name: &str, values: [f32; N]) -> Result<(), String> {{
    if N % 4 != 0 {{
        return Err(format!("Frame v1 {name} atlas rectangle array has an invalid length"));
    }}
    for (index, chunk) in values.chunks_exact(4).enumerate() {{
        let rect: [f32; 4] = chunk.try_into()
            .map_err(|_| format!("Frame v1 {name} atlas rectangle decode failed"))?;
        if rect == [0.0; 4] {{
            continue;
        }}
        let [u, v, width, height] = rect;
        let u_end = u + width;
        let v_end = v + height;
        if !u_end.is_finite() || !v_end.is_finite()
            || u < 0.0 || v < 0.0 || width <= 0.0 || height <= 0.0
            || u_end > 1.00001 || v_end > 1.00001
        {{
            return Err(format!("Frame v1 {name} atlas rectangle {index} is outside normalized atlas bounds"));
        }}
    }}
    Ok(())
}}

pub(crate) fn decode_frame_v1_optional_fogdata(field: &NativeFrameFieldViewV1, expected_id: u32) -> Result<Option<horizon_client_render::fog::FogData>, String> {{
    let bytes = frame_v1_field_bytes(field, expected_id, 40)?;
    horizon_client_render::gles2_frame_v1::decode_optional_fogdata(bytes, field.element_count)
        .map_err(|error| format!("Frame v1 FogData field {expected_id} decode failed: {error:?}"))
}}

pub(crate) fn decode_frame_v1_f32x2(field: &NativeFrameFieldViewV1, expected_id: u32) -> Result<[f32; 2], String> {{
    let bytes = frame_v1_field_bytes(field, expected_id, 8)?;
    horizon_client_render::gles2_frame_v1::decode_f32x2(bytes, field.element_count)
        .map_err(|error| format!("Frame v1 F32X2 field {expected_id} decode failed: {error:?}"))
}}

pub(crate) fn decode_frame_v1_sky(field: &NativeFrameFieldViewV1, expected_id: u32) -> Result<horizon_client_render::environment::Sky, String> {{
    let bytes = frame_v1_field_bytes(field, expected_id, 128)?;
    horizon_client_render::gles2_frame_v1::decode_sky_v1(bytes, field.element_count)
        .map_err(|error| format!("Frame v1 Sky field {expected_id} decode failed: {error:?}"))
}}

pub(crate) fn copy_entity_vertices_into(
    source: &[horizon_client_render::mesher::Vertex],
    dynamic_lights: &[[f32; 4]],
    output: &mut Vec<Gles2EntityVertex>,
) -> Result<(), String> {
    copy_entity_vertices_filtered_into(source, dynamic_lights, output, &[])
}

pub(crate) fn copy_entity_vertices_filtered_into(
    source: &[horizon_client_render::mesher::Vertex],
    dynamic_lights: &[[f32; 4]],
    output: &mut Vec<Gles2EntityVertex>,
    overlay_filter: &[u16],
) -> Result<(), String> {
    // Reuse the Runtime-owned allocation across the normal and specialized batches.
    // clear() retains capacity; try_reserve_exact is a no-op when it already fits.
    output.clear();
    // Match entity.wgsl: each dynamic source loses one block-light level
    // per block of distance; the result is stored in the vertex's 16x light units.
    let dynamic_lights = &dynamic_lights[..dynamic_lights.len().min(16)];
    if dynamic_lights.iter().flatten().any(|value| !value.is_finite()) {
        return Err("Horizon dynamic entity lights contain non-finite values".to_owned());
    }
    if !entity_quad_metadata_is_valid(source) {
        return Err("Horizon entity batch contains a partial quad, mixed per-quad material metadata, or reserved layer bits".to_owned());
    }
    let quads = source.len() / 4;
    let capacity = quads.checked_mul(6)
        .ok_or_else(|| "Horizon entity triangle count overflow".to_owned())?;
    output.try_reserve_exact(capacity)
        .map_err(|_| "Not enough memory to stage Horizon entity vertices".to_owned())?;
    for quad in source.chunks_exact(4) {
        if !overlay_filter.is_empty() && !overlay_filter.contains(&((quad[0].layer & 0xffff) as u16)) {
            continue;
        }
        let mut vertices = [Gles2EntityVertex::default(); 4];
        for (index, vertex) in quad.iter().enumerate() {
            if !vertex.pos.iter().chain(vertex.uv.iter()).chain(vertex.glint_uv.iter()).all(|value| value.is_finite()) {
                return Err("Horizon entity vertex contains non-finite position, UV, or glint data".to_owned());
            }
            let dynamic_block_light = dynamic_lights.iter().fold(0.0f32, |level, light| {
                let distance = (0..3).map(|axis| {
                    (vertex.pos[axis] - light[axis]).powi(2)
                }).sum::<f32>().sqrt();
                level.max(light[3] - distance)
            }).clamp(0.0, 15.0) * 16.0;
            let packed_light = vertex.light as u16;
            let sky = (packed_light & 0xff) as u8;
            let block = ((packed_light >> 8) as f32).max(dynamic_block_light).round() as u8;
            vertices[index] = Gles2EntityVertex {
                // Horizon entity vertices are already camera-relative. Adding
                // the camera here would translate them twice and break view projection.
                position: vertex.pos,
                uv: vertex.uv,
                // Direct-UV entity draws do not consume terrain atlas bounds.
                // Reuse those four floats to preserve Horizon's packed face normal
                // without requiring attributes beyond GLES2's guaranteed 8 slots.
                atlas_origin: [
                    vertex.normal[0] as f32 / 127.0,
                    vertex.normal[1] as f32 / 127.0,
                ],
                atlas_scale: [
                    vertex.normal[2] as f32 / 127.0,
                    vertex.normal[3] as f32 / 127.0,
                ],
                color: vertex.color.to_le_bytes(),
                // This entity material pass does not consume the terrain emission
                // byte. Entity emissive tier is packed independently in Vertex::layer.
                emission: 0,
                // Preserve the low overlay bits for native shader decisions.
                material_flags: (vertex.layer & 0xff) as u8,
                light: [sky, block],
                // Keep both fields of entity.wgsl's packed layer: the low 16-bit
                // overlay id and the HDR tier in bits 16..23. Attribute 6 reads
                // these adjacent floats as vec2, avoiding a ninth GLES attribute.
                opaque_layer: (vertex.layer & 0xffff) as f32,
                entity_tier: ((vertex.layer >> 16) & 0xff) as f32,
                glint_uv: vertex.glint_uv,
            };
        }
        output.extend_from_slice(&[
            vertices[0], vertices[1], vertices[2],
            vertices[2], vertices[3], vertices[0],
        ]);
    }
    Ok(())
}

#[cfg(test)]
fn copy_entity_vertices(
    source: &[horizon_client_render::mesher::Vertex],
    dynamic_lights: &[[f32; 4]],
) -> Result<Vec<Gles2EntityVertex>, String> {
    let mut output = Vec::new();
    copy_entity_vertices_into(source, dynamic_lights, &mut output)?;
    Ok(output)
}

#[cfg(test)]
mod entity_vertex_tests {
    use super::*;

    #[test]
    fn entity_quads_keep_camera_relative_positions_and_expand_to_triangles() {
        let source = [
            horizon_client_render::mesher::Vertex {
                pos: [1.0, 2.0, 3.0], uv: [0.0, 0.0], layer: 0,
                color: 0xffff_ffff, light: 0, normal: [0; 4], glint_uv: [0.0; 2],
            },
            horizon_client_render::mesher::Vertex {
                pos: [4.0, 2.0, 3.0], uv: [1.0, 0.0], layer: 0,
                color: 0xffff_ffff, light: 0, normal: [0; 4], glint_uv: [0.0; 2],
            },
            horizon_client_render::mesher::Vertex {
                pos: [4.0, 5.0, 3.0], uv: [1.0, 1.0], layer: 0,
                color: 0xffff_ffff, light: 0, normal: [0; 4], glint_uv: [0.0; 2],
            },
            horizon_client_render::mesher::Vertex {
                pos: [1.0, 5.0, 3.0], uv: [0.0, 1.0], layer: 0,
                color: 0xffff_ffff, light: 0, normal: [0; 4], glint_uv: [0.0; 2],
            },
        ];
        let output = copy_entity_vertices(&source, &[]).unwrap();
        assert_eq!(output.len(), 6);
        assert_eq!(output[0].position, [1.0, 2.0, 3.0]);
        assert_eq!(output[1].position, [4.0, 2.0, 3.0]);
        assert_eq!(output[2].position, [4.0, 5.0, 3.0]);
        assert_eq!(output[3].position, output[2].position);
        assert_eq!(output[4].position, [1.0, 5.0, 3.0]);
        assert_eq!(output[5].position, output[0].position);
        assert_eq!(output[0].uv, [0.0, 0.0]);
        assert_eq!(output[2].uv, [1.0, 1.0]);
    }

    #[test]
    fn entity_converter_rejects_non_finite_glint_uv() {
        let source = [horizon_client_render::mesher::Vertex {
            pos: [0.0; 3], uv: [0.0; 2], layer: 7,
            color: 0xffff_ffff, light: 0, normal: [0; 4],
            glint_uv: [f32::NAN, 0.5],
        }; 4];
        assert!(copy_entity_vertices(&source, &[]).is_err());
    }

    #[test]
    fn entity_converter_preserves_glint_uv_overlay_and_hdr_tier() {
        let source = [horizon_client_render::mesher::Vertex {
            pos: [0.0; 3], uv: [0.0; 2], layer: 0x00ab_1234,
            color: 0xfaff_ffff, light: 0, normal: [0; 4],
            glint_uv: [0.25, 0.75],
        }; 4];
        let output = copy_entity_vertices(&source, &[]).unwrap();
        assert_eq!(output[0].glint_uv, [0.25, 0.75]);
        assert_eq!(output[5].glint_uv, [0.25, 0.75]);
        assert_eq!(output[0].opaque_layer, 0x1234 as f32);
        assert_eq!(output[0].entity_tier, 0xab as f32);
        assert_eq!(output[0].emission, 0);
    }

    #[test]
    fn entity_converter_preserves_armor_glint_uv_when_filtered() {
        let source = [horizon_client_render::mesher::Vertex {
            pos: [1.0, 2.0, 3.0], uv: [0.5, 0.25], layer: 36,
            color: 0xffff_ffff, light: 0, normal: [0; 4],
            glint_uv: [0.125, -0.375],
        }; 4];
        let mut output = Vec::new();
        copy_entity_vertices_filtered_into(&source, &[], &mut output, &[36]).unwrap();
        assert_eq!(output.len(), 6);
        for vertex in &output {
            assert_eq!(vertex.opaque_layer, 36.0);
            assert_eq!(vertex.entity_tier, 0.0);
            assert_eq!(vertex.glint_uv, [0.125, -0.375]);
        }
    }

    #[test]
    fn entity_converter_preserves_vertex_alpha_byte() {
        let source = [horizon_client_render::mesher::Vertex {
            pos: [0.0; 3], uv: [0.0; 2], layer: 0,
            color: 0x8040_2010, light: 0, normal: [0; 4], glint_uv: [0.0; 2],
        }; 4];
        let output = copy_entity_vertices(&source, &[]).unwrap();
        assert_eq!(output.len(), 6);
        assert_eq!(output[0].color, [0x10, 0x20, 0x40, 0x80]);
        assert_eq!(output[5].color[3], 0x80);
    }

    #[test]
    fn entity_converter_applies_horizon_dynamic_block_lighting() {
        let source = [horizon_client_render::mesher::Vertex {
            pos: [3.0, 4.0, 0.0], uv: [0.0; 2], layer: 0,
            color: 0xffff_ffff, light: 0x0201, normal: [0; 4],
            glint_uv: [0.0; 2],
        }; 4];
        let lights = [[0.0, 0.0, 0.0, 14.0]];
        let output = copy_entity_vertices(&source, &lights).unwrap();
        // Distance 5 reduces level 14 to 9; Horizon stores 16 units per level.
        assert_eq!(output[0].light, [1, 144]);
        assert_eq!(output[5].light, [1, 144]);
        let unchanged = copy_entity_vertices(&source, &[]).unwrap();
        assert_eq!(unchanged[0].light, [1, 2]);
    }

    #[test]
    fn entity_converter_rejects_non_finite_dynamic_light_sources() {
        let source = [horizon_client_render::mesher::Vertex {
            pos: [0.0; 3], uv: [0.0; 2], layer: 0,
            color: 0xffff_ffff, light: 0, normal: [0; 4],
            glint_uv: [0.0; 2],
        }; 4];
        let invalid = [[f32::INFINITY, 0.0, 0.0, 15.0]];
        assert!(copy_entity_vertices(&source, &invalid).is_err());
    }

    #[test]
    fn entity_converter_uses_only_the_sixteen_selected_dynamic_sources() {
        let source = [horizon_client_render::mesher::Vertex {
            pos: [0.0; 3], uv: [0.0; 2], layer: 0,
            color: 0xffff_ffff, light: 0, normal: [0; 4],
            glint_uv: [0.0; 2],
        }; 4];
        let mut lights = [[100.0, 0.0, 0.0, 1.0]; 17];
        // The seventeenth source must not bypass Horizon's selected 16-source frame limit.
        lights[16] = [0.0, 0.0, 0.0, 15.0];
        let output = copy_entity_vertices(&source, &lights).unwrap();
        assert_eq!(output[0].light, [0, 0]);
    }

    #[test]
    fn entity_converter_caps_dynamic_block_light_at_fifteen() {
        let source = [horizon_client_render::mesher::Vertex {
            pos: [0.0; 3], uv: [0.0; 2], layer: 0,
            color: 0xffff_ffff, light: 0, normal: [0; 4],
            glint_uv: [0.0; 2],
        }; 4];
        let lights = [[0.0, 0.0, 0.0, 20.0]];
        let output = copy_entity_vertices(&source, &lights).unwrap();
        assert_eq!(output[0].light, [0, 240]);
    }

    #[test]
    fn entity_converter_preserves_packed_normal_for_directional_lighting() {
        let source = [horizon_client_render::mesher::Vertex {
            pos: [0.0; 3], uv: [0.0; 2], layer: 0,
            color: 0xffff_ffff, light: 0, normal: [64, -32, 127, -127],
            glint_uv: [0.0; 2],
        }; 4];
        let output = copy_entity_vertices(&source, &[]).unwrap();
        assert_eq!(output[0].atlas_origin, [64.0 / 127.0, -32.0 / 127.0]);
        assert_eq!(output[0].atlas_scale, [1.0, -1.0]);
        assert_eq!(output[5].atlas_origin, output[0].atlas_origin);
        assert_eq!(output[5].atlas_scale, output[0].atlas_scale);
    }

    #[test]
    fn entity_converter_filters_supported_material_runs_without_reordering_quads() {
        let mut source = [horizon_client_render::mesher::Vertex {
            pos: [0.0, 0.0, 0.0], uv: [0.0; 2], layer: 0,
            color: 0xffff_ffff, light: 0, normal: [0; 4],
            glint_uv: [0.0; 2],
        }; 44];
        for (quad, (index, layer)) in source.chunks_exact_mut(4)
            .zip([0u32, 35, 14, 13, 15, 7, 8, 32, 33, 36, 0].into_iter().enumerate())
        {
            for vertex in quad {
                vertex.layer = layer;
                vertex.pos[0] = index as f32;
            }
        }
        let mut output = Vec::new();
        copy_entity_vertices_filtered_into(&source, &[], &mut output, &[0, 7, 8, 36]).unwrap();
        assert_eq!(output.len(), 30);
        assert_eq!(output[0].position[0], 0.0);
        assert_eq!(output[6].position[0], 5.0);
        assert_eq!(output[12].position[0], 6.0);
        assert_eq!(output[18].position[0], 9.0);
        assert_eq!(output[18].opaque_layer, 36.0);
        assert_eq!(output[24].position[0], 10.0);
        assert_eq!(output[24].opaque_layer, 0.0);
        copy_entity_vertices_filtered_into(&source, &[], &mut output, &[35]).unwrap();
        assert_eq!(output.len(), 6);
        assert_eq!(output[0].position[0], 1.0);
        assert_eq!(output[0].opaque_layer, 35.0);
        copy_entity_vertices_filtered_into(&source, &[], &mut output, &[14]).unwrap();
        assert_eq!(output.len(), 6);
        assert_eq!(output[0].position[0], 2.0);
        assert_eq!(output[0].opaque_layer, 14.0);
        copy_entity_vertices_filtered_into(&source, &[], &mut output, &[13]).unwrap();
        assert_eq!(output.len(), 6);
        assert_eq!(output[0].position[0], 3.0);
        assert_eq!(output[0].opaque_layer, 13.0);
        copy_entity_vertices_filtered_into(&source, &[], &mut output, &[15]).unwrap();
        assert_eq!(output.len(), 6);
        assert_eq!(output[0].position[0], 4.0);
        assert_eq!(output[0].opaque_layer, 15.0);
        copy_entity_vertices_filtered_into(&source, &[], &mut output, &[32, 33]).unwrap();
        assert_eq!(output.len(), 12);
        assert_eq!(output[0].position[0], 7.0);
        assert_eq!(output[6].position[0], 8.0);
    }

    #[test]
    fn entity_converter_reuses_existing_output_allocation() {
        let source = [horizon_client_render::mesher::Vertex {
            pos: [1.0, 2.0, 3.0], uv: [0.0; 2], layer: 0,
            color: 0xffff_ffff, light: 0, normal: [0; 4],
            glint_uv: [0.0; 2],
        }; 4];
        let mut output = Vec::with_capacity(12);
        let allocation = output.as_ptr();
        copy_entity_vertices_into(&source, &[], &mut output).unwrap();
        assert_eq!(output.len(), 6);
        assert_eq!(output.as_ptr(), allocation);
        copy_entity_vertices_into(&[], &[], &mut output).unwrap();
        assert!(output.is_empty());
        assert_eq!(output.as_ptr(), allocation);
        let invalid = [horizon_client_render::mesher::Vertex {
            pos: [f32::NAN, 0.0, 0.0], uv: [0.0; 2], layer: 0,
            color: 0xffff_ffff, light: 0, normal: [0; 4],
            glint_uv: [0.0; 2],
        }; 4];
        assert!(copy_entity_vertices_into(&invalid, &[], &mut output).is_err());
        assert!(output.is_empty());
        assert_eq!(output.as_ptr(), allocation);
        copy_entity_vertices_into(&source, &[], &mut output).unwrap();
        assert_eq!(output.len(), 6);
        assert_eq!(output.as_ptr(), allocation);
    }

    #[test]
    fn entity_quad_metadata_requires_complete_uniform_quads_and_known_bits() {
        let mut source = [horizon_client_render::mesher::Vertex {
            pos: [0.0; 3], uv: [0.0; 2], layer: 0x0100_0024,
            color: 0, light: 0, normal: [0; 4], glint_uv: [0.0; 2],
        }; 4];
        assert!(entity_quad_metadata_is_valid(&source));
        source[3].layer ^= 1;
        assert!(!entity_quad_metadata_is_valid(&source));
        source[3].layer = source[0].layer | 0x0200_0000;
        assert!(!entity_quad_metadata_is_valid(&source));
        assert!(!entity_quad_metadata_is_valid(&source[..3]));
    }

    #[test]
    fn see_through_accepts_only_the_name_tag_overlay_without_hdr_or_oit() {
        let mut source = [horizon_client_render::mesher::Vertex {
            pos: [0.0; 3], uv: [0.0; 2], layer: 2,
            color: 0, light: 0, normal: [0; 4], glint_uv: [0.0; 2],
        }; 4];
        assert!(see_through_layers_supported(&source));
        source[0].layer = 0;
        assert!(!see_through_layers_supported(&source));
        source[0].layer = 2 | (1 << 16);
        assert!(!see_through_layers_supported(&source));
        assert!(see_through_layers_supported(&[]));
    }

    #[test]
    fn entity_scratch_capacity_is_checked_before_frame_clear() {
        assert_eq!(entity_scratch_capacity_for_batches([0, 4, 8]).unwrap(), 12);
        assert_eq!(entity_scratch_capacity_for_batches([0, 0, 0]).unwrap(), 0);
        assert!(entity_scratch_capacity_for_batches([3, 0, 0]).is_err());
        assert!(entity_scratch_capacity_for_batches([usize::MAX - 3, 0, 0]).is_err());
    }

    #[test]
    fn entity_converter_rejects_partial_quads_and_non_finite_vertices() {
        let partial = [horizon_client_render::mesher::Vertex {
            pos: [0.0; 3], uv: [0.0; 2], layer: 0,
            color: 0, light: 0, normal: [0; 4], glint_uv: [0.0; 2],
        }; 3];
        assert!(copy_entity_vertices(&partial, &[]).is_err());
        let invalid = [horizon_client_render::mesher::Vertex {
            pos: [f32::NAN, 0.0, 0.0], uv: [0.0; 2], layer: 0,
            color: 0, light: 0, normal: [0; 4], glint_uv: [0.0; 2],
        }; 4];
        assert!(copy_entity_vertices(&invalid, &[]).is_err());
    }
}
const _: () = assert!(std::mem::offset_of!(HorizonTerrainVertex, position) == 0);
const _: () = assert!(std::mem::offset_of!(HorizonTerrainVertex, uv) == 12);
const _: () = assert!(std::mem::offset_of!(HorizonTerrainVertex, layer) == 16);
const _: () = assert!(std::mem::offset_of!(HorizonTerrainVertex, light) == 18);
const _: () = assert!(std::mem::offset_of!(HorizonTerrainVertex, color) == 20);

/// Copy Horizon's native SectionMesh vertices into the stable C ABI layout.
/// Mesh workers retain ownership of the source; the returned vectors can be
/// moved to the EGL owner thread without carrying wgpu or GL objects.
pub(crate) fn copy_section_vertices(
    source: &[horizon_client::mesher::TerrainVertex],
) -> Result<Vec<HorizonTerrainVertex>, String> {
    let mut output = Vec::new();
    output.try_reserve_exact(source.len())
        .map_err(|_| "Not enough memory to stage Horizon terrain vertices".to_owned())?;
    output.extend(source.iter().map(|vertex| HorizonTerrainVertex {
        position: vertex.pos,
        uv: vertex.uv().map(|value| (value * horizon_client_render::mesher::UV_STEPS).round() as u16),
        layer: vertex.layer,
        light: vertex.light,
        color: vertex.color,
    }));
    Ok(output)
}

pub(crate) fn visible_solid_ranges(
    sides: &horizon_client::mesher::Sides,
    eye: [f32; 3],
) -> Result<Vec<u32>, String> {
    horizon_client_render::gles2_terrain::visible_solid_triangle_ranges_packed(sides, eye)
        .map_err(str::to_owned)
}

#[repr(C)]
pub(crate) struct NativeFrameFieldViewV1 {
    field_id: u32,
    value_type: u32,
    element_count: u32,
    element_stride: u32,
    element_type: u32,
    payload_bytes: u32,
    data: *const u8,
}

const _: () = assert!(std::mem::offset_of!(NativeFrameFieldViewV1, data) == 24);
#[cfg(target_pointer_width = "32")]
const _: () = assert!(std::mem::size_of::<NativeFrameFieldViewV1>() == 28);
#[cfg(target_pointer_width = "64")]
const _: () = assert!(std::mem::size_of::<NativeFrameFieldViewV1>() == 32);

/// Keeps borrowed native payload pointers tied to the descriptor/FrameArena lifetime.
pub(crate) struct NativeFrameFieldViews<'frame> {
    fields: [NativeFrameFieldViewV1; 71],
    _frame: std::marker::PhantomData<&'frame horizon_client_render::gles2_frame_v1::PavoGles2FrameV1>,
}

impl NativeFrameFieldViews<'_> {
    pub(crate) fn field(&self, field_id: u32) -> Result<&NativeFrameFieldViewV1, String> {
        if field_id == 0 {
            return Err("Frame v1 field IDs are one-based".to_owned());
        }
        self.fields.get((field_id - 1) as usize)
            .ok_or_else(|| format!("Frame v1 field {field_id} is outside the 71-field schema"))
    }
}

unsafe extern "C" {
    fn pavo_gles2_create() -> *mut c_void;
    fn pavo_gles2_destroy(handle: *mut c_void);
    fn pavo_gles2_abandon(handle: *mut c_void);
    fn pavo_gles2_initialize(
        handle: *mut c_void, sprite_pixels: *const u8, sprite_bytes: usize,
        layers: usize, sprite_size: i32, lightmap: *const u8,
        lightmap_width: i32, lightmap_height: i32, uv_steps: f32,
    ) -> i32;
    fn pavo_gles2_upload_section(
        handle: *mut c_void, key: *const i32,
        solid: *const HorizonTerrainVertex, solid_count: usize,
        translucent: *const HorizonTerrainVertex, translucent_count: usize,
        ranges: *const u32, range_count: usize,
    ) -> i32;
    fn pavo_gles2_upload_lod(
        handle: *mut c_void, key: *const i32,
        solid: *const HorizonTerrainVertex, solid_count: usize,
        translucent: *const HorizonTerrainVertex, translucent_count: usize,
    ) -> i32;
    fn pavo_gles2_remove_lod(handle: *mut c_void, key: *const i32);
    fn pavo_gles2_clear_lods(handle: *mut c_void);
    fn pavo_gles2_remove_column(handle: *mut c_void, x: i32, z: i32);
    fn pavo_gles2_clear_sections(handle: *mut c_void);
    fn pavo_gles2_draw_sections(
        handle: *mut c_void, mvp: *const f32, camera: *const f64,
        fog_color: *const f32, fog_range: *const f32, max_section_distance: f32,
        draw_solid: i32, draw_translucent: i32,
    ) -> i32;
    fn pavo_gles2_draw_entity_batch(
        handle: *mut c_void, vertices: *const Gles2EntityVertex, vertex_count: usize,
        mvp: *const f32, camera: *const f32, fog_color: *const f32, fog_range: *const f32,
        glint_alpha: f32, glint_ticks: f32, additive: i32, see_through: i32, polygon_offset: i32, water_mask: i32, entity_shadow: i32, translucent_item: i32, nether_lighting: i32,
    ) -> i32;
    fn pavo_gles2_hud_initialize(
        handle: *mut c_void, atlas_rgba: *const u8, atlas_width: i32, atlas_height: i32,
        glint_rgba: *const u8, glint_width: i32, glint_height: i32,
        glint_armor_rgba: *const u8, glint_armor_width: i32, glint_armor_height: i32,
    ) -> i32;
    fn pavo_gles2_hud_release(handle: *mut c_void);
    fn pavo_gles2_draw_hud(
        handle: *mut c_void, gui_width: f32, gui_height: f32, scale: f32, glint_alpha: f32,
        end_portal: *const f32,
        vertices: *const horizon_client_render::gles2_hud::Gles2HudVertex, vertex_count: usize,
        runs: *const horizon_client_render::gles2_hud::Gles2DrawRun, run_count: usize,
        patches: *const horizon_client_render::gles2_hud::Gles2HudPatch, patch_count: usize,
        framebuffer_width: i32, framebuffer_height: i32,
    ) -> i32;
    fn pavo_gles2_update_lightmap(handle: *mut c_void, rgba: *const u8, byte_count: usize) -> i32;
    fn pavo_gles2_update_atlas_layer(
        handle: *mut c_void, layer: u32, rgba: *const u8, byte_count: usize,
    ) -> i32;
    fn pavo_gles2_last_error(handle: *const c_void) -> *const c_char;
    fn pavo_gles2_frame_v1_read_fields(
        frame: *const c_void,
        expected_window_generation: u32,
        output: *mut NativeFrameFieldViewV1,
        output_capacity: u32,
        error_field_id: *mut u32,
    ) -> i32;
}

/// Thin safe owner for the C++ GLES2 backend. Every method must be called on
/// the thread that owns the current EGL context; this is checked before FFI.
pub(crate) struct Backend {
    handle: NonNull<c_void>,
    owner: ThreadId,
    abandoned: bool,
    active_generation: Option<WindowGeneration>,
    hud_initialized: bool,
    _not_send_or_sync: PhantomData<*mut ()>,
}

impl Backend {
    pub(crate) fn new() -> Result<Self, String> {
        let handle = NonNull::new(unsafe { pavo_gles2_create() })
            .ok_or_else(|| "Could not allocate the native GLES2 renderer".to_owned())?;
        Ok(Self {
            handle,
            owner: thread::current().id(),
            abandoned: false,
            active_generation: None,
            hud_initialized: false,
            _not_send_or_sync: PhantomData,
        })
    }

    pub(crate) fn abandon(&mut self) {
        if self.abandoned {
            return;
        }
        if thread::current().id() != self.owner {
            log::error!("Refusing to abandon GLES2 backend outside its EGL owner thread");
            return;
        }
        unsafe { pavo_gles2_abandon(self.handle.as_ptr()) };
        self.active_generation = None;
        self.hud_initialized = false;
        self.abandoned = true;
    }

    fn check_owner(&self) -> Result<*mut c_void, String> {
        if thread::current().id() != self.owner {
            return Err("GLES2 backend called outside its EGL owner thread".to_owned());
        }
        if self.abandoned {
            return Err("GLES2 backend handle was abandoned after context loss".to_owned());
        }
        Ok(self.handle.as_ptr())
    }

    fn native_error(&self) -> String {
        let pointer = unsafe { pavo_gles2_last_error(self.handle.as_ptr()) };
        if pointer.is_null() {
            return "Native GLES2 operation failed without an error message".to_owned();
        }
        unsafe { CStr::from_ptr(pointer) }.to_string_lossy().into_owned()
    }

    /// Bind the actual Frame v1 packet in the native consumer and compare
    /// every returned field view with Rust's descriptor before any GL mutation.
    /// The borrowed payload pointers remain valid because the FrameArena stays
    /// alive in the caller for the entire synchronous render transaction.
    pub(crate) fn validate_frame_v1<'frame>(
        &self,
        frame: &'frame horizon_client_render::gles2_frame_v1::PavoGles2FrameV1,
        generation: WindowGeneration,
    ) -> Result<NativeFrameFieldViews<'frame>, String> {
        let _handle = self.check_owner()?;
        if self.active_generation != Some(generation) {
            return Err("Frame v1 validation requested for a stale EGL window generation".to_owned());
        }
        if frame.field_count != 71 || frame.fields.is_null() {
            return Err("Rust Frame v1 descriptor does not expose exactly 71 fields".to_owned());
        }
        let native_generation = u32::try_from(generation.get())
            .map_err(|_| "EGL window generation exceeds the Frame v1 ABI range".to_owned())?;
        let mut native_fields = std::array::from_fn(|_| NativeFrameFieldViewV1 {
            field_id: 0, value_type: 0, element_count: 0,
            element_stride: 0, element_type: 0, payload_bytes: 0,
            data: std::ptr::null(),
        });
        let mut error_field_id = 0u32;
        let code = unsafe {
            pavo_gles2_frame_v1_read_fields(
                frame as *const _ as *const c_void,
                native_generation,
                native_fields.as_mut_ptr(),
                native_fields.len() as u32,
                &mut error_field_id,
            )
        };
        if code != 0 {
            return Err(format!(
                "Native Frame v1 consumer failed with code {code} at field {error_field_id}"
            ));
        }

        for (index, native) in native_fields.iter().enumerate() {
            // The C++ consumer has validated the descriptor and bounded the
            // 71-entry table. Read the matching Rust descriptor entry only
            // while the FrameArena owner remains alive in the caller.
            let expected = unsafe { &*frame.fields.add(index) };
            if native.field_id != expected.field_id
                || native.value_type != expected.value_type
                || native.element_count != expected.payload.element_count
                || native.element_stride != expected.payload.element_stride
                || native.element_type != expected.payload.element_type
                || native.payload_bytes != expected.payload.payload_bytes
                || native.data != expected.payload.data.cast::<u8>()
            {
                return Err(format!(
                    "Native Frame v1 consumer disagrees with Rust descriptor at field {}",
                    index + 1
                ));
            }
        }
        Ok(NativeFrameFieldViews { fields: native_fields, _frame: std::marker::PhantomData })
    }

    pub(crate) fn initialize(
        &mut self, generation: WindowGeneration, sprite_pixels: &[u8], layers: usize, sprite_size: i32,
        lightmap: &[u8], lightmap_width: i32, lightmap_height: i32, uv_steps: f32,
    ) -> Result<(), String> {
        let handle = self.check_owner()?;
        if self.active_generation.is_some_and(|active| generation < active) {
            return Err(format!(
                "Stale GLES2 initialization generation {} is older than active generation {}",
                generation.get(),
                self.active_generation.unwrap().get(),
            ));
        }
        if layers == 0 || sprite_size <= 0 {
            return Err("Sprite atlas requires at least one layer and a positive sprite size".to_owned());
        }
        let expected_sprite_bytes = layers
            .checked_mul(sprite_size as usize)
            .and_then(|edge| edge.checked_mul(sprite_size as usize))
            .and_then(|pixels| pixels.checked_mul(4))
            .ok_or_else(|| "Sprite atlas dimensions overflow".to_owned())?;
        if sprite_pixels.len() != expected_sprite_bytes {
            return Err("Sprite atlas must contain exactly layers × size × size × 4 RGBA bytes".to_owned());
        }
        let expected = (lightmap_width as usize)
            .checked_mul(lightmap_height as usize)
            .and_then(|pixels| pixels.checked_mul(4))
            .ok_or_else(|| "Lightmap dimensions overflow".to_owned())?;
        if lightmap_width <= 0 || lightmap_height <= 0 || lightmap.len() != expected {
            return Err("Lightmap must contain exactly width × height × 4 RGBA bytes".to_owned());
        }
        let ok = unsafe {
            pavo_gles2_initialize(
                handle, sprite_pixels.as_ptr(), sprite_pixels.len(), layers,
                sprite_size, lightmap.as_ptr(), lightmap_width, lightmap_height, uv_steps,
            )
        };
        if ok == 1 {
            self.active_generation = Some(generation);
            Ok(())
        } else {
            Err(self.native_error())
        }
    }

    pub(crate) fn upload_section(
        &mut self, key: [i32; 3], solid: &[HorizonTerrainVertex],
        translucent: &[HorizonTerrainVertex], ranges: &[u32],
    ) -> Result<(), String> {
        let handle = self.check_owner()?;
        if ranges.len() % 2 != 0 {
            return Err("Solid face ranges must contain first/count pairs".to_owned());
        }
        let ok = unsafe {
            pavo_gles2_upload_section(
                handle, key.as_ptr(), solid.as_ptr(), solid.len(),
                translucent.as_ptr(), translucent.len(), ranges.as_ptr(), ranges.len() / 2,
            )
        };
        if ok == 1 { Ok(()) } else { Err(self.native_error()) }
    }

    pub(crate) fn upload_lod(
        &mut self, key: [i32; 3], solid: &[HorizonTerrainVertex],
        translucent: &[HorizonTerrainVertex],
    ) -> Result<(), String> {
        let handle = self.check_owner()?;
        if !(0..=22).contains(&key[2]) {
            return Err("Horizon LOD level must be between 0 and 22".to_owned());
        }
        let ok = unsafe {
            pavo_gles2_upload_lod(
                handle, key.as_ptr(), solid.as_ptr(), solid.len(),
                translucent.as_ptr(), translucent.len(),
            )
        };
        if ok == 1 { Ok(()) } else { Err(self.native_error()) }
    }

    pub(crate) fn remove_lod(&mut self, key: [i32; 3]) -> Result<(), String> {
        let handle = self.check_owner()?;
        unsafe { pavo_gles2_remove_lod(handle, key.as_ptr()) };
        Ok(())
    }

    pub(crate) fn clear_lods(&mut self) -> Result<(), String> {
        let handle = self.check_owner()?;
        unsafe { pavo_gles2_clear_lods(handle) };
        Ok(())
    }

    pub(crate) fn remove_column(&mut self, x: i32, z: i32) -> Result<(), String> {
        let handle = self.check_owner()?;
        unsafe { pavo_gles2_remove_column(handle, x, z) };
        Ok(())
    }

    pub(crate) fn clear_sections(&mut self) -> Result<(), String> {
        let handle = self.check_owner()?;
        unsafe { pavo_gles2_clear_sections(handle) };
        Ok(())
    }

    pub(crate) fn draw_sections(
        &mut self, mvp: &[f32; 16], camera: &[f64; 3],
        fog_color: &[f32; 4], fog_range: &[f32; 4], max_section_distance: f32,
        draw_solid: bool, draw_translucent: bool,
    ) -> Result<(), String> {
        let handle = self.check_owner()?;
        let ok = unsafe {
            pavo_gles2_draw_sections(
                handle, mvp.as_ptr(), camera.as_ptr(), fog_color.as_ptr(),
                fog_range.as_ptr(), max_section_distance, i32::from(draw_solid),
                i32::from(draw_translucent),
            )
        };
        if ok == 1 { Ok(()) } else { Err(self.native_error()) }
    }

    pub(crate) fn draw_entity_batch(
        &mut self,
        vertices: &[Gles2EntityVertex],
        mvp: &[f32; 16],
        camera: &[f32; 3],
        fog_color: &[f32; 4],
        fog_range: &[f32; 4],
        glint_alpha: f32,
        glint_ticks: f32,
        additive: bool,
        see_through: bool,
        polygon_offset: bool,
        water_mask: bool,
        entity_shadow: bool,
        translucent_item: bool,
        nether_lighting: bool,
    ) -> Result<(), String> {
        let handle = self.check_owner()?;
        let ok = unsafe {
            pavo_gles2_draw_entity_batch(
                handle, vertices.as_ptr(), vertices.len(), mvp.as_ptr(),
                camera.as_ptr(), fog_color.as_ptr(), fog_range.as_ptr(), glint_alpha, glint_ticks,
                i32::from(additive), i32::from(see_through), i32::from(polygon_offset), i32::from(water_mask), i32::from(entity_shadow), i32::from(translucent_item), i32::from(nether_lighting),
            )
        };
        if ok == 1 { Ok(()) } else { Err(self.native_error()) }
    }

    /// Drop HUD GL objects when the loading atlas is replaced. The next draw
    /// re-uploads the new atlas and glint textures on this EGL owner thread.
    pub(crate) fn invalidate_hud(&mut self) -> Result<(), String> {
        let handle = self.check_owner()?;
        if self.hud_initialized {
            unsafe { pavo_gles2_hud_release(handle) };
            self.hud_initialized = false;
        }
        Ok(())
    }

    pub(crate) fn ensure_hud_initialized(
        &mut self,
        frame: &horizon_client_render::gles2_hud::Gles2HudFrame<'_>,
    ) -> Result<(), String> {
        let handle = self.check_owner()?;
        if !self.hud_initialized {
            let ok = unsafe {
                pavo_gles2_hud_initialize(
                    handle,
                    frame.atlas_rgba.as_ptr(),
                    frame.atlas_width as i32,
                    frame.atlas_height as i32,
                    frame.glint_rgba.as_ptr(),
                    frame.glint_width as i32,
                    frame.glint_height as i32,
                    frame.glint_armor_rgba.as_ptr(),
                    frame.glint_armor_width as i32,
                    frame.glint_armor_height as i32,
                )
            };
            if ok != 1 {
                return Err(self.native_error());
            }
            self.hud_initialized = true;
        }
        Ok(())
    }

    pub(crate) fn draw_hud(
        &mut self,
        frame: &horizon_client_render::gles2_hud::Gles2HudFrame<'_>,
        framebuffer_size: [u32; 2],
    ) -> Result<(), String> {
        self.ensure_hud_initialized(frame)?;
        let handle = self.check_owner()?;
        let mut portal = [0.0f32; 12];
        portal[0..4].copy_from_slice(&frame.end_portal.sprites[0]);
        portal[4..8].copy_from_slice(&frame.end_portal.sprites[1]);
        portal[8] = frame.end_portal.game_time;
        let ok = unsafe {
            pavo_gles2_draw_hud(
                handle,
                frame.width,
                frame.height,
                frame.scale,
                frame.glint_alpha,
                portal.as_ptr(),
                frame.vertices.as_ptr(),
                frame.vertices.len(),
                frame.runs.as_ptr(),
                frame.runs.len(),
                frame.patches.as_ptr(),
                frame.patches.len(),
                framebuffer_size[0] as i32,
                framebuffer_size[1] as i32,
            )
        };
        if ok == 1 { Ok(()) } else { Err(self.native_error()) }
    }

    pub(crate) fn update_lightmap(&mut self, rgba: &[u8]) -> Result<(), String> {
        let handle = self.check_owner()?;
        let ok = unsafe { pavo_gles2_update_lightmap(handle, rgba.as_ptr(), rgba.len()) };
        if ok == 1 { Ok(()) } else { Err(self.native_error()) }
    }

    pub(crate) fn update_atlas_layer(&mut self, layer: u32, rgba: &[u8]) -> Result<(), String> {
        let handle = self.check_owner()?;
        let ok = unsafe {
            pavo_gles2_update_atlas_layer(handle, layer, rgba.as_ptr(), rgba.len())
        };
        if ok == 1 { Ok(()) } else { Err(self.native_error()) }
    }
}

impl Drop for Backend {
    fn drop(&mut self) {
        if thread::current().id() != self.owner {
            log::error!("Refusing to destroy GLES2 backend outside its EGL owner thread");
            return;
        }
        // abandon() invalidates GL names but deliberately keeps the native
        // handle allocated. destroy() is still required to free that handle;
        // its C++ release() is a no-op after pavo_gles2_abandon().
        unsafe { pavo_gles2_destroy(self.handle.as_ptr()) };
    }
}
