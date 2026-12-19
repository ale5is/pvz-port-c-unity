use horizon_render_api::{WindowGeneration, WindowGenerationClock};
use raw_window_handle::{HasWindowHandle, RawWindowHandle};
use std::ffi::{CStr, c_char, c_void};
use std::ptr::NonNull;
use std::sync::Arc;
use std::thread::{self, ThreadId};
use std::time::{Duration, Instant};
use winit::window::Window;

unsafe extern "C" {
    fn pavo_egl_create(native_window: *mut c_void) -> *mut c_void;
    fn pavo_egl_make_current(owner: *mut c_void) -> i32;
    fn pavo_egl_context_generation(owner: *const c_void) -> u64;
    fn pavo_egl_suspend(owner: *mut c_void) -> i32;
    fn pavo_egl_resume(owner: *mut c_void, native_window: *mut c_void) -> i32;
    fn pavo_egl_resize(owner: *mut c_void, width: *mut i32, height: *mut i32) -> i32;
    fn pavo_egl_begin_frame(owner: *mut c_void, r: f32, g: f32, b: f32, a: f32) -> i32;
    fn pavo_egl_swap(owner: *mut c_void) -> i32;
    fn pavo_egl_destroy(owner: *mut c_void);
    fn pavo_egl_last_error(owner: *const c_void) -> *const c_char;
}

struct EglOwner {
    handle: NonNull<c_void>,
    owner: ThreadId,
}

impl EglOwner {
    fn new(window: &Window) -> Result<Self, String> {
        let raw = window.window_handle().map_err(|error| error.to_string())?;
        let native_window = match raw.as_raw() {
            RawWindowHandle::AndroidNdk(handle) => handle.a_native_window.as_ptr(),
            _ => return Err("GLES2 EGL owner requires an Android native window".to_owned()),
        };
        let handle = NonNull::new(unsafe { pavo_egl_create(native_window) })
            .ok_or_else(|| "Could not create an EGL ES2 context and window surface".to_owned())?;
        Ok(Self { handle, owner: thread::current().id() })
    }

    fn check_thread(&self) -> Result<*mut c_void, String> {
        if self.owner != thread::current().id() {
            return Err("EGL operation attempted outside the Android render thread".to_owned());
        }
        Ok(self.handle.as_ptr())
    }

    fn error(&self) -> String {
        let pointer = unsafe { pavo_egl_last_error(self.handle.as_ptr()) };
        if pointer.is_null() {
            return "EGL owner failed without an error message".to_owned();
        }
        unsafe { CStr::from_ptr(pointer) }.to_string_lossy().into_owned()
    }

    fn generation(&self) -> Result<u64, String> {
        let handle = self.check_thread()?;
        Ok(unsafe { pavo_egl_context_generation(handle) })
    }

    fn suspend(&self) -> Result<(), String> {
        let handle = self.check_thread()?;
        if unsafe { pavo_egl_suspend(handle) } == 1 { Ok(()) } else { Err(self.error()) }
    }

    fn resume(&self, window: &Window) -> Result<u64, String> {
        let raw = window.window_handle().map_err(|error| error.to_string())?;
        let native_window = match raw.as_raw() {
            RawWindowHandle::AndroidNdk(handle) => handle.a_native_window.as_ptr(),
            _ => return Err("GLES2 EGL resume requires an Android native window".to_owned()),
        };
        let handle = self.check_thread()?;
        if unsafe { pavo_egl_resume(handle, native_window) } != 1 { return Err(self.error()); }
        self.generation()
    }

    fn make_current(&self) -> Result<u64, String> {
        let handle = self.check_thread()?;
        if unsafe { pavo_egl_make_current(handle) } == 1 {
            Ok(unsafe { pavo_egl_context_generation(handle) })
        } else {
            Err(self.error())
        }
    }

    fn begin_frame(&self, clear: [f32; 4]) -> Result<(), String> {
        let handle = self.check_thread()?;
        let ok = unsafe { pavo_egl_begin_frame(handle, clear[0], clear[1], clear[2], clear[3]) };
        if ok == 1 { Ok(()) } else { Err(self.error()) }
    }

    fn resize(&self) -> Result<[u32; 2], String> {
        let handle = self.check_thread()?;
        let mut width = 0;
        let mut height = 0;
        let ok = unsafe { pavo_egl_resize(handle, &mut width, &mut height) };
        if ok != 1 { return Err(self.error()); }
        Ok([width as u32, height as u32])
    }

    fn present(&self) -> Result<(), String> {
        let handle = self.check_thread()?;
        if unsafe { pavo_egl_swap(handle) } == 1 { Ok(()) } else { Err(self.error()) }
    }
}

impl Drop for EglOwner {
    fn drop(&mut self) {
        if self.owner != thread::current().id() {
            log::error!("Refusing to destroy EGL owner outside its render thread");
            return;
        }
        unsafe { pavo_egl_destroy(self.handle.as_ptr()) };
    }
}

/// Owns one EGL context and one GLES2 renderer. Field order is intentional:
/// Rust drops the GL renderer first, while its EGL context is still current,
/// and only then destroys the EGL surface/context/display.
struct CachedSection {
    solid: Vec<super::gles2_native::HorizonTerrainVertex>,
    translucent: Vec<super::gles2_native::HorizonTerrainVertex>,
    ranges: Vec<u32>,
}

struct CachedLod {
    solid: Vec<super::gles2_native::HorizonTerrainVertex>,
    translucent: Vec<super::gles2_native::HorizonTerrainVertex>,
}

const MAX_TERRAIN_RECOVERY_CACHE_BYTES: usize = 32 * 1024 * 1024;
/// Keep texture recovery copies bounded separately from terrain on 1 GiB devices.
const MAX_ASSET_RECOVERY_CACHE_BYTES: usize = 32 * 1024 * 1024;

/// Reserve a monotonically increasing Frame v1 identity without permitting ABA wraparound.
fn next_frame_sequence(current: u64) -> Result<u64, String> {
    current.checked_add(1)
        .ok_or_else(|| "GLES2 Frame v1 sequence exhausted; refusing identity wraparound".to_owned())
}

fn asset_recovery_bytes(assets: &CachedAssets) -> Option<usize> {
    assets.animated_layers.values().try_fold(
        assets.sprite_pixels.len().checked_add(assets.lightmap.len())?,
        |total, pixels| total.checked_add(pixels.len()),
    )
}

fn section_recovery_size(solid: usize, translucent: usize, ranges: usize) -> Option<usize> {
    solid.checked_add(translucent)?
        .checked_mul(std::mem::size_of::<super::gles2_native::HorizonTerrainVertex>())?
        .checked_add(ranges.checked_mul(std::mem::size_of::<u32>())?)
}

fn section_recovery_bytes(section: &CachedSection) -> Option<usize> {
    // Account allocator-reserved storage, not only initialized elements.
    section_recovery_size(section.solid.capacity(), section.translucent.capacity(), section.ranges.capacity())
}

fn lod_recovery_size(solid: usize, translucent: usize) -> Option<usize> {
    solid.checked_add(translucent)?
        .checked_mul(std::mem::size_of::<super::gles2_native::HorizonTerrainVertex>())
}

fn lod_recovery_bytes(tile: &CachedLod) -> Option<usize> {
    // Vec capacity is the actual retained allocation and may exceed its length.
    lod_recovery_size(tile.solid.capacity(), tile.translucent.capacity())
}

#[cfg(test)]
mod terrain_recovery_cache_tests {
    use super::{
        lod_recovery_bytes, lod_recovery_size, section_recovery_bytes,
        section_recovery_size, CachedLod, CachedSection,
    };

    #[test]
    fn section_budget_counts_reserved_capacity_not_only_length() {        let section = CachedSection {
            solid: Vec::with_capacity(17),
            translucent: Vec::with_capacity(9),
            ranges: Vec::with_capacity(5),
        };
        assert_eq!(
            section_recovery_bytes(&section),
            section_recovery_size(
                section.solid.capacity(),
                section.translucent.capacity(),
                section.ranges.capacity(),
            ),
        );
        assert_eq!(section.solid.len(), 0);
        assert!(section_recovery_bytes(&section).unwrap() > 0);
    }

    #[test]
    fn lod_budget_counts_reserved_capacity_not_only_length() {
        let tile = CachedLod {
            solid: Vec::with_capacity(13),
            translucent: Vec::with_capacity(7),
        };
        assert_eq!(
            lod_recovery_bytes(&tile),
            lod_recovery_size(tile.solid.capacity(), tile.translucent.capacity()),
        );
        assert_eq!(tile.solid.len(), 0);
        assert!(lod_recovery_bytes(&tile).unwrap() > 0);
    }

    #[test]
    fn terrain_recovery_size_rejects_integer_overflow() {
        assert!(section_recovery_size(usize::MAX, 1, 0).is_none());
        assert!(lod_recovery_size(usize::MAX, 1).is_none());
        assert!(section_recovery_size(0, 0, usize::MAX).is_none());
    }
}

struct CachedAssets {
    sprite_pixels: Arc<[u8]>,

    layers: usize,
    sprite_size: i32,
    lightmap: Arc<[u8]>,

    lightmap_width: i32,
    lightmap_height: i32,
    uv_steps: f32,
    animated_layers: std::collections::HashMap<u32, Arc<[u8]>>,
}

