#!/usr/bin/env python3
"""Route automatic world-icon metrics and screenshots through borrow-safe active Game accessors."""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

if len(sys.argv) != 2:
    raise SystemExit("usage: renderer-game-active-world-icon.py <horizon-source-root>")

game_path = Path(sys.argv[1]).resolve() / "crates/horizon-client/src/game.rs"
if not game_path.is_file():
    raise SystemExit("Missing Game source: " + str(game_path))
source = game_path.read_text(encoding="utf-8")
if "fn game_backend_mut_from<'a>(" not in source:
    raise SystemExit("Install renderer-game-native-slot.py before active world-icon dispatch")

start = source.find("    fn tick_world_icon(&mut self) {")
end = source.find("    fn render(&mut self) -> Result<bool> {", start)
if start < 0 or end < 0:
    raise SystemExit("Could not isolate Game::tick_world_icon")

dispatched_method = """    fn tick_world_icon(&mut self) {
        let Some(icon) = self.world_icon.as_ref() else {
            return;
        };
        if icon
            .last_attempt
            .is_some_and(|at| at.elapsed() < Duration::from_secs(1))
        {
            return;
        }
        if icon.path.is_file() {
            // tryTakeScreenshotIfNeeded's hasWorldScreenshot: it has one, stop asking.
            self.world_icon = None;
            return;
        }
        // takeAutoScreenshot only saves with every loaded section rendered, or
        // the icon would picture the holes the streamer has not filled yet.
        if self.streaming.pending() != 0
            || !self.pending_uploads.is_empty()
            || self.remote_backlog() != 0
        {
            return;
        }
        let Some(renderer) = self.renderer.as_mut() else {
            return;
        };
        // countRenderedSections() > 10: a client that joined its server
        // thread has nothing pending before the first chunks arrive, and the
        // icon would be only sky.
        if !renderer.metrics().drawn_sections.is_some_and(|drawn| drawn > 10) {
            return;
        }
        if renderer.metrics().screenshot_pending {
            // F2's or an agent's screenshot owns the frame this time; ours
            // comes around again with the next attempt.
            return;
        }
        let path = icon.path.clone();
        if let Some(icon) = self.world_icon.as_mut() {
            icon.last_attempt = Some(Instant::now());
        }
        horizon_render_api::RenderBackend::request_screenshot(
            renderer,
            path,
            Some([64, 64]),
            false,
        );
    }
"""
installed_method = """    fn tick_world_icon(&mut self) {
        let Some((path, last_attempt)) = self.world_icon.as_ref().map(|icon| (icon.path.clone(), icon.last_attempt)) else {
            return;
        };
        if last_attempt.is_some_and(|at| at.elapsed() < Duration::from_secs(1)) {
            return;
        }
        if path.is_file() {
            // tryTakeScreenshotIfNeeded's hasWorldScreenshot: it has one, stop asking.
            self.world_icon = None;
            return;
        }
        // takeAutoScreenshot only saves with every loaded section rendered, or
        // the icon would picture the holes the streamer has not filled yet.
        if self.streaming.pending() != 0
            || !self.pending_uploads.is_empty()
            || self.remote_backlog() != 0
        {
            return;
        }
        // End the shared backend borrow before mutating world_icon or taking
        // the mutable screenshot-request borrow.
        let (drawn_sections, screenshot_pending) = {
            let Some(renderer) = self.game_backend() else {
                return;
            };
            let metrics = horizon_render_api::RenderBackend::metrics(renderer);
            (metrics.drawn_sections, metrics.screenshot_pending)
        };
        // countRenderedSections() > 10: a client that joined its server
        // thread has nothing pending before the first chunks arrive, and the
        // icon would be only sky.
        if !drawn_sections.is_some_and(|drawn| drawn > 10) || screenshot_pending {
            return;
        }
        if let Some(icon) = self.world_icon.as_mut() {
            icon.last_attempt = Some(Instant::now());
        }
        let Some(renderer) = self.game_backend_mut() else {
            return;
        };
        horizon_render_api::RenderBackend::request_screenshot(
            renderer,
            path,
            Some([64, 64]),
            false,
        );
    }
"""
dispatched_method_trait_metrics = dispatched_method.replace(
    "renderer.metrics()",
    "horizon_render_api::RenderBackend::metrics(renderer)",
)
dispatched_method_trait_metrics_ignored_result = dispatched_method_trait_metrics.replace(
    "        horizon_render_api::RenderBackend::request_screenshot(",
    "        let _ = horizon_render_api::RenderBackend::request_screenshot(",
)
method = source[start:end]
if method == installed_method:
    pass
elif method in (
    dispatched_method,
    dispatched_method_trait_metrics,
    dispatched_method_trait_metrics_ignored_result,
):
    updated = source[:start] + installed_method + source[end:]
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", newline="", dir=game_path.parent,
        prefix=game_path.name + ".", suffix=".tmp", delete=False,
    ) as temporary:
        temporary.write(updated)
        temporary_path = Path(temporary.name)
    os.replace(temporary_path, game_path)
else:
    raise SystemExit(
        "Game::tick_world_icon has an unrecognized post-dispatch form; refusing to overwrite. "
        "Exact method follows:\\n" + method
    )

print("Game world-icon snapshots owned state, reads active-backend metrics immutably and requests screenshots with a separate mutable borrow.")
