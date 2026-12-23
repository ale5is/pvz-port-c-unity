use horizon_render_api::{WindowGeneration, WindowGenerationClock};
use raw_window_handle::{HasWindowHandle, RawWindowHandle};
use std::ffi::{CStr, c_char, c_void};
use std::ptr::NonNull;
use std::sync::{atomic::{AtomicBool, Ordering}, Arc};
use std::thread::{self, ThreadId};
use std::time::{Duration, Instant};
use winit::window::Window;

static WARNED_EMISSIVE_LAYERS_DISABLED: AtomicBool = AtomicBool::new(false);

fn warn_emissive_layers_disabled(reason: &str) {
    if !WARNED_EMISSIVE_LAYERS_DISABLED.swap(true, Ordering::Relaxed) {
        log::warn!("GLES2 emissive terrain overlays disabled; continuing without them: {reason}");
    }
}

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

pub(crate) struct EglOwner {
    handle: NonNull<c_void>,
    owner: ThreadId,
}

impl EglOwner {
    pub(crate) fn new(window: &Window) -> Result<Self, String> {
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

    pub(crate) fn suspend(&self) -> Result<(), String> {
        let handle = self.check_thread()?;
        if unsafe { pavo_egl_suspend(handle) } == 1 { Ok(()) } else { Err(self.error()) }
    }

    pub(crate) fn resume(&self, window: &Window) -> Result<u64, String> {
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

    pub(crate) fn begin_frame(&self, clear: [f32; 4]) -> Result<(), String> {
        let handle = self.check_thread()?;
        let ok = unsafe { pavo_egl_begin_frame(handle, clear[0], clear[1], clear[2], clear[3]) };
        if ok == 1 { Ok(()) } else { Err(self.error()) }
    }

    pub(crate) fn resize(&self) -> Result<[u32; 2], String> {
        let handle = self.check_thread()?;
        let mut width = 0;
        let mut height = 0;
        let ok = unsafe { pavo_egl_resize(handle, &mut width, &mut height) };
        if ok != 1 { return Err(self.error()); }
        Ok([width as u32, height as u32])
    }

    pub(crate) fn present(&self) -> Result<(), String> {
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
    sprite_layers: Vec<u16>,
    block_entities: Vec<([i32; 3], u32)>,
    /// Exact upstream VisGraph connectivity, retained for cave-occlusion updates.
    visibility: u64,
    uploaded_at: std::time::Instant,
}

struct CachedLod {
    solid: Vec<super::gles2_native::HorizonTerrainVertex>,
    translucent: Vec<super::gles2_native::HorizonTerrainVertex>,
    sprite_layers: Vec<u16>,
}

const MAX_TERRAIN_RECOVERY_CACHE_BYTES: usize = 32 * 1024 * 1024;
/// Old cached mesh and its replacement coexist until the native upload succeeds.
const MAX_TERRAIN_RECOVERY_CACHE_PEAK_BYTES: usize = 48 * 1024 * 1024;
/// Keep texture recovery copies bounded separately from terrain on 1 GiB devices.
const MAX_ASSET_RECOVERY_CACHE_BYTES: usize = 32 * 1024 * 1024;
/// Exact packed GLES2 atlas bytes, including one-pixel gutters on every sprite.
/// Upstream vanilla has about 1,300 layers at 16px: 666x648 RGBA ~= 1.65 MiB.
/// 2 MiB preserves that atlas with modest layout/count headroom without allowing
/// the raw 32 MiB ceiling to expand into a 40+ MiB packed atlas.
const MAX_GLES2_PACKED_ATLAS_BYTES: usize = 2 * 1024 * 1024;
/// Peak for the native texture set: raw/recovery/packed/GPU atlas, three
/// lightmap copies, and source + generated/cache/GPU forcefield mip storage.
/// 68 MiB leaves the 32 MiB recovery cache and 2 MiB packed-atlas ceiling
/// co-resident; the final 1 KiB is the full 16x16 RGBA lightmap.
// Keep the established atlas-budget symbol for the existing memory gates;
// this peak now includes the forcefield source, cached mip chain and GPU copy.
const MAX_GLES2_ATLAS_PEAK_BYTES: usize = 68 * 1024 * 1024 + 1024;

/// Reserve a monotonically increasing Frame v1 identity without permitting ABA wraparound.
fn next_frame_sequence(current: u64) -> Result<u64, String> {
    current.checked_add(1)
        .ok_or_else(|| "GLES2 Frame v1 sequence exhausted; refusing identity wraparound".to_owned())
}

#[derive(Clone, Copy, Debug, PartialEq)]
struct NativeFrameFog {
    color: [f32; 4],
    range: [f32; 4],
}

/// Conservative GLES2 equivalent of gfx.rs's fog-cull radius for near sections.
/// WGPU tests horizontal chunk columns; the current native backend uses a 3D
/// section-centre sphere. Bound that sphere around every cached section that
/// can be inside WGPU's horizontal radius, so this optimization never drops a
/// section WGPU would retain. `None` vertical bounds means fail closed.
fn gles2_fog_culled_section_distance(
    detail_distance: f32,
    fog: Option<&horizon_client_render::fog::FogData>,
    environment_fog: Option<[f32; 2]>,
    nether_lighting: bool,
    underwater: bool,
    sky_blocked: bool,
    skybox: bool,
    end_sky: bool,
    distant_terrain: bool,
    tiles_live: bool,
    title: bool,
    camera_y: f64,
    max_vertical_section_distance: Option<f64>,
) -> f32 {
    let fog_is_only_cover = nether_lighting
        && environment_fog.is_some()
        && !underwater
        && !sky_blocked
        && !skybox
        && !end_sky
        && !(distant_terrain || tiles_live || title);
    let Some(fog) = fog.filter(|fog| fog.color[3] >= 1.0 && fog.environmental_end > 0.0) else {
        return detail_distance;
    };
    if !fog_is_only_cover {
        return detail_distance;
    }
    let full_radius = (detail_distance / 16.0) as i32;
    let fog_radius = ((fog.environmental_end / 16.0).ceil() as i32).saturating_add(1);
    let visible_radius = full_radius.min(fog_radius);
    if visible_radius >= full_radius {
        return detail_distance;
    }
    let Some(max_vertical) = max_vertical_section_distance.filter(|value| value.is_finite()) else {
        return detail_distance;
    };
    if !camera_y.is_finite() || max_vertical < 0.0 {
        return detail_distance;
    }
    // streaming::in_view_distance permits one column of slack per axis; the
    // extra 2.2 chunks conservatively encloses all accepted column centres.
    let horizontal = (f64::from(visible_radius) + 2.2) * 16.0;
    let centre_bound = horizontal.hypot(max_vertical);
    // C++ adds the section half-diagonal (13.8564) before comparing centres.
    // A non-positive threshold disables its sphere cull, which is fail-closed.
    let native_limit = (centre_bound - 13.856_406_46).max(0.0) as f32;
    detail_distance.min(native_limit)
}

/// Resolve the vanilla fog contract before any GL state is touched. Underwater
/// is a supported vanilla state: it uses the biome water-fog colour and the
/// same fixed start/end range as Horizon, rather than being rejected as a
/// missing water-surface pass.
fn native_frame_fog(
    fog: Option<horizon_client_render::fog::FogData>,
    underwater: bool,
    environment_fog: Option<[f32; 2]>,
    water_fog: [f32; 3],
    sky_fog: [f32; 3],
    distance: f32,
) -> NativeFrameFog {
    let range = if let Some(fog) = fog {
        [fog.environmental_start, fog.environmental_end, fog.render_distance_start, fog.render_distance_end]
    } else if underwater {
        [-8.0, 96.0, -8.0, 96.0]
    } else {
        let [environmental_start, environmental_end] = environment_fog.unwrap_or([1.0e20, 2.0e20]);
        let distance_end = distance;
        let distance_start = (distance_end - distance_end.min(64.0) * 0.25).max(0.0);
        [environmental_start, environmental_end, distance_start, distance_end]
    };
    let color = if let Some(fog) = fog {
        fog.color
    } else if underwater {
        [water_fog[0], water_fog[1], water_fog[2], 1.0]
    } else {
        [sky_fog[0], sky_fog[1], sky_fog[2], 1.0]
    };
    NativeFrameFog { color, range }
}

#[cfg(test)]
mod frame_fog_tests {
    use super::{native_frame_fog, NativeFrameFog};
    use horizon_client_render::fog::FogData;

    #[test]
    fn underwater_frames_use_water_fog_without_requiring_a_water_plane() {
        assert_eq!(
            native_frame_fog(None, true, None, [0.08, 0.24, 0.36], [0.4, 0.5, 0.6], 128.0),
            NativeFrameFog { color: [0.08, 0.24, 0.36, 1.0], range: [-8.0, 96.0, -8.0, 96.0] },
        );
    }

    #[test]
    fn explicit_fog_data_takes_precedence_over_underwater_defaults() {
        let fog = FogData {
            color: [0.2, 0.3, 0.4, 0.7],
            environmental_start: 2.0,
            environmental_end: 18.0,
            render_distance_start: 4.0,
            render_distance_end: 32.0,
            sky_end: 64.0,
            cloud_end: 48.0,
        };
        assert_eq!(
            native_frame_fog(Some(fog), true, Some([1.0, 2.0]), [0.0; 3], [1.0; 3], 96.0),
            NativeFrameFog { color: fog.color, range: [2.0, 18.0, 4.0, 32.0] },
        );
    }

    #[test]
    fn dry_frames_use_environment_and_render_distance_fog() {
        assert_eq!(
            native_frame_fog(None, false, Some([3.0, 24.0]), [0.0; 3], [0.4, 0.5, 0.6], 128.0),
            NativeFrameFog { color: [0.4, 0.5, 0.6, 1.0], range: [3.0, 24.0, 112.0, 128.0] },
        );
    }
}

#[cfg(test)]
mod distant_terrain_fog_culling_tests {
    use super::gles2_fog_culled_section_distance;
    use horizon_client_render::fog::FogData;

    fn opaque_nether_fog() -> FogData {
        FogData {
            color: [0.2, 0.03, 0.03, 1.0],
            environmental_start: 10.0,
            environmental_end: 96.0,
            render_distance_start: 180.0,
            render_distance_end: 192.0,
            sky_end: 192.0,
            cloud_end: 192.0,
        }
    }

    fn distance(
        distant_terrain: bool,
        tiles_live: bool,
        underwater: bool,
        sky_blocked: bool,
        skybox: bool,
        end_sky: bool,
    ) -> f32 {
        let fog = opaque_nether_fog();
        gles2_fog_culled_section_distance(
            192.0, Some(&fog), Some([10.0, 96.0]), true, underwater,
            sky_blocked, skybox, end_sky, distant_terrain, tiles_live, false,
            64.0, Some(48.0),
        )
    }

    #[test]
    fn opaque_nether_fog_reduces_near_section_distance_conservatively() {
        let reduced = distance(false, false, false, false, false, false);
        assert!(reduced < 192.0, "fog should shorten the near-section radius: {reduced}");
        // The circumscribed 3D bound deliberately retains more than WGPU's
        // exact column radius rather than risking a vertically distant omission.
        assert!(reduced > 96.0, "native sphere bound must remain conservative: {reduced}");
    }

    #[test]
    fn distant_terrain_or_live_lod_tiles_keep_the_full_radius() {
        assert_eq!(distance(true, false, false, false, false, false), 192.0);
        assert_eq!(distance(false, true, false, false, false, false), 192.0);
    }

    #[test]
    fn non_nether_non_atmospheric_or_sky_passes_keep_the_full_radius() {
        assert_eq!(
            gles2_fog_culled_section_distance(
                192.0, Some(&opaque_nether_fog()), None, false, false,
                false, false, false, false, false, false, 64.0, Some(48.0),
            ),
            192.0,
        );
        for (underwater, sky_blocked, skybox, end_sky) in [
            (true, false, false, false),
            (false, true, false, false),
            (false, false, true, false),
            (false, false, false, true),
        ] {
            assert_eq!(distance(false, false, underwater, sky_blocked, skybox, end_sky), 192.0);
        }
    }

    #[test]
    fn translucent_or_disabled_fog_and_unknown_vertical_bounds_fail_closed() {
        let mut translucent = opaque_nether_fog();
        translucent.color[3] = 0.5;
        assert_eq!(
            gles2_fog_culled_section_distance(
                192.0, Some(&translucent), Some([10.0, 96.0]), true,
                false, false, false, false, false, false, false, 64.0, Some(48.0),
            ),
            192.0,
        );
        assert_eq!(
            gles2_fog_culled_section_distance(
                192.0, Some(&opaque_nether_fog()), Some([10.0, 96.0]), true,
                false, false, false, false, false, false, false, 64.0, None,
            ),
            192.0,
        );
    }
}

fn asset_recovery_bytes(assets: &CachedAssets) -> Option<usize> {
    assets.animated_layers.values().try_fold(
        assets.sprite_pixels.len()
            .checked_add(assets.lightmap.len())?
            .checked_add(assets.forcefield_mips.len())?,
        |total, pixels| total.checked_add(pixels.len()),
    )
}

/// Build the exact resource-pack mip chain used by gfx::PreparedTextures for
/// misc/forcefield.png. GL_GENERATE_MIPMAP is not equivalent: Horizon's mip
/// generator applies the same linear-light and transparent-pixel treatment.
fn forcefield_mip_chain(pixels: &[u8], width: u32, height: u32) -> Result<(Vec<u8>, u32), String> {
    if width == 0 || width != height || !width.is_power_of_two() {
        return Err("Forcefield mip generation requires a square power-of-two image".to_owned());
    }
    let pixel_count = (width as usize).checked_mul(height as usize)
        .ok_or_else(|| "Forcefield pixel count overflow".to_owned())?;
    let expected_bytes = pixel_count.checked_mul(4)
        .ok_or_else(|| "Forcefield byte count overflow".to_owned())?;
    if pixels.len() != expected_bytes {
        return Err("Forcefield RGBA byte count does not match its dimensions".to_owned());
    }
    let levels = width.trailing_zeros() + 1;
    let expected_mip_bytes = (0..levels).try_fold(0usize, |total, level| {
        let edge = (width >> level).max(1) as usize;
        edge.checked_mul(edge)?.checked_mul(4)?.checked_add(total)
    }).ok_or_else(|| "Forcefield mip-chain size overflow".to_owned())?;
    if expected_mip_bytes > 16 * 1024 * 1024 {
        return Err("Forcefield mip chain exceeds the 16 MiB GLES2 budget".to_owned());
    }
    let mut base_pixels = Vec::new();
    base_pixels.try_reserve_exact(pixel_count)
        .map_err(|_| "Not enough memory to decode forcefield mip input".to_owned())?;
    for rgba in pixels.chunks_exact(4) {
        base_pixels.push([rgba[0], rgba[1], rgba[2], rgba[3]]);
    }
    let has_transparent = base_pixels.iter().any(|pixel| pixel[3] == 0);
    let images = horizon_client_render::mipmap::generate(
        horizon_client_render::mipmap::Image { width, height, pixels: base_pixels },
        levels - 1,
        horizon_client_render::mipmap::Settings { has_transparent, ..Default::default() },
    );
    if images.len() != levels as usize {
        return Err("Horizon forcefield mip generator returned an unexpected level count".to_owned());
    }
    let mut total_bytes = 0usize;
    for (level, image) in images.iter().enumerate() {
        let edge = (width >> level).max(1) as usize;
        if image.width as usize != edge || image.height as usize != edge {
            return Err("Horizon forcefield mip generator returned an invalid level size".to_owned());
        }
        total_bytes = total_bytes.checked_add(edge.checked_mul(edge).and_then(|n| n.checked_mul(4))
            .ok_or_else(|| "Forcefield mip level size overflow".to_owned())?)
            .ok_or_else(|| "Forcefield mip-chain size overflow".to_owned())?;
    }
    if total_bytes != expected_mip_bytes {
        return Err("Horizon forcefield mip chain has an inconsistent total size".to_owned());
    }
    let mut chain = Vec::new();
    chain.try_reserve_exact(total_bytes)
        .map_err(|_| "Not enough memory to retain the forcefield mip chain".to_owned())?;
    for image in images {
        chain.extend(image.pixels.iter().flatten().copied());
    }
    if chain.len() != total_bytes {
        return Err("Horizon forcefield mip chain has an inconsistent byte count".to_owned());
    }
    Ok((chain, levels))
}

#[cfg(test)]
mod forcefield_mip_chain_tests {
    use super::forcefield_mip_chain;

    #[test]
    fn forcefield_chain_matches_the_vanilla_linear_light_and_alpha_generator() {
        let width = 4u32;
        let mut rgba = Vec::new();
        for index in 0..16u8 {
            rgba.extend_from_slice(&[
                index.wrapping_mul(13), index.wrapping_mul(7),
                255u8.wrapping_sub(index.wrapping_mul(9)),
                if index == 0 || index == 5 { 0 } else { 255 },
            ]);
        }
        let base: Vec<[u8; 4]> = rgba.chunks_exact(4)
            .map(|pixel| [pixel[0], pixel[1], pixel[2], pixel[3]])
            .collect();
        let expected_images = horizon_client_render::mipmap::generate(
            horizon_client_render::mipmap::Image { width, height: width, pixels: base },
            2,
            horizon_client_render::mipmap::Settings { has_transparent: true, ..Default::default() },
        );
        let expected: Vec<u8> = expected_images.into_iter()
            .flat_map(|image| image.pixels.into_iter().flatten())
            .collect();
        let (actual, levels) = forcefield_mip_chain(&rgba, width, width).unwrap();
        assert_eq!(levels, 3);
        assert_eq!(actual.len(), 84);
        assert_eq!(actual, expected);
    }

    #[test]
    fn forcefield_chain_rejects_bad_dimensions_and_pixel_lengths() {
        assert!(forcefield_mip_chain(&[0; 16], 2, 4).is_err());
        assert!(forcefield_mip_chain(&[0; 15], 2, 2).is_err());
        assert!(forcefield_mip_chain(&[0; 16], 3, 3).is_err());
    }
}

fn section_recovery_size(
    solid: usize, translucent: usize, ranges: usize, sprite_layers: usize, block_entities: usize,
) -> Option<usize> {
    solid.checked_add(translucent)?
        .checked_mul(std::mem::size_of::<super::gles2_native::HorizonTerrainVertex>())?
        .checked_add(ranges.checked_mul(std::mem::size_of::<u32>())?)?
        .checked_add(sprite_layers.checked_mul(std::mem::size_of::<u16>())?)?
        .checked_add(block_entities.checked_mul(std::mem::size_of::<([i32; 3], u32)>())?)?
        .checked_add(std::mem::size_of::<u64>())
}

fn section_recovery_bytes(section: &CachedSection) -> Option<usize> {
    // Account allocator-reserved storage, not only initialized elements.
    section_recovery_size(
        section.solid.capacity(), section.translucent.capacity(),
        section.ranges.capacity(), section.sprite_layers.capacity(),
        section.block_entities.capacity(),
    )
}

fn lod_recovery_size(solid: usize, translucent: usize, sprite_layers: usize) -> Option<usize> {
    solid.checked_add(translucent)?
        .checked_mul(std::mem::size_of::<super::gles2_native::HorizonTerrainVertex>())
        .and_then(|bytes| bytes.checked_add(sprite_layers.checked_mul(std::mem::size_of::<u16>())?))
}

fn lod_recovery_bytes(tile: &CachedLod) -> Option<usize> {
    // Vec capacity is the actual retained allocation and may exceed its length.
    lod_recovery_size(tile.solid.capacity(), tile.translucent.capacity(), tile.sprite_layers.capacity())
}

fn terrain_recovery_replacement_peak_within_budget(used_bytes: usize, new_bytes: usize) -> bool {
    used_bytes.checked_add(new_bytes)
        .map_or(false, |peak| peak <= MAX_TERRAIN_RECOVERY_CACHE_PEAK_BYTES)
}

fn next_block_entity_revision(current: u64) -> Result<u64, String> {
    current.checked_add(1)
        .ok_or_else(|| "GLES2 block-entity revision exhausted; refusing identity wraparound".to_owned())
}

fn visit_cached_block_entities<'a>(
    sections: impl Iterator<Item = &'a CachedSection>,
    visitor: &mut dyn FnMut(&[i32; 3], u32),
) {
    for section in sections {
        for (position, state) in &section.block_entities {
            visitor(position, *state);
        }
    }
}

#[cfg(test)]
mod terrain_recovery_cache_tests {
    use super::{
        lod_recovery_bytes, lod_recovery_size, section_recovery_bytes,
        section_recovery_size, terrain_recovery_replacement_peak_within_budget,
        next_block_entity_revision, visit_cached_block_entities,
        MAX_TERRAIN_RECOVERY_CACHE_PEAK_BYTES, CachedLod, CachedSection,
    };

    #[test]
    fn replacement_peak_budget_accepts_under_and_exact_but_rejects_over() {
        assert!(terrain_recovery_replacement_peak_within_budget(
            MAX_TERRAIN_RECOVERY_CACHE_PEAK_BYTES - 1, 1));
        assert!(terrain_recovery_replacement_peak_within_budget(
            MAX_TERRAIN_RECOVERY_CACHE_PEAK_BYTES, 0));
        assert!(!terrain_recovery_replacement_peak_within_budget(
            MAX_TERRAIN_RECOVERY_CACHE_PEAK_BYTES, 1));
    }

    #[test]
    fn block_entity_revision_is_monotonic_and_never_wraps() {
        assert_eq!(next_block_entity_revision(0).unwrap(), 1);
        assert_eq!(next_block_entity_revision(u64::MAX - 1).unwrap(), u64::MAX);
        assert!(next_block_entity_revision(u64::MAX).is_err());
    }

    #[test]
    fn resident_block_entity_visitor_includes_all_cached_sections_without_a_boxed_iterator() {
        let first = CachedSection {
            solid: Vec::new(), translucent: Vec::new(), ranges: Vec::new(),
            sprite_layers: Vec::new(),
            block_entities: vec![([1, 2, 3], 7), ([4, 5, 6], 8)],
            uploaded_at: std::time::Instant::now(),
        };
        let second = CachedSection {
            solid: Vec::new(), translucent: Vec::new(), ranges: Vec::new(),
            sprite_layers: Vec::new(),
            block_entities: vec![([-1, 0, 2], 9)],
            uploaded_at: std::time::Instant::now(),
        };
        let sections = [first, second];
        let mut visited = Vec::new();
        visit_cached_block_entities(sections.iter(), &mut |position, state| {
            visited.push((*position, state));
        });
        visited.sort_unstable();
        assert_eq!(visited, vec![([-1, 0, 2], 9), ([1, 2, 3], 7), ([4, 5, 6], 8)]);
    }

    #[test]
    fn section_budget_counts_reserved_capacity_not_only_length() {        let section = CachedSection {
            solid: Vec::with_capacity(17),
            translucent: Vec::with_capacity(9),
            ranges: Vec::with_capacity(5),
            sprite_layers: Vec::with_capacity(7),
            block_entities: Vec::with_capacity(2),
            uploaded_at: std::time::Instant::now(),
        };
        assert_eq!(
            section_recovery_bytes(&section),
            section_recovery_size(
                section.solid.capacity(),
                section.translucent.capacity(),
                section.ranges.capacity(),
                section.sprite_layers.capacity(),
                section.block_entities.capacity(),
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
            sprite_layers: Vec::with_capacity(3),
        };
        assert_eq!(
            lod_recovery_bytes(&tile),
            lod_recovery_size(tile.solid.capacity(), tile.translucent.capacity(), tile.sprite_layers.capacity()),
        );
        assert_eq!(tile.solid.len(), 0);
        assert!(lod_recovery_bytes(&tile).unwrap() > 0);
    }

    #[test]
    fn terrain_recovery_size_rejects_integer_overflow() {
        assert!(section_recovery_size(usize::MAX, 1, 0, 0, 0).is_none());
        assert!(lod_recovery_size(usize::MAX, 1, 0).is_none());
        assert!(section_recovery_size(0, 0, usize::MAX, 0, 0).is_none());
        assert!(section_recovery_size(0, 0, 0, usize::MAX, 0).is_none());
        assert!(section_recovery_size(0, 0, 0, 0, usize::MAX).is_none());
    }
}

struct CachedAssets {
    sprite_pixels: Arc<[u8]>,
    /// Pack-owned terrain animations survive independently of the Game backend.
    sprite_animations: Vec<horizon_client_render::sprites::SpriteAnimation>,
    /// Exact Horizon forcefield mip chain; the GL texture is rebuilt after EGL loss.
    forcefield_mips: Arc<[u8]>,
    forcefield_width: u32,
    forcefield_height: u32,
    forcefield_levels: u32,

    layers: usize,
    sprite_size: i32,
    lightmap: Arc<[u8]>,

    lightmap_width: i32,
    lightmap_height: i32,
    uv_steps: f32,
    /// Last successfully uploaded animation pixels are replayed after EGL loss.
    animated_layers: std::collections::HashMap<u32, Arc<[u8]>>,
}

const MAX_PENDING_LOD_OPERATIONS: usize = 24;
const MAX_PENDING_LOD_BYTES: usize = 8 * 1024 * 1024;

fn lod_queue_peak_within_budget(queued_bytes: usize, in_flight_bytes: usize) -> bool {
    queued_bytes.checked_add(in_flight_bytes)
        .map_or(false, |peak| peak <= MAX_PENDING_LOD_BYTES)
}

fn lod_queue_peak_with_largest_pending(
    queued_bytes: usize,
    largest_pending_bytes: usize,
    in_flight_bytes: usize,
) -> bool {
    let Some(reserve_bytes) = largest_pending_bytes.checked_add(in_flight_bytes) else { return false; };
    lod_queue_peak_within_budget(queued_bytes, reserve_bytes)
}

fn lod_queue_operations_within_budget(queued_operations: usize, in_flight_operations: usize) -> bool {
    queued_operations.checked_add(in_flight_operations)
        .map_or(false, |total| total <= MAX_PENDING_LOD_OPERATIONS)
}

fn lod_queue_retry_pending_bytes(pending_after_pop: usize, operation_bytes: usize) -> Option<usize> {
    pending_after_pop.checked_add(operation_bytes)
}

enum PendingLodOperation {
    Upload {
        generation: WindowGeneration,
        detail_revision: u64,
        key: [i32; 3],
        mesh: horizon_client::mesher::SectionMesh,
        bytes: usize,
    },
    Remove {
        generation: WindowGeneration,
        key: [i32; 3],
    },
}

pub(crate) struct Runtime {
    renderer: super::gles2_native::Backend,
    egl: EglOwner,
    context_generation: u64,
    /// EGL generation in which the current back buffer was cleared and drawn.
    frame_context_generation: u64,
    /// Monotonic source-frame identity carried by the borrowed Frame v1 packet.
    frame_sequence: u64,
    /// Last presented player-eye inputs. Shader-pack uniforms are not implemented
    /// by this GLES2 slice; retain the exact inputs for that future supported pass.
    #[allow(dead_code)]
    player_camera: Option<super::gles2_native::FrameV1PlayerCamera>,
    window_generation: WindowGenerationClock,
    surface_attached: bool,
    initialized: bool,
    hud_ready: bool,
    title_panorama: Option<Arc<horizon_client::gfx::panorama::Faces>>,
    title_panorama_context_generation: Option<u64>,
    /// Last successfully uploaded atlas animation state, in atlas animation order.
    hud_animation_states: Vec<(usize, usize, u32)>,
    /// Transactional terrain sprite-animation state, committed only after every GL upload.
    sprite_animation_tracker: horizon_client_render::gles2_terrain::Gles2SpriteAnimationTracker,
    /// Reused staging for changed terrain atlas layers.
    sprite_animation_updates: Vec<horizon_client_render::gles2_terrain::AnimatedSpriteUpdate>,
    cached_assets: Option<CachedAssets>,
    /// Reused CPU staging allocation for normal and additive entity batches.
    entity_scratch: Vec<super::gles2_native::Gles2EntityVertex>,
    /// Four-vertex Frame v1 field-40 outline quads; the native EBO expands them.
    glowing_scratch: Vec<super::gles2_native::Gles2EntityVertex>,
    /// Seeded vanilla lightning expanded into a camera-relative additive triangle batch.
    lightning_scratch: Vec<super::gles2_native::Gles2EntityVertex>,
    /// Frame v1 weather quads, CPU-animated before the EGL back buffer is cleared.
    weather_scratch: Vec<super::gles2_native::Gles2WeatherVertex>,
    /// Pinned vanilla star mesh retained on the CPU for EGL context recreation.
    star_vertices: Vec<[f32; 3]>,
    /// Compact cached cloud geometry; no duplicate generic Vertex staging allocation.
    cloud_mesh: horizon_client_render::clouds::Gles2Mesh,
    /// EGL context generation in which the retained CPU cloud mesh was uploaded.
    cloud_vbo: horizon_client_render::clouds::CloudVboResidency,
    cloud_texture: (u32, u32, Vec<bool>),
    /// Cached camera-centered End sky mesh; only atlas UV changes rebuild it.
    end_sky_cache: Option<([f32; 4], Vec<super::gles2_native::Gles2EntityVertex>)>,
    /// CPU terrain retained for EGL recovery is capped independently of GPU memory.
    recovery_cache_bytes: usize,
    cached_sections: std::collections::HashMap<[i32; 3], CachedSection>,
    /// The exact upstream SectionOcclusionGraph, shared with the WGPU renderer implementation.
    occlusion: Option<horizon_client_render::gfx::occlusion::Occlusion>,
    /// Failed/missing graph updates fall back to drawing every resident section.
    occlusion_update_valid: bool,
    /// Reused, sorted native section keys; one identical set is used by both terrain passes.
    visible_section_keys: Vec<[i32; 3]>,
    apply_occlusion: bool,
    /// Changes whenever resident block-entity positions or states change.
    block_entity_revision: u64,
    /// Active dimension layout and exact section coverage used by far-terrain LOD.
    detail_min_y: i32,
    detail_sections: u32,
    detail_columns: std::collections::HashMap<(i32, i32), std::collections::HashSet<i32>>,
    detail_revision: u64,
    cached_lods: std::collections::HashMap<[i32; 3], CachedLod>,
    retiring_lods: std::collections::HashMap<[i32; 3], (CachedLod, Instant)>,
    /// Active full-detail columns omitted from far-terrain tiles.
    lod_cutout: std::collections::HashSet<(i32, i32)>,
    /// Unloaded section meshes retained until their LOD cutout is withdrawn.
    lod_retiring_sections: std::collections::HashSet<[i32; 3]>,
    /// Sections released from cutout and fading out for the upstream 600 ms interval.
    fading_sections: std::collections::HashMap<[i32; 3], Instant>,
    /// Cutout is committed only after the queued replacement LOD batch drains.
    pending_lod_cutout: Option<Option<std::collections::HashSet<(i32, i32)>>>,
    /// Pending far meshes are bounded independently of resident recovery data.
    pending_lods: std::collections::VecDeque<PendingLodOperation>,
    pending_lod_bytes: usize,
    /// The popped operation remains budgeted while its source and staging copy coexist.
    in_flight_lod_bytes: usize,
    in_flight_lod_operations: usize,
}

fn shader_pack_inputs_unsupported(pack: &horizon_client_render::frame::PackInputs) -> bool {
    pack.biome != 0 || pack.biome_known
}

/// Mirrors the pinned gfx/sunrise_fan.rs f32 construction and normal order.
fn gles2_sunrise_fan_normals(alpha: f32, sun: glam::Vec3) -> [[f32; 4]; 32] {
    let flip = if -sun.z < 0.0 { 180.0f32 } else { 0.0 };
    let (s, c) = (flip + 90.0).to_radians().sin_cos();
    let rotate_x90 = |v: glam::Vec3| glam::Vec3::new(v.x, -v.z, v.y);
    let apex = rotate_x90(glam::Vec3::new(-100.0 * s, 100.0 * c, 0.0));
    let rim: [glam::Vec3; 16] = std::array::from_fn(|i| {
        let a = i as f32 * std::f32::consts::TAU / 16.0;
        let l = glam::Vec3::new(a.sin() * 120.0, a.cos() * 120.0, -a.cos() * 40.0 * alpha);
        rotate_x90(glam::Vec3::new(l.x * c - l.y * s, l.x * s + l.y * c, l.z))
    });
    let mut out = [[0.0f32; 4]; 32];
    for i in 0..16 {
        let (r0, r1) = (rim[i], rim[(i + 1) % 16]);
        let normal = r0.cross(r1);
        out[i] = [normal.x, normal.y, normal.z, apex.dot(normal)];
        let normal = r0.cross(apex);
        out[16 + i] = [normal.x, normal.y, normal.z, 0.0];
    }
    out
}

fn title_panorama_view_proj(width: u32, height: u32, yaw: f32, pitch: f32) -> Result<[f32; 16], String> {
    if width == 0 || height == 0 || !yaw.is_finite() || !pitch.is_finite() {
        return Err("Invalid GLES2 title panorama viewport or rotation".to_owned());
    }
    let aspect = width as f32 / height as f32;
    let matrix = glam::Mat4::perspective_rh(85.0f32.to_radians(), aspect, 0.05, 10.0)
        * glam::Mat4::from_rotation_x(std::f32::consts::PI)
        * glam::Mat4::from_rotation_x(pitch.to_radians())
        * glam::Mat4::from_rotation_y(yaw.to_radians());
    let columns = matrix.to_cols_array();
    if !columns.iter().all(|value| value.is_finite()) {
        return Err("GLES2 title panorama projection contains non-finite values".to_owned());
    }
    Ok(columns)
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
            player_camera: None,
            window_generation: WindowGenerationClock::default(),
            surface_attached: true, initialized: false, hud_ready: false,
            title_panorama: None, title_panorama_context_generation: None,
            hud_animation_states: Vec::new(),
            sprite_animation_tracker: horizon_client_render::gles2_terrain::Gles2SpriteAnimationTracker::default(),
            sprite_animation_updates: Vec::new(),
            cached_assets: None, entity_scratch: Vec::new(), glowing_scratch: Vec::new(), lightning_scratch: Vec::new(), weather_scratch: Vec::new(),
            star_vertices: horizon_client_render::gfx::gles2_star_triangles(),
            cloud_mesh: horizon_client_render::clouds::Gles2Mesh::default(),
            cloud_vbo: horizon_client_render::clouds::CloudVboResidency::default(),
            cloud_texture: (0, 0, Vec::new()),
            end_sky_cache: None,
            recovery_cache_bytes: 0,
            cached_sections: std::collections::HashMap::new(),
            occlusion: None, occlusion_update_valid: false,
            visible_section_keys: Vec::new(), apply_occlusion: false,
            block_entity_revision: 0,
            detail_min_y: 0, detail_sections: 0,
            detail_columns: std::collections::HashMap::new(), detail_revision: 0,
            cached_lods: std::collections::HashMap::new(),
            retiring_lods: std::collections::HashMap::new(),
            lod_cutout: std::collections::HashSet::new(),
            lod_retiring_sections: std::collections::HashSet::new(),
            fading_sections: std::collections::HashMap::new(),
            pending_lod_cutout: None,
            pending_lods: std::collections::VecDeque::new(), pending_lod_bytes: 0,
            in_flight_lod_bytes: 0, in_flight_lod_operations: 0,
        })
    }

