#!/usr/bin/env python3
"""Exercise the staged Game backend contract without prematurely boxing WGPU."""
import shutil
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
    backend_path = horizon / "crates/horizon-client/src/android/gles2_game_backend.rs"
    runtime_path = horizon / "crates/horizon-client/src/android/gles2_egl.rs"
    shader_packs_path = horizon / "crates/horizon-client/src/game/shader_packs.rs"
    native_shaders_path = horizon / "crates/horizon-client/src/game/native_shaders.rs"
    debug_lines_path = horizon / "crates/horizon-client/src/game/debug_lines.rs"
    saving_path = horizon / "crates/horizon-client/src/game/saving.rs"
    android_input_path = horizon / "crates/horizon-client/src/game/android_input.rs"
    debug_keys_path = horizon / "crates/horizon-client/src/game/debug_keys.rs"
    smartf3_path = horizon / "crates/horizon-client/src/game/android_bundled/smartf3/native.rs"
    game_path.parent.mkdir(parents=True)
    control_path.parent.mkdir(parents=True)
    backend_path.parent.mkdir(parents=True)
    patch_dir.mkdir(parents=True)
    (patch_dir / "game").mkdir()
    shutil.copy2(source_root / "crates/horizon-client/src/game.rs", game_path)
    shutil.copy2(source_root / "crates/horizon-client/src/game/control.rs", control_path)
    shutil.copy2(source_root / "crates/horizon-client/src/android/gles2_game_backend.rs", backend_path)
    shutil.copy2(source_root / "crates/horizon-client/src/android/gles2_egl.rs", runtime_path)
    shutil.copy2(source_root / "crates/horizon-client/src/game/shader_packs.rs", shader_packs_path)
    shutil.copy2(source_root / "crates/horizon-client/src/game/native_shaders.rs", native_shaders_path)
    shutil.copy2(source_root / "crates/horizon-client/src/game/debug_lines.rs", debug_lines_path)
    shutil.copy2(source_root / "crates/horizon-client/src/game/saving.rs", saving_path)
    shutil.copy2(source_root / "crates/horizon-client/src/game/android_input.rs", android_input_path)
    shutil.copy2(source_root / "crates/horizon-client/src/game/debug_keys.rs", debug_keys_path)
    smartf3_path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source_root / "crates/horizon-client/src/game/android_bundled/smartf3/native.rs", smartf3_path)
    for relative in (
        "loading_finish_backend.rs",
        "renderer_for_backend.rs",
        "gles2_game_backend.rs",
    ):
        shutil.copy2(repo / "patches/horizon-078/game" / relative, patch_dir / "game" / relative)
    shutil.copy2(patcher, patch_dir / patcher.name)

    original = game_path.read_text(encoding="utf-8")
    if original.count("renderer: Option<Renderer>,") < 2 or "renderer: Option<Box<dyn GameRendererBackend>>" in original:
        raise SystemExit("fixture must start with the concrete WGPU owner while legacy consumers remain")
    subprocess.run([sys.executable, str(patch_dir / patcher.name), str(horizon)], check=True)
    migrated = game_path.read_text(encoding="utf-8")
    if "GameRendererBackend::upload_section(renderer, key, mesh, eye_in_section)" not in migrated:
        raise SystemExit("Game section uploads must dispatch through the generation-safe backend contract")
    game_start = migrated.find("struct Game<'a> {")
    game_end = migrated.find("\n}", game_start)
    game_owner = migrated[game_start:game_end]
    if "renderer: Option<Renderer>," not in game_owner or "Box<dyn GameRendererBackend>" in game_owner:
        raise SystemExit("Game must retain concrete WGPU ownership until every legacy consumer is migrated")
    if "let renderer = build_wgpu_renderer!();" not in migrated:
        raise SystemExit("Loading::finish must hand a concrete WGPU renderer to Game")
    renderer_for_start = migrated.find("fn renderer_for(")
    renderer_for_end = migrated.find("\n    fn apply_settings(", renderer_for_start)
    renderer_for = migrated[renderer_for_start:renderer_for_end]
    for marker in (
        "fn renderer_for(\n        &self,",
        ") -> Result<Renderer>",
        "self.renderer.as_ref()",
        "build_renderer(",
    ):
        if marker not in renderer_for:
            raise SystemExit("patcher failed to preserve concrete WGPU renderer recreation: " + marker)
    if "Gles2GameBackend::new(runtime, window.clone())" in renderer_for:
        raise SystemExit("Game renderer recreation must not select GLES2 before all legacy consumers are migrated")
    if "impl GameRendererBackend for Renderer" not in migrated or "fn recreate(" not in migrated:
        raise SystemExit("patcher lost the prepared WGPU backend capability contract")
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
    migrated_shader_packs = shader_packs_path.read_text(encoding="utf-8")
    for marker in (
        "GameRendererBackend::shader_pack_builder(renderer)",
        "build_shader_pack(prepared.post, table)",
        "GameRendererBackend::install_built_shader_pack(",
        "built: super::BuiltShaderPack,",
    ):
        if marker not in migrated_shader_packs:
            raise SystemExit("shader-pack worker is missing object-safe dispatch: " + marker)
    if "renderer.shader_pack_build_context()" in migrated_shader_packs or "renderer.install_built_shader_pack(" in migrated_shader_packs:
        raise SystemExit("shader-pack worker retains a concrete WGPU operation")
    migrated_native_shaders = native_shaders_path.read_text(encoding="utf-8")
    if "GameRendererBackend::set_native_shader_pack(" not in migrated_native_shaders or "renderer.set_native_shader_pack(" in migrated_native_shaders:
        raise SystemExit("native shader-pack installation is not backend-dispatched")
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

    migrated_debug_keys = debug_keys_path.read_text(encoding="utf-8")
    system_start = migrated_debug_keys.index("pub(super) fn debug_system_lines(")
    system_end = migrated_debug_keys.index("\n    /// `DebugEntryTps`", system_start)
    system_specs = migrated_debug_keys[system_start:system_end]
    if "GameRendererBackend::system_info(r, self.settings.horizon.hdr)" not in system_specs:
        raise SystemExit("F3 System Specs must use the cheap adapter identity capability")
    if any(marker in system_specs for marker in ("r.info", "r.hdr_line()", "GameRendererBackend::diagnostics(r)")):
        raise SystemExit("F3 System Specs must not read concrete WGPU or allocator-heavy diagnostics")
    migrated_android_input = android_input_path.read_text(encoding="utf-8")
    performance_start = migrated_android_input.index("pub(super) fn android_performance_context(")
    performance_end = migrated_android_input.index("\n    }", performance_start)
    performance = migrated_android_input[performance_start:performance_end]
    if "GameRendererBackend::diagnostics(r)" not in performance or "r.device." in performance:
        raise SystemExit("Android performance context must use the backend diagnostics snapshot")
    migrated_debug_performance = migrated_debug_keys[
        migrated_debug_keys.index("pub(super) fn debug_performance_lines("):
        migrated_debug_keys.index("\n    /// `DebugEntrySystemSpecs`")
    ]
    if "GameRendererBackend::indirect_draws(r)" not in migrated_debug_performance or 'Err(_) => "unknown"' not in migrated_debug_performance:
        raise SystemExit("F3 must report unknown rather than naive for unsupported indirect-draw state")
    migrated_debug_lines = debug_lines_path.read_text(encoding="utf-8")
    system_block = migrated_debug_lines[
        migrated_debug_lines.index('"system_specs" => {'):
        migrated_debug_lines.index('\n                "tps" =>')
    ]
    if "if self.debug" not in system_block or "GameRendererBackend::shader_pass_times(r)" not in system_block or "r.shader_pass_times()" in system_block:
        raise SystemExit("F3 shader-pass timing must be optional, debug-gated and backend-neutral")
    migrated_smartf3 = smartf3_path.read_text(encoding="utf-8")
    smart_system = migrated_smartf3[
        migrated_smartf3.index("fn smartf3_system(&self, framebuffer: [i32; 2]) -> sf::System {"):
        migrated_smartf3.index("\n    /// `simple_performance_impactors`")
    ]
    smart_rendering = migrated_smartf3[
        migrated_smartf3.index("fn smartf3_rendering(&self) -> Vec<String> {"):
        migrated_smartf3.index("\n    /// The block at `pos`")
    ]
    if "super::super::GameRendererBackend::system_info(r, false)" not in smart_system or "r.info" in smart_system:
        raise SystemExit("SmartF3 System Specs must use backend-neutral adapter identity")
    if "super::super::GameRendererBackend::indirect_draws(r)" not in smart_rendering or "super::super::GameRendererBackend::shader_pass_times(r)" not in smart_rendering:
        raise SystemExit("SmartF3 performance lines must use backend-neutral rendering metrics")

    before_second_run = {
        game_path: game_path.read_text(encoding="utf-8"),
        control_path: migrated_control,
        backend_path: migrated_backend,
        shader_packs_path: migrated_shader_packs,
        native_shaders_path: migrated_native_shaders,
        debug_lines_path: debug_lines_path.read_text(encoding="utf-8"),
        saving_path: saving_path.read_text(encoding="utf-8"),
        android_input_path: migrated_android_input,
        debug_keys_path: migrated_debug_keys,
        smartf3_path: migrated_smartf3,
        patch_dir / "game/gles2_game_backend.rs": (patch_dir / "game/gles2_game_backend.rs").read_text(encoding="utf-8"),
    }
    subprocess.run([sys.executable, str(patch_dir / patcher.name), str(horizon)], check=True)
    for path, expected in before_second_run.items():
        if path.read_text(encoding="utf-8") != expected:
            raise SystemExit("second patcher run changed an already-migrated output: " + str(path))

print("Android 5 staged Game backend contract, concrete WGPU owner and idempotence: PASS")
