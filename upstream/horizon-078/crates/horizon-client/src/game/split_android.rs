//! Android's single-window adapter for the shared splitscreen HUD state.
//!
//! The WGPU compositor and multi-window splitscreen remain desktop-only. Android keeps the
//! `Split` shape expected by the game/session lifecycle, but forwards every winit event to its
//! one `Game` instead of creating offscreen players or a compositor.

use super::{Game, Resources};
use std::sync::Arc;
use winit::{
    application::ApplicationHandler,
    event::{DeviceEvent, DeviceId, WindowEvent},
    event_loop::ActiveEventLoop,
    window::WindowId,
};

#[path = "split/hud.rs"]
mod hud;

pub(super) use hud::Hud;

pub(super) struct Split<'a> {
    pub(super) host: Game<'a>,
}

impl<'a> Split<'a> {
    pub(super) fn new(host: Game<'a>, _resources: &'a Arc<Resources>) -> Self {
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
