    /// The renderer for the window, with the current block sprites, GUI
    /// atlas and world border texture.
    fn new_renderer(&mut self, window: Arc<Window>) -> Result<Box<dyn GameRendererBackend>> {
        self.renderer_for(window, &self.pack, &self.gui)
    }
    fn renderer_for(
        &mut self,
        window: Arc<Window>,
        pack: &PackResources,
        gui: &UiResources,
    ) -> Result<Box<dyn GameRendererBackend>> {
        let api = rendering_api(&self.settings);
        match self.renderer.as_mut() {
            Some(renderer) => GameRendererBackend::recreate(
                renderer.as_mut(),
                window,
                self.options.offscreen,
                pack,
                gui,
                None,
                api,
            ),
            None => build_game_renderer(
                window,
                self.options.offscreen,
                pack,
                gui,
                None,
                api,
            ),
        }
    }
