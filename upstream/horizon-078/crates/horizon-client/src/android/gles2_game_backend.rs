#[cfg(target_os = "android")]
struct Gles2GameBackend {
    runtime: super::gles2_egl::Runtime,
    window: std::sync::Arc<winit::window::Window>,
    last_size: [u32; 2],
    gamma: f32,
    fullbright: bool,
    improved_transparency: bool,
    hdr_enabled: bool,
    animated_textures: bool,
}

#[cfg(target_os = "android")]
impl Gles2GameBackend {
    pub(crate) fn new(
        runtime: super::gles2_egl::Runtime,
        window: std::sync::Arc<winit::window::Window>,
    ) -> Self {
        let size = window.inner_size();
        Self {
            runtime,
            window,
            last_size: [size.width.max(1), size.height.max(1)],
            gamma: 0.0,
            fullbright: false,
            improved_transparency: false,
            hdr_enabled: false,
            animated_textures: true,
        }
    }

    /// Install the block atlas and a placeholder lightmap before the first
    /// world frame. The frame path replaces the lightmap from its live Sky,
    /// gamma, darkness and vision inputs before clearing the framebuffer.
    pub(crate) fn initialize_world_assets(
        &mut self,
        pack: &PackResources,
    ) -> std::result::Result<(), horizon_render_api::RenderBackendError> {
        const INITIAL_LIGHTMAP: [u8; 16 * 16 * 4] = [0; 16 * 16 * 4];
        let sprite_size = i32::try_from(pack.render.sprite_size).map_err(|_| {
            horizon_render_api::RenderBackendError::new(
                "Native GLES2 sprite size exceeds the signed GL dimension range",
            )
        })?;
        let layers = usize::try_from(pack.render.texture_layers).map_err(|_| {
            horizon_render_api::RenderBackendError::new(
                "Native GLES2 sprite layer count exceeds usize",
            )
        })?;
        let generation = self.runtime.window_generation();
        self.runtime
            .initialize(
                generation,
                &pack.render.pixels,
                layers,
                sprite_size,
                &pack.render.animations,
                &pack.forcefield.2,
                pack.forcefield.0,
                pack.forcefield.1,
                &INITIAL_LIGHTMAP,
                16,
                16,
                32768.0,
            )
            .map_err(horizon_render_api::RenderBackendError::new)?;

        Ok(())
    }
}

#[cfg(target_os = "android")]
impl<'frame> horizon_render_api::RenderBackend<horizon_client_render::frame::Frame<'frame>>
    for Gles2GameBackend
{
    fn window_generation(&self) -> horizon_render_api::WindowGeneration {
        self.runtime.window_generation()
    }

    fn render_frame(
        &mut self,
        _frame: &horizon_client_render::frame::Frame<'_>,
    ) -> std::result::Result<bool, horizon_render_api::RenderBackendError> {
        Err(horizon_render_api::RenderBackendError::new(
            "Native GLES2 Game frames require the HUD atlas; submit through GameRendererBackend::render_game_frame",
        ))
    }

    fn resize(&mut self, width: u32, height: u32) {
        // EGL queries the live native-window size in begin_frame; the supplied
        // logical size is retained by Game's Frame/HUD data. Keep last_size
        // unchanged so display_changed can report the new physical dimensions.
        let _ = (width, height);
    }

    fn suspend_surface(&mut self) {
        let generation = self.runtime.window_generation();
        if let Err(error) = self.runtime.suspend(generation) {
            log::warn!("Native GLES2 Game surface suspend deferred: {error}");
        }
    }

    fn recreate_surface(&mut self) -> std::result::Result<(), horizon_render_api::RenderBackendError> {
        let generation = self.runtime.window_generation();
        self.runtime
            .resume(generation, &self.window)
            .map(|_| ())
            .map_err(horizon_render_api::RenderBackendError::new)
    }

    fn release_surface(&mut self) {
        self.suspend_surface();
    }

    fn adapter_name(&self) -> &str {
        "OpenGL ES 2"
    }

    fn backend_name(&self) -> String {
        "Native GLES2".to_owned()
    }

    fn is_gl_backend(&self) -> bool {
        true
    }

    fn is_suspended(&self) -> bool {
        self.runtime.is_suspended()
    }

    fn backend_info(&self) -> horizon_render_api::BackendInfo {
        horizon_render_api::BackendInfo {
            kind: horizon_render_api::BackendKind::NativeGles2,
            name: self.adapter_name().to_owned(),
            backend_name: self.backend_name(),
            integrated_gpu: true,
            is_gles: true,
            is_vulkan: false,
            suspended: self.is_suspended(),
        }
    }

    fn metrics(&self) -> horizon_render_api::RendererMetrics {
        let [width, height] = self.screen_size();
        horizon_render_api::RendererMetrics {
            width,
            height,
            suspended: self.is_suspended(),
            drawn_sections: None,
            screenshot_pending: false,
            last_wait_ns: 0,
            last_encode_ns: 0,
            pending_gpu_time_samples: 0,
            integrated_gpu: true,
        }
    }

    fn sprite_layout_matches(&self, layers: u32) -> bool {
        GameRendererBackend::matches_sprite_layout(self, layers)
    }
}

