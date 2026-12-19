// Forward the complete GameRendererBackend surface through Box. In particular,
// forward methods with defaults too: the native GLES2 adapter overrides frame
// submission, while WGPU overrides upload-wait and several capability queries.
impl<T: GameRendererBackend + ?Sized> GameRendererBackend for Box<T> {
    fn configure_hud(&mut self, atlas: &HudAtlas) { (**self).configure_hud(atlas); }
    fn upload_wait(&self) -> Duration { (**self).upload_wait() }
    fn clear_sections(&mut self, layout: horizon_client_render::chunk::ColumnLayout) -> std::result::Result<(), horizon_render_api::RenderBackendError> {
        (**self).clear_sections(layout)
    }
    fn matches_sprite_layout(&self, layers: u32) -> bool { (**self).matches_sprite_layout(layers) }
    fn set_world_assets(&mut self, pack: &PackResources, prepared: Option<horizon_client_render::gfx::PreparedTextures>) -> std::result::Result<(), horizon_render_api::RenderBackendError> {
        (**self).set_world_assets(pack, prepared)
    }
    fn visible_block_entities(&self, fade_seconds: f32) -> Box<dyn Iterator<Item = &([i32; 3], u32)> + '_> {
        (**self).visible_block_entities(fade_seconds)
    }
    fn block_entity_revision(&self) -> u64 { (**self).block_entity_revision() }
    fn visit_block_entities(&self, visitor: &mut dyn FnMut(&[i32; 3], u32)) { (**self).visit_block_entities(visitor); }
    fn screen_size(&self) -> [u32; 2] { (**self).screen_size() }
    fn recreate(&self, window: Arc<Window>, offscreen: bool, pack: &PackResources, gui: &UiResources, api: horizon_client::graphics::GraphicsApi) -> Result<Box<dyn GameRendererBackend>> {
        (**self).recreate(window, offscreen, pack, gui, api)
    }
    fn camera_frustum(&self, fov_degrees: f32, yaw: f32, pitch: f32, bob: glam::Mat4, depth_far: f32) -> horizon_client_render::gfx::Frustum {
        (**self).camera_frustum(fov_degrees, yaw, pitch, bob, depth_far)
    }
    fn display_changed(&mut self) -> bool { (**self).display_changed() }
    fn wants_water_plane(&self) -> bool { (**self).wants_water_plane() }
    fn set_pass_timing(&mut self, on: bool) { (**self).set_pass_timing(on); }
    fn apply_ui_settings(&mut self, settings: &horizon_client::settings::Settings, hdr_marker: &std::path::Path) {
        (**self).apply_ui_settings(settings, hdr_marker);
    }
    fn set_hdr_calibration(&mut self, calibration: Option<(u32, f32, f32)>) { (**self).set_hdr_calibration(calibration); }
    fn native_shadow(&self) -> bool { (**self).native_shadow() }
    fn invalidate_menu_blur(&mut self) { (**self).invalidate_menu_blur(); }
    fn has_cached_menu_blur(&self, radius: f32) -> bool { (**self).has_cached_menu_blur(radius) }
    fn set_detailed_gpu_timing(&mut self, enabled: bool) { (**self).set_detailed_gpu_timing(enabled); }
    fn render_game_frame(&mut self, frame: &horizon_client_render::frame::Frame<'_>, hud: &HudBatch, atlas: &HudAtlas, gamma: f32, fullbright: bool, framebuffer_size: [u32; 2]) -> std::result::Result<bool, horizon_render_api::RenderBackendError> {
        (**self).render_game_frame(frame, hud, atlas, gamma, fullbright, framebuffer_size)
    }
    fn upload_section(&mut self, key: horizon_render_api::SectionKey, mesh: &horizon_client::mesher::SectionMesh, eye_in_section: [f32; 3]) -> std::result::Result<(), horizon_render_api::RenderBackendError> {
        (**self).upload_section(key, mesh, eye_in_section)
    }
    fn evict_columns(&mut self, columns: &[(i32, i32)]) -> std::result::Result<(), horizon_render_api::RenderBackendError> {
        (**self).evict_columns(columns)
    }
    fn update_occlusion(&mut self, camera: [f64; 3], distance: f32) -> std::result::Result<(), horizon_render_api::RenderBackendError> {
        (**self).update_occlusion(camera, distance)
    }
    fn section_lod_revision(&self) -> u64 { (**self).section_lod_revision() }
    fn lod_detail_columns(&self) -> Vec<(i32, i32)> { (**self).lod_detail_columns() }
    fn clear_lods(&mut self) -> std::result::Result<(), horizon_render_api::RenderBackendError> { (**self).clear_lods() }
    fn queue_lods(&mut self, meshes: Vec<(horizon_render_api::LodTileKey, horizon_client::mesher::SectionMesh)>, removed: Vec<horizon_render_api::LodTileKey>, cutout: Option<Vec<(i32, i32)>>) -> std::result::Result<(), GameLodQueueFailure> {
        (**self).queue_lods(meshes, removed, cutout)
    }
    fn upload_lods(&mut self, budget: std::time::Duration) -> std::result::Result<(), horizon_render_api::RenderBackendError> {
        (**self).upload_lods(budget)
    }
}
