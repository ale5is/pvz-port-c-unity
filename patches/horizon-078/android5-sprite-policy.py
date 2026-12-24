#!/usr/bin/env python3
"""Install the API-22 ARMv7 sprite-memory policy into pinned Horizon sources."""

from pathlib import Path
import sys

ROOT = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path(__file__).resolve().parents[2] / "upstream/horizon-078"


def replace_once(path: Path, old: str, new: str, label: str) -> None:
    source = path.read_text(encoding="utf-8")
    old_count, new_count = source.count(old), source.count(new)
    if old_count == 1 and new_count == 0:
        path.write_text(source.replace(old, new), encoding="utf-8")
    elif new_count == 1 and (old_count == 0 or old in new):
        return
    else:
        raise SystemExit(f"{label}: expected one pristine or migrated anchor, found old={old_count}, new={new_count}")


def replace_one_of(path: Path, anchors: tuple[tuple[str, str], ...], label: str) -> None:
    source = path.read_text(encoding="utf-8")
    for old, new in anchors:
        old_count, new_count = source.count(old), source.count(new)
        if old_count == 1 and new_count == 0:
            path.write_text(source.replace(old, new, 1), encoding="utf-8")
            return
        if old_count == 0 and new_count == 1:
            return
    raise SystemExit(f"{label}: expected one supported pristine/migrated anchor")


def replace_many(path: Path, old: str, new: str, expected: int, label: str) -> None:
    source = path.read_text(encoding="utf-8")
    old_count, new_count = source.count(old), source.count(new)
    if old_count == expected and new_count == 0:
        path.write_text(source.replace(old, new), encoding="utf-8")
    elif old_count == 0 and new_count == expected:
        return
    else:
        raise SystemExit(
            f"{label}: expected {expected} pristine or migrated anchors, found old={old_count}, new={new_count}"
        )


def replace_android_build_features(path: Path) -> None:
    source = path.read_text(encoding="utf-8")
    upstream = "    features = ['--no-default-features', '--features', 'audio'] if legacy else []\n"
    api22 = "    features = ['--no-default-features', '--features', 'audio'] if args.abi == 'armeabi-v7a' else (['--no-default-features', '--features', 'audio'] if legacy else [])\n"
    migrated = "    features = ['--no-default-features', '--features', 'audio,android5-low-memory'] if args.abi == 'armeabi-v7a' else (['--no-default-features', '--features', 'audio'] if legacy else [])\n"
    old_count = source.count(upstream) + source.count(api22)
    new_count = source.count(migrated)
    if new_count == 1 and old_count == 0:
        return
    if old_count == 1 and new_count == 0:
        source = source.replace(upstream if upstream in source else api22, migrated, 1)
        path.write_text(source, encoding="utf-8")
        return
    raise SystemExit(
        "Enable policy feature only for the patched API22 ARMv7 ABI build: "
        f"expected one pristine, API22-migrated or final anchor, found old={old_count}, new={new_count}"
    )


render = ROOT / "crates/horizon-client-render/src/sprites.rs"
animate = ROOT / "crates/horizon-client-render/src/gfx/animate.rs"
replace_once(
    render,
    """/// The budget in bytes the next resource load keeps to (`set_texture_budget`).
static TEXTURE_BUDGET: std::sync::atomic::AtomicU64 =
    std::sync::atomic::AtomicU64::new(DEFAULT_TEXTURE_BUDGET);
/// The block textures' budget from the `textureBudgetMiB` setting (0 for the default), for
/// resources loaded from now on.
pub fn set_texture_budget(mib: u32) {
    let bytes = match mib {
        0 => DEFAULT_TEXTURE_BUDGET,
        mib => u64::from(mib) << 20,
    };
    TEXTURE_BUDGET.store(bytes, std::sync::atomic::Ordering::Relaxed);
}
/// Whether resource loads read the resource packs' LabPBR maps (`set_labpbr_maps`).
static LABPBR_MAPS: std::sync::atomic::AtomicBool = std::sync::atomic::AtomicBool::new(false);
/// Whether resource loads from now on read the resource packs' LabPBR maps beside their block
/// textures. Only a native shader pack's material stage reads them, so without one they cost
/// neither loading time nor video memory.
pub fn set_labpbr_maps(on: bool) {
    LABPBR_MAPS.store(on, std::sync::atomic::Ordering::Relaxed);
}
/// Whether resource loads read the LabPBR maps (`set_labpbr_maps`).
pub fn labpbr_maps() -> bool {
    LABPBR_MAPS.load(std::sync::atomic::Ordering::Relaxed)
}
""",
    """/// Immutable per-load settings: concurrent loads cannot inherit one another's limits.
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
""",
    "Replace process-global sprite settings with immutable per-load policy",
)

replace_once(
    render,
    """#[derive(Default)]
pub struct Sprites {
""",
    """#[derive(Debug)]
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
""",
    "Make memory-policy and allocation failures distinguishable from ordinary broken sprites",
)

replace_once(
    render,
    """    collections::BTreeMap,
""",
    """    collections::{BTreeMap, HashMap},
""",
    "Use a reservable HashMap for the layer-name index; it is lookup-only",
)

replace_once(
    render,
    """    pub layers: BTreeMap<String, u32>,
""",
    """    pub layers: HashMap<String, u32>,
""",
    "Make the layer index fallibly reservable without changing lookup semantics",
)

