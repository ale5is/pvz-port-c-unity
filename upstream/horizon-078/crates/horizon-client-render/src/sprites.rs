//! Shared nearest-sampled sprite array for block and item textures.
use crate::Result;
use horizon_assets::animation::{AnimationClip, AnimationMetadata};
use std::{
    collections::{BTreeMap, HashMap},
    fs::{self, File},
    io::BufReader,
    path::Path,
    sync::Arc,
};

#[derive(Clone)]
pub struct SpriteAnimation {
    pub layer: u32,
    frames: Arc<Vec<Vec<u8>>>,
    clip: Arc<AnimationClip>,
}
/// What an animated sprite shows: `frame`, mixed `millis` thousandths of the
/// way towards `next` (0 for a single frame).
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct FrameBlend {
    pub frame: usize,
    pub next: usize,
    pub millis: u32,
}
impl SpriteAnimation {
    pub fn frame(&self, tick: u64) -> usize {
        self.clip.sample(tick).frame as usize
    }
    /// `SpriteContents.AnimationState.drawToAtlas`: an animation with
    /// `interpolate` mixes the frame with the next one by
    /// `(int)(subFrame / time * 1000)` thousandths; others show the frame.
    pub fn blend(&self, tick: u64) -> FrameBlend {
        let sample = self.clip.sample(tick);
        let frame = sample.frame as usize;
        let next = sample.next_frame as usize;
        if self.clip.interpolates() && sample.interpolation_millis > 0 && next != frame {
            FrameBlend {
                frame,
                next,
                millis: sample.interpolation_millis,
            }
        } else {
            FrameBlend {
                frame,
                next: frame,
                millis: 0,
            }
        }
    }
    pub fn resized_pixels(&self, frame: usize, width: u32, height: u32) -> Vec<u8> {
        let source = self.pixels(frame);
        let side = (source.len() / 4).isqrt() as u32;
        let mut out = Vec::with_capacity((width * height * 4) as usize);
        for y in 0..height {
            for x in 0..width {
                let offset = ((y * side / height * side + x * side / width) * 4) as usize;
                out.extend_from_slice(&source[offset..offset + 4]);
            }
        }
        out
    }
    pub fn pixels(&self, frame: usize) -> &[u8] {
        &self.frames[frame]
    }
    pub fn frame_count(&self) -> usize {
        self.frames.len()
    }
}

#[derive(Debug)]
struct SpritePolicyError(String);
impl std::fmt::Display for SpritePolicyError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.write_str(&self.0)
    }
}
impl std::error::Error for SpritePolicyError {}
fn policy_error(message: impl Into<String>) -> Box<dyn std::error::Error> {
    Box::new(SpritePolicyError(message.into()))
}

