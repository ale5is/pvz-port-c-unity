#!/usr/bin/env python3
"""Route the in-game resolution-scale action through GameRendererBackend."""
from __future__ import annotations

import argparse
from pathlib import Path


parser = argparse.ArgumentParser()
parser.add_argument("source", type=Path)
root = parser.parse_args().source.resolve()

game = root / "crates/horizon-client/src/game.rs"
menu = root / "crates/horizon-client/src/game/startup_menu.rs"
gles2 = root / "crates/horizon-client/src/android/gles2_game_backend.rs"
required = (game, menu, gles2)
missing = [str(path) for path in required if not path.is_file()]
if missing:
    raise SystemExit("Missing Game resolution-scale source: " + ", ".join(missing))


def replace_once(source: str, old: str, new: str, label: str) -> str:
    old_count = source.count(old)
    new_count = source.count(new)
    if new_count == 1:
        return source
    if old_count != 1 or new_count != 0:
        raise SystemExit(
            f"{label}: expected one pristine anchor or one installed form; "
            f"found pristine={old_count}, installed={new_count}"
        )
    return source.replace(old, new, 1)


game_source = game.read_text(encoding="utf-8")
menu_source = menu.read_text(encoding="utf-8")
gles2_source = gles2.read_text(encoding="utf-8")

if game_source.count("fn set_world_post(") not in (0, 2):
    raise SystemExit("Game world-post capability is partially installed or duplicated")
if gles2_source.count("fn set_world_post(") not in (0, 1):
    raise SystemExit("GLES2 world-post capability is partially installed or duplicated")
if menu_source.count("GameRendererBackend::set_world_post(") not in (0, 1):
    raise SystemExit("SetResolutionScale world-post dispatch is partially installed or duplicated")

trait_anchor = """    /// Update an optional HDR calibration overlay. Backends without HDR ignore it.
"""
trait_method = """    /// Apply WGPU world post-processing for the in-game resolution scale.
    /// Returns true only when the backend applied the requested settings.
    fn set_world_post(
        &mut self,
        scale: f32,
        fxaa: bool,
        taa: bool,
        upscaling_ratio: f32,
    ) -> bool;

"""
game_source = replace_once(game_source, trait_anchor, trait_method + trait_anchor,
                           "GameRendererBackend::set_world_post declaration")

wgpu_anchor = """    fn native_shadow(&self) -> bool {
        Renderer::native_shadow(self)
    }
"""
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
game_source = replace_once(game_source, wgpu_anchor, wgpu_method + wgpu_anchor,
                           "WGPU GameRendererBackend::set_world_post")

gles2_anchor = """    fn invalidate_menu_blur(&mut self) {
        // GLES2 does not keep a WGPU menu-blur texture cache.
    }
"""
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
gles2_source = replace_once(gles2_source, gles2_anchor, gles2_method + gles2_anchor,
                            "GLES2 GameRendererBackend::set_world_post")

old_action = """                        if let Some(r) = self.renderer.as_mut() {
                            r.set_world_post(
                                clamped as f32 / 100.0,
                                self.settings.horizon.fxaa,
                                self.settings.horizon.taa,
                                self.settings.horizon.upscaling.ratio(),
                            );
                            r.invalidate_menu_blur();
                        }
"""
new_action = """                        if let Some(r) = self.renderer.as_mut() {
                            let applied = super::GameRendererBackend::set_world_post(
                                r,
                                clamped as f32 / 100.0,
                                self.settings.horizon.fxaa,
                                self.settings.horizon.taa,
                                self.settings.horizon.upscaling.ratio(),
                            );
                            if !applied {
                                log::debug!("Active renderer does not support WGPU world post-processing; resolution scale remains saved but is not applied");
                            }
                            super::GameRendererBackend::invalidate_menu_blur(r);
                        }
"""
menu_source = replace_once(menu_source, old_action, new_action,
                           "InGameMenuAction::SetResolutionScale")

# Validate the persistence contract before writing: settings are updated before
# the optional renderer operation and saved after it, exactly as upstream did.
action_start = menu_source.find("InGameMenuAction::SetResolutionScale(pct) => {")
action_end = menu_source.find("\n                    InGameMenuAction::ToggleGameAnimations", action_start)
if action_start < 0 or action_end < 0:
    raise SystemExit("Could not isolate SetResolutionScale action after backend migration")
action = menu_source[action_start:action_end]
ordered = (
    "self.menu.controls.settings.resolution_scale_percent = clamped;",
    "self.settings.horizon.resolution_scale = clamped;",
    "self.settings.touch = self.menu.controls.settings.clone();",
    "GameRendererBackend::set_world_post(",
    "GameRendererBackend::invalidate_menu_blur(r);",
    "if changed {",
    "let _ = self.menu.controls.settings.save();",
    "self.save_menu_settings();",
)
positions = [action.find(marker) for marker in ordered]
if any(position < 0 for position in positions) or positions != sorted(positions):
    raise SystemExit("SetResolutionScale settings, blur invalidation or persistence order changed")
if "\n                        }\n                        if changed {" not in action:
    raise SystemExit("SetResolutionScale persistence must remain outside the optional renderer guard")
if "if !applied" not in action or "does not support WGPU world post-processing" not in action:
    raise SystemExit("SetResolutionScale must truthfully surface an unsupported backend result")

for path, original, updated in (
    (game, game.read_text(encoding="utf-8"), game_source),
    (menu, menu.read_text(encoding="utf-8"), menu_source),
    (gles2, gles2.read_text(encoding="utf-8"), gles2_source),
):
    if updated != original:
        path.write_text(updated, encoding="utf-8", newline="")

print("Installed truthful Game world-post capability for SetResolutionScale.")