    fn pending_lod_mesh_bytes(mesh: &horizon_client::mesher::SectionMesh) -> Result<usize, String> {
        let vertices = mesh.solid.capacity().checked_add(mesh.translucent.capacity())
            .and_then(|count| count.checked_mul(std::mem::size_of::<horizon_client::mesher::TerrainVertex>()))
            .ok_or_else(|| "Pending GLES2 LOD vertex byte count overflow".to_owned())?;
        let block_entities = mesh.block_entities.capacity()
            .checked_mul(std::mem::size_of::<([i32; 3], u32)>())
            .ok_or_else(|| "Pending GLES2 LOD block-entity byte count overflow".to_owned())?;
        let lights = mesh.lights.capacity()
            .checked_mul(std::mem::size_of::<([i32; 3], u32)>())
            .ok_or_else(|| "Pending GLES2 LOD light byte count overflow".to_owned())?;
        let sprite_layers = mesh.sprite_layers.capacity()
            .checked_mul(std::mem::size_of::<u16>())
            .ok_or_else(|| "Pending GLES2 LOD sprite-layer byte count overflow".to_owned())?;
        [vertices, block_entities, lights, sprite_layers,
            std::mem::size_of::<horizon_client::mesher::SectionMesh>()]
            .iter().copied()
            .try_fold(0usize, |total, bytes| total.checked_add(bytes))
            .ok_or_else(|| "Pending GLES2 LOD mesh size overflow".to_owned())
    }

