from __future__ import annotations

import sys
from pathlib import Path

if len(sys.argv) != 2:
    raise SystemExit("usage: check_android5_game_desktop_wgpu_fallback.py <horizon-source-root>")

game = (Path(sys.argv[1]).resolve() / "crates/horizon-client/src/game.rs").read_text(encoding="utf-8")
for signature in (
    '#[cfg(not(target_os = "android"))]\n    fn new_renderer(&self, window: Arc<Window>) -> Result<Renderer> {',
    '#[cfg(not(target_os = "android"))]\n    fn renderer_for(\n',
):
    if game.count(signature) != 1:
        raise SystemExit("Game WGPU renderer factory is not restricted to desktop: " + signature.strip())

start = game.index("    fn resumed(&mut self, event_loop: &ActiveEventLoop) {")
end = game.index("\n    fn window_event(", start)
resumed = game[start:end]
android_guard = resumed.find('#[cfg(target_os = "android")]')
desktop_guard = resumed.find('#[cfg(not(target_os = "android"))]\n        {', android_guard)
fallback = resumed.find("self.new_renderer(window.clone())", desktop_guard)
if android_guard < 0 or desktop_guard < 0 or fallback < 0:
    raise SystemExit("Game::resumed does not isolate Android native ownership from desktop WGPU construction")
if resumed.count("Android Game cannot construct a WGPU renderer") != 1:
    raise SystemExit("Android Game must fail closed when no Loading-transferred native backend exists")
if resumed.count("Android Game resumed without the native GLES2 backend transferred by Loading") != 1:
    raise SystemExit("Android Game must reject a missing native backend for an existing window")
if resumed.find("Android Game cannot construct a WGPU renderer") > desktop_guard:
    raise SystemExit("Android WGPU fallback rejection must precede the desktop-only WGPU branch")
if "self.renderer = Some(r);" not in resumed:
    raise SystemExit("Desktop WGPU renderer replacement must remain intact")

print("Game keeps desktop WGPU construction intact and rejects Android WGPU fallback without native Loading handoff: PASS")
