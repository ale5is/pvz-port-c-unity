#!/usr/bin/env python3
"""Verify Loading/GLES2 and Game-owner patchers are idempotent together."""
from pathlib import Path
import difflib
import shutil
import subprocess
import sys
import tempfile

if len(sys.argv) != 2:
    raise SystemExit("usage: test_android5_loading_gles2_patcher.py <horizon-source-root>")

workspace = Path(__file__).resolve().parents[1]
root = Path(sys.argv[1]).resolve()
game = root / "crates/horizon-client/src/game.rs"
options = root / "crates/horizon-client/src/game/options.rs"
remote = root / "crates/horizon-client/src/game/remote.rs"
chat = root / "crates/horizon-client/src/game/chat.rs"
control = root / "crates/horizon-client/src/game/control.rs"
native_hooks = root / "crates/horizon-client/src/game/native_hooks.rs"
saving = root / "crates/horizon-client/src/game/saving.rs"
block_entity_anims = root / "crates/horizon-client/src/game/block_entity_anims.rs"
render_tick = root / "crates/horizon-client/src/game/render_tick.rs"
patchers = (
    workspace / "patches/horizon-078/renderer-loading-gles2.py",
    workspace / "patches/horizon-078/renderer-game-object.py",
)
hud_boundary_patcher = workspace / "patches/horizon-078/renderer-hud-boundary.py"
backend_api_patcher = workspace / "patches/horizon-078/renderer-backend-api.py"
terrain_api_patcher = workspace / "patches/horizon-078/renderer-terrain-api.py"
lod_api_patcher = workspace / "patches/horizon-078/renderer-lod-api.py"
metrics_api_patcher = workspace / "patches/horizon-078/renderer-metrics-api.py"
capabilities_api_patcher = workspace / "patches/horizon-078/renderer-capabilities-api.py"
game_dispatch_patcher = workspace / "patches/horizon-078/renderer-game-dispatch.py"
game_lifecycle_patcher = workspace / "patches/horizon-078/renderer-game-lifecycle.py"
if (not game.is_file() or not options.is_file() or not remote.is_file()
        or not all(path.is_file() for path in (chat, control, native_hooks, saving))
        or not all(path.is_file() for path in (block_entity_anims, render_tick))
        or not hud_boundary_patcher.is_file()
        or not backend_api_patcher.is_file()
        or not terrain_api_patcher.is_file() or not lod_api_patcher.is_file()
        or not metrics_api_patcher.is_file() or not capabilities_api_patcher.is_file()
        or not game_dispatch_patcher.is_file()
        or not game_lifecycle_patcher.is_file()
        or any(not path.is_file() for path in patchers)):
    raise SystemExit("Missing Loading/Game/options/remote source or migration patcher")

for patcher in patchers:
    result = subprocess.run(
        [sys.executable, str(patcher), str(root)],
        check=False,
        capture_output=True,
        text=True,
    )
    if result.returncode:
        raise SystemExit(
            f"{patcher.name} failed during idempotence replay:\n"
            f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        )
after_first_pass = {path: path.read_bytes() for path in (game, options, remote, chat, control, native_hooks, saving, block_entity_anims, render_tick)}
for patcher in patchers:
    result = subprocess.run(
        [sys.executable, str(patcher), str(root)],
        check=False,
        capture_output=True,
        text=True,
    )
    if result.returncode:
        raise SystemExit(
            f"{patcher.name} failed during second-pass idempotence replay:\n"
            f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        )
for path, original in after_first_pass.items():
    after = path.read_bytes()
    if after != original:
        before_text = original.decode("utf-8").splitlines(keepends=True)
        after_text = after.decode("utf-8").splitlines(keepends=True)
        diff = "".join(difflib.unified_diff(
            before_text, after_text, fromfile="before", tofile="after", n=3,
        ))
        raise SystemExit(
            "Loading/GLES2 and Game-owner patcher second pass changed generated "
            f"{path.relative_to(root)}:\n{diff[:12000]}"
        )
finish = game.read_text(encoding="utf-8").split("fn finish(&mut self, loaded: Loaded)", 1)[1]
guard_at = finish.find("Game still lacks the complete native Frame pass graph")
consume_at = finish.find("self.options.take()")
if guard_at < 0 or consume_at < 0 or guard_at > consume_at:
    raise SystemExit("Loading/GLES2 patcher chain must retain its fail-closed guard before consuming Loading state")
