from __future__ import annotations

import sys
from pathlib import Path

if len(sys.argv) != 2:
    raise SystemExit("usage: check_android5_game_native_shadow.py <horizon-source-root>")

root = Path(sys.argv[1]).resolve()
game = (root / "crates/horizon-client/src/game.rs").read_text(encoding="utf-8")
gles2 = (root / "crates/horizon-client/src/android/gles2_game_backend.rs").read_text(encoding="utf-8")

old = "self.dim == Dim::Overworld && self.renderer.as_ref().is_some_and(|r| r.native_shadow())"
intermediate = "self.dim == Dim::Overworld && self.renderer.as_ref().is_some_and(|renderer| GameRendererBackend::native_shadow(renderer))"
active = "self.dim == Dim::Overworld && self.game_backend().is_some_and(|renderer| GameRendererBackend::native_shadow(renderer))"
if old in game or game.count(intermediate) + game.count(active) != 1:
    raise SystemExit("Game entity-shadow selection must use exactly one backend-neutral native_shadow query")
trait_start = game.index("pub(crate) trait GameRendererBackend:")
trait_end = game.index("impl GameRendererBackend for Renderer {", trait_start)
if "fn native_shadow(&self) -> bool;" not in game[trait_start:trait_end]:
    raise SystemExit("GameRendererBackend native-shadow capability is missing")
wgpu_start = game.index("impl GameRendererBackend for Renderer {")
wgpu_end = game.find("\nimpl ", wgpu_start + 1)
wgpu = game[wgpu_start:wgpu_end if wgpu_end >= 0 else len(game)]
if wgpu.count("""    fn native_shadow(&self) -> bool {
        Renderer::native_shadow(self)
    }
""") != 1:
    raise SystemExit("WGPU native shader-pack shadow behavior must remain unchanged")
gles2_start = gles2.index("impl GameRendererBackend for Gles2GameBackend {")
if gles2[gles2_start:].count("""    fn native_shadow(&self) -> bool {
        false
    }
""") != 1:
    raise SystemExit("GLES2 must report no native shader-pack shadow pass so vanilla blob shadows remain")

print("Game native-shadow capability dispatch, WGPU parity and GLES2 vanilla-shadow fallback: PASS")
