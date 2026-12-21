use super::gles2_egl::EglOwner;
use winit::{
    application::ApplicationHandler,
    event::WindowEvent,
    event_loop::ActiveEventLoop,
    window::{Window, WindowId},
};

pub(crate) struct Probe {
    window: Option<Window>,
    egl: Option<EglOwner>,
    frames: u64,
}

impl Default for Probe {
    fn default() -> Self {
        Self { window: None, egl: None, frames: 0 }
    }
}

impl ApplicationHandler<()> for Probe {
    fn resumed(&mut self, event_loop: &ActiveEventLoop) {
        if let (Some(window), Some(egl)) = (self.window.as_ref(), self.egl.as_ref()) {
            match egl.resume(window) {
                Ok(generation) => {
                    log::info!("PAVO_GLES2_PROBE_RESUMED generation={generation}");
                    window.request_redraw();
                }
                Err(error) => {
                    log::error!("PAVO_GLES2_PROBE_RESUME_FAILED: {error}");
                    event_loop.exit();
                }
            }
            return;
        }

        let attributes = Window::default_attributes().with_title("Pavo GLES2 API-22 probe");
        let window = match event_loop.create_window(attributes) {
            Ok(window) => window,
            Err(error) => {
                log::error!("PAVO_GLES2_PROBE_WINDOW_FAILED: {error}");
                event_loop.exit();
                return;
            }
        };
        match EglOwner::new(&window) {
            Ok(egl) => {
                log::info!("PAVO_GLES2_PROBE_EGL_READY");
                self.egl = Some(egl);
                self.window = Some(window);
                if let Some(window) = self.window.as_ref() {
                    window.request_redraw();
                }
            }
            Err(error) => {
                log::error!("PAVO_GLES2_PROBE_EGL_FAILED: {error}");
                event_loop.exit();
            }
        }
    }

    fn window_event(
        &mut self,
        event_loop: &ActiveEventLoop,
        _window_id: WindowId,
        event: WindowEvent,
    ) {
        match event {
            WindowEvent::RedrawRequested => {
                let result = match self.egl.as_ref() {
                    Some(egl) => egl.begin_frame([0.025, 0.12, 0.24, 1.0])
                        .and_then(|()| egl.present()),
                    None => Err("EGL owner was not initialized".to_owned()),
                };
                if let Err(error) = result {
                    log::error!("PAVO_GLES2_PROBE_FRAME_FAILED: {error}");
                    event_loop.exit();
                    return;
                }
                self.frames += 1;
                if self.frames == 1 {
                    log::info!("PAVO_GLES2_PROBE_FIRST_FRAME_PRESENTED");
                }
                if let Some(window) = self.window.as_ref() {
                    window.request_redraw();
                }
            }
            WindowEvent::Resized(_) => {
                if let Some(egl) = self.egl.as_ref() {
                    if let Err(error) = egl.resize() {
                        log::error!("PAVO_GLES2_PROBE_RESIZE_FAILED: {error}");
                        event_loop.exit();
                    }
                }
            }
            WindowEvent::CloseRequested => event_loop.exit(),
            _ => {}
        }
    }

    fn suspended(&mut self, _event_loop: &ActiveEventLoop) {
        if let Some(egl) = self.egl.as_ref() {
            if let Err(error) = egl.suspend() {
                log::error!("PAVO_GLES2_PROBE_SUSPEND_FAILED: {error}");
            }
        }
    }
}
