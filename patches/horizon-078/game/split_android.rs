// Android GLES2 intentionally runs one Game in the host window. The desktop
// split compositor remains unchanged and is selected only on non-Android.
use super::*;

#[path = "split/hud.rs"]
mod hud;
pub(super) use hud::Hud;

/// Android has one host player only; there is no per-guest options file.
pub(super) fn options_path() -> Option<std::path::PathBuf> {
    None
}

pub(super) struct Split<'a> {
    pub(super) host: Game<'a>,
}

impl<'a> Split<'a> {
    pub(super) fn new(mut host: Game<'a>, _res: &'a Arc<Resources>) -> Self {
        if host.options.split_guest || std::env::var_os("HORIZON_SPLIT").is_some() {
            log::warn!(
                "split-screen windows are unavailable on Android GLES2; continuing in the host window"
            );
        }
        // A split guest intentionally suppresses host-only quit/save behavior.
        // Once Android falls back to its sole host window, retaining that flag
        // would leave the only player unable to quit or save normally.
        host.options.split_guest = false;
        Self { host }
    }
}

impl ApplicationHandler for Split<'_> {
    fn suspended(&mut self, event_loop: &ActiveEventLoop) {
        self.host.suspended(event_loop);
    }

    fn resumed(&mut self, event_loop: &ActiveEventLoop) {
        self.host.resumed(event_loop);
    }

    fn window_event(&mut self, event_loop: &ActiveEventLoop, id: WindowId, event: WindowEvent) {
        self.host.window_event(event_loop, id, event);
    }

    fn device_event(&mut self, event_loop: &ActiveEventLoop, id: DeviceId, event: DeviceEvent) {
        self.host.device_event(event_loop, id, event);
    }

    fn about_to_wait(&mut self, event_loop: &ActiveEventLoop) {
        self.host.about_to_wait(event_loop);
    }

    fn exiting(&mut self, event_loop: &ActiveEventLoop) {
        self.host.exiting(event_loop);
    }
}

impl Game<'_> {
    pub(in crate::game) fn exit_on_error(&self, event_loop: &dyn super::event_loop::EventLoopCtl) {
        super::exit_app(event_loop);
    }
}