pub(crate) struct Runtime {
    renderer: super::gles2_native::Backend,
    egl: EglOwner,
    context_generation: u64,
    /// EGL generation in which the current back buffer was cleared and drawn.
    frame_context_generation: u64,
    /// Monotonic source-frame identity carried by the borrowed Frame v1 packet.
    frame_sequence: u64,
    window_generation: WindowGenerationClock,
    surface_attached: bool,
    initialized: bool,
    hud_ready: bool,
    /// Last successfully uploaded atlas animation state, in atlas animation order.
    hud_animation_states: Vec<(usize, usize, u32)>,
    cached_assets: Option<CachedAssets>,
    /// Reused CPU staging allocation for normal and additive entity batches.
    entity_scratch: Vec<super::gles2_native::Gles2EntityVertex>,
    /// Cached camera-centered End sky mesh; only atlas UV changes rebuild it.
    end_sky_cache: Option<([f32; 4], Vec<super::gles2_native::Gles2EntityVertex>)>,
    /// CPU terrain retained for EGL recovery is capped independently of GPU memory.
    recovery_cache_bytes: usize,
    cached_sections: std::collections::HashMap<[i32; 3], CachedSection>,
    /// Active dimension layout and exact section coverage used by far-terrain LOD.
    detail_min_y: i32,
    detail_sections: u32,
    detail_columns: std::collections::HashMap<(i32, i32), std::collections::HashSet<i32>>,
    detail_revision: u64,
    cached_lods: std::collections::HashMap<[i32; 3], CachedLod>,
    retiring_lods: std::collections::HashMap<[i32; 3], (CachedLod, Instant)>,
}

impl Runtime {
    pub(crate) fn new(window: &Window) -> Result<Self, String> {
        let egl = EglOwner::new(window)?;
        egl.make_current()?;
        let renderer = super::gles2_native::Backend::new()?;
        let context_generation = egl.generation()?;
        Ok(Self {
            renderer, egl, context_generation, frame_context_generation: 0,
            frame_sequence: 0,
            window_generation: WindowGenerationClock::default(),
            surface_attached: true, initialized: false, hud_ready: false,
            hud_animation_states: Vec::new(),
            cached_assets: None, entity_scratch: Vec::new(), end_sky_cache: None,
            recovery_cache_bytes: 0,
            cached_sections: std::collections::HashMap::new(),
            detail_min_y: 0, detail_sections: 0,
            detail_columns: std::collections::HashMap::new(), detail_revision: 0,
            cached_lods: std::collections::HashMap::new(),
            retiring_lods: std::collections::HashMap::new(),
        })
    }

    pub(crate) fn window_generation(&self) -> WindowGeneration {
        self.window_generation.active()
    }

    /// Revision captured by asynchronous far-mesh jobs; reject results from an older layout.
    pub(crate) fn detail_revision(&self) -> u64 {
        self.detail_revision
    }

    /// Rebuild exact vertical section coverage when the active dimension changes.
    pub(crate) fn set_world_layout(
        &mut self, generation: WindowGeneration, min_y: i32, sections: u32,
    ) -> Result<(), String> {
        self.ensure_window_generation(generation)?;
        self.ensure_surface_attached()?;
        if sections == 0 || sections > 1024
            || i64::from(min_y) + i64::from(sections) > i64::from(i32::MAX) + 1
        {
            return Err("Invalid GLES2 world section layout (expected 1..=1024 sections)".to_owned());
        }
        let mut next = std::collections::HashMap::<(i32, i32), std::collections::HashSet<i32>>::new();
        for key in self.cached_sections.keys() {
            let y = i64::from(key[1]) - i64::from(min_y);
            if (0..i64::from(sections)).contains(&y) {
                next.entry((key[0], key[2])).or_default().insert(key[1]);
            }
        }
        let layout_changed = self.detail_min_y != min_y || self.detail_sections != sections;
        let old_complete = self.complete_detail_columns();
        let next_complete = Self::complete_detail_columns_for(&next, min_y, sections);
        // A dimension/layout transition invalidates far-tile coverage even if
        // the same x/z columns happen to be complete in both vertical ranges.
        let coverage_changed = layout_changed || old_complete != next_complete;
        let next_revision = if coverage_changed {
            self.detail_revision.checked_add(1)
                .ok_or_else(|| "GLES2 LOD detail revision exhausted".to_owned())?
        } else {
            self.detail_revision
        };
        if coverage_changed {
            let retained_section_bytes = self.cached_sections.values()
                .try_fold(0usize, |total, section| {
                    total.checked_add(section_recovery_bytes(section)
                        .ok_or_else(|| "Horizon section recovery-cache size overflow".to_owned())?)
                        .ok_or_else(|| "Horizon recovery-cache accounting overflow".to_owned())
                })?;
            if self.initialized {
                // Ensure the current context before clearing the old GPU LODs.
                // Context recovery replays the CPU caches; clearing them below
                // then leaves only near-section geometry for the new layout.
                self.ensure_context_current()?;
                self.renderer.clear_lods()?;
            }
            self.cached_lods.clear();
            self.retiring_lods.clear();
            self.recovery_cache_bytes = retained_section_bytes;
        }
        self.detail_min_y = min_y;
        self.detail_sections = sections;
        self.detail_columns = next;
        self.detail_revision = next_revision;
        Ok(())
    }

    fn complete_detail_columns_for(
        columns: &std::collections::HashMap<(i32, i32), std::collections::HashSet<i32>>,
        min_y: i32, sections: u32,
    ) -> Vec<(i32, i32)> {
        let end = i64::from(min_y) + i64::from(sections);
        let mut complete: Vec<_> = columns.iter()
            .filter_map(|(&(x, z), ys)| {
                (ys.len() == sections as usize
                    && (0..sections).all(|offset| {
                        let y = i64::from(min_y) + i64::from(offset);
                        y < end && ys.contains(&(y as i32))
                    }))
                    .then_some((x, z))
            })
            .collect();
        complete.sort_unstable();
        complete
    }

    pub(crate) fn complete_detail_columns(&self) -> Vec<(i32, i32)> {
        Self::complete_detail_columns_for(
            &self.detail_columns, self.detail_min_y, self.detail_sections,
        )
    }

    fn validate_detail_section_upload(&self, key: [i32; 3]) -> Result<(), String> {
        if self.detail_sections == 0 { return Ok(()); }
        let offset = i64::from(key[1]) - i64::from(self.detail_min_y);
        if !(0..i64::from(self.detail_sections)).contains(&offset) {
            return Err("GLES2 section key is outside the active world layout".to_owned());
        }
        let column = (key[0], key[2]);
        let old_len = self.detail_columns.get(&column).map_or(0, |ys| ys.len());
        let had_section = self.detail_columns.get(&column).is_some_and(|ys| ys.contains(&key[1]));
        if !had_section && old_len.checked_add(1) == Some(self.detail_sections as usize)
            && self.detail_revision == u64::MAX
        {
            return Err("GLES2 LOD detail revision exhausted".to_owned());
        }
        Ok(())
    }

    fn set_detail_section(&mut self, key: [i32; 3], meshed: bool) -> Result<(), String> {
        if self.detail_sections == 0 { return Ok(()); }
        let offset = i64::from(key[1]) - i64::from(self.detail_min_y);
        if !(0..i64::from(self.detail_sections)).contains(&offset) {
            return Err("GLES2 section key is outside the active world layout".to_owned());
        }
        let column = (key[0], key[2]);
        let old_len = self.detail_columns.get(&column).map_or(0, |ys| ys.len());
        let had_section = self.detail_columns.get(&column).is_some_and(|ys| ys.contains(&key[1]));
        let was_complete = old_len == self.detail_sections as usize;
        let next_len = match (meshed, had_section) {
            (true, false) => old_len.checked_add(1)
                .ok_or_else(|| "GLES2 detail section count overflow".to_owned())?,
            (false, true) => old_len.checked_sub(1)
                .ok_or_else(|| "GLES2 detail section count underflow".to_owned())?,
            _ => old_len,
        };
        let is_complete = next_len == self.detail_sections as usize;
        let next_revision = if was_complete != is_complete {
            self.detail_revision.checked_add(1)
                .ok_or_else(|| "GLES2 LOD detail revision exhausted".to_owned())?
        } else { self.detail_revision };
        let empty = {
            let ys = self.detail_columns.entry(column).or_default();
            if meshed { ys.insert(key[1]); } else { ys.remove(&key[1]); }
            ys.is_empty()
        };
        if empty { self.detail_columns.remove(&column); }
        self.detail_revision = next_revision;
        Ok(())
    }

    fn ensure_window_generation(&self, expected: WindowGeneration) -> Result<(), String> {
        if self.window_generation.accepts(expected) {
            Ok(())
        } else {
            Err(format!(
                "Stale GLES2 window work: expected generation {}, active generation {}",
                expected.get(),
                self.window_generation.active().get(),
            ))
        }
    }

    fn advance_window_generation(&mut self) -> Result<WindowGeneration, String> {
        let next_value = self.window_generation.active().get()
            .checked_add(1)
            .ok_or_else(|| "GLES2 window generation counter exhausted".to_owned())?;
        let next = WindowGeneration::new(next_value)
            .ok_or_else(|| "GLES2 window generation cannot be zero".to_owned())?;
        if !self.window_generation.advance(next) {
            return Err("GLES2 window generation failed to advance monotonically".to_owned());
        }
        Ok(next)
    }

