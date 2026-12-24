#!/usr/bin/env python3
"""Keep the EGL probe available while booting the GLES2-native launcher by default."""
from pathlib import Path
import sys

if len(sys.argv) != 2:
    raise SystemExit("usage: gles2-probe-bootstrap.py <horizon-source-root>")

root = Path(sys.argv[1]).resolve()
main = root / "crates/horizon-client/src/android_main.rs"
egl = root / "crates/horizon-client/src/android/gles2_egl.rs"
if not main.is_file() or not egl.is_file():
    raise SystemExit("Native EGL Rust owner must be installed before the GLES2 probe bootstrap")

egl_text = egl.read_text(encoding="utf-8")
for old, new, label in (
    ("struct EglOwner {", "pub(crate) struct EglOwner {", "Expose EGL owner to the bootstrap probe"),
    ("    fn new(window: &Window) -> Result<Self, String> {", "    pub(crate) fn new(window: &Window) -> Result<Self, String> {", "Expose EGL construction"),
    ("    fn suspend(&self) -> Result<(), String> {", "    pub(crate) fn suspend(&self) -> Result<(), String> {", "Expose EGL suspend"),
    ("    fn resume(&self, window: &Window) -> Result<u64, String> {", "    pub(crate) fn resume(&self, window: &Window) -> Result<u64, String> {", "Expose EGL resume"),
    ("    fn begin_frame(&self, clear: [f32; 4]) -> Result<(), String> {", "    pub(crate) fn begin_frame(&self, clear: [f32; 4]) -> Result<(), String> {", "Expose GLES2 clear"),
    ("    fn resize(&self) -> Result<[u32; 2], String> {", "    pub(crate) fn resize(&self) -> Result<[u32; 2], String> {", "Expose EGL resize"),
    ("    fn present(&self) -> Result<(), String> {", "    pub(crate) fn present(&self) -> Result<(), String> {", "Expose EGL present"),
):
    if old in egl_text:
        if egl_text.count(old) != 1:
            raise SystemExit(f"{label}: expected one source anchor")
        egl_text = egl_text.replace(old, new)
    elif new not in egl_text:
        raise SystemExit(f"{label}: source anchor not found")
egl.write_text(egl_text, encoding="utf-8")

probe_path = root / "crates/horizon-client/src/android/gles2_probe.rs"
probe_source = r'''use super::gles2_egl::EglOwner;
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
'''
if probe_path.exists() and probe_path.read_text(encoding="utf-8") != probe_source:
    raise SystemExit("Existing GLES2 probe module differs; refusing to overwrite")
probe_path.write_text(probe_source, encoding="utf-8")

main_text = main.read_text(encoding="utf-8")
module = '#[path = "android/gles2_probe.rs"]\nmod gles2_probe;\n'
if module not in main_text:
    anchor = '#[path = "android/launcher.rs"]\nmod launcher;\n'
    if main_text.count(anchor) != 1:
        raise SystemExit("Could not uniquely locate Android launcher module")
    main_text = main_text.replace(anchor, anchor + module)
old_run = '''    let mut launcher = launcher::Launcher::new(home.clone());
    let result = android_event_loop()
        .map_err(|e| -> Box<dyn std::error::Error> { e.into() })
        .and_then(|events| events.run_app(&mut launcher).map_err(Into::into));'''
new_run = '''    // API-22 uses the native GLES2 launcher/game backend. Keep the minimal
    // EGL probe behind an explicit private marker for diagnostics only.
    let result = android_event_loop()
        .map_err(|e| -> Box<dyn std::error::Error> { e.into() })
        .and_then(|events| {
            if home.join(".pavo-gles2-probe").is_file() {
                let mut probe = gles2_probe::Probe::default();
                events.run_app(&mut probe).map_err(Into::into)
            } else {
                let mut launcher = launcher::Launcher::new(home.clone());
                events.run_app(&mut launcher).map_err(Into::into)
            }
        });'''
if old_run in main_text:
    main_text = main_text.replace(old_run, new_run)
elif new_run not in main_text:
    raise SystemExit("Could not uniquely replace Android Launcher startup with the native GLES2 probe")
main_text = main_text.replace("    drop(launcher);\n", "")
main_text = main_text.replace("    drop(probe);\n", "")
main.write_text(main_text, encoding="utf-8")

print("Installed the native EGL/GLES2 probe as an opt-in diagnostic; normal API-22 startup now uses the GLES2 launcher.")
