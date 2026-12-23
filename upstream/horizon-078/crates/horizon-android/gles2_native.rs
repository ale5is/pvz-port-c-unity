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

#[repr(C)]
#[derive(Clone, Copy, Default)]
pub(crate) struct Gles2WeatherVertex {
    pub position: [f32; 3],
    pub uv: [f32; 2],
    pub rect: [f32; 4],
    pub color: [u8; 4],
    pub light_color: [f32; 4],
}
const _: () = assert!(std::mem::size_of::<Gles2WeatherVertex>() == 56);
const _: () = assert!(std::mem::offset_of!(Gles2WeatherVertex, uv) == 12);
const _: () = assert!(std::mem::offset_of!(Gles2WeatherVertex, rect) == 20);
const _: () = assert!(std::mem::offset_of!(Gles2WeatherVertex, color) == 36);
const _: () = assert!(std::mem::offset_of!(Gles2WeatherVertex, light_color) == 40);

pub(crate) type Gles2CloudVertex = horizon_client_render::clouds::Gles2Vertex;
const _: () = assert!(std::mem::size_of::<Gles2CloudVertex>() == 16);
const _: () = assert!(std::mem::offset_of!(Gles2CloudVertex, face_index) == 12);

/// Match WGPU's Snorm8x4 conversion: -128 and -127 both map to -1.0.
fn snorm8(value: i8) -> f32 {
    f32::from(value.max(-127)) / 127.0
}

/// Horizon's WGSL Out.cull is flat per quad; the GLES2 varying used for the
/// equivalent discard must therefore be constant across all four vertices.
fn entity_culls_back(normal_w: i8) -> bool {
    let normal_w = snorm8(normal_w);
    normal_w > 0.0 && normal_w < 0.5
}

/// Verify quad-local material identity and flat cull mode before any frame can
/// clear the EGL back buffer. Bits 25..31 are reserved by the pinned contract.
pub(crate) fn entity_quad_metadata_is_valid(
    source: &[horizon_client_render::mesher::Vertex],
) -> bool {
    source.len() % 4 == 0 && source.chunks_exact(4).all(|quad| {
        let layer = quad[0].layer;
        let cull_back = entity_culls_back(quad[0].normal[3]);
        layer & 0xfe00_0000 == 0 && quad.iter().all(|vertex| {
            vertex.layer == layer && entity_culls_back(vertex.normal[3]) == cull_back
        })
    })
}

/// Reject non-finite entity payloads before begin_frame clears the presentable
/// back buffer. The converter repeats this check at upload, but that is too late
/// to preserve the previous complete frame after a malformed Frame v1 record.
pub(crate) fn entity_vertices_are_finite(
    source: &[horizon_client_render::mesher::Vertex],
) -> bool {
    source.iter().all(|vertex| {
        vertex.pos.iter().chain(vertex.uv.iter()).chain(vertex.glint_uv.iter())
            .all(|value| value.is_finite())
    })
}

pub(crate) fn dynamic_lights_are_finite(source: &[[f32; 4]]) -> bool {
    source.iter().flatten().all(|value| value.is_finite())
}

pub(crate) fn dynamic_lights_are_valid(source: &[[f32; 4]]) -> bool {
    source.len() <= horizon_client_render::dynamic_light::MAX
        && dynamic_lights_are_finite(source)
        && source.iter().all(|light| {
            light[3] >= 1.0 && light[3] <= 15.0 && light[3].fract() == 0.0
        })
}

/// Validate vanilla EnergySwirl overlay 34 while the FrameArena is still
/// borrowed. Its colour bytes encode the sprite extent and glint_uv the origin.
pub(crate) fn energy_swirl_layers_supported(
    source: &[horizon_client_render::mesher::Vertex],
) -> bool {
    source.len() % 4 == 0 && source.chunks_exact(4).all(|quad| {
        let first = quad[0];
        if first.layer & 0xffff != 34 { return true; }
        if first.layer & 0xffff != 34 || first.layer & 0xffff_0000 != 0 ||
            first.normal != [0; 4] ||
            !first.uv.iter().all(|value| value.is_finite() && value.abs() <= 2.0) ||
            !first.glint_uv.iter().all(|value| value.is_finite()) {
            return false;
        }
        let bytes = first.color.to_le_bytes();
        let width = u16::from_le_bytes([bytes[0], bytes[1]]) as f32 / 65535.0;
        let height = u16::from_le_bytes([bytes[2], bytes[3]]) as f32 / 65535.0;
        let origin_u = (first.light & 0xffff) as f32 / 65535.0;
        let origin_v = (first.light >> 16) as f32 / 65535.0;
        if width <= 0.0 || height <= 0.0 ||
            origin_u + width > 1.00001 || origin_v + height > 1.00001 {
            return false;
        }
        quad.iter().all(|vertex| {
            vertex.layer == first.layer && vertex.color == first.color &&
                vertex.light == first.light && vertex.normal == [0; 4] &&
                vertex.glint_uv == [0.0; 2] &&
                vertex.uv.iter().all(|value| value.is_finite() && value.abs() <= 2.0) &&
                vertex.pos.iter().all(|value| value.is_finite())
        })
    })
}

/// End portal cubes use the vanilla position-only vertex format. The two
/// animated atlas rectangles are validated separately in Frame fields 59..61.
pub(crate) fn end_portal_layers_supported(
    source: &[horizon_client_render::mesher::Vertex],
) -> bool {
    source.len() % 4 == 0 && source.chunks_exact(4).all(|quad| {
        let layer = quad[0].layer;
        let overlay = layer & 0xffff;
        if overlay != 9 && overlay != 10 { return true; }
        layer & 0xffff_0000 == 0 && quad.iter().all(|vertex| {
            vertex.layer == layer && vertex.uv == [0.0; 2] && vertex.color == 0 &&
                vertex.light == 0 && vertex.normal == [0; 4] && vertex.glint_uv == [0.0; 2] &&
                vertex.pos.iter().all(|value| value.is_finite())
        })
    })
}

pub(crate) fn end_portal_sprites_supported(
    rects: &[f32; 8], atlas_width: u32, atlas_height: u32,
) -> bool {
    if atlas_width == 0 || atlas_height == 0 { return false; }
    (0..2).all(|index| {
        let u = rects[index * 4];
        let v = rects[index * 4 + 1];
        let width = rects[index * 4 + 2];
        let height = rects[index * 4 + 3];
        u.is_finite() && v.is_finite() && width.is_finite() && height.is_finite() &&
            u >= 0.0 && v >= 0.0 && width > 0.0 && height > 0.0 &&
            u + width <= 1.00001 && v + height <= 1.00001 &&
            width * atlas_width as f32 >= 1.0 && height * atlas_height as f32 >= 1.0
    })
}

/// Maximum reusable triangle staging capacity for entity, additive,
/// see-through, first-person hand, celestial, End-sky and crumbling batches. Every quad
/// expands to six triangle vertices; the largest batch owns the reusable scratch.
/// The TEXT_SEE_THROUGH pipeline emits the unlit name-tag overlay (layer 2)
/// without HDR/OIT tier bits. Other see-through materials need their own pass.
pub(crate) fn see_through_layers_supported(
    source: &[horizon_client_render::mesher::Vertex],
) -> bool {
    source.iter().all(|vertex| {
        (vertex.layer & 0xffff) == 2 && (vertex.layer & 0x01ff_0000) == 0
    })
}

/// The hand pass reuses the native entity/glint shader only for the vanilla
/// material overlays whose depth/blend/texture behavior is already matched.
/// HDR tier, OIT and reserved layer bits require independent passes.
fn hand_layer_supported(layer: u32) -> bool {
    matches!(layer & 0xffff, 0 | 7 | 8 | 32 | 33 | 36)
        && (layer & 0x01ff_0000) == 0
        && (layer & 0xfe00_0000) == 0
}

pub(crate) fn hand_layers_supported(
    source: &[horizon_client_render::mesher::Vertex],
) -> bool {
    source.iter().all(|vertex| hand_layer_supported(vertex.layer))
}

/// The vanilla celestial pass accepts only the unlit sky-body overlay and
/// tier values used by the Overworld sun/moon and End flash. Other overlays or
/// reserved bits need their own pass and must not be silently reinterpreted.
fn celestial_layer_supported(layer: u32) -> bool {
    (layer & 0xffff) == 2
        && ((layer >> 16) & 0xff) <= 4
        && (layer & 0x0100_0000) == 0
        && (layer & 0xfe00_0000) == 0
}

fn celestial_vertex_supported(vertex: &horizon_client_render::mesher::Vertex) -> bool {
    celestial_layer_supported(vertex.layer)
        && vertex.light == 0
        && vertex.normal == [0; 4]
        && vertex.uv.iter().all(|value| value.is_finite() && (0.0..=1.0).contains(value))
}

pub(crate) fn celestial_layers_supported(
    source: &[horizon_client_render::mesher::Vertex],
) -> bool {
    source.iter().all(celestial_vertex_supported)
}

pub(crate) fn crumbling_sprite_supported(rect: [f32; 4]) -> bool {
    rect.iter().all(|value| value.is_finite())
        && rect[0] >= 0.0 && rect[1] >= 0.0
        && rect[2] > 0.0 && rect[3] > 0.0
        && rect[0] + rect[2] <= 1.00001
        && rect[1] + rect[3] <= 1.00001
}

pub(crate) fn crumbling_layers_supported(
    source: &[horizon_client_render::mesher::Vertex],
) -> bool {
    source.len() % 4 == 0 && source.chunks_exact(4).all(|quad| {
        let layer = quad[0].layer;
        if !matches!(layer & 0xffff, 11 | 12) { return true; }
        layer & 0x01ff_0000 == 0
            && layer & 0xfe00_0000 == 0
            && quad.iter().all(|vertex| {
                vertex.layer == layer && vertex.color == 0xffff_ffff
                    && vertex.pos.iter().all(|value| value.is_finite())
                    && vertex.uv.iter().all(|value| value.is_finite() && value.abs() <= 2.0)
                    && vertex.light == quad[0].light
            })
    })
}

pub(crate) fn end_sky_uv_supported(uv: [f32; 4]) -> bool {
    uv.iter().all(|value| value.is_finite())
        && uv[0] >= 0.0 && uv[1] >= 0.0
        && uv[2] <= 1.0 && uv[3] <= 1.0
        && uv[0] < uv[2] && uv[1] < uv[3]
}

