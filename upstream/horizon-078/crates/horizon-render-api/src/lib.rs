//! Backend-neutral lifecycle and frame submission contract.
#![forbid(unsafe_code)]

use std::fmt;

/// The implementation selected by the platform renderer factory.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum BackendKind {
    Wgpu,
    NativeGles2,
}

/// Stable, backend-neutral information safe to expose to game/UI code.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct BackendInfo {
    pub kind: BackendKind,
    pub name: String,
    pub backend_name: String,
    pub integrated_gpu: bool,
    pub is_gles: bool,
    pub is_vulkan: bool,
    pub suspended: bool,
}

/// Error returned across the backend boundary; implementation-specific errors
/// are converted at the adapter edge and never expose GPU handles.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct RenderBackendError {
    message: String,
}

impl RenderBackendError {
    pub fn new(message: impl Into<String>) -> Self {
        Self { message: message.into() }
    }

    pub fn message(&self) -> &str {
        &self.message
    }
}

impl fmt::Display for RenderBackendError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(&self.message)
    }
}

impl std::error::Error for RenderBackendError {}

/// Monotonic identity for one native-window lifetime. A detach/reattach must
/// advance this value so delayed CPU work cannot target a replacement surface.
#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord, Hash)]
pub struct WindowGeneration(u64);

impl WindowGeneration {
    pub const INITIAL: Self = Self(1);

    pub const fn new(value: u64) -> Option<Self> {
        if value == 0 { None } else { Some(Self(value)) }
    }

    pub const fn get(self) -> u64 {
        self.0
    }

    pub const fn is_current(self, active: Self) -> bool {
        self.0 == active.0
    }
}

/// Tracks the active native-window lifetime without allowing generation rollback.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct WindowGenerationClock {
    active: WindowGeneration,
}

impl Default for WindowGenerationClock {
    fn default() -> Self {
        Self { active: WindowGeneration::INITIAL }
    }
}

impl WindowGenerationClock {
    pub const fn active(&self) -> WindowGeneration {
        self.active
    }

    /// Advance only to a strictly newer non-zero generation.
    pub fn advance(&mut self, next: WindowGeneration) -> bool {
        if next <= self.active {
            return false;
        }
        self.active = next;
        true
    }

    /// Accept work only when it was prepared for the currently attached window.
    pub const fn accepts(&self, generation: WindowGeneration) -> bool {
        generation.is_current(self.active)
    }
}

/// Backend-neutral status used by game logic and diagnostics. Durations are
/// represented in nanoseconds so this API does not expose GPU or window types.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct RendererMetrics {
    pub width: u32,
    pub height: u32,
    pub suspended: bool,
    /// `None` when a native backend cannot report visibility counts honestly.
    pub drawn_sections: Option<usize>,
    pub screenshot_pending: bool,
    pub last_wait_ns: u64,
    pub last_encode_ns: u64,
    pub pending_gpu_time_samples: usize,
    pub integrated_gpu: bool,
}

/// Object-safe frame and window lifecycle contract.
///
/// The frame type is a type parameter rather than a dependency: this crate can
/// be compiled and audited without importing Horizon's renderer or wgpu.
pub trait RenderBackend<Frame> {
    /// Identity of the EGL/window lifetime currently owned by this renderer.
    /// WGPU has no asynchronous native uploads and uses the initial generation.
    fn window_generation(&self) -> WindowGeneration {
        WindowGeneration::INITIAL
    }
    fn render_frame(&mut self, frame: &Frame) -> Result<bool, RenderBackendError>;
    fn resize(&mut self, width: u32, height: u32);
    fn suspend_surface(&mut self);
    fn recreate_surface(&mut self) -> Result<(), RenderBackendError>;
    fn release_surface(&mut self);
    /// Queue a backend-neutral screenshot request; false means one is already pending.
    /// Queue a screenshot when supported; native backends without readback return false.
    fn request_screenshot(
        &mut self,
        _path: std::path::PathBuf,
        _size: Option<[u32; 2]>,
        _scaled: bool,
    ) -> bool {
        false
    }
    /// Consume a completed screenshot result, if this backend supports capture.
    fn take_screenshot_result(&mut self) -> Option<Result<[u32; 2], String>> {
        None
    }
    /// Consume one detailed GPU timing sample; unsupported backends report None.
    fn take_latest_gpu_time(&mut self) -> Option<f32> {
        None
    }
    /// Consume all detailed GPU timing samples; unsupported backends report an empty list.
    fn take_gpu_times(&mut self) -> Vec<f32> {
        Vec::new()
    }
    /// Apply the backend's explicit far-terrain limit; the neutral default is uncapped.
    fn lod_distance_capped(&self, distance: u32) -> u32 {
        distance
    }
    /// Human-readable adapter identity; native implementations may return an empty string.
    fn adapter_name(&self) -> &str {
        ""
    }
    /// Stable backend label for diagnostics.
    fn backend_name(&self) -> String {
        String::new()
    }
    fn is_gl_backend(&self) -> bool {
        false
    }
    fn is_vulkan_backend(&self) -> bool {
        false
    }
    fn is_suspended(&self) -> bool {
        false
    }
    fn wait_idle(&self) {}
    fn restore_after_renderer_handoff(&mut self) {}
    fn sprite_layout_matches(&self, layers: u32) -> bool;
    fn backend_info(&self) -> BackendInfo;
    fn metrics(&self) -> RendererMetrics;
}

