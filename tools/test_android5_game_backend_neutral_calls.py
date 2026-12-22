#!/usr/bin/env python3
"""Verify Game's chunk debug line uses optional backend-neutral metrics."""
from __future__ import annotations

import hashlib
import pathlib
import shutil
import subprocess
import sys
import tempfile


ROOT = pathlib.Path(__file__).resolve().parents[1]
SOURCE = ROOT / "upstream/horizon-078"
PATCHER = ROOT / "patches/horizon-078/renderer-game-trait-object.py"
NATIVE_SHADOW = ROOT / "patches/horizon-078/renderer-game-native-shadow.py"
NATIVE_SLOT = ROOT / "patches/horizon-078/renderer-game-native-slot.py"
ACTIVE_ENTITIES = ROOT / "patches/horizon-078/renderer-game-active-entities.py"
FILES = (
    "crates/horizon-client/src/game.rs",
    "crates/horizon-client/src/game/debug_lines.rs",
    "crates/horizon-client/src/game/control.rs",
    "crates/horizon-client/src/android/gles2_game_backend.rs",
    "crates/horizon-client/src/game/shader_packs.rs",
    "crates/horizon-client/src/game/native_shaders.rs",
    "crates/horizon-client/src/game/options.rs",
    "crates/horizon-client/src/game/remote.rs",
    "crates/horizon-client/src/game/chat.rs",
    "crates/horizon-client/src/game/native_hooks.rs",
    "crates/horizon-client/src/game/saving.rs",
    "crates/horizon-client/src/game/block_entity_anims.rs",
    "crates/horizon-client/src/game/render_tick.rs",
    "crates/horizon-client/src/game/android_input.rs",
    "crates/horizon-client/src/game/debug_keys.rs",
    "crates/horizon-client/src/game/android_bundled/smartf3/native.rs",
    "crates/horizon-render-api/src/lib.rs",
    "crates/horizon-client/src/android/gles2_egl.rs",
)


def require(condition: bool, message: str) -> None:
    if not condition:
        raise SystemExit("FAIL: " + message)


