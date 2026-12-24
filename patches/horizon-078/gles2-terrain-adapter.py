#!/usr/bin/env python3
"""Install production GLES2 terrain helpers and test-only CPU reference adapters."""
import argparse
import hashlib
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("source", type=Path)
root = parser.parse_args().source.resolve()
lib = root / "crates/horizon-client-render/src/lib.rs"
adapter = root / "crates/horizon-client-render/src/gles2_terrain.rs"

module = "pub mod gles2_terrain;\n"
source = lib.read_text(encoding="utf-8")
if source.count(module) == 0:
    anchor = "pub mod hud;\n"
    if source.count(anchor) != 1:
        raise SystemExit("Could not uniquely locate horizon-client-render HUD module declaration")
    lib.write_text(source.replace(anchor, anchor + module), encoding="utf-8")
elif source.count(module) != 1:
    raise SystemExit("Unexpected duplicate gles2_terrain module declaration")

adapter_source = r'''//! GLES2 helpers: production animation/visibility utilities plus test-only CPU references.
//!
//! The live Android upload ABI is HorizonTerrainVertex (24 bytes) and the native
//! C++ owner expands it into its 60-byte GLES2 VBO record. The 48-byte
//! Gles2TerrainVertex conversion and CPU section queue below are cfg(test)-only
//! reference models; they are not compiled into the Android renderer.
use crate::mesher::{Part, Sides};
#[cfg(test)]
use crate::mesher::{SectionMesh, TerrainVertex};
use crate::sprites::{FrameBlend, SpriteAnimation};
use std::collections::HashMap;
#[cfg(test)]
use std::collections::VecDeque;

/// Horizon stores the opaque-layer marker in the high bit; the remaining bits are
/// the sprite-array layer, as used by the terrain material shader.
#[cfg(test)]
pub const OPAQUE_LAYER_BIT: u16 = crate::mesher::OPAQUE_LAYER;
#[cfg(test)]
pub const SPRITE_LAYER_MASK: u16 = !OPAQUE_LAYER_BIT;
/// Test-only cap for the reference CPU queue, independent of vertex byte size.
#[cfg(test)]
pub const MAX_PENDING_SECTIONS: usize = 512;

pub fn blend_animation_rgba_into(
    output: &mut Vec<u8>,
    current: &[u8],
    next: &[u8],
    interpolation_millis: u32,
) -> Result<(), &'static str> {
    if current.is_empty() || current.len() != next.len() || current.len() % 4 != 0 {
        return Err("animated sprite frames must have equal non-empty RGBA byte lengths");
    }
    if interpolation_millis > 1000 {
        return Err("animated sprite interpolation must be between 0 and 1000");
    }
    output.clear();
    output.try_reserve(current.len().saturating_sub(output.capacity()))
        .map_err(|_| "not enough memory to blend animated terrain sprite frames")?;
    if interpolation_millis == 0 {
        output.extend_from_slice(current);
        return Ok(());
    }
    output.extend(current.iter().zip(next).map(|(&a, &b)| {
        ((u32::from(a) * (1000 - interpolation_millis)
            + u32::from(b) * interpolation_millis + 500) / 1000) as u8
    }));
    Ok(())
}

#[cfg(test)]
pub fn blend_animation_rgba(
    current: &[u8],
    next: &[u8],
    interpolation_millis: u32,
) -> Result<Vec<u8>, &'static str> {
    let mut output = Vec::new();
    blend_animation_rgba_into(&mut output, current, next, interpolation_millis)?;
    Ok(output)
}

/// Evaluate Horizon's real animation clock and return the RGBA pixels for
/// the atlas layer at this tick. The caller tracks the last FrameBlend per
/// layer and uploads the returned pixels only when the blend changes.
pub struct AnimatedSpriteUpdate {
    pub layer: u32,
    pub pixels: Vec<u8>,
}

pub fn animated_sprite_update_into(
    update: &mut AnimatedSpriteUpdate,
    animation: &SpriteAnimation,
    tick: u64,
) -> Result<(), &'static str> {
    let blend = animation.blend(tick);
    let current = animation.pixels(blend.frame);
    let next = animation.pixels(blend.next);
    blend_animation_rgba_into(&mut update.pixels, current, next, blend.millis)?;
    update.layer = animation.layer;
    Ok(())
}

#[cfg(test)]
pub fn animated_sprite_update(
    animation: &SpriteAnimation,
    tick: u64,
) -> Result<AnimatedSpriteUpdate, &'static str> {
    let mut update = AnimatedSpriteUpdate { layer: animation.layer, pixels: Vec::new() };
    animated_sprite_update_into(&mut update, animation, tick)?;
    Ok(update)
}

/// Tracks Horizon's animation clock and emits only atlas layers whose displayed
/// frame/blend changed. The caller uploads each returned layer on the GLES2
/// context owner thread, then keeps this tracker for the next frame.
/// Return whether the displayed animation blend differs from the last uploaded blend.
pub fn animation_blend_changed(last: Option<&FrameBlend>, current: &FrameBlend) -> bool {
    last != Some(current)
}

/// Decode the Frame v1 scalar tick after the native field-view layer has
/// validated field ID, U64 stride, payload size and non-null storage.
pub fn decode_frame_v1_u64(bytes: &[u8], element_count: u32) -> Result<u64, &'static str> {
    if element_count != 1 {
        return Err("Frame v1 U64 tick must contain exactly one scalar");
    }
    let scalar: [u8; 8] = bytes.try_into()
        .map_err(|_| "Frame v1 U64 tick must contain exactly eight bytes")?;
    Ok(u64::from_le_bytes(scalar))
}

#[derive(Default)]
pub struct Gles2SpriteAnimationTracker {
    last_blends: HashMap<u32, FrameBlend>,
    pending_blends: Vec<(u32, FrameBlend)>,
    pending_commit: bool,
}

impl Gles2SpriteAnimationTracker {
    /// Collect changed layers for one Horizon tick without acknowledging them.
    ///
    /// The caller must upload every returned layer on the EGL owner thread and
    /// call commit_updates() only after all uploads succeed. If any upload
    /// fails, call abort_updates(); the next collection will resend every
    /// unacknowledged layer. This prevents a transient EGL/GL error from
    /// permanently suppressing an animation update.
    pub fn collect_updates(
        &mut self,
        animations: &[SpriteAnimation],
        tick: u64,
        active_layers: &[u32],
        output: &mut Vec<AnimatedSpriteUpdate>,
    ) -> Result<(), &'static str> {
        if self.pending_commit {
            return Err("previous GLES2 animation updates must be committed or aborted first");
        }
        self.pending_blends.clear();
        let active_count = animations.iter()
            .filter(|animation| active_layers.binary_search(&animation.layer).is_ok())
            .count();
        self.pending_blends.try_reserve(active_count)
            .map_err(|_| "not enough memory to track GLES2 sprite animation frames")?;
        output.try_reserve(active_count.saturating_sub(output.len()))
            .map_err(|_| "not enough memory to collect GLES2 sprite animation updates")?;
        self.last_blends.try_reserve(active_count)
            .map_err(|_| "not enough memory to retain GLES2 sprite animation state")?;

        let mut changed_count = 0usize;
        for animation in animations {
            if active_layers.binary_search(&animation.layer).is_err() {
                continue;
            }
            let blend = animation.blend(tick);
            self.pending_blends.push((animation.layer, blend));
            if animation_blend_changed(self.last_blends.get(&animation.layer), &blend) {
                if changed_count == output.len() {
                    output.push(AnimatedSpriteUpdate { layer: animation.layer, pixels: Vec::new() });
                }
                if let Err(error) = animated_sprite_update_into(&mut output[changed_count], animation, tick) {
                    self.pending_blends.clear();
                    return Err(error);
                }
                changed_count += 1;
            }
        }
        output.truncate(changed_count);
        self.pending_commit = true;
        Ok(())
    }

    /// Acknowledge the batch only after every GLES2 atlas upload has succeeded.
    pub fn commit_updates(&mut self) {
        if !self.pending_commit {
            return;
        }
        // Only active layers are included in this transaction. Preserve the
        // acknowledged blend for temporarily inactive layers so they need not
        // be re-uploaded when they become visible again unless their blend changed.
        for (layer, blend) in self.pending_blends.drain(..) {
            self.last_blends.insert(layer, blend);
        }
        self.pending_commit = false;
    }

    /// Keep the previous acknowledged state so failed uploads are retried.
    pub fn abort_updates(&mut self) {
        self.pending_blends.clear();
        self.pending_commit = false;
    }

    /// Force the next collection to resend every animation layer after a
    /// resource-pack atlas/layout replacement.
    pub fn reset(&mut self) {
        self.last_blends.clear();
        self.abort_updates();
    }

    pub fn tracked_layers(&self) -> usize {
        self.last_blends.len()
    }
}

#[cfg(test)]
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct AtlasGrid {
    pub sprite_size: u32,
    pub texture_layers: u32,
    pub columns: u32,
    pub rows: u32,
    pub cell_size: u32,
    pub width: u32,
    pub height: u32,
}

#[cfg(test)]
impl AtlasGrid {
    /// One duplicated border texel on every side prevents linear filtering
    /// from sampling a neighbouring sprite at a tile edge.
    pub const GUTTER: u32 = 1;

    pub fn new(sprite_size: u32, texture_layers: u32, max_texture_size: u32) -> Result<Self, &'static str> {
        if sprite_size == 0 || texture_layers == 0 || max_texture_size == 0 {
            return Err("sprite size, layer count and texture limit must be nonzero");
        }
        if texture_layers > u32::from(SPRITE_LAYER_MASK) + 1 {
            return Err("Horizon terrain layer encoding supports at most 32768 sprites");
        }
        let cell_size = sprite_size.checked_add(Self::GUTTER * 2)
            .ok_or("sprite atlas cell size overflow")?;
        if cell_size > max_texture_size {
            return Err("sprite plus filtering gutter exceeds the GLES2 texture limit");
        }
        let max_columns = max_texture_size / cell_size;
        let ideal_columns = (texture_layers as f64).sqrt().ceil() as u32;
        let columns = ideal_columns.clamp(1, max_columns);
        let rows = texture_layers.div_ceil(columns);
        if rows > max_texture_size / cell_size {
            return Err("terrain sprite layers do not fit in one GLES2 atlas");
        }
        let width = columns.checked_mul(cell_size).ok_or("terrain atlas width overflow")?;
        let height = rows.checked_mul(cell_size).ok_or("terrain atlas height overflow")?;
        Ok(Self {
            sprite_size,
            texture_layers,
            columns,
            rows,
            cell_size,
            width,
            height,
        })
    }

    pub fn tile(&self, encoded_layer: u16) -> Result<([f32; 2], [f32; 2], bool), &'static str> {
        let layer = u32::from(encoded_layer & SPRITE_LAYER_MASK);
        if layer >= self.texture_layers {
            return Err("terrain vertex references a sprite layer outside the atlas");
        }
        let x = (layer % self.columns) * self.cell_size + Self::GUTTER;
        let y = (layer / self.columns) * self.cell_size + Self::GUTTER;
        Ok((
            [x as f32 / self.width as f32, y as f32 / self.height as f32],
            [self.sprite_size as f32 / self.width as f32, self.sprite_size as f32 / self.height as f32],
            encoded_layer & OPAQUE_LAYER_BIT != 0,
        ))
    }

    /// Pack Horizon's layer-major RGBA sprite pixels into a 2D atlas.
    /// Each cell duplicates its border texels to prevent linear-filter bleeding.
    pub fn pack_rgba(&self, pixels: &[u8]) -> Result<Vec<u8>, &'static str> {
        let row_bytes = self.sprite_size.checked_mul(4).ok_or("sprite row size overflow")? as usize;
        let layer_bytes = row_bytes.checked_mul(self.sprite_size as usize).ok_or("sprite layer size overflow")?;
        let source_bytes = layer_bytes.checked_mul(self.texture_layers as usize).ok_or("sprite source size overflow")?;
        if pixels.len() < source_bytes {
            return Err("sprite pixel data is shorter than the declared layer count");
        }
        let atlas_bytes = (self.width as usize)
            .checked_mul(self.height as usize)
            .and_then(|size| size.checked_mul(4))
            .ok_or("terrain atlas allocation size overflow")?;
        let mut atlas = Vec::new();
        atlas.try_reserve_exact(atlas_bytes)
            .map_err(|_| "not enough memory to allocate the packed GLES2 terrain atlas")?;
        atlas.resize(atlas_bytes, 0);
        for layer in 0..self.texture_layers {
            let tile_x = layer % self.columns;
            let tile_y = layer / self.columns;
            let cell_x = tile_x * self.cell_size;
            let cell_y = tile_y * self.cell_size;
            let source_layer = layer as usize * layer_bytes;
            for row in 0..self.sprite_size {
                let source_start = source_layer + row as usize * row_bytes;
                let source_end = source_start + row_bytes;
                let dest_start = (((cell_y + Self::GUTTER + row) * self.width
                    + cell_x + Self::GUTTER) * 4) as usize;
                let dest_end = dest_start + row_bytes;
                atlas[dest_start - 4..dest_start].copy_from_slice(&pixels[source_start..source_start + 4]);
                atlas[dest_start..dest_end].copy_from_slice(&pixels[source_start..source_end]);
                atlas[dest_end..dest_end + 4].copy_from_slice(&pixels[source_end - 4..source_end]);
            }
            let cell_row_bytes = self.cell_size as usize * 4;
            let first_inner = (((cell_y + Self::GUTTER) * self.width + cell_x) * 4) as usize;
            let top = (cell_y * self.width + cell_x) as usize * 4;
            let last_inner = (((cell_y + Self::GUTTER + self.sprite_size - 1) * self.width + cell_x) * 4) as usize;
            let bottom = ((cell_y + self.cell_size - 1) * self.width + cell_x) as usize * 4;
            atlas.copy_within(first_inner..first_inner + cell_row_bytes, top);
            atlas.copy_within(last_inner..last_inner + cell_row_bytes, bottom);
        }
        Ok(atlas)
    }

    /// Replace one sprite's pixels in an existing packed atlas, including its
    /// duplicated one-texel filtering gutter. The caller can upload only this
    /// cell with glTexSubImage2D instead of rebuilding the complete atlas.
    pub fn update_layer_rgba(
        &self,
        atlas: &mut [u8],
        layer: u32,
        pixels: &[u8],
    ) -> Result<(), &'static str> {
        if layer >= self.texture_layers {
            return Err("animated terrain sprite layer is outside the atlas");
        }
        let row_bytes = (self.sprite_size as usize)
            .checked_mul(4)
            .ok_or("animated sprite row size overflow")?;
        let layer_bytes = row_bytes
            .checked_mul(self.sprite_size as usize)
            .ok_or("animated sprite byte size overflow")?;
        if pixels.len() != layer_bytes {
            return Err("animated sprite pixel data must contain exactly one RGBA layer");
        }
        let expected_atlas_bytes = (self.width as usize)
            .checked_mul(self.height as usize)
            .and_then(|size| size.checked_mul(4))
            .ok_or("terrain atlas allocation size overflow")?;
        if atlas.len() != expected_atlas_bytes {
            return Err("packed terrain atlas buffer has an unexpected byte length");
        }

        let cell_x = (layer % self.columns)
            .checked_mul(self.cell_size)
            .ok_or("animated sprite atlas X offset overflow")?;
        let cell_y = (layer / self.columns)
            .checked_mul(self.cell_size)
            .ok_or("animated sprite atlas Y offset overflow")?;
        for row in 0..self.sprite_size {
            let source_start = row as usize * row_bytes;
            let destination_start = (((cell_y + Self::GUTTER + row) * self.width
                + cell_x + Self::GUTTER) * 4) as usize;
            let destination_end = destination_start + row_bytes;
            atlas[destination_start - 4..destination_start]
                .copy_from_slice(&pixels[source_start..source_start + 4]);
            atlas[destination_start..destination_end]
                .copy_from_slice(&pixels[source_start..source_start + row_bytes]);
            atlas[destination_end..destination_end + 4]
                .copy_from_slice(&pixels[source_start + row_bytes - 4..source_start + row_bytes]);
        }

        let cell_row_bytes = self.cell_size as usize * 4;
        let first_inner = (((cell_y + Self::GUTTER) * self.width + cell_x) * 4) as usize;
        let top = ((cell_y * self.width + cell_x) * 4) as usize;
        let last_inner = (((cell_y + Self::GUTTER + self.sprite_size - 1) * self.width
            + cell_x) * 4) as usize;
        let bottom = (((cell_y + self.cell_size - 1) * self.width + cell_x) * 4) as usize;
        atlas.copy_within(first_inner..first_inner + cell_row_bytes, top);
        atlas.copy_within(last_inner..last_inner + cell_row_bytes, bottom);
        Ok(())
    }
}

/// Decoded face metadata retained in TerrainVertex::color's upper alpha nibble.
#[cfg(test)]
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Gles2MaterialFlags {
    pub fluid_face: Option<u8>,
}

/// Horizon encodes fluid faces as 8 + Direction (0..5); other values are not fluids.
#[cfg(test)]
pub fn decode_material_flags(flags: u8) -> Gles2MaterialFlags {
    let high = flags >> 4;
    let fluid_face = if high >= 8 && (high & 7) < 6 { Some(high & 7) } else { None };
    Gles2MaterialFlags { fluid_face }
}

/// Test-only 48-byte CPU reference vertex with float attributes and packed colour/light.
/// It is not the FFI or native VBO layout.
#[cfg(test)]
#[repr(C)]
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Gles2TerrainVertex {
    pub position: [f32; 3],
    pub uv: [f32; 2],
    pub atlas_origin: [f32; 2],
    pub atlas_scale: [f32; 2],
    pub color: [u8; 4],
    /// HDR emission tier decoded from the low nibble of packed vertex alpha.
    pub emission: u8,
    /// Upper alpha nibble: native material face flags, including fluid-face marker.
    pub material_flags: u8,
    /// Sky light first, block light second; each is Horizon's original 0..255 byte.
    pub light: [u8; 2],
    /// Float attribute so GLES2 does not need integer vertex attributes.
    pub opaque_layer: f32,
}

#[cfg(test)]
pub fn convert_vertex_with_uv_step(
    vertex: &TerrainVertex,
    atlas: &AtlasGrid,
    uv_step: f32,
) -> Result<Gles2TerrainVertex, &'static str> {
    if !uv_step.is_finite() || uv_step <= 0.0 {
        return Err("terrain UV step must be finite and positive");
    }
    if vertex.pos.iter().any(|value| !value.is_finite()) {
        return Err("Horizon terrain position must contain only finite values");
    }
    let uv = vertex.uv.map(|value| f32::from(value) * uv_step);
    if uv.iter().any(|value| !value.is_finite()) {
        return Err("converted Horizon terrain UV must contain only finite values");
    }
    let (atlas_origin, atlas_scale, opaque) = atlas.tile(vertex.layer)?;
    let packed_color = vertex.color.to_le_bytes();
    let emission = 15 - (packed_color[3] & 0x0f);
    let material_flags = packed_color[3] >> 4;
    Ok(Gles2TerrainVertex {
        position: vertex.pos,
        uv,
        atlas_origin,
        atlas_scale,
        color: packed_color,
        emission,
        material_flags,
        light: [vertex.light as u8, (vertex.light >> 8) as u8],
        opaque_layer: if opaque { 1.0 } else { 0.0 },
    })
}

/// Convert an ordinary 16x16 section mesh, whose UV fixed-point step is 1/32768.
#[cfg(test)]
pub fn convert_vertex(vertex: &TerrainVertex, atlas: &AtlasGrid) -> Result<Gles2TerrainVertex, &'static str> {
    convert_vertex_with_uv_step(vertex, atlas, 1.0 / crate::mesher::UV_STEPS)
}

#[cfg(test)]
#[derive(Default)]
pub struct Gles2TerrainMesh {
    /// Separate WGPU-equivalent depth-writing opaque batch when the source
    /// side metadata proves that opaque/cutout reordering is safe.
    pub opaque: Vec<Gles2TerrainVertex>,
    /// Alpha-tested solid batch, submitted immediately after `opaque`.
    pub cutout: Vec<Gles2TerrainVertex>,
    /// Original ordered solid geometry when the source cannot be partitioned.
    pub solid: Vec<Gles2TerrainVertex>,
    pub partitioned: bool,
    /// Horizon's face buckets, retained in quad units. Partitioned meshes emit
    /// opaque ranges first, then cutout ranges, matching the WGPU draw phases.
    pub sides: Sides,
    pub translucent: Vec<Gles2TerrainVertex>,
}

/// `Sides::can_partition` means opaque/cutout semantics are safe to separate,
/// while `grouped` controls whether the vertex array is already opaque-first.
/// The native upload path needs both properties because it stores two VBOs.
fn solid_parts_are_grouped(sides: &Sides) -> bool {
    if !sides.can_partition() {
        return false;
    }
    let mut opaque_end = 0u32;
    let mut cutout_start = sides.quads();
    let mut has_opaque = false;
    let mut has_cutout = false;
    sides.every(Part::Opaque, |first, count| {
        has_opaque = true;
        opaque_end = opaque_end.max(first.saturating_add(count));
    });
    sides.every(Part::Cutout, |first, _| {
        has_cutout = true;
        cutout_start = cutout_start.min(first);
    });
    !has_opaque || !has_cutout || opaque_end <= cutout_start
}

/// Horizon's mesher emits four vertices per quad; GLES2 renderer draws GL_TRIANGLES.
/// Expand each quad as (0,1,2) + (2,3,0), preserving its winding and attributes.
#[cfg(test)]
fn append_triangle_list(
    source: &[TerrainVertex],
    destination: &mut Vec<Gles2TerrainVertex>,
    atlas: &AtlasGrid,
    uv_step: f32,
) -> Result<(), &'static str> {
    if source.len() % 4 != 0 {
        return Err("Horizon terrain mesh must contain complete four-vertex quads");
    }
    let expanded_count = (source.len() / 4)
        .checked_mul(6)
        .ok_or("expanded Horizon terrain vertex count overflow")?;
    destination.try_reserve(expanded_count)
        .map_err(|_| "not enough memory to expand the Horizon terrain mesh")?;
    for quad in source.chunks_exact(4) {
        let v0 = convert_vertex_with_uv_step(&quad[0], atlas, uv_step)?;
        let v1 = convert_vertex_with_uv_step(&quad[1], atlas, uv_step)?;
        let v2 = convert_vertex_with_uv_step(&quad[2], atlas, uv_step)?;
        let v3 = convert_vertex_with_uv_step(&quad[3], atlas, uv_step)?;
        destination.extend_from_slice(&[v0, v1, v2, v2, v3, v0]);
    }
    Ok(())
}

#[cfg(test)]
pub fn convert_mesh_with_uv_step(
    mesh: &SectionMesh,
    atlas: &AtlasGrid,
    uv_step: f32,
) -> Result<Gles2TerrainMesh, &'static str> {
    let solid_capacity = (mesh.solid.len() / 4)
        .checked_mul(6)
        .ok_or("expanded Horizon solid vertex count overflow")?;
    let translucent_capacity = (mesh.translucent.len() / 4)
        .checked_mul(6)
        .ok_or("expanded Horizon translucent vertex count overflow")?;
    let sides = if mesh.sides.quads() == (mesh.solid.len() / 4) as u32 {
        mesh.sides
    } else {
        Sides::unsorted((mesh.solid.len() / 4) as u32)
    };
    let mut opaque_quads = 0usize;
    let mut seen_cutout = false;
    let mut source_partitionable = solid_parts_are_grouped(&sides);
    for quad in mesh.solid.chunks_exact(4) {
        let opaque = quad[0].layer & OPAQUE_LAYER_BIT != 0;
        if quad.iter().any(|vertex| (vertex.layer & OPAQUE_LAYER_BIT != 0) != opaque) {
            return Err("Horizon solid quad has inconsistent opaque-layer markers");
        }
        if opaque {
            if seen_cutout {
                source_partitionable = false;
            } else {
                opaque_quads += 1;
            }
        } else {
            seen_cutout = true;
        }
    }
    let partitioned = source_partitionable;
    let mut converted = Gles2TerrainMesh {
        opaque: Vec::new(),
        cutout: Vec::new(),
        solid: Vec::new(),
        partitioned,
        sides,
        translucent: Vec::new(),
    };
    if partitioned {
        let opaque_capacity = opaque_quads.checked_mul(6)
            .ok_or("expanded Horizon opaque vertex count overflow")?;
        let cutout_capacity = (mesh.solid.len() / 4 - opaque_quads).checked_mul(6)
            .ok_or("expanded Horizon cutout vertex count overflow")?;
        converted.opaque.try_reserve_exact(opaque_capacity)
            .map_err(|_| "not enough memory to allocate converted Horizon opaque terrain")?;
        converted.cutout.try_reserve_exact(cutout_capacity)
            .map_err(|_| "not enough memory to allocate converted Horizon cutout terrain")?;
        append_triangle_list(&mesh.solid[..opaque_quads * 4], &mut converted.opaque, atlas, uv_step)?;
        append_triangle_list(&mesh.solid[opaque_quads * 4..], &mut converted.cutout, atlas, uv_step)?;
    } else {
        converted.solid.try_reserve_exact(solid_capacity)
            .map_err(|_| "not enough memory to allocate converted Horizon solid terrain")?;
        append_triangle_list(&mesh.solid, &mut converted.solid, atlas, uv_step)?;
    }
    converted.translucent.try_reserve_exact(translucent_capacity)
        .map_err(|_| "not enough memory to allocate converted Horizon translucent terrain")?;
    append_triangle_list(&mesh.translucent, &mut converted.translucent, atlas, uv_step)?;
    Ok(converted)
}

/// Test-only CPU reference conversion using Horizon's standard 1/32768 UV step.
#[cfg(test)]
pub fn convert_mesh(mesh: &SectionMesh, atlas: &AtlasGrid) -> Result<Gles2TerrainMesh, &'static str> {
    convert_mesh_with_uv_step(mesh, atlas, 1.0 / crate::mesher::UV_STEPS)
}

/// Test-only reference payload. Production uploads use the 24-byte FFI record;
/// this 48-byte CPU model is not sent to the native GLES2 owner.
#[cfg(test)]
pub struct Gles2SectionPayload {
    pub key: (i32, i32, i32),
    pub geometry: Gles2TerrainMesh,
    pub visibility: u64,
    pub block_entities: Vec<([i32; 3], u32)>,
    pub lights: Vec<([i32; 3], u32)>,
    pub sprite_layers: Vec<u16>,
    pub bounds: Option<[[f32; 3]; 2]>,
    pub keep: bool,
}

#[cfg(test)]
impl Gles2SectionPayload {
    /// Reserved CPU buffer bytes owned by this payload, with checked arithmetic.
    /// Capacities are used rather than lengths so queue limits include spare Vec
    /// allocations retained by the payload on memory-constrained Android devices.
    pub fn byte_len(&self) -> Result<usize, &'static str> {
        let vertices = self.geometry.opaque.capacity()
            .checked_add(self.geometry.cutout.capacity())
            .and_then(|count| count.checked_add(self.geometry.solid.capacity()))
            .and_then(|count| count.checked_add(self.geometry.translucent.capacity()))
            .and_then(|count| count.checked_mul(std::mem::size_of::<Gles2TerrainVertex>()))
            .ok_or("terrain payload vertex byte count overflow")?;
        let block_entities = self.block_entities.capacity()
            .checked_mul(std::mem::size_of::<([i32; 3], u32)>())
            .ok_or("terrain payload block-entity byte count overflow")?;
        let lights = self.lights.capacity()
            .checked_mul(std::mem::size_of::<([i32; 3], u32)>())
            .ok_or("terrain payload light byte count overflow")?;
        let sprite_layers = self.sprite_layers.capacity()
            .checked_mul(std::mem::size_of::<u16>())
            .ok_or("terrain payload sprite-layer byte count overflow")?;
        // Count the complete inline payload, including Vec headers, Sides,
        // bounds, key and flags. Counting individual fields missed the Vec
        // descriptors and understated the per-section queue footprint.
        [
            vertices,
            block_entities,
            lights,
            sprite_layers,
            std::mem::size_of::<Gles2SectionPayload>(),
        ]
        .into_iter()
        .try_fold(0usize, |total, bytes| total.checked_add(bytes))
        .ok_or("terrain payload total byte count overflow")
    }
}

/// Test-only reference conversion. The production streaming owner keeps the
/// Horizon mesh lifetime and submits only the 24-byte FFI records to C++.
#[cfg(test)]
pub fn convert_section(
    key: (i32, i32, i32),
    mesh: &SectionMesh,
    atlas: &AtlasGrid,
    uv_step: f32,
) -> Result<Gles2SectionPayload, &'static str> {
    let geometry = convert_mesh_with_uv_step(mesh, atlas, uv_step)?;

    let mut block_entities = Vec::new();
    block_entities.try_reserve_exact(mesh.block_entities.len())
        .map_err(|_| "not enough memory to copy Horizon block-entity metadata")?;
    block_entities.extend_from_slice(&mesh.block_entities);

    let mut lights = Vec::new();
    lights.try_reserve_exact(mesh.lights.len())
        .map_err(|_| "not enough memory to copy Horizon light metadata")?;
    lights.extend_from_slice(&mesh.lights);

    let mut sprite_layers = Vec::new();
    sprite_layers.try_reserve_exact(mesh.sprite_layers.len())
        .map_err(|_| "not enough memory to copy Horizon sprite-layer metadata")?;
    sprite_layers.extend_from_slice(&mesh.sprite_layers);

    Ok(Gles2SectionPayload {
        key,
        geometry,
        visibility: mesh.visibility,
        block_entities,
        lights,
        sprite_layers,
        bounds: mesh.bounds.map(|bounds| [bounds[0].to_array(), bounds[1].to_array()]),
        keep: mesh.keep,
    })
}

/// Test-only model of a byte- and entry-bounded FIFO. The production GLES2 owner
/// uses the native upload budget and does not enqueue Gles2SectionPayload values.
/// An oversized FIFO head is retained rather than skipped, preserving update order.
///
/// Enqueue coalesces pending updates by section key: the newest payload replaces
/// the older one and moves to the back of the queue. The queue accepts at most
/// MAX_PENDING_SECTIONS distinct pending keys, even when their geometry is empty.
/// The byte budget accounts for reserved vector capacity and inline metadata, not
/// allocator bookkeeping, VecDeque spare capacity or GPU memory.
#[cfg(test)]
pub struct Gles2SectionQueue {
    pending: VecDeque<Gles2SectionPayload>,
    max_bytes: usize,
    queued_bytes: usize,
    generation: u64,
}

#[cfg(test)]
impl Gles2SectionQueue {
    pub fn new(max_bytes: usize) -> Self {
        Self { pending: VecDeque::new(), max_bytes, queued_bytes: 0, generation: 0 }
    }

    pub fn len(&self) -> usize { self.pending.len() }
    pub fn generation(&self) -> u64 { self.generation }

    /// Advance to a newly attached EGL/window generation.
    ///
    /// Pending uploads belong to the previous native window/context lifetime and
    /// are discarded before the new generation can accept work. Generations are
    /// strictly increasing so delayed producer messages cannot roll ownership back.
    pub fn advance_generation(&mut self, generation: u64) -> Result<(), &'static str> {
        if generation <= self.generation {
            return Err("GLES2 upload generation must increase monotonically");
        }
        self.clear();
        self.generation = generation;
        Ok(())
    }

    /// Reject uploads prepared for an old or not-yet-active native window.
    pub fn enqueue_for_generation(
        &mut self,
        generation: u64,
        payload: Gles2SectionPayload,
    ) -> Result<Option<Gles2SectionPayload>, Gles2SectionPayload> {
        if generation != self.generation {
            return Err(payload);
        }
        self.enqueue(payload)
    }
    pub fn is_empty(&self) -> bool { self.pending.is_empty() }
    pub fn queued_bytes(&self) -> usize { self.queued_bytes }
    pub fn max_bytes(&self) -> usize { self.max_bytes }

    /// Queue a payload, returning the replaced payload on success.
    /// On rejection, returns the incoming payload and leaves the queue unchanged.
    pub fn enqueue(
        &mut self,
        payload: Gles2SectionPayload,
    ) -> Result<Option<Gles2SectionPayload>, Gles2SectionPayload> {
        let incoming_bytes = match payload.byte_len() {
            Ok(bytes) if bytes <= self.max_bytes => bytes,
            _ => return Err(payload),
        };
        let existing = self.pending.iter().position(|item| item.key == payload.key);
        if existing.is_none() && self.pending.len() >= MAX_PENDING_SECTIONS {
            return Err(payload);
        }
        let old_bytes = match existing {
            Some(index) => match self.pending[index].byte_len() {
                Ok(bytes) => bytes,
                Err(_) => return Err(payload),
            },
            None => 0,
        };
        let base_bytes = match self.queued_bytes.checked_sub(old_bytes) {
            Some(bytes) => bytes,
            None => return Err(payload),
        };
        let next_bytes = match base_bytes.checked_add(incoming_bytes) {
            Some(bytes) if bytes <= self.max_bytes => bytes,
            _ => return Err(payload),
        };
        if existing.is_none() && self.pending.try_reserve(1).is_err() {
            return Err(payload);
        }

        let replaced = existing.and_then(|index| self.pending.remove(index));
        self.queued_bytes = next_bytes;
        self.pending.push_back(payload);
        Ok(replaced)
    }

    pub fn pop_front(&mut self) -> Option<Gles2SectionPayload> {
        let payload = self.pending.pop_front()?;
        let bytes = payload.byte_len().expect("queued payload byte count was validated");
        self.queued_bytes = self.queued_bytes.checked_sub(bytes)
            .expect("queued byte accounting must not underflow");
        Some(payload)
    }

    /// Inspect the next payload's reserved CPU memory without transferring ownership.
    pub fn front_bytes(&self) -> Option<usize> {
        self.pending.front().map(|payload| {
            payload.byte_len().expect("queued payload byte count was validated")
        })
    }

    /// Return whether the next FIFO payload fits a caller-provided upload budget.
    pub fn front_fits_budget(&self, remaining_bytes: usize) -> bool {
        self.front_bytes().is_some_and(|bytes| bytes <= remaining_bytes)
    }

    /// Drain complete section payloads within both per-frame limits.
    ///
    /// The queue remains FIFO. A payload is never split, and if the next item
    /// does not fit the remaining byte budget it stays queued for the next
    /// frame. A zero section or byte budget is a no-op. Allocation failure
    /// leaves the queue unchanged and returns an error.
    pub fn drain_budgeted(
        &mut self,
        max_bytes: usize,
        max_sections: usize,
    ) -> Result<Vec<Gles2SectionPayload>, &'static str> {
        let limit = self.pending.len().min(max_sections);
        let mut drained = Vec::new();
        drained.try_reserve_exact(limit)
            .map_err(|_| "not enough memory to collect GLES2 section uploads for this frame")?;

        let mut remaining = max_bytes;
        while drained.len() < limit {
            let Some(bytes) = self.front_bytes() else {
                break;
            };
            if bytes > remaining {
                break;
            }
            let payload = self.pending.pop_front()
                .expect("front payload was checked immediately before removal");
            self.queued_bytes = self.queued_bytes.checked_sub(bytes)
                .expect("queued byte accounting must not underflow");
            remaining -= bytes;
            drained.push(payload);
        }
        Ok(drained)
    }

    pub fn remove_section(&mut self, key: (i32, i32, i32)) -> Option<Gles2SectionPayload> {
        let index = self.pending.iter().position(|item| item.key == key)?;
        let payload = self.pending.remove(index)?;
        let bytes = payload.byte_len().expect("queued payload byte count was validated");
        self.queued_bytes = self.queued_bytes.checked_sub(bytes)
            .expect("queued byte accounting must not underflow");
        Some(payload)
    }

    /// Remove all pending sections in a horizontal chunk column (x, z).
    pub fn remove_columns(&mut self, columns: &[(i32, i32)]) -> usize {
        let mut removed = 0usize;
        let mut retained_bytes = 0usize;
        self.pending.retain(|payload| {
            if columns.iter().any(|&(x, z)| payload.key.0 == x && payload.key.2 == z) {
                removed += 1;
                false
            } else {
                retained_bytes = retained_bytes.checked_add(
                    payload.byte_len().expect("queued payload byte count was validated")
                ).expect("retained queue bytes cannot exceed the previous budget");
                true
            }
        });
        self.queued_bytes = retained_bytes;
        removed
    }

    pub fn clear(&mut self) {
        self.pending.clear();
        self.queued_bytes = 0;
    }
}

/// Horizon's Sides reports ranges in four-vertex quad units; GLES2 stores
/// six triangle vertices per quad. Reject arithmetic overflow before packing.
fn expand_solid_quad_range(first_quad: u32, quad_count: u32) -> Result<(u32, u32), &'static str> {
    let first = first_quad.checked_mul(6)
        .ok_or("visible Horizon solid range start overflows triangle vertices")?;
    let count = quad_count.checked_mul(6)
        .ok_or("visible Horizon solid range length overflows triangle vertices")?;
    first.checked_add(count)
        .ok_or("visible Horizon solid range end overflows triangle vertices")?;
    Ok((first, count))
}

/// Test helper returning visible solid ranges in GLES2 triangle-vertex units.
#[cfg(test)]
pub fn visible_solid_triangle_ranges(
    sides: &Sides,
    eye: [f32; 3],
) -> Result<Vec<(u32, u32)>, &'static str> {
    let mut ranges = Vec::new();
    ranges.try_reserve(sides.quads() as usize)
        .map_err(|_| "not enough memory to allocate visible Horizon solid ranges")?;
    let mut overflow = false;
    let mut append = |first_quad, quad_count| {
        match expand_solid_quad_range(first_quad, quad_count) {
            Ok(range) => ranges.push(range),
            Err(_) => overflow = true,
        }
    };
    if solid_parts_are_grouped(sides) {
        sides.visible_part_from(eye, eye[1], Part::Opaque, &mut append);
        sides.visible_part_from(eye, eye[1], Part::Cutout, &mut append);
    } else {
        sides.visible(eye, &mut append);
    }
    drop(append);
    if overflow {
        return Err("visible Horizon solid range exceeds GLES2 triangle-list limits");
    }
    Ok(ranges)
}

/// Pack a two-word partition header followed by [first, count, ...] ranges for
/// the native GLES2 upload boundary. Range values are expanded GL_TRIANGLES
/// vertices; header flag 1 means the safe opaque-first/cutout-second layout.
pub fn visible_solid_triangle_ranges_packed(
    sides: &Sides,
    eye: [f32; 3],
) -> Result<Vec<u32>, &'static str> {
    let capacity = (sides.quads() as usize)
        .checked_mul(2)
        .and_then(|count| count.checked_add(2))
        .ok_or("visible Horizon solid range capacity overflow")?;
    let mut packed = Vec::new();
    packed.try_reserve_exact(capacity)
        .map_err(|_| "not enough memory to pack visible Horizon solid ranges")?;
    // Header carried in the existing range payload: preserve the single-pass
    // fallback when the pinned mesher's overlap proof forbids reordering.
    packed.push(u32::MAX);
    let partitioned = solid_parts_are_grouped(sides);
    packed.push(u32::from(partitioned));
    let mut overflow = false;
    let mut append = |first_quad, quad_count| {
        match expand_solid_quad_range(first_quad, quad_count) {
            Ok((first, count)) => {
                packed.push(first);
                packed.push(count);
            }
            Err(_) => overflow = true,
        }
    };
    if partitioned {
        sides.visible_part_from(eye, eye[1], Part::Opaque, &mut append);
        sides.visible_part_from(eye, eye[1], Part::Cutout, &mut append);
    } else {
        sides.visible(eye, &mut append);
    }
    drop(append);
    if overflow {
        return Err("visible Horizon solid range exceeds GLES2 triangle-list limits");
    }
    Ok(packed)
}

/// Sort the expanded six-vertex triangles for each Horizon translucent quad.
/// convert_mesh() expands each original quad as (0,1,2, 2,3,0); vertices 0 and 2
/// remain the opposite corners used by Horizon's own quad-centroid sorting.
/// The caller must still order visible sections back-to-front globally.
#[cfg(test)]
pub fn sort_translucent_back_to_front(
    vertices: &mut Vec<Gles2TerrainVertex>,
    section_origin: [f32; 3],
    camera_position: [f32; 3],
) -> Result<(), &'static str> {
    if vertices.len() % 6 != 0 {
        return Err("translucent triangle list must contain complete six-vertex quads");
    }
    if section_origin.iter().chain(camera_position.iter()).any(|value| !value.is_finite()) {
        return Err("translucent sort positions must be finite");
    }
    let quad_count = vertices.len() / 6;
    let mut quads = Vec::new();
    quads.try_reserve_exact(quad_count)
        .map_err(|_| "not enough memory to allocate translucent terrain sort keys")?;
    for (index, quad) in vertices.chunks_exact(6).enumerate() {
        let mut distance_squared = 0.0f32;
        for axis in 0..3 {
            let center = (quad[0].position[axis] + quad[2].position[axis]) * 0.5;
            let delta = center + section_origin[axis] - camera_position[axis];
            distance_squared += delta * delta;
        }
        if !distance_squared.is_finite() {
            return Err("translucent quad distance is not finite");
        }
        quads.push((index, distance_squared));
    }
    // Avoid the stable sort's hidden scratch allocation on the 1 GiB target.
    // The original quad index preserves stable ordering for equal distances.
    quads.sort_unstable_by(|left, right| {
        right.1.total_cmp(&left.1).then_with(|| left.0.cmp(&right.0))
    });
    let mut sorted = Vec::new();
    sorted.try_reserve_exact(vertices.len())
        .map_err(|_| "not enough memory to reorder translucent terrain quads")?;
    for (source, _) in quads {
        sorted.extend_from_slice(&vertices[source * 6..source * 6 + 6]);
    }
    vertices.swap_with_slice(&mut sorted);
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::mesher::TerrainVertex;


    #[test]
    fn frame_v1_u64_tick_decoder_preserves_full_width_values() {
        for tick in [0, u32::MAX as u64 + 1, u64::MAX] {
            assert_eq!(decode_frame_v1_u64(&tick.to_le_bytes(), 1).unwrap(), tick);
        }
    }

    #[test]
    fn frame_v1_u64_tick_decoder_rejects_invalid_count_and_payload_size() {
        assert!(decode_frame_v1_u64(&[], 0).is_err());
        assert!(decode_frame_v1_u64(&42u64.to_le_bytes(), 2).is_err());
        assert!(decode_frame_v1_u64(&[0; 7], 1).is_err());
        assert!(decode_frame_v1_u64(&[0; 16], 1).is_err());
    }
    #[test]
    fn animation_blend_output_reuses_capacity_and_preserves_rounding() {
        let current = [0u8, 10, 100, 255];
        let next = [255u8, 110, 0, 0];
        let mut output = Vec::with_capacity(32);
        let capacity = output.capacity();
        blend_animation_rgba_into(&mut output, &current, &next, 500).unwrap();
        assert_eq!(output, vec![128, 60, 50, 128]);
        assert_eq!(output.capacity(), capacity);
        blend_animation_rgba_into(&mut output, &current, &next, 0).unwrap();
        assert_eq!(output.as_slice(), current.as_slice());
        assert_eq!(output.capacity(), capacity);
    }

    #[test]
    fn animation_blend_output_rejects_invalid_frames_without_panicking() {
        let mut output = Vec::new();
        assert!(blend_animation_rgba_into(&mut output, &[1, 2, 3], &[1, 2, 3], 0).is_err());
        assert!(blend_animation_rgba_into(&mut output, &[1, 2, 3, 4], &[1, 2, 3, 4], 1001).is_err());
    }

    #[test]
    fn animation_blend_change_detection_covers_first_upload_and_all_fields() {
        let first = FrameBlend { frame: 0, next: 1, millis: 0 };
        assert!(animation_blend_changed(None, &first), "first frame must be uploaded");
        assert!(!animation_blend_changed(Some(&first), &first), "unchanged blend must not be uploaded");
        assert!(animation_blend_changed(
            Some(&first),
            &FrameBlend { millis: 1, ..first }
        ), "interpolation progress must trigger an upload");
        assert!(animation_blend_changed(
            Some(&first),
            &FrameBlend { frame: 1, next: 0, millis: 0 }
        ), "frame indices must trigger an upload");
        assert!(animation_blend_changed(
            Some(&first),
            &FrameBlend { next: 2, ..first }
        ), "next frame index must trigger an upload");
    }

    #[test]
    fn animation_tracker_commits_only_after_successful_upload_acknowledgement() {
        let mut tracker = Gles2SpriteAnimationTracker::default();
        let blend = FrameBlend { frame: 2, next: 3, millis: 125 };
        tracker.pending_blends.push((7, blend));
        tracker.pending_commit = true;

        assert_eq!(tracker.tracked_layers(), 0);
        tracker.commit_updates();
        assert_eq!(tracker.tracked_layers(), 1);
        assert_eq!(tracker.last_blends.get(&7), Some(&blend));
        assert!(!tracker.pending_commit);
    }

    #[test]
    fn animation_tracker_abort_preserves_old_state_for_retry() {
        let mut tracker = Gles2SpriteAnimationTracker::default();
        let old = FrameBlend { frame: 0, next: 1, millis: 0 };
        let failed = FrameBlend { frame: 1, next: 2, millis: 250 };
        tracker.last_blends.insert(7, old);
        tracker.pending_blends.push((7, failed));
        tracker.pending_commit = true;

        tracker.abort_updates();
        assert_eq!(tracker.last_blends.get(&7), Some(&old));
        assert!(tracker.pending_blends.is_empty());
        assert!(!tracker.pending_commit);
    }

    #[test]
    fn animation_tracker_reset_contract_is_explicit() {
        let mut tracker = Gles2SpriteAnimationTracker::default();
        tracker.last_blends.insert(7, FrameBlend { frame: 0, next: 0, millis: 0 });
        tracker.pending_blends.push((8, FrameBlend { frame: 1, next: 1, millis: 0 }));
        tracker.pending_commit = true;
        assert_eq!(tracker.tracked_layers(), 1);
        tracker.reset();
        assert_eq!(tracker.tracked_layers(), 0);
        assert!(tracker.pending_blends.is_empty());
        assert!(!tracker.pending_commit);
    }

    #[test]
    fn animation_tracker_uploads_first_blend_skips_unchanged_and_tracks_interpolation() {
        let animation = crate::sprites::test_animation(2, 7);
        let interpolated = crate::sprites::test_clip(
            2, 7, r#"{"frametime":4,"interpolate":true,"frames":[0,1]}"#,
        );
        let active = [7];
        let mut tracker = Gles2SpriteAnimationTracker::default();
        let mut updates = Vec::new();

        tracker.collect_updates(std::slice::from_ref(&animation), 0, &active, &mut updates).unwrap();
        assert_eq!(updates.len(), 1, "first visible frame must be uploaded");
        assert_eq!(updates[0].layer, 7);
        tracker.commit_updates();

        tracker.collect_updates(std::slice::from_ref(&animation), 0, &active, &mut updates).unwrap();
        assert!(updates.is_empty(), "unchanged blend must not upload again");
        tracker.commit_updates();

        tracker.collect_updates(std::slice::from_ref(&interpolated), 1, &active, &mut updates).unwrap();
        assert_eq!(updates.len(), 1, "interpolation progress changes the atlas pixels");
        assert_eq!(interpolated.blend(1).millis, 250);
        tracker.commit_updates();

        tracker.collect_updates(std::slice::from_ref(&interpolated), 1, &active, &mut updates).unwrap();
        assert!(updates.is_empty(), "committed interpolation blend is stable");
        tracker.commit_updates();
    }

    #[test]
    fn animation_tracker_aborts_whole_batch_and_retries_every_layer_after_upload_failure() {
        let animations = [
            crate::sprites::test_animation(2, 3),
            crate::sprites::test_animation(2, 7),
        ];
        let active = [3, 7];
        let mut tracker = Gles2SpriteAnimationTracker::default();
        let mut updates = Vec::new();

        tracker.collect_updates(&animations, 0, &active, &mut updates).unwrap();
        assert_eq!(updates.iter().map(|update| update.layer).collect::<Vec<_>>(), vec![3, 7]);
        // Simulate the checked GL path accepting layer 3 and failing layer 7.
        let upload = updates.iter().try_for_each(|update| {
            if update.layer == 7 { Err("simulated GLES2 atlas upload failure") } else { Ok(()) }
        });
        assert_eq!(upload, Err("simulated GLES2 atlas upload failure"));
        tracker.abort_updates();

        tracker.collect_updates(&animations, 0, &active, &mut updates).unwrap();
        assert_eq!(updates.len(), 2, "all uncommitted layers must be retried");
        assert_eq!(updates.iter().map(|update| update.layer).collect::<Vec<_>>(), vec![3, 7]);
        tracker.commit_updates();

        tracker.collect_updates(&animations, 0, &active, &mut updates).unwrap();
        assert!(updates.is_empty(), "the complete successful retry is acknowledged");
        tracker.commit_updates();
    }

    #[test]
    fn animation_tracker_reset_after_resource_pack_layout_replacement_forces_first_upload() {
        let animation = crate::sprites::test_animation(2, 7);
        let active = [7];
        let mut tracker = Gles2SpriteAnimationTracker::default();
        let mut updates = Vec::new();

        tracker.collect_updates(std::slice::from_ref(&animation), 0, &active, &mut updates).unwrap();
        tracker.commit_updates();
        tracker.collect_updates(std::slice::from_ref(&animation), 0, &active, &mut updates).unwrap();
        assert!(updates.is_empty());
        tracker.commit_updates();

        tracker.reset();
        tracker.collect_updates(std::slice::from_ref(&animation), 0, &active, &mut updates).unwrap();
        assert_eq!(updates.len(), 1, "new atlas layout must upload the initial animation blend");
        tracker.commit_updates();
    }

    #[test]
    fn animation_tracker_does_not_acknowledge_inactive_layers() {
        let animations = [
            crate::sprites::test_animation(2, 3),
            crate::sprites::test_animation(2, 7),
        ];
        let active = [7];
        let mut tracker = Gles2SpriteAnimationTracker::default();
        let mut updates = Vec::new();
        tracker.collect_updates(&animations, 0, &active, &mut updates).unwrap();
        assert_eq!(updates.len(), 1);
        assert_eq!(updates[0].layer, 7);
        tracker.commit_updates();
        assert_eq!(tracker.tracked_layers(), 1);
    }
    #[test]
    fn packed_solid_ranges_match_native_triangle_vertex_units() {
        let packed = visible_solid_triangle_ranges_packed(&Sides::unsorted(3), [0.0; 3]).unwrap();
        assert_eq!(packed, vec![u32::MAX, 0, 0, 18]);
    }

    struct ResetTerrainGrouping;
    static TERRAIN_GROUPING_TEST_LOCK: std::sync::Mutex<()> = std::sync::Mutex::new(());
    impl Drop for ResetTerrainGrouping {
        fn drop(&mut self) {
            crate::mesher::group_parts(false);
        }
    }

    fn terrain_test_quad(x: f32, layer: u16) -> [TerrainVertex; 4] {
        [
            TerrainVertex::new([x, 0.0, 0.0], [0.0, 0.0], layer, u32::MAX, 0),
            TerrainVertex::new([x + 1.0, 0.0, 0.0], [1.0, 0.0], layer, u32::MAX, 0),
            TerrainVertex::new([x + 1.0, 1.0, 0.0], [1.0, 1.0], layer, u32::MAX, 0),
            TerrainVertex::new([x, 1.0, 0.0], [0.0, 1.0], layer, u32::MAX, 0),
        ]
    }

    #[test]
    fn converts_safe_grouped_quads_into_distinct_opaque_and_cutout_batches() {
        let _lock = TERRAIN_GROUPING_TEST_LOCK.lock().unwrap();
        crate::mesher::group_parts(true);
        let _reset_grouping = ResetTerrainGrouping;
        let mut solid = terrain_test_quad(0.0, 0x8000).to_vec();
        solid.extend(terrain_test_quad(2.0, 0));
        let mut mesh = SectionMesh { solid, ..Default::default() };
        mesh.sort_solid();
        assert!(mesh.sides.can_partition());
        assert!(solid_parts_are_grouped(&mesh.sides));

        let converted = convert_mesh(&mesh, &AtlasGrid::new(16, 1, 4096).unwrap()).unwrap();
        assert!(converted.partitioned);
        assert_eq!(converted.opaque.len(), 6);
        assert_eq!(converted.cutout.len(), 6);
        assert!(converted.solid.is_empty());
    }

    #[test]
    fn preserves_legacy_order_when_cutout_overlap_makes_partition_unsafe() {
        let _lock = TERRAIN_GROUPING_TEST_LOCK.lock().unwrap();
        crate::mesher::group_parts(true);
        let _reset_grouping = ResetTerrainGrouping;
        let mut solid = terrain_test_quad(0.0, 0).to_vec();
        solid.extend(terrain_test_quad(0.0, 0x8000));
        let mut mesh = SectionMesh { solid, ..Default::default() };
        mesh.sort_solid();
        assert!(!mesh.sides.can_partition());

        let converted = convert_mesh(&mesh, &AtlasGrid::new(16, 1, 4096).unwrap()).unwrap();
        assert!(!converted.partitioned);
        assert_eq!(converted.solid.len(), 12);
        assert_eq!(converted.solid[0].opaque_layer, 0.0);
        assert_eq!(converted.solid[6].opaque_layer, 1.0);
        assert!(converted.opaque.is_empty());
        assert!(converted.cutout.is_empty());
    }

    #[test]
    fn solid_quad_range_expansion_rejects_u32_overflow() {
        assert_eq!(expand_solid_quad_range(3, 2).unwrap(), (18, 12));
        assert!(expand_solid_quad_range(u32::MAX, 1).is_err());
        assert!(expand_solid_quad_range(1, u32::MAX).is_err());
        assert!(expand_solid_quad_range(u32::MAX / 6, 1).is_err());
    }

    fn test_payload(key: (i32, i32, i32), vertex_count: usize) -> Gles2SectionPayload {
        Gles2SectionPayload {
            key,
            geometry: Gles2TerrainMesh {
                solid: vec![Gles2TerrainVertex {
                    position: [0.0; 3], uv: [0.0; 2], atlas_origin: [0.0; 2],
                    atlas_scale: [1.0; 2], color: [255; 4], emission: 0,
                    material_flags: 0, light: [0; 2], opaque_layer: 0.0,
                }; vertex_count],
                ..Default::default()
            },
            visibility: 0,
            block_entities: Vec::new(),
            lights: Vec::new(),
            sprite_layers: Vec::new(),
            bounds: None,
            keep: false,
        }
    }

    #[test]
    fn queue_generation_discards_old_window_work_and_rejects_stale_producers() {
        let mut queue = Gles2SectionQueue::new(8192);
        assert_eq!(queue.generation(), 0);
        assert!(matches!(
            queue.enqueue_for_generation(0, test_payload((1, 0, 1), 1)),
            Ok(None)
        ));
        let old_bytes = queue.queued_bytes();
        assert!(old_bytes > 0);

        queue.advance_generation(1).unwrap();
        assert_eq!(queue.generation(), 1);
        assert!(queue.is_empty());
        assert_eq!(queue.queued_bytes(), 0);

        let stale = match queue.enqueue_for_generation(0, test_payload((2, 0, 2), 1)) {
            Err(payload) => payload,
            Ok(_) => panic!("stale window generation must never enter the upload queue"),
        };
        assert_eq!(stale.key, (2, 0, 2));
        assert!(queue.is_empty());

        assert!(matches!(
            queue.enqueue_for_generation(1, test_payload((3, 0, 3), 1)),
            Ok(None)
        ));
        assert_eq!(queue.len(), 1);
        assert!(queue.advance_generation(1).is_err());
        assert!(queue.advance_generation(0).is_err());
        assert_eq!(queue.generation(), 1);
        assert_eq!(queue.len(), 1);
    }

    #[test]
    fn queue_caps_distinct_pending_sections_and_still_coalesces_at_capacity() {
        let mut queue = Gles2SectionQueue::new(usize::MAX);
        for index in 0..MAX_PENDING_SECTIONS {
            assert!(matches!(
                queue.enqueue(test_payload((index as i32, 0, 0), 0)),
                Ok(None)
            ));
        }
        assert_eq!(queue.len(), MAX_PENDING_SECTIONS);
        let rejected = match queue.enqueue(test_payload((MAX_PENDING_SECTIONS as i32, 0, 0), 0)) {
            Err(payload) => payload,
            Ok(_) => panic!("queue must reject a new key after reaching its entry cap"),
        };
        assert_eq!(rejected.key, (MAX_PENDING_SECTIONS as i32, 0, 0));
        assert_eq!(queue.len(), MAX_PENDING_SECTIONS);

        let replaced = match queue.enqueue(test_payload((0, 0, 0), 0)) {
            Ok(Some(payload)) => payload,
            _ => panic!("queue must continue coalescing an existing key at capacity"),
        };
        assert_eq!(replaced.key, (0, 0, 0));
        assert_eq!(queue.len(), MAX_PENDING_SECTIONS);
    }

    #[test]
    fn queue_replaces_pending_section_and_moves_latest_update_to_back() {
        let first = test_payload((1, 2, 3), 1);
        let second = test_payload((4, 5, 6), 1);
        let replacement = test_payload((1, 2, 3), 2);
        let mut queue = Gles2SectionQueue::new(4096);
        assert!(matches!(queue.enqueue(first), Ok(None)));
        assert!(matches!(queue.enqueue(second), Ok(None)));
        let replaced = match queue.enqueue(replacement) { Ok(Some(payload)) => payload, _ => panic!("expected replaced section") };
        assert_eq!(replaced.key, (1, 2, 3));
        assert_eq!(queue.len(), 2);
        assert_eq!(queue.pop_front().map(|payload| payload.key), Some((4, 5, 6)));
        assert_eq!(queue.pop_front().map(|payload| payload.key), Some((1, 2, 3)));
        assert!(queue.is_empty());
        assert_eq!(queue.queued_bytes(), 0);
    }

    #[test]
    fn queue_rejects_over_budget_payload_without_dropping_existing_update() {
        let existing = test_payload((1, 2, 3), 1);
        let bytes = existing.byte_len().unwrap();
        let mut queue = Gles2SectionQueue::new(bytes);
        assert!(matches!(queue.enqueue(existing), Ok(None)));
        let rejected = match queue.enqueue(test_payload((4, 5, 6), 1)) { Err(payload) => payload, Ok(_) => panic!("expected budget rejection") };
        assert_eq!(rejected.key, (4, 5, 6));
        assert_eq!(queue.len(), 1);
        assert_eq!(queue.queued_bytes(), bytes);
        assert_eq!(queue.pop_front().map(|payload| payload.key), Some((1, 2, 3)));
    }

    #[test]
    fn queue_replacement_budget_is_atomic_when_new_payload_is_too_large() {
        let existing = test_payload((1, 2, 3), 1);
        let bytes = existing.byte_len().unwrap();
        let mut queue = Gles2SectionQueue::new(bytes);
        assert!(matches!(queue.enqueue(existing), Ok(None)));
        let rejected = match queue.enqueue(test_payload((1, 2, 3), 2)) { Err(payload) => payload, Ok(_) => panic!("expected replacement rejection") };
        assert_eq!(rejected.key, (1, 2, 3));
        assert_eq!(queue.len(), 1);
        assert_eq!(queue.queued_bytes(), bytes);
        assert_eq!(queue.pop_front().map(|payload| payload.geometry.solid.len()), Some(1));
    }

    #[test]
    fn queue_removes_unloaded_sections_and_horizontal_columns() {
        let mut queue = Gles2SectionQueue::new(8192);
        assert!(matches!(queue.enqueue(test_payload((1, 0, 2), 1)), Ok(None)));
        assert!(matches!(queue.enqueue(test_payload((1, 1, 2), 1)), Ok(None)));
        assert!(matches!(queue.enqueue(test_payload((3, 0, 4), 1)), Ok(None)));
        assert_eq!(queue.remove_section((3, 0, 4)).map(|payload| payload.key), Some((3, 0, 4)));
        assert_eq!(queue.remove_columns(&[(1, 2)]), 2);
        assert!(queue.is_empty());
        assert_eq!(queue.queued_bytes(), 0);
    }

    #[test]
    fn queue_front_budget_reports_the_next_complete_payload() {
        let payload = test_payload((1, 0, 1), 2);
        let bytes = payload.byte_len().unwrap();
        let mut queue = Gles2SectionQueue::new(8192);
        assert!(queue.front_bytes().is_none());
        assert!(!queue.front_fits_budget(usize::MAX));
        assert!(matches!(queue.enqueue(payload), Ok(None)));
        assert_eq!(queue.front_bytes(), Some(bytes));
        assert!(queue.front_fits_budget(bytes));
        assert!(!queue.front_fits_budget(bytes - 1));
    }

    #[test]
    fn budgeted_drain_preserves_fifo_and_byte_accounting() {
        let first = test_payload((1, 0, 1), 1);
        let second = test_payload((2, 0, 2), 2);
        let third = test_payload((3, 0, 3), 1);
        let first_bytes = first.byte_len().unwrap();
        let second_bytes = second.byte_len().unwrap();
        let mut queue = Gles2SectionQueue::new(8192);
        assert!(matches!(queue.enqueue(first), Ok(None)));
        assert!(matches!(queue.enqueue(second), Ok(None)));
        assert!(matches!(queue.enqueue(third), Ok(None)));

        let drained = queue.drain_budgeted(first_bytes + second_bytes, 8).unwrap();
        assert_eq!(drained.len(), 2);
        assert_eq!(drained[0].key, (1, 0, 1));
        assert_eq!(drained[1].key, (2, 0, 2));
        assert_eq!(queue.len(), 1);
        assert_eq!(queue.queued_bytes(), queue.front_bytes().unwrap());
        assert_eq!(queue.pop_front().map(|payload| payload.key), Some((3, 0, 3)));
        assert_eq!(queue.queued_bytes(), 0);
    }

    #[test]
    fn budgeted_drain_never_splits_or_skips_an_oversized_front_payload() {
        let large = test_payload((1, 0, 1), 8);
        let small = test_payload((2, 0, 2), 0);
        let large_bytes = large.byte_len().unwrap();
        let mut queue = Gles2SectionQueue::new(8192);
        assert!(matches!(queue.enqueue(large), Ok(None)));
        assert!(matches!(queue.enqueue(small), Ok(None)));

        let drained = queue.drain_budgeted(large_bytes - 1, 8).unwrap();
        assert!(drained.is_empty());
        assert_eq!(queue.len(), 2);
        assert_eq!(queue.front_bytes(), Some(large_bytes));
        assert_eq!(queue.pop_front().map(|payload| payload.key), Some((1, 0, 1)));
    }

    #[test]
    fn budgeted_drain_obeys_section_count_even_with_remaining_bytes() {
        let mut queue = Gles2SectionQueue::new(8192);
        for index in 0..4 {
            assert!(matches!(
                queue.enqueue(test_payload((index, 0, 0), 0)),
                Ok(None)
            ));
        }
        let drained = queue.drain_budgeted(8192, 2).unwrap();
        assert_eq!(drained.len(), 2);
        assert_eq!(drained[0].key, (0, 0, 0));
        assert_eq!(drained[1].key, (1, 0, 0));
        assert_eq!(queue.len(), 2);
    }

    #[test]
    fn budgeted_drain_zero_limits_are_noops() {
        let mut queue = Gles2SectionQueue::new(8192);
        assert!(matches!(
            queue.enqueue(test_payload((1, 0, 1), 1)),
            Ok(None)
        ));
        let bytes = queue.queued_bytes();
        assert!(queue.drain_budgeted(0, 8).unwrap().is_empty());
        assert!(queue.drain_budgeted(8192, 0).unwrap().is_empty());
        assert_eq!(queue.len(), 1);
        assert_eq!(queue.queued_bytes(), bytes);
    }

    #[test]
    fn budgeted_drain_generation_reset_cannot_leak_old_window_payloads() {
        let mut queue = Gles2SectionQueue::new(8192);
        assert!(matches!(
            queue.enqueue_for_generation(0, test_payload((1, 0, 1), 1)),
            Ok(None)
        ));
        assert_eq!(queue.drain_budgeted(8192, 1).unwrap().len(), 1);
        assert!(matches!(
            queue.enqueue_for_generation(0, test_payload((2, 0, 2), 1)),
            Ok(None)
        ));
        queue.advance_generation(1).unwrap();
        assert!(queue.drain_budgeted(8192, 8).unwrap().is_empty());
        assert_eq!(queue.queued_bytes(), 0);
        assert!(matches!(
            queue.enqueue_for_generation(0, test_payload((3, 0, 3), 1)),
            Err(_)
        ));
    }

    #[test]
    fn queue_accounts_bytes_after_pop_remove_and_clear() {
        let mut queue = Gles2SectionQueue::new(8192);
        assert!(matches!(queue.enqueue(test_payload((1, 0, 1), 1)), Ok(None)));
        assert!(matches!(queue.enqueue(test_payload((2, 0, 2), 2)), Ok(None)));
        assert!(queue.queued_bytes() > 0);
        let _ = queue.pop_front();
        assert!(queue.queued_bytes() > 0);
        queue.clear();
        assert_eq!(queue.len(), 0);
        assert_eq!(queue.queued_bytes(), 0);
    }

    #[test]
    fn payload_budget_includes_inline_payload_and_vector_descriptors() {
        let payload = test_payload((7, 0, 7), 0);
        assert!(payload.byte_len().unwrap() >= std::mem::size_of::<Gles2SectionPayload>());
    }

    #[test]
    fn payload_budget_counts_reserved_capacity_not_only_live_vertices() {
        let mut payload = test_payload((9, 0, 9), 1);
        let live_bytes = payload.byte_len().unwrap();
        payload.geometry.solid.reserve(256);
        let reserved_bytes = payload.byte_len().unwrap();
        assert!(reserved_bytes > live_bytes);

        let mut queue = Gles2SectionQueue::new(live_bytes);
        let rejected = match queue.enqueue(payload) {
            Err(payload) => payload,
            Ok(_) => panic!("queue must reject a payload whose reserved buffers exceed its budget"),
        };
        assert!(rejected.byte_len().unwrap() > queue.max_bytes());
        assert!(queue.is_empty());
        assert_eq!(queue.queued_bytes(), 0);
    }

    #[test]
    fn sorts_translucent_quad_triangle_groups_back_to_front_using_world_positions() {
        let quad = |z| [
            Gles2TerrainVertex {
                position: [0.0, 0.0, z], uv: [0.0; 2], atlas_origin: [0.0; 2],
                atlas_scale: [1.0; 2], color: [255; 4], emission: 0,
                material_flags: 0, light: [0; 2], opaque_layer: 0.0,
            },
            Gles2TerrainVertex {
                position: [1.0, 0.0, z], uv: [0.0; 2], atlas_origin: [0.0; 2],
                atlas_scale: [1.0; 2], color: [255; 4], emission: 0,
                material_flags: 0, light: [0; 2], opaque_layer: 0.0,
            },
            Gles2TerrainVertex {
                position: [1.0, 1.0, z], uv: [0.0; 2], atlas_origin: [0.0; 2],
                atlas_scale: [1.0; 2], color: [255; 4], emission: 0,
                material_flags: 0, light: [0; 2], opaque_layer: 0.0,
            },
            Gles2TerrainVertex {
                position: [0.0, 1.0, z], uv: [0.0; 2], atlas_origin: [0.0; 2],
                atlas_scale: [1.0; 2], color: [255; 4], emission: 0,
                material_flags: 0, light: [0; 2], opaque_layer: 0.0,
            },
        ];
        let expand = |q: [Gles2TerrainVertex; 4]| [q[0], q[1], q[2], q[2], q[3], q[0]];
        let mut vertices = expand(quad(2.0)).into_iter().chain(expand(quad(8.0))).collect();
        sort_translucent_back_to_front(&mut vertices, [100.0, 0.0, 0.0], [100.0, 0.0, 0.0]).unwrap();
        assert!(vertices[..6].iter().all(|v| v.position[2] == 8.0));
        assert!(vertices[6..].iter().all(|v| v.position[2] == 2.0));
    }

    #[test]
    fn translucent_sort_keeps_original_order_for_equal_distances() {
        let make_quad = |x: f32| {
            let vertex = Gles2TerrainVertex {
                position: [x, 0.0, 0.0], uv: [0.0; 2], atlas_origin: [0.0; 2],
                atlas_scale: [1.0; 2], color: [255; 4], emission: 0,
                material_flags: 0, light: [0; 2], opaque_layer: 0.0,
            };
            [vertex; 6]
        };
        let mut vertices = make_quad(-1.0).into_iter()
            .chain(make_quad(1.0)).collect::<Vec<_>>();
        sort_translucent_back_to_front(&mut vertices, [0.0; 3], [0.0; 3]).unwrap();
        assert!(vertices[..6].iter().all(|vertex| vertex.position[0] == -1.0));
        assert!(vertices[6..].iter().all(|vertex| vertex.position[0] == 1.0));
    }

    #[test]
    fn rejects_incomplete_or_non_finite_translucent_geometry() {
        let vertex = Gles2TerrainVertex {
            position: [0.0; 3], uv: [0.0; 2], atlas_origin: [0.0; 2],
            atlas_scale: [1.0; 2], color: [255; 4], emission: 0,
            material_flags: 0, light: [0; 2], opaque_layer: 0.0,
        };
        assert!(sort_translucent_back_to_front(&mut vec![vertex; 5], [0.0; 3], [0.0; 3]).is_err());
        assert!(sort_translucent_back_to_front(&mut Vec::new(), [f32::NAN, 0.0, 0.0], [0.0; 3]).is_err());
    }

    #[test]
    fn rejects_non_finite_horizon_positions_and_overflowed_uvs() {
        let atlas = AtlasGrid::new(16, 1, 4096).unwrap();
        let invalid_position = TerrainVertex::new(
            [f32::NAN, 0.0, 0.0], [0.0, 0.0], 0, u32::MAX, 0,
        );
        assert!(convert_vertex(&invalid_position, &atlas).is_err());

        let overflowing_uv = TerrainVertex::new(
            [0.0; 3], [1.0, 0.0], 0, u32::MAX, 0,
        );
        assert!(convert_vertex_with_uv_step(&overflowing_uv, &atlas, f32::MAX).is_err());
    }

    #[test]
    fn converts_horizon_quads_to_gles2_triangle_lists_with_original_winding() {
        let atlas = AtlasGrid::new(16, 1, 4096).unwrap();
        let make = |x, y| TerrainVertex::new([x, y, 0.0], [x, y], 0, u32::MAX, 0);
        let quad = [make(0.0, 0.0), make(1.0, 0.0), make(1.0, 1.0), make(0.0, 1.0)];
        let sides = Sides::unsorted(1);
        let mesh = SectionMesh {
            solid: quad.to_vec(),
            sides,
            translucent: quad.to_vec(),
            ..Default::default()
        };
        let converted = convert_mesh(&mesh, &atlas).unwrap();
        assert_eq!(converted.sides, sides);
        assert_eq!(converted.solid.len(), 6);
        assert_eq!(converted.translucent.len(), 6);
        let positions: Vec<_> = converted.solid.iter().map(|v| v.position).collect();
        assert_eq!(positions, vec![
            [0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [1.0, 1.0, 0.0],
            [1.0, 1.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 0.0],
        ]);
    }


    #[test]
    fn section_payload_preserves_horizon_identity_and_non_geometry_metadata() {
        let atlas = AtlasGrid::new(16, 1, 4096).unwrap();
        let mesh = SectionMesh {
            visibility: 0x1234,
            block_entities: vec![([1, 2, 3], 44)],
            lights: vec![([4, 5, 6], 55)],
            sprite_layers: vec![0],
            bounds: Some([
                glam::Vec3::new(1.0, 2.0, 3.0),
                glam::Vec3::new(4.0, 5.0, 6.0),
            ]),
            keep: true,
            ..Default::default()
        };
        let payload = convert_section((7, 8, 9), &mesh, &atlas, 1.0 / crate::mesher::UV_STEPS).unwrap();
        assert_eq!(payload.key, (7, 8, 9));
        assert_eq!(payload.visibility, 0x1234);
        assert_eq!(payload.block_entities, vec![([1, 2, 3], 44)]);
        assert_eq!(payload.lights, vec![([4, 5, 6], 55)]);
        assert_eq!(payload.sprite_layers, vec![0]);
        assert_eq!(payload.bounds, Some([[1.0, 2.0, 3.0], [4.0, 5.0, 6.0]]));
        assert!(payload.keep);
        assert!(payload.byte_len().unwrap() >= 64);
    }

    #[test]
    fn converts_horizon_visible_quad_ranges_to_triangle_vertex_ranges() {
        let sides = Sides::unsorted(3);
        let ranges = visible_solid_triangle_ranges(&sides, [0.0, 0.0, 0.0]).unwrap();
        assert_eq!(ranges, vec![(0, 18)]);
        let sides = Sides::default();
        assert!(visible_solid_triangle_ranges(&sides, [0.0; 3]).unwrap().is_empty());
    }

    #[test]
    fn replaces_stale_side_ranges_when_solid_quad_count_changes() {
        let atlas = AtlasGrid::new(16, 1, 4096).unwrap();
        let vertex = TerrainVertex::new([0.0; 3], [0.0; 2], 0, u32::MAX, 0);
        let mesh = SectionMesh {
            solid: vec![vertex; 8],
            sides: Sides::unsorted(1),
            ..Default::default()
        };
        let converted = convert_mesh(&mesh, &atlas).unwrap();
        assert_eq!(converted.sides, Sides::unsorted(2));
        assert_eq!(visible_solid_triangle_ranges(&converted.sides, [0.0; 3]).unwrap(), vec![(0, 12)]);
    }

    #[test]
    fn rejects_meshes_with_incomplete_horizon_quads() {
        let atlas = AtlasGrid::new(16, 1, 4096).unwrap();
        let vertex = TerrainVertex::new([0.0; 3], [0.0; 2], 0, u32::MAX, 0);
        let mesh = SectionMesh { solid: vec![vertex; 3], ..Default::default() };
        assert!(convert_mesh(&mesh, &atlas).is_err());
    }

    #[test]
    fn vertex_layout_matches_gles2_attribute_contract() {
        assert_eq!(std::mem::offset_of!(Gles2TerrainVertex, position), 0);
        assert_eq!(std::mem::offset_of!(Gles2TerrainVertex, uv), 12);
        assert_eq!(std::mem::offset_of!(Gles2TerrainVertex, atlas_origin), 20);
        assert_eq!(std::mem::offset_of!(Gles2TerrainVertex, atlas_scale), 28);
        assert_eq!(std::mem::offset_of!(Gles2TerrainVertex, color), 36);
        assert_eq!(std::mem::offset_of!(Gles2TerrainVertex, emission), 40);
        assert_eq!(std::mem::offset_of!(Gles2TerrainVertex, material_flags), 41);
        assert_eq!(std::mem::offset_of!(Gles2TerrainVertex, light), 42);
        assert_eq!(std::mem::offset_of!(Gles2TerrainVertex, opaque_layer), 44);
        assert_eq!(std::mem::size_of::<Gles2TerrainVertex>(), 48);
    }

    #[test]
    fn decodes_horizon_fluid_face_nibble_without_misclassifying_other_materials() {
        for face in 0u8..6 {
            assert_eq!(decode_material_flags((8 + face) << 4).fluid_face, Some(face));
        }
        assert_eq!(decode_material_flags(0x70).fluid_face, None);
        assert_eq!(decode_material_flags(0xE0).fluid_face, None);
        assert_eq!(decode_material_flags(0xF0).fluid_face, None);
    }

    #[test]
    fn atlas_grid_fits_layer_count_inside_texture_limit() {
        let atlas = AtlasGrid::new(16, 300, 4096).unwrap();
        assert_eq!((atlas.columns, atlas.rows), (18, 17));
        assert_eq!((atlas.cell_size, atlas.width, atlas.height), (18, 324, 306));
        assert_eq!(atlas.tile(0).unwrap().0, [1.0 / 324.0, 1.0 / 306.0]);
        assert_eq!(atlas.tile(17).unwrap().0, [307.0 / 324.0, 1.0 / 306.0]);
        assert_eq!(atlas.tile(18).unwrap().0, [1.0 / 324.0, 19.0 / 306.0]);
        assert_eq!(atlas.tile(0).unwrap().1, [16.0 / 324.0, 16.0 / 306.0]);
        assert!(AtlasGrid::new(4097, 1, 4096).is_err());
        assert!(AtlasGrid::new(16, 65536, 4096).is_err());
    }

    #[test]
    fn packs_layer_major_rgba_pixels_into_compact_atlas_tiles() {
        let atlas = AtlasGrid::new(2, 3, 8).unwrap();
        let pixels = [
            1, 1, 1, 255, 1, 1, 1, 255,
            1, 1, 1, 255, 1, 1, 1, 255,
            2, 2, 2, 255, 2, 2, 2, 255,
            2, 2, 2, 255, 2, 2, 2, 255,
            3, 3, 3, 255, 3, 3, 3, 255,
            3, 3, 3, 255, 3, 3, 3, 255,
        ];
        let packed = atlas.pack_rgba(&pixels).unwrap();
        assert_eq!((atlas.cell_size, atlas.width, atlas.height), (4, 8, 8));
        assert_eq!(packed.len(), 8 * 8 * 4);
        let pixel = |x: usize, y: usize| &packed[(y * 8 + x) * 4..(y * 8 + x + 1) * 4];
        assert_eq!(pixel(1, 1), &[1, 1, 1, 255]);
        assert_eq!(pixel(0, 0), &[1, 1, 1, 255]);
        assert_eq!(pixel(3, 3), &[1, 1, 1, 255]);
        assert_eq!(pixel(5, 1), &[2, 2, 2, 255]);
        assert_eq!(pixel(4, 0), &[2, 2, 2, 255]);
        assert_eq!(pixel(1, 5), &[3, 3, 3, 255]);
        assert_eq!(pixel(0, 7), &[3, 3, 3, 255]);
        assert!(atlas.pack_rgba(&pixels[..pixels.len() - 1]).is_err());
    }

    #[test]
    fn duplicates_each_sprite_edge_into_its_filtering_gutter() {
        let atlas = AtlasGrid::new(2, 1, 8).unwrap();
        let pixels = [
            10, 0, 0, 255, 20, 0, 0, 255,
            30, 0, 0, 255, 40, 0, 0, 255,
        ];
        let packed = atlas.pack_rgba(&pixels).unwrap();
        let pixel = |x: usize, y: usize| &packed[(y * atlas.width as usize + x) * 4..][..4];
        assert_eq!(pixel(0, 0), &[10, 0, 0, 255]);
        assert_eq!(pixel(1, 0), &[10, 0, 0, 255]);
        assert_eq!(pixel(2, 0), &[20, 0, 0, 255]);
        assert_eq!(pixel(3, 0), &[20, 0, 0, 255]);
        assert_eq!(pixel(0, 3), &[30, 0, 0, 255]);
        assert_eq!(pixel(1, 3), &[30, 0, 0, 255]);
        assert_eq!(pixel(2, 3), &[40, 0, 0, 255]);
        assert_eq!(pixel(3, 3), &[40, 0, 0, 255]);
        assert_eq!(atlas.tile(0).unwrap().0, [1.0 / 4.0, 1.0 / 4.0]);
        assert_eq!(atlas.tile(0).unwrap().1, [2.0 / 4.0, 2.0 / 4.0]);
    }

    #[test]
    fn blends_animated_rgba_frames_with_horizon_integer_rounding() {
        let current = [0, 20, 100, 255, 10, 40, 90, 200];
        let next = [255, 80, 0, 0, 110, 140, 190, 0];
        assert_eq!(
            blend_animation_rgba(&current, &next, 0).unwrap(),
            current
        );
        assert_eq!(
            blend_animation_rgba(&current, &next, 500).unwrap(),
            [128, 50, 50, 128, 60, 90, 140, 100]
        );
        assert_eq!(
            blend_animation_rgba(&current, &next, 1000).unwrap(),
            next
        );
        assert!(blend_animation_rgba(&current, &next[..4], 500).is_err());
        assert!(blend_animation_rgba(&current, &next, 1001).is_err());
        assert!(blend_animation_rgba(&current[..7], &next[..7], 500).is_err());
    }

    #[test]
    fn updates_one_animated_atlas_layer_and_all_filtering_gutters() {
        let atlas = AtlasGrid::new(2, 2, 8).unwrap();
        let initial = [1u8; 32];
        let mut packed = atlas.pack_rgba(&initial).unwrap();
        let animated = [
            10, 0, 0, 255, 20, 0, 0, 255,
            30, 0, 0, 255, 40, 0, 0, 255,
        ];
        atlas.update_layer_rgba(&mut packed, 1, &animated).unwrap();
        let pixel = |x: usize, y: usize| {
            &packed[(y * atlas.width as usize + x) * 4..][..4]
        };
        let cell_x = atlas.cell_size as usize;
        assert_eq!(pixel(cell_x, 0), &[10, 0, 0, 255]);
        assert_eq!(pixel(cell_x + 1, 1), &[10, 0, 0, 255]);
        assert_eq!(pixel(cell_x + 2, 1), &[20, 0, 0, 255]);
        assert_eq!(pixel(cell_x + 3, 1), &[20, 0, 0, 255]);
        assert_eq!(pixel(cell_x, 2), &[30, 0, 0, 255]);
        assert_eq!(pixel(cell_x + 3, 3), &[40, 0, 0, 255]);
        assert_eq!(pixel(1, 1), &[1, 1, 1, 1]);
        assert!(atlas.update_layer_rgba(&mut packed, 2, &animated).is_err());
        assert!(atlas.update_layer_rgba(&mut packed, 1, &animated[..15]).is_err());
        let truncated_len = packed.len() - 1;
        assert!(atlas.update_layer_rgba(&mut packed[..truncated_len], 1, &animated).is_err());
    }

    #[test]
    fn converts_packed_vertex_without_integer_attributes() {
        let atlas = AtlasGrid::new(16, 300, 4096).unwrap();
        let vertex = TerrainVertex::new(
            [1.25, 2.5, 3.75],
            [0.25, 1.5],
            0x8000 | 256,
            0x4433_2211,
            0xABCD,
        );
        let converted = convert_vertex(&vertex, &atlas).unwrap();
        assert_eq!(converted.position, [1.25, 2.5, 3.75]);
        assert_eq!(converted.uv, [0.25, 1.5]);
        // Layer 256 occupies column 4, row 14; origin excludes the duplicated gutter.
        assert_eq!(converted.atlas_origin, [73.0 / 324.0, 253.0 / 306.0]);
        assert_eq!(converted.atlas_scale, [16.0 / 324.0, 16.0 / 306.0]);
        assert_eq!(converted.color, [0x11, 0x22, 0x33, 0x44]);
        assert_eq!(converted.emission, 11);
        assert_eq!(converted.material_flags, 4);
        assert_eq!(converted.light, [0xCD, 0xAB]);
        assert_eq!(converted.opaque_layer, 1.0);
    }

    #[test]
    fn preserves_distant_tile_uv_step_separately_from_section_uvs() {
        let atlas = AtlasGrid::new(16, 1, 4096).unwrap();
        let tiled = TerrainVertex::tiled([0.0; 3], [32.0, 64.0], 0, u32::MAX, 0);
        let section = convert_vertex(&tiled, &atlas).unwrap();
        let distant = convert_vertex_with_uv_step(&tiled, &atlas, 1.0 / crate::mesher::TILED_UV_STEPS).unwrap();
        assert_eq!(section.uv, [1.0 / 32.0, 1.0 / 16.0]);
        assert_eq!(distant.uv, [32.0, 64.0]);
    }

    #[test]
    fn rejects_layers_outside_the_uploaded_texture_set() {
        let atlas = AtlasGrid::new(16, 2, 4096).unwrap();
        let vertex = TerrainVertex::new([0.0; 3], [0.0; 2], 2, u32::MAX, 0);
        assert!(convert_vertex(&vertex, &atlas).is_err());
    }
}
'''
if adapter.exists():
    existing = adapter.read_text(encoding="utf-8")
    # The checked-in Horizon 0.7.8 vendor snapshot still contains the exact
    # pre-cfg(test) CPU reference adapter. Upgrade only that known byte-for-byte
    # source (after universal-newline decoding); never replace an unknown local
    # implementation merely because the generated module has the same name.
    legacy_adapter_sha256 = "8daf562d8e82b7a96e56139ff66c49106c2b3b626d4d949fcdfca6d1da514ec6"
    if existing != adapter_source and hashlib.sha256(existing.encode("utf-8")).hexdigest() == legacy_adapter_sha256:
        existing = adapter_source
    elif existing != adapter_source and "pub fn visible_solid_triangle_ranges_packed(" in existing:
        old_reserve = "packed.try_reserve(capacity)"
        if existing.count(old_reserve) == 1:
            existing = existing.replace(old_reserve, "packed.try_reserve_exact(capacity)", 1)
    if existing != adapter_source:
        raise SystemExit("gles2_terrain.rs already exists with different content; refusing overwrite")
    if adapter.read_text(encoding="utf-8") != existing:
        adapter.write_text(existing, encoding="utf-8")
else:
    adapter.write_text(adapter_source, encoding="utf-8")
print("Installed GLES2 terrain helpers and test-only CPU reference models.")
