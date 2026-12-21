from __future__ import annotations

import sys
from pathlib import Path

if len(sys.argv) != 2:
    raise SystemExit("usage: check_android5_game_display_changed.py <horizon-source-root>")

root = Path(sys.argv[1]).resolve()
game = (root / "crates/horizon-client/src/game.rs").read_text(encoding="utf-8")
gles2 = (root / "crates/horizon-client/src/android/gles2_game_backend.rs").read_text(encoding="utf-8")

old = "self.renderer.as_mut().is_some_and(|r| r.display_changed())"
new = "self.renderer.as_mut().is_some_and(|renderer| GameRendererBackend::display_changed(renderer))"
active = "Self::game_backend_mut_from(&mut self.renderer, &mut self.native_backend).is_some_and(|renderer| GameRendererBackend::display_changed(renderer))"
if old in game or game.count(new) + game.count(active) != 1:
    raise SystemExit("Game display-change detection must use exactly one backend-neutral display_changed query")
trait_start = game.index("pub(crate) trait GameRendererBackend:")
trait_end = game.index("impl GameRendererBackend for Renderer {", trait_start)
if "fn display_changed(&mut self) -> bool;" not in game[trait_start:trait_end]:
    raise SystemExit("GameRendererBackend display-change capability is missing")
wgpu_start = game.index("impl GameRendererBackend for Renderer {")
wgpu_end = game.find("\nimpl ", wgpu_start + 1)
wgpu = game[wgpu_start:wgpu_end if wgpu_end >= 0 else len(game)]
if wgpu.count("""    fn display_changed(&mut self) -> bool {
        Renderer::display_changed(self)
    }
""") != 1:
    raise SystemExit("WGPU display-change detection must retain its existing renderer implementation")
gles2_start = gles2.index("impl GameRendererBackend for Gles2GameBackend {")
gles2_impl = gles2[gles2_start:]
method_start = gles2_impl.find("    fn display_changed(&mut self) -> bool {")
method_end = gles2_impl.find("\n    fn ", method_start + 1)
method = gles2_impl[method_start:method_end if method_end >= 0 else len(gles2_impl)]
for marker in ("let size = self.screen_size();", "if size == self.last_size", "self.last_size = size;", "true"):
    if marker not in method:
        raise SystemExit("GLES2 display-change capability lost its physical-size comparison/update: " + marker)

print("Game display-change capability dispatch, WGPU parity and GLES2 physical-size tracking: PASS")