#[cfg(target_os = "android")]
impl horizon_render_api::NativeTerrainStreamBackend<horizon_client::mesher::SectionMesh>
    for Gles2GameBackend
{
    fn window_generation(&self) -> horizon_render_api::WindowGeneration {
        horizon_render_api::NativeTerrainStreamBackend::window_generation(&self.runtime)
    }

    fn upload_native_section(
        &mut self,
        generation: horizon_render_api::WindowGeneration,
        key: horizon_render_api::SectionKey,
        mesh: &horizon_client::mesher::SectionMesh,
        eye_in_section: [f32; 3],
    ) -> std::result::Result<(), horizon_render_api::RenderBackendError> {
        horizon_render_api::NativeTerrainStreamBackend::upload_native_section(
            &mut self.runtime,
            generation,
            key,
            mesh,
            eye_in_section,
        )
    }

    fn evict_native_columns(
        &mut self,
        generation: horizon_render_api::WindowGeneration,
        columns: &[(i32, i32)],
    ) -> std::result::Result<(), horizon_render_api::RenderBackendError> {
        horizon_render_api::NativeTerrainStreamBackend::evict_native_columns(
            &mut self.runtime,
            generation,
            columns,
        )
    }

    fn update_native_occlusion(
        &mut self,
        generation: horizon_render_api::WindowGeneration,
        camera: [f64; 3],
        distance: f32,
    ) -> std::result::Result<(), horizon_render_api::RenderBackendError> {
        horizon_render_api::NativeTerrainStreamBackend::update_native_occlusion(
            &mut self.runtime,
            generation,
            camera,
            distance,
        )
    }

    fn set_native_world_layout(
        &mut self,
        generation: horizon_render_api::WindowGeneration,
        min_y: i32,
        sections: u32,
    ) -> std::result::Result<(), horizon_render_api::RenderBackendError> {
        horizon_render_api::NativeTerrainStreamBackend::set_native_world_layout(
            &mut self.runtime,
            generation,
            min_y,
            sections,
        )
    }

    fn native_lod_detail_revision(&self) -> u64 {
        horizon_render_api::NativeTerrainStreamBackend::native_lod_detail_revision(
            &self.runtime,
        )
    }

    fn native_lod_detail_columns(&self) -> Vec<(i32, i32)> {
        horizon_render_api::NativeTerrainStreamBackend::native_lod_detail_columns(
            &self.runtime,
        )
    }
}

