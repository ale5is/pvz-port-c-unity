#!/usr/bin/env python3
"""Install the Frame v1 screen-quad consumer and its GLES2 draw dispatch."""
import argparse
import json
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("source", type=Path)
root = parser.parse_args().source.resolve()
repo_root = Path(__file__).resolve().parents[2]
schema = json.loads((repo_root / "patches/horizon-078/android5-frame-v1-wire-schema.json").read_text(encoding="utf-8"))
screen_field = next((field for field in schema.get("fields", []) if field.get("id") == 56), None)
max_screen_quads = screen_field.get("max_count") if screen_field else None
if not isinstance(max_screen_quads, int) or max_screen_quads <= 0:
    raise SystemExit("Frame v1 field 56 must define a positive max_count")
native = root / "crates/horizon-android/gles2_native.rs"
runtime = root / "crates/horizon-client/src/android/gles2_egl.rs"
if not native.is_file() or not runtime.is_file():
    raise SystemExit("The generated native backend and GLES2 Game Runtime must exist before the screen pass")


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

decoder = r'''/// Decode Frame v1 field 56 into owned, ABI-identical screen quads.
/// The FrameArena remains borrowed only while the bytes are copied and checked.
pub(crate) fn decode_frame_v1_screen_quads(
    field: &NativeFrameFieldViewV1,
) -> Result<Vec<horizon_client_render::gles2_frame_v1::ScreenQuadV1>, String> {
    if field.element_count > __MAX_SCREEN_QUADS__ {
        return Err("Frame v1 screen quad count exceeds the GLES2 per-frame limit of __MAX_SCREEN_QUADS__".to_owned());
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
'''
decoder = decoder.replace("__MAX_SCREEN_QUADS__", str(max_screen_quads))

decoder_tests = r'''#[cfg(test)]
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
'''

decoder_signature = "pub(crate) fn decode_frame_v1_screen_quads(\n"
decoder_count = native_source.count(decoder_signature)
if decoder_count == 0:
    native_source = once(
        native_source,
        "pub(crate) fn decode_frame_v1_f64x6_records(\n",
        decoder + "pub(crate) fn decode_frame_v1_f64x6_records(\n",
        "Frame v1 screen quad decoder",
    )
elif decoder_count != 1:
    raise SystemExit(f"Frame v1 screen quad decoder: expected zero or one definition, found {decoder_count}")

decoder_tests_marker = "mod frame_v1_screen_quad_decoder_tests {"
decoder_tests_count = native_source.count(decoder_tests_marker)
if decoder_tests_count == 0:
    native_source = once(
        native_source,
        "pub(crate) fn decode_frame_v1_f64x6_records(\n",
        decoder_tests + "pub(crate) fn decode_frame_v1_f64x6_records(\n",
        "Frame v1 screen quad decoder tests",
    )
elif decoder_tests_count != 1:
    raise SystemExit(f"Frame v1 screen quad decoder tests: expected zero or one module, found {decoder_tests_count}")

if native_source.count(decoder_signature) != 1 or native_source.count(decoder_tests_marker) != 1:
    raise SystemExit("Frame v1 screen decoder and test module must each be installed exactly once")

ffi_decl = r'''    fn pavo_gles2_supports_screen_quads(
        handle: *mut c_void, atlas_width: i32, atlas_height: i32,
    ) -> i32;
    fn pavo_gles2_draw_screen_quads(
        handle: *mut c_void,
        quads: *const horizon_client_render::gles2_frame_v1::ScreenQuadV1,
        quad_count: usize,
        framebuffer_width: i32,
        framebuffer_height: i32,
    ) -> i32;
'''
native_source = once(
    native_source,
    "    fn pavo_gles2_draw_hud(\n",
    ffi_decl + "    fn pavo_gles2_draw_hud(\n",
    "Frame v1 screen FFI declaration",
)

backend_method = r'''    pub(crate) fn draw_screen_quads(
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

'''
support_method = r'''    pub(crate) fn ensure_screen_quads_supported(
        &mut self, atlas_width: u32, atlas_height: u32,
    ) -> Result<(), String> {
        let handle = self.check_owner()?;
        let atlas_width = i32::try_from(atlas_width)
            .map_err(|_| "Screen-effects atlas width exceeds the GLES2 range".to_owned())?;
        let atlas_height = i32::try_from(atlas_height)
            .map_err(|_| "Screen-effects atlas height exceeds the GLES2 range".to_owned())?;
        let ok = unsafe { pavo_gles2_supports_screen_quads(handle, atlas_width, atlas_height) };
        if ok == 1 { Ok(()) } else { Err(self.native_error()) }
    }

'''
native_source = once(
    native_source,
    "    pub(crate) fn draw_hud(\n",
    support_method + backend_method + "    pub(crate) fn draw_hud(\n",
    "Frame v1 screen capability and draw backend methods",
)

