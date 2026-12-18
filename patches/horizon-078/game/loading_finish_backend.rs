        let renderer_at = Instant::now();
        macro_rules! build_wgpu_renderer {
            () => {{
                if let Some(mut renderer) = self.prepared_renderer.take() {
                    renderer.activate_replacement(
                        self.renderer.as_mut().ok_or("missing loading renderer")?,
                    )?;
                    // Glyphs are still being drawn into the loading atlas until
                    // this handoff; invalidate only after the new GPU atlas is ready.
                    gui.atlas.font.reset_cache();
                    GameRendererBackend::configure_hud(&mut renderer, &gui.atlas);
                    renderer
                } else if let Some(mut renderer) = self.renderer.take().filter(|renderer| {
                    GameRendererBackend::matches_sprite_layout(
                        renderer,
                        loaded.pack.render.texture_layers,
                    )
                }) {
                    GameRendererBackend::set_world_assets(
                        &mut renderer,
                        &loaded.pack,
                        loaded.renderer_cpu,
                    )?;
                    GameRendererBackend::configure_hud(&mut renderer, &gui.atlas);
                    renderer
                } else {
                    if let Some(renderer) = &mut self.renderer {
                        horizon_render_api::RenderBackend::release_surface(renderer);
                    }
                    build_renderer(
                        window.clone(),
                        options.offscreen,
                        &loaded.pack,
                        &gui,
                        self.renderer.as_ref(),
                        loaded.renderer_cpu,
                        rendering_api(&self.settings),
                    )?
                }
            }};
        }
        let renderer: Box<dyn GameRendererBackend> = Box::new(build_wgpu_renderer!());