    fn ensure_surface_attached(&self) -> Result<(), String> {
        if !self.surface_attached {
            return Err("EGL window surface is detached; resume it before rendering or uploading".to_owned());
        }
        Ok(())
    }

    /// Rebuild every GLES object if EGL reports that the driver lost its context
    /// while the native window remained attached.
    fn ensure_context_current(&mut self) -> Result<(), String> {
        let generation = self.egl.make_current()?;
        if generation == self.context_generation {
            return Ok(());
        }
        self.renderer.abandon();
        self.renderer = super::gles2_native::Backend::new()?;
        self.initialized = false;
        self.hud_ready = false;
        self.hud_animation_states.clear();
        if let Some(assets) = self.cached_assets.as_ref() {
            let restore = (|| -> Result<(), String> {
                self.renderer.initialize(
                    self.window_generation.active(), &assets.sprite_pixels, assets.layers, assets.sprite_size,
                    &assets.lightmap, assets.lightmap_width, assets.lightmap_height, assets.uv_steps,
                )?;
                for (layer, pixels) in &assets.animated_layers {
                    self.renderer.update_atlas_layer(*layer, pixels)?;
                }
                for (key, section) in &self.cached_sections {
                    self.renderer.upload_section(*key, &section.solid, &section.translucent, &section.ranges)?;
                }
                for (key, tile) in &self.cached_lods {
                    self.renderer.upload_lod(*key, &tile.solid, &tile.translucent)?;
                }
                for (key, (tile, _)) in &self.retiring_lods {
                    self.renderer.upload_lod(*key, &tile.solid, &tile.translucent)?;
                    self.renderer.remove_lod(*key)?;
                }
                Ok(())
            })();
            if let Err(error) = restore {
                self.renderer.abandon();
                self.renderer = super::gles2_native::Backend::new()
                    .map_err(|reset| format!("{error}; additionally failed to reset GLES2 backend: {reset}"))?;
                return Err(error);
            }
            self.initialized = true;
        }
        // Commit the new generation only after every cached GPU resource has
        // been restored. On failure, the next frame must retry recovery.
        self.context_generation = generation;
        let restored_at = Instant::now();
        for (_, retired_at) in self.retiring_lods.values_mut() {
            *retired_at = restored_at;
        }
        Ok(())
    }

    pub(crate) fn initialize(
        &mut self, generation: WindowGeneration, sprite_pixels: &[u8], layers: usize, sprite_size: i32,
        lightmap: &[u8], lightmap_width: i32, lightmap_height: i32, uv_steps: f32,
    ) -> Result<(), String> {
        self.ensure_window_generation(generation)?;
        self.ensure_surface_attached()?;
        if layers == 0 || sprite_size <= 0
            || !uv_steps.is_finite() || uv_steps <= 0.0
        {
            return Err("GLES2 atlas requires positive dimensions and finite positive UV steps".to_owned());
        }
        let expected_sprite_bytes = layers
            .checked_mul(sprite_size as usize)
            .and_then(|edge| edge.checked_mul(sprite_size as usize))
            .and_then(|pixels| pixels.checked_mul(4))
            .ok_or_else(|| "GLES2 sprite atlas dimensions overflow".to_owned())?;
        let expected_lightmap_bytes = (lightmap_width as usize)
            .checked_mul(lightmap_height as usize)
            .and_then(|pixels| pixels.checked_mul(4))
            .ok_or_else(|| "GLES2 lightmap dimensions overflow".to_owned())?;
        if sprite_pixels.len() != expected_sprite_bytes
            || lightmap_width != 16 || lightmap_height != 16
            || lightmap.len() != expected_lightmap_bytes
        {
            return Err("GLES2 atlas dimensions must match its pixels and the lightmap must be exactly 16×16 RGBA".to_owned());
        }
        let initial_asset_bytes = sprite_pixels.len().checked_add(lightmap.len())
            .ok_or_else(|| "GLES2 asset recovery-cache size overflow".to_owned())?;
        if initial_asset_bytes > MAX_ASSET_RECOVERY_CACHE_BYTES {
            return Err(format!(
                "GLES2 texture recovery cache requires {} MiB; limit is {} MiB",
                initial_asset_bytes / (1024 * 1024),
                MAX_ASSET_RECOVERY_CACHE_BYTES / (1024 * 1024),
            ));
        }
        let mut cached_sprites = Vec::new();
        cached_sprites.try_reserve_exact(sprite_pixels.len())
            .map_err(|_| "Not enough memory to retain GLES2 atlas for context recovery".to_owned())?;
        cached_sprites.extend_from_slice(sprite_pixels);
        let mut cached_lightmap = Vec::new();
        cached_lightmap.try_reserve_exact(lightmap.len())
            .map_err(|_| "Not enough memory to retain GLES2 lightmap for context recovery".to_owned())?;
        cached_lightmap.extend_from_slice(lightmap);
        let cached_assets = CachedAssets {
            sprite_pixels: Arc::from(cached_sprites), layers, sprite_size,
            lightmap: Arc::from(cached_lightmap), lightmap_width, lightmap_height, uv_steps,
            animated_layers: std::collections::HashMap::new(),
        };
        self.ensure_context_current()?;
        self.renderer.initialize(generation, sprite_pixels, layers, sprite_size,
            lightmap, lightmap_width, lightmap_height, uv_steps)?;
        self.cached_assets = Some(cached_assets);
        self.initialized = true;
        Ok(())
    }

    /// Release only the native window surface; retain the context and GPU objects when possible.
    pub(crate) fn suspend(&mut self, generation: WindowGeneration) -> Result<(), String> {
        self.ensure_window_generation(generation)?;
        if !self.surface_attached {
            return Ok(());
        }
        self.egl.suspend()?;
        self.surface_attached = false;
        // A recreated Android window has an undefined back buffer even when
        // the EGL context itself survives suspension.
        self.frame_context_generation = 0;
        self.hud_ready = false;
        Ok(())
    }

    /// Reattach to the resumed Android window. If EGL had to recreate its context,
    /// replace the invalid GL backend and require the caller to upload assets again.
    pub(crate) fn resume(&mut self, generation: WindowGeneration, window: &Window) -> Result<bool, String> {
        self.ensure_window_generation(generation)?;
        if self.surface_attached {
            return Ok(false);
        }
        let generation = self.egl.resume(window)?;
        self.advance_window_generation()?;
        self.surface_attached = true;
        let context_changed = generation != self.context_generation;
        if context_changed {
            self.renderer.abandon();
            self.renderer = super::gles2_native::Backend::new()?;
            // Do not commit context_generation yet. If cached GPU restoration
            // fails, the next frame must still detect the generation mismatch
            // and retry recovery instead of remaining permanently uninitialized.
            self.initialized = false;
            self.hud_ready = false;
            self.hud_animation_states.clear();
        }
        if self.initialized {
            return Ok(context_changed);
        }
        if let Some(assets) = self.cached_assets.as_ref() {
            let restore = (|| -> Result<(), String> {
                self.renderer.initialize(
                    self.window_generation.active(), &assets.sprite_pixels, assets.layers, assets.sprite_size,
                    &assets.lightmap, assets.lightmap_width, assets.lightmap_height, assets.uv_steps,
                )?;
                for (layer, pixels) in &assets.animated_layers {
                    self.renderer.update_atlas_layer(*layer, pixels)?;
                }
                for (key, section) in &self.cached_sections {
                    self.renderer.upload_section(
                        *key, &section.solid, &section.translucent, &section.ranges,
                    )?;
                }
                for (key, tile) in &self.cached_lods {
                    self.renderer.upload_lod(*key, &tile.solid, &tile.translucent)?;
                }
                for (key, (tile, _)) in &self.retiring_lods {
                    self.renderer.upload_lod(*key, &tile.solid, &tile.translucent)?;
                    self.renderer.remove_lod(*key)?;
                }
                Ok(())
            })();
            if let Err(error) = restore {
                self.renderer = super::gles2_native::Backend::new()
                    .map_err(|reset| format!("{error}; additionally failed to reset GLES2 backend: {reset}"))?;
                return Err(error);
            }
            self.initialized = true;
        }
        if context_changed {
            // Commit only after all cached assets, sections and LODs have
            // restored successfully. With no cached assets, the empty context
            // is still a valid committed state.
            self.context_generation = generation;
            let restored_at = Instant::now();
            for (_, retired_at) in self.retiring_lods.values_mut() {
                *retired_at = restored_at;
            }
        }
        Ok(context_changed)
    }

    pub(crate) fn is_initialized(&self) -> bool {
        self.initialized
    }

    /// Reject oversized meshes before allocating duplicate CPU staging buffers.
    fn check_section_cache_budget(
        &self, key: [i32; 3], solid: usize, translucent: usize, ranges: usize,
    ) -> Result<(), String> {
        let replacement = section_recovery_size(solid, translucent, ranges)
            .ok_or_else(|| "Horizon section recovery-cache size overflow".to_owned())?;
        let previous = match self.cached_sections.get(&key) {
            Some(section) => section_recovery_bytes(section)
                .ok_or_else(|| "Existing Horizon section recovery-cache size overflow".to_owned())?,
            None => 0,
        };
        let next = self.recovery_cache_bytes.checked_sub(previous)
            .and_then(|used| used.checked_add(replacement))
            .ok_or_else(|| "Horizon section recovery-cache accounting overflow".to_owned())?;
        if next > MAX_TERRAIN_RECOVERY_CACHE_BYTES {
            return Err(format!(
                "Horizon terrain recovery cache budget exceeded before staging: {} MiB used, {} MiB limit",
                next / (1024 * 1024),
                MAX_TERRAIN_RECOVERY_CACHE_BYTES / (1024 * 1024),
            ));
        }
        Ok(())
    }