/// Stable section identity shared by the game streaming queue and render backends.
pub type SectionKey = (i32, i32, i32);

/// Terrain residency operations used by the streamed-world game loop.
///
/// The mesh is a backend-neutral CPU value supplied by the caller. Implementors
/// may upload it immediately or retain/convert it, but must preserve replacement
/// semantics for an already resident section. Column removals are slices so the
/// contract remains object-safe and does not expose a backend iterator type.
pub trait TerrainStreamBackend<Mesh> {
    fn upload_section(&mut self, key: SectionKey, mesh: &Mesh);
    fn evict_columns(&mut self, columns: &[(i32, i32)]);
    fn section_lod_revision(&self) -> u64;
    fn update_occlusion(&mut self, camera: [f64; 3], distance: f32);
}

/// Describes a family of frame values whose lifetime is chosen by the caller.
pub trait FrameFamily {
    type Frame<'frame>;
}

/// Complete renderer boundary consumed by the streamed game loop.
///
/// The frame family keeps borrowed frame lifetimes generic while allowing one
/// object-safe backend handle for every frame lifetime. The two component
/// contracts remain separately testable.
pub trait GameRenderBackend<Frames: FrameFamily, Mesh>:
    for<'frame> RenderBackend<Frames::Frame<'frame>> + TerrainStreamBackend<Mesh> + LodStreamBackend<Mesh> + LodStreamBackend<Mesh> + LodStreamBackend<Mesh> + LodStreamBackend<Mesh>
{
}

impl<T, Frames, Mesh> GameRenderBackend<Frames, Mesh> for T
where
    Frames: FrameFamily,
    T: for<'frame> RenderBackend<Frames::Frame<'frame>> + TerrainStreamBackend<Mesh> + LodStreamBackend<Mesh> + LodStreamBackend<Mesh> + LodStreamBackend<Mesh> + LodStreamBackend<Mesh>,
{
}

/// Object-safe handle for one frame family and mesh pairing.
pub type GameBackendHandle<'a, Frames, Mesh> = dyn GameRenderBackend<Frames, Mesh> + 'a;

/// Event-thread-owned complete backend contract for native renderers.
///
/// This is intentionally separate from GameRenderBackend: native implementations
/// may own EGL/GL state and therefore must not inherit WGPU's convenience stream
/// traits or any Send/Sync requirement. Frame values remain borrowed from Game.
pub trait NativeGameRenderBackend<Frames: FrameFamily, Mesh>:
    for<'frame> RenderBackend<Frames::Frame<'frame>>
    + NativeTerrainStreamBackend<Mesh>
    + NativeLodStreamBackend<Mesh>
{
}

impl<T, Frames, Mesh> NativeGameRenderBackend<Frames, Mesh> for T
where
    Frames: FrameFamily,
    T: for<'frame> RenderBackend<Frames::Frame<'frame>>
        + NativeTerrainStreamBackend<Mesh>
        + NativeLodStreamBackend<Mesh>,
{
}

/// Object-safe native backend handle. Its lifetime is the owning event thread's
/// Game lifetime; the handle deliberately has no Send/Sync bound.
pub type NativeGameBackendHandle<'a, Frames, Mesh> =
    dyn NativeGameRenderBackend<Frames, Mesh> + 'a;





