#!/usr/bin/env python3
"""Exercise Game screen-size patching, fail-fast anchors and checker coverage."""
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile


workspace = Path(__file__).resolve().parents[1]
if len(sys.argv) != 2:
    raise SystemExit("usage: test_android5_game_screen_size_patcher.py <horizon-source-root>")
upstream = Path(sys.argv[1]).resolve()
patcher = workspace / "patches/horizon-078/renderer-game-screen-size.py"
checker = workspace / "tools/check_android5_game_screen_size.py"
dispatcher = workspace / "patches/horizon-078/renderer-game-dispatch.py"
game_rel = Path("crates/horizon-client/src/game")
modules = (
    "agent", "android_input", "block_editor", "chat", "command_blocks", "control",
    "debug_options", "loom", "mount_menu", "native_hooks", "native_panel",
    "options", "pad_menu", "recipe_book", "remote", "saving", "screens",
    "station_control", "stations", "trading", "tweaks", "startup_menu",
)


def run(command: list[str], expected: int = 0) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    if result.returncode != expected:
        raise SystemExit(
            f"Unexpected exit {result.returncode} (wanted {expected}): {' '.join(command)}\n"
            f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        )
    return result


def replace_in_function(text: str, anchor: str, old: str, new: str, label: str) -> str:
    start = text.find(anchor)
    if start < 0:
        raise SystemExit(f"Fixture setup missing {label} anchor {anchor!r}")
    next_function = re.search(r"\n    (?:pub(?:\([^)]*\))? )?fn \w+", text[start + len(anchor):])
    end = start + len(anchor) + next_function.start() if next_function else len(text)
    body = text[start:end]
    if body.count(old) != 1:
        raise SystemExit(f"Fixture setup expected one pristine {label}; found {body.count(old)}")
    body = body.replace(old, new, 1)
    return text[:start] + body + text[end:]


def replace_in_function_count(
    text: str, anchor: str, old: str, new: str, count: int, label: str,
) -> str:
    start = text.find(anchor)
    if start < 0:
        raise SystemExit(f"Fixture setup missing {label} anchor {anchor!r}")
    next_function = re.search(r"\n    (?:pub(?:\([^)]*\))? )?fn \w+", text[start + len(anchor):])
    end = start + len(anchor) + next_function.start() if next_function else len(text)
    body = text[start:end]
    if body.count(old) != count:
        raise SystemExit(
            f"Fixture setup expected {count} pristine {label}; found {body.count(old)}"
        )
    body = body.replace(old, new)
    return text[:start] + body + text[end:]