pub(crate) fn entity_scratch_capacity_for_batches(
    counts: [usize; 6],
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

/// Decode Frame v1 field 56 into owned, ABI-identical screen quads.
/// The FrameArena remains borrowed only while the bytes are copied and checked.
pub(crate) fn decode_frame_v1_screen_quads(
    field: &NativeFrameFieldViewV1,
) -> Result<Vec<horizon_client_render::gles2_frame_v1::ScreenQuadV1>, String> {
    if field.element_count > 256 {
        return Err("Frame v1 screen quad count exceeds the GLES2 per-frame limit of 256".to_owned());
    }
    let bytes = frame_v1_field_bytes(field, 56, 200)?;
    let mut output = Vec::new();
    output.try_reserve_exact(field.element_count as usize)
        .map_err(|_| "Not enough memory to decode Frame v1 screen quads".to_owned())?;
    for (quad_index, record) in bytes.chunks_exact(200).enumerate() {
        let mut quad = horizon_client_render::gles2_frame_v1::ScreenQuadV1::default();
        for vertex_index in 0..4 {
            let base = vertex_index * 48;
            let mut values = [0.0f32; 12];
            for (component, value) in values.iter_mut().enumerate() {
                let offset = base + component * 4;
                let raw: [u8; 4] = record.get(offset..offset + 4)
                    .ok_or_else(|| "Frame v1 screen vertex is truncated".to_owned())?
                    .try_into().map_err(|_| "Frame v1 screen float decode failed".to_owned())?;
                *value = f32::from_le_bytes(raw);
                if !value.is_finite() {
                    return Err(format!("Frame v1 screen quad {quad_index} contains a non-finite vertex"));
                }
            }
            quad.vertices[vertex_index] = horizon_client_render::gles2_frame_v1::ScreenVertexV1 {
                pos: [values[0], values[1]],
                uv: [values[2], values[3]],
                rect: [values[4], values[5], values[6], values[7]],
                color: [values[8], values[9], values[10], values[11]],
            };
        }
        let blend = u32::from_le_bytes(record[192..196].try_into()
            .map_err(|_| "Frame v1 screen blend tag is truncated".to_owned())?);
        let sampling = u32::from_le_bytes(record[196..200].try_into()
            .map_err(|_| "Frame v1 screen sampling flags are truncated".to_owned())?);
        if blend > 1 || (sampling & !3) != 0 {
            return Err(format!("Frame v1 screen quad {quad_index} has an unsupported blend or sampling tag"));
        }
        let rect = quad.vertices[0].rect;
        if rect[0] < 0.0 || rect[1] < 0.0 || rect[2] > 1.00001 || rect[3] > 1.00001
            || rect[0] >= rect[2] || rect[1] >= rect[3]
            || quad.vertices.iter().any(|vertex| vertex.rect != rect)
        {
            return Err(format!("Frame v1 screen quad {quad_index} has an invalid or inconsistent atlas rectangle"));
        }
        quad.blend_tag = blend;
        quad.sampling = sampling;
        output.push(quad);
    }
    Ok(output)
}

#[cfg(test)]
#[cfg(test)]
mod frame_v1_screen_quad_decoder_tests {
    use super::*;

    fn field(bytes: &[u8], count: u32) -> NativeFrameFieldViewV1 {
        NativeFrameFieldViewV1 {
            field_id: 56,
            value_type: 0,
            element_count: count,
            element_stride: 200,
            element_type: 0,
            payload_bytes: bytes.len() as u32,
            data: if bytes.is_empty() { std::ptr::null() } else { bytes.as_ptr() },
        }
    }

    fn valid_record() -> Vec<u8> {
        let mut bytes = vec![0u8; 200];
        for vertex in 0..4 {
            let values = [
                vertex as f32 + 0.1, vertex as f32 + 0.2,
                vertex as f32 + 0.3, vertex as f32 + 0.4,
                0.1, 0.2, 0.8, 0.9,
                0.5, 0.6, 0.7, 0.8,
            ];
            for (component, value) in values.into_iter().enumerate() {
                let offset = vertex * 48 + component * 4;
                bytes[offset..offset + 4].copy_from_slice(&value.to_le_bytes());
            }
        }
        bytes[192..196].copy_from_slice(&1u32.to_le_bytes());
        bytes[196..200].copy_from_slice(&3u32.to_le_bytes());
        bytes
    }

    #[test]
    fn decodes_all_four_vertices_and_preserves_blend_and_sampling() {
        let bytes = valid_record();
        let decoded = decode_frame_v1_screen_quads(&field(&bytes, 1)).unwrap();
        assert_eq!(decoded.len(), 1);
        let quad = &decoded[0];
        assert_eq!(quad.vertices[0].pos, [0.1, 0.2]);
        assert_eq!(quad.vertices[0].uv, [0.3, 0.4]);
        assert_eq!(quad.vertices[0].rect, [0.1, 0.2, 0.8, 0.9]);
        assert_eq!(quad.vertices[0].color, [0.5, 0.6, 0.7, 0.8]);
        assert_eq!(quad.vertices[3].pos, [3.1, 3.2]);
        assert_eq!(quad.blend_tag, 1);
        assert_eq!(quad.sampling, 3);
        assert!(decode_frame_v1_screen_quads(&field(&[], 0)).unwrap().is_empty());
    }

    #[test]
    fn rejects_bad_descriptors_and_oversized_batches_before_reading_payload() {
        let bytes = valid_record();
        let mut wrong_id = field(&bytes, 1);
        wrong_id.field_id = 57;
        assert!(decode_frame_v1_screen_quads(&wrong_id).err().unwrap().contains("unexpected ID or stride"));

        let mut wrong_stride = field(&bytes, 1);
        wrong_stride.element_stride = 196;
        assert!(decode_frame_v1_screen_quads(&wrong_stride).err().unwrap().contains("unexpected ID or stride"));

        let oversized = field(&[], 257);
        assert!(decode_frame_v1_screen_quads(&oversized).err().unwrap().contains("per-frame limit"));

        let mismatched = field(&[], 1);
        assert!(decode_frame_v1_screen_quads(&mismatched).err().unwrap().contains("payload length"));
    }

    #[test]
    fn rejects_nonfinite_vertices_unknown_tags_and_invalid_atlas_rectangles() {
        let mut nonfinite = valid_record();
        nonfinite[188..192].copy_from_slice(&f32::NAN.to_bits().to_le_bytes());
        assert!(decode_frame_v1_screen_quads(&field(&nonfinite, 1)).err().unwrap().contains("non-finite"));

        let mut blend = valid_record();
        blend[192..196].copy_from_slice(&2u32.to_le_bytes());
        assert!(decode_frame_v1_screen_quads(&field(&blend, 1)).err().unwrap().contains("unsupported blend"));

        let mut sampling = valid_record();
        sampling[196..200].copy_from_slice(&4u32.to_le_bytes());
        assert!(decode_frame_v1_screen_quads(&field(&sampling, 1)).err().unwrap().contains("unsupported blend"));

        let mut outside_rect = valid_record();
        outside_rect[24..28].copy_from_slice(&1.1f32.to_le_bytes());
        assert!(decode_frame_v1_screen_quads(&field(&outside_rect, 1)).err().unwrap().contains("atlas rectangle"));

        let mut inconsistent_rect = valid_record();
        inconsistent_rect[48 + 16..48 + 20].copy_from_slice(&0.15f32.to_le_bytes());
        assert!(decode_frame_v1_screen_quads(&field(&inconsistent_rect, 1)).err().unwrap().contains("atlas rectangle"));
    }
}

pub(crate) fn decode_frame_v1_f64x6_records(
    field: &NativeFrameFieldViewV1, expected_id: u32,
) -> Result<Vec<[f64; 6]>, String> {
    let bytes = frame_v1_field_bytes(field, expected_id, 48)?;
    let mut output = Vec::new();
    output.try_reserve_exact(field.element_count as usize)
        .map_err(|_| format!("Frame v1 field {expected_id} allocation failed"))?;
    for record in bytes.chunks_exact(48) {
        let mut values = [0.0f64; 6];
        for (index, value) in values.iter_mut().enumerate() {
            let offset = index * 8;
            let mut raw = [0u8; 8];
            raw.copy_from_slice(&record[offset..offset + 8]);
            *value = f64::from_le_bytes(raw);
            if !value.is_finite() {
                return Err(format!("Frame v1 outline field {expected_id} contains a non-finite endpoint"));
            }
        }
        output.push(values);
    }
    Ok(output)
}

pub(crate) fn decode_frame_v1_line_records(
    field: &NativeFrameFieldViewV1, expected_id: u32,
) -> Result<Vec<[f32; 8]>, String> {
    let bytes = frame_v1_field_bytes(field, expected_id, 32)?;
    let mut output = Vec::new();
    output.try_reserve_exact(field.element_count as usize)
        .map_err(|_| format!("Frame v1 field {expected_id} allocation failed"))?;
    for (line_index, record) in bytes.chunks_exact(32).enumerate() {
        let mut values = [0.0f32; 8];
        for (index, value) in values.iter_mut().enumerate() {
            let offset = index * 4;
            let mut raw = [0u8; 4];
            raw.copy_from_slice(&record[offset..offset + 4]);
            *value = f32::from_le_bytes(raw);
            // The colour at [6] is an opaque packed ARGB word. It may be any
            // 32-bit pattern, including NaN bit patterns, and is never numeric.
            if index != 6 && !value.is_finite() {
                return Err(format!("Frame v1 line field {expected_id} record {line_index} contains a non-finite coordinate or width"));
            }
        }
        let dx = values[3] - values[0];
        let dy = values[4] - values[1];
        let dz = values[5] - values[2];
        if values[7] <= 0.0 || !dx.is_finite() || !dy.is_finite() || !dz.is_finite()
            || dx * dx + dy * dy + dz * dz <= 1.0e-20
        {
            return Err(format!("Frame v1 line field {expected_id} record {line_index} has an invalid width or degenerate segment"));
        }
        output.push(values);
    }
    Ok(output)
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

// Frame field 40 is the vanilla glowing-entity outline quad stream. Keep its
// four-vertex topology: the GLES2 outline renderer owns the same [0,1,2,0,2,3]
// index pattern as the upstream WGPU entity pass. Expanding to six vertices
// would waste CPU/GPU memory and violate the native outline VBO contract.
pub(crate) const MAX_GLOWING_OUTLINE_VERTICES: usize = 65_536;

pub(crate) fn decode_frame_v1_entity_outline_vertices_into(
    field: &NativeFrameFieldViewV1,
    output: &mut Vec<Gles2EntityVertex>,
) -> Result<(), String> {
    output.clear();
    let bytes = frame_v1_field_bytes(field, 40, 44)?;
    let vertex_count = field.element_count as usize;
    if vertex_count > MAX_GLOWING_OUTLINE_VERTICES || vertex_count % 4 != 0 {
        return Err(format!(
            "Frame v1 glowing outline field 40 must contain complete quads within the {MAX_GLOWING_OUTLINE_VERTICES}-vertex GLES2 budget"
        ));
    }
    output.try_reserve_exact(vertex_count)
        .map_err(|_| "Not enough memory to reserve Frame v1 glowing-outline vertices before frame clear".to_owned())?;

    let read_f32 = |record: &[u8], offset: usize| {
        f32::from_le_bytes(record[offset..offset + 4].try_into().unwrap())
    };
    let mut quad_layer = 0u32;
    for (index, record) in bytes.chunks_exact(44).enumerate() {
        let position = [read_f32(record, 0), read_f32(record, 4), read_f32(record, 8)];
        let uv = [read_f32(record, 12), read_f32(record, 16)];
        let layer = u32::from_le_bytes(record[20..24].try_into().unwrap());
        let color = u32::from_le_bytes(record[24..28].try_into().unwrap());
        if !position.iter().chain(uv.iter()).all(|value| value.is_finite()) {
            return Err(format!("Frame v1 glowing outline vertex {index} contains a non-finite position or UV"));
        }
        if layer & 0xfe00_0000 != 0 {
            return Err(format!("Frame v1 glowing outline vertex {index} contains reserved entity layer bits"));
        }
        if index % 4 == 0 {
            quad_layer = layer;
        } else if layer != quad_layer {
            return Err(format!("Frame v1 glowing outline quad {} mixes entity material metadata", index / 4));
        }
        let mut native = Gles2EntityVertex::default();
        native.position = position;
        native.uv = uv;
        native.color = color.to_le_bytes();
        output.push(native);
    }
    Ok(())
}

pub(crate) fn decode_frame_v1_dynamic_lights_into(
    field: &NativeFrameFieldViewV1,
    output: &mut [[f32; 4]; horizon_client_render::gles2_frame_v1::MAX_DYNAMIC_LIGHTS],
) -> Result<usize, String> {
    let bytes = frame_v1_field_bytes(field, 44, 16)?;
    horizon_client_render::gles2_frame_v1::decode_dynamic_lights_into(bytes, field.element_count, output)
        .map_err(|error| format!("Frame v1 dynamic-light decode failed: {error:?}"))
}pub(crate) fn decode_frame_v1_dynamic_lights(field: &NativeFrameFieldViewV1) -> Result<Vec<[f32; 4]>, String> {
    let bytes = frame_v1_field_bytes(field, 44, 16)?;
    horizon_client_render::gles2_frame_v1::decode_dynamic_lights(bytes, field.element_count)
        .map_err(|error| format!("Frame v1 dynamic-light decode failed: {error:?}"))
}

pub(crate) fn decode_frame_v1_stars(field: &NativeFrameFieldViewV1) -> Result<Option<([f32; 16], f32)>, String> {
    let bytes = frame_v1_field_bytes(field, 53, 68)?;
    match field.element_count {
        0 => Ok(None),
        1 => {
            let mut matrix = [0.0f32; 16];
            for (index, value) in matrix.iter_mut().enumerate() {
                let offset = index * 4;
                *value = f32::from_le_bytes(bytes[offset..offset + 4].try_into().unwrap());
                if !value.is_finite() {
                    return Err("Frame v1 stars matrix contains a non-finite value".to_owned());
                }
            }
            let brightness = f32::from_le_bytes(bytes[64..68].try_into().unwrap());
            if !brightness.is_finite() {
                return Err("Frame v1 stars brightness is non-finite".to_owned());
            }
            Ok(Some((matrix, brightness.clamp(0.0, 1.0))))
        }
        _ => Err("Frame v1 stars field must contain zero or one matrix/brightness record".to_owned()),
    }
}

pub(crate) fn decode_frame_v1_colored_lights_into(
    field: &NativeFrameFieldViewV1,
    output: &mut [horizon_client_render::dynamic_light::Colored; horizon_client_render::dynamic_light::MAX],
) -> Result<usize, String> {
    let bytes = frame_v1_field_bytes(field, 45, 32)?;
    horizon_client_render::gles2_frame_v1::decode_colored_lights_into(
        bytes, field.element_count, output,
    ).map_err(|error| format!("Frame v1 colored-light decode failed: {error:?}"))
}

pub(crate) fn decode_frame_v1_stars(field: &NativeFrameFieldViewV1) -> Result<Option<([f32; 16], f32)>, String> {
    let bytes = frame_v1_field_bytes(field, 53, 68)?;
    match field.element_count {
        0 => Ok(None),
        1 => {
            let mut matrix = [0.0f32; 16];
            for (index, value) in matrix.iter_mut().enumerate() {
                let offset = index * 4;
                *value = f32::from_le_bytes(bytes[offset..offset + 4].try_into().unwrap());
                if !value.is_finite() {
                    return Err("Frame v1 stars matrix contains a non-finite value".to_owned());
                }
            }
            let brightness = f32::from_le_bytes(bytes[64..68].try_into().unwrap());
            if !brightness.is_finite() {
                return Err("Frame v1 stars brightness is non-finite".to_owned());
            }
            Ok(Some((matrix, brightness.clamp(0.0, 1.0))))
        }
        _ => Err("Frame v1 stars field must contain zero or one matrix/brightness record".to_owned()),
    }
}

pub(crate) fn decode_frame_v1_emissive_layers_into(
    field: &NativeFrameFieldViewV1,
    output: &mut [[u32; 4]; horizon_client_render::gles2_frame_v1::MAX_EMISSIVE_LAYERS],
) -> Result<usize, String> {
    const FIELD_ID: u32 = 46;
    const VALUE_TYPE: u32 = 29;
    const STRIDE: u32 = 16;
    if field.value_type != VALUE_TYPE || field.element_type != VALUE_TYPE {
        return Err("Frame v1 emissive layers have an unexpected value/element type".to_owned());
    }
    if field.element_count == 0 && (field.payload_bytes != 0 || !field.data.is_null()) {
        return Err("Frame v1 empty emissive layers are not canonical".to_owned());
    }
    let count = field.element_count as usize;
    if count > horizon_client_render::gles2_frame_v1::MAX_EMISSIVE_LAYERS {
        return Err("Frame v1 emissive layer count exceeds 32".to_owned());
    }
    let bytes = frame_v1_field_bytes(field, FIELD_ID, STRIDE)?;
    let mut next = [[0u32; 4]; horizon_client_render::gles2_frame_v1::MAX_EMISSIVE_LAYERS];
    let mut previous_base = None;
    for (index, record) in bytes.chunks_exact(STRIDE as usize).enumerate() {
        let mut words = [0u32; 4];
        for (word, chunk) in words.iter_mut().zip(record.chunks_exact(4)) {
            *word = u32::from_le_bytes(chunk.try_into().unwrap());
        }
        if words[2] != 0 || words[3] != 0 {
            return Err(format!("Frame v1 emissive layer record {index} has nonzero reserved words"));
        }
        if words[0] > 0x7fff || words[1] > 0x7fff {
            return Err(format!("Frame v1 emissive layer record {index} exceeds the 15-bit terrain atlas layer range"));
        }
        if previous_base.is_some_and(|previous| words[0] <= previous) {
            return Err("Frame v1 emissive layer base IDs must be strictly increasing".to_owned());
        }
        previous_base = Some(words[0]);
        next[index] = words;
    }
    *output = next;
    Ok(count)
}


// Game::weather_geometry clamps radius to 15 and visits an inclusive 31x31 grid.
const MAX_WEATHER_SOURCE_VERTICES: usize = 31 * 31 * 4;

/// Match entity.wgsl's vertex-stage lightmap sample. The texture is 16×16
/// RGBA8 with linear filtering; the normalized UV is clamped to texel centres.
fn weather_vertex_light_color(
    position: [f32; 3], sky_light: u8, block_light: u8,
    dynamic_lights: &[[f32; 4]], lightmap: &[u8; 16 * 16 * 4],
) -> Result<[f32; 4], String> {
    if dynamic_lights.len() > horizon_client_render::dynamic_light::MAX
        || dynamic_lights.iter().any(|light| {
            light.iter().any(|value| !value.is_finite()) || !(0.0 < light[3] && light[3] <= 15.0)
        })
    {
        return Err("Frame v1 weather dynamic lights exceed the bounded finite source contract".to_owned());
    }
    let dynamic_block = horizon_client_render::dynamic_light::level_at(position, dynamic_lights) * 16.0;
    if !dynamic_block.is_finite() {
        return Err("Frame v1 weather dynamic block light is non-finite".to_owned());
    }
    let block = (block_light as f32).max(dynamic_block);
    // entity.wgsl: clamp(l / 256 + 0.5 / 16, 0.5 / 16, 15.5 / 16).
    // Convert the normalized coordinate to texel space (uv * 16 - 0.5).
    let uv_x = (block / 256.0 + 0.5 / 16.0).clamp(0.5 / 16.0, 15.5 / 16.0);
    let uv_y = (sky_light as f32 / 256.0 + 0.5 / 16.0).clamp(0.5 / 16.0, 15.5 / 16.0);
    let x = (uv_x * 16.0 - 0.5).clamp(0.0, 15.0);
    let y = (uv_y * 16.0 - 0.5).clamp(0.0, 15.0);
    let x0 = x.floor() as usize;
    let y0 = y.floor() as usize;
    let x1 = (x0 + 1).min(15);
    let y1 = (y0 + 1).min(15);
    let tx = x - x0 as f32;
    let ty = y - y0 as f32;
    let mut color = [0.0f32; 4];
    for channel in 0..4 {
        let texel = |sx: usize, sy: usize| lightmap[(sy * 16 + sx) * 4 + channel] as f32 / 255.0;
        let top = texel(x0, y0) + (texel(x1, y0) - texel(x0, y0)) * tx;
        let bottom = texel(x0, y1) + (texel(x1, y1) - texel(x0, y1)) * tx;
        color[channel] = top + (bottom - top) * ty;
    }
    if color.iter().all(|value| value.is_finite()) { Ok(color) }
    else { Err("Frame v1 weather sampled a non-finite lightmap colour".to_owned()) }
}

/// entity.wgsl::weather_phase evaluated on the CPU so GLSL ES 1.00 does not
/// need uint64 arithmetic. Rust's f64 addition rounds the snow base + f32 drift
/// to the same IEEE-754 binary64 result before the final f32 cast.
fn weather_phase(animation: [f32; 4], bases: [u32; 4], snow: bool, time: [f32; 4]) -> Result<[f32; 2], String> {
    let phase = if !snow {
        let ticks = time[0] + animation[1];
        let t = ticks + time[2];
        let step = -t / 32.0;
        let offset = step * animation[0];
        [0.0, offset % 32.0]
    } else {
        let t = time[0] + time[2];
        let u_time = t * 0.01;
        let du = u_time * animation[2];
        let v_time = t * animation[3];
        let dv = v_time * 0.001;
        let base_u = f64::from_bits(u64::from(bases[0]) | (u64::from(bases[1]) << 32));
        let base_v = f64::from_bits(u64::from(bases[2]) | (u64::from(bases[3]) << 32));
        if !base_u.is_finite() || !base_v.is_finite() || !(0.0..1.0).contains(&base_u)
            || !(0.0..1.0).contains(&base_v)
        {
            return Err("Frame v1 weather snow base is outside the upstream [0,1) range".to_owned());
        }
        let u = (base_u + f64::from(du)) as f32;
        let v = (base_v + f64::from(dv)) as f32;
        let fall_time = time[1] + time[2];
        let fall = -fall_time / 512.0;
        [u, fall + v]
    };
    if phase.iter().all(|value| value.is_finite()) { Ok(phase) }
    else { Err("Frame v1 weather animation produced a non-finite UV phase".to_owned()) }
}

pub(crate) fn decode_frame_v1_weather_vertices_into(
    vertices_field: &NativeFrameFieldViewV1,
    time_field: &NativeFrameFieldViewV1,
    dynamic_lights: &[[f32; 4]],
    lightmap: &[u8; 16 * 16 * 4],
    atlas_width: u32,
    atlas_height: u32,
    output: &mut Vec<Gles2WeatherVertex>,
) -> Result<(), String> {
    output.clear();
    let bytes = frame_v1_field_bytes(vertices_field, 42, 80)?;
    let time_bytes = frame_v1_field_bytes(time_field, 43, 16)?;
    if time_field.element_count != 1 || atlas_width == 0 || atlas_height == 0 {
        return Err("Frame v1 weather requires one time record and a non-empty shared entity atlas".to_owned());
    }
    if vertices_field.element_count as usize > MAX_WEATHER_SOURCE_VERTICES {
        return Err(format!("Frame v1 weather exceeds the vanilla 31×31 column limit ({MAX_WEATHER_SOURCE_VERTICES} vertices)"));
    }
    if bytes.len() % 320 != 0 {
        return Err("Frame v1 weather must contain complete four-vertex quads".to_owned());
    }
    let mut time = [0.0f32; 4];
    for (index, value) in time.iter_mut().enumerate() {
        let offset = index * 4;
        *value = f32::from_le_bytes(time_bytes[offset..offset + 4].try_into().unwrap());
        if !value.is_finite() { return Err("Frame v1 weather time contains a non-finite value".to_owned()); }
    }
    if !(0.0..=131_071.0).contains(&time[0]) || time[0].fract() != 0.0
        || !(0.0..=511.0).contains(&time[1]) || time[1].fract() != 0.0
        || !(0.0..=1.0).contains(&time[2]) || time[3] != 0.0
    {
        return Err("Frame v1 weather time does not match WeatherTime::new".to_owned());
    }
    let quad_count = bytes.len() / 320;
    let output_count = quad_count.checked_mul(4)
        .ok_or_else(|| "Frame v1 weather vertex count overflow".to_owned())?;
    output.try_reserve_exact(output_count)
        .map_err(|_| "Not enough memory to reserve GLES2 weather staging before frame clear".to_owned())?;

    for (quad_index, quad) in bytes.chunks_exact(320).enumerate() {
        let read_f32 = |record: &[u8], offset: usize| {
            f32::from_le_bytes(record[offset..offset + 4].try_into().unwrap())
        };
        let first = &quad[..80];
        let mut rect = [0.0f32; 4];
        let mut animation = [0.0f32; 4];
        let mut bases = [0u32; 4];
        for i in 0..4 {
            rect[i] = read_f32(first, 20 + i * 4);
            animation[i] = read_f32(first, 36 + i * 4);
            bases[i] = u32::from_le_bytes(first[52 + i * 4..56 + i * 4].try_into().unwrap());
        }
        if !rect.iter().chain(animation.iter()).all(|value| value.is_finite()) {
            return Err(format!("Frame v1 weather quad {quad_index} contains non-finite atlas or animation data"));
        }
        let atlas_width_f = atlas_width as f32;
        let atlas_height_f = atlas_height as f32;
        let origin_x = (rect[0] * atlas_width_f).round();
        let origin_y = (rect[1] * atlas_height_f).round();
        let pixel_width = (rect[2] * atlas_width_f).round().max(1.0);
        let pixel_height = (rect[3] * atlas_height_f).round().max(1.0);
        let rect_end_x = origin_x + pixel_width;
        let rect_end_y = origin_y + pixel_height;
        if rect[0] < 0.0 || rect[1] < 0.0 || rect[2] <= 0.0 || rect[3] <= 0.0
            || !origin_x.is_finite() || !origin_y.is_finite()
            || !rect_end_x.is_finite() || !rect_end_y.is_finite()
            || origin_x < 0.0 || origin_y < 0.0
            || rect_end_x > atlas_width_f || rect_end_y > atlas_height_f
        {
            return Err(format!("Frame v1 weather quad {quad_index} has a sprite rectangle outside the live entity atlas"));
        }
        let color_word = u32::from_le_bytes(first[68..72].try_into().unwrap());
        let packed_light = u32::from_le_bytes(first[72..76].try_into().unwrap());
        let snow_word = u32::from_le_bytes(first[76..80].try_into().unwrap());
        if snow_word > 1 || packed_light >> 16 != 0 {
            return Err(format!("Frame v1 weather quad {quad_index} has invalid snow or light flags"));
        }
        let sky_light = (packed_light & 0xff) as u8;
        let block_light = ((packed_light >> 8) & 0xff) as u8;
        if sky_light > 240 || block_light > 240 || sky_light % 16 != 0 || block_light % 16 != 0 {
            return Err(format!("Frame v1 weather quad {quad_index} has invalid packed sky/block light"));
        }
        let phase = weather_phase(animation, bases, snow_word != 0, time)?;
        let mut staged = [Gles2WeatherVertex::default(); 4];
        for vertex_index in 0..4 {
            let record = &quad[vertex_index * 80..(vertex_index + 1) * 80];
            if record[20..36] != first[20..36] || record[36..52] != first[36..52]
                || record[52..68] != first[52..68] || record[68..80] != first[68..80]
            {
                return Err(format!("Frame v1 weather quad {quad_index} mixes per-quad sprite, animation, colour, light or snow metadata"));
            }
            let mut position = [0.0f32; 3];
            let mut uv = [0.0f32; 2];
            for i in 0..3 { position[i] = read_f32(record, i * 4); }
            for i in 0..2 { uv[i] = read_f32(record, 12 + i * 4) + phase[i]; }
            if !position.iter().chain(uv.iter()).all(|value| value.is_finite()) {
                return Err(format!("Frame v1 weather quad {quad_index} vertex {vertex_index} has a non-finite position or animated UV"));
            }
            staged[vertex_index] = Gles2WeatherVertex {
                position,
                uv,
                rect,
                color: color_word.to_le_bytes(),
                light_color: weather_vertex_light_color(position, sky_light, block_light, dynamic_lights, lightmap)?,
            };
        }
        // Keep the Frame v1 four-vertex quad intact. The native retained EBO
        // uses gfx.rs::Renderer::quad_indices [0,1,2, 0,2,3].
        output.extend_from_slice(&staged);
    }
    Ok(())
}
pub(crate) fn decode_frame_v1_f32(field: &NativeFrameFieldViewV1, expected_id: u32) -> Result<f32, String> {
    let bytes = frame_v1_field_bytes(field, expected_id, 4)?;
    horizon_client_render::gles2_frame_v1::decode_f32_scalar(bytes, field.element_count)
        .map_err(|error| format!("Frame v1 scalar field {expected_id} decode failed: {error:?}"))
}

pub(crate) fn decode_frame_v1_u64(field: &NativeFrameFieldViewV1, expected_id: u32) -> Result<u64, String> {
    let bytes = frame_v1_field_bytes(field, expected_id, 8)?;
    horizon_client_render::gles2_terrain::decode_frame_v1_u64(bytes, field.element_count)
        .map_err(|error| format!("Frame v1 U64 field {expected_id} decode failed: {error}"))
}
pub(crate) fn decode_frame_v1_bool32(field: &NativeFrameFieldViewV1, expected_id: u32) -> Result<bool, String> {
    let bytes = frame_v1_field_bytes(field, expected_id, 4)?;
    horizon_client_render::gles2_frame_v1::decode_bool32(bytes, field.element_count)
        .map_err(|error| format!("Frame v1 BOOL32 field {expected_id} decode failed: {error:?}"))
}

pub(crate) fn decode_frame_v1_optional_f32x4(field: &NativeFrameFieldViewV1, expected_id: u32) -> Result<Option<[f32; 4]>, String> {
    let bytes = frame_v1_field_bytes(field, expected_id, 16)?;
    horizon_client_render::gles2_frame_v1::decode_optional_f32x4(bytes, field.element_count)
        .map_err(|error| format!("Frame v1 optional vector field {expected_id} decode failed: {error:?}"))
}

pub(crate) fn decode_frame_v1_optional_f32x2(field: &NativeFrameFieldViewV1, expected_id: u32) -> Result<Option<[f32; 2]>, String> {
    let bytes = frame_v1_field_bytes(field, expected_id, 8)?;
    horizon_client_render::gles2_frame_v1::decode_optional_f32x2(bytes, field.element_count)
        .map_err(|error| format!("Frame v1 optional F32X2 field {expected_id} decode failed: {error:?}"))
}

pub(crate) fn decode_frame_v1_f32x3(field: &NativeFrameFieldViewV1, expected_id: u32) -> Result<[f32; 3], String> {
    let bytes = frame_v1_field_bytes(field, expected_id, 12)?;
    horizon_client_render::gles2_frame_v1::decode_f32x3(bytes, field.element_count)
        .map_err(|error| format!("Frame v1 F32X3 field {expected_id} decode failed: {error:?}"))
}

pub(crate) fn decode_frame_v1_f64x3(field: &NativeFrameFieldViewV1, expected_id: u32) -> Result<[f64; 3], String> {
    let bytes = frame_v1_field_bytes(field, expected_id, 24)?;
    horizon_client_render::gles2_frame_v1::decode_f64x3(bytes, field.element_count)
        .map_err(|error| format!("Frame v1 F64X3 field {expected_id} decode failed: {error:?}"))
}

/// Camera/entity-eye values used by upstream shader-pack uniforms and camera overlays.
/// The GLES2 path preserves this snapshot even though shader-pack uniforms are gated.
/// Eye and rotation are intentionally retained for a future supported pack path.
#[allow(dead_code)]
#[derive(Clone, Copy, Debug, PartialEq)]
pub(crate) struct FrameV1PlayerCamera {
    pub(crate) eye: [f64; 3],
    pub(crate) eye_rotation: [f32; 2],
    pub(crate) first_person: bool,
}

pub(crate) fn decode_frame_v1_player_camera(
    eye: &NativeFrameFieldViewV1,
    eye_rotation: &NativeFrameFieldViewV1,
    first_person: &NativeFrameFieldViewV1,
) -> Result<FrameV1PlayerCamera, String> {
    Ok(FrameV1PlayerCamera {
        eye: decode_frame_v1_f64x3(eye, 5)?,
        eye_rotation: decode_frame_v1_f32x2(eye_rotation, 6)?,
        first_person: decode_frame_v1_bool32(first_person, 7)?,
    })
}

pub(crate) fn decode_frame_v1_atlas_rects<const N: usize>(field: &NativeFrameFieldViewV1, expected_id: u32) -> Result<[f32; N], String> {
    let stride = N.checked_mul(4)
        .and_then(|value| u32::try_from(value).ok())
        .ok_or_else(|| format!("Frame v1 field {expected_id} stride overflow"))?;
    let bytes = frame_v1_field_bytes(field, expected_id, stride)?;
    horizon_client_render::gles2_frame_v1::decode_atlas_rects::<N>(bytes, field.element_count)
        .map_err(|error| format!("Frame v1 atlas rectangle field {expected_id} decode failed: {error:?}"))
}

pub(crate) fn decode_frame_v1_f32_array<const N: usize>(field: &NativeFrameFieldViewV1, expected_id: u32) -> Result<[f32; N], String> {
    let stride = N.checked_mul(4)
        .and_then(|value| u32::try_from(value).ok())
        .ok_or_else(|| format!("Frame v1 field {expected_id} stride overflow"))?;
    let bytes = frame_v1_field_bytes(field, expected_id, stride)?;
    horizon_client_render::gles2_frame_v1::decode_f32_array::<N>(bytes, field.element_count)
        .map_err(|error| format!("Frame v1 F32 array field {expected_id} decode failed: {error:?}"))
}

fn validate_frame_v1_atlas_rects<const N: usize>(name: &str, values: [f32; N]) -> Result<(), String> {
    if N % 4 != 0 {
        return Err(format!("Frame v1 {name} atlas rectangle array has an invalid length"));
    }
    for (index, chunk) in values.chunks_exact(4).enumerate() {
        let rect: [f32; 4] = chunk.try_into()
            .map_err(|_| format!("Frame v1 {name} atlas rectangle decode failed"))?;
        if rect == [0.0; 4] {
            continue;
        }
        let [u, v, width, height] = rect;
        let u_end = u + width;
        let v_end = v + height;
        if !u_end.is_finite() || !v_end.is_finite()
            || u < 0.0 || v < 0.0 || width <= 0.0 || height <= 0.0
            || u_end > 1.00001 || v_end > 1.00001
        {
            return Err(format!("Frame v1 {name} atlas rectangle {index} is outside normalized atlas bounds"));
        }
    }
    Ok(())
}

pub(crate) fn decode_frame_v1_optional_fogdata(field: &NativeFrameFieldViewV1, expected_id: u32) -> Result<Option<horizon_client_render::fog::FogData>, String> {
    let bytes = frame_v1_field_bytes(field, expected_id, 40)?;
    horizon_client_render::gles2_frame_v1::decode_optional_fogdata(bytes, field.element_count)
        .map_err(|error| format!("Frame v1 FogData field {expected_id} decode failed: {error:?}"))
}

#[derive(Clone, Copy)]
pub(crate) struct FrameV1Clouds {
    pub uv: [f32; 2],
    pub camera: [f64; 3],
    pub time: i64,
    pub partial_tick: f64,
    pub range: i32,
    pub fast: bool,
    pub color: [f32; 4],
}

pub(crate) fn decode_frame_v1_clouds(
    field: &NativeFrameFieldViewV1,
    texture: &mut (u32, u32, Vec<bool>),
) -> Result<Option<FrameV1Clouds>, String> {
    if field.field_id != 47 {
        return Err(format!("Frame v1 cloud decoder received field {}", field.field_id));
    }
    if field.element_count == 0 {
        if field.payload_bytes != 0 {
            return Err("Frame v1 absent cloud field contains payload bytes".to_owned());
        }
        texture.0 = 0;
        texture.1 = 0;
        texture.2.clear();
        return Ok(None);
    }
    if field.element_count != 1 || field.data.is_null() || field.payload_bytes < 88 {
        return Err("Frame v1 cloud field has an invalid count, pointer, or header size".to_owned());
    }
    let bytes = unsafe { std::slice::from_raw_parts(field.data, field.payload_bytes as usize) };
    let read_u32 = |offset: usize| -> Result<u32, String> {
        let end = offset.checked_add(4).ok_or_else(|| "cloud u32 offset overflow".to_owned())?;
        let raw: [u8; 4] = bytes.get(offset..end).ok_or_else(|| "cloud u32 is outside its arena".to_owned())?
            .try_into().map_err(|_| "cloud u32 has an invalid width".to_owned())?;
        Ok(u32::from_le_bytes(raw))
    };
    let read_f32 = |offset: usize| -> Result<f32, String> { Ok(f32::from_bits(read_u32(offset)?)) };
    let read_f64 = |offset: usize| -> Result<f64, String> {
        let end = offset.checked_add(8).ok_or_else(|| "cloud f64 offset overflow".to_owned())?;
        let raw: [u8; 8] = bytes.get(offset..end).ok_or_else(|| "cloud f64 is outside its arena".to_owned())?
            .try_into().map_err(|_| "cloud f64 has an invalid width".to_owned())?;
        Ok(f64::from_le_bytes(raw))
    };
    let read_i32 = |offset: usize| -> Result<i32, String> {
        let end = offset.checked_add(4).ok_or_else(|| "cloud i32 offset overflow".to_owned())?;
        let raw: [u8; 4] = bytes.get(offset..end).ok_or_else(|| "cloud i32 is outside its arena".to_owned())?
            .try_into().map_err(|_| "cloud i32 has an invalid width".to_owned())?;
        Ok(i32::from_le_bytes(raw))
    };
    let read_i64 = |offset: usize| -> Result<i64, String> {
        let end = offset.checked_add(8).ok_or_else(|| "cloud i64 offset overflow".to_owned())?;
        let raw: [u8; 8] = bytes.get(offset..end).ok_or_else(|| "cloud i64 is outside its arena".to_owned())?
            .try_into().map_err(|_| "cloud i64 has an invalid width".to_owned())?;
        Ok(i64::from_le_bytes(raw))
    };
    let width = read_u32(0)?;
    let height = read_u32(4)?;
    let bitmap_offset = read_u32(8)? as usize;
    let bitmap_count = read_u32(12)? as usize;
    let expected_bitmap_count = (width as usize).checked_mul(height as usize)
        .ok_or_else(|| "cloud bitmap dimensions overflow".to_owned())?;
    let bitmap_end = bitmap_offset.checked_add(bitmap_count)
        .ok_or_else(|| "cloud bitmap range overflow".to_owned())?;
    if width == 0 || height == 0 || expected_bitmap_count != bitmap_count
        || bitmap_count > 65_536 || bitmap_offset < 88 || bitmap_end > bytes.len()
    {
        return Err("Frame v1 cloud bitmap reference is outside its bounded arena".to_owned());
    }
    let bitmap = &bytes[bitmap_offset..bitmap_end];
    if bitmap.iter().any(|value| *value > 1) {
        return Err("Frame v1 cloud bitmap contains a value other than zero or one".to_owned());
    }
    texture.2.clear();
    texture.2.try_reserve_exact(bitmap_count)
        .map_err(|_| "Not enough memory to decode the Frame v1 cloud bitmap".to_owned())?;
    texture.2.extend(bitmap.iter().map(|value| *value != 0));
    texture.0 = width;
    texture.1 = height;

    let uv = [read_f32(16)?, read_f32(20)?];
    let camera = [read_f64(24)?, read_f64(32)?, read_f64(40)?];
    let time = read_i64(48)?;
    let partial_tick = read_f64(56)?;
    let range = read_i32(64)?;
    let fast_value = read_u32(68)?;
    let color = [read_f32(72)?, read_f32(76)?, read_f32(80)?, read_f32(84)?];
    if fast_value > 1 || range < 0 || range > 128 || range.checked_mul(16).is_none()
        || uv.iter().any(|value| !value.is_finite())
        || camera.iter().any(|value| !value.is_finite())
        || !partial_tick.is_finite() || color.iter().any(|value| !value.is_finite())
    {
        return Err("Frame v1 cloud uniforms contain non-finite or invalid values".to_owned());
    }
    Ok(Some(FrameV1Clouds { uv, camera, time, partial_tick, range, fast: fast_value != 0, color }))
}

pub(crate) fn decode_frame_v1_lightning(
    field: &NativeFrameFieldViewV1,
    expected_id: u32,
) -> Result<(Vec<horizon_client_render::gles2_frame_v1::LightningBoltV1>, [f32; 2]), String> {
    let bytes = frame_v1_field_bytes(field, expected_id, 16)?;
    horizon_client_render::gles2_frame_v1::decode_lightning(bytes, field.element_count)
        .map_err(|error| format!("Frame v1 lightning field {expected_id} decode failed: {error:?}"))
}

#[derive(Clone, Debug, PartialEq)]
pub(crate) struct FrameV1Border {
    pub vertices: [[f32; 5]; 16],
    pub rebuilt: bool,
    pub color: [f32; 4],
    pub model_offset: [f32; 3],
    pub texture_offset: f32,
    pub sides: Vec<u32>,
}

pub(crate) fn decode_frame_v1_border(field: &NativeFrameFieldViewV1) -> Result<Option<FrameV1Border>, String> {
    if field.field_id != 58 || field.value_type != 35 || field.element_type != 35 || field.element_stride != 364 {
        return Err("Frame v1 border field has an invalid ID, type, or stride".to_owned());
    }
    if field.element_count == 0 {
        if field.payload_bytes != 0 || !field.data.is_null() {
            return Err("Frame v1 absent border field is not canonically empty".to_owned());
        }
        return Ok(None);
    }
    if field.element_count != 1 || field.payload_bytes < 364 || field.data.is_null()
        || field.payload_bytes > 384 {
        return Err("Frame v1 border field has an invalid count, pointer, or arena size".to_owned());
    }
    let bytes = unsafe { std::slice::from_raw_parts(field.data, field.payload_bytes as usize) };
    let (draw, sides) = horizon_client_render::gles2_frame_v1::decode_border_draw(bytes, field.element_count)
        .map_err(|error| format!("Frame v1 border field 58 decode failed: {error:?}"))?
        .ok_or_else(|| "Frame v1 present border unexpectedly decoded as absent".to_owned())?;
    Ok(Some(FrameV1Border {
        vertices: draw.vertices, rebuilt: draw.rebuilt != 0,
        color: draw.transforms.color, model_offset: draw.transforms.model_offset,
        texture_offset: draw.transforms.texture_offset, sides,
    }))
}

pub(crate) fn decode_frame_v1_f32x2(field: &NativeFrameFieldViewV1, expected_id: u32) -> Result<[f32; 2], String> {
    let bytes = frame_v1_field_bytes(field, expected_id, 8)?;
    horizon_client_render::gles2_frame_v1::decode_f32x2(bytes, field.element_count)
        .map_err(|error| format!("Frame v1 F32X2 field {expected_id} decode failed: {error:?}"))
}

pub(crate) fn decode_frame_v1_sky(field: &NativeFrameFieldViewV1, expected_id: u32) -> Result<horizon_client_render::environment::Sky, String> {
    let bytes = frame_v1_field_bytes(field, expected_id, 128)?;
    horizon_client_render::gles2_frame_v1::decode_sky_v1(bytes, field.element_count)
        .map_err(|error| format!("Frame v1 Sky field {expected_id} decode failed: {error:?}"))
}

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
            let overlay = vertex.layer & 0xffff;
            let crumbling = matches!(overlay, 11 | 12);
            let energy_swirl = overlay == 34;
            let packed_sprite_origin = crumbling || energy_swirl;
            if crumbling && overlay_filter.is_empty() {
                return Err("Crumbling overlays require their dedicated ordered material pass".to_owned());
            }
            if crumbling && vertex.color != 0xffff_ffff {
                return Err("Crumbling overlay has a non-vanilla tint payload".to_owned());
            }
            let dynamic_block_light = if packed_sprite_origin { 0.0 } else { dynamic_lights.iter().fold(0.0f32, |level, light| {
                let distance = (0..3).map(|axis| {
                    (vertex.pos[axis] - light[axis]).powi(2)
                }).sum::<f32>().sqrt();
                level.max(light[3] - distance)
            }).clamp(0.0, 15.0) * 16.0 };
            let packed_light = vertex.light as u16;
            let sky = if packed_sprite_origin { 0 } else { (packed_light & 0xff) as u8 };
            let block = if packed_sprite_origin { 0 } else { ((packed_light >> 8) as f32).max(dynamic_block_light).round() as u8 };
            vertices[index] = Gles2EntityVertex {
                // Horizon entity vertices are already camera-relative. Adding
                // the camera here would translate them twice and break view projection.
                position: vertex.pos,
                uv: vertex.uv,
                // Direct-UV entity draws do not consume terrain atlas bounds.
                // Reuse those four floats to preserve Horizon's packed face normal
                // without requiring attributes beyond GLES2's guaranteed 8 slots.
                atlas_origin: if crumbling { [0.0; 2] } else { [
                    snorm8(vertex.normal[0]),
                    snorm8(vertex.normal[1]),
                ] },
                atlas_scale: if crumbling { [0.0; 2] } else { [
                    snorm8(vertex.normal[2]),
                    snorm8(vertex.normal[3]),
                ] },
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
                // breaking::stage_light packs the per-destroy-stage atlas origin
                // into both 16-bit halves of Vertex::light. Cracks are unlit, so
                // move that exact normalized origin into the otherwise-unused
                // glint UV slot instead of interpreting it as sky/block light.
                glint_uv: if packed_sprite_origin {
                    [
                        (vertex.light & 0xffff) as f32 / 65535.0,
                        (vertex.light >> 16) as f32 / 65535.0,
                    ]
                } else { vertex.glint_uv },
            };
        }
        output.extend_from_slice(&[
            vertices[0], vertices[1], vertices[2],
            vertices[2], vertices[3], vertices[0],
        ]);
    }
    Ok(())
}