#[derive(Default)]
pub struct Sprites {
    /// Edge length of every array layer and the layers' current frames, set
    /// by [`Sprites::finish`].
    pub size: u32,
    /// Smallest native layer before array-size resampling.
    pub minimum_size: u32,
    pub pixels: Vec<u8>,
    pub layers: HashMap<String, u32>,
    pub animations: Vec<SpriteAnimation>,
    pub opaque: Vec<bool>,
    pub translucent: Vec<bool>,
    /// Each layer's `MipmapGenerator` settings.
    pub mips: Vec<crate::mipmap::Settings>,
    /// Each layer's frames at the texture's own resolution (square), and the
    /// frame shown first.
    native: Vec<(u32, Arc<Vec<Vec<u8>>>, usize)>,
    /// Each layer's LabPBR maps (`_n` normals, `_s` specular) beside its texture: their first
    /// frame at their own resolution (square).
    pbr: Vec<[Option<(u32, Vec<u8>)>; 2]>,
    /// The layers' normal and specular maps at `pbr_size`, layer after layer, set by
    /// [`Sprites::finish`]: empty when no texture has either.
    pub normals: Vec<u8>,
    pub specular: Vec<u8>,
    pub pbr_size: u32,
    /// Still textures by their pixels, their LabPBR maps and mip settings: mods copy vanilla's
    /// textures under their own names, and one layer serves them all (the GPU's array may
    /// hold as few as 2048).
    still: std::collections::HashMap<(Vec<u8>, u64, u32, [u32; 2], [bool; 4]), u32>,
    /// Decoded textures kept on disk between launches when the load policy permits it.
    disk: Option<crate::sprite_cache::SpriteCache>,
    policy: SpriteLoadPolicy,
    /// Normalized square frame bytes admitted by this load.
    native_frame_bytes: u64,
}
/// Edge length of vanilla's block textures: the smallest array layer.
pub const SPRITE_SIZE: u32 = 16;
/// The largest sprite array (all layers of the top mip level) when the settings leave it to
/// Horizon: resource packs with bigger textures are sampled down to fit.
pub const DEFAULT_TEXTURE_BUDGET: u64 = 256 << 20;
/// Immutable per-load settings: concurrent loads cannot inherit one another's limits.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct SpriteLoadPolicy {
    texture_budget_bytes: u64,
    max_png_scratch_bytes: Option<u64>,
    max_native_frame_bytes: Option<u64>,
    max_resampled_frame_bytes: Option<u64>,
    max_frame_side: Option<u32>,
    disk_cache: bool,
    labpbr: bool,
    deduplicate_still_textures: bool,
    allow_pack_reload: bool,
}
impl SpriteLoadPolicy {
    /// Normal desktop and modern Android behavior.
    pub fn configured(texture_budget_mib: u32, labpbr: bool) -> Self {
        Self {
            texture_budget_bytes: if texture_budget_mib == 0 {
                DEFAULT_TEXTURE_BUDGET
            } else {
                u64::from(texture_budget_mib) << 20
            },
            max_png_scratch_bytes: None,
            max_native_frame_bytes: None,
            max_resampled_frame_bytes: None,
            max_frame_side: None,
            disk_cache: true,
            labpbr,
            deduplicate_still_textures: true,
            allow_pack_reload: true,
        }
    }
    /// Android 5.1 ARMv7 / GLES2 diagnostic profile for a 1-GiB Mali-450 device.
    /// The finished array, decode scratch, native frames and resampled copies have separate limits.
    pub const fn android5_low_memory() -> Self {
        Self {
            texture_budget_bytes: ANDROID5_TEXTURE_BUDGET_BYTES,
            max_png_scratch_bytes: Some(ANDROID5_MAX_PNG_SCRATCH_BYTES),
            max_native_frame_bytes: Some(ANDROID5_MAX_NATIVE_FRAME_BYTES),
            max_resampled_frame_bytes: Some(ANDROID5_MAX_RESAMPLED_FRAME_BYTES),
            max_frame_side: Some(ANDROID5_MAX_FRAME_SIDE),
            disk_cache: false,
            labpbr: false,
            deduplicate_still_textures: false,
            allow_pack_reload: false,
        }
    }
    pub const fn allows_pack_reload(self) -> bool {
        self.allow_pack_reload
    }
    pub const fn disk_cache_enabled(self) -> bool {
        self.disk_cache
    }
    pub const fn labpbr_enabled(self) -> bool {
        self.labpbr
    }
}
impl Default for SpriteLoadPolicy {
    fn default() -> Self {
        Self::configured(0, false)
    }
}
/// Finished top-mip block sprite array cap; it does not bound PNG decode peak.
pub const ANDROID5_TEXTURE_BUDGET_BYTES: u64 = 2 * 1024 * 1024;
/// Per-image cap includes both the PNG decoder output and expanded RGBA buffer.
pub const ANDROID5_MAX_PNG_SCRATCH_BYTES: u64 = 2 * 1024 * 1024;
/// Sum of normalized square animation frames admitted by one Android5 resource load.
pub const ANDROID5_MAX_NATIVE_FRAME_BYTES: u64 = 8 * 1024 * 1024;
/// Cumulative sprite-frame bytes after resizing to the final block texture layer size.
pub const ANDROID5_MAX_RESAMPLED_FRAME_BYTES: u64 = 4 * 1024 * 1024;
/// Largest accepted source frame edge on Android5, before its minimum 16px normalization.
pub const ANDROID5_MAX_FRAME_SIDE: u32 = 1024;
/// Largest array of each LabPBR map, which only a native shader pack reads.
const MAX_MAP_BYTES: u64 = DEFAULT_TEXTURE_BUDGET / 4;
/// Fewer layers than any game has (vanilla's are about 1300): what a map is kept at while
/// loading assumes at least these many share the array.
const LAYERS_AT_LEAST: u64 = 1024;
/// A layer's normal map where its texture has none: flat, unoccluded, at full height.
pub const FLAT_NORMAL: [u8; 4] = [128, 128, 255, 255];
/// A layer's specular map where its texture has none: rough, not metal, not glowing.
pub const NO_SPECULAR: [u8; 4] = [0, 0, 0, 0];
/// The largest power-of-two side from `start` down (at least `SPRITE_SIZE`) at which `layers`
/// square RGBA layers take at most `bytes`.
fn side_within(start: u32, layers: u64, bytes: u64) -> u32 {
    let mut size = start.max(SPRITE_SIZE).next_power_of_two();
    while size > SPRITE_SIZE && layers * u64::from(size) * u64::from(size) * 4 > bytes {
        size /= 2;
    }
    size
}
/// A LabPBR map's square `frame` of `side` averaged down by whole powers of two to at most
/// `max`, channel by channel: they are data, not colour.
fn shrink_map(frame: Vec<u8>, side: u32, max: u32) -> (u32, Vec<u8>) {
    if side <= max || !side.is_power_of_two() || !max.is_power_of_two() {
        return (side, frame);
    }
    let (out_side, f, side) = (max as usize, (side / max) as usize, side as usize);
    let mut out = Vec::with_capacity(out_side * out_side * 4);
    for y in 0..out_side {
        for x in 0..out_side {
            let mut sum = [0u32; 4];
            for dy in 0..f {
                let row = ((y * f + dy) * side + x * f) * 4;
                for texel in frame[row..row + f * 4].as_chunks::<4>().0 {
                    for (s, &v) in sum.iter_mut().zip(texel) {
                        *s += u32::from(v);
                    }
                }
            }
            let n = (f * f) as u32;
            out.extend(sum.map(|s| ((s + n / 2) / n) as u8));
        }
    }
    (max, out)
}
/// Nearest-resample a square RGBA frame to another square size.
pub(crate) fn resample(frame: &[u8], from: u32, to: u32) -> Result<Vec<u8>> {
    if from == 0 || to == 0 {
        return Err("sprite frame dimensions must be nonzero".into());
    }
    let input_bytes = u64::from(from)
        .checked_mul(u64::from(from))
        .and_then(|n| n.checked_mul(4))
        .ok_or_else(|| policy_error("source sprite frame byte count overflow"))?;
    let input_len = usize::try_from(input_bytes)
        .map_err(|e| policy_error(format!("source sprite frame does not fit this target: {e}")))?;
    if frame.len() != input_len {
        return Err("source sprite frame length does not match its square dimensions".into());
    }
    let output_bytes = u64::from(to)
        .checked_mul(u64::from(to))
        .and_then(|n| n.checked_mul(4))
        .ok_or_else(|| policy_error("resampled sprite frame byte count overflow"))?;
    let output_len = usize::try_from(output_bytes)
        .map_err(|e| policy_error(format!("resampled sprite frame does not fit this target: {e}")))?;
    let mut out = Vec::new();
    out.try_reserve_exact(output_len)
        .map_err(|e| policy_error(format!("resampled sprite frame allocation failed: {e}")))?;
    if from == to {
        out.extend_from_slice(frame);
        return Ok(out);
    }
    for row in 0..to {
        let source_row = row * from / to;
        for column in 0..to {
            let offset = ((source_row * from + column * from / to) * 4) as usize;
            out.extend_from_slice(&frame[offset..offset + 4]);
        }
    }
    Ok(out)
}
impl Sprites {
    /// Sprites decoded under an explicit policy. A disabled cache is never opened.
    pub fn with_policy(root: &Path, policy: SpriteLoadPolicy) -> Self {
        Self {
            disk: if policy.disk_cache {
                crate::sprite_cache::SpriteCache::open(root)
            } else {
                None
            },
            policy,
            native_frame_bytes: 0,
            ..Self::default()
        }
    }
    /// Compatibility constructor for callers using the normal profile.
    pub fn with_disk_cache(root: &Path) -> Self {
        Self::with_policy(root, SpriteLoadPolicy::default())
    }
    /// Write what this run decoded to the cache file.
    pub fn save_disk_cache(&mut self) {
        if let Some(disk) = &mut self.disk {
            disk.save();
        }
    }
    /// How many array layers the textures take.
    pub fn count(&self) -> usize {
        self.native.len()
    }
    /// `SpriteContents.computeTransparency(u0, v0, u1, v1)` is NONE: every texel under
    /// the quad's UV box is fully opaque in every frame, so the quad needs no alpha test.
    pub fn region_opaque(&self, layer: u32, uv: &[[f32; 2]; 4]) -> bool {
        if self.opaque[layer as usize] {
            return true;
        }
        let (side, frames, _) = &self.native[layer as usize];
        let side = *side as usize;
        let range = |axis: usize| {
            let lo = uv.iter().map(|p| p[axis]).fold(f32::INFINITY, f32::min);
            let hi = uv.iter().map(|p| p[axis]).fold(f32::NEG_INFINITY, f32::max);
            let clamp = |v: f32| (v.max(0.0) as usize).min(side);
            clamp((lo * side as f32).floor())..clamp((hi * side as f32).ceil())
        };
        let (columns, rows) = (range(0), range(1));
        frames.iter().all(|frame| {
            rows.clone().all(|y| {
                columns
                    .clone()
                    .all(|x| frame[(y * side + x) * 4 + 3] == 255)
            })
        })
    }
    /// Lay every layer out at one size: the largest texture's (resource packs
    /// may ship 32x, 64x... textures, like vanilla's stitched atlas), rounded
    /// up to a power of two and limited to this load's texture budget. Smaller
    /// textures are scaled up by whole pixels, so UVs stay per layer.
    pub fn finish(&mut self) {
        self.try_finish().expect("default sprite atlas layout must fit its default budget");
    }
    pub fn try_finish(&mut self) -> Result<()> {
        self.lay_out(true)
    }
    /// [`Sprites::finish`] for a server, which draws nothing: the layers' size only.
    pub fn finish_without_pixels(&mut self) {
        self.try_finish_without_pixels().expect("server sprite layer layout must be valid");
    }
    pub fn try_finish_without_pixels(&mut self) -> Result<()> {
        self.lay_out(false)
    }
    fn lay_out(&mut self, pixels: bool) -> Result<()> {
        let layers = self.native.len().max(1) as u64;
        let largest = self.native.iter().map(|n| n.0).max().unwrap_or(SPRITE_SIZE);
        self.minimum_size = self.native.iter().map(|n| n.0).min().unwrap_or(SPRITE_SIZE);
        let budget = self.policy.texture_budget_bytes;
        let minimum_bytes = layers
            .checked_mul(u64::from(SPRITE_SIZE))
            .and_then(|n| n.checked_mul(u64::from(SPRITE_SIZE)))
            .and_then(|n| n.checked_mul(4))
            .ok_or_else(|| policy_error("minimum sprite atlas byte count overflow"))?;
        if pixels && minimum_bytes > budget {
            return Err(policy_error(format!("minimum 16px sprite atlas needs {minimum_bytes} bytes, exceeding the {budget}-byte load budget")));
        }
        let size = side_within(largest, layers, budget);
        if pixels {
            log::info!(
                "Horizon: block sprites: {layers} layers at {size} px (largest {largest} px, budget {} MiB)",
                budget >> 20
            );
        }
        if !pixels {
            self.pixels = Vec::new();
            self.animations = Vec::new();
            self.pbr = Vec::new();
            self.size = size;
            return Ok(());
        }
        let output_bytes = layers
            .checked_mul(u64::from(size))
            .and_then(|n| n.checked_mul(u64::from(size)))
            .and_then(|n| n.checked_mul(4))
            .ok_or_else(|| policy_error("sprite atlas byte count overflow"))?;
        if output_bytes > budget {
            return Err(policy_error("sprite atlas exceeds its per-load texture budget"));
        }
        preflight_resampled_frame_bytes(
            self.native.iter().map(|n| n.1.len()),
            size,
            self.policy.max_resampled_frame_bytes,
        )?;
        let output_len = usize::try_from(output_bytes)
            .map_err(|e| policy_error(format!("sprite atlas does not fit this target: {e}")))?;
        let mut resized = Vec::new();
        resized.try_reserve_exact(self.native.len())
            .map_err(|e| policy_error(format!("resized sprite list allocation failed: {e}")))?;
        self.pixels.clear();
        self.pixels.try_reserve_exact(output_len)
            .map_err(|e| policy_error(format!("sprite atlas allocation failed: {e}")))?;
        for (from, frames, initial) in &self.native {
            let mut resized_frames = Vec::new();
            resized_frames.try_reserve_exact(frames.len())
                .map_err(|e| policy_error(format!("resampled frame list allocation failed: {e}")))?;
            for frame in frames.iter() {
                resized_frames.push(resample(frame, *from, size)?);
            }
            let frames: Arc<Vec<Vec<u8>>> = Arc::new(resized_frames);
            self.pixels.extend_from_slice(&frames[*initial]);
            resized.push(frames);
        }
        for animation in &mut self.animations {
            animation.frames = resized[animation.layer as usize].clone();
        }
        self.size = size;
        self.normals.clear();
        self.specular.clear();
        let largest_map = self.pbr.iter().flatten().flatten().map(|m| m.0).max();
        self.pbr_size = largest_map.map_or(SPRITE_SIZE, |l| {
            side_within(l.min(size), layers, MAX_MAP_BYTES)
        });
        if largest_map.is_some() {
            let pbr_size = self.pbr_size;
            log::info!("Horizon: LabPBR maps at {pbr_size} px, {layers} layers");
            for maps in std::mem::take(&mut self.pbr) {
                for (map, (out, none)) in maps.into_iter().zip([
                    (&mut self.normals, FLAT_NORMAL),
                    (&mut self.specular, NO_SPECULAR),
                ]) {
                    match map {
                        Some((from, pixels)) => {
                            let (from, pixels) = shrink_map(pixels, from, pbr_size);
                            out.extend(resample(&pixels, from, pbr_size)?);
                        }
                        None => out.extend(none.repeat((pbr_size * pbr_size) as usize)),
                    }
                }
            }
        }
        Ok(())
    }
    /// The layer of a texture, added on first use. A texture that is missing
    /// or does not load (a resource pack's filter or a broken file) becomes
    /// vanilla's missing texture, as in a stitched atlas.
    pub fn insert(&mut self, root: &Path, name: &str) -> Result<u32> {
        if let Some(layer) = self.layers.get(name) {
            return Ok(*layer);
        }
        match self.load(root, name) {
            Ok(layer) => Ok(layer),
            Err(e) if e.downcast_ref::<SpritePolicyError>().is_some() => Err(e),
            Err(e) => {
                // `MissingTextureAtlasSprite.getLocation()`: vanilla models name the
                // missing texture on purpose (block/air.json's particle), #853.
                if name != "minecraft:missingno" {
                    log::warn!("Horizon: using the missing texture for {name}: {e}");
                }
                // MissingTextureAtlasSprite.generateMissingImage: 16x16,
                // magenta and black quarters.
                let frame_bytes = u64::from(SPRITE_SIZE) * u64::from(SPRITE_SIZE) * 4;
                let next_native_frame_bytes = self.native_frame_bytes.checked_add(frame_bytes)
                    .ok_or_else(|| policy_error("missing-texture frame byte count overflow"))?;
                if self.policy.max_native_frame_bytes.is_some_and(|limit| next_native_frame_bytes > limit) {
                    return Err(policy_error("missing-texture fallback exceeds the cumulative native-frame limit"));
                }
                self.native_frame_bytes = next_native_frame_bytes;
                let mut frame = Vec::new();
                frame.try_reserve_exact(frame_bytes as usize)
                    .map_err(|e| policy_error(format!("missing-texture frame allocation failed: {e}")))?;
                for i in 0..SPRITE_SIZE * SPRITE_SIZE {
                    let (x, y) = (i % SPRITE_SIZE, i / SPRITE_SIZE);
                    let pixel = if (y < SPRITE_SIZE / 2) ^ (x < SPRITE_SIZE / 2) {
                        [248, 0, 248, 255]
                    } else {
                        [0, 0, 0, 255]
                    };
                    frame.extend_from_slice(&pixel);
                }
                let layer = u32::try_from(self.native.len())?;
                self.opaque.try_reserve(1).map_err(|e| policy_error(format!("opaque flags allocation failed: {e}")))?;
                self.pbr.try_reserve(1).map_err(|e| policy_error(format!("PBR layer metadata allocation failed: {e}")))?;
                self.translucent.try_reserve(1).map_err(|e| policy_error(format!("translucent flags allocation failed: {e}")))?;
                self.mips.try_reserve(1).map_err(|e| policy_error(format!("mipmap settings allocation failed: {e}")))?;
                self.native.try_reserve(1).map_err(|e| policy_error(format!("native sprite list allocation failed: {e}")))?;
                self.layers.try_reserve(1).map_err(|e| policy_error(format!("sprite layer index allocation failed: {e}")))?;
                let mut frames = Vec::new();
                frames.try_reserve_exact(1).map_err(|e| policy_error(format!("missing-texture frame list allocation failed: {e}")))?;
                frames.push(frame);
                self.opaque.push(true);
                self.pbr.push([None, None]);
                self.translucent.push(false);
                self.mips.push(crate::mipmap::Settings::default());
                self.layers.insert(name.to_owned(), layer);
                self.native.push((SPRITE_SIZE, Arc::new(frames), 0));
                Ok(layer)
            }
        }
    }
    fn load(&mut self, root: &Path, name: &str) -> Result<u32> {
        let cached = if self.policy.disk_cache {
            self.disk.as_ref().and_then(|d| d.get(name)).cloned()
        } else {
            None
        };
        let decoded = match cached {
            Some(decoded) => decoded,
            None => {
                let decoded = Self::decode(root, name, self.policy, &mut self.native_frame_bytes)?;
                if self.policy.disk_cache {
                    if let Some(disk) = &mut self.disk {
                        disk.insert(name, decoded.clone());
                    }
                }
                decoded
            }
        };
        self.register(root, name, decoded)
    }
    /// Read and decode one texture and its metadata, preflighting allocations first.
    fn decode(
        root: &Path,
        name: &str,
        policy: SpriteLoadPolicy,
        native_frame_bytes: &mut u64,
    ) -> Result<crate::sprite_cache::Decoded> {
        let (namespace, path) = name.split_once(':').ok_or("invalid sprite identifier")?;
        let path = root.join(format!("assets/{namespace}/textures/{path}.png"));
        let metadata = match fs::read_to_string(path.with_extension("png.mcmeta")) {
            Ok(text) => Some(serde_json::from_str::<
                BTreeMap<String, Box<serde_json::value::RawValue>>,
            >(&text)?),
            Err(error) if error.kind() == std::io::ErrorKind::NotFound => None,
            Err(error) => return Err(error.into()),
        };
        let animation_text = metadata
            .as_ref()
            .and_then(|v| v.get("animation"))
            .map(|v| v.get().to_owned());
        let animation = animation_text
            .as_deref()
            .map(AnimationMetadata::from_json)
            .transpose()?;
        let source = open_png(&path)?;
        let png_width = source.width;
        let (width, height) = if let Some(animation) = &animation {
            let [width, height] =
                animation.frame_size(i32::try_from(source.width)?, i32::try_from(source.height)?);
            (u32::try_from(width)?, u32::try_from(height)?)
        } else {
            (source.width, source.height)
        };
        let preflight = preflight_sprite(
            source.width,
            source.height,
            width,
            height,
            source.output_buffer_bytes,
            source.rgba_bytes,
            *native_frame_bytes,
            policy,
        )?;
        let columns = source.width / width;
        let count = preflight.frame_count;
        // Layers are square; a frame of another shape is nearest-resampled to
        // its longer side so UVs (normalized per layer) are unchanged.
        let side = width.max(height);
        let pixels = read_rgba(source, policy.max_png_scratch_bytes)?;
        let mut frames = Vec::new();
        frames.try_reserve_exact(count as usize).map_err(|e| policy_error(format!("sprite frame list allocation failed: {e}")))?;
        for index in 0..count {
            let x = index % columns * width;
            let y = index / columns * height;
            let frame_bytes = u64::from(side)
                .checked_mul(u64::from(side))
                .and_then(|n| n.checked_mul(4))
                .ok_or("sprite frame byte count overflow")?;
            let frame_bytes = usize::try_from(frame_bytes)
                .map_err(|e| policy_error(format!("sprite frame size does not fit this target: {e}")))?;
            let mut frame = Vec::new();
            frame.try_reserve_exact(frame_bytes).map_err(|e| policy_error(format!("sprite frame allocation failed: {e}")))?;
            for row in 0..side {
                let source_row = y + row * height / side;
                for column in 0..side {
                    let offset =
                        ((source_row * png_width + x + column * width / side) * 4) as usize;
                    frame.extend_from_slice(&pixels[offset..offset + 4]);
                }
            }
            frames.push(frame);
        }
        *native_frame_bytes = preflight.next_native_frame_bytes;
        let texture = texture_section(metadata.as_ref());
        Ok(crate::sprite_cache::Decoded {
            side,
            frames,
            animation: animation_text,
            strategy: texture
                .as_ref()
                .and_then(|t| t["mipmap_strategy"].as_str())
                .and_then(crate::mipmap::Strategy::parse)
                .unwrap_or_default(),
            alpha_cutoff_bias: texture
                .as_ref()
                .and_then(|t| t["alpha_cutoff_bias"].as_f64())
                .unwrap_or(0.0) as f32,
            has_transparent: pixels.as_chunks::<4>().0.iter().any(|p| p[3] == 0),
            opaque: pixels.as_chunks::<4>().0.iter().all(|p| p[3] == 255),
            translucent: pixels
                .as_chunks::<4>()
                .0
                .iter()
                .any(|p| p[3] != 0 && p[3] != 255),
        })
    }
    /// Give a decoded texture its layer (or the one an identical still has).
    fn register(
        &mut self,
        root: &Path,
        name: &str,
        decoded: crate::sprite_cache::Decoded,
    ) -> Result<u32> {
        let crate::sprite_cache::Decoded {
            side,
            frames,
            animation: animation_text,
            strategy,
            alpha_cutoff_bias,
            has_transparent,
            opaque,
            translucent,
        } = decoded;
        let animation = animation_text
            .as_deref()
            .map(AnimationMetadata::from_json)
            .transpose()?;
        let count = frames.len() as u32;
        let layer = u32::try_from(self.native.len())?;
        let pbr = match name.split_once(':') {
            Some((namespace, path)) if self.policy.labpbr => {
                let path = root.join(format!("assets/{namespace}/textures/{path}.png"));
                ["_n", "_s"].map(|suffix| pbr_map(&path, suffix, count))
            }
            _ => [None, None],
        };
        let settings = crate::mipmap::Settings {
            native_size: side,
            strategy,
            alpha_cutoff_bias,
            has_transparent,
            item: name
                .split_once(':')
                .is_some_and(|(_, p)| p.starts_with("item/")),
            dither_cutouts: crate::mipmap::dither_cutouts(),
        };
        let still = (self.policy.deduplicate_still_textures && animation.is_none() && frames.len() == 1).then(|| {
            use std::hash::{Hash, Hasher};
            let mut maps = std::collections::hash_map::DefaultHasher::new();
            pbr.hash(&mut maps);
            (
                frames[0].clone(),
                maps.finish(),
                side,
                [
                    settings.strategy as u32,
                    settings.alpha_cutoff_bias.to_bits(),
                ],
                [settings.has_transparent, settings.item, opaque, translucent],
            )
        });
        if let Some(&same) = still.as_ref().and_then(|k| self.still.get(k)) {
            self.layers.insert(name.to_owned(), same);
            return Ok(same);
        }
        if let Some(key) = still {
            self.still.try_reserve(1).map_err(|e| policy_error(format!("still-texture cache allocation failed: {e}")))?;
            self.still.insert(key, layer);
        }
        let frames = Arc::new(frames);
        let mut initial = 0;
        if let Some(clip) = animation
            .as_ref()
            .map(|m| m.clip(count))
            .transpose()?
            .flatten()
        {
            initial = clip.sample(0).frame as usize;
            self.animations.try_reserve(1).map_err(|e| policy_error(format!("sprite animation list allocation failed: {e}")))?;
            self.animations.push(SpriteAnimation {
                layer,
                frames: frames.clone(),
                clip: Arc::new(clip),
            });
        }
        self.mips.try_reserve(1).map_err(|e| policy_error(format!("mipmap settings allocation failed: {e}")))?;
        self.opaque.try_reserve(1).map_err(|e| policy_error(format!("opaque flags allocation failed: {e}")))?;
        self.translucent.try_reserve(1).map_err(|e| policy_error(format!("translucent flags allocation failed: {e}")))?;
        self.pbr.try_reserve(1).map_err(|e| policy_error(format!("PBR layer metadata allocation failed: {e}")))?;
        self.native.try_reserve(1).map_err(|e| policy_error(format!("native sprite list allocation failed: {e}")))?;
        self.layers.try_reserve(1).map_err(|e| policy_error(format!("sprite layer index allocation failed: {e}")))?;
        self.mips.push(settings);
        self.opaque.push(opaque);
        self.translucent.push(translucent);
        self.pbr.push(pbr);
        self.layers.insert(name.to_owned(), layer);
        self.native.push((side, frames, initial));
        Ok(layer)
    }
}