# Admit only the now-implemented field-56 pass. Positive-radius menu blur and
# post chains stay fail-closed; Some(0.0) is only the Android stationary-overlay
# sentinel, and this backend deliberately does not cache menu backgrounds.
gate_old = '''        } else if !frame.screen.is_empty() || !frame.post_effects.effects.is_empty()
            || frame.menu_blur.is_some()
        {
            Some("screen effects, post-processing, or menu blur")
'''
gate_old_screen_pass = '''        } else if !frame.post_effects.effects.is_empty() || frame.menu_blur.is_some() {
            Some("post-processing or menu blur")
'''
gate_new = '''        } else if !frame.post_effects.effects.is_empty()
            || frame.menu_blur.is_some_and(|radius| radius > 0.0)
        {
            Some("post-processing or menu blur")
'''
if gate_new in runtime_source:
    if runtime_source.count(gate_new) != 1:
        raise SystemExit("Frame v1 unsupported-pass gate: duplicate installed block")
elif runtime_source.count(gate_old) == 1:
    runtime_source = runtime_source.replace(gate_old, gate_new, 1)
elif runtime_source.count(gate_old_screen_pass) == 1:
    runtime_source = runtime_source.replace(gate_old_screen_pass, gate_new, 1)
else:
    raise SystemExit("Frame v1 unsupported-pass gate: expected one original or prior screen-pass gate")

screen_decode = (
    "        let native_frame_fields = self.renderer.validate_frame_v1(packet.descriptor(), generation)?;\n"
    "        let frame_screen_quads = super::gles2_native::decode_frame_v1_screen_quads(native_frame_fields.field(56)?)?;\n"
)
runtime_source = once(
    runtime_source,
    "        let native_frame_fields = self.renderer.validate_frame_v1(packet.descriptor(), generation)?;\n",
    screen_decode,
    "Frame v1 field-56 decode",
)

screen_preflight = '''        // Check the mediump atlas-size fallback before any frame clear or world draw.
        if !frame_screen_quads.is_empty() {
            self.renderer.ensure_screen_quads_supported(
                frame_hud.atlas_width, frame_hud.atlas_height,
            )?;
        }
'''
runtime_source = once(
    runtime_source,
    "        self.renderer.ensure_hud_initialized(&frame_hud)?;\n",
    "        self.renderer.ensure_hud_initialized(&frame_hud)?;\n" + screen_preflight,
    "Frame v1 screen precision preflight",
)

screen_draw = '''        // gfx.rs Screen effects: preserve clip-space positions and sample the
        // same HudAtlas after the hand, before the debug crosshair and HUD.
        self.renderer.draw_screen_quads(&frame_screen_quads, framebuffer_size)?;
'''
runtime_source = once(
    runtime_source,
    "        // gfx.rs opens a separate depth-cleared, depth-disabled pass for the\n",
    screen_draw + "        // gfx.rs opens a separate depth-cleared, depth-disabled pass for the\n",
    "Frame v1 screen pass ordering",
)

for marker in (
    "decode_frame_v1_screen_quads(native_frame_fields.field(56)?)?;",
    "pavo_gles2_draw_screen_quads(",
    "pavo_gles2_supports_screen_quads(",
    "ensure_screen_quads_supported(",
    "if !frame_screen_quads.is_empty()",
    "self.renderer.draw_screen_quads(&frame_screen_quads, framebuffer_size)?;",
    "frame.menu_blur.is_some_and(|radius| radius > 0.0)",
    "Some(\"post-processing or menu blur\")",
):
    if marker not in native_source + runtime_source:
        raise SystemExit("Frame v1 screen pass postcondition missing: " + marker)
if "!frame.screen.is_empty()" in runtime_source:
    raise SystemExit("Frame v1 field 56 is still rejected by the GLES2 pass gate")

runtime.write_text(runtime_source, encoding="utf-8")
native.write_text(native_source, encoding="utf-8")
print("Installed the Frame v1 field-56 decoder and clip-space GLES2 screen pass between hand and crosshair.")