    fn check_lod_cache_budget(
        &self, key: [i32; 3], solid: usize, translucent: usize,
    ) -> Result<(), String> {
        let replacement = lod_recovery_size(solid, translucent)
            .ok_or_else(|| "Horizon LOD recovery-cache size overflow".to_owned())?;
        let cached = match self.cached_lods.get(&key) {
            Some(tile) => lod_recovery_bytes(tile)
                .ok_or_else(|| "Existing Horizon LOD recovery-cache size overflow".to_owned())?,
            None => 0,
        };
        let retiring = match self.retiring_lods.get(&key) {
            Some((tile, _)) => lod_recovery_bytes(tile)
                .ok_or_else(|| "Retiring Horizon LOD recovery-cache size overflow".to_owned())?,
            None => 0,
        };
        let previous = cached.checked_add(retiring)
            .ok_or_else(|| "Existing Horizon LOD recovery-cache accounting overflow".to_owned())?;
        let next = self.recovery_cache_bytes.checked_sub(previous)
            .and_then(|used| used.checked_add(replacement))
            .ok_or_else(|| "Horizon LOD recovery-cache accounting overflow".to_owned())?;
        if next > MAX_TERRAIN_RECOVERY_CACHE_BYTES {
            return Err(format!(
                "Horizon terrain recovery cache budget exceeded before staging: {} MiB used, {} MiB limit",
                next / (1024 * 1024),
                MAX_TERRAIN_RECOVERY_CACHE_BYTES / (1024 * 1024),
            ));
        }
        Ok(())
    }

    pub(crate) fn begin_frame(&mut self, generation: WindowGeneration, clear: [f32; 4]) -> Result<[u32; 2], String> {
        self.ensure_window_generation(generation)?;
        self.ensure_surface_attached()?;
        // Retry a previously failed resume restoration before rejecting the
        // frame as uninitialized. context_generation remains old until restore
        // succeeds, so ensure_context_current() can safely retry here.
        self.ensure_context_current()?;
        if !self.initialized {
            return Err("GLES2 assets must be initialized before presenting a frame".to_owned());
        }
        // A new frame invalidates any prior HUD-ready token. Only a successful
        // draw_hud() after this clear may make the current back buffer presentable.
        self.hud_ready = false;
        self.frame_context_generation = self.context_generation;
        self.egl.begin_frame(clear)?;
        self.egl.resize()
    }

    pub(crate) fn upload_horizon_section(
        &mut self, generation: WindowGeneration, key: [i32; 3],
        mesh: &horizon_client::mesher::SectionMesh,
        eye_in_section: [f32; 3],
    ) -> Result<(), String> {
        self.ensure_window_generation(generation)?;
        self.ensure_surface_attached()?;
        let ranges = super::gles2_native::visible_solid_ranges(&mesh.sides, eye_in_section)?;
        self.check_section_cache_budget(key, mesh.solid.len(), mesh.translucent.len(), ranges.len())?;
        let solid = super::gles2_native::copy_section_vertices(&mesh.solid)?;
        let translucent = super::gles2_native::copy_section_vertices(&mesh.translucent)?;
        self.upload_section(generation, key, solid, translucent, ranges)
    }

    /// Upload owned CPU staging buffers and retain those same allocations for
    /// context recovery. Passing slices and cloning here doubled resident
    /// terrain memory on the 1 GiB Android target.
    pub(crate) fn upload_section(
        &mut self, generation: WindowGeneration, key: [i32; 3],
        solid: Vec<super::gles2_native::HorizonTerrainVertex>,
        translucent: Vec<super::gles2_native::HorizonTerrainVertex>,
        ranges: Vec<u32>,
    ) -> Result<(), String> {
        self.ensure_window_generation(generation)?;
        self.ensure_surface_attached()?;
        if !self.initialized { return Err("GLES2 assets must be reinitialized after EGL context loss".to_owned()); }
        let replacement = CachedSection { solid, translucent, ranges };
        let replacement_bytes = section_recovery_bytes(&replacement)
            .ok_or_else(|| "Horizon section recovery-cache size overflow".to_owned())?;
        let previous_bytes = match self.cached_sections.get(&key) {
            Some(section) => section_recovery_bytes(section)
                .ok_or_else(|| "Existing Horizon section recovery-cache size overflow".to_owned())?,
            None => 0,
        };
        let next_bytes = self.recovery_cache_bytes.checked_sub(previous_bytes)
            .and_then(|used| used.checked_add(replacement_bytes))
            .ok_or_else(|| "Horizon section recovery-cache accounting overflow".to_owned())?;
        if next_bytes > MAX_TERRAIN_RECOVERY_CACHE_BYTES {
            return Err(format!(
                "Horizon terrain recovery cache budget exceeded: {} MiB used, {} MiB limit",
                next_bytes / (1024 * 1024),
                MAX_TERRAIN_RECOVERY_CACHE_BYTES / (1024 * 1024),
            ));
        }
        self.validate_detail_section_upload(key)?;
        self.ensure_context_current()?;
        self.renderer.upload_section(key, &replacement.solid, &replacement.translucent, &replacement.ranges)?;
        self.set_detail_section(key, true)?;
        self.cached_sections.insert(key, replacement);
        self.recovery_cache_bytes = next_bytes;
        Ok(())
    }

    /// Convert a finished Horizon far-tile mesh and stage it on the EGL owner thread.
    pub(crate) fn upload_lod_mesh(
        &mut self, generation: WindowGeneration, expected_detail_revision: u64,
        key: [i32; 3], mesh: &horizon_client::mesher::SectionMesh,
    ) -> Result<(), String> {
        self.ensure_window_generation(generation)?;
        self.ensure_surface_attached()?;
        if expected_detail_revision != self.detail_revision {
            return Err(format!(
                "Discarding stale GLES2 far mesh from detail revision {}; active revision is {}",
                expected_detail_revision, self.detail_revision,
            ));
        }
        self.check_lod_cache_budget(key, mesh.solid.len(), mesh.translucent.len())?;
        let solid = super::gles2_native::copy_section_vertices(&mesh.solid)?;
        let translucent = super::gles2_native::copy_section_vertices(&mesh.translucent)?;
        self.upload_lod(generation, key, solid, translucent)
    }

    /// Stage and retain far meshes separately from near sections so EGL context
    /// recovery can restore them without interpreting LOD coordinates as chunks.
    pub(crate) fn upload_lod(
        &mut self, generation: WindowGeneration, key: [i32; 3],
        solid: Vec<super::gles2_native::HorizonTerrainVertex>,
        translucent: Vec<super::gles2_native::HorizonTerrainVertex>,
    ) -> Result<(), String> {
        self.ensure_window_generation(generation)?;
        self.ensure_surface_attached()?;
        if !self.initialized {
            return Err("GLES2 assets must be reinitialized after EGL context loss".to_owned());
        }
        if !(0..=22).contains(&key[2]) {
            return Err("Horizon LOD level must be between 0 and 22".to_owned());
        }
        let replacement = CachedLod { solid, translucent };
        let replacement_bytes = lod_recovery_bytes(&replacement)
            .ok_or_else(|| "Horizon LOD recovery-cache size overflow".to_owned())?;
        let previous_cached_bytes = match self.cached_lods.get(&key) {
            Some(tile) => lod_recovery_bytes(tile)
                .ok_or_else(|| "Existing Horizon LOD recovery-cache size overflow".to_owned())?,
            None => 0,
        };
        let previous_retiring_bytes = match self.retiring_lods.get(&key) {
            Some((tile, _)) => lod_recovery_bytes(tile)
                .ok_or_else(|| "Retiring Horizon LOD recovery-cache size overflow".to_owned())?,
            None => 0,
        };
        let previous_bytes = previous_cached_bytes.checked_add(previous_retiring_bytes)
            .ok_or_else(|| "Existing Horizon LOD recovery-cache accounting overflow".to_owned())?;
        let next_bytes = self.recovery_cache_bytes.checked_sub(previous_bytes)
            .and_then(|used| used.checked_add(replacement_bytes))
            .ok_or_else(|| "Horizon LOD recovery-cache accounting overflow".to_owned())?;
        if next_bytes > MAX_TERRAIN_RECOVERY_CACHE_BYTES {
            return Err(format!(
                "Horizon terrain recovery cache budget exceeded: {} MiB used, {} MiB limit",
                next_bytes / (1024 * 1024),
                MAX_TERRAIN_RECOVERY_CACHE_BYTES / (1024 * 1024),
            ));
        }
        self.ensure_context_current()?;
        self.renderer.upload_lod(key, &replacement.solid, &replacement.translucent)?;
        self.retiring_lods.remove(&key);
        self.cached_lods.insert(key, replacement);
        self.recovery_cache_bytes = next_bytes;
        Ok(())
    }

    pub(crate) fn remove_lod(&mut self, generation: WindowGeneration, key: [i32; 3]) -> Result<(), String> {
        self.ensure_window_generation(generation)?;
        self.ensure_surface_attached()?;
        if !self.initialized {
            return Err("GLES2 assets must be reinitialized after EGL context loss".to_owned());
        }
        self.ensure_context_current()?;
        self.renderer.remove_lod(key)?;
        if let Some(tile) = self.cached_lods.remove(&key) {
            self.retiring_lods.insert(key, (tile, Instant::now()));
        }
        Ok(())
    }

