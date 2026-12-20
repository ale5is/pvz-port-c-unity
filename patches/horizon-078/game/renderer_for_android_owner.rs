/// The renderer for the window, with the current block sprites, GUI
/// atlas and world border texture.
fn new_renderer(&self, window: Arc<Window>) -> Result<GameRenderer> {
    self.renderer_for(window, &self.pack, &self.gui)
}
fn renderer_for(
    &self,
    window: Arc<Window>,
    pack: &PackResources,
    gui: &UiResources,
) -> Result<GameRenderer> {
    #[cfg(not(target_os = "android"))]
    {
        build_renderer(
            window,
            self.options.offscreen,
            pack,
            gui,
            self.renderer.as_ref(),
            None,
            rendering_api(&self.settings),
        )
    }
    #[cfg(target_os = "android")]
    {
        let renderer = self
            .renderer
            .as_ref()
            .ok_or("missing Android Game renderer owner")?;
        GameRendererBackend::recreate(
            renderer.as_ref(),
            window,
            self.options.offscreen,
            pack,
            gui,
            rendering_api(&self.settings),
        )
    }
}