    fn pending_lod_queue_accounting(&self) -> Result<usize, String> {
        if !lod_queue_operations_within_budget(self.pending_lods.len(), self.in_flight_lod_operations) {
            return Err("Pending GLES2 LOD operation count exceeds its hard limit".to_owned());
        }
        if self.in_flight_lod_operations > 1 ||
            (self.in_flight_lod_operations == 0 && self.in_flight_lod_bytes != 0) {
            return Err("Pending GLES2 LOD in-flight accounting is inconsistent".to_owned());
        }
        let measured = self.pending_lods.iter().try_fold(0usize, |total, operation| {
            let actual_bytes = match operation {
                PendingLodOperation::Upload { mesh, bytes, .. } => {
                    let actual = Self::pending_lod_mesh_bytes(mesh)?;
                    if actual != *bytes {
                        return Err(format!(
                            "Pending GLES2 LOD mesh capacity changed while queued: recorded={} actual={}",
                            bytes, actual
                        ));
                    }
                    actual
                }
                PendingLodOperation::Remove { .. } => 0,
            };
            total.checked_add(actual_bytes)
                .ok_or_else(|| "Pending GLES2 LOD queue byte accounting overflow".to_owned())
        })?;
        if measured != self.pending_lod_bytes {
            return Err(format!(
                "Pending GLES2 LOD queue accounting mismatch: tracked={} measured={}",
                self.pending_lod_bytes, measured
            ));
        }
        let largest_pending = self.pending_lods.iter().filter_map(|operation| match operation {
            PendingLodOperation::Upload { bytes, .. } => Some(*bytes),
            PendingLodOperation::Remove { .. } => None,
        }).max().unwrap_or(0);
        if !lod_queue_peak_with_largest_pending(measured, largest_pending, self.in_flight_lod_bytes) {
            return Err("Pending plus in-flight GLES2 LOD work exceeds its hard byte limit".to_owned());
        }
        Ok(measured)
    }

    pub(crate) fn queue_lod_mesh(
        &mut self,
        generation: WindowGeneration,
        expected_detail_revision: u64,
        key: [i32; 3],
        mesh: horizon_client::mesher::SectionMesh,
    ) -> Result<(), (String, horizon_client::mesher::SectionMesh)> {
        // All fallible checks run before the queue is mutated. On rejection,
        // return ownership of the CPU mesh so Game can retain/retry it.
        let preflight = (|| -> Result<(usize, usize, usize), String> {
            self.ensure_window_generation(generation)?;
            if expected_detail_revision != self.detail_revision {
                return Err(format!(
                    "Rejecting stale GLES2 far mesh from detail revision {}; active revision is {}",
                    expected_detail_revision, self.detail_revision,
                ));
            }
            let queued_bytes = self.pending_lod_queue_accounting()?;
            let bytes = Self::pending_lod_mesh_bytes(&mesh)?;
            if bytes > MAX_PENDING_LOD_BYTES / 2 {
                return Err("GLES2 LOD mesh exceeds half the pending/in-flight budget required for staging".to_owned());
            }
            let replaced_bytes = self.pending_lods.iter().filter_map(|operation| match operation {
                PendingLodOperation::Upload { key: queued_key, bytes, .. } if *queued_key == key => Some(*bytes),
                _ => None,
            }).try_fold(0usize, |total, value| total.checked_add(value))
                .ok_or_else(|| "Pending GLES2 LOD replacement accounting overflow".to_owned())?;
            let replaced_count = self.pending_lods.iter().filter(|operation| match operation {
                PendingLodOperation::Upload { key: queued_key, .. }
                | PendingLodOperation::Remove { key: queued_key, .. } => *queued_key == key,
            }).count();
            let next_count = self.pending_lods.len().checked_sub(replaced_count)
                .and_then(|remaining| remaining.checked_add(1))
                .ok_or_else(|| "Pending GLES2 LOD operation count overflow/underflow".to_owned())?;
            let next_bytes = queued_bytes.checked_sub(replaced_bytes)
                .and_then(|used| used.checked_add(bytes))
                .ok_or_else(|| "Pending GLES2 LOD queue accounting overflow".to_owned())?;
            let next_largest = self.pending_lods.iter().filter_map(|operation| match operation {
                PendingLodOperation::Upload { key: queued_key, bytes, .. } if *queued_key != key => Some(*bytes),
                _ => None,
            }).max().unwrap_or(0).max(bytes);
            let replacement_peak = queued_bytes.checked_add(bytes)
                .and_then(|used| used.checked_add(self.in_flight_lod_bytes))
                .ok_or_else(|| "Pending GLES2 LOD old+new replacement peak overflow".to_owned())?;
            if !lod_queue_operations_within_budget(next_count, self.in_flight_lod_operations) ||
                !lod_queue_peak_within_budget(0, replacement_peak) ||
                !lod_queue_peak_with_largest_pending(next_bytes, next_largest, self.in_flight_lod_bytes) {
                return Err("Pending GLES2 LOD queue is full; previous residency was preserved".to_owned());
            }
            Ok((bytes, next_count, next_bytes))
        })();
        let (bytes, next_count, next_bytes) = match preflight {
            Ok(values) => values,
            Err(error) => return Err((error, mesh)),
        };
        let mut retained = std::collections::VecDeque::with_capacity(next_count);
        while let Some(operation) = self.pending_lods.pop_front() {
            let same_key = match &operation {
                PendingLodOperation::Upload { key: queued_key, .. }
                | PendingLodOperation::Remove { key: queued_key, .. } => *queued_key == key,
            };
            if !same_key {
                retained.push_back(operation);
            }
        }
        self.pending_lods = retained;
        self.pending_lods.push_back(PendingLodOperation::Upload {
            generation, detail_revision: expected_detail_revision, key, mesh, bytes,
        });
        self.pending_lod_bytes = next_bytes;
        Ok(())
    }

    pub(crate) fn queue_lod_removal(
        &mut self,
        generation: WindowGeneration,
        key: [i32; 3],
    ) -> Result<(), String> {
        self.ensure_window_generation(generation)?;
        let queued_bytes = self.pending_lod_queue_accounting()?;
        let replaced_bytes = self.pending_lods.iter().filter_map(|operation| match operation {
            PendingLodOperation::Upload { key: queued_key, bytes, .. } if *queued_key == key => Some(*bytes),
            _ => None,
        }).try_fold(0usize, |total, value| total.checked_add(value))
            .ok_or_else(|| "Pending GLES2 LOD removal accounting overflow".to_owned())?;
        let replaced_count = self.pending_lods.iter().filter(|operation| match operation {
            PendingLodOperation::Upload { key: queued_key, .. }
            | PendingLodOperation::Remove { key: queued_key, .. } => *queued_key == key,
        }).count();
        let next_count = self.pending_lods.len().checked_sub(replaced_count)
                .and_then(|remaining| remaining.checked_add(1))
                .ok_or_else(|| "Pending GLES2 LOD operation count overflow/underflow".to_owned())?;
        let next_bytes = queued_bytes.checked_sub(replaced_bytes)
            .ok_or_else(|| "Pending GLES2 LOD removal accounting underflow".to_owned())?;
        if !lod_queue_operations_within_budget(next_count, self.in_flight_lod_operations) {
            return Err("Pending GLES2 LOD queue is full; removal was not silently discarded".to_owned());
        }
        let mut retained = std::collections::VecDeque::with_capacity(next_count);
        while let Some(operation) = self.pending_lods.pop_front() {
            let same_key = match &operation {
                PendingLodOperation::Upload { key: queued_key, .. }
                | PendingLodOperation::Remove { key: queued_key, .. } => *queued_key == key,
            };
            if !same_key {
                retained.push_back(operation);
            }
        }
        self.pending_lods = retained;
        self.pending_lod_bytes = next_bytes;
        self.pending_lods.push_back(PendingLodOperation::Remove { generation, key });
        Ok(())
    }

    pub(crate) fn upload_queued_lods(
        &mut self,
        generation: WindowGeneration,
        budget: std::time::Duration,
    ) -> Result<usize, String> {
        self.ensure_window_generation(generation)?;
        self.ensure_surface_attached()?;
        self.pending_lod_queue_accounting()?;
        let started = Instant::now();
        let mut completed = 0usize;
        while !self.pending_lods.is_empty()
            && (completed == 0 || started.elapsed() < budget)
        {
            // Validate accounting while the operation is still in the queue,
            // before popping it or issuing any GPU work.
            let (operation_bytes, in_flight_bytes) = match self.pending_lods.front().expect("queue checked non-empty") {
                PendingLodOperation::Upload { bytes, .. } => (*bytes, bytes.checked_mul(2)
                    .ok_or_else(|| "In-flight GLES2 LOD source+staging byte count overflow".to_owned())?),
                PendingLodOperation::Remove { .. } => (0, 0),
            };
            let next_pending_bytes = self.pending_lod_bytes.checked_sub(operation_bytes)
                .ok_or_else(|| "Pending GLES2 LOD queue byte accounting underflow before upload".to_owned())?;
            // The source mesh remains alive while upload_lod_mesh builds a staging copy.
            // Keep both copies budgeted until success/failure is known.
            if !lod_queue_peak_within_budget(next_pending_bytes, in_flight_bytes) { break; }
            let operation = self.pending_lods.pop_front().expect("queue checked non-empty");
            self.pending_lod_bytes = next_pending_bytes;
            self.in_flight_lod_bytes = in_flight_bytes;
            self.in_flight_lod_operations = 1;
            let result = match &operation {
                PendingLodOperation::Upload {
                    generation: queued_generation, detail_revision, key, mesh, ..
                } => {
                    if *detail_revision != self.detail_revision {
                        Ok(())
                    } else {
                        self.ensure_window_generation(*queued_generation)
                            .and_then(|_| self.upload_lod_mesh(
                                *queued_generation, *detail_revision, *key, mesh,
                            ))
                    }
                }
                PendingLodOperation::Remove { generation: queued_generation, key } => {
                    self.ensure_window_generation(*queued_generation)
                        .and_then(|_| self.remove_lod(*queued_generation, *key))
                }
            };
            if let Err(error) = result {
                self.pending_lods.push_front(operation);
                self.pending_lod_bytes = lod_queue_retry_pending_bytes(
                    self.pending_lod_bytes, operation_bytes,
                ).ok_or_else(|| "Pending GLES2 LOD retry accounting overflow".to_owned())?;
                self.in_flight_lod_bytes = 0;
                self.in_flight_lod_operations = 0;
                return Err(error);
            }
            drop(operation);
            self.in_flight_lod_bytes = 0;
            self.in_flight_lod_operations = 0;
            completed += 1;
        }
        if self.pending_lods.is_empty() {
            self.apply_pending_lod_cutout(generation)?;
        }
        Ok(completed)
    }

    fn apply_pending_lod_cutout(&mut self, generation: WindowGeneration) -> Result<(), String> {
        self.ensure_window_generation(generation)?;
        self.ensure_surface_attached()?;
        self.ensure_context_current()?;
        let Some(next) = self.pending_lod_cutout.take() else { return Ok(()); };
        let next = next.unwrap_or_default();
        let columns: Vec<_> = next.iter().copied().collect();
        if let Err(error) = self.renderer.set_lod_cutout(&columns) {
            self.pending_lod_cutout = Some(Some(next));
            return Err(error);
        }
        let release: Vec<_> = self.lod_retiring_sections.iter()
            .filter(|key| !next.contains(&(key[0], key[2])))
            .copied().collect();
        let mut immediate_bytes = 0usize;
        let has_lods = !self.cached_lods.is_empty() || !self.retiring_lods.is_empty();
        for key in &release {
            if has_lods {
                self.renderer.set_section_lod_retiring(*key, true)?;
            } else if let Some(section) = self.cached_sections.get(key) {
                immediate_bytes = immediate_bytes.checked_add(section_recovery_bytes(section)
                    .ok_or_else(|| "Retiring GLES2 section recovery size overflow".to_owned())?)
                    .ok_or_else(|| "Retiring GLES2 section recovery accounting overflow".to_owned())?;
            }
        }
        if !has_lods {
            let remaining = self.recovery_cache_bytes.checked_sub(immediate_bytes)
                .ok_or_else(|| "GLES2 section recovery-cache accounting underflow".to_owned())?;
            for key in &release {
                self.renderer.remove_section(*key)?;
                if let Some(occlusion) = self.occlusion.as_mut() {
                    occlusion.set((key[0], key[1], key[2]), horizon_client_render::mesher::ALL_VISIBLE);
                }
                self.cached_sections.remove(key);
            }
            self.recovery_cache_bytes = remaining;
        } else {
            let now = Instant::now();
            for key in &release {
                self.lod_retiring_sections.remove(key);
                self.fading_sections.insert(*key, now);
            }
        }
        self.lod_cutout = next;
        Ok(())
    }

    fn expire_fading_sections(&mut self) -> Result<(), String> {
        let expired: Vec<_> = self.fading_sections.iter()
            .filter(|(_, started)| started.elapsed() >= Duration::from_millis(600))
            .map(|(key, _)| *key).collect();
        let expired_bytes = expired.iter().try_fold(0usize, |total, key| {
            let bytes = self.cached_sections.get(key).and_then(section_recovery_bytes)
                .ok_or_else(|| "Retiring GLES2 section cache entry disappeared".to_owned())?;
            total.checked_add(bytes).ok_or_else(|| "Retiring GLES2 section byte total overflow".to_owned())
        })?;
        let remaining = self.recovery_cache_bytes.checked_sub(expired_bytes)
            .ok_or_else(|| "GLES2 section recovery-cache accounting underflow".to_owned())?;
        for key in expired {
            self.renderer.remove_section(key)?;
            if let Some(occlusion) = self.occlusion.as_mut() {
                occlusion.set((key[0], key[1], key[2]), horizon_client_render::mesher::ALL_VISIBLE);
            }
            self.cached_sections.remove(&key);
            self.fading_sections.remove(&key);
        }
        self.recovery_cache_bytes = remaining;
        Ok(())
    }

    /// Retain and upload the exact six-face menu cube on the EGL owner thread.
    pub(crate) fn set_title_panorama(
        &mut self,
        faces: Arc<horizon_client::gfx::panorama::Faces>,
    ) -> Result<(), String> {
        let side = usize::try_from(faces.size)
            .map_err(|_| "Title panorama face size exceeds usize".to_owned())?;
        let expected = side.checked_mul(side).and_then(|pixels| pixels.checked_mul(24))
            .ok_or_else(|| "Title panorama six-face RGBA byte count overflow".to_owned())?;
        if side == 0 || side > 256 || faces.pixels.len() != expected {
            return Err("Android GLES2 title panorama must contain six equal RGBA faces no larger than 256×256".to_owned());
        }
        self.ensure_context_current()?;
        self.title_panorama = Some(faces);
        self.title_panorama_context_generation = None;
        self.ensure_title_panorama_current()
    }