replace_once(
    render,
    """        match self.load(root, name) {
            Ok(layer) => Ok(layer),
            Err(e) => {
""",
    """        match self.load(root, name) {
            Ok(layer) => Ok(layer),
            Err(e) if e.downcast_ref::<SpritePolicyError>().is_some() => Err(e),
            Err(e) => {
""",
    "Do not hide memory-policy failures behind the missing-texture fallback",
)

replace_once(
    render,
    """                let frame: Vec<u8> = (0..SPRITE_SIZE * SPRITE_SIZE)
                    .flat_map(|i| {
                        let (x, y) = (i % SPRITE_SIZE, i / SPRITE_SIZE);
                        if (y < SPRITE_SIZE / 2) ^ (x < SPRITE_SIZE / 2) {
                            [248, 0, 248, 255]
                        } else {
                            [0, 0, 0, 255]
                        }
                    })
                    .collect();
                let layer = u32::try_from(self.native.len())?;
                self.opaque.push(true);
                self.pbr.push([None, None]);
                self.translucent.push(false);
                self.mips.push(crate::mipmap::Settings::default());
                self.layers.insert(name.to_owned(), layer);
                self.native.push((SPRITE_SIZE, Arc::new(vec![frame]), 0));
""",
    """                let frame_bytes = u64::from(SPRITE_SIZE) * u64::from(SPRITE_SIZE) * 4;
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
""",
    "Bound and reserve missing-texture fallback frames under the Android5 native-frame policy",
)

replace_once(
    render,
    """    /// Decoded textures kept on disk between launches ([`Sprites::with_disk_cache`]).
    disk: Option<crate::sprite_cache::SpriteCache>,
}""",
    """    /// Decoded textures kept on disk between launches when the load policy permits it.
    disk: Option<crate::sprite_cache::SpriteCache>,
    policy: SpriteLoadPolicy,
    /// Normalized square frame bytes admitted by this load.
    native_frame_bytes: u64,
}""",
    "Store policy and cumulative frame accounting in Sprites",
)

replace_once(
    render,
    """    /// Sprites that reuse textures decoded by an earlier launch, kept in a
    /// cache file in `root`.
    pub fn with_disk_cache(root: &Path) -> Self {
        Self {
            disk: crate::sprite_cache::SpriteCache::open(root),
            ..Self::default()
        }
    }
""",
    """    /// Sprites decoded under an explicit policy. A disabled cache is never opened.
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
""",
    "Construct Sprites without touching disk cache when disabled",
)

replace_once(
    render,
    """    pub fn finish(&mut self) {
        self.lay_out(true);
    }
    /// [`Sprites::finish`] for a server, which draws nothing: the layers'
    /// size, but neither their pixels nor the animations' frames.
    pub fn finish_without_pixels(&mut self) {
        self.lay_out(false);
    }
    fn lay_out(&mut self, pixels: bool) {
        let layers = self.native.len().max(1) as u64;
        let largest = self.native.iter().map(|n| n.0).max().unwrap_or(SPRITE_SIZE);
        self.minimum_size = self.native.iter().map(|n| n.0).min().unwrap_or(SPRITE_SIZE);
        let budget = TEXTURE_BUDGET.load(std::sync::atomic::Ordering::Relaxed);
""",
    """    pub fn finish(&mut self) {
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
""",
    "Make final atlas layout fail closed when even 16px layers exceed the per-load budget",
)

replace_once(
    render,
    """            self.size = size;
            return;
        }
        let mut resized = Vec::with_capacity(self.native.len());
""",
    """            self.size = size;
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
""",
    "Check final sprite array bytes before allocating resized frames and atlas pixels",
)

replace_once(
    render,
    """        self.pixels.clear();
        for (from, frames, initial) in &self.native {
            let frames: Arc<Vec<Vec<u8>>> =
                Arc::new(frames.iter().map(|f| resample(f, *from, size)).collect());
            self.pixels.extend_from_slice(&frames[*initial]);
            resized.push(frames);
        }
""",
    """        self.pixels.clear();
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
""",
    "Make atlas and every resized frame allocation fallible after the aggregate preflight",
)

replace_once(
    render,
    """pub(crate) fn resample(frame: &[u8], from: u32, to: u32) -> Vec<u8> {
    if from == to {
        return frame.to_vec();
    }
    let mut out = Vec::with_capacity((to * to * 4) as usize);
    for row in 0..to {
        let source_row = row * from / to;
        for column in 0..to {
            let offset = ((source_row * from + column * from / to) * 4) as usize;
            out.extend_from_slice(&frame[offset..offset + 4]);
        }
    }
    out
}
""",
    """pub(crate) fn resample(frame: &[u8], from: u32, to: u32) -> Result<Vec<u8>> {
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
""",
    "Make resampling checked and fallible for the low-memory finish path",
)

replace_once(
    render,
    """                            out.extend(resample(&pixels, from, pbr_size));
""",
    """                            out.extend(resample(&pixels, from, pbr_size)?);
""",
    "Propagate fallible resampling errors through the sprite layout result",
)

replace_once(
    animate,
    """            let (chains, edge) = source_chains(&pixels, size, settings, animation.layer);
""",
    """            let (chains, edge) = match source_chains(&pixels, size, settings, animation.layer) {
                Ok(chains) => chains,
                Err(error) => {
                    log::warn!(
                        "Horizon: layer {}'s animation could not be resampled ({error}); it stays still",
                        animation.layer
                    );
                    continue;
                }
            };
""",
    "Keep a sprite still when bounded animation-frame resampling fails",
)