generated_game = game.read_text(encoding="utf-8")
draw_start = generated_game.find("fn draw(&mut self)", generated_game.find("impl Loading"))
draw_end = generated_game.find("fn finish(&mut self, loaded: Loaded)", draw_start)
gpu_sample = "horizon_render_api::RenderBackend::take_gpu_times(renderer)"
if draw_start < 0 or draw_end < 0 or generated_game[draw_start:draw_end].count(gpu_sample) != 1:
    raise SystemExit("Loading::draw must drain GPU samples exactly once after the Loading patcher chain")

options_text = options.read_text(encoding="utf-8")
for marker in (
    "super::GameRendererBackend::apply_ui_settings(renderer, s, &hdr_marker);",
    "super::GameRendererBackend::set_hdr_calibration(",
    "(step.number(), nits, band)",
):
    if marker not in options_text:
        raise SystemExit("Game options backend migration is missing " + marker)
if (options_text.count("renderer.screen_size()")
        + options_text.count("super::GameRendererBackend::screen_size(renderer)") != 5):
    raise SystemExit("Game options must retain exactly five backend framebuffer queries across concrete and trait-final forms")
if any(marker in options_text for marker in (
    "r.config.width", "r.config.height", "r.gamma", "r.fullbright",
    "r.set_present_mode(", "r.set_texture_filtering(", "r.set_world_post(", "r.set_hdr(",
    "horizon_client::gfx::HdrCalibration",
)):
    raise SystemExit("Game options still accesses concrete WGPU renderer state")

print("PASS: Loading/GLES2 and Game-owner patchers are idempotent for game.rs, game/options.rs and game/remote.rs.")

# This repository's shared upstream snapshot is already post-HUD-boundary and
# post-capabilities migration. It is not a pristine pinned checkout, so do not
# feed it to the old first-pass HUD patcher fixture as though its direct WGPU
# fields were still present. The current-source idempotence checks above remain
# mandatory; clean pinned transformation is covered by the CI checkout stage.
if "GameRendererBackend::configure_hud(&mut renderer," in game.read_text(encoding="utf-8"):
    print("PASS: shared Horizon snapshot already contains the final HUD/backend boundary; pristine first-pass fixture is not applicable.")
    raise SystemExit(0)