    pub(crate) fn clear_lods(&mut self, generation: WindowGeneration) -> Result<(), String> {
        self.ensure_window_generation(generation)?;
        self.ensure_surface_attached()?;
        if !self.initialized {
            return Err("GLES2 assets must be reinitialized after EGL context loss".to_owned());
        }
        self.ensure_context_current()?;
        let retained_section_bytes = self.cached_sections.values()
            .try_fold(0usize, |total, section| {
                total.checked_add(section_recovery_bytes(section)
                    .ok_or_else(|| "Horizon section recovery-cache size overflow".to_owned())?)
                    .ok_or_else(|| "Horizon recovery-cache accounting overflow".to_owned())
            })?;
        self.renderer.clear_lods()?;
        self.cached_lods.clear();
        self.retiring_lods.clear();
        self.recovery_cache_bytes = retained_section_bytes;
        Ok(())
    }

    pub(crate) fn remove_column(&mut self, generation: WindowGeneration, x: i32, z: i32) -> Result<(), String> {
        self.ensure_window_generation(generation)?;
        if !self.initialized { return Err("GLES2 assets must be reinitialized after EGL context loss".to_owned()); }
        self.ensure_surface_attached()?;
        self.ensure_context_current()?;
        let removed_bytes = self.cached_sections.iter()
            .filter(|(key, _)| key[0] == x && key[2] == z)
            .try_fold(0usize, |total, (_, section)| {
                total.checked_add(section_recovery_bytes(section)
                    .ok_or_else(|| "Horizon section recovery-cache size overflow".to_owned())?)
                    .ok_or_else(|| "Horizon recovery-cache accounting overflow".to_owned())
            })?;
        let remaining_bytes = self.recovery_cache_bytes.checked_sub(removed_bytes)
            .ok_or_else(|| "Horizon section recovery-cache accounting underflow".to_owned())?;
        let was_complete = self.complete_detail_columns().binary_search(&(x, z)).is_ok();
        let next_revision = if was_complete {
            self.detail_revision.checked_add(1)
                .ok_or_else(|| "GLES2 LOD detail revision exhausted".to_owned())?
        } else { self.detail_revision };
        self.renderer.remove_column(x, z)?;
        self.cached_sections.retain(|key, _| key[0] != x || key[2] != z);
        self.detail_columns.remove(&(x, z));
        self.detail_revision = next_revision;
        self.recovery_cache_bytes = remaining_bytes;
        Ok(())
    }

    pub(crate) fn clear_sections(&mut self, generation: WindowGeneration) -> Result<(), String> {
        self.ensure_window_generation(generation)?;
        if !self.initialized { return Err("GLES2 assets must be reinitialized after EGL context loss".to_owned()); }
        self.ensure_surface_attached()?;
        self.ensure_context_current()?;
        let retained_lod_bytes = self.cached_lods.values()
            .chain(self.retiring_lods.values().map(|(tile, _)| tile))
            .try_fold(0usize, |total, tile| {
                total.checked_add(lod_recovery_bytes(tile)
                    .ok_or_else(|| "Horizon LOD recovery-cache size overflow".to_owned())?)
                    .ok_or_else(|| "Horizon recovery-cache accounting overflow".to_owned())
            })?;
        let had_complete_columns = !self.complete_detail_columns().is_empty();
        let next_revision = if had_complete_columns {
            self.detail_revision.checked_add(1)
                .ok_or_else(|| "GLES2 LOD detail revision exhausted".to_owned())?
        } else { self.detail_revision };
        self.renderer.clear_sections()?;
        self.cached_sections.clear();
        self.detail_columns.clear();
        self.detail_revision = next_revision;
        self.recovery_cache_bytes = retained_lod_bytes;
        Ok(())
    }

    pub(crate) fn draw_sections(
        &mut self, generation: WindowGeneration, mvp: &[f32; 16], camera: &[f64; 3],
        fog_color: &[f32; 4], fog_range: &[f32; 4], max_section_distance: f32,
        draw_solid: bool, draw_translucent: bool,
    ) -> Result<(), String> {        self.ensure_window_generation(generation)?;
        if !self.initialized { return Err("GLES2 assets must be reinitialized after EGL context loss".to_owned()); }
        self.ensure_surface_attached()?;
        self.ensure_context_current()?;
        let expired_bytes = self.retiring_lods.values()
            .filter(|(_, retired_at)| retired_at.elapsed() >= Duration::from_millis(600))
            .try_fold(0usize, |total, (tile, _)| {
                total.checked_add(lod_recovery_bytes(tile)
                    .ok_or_else(|| "Retiring Horizon LOD recovery-cache size overflow".to_owned())?)
                    .ok_or_else(|| "Horizon recovery-cache accounting overflow".to_owned())
            })?;
        let remaining_bytes = self.recovery_cache_bytes.checked_sub(expired_bytes)
            .ok_or_else(|| "Horizon LOD recovery-cache accounting underflow".to_owned())?;
        self.renderer.draw_sections(
            mvp, camera, fog_color, fog_range, max_section_distance, draw_solid, draw_translucent,
        )?;
        self.retiring_lods.retain(|_, (_, retired_at)| {
            retired_at.elapsed() < Duration::from_millis(600)
        });
        self.recovery_cache_bytes = remaining_bytes;
        Ok(())
    }

    pub(crate) fn draw_hud(
        &mut self,
        generation: WindowGeneration,
        frame: &horizon_client_render::gles2_hud::Gles2HudFrame<'_>,
        framebuffer_size: [u32; 2],
    ) -> Result<(), String> {
        self.ensure_window_generation(generation)?;
        self.ensure_surface_attached()?;
        // Invalidate before context restoration or native drawing: either may
        // fail after a previous frame had set hud_ready.
        self.hud_ready = false;
        self.ensure_context_current()?;
        if self.hud_animation_states.len() != frame.animation_state_count {
            self.hud_animation_states.resize(
                frame.animation_state_count,
                (usize::MAX, usize::MAX, u32::MAX),
            );
        }
        self.renderer.draw_hud(frame, framebuffer_size)?;
        // Commit only the animation frames whose atlas patches were uploaded and
        // drawn successfully. A failed GL update leaves the previous state intact.
        for &(index, state) in &frame.animation_states {
            if let Some(previous) = self.hud_animation_states.get_mut(index) {
                *previous = state;
            }
        }
        self.hud_ready = true;
        Ok(())
    }

    /// Invalidate boot HUD textures when the real resource-pack UI atlas arrives.
    /// Context restoration and GL deletion remain on the EGL owner thread.
    pub(crate) fn invalidate_hud(&mut self, generation: WindowGeneration) -> Result<(), String> {
        self.ensure_window_generation(generation)?;
        self.ensure_surface_attached()?;
        self.hud_ready = false;
        self.ensure_context_current()?;
        self.renderer.invalidate_hud()?;
        self.hud_animation_states.clear();
        Ok(())
    }

    /// Render one launcher's or game's CPU-built HUD page through the native GLES2 path.
    ///
    /// This keeps page construction on the caller while ensuring atlas conversion,
    /// GL submission and presentation stay on the EGL owner thread.
    pub(crate) fn draw_pages(
        &mut self,
        generation: WindowGeneration,
        batch: &horizon_client::hud::HudBatch,
        atlas: &horizon_client::hud::HudAtlas,
        framebuffer_size: [u32; 2],
    ) -> Result<(), String> {
        static ANIMATION_EPOCH: std::sync::OnceLock<Instant> = std::sync::OnceLock::new();
        let tick = ANIMATION_EPOCH.get_or_init(Instant::now).elapsed().as_millis() / 50;
        self.draw_pages_at(generation, batch, atlas, framebuffer_size, tick as u64)
    }

    /// Loading screens can supply their own monotonic animation clock; Game will
    /// use Frame ticks once its complete Frame pass graph is installed.
    pub(crate) fn draw_pages_at(
        &mut self,
        generation: WindowGeneration,
        batch: &horizon_client::hud::HudBatch,
        atlas: &horizon_client::hud::HudAtlas,
        _framebuffer_size: [u32; 2],
        tick: u64,
    ) -> Result<(), String> {
        self.ensure_window_generation(generation)?;
        self.ensure_surface_attached()?;
        self.hud_ready = false;
        self.ensure_context_current()?;
        self.frame_context_generation = self.context_generation;
        self.egl.begin_frame([0.0, 0.0, 0.0, 1.0])?;
        let framebuffer_size = self.egl.resize()?;
        if self.hud_animation_states.len() != atlas.sprite_animations.len() {
            self.hud_animation_states.resize(
                atlas.sprite_animations.len(),
                (usize::MAX, usize::MAX, u32::MAX),
            );
        }
        let frame = horizon_client_render::gles2_hud::prepare_animated(
            batch, atlas, tick, &self.hud_animation_states,
        );
        self.renderer.draw_hud(&frame, framebuffer_size)?;
        // Commit only after native patch upload and HUD draw succeed. A failed
        // GL update is retried on the next frame rather than being skipped.
        for &(index, state) in &frame.animation_states {
            if let Some(previous) = self.hud_animation_states.get_mut(index) {
                *previous = state;
            }
        }
        self.hud_ready = true;
        Ok(())
    }