#[cfg(target_os = "android")]
impl horizon_render_api::NativeLodStreamBackend<horizon_client::mesher::SectionMesh>
    for Gles2GameBackend
{
    fn supports_cutout_columns(&self) -> bool {
        horizon_render_api::NativeLodStreamBackend::supports_cutout_columns(&self.runtime)
    }

    fn set_native_cutout_columns(
        &mut self,
        generation: horizon_render_api::WindowGeneration,
        columns: Option<Vec<(i32, i32)>>,
    ) -> std::result::Result<(), horizon_render_api::RenderBackendError> {
        horizon_render_api::NativeLodStreamBackend::set_native_cutout_columns(
            &mut self.runtime,
            generation,
            columns,
        )
    }

    fn upload_native_lod(
        &mut self,
        generation: horizon_render_api::WindowGeneration,
        expected_detail_revision: u64,
        key: (i32, i32, i32),
        mesh: &horizon_client::mesher::SectionMesh,
    ) -> std::result::Result<(), horizon_render_api::RenderBackendError> {
        horizon_render_api::NativeLodStreamBackend::upload_native_lod(
            &mut self.runtime,
            generation,
            expected_detail_revision,
            key,
            mesh,
        )
    }

    fn queue_native_lod(
        &mut self,
        generation: horizon_render_api::WindowGeneration,
        expected_detail_revision: u64,
        key: (i32, i32, i32),
        mesh: horizon_client::mesher::SectionMesh,
    ) -> std::result::Result<(), (horizon_render_api::RenderBackendError, horizon_client::mesher::SectionMesh)> {
        horizon_render_api::NativeLodStreamBackend::queue_native_lod(
            &mut self.runtime,
            generation,
            expected_detail_revision,
            key,
            mesh,
        )
    }

    fn queue_native_lod_removal(
        &mut self,
        generation: horizon_render_api::WindowGeneration,
        key: (i32, i32, i32),
    ) -> std::result::Result<(), horizon_render_api::RenderBackendError> {
        horizon_render_api::NativeLodStreamBackend::queue_native_lod_removal(
            &mut self.runtime,
            generation,
            key,
        )
    }

    fn upload_queued_native_lods(
        &mut self,
        generation: horizon_render_api::WindowGeneration,
        budget: std::time::Duration,
    ) -> std::result::Result<(), horizon_render_api::RenderBackendError> {
        horizon_render_api::NativeLodStreamBackend::upload_queued_native_lods(
            &mut self.runtime,
            generation,
            budget,
        )
    }

    fn remove_native_lod(
        &mut self,
        generation: horizon_render_api::WindowGeneration,
        key: (i32, i32, i32),
    ) -> std::result::Result<(), horizon_render_api::RenderBackendError> {
        horizon_render_api::NativeLodStreamBackend::remove_native_lod(
            &mut self.runtime,
            generation,
            key,
        )
    }

    fn clear_native_lods(
        &mut self,
        generation: horizon_render_api::WindowGeneration,
    ) -> std::result::Result<(), horizon_render_api::RenderBackendError> {
        horizon_render_api::NativeLodStreamBackend::clear_native_lods(
            &mut self.runtime,
            generation,
        )
    }
}

#[cfg(target_os = "android")]
impl GameRendererBackend for Gles2GameBackend {
    fn matches_sprite_layout(&self, _layers: u32) -> bool {
        // GLES2 atlas storage is rebuilt in place by initialize_world_assets;
        // unlike WGPU it has no precompiled pipeline specialization to replace.
        true
    }

    fn set_world_assets(
        &mut self,
        pack: &PackResources,
        _prepared: Option<horizon_client_render::gfx::PreparedTextures>,
    ) -> std::result::Result<(), horizon_render_api::RenderBackendError> {
        self.initialize_world_assets(pack)
    }

    fn configure_hud(&mut self, _atlas: &HudAtlas) {
        // The current atlas is supplied with each Game frame and converted into
        // a borrowed GLES2 HUD template on the EGL owner thread.
    }

