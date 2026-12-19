#!/usr/bin/env python3
"""Install the Frame v1 screen-quad consumer and its GLES2 draw dispatch."""
import argparse
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("source", type=Path)
root = parser.parse_args().source.resolve()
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

'''
native_source = once(
    native_source,
    "pub(crate) fn decode_frame_v1_f64x6_records(\n",
    decoder + "pub(crate) fn decode_frame_v1_f64x6_records(\n",
    "Frame v1 screen quad decoder",
)

ffi_decl = r'''    fn pavo_gles2_draw_screen_quads(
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
native_source = once(
    native_source,
    "    pub(crate) fn draw_hud(\n",
    backend_method + "    pub(crate) fn draw_hud(\n",
    "Frame v1 screen backend draw method",
)

# Admit only the now-implemented field-56 pass. Post chains and menu blur stay
# fail-closed because they need independent render targets and shader stages.
gate_old = '''        } else if !frame.screen.is_empty() || !frame.post_effects.effects.is_empty()
            || frame.menu_blur.is_some()
        {
            Some("screen effects, post-processing, or menu blur")
'''
gate_new = '''        } else if !frame.post_effects.effects.is_empty() || frame.menu_blur.is_some() {
            Some("post-processing or menu blur")
'''
runtime_source = once(runtime_source, gate_old, gate_new, "Frame v1 unsupported-pass gate")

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
    "self.renderer.draw_screen_quads(&frame_screen_quads, framebuffer_size)?;",
    "Some(\"post-processing or menu blur\")",
):
    if marker not in native_source + runtime_source:
        raise SystemExit("Frame v1 screen pass postcondition missing: " + marker)
if "!frame.screen.is_empty()" in runtime_source:
    raise SystemExit("Frame v1 field 56 is still rejected by the GLES2 pass gate")

runtime.write_text(runtime_source, encoding="utf-8")
native.write_text(native_source, encoding="utf-8")
print("Installed the Frame v1 field-56 decoder and clip-space GLES2 screen pass between hand and crosshair.")
