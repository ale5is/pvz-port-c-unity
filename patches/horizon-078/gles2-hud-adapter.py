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
    /// Number of base glyph patches serialized in Frame v1, before animated patches.
    pub base_patch_count: usize,
    /// Full atlas animation table length used to size Runtime's committed state vector.
    pub animation_state_count: usize,
    /// New animation states are committed only after native atlas patch upload succeeds.
    pub animation_states: Vec<(usize, (usize, usize, u32))>,
    /// Owns the pixel buffers referenced by animated entries in patches.
    _animation_pixels: Vec<(crate::hud::Rect, Vec<u8>)>,
    /// Owns Frame v1-decoded glyph pixels referenced by base patch entries.
    _frame_v1_patches: Vec<crate::font::Patch>,
    /// Keeps the original animation buffers alive when a Frame v1 batch is rebound.
    _animation_source: Option<&'a Vec<(crate::hud::Rect, Vec<u8>)>>,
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
        base_patch_count: batch.patches.len(),
        animation_state_count: atlas.sprite_animations.len(),
        animation_states,
        _animation_pixels: animation_pixels,
        _frame_v1_patches: Vec::new(),
        _animation_source: None,
    }
}


/// Prepare only atlas textures and animated patches for a Frame v1 HUD transaction.
/// Geometry and base glyph pixels are decoded from field 35 and rebound later; this
/// avoids building a second full vertex/run/base-patch stream from the pre-serialized batch.
pub fn prepare_frame_v1_template<'a>(
    atlas: &'a HudAtlas,
    tick: u64,
    previous: &[(usize, usize, u32)],
    base_patch_count: usize,
) -> Result<Gles2HudFrame<'a>, String> {
    let mut animation_pixels = Vec::new();
    animation_pixels.try_reserve_exact(atlas.sprite_animations.len())
        .map_err(|_| "Not enough memory to stage HUD animation pixels".to_owned())?;
    let mut animation_states = Vec::new();
    animation_states.try_reserve_exact(atlas.sprite_animations.len())
        .map_err(|_| "Not enough memory to stage HUD animation states".to_owned())?;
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
            blend_animation_pixels(&mut pixels, &next, blend.millis);
        }
        animation_states.push((index, state));
        animation_pixels.push((*rect, pixels));
    }

    Ok(Gles2HudFrame {
        width: 0.0,
        height: 0.0,
        scale: 0.0,
        glint_alpha: 0.0,
        game_time: 0.0,
        blur_at: 0,
        has_custom_text_shader: atlas.text_shader.is_some(),
        end_portal: EndPortalFill { sprites: [[0.0; 4]; 2], game_time: 0.0 },
        atlas_width: atlas.width,
        atlas_height: atlas.height,
        atlas_rgba: &atlas.pixels,
        glint_width: atlas.glint.1,
        glint_height: atlas.glint.2,
        glint_rgba: &atlas.glint.0,
        glint_armor_width: atlas.glint_armor.1,
        glint_armor_height: atlas.glint_armor.2,
        glint_armor_rgba: &atlas.glint_armor.0,
        vertices: Vec::new(),
        runs: Vec::new(),
        wire_blends: Vec::new(),
        patches: Vec::new(),
        base_patch_count,
        animation_state_count: atlas.sprite_animations.len(),
        animation_states,
        _animation_pixels: animation_pixels,
        _frame_v1_patches: Vec::new(),
        _animation_source: None,
    })
}