replace_once(
    animate,
    """            let (chains, edge) = source_chains(&pixels, size, &sprites.mips, animation.layer);
""",
    """            let (chains, edge) = source_chains(&pixels, size, &sprites.mips, animation.layer)
                .expect("test animation mip-chain construction should fit the fixture");
""",
    "Handle fallible source-chain construction in the mip-coverage regression test",
)

replace_once(
    animate,
    """                let (chains, edge) = source_chains(&pixels, size, &mips, animation.layer);
""",
    """                let (chains, edge) = source_chains(&pixels, size, &mips, animation.layer)
                    .expect("test animation mip-chain construction should fit the fixture");
""",
    "Handle fallible source-chain construction in the animation-chain regression test",
)

replace_once(
    animate,
    """        let max_layer = animations.iter().map(|a| a.layer).max().unwrap_or(0);
        let mut is_animated = vec![false; (max_layer + 1) as usize];
        for a in animations {
            is_animated[a.layer as usize] = true;
        }
""",
    """        let max_layer = sprites.iter().map(|sprite| sprite.animation.layer).max().unwrap_or(0);
        let mut is_animated = vec![false; (max_layer + 1) as usize];
        for sprite in &sprites {
            is_animated[sprite.animation.layer as usize] = true;
        }
""",
    "Only advertise animation layers whose fallible source chains were installed",
)

replace_once(
    animate,
    """    let (mut chains, edge) = source_chains(&[pixels], size, settings, layer);
""",
    """    let (mut chains, edge) = source_chains(&[pixels], size, settings, layer)
        .expect("test sprite frame resampling should fit the fixture");
""",
    "Propagate the fallible source-chain contract through its test helper",
)

replace_once(
    animate,
    """    layer: u32,
) -> (Vec<Vec<u8>>, u32) {
""",
    """    layer: u32,
) -> crate::Result<(Vec<Vec<u8>>, u32)> {
""",
    "Make animation source-chain construction propagate bounded resampling failures",
)

replace_once(
    animate,
    """        let frame = crate::sprites::resample(frame, size, edge);
""",
    """        let frame = crate::sprites::resample(frame, size, edge)?;
""",
    "Propagate fallible frame resampling into animation source-chain construction",
)

replace_once(
    animate,
    """        .collect();
    (chains, edge)
}
""",
    """        .collect();
    Ok((chains, edge))
}
""",
    "Return a successful animation source-chain result",
)

replace_once(
    animate,
    """                    let pixels = crate::sprites::resample(&frame(native, 3), native, size);
""",
    """                    let pixels = crate::sprites::resample(&frame(native, 3), native, size)
                        .expect("test sprite frame resampling should fit the fixture");
""",
    "Unwrap only bounded fixture resampling in the mip-chain regression test",
)

replace_many(
    animate,
    """                    .map(|f| crate::sprites::resample(&frame(native, layer * 7 + f), native, size))
""",
    """                    .map(|f| crate::sprites::resample(&frame(native, layer * 7 + f), native, size)
                        .expect("test animation frame resampling should fit the fixture"))
""",
    2,
    "Adapt both animation fixtures to the fallible resampler",
)

replace_once(
    animate,
    """#[cfg(test)]
mod tests {
    use super::*;
    use crate::mipmap::Strategy;
""",
    """#[cfg(test)]
mod tests {
    use super::*;
    use crate::mipmap::Strategy;

    #[test]
    fn animation_source_chains_reject_invalid_frame_lengths() {
        let invalid = [0u8; 3];
        assert!(source_chains(&[&invalid], 16, &[], 0).is_err());
        assert!(crate::sprites::resample(&invalid, 32, 16).is_err());
    }
""",
    "Test that animation source-chain resampling rejects malformed frame payloads",
)

replace_once(
    render,
    """            }
        }
    }
    /// The layer of a texture, added on first use. A texture that is missing
""",
    """            }
        }
        Ok(())
    }
    /// The layer of a texture, added on first use. A texture that is missing
""",
    "Return successful sprite layout result",
)

replace_once(
    render,
    """    fn load(&mut self, root: &Path, name: &str) -> Result<u32> {
        let cached = self.disk.as_ref().and_then(|d| d.get(name)).cloned();
        let decoded = match cached {
            Some(decoded) => decoded,
            None => {
                let decoded = Self::decode(root, name)?;
                if let Some(disk) = &mut self.disk {
                    disk.insert(name, decoded.clone());
                }
                decoded
            }
        };
        self.register(root, name, decoded)
    }
    /// Read and decode one texture and its `.mcmeta`.
    fn decode(root: &Path, name: &str) -> Result<crate::sprite_cache::Decoded> {
""",
    """    fn load(&mut self, root: &Path, name: &str) -> Result<u32> {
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
""",
    "Thread per-load policy and cumulative frame accounting through sprite decode",
)

replace_once(
    render,
    """        let (png_width, png_height, pixels) = read_rgba(&path)?;
        let (width, height) = if let Some(animation) = &animation {
            let [width, height] =
                animation.frame_size(i32::try_from(png_width)?, i32::try_from(png_height)?);
            (u32::try_from(width)?, u32::try_from(height)?)
        } else {
            (png_width, png_height)
        };
        if width == 0 || height == 0 || png_width % width != 0 || png_height % height != 0 {
            return Err(format!("sprite {name} has invalid frame dimensions").into());
        }
        let columns = png_width / width;
        let count = columns * (png_height / height);
        // Layers are square; a frame of another shape is nearest-resampled to
        // its longer side so UVs (normalized per layer) are unchanged.
        let side = width.max(height);
        let mut frames = Vec::new();
""",
    """        let source = open_png(&path)?;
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
""",
    "Preflight PNG geometry, scratch and cumulative frame bytes before decode/frame allocation",
)

