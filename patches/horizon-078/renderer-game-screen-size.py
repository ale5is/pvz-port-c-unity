#!/usr/bin/env python3
"""Route the audited Game child-module framebuffer reads through its backend API."""
import argparse
from pathlib import Path
import re


parser = argparse.ArgumentParser()
parser.add_argument("source", type=Path)
root = parser.parse_args().source.resolve()
game_dir = root / "crates/horizon-client/src/game"
game_rs = root / "crates/horizon-client/src/game.rs"


def read(path: Path) -> str:
    if not path.is_file():
        raise SystemExit(f"Missing Game screen-size source: {path}")
    return path.read_text(encoding="utf-8")


def replace_exact(
    source: str, old: str, new: str, count: int, label: str,
    intermediates: tuple[str, ...] = (),
) -> str:
    forms = (old, *intermediates, new)
    found = [(form, source.count(form)) for form in forms]
    total = sum(amount for _, amount in found)
    if total != count:
        detail = ", ".join(f"{form!r}={amount}" for form, amount in found)
        raise SystemExit(
            f"{label}: expected {count} pristine/intermediate/migrated callsites, "
            f"found {total}: {detail}"
        )
    for form, amount in found[:-1]:
        if amount:
            source = source.replace(form, new)
    return source


def in_function(
    source: str, function: str, old: str, new: str, count: int, label: str,
    intermediates: tuple[str, ...] = (),
) -> str:
    start = source.find(function)
    if start < 0:
        raise SystemExit(f"{label}: missing function anchor {function!r}")
    end_match = re.search(r"\n    (?:pub(?:\([^)]*\))? )?fn \w+", source[start + len(function):])
    end = start + len(function) + end_match.start() if end_match else len(source)
    body = source[start:end]
    body = replace_exact(body, old, new, count, label, intermediates)
    return source[:start] + body + source[end:]


def in_function_one_of(
    source: str, function: str, alternatives: tuple[str, ...], new: str,
    count: int, label: str,
) -> str:
    start = source.find(function)
    if start < 0:
        raise SystemExit(f"{label}: missing function anchor {function!r}")
    end_match = re.search(r"\n    (?:pub(?:\([^)]*\))? )?fn \w+", source[start + len(function):])
    end = start + len(function) + end_match.start() if end_match else len(source)
    body = source[start:end]
    found = [(old, body.count(old)) for old in alternatives]
    total = sum(amount for _, amount in found)
    if total != count:
        detail = ", ".join(f"{old!r}={amount}" for old, amount in found)
        raise SystemExit(f"{label}: expected {count} exact pristine/intermediate/migrated callsites, found {total}: {detail}")
    for old, amount in found:
        if amount:
            body = body.replace(old, new)
    return source[:start] + body + source[end:]


def in_function_zero_or_expected(
    source: str, function: str, old: str, new: str, count: int, label: str,
) -> str:
    start = source.find(function)
    if start < 0:
        raise SystemExit(f"{label}: missing function anchor {function!r}")
    end_match = re.search(r"\n    (?:pub(?:\([^)]*\))? )?fn \w+", source[start + len(function):])
    end = start + len(function) + end_match.start() if end_match else len(source)
    body = source[start:end]
    found, migrated = body.count(old), body.count(new)
    if found + migrated not in (0, count):
        raise SystemExit(
            f"{label}: expected either no dispatcher callsites or exactly {count} "
            f"pristine/migrated callsites, found pristine={found}, migrated={migrated}"
        )
    body = body.replace(old, new)
    return source[:start] + body + source[end:]


files = {
    name: game_dir / f"{name}.rs"
    for name in (
        "agent", "android_input", "block_editor", "chat", "command_blocks",
        "control", "debug_options", "loom", "mount_menu", "native_hooks", "native_panel",
        "options", "pad_menu", "recipe_book", "remote", "saving", "screens",
        "station_control", "stations", "trading", "tweaks",
    )
}
sources = {name: read(path) for name, path in files.items()}
originals = dict(sources)
game = read(game_rs)
game_original = game

pair = "[r.config.width, r.config.height]"
pair_new = "super::GameRendererBackend::screen_size(r)"
renderer_pair = "[renderer.config.width, renderer.config.height]"