    pub(crate) fn present(&mut self, generation: WindowGeneration) -> Result<(), String> {
        self.ensure_window_generation(generation)?;
        self.ensure_surface_attached()?;
        if !self.hud_ready {
            return Err("GLES2 frame has no successfully drawn HUD; refusing to present a stale or incomplete back buffer".to_owned());
        }
        // Consume the frame-ready token before any fallible EGL operation. A
        // failed swap or context restoration requires a fresh complete redraw.
        self.hud_ready = false;
        self.ensure_context_current()?;
        // Compare with the generation recorded when this frame's back buffer
        // was cleared, not merely the generation at entry to present(). Recovery
        // may already have happened during an upload or draw earlier this frame.
        if self.context_generation != self.frame_context_generation {
            return Err("GLES2 context changed before presentation; redraw the complete frame on the restored context".to_owned());
        }
        self.egl.present()
    }

    /// Draw the currently supported terrain, entity and HUD subset as one event-thread
    /// transaction. This is deliberately NOT a complete Horizon Frame renderer:
    /// sky, water, weather, hand, outlines and post effects remain absent.
    /// Game must not use this method as a substitute for its full pass graph.
    #[allow(clippy::too_many_arguments)]
    fn draw_end_sky(&mut self, uv: [f32; 4], mvp: &[f32; 16]) -> Result<(), String> {
        let rebuild = self.end_sky_cache.as_ref().map_or(true, |(old_uv, _)| *old_uv != uv);
        if rebuild {
            let source = horizon_client_render::gles2_frame_v1::build_end_sky_vertices(uv);
            let mut native = Vec::new();
            super::gles2_native::copy_entity_vertices_filtered_into(
                &source, &[], &mut native, &[],
            )?;
            self.end_sky_cache = Some((uv, native));
        }
        let Some((_, vertices)) = self.end_sky_cache.as_ref() else {
            return Err("End sky vertex cache was not initialized".to_owned());
        };
        self.renderer.draw_entity_batch(
            vertices, mvp, &[0.0; 3], &[0.0; 4], &[1.0e20, 2.0e20, 1.0e20, 2.0e20],
            0.0, 0.0, false, false, false, false, false, true, false,
        )
    }

