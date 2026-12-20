use std::{any::Any, sync::Arc};

use horizon_client::gfx::compositor::Compositor;
use super::Renderer;
use winit::window::Window;

/// An opaque borrowed offscreen frame. Only a backend can interpret its payload.
pub(crate) struct GameSplitFrame<'a> {
    texture: &'a dyn Any,
}

/// An opaque window compositor. A temporarily absent inner compositor retains enough state to
/// reconstruct it from the renderer's returned spare surface after a failed transition.
pub(crate) struct GameSplitCompositor {
    window: Arc<Window>,
    inner: Option<Compositor>,
    size: [u32; 2],
    vsync: bool,
}

/// Split-screen operations are optional backend capabilities; native GLES2 rejects them before
/// the caller changes profiles, options, or surface ownership.
pub(crate) trait GameSplitBackend {
    fn split_supported(&self) -> std::result::Result<(), horizon_render_api::RenderBackendError> {
        Err(horizon_render_api::RenderBackendError::new(
            "This renderer backend does not support split-screen",
        ))
    }

    fn split_release_surface(&mut self) -> std::result::Result<(), horizon_render_api::RenderBackendError> {
        Err(horizon_render_api::RenderBackendError::new("Split-screen surface transfer is unsupported"))
    }

    fn split_restore_surface(&mut self) -> std::result::Result<(), horizon_render_api::RenderBackendError> {
        Err(horizon_render_api::RenderBackendError::new("Split-screen surface restoration is unsupported"))
    }

    fn split_compositor(
        &self,
        _window: Arc<Window>,
    ) -> std::result::Result<GameSplitCompositor, horizon_render_api::RenderBackendError> {
        Err(horizon_render_api::RenderBackendError::new("Split-screen compositors are unsupported"))
    }

    fn split_take_back(
        &self,
        _compositor: &mut GameSplitCompositor,
    ) -> std::result::Result<(), horizon_render_api::RenderBackendError> {
        Err(horizon_render_api::RenderBackendError::new("Split-screen surface return is unsupported"))
    }

    fn split_restore_compositor(
        &self,
        _compositor: &mut GameSplitCompositor,
    ) -> std::result::Result<(), horizon_render_api::RenderBackendError> {
        Err(horizon_render_api::RenderBackendError::new("Split-screen compositor restoration is unsupported"))
    }