# renderer-hud-boundary.py runs before this patcher. renderer-game-dispatch.py
# and renderer-game-object.py may leave concrete Renderer::screen_size()
# intermediates in Game-owned callsites; this patcher converts those to the
# object-safe GameRendererBackend accessor without changing fallback behavior.
game = in_function_one_of(
    game, "fn capture(",
    (
        "|r| " + pair + ",",
        "|r| r.screen_size(),",
        "|r| GameRendererBackend::screen_size(r),",
        "|r| [horizon_render_api::RenderBackend::metrics(r).width, horizon_render_api::RenderBackend::metrics(r).height],",
    ),
    "|r| GameRendererBackend::screen_size(r),", 1, "Game::capture viewport",
)
game = in_function_one_of(
    game, "pub(super) fn handle_window_event(",
    (
        "winit::dpi::PhysicalSize::new(r.config.width, r.config.height)",
        "winit::dpi::PhysicalSize::new(r.screen_size()[0], r.screen_size()[1])",
        "winit::dpi::PhysicalSize::new(horizon_render_api::RenderBackend::metrics(r).width, horizon_render_api::RenderBackend::metrics(r).height)",
        "{ let [width, height] = GameRendererBackend::screen_size(r); winit::dpi::PhysicalSize::new(width, height) }",
    ),
    "{ let [width, height] = GameRendererBackend::screen_size(r); winit::dpi::PhysicalSize::new(width, height) }",
    1, "Game Android touch-event viewport",
)
game = in_function_one_of(
    game, "fn render(&mut self) -> Result<bool>",
    (
        ".map(|r| [r.config.width, r.config.height])",
        ".map(|r| r.screen_size())",
        ".map(|r| GameRendererBackend::screen_size(r))",
        ".map(|r| [horizon_render_api::RenderBackend::metrics(r).width, horizon_render_api::RenderBackend::metrics(r).height])",
    ),
    ".map(|r| GameRendererBackend::screen_size(r))", 1, "Game render touch viewport",
)
game = in_function_zero_or_expected(
    game, "fn render(&mut self) -> Result<bool>",
    "self.settings.extras.fullbright, renderer.screen_size(),",
    "self.settings.extras.fullbright, GameRendererBackend::screen_size(renderer),",
    6, "Game render_game_frame framebuffer arguments",
)
game = in_function_one_of(
    game, "fn render(&mut self) -> Result<bool>",
    (
        "HudBatch::new(" + renderer_pair + ")",
        "HudBatch::new(renderer.screen_size())",
        "HudBatch::new(GameRendererBackend::screen_size(renderer))",
        "HudBatch::new([horizon_render_api::RenderBackend::metrics(renderer).width, horizon_render_api::RenderBackend::metrics(renderer).height])",
    ),
    "HudBatch::new(GameRendererBackend::screen_size(renderer))",
    4, "Game loading overlays",
)