    pub(crate) fn render_terrain_and_hud(
        &mut self,
        generation: WindowGeneration,
        clear: [f32; 4],
        frame: &horizon_client_render::gfx::Frame<'_>,
        gamma: f32,
        fullbright: bool,
        hud: &horizon_client_render::gles2_hud::Gles2HudFrame<'_>,
    ) -> Result<(), String> {
        // NOT a complete Horizon Frame renderer: this path intentionally omits
        // unsupported Horizon passes and must remain fail-closed until Game uses
        // the complete backend-neutral frame graph.
        // Reject unsupported frame inputs before begin_frame clears the surface.
        // This partial path must never silently present a world with dropped passes.
        let unsupported = if frame.title {
            Some("title panorama frames")
        } else if !frame.hud.inline_profiles.is_empty() {
            Some("HUD inline player-profile resolution")
        } else if hud.has_custom_text_shader {
            Some("resource-pack core/text shader")
        } else if frame.pack.biome != 0 || frame.pack.biome_known {
            // Game::shader_pack_inputs returns PackInputs::default only when no pack is picked;
            // an active pack sets biome=-1 when unknown or biome_known=true when resolved.
            Some("active shader-pack uniforms and custom render stages")
        } else if frame.end_sky_sprite.is_some() && !frame.end_sky {
            Some("an End sky sprite without the End sky flag")
        } else if frame.skybox || frame.sky_blocked || frame.dark_disc {
            Some("the vanilla sky dome, sky occlusion, or dark disc")
        } else if frame.cave_culling {
            Some("the chunk visibility graph and cave-occlusion traversal")
        } else if !frame.chunk_fade.is_finite() || frame.chunk_fade > 0.0 {
            Some("the configured per-section chunk fade-in transition")
        } else if !frame.entity_spans.is_empty() || !frame.shadow_only.is_empty() {
            Some("shader-pack entity spans or shadow-only geometry")
        } else if !super::gles2_native::entity_quad_metadata_is_valid(frame.entities)
            || !super::gles2_native::entity_quad_metadata_is_valid(frame.additive)
            || !super::gles2_native::entity_quad_metadata_is_valid(frame.see_through)
        {
            Some("partial entity quads, mixed per-quad material metadata, or reserved entity layer bits")
        } else if frame.entities.iter().any(|vertex| matches!(vertex.layer & 0xffff, 9..=12)) {
            // End portal overlays 9/10 and breaking overlays 11/12 consume Frame fields 61/62.
            // Keep them fail-closed until the world portal and crumbling passes are implemented.
            Some("world End portal or crumbling material overlays (Frame fields 61–62)")
        } else if frame.entities.iter().any(|vertex| {
            let overlay = vertex.layer & 0xffff;
            let tier_or_oit = vertex.layer & 0x01ff_0000;
            (overlay != 0 && overlay != 7 && overlay != 8 && overlay != 13 && overlay != 14 && overlay != 15 && overlay != 32 && overlay != 33 && overlay != 35 && overlay != 36) || tier_or_oit != 0
        }) || frame.additive.iter()
            .any(|vertex| (vertex.layer & 0x01ff_ffff) != 0)
            || !super::gles2_native::see_through_layers_supported(frame.see_through)
        {
            Some("entity overlays other than item-glint and armor-glint overlays, water mask, entity shadows, translucent-layer particles, translucent items, and polygon-offset text, HDR tiers, or OIT materials")
        } else if !frame.glowing.is_empty() || !frame.outline.is_empty()
            || !frame.debug_lines.is_empty() || !frame.debug_lines_on_top.is_empty()
            || !frame.debug_crosshair.is_empty()
        {
            Some("entity outlines or debug geometry")
        } else if !frame.weather.is_empty() || frame.clouds.is_some()
            || !frame.lightning.bolts.is_empty() || !frame.celestial.is_empty()
            || frame.stars.is_some()
        {
            Some("weather, clouds, lightning, or celestial geometry")
        } else if !frame.hand.is_empty() {
            Some("first-person hand and held-item geometry")
        } else if !frame.screen.is_empty() || !frame.post_effects.effects.is_empty()
            || frame.menu_blur.is_some()
        {
            Some("screen effects, post-processing, or menu blur")
        } else if frame.water_plane.is_some() || frame.underwater {
            Some("water surface or underwater rendering")
        } else if !frame.colored_lights.is_empty() || !frame.emissive_layers.is_empty() {
            Some("colored dynamic lights or emissive resource-pack layers")
        } else if frame.border.is_some() {
            Some("world-border geometry")
        } else {
            None
        };
        if let Some(pass) = unsupported {
            return Err(format!("GLES2 partial frame cannot render {pass} yet"));
        }
        // Serialize and validate the exact upstream Frame before the back buffer is cleared.
        // The native validator borrows this packet synchronously and retains no Rust pointers.
        self.ensure_window_generation(generation)?;
        self.ensure_surface_attached()?;
        self.ensure_context_current()?;
        if !self.initialized {
            return Err("GLES2 assets must be initialized before validating a Frame v1 packet".to_owned());
        }
        let drawable_size = self.egl.resize()?;
        let abi_generation = u32::try_from(generation.get())
            .map_err(|_| "Window generation exceeds the Frame v1 ABI u32 range".to_owned())?;
        // Frame IDs are part of the borrowed Frame v1 identity. Never wrap:
        // wrapping would make a stale packet indistinguishable from a new frame.
        // Reserve the next value before encoding, but commit it only after both
        // serialization and native descriptor validation succeed.
        let frame_id = self.frame_sequence;
        let next_sequence = next_frame_sequence(frame_id)?;
        let packet = horizon_client_render::gles2_frame_v1::encode_frame(
            frame, abi_generation, frame_id, drawable_size[0], drawable_size[1], 0,
        ).map_err(|error| format!("Horizon Frame v1 encoding failed: {error:?}"))?;
        let native_frame_fields = self.renderer.validate_frame_v1(packet.descriptor(), generation)?;
        let hud_field = native_frame_fields.field(35)?;
        let frame_hud_batch = super::gles2_native::decode_frame_v1_hud_batch(hud_field)?;
        if frame_hud_batch.blur_at != 0 {
            return Err("GLES2 partial frame cannot render HUD background blur boundary yet".to_owned());
        }
        let frame_hud = horizon_client_render::gles2_hud::rebind_frame_v1(frame_hud_batch, hud)?;
        super::gles2_native::validate_frame_v1_hud_payload(hud_field, &frame_hud)?;
        let frame_camera = super::gles2_native::decode_frame_v1_f64x3(native_frame_fields.field(1)?, 1)?;
        let frame_yaw = super::gles2_native::decode_frame_v1_f32(native_frame_fields.field(2)?, 2)?;
        let frame_pitch = super::gles2_native::decode_frame_v1_f32(native_frame_fields.field(3)?, 3)?;
        let frame_fov_degrees = super::gles2_native::decode_frame_v1_f32(native_frame_fields.field(4)?, 4)?;
        let frame_bob_values = super::gles2_native::decode_frame_v1_f32_array::<16>(native_frame_fields.field(8)?, 8)?;
        let frame_spin_values = super::gles2_native::decode_frame_v1_f32_array::<16>(native_frame_fields.field(9)?, 9)?;
        let frame_depth_far = super::gles2_native::decode_frame_v1_f32(native_frame_fields.field(16)?, 16)?;
        let frame_detail_distance = super::gles2_native::decode_frame_v1_f32(native_frame_fields.field(14)?, 14)?;
        let aspect = drawable_size[0] as f32 / drawable_size[1].max(1) as f32;
        if !aspect.is_finite() || aspect <= 0.0
            || frame_fov_degrees <= 0.0 || frame_fov_degrees >= 180.0
            || frame_depth_far <= 0.05 || frame_detail_distance < 0.0
        {{
            return Err("Frame v1 camera projection or detail-distance parameters are outside the GLES2 range".to_owned());
        }}
        let frame_bob = glam::Mat4::from_cols_array(&frame_bob_values);
        let frame_spin = glam::Mat4::from_cols_array(&frame_spin_values);
        let frame_view = horizon_client_render::gfx::View::screen(
            frame_yaw, frame_pitch, frame_fov_degrees, aspect, frame_depth_far,
        );
        let native_mvp = frame_view.view_proj(frame_bob * frame_spin).to_cols_array();
        if !native_mvp.iter().all(|value| value.is_finite()) {{
            return Err("Frame v1 camera pose produced a non-finite GLES2 view-projection matrix".to_owned());
        }}
        let _end_portal_sprites = super::gles2_native::decode_frame_v1_atlas_rects::<8>(native_frame_fields.field(61)?, 61)?;
        let _crumbling_sprite = super::gles2_native::decode_frame_v1_atlas_rects::<4>(native_frame_fields.field(62)?, 62)?;
        let frame_entities = super::gles2_native::decode_frame_v1_entity_vertices(native_frame_fields.field(39)?, 39)?;
        let frame_additive = super::gles2_native::decode_frame_v1_entity_vertices(native_frame_fields.field(49)?, 49)?;
        let frame_see_through = super::gles2_native::decode_frame_v1_entity_vertices(native_frame_fields.field(50)?, 50)?;
        let frame_dynamic_lights = super::gles2_native::decode_frame_v1_dynamic_lights(native_frame_fields.field(44)?)?;
        let frame_glint_alpha = super::gles2_native::decode_frame_v1_f32(native_frame_fields.field(36)?, 36)?;
        let frame_glint_ticks = super::gles2_native::decode_frame_v1_f32(native_frame_fields.field(37)?, 37)?;
        let frame_nether_lighting = super::gles2_native::decode_frame_v1_bool32(native_frame_fields.field(38)?, 38)?;
        let frame_end_sky = super::gles2_native::decode_frame_v1_bool32(native_frame_fields.field(23)?, 23)?;
        let frame_end_sky_sprite = super::gles2_native::decode_frame_v1_optional_f32x4(native_frame_fields.field(24)?, 24)?;
        let frame_distance = super::gles2_native::decode_frame_v1_f32(native_frame_fields.field(13)?, 13)?;
        let frame_underwater = super::gles2_native::decode_frame_v1_bool32(native_frame_fields.field(17)?, 17)?;
        let frame_environment_fog = super::gles2_native::decode_frame_v1_optional_f32x2(native_frame_fields.field(25)?, 25)?;
        let frame_water_fog = super::gles2_native::decode_frame_v1_f32x3(native_frame_fields.field(26)?, 26)?;
        let frame_fog = super::gles2_native::decode_frame_v1_optional_fogdata(native_frame_fields.field(27)?, 27)?;
        let frame_sky = super::gles2_native::decode_frame_v1_sky(native_frame_fields.field(10)?, 10)?;
        let frame_darkness = super::gles2_native::decode_frame_v1_f32x2(native_frame_fields.field(64)?, 64)?;
        let frame_night_vision = super::gles2_native::decode_frame_v1_f32(native_frame_fields.field(65)?, 65)?;
        let frame_block_flicker = super::gles2_native::decode_frame_v1_f32(native_frame_fields.field(66)?, 66)?;
        let frame_boss_darken = super::gles2_native::decode_frame_v1_f32(native_frame_fields.field(67)?, 67)?;
        let native_fog_range = if let Some(fog) = frame_fog {
            [fog.environmental_start, fog.environmental_end, fog.render_distance_start, fog.render_distance_end]
        } else if frame_underwater {
            [-8.0, 96.0, -8.0, 96.0]
        } else {
            let [environmental_start, environmental_end] = frame_environment_fog.unwrap_or([1.0e20, 2.0e20]);
            let distance_end = frame_distance;
            let distance_start = (distance_end - distance_end.min(64.0) * 0.25).max(0.0);
            [environmental_start, environmental_end, distance_start, distance_end]
        };
        let native_fog_color = if let Some(fog) = frame_fog {
            fog.color
        } else if frame_underwater {
            [frame_water_fog[0], frame_water_fog[1], frame_water_fog[2], 1.0]
        } else {
            [frame_sky.fog_color[0], frame_sky.fog_color[1], frame_sky.fog_color[2], 1.0]
        };
        self.frame_sequence = next_sequence;

        // Reserve enough CPU staging for the largest entity material batch before
        // touching HUD/world GL resources. This prevents a later try_reserve failure
        // from leaving a freshly-cleared but only partially-rendered back buffer.
        let required_entity_capacity = super::gles2_native::entity_scratch_capacity_for_batches([
            frame_entities.len(), frame_additive.len(), frame_see_through.len(),
        ])?;
        if self.entity_scratch.capacity() < required_entity_capacity {
            let additional = required_entity_capacity - self.entity_scratch.len();
            self.entity_scratch.try_reserve_exact(additional)
                .map_err(|_| "Not enough memory to reserve GLES2 entity staging before frame clear".to_owned())?;
        }

        // The entity renderer borrows both HUD-owned repeating item- and armour-glint textures.
        // Initialize them before any world batch can sample texture units 2 and 3.
        self.renderer.ensure_hud_initialized(&frame_hud)?;
        let frame_clear = if frame_end_sky { [0.0, 0.0, 0.0, 1.0] } else { clear };
        let framebuffer_size = self.begin_frame(generation, frame_clear)?;
        self.update_lightmap_from_frame(generation, &frame_sky, frame_darkness, gamma, frame_night_vision, frame_block_flicker, frame_boss_darken, fullbright)?;
        if frame_end_sky {
            if let Some(uv) = frame_end_sky_sprite {
                self.draw_end_sky(uv, &native_mvp)?;
            }
        }
        // Match Horizon's entity ordering around the opaque and translucent terrain passes.
        // Default entities and polygon-offset text must be visible to the later glass/water draw;
        // translucent items are blended before translucent terrain and do not write depth.
        let relative_origin = [0.0f32; 3];
        self.draw_sections(generation, &native_mvp, &frame_camera, &native_fog_color, &native_fog_range, frame_detail_distance, true, false)?;
        // Horizon entity vertices are camera-relative and use direct shared-atlas UVs.
        super::gles2_native::copy_entity_vertices_filtered_into(
            &frame_entities, &frame_dynamic_lights, &mut self.entity_scratch, &[0, 7, 8, 36],
        )?;
        // Keep the vanilla armour-glint overlay 36 in the default material batch;
        // its separate HUD-owned texture and Frame::glint_ticks drive the scroll.
        self.renderer.draw_entity_batch(
            &self.entity_scratch, &native_mvp, &relative_origin, &native_fog_color, &native_fog_range, frame_glint_alpha, frame_glint_ticks, false, false, false, false, false,
            false, frame_nether_lighting,
        )?;
        // Text displays use overlay 35 and the upstream TEXT_POLYGON_OFFSET pipeline.
        super::gles2_native::copy_entity_vertices_filtered_into(
            &frame_entities, &frame_dynamic_lights, &mut self.entity_scratch, &[35],
        )?;
        self.renderer.draw_entity_batch(
            &self.entity_scratch, &native_mvp, &relative_origin, &native_fog_color, &native_fog_range, frame_glint_alpha, frame_glint_ticks, false, false, true, false, false,
            false, frame_nether_lighting,
        )?;
        // Translucent item quads follow the solid entity/text batches and precede
        // translucent terrain, so glass behind a held item remains visible.
        super::gles2_native::copy_entity_vertices_filtered_into(
            &frame_entities, &frame_dynamic_lights, &mut self.entity_scratch, &[32, 33],
        )?;
        self.renderer.draw_entity_batch(
            &self.entity_scratch, &native_mvp, &relative_origin, &native_fog_color, &native_fog_range,
            frame_glint_alpha, frame_glint_ticks, false, false, false, false, false, true,
            frame_nether_lighting,
        )?;
        // Entity shadows use their dedicated shadow-colour pipeline, before the boat mask.
        super::gles2_native::copy_entity_vertices_filtered_into(
            &frame_entities, &frame_dynamic_lights, &mut self.entity_scratch, &[14],
        )?;
        self.renderer.draw_entity_batch(
            &self.entity_scratch, &native_mvp, &relative_origin, &native_fog_color, &native_fog_range, frame_glint_alpha, frame_glint_ticks, false, false, false, false, true,
            false, frame_nether_lighting,
        )?;
        // BoatRenderer's WATER_MASK writes depth while masking every colour channel.
        super::gles2_native::copy_entity_vertices_filtered_into(
            &frame_entities, &frame_dynamic_lights, &mut self.entity_scratch, &[13],
        )?;
        self.renderer.draw_entity_batch(
            &self.entity_scratch, &native_mvp, &relative_origin, &native_fog_color, &native_fog_range, frame_glint_alpha, frame_glint_ticks, false, false, false, true, false,
            false, frame_nether_lighting,
        )?;
        // Horizon's additive entity slice is drawn before translucent terrain.
        super::gles2_native::copy_entity_vertices_into(
            &frame_additive, &frame_dynamic_lights, &mut self.entity_scratch,
        )?;
        self.renderer.draw_entity_batch(
            &self.entity_scratch, &native_mvp, &relative_origin, &native_fog_color, &native_fog_range, frame_glint_alpha, frame_glint_ticks, true, false, false, false, false,
            false, frame_nether_lighting,
        )?;
        self.draw_sections(generation, &native_mvp, &frame_camera, &native_fog_color, &native_fog_range, frame_detail_distance, false, true)?;
        // Translucent-layer particles are intentionally late: they write depth after glass/water.
        super::gles2_native::copy_entity_vertices_filtered_into(
            &frame_entities, &frame_dynamic_lights, &mut self.entity_scratch, &[15],
        )?;
        self.renderer.draw_entity_batch(
            &self.entity_scratch, &native_mvp, &relative_origin, &native_fog_color, &native_fog_range, frame_glint_alpha, frame_glint_ticks, false, false, false, false, false,
            false, frame_nether_lighting,
        )?;
        // Match LevelRenderer.executeSeeThrough: name tags/text are drawn over
        // the completed world with depth testing forced to ALWAYS and no writes.
        super::gles2_native::copy_entity_vertices_into(
            &frame_see_through, &frame_dynamic_lights, &mut self.entity_scratch,
        )?;
        self.renderer.draw_entity_batch(
            &self.entity_scratch, &native_mvp, &relative_origin, &native_fog_color, &native_fog_range, frame_glint_alpha, frame_glint_ticks, false, true, false, false, false,
            false, frame_nether_lighting,
        )?;
        self.draw_hud(generation, &frame_hud, framebuffer_size)?;
        self.present(generation)
    }

