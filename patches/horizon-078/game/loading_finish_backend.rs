        let renderer_at = Instant::now();
        let mut wgpu_surface_detached = false;
        macro_rules! build_wgpu_renderer {
            () => {{
                if wgpu_surface_detached {
                    if let Some(previous) = self.renderer.as_mut() {
                        if let Err(error) = horizon_render_api::RenderBackend::recreate_surface(previous) {
                            return Err(error);
                        }
                        wgpu_surface_detached = false;
                    }
                }
                if let Some(mut prepared) = self.prepared_renderer.take() {
                    if let Some(previous) = self.renderer.as_mut() {
                        match prepared.activate_replacement(previous) {
                            Ok(()) => {
                                // Glyphs are still drawn into the loading atlas until
                                // this handoff; invalidate only after the new GPU atlas is ready.
                                gui.atlas.font.reset_cache();
                                GameRendererBackend::configure_hud(&mut prepared, &gui.atlas);
                                prepared
                            }
                            Err(activate_error) => {
                                drop(prepared);
                                previous.wait_idle();
                                horizon_render_api::RenderBackend::release_surface(previous);
                                wgpu_surface_detached = true;
                                match build_renderer(
                                    window.clone(),
                                    options.offscreen,
                                    &loaded.pack,
                                    &gui,
                                    Some(previous),
                                    loaded.renderer_cpu,
                                    rendering_api(&self.settings),
                                ) {
                                    Ok(renderer) => renderer,
                                    Err(error) => {
                                        if wgpu_surface_detached {
                                            if let Err(restore) = horizon_render_api::RenderBackend::recreate_surface(previous) {
                                                return Err(format!("{error}; WGPU surface restoration failed after prepared replacement error ({activate_error}): {restore}").into());
                                            }
                                        }
                                        return Err(error);
                                    }
                                }
                            }
                        }
                    } else {
                        drop(prepared);
                        build_renderer(
                            window.clone(),
                            options.offscreen,
                            &loaded.pack,
                            &gui,
                            None,
                            loaded.renderer_cpu,
                            rendering_api(&self.settings),
                        )?
                    }
                } else if self.renderer.as_ref().is_some_and(|renderer| {
                    GameRendererBackend::matches_sprite_layout(
                        renderer,
                        loaded.pack.render.texture_layers,
                    )
                }) {
                    let mut renderer = self.renderer.take().ok_or("missing loading renderer")?;
                    if let Err(error) = GameRendererBackend::set_world_assets(
                        &mut renderer,
                        &loaded.pack,
                        loaded.renderer_cpu,
                    ) {
                        self.renderer = Some(renderer);
                        return Err(error);
                    }
                    GameRendererBackend::configure_hud(&mut renderer, &gui.atlas);
                    renderer
                } else if let Some(previous) = self.renderer.as_mut() {
                    if !wgpu_surface_detached {
                        previous.wait_idle();
                        horizon_render_api::RenderBackend::release_surface(previous);
                        wgpu_surface_detached = true;
                    }
                    match build_renderer(
                        window.clone(),
                        options.offscreen,
                        &loaded.pack,
                        &gui,
                        Some(previous),
                        loaded.renderer_cpu,
                        rendering_api(&self.settings),
                    ) {
                        Ok(renderer) => renderer,
                        Err(error) => {
                            if wgpu_surface_detached {
                                if let Err(restore) = horizon_render_api::RenderBackend::recreate_surface(previous) {
                                    return Err(format!("{error}; WGPU surface restoration failed: {restore}").into());
                                }
                            }
                            return Err(error);
                        }
                    }
                } else {
                    build_renderer(
                        window.clone(),
                        options.offscreen,
                        &loaded.pack,
                        &gui,
                        None,
                        loaded.renderer_cpu,
                        rendering_api(&self.settings),
                    )?
                }
            }};
        }
        let renderer: Box<dyn GameRendererBackend> = {
            #[cfg(target_os = "android")]
            if let Some(runtime) = self.gles2.take() {
                // Loading already owns this EGL Runtime on the event thread.
                // Keep the WGPU fallback alive until native assets and HUD are ready.
                if let Some(renderer) = &mut self.renderer {
                    renderer.wait_idle();
                    renderer.suspend_surface();
                    wgpu_surface_detached = true;
                }
                let mut backend = Gles2GameBackend::new(runtime, window.clone());
                match GameRendererBackend::set_world_assets(&mut backend, &loaded.pack, None) {
                    Ok(()) => {
                        GameRendererBackend::configure_hud(&mut backend, &gui.atlas);
                        // Only after successful initialization may WGPU ownership be dropped.
                        drop(self.prepared_renderer.take());
                        drop(self.renderer.take());
                        Box::new(backend)
                    }
                    Err(error) => {
                        log::warn!("Native GLES2 Game initialization failed; falling back to WGPU: {error}");
                        // Drop the failed GLES2 backend/EGL owner before WGPU
                        // creates a surface for the same ANativeWindow.
                        drop(backend);
                        Box::new(build_wgpu_renderer!())
                    }
                }
            } else {
                Box::new(build_wgpu_renderer!())
            }
            #[cfg(not(target_os = "android"))]
            {
                Box::new(build_wgpu_renderer!())
            }
        };