fn preflight_resampled_frame_bytes(
    frame_counts: impl Iterator<Item = usize>,
    size: u32,
    limit: Option<u64>,
) -> Result<u64> {
    let mut frame_count = 0u64;
    for count in frame_counts {
        frame_count = frame_count
            .checked_add(u64::try_from(count)?)
            .ok_or_else(|| policy_error("resampled sprite frame count overflow"))?;
    }
    let bytes = frame_count
        .checked_mul(u64::from(size))
        .and_then(|n| n.checked_mul(u64::from(size)))
        .and_then(|n| n.checked_mul(4))
        .ok_or_else(|| policy_error("resampled sprite frame byte count overflow"))?;
    if let Some(limit) = limit {
        if bytes > limit {
            return Err(policy_error(format!("resampled sprite frames need {bytes} bytes, exceeding the {limit}-byte load limit")));
        }
    }
    Ok(bytes)
}

/// Header-only PNG state. Opening and reading metadata does not allocate decompressed pixels.
struct PngSource {
    reader: png::Reader<BufReader<File>>,
    width: u32,
    height: u32,
    output_buffer_bytes: u64,
    rgba_bytes: u64,
}
fn open_png(path: &Path) -> Result<PngSource> {
    let mut decoder = png::Decoder::new(BufReader::new(File::open(path)?));
    decoder.set_transformations(png::Transformations::EXPAND | png::Transformations::STRIP_16);
    let reader = decoder.read_info()?;
    let width = reader.info().width;
    let height = reader.info().height;
    let rgba_bytes = u64::from(width)
        .checked_mul(u64::from(height))
        .and_then(|n| n.checked_mul(4))
        .ok_or_else(|| policy_error("sprite RGBA expanded byte count overflow"))?;
    let output_buffer_bytes = u64::try_from(
        reader.output_buffer_size().ok_or_else(|| policy_error("sprite exceeds decoder limits"))?,
    ).map_err(|e| policy_error(format!("PNG output buffer size does not fit this target: {e}")))?;
    Ok(PngSource { reader, width, height, output_buffer_bytes, rgba_bytes })
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
struct SpritePreflight {
    frame_count: u32,
    next_native_frame_bytes: u64,
}
fn preflight_sprite(
    width: u32,
    height: u32,
    frame_width: u32,
    frame_height: u32,
    output_buffer_bytes: u64,
    rgba_bytes: u64,
    current_native_frame_bytes: u64,
    policy: SpriteLoadPolicy,
) -> Result<SpritePreflight> {
    if width == 0 || height == 0 || frame_width == 0 || frame_height == 0
        || width % frame_width != 0 || height % frame_height != 0
    {
        return Err("sprite has invalid or non-divisible frame dimensions".into());
    }
    let columns = width / frame_width;
    let rows = height / frame_height;
    let count = u64::from(columns).checked_mul(u64::from(rows))
        .ok_or_else(|| policy_error("sprite animation frame count overflow"))?;
    let expected_rgba_bytes = u64::from(width)
        .checked_mul(u64::from(height))
        .and_then(|n| n.checked_mul(4))
        .ok_or_else(|| policy_error("sprite RGBA expanded byte count overflow"))?;
    if rgba_bytes != expected_rgba_bytes {
        return Err("PNG RGBA byte count does not match its dimensions".into());
    }
    let frame_side = frame_width.max(frame_height);
    if let Some(limit) = policy.max_frame_side {
        if frame_side > limit {
            return Err(policy_error(format!("sprite frame side {frame_side}px exceeds the {limit}px limit")));
        }
    }
    let normalized_side = u64::from(frame_side.max(SPRITE_SIZE));
    let frame_bytes = normalized_side.checked_mul(normalized_side)
        .and_then(|n| n.checked_mul(4))
        .and_then(|n| n.checked_mul(count))
        .ok_or_else(|| policy_error("sprite cumulative native frame byte count overflow"))?;
    let next_native_frame_bytes = current_native_frame_bytes.checked_add(frame_bytes)
        .ok_or_else(|| policy_error("cumulative native frame byte count overflow"))?;
    if let Some(limit) = policy.max_native_frame_bytes {
        if next_native_frame_bytes > limit {
            return Err(policy_error(format!("decoded sprite frames need {next_native_frame_bytes} bytes, exceeding the {limit}-byte cumulative limit")));
        }
    }
    let scratch_bytes = output_buffer_bytes.checked_add(rgba_bytes)
        .ok_or_else(|| policy_error("per-image PNG scratch byte count overflow"))?;
    if let Some(limit) = policy.max_png_scratch_bytes {
        if scratch_bytes > limit {
            return Err(policy_error(format!("PNG decode needs {scratch_bytes} scratch bytes, exceeding the {limit}-byte per-image limit")));
        }
    }
    Ok(SpritePreflight {
        frame_count: u32::try_from(count).map_err(|_| policy_error("sprite animation frame count exceeds u32"))?,
        next_native_frame_bytes,
    })
}

/// Decode a preflighted PNG. The scratch limit includes decoder output plus expanded RGBA.
fn read_rgba(source: PngSource, max_scratch_bytes: Option<u64>) -> Result<Vec<u8>> {
    let scratch_bytes = source.output_buffer_bytes.checked_add(source.rgba_bytes)
        .ok_or_else(|| policy_error("per-image PNG scratch byte count overflow"))?;
    if let Some(limit) = max_scratch_bytes {
        if scratch_bytes > limit {
            return Err(policy_error("PNG scratch limit exceeded after header preflight"));
        }
    }
    let output_len = usize::try_from(source.output_buffer_bytes)
        .map_err(|e| policy_error(format!("PNG decoder buffer does not fit this target: {e}")))?;
    let rgba_len = usize::try_from(source.rgba_bytes)
        .map_err(|e| policy_error(format!("expanded RGBA does not fit this target: {e}")))?;
    let expected_width = source.width;
    let expected_height = source.height;
    let mut bytes = Vec::new();
    bytes.try_reserve_exact(output_len).map_err(|e| policy_error(format!("PNG decoder buffer allocation failed: {e}")))?;
    bytes.resize(output_len, 0);
    let mut reader = source.reader;
    let info = reader.next_frame(&mut bytes)?;
    if info.width != expected_width || info.height != expected_height {
        return Err("PNG dimensions changed between header and frame decode".into());
    }
    let channels = info.color_type.samples();
    let mut pixels = Vec::new();
    pixels.try_reserve_exact(rgba_len).map_err(|e| policy_error(format!("expanded RGBA allocation failed: {e}")))?;
    for pixel in bytes[..info.buffer_size()].chunks_exact(channels) {
        let rgba = match info.color_type {
            png::ColorType::Rgba => [pixel[0], pixel[1], pixel[2], pixel[3]],
            png::ColorType::Rgb => [pixel[0], pixel[1], pixel[2], 255],
            png::ColorType::Grayscale => [pixel[0], pixel[0], pixel[0], 255],
            png::ColorType::GrayscaleAlpha => [pixel[0], pixel[0], pixel[0], pixel[1]],
            _ => return Err("unsupported expanded sprite format".into()),
        };
        pixels.extend(rgba);
    }
    if pixels.len() != rgba_len {
        return Err("decoded RGBA length does not match preflight dimensions".into());
    }
    Ok(pixels)
}

/// The LabPBR map with `suffix` beside the texture at `path`, whose frames lie in a column of
/// `count`: its first frame, square, no larger than the maps' array allows any game's
/// textures (a 512x pack's maps would otherwise fill the memory while loading).
fn pbr_map(path: &Path, suffix: &str, count: u32) -> Option<(u32, Vec<u8>)> {
    let stem = path.file_stem()?.to_str()?;
    let map = path.with_file_name(format!("{stem}{suffix}.png"));
    let source = open_png(&map).ok()?;
    let (map_width, map_height) = (source.width, source.height);
    let pixels = read_rgba(source, None).ok()?;
    let (w, h) = (map_width, map_height / count.max(1));
    if w == 0 || h == 0 {
        return None;
    }
    let side = w.max(h);
    let mut frame = Vec::with_capacity((side * side * 4) as usize);
    for row in 0..side {
        for column in 0..side {
            let offset = (((row * h / side) * map_width + column * w / side) * 4) as usize;
            frame.extend_from_slice(&pixels[offset..offset + 4]);
        }
    }
    Some(shrink_map(
        frame,
        side,
        side_within(side, LAYERS_AT_LEAST, MAX_MAP_BYTES),
    ))
}

/// SpriteContents: the `.mcmeta` `texture` section (TextureMetadataSection's
/// mipmap strategy and alpha cutoff bias).
fn texture_section(
    metadata: Option<&BTreeMap<String, Box<serde_json::value::RawValue>>>,
) -> Option<serde_json::Value> {
    metadata
        .and_then(|v| v.get("texture"))
        .and_then(|v| serde_json::from_str(v.get()).ok())
}

#[cfg(test)]
pub(crate) fn test_animation(size: u32, layer: u32) -> SpriteAnimation {
    test_clip(size, layer, r#"{"frametime":1,"frames":[0,1]}"#)
}
#[cfg(test)]
pub(crate) fn test_clip(size: u32, layer: u32, metadata: &str) -> SpriteAnimation {
    let frame = |blue: u8| {
        (0..size * size)
            .flat_map(|i| [(i % size) as u8, (i / size) as u8, blue, 255])
            .collect()
    };
    test_frames(layer, vec![frame(0), frame(99)], metadata)
}
#[cfg(test)]
pub(crate) fn test_frames(layer: u32, frames: Vec<Vec<u8>>, metadata: &str) -> SpriteAnimation {
    let metadata = AnimationMetadata::from_json(metadata).unwrap();
    SpriteAnimation {
        layer,
        clip: Arc::new(metadata.clip(frames.len() as u32).unwrap().unwrap()),
        frames: Arc::new(frames),
    }
}

/// How many reduced copies a sprite atlas keeps: the Mipmap Levels option plus the
/// resampling-only levels an upscaled pack needs, within what the atlas holds.
pub(crate) fn sprite_mipmap_limit(requested: u32, size: u32, minimum: u32, available: u32) -> u32 {
    // Only the atlas native minimum determines how many resampling-only mips to skip.
    let upscale = (size / minimum.max(1)).max(1).ilog2();
    requested.saturating_add(upscale).min(available - 1)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn the_texture_budget_picks_the_largest_side_that_fits() {
        // 1300 layers: vanilla's count, about.
        assert_eq!(side_within(512, 1300, DEFAULT_TEXTURE_BUDGET), 128);
        assert_eq!(side_within(512, 1300, 1536 << 20), 512);
        assert_eq!(side_within(64, 1300, 1536 << 20), 64);
        // Never under vanilla's size, whatever the budget.
        assert_eq!(side_within(512, 1300, 1), SPRITE_SIZE);
    }
    #[test]
    fn a_labpbr_map_shrinks_by_plain_means_and_a_layer_without_one_gets_the_default() {
        // Alpha is data here: it does not weigh the other channels.
        let frame = [
            [200, 100, 0, 255],
            [0, 0, 0, 0],
            [200, 100, 0, 255],
            [0, 0, 0, 0],
        ]
        .concat();
        assert_eq!(shrink_map(frame, 2, 1), (1, vec![100, 50, 0, 128]));
        let mut sprites = Sprites {
            native: vec![
                (SPRITE_SIZE, Arc::new(vec![vec![0; 16 * 16 * 4]]), 0),
                (SPRITE_SIZE, Arc::new(vec![vec![0; 16 * 16 * 4]]), 0),
            ],
            pbr: vec![
                [Some((16, [9, 8, 7, 6].repeat(16 * 16))), None],
                [None, None],
            ],
            ..Default::default()
        };
        sprites.finish();
        assert_eq!(sprites.pbr_size, 16);
        assert_eq!(sprites.normals[..4], [9, 8, 7, 6]);
        assert_eq!(sprites.normals[16 * 16 * 4..][..4], FLAT_NORMAL);
        assert_eq!(sprites.specular[..4], NO_SPECULAR);
        assert_eq!(sprites.specular.len(), 2 * 16 * 16 * 4);
    }
    #[test]
    fn textures_without_labpbr_maps_keep_none() {
        let mut sprites = Sprites {
            native: vec![(SPRITE_SIZE, Arc::new(vec![vec![0; 16 * 16 * 4]]), 0)],
            pbr: vec![[None, None]],
            ..Default::default()
        };
        sprites.finish();
        assert!(sprites.normals.is_empty() && sprites.specular.is_empty());
    }
    #[test]
    fn mipmap_option_keeps_real_16px_reductions() {
        for levels in 0..=4 {
            assert_eq!(sprite_mipmap_limit(levels, 32, 16, 6), levels + 1);
            assert_eq!(sprite_mipmap_limit(levels, 16, 16, 5), levels);
        }
    }
    #[test]
    fn identical_still_textures_share_a_layer() {
        let root =
            std::env::temp_dir().join(format!("horizon-sprite-share-{}", std::process::id()));
        let directory = root.join("assets/a/textures/block");
        fs::create_dir_all(&directory).unwrap();
        let write = |name: &str, red: u8| {
            let mut encoder =
                png::Encoder::new(File::create(directory.join(name)).unwrap(), 16, 16);
            encoder.set_color(png::ColorType::Rgba);
            encoder.set_depth(png::BitDepth::Eight);
            let pixels: Vec<u8> = (0..256).flat_map(|i| [red, i as u8, 0, 255]).collect();
            encoder
                .write_header()
                .unwrap()
                .write_image_data(&pixels)
                .unwrap();
        };
        write("one.png", 10);
        write("copy.png", 10);
        write("other.png", 20);
        let mut sprites = Sprites::default();
        let one = sprites.insert(&root, "a:block/one").unwrap();
        let copy = sprites.insert(&root, "a:block/copy").unwrap();
        let other = sprites.insert(&root, "a:block/other").unwrap();
        // The same pixels as an item sprite mip differently: a layer of its own.
        fs::create_dir_all(root.join("assets/a/textures/item")).unwrap();
        fs::copy(
            directory.join("one.png"),
            root.join("assets/a/textures/item/one.png"),
        )
        .unwrap();
        let item = sprites.insert(&root, "a:item/one").unwrap();
        fs::remove_dir_all(&root).unwrap();
        assert_eq!((one, copy, other, item), (0, 0, 1, 2));
        assert_eq!((sprites.count(), sprites.layers.len()), (3, 4));
        assert_eq!((sprites.opaque.len(), sprites.mips.len()), (3, 3));
        sprites.finish();
        assert_eq!(sprites.pixels.len(), 3 * 16 * 16 * 4);
    }
    #[test]
    fn a_32px_only_atlas_does_not_add_an_extra_mipmap() {
        let mut sprites = Sprites {
            native: vec![
                (32, Arc::new(vec![vec![255; 32 * 32 * 4]]), 0),
                (32, Arc::new(vec![vec![128; 32 * 32 * 4]]), 0),
            ],
            ..Default::default()
        };
        sprites.finish();
        assert_eq!((sprites.size, sprites.minimum_size), (32, 32));
        for level in 0..=4 {
            assert_eq!(
                sprite_mipmap_limit(level, sprites.size, sprites.minimum_size, 6),
                level
            );
        }
        sprites
            .native
            .push((16, Arc::new(vec![vec![255; 16 * 16 * 4]]), 0));
        sprites.finish();
        assert_eq!((sprites.size, sprites.minimum_size), (32, 16));
        assert_eq!(
            sprite_mipmap_limit(0, sprites.size, sprites.minimum_size, 6),
            1
        );
    }

    #[test]
    fn hud_animation_resampling_uses_the_actual_frame_size() {
        for size in [16, 32, 64] {
            let animation = test_animation(size, 0);
            let resized = animation.resized_pixels(1, 16, 16);
            let last = (15 * size / 16) as u8;
            assert_eq!(&resized[15 * 4..16 * 4], &[last, 0, 99, 255]);
            assert_eq!(&resized[255 * 4..256 * 4], &[last, last, 99, 255]);
        }
    }

    #[test]
    fn native_fire_sprites_register_full_animation_sequences() {
        let root = Path::new(env!("CARGO_MANIFEST_DIR"))
            .join("../../.local/horizon-client")
            .join(horizon_core::VANILLA_VERSION);
        if !root
            .join("assets/minecraft/textures/block/fire_0.png")
            .exists()
        {
            return;
        }
        let mut sprites = Sprites::default();
        for name in ["fire_0", "fire_1", "soul_fire_0", "soul_fire_1"] {
            let layer = sprites
                .insert(&root, &format!("minecraft:block/{name}"))
                .unwrap();
            let animation = sprites
                .animations
                .iter()
                .find(|a| a.layer == layer)
                .expect("fire must be animated");
            assert_ne!(
                animation.pixels(animation.frame(0)),
                animation.pixels(animation.frame(1))
            );
            assert_ne!(
                animation.resized_pixels(animation.frame(0), 16, 16),
                animation.resized_pixels(animation.frame(1), 16, 16)
            );
            assert_eq!(
                animation.pixels(animation.frame(0)).len(),
                (SPRITE_SIZE * SPRITE_SIZE * 4) as usize
            );
        }
    }

    #[test]
    fn native_32_pixel_animation_frames_keep_every_texel() {
        let root = std::env::temp_dir().join(format!(
            "horizon-sprite-detail-{}-{}",
            std::process::id(),
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .unwrap()
                .as_nanos()
        ));
        let directory = root.join("assets/test/textures");
        fs::create_dir_all(&directory).unwrap();
        let path = directory.join("flow.png");
        let mut pixels = Vec::new();
        for y in 0..64u8 {
            for x in 0..32u8 {
                pixels.extend([x, y, 0, 255]);
            }
        }
        let mut encoder = png::Encoder::new(File::create(&path).unwrap(), 32, 64);
        encoder.set_color(png::ColorType::Rgba);
        encoder.set_depth(png::BitDepth::Eight);
        encoder
            .write_header()
            .unwrap()
            .write_image_data(&pixels)
            .unwrap();
        fs::write(path.with_extension("png.mcmeta"), r#"{"animation":{}}"#).unwrap();
        let mut sprites = Sprites::default();
        sprites.insert(&root, "test:flow").unwrap();
        sprites.finish();
        let size = sprites.size;
        let initial = sprites.pixels.clone();
        let animation = sprites.animations[0].clone();
        fs::remove_dir_all(root).unwrap();
        assert_eq!(
            size, 32,
            "half a flowing-water frame must retain 16 texels, not 8"
        );
        assert_eq!(initial, pixels[..32 * 32 * 4]);
        assert_eq!(animation.pixels(animation.frame(1)), &pixels[32 * 32 * 4..]);
    }

    #[test]
    fn animation_boundaries_and_repeated_frames_do_not_depend_on_render_rate() {
        let animation = SpriteAnimation {
            layer: 0,
            frames: Arc::new(vec![vec![], vec![], vec![]]),
            clip: Arc::new(AnimationMetadata::from_json(r#"{"frames":[{"index":2,"time":8},{"index":1,"time":3},{"index":1,"time":2},0]}"#).unwrap().clip(3).unwrap().unwrap()),
        };
        for (tick, frame) in [
            (0, 2),
            (7, 2),
            (8, 1),
            (10, 1),
            (11, 1),
            (12, 1),
            (13, 0),
            (14, 2),
            (29, 2),
            (u64::MAX, 2),
        ] {
            assert_eq!(animation.frame(tick), frame);
        }
    }

    #[test]
    fn android5_preflight_accepts_under_and_exact_limits() {
        let policy = SpriteLoadPolicy::android5_low_memory();
        let under = preflight_sprite(256, 256, 256, 256, 256 * 1024, 256 * 1024, 0, policy).unwrap();
        assert_eq!(under.next_native_frame_bytes, 256 * 256 * 4);

        let exact_scratch = preflight_sprite(512, 512, 512, 512, 1024 * 1024, 1024 * 1024, 0, policy).unwrap();
        assert_eq!(exact_scratch.next_native_frame_bytes, 1024 * 1024);

        let first = preflight_sprite(1024, 256, 1024, 256, 1024 * 1024, 1024 * 1024, 0, policy).unwrap();
        let exact_frames = preflight_sprite(1024, 256, 1024, 256, 1024 * 1024, 1024 * 1024, first.next_native_frame_bytes, policy).unwrap();
        assert_eq!(exact_frames.next_native_frame_bytes, ANDROID5_MAX_NATIVE_FRAME_BYTES);
    }

    #[test]
    fn android5_preflight_rejects_just_over_each_limit() {
        let policy = SpriteLoadPolicy::android5_low_memory();
        assert!(preflight_sprite(512, 512, 512, 512, 1024 * 1024 + 1, 1024 * 1024, 0, policy).is_err());
        assert!(preflight_sprite(1024, 256, 1024, 256, 1024 * 1024, 1024 * 1024, 4 * 1024 * 1024 + 1, policy).is_err());
        assert!(preflight_sprite(1025, 1, 1025, 1, 3075, 4100, 0, policy).is_err());
    }

    #[test]
    fn android5_preflight_rejects_invalid_dimensions_and_checked_overflow() {
        let policy = SpriteLoadPolicy::android5_low_memory();
        assert!(preflight_sprite(10, 10, 3, 5, 100, 400, 0, policy).is_err());
        assert!(preflight_sprite(u32::MAX, u32::MAX, 1, 1, 0, 0, 0, policy).is_err());
        assert!(preflight_sprite(16, 16, 16, 16, u64::MAX, 1024, 0, policy).is_err());
        assert!(preflight_sprite(140_000_000, 140_000_000, 1, 1, 0, 78_400_000_000_000_000, 0, policy).is_err());
        let unbounded = SpriteLoadPolicy::configured(0, false);
        assert!(preflight_sprite(70_000, 70_000, 1, 1, 0, 19_600_000_000, 0, unbounded).is_err());
        assert!(preflight_sprite(16, 16, 16, 16, 0, 1024, u64::MAX, unbounded).is_err());
    }

    #[test]
    fn android5_resampled_frame_budget_accepts_under_and_exact_limits() {
        let policy = SpriteLoadPolicy::android5_low_memory();
        let under = preflight_resampled_frame_bytes([1usize, 2].into_iter(), 16, policy.max_resampled_frame_bytes).unwrap();
        assert_eq!(under, 3 * 16 * 16 * 4);
        let exact = preflight_resampled_frame_bytes([1usize].into_iter(), 1024, policy.max_resampled_frame_bytes).unwrap();
        assert_eq!(exact, ANDROID5_MAX_RESAMPLED_FRAME_BYTES);
    }

    #[test]
    fn android5_resampled_frame_budget_rejects_over_limit_and_overflow() {
        let policy = SpriteLoadPolicy::android5_low_memory();
        assert!(preflight_resampled_frame_bytes([2usize].into_iter(), 1024, policy.max_resampled_frame_bytes).is_err());
        assert!(preflight_resampled_frame_bytes([usize::MAX].into_iter(), u32::MAX, None).is_err());
    }

    #[test]
    fn interpolated_animations_blend_towards_the_next_frame() {
        let animation = test_clip(16, 0, r#"{"frametime":4,"interpolate":true}"#);
        let blend = |frame, next, millis| FrameBlend {
            frame,
            next,
            millis,
        };
        for (tick, expected) in [
            (0, blend(0, 0, 0)),
            (1, blend(0, 1, 250)),
            (3, blend(0, 1, 750)),
            (4, blend(1, 1, 0)),
            (5, blend(1, 0, 250)),
            (8, blend(0, 0, 0)),
        ] {
            assert_eq!(animation.blend(tick), expected, "tick {tick}");
        }
        let stepped = test_clip(16, 0, r#"{"frametime":4}"#);
        assert_eq!(stepped.blend(1), blend(0, 0, 0));
        assert_eq!(stepped.blend(5), blend(1, 1, 0));
    }
}