def digest(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="android5-game-debug-metrics-") as temp:
        target = pathlib.Path(temp)
        for relative in FILES:
            destination = target / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(SOURCE / relative, destination)

        command = [sys.executable, str(PATCHER), str(target)]
        first = subprocess.run(command, capture_output=True, text=True)
        require(first.returncode == 0,
                "Game renderer patcher rejected debug-metrics fixture: " + first.stdout + first.stderr)
        for patcher in (NATIVE_SHADOW, NATIVE_SLOT, ACTIVE_ENTITIES):
            result = subprocess.run(
                [sys.executable, str(patcher), str(target)],
                capture_output=True,
                text=True,
            )
            require(result.returncode == 0,
                    "Game backend fixture prerequisite rejected its source: " + result.stdout + result.stderr)

        debug_lines = (target / FILES[1]).read_text(encoding="utf-8")
        start = debug_lines.index("    fn debug_chunk_render_line(")
        end = debug_lines.index("\n    fn debug_entity_render_line(", start)
        chunk_line = debug_lines[start:end]
        require("horizon_render_api::RenderBackend::metrics(r).drawn_sections" in chunk_line,
                "chunk diagnostics must read the backend-neutral optional section count")
        require('map_or_else(|| "?".to_owned(), |count| count.to_string())' in chunk_line,
                "unavailable native section counts must render as ? rather than a fabricated zero")
        require("r.drawn_sections" not in chunk_line,
                "chunk diagnostics still read the concrete WGPU Renderer field")

        saving = (target / "crates/horizon-client/src/game/saving.rs").read_text(encoding="utf-8")
        saving_start = saving.index("    pub(super) fn render_closing_save(")
        saving_end = saving.index("\n    }", saving_start)
        saving_frame = saving[saving_start:saving_end]
        require("let screen_size = super::GameRendererBackend::screen_size(renderer);" in saving_frame,
                "saving HUD must use the backend's current framebuffer size")
        require("super::GameRendererBackend::render_game_frame(" in saving_frame,
                "saving screen must submit through the HUD-aware backend frame contract")
        require("&loading_frame(&hud)" in saving_frame and "&hud" in saving_frame and "&self.gui.atlas" in saving_frame,
                "saving frame must preserve its loading frame, HUD batch and atlas")
        require("self.settings.gamma" in saving_frame and "self.settings.extras.fullbright" in saving_frame and "screen_size" in saving_frame,
                "saving frame must preserve live gamma/fullbright/framebuffer inputs")
        require("renderer.render(" not in saving_frame and "RenderBackend::render_frame" not in saving_frame,
                "saving frame must not bypass the HUD-aware backend or use the unsupported generic GLES2 path")

        debug_keys = (target / "crates/horizon-client/src/game/debug_keys.rs").read_text(encoding="utf-8")
        system_start = debug_keys.index("pub(super) fn debug_system_lines(")
        system_end = debug_keys.index("\n    /// `DebugEntryTps`", system_start)
        system_specs = debug_keys[system_start:system_end]
        require("GameRendererBackend::system_info(r, self.settings.horizon.hdr)" in system_specs,
                "F3 System Specs must use the cheap adapter identity snapshot")
        require("GameRendererBackend::diagnostics(r)" not in system_specs and "r.info" not in system_specs,
                "F3 System Specs must not access concrete WGPU fields or allocator-heavy diagnostics")
        performance_start = debug_keys.index("pub(super) fn debug_performance_lines(")
        performance_end = debug_keys.index("\n    /// `DebugEntrySystemSpecs`", performance_start)
        performance_lines = debug_keys[performance_start:performance_end]
        require("GameRendererBackend::indirect_draws(r)" in performance_lines and 'Err(_) => "unknown"' in performance_lines,
                "F3 must report unknown, not naive, when indirect-draw state is unsupported")
        require("r.multi_draw" not in performance_lines,
                "F3 performance must not read concrete WGPU multi-draw state")
        fps_start = debug_keys.index("pub(super) fn debug_fps_line(")
        fps_end = debug_keys.index("\n    /// `DebugEntrySimplePerformanceImpactors`", fps_start)
        fps_line = debug_keys[fps_start:fps_end]
        require("super::GameRendererBackend::present_mode_label(r)" in fps_line
                and all(marker not in fps_line for marker in ("r.config.present_mode", "wgpu::PresentMode")),
                "F3 FPS line must use the backend present-mode label")
        require("super::GameRendererBackend::lightmap_pixels(r)" in debug_keys
                and "&r.lightmap_pixels" not in debug_keys,
                "F3 lightmap chart must use optional borrowed backend pixels")
        system_block_start = debug_lines.index('"system_specs" => {')
        system_block_end = debug_lines.index('\n                "tps" =>', system_block_start)
        system_block = debug_lines[system_block_start:system_block_end]
        require("if self.debug" in system_block and "GameRendererBackend::shader_pass_times(r)" in system_block,
                "F3 shader timings must be optional and queried only while the overlay is enabled")
        require("r.shader_pass_times()" not in system_block,
                "F3 debug-lines must not call concrete WGPU shader timing")
        smartf3 = (target / FILES[15]).read_text(encoding="utf-8")
        smart_system_start = smartf3.index("fn smartf3_system(&self, framebuffer: [i32; 2]) -> sf::System {")
        smart_system_end = smartf3.index("\n    /// `simple_performance_impactors`", smart_system_start)
        smart_system = smartf3[smart_system_start:smart_system_end]
        require("super::super::GameRendererBackend::system_info(r, false)" in smart_system and "r.info" not in smart_system,
                "SmartF3 System Specs must use the backend identity snapshot")
        smart_render_start = smartf3.index("fn smartf3_rendering(&self) -> Vec<String> {")
        smart_render_end = smartf3.index("\n    /// The block at `pos`", smart_render_start)
        smart_rendering = smartf3[smart_render_start:smart_render_end]
        require("super::super::GameRendererBackend::indirect_draws(r)" in smart_rendering and
                "super::super::GameRendererBackend::shader_pass_times(r)" in smart_rendering,
                "SmartF3 rendering must use backend-neutral performance capabilities")
        require("r.multi_draw" not in smart_rendering and "r.shader_pass_times()" not in smart_rendering,
                "SmartF3 rendering must not read concrete WGPU state")
        smart_fps_start = smartf3.index("fn smartf3_fps(&self) -> sf::Fps {")
        smart_fps_end = smartf3.index("\n    /// `DebugEntryTps`", smart_fps_start)
        smart_fps = smartf3[smart_fps_start:smart_fps_end]
        require("super::super::GameRendererBackend::present_mode_label(r)" in smart_fps
                and all(marker not in smart_fps for marker in ("r.config.present_mode", "wgpu::PresentMode")),
                "SmartF3 FPS line must use the backend present-mode label")
        require("super::super::GameRendererBackend::lightmap_pixels(r)" in smartf3
                and "&r.lightmap_pixels" not in smartf3,
                "SmartF3 lightmap chart must use optional borrowed backend pixels")
        runtime = (target / FILES[17]).read_text(encoding="utf-8")
        runtime_getter_start = runtime.index("pub(crate) fn lightmap_pixels(&self) -> Option<&[u8; 1024]>")
        runtime_getter_end = runtime.index("pub(crate) fn update_lightmap(", runtime_getter_start)
        runtime_getter = runtime[runtime_getter_start:runtime_getter_end]
        require("if !self.lightmap_valid" in runtime_getter
                and "self.cached_assets.as_ref()?.lightmap.as_ref().try_into().ok()" in runtime_getter
                and "initialized" not in runtime_getter
                and "glReadPixels" not in runtime_getter,
                "GLES2 Runtime must expose only valid cached CPU lightmap pixels without GL readback")
        runtime_update_start = runtime.index("pub(crate) fn update_lightmap(")
        runtime_update_end = runtime.index("\n    /// Collect and upload the visible terrain animation layers", runtime_update_start)
        runtime_update = runtime[runtime_update_start:runtime_update_end]
        require("lightmap_valid: bool" in runtime and "lightmap_valid: false" in runtime
                and "lightmap_valid = false" not in runtime
                and runtime_update.count("self.lightmap_valid = true;") == 2,
                "GLES2 lightmap cache must begin invalid and become valid only after a successful/equal update")
        require("if assets.lightmap.as_ref() == rgba" in runtime_update
                and runtime_update.index("self.lightmap_valid = true;")
                < runtime_update.index("return Ok(());", runtime_update.index("if assets.lightmap.as_ref() == rgba"))
                and runtime_update.index("self.renderer.update_lightmap(rgba)?;")
                < runtime_update.index("assets.lightmap = replacement;")
                < runtime_update.index("self.lightmap_valid = true;", runtime_update.index("assets.lightmap = replacement;"))
                and "lightmap_valid = false" not in runtime_update,
                "Failed GLES2 lightmap updates must retain the last successful CPU cache")

        # This fixture deliberately stops at the staged Game backend contract:
        # the later Loading handoff patcher has not run here. Assert the
        # fail-closed intermediate state instead of invoking the final-state
        # checker, which correctly requires the completed EGL Runtime transfer.
        game = (target / FILES[0]).read_text(encoding="utf-8")
        loading_start = game.index("    fn finish(&mut self, loaded: Loaded)")
        loading_end = game.index("\n    }\n}\n\n/// The application", loading_start)
        loading_finish = game[loading_start:loading_end]
        require("renderer: Option<Renderer>" in game and "native_backend: Option<Box<dyn GameRendererBackend>>" in game,
                "staged Game must retain the concrete WGPU owner and separate native backend slot")
        require("Android GLES2 world startup is blocked" in loading_finish
                and loading_finish.index("Android GLES2 world startup is blocked") < loading_finish.index("self.options.take()"),
                "staged Loading must remain fail-closed until the later event-thread Runtime handoff patcher")

        replay_paths = (
            FILES[1], "crates/horizon-client/src/game/saving.rs",
            "crates/horizon-client/src/game/android_input.rs",
            "crates/horizon-client/src/game/debug_keys.rs",
            FILES[15],
        )
        first_hashes = {relative: digest(target / relative) for relative in replay_paths}
        second = subprocess.run(command, capture_output=True, text=True)
        require(second.returncode == 0,
                "Game renderer patcher rejected its second backend-neutral pass: " + second.stdout + second.stderr)
        require(first_hashes == {relative: digest(target / relative) for relative in replay_paths},
                "Game renderer patcher changed a backend-neutral debug/saving source on its second pass")

    print("Android 5 Game backend-neutral debug/saving/performance consumers and idempotence: PASS")


if __name__ == "__main__":
    main()
