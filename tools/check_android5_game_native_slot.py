from __future__ import annotations

import sys
from pathlib import Path

if len(sys.argv) != 2:
    raise SystemExit("usage: check_android5_game_native_slot.py <horizon-source-root>")

game = (Path(sys.argv[1]).resolve() / "crates/horizon-client/src/game.rs").read_text(encoding="utf-8")
game_start = game.index("struct Game<'a> {")
game_end = game.index("\n}", game_start)
owner = game[game_start:game_end]
loading_start = game.index("struct Loading {")
loading_end = game.index("\n}", loading_start)
loading = game[loading_start:loading_end]

if owner.count("renderer: Option<Renderer>,") != 1:
    raise SystemExit("Game must retain exactly one concrete WGPU service owner")
if owner.count("native_backend: Option<Box<dyn GameRendererBackend>>,") != 1:
    raise SystemExit("Game must own exactly one separate native backend slot")
if "native_backend:" in loading:
    raise SystemExit("Loading must retain its separate concrete WGPU/EGL ownership model")
if "native_backend: None," not in game:
    raise SystemExit("Game constructor must initialize the native backend slot")

helper_start = game.index("    fn game_backend_from<'a>(")
helper_end = game.index("    fn eye_position(&self)", helper_start)
helpers = game[helper_start:helper_end]
for marker in (
    "fn game_backend_from<'a>(",
    "fn game_backend_mut_from<'a>(",
    "Option<&'a mut (dyn GameRendererBackend + 'static)>",
    ".as_ref()",
    "or_else(|| native_backend.as_deref())",
    "Self::game_backend_from(&self.renderer, &self.native_backend)",
    "fn game_backend_mut(&mut self) -> Option<&mut (dyn GameRendererBackend + 'static)>",
    "if let Some(renderer) = renderer.as_mut()",
    "native_backend.as_deref_mut()",
    "Self::game_backend_mut_from(&mut self.renderer, &mut self.native_backend)",
):
    if marker not in helpers:
        raise SystemExit("Active Game backend accessor is missing " + marker)
if "renderer: Option<Box<dyn GameRendererBackend>>" in owner:
    raise SystemExit("Do not replace the WGPU services owner with a boxed trait object")

print("Game dual-owner slot, WGPU-first active dispatch, native fallback and isolated Loading owner: PASS")
