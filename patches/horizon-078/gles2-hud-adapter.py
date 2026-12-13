#!/usr/bin/env python3
"""Install the safe CPU-side GLES2 adapter into the pinned Horizon 0.7.8 tree."""
import argparse
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("source", type=Path)
root = parser.parse_args().source.resolve()
lib = root / "crates/horizon-client-render/src/lib.rs"
adapter = root / "crates/horizon-client-render/src/gles2_hud.rs"

module = "pub mod gles2_hud;\n"
source = lib.read_text(encoding="utf-8")
if source.count(module) == 0:
    anchor = "pub mod gfx;\n"
    if source.count(anchor) != 1:
        raise SystemExit("Could not uniquely locate horizon-client-render module list")
    lib.write_text(source.replace(anchor, anchor + module), encoding="utf-8")
elif source.count(module) != 1:
    raise SystemExit("Unexpected duplicate gles2_hud module declaration")

adapter_source = r'''//! Safe CPU adapter from Horizon's native HUD batch to a GLES2-friendly vertex stream.
//!
//! This module deliberately contains no OpenGL calls and no unsafe code. It preserves
//! draw order, blend/depth runs and glyph patches so a separate GLES2 backend can consume
//! the exact frame data without depending on wgpu types.
use crate::{
    hud::{Blend, EndPortalFill, HudAtlas, HudBatch},
};

/// GLES2 vertex layout: position/UV/depth are floats and color is normalized RGBA bytes.
/// The text flag is a float because GLES2 has no integer vertex attributes.
#[repr(C)]
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Gles2HudVertex {
    pub position: [f32; 2],
    pub uv: [f32; 2],
    pub color: [u8; 4],
    pub depth: f32,
    pub glint_uv: [f32; 2],
    pub text: f32,
}

#[repr(C)]
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Gles2DrawRun {
    pub first_vertex: u32,
    pub vertex_count: u32,
    /// 0=alpha, 1=invert, 2=additive, 3=depth, 4=vignette, 5=end portal.
    pub blend: u32,
    pub scissor_top_left: [u32; 4],
}

#[repr(C)]
#[derive(Clone, Copy, Debug)]
pub struct Gles2HudPatch {
    pub x: u32,
    pub y: u32,
    pub width: u32,
    pub height: u32,
    pub rgba: *const u8,
}

pub struct Gles2HudFrame<'a> {
    pub width: f32,
    pub height: f32,
    pub scale: f32,
    pub glint_alpha: f32,
    pub game_time: f32,
    pub blur_at: u32,
    /// True when the active resource pack supplies a custom core/text shader
    /// that the current native HUD pipeline cannot execute.
    pub has_custom_text_shader: bool,
    pub end_portal: EndPortalFill,
    pub atlas_width: u32,
    pub atlas_height: u32,
    pub atlas_rgba: &'a [u8],
    pub glint_width: u32,
    pub glint_height: u32,
    pub glint_rgba: &'a [u8],
    pub glint_armor_width: u32,
    pub glint_armor_height: u32,
    pub glint_armor_rgba: &'a [u8],
    pub vertices: Vec<Gles2HudVertex>,
    pub runs: Vec<Gles2DrawRun>,
    /// Exact explicit HudBatch::blends entries serialized into Frame v1.
    pub wire_blends: Vec<Gles2DrawRun>,
    pub patches: Vec<Gles2HudPatch>,
    /// New animation states are committed only after native atlas patch upload succeeds.
    pub animation_states: Vec<(usize, (usize, usize, u32))>,
    /// Owns the pixel buffers referenced by animated entries in patches.
    _animation_pixels: Vec<(crate::hud::Rect, Vec<u8>)>,
}

fn convert_blend(mode: Blend, range: std::ops::Range<u32>) -> Gles2DrawRun {
    let (blend, scissor_top_left) = match mode {
        Blend::Alpha => (0, [0; 4]),
        Blend::Invert => (1, [0; 4]),
        Blend::Additive => (2, [0; 4]),
        Blend::Depth(clip) => (3, clip),
        Blend::Vignette => (4, [0; 4]),
        Blend::EndPortal => (5, [0; 4]),
    };
    Gles2DrawRun {
        first_vertex: range.start,
        vertex_count: range.end - range.start,
        blend,
        scissor_top_left,
    }
}

/// Convert one Horizon HUD frame without changing vertex order or run boundaries.
/// Packed color is AABBGGRR; little-endian bytes are the RGBA attribute GLES2 expects.
fn blend_animation_pixels(current: &mut [u8], next: &[u8], millis: u32) {
    assert_eq!(current.len(), next.len(), "animated sprite frames must have matching dimensions");
    assert!(millis <= 1000, "sprite interpolation must be in thousandths");
    for (a, &b) in current.iter_mut().zip(next) {
        *a = ((u32::from(*a) * (1000 - millis) + u32::from(b) * millis + 500) / 1000)
            as u8;
    }
}

/// Convert one Horizon HUD frame without changing vertex order or run boundaries.
/// Packed color is AABBGGRR; little-endian bytes are the RGBA attribute GLES2 expects.
pub fn prepare<'a>(batch: &'a HudBatch, atlas: &'a HudAtlas) -> Gles2HudFrame<'a> {
    prepare_animated(batch, atlas, 0, &[])
}

/// Convert a HUD frame and stage only animated atlas rectangles whose frame state changed.
/// The caller commits animation_states only after native GL patch upload succeeds.
pub fn prepare_animated<'a>(
    batch: &'a HudBatch,
    atlas: &'a HudAtlas,
    tick: u64,
    previous: &[(usize, usize, u32)],
) -> Gles2HudFrame<'a> {
    let vertices = batch
        .vertices
        .iter()
        .map(|vertex| Gles2HudVertex {
            position: vertex.pos,
            uv: vertex.uv,
            color: vertex.color.to_le_bytes(),
            depth: vertex.depth,
            glint_uv: vertex.glint_uv,
            text: if vertex.text == 0 { 0.0 } else { 1.0 },
        })
        .collect();

    let runs = batch
        .runs()
        .into_iter()
        .map(|(range, mode)| convert_blend(mode, range))
        .collect();
    let wire_blends = batch.blends.iter()
        .map(|(range, mode)| convert_blend(*mode, range.clone()))
        .collect();

    let mut animation_pixels = Vec::with_capacity(atlas.sprite_animations.len());
    let mut animation_states = Vec::with_capacity(atlas.sprite_animations.len());
    for (index, (rect, animation)) in atlas.sprite_animations.iter().enumerate() {
        let blend = animation.blend(tick);
        let state = (blend.frame, blend.next, blend.millis);
        if previous.get(index).copied() == Some(state) {
            continue;
        }
        let (width, height) = rect.texels((atlas.width, atlas.height));
        let mut pixels = animation.resized_pixels(blend.frame, width, height);
        if blend.millis != 0 {
            let next = animation.resized_pixels(blend.next, width, height);
            // Reuse the current-frame allocation as the interpolated output.
            // This avoids the third full sprite-sized Vec allocated by collect().
            blend_animation_pixels(&mut pixels, &next, blend.millis);
        }
        animation_states.push((index, state));
        animation_pixels.push((*rect, pixels));
    }

    let mut patches: Vec<_> = batch.patches.iter().map(|patch| Gles2HudPatch {
        x: patch.x,
        y: patch.y,
        width: patch.width,
        height: patch.height,
        rgba: patch.rgba.as_ptr(),
    }).collect();
    patches.extend(animation_pixels.iter().map(|(rect, pixels)| {
        let (width, height) = rect.texels((atlas.width, atlas.height));
        Gles2HudPatch {
            x: (rect.u0 * atlas.width as f32).round() as u32,
            y: (rect.v0 * atlas.height as f32).round() as u32,
            width,
            height,
            rgba: pixels.as_ptr(),
        }
    }));

    Gles2HudFrame {
        width: batch.width,
        height: batch.height,
        scale: batch.scale,
        glint_alpha: batch.glint_alpha,
        game_time: batch.game_time,
        blur_at: batch.blur_at,
        has_custom_text_shader: atlas.text_shader.is_some(),
        end_portal: batch.end_portal,
        atlas_width: atlas.width,
        atlas_height: atlas.height,
        atlas_rgba: &atlas.pixels,
        glint_width: atlas.glint.1,
        glint_height: atlas.glint.2,
        glint_rgba: &atlas.glint.0,
        glint_armor_width: atlas.glint_armor.1,
        glint_armor_height: atlas.glint_armor.2,
        glint_armor_rgba: &atlas.glint_armor.0,
        vertices,
        runs,
        wire_blends,
        patches,
        animation_states,
        _animation_pixels: animation_pixels,
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::hud::{rgba, HudAtlas, HudVertex};

    fn vertex(color: u32) -> HudVertex {
        HudVertex {
            pos: [12.0, 24.0],
            uv: [0.25, 0.75],
            color,
            depth: 0.5,
            glint_uv: [0.125, 0.875],
            text: 1,
        }
    }

    #[test]
    fn converts_hud_vertex_to_gles2_attribute_layout() {
        let mut batch = HudBatch::new([1280, 720]);
        batch.vertices.push(vertex(rgba(0x11, 0x22, 0x33, 0x44)));
        let atlas = HudAtlas::boot();
        let frame = prepare(&batch, &atlas);
        assert_eq!(frame.vertices.len(), 1);
        assert_eq!([frame.atlas_width, frame.atlas_height], [1024, 1024]);
        assert_eq!(frame.atlas_rgba.len(), 1024 * 1024 * 4);
        assert!(frame.glint_width > 0 && frame.glint_height > 0);
        assert!(frame.glint_armor_width > 0 && frame.glint_armor_height > 0);
        assert_eq!(frame.glint_rgba.len(), (frame.glint_width * frame.glint_height * 4) as usize);
        assert_eq!(frame.glint_armor_rgba.len(), (frame.glint_armor_width * frame.glint_armor_height * 4) as usize);
        assert_ne!(frame.glint_rgba.as_ptr(), frame.glint_armor_rgba.as_ptr());
        assert_eq!(frame.vertices[0].position, [12.0, 24.0]);
        assert_eq!(frame.vertices[0].uv, [0.25, 0.75]);
        assert_eq!(frame.vertices[0].color, [0x11, 0x22, 0x33, 0x44]);
        assert_eq!(frame.vertices[0].depth, 0.5);
        assert_eq!(frame.vertices[0].glint_uv, [0.125, 0.875]);
        assert_eq!(frame.vertices[0].text, 1.0);
        assert_eq!(frame.has_custom_text_shader, atlas.text_shader.is_some());
    }

    #[test]
    fn interpolates_sprite_pixels_with_the_same_thousandth_rounding_as_wgpu() {
        let mut half = vec![0, 100, 255, 20];
        blend_animation_pixels(&mut half, &[255, 0, 0, 220], 500);
        assert_eq!(half, vec![128, 50, 128, 120]);

        let mut start = vec![10, 20];
        blend_animation_pixels(&mut start, &[200, 220], 0);
        assert_eq!(start, vec![10, 20]);

        let mut end = vec![10, 20];
        blend_animation_pixels(&mut end, &[200, 220], 1000);
        assert_eq!(end, vec![200, 220]);
    }

    #[test]
    fn preserves_alpha_default_runs_and_additive_ranges() {
        let mut batch = HudBatch::new([1280, 720]);
        batch.vertices.push(vertex(u32::MAX));
        batch.vertices.push(vertex(u32::MAX));
        batch.blend_since(1, Blend::Additive);
        let atlas = HudAtlas::boot();
        let frame = prepare(&batch, &atlas);
        assert_eq!(frame.runs.len(), 2);
        assert_eq!(frame.runs[0], Gles2DrawRun {
            first_vertex: 0,
            vertex_count: 1,
            blend: 0,
            scissor_top_left: [0; 4],
        });
        assert_eq!(frame.runs[1], Gles2DrawRun {
            first_vertex: 1,
            vertex_count: 1,
            blend: 2,
            scissor_top_left: [0; 4],
        });
        assert_eq!(frame.wire_blends.len(), 1);
        assert_eq!(frame.wire_blends[0].blend, 2);
    }

    #[test]
    fn maps_every_horizon_blend_variant_without_dropping_it() {
        assert_eq!(convert_blend(Blend::Alpha, 0..6), Gles2DrawRun { first_vertex: 0, vertex_count: 6, blend: 0, scissor_top_left: [0; 4] });
        assert_eq!(convert_blend(Blend::Invert, 0..6).blend, 1);
        assert_eq!(convert_blend(Blend::Additive, 0..6).blend, 2);
        assert_eq!(convert_blend(Blend::Depth([1, 2, 3, 4]), 0..6), Gles2DrawRun { first_vertex: 0, vertex_count: 6, blend: 3, scissor_top_left: [1, 2, 3, 4] });
        assert_eq!(convert_blend(Blend::Vignette, 0..6).blend, 4);
        assert_eq!(convert_blend(Blend::EndPortal, 0..6).blend, 5);
    }

    #[test]
    fn preserves_depth_scissor_coordinates() {
        let mut batch = HudBatch::new([1280, 720]);
        batch.vertices.push(vertex(u32::MAX));
        batch.depth_since(0, [10.0, 20.0, 30.0, 40.0]);
        let atlas = HudAtlas::boot();
        let frame = prepare(&batch, &atlas);
        assert_eq!(frame.runs.len(), 1);
        assert_eq!(
            frame.runs[0],
            Gles2DrawRun {
                first_vertex: 0,
                vertex_count: 1,
                blend: 3,
                scissor_top_left: [
                    (10.0 * batch.scale) as u32,
                    (20.0 * batch.scale) as u32,
                    (20.0 * batch.scale) as u32,
                    (20.0 * batch.scale) as u32,
                ],
            }
        );
    }
}
'''
if adapter.exists():
    existing = adapter.read_text(encoding="utf-8")
    if existing != adapter_source:
        raise SystemExit("gles2_hud.rs already exists with different content; refusing to overwrite")
else:
    adapter.write_text(adapter_source, encoding="utf-8")
print("Installed horizon-client-render::gles2_hud safe CPU adapter and unit tests.")
