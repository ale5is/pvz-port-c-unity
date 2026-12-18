    /// The renderer for the window, with the current block sprites, GUI
    /// atlas and world border texture.
    fn new_renderer(&self, window: Arc<Window>) -> Result<Box<dyn GameRendererBackend>> {
        self.renderer_for(window, &self.pack, &self.gui)
    }
    fn renderer_for(
        &self,
        window: Arc<Window>,
        pack: &PackResources,
        gui: &UiResources,
    ) -> Result<Box<dyn GameRendererBackend>> {
        if let Some(renderer) = self.renderer.as_ref() {
            return GameRendererBackend::recreate(
                renderer.as_ref(),
                window,
                self.options.offscreen,
                pack,
                gui,
                rendering_api(&self.settings),
            );
        }
        #[cfg(target_os = "android")]
        if !self.options.offscreen
            && matches!(
                rendering_api(&self.settings),
                horizon_client::graphics::GraphicsApi::OpenGl,
            )
        {
            let runtime = super::gles2_egl::Runtime::new(&window)
                .map_err(std::io::Error::other)?;
            let mut renderer = Gles2GameBackend::new(runtime, window.clone());
            GameRendererBackend::set_world_assets(&mut renderer, pack, None)?;
            GameRendererBackend::configure_hud(&mut renderer, &gui.atlas);
            return Ok(Box::new(renderer));
        }
        let renderer = build_renderer(
            window,
            self.options.offscreen,
            pack,
            gui,
            None,
            None,
            rendering_api(&self.settings),
        )?;
        Ok(Box::new(renderer))
    }