    fn split_frame(&self) -> Option<GameSplitFrame<'_>> {
        None
    }

    fn split_present(
        &self,
        _compositor: &mut GameSplitCompositor,
        _views: &[(&GameSplitFrame<'_>, [u32; 2])],
    ) -> std::result::Result<bool, horizon_render_api::RenderBackendError> {
        Err(horizon_render_api::RenderBackendError::new("Split-screen presentation is unsupported"))
    }

    fn split_resize(
        &self,
        _compositor: &mut GameSplitCompositor,
        _width: u32,
        _height: u32,
    ) -> std::result::Result<(), horizon_render_api::RenderBackendError> {
        Err(horizon_render_api::RenderBackendError::new("Split-screen resize is unsupported"))
    }

    fn split_vsync(
        &self,
        _compositor: &mut GameSplitCompositor,
        _vsync: bool,
    ) -> std::result::Result<(), horizon_render_api::RenderBackendError> {
        Err(horizon_render_api::RenderBackendError::new("Split-screen vsync is unsupported"))
    }

    fn split_set_paced_elsewhere(&mut self, _paced: bool) {}
    /// One-shot device drain for ownership transfers; never call from present().
    fn split_wait_idle(&mut self) {}
    fn split_wait_in_flight(&mut self) {}
}

impl GameSplitBackend for Renderer {
    fn split_supported(&self) -> std::result::Result<(), horizon_render_api::RenderBackendError> {
        Ok(())
    }

    fn split_release_surface(&mut self) -> std::result::Result<(), horizon_render_api::RenderBackendError> {
        Renderer::release_surface(self);
        Ok(())
    }

    fn split_restore_surface(&mut self) -> std::result::Result<(), horizon_render_api::RenderBackendError> {
        Renderer::recreate_surface(self)
            .map_err(|error| horizon_render_api::RenderBackendError::new(error.to_string()))
    }

    fn split_compositor(
        &self,
        window: Arc<Window>,
    ) -> std::result::Result<GameSplitCompositor, horizon_render_api::RenderBackendError> {
        let size = window.inner_size();
        let inner = Renderer::compositor(self, window.clone())
            .map_err(|error| horizon_render_api::RenderBackendError::new(error.to_string()))?;
        Ok(GameSplitCompositor {
            window,
            inner: Some(inner),
            size: [size.width, size.height],
            vsync: true,
        })
    }

    fn split_take_back(
        &self,
        compositor: &mut GameSplitCompositor,
    ) -> std::result::Result<(), horizon_render_api::RenderBackendError> {
        // `inner == None` means the compositor's surface is already in the
        // renderer's spare slot (for example after a failed disable rollback).
        if compositor.inner.is_none() {
            return Ok(());
        }
        let inner = compositor.inner.take().expect("compositor was present");
        match Renderer::take_back(self, inner) {
            Ok(()) => Ok(()),
            Err(inner) => {
                compositor.inner = Some(inner);
                Err(horizon_render_api::RenderBackendError::new(
                    "Renderer already owns a spare surface; split compositor was retained",
                ))
            }
        }
    }

    fn split_restore_compositor(
        &self,
        compositor: &mut GameSplitCompositor,
    ) -> std::result::Result<(), horizon_render_api::RenderBackendError> {
        if compositor.inner.is_none() {
            // A failed WGPU->GLES2 attempt may have recreated an active
            // surface; move it back to the spare slot before rebuilding.
            Renderer::release_surface(self);
            let mut inner = Renderer::compositor(self, compositor.window.clone())
                .map_err(|error| horizon_render_api::RenderBackendError::new(error.to_string()))?;
            inner.resize(compositor.size[0], compositor.size[1]);
            inner.set_vsync(compositor.vsync);
            compositor.inner = Some(inner);
        }
        Ok(())
    }

    fn split_frame(&self) -> Option<GameSplitFrame<'_>> {
        self.offscreen_frame().map(|texture| GameSplitFrame { texture })
    }

    fn split_present(
        &self,
        compositor: &mut GameSplitCompositor,
        views: &[(&GameSplitFrame<'_>, [u32; 2])],
    ) -> std::result::Result<bool, horizon_render_api::RenderBackendError> {
        self.split_restore_compositor(compositor)?;
        let mut textures = Vec::with_capacity(views.len());
        for (frame, at) in views {
            let texture = frame.texture.downcast_ref().ok_or_else(|| {
                horizon_render_api::RenderBackendError::new("Split frame belongs to another backend")
            })?;
            textures.push((texture, *at));
        }
        Ok(compositor.inner.as_mut().expect("compositor was restored").present(&textures))
    }

    fn split_resize(
        &self,
        compositor: &mut GameSplitCompositor,
        width: u32,
        height: u32,
    ) -> std::result::Result<(), horizon_render_api::RenderBackendError> {
        compositor.size = [width, height];
        if let Some(inner) = &mut compositor.inner {
            inner.resize(width, height);
        }
        Ok(())
    }

    fn split_vsync(
        &self,
        compositor: &mut GameSplitCompositor,
        vsync: bool,
    ) -> std::result::Result<(), horizon_render_api::RenderBackendError> {
        compositor.vsync = vsync;
        if let Some(inner) = &mut compositor.inner {
            inner.set_vsync(vsync);
        }
        Ok(())
    }

    fn split_set_paced_elsewhere(&mut self, paced: bool) {
        self.paced_elsewhere = paced;
    }

    fn split_wait_idle(&mut self) {
        Renderer::wait_idle(self);
    }

    fn split_wait_in_flight(&mut self) {
        Renderer::wait_in_flight(self);
    }
}
