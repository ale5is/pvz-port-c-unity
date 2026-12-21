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
method = source[start:end]

snapshot_old = """        let Some(icon) = self.world_icon.as_ref() else {
            return;
        };
        if icon
            .last_attempt
            .is_some_and(|at| at.elapsed() < Duration::from_secs(1))
"""
snapshot_new = """        let Some((path, last_attempt)) = self.world_icon.as_ref().map(|icon| (icon.path.clone(), icon.last_attempt)) else {
            return;
        };
        if last_attempt.is_some_and(|at| at.elapsed() < Duration::from_secs(1))
"""
if method.count(snapshot_new) == 1:
    pass
elif method.count(snapshot_old) == 1:
    method = method.replace(snapshot_old, snapshot_new, 1)
else:
    raise SystemExit("Game world-icon must snapshot its path and retry timestamp before borrowing a backend")

if method.count("if path.is_file()") == 0 and method.count("if icon.path.is_file()") == 1:
    method = method.replace("if icon.path.is_file()", "if path.is_file()", 1)
elif method.count("if path.is_file()") != 1:
    raise SystemExit("Game world-icon must test the owned screenshot path exactly once")

concrete_owner = "let Some(renderer) = self.renderer.as_mut() else {"
old_active_mut_owner = "let Some(renderer) = self.game_backend_mut() else {"
shared_owner = "let Some(renderer) = self.game_backend() else {"
if method.count(shared_owner) == 1:
    pass
elif method.count(old_active_mut_owner) == 1:
    method = method.replace(old_active_mut_owner, shared_owner, 1)
elif method.count(concrete_owner) == 1:
    method = method.replace(concrete_owner, shared_owner, 1)
else:
    raise SystemExit("Game world-icon must have exactly one concrete or shared active metrics backend")

tail_old = """        let path = icon.path.clone();
        if let Some(icon) = self.world_icon.as_mut() {
            icon.last_attempt = Some(Instant::now());
        }
        horizon_render_api::RenderBackend::request_screenshot(
            renderer,
            path,
"""
tail_new = """        if let Some(icon) = self.world_icon.as_mut() {
            icon.last_attempt = Some(Instant::now());
        }
        let Some(renderer) = self.game_backend_mut() else {
            return;
        };
        horizon_render_api::RenderBackend::request_screenshot(
            renderer,
            path,
"""
if method.count(tail_new) == 1:
    pass
elif method.count(tail_old) == 1:
    method = method.replace(tail_old, tail_new, 1)
else:
    raise SystemExit("Game world-icon must update retry state before its mutable screenshot backend borrow")

mutable_owner = "let Some(renderer) = self.game_backend_mut() else {"
if method.count(shared_owner) != 1 or method.count(mutable_owner) != 1:
    raise SystemExit("Game world-icon must use one shared metrics borrow and one mutable screenshot borrow")
if method.count("self.game_backend()") != 1 or method.count("self.game_backend_mut()") != 1:
    raise SystemExit("Game world-icon must not duplicate active backend borrows")
if "self.renderer.as_mut()" in method or "icon.path" in method.replace("icon.path.clone()", ""):
    raise SystemExit("Game world-icon retains a concrete renderer or an overlapping icon borrow")
if method.count("RenderBackend::metrics(renderer).drawn_sections") != 1:
    raise SystemExit("World-icon must preserve the drawn-section threshold before requesting a screenshot")
if method.count("RenderBackend::metrics(renderer).screenshot_pending") != 1:
    raise SystemExit("World-icon must preserve screenshot arbitration")
if method.count("RenderBackend::request_screenshot(") != 1:
    raise SystemExit("World-icon must retain exactly one backend-neutral screenshot request")
if method.index(snapshot_new) > method.index(shared_owner):
    raise SystemExit("World-icon path/retry snapshot must precede the shared backend borrow")
if method.index("RenderBackend::metrics(renderer).screenshot_pending") > method.index("self.world_icon.as_mut()"):
    raise SystemExit("World-icon must not update retry state while a screenshot already owns the frame")
if method.index("icon.last_attempt = Some(Instant::now());") > method.index(mutable_owner):
    raise SystemExit("World-icon retry timestamp must be updated before the mutable backend borrow")
if method.index(mutable_owner) > method.index("RenderBackend::request_screenshot("):
    raise SystemExit("World-icon screenshot request must use the final mutable active backend borrow")

updated = source[:start] + method + source[end:]
if updated != source:
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", newline="", dir=game_path.parent,
        prefix=game_path.name + ".", suffix=".tmp", delete=False,
    ) as temporary:
        temporary.write(updated)
        temporary_path = Path(temporary.name)
    os.replace(temporary_path, game_path)

print("Game world-icon now snapshots owned state, reads metrics immutably and requests screenshots with a separate mutable active-backend borrow.")