    fn visible_block_entities(
        &self,
        fade_seconds: f32,
    ) -> Box<dyn Iterator<Item = &([i32; 3], u32)> + '_> {
        self.runtime.visible_block_entities(fade_seconds)
    }

    fn block_entity_revision(&self) -> u64 {
        self.runtime.block_entity_revision()
    }

    fn visit_block_entities(&self, visitor: &mut dyn FnMut(&[i32; 3], u32)) {
        self.runtime.visit_block_entities(visitor);
    }

    fn screen_size(&self) -> [u32; 2] {
        let size = self.window.inner_size();
        [size.width.max(1), size.height.max(1)]
    }

    fn diagnostics(&self) -> GameRendererDiagnostics {
        let info = horizon_render_api::RenderBackend::backend_info(self);
        let metrics = horizon_render_api::RenderBackend::metrics(self);
        GameRendererDiagnostics {
            gpu: Some(info.name),
            backend: Some(info.backend_name),
            size: Some([metrics.width, metrics.height]),
            drawn_sections: metrics.drawn_sections,
            suspended: Some(metrics.suspended),
            ..GameRendererDiagnostics::default()
        }
    }

    fn shader_packs_supported(&self) -> bool {
        false
    }

    fn recreate(
        &self,
        window: Arc<Window>,
        offscreen: bool,
        pack: &PackResources,
        gui: &UiResources,
        _api: horizon_client::graphics::GraphicsApi,
    ) -> Result<Box<dyn GameRendererBackend>> {
        if offscreen {
            return Err(std::io::Error::other("native GLES2 cannot recreate an offscreen renderer").into());
        }
        let runtime = super::gles2_egl::Runtime::new(&window)
            .map_err(std::io::Error::other)?;
        let mut renderer = Gles2GameBackend::new(runtime, window);
        GameRendererBackend::set_world_assets(&mut renderer, pack, None)?;
        GameRendererBackend::configure_hud(&mut renderer, &gui.atlas);
        Ok(Box::new(renderer))
    }


    fn set_flat_draws(&mut self, _on: bool) -> std::result::Result<(), horizon_render_api::RenderBackendError> {
        Err(horizon_render_api::RenderBackendError::new("Native GLES2 does not support section-draws"))
    }
    fn flat_draws(&self) -> std::result::Result<bool, horizon_render_api::RenderBackendError> {
        Err(horizon_render_api::RenderBackendError::new("Native GLES2 does not expose section-draws state"))
    }
    fn set_indirect_draws(&mut self, _on: bool) -> std::result::Result<(), horizon_render_api::RenderBackendError> {
        Err(horizon_render_api::RenderBackendError::new("Native GLES2 does not support section-indirect"))
    }
    fn indirect_draws(&self) -> std::result::Result<bool, horizon_render_api::RenderBackendError> {
        Err(horizon_render_api::RenderBackendError::new("Native GLES2 does not expose section-indirect state"))
    }
    fn set_late_sky(&mut self, _on: bool) -> std::result::Result<(), horizon_render_api::RenderBackendError> {
        Err(horizon_render_api::RenderBackendError::new("Native GLES2 does not support sky-order"))
    }
    fn set_settled_terrain(&mut self, _on: bool) -> std::result::Result<(), horizon_render_api::RenderBackendError> {
        Err(horizon_render_api::RenderBackendError::new("Native GLES2 does not support settled-terrain"))
    }
    fn set_static_cutout(&mut self, _on: bool) -> std::result::Result<(), horizon_render_api::RenderBackendError> {
        Err(horizon_render_api::RenderBackendError::new("Native GLES2 does not support static-cutout"))
    }
    fn set_opaque_terrain(&mut self, _on: bool) -> std::result::Result<(), horizon_render_api::RenderBackendError> {
        Err(horizon_render_api::RenderBackendError::new("Native GLES2 does not support terrain-passes"))
    }
    fn set_section_cull(&mut self, _on: bool) -> std::result::Result<(), horizon_render_api::RenderBackendError> {
        Err(horizon_render_api::RenderBackendError::new("Native GLES2 does not support section-cull"))
    }
    fn section_cull(&self) -> std::result::Result<bool, horizon_render_api::RenderBackendError> {
        Err(horizon_render_api::RenderBackendError::new("Native GLES2 does not expose section-cull state"))
    }
    fn set_section_sides(&mut self, _on: bool) -> std::result::Result<(), horizon_render_api::RenderBackendError> {
        Err(horizon_render_api::RenderBackendError::new("Native GLES2 does not support section-sides"))
    }
    fn section_sides(&self) -> std::result::Result<bool, horizon_render_api::RenderBackendError> {
        Err(horizon_render_api::RenderBackendError::new("Native GLES2 does not expose section-sides state"))
    }

    fn display_changed(&mut self) -> bool {
        let size = self.screen_size();
        if size == self.last_size {
            false
        } else {
            self.last_size = size;
            true
        }
    }

    fn wants_water_plane(&self) -> bool {
        false
    }

    fn set_pass_timing(&mut self, _on: bool) {
        // GLES2 reports CPU/present timings separately; it has no WGPU pass timer.
    }

    fn native_shadow(&self) -> bool {
        false
    }

    fn invalidate_menu_blur(&mut self) {
        // GLES2 does not keep a WGPU menu-blur texture cache.
    }

    fn has_cached_menu_blur(&self, _radius: f32) -> bool {
        false
    }

    fn set_detailed_gpu_timing(&mut self, _enabled: bool) {
        // GLES2 has no timestamp-query pool; CPU and presentation timing remain available.
    }

    fn clear_sections(
        &mut self,
        layout: horizon_client_render::chunk::ColumnLayout,
    ) -> std::result::Result<(), horizon_render_api::RenderBackendError> {
        let generation = self.runtime.window_generation();
        self.runtime
            .set_world_layout(generation, layout.min_y(), layout.sections() as u32)
            .map_err(horizon_render_api::RenderBackendError::new)?;
        self.runtime
            .clear_sections(generation)
            .map_err(horizon_render_api::RenderBackendError::new)
    }

    fn render_game_frame(
        &mut self,
        frame: &horizon_client_render::frame::Frame<'_>,
        hud: &HudBatch,
        atlas: &HudAtlas,
        gamma: f32,
        fullbright: bool,
        framebuffer_size: [u32; 2],
    ) -> std::result::Result<bool, horizon_render_api::RenderBackendError> {
        // The native baseline has no OIT target graph or HDR alpha-mark/resolve.
        // Reject these settings before sprite uploads, framebuffer clear or draw.
        if self.improved_transparency {
            return Err(horizon_render_api::RenderBackendError::new(
                "Native GLES2 does not support Improved Transparency (OIT); disable it before rendering",
            ));
        }
        if self.hdr_enabled {
            return Err(horizon_render_api::RenderBackendError::new(
                "Native GLES2 currently supports SDR only; disable HDR before rendering",
            ));
        }
        self.runtime
            .render_game_frame(
                frame,
                hud,
                atlas,
                gamma,
                fullbright,
                self.animated_textures,
                framebuffer_size,
            )
            .map_err(horizon_render_api::RenderBackendError::new)
    }

    fn apply_ui_settings(
        &mut self,
        settings: &horizon_client::settings::Settings,
        _hdr_marker: &std::path::Path,
    ) {
        self.gamma = settings.gamma;
        self.fullbright = settings.extras.fullbright;
        self.improved_transparency = settings.improved_transparency;
        self.hdr_enabled = settings.horizon.hdr;
        self.animated_textures = settings.horizon.animated_textures
            && !horizon_client::ui_theme::motion::game_animations_disabled();
    }

    fn upload_section(
        &mut self,
        key: horizon_render_api::SectionKey,
        mesh: &horizon_client::mesher::SectionMesh,
        eye_in_section: [f32; 3],
    ) -> std::result::Result<(), horizon_render_api::RenderBackendError> {
        let generation = self.runtime.window_generation();
        horizon_render_api::NativeTerrainStreamBackend::upload_native_section(
            &mut self.runtime,
            generation,
            key,
            mesh,
            eye_in_section,
        )
    }

    fn evict_columns(
        &mut self,
        columns: &[(i32, i32)],
    ) -> std::result::Result<(), horizon_render_api::RenderBackendError> {
        let generation = self.runtime.window_generation();
        horizon_render_api::NativeTerrainStreamBackend::evict_native_columns(
            &mut self.runtime,
            generation,
            columns,
        )
    }

    fn update_occlusion(
        &mut self,
        camera: [f64; 3],
        distance: f32,
    ) -> std::result::Result<(), horizon_render_api::RenderBackendError> {
        let generation = self.runtime.window_generation();
        horizon_render_api::NativeTerrainStreamBackend::update_native_occlusion(
            &mut self.runtime,
            generation,
            camera,
            distance,
        )
    }

    fn section_lod_revision(&self) -> u64 {
        horizon_render_api::NativeTerrainStreamBackend::native_lod_detail_revision(
            &self.runtime,
        )
    }

    fn lod_detail_columns(&self) -> Vec<(i32, i32)> {
        horizon_render_api::NativeTerrainStreamBackend::native_lod_detail_columns(
            &self.runtime,
        )
    }

    fn clear_lods(&mut self) -> std::result::Result<(), horizon_render_api::RenderBackendError> {
        let generation = self.runtime.window_generation();
        horizon_render_api::NativeLodStreamBackend::clear_native_lods(
            &mut self.runtime,
            generation,
        )
    }

    fn queue_lods(
        &mut self,
        meshes: Vec<(horizon_render_api::LodTileKey, horizon_client::mesher::SectionMesh)>,
        removed: Vec<horizon_render_api::LodTileKey>,
        cutout: Option<Vec<(i32, i32)>>,
    ) -> std::result::Result<(), GameLodQueueFailure> {
        self.queue_native_lods(meshes, removed, cutout)
    }

    fn upload_lods(
        &mut self,
        budget: std::time::Duration,
    ) -> std::result::Result<(), horizon_render_api::RenderBackendError> {
        let generation = self.runtime.window_generation();
        horizon_render_api::NativeLodStreamBackend::upload_queued_native_lods(
            &mut self.runtime,
            generation,
            budget,
        )
    }
}