/// Native terrain upload operations whose context and failures are explicit.
///
/// Unlike the WGPU convenience trait, this contract requires the exact EGL
/// window generation and observer-relative visibility input. It deliberately
/// has no Send/Sync bounds: implementations may own thread-affine EGL state.
pub trait NativeTerrainStreamBackend<Mesh> {
    /// Current native-window lifetime used to reject stale queued work.
    fn window_generation(&self) -> WindowGeneration;

    fn upload_native_section(
        &mut self,
        generation: WindowGeneration,
        key: SectionKey,
        mesh: &Mesh,
        eye_in_section: [f32; 3],
    ) -> Result<(), RenderBackendError>;

    fn evict_native_columns(
        &mut self,
        generation: WindowGeneration,
        columns: &[(i32, i32)],
    ) -> Result<(), RenderBackendError>;

    /// Update optional camera-driven occlusion; GLES2 defaults to no-op until
    /// its full occlusion worker is migrated.
    fn update_native_occlusion(
        &mut self,
        _generation: WindowGeneration,
        _camera: [f64; 3],
        _distance: f32,
    ) -> Result<(), RenderBackendError> {
        Ok(())
    }

    /// Supply the active dimension's vertical section layout. LOD coverage is
    /// valid only when every Y section in this layout has a resident mesh.
    fn set_native_world_layout(
        &mut self,
        generation: WindowGeneration,
        min_y: i32,
        sections: u32,
    ) -> Result<(), RenderBackendError>;

    /// Changes when the active vertical layout or complete-column coverage changes.
    fn native_lod_detail_revision(&self) -> u64;

    /// Complete columns, in deterministic order, for the active layout.
    fn native_lod_detail_columns(&self) -> Vec<(i32, i32)>;
}

/// Native far-terrain operations preserve window ownership and surface errors.
pub trait NativeLodStreamBackend<Mesh> {
    /// Whether this backend preserves the WGPU cutout-column residency policy.
    /// Native GLES2 currently returns false until that policy is migrated.
    fn supports_cutout_columns(&self) -> bool { false }

    /// Update the set of full-detail columns that far meshes must leave uncovered.
    /// The default refuses non-empty cutout data instead of silently dropping it.
    fn set_native_cutout_columns(
        &mut self,
        _generation: WindowGeneration,
        columns: Option<Vec<(i32, i32)>>,
    ) -> Result<(), RenderBackendError> {
        if columns.is_some() && !self.supports_cutout_columns() {
            return Err(RenderBackendError::new(
                "Native LOD backend does not support cutout-column residency",
            ));
        }
        Ok(())
    }

    fn upload_native_lod(
        &mut self,
        generation: WindowGeneration,
        expected_detail_revision: u64,
        key: (i32, i32, i32),
        mesh: &Mesh,
    ) -> Result<(), RenderBackendError>;

    fn queue_native_lod(
        &mut self,
        generation: WindowGeneration,
        expected_detail_revision: u64,
        key: (i32, i32, i32),
        mesh: Mesh,
    ) -> Result<(), (RenderBackendError, Mesh)>;

    fn queue_native_lod_removal(
        &mut self,
        generation: WindowGeneration,
        key: (i32, i32, i32),
    ) -> Result<(), RenderBackendError>;

    fn upload_queued_native_lods(
        &mut self,
        generation: WindowGeneration,
        budget: std::time::Duration,
    ) -> Result<(), RenderBackendError>;

    fn remove_native_lod(
        &mut self,
        generation: WindowGeneration,
        key: (i32, i32, i32),
    ) -> Result<(), RenderBackendError>;

    fn clear_native_lods(
        &mut self,
        generation: WindowGeneration,
    ) -> Result<(), RenderBackendError>;
}

/// Far-terrain residency and incremental upload operations.
pub use horizon_render_types::LodTileKey;

pub trait LodStreamBackend<Mesh> {
    fn clear_lods(&mut self);
    fn queue_lods(
        &mut self,
        meshes: Vec<(horizon_render_types::LodTileKey, Mesh)>,
        removed: Vec<horizon_render_types::LodTileKey>,
        cutout: Option<Vec<(i32, i32)>>,
    );
    fn upload_lods(&mut self, budget: std::time::Duration);
    fn lod_detail_columns(&self) -> Vec<(i32, i32)>;
}