replace_once(
    render,
    """            let mut frame = Vec::with_capacity((side * side * 4) as usize);
""",
    """            let frame_bytes = u64::from(side)
                .checked_mul(u64::from(side))
                .and_then(|n| n.checked_mul(4))
                .ok_or("sprite frame byte count overflow")?;
            let frame_bytes = usize::try_from(frame_bytes)
                .map_err(|e| policy_error(format!("sprite frame size does not fit this target: {e}")))?;
            let mut frame = Vec::new();
            frame.try_reserve_exact(frame_bytes).map_err(|e| policy_error(format!("sprite frame allocation failed: {e}")))?;
""",
    "Use fallible exact frame reservations after preflight",
)

replace_once(
    render,
    """        let texture = texture_section(metadata.as_ref());
""",
    """        *native_frame_bytes = preflight.next_native_frame_bytes;
        let texture = texture_section(metadata.as_ref());
""",
    "Commit cumulative frame bytes only after decoded frame allocations succeed",
)

replace_once(
    render,
    """        let pbr = match name.split_once(':') {
            Some((namespace, path)) if labpbr_maps() => {
""",
    """        let pbr = match name.split_once(':') {
            Some((namespace, path)) if self.policy.labpbr => {
""",
    "Use per-load LabPBR policy",
)

replace_once(
    render,
    """        let still = (animation.is_none() && frames.len() == 1).then(|| {
""",
    """        let still = (self.policy.deduplicate_still_textures && animation.is_none() && frames.len() == 1).then(|| {
""",
    "Avoid cloned still-frame dedup keys in the bounded Android5 profile",
)

replace_once(
    render,
    """        if let Some(key) = still {
            self.still.insert(key, layer);
        }
""",
    """        if let Some(key) = still {
            self.still.try_reserve(1).map_err(|e| policy_error(format!("still-texture cache allocation failed: {e}")))?;
            self.still.insert(key, layer);
        }
""",
    "Make still-texture metadata insertion fallible",
)

replace_once(
    render,
    """            self.animations.push(SpriteAnimation {
                layer,
                frames: frames.clone(),
                clip: Arc::new(clip),
            });
""",
    """            self.animations.try_reserve(1).map_err(|e| policy_error(format!("sprite animation list allocation failed: {e}")))?;
            self.animations.push(SpriteAnimation {
                layer,
                frames: frames.clone(),
                clip: Arc::new(clip),
            });
""",
    "Make sprite animation metadata allocation fallible",
)

replace_once(
    render,
    """        self.mips.push(settings);
        self.opaque.push(opaque);
        self.translucent.push(translucent);
        self.pbr.push(pbr);
        self.layers.insert(name.to_owned(), layer);
        self.native.push((side, frames, initial));
""",
    """        self.mips.try_reserve(1).map_err(|e| policy_error(format!("mipmap settings allocation failed: {e}")))?;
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
""",
    "Make bounded sprite layer metadata vectors reserve before pushing",
)

replace_once(
    render,
    """/// A PNG's width, height and pixels as RGBA.
fn read_rgba(path: &Path) -> Result<(u32, u32, Vec<u8>)> {
    let mut decoder = png::Decoder::new(BufReader::new(File::open(path)?));
    decoder.set_transformations(png::Transformations::EXPAND | png::Transformations::STRIP_16);
    let mut reader = decoder.read_info()?;
    let mut bytes = vec![
        0;
        reader
            .output_buffer_size()
            .ok_or("sprite exceeds decoder limits")?
    ];
    let info = reader.next_frame(&mut bytes)?;
    let channels = info.color_type.samples();
    let mut pixels = Vec::with_capacity(info.width as usize * info.height as usize * 4);
    for pixel in bytes[..info.buffer_size()].chunks_exact(channels) {
""",
    """fn preflight_resampled_frame_bytes(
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
""",
    "Preflight PNG header and both decoder/RGBA scratch allocations before allocating either buffer",
)

replace_once(
    render,
    """    Ok((info.width, info.height, pixels))
}
""",
    """    if pixels.len() != rgba_len {
        return Err("decoded RGBA length does not match preflight dimensions".into());
    }
    Ok(pixels)
}
""",
    "Verify decoded RGBA length matches the preflight calculation",
)

replace_once(
    render,
    """    let (map_width, map_height, pixels) = read_rgba(&map).ok()?;
""",
    """    let source = open_png(&map).ok()?;
    let (map_width, map_height) = (source.width, source.height);
    let pixels = read_rgba(source, None).ok()?;
""",
    "Keep modern LabPBR decoding on the shared PNG reader",
)

replace_once(
    render,
    """    #[test]
    fn interpolated_animations_blend_towards_the_next_frame() {
""",
    """    #[test]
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
""",
    "Add under/exact/over/overflow tests for Android5 PNG and frame preflight",
)

assets = ROOT / "crates/horizon-client-render/src/assets.rs"
replace_once(
    assets,
    """    pub sprite_layers: std::collections::BTreeMap<String, u32>,
""",
    """    pub sprite_layers: std::collections::HashMap<String, u32>,
""",
    "Keep RenderAssets layer lookup index reservable with HashMap",
)