    /// Upload retained CPU faces once per EGL context generation.
    fn ensure_title_panorama_current(&mut self) -> Result<(), String> {
        self.ensure_context_current()?;
        let Some(faces) = self.title_panorama.as_ref() else {
            return Err("GLES2 title Frame requested before the six panorama faces were installed".to_owned());
        };
        if self.title_panorama_context_generation == Some(self.context_generation) {
            return Ok(());
        }
        self.renderer.ensure_title_panorama_initialized()?;
        self.renderer.set_title_panorama(faces.size, &faces.pixels)?;
        self.title_panorama_context_generation = Some(self.context_generation);
        Ok(())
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
            // SectionKey.y is the dimension-relative section index shared
            // with Horizon's WGPU SectionMap and Occlusion graph.
            let y = i64::from(key[1]);
            if (0..i64::from(sections)).contains(&y) {
                next.entry((key[0], key[2])).or_default().insert(key[1]);
            }
        }
        let layout_changed = self.detail_min_y != min_y || self.detail_sections != sections;
        let old_complete = self.complete_detail_columns();
        let next_complete = Self::complete_detail_columns_for(&next, sections);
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
            // All queued LOD work was produced for the previous detail layout.
            self.pending_lods.clear();
            self.pending_lod_bytes = 0;
            self.in_flight_lod_bytes = 0;
            self.in_flight_lod_operations = 0;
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
        if layout_changed || self.occlusion.is_none() {
            let mut occlusion = horizon_client_render::gfx::occlusion::Occlusion::new(
                min_y, sections as i32,
            );
            for (key, section) in &self.cached_sections {
                occlusion.set((key[0], key[1], key[2]), section.visibility);
            }
            self.occlusion = Some(occlusion);
            self.occlusion_update_valid = false;
        }
        Ok(())
    }

    /// Schedule the same asynchronous vanilla cave-occlusion search as WGPU.
    pub(crate) fn update_occlusion(
        &mut self, generation: WindowGeneration, camera: [f64; 3], distance: f32,
    ) -> Result<(), String> {
        self.ensure_window_generation(generation)?;
        if !camera.iter().all(|value| value.is_finite()) || !distance.is_finite() || distance < 0.0 {
            self.occlusion_update_valid = false;
            return Err("Horizon cave-occlusion camera/distance is not finite and non-negative".to_owned());
        }
        let Some(occlusion) = self.occlusion.as_mut() else {
            self.occlusion_update_valid = false;
            return Ok(());
        };
        occlusion.update(glam::DVec3::from_array(camera), (distance / 16.0) as i32 + 2);
        self.occlusion_update_valid = true;
        Ok(())
    }

    /// Build one stable, sorted visible-section set before the framebuffer is cleared.
    fn prepare_visible_sections(&mut self, cave_culling: bool) -> Result<(), String> {
        self.visible_section_keys.clear();
        self.apply_occlusion = cave_culling && self.occlusion_update_valid && self.occlusion.is_some();
        if !self.apply_occlusion {
            return Ok(());
        }
        let required = self.cached_sections.len();
        if self.visible_section_keys.capacity() < required {
            self.visible_section_keys.try_reserve_exact(required - self.visible_section_keys.len())
                .map_err(|_| "Not enough memory to reserve cave-occlusion visible-section keys before frame clear".to_owned())?;
        }
        let Some(occlusion) = self.occlusion.as_ref() else {
            self.apply_occlusion = false;
            return Ok(());
        };
        for key in self.cached_sections.keys() {
            if occlusion.contains((key[0], key[1], key[2])) {
                self.visible_section_keys.push(*key);
            }
        }
        self.visible_section_keys.sort_unstable();
        Ok(())
    }

    fn complete_detail_columns_for(
        columns: &std::collections::HashMap<(i32, i32), std::collections::HashSet<i32>>,
        sections: u32,
    ) -> Vec<(i32, i32)> {
        let mut complete: Vec<_> = columns.iter()
            .filter_map(|(&(x, z), ys)| {
                (ys.len() == sections as usize
                    && (0..sections).all(|offset| {
                        ys.contains(&(offset as i32))
                    }))
                    .then_some((x, z))
            })
            .collect();
        complete.sort_unstable();
        complete
    }

    pub(crate) fn complete_detail_columns(&self) -> Vec<(i32, i32)> {
        Self::complete_detail_columns_for(&self.detail_columns, self.detail_sections)
    }

    fn validate_detail_section_upload(&self, key: [i32; 3]) -> Result<(), String> {
        if self.detail_sections == 0 { return Ok(()); }
        let offset = i64::from(key[1]);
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
        let offset = i64::from(key[1]);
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
        if next_revision != self.detail_revision {
            // A coverage transition makes all queued far meshes obsolete.
            self.pending_lods.clear();
            self.pending_lod_bytes = 0;
            self.in_flight_lod_bytes = 0;
            self.in_flight_lod_operations = 0;
        }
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
        // The CPU mesh and source bitmap survive EGL loss. Only the GL VBOs
        // were abandoned, so force their upload in the newly current context.
        self.cloud_vbo.abandon_context();
        if let Some(assets) = self.cached_assets.as_ref() {
            let restore = (|| -> Result<(), String> {
                self.renderer.initialize(
                    self.window_generation.active(), &assets.sprite_pixels, assets.layers, assets.sprite_size,
                    &assets.lightmap, assets.lightmap_width, assets.lightmap_height, assets.uv_steps,
                )?;
                self.renderer.initialize_border(
                    &assets.forcefield_mips, assets.forcefield_width, assets.forcefield_height,
                    assets.forcefield_levels,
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
                let cutout: Vec<_> = self.lod_cutout.iter().copied().collect();
                self.renderer.set_lod_cutout(&cutout)?;
                for key in self.fading_sections.keys() { self.renderer.set_section_lod_retiring(*key, true)?; }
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
        if let Some(faces) = self.title_panorama.as_ref() {
            let restored = self.renderer.ensure_title_panorama_initialized()
                .and_then(|()| self.renderer.set_title_panorama(faces.size, &faces.pixels));
            if let Err(error) = restored {
                self.renderer.abandon();
                self.renderer = super::gles2_native::Backend::new()
                    .map_err(|reset| format!("{error}; additionally failed to reset GLES2 backend: {reset}"))?;
                self.initialized = false;
                self.title_panorama_context_generation = None;
                return Err(error);
            }
            self.title_panorama_context_generation = Some(generation);
        } else {
            self.title_panorama_context_generation = None;
        }
        // Commit the generation only after every cached GPU resource, including
        // the title cube map, has been restored in the new context.
        self.context_generation = generation;
        let restored_at = Instant::now();
        for (_, retired_at) in self.retiring_lods.values_mut() {
            *retired_at = restored_at;
        }
        Ok(())
    }

    pub(crate) fn initialize(
        &mut self, generation: WindowGeneration, sprite_pixels: &[u8], layers: usize, sprite_size: i32,
        sprite_animations: &[horizon_client_render::sprites::SpriteAnimation],
        forcefield_pixels: &[u8], forcefield_width: u32, forcefield_height: u32,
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
        let forcefield_bytes = (forcefield_width as usize).checked_mul(forcefield_height as usize)
            .and_then(|pixels| pixels.checked_mul(4))
            .ok_or_else(|| "Forcefield texture dimensions overflow".to_owned())?;
        if forcefield_width == 0 || forcefield_width != forcefield_height
            || !forcefield_width.is_power_of_two() || forcefield_pixels.len() != forcefield_bytes
            || forcefield_bytes > 16 * 1024 * 1024 {
            return Err("PackResources.forcefield must be a square power-of-two RGBA texture within 16 MiB".to_owned());
        }
        let mut seen_animation_layers = std::collections::HashSet::new();
        seen_animation_layers.try_reserve(sprite_animations.len())
            .map_err(|_| "Not enough memory to validate GLES2 sprite-animation layers".to_owned())?;
        for animation in sprite_animations {
            if animation.layer as usize >= layers {
                return Err(format!("GLES2 sprite animation layer {} is outside the {}-layer atlas", animation.layer, layers));
            }
            if !seen_animation_layers.insert(animation.layer) {
                return Err(format!("GLES2 sprite animation layer {} is duplicated", animation.layer));
            }
            if animation.frame_count() == 0 {
                return Err(format!("GLES2 sprite animation layer {} has no frames", animation.layer));
            }
        }
        // This backend has no transactional PackResources atlas-replacement
        // path. Refuse a second generation rather than overlap old and new
        // raw/packed/GPU atlas allocations on a 1 GiB device.
        if self.initialized || self.cached_assets.is_some() {
            // A resource-pack/layout replacement invalidates acknowledged blend
            // identities even though this backend still rejects the replacement
            // itself until it has a bounded transactional atlas-swap path.
            self.sprite_animation_tracker.reset();
            self.sprite_animation_updates.clear();
            return Err("GLES2 atlas replacement is unsupported; refusing overlapping PackResources generations".to_owned());
        }
        self.ensure_context_current()?;
        let packed_atlas_bytes = self.renderer.preflight_atlas(
            sprite_pixels.len(), layers, sprite_size,
        )?;
        if packed_atlas_bytes > MAX_GLES2_PACKED_ATLAS_BYTES {
            return Err(format!(
                "Packed GLES2 atlas requires {} MiB; limit is {} MiB",
                packed_atlas_bytes / (1024 * 1024),
                MAX_GLES2_PACKED_ATLAS_BYTES / (1024 * 1024),
            ));
        }
        let (forcefield_mips, forcefield_levels) = forcefield_mip_chain(
            forcefield_pixels, forcefield_width, forcefield_height,
        )?;
        let initial_asset_bytes = sprite_pixels.len().checked_add(lightmap.len())
            .and_then(|bytes| bytes.checked_add(forcefield_mips.len()))
            .ok_or_else(|| "GLES2 asset recovery-cache size overflow".to_owned())?;
        if initial_asset_bytes > MAX_ASSET_RECOVERY_CACHE_BYTES {
            return Err(format!(
                "GLES2 texture recovery cache requires {} MiB; limit is {} MiB",
                initial_asset_bytes / (1024 * 1024),
                MAX_ASSET_RECOVERY_CACHE_BYTES / (1024 * 1024),
            ));
        }
        let peak_atlas_bytes = sprite_pixels.len().checked_mul(2)
            .and_then(|raw_copies| packed_atlas_bytes.checked_mul(2)
                .and_then(|packed_copies| raw_copies.checked_add(packed_copies)))
            .and_then(|atlas_bytes| lightmap.len().checked_mul(3)
                .and_then(|lightmap_copies| atlas_bytes.checked_add(lightmap_copies)))
            .and_then(|atlas_bytes| forcefield_pixels.len()
                .checked_add(forcefield_mips.len().checked_mul(3)?)
                .and_then(|forcefield_peak| atlas_bytes.checked_add(forcefield_peak)))
            .ok_or_else(|| "GLES2 raw + packed CPU/GPU atlas peak size overflow".to_owned())?;
        if peak_atlas_bytes > MAX_GLES2_ATLAS_PEAK_BYTES {
            return Err(format!(
                "GLES2 texture materialization peak requires {} MiB; 1 GiB profile limit is {} MiB",
                peak_atlas_bytes / (1024 * 1024),
                MAX_GLES2_ATLAS_PEAK_BYTES / (1024 * 1024),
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
        let mut cached_animations = Vec::new();
        cached_animations.try_reserve_exact(sprite_animations.len())
            .map_err(|_| "Not enough memory to retain GLES2 sprite animations".to_owned())?;
        cached_animations.extend_from_slice(sprite_animations);
        let mut cached_forcefield_mips = Vec::new();
        cached_forcefield_mips.try_reserve_exact(forcefield_mips.len())
            .map_err(|_| "Not enough memory to retain the forcefield mip chain for EGL recovery".to_owned())?;
        cached_forcefield_mips.extend_from_slice(&forcefield_mips);
        let cached_assets = CachedAssets {
            sprite_pixels: Arc::from(cached_sprites),
            sprite_animations: cached_animations,
            forcefield_mips: Arc::from(cached_forcefield_mips),
            forcefield_width, forcefield_height, forcefield_levels,
            layers, sprite_size,
            lightmap: Arc::from(cached_lightmap), lightmap_width, lightmap_height, uv_steps,
            animated_layers: std::collections::HashMap::new(),
        };
        self.cloud_mesh = horizon_client_render::clouds::Gles2Mesh::default();
        self.cloud_vbo.abandon_context();
        self.cloud_texture = (0, 0, Vec::new());
        self.renderer.initialize(generation, sprite_pixels, layers, sprite_size,
            lightmap, lightmap_width, lightmap_height, uv_steps)?;
        if let Err(error) = self.renderer.initialize_border(
            &forcefield_mips, forcefield_width, forcefield_height, forcefield_levels,
        ) {
            self.renderer.abandon();
            self.renderer = super::gles2_native::Backend::new()
                .map_err(|reset| format!("{error}; additionally failed to reset GLES2 backend: {reset}"))?;
            return Err(error);
        }
        self.cached_assets = Some(cached_assets);
        // A successful atlas installation is a new resource-pack/layout identity.
        // Reset only the animation clock; animated pixel recovery data remains cached.
        self.sprite_animation_tracker.reset();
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
        // Queued operations belong to the previous window generation. Game
        // must resubmit them after resume; never let stale work block the queue.
        self.pending_lods.clear();
        self.pending_lod_bytes = 0;
        self.in_flight_lod_bytes = 0;
        self.in_flight_lod_operations = 0;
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
            // The EGL context owns the cloud VBO. Keep the CPU mesh and source
            // bitmap, but require its upload in the new context generation.
            self.cloud_vbo.abandon_context();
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
                self.renderer.initialize_border(
                    &assets.forcefield_mips, assets.forcefield_width, assets.forcefield_height,
                    assets.forcefield_levels,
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
                let cutout: Vec<_> = self.lod_cutout.iter().copied().collect();
                self.renderer.set_lod_cutout(&cutout)?;
                for key in self.fading_sections.keys() { self.renderer.set_section_lod_retiring(*key, true)?; }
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

    /// Animated atlas layers referenced by resident sections, active far tiles,
    /// or LOD tiles retained during their leave/fade transition.
    pub(crate) fn active_animated_layers(&self) -> Vec<u32> {
        let mut layers = Vec::new();
        for section in self.cached_sections.values() {
            layers.extend(section.sprite_layers.iter().map(|&layer| u32::from(layer)));
        }
        for tile in self.cached_lods.values() {
            layers.extend(tile.sprite_layers.iter().map(|&layer| u32::from(layer)));
        }
        for (tile, _) in self.retiring_lods.values() {
            layers.extend(tile.sprite_layers.iter().map(|&layer| u32::from(layer)));
        }
        layers.sort_unstable();
        layers.dedup();
        layers
    }

    /// Block entities whose owning section has crossed vanilla's 0.3 fade-in
    /// visibility threshold. The iterator borrows retained CPU metadata.
    pub(crate) fn visible_block_entities(
        &self,
        fade_seconds: f32,
    ) -> Box<dyn Iterator<Item = &([i32; 3], u32)> + '_> {
        let fade_ms = (f64::from(fade_seconds) * 1000.0).floor().max(0.0) as u64;
        let now = std::time::Instant::now();
        Box::new(
            self.cached_sections
                .values()
                .filter(move |section| {
                    let elapsed_ms = now
                        .saturating_duration_since(section.uploaded_at)
                        .as_millis() as u64;
                    let visibility = if elapsed_ms >= fade_ms {
                        1.0
                    } else {
                        elapsed_ms as f32 / fade_ms as f32
                    };
                    visibility >= 0.3
                })
                .flat_map(|section| section.block_entities.iter()),
        )
    }

    /// Revision of all resident block-entity metadata, independent of fade visibility.
    pub(crate) fn block_entity_revision(&self) -> u64 {
        self.block_entity_revision
    }

    /// Visit every cached block entity without allocating an iterator or Vec.
    pub(crate) fn visit_block_entities(
        &self,
        visitor: &mut dyn FnMut(&[i32; 3], u32),
    ) {
        visit_cached_block_entities(self.cached_sections.values(), visitor);
    }

    /// Reject oversized meshes before allocating duplicate CPU staging buffers.
    fn check_section_cache_budget(
        &self, key: [i32; 3], solid: usize, translucent: usize, ranges: usize,
        sprite_layers: usize, block_entities: usize,
    ) -> Result<(), String> {
        let replacement = section_recovery_size(solid, translucent, ranges, sprite_layers, block_entities)
            .ok_or_else(|| "Horizon section recovery-cache size overflow".to_owned())?;
        let previous = match self.cached_sections.get(&key) {
            Some(section) => section_recovery_bytes(section)
                .ok_or_else(|| "Existing Horizon section recovery-cache size overflow".to_owned())?,
            None => 0,
        };
        let next = self.recovery_cache_bytes.checked_sub(previous)
            .and_then(|used| used.checked_add(replacement))
            .ok_or_else(|| "Horizon section recovery-cache accounting overflow".to_owned())?;
        if !terrain_recovery_replacement_peak_within_budget(self.recovery_cache_bytes, replacement) {
            return Err(format!(
                "Horizon section replacement peak exceeds the 48 MiB old+new recovery-cache budget: {} MiB used, {} MiB new",
                self.recovery_cache_bytes / (1024 * 1024), replacement / (1024 * 1024),
            ));
        }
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
        &self, key: [i32; 3], solid: usize, translucent: usize, sprite_layers: usize,
    ) -> Result<(), String> {
        let replacement = lod_recovery_size(solid, translucent, sprite_layers)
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
        if !terrain_recovery_replacement_peak_within_budget(self.recovery_cache_bytes, replacement) {
            return Err(format!(
                "Horizon LOD replacement peak exceeds the 48 MiB old+new recovery-cache budget: {} MiB used, {} MiB new",
                self.recovery_cache_bytes / (1024 * 1024), replacement / (1024 * 1024),
            ));
        }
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
        // The packed range builder reserves two header words plus
        // `sides.quads() * 2` range words. Budget the full allocation before
        // asking it to reserve the range Vec.
        let range_capacity = (mesh.sides.quads() as usize).checked_mul(2)
            .and_then(|count| count.checked_add(2))
            .ok_or_else(|| "Horizon section visible-range capacity overflow".to_owned())?;
        self.check_section_cache_budget(
            key, mesh.solid.len(), mesh.translucent.len(), range_capacity,
            mesh.sprite_layers.len(), mesh.block_entities.len(),
        )?;
        let ranges = super::gles2_native::visible_solid_ranges(&mesh.sides, eye_in_section)?;
        let solid = super::gles2_native::copy_section_vertices(&mesh.solid)?;
        let translucent = super::gles2_native::copy_section_vertices(&mesh.translucent)?;
        let mut sprite_layers = Vec::new();
        sprite_layers.try_reserve_exact(mesh.sprite_layers.len())
            .map_err(|_| "Not enough memory to retain section sprite-layer metadata".to_owned())?;
        sprite_layers.extend_from_slice(&mesh.sprite_layers);
        let mut block_entities = Vec::new();
        block_entities.try_reserve_exact(mesh.block_entities.len())
            .map_err(|_| "Not enough memory to retain section block-entity metadata".to_owned())?;
        block_entities.extend_from_slice(&mesh.block_entities);
        self.upload_section(
            generation, key, solid, translucent, ranges, sprite_layers, block_entities,
            mesh.visibility,
        )
    }

    /// Upload owned CPU staging buffers and retain those same allocations for
    /// context recovery. Passing slices and cloning here doubled resident
    /// terrain memory on the 1 GiB Android target.
    pub(crate) fn upload_section(
        &mut self, generation: WindowGeneration, key: [i32; 3],
        solid: Vec<super::gles2_native::HorizonTerrainVertex>,
        translucent: Vec<super::gles2_native::HorizonTerrainVertex>,
        ranges: Vec<u32>,
        sprite_layers: Vec<u16>,
        block_entities: Vec<([i32; 3], u32)>,
        visibility: u64,
    ) -> Result<(), String> {
        self.ensure_window_generation(generation)?;
        self.ensure_surface_attached()?;
        if !self.initialized { return Err("GLES2 assets must be reinitialized after EGL context loss".to_owned()); }
        let replacement = CachedSection {
            solid, translucent, ranges, sprite_layers, block_entities, visibility,
            uploaded_at: std::time::Instant::now(),
        };
        let next_block_entity_revision = next_block_entity_revision(self.block_entity_revision)?;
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
        if !terrain_recovery_replacement_peak_within_budget(self.recovery_cache_bytes, replacement_bytes) {
            return Err(format!(
                "Horizon section replacement peak exceeds the 48 MiB old+new recovery-cache budget: {} MiB used, {} MiB new",
                self.recovery_cache_bytes / (1024 * 1024), replacement_bytes / (1024 * 1024),
            ));
        }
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
        if let Some(occlusion) = self.occlusion.as_mut() {
            occlusion.set((key[0], key[1], key[2]), replacement.visibility);
        }
        self.cached_sections.insert(key, replacement);
        self.recovery_cache_bytes = next_bytes;
        self.block_entity_revision = next_block_entity_revision;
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
        self.check_lod_cache_budget(key, mesh.solid.len(), mesh.translucent.len(), mesh.sprite_layers.len())?;
        let solid = super::gles2_native::copy_section_vertices(&mesh.solid)?;
        let translucent = super::gles2_native::copy_section_vertices(&mesh.translucent)?;
        let mut sprite_layers = Vec::new();
        sprite_layers.try_reserve_exact(mesh.sprite_layers.len())
            .map_err(|_| "Not enough memory to retain LOD sprite-layer metadata".to_owned())?;
        sprite_layers.extend_from_slice(&mesh.sprite_layers);
        self.upload_lod(generation, key, solid, translucent, sprite_layers)
    }

    /// Stage and retain far meshes separately from near sections so EGL context
    /// recovery can restore them without interpreting LOD coordinates as chunks.
    pub(crate) fn upload_lod(
        &mut self, generation: WindowGeneration, key: [i32; 3],
        solid: Vec<super::gles2_native::HorizonTerrainVertex>,
        translucent: Vec<super::gles2_native::HorizonTerrainVertex>,
        sprite_layers: Vec<u16>,
    ) -> Result<(), String> {
        self.ensure_window_generation(generation)?;
        self.ensure_surface_attached()?;
        if !self.initialized {
            return Err("GLES2 assets must be reinitialized after EGL context loss".to_owned());
        }
        if !(0..=22).contains(&key[2]) {
            return Err("Horizon LOD level must be between 0 and 22".to_owned());
        }
        let replacement = CachedLod { solid, translucent, sprite_layers };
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
        if !terrain_recovery_replacement_peak_within_budget(self.recovery_cache_bytes, replacement_bytes) {
            return Err(format!(
                "Horizon LOD replacement peak exceeds the 48 MiB old+new recovery-cache budget: {} MiB used, {} MiB new",
                self.recovery_cache_bytes / (1024 * 1024), replacement_bytes / (1024 * 1024),
            ));
        }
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
        if !self.initialized { return Err("GLES2 assets must be reinitialized after EGL context loss".to_owned()); }
        self.ensure_context_current()?;
        let retired: Vec<_> = self.lod_retiring_sections.iter()
            .chain(self.fading_sections.keys()).copied().collect();
        let mut unique = std::collections::HashSet::new();
        let retired: Vec<_> = retired.into_iter().filter(|key| unique.insert(*key)).collect();
        let removed_bytes = retired.iter().try_fold(0usize, |total, key| {
            let bytes = self.cached_sections.get(key).and_then(section_recovery_bytes)
                .ok_or_else(|| "Retired GLES2 section cache entry disappeared".to_owned())?;
            total.checked_add(bytes).ok_or_else(|| "Retired GLES2 section byte total overflow".to_owned())
        })?;
        let _remaining_after_retired = self.recovery_cache_bytes.checked_sub(removed_bytes)
            .ok_or_else(|| "GLES2 section recovery-cache accounting underflow".to_owned())?;
        self.renderer.clear_lods()?;
        self.renderer.set_lod_cutout(&[])?;
        for key in &retired {
            self.renderer.remove_section(*key)?;
            if let Some(occlusion) = self.occlusion.as_mut() {
                occlusion.set((key[0], key[1], key[2]), horizon_client_render::mesher::ALL_VISIBLE);
            }
            self.cached_sections.remove(key);
        }
        self.lod_cutout.clear();
        self.lod_retiring_sections.clear();
        self.fading_sections.clear();
        self.pending_lod_cutout = None;
        self.cached_lods.clear();
        self.retiring_lods.clear();
        self.pending_lods.clear();
        self.pending_lod_bytes = 0;
        self.recovery_cache_bytes = self.cached_sections.values().try_fold(0usize, |total, section| {
            total.checked_add(section_recovery_bytes(section)
                .ok_or_else(|| "Horizon section recovery-cache size overflow".to_owned())?)
                .ok_or_else(|| "Horizon section recovery-cache accounting overflow".to_owned())
        })?;
        Ok(())
    }

    pub(crate) fn remove_column(&mut self, generation: WindowGeneration, x: i32, z: i32) -> Result<(), String> {
        self.ensure_window_generation(generation)?;
        if !self.initialized { return Err("GLES2 assets must be reinitialized after EGL context loss".to_owned()); }
        self.ensure_surface_attached()?;
        self.ensure_context_current()?;
        let keys: Vec<_> = self.cached_sections.keys()
            .filter(|key| key[0] == x && key[2] == z).copied().collect();
        let was_complete = self.complete_detail_columns().binary_search(&(x, z)).is_ok();
        let next_revision = if was_complete {
            self.detail_revision.checked_add(1)
                .ok_or_else(|| "GLES2 LOD detail revision exhausted".to_owned())?
        } else { self.detail_revision };
        let retain_for_cutout = self.lod_cutout.contains(&(x, z));
        let fade_for_lod = !retain_for_cutout && (!self.cached_lods.is_empty() || !self.retiring_lods.is_empty());
        if let Some(occlusion) = self.occlusion.as_mut() {
            occlusion.remove_column(x, z);
        }
        self.visible_section_keys.retain(|key| key[0] != x || key[2] != z);
        if retain_for_cutout {
            self.lod_retiring_sections.extend(keys);
        } else if fade_for_lod {
            let now = Instant::now();
            for key in keys {
                self.renderer.set_section_lod_retiring(key, true)?;
                self.fading_sections.insert(key, now);
            }
        } else {
            let removed_bytes = keys.iter().try_fold(0usize, |total, key| {
                let section = self.cached_sections.get(key)
                    .ok_or_else(|| "GLES2 section cache entry disappeared during column eviction".to_owned())?;
                total.checked_add(section_recovery_bytes(section)
                    .ok_or_else(|| "Horizon section recovery-cache size overflow".to_owned())?)
                    .ok_or_else(|| "Horizon recovery-cache accounting overflow".to_owned())
            })?;
            let remaining_bytes = self.recovery_cache_bytes.checked_sub(removed_bytes)
                .ok_or_else(|| "Horizon section recovery-cache accounting underflow".to_owned())?;
            self.renderer.remove_column(x, z)?;
            for key in keys { self.cached_sections.remove(&key); }
            self.recovery_cache_bytes = remaining_bytes;
        }
        self.detail_columns.remove(&(x, z));
        if next_revision != self.detail_revision {
            self.pending_lods.clear();
            self.pending_lod_bytes = 0;
        }
        self.detail_revision = next_revision;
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
        let next_block_entity_revision = if self.cached_sections.is_empty() {
            None
        } else {
            Some(next_block_entity_revision(self.block_entity_revision)?)
        };
        let had_complete_columns = !self.complete_detail_columns().is_empty();
        let next_revision = if had_complete_columns {
            self.detail_revision.checked_add(1)
                .ok_or_else(|| "GLES2 LOD detail revision exhausted".to_owned())?
        } else { self.detail_revision };
        self.renderer.clear_sections()?;
        if let Some(occlusion) = self.occlusion.as_mut() {
            occlusion.clear();
        }
        self.occlusion_update_valid = false;
        self.visible_section_keys.clear();
        self.apply_occlusion = false;
        self.cached_sections.clear();
        self.lod_cutout.clear();
        self.lod_retiring_sections.clear();
        self.fading_sections.clear();
        self.pending_lod_cutout = None;
        self.detail_columns.clear();
        if next_revision != self.detail_revision {
            // A coverage transition makes all queued far meshes obsolete.
            self.pending_lods.clear();
            self.pending_lod_bytes = 0;
            self.in_flight_lod_bytes = 0;
            self.in_flight_lod_operations = 0;
        }
        self.detail_revision = next_revision;
        self.recovery_cache_bytes = retained_lod_bytes;
        if let Some(revision) = next_block_entity_revision {
            self.block_entity_revision = revision;
        }
        Ok(())
    }

    pub(crate) fn draw_sections(
        &mut self, generation: WindowGeneration, mvp: &[f32; 16], camera: &[f64; 3],
        fog_color: &[f32; 4], fog_range: &[f32; 4], max_section_distance: f32,
        chunk_fade_ms: u64,
        draw_solid: bool, draw_translucent: bool,
    ) -> Result<(), String> {        self.ensure_window_generation(generation)?;
        if !self.initialized { return Err("GLES2 assets must be reinitialized after EGL context loss".to_owned()); }
        self.ensure_surface_attached()?;
        self.ensure_context_current()?;
        self.expire_fading_sections()?;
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
            mvp, camera, fog_color, fog_range, max_section_distance, chunk_fade_ms,
            self.detail_min_y,
            &self.visible_section_keys, self.apply_occlusion,
            draw_solid, draw_translucent,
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
        self.draw_pages_at(generation, batch, atlas, framebuffer_size, tick as u64, 0.0, 10.0)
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
        panorama_yaw: f32,
        panorama_pitch: f32,
    ) -> Result<(), String> {
        self.ensure_window_generation(generation)?;
        self.ensure_surface_attached()?;
        self.hud_ready = false;
        self.ensure_context_current()?;
        if self.title_panorama.is_some() { self.ensure_title_panorama_current()?; }
        self.frame_context_generation = self.context_generation;
        self.egl.begin_frame([0.0, 0.0, 0.0, 1.0])?;
        let framebuffer_size = self.egl.resize()?;
        if self.title_panorama.is_some() {
            let view_proj = title_panorama_view_proj(framebuffer_size[0], framebuffer_size[1], panorama_yaw, panorama_pitch)?;
            self.renderer.draw_title_panorama(&view_proj)?;
        }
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

    /// Prepare and cache the native End sky dome/flash triangle stream for the
    /// current normalized atlas UV rectangle. Drawing is separate so the frame
    /// preflight can finish before the surface is cleared.
    #[allow(clippy::too_many_arguments)]
    fn prepare_end_sky(&mut self, uv: [f32; 4]) -> Result<(), String> {
        if !super::gles2_native::end_sky_uv_supported(uv) {
            return Err("End sky atlas UV rectangle is outside the normalized atlas".to_owned());
        }
        let rebuild = self.end_sky_cache.as_ref().map_or(true, |(old_uv, _)| *old_uv != uv);
        if rebuild {
            let source = horizon_client_render::gles2_frame_v1::build_end_sky_vertices(uv);
            if source.len() % 4 != 0 {
                return Err("End sky source mesh is not a complete quad stream".to_owned());
            }
            if source.iter().any(|vertex| {
                vertex.layer != 2 || vertex.light != 0 || vertex.normal != [0; 4]
            }) {
                return Err("End sky source mesh must use the vanilla unlit overlay 2 with zero light and normal".to_owned());
            }
            let expected = (source.len() / 4).checked_mul(6)
                .ok_or_else(|| "End sky triangle vertex count overflowed".to_owned())?;
            let mut native = Vec::new();
            native.try_reserve_exact(expected)
                .map_err(|_| "End sky native vertex cache allocation failed".to_owned())?;
            super::gles2_native::copy_entity_vertices_filtered_into(
                &source, &[], &mut native, &[],
            )?;
            if native.len() != expected {
                return Err("End sky conversion did not preserve the complete triangle stream".to_owned());
            }
            self.end_sky_cache = Some((uv, native));
        }
        Ok(())
    }

    fn draw_end_sky(&mut self, uv: [f32; 4], mvp: &[f32; 16]) -> Result<(), String> {
        let Some((_, vertices)) = self.end_sky_cache.as_ref() else {
            return Err("End sky vertex cache was not initialized".to_owned());
        };
        if self.end_sky_cache.as_ref().map(|(cached_uv, _)| *cached_uv) != Some(uv) {
            return Err("End sky vertex cache does not match the current atlas UV".to_owned());
        }
        self.renderer.draw_celestial_batch(vertices, mvp, &[0.0; 3], false)
    }

    pub(crate) fn render_terrain_and_hud(
        &mut self,
        generation: WindowGeneration,
        clear: [f32; 4],
        frame: &horizon_client_render::gfx::Frame<'_>,
        gamma: f32,
        fullbright: bool,
        animated_textures: bool,
        frame_hud: &horizon_client_render::gles2_hud::Gles2HudFrame<'_>,
    ) -> Result<(), String> {
        // NOT a complete Horizon Frame renderer: this path intentionally omits
        // unsupported Horizon passes and must remain fail-closed until Game uses
        // the complete backend-neutral frame graph.
        // Reject unsupported frame inputs before begin_frame clears the surface.
        // This partial path must never silently present a world with dropped passes.
        let unsupported = if !frame.hud.inline_profiles.is_empty() {
            Some("HUD inline player-profile resolution")
        } else if frame_hud.has_custom_text_shader {
            Some("resource-pack core/text shader")
        } else if shader_pack_inputs_unsupported(&frame.pack) {
            // Game::shader_pack_inputs returns PackInputs::default only when no pack is picked;
            // an active pack sets biome=-1 when unknown or biome_known=true when resolved.
            Some("active shader-pack uniforms and custom render stages")
        } else if frame.end_sky_sprite.is_some() && !frame.end_sky {
            Some("an End sky sprite without the End sky flag")
        } else if frame.end_sky && frame.end_sky_sprite.is_none() && !frame.celestial.is_empty() {
            Some("End flash geometry without the resident End sky sprite")
        } else if !frame.entity_spans.is_empty() || !frame.shadow_only.is_empty() {
            Some("shader-pack entity spans or shadow-only geometry")
        } else if !super::gles2_native::entity_quad_metadata_is_valid(frame.entities)
            || !super::gles2_native::entity_quad_metadata_is_valid(frame.additive)
            || !super::gles2_native::entity_quad_metadata_is_valid(frame.see_through)
            || !super::gles2_native::entity_quad_metadata_is_valid(frame.hand)
            || !super::gles2_native::entity_quad_metadata_is_valid(frame.celestial)
            || !super::gles2_native::entity_quad_metadata_is_valid(frame.glowing)
        {
            Some("partial entity/celestial/glowing quads, mixed per-quad material metadata, or reserved entity layer bits")
        } else if frame.glowing.len() > super::gles2_native::MAX_GLOWING_OUTLINE_VERTICES {
            Some("glowing entity outline exceeds the bounded GLES2 four-vertex quad budget")
        } else if !super::gles2_native::end_portal_layers_supported(frame.entities)
            || !super::gles2_native::energy_swirl_layers_supported(frame.entities)
        {
            Some("EndPortal/EnergySwirl quads with incomplete or inconsistent vanilla metadata")
        } else if !super::gles2_native::crumbling_layers_supported(frame.entities) {
            Some("crumbling overlay metadata, stage origin or vanilla unlit vertex payload")
        } else if frame.entities.iter().any(|vertex| {
            let overlay = vertex.layer & 0xffff;
            let tier_or_oit = vertex.layer & 0x01ff_0000;
            (overlay != 0 && overlay != 7 && overlay != 8 && overlay != 9 && overlay != 10 && overlay != 11 && overlay != 12 && overlay != 13 && overlay != 14 && overlay != 15 && overlay != 32 && overlay != 33 && overlay != 34 && overlay != 35 && overlay != 36) || tier_or_oit != 0
        }) || frame.additive.iter()
            .any(|vertex| (vertex.layer & 0x01ff_ffff) != 0)
            || !super::gles2_native::see_through_layers_supported(frame.see_through)
        {
            Some("entity overlays outside the supported entity, EndPortal, EnergySwirl, glint, water-mask, shadow, translucent-item, text and crumbling passes")
        } else if !super::gles2_native::celestial_layers_supported(frame.celestial) {
            Some("celestial vertices outside the vanilla sky-body overlay or supported HDR tiers")
        } else if !super::gles2_native::hand_layers_supported(frame.hand) {
            Some("first-person hand materials outside the supported vanilla entity/glint batches or HDR/OIT tiers")
        } else if !frame.post_effects.effects.is_empty() || frame.menu_blur.is_some() {
            Some("post-processing or menu blur")
        } else if frame.water_plane.is_some() {
            Some("shader-pack water-plane reflection pass")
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
        let title_view_proj = if frame.title {
            self.ensure_title_panorama_current()?;
            Some(title_panorama_view_proj(drawable_size[0], drawable_size[1], frame.yaw, frame.pitch)?)
        } else { None };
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
        let frame_screen_quads = super::gles2_native::decode_frame_v1_screen_quads(native_frame_fields.field(56)?)?;
        let hud_field = native_frame_fields.field(35)?;
        let frame_hud_batch = super::gles2_native::decode_frame_v1_hud_batch(hud_field)?;
        if frame_hud_batch.blur_at != 0 {
            return Err("GLES2 partial frame cannot render HUD background blur boundary yet".to_owned());
        }
        let mut frame_hud = horizon_client_render::gles2_hud::rebind_frame_v1(frame_hud_batch, hud)?;
        super::gles2_native::validate_frame_v1_hud_payload(hud_field, &frame_hud)?;
        // Decode the complete optional border arena while the FrameArena borrow is live.
        let frame_border = super::gles2_native::decode_frame_v1_border(native_frame_fields.field(58)?)?;
        let frame_ticks = super::gles2_native::decode_frame_v1_u64(native_frame_fields.field(63)?, 63)?;
        let frame_camera = super::gles2_native::decode_frame_v1_f64x3(native_frame_fields.field(1)?, 1)?;
        let frame_player_camera = super::gles2_native::decode_frame_v1_player_camera(
            native_frame_fields.field(5)?, native_frame_fields.field(6)?, native_frame_fields.field(7)?,
        )?;
        let frame_yaw = super::gles2_native::decode_frame_v1_f32(native_frame_fields.field(2)?, 2)?;
        let frame_pitch = super::gles2_native::decode_frame_v1_f32(native_frame_fields.field(3)?, 3)?;
        let frame_fov_degrees = super::gles2_native::decode_frame_v1_f32(native_frame_fields.field(4)?, 4)?;
        let frame_bob_values = super::gles2_native::decode_frame_v1_f32_array::<16>(native_frame_fields.field(8)?, 8)?;
        let frame_spin_values = super::gles2_native::decode_frame_v1_f32_array::<16>(native_frame_fields.field(9)?, 9)?;
        let frame_depth_far = super::gles2_native::decode_frame_v1_f32(native_frame_fields.field(16)?, 16)?;
        let frame_detail_distance = super::gles2_native::decode_frame_v1_f32(native_frame_fields.field(14)?, 14)?;
        let frame_distant_terrain = super::gles2_native::decode_frame_v1_bool32(native_frame_fields.field(15)?, 15)?;
        let frame_cave_culling = super::gles2_native::decode_frame_v1_bool32(native_frame_fields.field(19)?, 19)?;
        let frame_title = super::gles2_native::decode_frame_v1_bool32(native_frame_fields.field(20)?, 20)?;
        let frame_chunk_fade = super::gles2_native::decode_frame_v1_f32(native_frame_fields.field(70)?, 70)?;
        let chunk_fade_ms = (f64::from(frame_chunk_fade) * 1000.0).floor().max(0.0) as u64;
        let frame_hand_fov_degrees = super::gles2_native::decode_frame_v1_f32(native_frame_fields.field(55)?, 55)?;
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
        if frame_hand_fov_degrees <= 0.0 || frame_hand_fov_degrees >= 180.0 {
            return Err("Frame v1 hand FOV is outside the GLES2 projection range".to_owned());
        }
        let hand_projection = glam::Mat4::from_cols_array(
            &horizon_client_render::camera::hand_projection(
                frame_hand_fov_degrees, drawable_size[0] as f32,
                drawable_size[1].max(1) as f32, frame_depth_far,
            ),
        );
        // gfx.rs hand_globals = hand_projection * bob * view; portal/nausea
        // spin is deliberately excluded from the first-person hand.
        let hand_mvp = (hand_projection * frame_bob * frame_view.view).to_cols_array();
        // gfx.rs crosshair_globals = hand_projection * view (no bob, spin or fog).
        let crosshair_mvp = (hand_projection * frame_view.view).to_cols_array();
        if !native_mvp.iter().all(|value| value.is_finite())
            || !hand_mvp.iter().all(|value| value.is_finite())
        {{
            return Err("Frame v1 camera pose produced a non-finite GLES2 view-projection matrix".to_owned());
        }}
        let frame_game_clock = super::gles2_native::decode_frame_v1_f32(native_frame_fields.field(59)?, 59)?;
        let frame_shader_game_time = super::gles2_native::decode_frame_v1_f32(native_frame_fields.field(60)?, 60)?;
        let frame_end_portal_sprites = super::gles2_native::decode_frame_v1_atlas_rects::<8>(native_frame_fields.field(61)?, 61)?;
        if !(0.0..=1.0).contains(&frame_shader_game_time) {
            return Err("Frame v1 shader_game_time field 60 must be finite and normalized to [0, 1]".to_owned());
        }
        let frame_crumbling_sprite = super::gles2_native::decode_frame_v1_atlas_rects::<4>(native_frame_fields.field(62)?, 62)?;
        let frame_entities = super::gles2_native::decode_frame_v1_entity_vertices(native_frame_fields.field(39)?, 39)?;
        let has_end_portal = frame_entities.iter().any(|vertex| matches!(vertex.layer & 0xffff, 9 | 10));
        let has_energy_swirl = frame_entities.iter().any(|vertex| (vertex.layer & 0xffff) == 34);
        if (has_energy_swirl || has_end_portal)
            && !self.renderer.supports_energy_swirl(frame_hud.atlas_width, frame_hud.atlas_height)?
        {
            return Err(format!(
                "Frame v1 {} requires fragment highp for entity atlas {}x{}; mediump supports normalized atlas sampling only through 512x512",
                if has_energy_swirl { "EnergySwirl overlay 34" } else { "EndPortal overlays 9/10" },
                frame_hud.atlas_width, frame_hud.atlas_height,
            ));
        }
        if has_end_portal && !super::gles2_native::end_portal_sprites_supported(
            &frame_end_portal_sprites, frame_hud.atlas_width, frame_hud.atlas_height,
        ) {
            return Err("Frame v1 End portal geometry requires two valid, non-empty field-61 atlas rectangles before the EGL clear".to_owned());
        }
        let has_opaque_crumbling = frame_entities.iter().any(|vertex| (vertex.layer & 0xffff) == 11);
        let has_translucent_crumbling = frame_entities.iter().any(|vertex| (vertex.layer & 0xffff) == 12);
        let has_crumbling = has_opaque_crumbling || has_translucent_crumbling;
        if has_crumbling && !super::gles2_native::crumbling_sprite_supported(frame_crumbling_sprite) {
            return Err("Frame v1 crumbling sprite rectangle is not a finite, non-empty normalized atlas rectangle".to_owned());
        }
        let frame_crumbling_sprite_size = [frame_crumbling_sprite[2], frame_crumbling_sprite[3]];
        let frame_additive = super::gles2_native::decode_frame_v1_entity_vertices(native_frame_fields.field(49)?, 49)?;
        let frame_see_through = super::gles2_native::decode_frame_v1_entity_vertices(native_frame_fields.field(50)?, 50)?;
        let frame_celestial = super::gles2_native::decode_frame_v1_entity_vertices(native_frame_fields.field(52)?, 52)?;
        let decoded_stars = super::gles2_native::decode_frame_v1_stars(native_frame_fields.field(53)?)?;
        let frame_stars = if let Some((rotation, brightness)) = decoded_stars {
            let clip_from_sky = (glam::Mat4::from_cols_array(&native_mvp) * glam::Mat4::from_cols_array(&rotation)).to_cols_array();
            if !clip_from_sky.iter().all(|value| value.is_finite()) {
                return Err("Frame v1 stars projection produced a non-finite matrix".to_owned());
            }
            Some((clip_from_sky, brightness))
        } else { None };
        let frame_hand = super::gles2_native::decode_frame_v1_entity_vertices(native_frame_fields.field(54)?, 54)?;
        // These are the complete Frame v1 entity-vertex collections consumed by
        // GLES2. Translucent-item (35) and water-mask (36) quads are subsets of
        // frame_entities, not separately decoded Vecs, so this covers those
        // passes as well as ordinary entities, overlays, shadows and crumbling.
        for (pass, vertices) in [
            ("entities (including translucent items and water mask)", frame_entities.as_slice()),
            ("additive entities", frame_additive.as_slice()),
            ("see-through entities", frame_see_through.as_slice()),
            ("celestial entities", frame_celestial.as_slice()),
            ("first-person hand", frame_hand.as_slice()),
        ] {
            if !super::gles2_native::entity_vertices_are_finite(vertices) {
                return Err(format!("Frame v1 {pass} contain non-finite position, UV, or glint data before GLES2 frame clear"));
            }
        }
        // Decode field 40 directly into the four-vertex native outline layout.
        // This avoids a temporary Vec<Vertex> plus six-vertex triangle expansion.
        super::gles2_native::decode_frame_v1_entity_outline_vertices_into(
            native_frame_fields.field(40)?, &mut self.glowing_scratch,
        )?;
        let mut frame_dynamic_lights_storage = [[0.0f32; 4]; horizon_client_render::gles2_frame_v1::MAX_DYNAMIC_LIGHTS];
        let frame_dynamic_light_count = super::gles2_native::decode_frame_v1_dynamic_lights_into(
            native_frame_fields.field(44)?, &mut frame_dynamic_lights_storage,
        )?;
        let frame_dynamic_lights = &frame_dynamic_lights_storage[..frame_dynamic_light_count];
        if !super::gles2_native::dynamic_lights_are_valid(frame_dynamic_lights) {
            return Err("Frame v1 dynamic lights must contain at most 16 finite positions with integer levels 1..=15 before GLES2 frame work".to_owned());
        }
        let mut frame_colored_lights = [[[0.0f32; 4]; 2]; horizon_client_render::dynamic_light::MAX];
        let frame_colored_light_count = super::gles2_native::decode_frame_v1_colored_lights_into(
            native_frame_fields.field(45)?, &mut frame_colored_lights,
        )?;
        // Field 46 is decoded into fixed stack storage before any frame clear.
        // The native setter later validates both atlas indices against the live
        // packed atlas and commits the mapping atomically.
        let mut frame_emissive_layers = [[0u32; 4]; horizon_client_render::gles2_frame_v1::MAX_EMISSIVE_LAYERS];
        let frame_emissive_layer_count = match native_frame_fields.field(46).and_then(|field| {
            super::gles2_native::decode_frame_v1_emissive_layers_into(field, &mut frame_emissive_layers)
        }) {
            Ok(count) => count,
            Err(error) => {
                warn_emissive_layers_disabled(&error);
                0
            }
        };
        let (frame_lightning_bolts, frame_lightning_uv) = super::gles2_native::decode_frame_v1_lightning(
            native_frame_fields.field(48)?, 48,
        )?;
        // GLES2 is SDR-only: render the vanilla additive bolt pass. The WGPU
        // alpha-only HDR mark is intentionally absent because no HDR target exists.
        super::gles2_native::build_lightning_triangles(
            &frame_lightning_bolts, frame_lightning_uv, frame_camera, &mut self.lightning_scratch,
        )?;
        if native_frame_fields.field(42)?.element_count != 0 {
            let expected_atlas_bytes = (frame_hud.atlas_width as usize)
                .checked_mul(frame_hud.atlas_height as usize)
                .and_then(|pixels| pixels.checked_mul(4))
                .ok_or_else(|| "Shared entity atlas byte size overflow for weather".to_owned())?;
            if frame_hud.atlas_width == 0 || frame_hud.atlas_height == 0 || frame_hud.atlas_rgba.len() != expected_atlas_bytes {
                return Err("Frame v1 weather requires the live shared entity atlas RGBA pixels and dimensions".to_owned());
            }
        }
        let frame_glint_alpha = super::gles2_native::decode_frame_v1_f32(native_frame_fields.field(36)?, 36)?;
        let frame_glint_ticks = super::gles2_native::decode_frame_v1_f32(native_frame_fields.field(37)?, 37)?;
        let frame_nether_lighting = super::gles2_native::decode_frame_v1_bool32(native_frame_fields.field(38)?, 38)?;
        let frame_sky_blocked = super::gles2_native::decode_frame_v1_bool32(native_frame_fields.field(21)?, 21)?;
        let frame_skybox = super::gles2_native::decode_frame_v1_bool32(native_frame_fields.field(22)?, 22)?;
        let frame_end_sky = super::gles2_native::decode_frame_v1_bool32(native_frame_fields.field(23)?, 23)?;
        let frame_dark_disc = super::gles2_native::decode_frame_v1_bool32(native_frame_fields.field(28)?, 28)?;
        let frame_end_sky_sprite = super::gles2_native::decode_frame_v1_optional_f32x4(native_frame_fields.field(24)?, 24)?;
        if frame_end_sky {
            if let Some(uv) = frame_end_sky_sprite {
                self.prepare_end_sky(uv)?;
            } else {
                self.end_sky_cache = None;
            }
        }
        let frame_distance = super::gles2_native::decode_frame_v1_f32(native_frame_fields.field(13)?, 13)?;
        let frame_underwater = super::gles2_native::decode_frame_v1_bool32(native_frame_fields.field(17)?, 17)?;
        let frame_environment_fog = super::gles2_native::decode_frame_v1_optional_f32x2(native_frame_fields.field(25)?, 25)?;
        let frame_water_fog = super::gles2_native::decode_frame_v1_f32x3(native_frame_fields.field(26)?, 26)?;
        let frame_fog_data = super::gles2_native::decode_frame_v1_optional_fogdata(native_frame_fields.field(27)?, 27)?;
        let sky_fog_end = frame_fog_data.map_or(frame_distance.min(512.0), |fog| fog.sky_end);
        let cloud_fog_end = frame_fog_data.map_or(2048.0, |fog| fog.cloud_end);
        let frame_clouds = super::gles2_native::decode_frame_v1_clouds(
            native_frame_fields.field(47)?, &mut self.cloud_texture,
        )?;
        let frame_sky = super::gles2_native::decode_frame_v1_sky(native_frame_fields.field(10)?, 10)?;
        // Frame v1 fields 29–34 are the only outline/debug-line inputs. The
        // packed ARGB word in each F32X8 record is decoded as opaque bits.
        let frame_outline = super::gles2_native::decode_frame_v1_f64x6_records(native_frame_fields.field(29)?, 29)?;
        let frame_outline_after_terrain = super::gles2_native::decode_frame_v1_bool32(native_frame_fields.field(30)?, 30)?;
        let frame_outline_high_contrast = super::gles2_native::decode_frame_v1_bool32(native_frame_fields.field(31)?, 31)?;
        let frame_debug_lines = super::gles2_native::decode_frame_v1_line_records(native_frame_fields.field(32)?, 32)?;
        let frame_debug_lines_on_top = super::gles2_native::decode_frame_v1_line_records(native_frame_fields.field(33)?, 33)?;
        let frame_debug_crosshair = super::gles2_native::decode_frame_v1_line_records(native_frame_fields.field(34)?, 34)?;
        const MAX_DEBUG_LINE_RECORDS: usize = 16_384;
        for (field_id, count) in [
            (32u32, frame_debug_lines.len()),
            (33u32, frame_debug_lines_on_top.len()),
            (34u32, frame_debug_crosshair.len()),
        ] {
            if count > MAX_DEBUG_LINE_RECORDS {
                return Err(format!("Frame v1 debug line field {field_id} exceeds the GLES2 per-pass safety limit of {MAX_DEBUG_LINE_RECORDS}"));
            }
        }
        let frame_darkness = super::gles2_native::decode_frame_v1_f32x2(native_frame_fields.field(64)?, 64)?;
        let frame_night_vision = super::gles2_native::decode_frame_v1_f32(native_frame_fields.field(65)?, 65)?;
        let frame_block_flicker = super::gles2_native::decode_frame_v1_f32(native_frame_fields.field(66)?, 66)?;
        let frame_boss_darken = super::gles2_native::decode_frame_v1_f32(native_frame_fields.field(67)?, 67)?;
        // Build the exact WGPU lightmap before weather staging. Weather's
        // per-vertex light sample must be evaluated on CPU before frame clear.
        let frame_lightmap = horizon_client_render::gles2_lightmap::build(
            &frame_sky, frame_darkness[1], (gamma - frame_darkness[0]).max(0.0), frame_night_vision,
            frame_block_flicker, frame_boss_darken, fullbright,
        );
        super::gles2_native::decode_frame_v1_weather_vertices_into(
            native_frame_fields.field(42)?, native_frame_fields.field(43)?,
            frame_dynamic_lights, &frame_lightmap, frame_hud.atlas_width,
            frame_hud.atlas_height, &mut self.weather_scratch,
        )?;
        let resolved_frame_fog = native_frame_fog(
            frame_fog_data, frame_underwater, frame_environment_fog, frame_water_fog,
            frame_sky.fog_color, frame_distance,
        );
        // C++ currently uses a 3D section-centre sphere while WGPU's resident
        // selector uses horizontal chunk columns. Bound the sphere around every
        // cached section vertically, and disable this optimization while LODs
        // are live; this is conservative and cannot drop a WGPU-visible section.
        let max_vertical_section_distance = self.cached_sections.keys().map(|key| {
            let section_min_y = f64::from(key[1]) * 16.0;
            (frame_camera[1] - section_min_y)
                .abs()
                .max((frame_camera[1] - (section_min_y + 16.0)).abs())
        }).reduce(f64::max);
        let frame_section_distance = gles2_fog_culled_section_distance(
            frame_detail_distance, frame_fog_data.as_ref(), frame_environment_fog,
            frame_nether_lighting, frame_underwater, frame_sky_blocked,
            frame_skybox, frame_end_sky, frame_distant_terrain,
            !self.cached_lods.is_empty() || !self.retiring_lods.is_empty(),
            frame_title, frame_camera[1], max_vertical_section_distance,
        );
        let native_fog_range = resolved_frame_fog.range;
        let native_fog_color = resolved_frame_fog.color;
        let draw_vanilla_sky = frame_skybox && !frame_underwater && !frame_sky_blocked && !frame_end_sky;
        let draw_dark_disc = frame_dark_disc;
        let sky_inverse_view = frame_view.view.inverse().to_cols_array();
        let sky_sun_angle = frame_sky.sun_angle.to_radians();
        let sky_sun = glam::Vec3::new(0.0, sky_sun_angle.cos(), -sky_sun_angle.sin());
        let sky_sunrise_fan = gles2_sunrise_fan_normals(frame_sky.sunrise_color[3], sky_sun);
        if draw_vanilla_sky || draw_dark_disc {
            if !sky_inverse_view.iter().all(|v| v.is_finite())
                || !sky_sunrise_fan.iter().flatten().all(|v| v.is_finite())
                || !native_fog_color.iter().all(|v| v.is_finite())
                || !frame_sky.sky_color.iter().all(|v| v.is_finite())
                || !frame_sky.sunrise_color.iter().all(|v| v.is_finite())
                || !sky_fog_end.is_finite() || sky_fog_end < 0.0
                || !cloud_fog_end.is_finite() || cloud_fog_end < 0.0
            { return Err("Vanilla GLES2 sky inputs are invalid".to_owned()); }
            self.renderer.ensure_sky_initialized()?;
        }
        // Validate uniforms shared by every world pass before any atlas/VBO
        // initialization or framebuffer clear. Native draw-time checks remain
        // defensive, but malformed frame inputs must not clear a valid surface.
        if !native_mvp.iter().all(|value| value.is_finite())
            || !native_fog_color.iter().all(|value| value.is_finite())
            || !native_fog_range.iter().all(|value| value.is_finite())
        {
            return Err("GLES2 frame MVP or fog uniforms are non-finite".to_owned());
        }
        // gfx.rs caps the line-list upload at MAX_OUTLINE_EDGES = 256.
        let outline_edges = frame_outline.len().min(256);
        let outline_vertices = horizon_client_render::gfx::outline_vertices(
            &frame_outline[..outline_edges], glam::DVec3::from_array(frame_camera),
        );
        for (index, edge) in outline_vertices.iter().enumerate() {
            let dx = edge[3] - edge[0];
            let dy = edge[4] - edge[1];
            let dz = edge[5] - edge[2];
            let length_squared = dx * dx + dy * dy + dz * dz;
            if !edge.iter().all(|value| value.is_finite())
                || !length_squared.is_finite() || length_squared <= 1.0e-20
            {
                return Err(format!("Frame v1 outline edge {index} is outside the finite GLES2 range or degenerate"));
            }
        }
        let outline_width = horizon_client_render::gfx::outline_width(drawable_size[0]);
        let mut outline_secondary = Vec::<[f32; 8]>::new();
        let mut outline_primary = Vec::<[f32; 8]>::new();
        if !outline_vertices.is_empty() {
            let strokes = if frame_outline_high_contrast { 2usize } else { 1usize };
            let reserve = outline_vertices.len().checked_mul(strokes)
                .ok_or_else(|| "Frame v1 outline stroke count overflow".to_owned())?;
            if frame_outline_high_contrast {
                outline_secondary.try_reserve_exact(outline_vertices.len())
                    .map_err(|_| "Not enough memory to reserve secondary outline strokes".to_owned())?;
            }
            outline_primary.try_reserve_exact(reserve)
                .map_err(|_| "Not enough memory to reserve primary outline strokes".to_owned())?;
            for edge in &outline_vertices {
                let mut line = [0.0f32; 8];
                line[..6].copy_from_slice(edge);
                if frame_outline_high_contrast {
                    let mut black = line;
                    black[6] = f32::from_bits(0xff00_0000);
                    black[7] = 7.0;
                    outline_secondary.push(black);
                    line[6] = f32::from_bits(0xff57_ffe1);
                } else {
                    line[6] = f32::from_bits(0x6600_0000);
                }
                line[7] = outline_width;
                outline_primary.push(line);
            }
        }
        self.frame_sequence = next_sequence;

        // Reserve enough CPU staging for the largest entity material batch before
        // touching HUD/world GL resources. This prevents a later try_reserve failure
        // from leaving a freshly-cleared but only partially-rendered back buffer.
        let end_sky_source_vertices = if frame_end_sky && frame_end_sky_sprite.is_some() {
            self.end_sky_cache.as_ref().map_or(0, |(_, vertices)| (vertices.len() / 6) * 4)
        } else { 0 };
        let required_entity_capacity = super::gles2_native::entity_scratch_capacity_for_batches([
            frame_entities.len(), frame_additive.len(), frame_see_through.len(), frame_hand.len(),
            frame_celestial.len(), end_sky_source_vertices,
        ])?;
        if self.entity_scratch.capacity() < required_entity_capacity {
            let additional = required_entity_capacity - self.entity_scratch.len();
            self.entity_scratch.try_reserve_exact(additional)
                .map_err(|_| "Not enough memory to reserve GLES2 entity staging before frame clear".to_owned())?;
        }
        if !outline_primary.is_empty() || !frame_debug_lines.is_empty()
            || !frame_debug_lines_on_top.is_empty() || !frame_debug_crosshair.is_empty()
        {
            // The same staging VBO is reused per draw call, so reserve the
            // largest batch, not the sum of all passes in the frame.
            let line_capacity = outline_secondary.len()
                .max(outline_primary.len())
                .max(frame_debug_lines.len())
                .max(frame_debug_lines_on_top.len())
                .max(frame_debug_crosshair.len());
            self.renderer.ensure_lines_initialized(line_capacity)?;
        }

        // The entity renderer borrows both HUD-owned repeating item- and armour-glint textures.
        // This is also the exact shared entity atlas bound by gfx.rs::entity_group;
        // weather samples its environment/rain and environment/snow sprite rects.
        // Detect and restore a lost EGL context before deciding whether the
        // unchanged cloud key still has a resident VBO.
        self.ensure_context_current()?;
        if animated_textures {
            self.update_sprite_animations(frame_ticks)?;
        }
        self.renderer.ensure_hud_initialized(&frame_hud)?;
        self.renderer.upload_hud_patches(&frame_hud)?;
        frame_hud.patches.clear();
        // Compile/allocate the bounded outline targets and upload the four-vertex
        // field-40 batch before begin_frame clears the presentable back buffer.
        self.renderer.prepare_entity_outline(&self.glowing_scratch, drawable_size, &native_mvp)?;
        // Build/upload the exact upstream cloud mesh before begin_frame. The
        // cached Mesh only rebuilds when its camera/range/texture key changes.
        let cloud_draw = if let Some(clouds) = frame_clouds.as_ref() {
            let input = horizon_client_render::clouds::Input {
                texture: &self.cloud_texture,
                uv: clouds.uv,
                camera: glam::DVec3::from_array(clouds.camera),
                time: clouds.time,
                partial_tick: clouds.partial_tick,
                range: clouds.range,
                fast: clouds.fast,
                color: clouds.color,
            };
            let (rebuilt, uniform) = self.cloud_mesh.prepare(&input)?;
            self.cloud_vbo.prepare_if_needed(self.context_generation, rebuilt, || {
                self.renderer.prepare_clouds(&self.cloud_mesh.vertices)
            })?;
            Some((uniform, clouds.uv))
        } else {
            None
        };
        if has_crumbling {
            // Convert and validate all breaking quads against the live shared
            // atlas, then copy their destroy-stage sprites before begin_frame.
            super::gles2_native::copy_entity_vertices_filtered_into(
                &frame_entities, &[], &mut self.entity_scratch, &[11, 12],
            )?;
            self.renderer.prepare_crumbling_atlas(
                &self.entity_scratch, &frame_crumbling_sprite_size,
            )?;
        }
        // Allocate/compile/upload the complete weather batch before begin_frame clears.
        self.renderer.prepare_weather(&self.weather_scratch)?;
        if frame_stars.is_some() && frame_skybox && !frame_underwater && !frame_sky_blocked && !frame_end_sky {
            self.renderer.prepare_stars(&self.star_vertices)?;
        }
        // Prepare the border VBO before clear. `rebuilt` requests an upload;
        // native residency also forces an upload after EGL context recreation.
        if let Some(border) = frame_border.as_ref() {
            self.renderer.prepare_border(&border.vertices, border.rebuilt)?;
        }
        // Upload the frame's existing lightmap before clear as weather samples it
        // from the shared terrain resource during its later world pass.
        self.update_lightmap(generation, &frame_lightmap)?;
        self.prepare_visible_sections(frame_cave_culling)?;
        // Field 44 is already decoded and bounded; retain the camera-relative
        // records in native state before begin_frame clears the surface.
        self.renderer.set_dynamic_lights(frame_dynamic_lights)?;
        // Fields 59/60/61 are copied atomically into native fixed frame state
        // before clear; the native renderer retains no borrowed FrameArena data.
        self.renderer.set_frame_shader_state(
            frame_game_clock, frame_shader_game_time, &frame_end_portal_sprites,
        )?;
        // Copy the fixed, validated field-45 records into native renderer state
        // before clearing the surface. The C++ side retains no Rust pointers.
        self.renderer.set_colored_lights(&frame_colored_lights[..frame_colored_light_count])?;
        // The native setter validates the complete field-46 mapping against
        // the initialized atlas before atomically replacing fixed renderer state.
        if let Err(error) = self.renderer.set_emissive_layers(&frame_emissive_layers[..frame_emissive_layer_count]) {
            warn_emissive_layers_disabled(&error);
            self.renderer.set_emissive_layers(&[])?;
        }
        let frame_clear = if frame_end_sky && !frame_underwater && !frame_sky_blocked { [0.0, 0.0, 0.0, 1.0] } else { clear };
        let framebuffer_size = self.begin_frame(generation, frame_clear)?;
        if draw_vanilla_sky {
            self.renderer.draw_sky_background(&sky_inverse_view, aspect, frame_view.tan_half_fov,
                &native_fog_color, &frame_sky.sky_color, &frame_sky.sunrise_color,
                &sky_sunrise_fan, sky_fog_end, cloud_fog_end, false)?;
        }
        if let Some(view_proj) = title_view_proj.as_ref() {
            self.renderer.draw_title_panorama(view_proj)?;
        }
        let relative_origin = [0.0f32; 3];
        if frame_end_sky && !frame_underwater && !frame_sky_blocked {
            if let Some(uv) = frame_end_sky_sprite {
                self.draw_end_sky(uv, &native_mvp)?;
            }
        }
        // gfx.rs draws celestial bodies over the sky background and before
        // stars/dark-disc. The same validated overlay-2 path handles the
        // Overworld sun/moon and the End flash; dedicated sky/stars patchers
        // remove their base preflight gates and install those ordered passes.
        if !frame_underwater && !frame_sky_blocked && !frame_celestial.is_empty() {
            super::gles2_native::copy_entity_vertices_into(
                &frame_celestial, &[], &mut self.entity_scratch,
            )?;
            self.renderer.draw_celestial_batch(
                &self.entity_scratch, &native_mvp, &relative_origin, frame_nether_lighting,
            )?;
        }
        if let Some((matrix, brightness)) = frame_stars {
            if frame_skybox && !frame_underwater && !frame_sky_blocked && !frame_end_sky {
                self.renderer.draw_stars(&matrix, brightness)?;
            }
        }
        // Match Horizon's entity ordering around the opaque and translucent terrain passes.
        // Horizon draws the dark disc after celestial bodies and night stars.
        if draw_dark_disc {
            self.renderer.draw_sky_background(&sky_inverse_view, aspect, frame_view.tan_half_fov,
                &native_fog_color, &frame_sky.sky_color, &frame_sky.sunrise_color,
                &sky_sunrise_fan, sky_fog_end, cloud_fog_end, true)?;
        }
        // Default entities and polygon-offset text must be visible to the later glass/water draw;
        // translucent items are blended before translucent terrain and do not write depth.
        self.draw_sections(generation, &native_mvp, &frame_camera, &native_fog_color, &native_fog_range, frame_section_distance, chunk_fade_ms, true, false)?;
        // Horizon entity vertices are camera-relative and use direct shared-atlas UVs.
        super::gles2_native::copy_entity_vertices_filtered_into(
            &frame_entities, frame_dynamic_lights, &mut self.entity_scratch, &[0, 7, 8, 9, 10, 36],
        )?;
        // Keep the vanilla armour-glint overlay 36 in the default material batch;
        // its separate HUD-owned texture and Frame::glint_ticks drive the scroll.
        self.renderer.draw_entity_batch(
            &self.entity_scratch, &native_mvp, &relative_origin, &native_fog_color, &native_fog_range, frame_glint_alpha, frame_glint_ticks, false, false, false, false, false,
            false, frame_nether_lighting,
        )?;
        // Text displays use overlay 35 and the upstream TEXT_POLYGON_OFFSET pipeline.
        super::gles2_native::copy_entity_vertices_filtered_into(
            &frame_entities, frame_dynamic_lights, &mut self.entity_scratch, &[35],
        )?;
        self.renderer.draw_entity_batch(
            &self.entity_scratch, &native_mvp, &relative_origin, &native_fog_color, &native_fog_range, frame_glint_alpha, frame_glint_ticks, false, false, true, false, false,
            false, frame_nether_lighting,
        )?;
        // Translucent item quads follow the solid entity/text batches and precede
        // translucent terrain, so glass behind a held item remains visible.
        super::gles2_native::copy_entity_vertices_filtered_into(
            &frame_entities, frame_dynamic_lights, &mut self.entity_scratch, &[32, 33],
        )?;
        self.renderer.draw_entity_batch(
            &self.entity_scratch, &native_mvp, &relative_origin, &native_fog_color, &native_fog_range,
            frame_glint_alpha, frame_glint_ticks, false, false, false, false, false, true,
            frame_nether_lighting,
        )?;
        // gfx.rs draws opaque breaking quads after translucent items and before
        // entity shadows / the boat depth mask. Their stage origin is carried in
        // Vertex::light and decoded by the dedicated unlit crumbling shader.
        if has_opaque_crumbling {
            super::gles2_native::copy_entity_vertices_filtered_into(
                &frame_entities, &[], &mut self.entity_scratch, &[11],
            )?;
            self.renderer.draw_crumbling_batch(
                &self.entity_scratch, &native_mvp, &relative_origin, &native_fog_color,
                &native_fog_range, &frame_crumbling_sprite_size, false,
            )?;
        }
        // Entity shadows use their dedicated shadow-colour pipeline, before the boat mask.
        super::gles2_native::copy_entity_vertices_filtered_into(
            &frame_entities, frame_dynamic_lights, &mut self.entity_scratch, &[14],
        )?;
        self.renderer.draw_entity_batch(
            &self.entity_scratch, &native_mvp, &relative_origin, &native_fog_color, &native_fog_range, frame_glint_alpha, frame_glint_ticks, false, false, false, false, true,
            false, frame_nether_lighting,
        )?;
        // BoatRenderer's WATER_MASK writes depth while masking every colour channel.
        super::gles2_native::copy_entity_vertices_filtered_into(
            &frame_entities, frame_dynamic_lights, &mut self.entity_scratch, &[13],
        )?;
        self.renderer.draw_entity_batch(
            &self.entity_scratch, &native_mvp, &relative_origin, &native_fog_color, &native_fog_range, frame_glint_alpha, frame_glint_ticks, false, false, false, true, false,
            false, frame_nether_lighting,
        )?;
        // WGPU draws EnergySwirl after the water mask and before additive
        // entities. Its UV already contains the vanilla animation scroll.
        super::gles2_native::copy_entity_vertices_filtered_into(
            &frame_entities, &[], &mut self.entity_scratch, &[34],
        )?;
        self.renderer.draw_entity_batch(
            &self.entity_scratch, &native_mvp, &relative_origin, &native_fog_color, &native_fog_range,
            frame_glint_alpha, frame_glint_ticks, false, false, false, false, false,
            false, frame_nether_lighting,
        )?;
        // Horizon's additive entity slice is drawn before translucent terrain.
        super::gles2_native::copy_entity_vertices_into(
            &frame_additive, frame_dynamic_lights, &mut self.entity_scratch,
        )?;
        self.renderer.draw_entity_batch(
            &self.entity_scratch, &native_mvp, &relative_origin, &native_fog_color, &native_fog_range, frame_glint_alpha, frame_glint_ticks, true, false, false, false, false,
            false, frame_nether_lighting,
        )?;
        // Match gfx.rs additive ordering: lightning follows additive entities,
        // uses SRC_ALPHA/ONE with GEQUAL and does not write depth.
        if !self.lightning_scratch.is_empty() {
            self.renderer.draw_entity_batch(
                &self.lightning_scratch, &native_mvp, &relative_origin,
                &native_fog_color, &native_fog_range, frame_glint_alpha, frame_glint_ticks,
                true, false, false, false, false, false, false,
            )?;
        }
        // gfx.rs's ordinary outline and debug passes follow opaque world draws
        // and precede translucent terrain. High contrast draws black secondary
        // first (no depth write), then the bright primary stroke (depth write).
        if !frame_outline_after_terrain && !outline_primary.is_empty() {
            if frame_outline_high_contrast {
                self.renderer.draw_lines(
                    &outline_secondary, &native_mvp, &native_fog_color, &native_fog_range,
                    framebuffer_size[0] as f32, framebuffer_size[1] as f32,
                    1.0 - 1.0 / 4096.0, true, true, false, true,
                )?;
            }
            self.renderer.draw_lines(
                &outline_primary, &native_mvp, &native_fog_color, &native_fog_range,
                framebuffer_size[0] as f32, framebuffer_size[1] as f32,
                1.0 - 1.0 / 4096.0, true, true, true, true,
            )?;
        }
        self.renderer.draw_lines(
            &frame_debug_lines, &native_mvp, &native_fog_color, &native_fog_range,
            framebuffer_size[0] as f32, framebuffer_size[1] as f32,
            1.0, false, true, false, true,
        )?;
        self.renderer.draw_lines(
            &frame_debug_lines_on_top, &native_mvp, &native_fog_color, &native_fog_range,
            framebuffer_size[0] as f32, framebuffer_size[1] as f32,
            1.0, false, false, false, true,
        )?;
        self.draw_sections(generation, &native_mvp, &frame_camera, &native_fog_color, &native_fog_range, frame_section_distance, chunk_fade_ms, false, true)?;
        // Translucent-layer particles are intentionally late: they write depth after glass/water.
        super::gles2_native::copy_entity_vertices_filtered_into(
            &frame_entities, frame_dynamic_lights, &mut self.entity_scratch, &[15],
        )?;
        self.renderer.draw_entity_batch(
            &self.entity_scratch, &native_mvp, &relative_origin, &native_fog_color, &native_fog_range, frame_glint_alpha, frame_glint_ticks, false, false, false, false, false,
            false, frame_nether_lighting,
        )?;
        // LevelRenderer.executeClassicTransparency draws deferred outlines
        // after translucent terrain and translucent particles.
        if frame_outline_after_terrain && !outline_primary.is_empty() {
            if frame_outline_high_contrast {
                self.renderer.draw_lines(
                    &outline_secondary, &native_mvp, &native_fog_color, &native_fog_range,
                    framebuffer_size[0] as f32, framebuffer_size[1] as f32,
                    1.0 - 1.0 / 4096.0, true, true, false, true,
                )?;
            }
            self.renderer.draw_lines(
                &outline_primary, &native_mvp, &native_fog_color, &native_fog_range,
                framebuffer_size[0] as f32, framebuffer_size[1] as f32,
                1.0 - 1.0 / 4096.0, true, true, true, true,
            )?;
        }
        // Translucent breaking quads are deliberately after translucent terrain,
        // translucent particles and deferred outlines, immediately before clouds/weather.
        if has_translucent_crumbling {
            super::gles2_native::copy_entity_vertices_filtered_into(
                &frame_entities, &[], &mut self.entity_scratch, &[12],
            )?;
            self.renderer.draw_crumbling_batch(
                &self.entity_scratch, &native_mvp, &relative_origin, &native_fog_color,
                &native_fog_range, &frame_crumbling_sprite_size, true,
            )?;
        }
        // gfx.rs::executeClassicTransparency: clouds follow translucent terrain,
        // translucent particles and deferred outlines, then rain/snow follows clouds.
        if let Some((uniform, white_uv)) = cloud_draw {
            let cloud_fog_end = frame_fog_data.as_ref().map_or(2048.0, |fog| fog.cloud_end);
            self.cloud_vbo.draw_if_ready(self.context_generation, || {
                self.renderer.draw_clouds(
                    &native_mvp, &uniform.offset, &uniform.colors, &white_uv, cloud_fog_end,
                )
            })?;
        }
        if !self.weather_scratch.is_empty() {
            self.renderer.draw_weather(&native_mvp, &native_fog_color, &native_fog_range)?;
        }
        // LevelRenderer renders the vanilla world border after weather and
        // immediately before the see-through text layer.
        if let Some(border) = frame_border.as_ref() {
            if !border.sides.is_empty() {
                self.renderer.draw_border(
                    &native_mvp, border.color, border.model_offset,
                    border.texture_offset, &border.sides,
                )?;
            }
        }
        // Match LevelRenderer.executeSeeThrough: name tags/text are drawn over
        // the completed world with depth testing forced to ALWAYS and no writes.
        super::gles2_native::copy_entity_vertices_into(
            &frame_see_through, frame_dynamic_lights, &mut self.entity_scratch,
        )?;
        self.renderer.draw_entity_batch(
            &self.entity_scratch, &native_mvp, &relative_origin, &native_fog_color, &native_fog_range, frame_glint_alpha, frame_glint_ticks, false, true, false, false, false,
            false, frame_nether_lighting,
        )?;
        // GameRenderer.render3dHud: the hand is camera-relative, uses its own
        // hudFov projection with bob, clears reversed-Z depth to zero, and has
        // no world fog. Its original vertex light/glint data is already baked.
        if !frame_hand.is_empty() {
            super::gles2_native::copy_entity_vertices_into(
                &frame_hand, &[], &mut self.entity_scratch,
            )?;
            self.renderer.clear_depth_for_hand()?;
            self.renderer.draw_entity_batch(
                &self.entity_scratch, &hand_mvp, &relative_origin, &[0.0; 4], &[0.0; 4],
                frame_glint_alpha, frame_glint_ticks, false, false, false, false, false,
                false, frame_nether_lighting,
            )?;
        }
        // Horizon's glowing-entity silhouette/Sobel/blur/composite follows the
        // first-person hand and precedes the depth-cleared debug crosshair pass.
        if !self.glowing_scratch.is_empty() {
            self.renderer.draw_entity_outline(&native_mvp)?;
        }
        // gfx.rs Screen effects: preserve clip-space positions and sample the
        // same HudAtlas after the hand, before the debug crosshair and HUD.
        self.renderer.draw_screen_quads(&frame_screen_quads, framebuffer_size)?;
        // gfx.rs opens a separate depth-cleared, depth-disabled pass for the
        // debug crosshair after the hand/screen effects and before the HUD.
        self.renderer.draw_lines(
            &frame_debug_crosshair, &crosshair_mvp, &[0.0; 4], &native_fog_range,
            framebuffer_size[0] as f32, framebuffer_size[1] as f32,
            1.0, false, false, false, false,
        )?;
        self.draw_hud(generation, &frame_hud, framebuffer_size)?;
        self.present(generation)?;
        // Keep the exact decoded player-eye snapshot paired with the last frame
        // actually presented. Upstream camera overlays are already baked into
        // HUD field 35; shader-pack uniforms remain rejected by the active-pack gate.
        self.player_camera = Some(frame_player_camera);
        Ok(())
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

    /// Collect and upload the visible terrain animation layers as one transaction.
    /// Any failed layer aborts the whole tracker batch; successful earlier uploads
    /// remain in the CPU recovery cache and are safely resent on the next frame.
    fn update_sprite_animations(&mut self, tick: u64) -> Result<(), String> {
        let active_layers = self.active_animated_layers();
        let collect = {
            let assets = self.cached_assets.as_ref()
                .ok_or_else(|| "GLES2 sprite animation definitions are unavailable".to_owned())?;
            self.sprite_animation_tracker.collect_updates(
                &assets.sprite_animations,
                tick,
                &active_layers,
                &mut self.sprite_animation_updates,
            )
        };
        if let Err(error) = collect {
            self.sprite_animation_tracker.abort_updates();
            return Err(error.to_owned());
        }

        // Move the reusable batch out so Runtime::update_atlas_layer can retain
        // its full checked &mut self path without aliasing the staging borrow.
        let mut updates = std::mem::take(&mut self.sprite_animation_updates);
        let generation = self.window_generation.active();
        for update in &updates {
            if let Err(error) = self.update_atlas_layer(generation, update.layer, &update.pixels) {
                self.sprite_animation_tracker.abort_updates();
                self.sprite_animation_updates = updates;
                return Err(error);
            }
        }
        self.sprite_animation_tracker.commit_updates();
        // Keep the outer Vec allocation for reuse, but release per-layer pixel
        // buffers after upload; CachedAssets.animated_layers is the recovery copy.
        updates.clear();
        self.sprite_animation_updates = updates;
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
    use horizon_client_render::frame::PackInputs;
    use std::collections::{HashMap, HashSet};

    #[test]
    fn shader_pack_inputs_fail_closed_before_frame_clear() {
        assert!(
            !super::shader_pack_inputs_unsupported(&PackInputs::default()),
            "default PackInputs represents no selected shader pack",
        );

        let active_unknown_biome = PackInputs {
            biome: -1,
            biome_known: false,
            ..PackInputs::default()
        };
        assert!(
            super::shader_pack_inputs_unsupported(&active_unknown_biome),
            "an active pack with an unavailable biome must be rejected",
        );

        let active_known_zero_biome = PackInputs {
            biome: 0,
            biome_known: true,
            ..PackInputs::default()
        };
        assert!(
            super::shader_pack_inputs_unsupported(&active_known_zero_biome),
            "a known biome with registry ID zero must still reject an active pack",
        );

        let active_pack_with_mod_params = PackInputs {
            biome: -1,
            mod_params: [[1.0, 2.0, 3.0, 4.0]; 8],
            ..PackInputs::default()
        };
        assert!(
            super::shader_pack_inputs_unsupported(&active_pack_with_mod_params),
            "mod shader parameters from an active pack must remain behind the same guard",
        );
    }

    #[test]
    fn frame_sequence_is_monotonic_and_never_wraps() {
        assert_eq!(super::next_frame_sequence(0).unwrap(), 1);
        assert_eq!(super::next_frame_sequence(u64::MAX - 1).unwrap(), u64::MAX);
        assert!(super::next_frame_sequence(u64::MAX).is_err());
    }

    #[test]
    fn only_columns_with_every_dimension_section_are_complete() {
        let mut columns = HashMap::<(i32, i32), HashSet<i32>>::new();
        columns.insert((4, 8), [0, 1, 2].into_iter().collect());
        columns.insert((5, 8), [0, 1].into_iter().collect());
        columns.insert((6, 8), [0, 1, 2, 3].into_iter().collect());
        assert_eq!(
            Runtime::complete_detail_columns_for(&columns, 3),
            vec![(4, 8)],
        );
    }

    #[test]
    fn complete_column_order_is_deterministic() {
        let mut columns = HashMap::<(i32, i32), HashSet<i32>>::new();
        columns.insert((9, -2), [0, 1].into_iter().collect());
        columns.insert((-3, 7), [0, 1].into_iter().collect());
        assert_eq!(
            Runtime::complete_detail_columns_for(&columns, 2),
            vec![(-3, 7), (9, -2)],
        );
    }
}


impl horizon_render_api::NativeTerrainStreamBackend<horizon_client::mesher::SectionMesh> for Runtime {
    fn window_generation(&self) -> WindowGeneration {
        Runtime::window_generation(self)
    }

    fn upload_native_section(
        &mut self,
        generation: WindowGeneration,
        key: horizon_render_api::SectionKey,
        mesh: &horizon_client::mesher::SectionMesh,
        eye_in_section: [f32; 3],
    ) -> Result<(), horizon_render_api::RenderBackendError> {
        self.upload_horizon_section(generation, [key.0, key.1, key.2], mesh, eye_in_section)
            .map_err(|error| horizon_render_api::RenderBackendError::new(error))
    }

    fn evict_native_columns(
        &mut self,
        generation: WindowGeneration,
        columns: &[(i32, i32)],
    ) -> Result<(), horizon_render_api::RenderBackendError> {
        self.ensure_window_generation(generation)
            .and_then(|_| self.ensure_surface_attached())
            .and_then(|_| {
                for &(x, z) in columns {
                    self.remove_column(generation, x, z)?;
                }
                Ok(())
            })
            .map_err(horizon_render_api::RenderBackendError::new)
    }

    fn update_native_occlusion(
        &mut self,
        generation: WindowGeneration,
        camera: [f64; 3],
        distance: f32,
    ) -> Result<(), horizon_render_api::RenderBackendError> {
        self.update_occlusion(generation, camera, distance)
            .map_err(horizon_render_api::RenderBackendError::new)
    }

    fn set_native_world_layout(
        &mut self,
        generation: WindowGeneration,
        min_y: i32,
        sections: u32,
    ) -> Result<(), horizon_render_api::RenderBackendError> {
        self.set_world_layout(generation, min_y, sections)
            .map_err(horizon_render_api::RenderBackendError::new)
    }

    fn native_lod_detail_revision(&self) -> u64 {
        self.detail_revision
    }

    fn native_lod_detail_columns(&self) -> Vec<(i32, i32)> {
        self.complete_detail_columns()
    }
}

impl horizon_render_api::NativeLodStreamBackend<horizon_client::mesher::SectionMesh> for Runtime {
    fn supports_cutout_columns(&self) -> bool { true }

    fn set_native_cutout_columns(
        &mut self,
        generation: WindowGeneration,
        columns: Option<Vec<(i32, i32)>>,
    ) -> Result<(), horizon_render_api::RenderBackendError> {
        self.ensure_window_generation(generation)
            .and_then(|_| self.ensure_surface_attached())
            .map_err(horizon_render_api::RenderBackendError::new)?;
        if let Some(columns) = columns {
            self.pending_lod_cutout = Some(Some(columns.into_iter().collect()));
        }
        Ok(())
    }

    fn upload_native_lod(
        &mut self,
        generation: WindowGeneration,
        expected_detail_revision: u64,
        key: (i32, i32, i32),
        mesh: &horizon_client::mesher::SectionMesh,
    ) -> Result<(), horizon_render_api::RenderBackendError> {
        self.upload_lod_mesh(generation, expected_detail_revision, [key.0, key.1, key.2], mesh)
            .map_err(horizon_render_api::RenderBackendError::new)
    }

    fn queue_native_lod(
        &mut self,
        generation: WindowGeneration,
        expected_detail_revision: u64,
        key: (i32, i32, i32),
        mesh: horizon_client::mesher::SectionMesh,
    ) -> Result<(), (horizon_render_api::RenderBackendError, horizon_client::mesher::SectionMesh)> {
        self.queue_lod_mesh(generation, expected_detail_revision, [key.0, key.1, key.2], mesh)
            .map_err(|(error, mesh)| (horizon_render_api::RenderBackendError::new(error), mesh))
    }

    fn queue_native_lod_removal(
        &mut self,
        generation: WindowGeneration,
        key: (i32, i32, i32),
    ) -> Result<(), horizon_render_api::RenderBackendError> {
        self.queue_lod_removal(generation, [key.0, key.1, key.2])
            .map_err(horizon_render_api::RenderBackendError::new)
    }

    fn upload_queued_native_lods(
        &mut self,
        generation: WindowGeneration,
        budget: std::time::Duration,
    ) -> Result<(), horizon_render_api::RenderBackendError> {
        self.upload_queued_lods(generation, budget)
            .map(|_| ())
            .map_err(horizon_render_api::RenderBackendError::new)
    }

    fn remove_native_lod(
        &mut self,
        generation: WindowGeneration,
        key: (i32, i32, i32),
    ) -> Result<(), horizon_render_api::RenderBackendError> {
        self.remove_lod(generation, [key.0, key.1, key.2])
            .map_err(horizon_render_api::RenderBackendError::new)
    }

    fn clear_native_lods(
        &mut self,
        generation: WindowGeneration,
    ) -> Result<(), horizon_render_api::RenderBackendError> {
        self.clear_lods(generation).map_err(horizon_render_api::RenderBackendError::new)
    }
}

include!("gles2_game_runtime_adapter.rs");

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

#[cfg(test)]
mod gles2_lod_queue_memory_tests {
    use super::{lod_queue_operations_within_budget, lod_queue_peak_within_budget,
        lod_queue_peak_with_largest_pending,
        lod_queue_retry_pending_bytes, MAX_PENDING_LOD_BYTES, MAX_PENDING_LOD_OPERATIONS};

    #[test]
    fn queued_plus_in_flight_lod_bytes_accept_under_exact_and_reject_over() {
        assert!(lod_queue_peak_within_budget(MAX_PENDING_LOD_BYTES - 1, 1));
        assert!(lod_queue_peak_within_budget(MAX_PENDING_LOD_BYTES, 0));
        assert!(!lod_queue_peak_within_budget(MAX_PENDING_LOD_BYTES, 1));
        // Replacing a queued key counts old and incoming meshes until coalescing commits.
        assert!(lod_queue_peak_within_budget(4 * 1024 * 1024, 4 * 1024 * 1024));
        assert!(!lod_queue_peak_within_budget(8 * 1024 * 1024, 1));
    }

    #[test]
    fn queued_lod_reserves_largest_pending_staging_copy() {
        assert!(lod_queue_peak_with_largest_pending(7 * 1024 * 1024, 1 * 1024 * 1024, 0));
        assert!(lod_queue_peak_with_largest_pending(6 * 1024 * 1024, 1 * 1024 * 1024, 1 * 1024 * 1024));
        assert!(!lod_queue_peak_with_largest_pending(7 * 1024 * 1024 + 1, 1 * 1024 * 1024, 0));
        assert!(!lod_queue_peak_with_largest_pending(0, usize::MAX, 1));
    }

    #[test]
    fn queued_plus_in_flight_lod_operations_accept_under_exact_and_reject_over() {
        assert!(lod_queue_operations_within_budget(MAX_PENDING_LOD_OPERATIONS - 1, 1));
        assert!(lod_queue_operations_within_budget(MAX_PENDING_LOD_OPERATIONS, 0));
        assert!(!lod_queue_operations_within_budget(MAX_PENDING_LOD_OPERATIONS, 1));
    }

    #[test]
    fn failed_lod_upload_restores_queued_bytes_once_after_dropping_staging() {
        let queued_before_pop = 7 * 1024 * 1024;
        let operation = 1 * 1024 * 1024;
        let pending_after_pop = queued_before_pop - operation;
        let in_flight_source_and_staging = operation * 2;
        assert!(lod_queue_peak_within_budget(pending_after_pop, in_flight_source_and_staging));
        assert_eq!(lod_queue_retry_pending_bytes(pending_after_pop, operation), Some(queued_before_pop));
        assert!(lod_queue_peak_within_budget(queued_before_pop, 0));
    }
}