#[cfg(test)]
mod tests {
    struct BorrowedFrame<'a>(&'a [u8]);

    struct BorrowedFrameFamily;

    impl super::FrameFamily for BorrowedFrameFamily {
        type Frame<'frame> = BorrowedFrame<'frame>;
    }

    #[allow(dead_code)]
    fn game_backend_is_usable_as_a_lifetime_generic_trait_object(
        _backend: &mut super::GameBackendHandle<'_, BorrowedFrameFamily, Vec<u8>>,
    ) {
    }

    #[allow(dead_code)]
    fn game_backend_handle_can_be_owned_by_game(
        _backend: Box<super::GameBackendHandle<'static, BorrowedFrameFamily, Vec<u8>>>,
    ) {
    }

    #[allow(dead_code)]
    fn game_backend_object_dispatches_borrowed_frames_and_terrain(
        backend: &mut super::GameBackendHandle<'_, BorrowedFrameFamily, Vec<u8>>,
        frame: &BorrowedFrame<'_>,
        mesh: &Vec<u8>,
    ) {
        let _ = super::RenderBackend::render_frame(backend, frame);
        let _ = super::RenderBackend::window_generation(backend);
        let _ = super::RenderBackend::request_screenshot(
            backend, std::path::PathBuf::new(), None, false,
        );
        let _ = super::RenderBackend::take_screenshot_result(backend);
        let _ = super::RenderBackend::take_latest_gpu_time(backend);
        let _ = super::RenderBackend::take_gpu_times(backend);
        let _ = super::RenderBackend::lod_distance_capped(backend, 64);
        let _ = super::RenderBackend::adapter_name(backend);
        let _ = super::RenderBackend::backend_name(backend);
        let _ = super::RenderBackend::is_gl_backend(backend);
        let _ = super::RenderBackend::is_vulkan_backend(backend);
        let _ = super::RenderBackend::is_suspended(backend);
        super::RenderBackend::wait_idle(backend);
        super::RenderBackend::restore_after_renderer_handoff(backend);
        super::TerrainStreamBackend::upload_section(backend, (0, 0, 0), mesh);
        super::TerrainStreamBackend::evict_columns(backend, &[]);
        let _ = super::TerrainStreamBackend::section_lod_revision(backend);
        super::TerrainStreamBackend::update_occlusion(backend, [0.0; 3], 1.0);
        super::LodStreamBackend::clear_lods(backend);
        super::LodStreamBackend::queue_lods(backend, Vec::new(), Vec::new(), None);
        super::LodStreamBackend::upload_lods(backend, std::time::Duration::from_millis(1));
        let _ = super::LodStreamBackend::lod_detail_columns(backend);
        super::LodStreamBackend::clear_lods(backend);
        super::LodStreamBackend::queue_lods(backend, Vec::new(), Vec::new(), None);
        super::LodStreamBackend::upload_lods(backend, std::time::Duration::from_millis(1));
        let _ = super::LodStreamBackend::lod_detail_columns(backend);
        super::LodStreamBackend::clear_lods(backend);
        super::LodStreamBackend::queue_lods(backend, Vec::new(), Vec::new(), None);
        super::LodStreamBackend::upload_lods(backend, std::time::Duration::from_millis(1));
        let _ = super::LodStreamBackend::lod_detail_columns(backend);
        super::LodStreamBackend::clear_lods(backend);
        super::LodStreamBackend::queue_lods(backend, Vec::new(), Vec::new(), None);
        super::LodStreamBackend::upload_lods(backend, std::time::Duration::from_millis(1));
        let _ = super::LodStreamBackend::lod_detail_columns(backend);
    }


    use super::{BackendInfo, BackendKind, RenderBackendError};

    struct BorrowedNativeFrame<'a>(&'a [u8]);
    struct BorrowedNativeFrameFamily;

    impl super::FrameFamily for BorrowedNativeFrameFamily {
        type Frame<'frame> = BorrowedNativeFrame<'frame>;
    }

    #[allow(dead_code)]
    fn native_game_backend_is_object_safe_without_send_bounds(
        _backend: &mut super::NativeGameBackendHandle<
            '_, BorrowedNativeFrameFamily, Vec<u8>
        >,
    ) {
    }

    #[allow(dead_code)]
    fn native_game_backend_dispatches_every_stream_operation(
        backend: &mut super::NativeGameBackendHandle<
            '_, BorrowedNativeFrameFamily, Vec<u8>
        >,
        frame: &BorrowedNativeFrame<'_>,
        mesh: &Vec<u8>,
    ) {
        let _ = super::RenderBackend::render_frame(backend, frame);
        super::RenderBackend::resize(backend, 1, 1);
        super::RenderBackend::suspend_surface(backend);
        let _ = super::RenderBackend::recreate_surface(backend);
        super::RenderBackend::release_surface(backend);
        let _ = super::RenderBackend::backend_info(backend);
        let generation = super::WindowGeneration::INITIAL;
        let _ = super::NativeTerrainStreamBackend::upload_native_section(
            backend, generation, (0, 0, 0), mesh, [0.0; 3],
        );
        let _ = super::NativeTerrainStreamBackend::evict_native_columns(
            backend, generation, &[],
        );
        let _ = super::NativeTerrainStreamBackend::update_native_occlusion(
            backend, generation, [0.0; 3], 128.0,
        );
        let _ = super::NativeTerrainStreamBackend::set_native_world_layout(
            backend, generation, -64, 24,
        );
        let revision = super::NativeTerrainStreamBackend::native_lod_detail_revision(backend);
        let _ = super::NativeTerrainStreamBackend::native_lod_detail_columns(backend);
        let _ = super::NativeLodStreamBackend::supports_cutout_columns(backend);
        let _ = super::NativeLodStreamBackend::set_native_cutout_columns(
            backend, generation, None,
        );
        let _ = super::NativeLodStreamBackend::upload_native_lod(
            backend, generation, revision, (0, 0, 0), mesh,
        );
        let _ = super::NativeLodStreamBackend::queue_native_lod(
            backend, generation, revision, (0, 0, 0), mesh.clone(),
        );
        let _ = super::NativeLodStreamBackend::queue_native_lod_removal(
            backend, generation, (0, 0, 0),
        );
        let _ = super::NativeLodStreamBackend::upload_queued_native_lods(
            backend, generation, std::time::Duration::from_millis(2),
        );
        let _ = super::NativeLodStreamBackend::remove_native_lod(
            backend, generation, (0, 0, 0),
        );
        let _ = super::NativeLodStreamBackend::clear_native_lods(backend, generation);
    }

    #[test]
    fn window_generation_rejects_stale_and_future_work() {
        use super::{WindowGeneration, WindowGenerationClock};

        let mut clock = WindowGenerationClock::default();
        let first = clock.active();
        assert_eq!(first.get(), 1);
        assert!(clock.accepts(first));

        let second = WindowGeneration::new(2).unwrap();
        assert!(clock.advance(second));
        assert!(!clock.accepts(first));
        assert!(clock.accepts(second));
        assert!(!clock.accepts(WindowGeneration::new(3).unwrap()));
    }

    #[test]
    fn window_generation_cannot_roll_back_or_be_zero() {
        use super::{WindowGeneration, WindowGenerationClock};

        assert!(WindowGeneration::new(0).is_none());
        let mut clock = WindowGenerationClock::default();
        let current = clock.active();
        assert!(!clock.advance(current));
        assert!(!clock.advance(WindowGeneration::INITIAL));
        assert_eq!(clock.active(), WindowGeneration::INITIAL);
    }

    #[test]
    fn backend_identity_is_explicit_and_gpu_handle_free() {
        let info = BackendInfo {
            kind: BackendKind::NativeGles2,
            name: "OpenGL ES 2.0".to_owned(),
            backend_name: "EGL/GLES2".to_owned(),
            integrated_gpu: true,
            is_gles: true,
            is_vulkan: false,
            suspended: false,
        };
        assert_eq!(info.kind, BackendKind::NativeGles2);
        assert_eq!(info.name, "OpenGL ES 2.0");
    }

    #[test]
    fn backend_errors_keep_a_stable_display_message() {
        let error = RenderBackendError::new("surface unavailable");
        assert_eq!(error.message(), "surface unavailable");
        assert_eq!(error.to_string(), "surface unavailable");
    }
}