native_emissive = ROOT / "crates/horizon-client-render/src/native_emissive.rs"
replace_once(
    native_emissive,
    "use std::{collections::BTreeMap, path::Path};\n",
    "use std::{collections::{BTreeMap, HashMap}, path::Path};\n",
    "Import the fallibly reservable sprite-layer map for emissive lookup",
)
replace_once(
    native_emissive,
    "    layers: &BTreeMap<String, u32>,\n",
    "    layers: &HashMap<String, u32>,\n",
    "Match native emissive lookup to Android5 RenderAssets sprite-layer storage",
)
replace_once(
    assets,
    """    pub fn reload(&self, root: &Path) -> Result<RenderAssets> {
        RenderAssets::load(root, self)
    }
    /// [`Assets::reload`] for a server, which draws nothing: the sprites'
    /// layers, without the block or item models or the textures' pixels.
    pub fn reload_for_server(&self, root: &Path) -> Result<RenderAssets> {
        RenderAssets::load_with(root, self, false)
    }
}
impl RenderAssets {
    pub fn load(root: &Path, assets: &Assets) -> Result<Self> {
        Self::load_with(root, assets, true)
    }
    fn load_with(root: &Path, assets: &Assets, draws: bool) -> Result<Self> {
        let registry = assets.registry;
        let mut sprites = crate::sprites::Sprites::with_disk_cache(root);
""",
    """    pub fn reload(&self, root: &Path) -> Result<RenderAssets> {
        self.reload_with_policy(root, crate::sprites::SpriteLoadPolicy::default())
    }
    pub fn reload_with_policy(&self, root: &Path, policy: crate::sprites::SpriteLoadPolicy) -> Result<RenderAssets> {
        RenderAssets::load_with(root, self, true, policy)
    }
    /// [`Assets::reload`] for a server, which draws nothing: the sprites' layers only.
    pub fn reload_for_server(&self, root: &Path) -> Result<RenderAssets> {
        self.reload_for_server_with_policy(root, crate::sprites::SpriteLoadPolicy::default())
    }
    pub fn reload_for_server_with_policy(&self, root: &Path, policy: crate::sprites::SpriteLoadPolicy) -> Result<RenderAssets> {
        RenderAssets::load_with(root, self, false, policy)
    }
}
impl RenderAssets {
    pub fn load(root: &Path, assets: &Assets) -> Result<Self> {
        Self::load_with(root, assets, true, crate::sprites::SpriteLoadPolicy::default())
    }
    fn load_with(root: &Path, assets: &Assets, draws: bool, policy: crate::sprites::SpriteLoadPolicy) -> Result<Self> {
        let registry = assets.registry;
        let mut sprites = crate::sprites::Sprites::with_policy(root, policy);
""",
    "Thread explicit sprite policy through Assets and RenderAssets",
)
replace_once(
    assets,
    """        sprites.save_disk_cache();
        if draws {
            sprites.finish();
        } else {
            sprites.finish_without_pixels();
        }
""",
    """        if policy.disk_cache_enabled() {
            sprites.save_disk_cache();
        }
        if draws {
            sprites.try_finish()?;
        } else {
            sprites.try_finish_without_pixels()?;
        }
""",
    "Propagate sprite budget and layout failures out of RenderAssets::load_with",
)

replace_once(
    render,
    """    /// up to a power of two and limited to the texture budget (`set_texture_budget`). Smaller
""",
    """    /// up to a power of two and limited to this load's texture budget. Smaller
""",
    "Document that final sprite size comes from the immutable per-load policy",
)

