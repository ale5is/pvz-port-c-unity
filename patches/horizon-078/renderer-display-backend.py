#!/usr/bin/env python3
"""Route Android display scaling through the object-safe Game backend contract."""
from __future__ import annotations

import argparse
from pathlib import Path
import re


parser = argparse.ArgumentParser()
parser.add_argument("source", type=Path)
root = parser.parse_args().source.resolve()

game = root / "crates/horizon-client/src/game.rs"
display = root / "crates/horizon-client/src/android/display.rs"
android_input = root / "crates/horizon-client/src/game/android_input.rs"
launcher = root / "crates/horizon-client/src/android/launcher.rs"
required = (game, display, android_input, launcher)
missing = [str(path) for path in required if not path.is_file()]
if missing:
    raise SystemExit("Missing display backend source: " + ", ".join(missing))


def replace_once(source: str, old: str, new: str, label: str) -> str:
    if source.count(new) == 1 and source.count(old) == 0:
        return source
    old_count = source.count(old)
    if old_count != 1:
        raise SystemExit(
            f"{label}: expected one pristine anchor or one installed form; "
            f"found pristine={old_count}, installed={source.count(new)}"
        )
    return source.replace(old, new, 1)


game_source = game.read_text(encoding="utf-8")
trait_declarations = list(re.finditer(
    r"(?m)^(?P<indent>[ \t]*)(?P<visibility>pub\(crate\)[ \t]+)?trait GameRendererBackend:",
    game_source,
))
if len(trait_declarations) != 1:
    raise SystemExit(
        "GameRendererBackend visibility anchor: expected one trait declaration, "
        f"found {len(trait_declarations)}"
    )
trait = trait_declarations[0]
if trait.group("visibility") is None:
    insert_at = trait.start("visibility") if trait.start("visibility") >= 0 else trait.start("indent") + len(trait.group("indent"))
    game_source = game_source[:insert_at] + "pub(crate) " + game_source[insert_at:]

display_source = display.read_text(encoding="utf-8")
old_apply = """pub fn apply(
    window: &winit::window::Window,
    renderer: &mut horizon_client::gfx::Renderer,
) -> Result<(), String> {
    if renderer.suspended {
        return Ok(());
    }
    let size = if let Some(size) = desired(window) {
        set_render_size(window, size)?
    } else {
        let size = window.inner_size();
        [size.width, size.height]
    };
    // Some Android firmware updates the native window without delivering a
    // matching Resized event. Reconcile even at 100%, where no scale changes.
    if size[0] > 0 && size[1] > 0 && size != [renderer.config.width, renderer.config.height] {
        renderer.resize(size[0], size[1]);
    }
    Ok(())
}"""
new_apply = """pub fn apply<R>(
    window: &winit::window::Window,
    renderer: &mut R,
) -> Result<(), String>
where
    R: crate::game::GameRendererBackend + ?Sized,
{
    if horizon_render_api::RenderBackend::<horizon_client_render::frame::Frame<'_>>::is_suspended(renderer) {
        return Ok(());
    }
    let size = if let Some(size) = desired(window) {
        set_render_size(window, size)?
    } else {
        let size = window.inner_size();
        [size.width, size.height]
    };
    // Some Android firmware updates the native window without delivering a
    // matching Resized event. Reconcile even at 100%, where no scale changes.
    let current_size = crate::game::GameRendererBackend::screen_size(renderer);
    if size[0] > 0 && size[1] > 0 && size != current_size {
        horizon_render_api::RenderBackend::<horizon_client_render::frame::Frame<'_>>::resize(
            renderer, size[0], size[1],
        );
    }
    Ok(())
}"""
display_source = replace_once(display_source, old_apply, new_apply, "display::apply")

input_source = android_input.read_text(encoding="utf-8")
old_input = """    pub(crate) fn android_apply_display_scale(&mut self) {
        if let (Some(window), Some(renderer)) = (&self.window, &mut self.renderer)
            && let Err(error) = crate::display::apply(window, renderer)
        {
            crate::display::set_scale(crate::display::RenderScale::default());
            log::warn!("Android display scale: {error}");
        }
    }"""
new_input = """    pub(crate) fn android_apply_display_scale(&mut self) {
        if let (Some(window), Some(renderer)) = (&self.window, &mut self.renderer) {
            // Keep this call behind an object-safe boundary: Game may own a
            // concrete WGPU renderer today or a boxed GameRendererBackend later.
            let renderer: &mut dyn super::GameRendererBackend = renderer;
            if let Err(error) = crate::display::apply(window, renderer) {
                crate::display::set_scale(crate::display::RenderScale::default());
                log::warn!("Android display scale: {error}");
            }
        }
    }"""
input_source = replace_once(input_source, old_input, new_input, "android_apply_display_scale")

# Validate the three existing callers before writing anything. Their distinct
# failure policies are intentional and must not be normalized by this patch.
launcher_source = launcher.read_text(encoding="utf-8")
loading_marker = "let _ = crate::display::apply(w, r);"
if launcher_source.count("crate::display::apply(window, renderer)") != 1:
    raise SystemExit("Launcher display::apply callsite changed or is ambiguous")
if game_source.count(loading_marker) != 1:
    raise SystemExit("Loading display::apply callsite changed or is ambiguous")
if input_source.count("crate::display::apply(window, renderer)") != 1:
    raise SystemExit("Game display::apply callsite changed or is ambiguous")

if game_source != game.read_text(encoding="utf-8"):
    game.write_text(game_source, encoding="utf-8")
if display_source != display.read_text(encoding="utf-8"):
    display.write_text(display_source, encoding="utf-8")
if input_source != android_input.read_text(encoding="utf-8"):
    android_input.write_text(input_source, encoding="utf-8")

print("Installed object-safe Android display scaling through GameRendererBackend.")