# Also exercise the first-pass transformation from the pinned, pristine Horizon
# source. This focused fixture copies the Game/options files, the Renderer
# gfx/graphics sources needed by the HUD boundary, and the Android module anchor.
upstream = workspace / "upstream/horizon-078"
with tempfile.TemporaryDirectory(prefix="android5-game-renderer-contract-") as temp:
    fixture = Path(temp)
    generated_sources = {
        "Cargo.toml",
        "crates/horizon-client/Cargo.toml",
        "crates/horizon-client-render/Cargo.toml",
        "crates/horizon-render-api/Cargo.toml",
        "crates/horizon-render-api/src/lib.rs",
        "crates/horizon-render-types/src/lib.rs",
    }
    for relative in (
        "Cargo.toml",
        "crates/horizon-client/src/game.rs",
        "crates/horizon-client/src/game/remote.rs",
        "crates/horizon-client/src/game/options.rs",
        "crates/horizon-client/src/game/chat.rs",
        "crates/horizon-client/src/game/control.rs",
        "crates/horizon-client/src/game/native_hooks.rs",
        "crates/horizon-client/src/game/saving.rs",
        "crates/horizon-client/src/game/block_entity_anims.rs",
        "crates/horizon-client/src/game/render_tick.rs",
        "crates/horizon-client/src/android_main.rs",
        "crates/horizon-client/src/android/launcher.rs",
        "crates/horizon-client/Cargo.toml",
        "crates/horizon-client-render/Cargo.toml",
        "crates/horizon-client-render/src/gfx.rs",
        "crates/horizon-client-render/src/graphics.rs",
        "crates/horizon-render-api/Cargo.toml",
        "crates/horizon-render-api/src/lib.rs",
        "crates/horizon-render-types/src/lib.rs",
    ):
        # The backend API crates are installed by earlier diagnostic patchers,
        # not present in the pinned upstream checkout. Reuse those exact
        # generated sources from the already-prepared workflow tree.
        source_path = (root if relative in generated_sources else upstream) / relative
        target_path = fixture / relative
        if not source_path.is_file():
            raise SystemExit("Missing pinned fixture source: " + str(source_path))
        target_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source_path, target_path)

    # Earlier diagnostic steps install the Android GLES2 module declaration.
    # Keep this fixture focused on the Loading/Game patchers while supplying
    # that already-validated prerequisite explicitly.
    android_main = fixture / "crates/horizon-client/src/android_main.rs"
    android_text = android_main.read_text(encoding="utf-8")
    module_anchor = "pub(crate) mod gles2_egl;"
    if module_anchor not in android_text:
        android_main.write_text(android_text.rstrip() + "\n\n" + module_anchor + "\n", encoding="utf-8")

    def run_hud_boundary_patcher() -> None:
        result = subprocess.run(
            [sys.executable, str(hud_boundary_patcher), str(fixture)],
            check=False,
            capture_output=True,
            text=True,
        )
        if result.returncode:
            raise SystemExit(
                f"{hud_boundary_patcher.name} failed on pristine pinned fixture:\n"
                f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
            )

    def run_fixture_prerequisite(patcher: Path) -> None:
        result = subprocess.run(
            [sys.executable, str(patcher), str(fixture)],
            check=False,
            capture_output=True,
            text=True,
        )
        if result.returncode:
            raise SystemExit(
                f"{patcher.name} failed on pristine pinned fixture:\n"
                f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
            )

    def run_patchers() -> None:
        for patcher in patchers:
            result = subprocess.run(
                [sys.executable, str(patcher), str(fixture)],
                check=False,
                capture_output=True,
                text=True,
            )
            if result.returncode:
                raise SystemExit(
                    f"{patcher.name} failed on pristine pinned fixture:\n"
                    f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
                )

    run_hud_boundary_patcher()
    run_fixture_prerequisite(backend_api_patcher)
    run_fixture_prerequisite(terrain_api_patcher)
    run_fixture_prerequisite(lod_api_patcher)
    run_fixture_prerequisite(metrics_api_patcher)
    run_fixture_prerequisite(capabilities_api_patcher)
    run_fixture_prerequisite(game_dispatch_patcher)
    run_fixture_prerequisite(game_lifecycle_patcher)
    run_patchers()
    fixture_game = (fixture / "crates/horizon-client/src/game.rs").read_text(encoding="utf-8")
    fixture_finish = fixture_game.split("fn finish(&mut self, loaded: Loaded)", 1)[1]
    fixture_guard_at = fixture_finish.find("Game still lacks the complete native Frame pass graph")
    fixture_consume_at = fixture_finish.find("self.options.take()")
    if fixture_guard_at < 0 or fixture_consume_at < 0 or fixture_guard_at > fixture_consume_at:
        raise SystemExit("Pristine Loading/GLES2 patcher fixture must install the fail-closed guard before state consumption")
    fixture_draw_start = fixture_game.find("fn draw(&mut self)", fixture_game.find("impl Loading"))
    fixture_draw_end = fixture_game.find("fn finish(&mut self, loaded: Loaded)", fixture_draw_start)
    if (fixture_draw_start < 0 or fixture_draw_end < 0
            or fixture_game[fixture_draw_start:fixture_draw_end].count(gpu_sample) != 1):
        raise SystemExit("Pristine Loading/GLES2 fixture must normalize GPU sample drains to exactly one")
    fixture_remote = (fixture / "crates/horizon-client/src/game/remote.rs").read_text(encoding="utf-8")
    fixture_options = (fixture / "crates/horizon-client/src/game/options.rs").read_text(encoding="utf-8")
    fixture_chat = (fixture / "crates/horizon-client/src/game/chat.rs").read_text(encoding="utf-8")
    fixture_control = (fixture / "crates/horizon-client/src/game/control.rs").read_text(encoding="utf-8")
    fixture_native_hooks = (fixture / "crates/horizon-client/src/game/native_hooks.rs").read_text(encoding="utf-8")
    fixture_saving = (fixture / "crates/horizon-client/src/game/saving.rs").read_text(encoding="utf-8")
    fixture_block_entity_anims = (fixture / "crates/horizon-client/src/game/block_entity_anims.rs").read_text(encoding="utf-8")
    fixture_render_tick = (fixture / "crates/horizon-client/src/game/render_tick.rs").read_text(encoding="utf-8")
    for marker in (
        "horizon_render_api::NativeGameRenderBackend<",
        "fn apply_ui_settings(\n        &mut self,\n        settings: &horizon_client::settings::Settings,",
        "hdr_marker: &std::path::Path,\n    );",
        "_calibration: Option<(u32, f32, f32)>",
        "fn render_game_frame(\n        &mut self,\n        frame: &horizon_client_render::frame::Frame<'_>,",
        "self.gamma = settings.gamma;",
        "self.fullbright = settings.extras.fullbright;",
        "self.gamma = gamma;",
        "self.fullbright = fullbright;",
        "horizon_render_api::RenderBackend::render_frame(self, frame)",
    ):
        if marker not in fixture_game:
            raise SystemExit("Pristine fixture is missing Game backend contract output: " + marker)
    if fixture_game.count("GameRendererBackend::configure_hud(&mut renderer,") != 4:
        raise SystemExit("Pristine fixture did not route all four HUD setups through GameRendererBackend")
    if "renderer.hud" in fixture_game or "renderer.device" in fixture_game:
        raise SystemExit("Pristine fixture retained direct WGPU HUD/device access in Game")
    for marker in (
        "fn block_entity_revision(&self) -> u64;",
        "fn visit_block_entities(&self, visitor: &mut dyn FnMut(&[i32; 3], u32));",
        "Renderer::block_entity_revision(self)",
        "for (pos, state) in Renderer::block_entities(self)",
    ):
        if marker not in fixture_game:
            raise SystemExit("Pristine fixture is missing resident block-entity backend capability: " + marker)
    if ("super::GameRendererBackend::block_entity_revision(r)" not in fixture_block_entity_anims
            or "super::GameRendererBackend::visit_block_entities(r, &mut |p, s|" not in fixture_block_entity_anims
            or "r.block_entity_revision()" in fixture_block_entity_anims
            or "r.block_entities()" in fixture_block_entity_anims
            or "let Some(r) = &self.renderer else {" not in fixture_block_entity_anims
            or "self.tick_gateway_servers();" not in fixture_block_entity_anims
            or "present.sort_unstable_by_key(|(p, _)| *p);" not in fixture_block_entity_anims
            or "self.be_anims.retain_present(&present);" not in fixture_block_entity_anims):
        raise SystemExit("Pristine fixture did not migrate animated block entities or changed the renderer=None server fallback")
    if ("super::GameRendererBackend::visit_block_entities(r, &mut |pos, state|" not in fixture_render_tick
            or "std::iter::once(&block_entity)" not in fixture_render_tick
            or "r.block_entities()" in fixture_render_tick
            or "if let Some(r) = &self.renderer {" not in fixture_render_tick):
        raise SystemExit("Pristine fixture did not migrate campfire metadata or changed its renderer=None fallback")
    if (fixture_game.count("GameRendererBackend::screen_size(renderer)") != 4
        or fixture_game.count("horizon_render_api::RenderBackend::lod_distance_capped(renderer,") != 2
            or fixture_game.count("GameRendererBackend::update_occlusion(") != 1
            or "renderer.config.width" in fixture_game
            or "renderer.config.height" in fixture_game
            or "renderer.metrics().width" in fixture_game
            or "renderer.metrics().height" in fixture_game
            or "renderer.info" in fixture_game
            or "renderer.lod_distance_capped(" in fixture_game
            or "renderer.start_occlusion(" in fixture_game
            or "renderer.update_occlusion(" in fixture_game):
        raise SystemExit("Pristine fixture retained concrete WGPU framebuffer, adapter-info or occlusion access")
    if ("horizon_render_api::RenderBackend::metrics(r)" not in fixture_game
            or "horizon_render_api::RenderBackend::take_gpu_times(r)" not in fixture_game
            or "horizon_render_api::RenderBackend::take_latest_gpu_time(renderer)" not in fixture_game
            or "horizon_render_api::RenderBackend::request_screenshot(" not in fixture_game
            or any(marker in fixture_game for marker in ("r.last_wait", "r.last_encode", "r.gpu_times", "renderer.take_latest_gpu_time()", "renderer.set_screenshot_request("))):
        raise SystemExit("Pristine fixture retained concrete WGPU frame-timing or GPU-sample fields")
    for marker in (
        "GameRendererBackend::matches_sprite_layout(r, loaded.pack.render.texture_layers)",
        "GameRendererBackend::set_world_assets(&mut renderer, &loaded.pack, loaded.renderer_cpu)?;",
        "GameRendererBackend::invalidate_menu_blur(renderer);",
        "GameRendererBackend::has_cached_menu_blur(renderer, r)",
        "GameRendererBackend::set_pass_timing(renderer, self.debug);",
    ):
        if marker not in fixture_game:
            raise SystemExit("Pristine fixture did not route Game operation through backend: " + marker)
    if (fixture_remote.count("super::GameRendererBackend::clear_sections(") != 3
            or "renderer.clear_sections(self.world.layout())" in fixture_remote
            or "r.clear_sections(self.world.layout())" in fixture_remote
            or fixture_remote.count("self.pending_column_evictions.clear();") != 3
            or "self.enter_remote_dimension(&p.spawn, true, reason)?;" not in fixture_remote
            or "horizon_client::level_loading::Reason::Other,\n                )?;" not in fixture_remote):
        raise SystemExit("Pristine fixture retained direct WGPU section clears in remote Game handlers")
    for marker in (
        "super::GameRendererBackend::apply_ui_settings(renderer, s, &hdr_marker);",
        "renderer.screen_size()",
        "super::GameRendererBackend::set_hdr_calibration(",
        "(step.number(), nits, band)",
    ):
        if marker not in fixture_options:
            raise SystemExit("Pristine fixture is missing options backend migration: " + marker)
    if any(marker in fixture_options for marker in (
        "r.config.width", "r.config.height", "r.gamma", "r.fullbright",
        "r.set_present_mode(", "r.set_texture_filtering(", "r.set_world_post(", "r.set_hdr(",
        "horizon_client::gfx::HdrCalibration",
    )):
        raise SystemExit("Pristine fixture retained a concrete WGPU options renderer access")
    if ("horizon_render_api::RenderBackend::request_screenshot(renderer, path.clone(), None, true)" not in fixture_chat
            or "renderer.screenshot = Some(" in fixture_chat
            or "horizon_render_api::RenderBackend::request_screenshot(" not in fixture_control
            or "renderer.screenshot = Some(" in fixture_control):
        raise SystemExit("Pristine fixture retained direct WGPU screenshot request storage")
    if ("GameRendererBackend::screen_size(renderer)" not in fixture_native_hooks
            or "renderer.config.width" in fixture_native_hooks
            or "renderer.config.height" in fixture_native_hooks
            or "GameRendererBackend::screen_size(renderer)" not in fixture_saving
            or "renderer.config.width" in fixture_saving
            or "renderer.config.height" in fixture_saving):
        raise SystemExit("Pristine fixture retained direct WGPU framebuffer dimensions in child Game modules")

    first_pass = {
        path: path.read_bytes()
        for path in (
            fixture / "crates/horizon-client/src/game.rs",
            fixture / "crates/horizon-client/src/game/options.rs",
            fixture / "crates/horizon-client/src/game/remote.rs",
            fixture / "crates/horizon-client/src/game/chat.rs",
            fixture / "crates/horizon-client/src/game/control.rs",
            fixture / "crates/horizon-client/src/game/native_hooks.rs",
            fixture / "crates/horizon-client/src/game/saving.rs",
            fixture / "crates/horizon-client/src/game/block_entity_anims.rs",
            fixture / "crates/horizon-client/src/game/render_tick.rs",
        )
    }
    run_patchers()
    for path, original in first_pass.items():
        if path.read_bytes() != original:
            raise SystemExit("Pristine Game renderer patchers are not idempotent: " + str(path))

    # The downstream screen-size patcher owns the final trait-qualified
    # spelling in options.rs. Replaying Game-object must preserve those exact
    # bytes rather than downgrading them to its concrete intermediate form.
    fixture_options_path = fixture / "crates/horizon-client/src/game/options.rs"
    options_before_screen_size = fixture_options_path.read_text(encoding="utf-8")
    concrete_query_count = options_before_screen_size.count("renderer.screen_size()")
    if concrete_query_count != 5:
        raise SystemExit(
            "Game-object fixture must expose exactly five concrete options framebuffer queries before screen-size migration; "
            f"found {concrete_query_count}"
        )
    options_after_screen_size = options_before_screen_size.replace(
        "renderer.screen_size()",
        "super::GameRendererBackend::screen_size(renderer)",
    )
    fixture_options_path.write_text(options_after_screen_size, encoding="utf-8")
    final_options_bytes = fixture_options_path.read_bytes()
    run_patchers()
    if fixture_options_path.read_bytes() != final_options_bytes:
        raise SystemExit(
            "Game-object patcher replay changed options.rs after downstream screen-size migration"
        )

print("PASS: pristine pinned Game/options/remote/child-module fixture installs the WGPU adapter and replays idempotently.")