pub(crate) fn build_lightning_triangles(
    bolts: &[horizon_client_render::gles2_frame_v1::LightningBoltV1],
    uv: [f32; 2],
    camera: [f64; 3],
    output: &mut Vec<Gles2EntityVertex>,
) -> Result<(), String> {
    output.clear();
    if uv.iter().any(|value| !value.is_finite() || !(0.0..=1.0).contains(value)) {
        return Err("Frame v1 lightning white UV contains an invalid value".to_owned());
    }
    let positions = horizon_client_render::gles2_lightning::build_triangle_positions(bolts, camera)?;
    output.try_reserve_exact(positions.len())
        .map_err(|_| "Not enough memory for the Frame v1 native lightning vertex stream".to_owned())?;
    for position in positions {
        output.push(Gles2EntityVertex {
            position,
            uv,
            atlas_origin: [0.0; 2],
            atlas_scale: [0.0; 2],
            // 0x4c7f7272 in the upstream packed RGBA vertex format.
            color: [0x72, 0x72, 0x7f, 0x4c],
            emission: 0,
            material_flags: 2,
            light: [240, 240],
            opaque_layer: 2.0,
            entity_tier: 4.0,
            glint_uv: [0.0; 2],
        });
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
    fn energy_swirl_quad_requires_consistent_packed_sprite_metadata() {
        let width = 16_384u16.to_le_bytes();
        let height = 32_768u16.to_le_bytes();
        let color = u32::from_le_bytes([width[0], width[1], height[0], height[1]]);
        let packed_origin = (8_192u32 << 16) | 16_384u32;
        let mut quad = [horizon_client_render::mesher::Vertex {
            pos: [0.0; 3], uv: [0.0; 2], layer: 34,
            color, light: packed_origin, normal: [0; 4], glint_uv: [0.0; 2],
        }; 4];
        assert!(energy_swirl_layers_supported(&quad));
        let converted = copy_entity_vertices(&quad, &[]).unwrap();
        assert_eq!(converted.len(), 6);
        assert_eq!(converted[0].light, [0, 0]);
        assert!((converted[0].glint_uv[0] - 0.25).abs() < 0.00001);
        assert!((converted[0].glint_uv[1] - 0.125).abs() < 0.00001);
        quad[2].color ^= 1;
        assert!(!energy_swirl_layers_supported(&quad));
        quad[2].color = color;
        quad[0].light = u32::MAX;
        assert!(!energy_swirl_layers_supported(&quad));
        assert!(!energy_swirl_layers_supported(&quad[..3]));
    }

    #[test]
    fn end_portal_quad_and_frame_rectangles_fail_closed() {
        let quad = [horizon_client_render::mesher::Vertex {
            pos: [0.0; 3], uv: [0.0; 2], layer: 9,
            color: 0, light: 0, normal: [0; 4], glint_uv: [0.0; 2],
        }; 4];
        assert!(end_portal_layers_supported(&quad));
        let sprites = [0.0, 0.0, 0.25, 0.25, 0.25, 0.25, 0.5, 0.5];
        assert!(end_portal_sprites_supported(&sprites, 256, 256));
        assert!(!end_portal_sprites_supported(&[0.0; 8], 256, 256));
        let mut malformed = quad;
        malformed[1].uv[0] = 0.5;
        assert!(!end_portal_layers_supported(&malformed));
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
    fn crumbling_converter_preserves_stage_light_origin_and_drops_block_light_semantics() {
        let packed_stage_origin = 0x4000_8000;
        let source = [horizon_client_render::mesher::Vertex {
            pos: [1.0, 2.0, 3.0], uv: [0.25, 0.75], layer: 11,
            // Block-entity breaking keeps source normals; the unlit GLES2
            // adapter must discard them instead of rejecting this geometry.
            color: 0xffff_ffff, light: packed_stage_origin, normal: [1, -1, 64, -64],
            glint_uv: [0.0; 2],
        }; 4];
        assert!(crumbling_layers_supported(&source));
        assert!(crumbling_sprite_supported([0.25, 0.5, 0.0625, 0.0625]));
        assert!(!crumbling_sprite_supported([0.98, 0.5, 0.0625, 0.0625]));
        let mut output = Vec::new();
        copy_entity_vertices_filtered_into(&source, &[], &mut output, &[11]).unwrap();
        assert_eq!(output.len(), 6);
        for vertex in &output {
            assert_eq!(vertex.opaque_layer, 11.0);
            assert_eq!(vertex.light, [0, 0]);
            assert_eq!(vertex.atlas_origin, [0.0; 2]);
            assert_eq!(vertex.atlas_scale, [0.0; 2]);
            assert_eq!(vertex.glint_uv, [32768.0 / 65535.0, 16384.0 / 65535.0]);
        }
        assert!(copy_entity_vertices(&source, &[]).is_err());

        let translucent_source = [horizon_client_render::mesher::Vertex {
            layer: 12, ..source[0]
        }; 4];
        let mut translucent_output = Vec::new();
        copy_entity_vertices_filtered_into(&translucent_source, &[], &mut translucent_output, &[12]).unwrap();
        assert_eq!(translucent_output.len(), 6);
        assert!(translucent_output.iter().all(|vertex| vertex.opaque_layer == 12.0
            && vertex.light == [0, 0]
            && vertex.atlas_origin == [0.0; 2]
            && vertex.atlas_scale == [0.0; 2]
            && vertex.glint_uv == [32768.0 / 65535.0, 16384.0 / 65535.0]));
    }

    #[test]
    fn crumbling_metadata_rejects_mixed_stage_origins_and_non_vanilla_payloads() {
        let mut source = [horizon_client_render::mesher::Vertex {
            pos: [0.0; 3], uv: [0.0; 2], layer: 12,
            color: 0xffff_ffff, light: 0x1234_5678, normal: [0; 4],
            glint_uv: [0.0; 2],
        }; 4];
        assert!(crumbling_layers_supported(&source));
        source[3].light ^= 1;
        assert!(!crumbling_layers_supported(&source));
        source[3].light = source[0].light;
        source[2].normal[0] = 1;
        assert!(crumbling_layers_supported(&source));
        let mut converted = Vec::new();
        copy_entity_vertices_filtered_into(&source, &[], &mut converted, &[12]).unwrap();
        assert_eq!(converted.len(), 6);
        assert!(converted.iter().all(|vertex| vertex.atlas_origin == [0.0; 2]
            && vertex.atlas_scale == [0.0; 2]));
        source[2].color = 0xfffe_ffff;
        assert!(!crumbling_layers_supported(&source));
        source[2].color = 0xffff_ffff;
        source[1].layer |= 0x0100_0000;
        assert!(!crumbling_layers_supported(&source));
        source[1].layer &= !0x0100_0000;
        source[3].uv[0] = 2.01;
        assert!(!crumbling_layers_supported(&source));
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
    fn hand_materials_accept_only_supported_vanilla_entity_and_glint_overlays() {
        for overlay in [0u32, 7, 8, 32, 33, 36] {
            assert!(hand_layer_supported(overlay), "overlay {overlay}");
        }
        for overlay in [2u32, 13, 14, 15, 35, 99] {
            assert!(!hand_layer_supported(overlay), "overlay {overlay}");
        }
        assert!(!hand_layer_supported(7 | (1 << 16))); // HDR tier
        assert!(!hand_layer_supported(8 | (1 << 24))); // OIT tag
        assert!(!hand_layer_supported(36 | 0x0200_0000)); // reserved bits
        assert!(hand_layers_supported(&[]));
    }

    #[test]
    fn celestial_materials_accept_only_sky_body_overlay_and_known_tiers() {
        for tier in [0u32, 1, 4] {
            assert!(celestial_layer_supported(2 | (tier << 16)), "tier {tier}");
        }
        assert!(!celestial_layer_supported(0));
        assert!(!celestial_layer_supported(7));
        assert!(!celestial_layer_supported(2 | (5 << 16)));
        assert!(!celestial_layer_supported(2 | 0x0100_0000)); // OIT tag
        assert!(!celestial_layer_supported(2 | 0x0200_0000));
        let valid = horizon_client_render::mesher::Vertex {
            pos: [0.0; 3], uv: [0.0; 2], layer: 2, color: 0xffff_ffff,
            light: 0, normal: [0; 4], glint_uv: [0.0; 2],
        };
        assert!(celestial_vertex_supported(&valid));
        let invalid_light = horizon_client_render::mesher::Vertex { light: 0x0f0f, ..valid };
        assert!(!celestial_vertex_supported(&invalid_light));
        let invalid_normal = horizon_client_render::mesher::Vertex { normal: [0, 0, 0, 1], ..valid };
        assert!(!celestial_vertex_supported(&invalid_normal));
        let invalid_uv = horizon_client_render::mesher::Vertex { uv: [1.1, 0.5], ..valid };
        assert!(!celestial_vertex_supported(&invalid_uv));
        assert!(celestial_layers_supported(&[]));
    }

    #[test]
    fn end_sky_atlas_uv_must_be_a_finite_normalized_rectangle() {
        assert!(end_sky_uv_supported([0.0, 0.0, 1.0, 1.0]));
        assert!(!end_sky_uv_supported([-0.01, 0.0, 0.5, 1.0]));
        assert!(!end_sky_uv_supported([0.0, 0.0, 1.01, 1.0]));
        assert!(!end_sky_uv_supported([0.0, 0.0, 0.0, 1.0]));
        assert!(!end_sky_uv_supported([0.5, 0.0, 0.4, 1.0]));
        assert!(!end_sky_uv_supported([f32::NAN, 0.0, 1.0, 1.0]));
    }

    #[test]
    fn entity_scratch_capacity_is_checked_before_frame_clear() {
        assert_eq!(entity_scratch_capacity_for_batches([0, 4, 8, 12, 16, 20]).unwrap(), 30);
        assert_eq!(entity_scratch_capacity_for_batches([0, 0, 0, 0, 0, 0]).unwrap(), 0);
        assert!(entity_scratch_capacity_for_batches([3, 0, 0, 0, 0, 0]).is_err());
        assert!(entity_scratch_capacity_for_batches([usize::MAX - 3, 0, 0, 0, 0, 0]).is_err());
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

#[cfg(test)]
mod frame_v1_player_camera_tests {
    use super::*;

    fn field(id: u32, stride: u32, bytes: &[u8]) -> NativeFrameFieldViewV1 {
        NativeFrameFieldViewV1 {
            field_id: id, value_type: 0, element_count: 1,
            element_stride: stride, element_type: 0, payload_bytes: bytes.len() as u32,
            data: bytes.as_ptr(),
        }
    }

    #[test]
    fn player_camera_decoder_preserves_eye_rotation_and_first_person() {
        let eye = [1_600_000_000.125f64, 70.25, -1_600_000_000.625]
            .into_iter().flat_map(f64::to_le_bytes).collect::<Vec<_>>();
        let rotation = [123.25f32, -47.5]
            .into_iter().flat_map(f32::to_le_bytes).collect::<Vec<_>>();
        let first_person = 1u32.to_le_bytes();
        let decoded = decode_frame_v1_player_camera(
            &field(5, 24, &eye), &field(6, 8, &rotation), &field(7, 4, &first_person),
        ).unwrap();
        assert_eq!(decoded.eye, [1_600_000_000.125, 70.25, -1_600_000_000.625]);
        assert_eq!(decoded.eye_rotation, [123.25, -47.5]);
        assert!(decoded.first_person);
        let third_person = decode_frame_v1_player_camera(
            &field(5, 24, &eye), &field(6, 8, &rotation), &field(7, 4, &0u32.to_le_bytes()),
        ).unwrap();
        assert!(!third_person.first_person);
    }

    #[test]
    fn player_camera_decoder_rejects_malformed_fields_instead_of_defaulting() {
        let eye = [1.0f64, 2.0, 3.0].into_iter().flat_map(f64::to_le_bytes).collect::<Vec<_>>();
        let rotation = [0.0f32, f32::NAN].into_iter().flat_map(f32::to_le_bytes).collect::<Vec<_>>();
        let first_person = 2u32.to_le_bytes();
        assert!(decode_frame_v1_player_camera(
            &field(5, 24, &eye), &field(6, 8, &rotation), &field(7, 4, &1u32.to_le_bytes()),
        ).is_err());
        assert!(decode_frame_v1_player_camera(
            &field(5, 24, &eye), &field(6, 8, &[0; 8]), &field(7, 4, &first_person),
        ).is_err());
        let invalid_eye = [1.0f64, f64::INFINITY, 3.0]
            .into_iter().flat_map(f64::to_le_bytes).collect::<Vec<_>>();
        assert!(decode_frame_v1_player_camera(
            &field(5, 24, &invalid_eye), &field(6, 8, &[0; 8]), &field(7, 4, &1u32.to_le_bytes()),
        ).is_err());
        assert!(decode_frame_v1_player_camera(
            &field(5, 16, &eye), &field(6, 8, &[0; 8]), &field(7, 4, &1u32.to_le_bytes()),
        ).is_err());
    }
}

#[cfg(test)]
mod emissive_layer_frame_v1_tests {
    use super::*;

    fn payload(records: &[[u32; 4]]) -> Vec<u8> {
        records.iter().flat_map(|record| record.iter().flat_map(|word| word.to_le_bytes())).collect()
    }

    fn field(bytes: &[u8], count: u32) -> NativeFrameFieldViewV1 {
        NativeFrameFieldViewV1 {
            field_id: 46, value_type: 29, element_count: count,
            element_stride: 16, element_type: 29, payload_bytes: bytes.len() as u32,
            data: if bytes.is_empty() { std::ptr::null() } else { bytes.as_ptr() },
        }
    }

    #[test]
    fn emissive_layer_decoder_accepts_empty_single_and_full_fixed_capacity() {
        let mut output = [[99u32; 4]; horizon_client_render::gles2_frame_v1::MAX_EMISSIVE_LAYERS];
        assert_eq!(decode_frame_v1_emissive_layers_into(&field(&[], 0), &mut output).unwrap(), 0);
        assert!(output.iter().all(|record| *record == [0; 4]));

        let one = payload(&[[7, 19, 0, 0]]);
        assert_eq!(decode_frame_v1_emissive_layers_into(&field(&one, 1), &mut output).unwrap(), 1);
        assert_eq!(output[0], [7, 19, 0, 0]);

        let maximum = (0..32u32).map(|index| [index, index + 64, 0, 0]).collect::<Vec<_>>();
        let bytes = payload(&maximum);
        assert_eq!(decode_frame_v1_emissive_layers_into(&field(&bytes, 32), &mut output).unwrap(), 32);
        assert_eq!(&output[..32], maximum.as_slice());
    }

    #[test]
    fn emissive_layer_decoder_rejects_bad_descriptors_records_and_count_atomically() {
        let valid = payload(&[[2, 8, 0, 0], [7, 11, 0, 0]]);
        let mut output = [[0xfeed_beefu32; 4]; horizon_client_render::gles2_frame_v1::MAX_EMISSIVE_LAYERS];
        let preserved = output;

        let mut wrong = field(&valid, 2);
        wrong.field_id = 45;
        assert!(decode_frame_v1_emissive_layers_into(&wrong, &mut output).is_err());
        wrong = field(&valid, 2);
        wrong.value_type = 28;
        assert!(decode_frame_v1_emissive_layers_into(&wrong, &mut output).is_err());
        wrong = field(&valid, 2);
        wrong.element_type = 28;
        assert!(decode_frame_v1_emissive_layers_into(&wrong, &mut output).is_err());
        wrong = field(&valid, 2);
        wrong.element_stride = 20;
        assert!(decode_frame_v1_emissive_layers_into(&wrong, &mut output).is_err());
        wrong = field(&valid[..valid.len() - 1], 2);
        assert!(decode_frame_v1_emissive_layers_into(&wrong, &mut output).is_err());
        wrong = field(&[0; 16], 1);
        wrong.data = std::ptr::null();
        assert!(decode_frame_v1_emissive_layers_into(&wrong, &mut output).is_err());
        wrong = field(&[], 0);
        wrong.data = valid.as_ptr();
        assert!(decode_frame_v1_emissive_layers_into(&wrong, &mut output).is_err());

        let too_many_records = (0..33u32).map(|index| [index, index + 64, 0, 0]).collect::<Vec<_>>();
        let too_many_bytes = payload(&too_many_records);
        assert!(decode_frame_v1_emissive_layers_into(&field(&too_many_bytes, 33), &mut output).is_err());

        for invalid in [
            vec![[2, 8, 1, 0]],
            vec![[2, 8, 0, 1]],
            vec![[0x8000, 8, 0, 0]],
            vec![[2, 0x8000, 0, 0]],
            vec![[2, 8, 0, 0], [2, 9, 0, 0]],
            vec![[7, 8, 0, 0], [2, 9, 0, 0]],
        ] {
            let bytes = payload(&invalid);
            assert!(decode_frame_v1_emissive_layers_into(&field(&bytes, invalid.len() as u32), &mut output).is_err());
            assert_eq!(output, preserved, "invalid emissive records must not partially replace the output");
        }
        assert_eq!(output, preserved);
    }
}

#[cfg(test)]
mod weather_vertex_tests {
    use super::*;

    fn append_f32(bytes: &mut Vec<u8>, values: &[f32]) {
        for value in values { bytes.extend_from_slice(&value.to_le_bytes()); }
    }

    fn weather_quad(snow: u32) -> Vec<u8> {
        let mut bytes = Vec::new();
        let positions = [[1.0, 2.0, 3.0], [2.0, 2.0, 3.0], [2.0, 1.0, 3.0], [1.0, 1.0, 3.0]];
        let uvs = [[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]];
        let base_u = 0.5f64.to_bits();
        let base_v = 0.25f64.to_bits();
        for i in 0..4 {
            append_f32(&mut bytes, &positions[i]);
            append_f32(&mut bytes, &uvs[i]);
            append_f32(&mut bytes, &[0.25, 0.5, 0.125, 0.125]);
            append_f32(&mut bytes, &[2.0, 3.0, 0.25, -0.5]);
            for word in [base_u as u32, (base_u >> 32) as u32, base_v as u32, (base_v >> 32) as u32] {
                bytes.extend_from_slice(&word.to_le_bytes());
            }
            bytes.extend_from_slice(&0x80ff_ffffu32.to_le_bytes());
            bytes.extend_from_slice(&((32u32 << 8) | 16).to_le_bytes());
            bytes.extend_from_slice(&snow.to_le_bytes());
        }
        bytes
    }

    fn field(id: u32, stride: u32, count: u32, bytes: &[u8]) -> NativeFrameFieldViewV1 {
        NativeFrameFieldViewV1 {
            field_id: id, value_type: 0, element_count: count,
            element_stride: stride, element_type: 0, payload_bytes: bytes.len() as u32,
            data: bytes.as_ptr(),
        }
    }

    fn gradient_lightmap() -> [u8; 16 * 16 * 4] {
        let mut pixels = [0u8; 16 * 16 * 4];
        for sky in 0..16 {
            for block in 0..16 {
                let at = (sky * 16 + block) * 4;
                pixels[at] = (block * 10) as u8;
                pixels[at + 1] = (sky * 10) as u8;
                pixels[at + 2] = ((block + sky) * 5) as u8;
                pixels[at + 3] = 255;
            }
        }
        pixels
    }

    #[test]
    fn rain_phase_matches_weather_wgsl_operation_order_and_signed_remainder() {
        let phase = weather_phase([2.0, 3.0, 0.25, -0.5], [0; 4], false, [100.0, 200.0, 0.5, 0.0]).unwrap();
        assert_eq!(phase, [0.0, -6.46875]);
    }

    #[test]
    fn snow_phase_rounds_double_base_plus_float_drift_before_f32_cast() {
        let u = 0.5f64.to_bits();
        let v = 0.25f64.to_bits();
        let bases = [u as u32, (u >> 32) as u32, v as u32, (v >> 32) as u32];
        let animation = [0.0, 0.0, 0.25, -0.5];
        let time = [100.0, 200.0, 0.5, 0.0];
        let phase = weather_phase(animation, bases, true, time).unwrap();
        let t = time[0] + time[2];
        let expected_u = (f64::from_bits(u) + f64::from((t * 0.01) * animation[2])) as f32;
        let expected_v = -((time[1] + time[2]) / 512.0)
            + (f64::from_bits(v) + f64::from((t * animation[3]) * 0.001)) as f32;
        assert_eq!(phase[0].to_bits(), expected_u.to_bits());
        assert_eq!(phase[1].to_bits(), expected_v.to_bits());
    }

    #[test]
    fn weather_frame_v1_decoder_expands_upstream_quad_winding_and_preserves_resource_rect() {
        let vertices = weather_quad(0);
        let time_bytes = [100.0f32, 200.0, 0.5, 0.0].into_iter()
            .flat_map(f32::to_le_bytes).collect::<Vec<_>>();
        let vertices_field = field(42, 80, 4, &vertices);
        let time_field = field(43, 16, 1, &time_bytes);
        let lightmap = [255u8; 16 * 16 * 4];
        let mut output = Vec::new();
        decode_frame_v1_weather_vertices_into(
            &vertices_field, &time_field, &[], &lightmap, 256, 256, &mut output,
        ).unwrap();
        assert_eq!(output.len(), 4);
        assert_eq!(output[0].position, [1.0, 2.0, 3.0]);
        assert_eq!(output[1].position, [2.0, 2.0, 3.0]);
        assert_eq!(output[2].position, [2.0, 1.0, 3.0]);
        assert_eq!(output[3].position, [1.0, 1.0, 3.0]);
        assert_eq!(output[0].rect, [0.25, 0.5, 0.125, 0.125]);
        assert_eq!(output[0].color, [255, 255, 255, 128]);
        assert_eq!(output[0].light_color, [1.0; 4]);
        assert_eq!(output[0].uv, [0.0, -6.46875]);
    }

    #[test]
    fn weather_decoder_fails_closed_for_invalid_snow_flags_and_missing_atlas_extent() {
        let vertices = weather_quad(2);
        let time_bytes = [100.0f32, 200.0, 0.5, 0.0].into_iter()
            .flat_map(f32::to_le_bytes).collect::<Vec<_>>();
        let vertices_field = field(42, 80, 4, &vertices);
        let time_field = field(43, 16, 1, &time_bytes);
        let lightmap = [255u8; 16 * 16 * 4];
        let mut output = Vec::new();
        assert!(decode_frame_v1_weather_vertices_into(
            &vertices_field, &time_field, &[], &lightmap, 256, 256, &mut output,
        ).is_err());
        assert!(output.is_empty());
        let valid = weather_quad(0);
        let valid_field = field(42, 80, 4, &valid);
        assert!(decode_frame_v1_weather_vertices_into(
            &valid_field, &time_field, &[], &lightmap, 0, 256, &mut output,
        ).is_err());
        assert!(output.is_empty());
        decode_frame_v1_weather_vertices_into(
            &valid_field, &time_field, &[[1.0, 2.0, 3.0, 15.0]], &lightmap, 256, 256, &mut output,
        ).unwrap();
        assert_eq!(output.len(), 4, "field-44 dynamic light must be consumed by weather staging");
        assert!(output.iter().all(|vertex| vertex.light_color == [1.0; 4]));
        assert!(decode_frame_v1_weather_vertices_into(
            &valid_field, &time_field, &[[1.0, 2.0, 3.0, 16.0]], &lightmap,
            256, 256, &mut output,
        ).is_err());
        assert!(output.is_empty(), "invalid field-44 source must fail before frame clear");
    }

    #[test]
    fn dynamic_light_uses_max_source_and_one_level_per_block_falloff() {
        let lights = [[0.0, 0.0, 0.0, 12.0], [4.0, 0.0, 0.0, 8.0]];
        assert_eq!(horizon_client_render::dynamic_light::level_at([1.0, 0.0, 0.0], &lights), 11.0);
        assert_eq!(horizon_client_render::dynamic_light::level_at([3.0, 0.0, 0.0], &lights), 9.0);
        assert_eq!(horizon_client_render::dynamic_light::level_at([20.0, 0.0, 0.0], &lights), 0.0);
    }

    #[test]
    fn weather_light_sample_uses_max_of_multiple_sources_and_bilinear_lightmap() {
        let lightmap = gradient_lightmap();
        let lights = [[0.0, 0.0, 0.0, 12.0], [4.0, 0.0, 0.0, 8.0]];
        let color = weather_vertex_light_color([1.0, 0.0, 0.0], 64, 32, &lights, &lightmap).unwrap();
        // The first source wins at level 11 (176 light units); packed block 32
        // is dimmer. Sky 64 selects row 4. Values are independent texel oracles.
        assert_eq!(color, [110.0 / 255.0, 40.0 / 255.0, 75.0 / 255.0, 1.0]);
    }

    #[test]
    fn weather_samples_each_quad_corner_independently() {
        let lightmap = gradient_lightmap();
        let lights = [[0.0, 0.0, 0.0, 12.0]];
        let left = weather_vertex_light_color([0.0, 0.0, 0.0], 64, 0, &lights, &lightmap).unwrap();
        let right = weather_vertex_light_color([4.0, 0.0, 0.0], 64, 0, &lights, &lightmap).unwrap();
        assert_eq!(left[0], 120.0 / 255.0);
        assert_eq!(right[0], 80.0 / 255.0);
        assert_ne!(left, right);
    }

    #[test]
    fn weather_lightmap_uv_clamps_to_first_and_last_texel_centres() {
        let lightmap = gradient_lightmap();
        let dark = weather_vertex_light_color([100.0, 0.0, 0.0], 0, 0, &[], &lightmap).unwrap();
        let bright = weather_vertex_light_color([0.0, 0.0, 0.0], 240, 240, &[], &lightmap).unwrap();
        assert_eq!(dark, [0.0, 0.0, 0.0, 1.0]);
        assert_eq!(bright, [150.0 / 255.0, 150.0 / 255.0, 150.0 / 255.0, 1.0]);
    }
}

#[cfg(test)]
mod cloud_frame_v1_tests {
    use super::*;

    fn payload(time: i64, range: i32) -> Vec<u8> {
        let mut bytes = vec![0u8; 92];
        bytes[0..4].copy_from_slice(&2u32.to_le_bytes());
        bytes[4..8].copy_from_slice(&2u32.to_le_bytes());
        bytes[8..12].copy_from_slice(&88u32.to_le_bytes());
        bytes[12..16].copy_from_slice(&4u32.to_le_bytes());
        bytes[16..20].copy_from_slice(&0.25f32.to_le_bytes());
        bytes[20..24].copy_from_slice(&0.75f32.to_le_bytes());
        for (index, value) in [1.0f64, 2.0, 3.0].into_iter().enumerate() {
            bytes[24 + index * 8..32 + index * 8].copy_from_slice(&value.to_le_bytes());
        }
        bytes[48..56].copy_from_slice(&time.to_le_bytes());
        bytes[56..64].copy_from_slice(&0.5f64.to_le_bytes());
        bytes[64..68].copy_from_slice(&range.to_le_bytes());
        bytes[68..72].copy_from_slice(&0u32.to_le_bytes());
        for (index, value) in [0.8f32, 0.9, 1.0, 0.75].into_iter().enumerate() {
            bytes[72 + index * 4..76 + index * 4].copy_from_slice(&value.to_le_bytes());
        }
        bytes[88..92].copy_from_slice(&[1, 0, 1, 1]);
        bytes
    }

    fn field(bytes: &[u8]) -> NativeFrameFieldViewV1 {
        NativeFrameFieldViewV1 {
            field_id: 47, value_type: 0, element_count: 1,
            element_stride: 88, element_type: 0, payload_bytes: bytes.len() as u32,
            data: bytes.as_ptr(),
        }
    }

    #[test]
    fn cloud_decoder_preserves_signed_i64_time_and_i32_range_from_the_wire() {
        // This tick value cannot be represented exactly by f64.
        let time = -9_007_199_254_740_993i64;
        let bytes = payload(time, 8);
        let mut texture = (0, 0, Vec::new());
        let decoded = decode_frame_v1_clouds(&field(&bytes), &mut texture).unwrap().unwrap();
        assert_eq!(decoded.time, time);
        assert_eq!(decoded.range, 8i32);
        assert_eq!(decoded.partial_tick, 0.5);
        assert_eq!(texture, (2, 2, vec![true, false, true, true]));
    }

    #[test]
    fn cloud_decoder_rejects_negative_overflowing_and_out_of_settings_ranges_before_mesh_work() {
        let mut texture = (0, 0, Vec::new());
        let negative = payload(42, -1);
        assert!(decode_frame_v1_clouds(&field(&negative), &mut texture).is_err());
        let overflow = payload(42, i32::MAX);
        assert!(decode_frame_v1_clouds(&field(&overflow), &mut texture).is_err());
        let unsupported = payload(42, 129);
        assert!(decode_frame_v1_clouds(&field(&unsupported), &mut texture).is_err());
    }
}

#[cfg(test)]
mod entity_quad_metadata_tests {
    use super::*;

    fn vertex(normal_w: i8) -> horizon_client_render::mesher::Vertex {
        horizon_client_render::mesher::Vertex {
            pos: [0.0; 3],
            uv: [0.0; 2],
            layer: 0,
            color: 0xffff_ffff,
            light: 0,
            normal: [0, 0, 127, normal_w],
            glint_uv: [0.0; 2],
        }
    }

    #[test]
    fn signed_normalized_byte_clamps_minus_128() {
        assert_eq!(snorm8(-128), -1.0);
        assert_eq!(snorm8(-127), -1.0);
        assert_eq!(snorm8(127), 1.0);
        assert!(!entity_culls_back(-128));
    }

    #[test]
    fn entity_quad_requires_uniform_flat_cull_mode() {
        let mut quad = [vertex(1); 4];
        assert!(entity_quad_metadata_is_valid(&quad));
        quad[3].normal[3] = 0;
        assert!(!entity_quad_metadata_is_valid(&quad));
        quad[3].normal[3] = 127;
        assert!(!entity_quad_metadata_is_valid(&quad));
    }

    #[test]
    fn entity_quad_allows_per_vertex_lighting_modes_when_cull_mode_matches() {
        let quad = [vertex(0), vertex(-127), vertex(127), vertex(-63)];
        assert!(entity_quad_metadata_is_valid(&quad));
    }
}

#[cfg(test)]
mod border_frame_v1_tests {
    use super::*;

    fn payload(sides: &[u32]) -> Vec<u8> {
        let mut bytes = vec![0u8; if sides.is_empty() { 364 } else { 368 + sides.len() * 4 }];
        for (index, value) in [0.25f32, 0.5, 0.75, 1.0].into_iter().enumerate() {
            bytes[324 + index * 4..328 + index * 4].copy_from_slice(&value.to_le_bytes());
        }
        for (index, value) in [12.0f32, -3.5, 8.25].into_iter().enumerate() {
            bytes[340 + index * 4..344 + index * 4].copy_from_slice(&value.to_le_bytes());
        }
        bytes[352..356].copy_from_slice(&0.125f32.to_le_bytes());
        if !sides.is_empty() {
            bytes[356..360].copy_from_slice(&368u32.to_le_bytes());
            bytes[360..364].copy_from_slice(&(sides.len() as u32).to_le_bytes());
            for (index, side) in sides.iter().enumerate() {
                bytes[368 + index * 4..372 + index * 4].copy_from_slice(&side.to_le_bytes());
            }
        }
        bytes
    }

    fn field(bytes: &[u8]) -> NativeFrameFieldViewV1 {
        NativeFrameFieldViewV1 {
            field_id: 58, value_type: 35, element_count: 1,
            element_stride: 364, element_type: 35, payload_bytes: bytes.len() as u32,
            data: bytes.as_ptr(),
        }
    }

    #[test]
    fn border_decoder_preserves_vertices_transforms_and_unique_side_order() {
        let mut bytes = payload(&[3, 1, 0]);
        for index in 0..16 * 5 {
            let value = index as f32 * 0.125;
            bytes[index * 4..index * 4 + 4].copy_from_slice(&value.to_le_bytes());
        }
        bytes[320..324].copy_from_slice(&1u32.to_le_bytes());
        let decoded = decode_frame_v1_border(&field(&bytes)).unwrap().unwrap();
        assert_eq!(decoded.vertices[0], [0.0, 0.125, 0.25, 0.375, 0.5]);
        assert_eq!(decoded.vertices[15][4], 9.875);
        assert!(decoded.rebuilt);
        assert_eq!(decoded.color, [0.25, 0.5, 0.75, 1.0]);
        assert_eq!(decoded.model_offset, [12.0, -3.5, 8.25]);
        assert_eq!(decoded.texture_offset, 0.125);
        assert_eq!(decoded.sides, vec![3, 1, 0]);
    }

    #[test]
    fn border_decoder_accepts_canonical_empty_sides_and_absent_field() {
        let bytes = payload(&[]);
        assert!(decode_frame_v1_border(&field(&bytes)).unwrap().unwrap().sides.is_empty());
        let absent = NativeFrameFieldViewV1 {
            field_id: 58, value_type: 35, element_count: 0,
            element_stride: 364, element_type: 35, payload_bytes: 0,
            data: std::ptr::null(),
        };
        assert!(decode_frame_v1_border(&absent).unwrap().is_none());
    }

    #[test]
    fn border_decoder_rejects_bad_metadata_non_finite_values_and_noncanonical_sides() {
        let valid = payload(&[2]);
        let mut wrong_id = field(&valid);
        wrong_id.field_id = 57;
        assert!(decode_frame_v1_border(&wrong_id).is_err());
        let mut wrong_type = field(&valid);
        wrong_type.value_type = 34;
        assert!(decode_frame_v1_border(&wrong_type).is_err());
        let mut wrong_element_type = field(&valid);
        wrong_element_type.element_type = 34;
        assert!(decode_frame_v1_border(&wrong_element_type).is_err());
        let mut wrong_stride = field(&valid);
        wrong_stride.element_stride = 368;
        assert!(decode_frame_v1_border(&wrong_stride).is_err());
        let mut invalid_flag = valid.clone();
        invalid_flag[320..324].copy_from_slice(&2u32.to_le_bytes());
        assert!(decode_frame_v1_border(&field(&invalid_flag)).is_err());
        let mut non_finite = valid.clone();
        non_finite[0..4].copy_from_slice(&f32::NAN.to_le_bytes());
        assert!(decode_frame_v1_border(&field(&non_finite)).is_err());
        let mut duplicate = payload(&[2, 2]);
        assert!(decode_frame_v1_border(&field(&duplicate)).is_err());
        duplicate = payload(&[4]);
        assert!(decode_frame_v1_border(&field(&duplicate)).is_err());
        duplicate = payload(&[0, 1, 2, 3, 0]);
        assert!(decode_frame_v1_border(&field(&duplicate)).is_err());
        duplicate = payload(&[1]);
        duplicate[356..360].copy_from_slice(&369u32.to_le_bytes());
        assert!(decode_frame_v1_border(&field(&duplicate)).is_err());
        duplicate = payload(&[1]);
        duplicate[356..360].copy_from_slice(&376u32.to_le_bytes());
        duplicate.extend_from_slice(&[0; 8]);
        assert!(decode_frame_v1_border(&field(&duplicate)).is_err());
        duplicate = payload(&[1]);
        duplicate[364] = 1;
        assert!(decode_frame_v1_border(&field(&duplicate)).is_err());
        duplicate = payload(&[1]);
        duplicate.push(0);
        assert!(decode_frame_v1_border(&field(&duplicate)).is_err());
        duplicate = payload(&[]);
        duplicate[356..360].copy_from_slice(&368u32.to_le_bytes());
        assert!(decode_frame_v1_border(&field(&duplicate)).is_err());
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

#[repr(C)]
pub(crate) struct Gles2BorderTransforms {
    color: [f32; 4],
    model_offset: [f32; 3],
    texture_offset: f32,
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
    fn pavo_gles2_atlas_preflight(
        handle: *mut c_void, sprite_pixel_bytes: usize, layers: usize,
        sprite_size: i32, packed_bytes: *mut usize,
    ) -> i32;
    fn pavo_gles2_initialize(
        handle: *mut c_void, sprite_pixels: *const u8, sprite_bytes: usize,
        layers: usize, sprite_size: i32, lightmap: *const u8,
        lightmap_width: i32, lightmap_height: i32, uv_steps: f32,
    ) -> i32;
    fn pavo_gles2_initialize_border(
        handle: *mut c_void, mips: *const u8, mip_bytes: usize,
        width: u32, height: u32, levels: u32,
    ) -> i32;
    fn pavo_gles2_prepare_border(handle: *mut c_void, vertices: *const f32, rebuilt: i32) -> i32;
    fn pavo_gles2_draw_border(
        handle: *mut c_void, mvp: *const f32, transforms: *const Gles2BorderTransforms,
        sides: *const u32, side_count: usize,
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
    fn pavo_gles2_remove_section(handle: *mut c_void, key: *const i32);
    fn pavo_gles2_set_lod_cutout(handle: *mut c_void, columns: *const i32, count: usize) -> i32;
    fn pavo_gles2_set_section_lod_retiring(handle: *mut c_void, key: *const i32, retiring: i32) -> i32;
    fn pavo_gles2_clear_sections(handle: *mut c_void);
    fn pavo_gles2_set_dynamic_lights(handle: *mut c_void, records: *const f32, count: usize) -> i32;
    fn pavo_gles2_set_frame_shader_state(
        handle: *mut c_void, game_clock: f32, shader_game_time: f32,
        end_portal_sprites: *const f32,
    ) -> i32;
    fn pavo_gles2_supports_energy_swirl(
        handle: *mut c_void, atlas_width: i32, atlas_height: i32,
    ) -> i32;
    fn pavo_gles2_set_colored_lights(handle: *mut c_void, records: *const f32, count: usize) -> i32;
    fn pavo_gles2_set_emissive_layers(handle: *mut c_void, records: *const u32, count: usize) -> i32;
    fn pavo_gles2_initialize_sky_background(handle: *mut c_void) -> i32;
    fn pavo_gles2_draw_sky_background(
        handle: *mut c_void, inverse_view: *const f32, aspect: f32, tan_half_fov: f32,
        fog_color: *const f32, sky_color: *const f32, sunrise: *const f32,
        sunrise_fan: *const f32, sky_fog_end: f32, cloud_fog_end: f32, dark_disc: i32,
    ) -> i32;
    fn pavo_gles2_initialize_title_panorama(handle: *mut c_void) -> i32;
    fn pavo_gles2_set_title_panorama(
        handle: *mut c_void, size: u32, rgba: *const u8, length: usize,
    ) -> i32;
    fn pavo_gles2_draw_title_panorama(handle: *mut c_void, view_proj: *const f32) -> i32;
    fn pavo_gles2_draw_sections(
        handle: *mut c_void, mvp: *const f32, camera: *const f64,
        fog_color: *const f32, fog_range: *const f32, max_section_distance: f32,
        chunk_fade_ms: u64, world_min_y: i32,
        visible_keys: *const [i32; 3], visible_key_count: usize, apply_visibility: i32,
        draw_solid: i32, draw_translucent: i32,
    ) -> i32;
    fn pavo_gles2_initialize_lines(handle: *mut c_void) -> i32;
    fn pavo_gles2_reserve_lines(handle: *mut c_void, line_count: usize) -> i32;
    fn pavo_gles2_draw_lines(
        handle: *mut c_void, line_records: *const f32, line_count: usize,
        mvp: *const f32, fog_color: *const f32, fog_range: *const f32,
        framebuffer_width: f32, framebuffer_height: f32, layer_scale: f32,
        outline: i32, depth_test: i32, depth_write: i32, fog_enabled: i32,
    ) -> i32;
    fn pavo_gles2_draw_entity_batch(
        handle: *mut c_void, vertices: *const Gles2EntityVertex, vertex_count: usize,
        mvp: *const f32, camera: *const f32, fog_color: *const f32, fog_range: *const f32,
        glint_alpha: f32, glint_ticks: f32, additive: i32, see_through: i32, polygon_offset: i32, water_mask: i32, entity_shadow: i32, translucent_item: i32, nether_lighting: i32,
    ) -> i32;
    fn pavo_gles2_prepare_entity_outline(
        handle: *mut c_void, vertices: *const Gles2EntityVertex, vertex_count: usize,
        drawable_width: i32, drawable_height: i32, entity_mvp: *const f32,
    ) -> i32;
    fn pavo_gles2_draw_entity_outline(handle: *mut c_void, mvp: *const f32) -> i32;
    fn pavo_gles2_draw_celestial_batch(
        handle: *mut c_void, vertices: *const Gles2EntityVertex, vertex_count: usize,
        mvp: *const f32, camera: *const f32, nether_lighting: i32,
    ) -> i32;
    fn pavo_gles2_draw_crumbling_batch(
        handle: *mut c_void, vertices: *const Gles2EntityVertex, vertex_count: usize,
        mvp: *const f32, camera: *const f32, fog_color: *const f32, fog_range: *const f32,
        sprite_size: *const f32, translucent: i32,
    ) -> i32;
    fn pavo_gles2_prepare_crumbling_atlas(
        handle: *mut c_void, vertices: *const Gles2EntityVertex, vertex_count: usize,
        sprite_size: *const f32,
    ) -> i32;
    fn pavo_gles2_clear_depth_for_hand(handle: *mut c_void) -> i32;
    fn pavo_gles2_prepare_weather(
        handle: *mut c_void, vertices: *const Gles2WeatherVertex, vertex_count: usize,
    ) -> i32;
    fn pavo_gles2_prepare_stars(handle: *mut c_void, xyz: *const f32, vertex_count: usize) -> i32;
    fn pavo_gles2_draw_stars(handle: *mut c_void, clip_from_sky: *const f32, brightness: f32) -> i32;
    fn pavo_gles2_draw_weather(
        handle: *mut c_void, mvp: *const f32, fog_color: *const f32, fog_range: *const f32,
    ) -> i32;
    fn pavo_gles2_prepare_clouds(
        handle: *mut c_void, vertices: *const Gles2CloudVertex, vertex_count: usize,
    ) -> i32;
    fn pavo_gles2_draw_clouds(
        handle: *mut c_void, mvp: *const f32, offset: *const f32, colors: *const f32,
        white_uv: *const f32, cloud_fog_end: f32,
    ) -> i32;
    fn pavo_gles2_hud_initialize(
        handle: *mut c_void, atlas_rgba: *const u8, atlas_width: i32, atlas_height: i32,
        glint_rgba: *const u8, glint_width: i32, glint_height: i32,
        glint_armor_rgba: *const u8, glint_armor_width: i32, glint_armor_height: i32,
    ) -> i32;
    fn pavo_gles2_upload_hud_patches(
        handle: *mut c_void,
        patches: *const horizon_client_render::gles2_hud::Gles2HudPatch,
        patch_count: usize,
    ) -> i32;
    fn pavo_gles2_hud_release(handle: *mut c_void);
    fn pavo_gles2_draw_screen_quads(
        handle: *mut c_void,
        quads: *const horizon_client_render::gles2_frame_v1::ScreenQuadV1,
        quad_count: usize,
        framebuffer_width: i32,
        framebuffer_height: i32,
    ) -> i32;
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

    /// Compute the exact guttered atlas size on the EGL owner thread without
    /// allocating the packed CPU atlas or any GL texture storage.
    pub(crate) fn preflight_atlas(
        &self, sprite_pixel_bytes: usize, layers: usize, sprite_size: i32,
    ) -> Result<usize, String> {
        let handle = self.check_owner()?;
        let mut packed_bytes = 0usize;
        let ok = unsafe {
            pavo_gles2_atlas_preflight(
                handle, sprite_pixel_bytes, layers, sprite_size, &mut packed_bytes,
            )
        };
        if ok == 1 { Ok(packed_bytes) } else { Err(self.native_error()) }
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

    pub(crate) fn initialize_border(
        &mut self, mips: &[u8], width: u32, height: u32, levels: u32,
    ) -> Result<(), String> {
        let handle = self.check_owner()?;
        if width == 0 || width != height || !width.is_power_of_two()
            || levels != width.trailing_zeros() + 1 {
            return Err("Forcefield mip chain requires every square power-of-two level".to_owned());
        }
        let expected = (0..levels).try_fold(0usize, |total, level| {
            let edge = (width >> level).max(1) as usize;
            edge.checked_mul(edge)?.checked_mul(4)?.checked_add(total)
        }).ok_or_else(|| "Forcefield mip-chain dimensions overflow".to_owned())?;
        if mips.len() != expected || expected > 16 * 1024 * 1024 {
            return Err("Forcefield mip chain has an invalid byte length or exceeds 16 MiB".to_owned());
        }
        let ok = unsafe { pavo_gles2_initialize_border(handle, mips.as_ptr(), mips.len(), width, height, levels) };
        if ok == 1 { Ok(()) } else { Err(self.native_error()) }
    }

    pub(crate) fn prepare_border(&mut self, vertices: &[[f32; 5]; 16], rebuilt: bool) -> Result<(), String> {
        let handle = self.check_owner()?;
        let ok = unsafe { pavo_gles2_prepare_border(handle, vertices.as_ptr().cast::<f32>(), i32::from(rebuilt)) };
        if ok == 1 { Ok(()) } else { Err(self.native_error()) }
    }

    pub(crate) fn draw_border(
        &mut self, mvp: &[f32; 16], color: [f32; 4], model_offset: [f32; 3],
        texture_offset: f32, sides: &[u32],
    ) -> Result<(), String> {
        let handle = self.check_owner()?;
        let transforms = Gles2BorderTransforms { color, model_offset, texture_offset };
        let ok = unsafe { pavo_gles2_draw_border(handle, mvp.as_ptr(), &transforms, sides.as_ptr(), sides.len()) };
        if ok == 1 { Ok(()) } else { Err(self.native_error()) }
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

    pub(crate) fn set_lod_cutout(&mut self, columns: &[(i32, i32)]) -> Result<(), String> {
        let handle = self.check_owner()?;
        let mut packed = Vec::with_capacity(columns.len().checked_mul(2).ok_or_else(|| "LOD cutout pair count overflow".to_owned())?);
        for &(x, z) in columns { packed.extend_from_slice(&[x, z]); }
        let ok = unsafe { pavo_gles2_set_lod_cutout(handle, packed.as_ptr(), columns.len()) };
        if ok == 1 { Ok(()) } else { Err(self.native_error()) }
    }

    pub(crate) fn set_section_lod_retiring(&mut self, key: [i32; 3], retiring: bool) -> Result<(), String> {
        let handle = self.check_owner()?;
        let ok = unsafe { pavo_gles2_set_section_lod_retiring(handle, key.as_ptr(), i32::from(retiring)) };
        if ok == 1 { Ok(()) } else { Err(self.native_error()) }
    }

    pub(crate) fn remove_section(&mut self, key: [i32; 3]) -> Result<(), String> {
        let handle = self.check_owner()?;
        unsafe { pavo_gles2_remove_section(handle, key.as_ptr()) };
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

    pub(crate) fn set_colored_lights(&mut self, lights: &[[[f32; 4]; 2]]) -> Result<(), String> {
        let handle = self.check_owner()?;
        let records = if lights.is_empty() { std::ptr::null() } else { lights.as_ptr().cast::<f32>() };
        let ok = unsafe { pavo_gles2_set_colored_lights(handle, records, lights.len()) };
        if ok == 1 { Ok(()) } else { Err(self.native_error()) }
    }

    pub(crate) fn set_dynamic_lights(&mut self, lights: &[[f32; 4]]) -> Result<(), String> {
        let handle = self.check_owner()?;
        let records = if lights.is_empty() { std::ptr::null() } else { lights.as_ptr().cast::<f32>() };
        let ok = unsafe { pavo_gles2_set_dynamic_lights(handle, records, lights.len()) };
        if ok == 1 { Ok(()) } else { Err(self.native_error()) }
    }

    pub(crate) fn set_frame_shader_state(
        &mut self, game_clock: f32, shader_game_time: f32, end_portal_sprites: &[f32; 8],
    ) -> Result<(), String> {
        let handle = self.check_owner()?;
        let ok = unsafe {
            pavo_gles2_set_frame_shader_state(
                handle, game_clock, shader_game_time, end_portal_sprites.as_ptr(),
            )
        };
        if ok == 1 { Ok(()) } else { Err(self.native_error()) }
    }

    /// Query the live GLES2 fragment-precision capability for normalized atlas
    /// sampling. EndPortal shares this gate because its field-61 rects are UVs.
    pub(crate) fn supports_energy_swirl(
        &self, atlas_width: u32, atlas_height: u32,
    ) -> Result<bool, String> {
        let handle = self.check_owner()?;
        let width = i32::try_from(atlas_width)
            .map_err(|_| "Energy-swirl atlas width exceeds the native GLES2 range".to_owned())?;
        let height = i32::try_from(atlas_height)
            .map_err(|_| "Energy-swirl atlas height exceeds the native GLES2 range".to_owned())?;
        let supported = unsafe { pavo_gles2_supports_energy_swirl(handle, width, height) };
        Ok(supported == 1)
    }

    pub(crate) fn set_emissive_layers(&mut self, layers: &[[u32; 4]]) -> Result<(), String> {
        let handle = self.check_owner()?;
        let records = if layers.is_empty() { std::ptr::null() } else { layers.as_ptr().cast::<u32>() };
        let ok = unsafe { pavo_gles2_set_emissive_layers(handle, records, layers.len()) };
        if ok == 1 { Ok(()) } else { Err(self.native_error()) }
    }

    pub(crate) fn ensure_sky_initialized(&mut self) -> Result<(), String> {
        let handle = self.check_owner()?;
        let ok = unsafe { pavo_gles2_initialize_sky_background(handle) };
        if ok == 1 { Ok(()) } else { Err(self.native_error()) }
    }
    pub(crate) fn draw_sky_background(
        &mut self, inverse_view: &[f32; 16], aspect: f32, tan_half_fov: f32,
        fog_color: &[f32; 4], sky_color: &[f32; 3], sunrise: &[f32; 4],
        fan: &[[f32; 4]; 32], sky_fog_end: f32, cloud_fog_end: f32, dark_disc: bool,
    ) -> Result<(), String> {
        let handle = self.check_owner()?;
        let ok = unsafe { pavo_gles2_draw_sky_background(handle, inverse_view.as_ptr(), aspect,
            tan_half_fov, fog_color.as_ptr(), sky_color.as_ptr(), sunrise.as_ptr(),
            fan.as_ptr().cast(), sky_fog_end, cloud_fog_end, i32::from(dark_disc)) };
        if ok == 1 { Ok(()) } else { Err(self.native_error()) }
    }
    pub(crate) fn ensure_title_panorama_initialized(&mut self) -> Result<(), String> {
        let handle = self.check_owner()?;
        let ok = unsafe { pavo_gles2_initialize_title_panorama(handle) };
        if ok == 1 { Ok(()) } else { Err(self.native_error()) }
    }

    pub(crate) fn set_title_panorama(&mut self, size: u32, rgba: &[u8]) -> Result<(), String> {
        let handle = self.check_owner()?;
        let ok = unsafe {
            pavo_gles2_set_title_panorama(handle, size, rgba.as_ptr(), rgba.len())
        };
        if ok == 1 { Ok(()) } else { Err(self.native_error()) }
    }

    pub(crate) fn draw_title_panorama(&mut self, view_proj: &[f32; 16]) -> Result<(), String> {
        let handle = self.check_owner()?;
        let ok = unsafe { pavo_gles2_draw_title_panorama(handle, view_proj.as_ptr()) };
        if ok == 1 { Ok(()) } else { Err(self.native_error()) }
    }

    pub(crate) fn draw_sections(
        &mut self, mvp: &[f32; 16], camera: &[f64; 3],
        fog_color: &[f32; 4], fog_range: &[f32; 4], max_section_distance: f32,
        chunk_fade_ms: u64, world_min_y: i32,
        visible_keys: &[[i32; 3]], apply_visibility: bool,
        draw_solid: bool, draw_translucent: bool,
    ) -> Result<(), String> {
        let handle = self.check_owner()?;
        let visible_keys_ptr = if visible_keys.is_empty() { std::ptr::null() } else { visible_keys.as_ptr() };
        let ok = unsafe {
            pavo_gles2_draw_sections(
                handle, mvp.as_ptr(), camera.as_ptr(), fog_color.as_ptr(),
                fog_range.as_ptr(), max_section_distance, chunk_fade_ms, world_min_y,
                visible_keys_ptr, visible_keys.len(), i32::from(apply_visibility),
                i32::from(draw_solid),
                i32::from(draw_translucent),
            )
        };
        if ok == 1 { Ok(()) } else { Err(self.native_error()) }
    }

    pub(crate) fn ensure_lines_initialized(&mut self, line_capacity: usize) -> Result<(), String> {
        let handle = self.check_owner()?;
        let ok = unsafe { pavo_gles2_initialize_lines(handle) };
        if ok != 1 { return Err(self.native_error()); }
        let ok = unsafe { pavo_gles2_reserve_lines(handle, line_capacity) };
        if ok == 1 { Ok(()) } else { Err(self.native_error()) }
    }

    pub(crate) fn draw_lines(
        &mut self, lines: &[[f32; 8]], mvp: &[f32; 16], fog_color: &[f32; 4],
        fog_range: &[f32; 4], framebuffer_width: f32, framebuffer_height: f32,
        layer_scale: f32, outline: bool, depth_test: bool, depth_write: bool,
        fog_enabled: bool,
    ) -> Result<(), String> {
        if lines.is_empty() { return Ok(()); }
        let handle = self.check_owner()?;
        let ok = unsafe {
            pavo_gles2_draw_lines(
                handle, lines.as_ptr().cast(), lines.len(), mvp.as_ptr(),
                fog_color.as_ptr(), fog_range.as_ptr(), framebuffer_width,
                framebuffer_height, layer_scale, i32::from(outline),
                i32::from(depth_test), i32::from(depth_write), i32::from(fog_enabled),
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

    pub(crate) fn prepare_entity_outline(
        &mut self,
        vertices: &[Gles2EntityVertex],
        drawable_size: [u32; 2],
        entity_mvp: &[f32; 16],
    ) -> Result<(), String> {
        let handle = self.check_owner()?;
        let drawable_width = i32::try_from(drawable_size[0])
            .map_err(|_| "GLES2 entity-outline drawable width exceeds the native i32 range".to_owned())?;
        let drawable_height = i32::try_from(drawable_size[1])
            .map_err(|_| "GLES2 entity-outline drawable height exceeds the native i32 range".to_owned())?;
        let vertices_ptr = if vertices.is_empty() { std::ptr::null() } else { vertices.as_ptr() };
        let ok = unsafe {
            pavo_gles2_prepare_entity_outline(
                handle, vertices_ptr, vertices.len(), drawable_width, drawable_height,
                entity_mvp.as_ptr(),
            )
        };
        if ok == 1 { Ok(()) } else { Err(self.native_error()) }
    }

    pub(crate) fn draw_entity_outline(&mut self, mvp: &[f32; 16]) -> Result<(), String> {
        let handle = self.check_owner()?;
        let ok = unsafe { pavo_gles2_draw_entity_outline(handle, mvp.as_ptr()) };
        if ok == 1 { Ok(()) } else { Err(self.native_error()) }
    }

    pub(crate) fn draw_celestial_batch(
        &mut self, vertices: &[Gles2EntityVertex], mvp: &[f32; 16],
        camera: &[f32; 3], nether_lighting: bool,
    ) -> Result<(), String> {
        let handle = self.check_owner()?;
        let ok = unsafe {
            pavo_gles2_draw_celestial_batch(
                handle, vertices.as_ptr(), vertices.len(), mvp.as_ptr(),
                camera.as_ptr(), i32::from(nether_lighting),
            )
        };
        if ok == 1 { Ok(()) } else { Err(self.native_error()) }
    }

    pub(crate) fn draw_crumbling_batch(
        &mut self, vertices: &[Gles2EntityVertex], mvp: &[f32; 16],
        camera: &[f32; 3], fog_color: &[f32; 4], fog_range: &[f32; 4],
        sprite_size: &[f32; 2], translucent: bool,
    ) -> Result<(), String> {
        let handle = self.check_owner()?;
        let ok = unsafe {
            pavo_gles2_draw_crumbling_batch(
                handle, vertices.as_ptr(), vertices.len(), mvp.as_ptr(), camera.as_ptr(),
                fog_color.as_ptr(), fog_range.as_ptr(), sprite_size.as_ptr(), i32::from(translucent),
            )
        };
        if ok == 1 { Ok(()) } else { Err(self.native_error()) }
    }

    pub(crate) fn prepare_crumbling_atlas(
        &mut self, vertices: &[Gles2EntityVertex], sprite_size: &[f32; 2],
    ) -> Result<(), String> {
        let handle = self.check_owner()?;
        let ok = unsafe {
            pavo_gles2_prepare_crumbling_atlas(handle, vertices.as_ptr(), vertices.len(), sprite_size.as_ptr())
        };
        if ok == 1 { Ok(()) } else { Err(self.native_error()) }
    }

    pub(crate) fn clear_depth_for_hand(&mut self) -> Result<(), String> {
        let handle = self.check_owner()?;
        let ok = unsafe { pavo_gles2_clear_depth_for_hand(handle) };
        if ok == 1 { Ok(()) } else { Err(self.native_error()) }
    }

    pub(crate) fn prepare_weather(&mut self, vertices: &[Gles2WeatherVertex]) -> Result<(), String> {
        let handle = self.check_owner()?;
        let ok = unsafe { pavo_gles2_prepare_weather(handle, vertices.as_ptr(), vertices.len()) };
        if ok == 1 { Ok(()) } else { Err(self.native_error()) }
    }

    pub(crate) fn draw_weather(
        &mut self, mvp: &[f32; 16], fog_color: &[f32; 4], fog_range: &[f32; 4],
    ) -> Result<(), String> {
        let handle = self.check_owner()?;
        let ok = unsafe { pavo_gles2_draw_weather(handle, mvp.as_ptr(), fog_color.as_ptr(), fog_range.as_ptr()) };
        if ok == 1 { Ok(()) } else { Err(self.native_error()) }
    }

    pub(crate) fn prepare_clouds(&mut self, vertices: &[Gles2CloudVertex]) -> Result<(), String> {
        let handle = self.check_owner()?;
        let ok = unsafe { pavo_gles2_prepare_clouds(handle, vertices.as_ptr(), vertices.len()) };
        if ok == 1 { Ok(()) } else { Err(self.native_error()) }
    }

    pub(crate) fn draw_clouds(
        &mut self, mvp: &[f32; 16], offset: &[f32; 4], colors: &[[f32; 4]; 4],
        white_uv: &[f32; 2], cloud_fog_end: f32,
    ) -> Result<(), String> {
        let handle = self.check_owner()?;
        let ok = unsafe {
            pavo_gles2_draw_clouds(
                handle, mvp.as_ptr(), offset.as_ptr(), colors.as_ptr().cast::<f32>(),
                white_uv.as_ptr(), cloud_fog_end,
            )
        };
        if ok == 1 { Ok(()) } else { Err(self.native_error()) }
    }

    pub(crate) fn prepare_stars(&mut self, vertices: &[[f32; 3]]) -> Result<(), String> {
        let handle = self.check_owner()?;
        let ok = unsafe { pavo_gles2_prepare_stars(handle, vertices.as_ptr().cast(), vertices.len()) };
        if ok == 1 { Ok(()) } else { Err(self.native_error()) }
    }

    pub(crate) fn draw_stars(&mut self, matrix: &[f32; 16], brightness: f32) -> Result<(), String> {
        let handle = self.check_owner()?;
        let ok = unsafe { pavo_gles2_draw_stars(handle, matrix.as_ptr(), brightness) };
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

    /// Apply glyph and animated-sprite patches before world passes sample the shared HudAtlas.
    /// A failed upload leaves the caller's committed animation state unchanged.
    pub(crate) fn upload_hud_patches(
        &mut self,
        frame: &horizon_client_render::gles2_hud::Gles2HudFrame<'_>,
    ) -> Result<(), String> {
        if frame.patches.is_empty() { return Ok(()); }
        let handle = self.check_owner()?;
        let ok = unsafe {
            pavo_gles2_upload_hud_patches(handle, frame.patches.as_ptr(), frame.patches.len())
        };
        if ok == 1 {
            Ok(())
        } else {
            let error = self.native_error();
            unsafe { pavo_gles2_hud_release(handle) };
            self.hud_initialized = false;
            Err(error)
        }
    }

    pub(crate) fn draw_screen_quads(
        &mut self,
        quads: &[horizon_client_render::gles2_frame_v1::ScreenQuadV1],
        framebuffer_size: [u32; 2],
    ) -> Result<(), String> {
        if quads.is_empty() { return Ok(()); }
        let handle = self.check_owner()?;
        let ok = unsafe {
            pavo_gles2_draw_screen_quads(
                handle, quads.as_ptr(), quads.len(),
                framebuffer_size[0] as i32, framebuffer_size[1] as i32,
            )
        };
        if ok == 1 { Ok(()) } else { Err(self.native_error()) }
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
        if ok == 1 {
            Ok(())
        } else {
            let error = self.native_error();
            unsafe { pavo_gles2_hud_release(handle) };
            self.hud_initialized = false;
            Err(error)
        }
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