# Remaining Game-owned input/menu consumers. Keep the renderer-absent behavior
# byte-for-byte: these conversions change only the source of the dimensions.
for function, old, new, count, label, intermediates in (
    ("fn search_tab_hotbar_key(", ".map(|r| [r.config.width, r.config.height])",
     ".map(|r| GameRendererBackend::screen_size(r))", 1, "creative search hotkey viewport",
     (".map(|r| r.screen_size())", ".map(|r| [horizon_render_api::RenderBackend::metrics(r).width, horizon_render_api::RenderBackend::metrics(r).height])")),
    ("fn inventory_hotkey(", ".map(|r| [r.config.width, r.config.height])",
     ".map(|r| GameRendererBackend::screen_size(r))", 1, "inventory hotkey viewport",
     (".map(|r| r.screen_size())", ".map(|r| [horizon_render_api::RenderBackend::metrics(r).width, horizon_render_api::RenderBackend::metrics(r).height])")),
    ("fn inventory_pick_key(", ".map(|r| [r.config.width, r.config.height])",
     ".map(|r| GameRendererBackend::screen_size(r))", 1, "inventory pick viewport",
     (".map(|r| r.screen_size())", ".map(|r| [horizon_render_api::RenderBackend::metrics(r).width, horizon_render_api::RenderBackend::metrics(r).height])")),
    ("fn inventory_drag_move(", "HudBatch::new([r.config.width, r.config.height])",
     "HudBatch::new(GameRendererBackend::screen_size(r))", 1, "inventory drag viewport",
     ("HudBatch::new(r.screen_size())", "HudBatch::new([horizon_render_api::RenderBackend::metrics(r).width, horizon_render_api::RenderBackend::metrics(r).height])")),
    ("fn inventory_target(", "HudBatch::new([r.config.width, r.config.height])",
     "HudBatch::new(GameRendererBackend::screen_size(r))", 1, "inventory target viewport",
     ("HudBatch::new(r.screen_size())", "HudBatch::new([horizon_render_api::RenderBackend::metrics(r).width, horizon_render_api::RenderBackend::metrics(r).height])")),
    ("fn click_inventory(", ".map(|r| [r.config.width, r.config.height])",
     ".map(|r| GameRendererBackend::screen_size(r))", 1, "inventory click viewport",
     (".map(|r| r.screen_size())", ".map(|r| [horizon_render_api::RenderBackend::metrics(r).width, horizon_render_api::RenderBackend::metrics(r).height])")),
    ("fn click_creative(", ".map(|r| [r.config.width, r.config.height])",
     ".map(|r| GameRendererBackend::screen_size(r))", 1, "creative click viewport",
     (".map(|r| r.screen_size())", ".map(|r| [horizon_render_api::RenderBackend::metrics(r).width, horizon_render_api::RenderBackend::metrics(r).height])")),
    ("fn handle_window_event(", "HudBatch::new([r.config.width, r.config.height])",
     "HudBatch::new(GameRendererBackend::screen_size(r))", 2, "window-event cursor viewports",
     ("HudBatch::new(r.screen_size())", "HudBatch::new([horizon_render_api::RenderBackend::metrics(r).width, horizon_render_api::RenderBackend::metrics(r).height])")),
    ("fn handle_window_event(", ".map(|r| [r.config.width, r.config.height])",
     ".map(|r| GameRendererBackend::screen_size(r))", 3, "title/book/sign click viewports",
     (".map(|r| r.screen_size())", ".map(|r| [horizon_render_api::RenderBackend::metrics(r).width, horizon_render_api::RenderBackend::metrics(r).height])")),
    ("fn handle_window_event(", ".map_or([1, 1], |r| [r.config.width, r.config.height])",
     ".map_or([1, 1], |r| GameRendererBackend::screen_size(r))", 2, "advancement/stats click viewports",
     (".map_or([1, 1], |r| r.screen_size())", ".map_or([1, 1], |r| [horizon_render_api::RenderBackend::metrics(r).width, horizon_render_api::RenderBackend::metrics(r).height])")),
    ("fn draw(&mut self)", ".map(|r| [r.config.width, r.config.height])",
     ".map(|renderer| GameRendererBackend::screen_size(renderer))", 1, "Game draw viewport",
     (".map(|renderer| renderer.screen_size())", ".map(|r| [horizon_render_api::RenderBackend::metrics(r).width, horizon_render_api::RenderBackend::metrics(r).height])")),
):
    if function == "fn draw(&mut self)":
        game = in_function_one_of(
            game, function,
            (old, *intermediates, ".map(|renderer| [renderer.config.width, renderer.config.height])", ".map(|renderer| GameRendererBackend::screen_size(renderer))"),
            new, count, label,
        )
    else:
        game = in_function(game, function, old, new, count, label, intermediates)

# Each count is an audited operation in the named Game child module. The
# already-neutralized native_hooks/saving sites are accepted on replay.
counts = {
    "agent": 2, "android_input": 1, "block_editor": 2, "chat": 4, "control": 1,
    "command_blocks": 1, "debug_options": 1, "loom": 1, "mount_menu": 1,
    "native_hooks": 1, "native_panel": 1, "options": 1, "pad_menu": 1,
    "recipe_book": 1, "remote": 1, "saving": 1, "screens": 3,
    "station_control": 1, "stations": 2, "trading": 1, "tweaks": 1,
}