/// Rebuild the submitted draw stream from the validated Frame v1 HUD payload.
/// The atlas remains borrowed from the prepared template; animated patch pixels
/// stay alive through _animation_source while decoded base glyphs are owned here.
pub fn rebind_frame_v1<'a, 'b>(
    batch: HudBatch,
    template: &'a Gles2HudFrame<'b>,
) -> Result<Gles2HudFrame<'a>, String>
where
    'b: 'a,
{
    let (width, height, scale) = (batch.width, batch.height, batch.scale);
    if !width.is_finite() || !height.is_finite() || !scale.is_finite()
        || width <= 0.0 || height <= 0.0 || scale <= 0.0
        || !batch.glint_alpha.is_finite() || !batch.game_time.is_finite()
        || !batch.end_portal.game_time.is_finite()
        || batch.end_portal.sprites.iter().flatten().any(|value| !value.is_finite())
    {
        return Err("Frame v1 HUD contains invalid dimensions or time values".to_owned());
    }

    let vertex_count = u32::try_from(batch.vertices.len())
        .map_err(|_| "Frame v1 HUD vertex count exceeds u32".to_owned())?;
    if batch.blur_at > vertex_count {
        return Err("Frame v1 HUD blur boundary exceeds the vertex stream".to_owned());
    }

    let mut runs = Vec::new();
    runs.try_reserve_exact(batch.blends.len().saturating_add(1))
        .map_err(|_| "Not enough memory to allocate Frame v1 HUD draw runs".to_owned())?;
    let mut wire_blends = Vec::new();
    wire_blends.try_reserve_exact(batch.blends.len())
        .map_err(|_| "Not enough memory to allocate Frame v1 HUD blend records".to_owned())?;
    let mut cursor = 0u32;
    for (range, mode) in &batch.blends {
        if range.start >= range.end || range.end > vertex_count || range.start < cursor {
            return Err("Frame v1 HUD blend ranges overlap or exceed the vertex stream".to_owned());
        }
        if range.start > cursor {
            runs.push(convert_blend(Blend::Alpha, cursor..range.start));
        }
        let run = convert_blend(*mode, range.clone());
        runs.push(run);
        wire_blends.push(run);
        cursor = range.end;
    }
    if cursor < vertex_count {
        runs.push(convert_blend(Blend::Alpha, cursor..vertex_count));
    }

    let mut vertices = Vec::new();
    vertices.try_reserve_exact(batch.vertices.len())
        .map_err(|_| "Not enough memory to allocate Frame v1 HUD vertices".to_owned())?;
    vertices.extend(batch.vertices.into_iter().map(|vertex| Gles2HudVertex {
        position: vertex.pos,
        uv: vertex.uv,
        color: vertex.color.to_le_bytes(),
        depth: vertex.depth,
        glint_uv: vertex.glint_uv,
        text: if vertex.text == 0 { 0.0 } else { 1.0 },
    }));

    let frame_v1_patches = batch.patches;
    if frame_v1_patches.len() != template.base_patch_count {
        return Err("Frame v1 HUD base patch count differs from the prepared atlas batch".to_owned());
    }
    let animated_count = template._animation_pixels.len();
    let total_patch_count = frame_v1_patches.len().checked_add(animated_count)
        .ok_or_else(|| "Frame v1 HUD patch count overflow".to_owned())?;
    let base_patch_count = frame_v1_patches.len();
    let mut patches = Vec::new();
    patches.try_reserve_exact(total_patch_count)
        .map_err(|_| "Not enough memory to allocate Frame v1 HUD patch references".to_owned())?;
    for patch in &frame_v1_patches {
        if patch.width == 0 || patch.height == 0 {
            return Err("Frame v1 HUD contains an empty glyph patch".to_owned());
        }
        let x_end = patch.x.checked_add(patch.width)
            .ok_or_else(|| "Frame v1 HUD glyph patch x extent overflow".to_owned())?;
        let y_end = patch.y.checked_add(patch.height)
            .ok_or_else(|| "Frame v1 HUD glyph patch y extent overflow".to_owned())?;
        let expected_bytes = (patch.width as usize).checked_mul(patch.height as usize)
            .and_then(|pixels| pixels.checked_mul(4))
            .ok_or_else(|| "Frame v1 HUD glyph pixel count overflow".to_owned())?;
        if x_end > template.atlas_width || y_end > template.atlas_height
            || patch.rgba.len() != expected_bytes
        {
            return Err("Frame v1 HUD glyph patch exceeds atlas bounds or has a bad byte count".to_owned());
        }
        patches.push(Gles2HudPatch {
            x: patch.x,
            y: patch.y,
            width: patch.width,
            height: patch.height,
            rgba: patch.rgba.as_ptr(),
        });
    }
    for (rect, pixels) in &template._animation_pixels {
        let (width, height) = rect.texels((template.atlas_width, template.atlas_height));
        patches.push(Gles2HudPatch {
            x: (rect.u0 * template.atlas_width as f32).round() as u32,
            y: (rect.v0 * template.atlas_height as f32).round() as u32,
            width,
            height,
            rgba: pixels.as_ptr(),
        });
    }

    let mut animation_states = Vec::new();
    animation_states.try_reserve_exact(template.animation_states.len())
        .map_err(|_| "Not enough memory to retain HUD animation states".to_owned())?;
    animation_states.extend_from_slice(&template.animation_states);

    Ok(Gles2HudFrame {
        width,
        height,
        scale,
        glint_alpha: batch.glint_alpha,
        game_time: batch.game_time,
        blur_at: batch.blur_at,
        has_custom_text_shader: template.has_custom_text_shader,
        end_portal: batch.end_portal,
        atlas_width: template.atlas_width,
        atlas_height: template.atlas_height,
        atlas_rgba: template.atlas_rgba,
        glint_width: template.glint_width,
        glint_height: template.glint_height,
        glint_rgba: template.glint_rgba,
        glint_armor_width: template.glint_armor_width,
        glint_armor_height: template.glint_armor_height,
        glint_armor_rgba: template.glint_armor_rgba,
        vertices,
        runs,
        wire_blends,
        patches,
        base_patch_count,
        animation_state_count: template.animation_state_count,
        animation_states,
        _animation_pixels: Vec::new(),
        _frame_v1_patches: frame_v1_patches,
        _animation_source: Some(&template._animation_pixels),
    })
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
    fn frame_v1_template_avoids_prebuilding_discarded_hud_geometry() {
        let atlas = HudAtlas::boot();
        let template = prepare_frame_v1_template(&atlas, 7, &[], 3).unwrap();
        assert!(template.vertices.is_empty());
        assert!(template.runs.is_empty());
        assert!(template.wire_blends.is_empty());
        assert!(template.patches.is_empty());
        assert_eq!(template.base_patch_count, 3);
        assert_eq!(template.animation_state_count, atlas.sprite_animations.len());
        assert_eq!(template._animation_pixels.len(), template.animation_states.len());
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
    fn frame_v1_rebind_keeps_resolved_inline_profile_geometry() {
        let atlas = HudAtlas::boot();
        let template = prepare_frame_v1_template(&atlas, 7, &[], 0).unwrap();
        let mut decoded = HudBatch::new([320, 240]);
        decoded.vertices.push(vertex(u32::MAX));
        // Game::hud resolves this metadata against HudAtlas before the Frame is encoded.
        // It is not part of the Frame v1 wire payload; its generated geometry is.
        decoded.inline_profiles.push(serde_json::json!({"id": "00000000000000000000000000000001"}));
        let rebound = rebind_frame_v1(decoded, &template).unwrap();
        assert_eq!(rebound.vertices.len(), 1);
        assert_eq!(rebound.vertices[0].position, [12.0, 24.0]);
    }

    #[test]
    fn frame_v1_rebind_owns_decoded_glyphs_and_retains_animation_buffers() {
        let mut original = HudBatch::new([320, 240]);
        original.vertices.push(vertex(u32::MAX));
        original.blends.push((0..1, Blend::Additive));
        original.patches.push(crate::font::Patch {
            x: 1, y: 2, width: 1, height: 1, rgba: vec![1, 2, 3, 4],
        });
        let atlas = HudAtlas::boot();
        let template = prepare_frame_v1_template(&atlas, 7, &[], original.patches.len()).unwrap();

        let mut decoded = HudBatch::new([320, 240]);
        decoded.vertices.push(vertex(u32::MAX));
        decoded.blends.push((0..1, Blend::Additive));
        decoded.patches.push(crate::font::Patch {
            x: 1, y: 2, width: 1, height: 1, rgba: vec![5, 6, 7, 8],
        });
        let rebound = rebind_frame_v1(decoded, &template).unwrap();

        assert_eq!(rebound.vertices.len(), 1);
        assert_eq!(rebound.runs.len(), 1);
        assert_eq!(rebound.wire_blends.len(), 1);
        assert_eq!(rebound.wire_blends[0].blend, 2);
        assert_eq!(rebound.patches.len(), 1 + template._animation_pixels.len());
        assert_eq!(rebound.patches[0].rgba, rebound._frame_v1_patches[0].rgba.as_ptr());
        assert_eq!(rebound._frame_v1_patches[0].rgba, vec![5, 6, 7, 8]);
        assert!(rebound._animation_source.is_some());
    }

    #[test]
    fn frame_v1_rebind_uses_wire_vertices_and_explicit_blend_runs() {
        let mut template_batch = HudBatch::new([1280, 720]);
        template_batch.vertices.push(vertex(rgba(1, 2, 3, 4)));
        let atlas = HudAtlas::boot();
        let template = prepare_animated(&template_batch, &atlas, 7, &[]);

        let mut wire_batch = HudBatch::new([1280, 720]);
        wire_batch.vertices.push(HudVertex {
            pos: [40.0, 50.0],
            uv: [0.75, 0.25],
            color: rgba(9, 8, 7, 6),
            depth: 0.25,
            glint_uv: [0.5, 0.75],
            text: 0,
        });
        wire_batch.blend_since(0, Blend::Invert);
        let rebound = rebind_frame_v1(wire_batch, &template).unwrap();

        assert_eq!(rebound.vertices.len(), 1);
        assert_eq!(rebound.vertices[0].position, [40.0, 50.0]);
        assert_eq!(rebound.vertices[0].uv, [0.75, 0.25]);
        assert_eq!(rebound.vertices[0].color, [9, 8, 7, 6]);
        assert_eq!(rebound.vertices[0].depth, 0.25);
        assert_eq!(rebound.vertices[0].text, 0.0);
        assert_eq!(rebound.runs.len(), 1);
        assert_eq!(rebound.runs[0].blend, 1);
        assert_eq!(rebound.wire_blends.len(), 1);
        assert_eq!(rebound.base_patch_count, 0);
        assert_eq!(rebound.animation_state_count, atlas.sprite_animations.len());
        assert_eq!(rebound.animation_states, template.animation_states);
    }

    #[test]
    fn frame_v1_rebind_rejects_base_patch_count_drift() {
        let mut template_batch = HudBatch::new([1280, 720]);
        template_batch.patches.push(crate::font::Patch {
            x: 1, y: 2, width: 1, height: 1, rgba: vec![1, 2, 3, 4],
        });
        let atlas = HudAtlas::boot();
        let template = prepare(&template_batch, &atlas);
        let wire_batch = HudBatch::new([1280, 720]);
        let error = match rebind_frame_v1(wire_batch, &template) {
            Ok(_) => panic!("Frame v1 HUD rebind accepted a different base patch count"),
            Err(error) => error,
        };
        assert!(error.contains("base patch count differs"));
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
        required_screen_adapter = (
            "pub fn prepare_screen_quads<'a>(",
            "quad.sampling != 0",
            "crate::screen_effects::Blend::Alpha",
            "crate::screen_effects::Blend::Vignette",
            "vertices.try_reserve_exact(vertex_count)",
            "runs.try_reserve_exact(quads.len())",
        )
        if any(marker not in existing for marker in required_screen_adapter):
            raise SystemExit("gles2_hud.rs already exists with different content and lacks the reviewed screen-quad adapter")
else:
    adapter.write_text(adapter_source, encoding="utf-8")
print("Installed horizon-client-render::gles2_hud safe CPU adapter and unit tests.")