#[cfg(target_os = "android")]
impl horizon_render_api::TerrainStreamBackend<horizon_client::mesher::SectionMesh>
    for Gles2GameBackend
{
    fn upload_section(
        &mut self,
        key: horizon_render_api::SectionKey,
        mesh: &horizon_client::mesher::SectionMesh,
    ) {
        if let Err(error) = GameRendererBackend::upload_section(self, key, mesh, [0.0; 3]) {
            log::warn!("Native GLES2 convenience section upload failed: {error}");
        }
    }

    fn evict_columns(&mut self, columns: &[(i32, i32)]) {
        if let Err(error) = GameRendererBackend::evict_columns(self, columns) {
            log::warn!("Native GLES2 convenience column eviction failed: {error}");
        }
    }

    fn section_lod_revision(&self) -> u64 {
        GameRendererBackend::section_lod_revision(self)
    }

    fn update_occlusion(&mut self, camera: [f64; 3], distance: f32) {
        if let Err(error) = GameRendererBackend::update_occlusion(self, camera, distance) {
            log::warn!("Native GLES2 convenience occlusion update failed: {error}");
        }
    }
}

#[cfg(target_os = "android")]
impl horizon_render_api::LodStreamBackend<horizon_client::mesher::SectionMesh>
    for Gles2GameBackend
{
    fn clear_lods(&mut self) {
        if let Err(error) = GameRendererBackend::clear_lods(self) {
            log::warn!("Native GLES2 convenience LOD clear failed: {error}");
        }
    }

    fn queue_lods(
        &mut self,
        meshes: Vec<(horizon_render_api::LodTileKey, horizon_client::mesher::SectionMesh)>,
        removed: Vec<horizon_render_api::LodTileKey>,
        cutout: Option<Vec<(i32, i32)>>,
    ) {
        if let Err(failure) = self.queue_native_lods(meshes, removed, cutout) {
            log::warn!("Native GLES2 convenience LOD queue failed: {}", failure.error);
        }
    }

    fn upload_lods(&mut self, budget: std::time::Duration) {
        if let Err(error) = GameRendererBackend::upload_lods(self, budget) {
            log::warn!("Native GLES2 convenience LOD upload failed: {error}");
        }
    }

    fn lod_detail_columns(&self) -> Vec<(i32, i32)> {
        GameRendererBackend::lod_detail_columns(self)
    }
}