for name, count in counts.items():
    source = sources[name]
    # HUD batches and ordinary [width, height] closures share the same neutral
    # query. Preserve surrounding Option/map_or/early-return behavior verbatim.
    if name == "android_input":
        # The Android surface-size diagnostic is deliberately WGPU telemetry;
        # only the Game touch viewport belongs to this backend query migration.
        old = "winit::dpi::PhysicalSize::new(r.config.width, r.config.height)"
        new = "{ let [width, height] = super::GameRendererBackend::screen_size(r); winit::dpi::PhysicalSize::new(width, height) }"
        source = replace_exact(source, old, new, 1, "android_input touch viewport")
    elif name == "control":
        old = '"size": [r.config.width, r.config.height],'
        if source.count(old) == 1:
            replacement = (
                '"size": d.size,'
                if "GameRendererBackend::diagnostics(r)" in source
                else '"size": super::GameRendererBackend::screen_size(r),'
            )
            source = replace_exact(source, old, replacement, 1, "control diagnostic surface size")
        elif source.count('"size": d.size,') == 1 and "GameRendererBackend::diagnostics(r)" in source:
            # renderer-metrics-api.py has already moved the complete status
            # snapshot behind the backend diagnostics capability.
            pass
        else:
            raise SystemExit("control diagnostic surface size: expected one WGPU or backend-neutral size source")
    elif name == "saving":
        old = "[renderer.config.width, renderer.config.height]"
        new = "super::GameRendererBackend::screen_size(renderer)"
        if source.count(old) == 1:
            source = replace_exact(source, old, new, 1, "saving render_closing_save")
        elif source.count(new) != 1:
            raise SystemExit("saving render_closing_save: expected one pristine or migrated framebuffer query")
    elif name == "options":
        # renderer-game-object.py runs first and may already have converted all
        # five options queries (gui_size plus four input framebuffer casts) to
        # Renderer::screen_size. Accept that exact intermediate form as well as
        # pristine upstream and this patcher's final trait-dispatched form.
        old_pair = pair
        old_cast = "[r.config.width as i32, r.config.height as i32]"
        legacy = "renderer.screen_size()"
        new_r = pair_new
        new_renderer = "super::GameRendererBackend::screen_size(renderer)"
        migrated = source.count(old_pair) + source.count(old_cast) + source.count(legacy)
        migrated += source.count(new_r) + source.count(new_renderer)
        if migrated != 5:
            raise SystemExit(
                "options gui_size/input framebuffer dimensions: expected five "
                f"pristine/intermediate/migrated callsites, found {migrated}"
            )
        source = source.replace(old_pair, new_r)
        source = source.replace(old_cast, "{ let [width, height] = super::GameRendererBackend::screen_size(r); [width as i32, height as i32] }")
        source = source.replace(legacy, new_renderer)
    elif name == "debug_options":
        old_cast = "[r.config.width as i32, r.config.height as i32]"
        new_r = pair_new
        migrated = source.count(pair) + source.count(old_cast) + source.count(new_r)
        if migrated != 2:
            raise SystemExit(
                "debug_options cycle/draw framebuffer dimensions: expected two "
                f"pristine/migrated callsites, found {migrated}"
            )
        source = source.replace(pair, new_r)
        source = source.replace(old_cast, "{ let [width, height] = super::GameRendererBackend::screen_size(r); [width as i32, height as i32] }")
    else:
        source = replace_exact(
            source, pair, pair_new, count,
            f"game/{name}.rs framebuffer reads",
        )
    if name == "agent":
        old = "horizon_client::hud::HudBatch::new(" + pair_new + ").scale"
        # pair replacement above also updates both constructor arguments.
        if source.count(old) != 2:
            raise SystemExit("agent synth_drag/scroll_at: expected two migrated scale reads")
    if name == "native_hooks":
        old = "[renderer.config.width, renderer.config.height]"
        new = "super::GameRendererBackend::screen_size(renderer)"
        if source.count(old) == 1:
            source = replace_exact(source, old, new, 1, "native_hooks screen_view_now")
        elif source.count(new) != 1:
            raise SystemExit("native_hooks screen_view_now: expected one pristine or migrated framebuffer query")
    sources[name] = source

# Startup-menu interactions still belong to Game and must use its backend
# accessor. Missing-resources has a separate renderer owner; packs.rs resizes
# the replacement WGPU renderer from the old WGPU owner's dimensions.
startup_menu = read(game_dir / "startup_menu.rs")
startup_menu_original = startup_menu
startup_menu = replace_exact(
    startup_menu, "map_or([1280, 720], |r| [r.config.width, r.config.height])",
    "map_or([1280, 720], |r| super::GameRendererBackend::screen_size(r))",
    2, "Game startup-menu framebuffer queries",
)

for name, source in sources.items():
    if source != originals[name]:
        files[name].write_text(source, encoding="utf-8")
if startup_menu != startup_menu_original:
    (game_dir / "startup_menu.rs").write_text(startup_menu, encoding="utf-8")
if game != game_original:
    game_rs.write_text(game, encoding="utf-8")

print("Game child-module screen-size reads now use GameRendererBackend::screen_size; renderer=None fallbacks are preserved.")