game = ROOT / "crates/horizon-client/src/game.rs"
replace_once(
    game,
    """    /// `GameRenderer.update`'s `requestedPostEffects`: `end_of_frame` (a resource
    /// pack's own chain), then the server's `LocalPlayer.postEffects`. Only the
    /// world is drawn through them.
    fn requested_post_effects(&self) -> Vec<String> {
        if self.title.is_some() || self.player.is_none() {
            return Vec::new();
        }
        std::iter::once("minecraft:end_of_frame".to_owned())
            .chain(self.post_effects.iter().cloned())
            .chain(self.spectated_post_effect.map(str::to_owned))
            .collect()
    }
""",
    """    /// Android 5.1 GLES2 has no post-chain render graph; do not enqueue the
    /// default `minecraft:end_of_frame` sentinel or server post effects.
    #[cfg(all(target_os = "android", feature = "android5-low-memory"))]
    fn requested_post_effects(&self) -> Vec<String> {
        Vec::new()
    }
    /// Desktop WGPU and modern Android retain resource-pack and server chains.
    #[cfg(not(all(target_os = "android", feature = "android5-low-memory")))]
    fn requested_post_effects(&self) -> Vec<String> {
        if self.title.is_some() || self.player.is_none() {
            return Vec::new();
        }
        std::iter::once("minecraft:end_of_frame".to_owned())
            .chain(self.post_effects.iter().cloned())
            .chain(self.spectated_post_effect.map(str::to_owned))
            .collect()
    }
""",
    "Disable WGPU post-chain requests only for the Android5 low-memory GLES2 profile",
)
replace_once(
    game,
    """    /// `Screen.extractBlurredBackground` over the panorama or the world and
    /// HUD, when `menuBackgroundBlurriness` is at least 1.
    fn menu_blur(&self) -> Option<f32> {
        let loading = self.loading_reason() == Some(horizon_client::level_loading::Reason::Other)
            || self.remote_loading();
        let blurred = loading
            || self.title.as_ref().is_some_and(|t| {
                matches!(self.screen, Screen::Options | Screen::Mod | Screen::Win)
                    || !matches!(t.mode, horizon_client::title::Mode::Main)
            })
            || (self.title.is_none()
                && self.player.is_some()
                && (self.screen.blurs_background(self.pause_menu)
                    || self.dialog_open()
                    || (self.screen == Screen::Win && self.win_screen_pauses())));
        let radius = self.settings.menu_blur as f32;
        (blurred && radius >= 1.0).then_some(radius)
    }
""",
    """    /// Menu blur requires the WGPU post-process targets; Android5 keeps the
    /// background sharp and redraws it rather than allocating a cached target.
    #[cfg(all(target_os = "android", feature = "android5-low-memory"))]
    fn menu_blur(&self) -> Option<f32> {
        None
    }
    /// Desktop WGPU and modern Android retain the configured menu blur.
    #[cfg(not(all(target_os = "android", feature = "android5-low-memory")))]
    fn menu_blur(&self) -> Option<f32> {
        let loading = self.loading_reason() == Some(horizon_client::level_loading::Reason::Other)
            || self.remote_loading();
        let blurred = loading
            || self.title.as_ref().is_some_and(|t| {
                matches!(self.screen, Screen::Options | Screen::Mod | Screen::Win)
                    || !matches!(t.mode, horizon_client::title::Mode::Main)
            })
            || (self.title.is_none()
                && self.player.is_some()
                && (self.screen.blurs_background(self.pause_menu)
                    || self.dialog_open()
                    || (self.screen == Screen::Win && self.win_screen_pauses())));
        let radius = self.settings.menu_blur as f32;
        (blurred && radius >= 1.0).then_some(radius)
    }
""",
    "Disable WGPU menu-blur targets only for the Android5 low-memory GLES2 profile",
)
replace_once(
    game,
    """fn load_core(
    root: &std::path::Path,
    headless: bool,
    parallel: bool,
    progress: &Progress,
) -> std::result::Result<std::result::Result<CoreTables, String>, String> {
""",
    """fn load_core(
    root: &std::path::Path,
    headless: bool,
    parallel: bool,
    progress: &Progress,
    sprite_policy: horizon_client::sprites::SpriteLoadPolicy,
) -> std::result::Result<std::result::Result<CoreTables, String>, String> {
""",
    "Pass explicit sprite policy into initial CoreTables resource loading",
)
replace_once(
    game,
    """                let render = if headless {
                    assets.reload_for_server(root)
                } else {
                    assets.reload(root)
                }
""",
    """                let render = if headless {
                    assets.reload_for_server_with_policy(root, sprite_policy)
                } else {
                    assets.reload_with_policy(root, sprite_policy)
                }
""",
    "Use the same explicit policy for client and headless initial loads",
)
replace_once(
    game,
    """    let threads = settings.horizon.worker_threads();
    horizon_client::sprites::set_texture_budget(settings.horizon.texture_budget_mib);
    horizon_client::sprites::set_labpbr_maps(shader_packs::picks_native_pack(settings));
""",
    """    let threads = settings.horizon.worker_threads();
    let sprite_policy = sprite_load_policy(settings, false);
""",
    "Replace process-global startup sprite settings with a per-load policy",
)
replace_once(
    game,
    """                load_core(&root, headless, parallel, progress)
""",
    """                load_core(&root, headless, parallel, progress, sprite_policy)
""",
    "Pass startup policy into each initial load and fallback retry",
)
replace_once(
    game,
    """/// [`CoreTables`] at `root`. Every table reads the block registry; past it,
""",
    """/// Select Android5 policy only when the API-22 ARMv7 build explicitly enables its Cargo feature.
pub(super) fn sprite_load_policy(settings: &Settings, force_labpbr: bool) -> horizon_client::sprites::SpriteLoadPolicy {
    #[cfg(feature = "android5-low-memory")]
    {
        let _ = (settings, force_labpbr);
        horizon_client::sprites::SpriteLoadPolicy::android5_low_memory()
    }
    #[cfg(not(feature = "android5-low-memory"))]
    {
        horizon_client::sprites::SpriteLoadPolicy::configured(
            settings.horizon.texture_budget_mib,
            shader_packs::picks_native_pack(settings) || force_labpbr,
        )
    }
}

/// [`CoreTables`] at `root`. Every table reads the block registry; past it,
""",
    "Select Android5 policy only through the dedicated API22 ARMv7 Cargo feature",
)