with tempfile.TemporaryDirectory(prefix="android5-game-screen-size-") as temp:
    root = Path(temp)
    target_game = root / "crates/horizon-client/src/game"
    target_game.mkdir(parents=True)
    shutil.copy2(upstream / "crates/horizon-client/src/game.rs", root / "crates/horizon-client/src/game.rs")
    for name in modules:
        shutil.copy2(upstream / game_rel / f"{name}.rs", target_game / f"{name}.rs")

    # Reproduce the exact Game::capture, Game::render touch-size and Android
    # PhysicalSize forms emitted by renderer-hud-boundary.py.
    game_rs = root / "crates/horizon-client/src/game.rs"
    text = game_rs.read_text(encoding="utf-8")
    capture_old = "|r| GameRendererBackend::screen_size(r),"
    capture_new = "|r| [r.config.width, r.config.height],"
    text = replace_in_function(text, "fn capture(", capture_old, capture_new, "Game::capture viewport")
    render_old = ".map(|r| GameRendererBackend::screen_size(r))"
    render_new = ".map(|r| [r.config.width, r.config.height])"
    text = replace_in_function(text, "fn render(&mut self) -> Result<bool>", render_old, render_new, "Game::render touch viewport")
    physical_old = "{ let [width, height] = GameRendererBackend::screen_size(r); winit::dpi::PhysicalSize::new(width, height) }"
    physical_new = "winit::dpi::PhysicalSize::new(r.config.width, r.config.height)"
    if text.count(physical_old) != 1:
        raise SystemExit("Fixture setup expected one pristine Game::handle_window_event PhysicalSize")
    text = text.replace(physical_old, physical_new, 1)
    event_start = text.index("pub(super) fn handle_window_event(")
    event_next = re.search(r"\n    (?:pub(?:\([^)]*\))? )?fn \w+", text[event_start + len("pub(super) fn handle_window_event("):])
    event_end = event_start + len("pub(super) fn handle_window_event(") + event_next.start() if event_next else len(text)
    event_body = text[event_start:event_end]
    cursor_batch_old = "HudBatch::new(GameRendererBackend::screen_size(r))"
    if event_body.count(cursor_batch_old) != 2:
        raise SystemExit(
            "Fixture setup expected both pristine Game::handle_window_event HudBatch viewports; "
            f"found {event_body.count(cursor_batch_old)}"
        )
    screenshot_assignment = "renderer.screenshot = Some(horizon_client::gfx::ScreenshotRequest {"
    if text.count(screenshot_assignment) == 1:
        text = text.replace(screenshot_assignment, "renderer.request_screenshot(horizon_client::gfx::ScreenshotRequest {", 1)
        screenshot_old = """        renderer.request_screenshot(horizon_client::gfx::ScreenshotRequest {
            path,
            size: Some([64, 64]),
            scaled: false,
        });"""
        screenshot_new = """        let _ = horizon_render_api::RenderBackend::request_screenshot(
            renderer,
            path,
            Some([64, 64]),
            false,
        );"""
        if text.count(screenshot_old) != 1:
            raise SystemExit("Fixture setup expected one pristine Game screenshot request")
        text = text.replace(screenshot_old, screenshot_new, 1)
    elif text.count("horizon_render_api::RenderBackend::request_screenshot(") != 1:
        raise SystemExit("Fixture setup expected one pristine or backend-dispatched Game screenshot request")
    game_rs.write_text(text, encoding="utf-8")

    # The real ordered workflow runs renderer-game-dispatch after HUD boundary.
    # Execute that patcher (not a hand-written approximation) so its five
    # loading-frame and one live-frame screen_size arguments are represented.
    api = root / "crates/horizon-render-api/src/lib.rs"
    api.parent.mkdir(parents=True)
    api.write_text(
        "pub trait RenderBackend<Frame> {\n"
        "    fn render_frame(\n"
        "    fn resize(\n"
        "    fn suspend_surface(\n"
        "    fn recreate_surface(\n"
        "    fn release_surface(\n"
        "}\n",
        encoding="utf-8",
    )
    run([sys.executable, str(dispatcher), str(root)])
    text = game_rs.read_text(encoding="utf-8")
    render_start = text.index("fn render(&mut self) -> Result<bool>")
    render_end_match = re.search(r"\n    (?:pub(?:\([^)]*\))? )?fn \w+", text[render_start + len("fn render(&mut self) -> Result<bool>"):])
    render_end = render_start + len("fn render(&mut self) -> Result<bool>") + render_end_match.start()
    render_body = text[render_start:render_end]
    dispatch_arg = "self.settings.extras.fullbright, GameRendererBackend::screen_size(renderer),"
    if render_body.count(dispatch_arg) != 6:
        raise SystemExit("Fixture setup expected six exact renderer-game-dispatch screen-size arguments")

    # renderer-game-object.py migrates the four Game::render loading overlays
    # after HUD-boundary and Game-dispatch transformations.
    overlay_old = "HudBatch::new(GameRendererBackend::screen_size(renderer))"
    overlay_new = "HudBatch::new([renderer.config.width, renderer.config.height])"
    if text.count(overlay_old) == 4:
        text = text.replace(overlay_old, overlay_new)
    elif text.count(overlay_new) != 4:
        raise SystemExit("Fixture setup expected four pristine or migrated renderer-game-object loading overlays")

    # renderer-game-object.py leaves concrete Renderer::screen_size() calls
    # in Game's input, inventory, click, cursor and draw paths. Exercise those
    # exact intermediate forms before the object-safe backend migration.
    for function, old, new, label in (
        ("fn search_tab_hotbar_key(", ".map(|r| GameRendererBackend::screen_size(r))", ".map(|r| [r.config.width, r.config.height])", "creative search hotkey"),
        ("fn inventory_hotkey(", ".map(|r| GameRendererBackend::screen_size(r))", ".map(|r| [r.config.width, r.config.height])", "inventory hotkey"),
        ("fn inventory_pick_key(", ".map(|r| GameRendererBackend::screen_size(r))", ".map(|r| [r.config.width, r.config.height])", "inventory pick"),
        ("fn inventory_drag_move(", "HudBatch::new(GameRendererBackend::screen_size(r))", "HudBatch::new([r.config.width, r.config.height])", "inventory drag"),
        ("fn inventory_target(", "HudBatch::new(GameRendererBackend::screen_size(r))", "HudBatch::new([r.config.width, r.config.height])", "inventory target"),
        ("fn click_inventory(", ".map(|r| GameRendererBackend::screen_size(r))", ".map(|r| [r.config.width, r.config.height])", "inventory click"),
        ("fn click_creative(", ".map(|r| GameRendererBackend::screen_size(r))", ".map(|r| [r.config.width, r.config.height])", "creative click"),
    ):
        text = replace_in_function(text, function, old, new, label)
    text = replace_in_function_count(
        text, "pub(super) fn handle_window_event(",
        "HudBatch::new(GameRendererBackend::screen_size(r))", "HudBatch::new([r.config.width, r.config.height])",
        2, "window-event cursor HudBatch intermediate",
    )
    text = replace_in_function_count(
        text, "pub(super) fn handle_window_event(",
        ".map(|r| GameRendererBackend::screen_size(r))", ".map(|r| [r.config.width, r.config.height])",
        3, "window-event map intermediate",
    )
    text = replace_in_function_count(
        text, "pub(super) fn handle_window_event(",
        ".map_or([1, 1], |r| GameRendererBackend::screen_size(r))",
        ".map_or([1, 1], |r| [r.config.width, r.config.height])", 2,
        "window-event map_or intermediate",
    )
    text = replace_in_function(
        text, "fn draw(&mut self)", ".map(|renderer| GameRendererBackend::screen_size(renderer))",
        ".map(|renderer| [renderer.config.width, renderer.config.height])", "Game draw intermediate",
    )
    game_rs.write_text(text, encoding="utf-8")

    # Model the actual patcher ordering: the Game-object migration may already
    # have neutralized native screen hooks and the save overlay.
    for name, old, new, count in (
        ("native_hooks", "[renderer.config.width, renderer.config.height]", "super::GameRendererBackend::screen_size(renderer)", 1),
        ("native_hooks", "[r.config.width, r.config.height]", "super::GameRendererBackend::screen_size(r)", 1),
        ("saving", "[renderer.config.width, renderer.config.height]", "super::GameRendererBackend::screen_size(renderer)", 1),
    ):
        path = target_game / f"{name}.rs"
        text = path.read_text(encoding="utf-8")
        if text.count(old) == count:
            text = text.replace(old, new)
            path.write_text(text, encoding="utf-8")
        elif text.count(new) != count:
            raise SystemExit(f"Fixture setup expected {count} {old!r} in {path}")

    # renderer-game-object.py also converts all five options.rs queries to
    # Renderer::screen_size before this patcher runs.
    options = target_game / "options.rs"
    text = options.read_text(encoding="utf-8")
    gui_old = "|r| [r.config.width, r.config.height]"
    gui_new = "|renderer| renderer.screen_size()"
    gui_backend = "|renderer| super::GameRendererBackend::screen_size(renderer)"
    if text.count(gui_old) == 1:
        text = text.replace(gui_old, gui_new, 1)
    elif text.count(gui_backend) != 1:
        raise SystemExit("Fixture setup expected one pristine or backend-dispatched GUI-size query")
    framebuffer_old = """map_or([1280, 720], |r| {
            [r.config.width as i32, r.config.height as i32]
        })"""
    framebuffer_new = """map_or([1280, 720], |renderer| {
            let [width, height] = renderer.screen_size();
            [width as i32, height as i32]
        })"""
    if text.count(framebuffer_old) == 4:
        text = text.replace(framebuffer_old, framebuffer_new)
    elif text.count("let [width, height] = super::GameRendererBackend::screen_size(renderer);") != 4:
        raise SystemExit("Fixture setup expected four pristine or backend-dispatched input framebuffer queries")
    options.write_text(text, encoding="utf-8")

    run([sys.executable, str(patcher), str(root)])
    run([sys.executable, str(checker), str(root)])
    # The ordered CI chain checks a clean-upstream intermediate before the
    # later metrics migration may replace this call with RendererDiagnostics.
    # Recreate that exact state from the vendored final snapshot and verify
    # the patcher emits one backend screen_size read in control.rs.
    intermediate = root / "without-control-diagnostics"
    intermediate_game = intermediate / "crates/horizon-client/src/game"
    intermediate_game.mkdir(parents=True)
    shutil.copy2(upstream / "crates/horizon-client/src/game.rs", intermediate / "crates/horizon-client/src/game.rs")
    for name in modules:
        shutil.copy2(upstream / game_rel / f"{name}.rs", intermediate_game / f"{name}.rs")
    control_path = intermediate_game / "control.rs"
    control_text = control_path.read_text(encoding="utf-8")
    diagnostics_line = "        let renderer_diagnostics = self.renderer.as_ref().map(|r| super::GameRendererBackend::diagnostics(r));\n"
    if control_text.count(diagnostics_line) != 1 or control_text.count('"size": d.size,') != 1:
        raise SystemExit("Fixture setup expected one final control diagnostics binding and d.size field")
    control_text = control_text.replace(diagnostics_line, "", 1)
    control_text = control_text.replace('"size": d.size,', '"size": [r.config.width, r.config.height],', 1)
    control_path.write_text(control_text, encoding="utf-8")
    run([sys.executable, str(patcher), str(intermediate)])
    run([sys.executable, str(checker), str(intermediate)])
    intermediate_control = control_path.read_text(encoding="utf-8")
    if intermediate_control.count("super::GameRendererBackend::screen_size(r)") != 1:
        raise SystemExit("FAIL: clean metrics intermediate must migrate control status to one backend screen_size call")
    game_text = game_rs.read_text(encoding="utf-8")
    event_start = game_text.index("pub(super) fn handle_window_event(")
    event_next = re.search(r"\n    (?:pub(?:\([^)]*\))? )?fn \w+", game_text[event_start + len("pub(super) fn handle_window_event("):])
    event_end = event_start + len("pub(super) fn handle_window_event(") + event_next.start() if event_next else len(game_text)
    event_body = game_text[event_start:event_end]
    cursor_batch_new = "HudBatch::new(GameRendererBackend::screen_size(r))"
    if event_body.count(cursor_batch_new) != 2:
        raise SystemExit(
            "FAIL: Game::handle_window_event must migrate both cursor HudBatch viewports; "
            f"found {event_body.count(cursor_batch_new)}"
        )
    if event_body.count("GameRendererBackend::screen_size(r)") != 8:
        raise SystemExit(
            "FAIL: Game::handle_window_event must have eight backend size reads "
            "(PhysicalSize 1 + HudBatch 2 + map 3 + map_or 2)"
        )
    # The checker validates the complete migrated parent/child inventory; the
    # patcher's negative fixtures below exercise missing and extra callsites.
    android_input = (target_game / "android_input.rs").read_text(encoding="utf-8")
    telemetry = '"surface":[r.config.width,r.config.height]'
    if android_input.count(telemetry) != 1:
        raise SystemExit("FAIL: android_input WGPU surface telemetry must remain outside this migration")
    first = {
        path: path.read_bytes()
        for path in (root / "crates/horizon-client/src/game.rs", *target_game.glob("*.rs"))
    }
    run([sys.executable, str(patcher), str(root)])
    for path, content in first.items():
        if path.read_bytes() != content:
            raise SystemExit(f"FAIL: patcher is not idempotent for {path.relative_to(root)}")

    # Removing a required callsite and adding an unexpected one must both fail
    # before the patcher silently accepts a partially changed upstream source.
    agent = target_game / "agent.rs"
    text = agent.read_text(encoding="utf-8")
    marker = "super::GameRendererBackend::screen_size(r)"
    agent.write_text(text.replace(marker, "[1, 1]", 1), encoding="utf-8")
    run([sys.executable, str(patcher), str(root)], expected=1)
    agent.write_text(text + "\n// unexpected callsite\nlet _ = [r.config.width, r.config.height];\n", encoding="utf-8")
    run([sys.executable, str(patcher), str(root)], expected=1)

    # Also exercise pristine upstream directly, independent of the prior
    # renderer-game-object.py intermediate state above.
    pristine = root / "pristine"
    pristine_game = pristine / "crates/horizon-client/src/game"
    pristine_game.mkdir(parents=True)
    shutil.copy2(upstream / "crates/horizon-client/src/game.rs", pristine / "crates/horizon-client/src/game.rs")
    for name in modules:
        shutil.copy2(upstream / game_rel / f"{name}.rs", pristine_game / f"{name}.rs")
    run([sys.executable, str(patcher), str(pristine)])
    run([sys.executable, str(checker), str(pristine)])
    pristine_first = {
        path: path.read_bytes()
        for path in (pristine / "crates/horizon-client/src/game.rs", *pristine_game.glob("*.rs"))
    }
    run([sys.executable, str(patcher), str(pristine)])
    for path, content in pristine_first.items():
        if path.read_bytes() != content:
            raise SystemExit(f"FAIL: pristine patcher is not idempotent for {path.relative_to(pristine)}")

print("PASS: screen-size patcher handles pristine and renderer-game-object intermediate sources, is idempotent, preserves android_input telemetry, and rejects missing/unexpected anchors.")
