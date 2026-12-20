from __future__ import annotations

import argparse
from pathlib import Path


parser = argparse.ArgumentParser()
parser.add_argument("source", type=Path)
root = parser.parse_args().source.resolve()

game_path = root / "crates/horizon-client/src/game.rs"
menu_path = root / "crates/horizon-client/src/game/startup_menu.rs"
gles2_path = root / "crates/horizon-client/src/android/gles2_game_backend.rs"
for path in (game_path, menu_path, gles2_path):
    if not path.is_file():
        raise SystemExit("Missing Game resolution-scale source: " + str(path))

game = game_path.read_text(encoding="utf-8")
menu = menu_path.read_text(encoding="utf-8")
gles2 = gles2_path.read_text(encoding="utf-8")

if game.count("fn set_world_post(") != 2:
    raise SystemExit("Expected exactly one GameRendererBackend declaration and one WGPU implementation")
trait_start = game.index("pub(crate) trait GameRendererBackend:")
trait_end = game.index("impl GameRendererBackend for Renderer {", trait_start)
trait = game[trait_start:trait_end]
if "fn set_world_post(\n        &mut self,\n        scale: f32,\n        fxaa: bool,\n        taa: bool,\n        upscaling_ratio: f32,\n    ) -> bool;" not in trait:
    raise SystemExit("GameRendererBackend must expose the applied/not-applied world-post capability")

wgpu_start = game.index("impl GameRendererBackend for Renderer {")
wgpu_end = game.find("\nimpl ", wgpu_start + 1)
wgpu = game[wgpu_start:wgpu_end if wgpu_end >= 0 else len(game)]
wgpu_method = """    fn set_world_post(
        &mut self,
        scale: f32,
        fxaa: bool,
        taa: bool,
        upscaling_ratio: f32,
    ) -> bool {
        Renderer::set_world_post(self, scale, fxaa, taa, upscaling_ratio);
        true
    }
"""
if wgpu.count(wgpu_method) != 1:
    raise SystemExit("WGPU must forward scale/fxaa/taa/upscaling_ratio unchanged and report applied")

if gles2.count("fn set_world_post(") != 1:
    raise SystemExit("Expected exactly one GLES2 world-post implementation")
gles2_start = gles2.index("impl GameRendererBackend for Gles2GameBackend {")
gles2_impl = gles2[gles2_start:]
gles2_method = """    fn set_world_post(
        &mut self,
        _scale: f32,
        _fxaa: bool,
        _taa: bool,
        _upscaling_ratio: f32,
    ) -> bool {
        // GLES2 has no WGPU world-post pipeline; leave rendering unchanged.
        false
    }
"""
if gles2_impl.count(gles2_method) != 1:
    raise SystemExit("GLES2 must leave world post unchanged and return false (unsupported)")

action_start = menu.index("InGameMenuAction::SetResolutionScale(pct) => {")
action_end = menu.index("\n                    InGameMenuAction::ToggleGameAnimations", action_start)
action = menu[action_start:action_end]
ordered = (
    "self.menu.controls.settings.resolution_scale_percent = clamped;",
    "self.settings.horizon.resolution_scale = clamped;",
    "self.settings.touch = self.menu.controls.settings.clone();",
    "if let Some(r) = self.renderer.as_mut() {",
    "GameRendererBackend::set_world_post(",
    "if !applied {",
    "GameRendererBackend::invalidate_menu_blur(r);",
    "if changed {",
    "let _ = self.menu.controls.settings.save();",
    "self.save_menu_settings();",
)
positions = [action.find(marker) for marker in ordered]
if any(position < 0 for position in positions) or positions != sorted(positions):
    raise SystemExit("SetResolutionScale settings, dispatch, blur invalidation and persistence order changed")
if "\n                        }\n                        if changed {" not in action:
    raise SystemExit("SetResolutionScale persistence must remain outside the optional renderer guard")
if "does not support WGPU world post-processing" not in action:
    raise SystemExit("Unsupported GLES2 result must be surfaced truthfully")
if "r.set_world_post(" in action or "r.invalidate_menu_blur(" in action:
    raise SystemExit("SetResolutionScale still calls concrete Renderer methods")
if action.index("GameRendererBackend::invalidate_menu_blur(r);") < action.index("GameRendererBackend::set_world_post("):
    raise SystemExit("Menu blur invalidation must remain after the world-post attempt")

print("Game SetResolutionScale backend dispatch, WGPU forwarding, GLES2 unsupported result and persistence: PASS")