    /// Rebuild the same lightmap used by the WGPU renderer from the live Horizon frame.
    /// The caller supplies the active gamma and fullbright settings; upload and CPU
    /// recovery-cache replacement stay on the EGL owner thread.
    pub(crate) fn update_lightmap_from_frame(
        &mut self,
        generation: WindowGeneration,
        sky: &horizon_client_render::environment::Sky,
        darkness: [f32; 2],
        gamma: f32,
        night_vision: f32,
        block_flicker: f32,
        boss_darken: f32,
        fullbright: bool,
    ) -> Result<(), String> {
        let pixels = horizon_client_render::gles2_lightmap::build(
            sky,
            darkness[0],
            gamma,
            night_vision,
            block_flicker,
            boss_darken,
            fullbright,
        );
        self.update_lightmap(generation, &pixels)
    }

    pub(crate) fn update_lightmap(&mut self, generation: WindowGeneration, rgba: &[u8]) -> Result<(), String> {
        self.ensure_window_generation(generation)?;
        self.ensure_surface_attached()?;
        // Detect and recover a lost EGL context before considering the cached
        // lightmap equal; the old GL texture may no longer exist after resume.
        self.ensure_context_current()?;
        if !self.initialized { return Err("GLES2 assets must be reinitialized after EGL context loss".to_owned()); }
        let assets = self.cached_assets.as_ref()
            .ok_or_else(|| "GLES2 asset recovery data is unavailable".to_owned())?;
        if rgba.len() != (assets.lightmap_width as usize)
            .checked_mul(assets.lightmap_height as usize)
            .and_then(|pixels| pixels.checked_mul(4))
            .ok_or_else(|| "Updated GLES2 lightmap dimensions overflow".to_owned())?
        {
            return Err("Updated GLES2 lightmap must match the initialized width × height × 4 RGBA dimensions".to_owned());
        }
        // Lightmap pixels often remain identical across adjacent frames. Avoid
        // a 1 KiB recovery-cache allocation and redundant GL texture upload.
        if assets.lightmap.as_ref() == rgba {
            return Ok(());
        }
        let next_asset_bytes = asset_recovery_bytes(assets)
            .and_then(|used| used.checked_sub(assets.lightmap.len()))
            .and_then(|used| used.checked_add(rgba.len()))
            .ok_or_else(|| "GLES2 texture recovery-cache accounting overflow".to_owned())?;
        if next_asset_bytes > MAX_ASSET_RECOVERY_CACHE_BYTES {
            return Err(format!(
                "Updated GLES2 lightmap would exceed the {} MiB texture recovery-cache limit",
                MAX_ASSET_RECOVERY_CACHE_BYTES / (1024 * 1024),
            ));
        }
        let mut replacement = Vec::new();
        replacement.try_reserve_exact(rgba.len())
            .map_err(|_| "Not enough memory to retain updated GLES2 lightmap".to_owned())?;
        replacement.extend_from_slice(rgba);
        let replacement = Arc::from(replacement);
        self.renderer.update_lightmap(rgba)?;
        if let Some(assets) = self.cached_assets.as_mut() {
            assets.lightmap = replacement;
        }
        Ok(())
    }

    pub(crate) fn update_atlas_layer(&mut self, generation: WindowGeneration, layer: u32, rgba: &[u8]) -> Result<(), String> {
        self.ensure_window_generation(generation)?;
        self.ensure_surface_attached()?;
        if !self.initialized { return Err("GLES2 assets must be reinitialized after EGL context loss".to_owned()); }
        let assets = self.cached_assets.as_ref()
            .ok_or_else(|| "GLES2 asset recovery data is unavailable".to_owned())?;
        if layer as usize >= assets.layers {
            return Err(format!(
                "Animated GLES2 atlas layer {} is outside the {}-layer atlas",
                layer, assets.layers,
            ));
        }
        let expected_layer_bytes = (assets.sprite_size as usize)
            .checked_mul(assets.sprite_size as usize)
            .and_then(|pixels| pixels.checked_mul(4))
            .ok_or_else(|| "Animated GLES2 atlas layer size overflow".to_owned())?;
        if rgba.len() != expected_layer_bytes {
            return Err("Animated GLES2 atlas layer must contain exactly sprite_size × sprite_size × 4 RGBA bytes".to_owned());
        }
        let previous_layer_bytes = assets.animated_layers.get(&layer).map_or(0, |pixels| pixels.len());
        let next_asset_bytes = asset_recovery_bytes(assets)
            .and_then(|used| used.checked_sub(previous_layer_bytes))
            .and_then(|used| used.checked_add(rgba.len()))
            .ok_or_else(|| "GLES2 texture recovery-cache accounting overflow".to_owned())?;
        if next_asset_bytes > MAX_ASSET_RECOVERY_CACHE_BYTES {
            return Err(format!(
                "Animated GLES2 atlas update would exceed the {} MiB texture recovery-cache limit",
                MAX_ASSET_RECOVERY_CACHE_BYTES / (1024 * 1024),
            ));
        }
        let mut replacement = Vec::new();
        replacement.try_reserve_exact(rgba.len())
            .map_err(|_| "Not enough memory to retain animated GLES2 atlas layer".to_owned())?;
        replacement.extend_from_slice(rgba);
        let replacement = Arc::from(replacement);
        self.ensure_context_current()?;
        self.renderer.update_atlas_layer(layer, rgba)?;
        if let Some(assets) = self.cached_assets.as_mut() {
            assets.animated_layers.insert(layer, replacement);
        }
        Ok(())
    }
}

#[cfg(test)]
mod detail_coverage_tests {
    use super::Runtime;
    use std::collections::{HashMap, HashSet};

    #[test]
    fn frame_sequence_is_monotonic_and_never_wraps() {
        assert_eq!(super::next_frame_sequence(0).unwrap(), 1);
        assert_eq!(super::next_frame_sequence(u64::MAX - 1).unwrap(), u64::MAX);
        assert!(super::next_frame_sequence(u64::MAX).is_err());
    }

    #[test]
    fn only_columns_with_every_dimension_section_are_complete() {
        let mut columns = HashMap::<(i32, i32), HashSet<i32>>::new();
        columns.insert((4, 8), [-4, -3, -2].into_iter().collect());
        columns.insert((5, 8), [-4, -3].into_iter().collect());
        columns.insert((6, 8), [-4, -3, -2, -1].into_iter().collect());
        assert_eq!(
            Runtime::complete_detail_columns_for(&columns, -4, 3),
            vec![(4, 8)],
        );
    }

    #[test]
    fn complete_column_order_is_deterministic() {
        let mut columns = HashMap::<(i32, i32), HashSet<i32>>::new();
        columns.insert((9, -2), [0, 1].into_iter().collect());
        columns.insert((-3, 7), [0, 1].into_iter().collect());
        assert_eq!(
            Runtime::complete_detail_columns_for(&columns, 0, 2),
            vec![(-3, 7), (9, -2)],
        );
    }
}

impl Drop for Runtime {
    fn drop(&mut self) {
        // Backend::drop issues GL deletes. They are valid only while this EGL
        // context is current; after suspend or context loss, abandon the GL
        // names and let eglDestroyContext reclaim them instead.
        let current_generation = self.egl.make_current();
        if !self.surface_attached || current_generation != Ok(self.context_generation) {
            self.renderer.abandon();
        }
    }
}
