#!/usr/bin/env python3
"""Exercise the final polymorphic Game owner, fail-closed GLES2 handoff and split boundary."""
import shutil
import re
import subprocess
import sys
import tempfile
from pathlib import Path

repo = Path(__file__).resolve().parents[1]
patcher = repo / "patches/horizon-078/renderer-game-trait-object.py"
source_root = repo / "upstream/horizon-078"

with tempfile.TemporaryDirectory(prefix="android5-game-trait-object-") as temporary:
    temp = Path(temporary)
    horizon = temp / "horizon-078"
    patch_dir = temp / "patches/horizon-078"
    game_path = horizon / "crates/horizon-client/src/game.rs"
    control_path = horizon / "crates/horizon-client/src/game/control.rs"
    shader_packs_path = horizon / "crates/horizon-client/src/game/shader_packs.rs"
    native_shaders_path = horizon / "crates/horizon-client/src/game/native_shaders.rs"
    backend_path = horizon / "crates/horizon-client/src/android/gles2_game_backend.rs"
    split_path = horizon / "crates/horizon-client/src/game/split.rs"
    split_windows_path = horizon / "crates/horizon-client/src/game/split/windows.rs"
    split_players_path = horizon / "crates/horizon-client/src/game/split/players.rs"
    packs_path = horizon / "crates/horizon-client/src/game/packs.rs"
    game_path.parent.mkdir(parents=True)
    control_path.parent.mkdir(parents=True)
    shader_packs_path.parent.mkdir(parents=True, exist_ok=True)
    backend_path.parent.mkdir(parents=True)
    split_windows_path.parent.mkdir(parents=True, exist_ok=True)
    split_players_path.parent.mkdir(parents=True, exist_ok=True)
    patch_dir.mkdir(parents=True)
    (patch_dir / "game").mkdir()
    shutil.copy2(source_root / "crates/horizon-client/src/game.rs", game_path)
    shutil.copy2(source_root / "crates/horizon-client/src/game/control.rs", control_path)
    shutil.copy2(source_root / "crates/horizon-client/src/game/shader_packs.rs", shader_packs_path)
    shutil.copy2(source_root / "crates/horizon-client/src/game/native_shaders.rs", native_shaders_path)
    shutil.copy2(repo / "patches/horizon-078/game/gles2_game_backend.rs", backend_path)
    shutil.copy2(source_root / "crates/horizon-client/src/game/split.rs", split_path)
    shutil.copy2(source_root / "crates/horizon-client/src/game/split/windows.rs", split_windows_path)
    shutil.copy2(source_root / "crates/horizon-client/src/game/split/players.rs", split_players_path)
    shutil.copy2(source_root / "crates/horizon-client/src/game/packs.rs", packs_path)
    for relative in (
        "loading_finish_backend.rs",
        "renderer_for_backend.rs",
        "gles2_game_backend.rs",
        "split_backend.rs",
    ):
        shutil.copy2(repo / "patches/horizon-078/game" / relative, patch_dir / "game" / relative)
    shutil.copy2(patcher, patch_dir / patcher.name)

    original = game_path.read_text(encoding="utf-8")
    if original.count("renderer: Option<Renderer>,") < 2 or "renderer: Option<Box<dyn GameRendererBackend>>" in original:
        raise SystemExit("fixture must start with the concrete WGPU owner while legacy consumers remain")
    subprocess.run([sys.executable, str(patch_dir / patcher.name), str(horizon)], check=True)
    migrated = game_path.read_text(encoding="utf-8")
    game_start = migrated.find("struct Game<'a> {")
    game_end = migrated.find("\n}", game_start)
    game_owner = migrated[game_start:game_end]
    if "renderer: Option<Box<dyn GameRendererBackend>>" not in game_owner or "renderer: Option<Renderer>," in game_owner:
        raise SystemExit("Game.renderer must be the boxed polymorphic backend owner")
    loading_start = migrated.find("struct Loading {")
    loading_end = migrated.find("\n}", loading_start)
    if "renderer: Option<Renderer>," not in migrated[loading_start:loading_end]:
        raise SystemExit("Loading must retain its separate concrete WGPU fallback renderer")
    if "let renderer: Box<dyn GameRendererBackend>" not in migrated or "self.gles2.take()" not in migrated:
        raise SystemExit("Loading::finish must transfer the already-used EGL Runtime into Game")
    if "renderer.wait_idle();" not in migrated or "renderer.suspend_surface();" not in migrated or "RenderBackend::recreate_surface(previous)" not in migrated:
        raise SystemExit("Loading must drain and fully suspend WGPU before native EGL, with rollback recreation")
    if "drop(backend);" not in migrated or migrated.find("drop(backend);") > migrated.find("Box::new(build_wgpu_renderer!())"):
        raise SystemExit("Failed GLES2 initialization must drop its EGL owner before WGPU fallback")
    guard_at = migrated.find("Android GLES2 world startup is blocked")
    runtime_take_at = migrated.find("self.gles2.take()")
    if guard_at < 0 or runtime_take_at < 0 or guard_at > runtime_take_at:
        raise SystemExit("Loading::finish must keep the native Runtime transfer behind its fail-closed startup guard")
    if "Android GLES2 Game recreation remains disabled until the complete native Frame graph is implemented" not in migrated:
        raise SystemExit("WGPU Game recreation must reject GLES2 until the complete native Frame graph exists")
    renderer_match = re.search(r"fn renderer_for\(\s*&mut self,", migrated)
    if renderer_match is None:
        print("renderer helper lines:", [line for line in migrated.splitlines() if "renderer_for" in line or "new_renderer" in line])
    renderer_for_start = renderer_match.start() if renderer_match else -1
    renderer_for_end = migrated.find("\n    fn apply_settings(", renderer_for_start)
    renderer_for = migrated[renderer_for_start:renderer_for_end]
    factory_start = migrated.find("pub(super) fn build_game_renderer(")
    factory_end = migrated.find("/// The loading screen's renderer:", factory_start)
    factory = migrated[factory_start:factory_end] if factory_start >= 0 and factory_end > factory_start else ""
    if ("Android GLES2 Game startup remains disabled until the complete native Frame graph is implemented" not in factory
            or "Gles2GameBackend::new(runtime, window.clone())" in factory
            or "if api == horizon_client::graphics::GraphicsApi::OpenGl" not in factory):
        raise SystemExit("Empty-owner factory must keep GLES2 Game startup fail-closed until the complete Frame graph exists")
    for marker in (
        "fn renderer_for(",
        ") -> Result<Box<dyn GameRendererBackend>>",
        "self.renderer.as_mut()",
        "GameRendererBackend::recreate(",
        "build_game_renderer(",
    ):
        if marker not in renderer_for:
            raise SystemExit("patcher failed to preserve polymorphic renderer recreation: " + marker + "\n" + renderer_for[:1800])
    if "Gles2GameBackend::new(runtime, window.clone())" in renderer_for:
        raise SystemExit("Game renderer factory must not embed backend selection in the Game helper")
    if "+ GameSplitBackend" not in migrated or "mod split_backend;" not in migrated:
        raise SystemExit("GameRendererBackend must expose the opaque split capability contract")
    if "prepared: Option<horizon_client_render::gfx::PreparedTextures>" not in migrated:
        raise SystemExit("GameRendererBackend::recreate must preserve PreparedTextures for WGPU")
    if "impl GameRendererBackend for Renderer" not in migrated or "fn recreate(" not in migrated:
        raise SystemExit("patcher lost the prepared WGPU backend capability contract")
    trait_start = migrated.find("trait GameRendererBackend:")
    trait_end = migrated.find("\n}\n", trait_start)
    wgpu_start = migrated.find("impl GameRendererBackend for Renderer {")
    wgpu_end = migrated.find("\n}\n", wgpu_start)
    if (trait_start < 0 or trait_end < 0 or wgpu_start < 0 or wgpu_end < 0
            or migrated[trait_start:trait_end].count("fn recreate(") != 1
            or migrated[wgpu_start:wgpu_end].count("fn recreate(") != 1):
        raise SystemExit("trait and WGPU adapter must each own exactly one recreation method")
    migrated_control = control_path.read_text(encoding="utf-8")
    for marker in (
        "super::GameRendererBackend::set_flat_draws(r, true)",
        "super::GameRendererBackend::set_indirect_draws(r, true)",
        "super::GameRendererBackend::set_late_sky(",
        "super::GameRendererBackend::set_settled_terrain(",
        "super::GameRendererBackend::set_static_cutout(",
        "super::GameRendererBackend::set_opaque_terrain(",
        "super::GameRendererBackend::set_section_cull(r, true)",
        "super::GameRendererBackend::set_section_sides(r, true)",
    ):
        if marker not in migrated_control:
            raise SystemExit("control socket debug command is not backend-dispatched: " + marker)
    if "r.multi_draw" in migrated_control or any(
        f"r.{name}(" in migrated_control for name in (
            "set_flat_draws", "flat_draws", "set_indirect_draws", "set_late_sky",
            "set_settled_terrain", "set_static_cutout", "set_opaque_terrain",
            "set_section_cull", "section_cull", "set_section_sides", "section_sides",
        )
    ):
        raise SystemExit("control socket still reads or calls WGPU-only renderer debug state")
    migrated_backend = backend_path.read_text(encoding="utf-8")
    for marker in (
        'Native GLES2 does not support section-draws',
        'Native GLES2 does not support section-indirect',
        'Native GLES2 does not support sky-order',
        'Native GLES2 does not support settled-terrain',
        'Native GLES2 does not support static-cutout',
        'Native GLES2 does not support terrain-passes',
        'Native GLES2 does not support section-cull',
        'Native GLES2 does not support section-sides',
    ):
        if marker not in migrated_backend:
            raise SystemExit("GLES2 must explicitly reject unsupported debug control: " + marker)
    for marker in (
        "fn resource_pack_reload_supported(&self) -> bool",
        "impl GameSplitBackend for Gles2GameBackend {}",
        "self.runtime.suspend(generation)",
        "self.runtime.resume(generation, &self.window)",
        "GameRendererBackend::configure_hud(self, &gui.atlas)",
    ):
        if marker not in migrated_backend:
            raise SystemExit("GLES2 backend lifecycle/policy contract is incomplete: " + marker)
    migrated_split = split_path.read_text(encoding="utf-8")
    for marker in (
        "GameSplitBackend::split_supported(old.as_ref())",
        "GameSplitBackend::split_wait_idle(old.as_mut());",
        "GameSplitBackend::split_take_back(old.as_ref(), &mut main.compositor)",
        "GameSplitBackend::split_restore_compositor(old.as_ref(), &mut main.compositor)",
        "GameSplitBackend::split_wait_in_flight(renderer.as_mut());",
        "GameRendererBackend::recreate(",
    ):
        if marker not in migrated_split:
            raise SystemExit("split.rs is missing object-safe/rollback backend operation: " + marker)
    if "build_renderer(" in migrated_split or "Compositor" in migrated_split and "GameSplitCompositor" not in migrated_split:
        raise SystemExit("split.rs still exposes concrete WGPU renderer/compositor types")
    migrated_windows = split_windows_path.read_text(encoding="utf-8")
    if "GameSplitCompositor" not in migrated_windows or "GameSplitBackend::split_compositor" not in migrated_windows:
        raise SystemExit("split/windows.rs does not use opaque backend compositor operations")
    migrated_players = split_players_path.read_text(encoding="utf-8")
    if migrated_players.index("GameSplitBackend::split_supported(renderer.as_ref())?") > migrated_players.index("let seat = self.free_seat()"):
        raise SystemExit("players::join must reject GLES2 before profile/options writes")
    if "build_renderer(" in migrated_players or "GameRendererBackend::recreate(" not in migrated_players:
        raise SystemExit("players.rs still creates a concrete WGPU guest renderer")
    if "GameSplitBackend::split_wait_idle(renderer.as_mut());" not in migrated_players:
        raise SystemExit("Guest disconnect must drain the renderer before dropping its GPU ownership")
    migrated_packs = packs_path.read_text(encoding="utf-8")
    for marker in (
        "GameRendererBackend::resource_pack_reload_supported",
        "Resource-pack reload is disabled on GLES2",
        "GameRendererBackend::recreate(",
        "Some(textures)",
    ):
        if marker not in migrated_packs:
            raise SystemExit("packs.rs is missing polymorphic WGPU reload/policy behavior: " + marker)
    if "build_renderer(" in migrated_packs or "renderer.config.width" in migrated_packs:
        raise SystemExit("packs.rs still accesses concrete WGPU renderer state")
    loading_impl = migrated.find("impl Loading {")
    loading_draw_start = migrated.find("fn draw(&mut self)", loading_impl)
    loading_finish_start = migrated.find("fn finish(&mut self, loaded: Loaded)", loading_draw_start)
    if loading_impl < 0 or loading_draw_start < 0 or loading_finish_start < 0:
        raise SystemExit("patcher damaged the Loading draw/finish method boundaries")
    loading_draw = migrated[loading_draw_start:loading_finish_start]
    for marker in (
        "renderer.draw_pages_at(generation, &batch, atlas, size, animation_tick)",
        ".and_then(|()| renderer.present(generation))",
        "Horizon GLES2 loading HUD frame failed",
        "let _ = horizon_client::spans::take();",
    ):
        if marker not in loading_draw:
            raise SystemExit("patcher truncated or removed the Android Loading::draw path: " + marker)
    if not loading_draw.rstrip().endswith("}"):
        raise SystemExit("Loading::draw is missing its closing brace after the GLES2 submission")

    before_second_run = {
        game_path: game_path.read_text(encoding="utf-8"),
        control_path: migrated_control,
        shader_packs_path: shader_packs_path.read_text(encoding="utf-8"),
        native_shaders_path: native_shaders_path.read_text(encoding="utf-8"),
        backend_path: migrated_backend,
        patch_dir / "game/gles2_game_backend.rs": (patch_dir / "game/gles2_game_backend.rs").read_text(encoding="utf-8"),
        split_path: migrated_split,
        split_windows_path: migrated_windows,
        split_players_path: migrated_players,
        packs_path: migrated_packs,
        horizon / "crates/horizon-client/src/game/split_backend.rs": (horizon / "crates/horizon-client/src/game/split_backend.rs").read_text(encoding="utf-8"),
    }
    subprocess.run([sys.executable, str(patch_dir / patcher.name), str(horizon)], check=True)
    for path, expected in before_second_run.items():
        if path.read_text(encoding="utf-8") != expected:
            raise SystemExit("second patcher run changed an already-migrated output: " + str(path))

print("Android 5 boxed Game backend, fail-closed GLES2 startup, opaque split boundary, WGPU pack reload and idempotence: PASS")
