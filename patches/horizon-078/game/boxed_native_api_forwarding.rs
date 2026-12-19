// Keep Box<dyn NativeGameRenderBackend> usable anywhere the underlying
// event-thread backend is accepted. Rust does not automatically forward
// supertraits through Box, so preserve every override explicitly.
impl<Frame, T> RenderBackend<Frame> for Box<T>
where
    T: RenderBackend<Frame> + ?Sized,
{
    fn window_generation(&self) -> WindowGeneration { (**self).window_generation() }
    fn render_frame(&mut self, frame: &Frame) -> Result<bool, RenderBackendError> { (**self).render_frame(frame) }
    fn resize(&mut self, width: u32, height: u32) { (**self).resize(width, height); }
    fn suspend_surface(&mut self) { (**self).suspend_surface(); }
    fn recreate_surface(&mut self) -> Result<(), RenderBackendError> { (**self).recreate_surface() }
    fn release_surface(&mut self) { (**self).release_surface(); }
    fn request_screenshot(&mut self, path: std::path::PathBuf, size: Option<[u32; 2]>, scaled: bool) -> bool {
        (**self).request_screenshot(path, size, scaled)
    }
    fn take_screenshot_result(&mut self) -> Option<Result<[u32; 2], String>> { (**self).take_screenshot_result() }
    fn take_latest_gpu_time(&mut self) -> Option<f32> { (**self).take_latest_gpu_time() }
    fn take_gpu_times(&mut self) -> Vec<f32> { (**self).take_gpu_times() }
    fn lod_distance_capped(&self, distance: u32) -> u32 { (**self).lod_distance_capped(distance) }
    fn adapter_name(&self) -> &str { (**self).adapter_name() }
    fn backend_name(&self) -> String { (**self).backend_name() }
    fn is_gl_backend(&self) -> bool { (**self).is_gl_backend() }
    fn is_vulkan_backend(&self) -> bool { (**self).is_vulkan_backend() }
    fn is_suspended(&self) -> bool { (**self).is_suspended() }
    fn wait_idle(&self) { (**self).wait_idle(); }
    fn restore_after_renderer_handoff(&mut self) { (**self).restore_after_renderer_handoff(); }
    fn sprite_layout_matches(&self, layers: u32) -> bool { (**self).sprite_layout_matches(layers) }
    fn backend_info(&self) -> BackendInfo { (**self).backend_info() }
    fn metrics(&self) -> RendererMetrics { (**self).metrics() }
}

impl<Mesh, T> NativeTerrainStreamBackend<Mesh> for Box<T>
where
    T: NativeTerrainStreamBackend<Mesh> + ?Sized,
{
    fn window_generation(&self) -> WindowGeneration { (**self).window_generation() }
    fn upload_native_section(&mut self, generation: WindowGeneration, key: SectionKey, mesh: &Mesh, eye_in_section: [f32; 3]) -> Result<(), RenderBackendError> {
        (**self).upload_native_section(generation, key, mesh, eye_in_section)
    }
    fn evict_native_columns(&mut self, generation: WindowGeneration, columns: &[(i32, i32)]) -> Result<(), RenderBackendError> {
        (**self).evict_native_columns(generation, columns)
    }
    fn update_native_occlusion(&mut self, generation: WindowGeneration, camera: [f64; 3], distance: f32) -> Result<(), RenderBackendError> {
        (**self).update_native_occlusion(generation, camera, distance)
    }
    fn set_native_world_layout(&mut self, generation: WindowGeneration, min_y: i32, sections: u32) -> Result<(), RenderBackendError> {
        (**self).set_native_world_layout(generation, min_y, sections)
    }
    fn native_lod_detail_revision(&self) -> u64 { (**self).native_lod_detail_revision() }
    fn native_lod_detail_columns(&self) -> Vec<(i32, i32)> { (**self).native_lod_detail_columns() }
}

impl<Mesh, T> NativeLodStreamBackend<Mesh> for Box<T>
where
    T: NativeLodStreamBackend<Mesh> + ?Sized,
{
    fn supports_cutout_columns(&self) -> bool { (**self).supports_cutout_columns() }
    fn set_native_cutout_columns(&mut self, generation: WindowGeneration, columns: Option<Vec<(i32, i32)>>) -> Result<(), RenderBackendError> {
        (**self).set_native_cutout_columns(generation, columns)
    }
    fn upload_native_lod(&mut self, generation: WindowGeneration, expected_detail_revision: u64, key: (i32, i32, i32), mesh: &Mesh) -> Result<(), RenderBackendError> {
        (**self).upload_native_lod(generation, expected_detail_revision, key, mesh)
    }
    fn queue_native_lod(&mut self, generation: WindowGeneration, expected_detail_revision: u64, key: (i32, i32, i32), mesh: Mesh) -> Result<(), (RenderBackendError, Mesh)> {
        (**self).queue_native_lod(generation, expected_detail_revision, key, mesh)
    }
    fn queue_native_lod_removal(&mut self, generation: WindowGeneration, key: (i32, i32, i32)) -> Result<(), RenderBackendError> {
        (**self).queue_native_lod_removal(generation, key)
    }
    fn upload_queued_native_lods(&mut self, generation: WindowGeneration, budget: std::time::Duration) -> Result<(), RenderBackendError> {
        (**self).upload_queued_native_lods(generation, budget)
    }
    fn remove_native_lod(&mut self, generation: WindowGeneration, key: (i32, i32, i32)) -> Result<(), RenderBackendError> {
        (**self).remove_native_lod(generation, key)
    }
    fn clear_native_lods(&mut self, generation: WindowGeneration) -> Result<(), RenderBackendError> {
        (**self).clear_native_lods(generation)
    }
}