packs = ROOT / "crates/horizon-client/src/game/packs.rs"
replace_once(
    packs,
    """    pub(super) fn spawn_pack_reload(&mut self, kind: ReloadKind) -> std::io::Result<()> {
        self.keys.clear();
""",
    """    pub(super) fn spawn_pack_reload(&mut self, kind: ReloadKind) -> std::io::Result<()> {
        let sprite_policy = super::sprite_load_policy(&self.settings, self.native_shaders.needs_labpbr);
        if !sprite_policy.allows_pack_reload() {
            return Err(std::io::Error::new(
                std::io::ErrorKind::Unsupported,
                "resource-pack reload is disabled by the Android5 low-memory GLES2 profile",
            ));
        }
        self.keys.clear();
""",
    "Reject Android5 pack reload before starting a worker or changing input state",
)
replace_once(
    packs,
    """        if let Err(e) = self.spawn_pack_reload(ReloadKind::Selection) {
            self.selection_reload_failed(&format!("could not start the pack reload: {e}"));
        }
""",
    """        if let Err(e) = self.spawn_pack_reload(ReloadKind::Selection) {
            if e.kind() == std::io::ErrorKind::Unsupported {
                if self.screen != super::Screen::Options {
                    self.open_options_at(
                        self.title.is_some(),
                        horizon_client::options_ui::Page::Packs,
                    );
                }
                self.ui.options.resource_error = Some(e.to_string());
            } else {
                self.selection_reload_failed(&format!("could not start the pack reload: {e}"));
            }
        }
""",
    "Keep the live pack and selection intact when the low-memory profile rejects reload",
)
replace_once(
    packs,
    """                japanese, progress,
""",
    """                japanese, sprite_policy, progress,
""",
    "Pass active per-load policy into the reload worker",
)
replace_once(
    packs,
    """    japanese: bool,
    progress: &super::Progress,
) -> horizon_client::Result<StagedPack> {
    let root = startup_root(vanilla_root, selected, server)?;
""",
    """    japanese: bool,
    sprite_policy: horizon_client::sprites::SpriteLoadPolicy,
    progress: &super::Progress,
) -> horizon_client::Result<StagedPack> {
    if !sprite_policy.allows_pack_reload() {
        return Err("resource-pack reload is disabled by the Android5 low-memory GLES2 profile".into());
    }
    let root = startup_root(vanilla_root, selected, server)?;
""",
    "Fail closed before resource-root, RenderAssets, HUD or panorama materialization",
)
replace_once(
    packs,
    """        (assets.reload(&root), atlas.join(), panorama.join())
""",
    """        (assets.reload_with_policy(&root, sprite_policy), atlas.join(), panorama.join())
""",
    "Use the same policy on every resource-pack reload",
)

server_packs = ROOT / "crates/horizon-client/src/game/server_packs.rs"
replace_once(
    server_packs,
    """        self.server_packs.active = server;
        if let Err(e) = self.spawn_pack_reload(ReloadKind::Server) {
            log::error!("Horizon: could not start the pack reload worker: {e}");
            self.finish_pack_reload(false);
        }
""",
    """        let previous = std::mem::replace(&mut self.server_packs.active, server);
        if let Err(e) = self.spawn_pack_reload(ReloadKind::Server) {
            self.server_packs.active = previous;
            log::error!("Horizon: could not start the pack reload worker: {e}");
            self.finish_pack_reload(false);
        }
""",
    "Restore previous server-pack selection when early reload policy rejects staging",
)

shaders = ROOT / "crates/horizon-client/src/game/native_shaders.rs"
replace_one_of(
    shaders,
    (
        (
            """    pub(super) fn tick_native_shader_pack(&mut self, path: &Path) {
        let now = Instant::now();
""",
            """    pub(super) fn tick_native_shader_pack(&mut self, path: &Path) {
        if cfg!(feature = "android5-low-memory") {
            return;
        }
        let now = Instant::now();
""",
        ),
        (
            """    pub(super) fn tick_native_shader_pack(&mut self, path: &Path) {
        if !self.renderer.as_ref().is_some_and(|renderer| super::GameRendererBackend::shader_packs_supported(renderer)) {
            return;
        }
        let now = Instant::now();
""",
            """    pub(super) fn tick_native_shader_pack(&mut self, path: &Path) {
        if !self.renderer.as_ref().is_some_and(|renderer| super::GameRendererBackend::shader_packs_supported(renderer)) {
            return;
        }
        if cfg!(feature = "android5-low-memory") {
            return;
        }
        let now = Instant::now();
""",
        ),
    ),
    "Fail closed before native shader-pack fingerprinting or Pack::read on Android5",
)
replace_once(
    shaders,
    """    /// The pack's name in `shaderpacks/`, of either kind (`game/shader_packs.rs`); empty: none.
    pub picked: String,
""",
    """    /// The pack's name in `shaderpacks/`, of either kind (`game/shader_packs.rs`); empty: none.
    pub picked: String,
    /// Runtime-discovered material stages require LabPBR on the next explicit resource load.
    pub(super) needs_labpbr: bool,
""",
    "Store runtime LabPBR requirement on Game rather than in a process-global atomic",
)
replace_once(
    shaders,
    """            let report = check(&pack)
                .map_err(|p| p.iter().map(ToString::to_string).collect::<Vec<String>>())?;
""",
    """            let report = check(&pack)
                .map_err(|p| p.iter().map(ToString::to_string).collect::<Vec<String>>())?;
            #[cfg(feature = "android5-low-memory")]
            if pack.manifest.material.is_some() {
                return Err(vec!["material shader stages require LabPBR maps, disabled by the Android5 low-memory profile".to_owned()]);
            }
""",
    "Reject shader material stages that require disabled LabPBR maps on Android5",
)
replace_once(
    shaders,
    """        // The resources were loaded without a native pack, so without the resource packs'
        // LabPBR maps its material stage reads: load them once, now that one runs.
        if result.as_ref().is_ok_and(|(m, _)| m.material.is_some())
            && !horizon_client::sprites::labpbr_maps()
        {
            horizon_client::sprites::set_labpbr_maps(true);
            log::info!("Horizon: reloading resources for the LabPBR maps a native pack reads");
            self.reload_packs();
        }
""",
    """        // Modern profiles may discover a material stage after startup. Record the requirement
        // on Game and let the next explicit resource-load policy include LabPBR; no global flag.
        #[cfg(not(feature = "android5-low-memory"))]
        if result.as_ref().is_ok_and(|(m, _)| m.material.is_some())
            && !super::sprite_load_policy(&self.settings, false).labpbr_enabled()
            && !self.native_shaders.needs_labpbr
        {
            self.native_shaders.needs_labpbr = true;
            log::info!("Horizon: reloading resources for the LabPBR maps a native pack reads");
            self.reload_packs();
        }
""",
    "Remove late process-global LabPBR re-enable and reload path",
)