#[cfg(target_os = "android")]
impl Gles2GameBackend {
    fn queue_native_lods(
        &mut self,
        meshes: Vec<(horizon_render_api::LodTileKey, horizon_client::mesher::SectionMesh)>,
        removed: Vec<horizon_render_api::LodTileKey>,
        cutout: Option<Vec<(i32, i32)>>,
    ) -> std::result::Result<(), GameLodQueueFailure> {
        let generation = self.runtime.window_generation();
        if !horizon_render_api::NativeLodStreamBackend::supports_cutout_columns(&self.runtime) {
            return Err(GameLodQueueFailure {
                error: horizon_render_api::RenderBackendError::new(
                    "Native LOD backend must preserve cutout-column residency",
                ),
                meshes,
                removed,
                cutout,
            });
        }
        let revision = horizon_render_api::NativeTerrainStreamBackend::native_lod_detail_revision(&self.runtime);
        let mut pending_meshes = meshes.into_iter();
        while let Some((tile, mesh)) = pending_meshes.next() {
            let key = (tile.x, tile.z, i32::from(tile.level));
            if let Err((error, rejected_mesh)) = horizon_render_api::NativeLodStreamBackend::queue_native_lod(
                &mut self.runtime, generation, revision, key, mesh,
            ) {
                let mut remaining = vec![(tile, rejected_mesh)];
                remaining.extend(pending_meshes);
                return Err(GameLodQueueFailure { error, meshes: remaining, removed, cutout });
            }
        }
        let mut pending_removals = removed.into_iter();
        while let Some(tile) = pending_removals.next() {
            if let Err(error) = horizon_render_api::NativeLodStreamBackend::queue_native_lod_removal(
                &mut self.runtime, generation, (tile.x, tile.z, i32::from(tile.level)),
            ) {
                return Err(GameLodQueueFailure {
                    error,
                    meshes: Vec::new(),
                    removed: std::iter::once(tile).chain(pending_removals).collect(),
                    cutout,
                });
            }
        }
        if let Err(error) = horizon_render_api::NativeLodStreamBackend::set_native_cutout_columns(
            &mut self.runtime, generation, cutout.clone(),
        ) {
            return Err(GameLodQueueFailure { error, meshes: Vec::new(), removed: Vec::new(), cutout });
        }
        Ok(())
    }
}