shader_packs = ROOT / "crates/horizon-client/src/game/shader_packs.rs"
replace_once(
    shader_packs,
    """    macros: &Macros,
) -> Option<ShaderOptions> {
    let pack = match Pack::open(&Game::shader_packs_dir().join(name)) {
""",
    """    macros: &Macros,
) -> Option<ShaderOptions> {
    if cfg!(feature = "android5-low-memory") {
        return None;
    }
    let pack = match Pack::open(&Game::shader_packs_dir().join(name)) {
""",
    "Reject shader-options Pack::open before any file access on Android5",
)
replace_once(
    shader_packs,
    """pub(super) fn write_shader_options(options: &ShaderOptions) {
    let file = Game::shader_packs_dir().join(horizon_shaders::chosen_file(&options.pack));
""",
    """pub(super) fn write_shader_options(options: &ShaderOptions) {
    if cfg!(feature = "android5-low-memory") {
        return;
    }
    let file = Game::shader_packs_dir().join(horizon_shaders::chosen_file(&options.pack));
""",
    "Disable shader-options file writes on Android5",
)
replace_once(
    shader_packs,
    """pub(super) fn picks_native_pack(settings: &horizon_client::settings::Settings) -> bool {
    let dev = std::env::var("HORIZON_SHADER_PACK").ok();
""",
    """pub(super) fn picks_native_pack(settings: &horizon_client::settings::Settings) -> bool {
    if cfg!(feature = "android5-low-memory") {
        return false;
    }
    let dev = std::env::var("HORIZON_SHADER_PACK").ok();
""",
    "Avoid native shader-pack filesystem probes in the Android5 load policy",
)
replace_once(
    shader_packs,
    """    pub(super) fn shader_pack_inputs(&mut self, camera: glam::DVec3, partial: f32) -> PackInputs {
        static DEV_PACK: std::sync::OnceLock<Option<String>> = std::sync::OnceLock::new();
""",
    """    pub(super) fn shader_pack_inputs(&mut self, camera: glam::DVec3, partial: f32) -> PackInputs {
        if cfg!(feature = "android5-low-memory") {
            return PackInputs::default();
        }
        static DEV_PACK: std::sync::OnceLock<Option<String>> = std::sync::OnceLock::new();
""",
    "Stop shader-pack CPU/GPU worker creation and renderer calls on Android5",
)
replace_once(
    shader_packs,
    """    pub(super) fn open_shader_options(&mut self) {
        let mut macros = Macros::standard();
""",
    """    pub(super) fn open_shader_options(&mut self) {
        if cfg!(feature = "android5-low-memory") {
            self.settings.shader_options = None;
            return;
        }
        let mut macros = Macros::standard();
""",
    "Disable shader-options parsing on Android5",
)
replace_once(
    shader_packs,
    """    pub(super) fn save_shader_options(&mut self) {
        let Some(options) = self.settings.shader_options.take() else {
""",
    """    pub(super) fn save_shader_options(&mut self) {
        if cfg!(feature = "android5-low-memory") {
            self.settings.shader_options = None;
            return;
        }
        let Some(options) = self.settings.shader_options.take() else {
""",
    "Disable shader-options persistence on Android5",
)
replace_once(
    shader_packs,
    """/// Whether the pack `settings` pick (or `HORIZON_SHADER_PACK`) is one of Horizon's own: only
/// then do resource loads read the resource packs' LabPBR maps (`sprites::set_labpbr_maps`).
""",
    """/// Whether the pack `settings` pick (or `HORIZON_SHADER_PACK`) is one of Horizon's own;
/// resource loads copy this decision into their immutable SpriteLoadPolicy.
""",
    "Document per-load LabPBR selection rather than the removed global setter",
)

client_manifest = ROOT / "crates/horizon-client/Cargo.toml"
replace_once(
    client_manifest,
    """audio = ["horizon-client-render/audio"]
""",
    """audio = ["horizon-client-render/audio"]
android5-low-memory = []
""",
    "Declare Android5-only policy feature on horizon-client",
)
android_manifest = ROOT / "crates/horizon-android/Cargo.toml"
replace_once(
    android_manifest,
    """audio = ["horizon-client/audio"]
""",
    """audio = ["horizon-client/audio"]
android5-low-memory = ["horizon-client/android5-low-memory"]
""",
    "Propagate Android5-only policy feature from Android cdylib",
)

build = ROOT / "tools/android_build.py"
replace_android_build_features(build)

print("Applied Android5 ARMv7 sprite policy, bounded PNG/frame preflight, cache/LabPBR/reload disablement and WGPU post-chain/menu-blur suppression while preserving desktop behavior.")
