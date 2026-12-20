from __future__ import annotations

import hashlib
import pathlib
import shutil
import subprocess
import sys
import tempfile


ROOT = pathlib.Path(__file__).resolve().parents[1]
PATCHER = ROOT / "patches/horizon-078/renderer-game-trait-object.py"
SOURCE = ROOT / "upstream/horizon-078"


def require(condition: bool, message: str) -> None:
    if not condition:
        raise SystemExit(message)


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="android5-game-renderer-trait-") as temp:
        target = pathlib.Path(temp)
        files = (
            "crates/horizon-client/src/game.rs",
            "crates/horizon-client/src/game/control.rs",
            "crates/horizon-client/src/android/gles2_game_backend.rs",
            "crates/horizon-client/src/game/shader_packs.rs",
            "crates/horizon-client/src/game/native_shaders.rs",
            "crates/horizon-client/src/game/split.rs",
            "crates/horizon-client/src/game/split/windows.rs",
            "crates/horizon-client/src/game/split/players.rs",
            "crates/horizon-client/src/game/packs.rs",
        )
        for relative in files:
            destination = target / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(SOURCE / relative, destination)
        shutil.copy2(ROOT / "patches/horizon-078/game/gles2_game_backend.rs", target / files[2])

        # Recreate the pre-slice state from the generated source so this test
        # exercises first insertion as well as the second-pass idempotence.
        game_path = target / files[0]
        game = game_path.read_text(encoding="utf-8")
        trait_start = game.index("pub(crate) trait GameRendererBackend:")
        trait_methods_start = game.index("    fn set_flat_draws(", trait_start)
        trait_methods_end = game.index("    fn display_changed(", trait_methods_start)
        game = game[:trait_methods_start] + game[trait_methods_end:]
        wgpu_start = game.index("impl GameRendererBackend for Renderer {")
        wgpu_methods_start = game.index("    fn set_flat_draws(", wgpu_start)
        wgpu_methods_end = game.index("    fn display_changed(", wgpu_methods_start)
        game = game[:wgpu_methods_start] + game[wgpu_methods_end:]
        game_path.write_text(game, encoding="utf-8")

        backend_path = target / files[2]
        backend = backend_path.read_text(encoding="utf-8")
        native_start = backend.index("impl GameRendererBackend for Gles2GameBackend {")
        native_methods_start = backend.index("    fn set_flat_draws(", native_start)
        native_methods_end = backend.index("    fn display_changed(", native_methods_start)
        backend_path.write_text(
            backend[:native_methods_start] + backend[native_methods_end:],
            encoding="utf-8",
        )

        # Recreate the shader-pack callsites from before the capability slice,
        # so the first patcher pass proves that every guard is actually inserted.
        game = game_path.read_text(encoding="utf-8")
        if "pub(crate) type BuiltShaderPack =" in game:
            alias_start = game.index("pub(crate) type BuiltShaderPack =")
            alias_end = game.index("/// Renderer operations owned by the live Game event loop.", alias_start)
            game = game[:alias_start] + game[alias_end:]
        if "    /// CPU inputs allocated by a backend" in game:
            trait_start = game.index("pub(crate) trait GameRendererBackend:")
            shader_methods_start = game.index("    /// CPU inputs allocated by a backend", trait_start)
            shader_methods_end = game.index("    /// Recreate the same backend", shader_methods_start)
            game = game[:shader_methods_start] + game[shader_methods_end:]
        game = game.replace("    fn shader_packs_supported(&self) -> bool;\n", "", 1)
        game = game.replace(
            """    fn shader_packs_supported(&self) -> bool {
        true
    }

""",
            "",
            1,
        )
        require("shader_packs_supported" not in game,
                "fixture setup must remove the WGPU capability method before first insertion")
        if "    fn pack_inputs(&mut self)" in game:
            wgpu_start = game.index("impl GameRendererBackend for Renderer {")
            wgpu_shader_start = game.index("    fn pack_inputs(&mut self)", wgpu_start)
            wgpu_shader_end = game.index("    fn recreate(", wgpu_shader_start)
            game = game[:wgpu_shader_start] + game[wgpu_shader_end:]
        require("ShaderPackBuilder" not in game and "fn pack_inputs(&mut self)" not in game,
                "fixture setup must remove all shader-pack backend methods and aliases before first insertion")
        game_path.write_text(game, encoding="utf-8")

        backend = backend_path.read_text(encoding="utf-8")
        backend = backend.replace(
            """    fn shader_packs_supported(&self) -> bool {
        false
    }

""",
            "",
            1,
        )
        require("shader_packs_supported" not in backend,
                "fixture setup must remove the GLES2 capability method before first insertion")
        backend_path.write_text(backend, encoding="utf-8")

        shader_path = target / files[3]
        shader = shader_path.read_text(encoding="utf-8")
        for backend_call, concrete_call, expected in (
            ("super::GameRendererBackend::set_shader_pack(renderer, dimension, Some(prepared.post), &table)", "renderer.set_shader_pack(dimension, Some(prepared.post), &table)", 1),
            ("super::GameRendererBackend::set_shader_pack(renderer, dimension, None, &[])", "renderer.set_shader_pack(dimension, None, &[])", 2),
            ("super::GameRendererBackend::has_active_shader_pack(renderer)", "renderer.has_active_shader_pack()", 2),
            ("super::GameRendererBackend::drop_shader_packs(renderer)", "renderer.drop_shader_packs()", 2),
            ("super::GameRendererBackend::shader_pack_dimension(r)", "r.shader_pack_dimension()", 1),
            ("super::GameRendererBackend::define_pack_macros(renderer, &mut macros)", "renderer.define_pack_macros(&mut macros)", 3),
            ("super::GameRendererBackend::pack_inputs(renderer).expect(\"shader-pack-capable backend must provide shader inputs\")", "renderer.pack_inputs()", 2),
        ):
            if backend_call in shader:
                require(shader.count(backend_call) == expected,
                        "fixture source has duplicated generated backend call: " + backend_call)
                shader = shader.replace(backend_call, concrete_call)
            else:
                require(shader.count(concrete_call) == expected,
                        "fixture source is missing original concrete call (count "
                        + str(shader.count(concrete_call)) + "): " + concrete_call)
        builder_call = "let build_shader_pack = super::GameRendererBackend::shader_pack_builder(renderer)"
        if builder_call in shader:
            shader = shader.replace(
                """let build_shader_pack = super::GameRendererBackend::shader_pack_builder(renderer)
                                    .expect("shader-pack-capable backend must provide a pipeline builder");""",
                "let ctx = renderer.shader_pack_build_context();",
                1,
            )
            shader = shader.replace(
                "let built = build_shader_pack(prepared.post, table);",
                "let built = ctx.build(prepared.post, &table);",
                1,
            )
        else:
            require("let ctx = renderer.shader_pack_build_context();" in shader,
                    "fixture source is missing the original WGPU shader-pack build context")
        install_call = "super::GameRendererBackend::install_built_shader_pack("
        if install_call in shader:
            shader = shader.replace(
                """super::GameRendererBackend::install_built_shader_pack(
                                    renderer, dimension, built_pack.built,
                                )""",
                """renderer
                                    .install_built_shader_pack(dimension, Some(built_pack.built))""",
                1,
            )
        else:
            require(".install_built_shader_pack(dimension, Some(built_pack.built))" in shader,
                    "fixture source is missing original WGPU built-pack installation")
        if "built: super::BuiltShaderPack," in shader:
            shader = shader.replace("built: super::BuiltShaderPack,", "built: horizon_client::gfx::PackPost,", 1)
        else:
            require("built: horizon_client::gfx::PackPost," in shader,
                    "fixture source is missing the original concrete PackPost worker field")
        shader = shader.replace(
            """        if !self.renderer.as_ref().is_some_and(|renderer| super::GameRendererBackend::shader_packs_supported(renderer)) {
            self.pack_ids = None;
            return;
        }
""",
            "",
            1,
        )
        shader = shader.replace(
            """        if !picked.is_empty()
            && !self.renderer.as_ref().is_some_and(|renderer| super::GameRendererBackend::shader_packs_supported(renderer))
        {
            self.pack_ids = None;
            clear_pending_shader_job();
            if self.streaming.shader_pack_lighting {
                self.streaming.shader_pack_lighting = false;
                self.all_sections_changed();
            }
            return PackInputs::default();
        }

""",
            "",
            1,
        )
        picked_start = shader.index("        static DEV_PACK:")
        picked_end = shader.index("        // A `shaders/` pack lights the faces itself", picked_start)
        picked_block = shader[picked_start:picked_end]
        shader = shader[:picked_start] + shader[picked_end:]
        lighting_anchor = """        if self.streaming.shader_pack_lighting != pack_lighting {
            self.streaming.shader_pack_lighting = pack_lighting;
            self.all_sections_changed();
        }
"""
        require(lighting_anchor in shader, "Could not reconstruct original shader-pack lighting block")
        shader = shader.replace(lighting_anchor, lighting_anchor + picked_block, 1)
        shader = shader.replace(
            """                if super::GameRendererBackend::shader_packs_supported(renderer) {
                    renderer.drop_shader_packs();
                }
""",
            "                renderer.drop_shader_packs();\n",
            1,
        )
        shader = shader.replace(
            """            if super::GameRendererBackend::shader_packs_supported(renderer) {
                renderer.drop_shader_packs();
            }
""",
            "            renderer.drop_shader_packs();\n",
            1,
        )
        shader = shader.replace(
            """            if super::GameRendererBackend::shader_packs_supported(renderer) {
                renderer.set_shader_pack(dimension, None, &[]);
            }
""",
            "            renderer.set_shader_pack(dimension, None, &[]);\n",
            1,
        )
        shader = shader.replace(
            """            if super::GameRendererBackend::shader_packs_supported(renderer) {
                renderer.define_pack_macros(&mut macros);
            }
""",
            "            renderer.define_pack_macros(&mut macros);\n",
            1,
        )
        shader = shader.replace(
            """            if super::GameRendererBackend::shader_packs_supported(renderer) {
                // Marks this dimension as loaded, without a pack, so it is not tried again.
                renderer.set_shader_pack(dimension, None, &[]);
            }
""",
            """            // Marks this dimension as loaded, without a pack, so it is not tried again.
            renderer.set_shader_pack(dimension, None, &[]);
""",
            1,
        )
        shader = shader.replace(
            """                    if super::GameRendererBackend::shader_packs_supported(renderer) {
                        renderer.set_shader_pack(dimension, None, &[]);
                    }
""",
            "                        renderer.set_shader_pack(dimension, None, &[]);\n",
            1,
        )
        require("shader_packs_supported" not in shader,
                "Shader-pack fixture still contains a capability guard before the first patcher pass")
        require("super::GameRendererBackend::" not in shader,
                "fixture setup must restore concrete shader-pack calls before first insertion")
        shader_path.write_text(shader, encoding="utf-8")

        native_shader_path = target / files[4]
        native_shader = native_shader_path.read_text(encoding="utf-8")
        native_shader = native_shader.replace(
            """        if !self.renderer.as_ref().is_some_and(|renderer| super::GameRendererBackend::shader_packs_supported(renderer)) {
            return;
        }
""",
            "",
            1,
        )
        if "super::GameRendererBackend::set_native_shader_pack(" in native_shader:
            native_shader = native_shader.replace(
                """super::GameRendererBackend::set_native_shader_pack(
                renderer, Some((report, constants, tags, materials, lights)),
            )""",
                """renderer
                .set_native_shader_pack(Some((report, constants, tags, materials, lights)))""",
                1,
            )
        else:
            require(".set_native_shader_pack(Some((report, constants, tags, materials, lights)))" in native_shader,
                    "fixture source is missing the original concrete native shader install")
        require("shader_packs_supported" not in native_shader,
                "Native shader fixture still contains a capability guard before the first patcher pass")
        require("GameRendererBackend::set_native_shader_pack" not in native_shader,
                "fixture setup must restore the concrete native shader call before first insertion")
        native_shader_path.write_text(native_shader, encoding="utf-8")

        control_path = target / files[1]
        control = control_path.read_text(encoding="utf-8")
        control_start = control.index('            "section-draws" => {')
        control_end = control.index('            "sculk" =>', control_start)
        original_arms = """            "section-draws" => {
                let r = self.renderer.as_mut().ok_or("no renderer")?;
                match words.get(1).copied() {
                    None => {}
                    Some("flat") => r.set_flat_draws(true)?,
                    Some("indirect") => r.set_flat_draws(false)?,
                    Some(other) => return Err(format!("unknown section draw mode {other}").into()),
                }
                Ok(Some(json!({ "ok": true, "flat": r.flat_draws() })))
            }
            "section-indirect" => {
                let r = self.renderer.as_mut().ok_or("no renderer")?;
                match words.get(1).copied() {
                    Some("on") => r.set_indirect_draws(true)?,
                    Some("off") => r.set_indirect_draws(false)?,
                    _ => return Err("section-indirect on|off".into()),
                }
                Ok(Some(json!({ "ok": true, "indirect": r.multi_draw })))
            }
            "sky-order" => {
                let on = match arg(1)? {
                    "early" => false,
                    "late" => true,
                    _ => return Err("sky-order early|late".into()),
                };
                self.renderer.as_mut().ok_or("no renderer")?.set_late_sky(on)?;
                ok()
            }
            "settled-terrain" => {
                let on = match arg(1)? {
                    "on" => true,
                    "off" => false,
                    _ => return Err("settled-terrain on|off".into()),
                };
                self.renderer.as_mut().ok_or("no renderer")?.set_settled_terrain(on)?;
                ok()
            }
            "static-cutout" => {
                let on = match arg(1)? {
                    "on" => true,
                    "off" => false,
                    _ => return Err("static-cutout on|off".into()),
                };
                self.renderer.as_mut().ok_or("no renderer")?.set_static_cutout(on)?;
                ok()
            }
            "terrain-passes" => {
                let on = match arg(1)? {
                    "single" => false,
                    "split" => true,
                    _ => return Err("terrain-passes single|split".into()),
                };
                self.renderer.as_mut().ok_or("no renderer")?.set_opaque_terrain(on)?;
                ok()
            }
            "section-cull" => {
                let r = self.renderer.as_mut().ok_or("no renderer")?;
                match words.get(1).copied() {
                    None => {}
                    Some("on") => r.set_section_cull(true)?,
                    Some("off") => r.set_section_cull(false)?,
                    Some(other) => return Err(format!("unknown section cull mode {other}").into()),
                }
                Ok(Some(json!({ "ok": true, "cull": r.section_cull() })))
            }
            "section-sides" => {
                let r = self.renderer.as_mut().ok_or("no renderer")?;
                match words.get(1).copied() {
                    None => {}
                    Some("on") => r.set_section_sides(true),
                    Some("off") => r.set_section_sides(false),
                    Some(other) => return Err(format!("unknown section sides mode {other}").into()),
                }
                Ok(Some(json!({ "ok": true, "sides": r.section_sides() })))
            }
"""
        control_path.write_text(control[:control_start] + original_arms + control[control_end:], encoding="utf-8")

        command = [sys.executable, str(PATCHER), str(target)]
        first = subprocess.run(command, capture_output=True, text=True)
        require(first.returncode == 0, "Game renderer trait patcher rejected fixture: " + first.stdout + first.stderr)

        def hashes() -> dict[str, str]:
            return {
                str(path.relative_to(target)): hashlib.sha256(path.read_bytes()).hexdigest()
                for path in sorted(target.rglob("*")) if path.is_file()
            }

        first_hashes = hashes()
        second = subprocess.run(command, capture_output=True, text=True)
        require(second.returncode == 0, "Game renderer trait patcher is not idempotent: " + second.stdout + second.stderr)
        require(first_hashes == hashes(), "Game renderer trait patcher changed generated files on its second pass")

        game = (target / files[0]).read_text(encoding="utf-8")
        control = (target / files[1]).read_text(encoding="utf-8")
        backend = (target / files[2]).read_text(encoding="utf-8")
        shader_packs = (target / files[3]).read_text(encoding="utf-8")
        native_shaders = (target / files[4]).read_text(encoding="utf-8")
        require("pub(crate) struct GameRendererDiagnostics" in game,
                "The Game renderer diagnostics snapshot is missing")
        require("fn diagnostics(&self) -> GameRendererDiagnostics;" in game,
                "GameRendererBackend must expose a backend-neutral diagnostics snapshot")
        require("fn shader_packs_supported(&self) -> bool;" in game,
                "GameRendererBackend must expose shader-pack capability")
        wgpu_start = game.index("impl GameRendererBackend for Renderer {")
        wgpu_end = game.index("\n}\n", wgpu_start)
        wgpu = game[wgpu_start:wgpu_end]
        native_start = backend.index("impl GameRendererBackend for Gles2GameBackend {")
        native_end = backend.index("\n}\n", native_start)
        native = backend[native_start:native_end]
        require("fn diagnostics(&self) -> GameRendererDiagnostics" in wgpu,
                "WGPU must publish its detailed diagnostics through the backend contract")
        for marker in (
            "self.device.generate_allocator_report()",
            "self.info.vendor",
            "self.config.present_mode",
            "self.lod_quads()",
            "self.lod_levels()",
        ):
            require(marker in wgpu, "WGPU diagnostics lost an existing status field: " + marker)
        require("fn diagnostics(&self) -> GameRendererDiagnostics" in native,
                "GLES2 must provide a truthful diagnostics snapshot")
        require("fn shader_packs_supported(&self) -> bool" in native and "\n        false\n" in native,
                "GLES2 must explicitly refuse WGPU shader-pack pipelines")
        require("RenderBackend::backend_info(self)" in native and "RenderBackend::metrics(self)" in native,
                "GLES2 diagnostics must use backend-neutral identity and metrics")
        require("fn shader_packs_supported(&self) -> bool" in wgpu and "\n        true\n" in wgpu,
                "WGPU must preserve shader-pack support")
        shader_inputs_start = shader_packs.index("pub(super) fn shader_pack_inputs(")
        shader_inputs_end = shader_packs.index("\n    }", shader_inputs_start)
        shader_inputs = shader_packs[shader_inputs_start:shader_inputs_end]
        unsupported_start = shader_inputs.index("if !picked.is_empty()")
        unsupported_end = shader_inputs.index("return PackInputs::default();", unsupported_start)
        unsupported_guard = shader_inputs[unsupported_start:unsupported_end + len("return PackInputs::default();")]
        require("GameRendererBackend::shader_packs_supported(renderer)" in shader_inputs,
                "Shader-pack frame inputs must check backend capability")
        require(shader_inputs.index("let picked = active_pack(") < shader_inputs.index("if !picked.is_empty()") < shader_inputs.index("let pack_lighting"),
                "A picked unsupported pack must be rejected before normal pack-lighting processing")
        for marker in (
            "self.pack_ids = None;", "clear_pending_shader_job();",
            "self.streaming.shader_pack_lighting = false;", "self.all_sections_changed();",
        ):
            require(marker in unsupported_guard,
                    "Unsupported shader-pack preflight must clear stale CPU state: " + marker)
        require(shader_inputs.index("shader_packs_supported") < shader_inputs.index("GameRendererBackend::pack_inputs(renderer)"),
                "GLES2 must be rejected before WGPU pack_inputs can allocate an atlas or submit work")
        require("if super::GameRendererBackend::shader_packs_supported(renderer) {\n                    super::GameRendererBackend::drop_shader_packs(renderer);" in shader_inputs,
                "Picking no shader pack must retain WGPU clearing while skipping it on GLES2")
        prepared_start = shader_packs.index("fn apply_prepared_shader_pack(")
        prepared_end = shader_packs.index("\n    }", prepared_start)
        prepared = shader_packs[prepared_start:prepared_end]
        require("shader_packs_supported" in prepared and prepared.index("shader_packs_supported") < prepared.index("block_id_table("),
                "Prepared shader packs must be rejected before building/installing WGPU state")
        error_clear = prepared.rfind("GameRendererBackend::set_shader_pack(renderer, dimension, None, &[])")
        require(error_clear >= 0 and prepared.rfind("shader_packs_supported", 0, error_clear) >= 0,
                "Prepared-pack failure cleanup must not call the WGPU clear path on GLES2")
        for function_name, forbidden_call in (
            ("open_shader_options", "GameRendererBackend::define_pack_macros"),
            ("save_shader_options", "GameRendererBackend::drop_shader_packs"),
            ("shader_pack_failed", "GameRendererBackend::set_shader_pack"),
        ):
            function_start = shader_packs.index("fn " + function_name + "(")
            function_end = shader_packs.index("\n    }", function_start)
            function = shader_packs[function_start:function_end]
            require("shader_packs_supported" in function,
                    function_name + " must guard WGPU-only shader-pack operations")
            require(function.index("shader_packs_supported") < function.index(forbidden_call),
                    function_name + " checks shader-pack support after a WGPU-only call")
        native_tick_start = native_shaders.index("pub(super) fn tick_native_shader_pack(")
        native_tick_end = native_shaders.index("\n    }", native_tick_start)
        native_tick = native_shaders[native_tick_start:native_tick_end]
        require("GameRendererBackend::shader_packs_supported(renderer)" in native_tick,
                "Native shader-pack polling must return before touching unsupported backends")
        require(native_tick.index("shader_packs_supported") < native_tick.index("let now = Instant::now()"),
                "Native shader-pack polling must gate before changing polling/fingerprint state")
        require("GameRendererBackend::set_native_shader_pack(" in native_tick,
                "Native shader installation must dispatch through the object-safe backend")
        require("renderer.set_native_shader_pack(" not in native_tick,
                "Native shader installation must not call the concrete WGPU renderer")
        status_start = control.index("fn control_status(&self) -> Value {")
        status_end = control.index("\n    fn ", status_start + 1)
        status = control[status_start:status_end]
        require("GameRendererBackend::diagnostics(r)" in status,
                "Control status must query diagnostics through GameRendererBackend")
        require("GameRendererBackend::upload_section(renderer, key, mesh, eye_in_section)" in game,
                "Terrain mesh uploads must use the backend-neutral section upload contract")
        require("GameRendererBackend::section_lod_revision(renderer)" in game,
                "LOD coverage invalidation must use the backend-neutral section revision")
        require("renderer.upload_section(key, mesh, eye_in_section)" not in game,
                "Game must not call the concrete WGPU section upload method")
        require("renderer.section_lod_revision()" not in game,
                "Game must not call the concrete WGPU section revision method")
        require('"resident_quads": renderer_diagnostics.as_ref().map_or(Some(0), |d| d.lod_quads)' in status,
                "Unavailable native LOD quad counts must remain null rather than being reported as zero")
        require('"levels": renderer_diagnostics.as_ref().map_or(Some(Vec::new()), |d| d.lod_levels.clone())' in status,
                "Unavailable native LOD levels must remain null rather than being reported as empty")
        for stale in (
            "r.device.", "r.info.", "r.config.", "r.drawn_sections", "r.section_draws",
            "r.section_draw_calls", "r.terrain_pass_draws", "r.uploaded_bytes",
            "r.lod_quads()", "r.lod_levels()",
        ):
            require(stale not in status, "Control status still reads concrete WGPU state: " + stale)
        methods = (
            "set_flat_draws", "flat_draws", "set_indirect_draws", "indirect_draws",
            "set_late_sky", "set_settled_terrain", "set_static_cutout",
            "set_opaque_terrain", "set_section_cull", "section_cull",
            "set_section_sides", "section_sides",
        )
        signatures = (
            "fn set_flat_draws(&mut self, on: bool) -> std::result::Result<(), horizon_render_api::RenderBackendError>;",
            "fn flat_draws(&self) -> std::result::Result<bool, horizon_render_api::RenderBackendError>;",
            "fn set_indirect_draws(&mut self, on: bool) -> std::result::Result<(), horizon_render_api::RenderBackendError>;",
            "fn indirect_draws(&self) -> std::result::Result<bool, horizon_render_api::RenderBackendError>;",
            "fn set_late_sky(&mut self, on: bool) -> std::result::Result<(), horizon_render_api::RenderBackendError>;",
            "fn set_settled_terrain(&mut self, on: bool) -> std::result::Result<(), horizon_render_api::RenderBackendError>;",
            "fn set_static_cutout(&mut self, on: bool) -> std::result::Result<(), horizon_render_api::RenderBackendError>;",
            "fn set_opaque_terrain(&mut self, on: bool) -> std::result::Result<(), horizon_render_api::RenderBackendError>;",
            "fn set_section_cull(&mut self, on: bool) -> std::result::Result<(), horizon_render_api::RenderBackendError>;",
            "fn section_cull(&self) -> std::result::Result<bool, horizon_render_api::RenderBackendError>;",
            "fn set_section_sides(&mut self, on: bool) -> std::result::Result<(), horizon_render_api::RenderBackendError>;",
            "fn section_sides(&self) -> std::result::Result<bool, horizon_render_api::RenderBackendError>;",
        )
        trait_start = game.index("pub(crate) trait GameRendererBackend:")
        trait_end = game.index("\n}\n", trait_start)
        trait = game[trait_start:trait_end]
        wgpu_start = game.index("impl GameRendererBackend for Renderer {")
        wgpu_end = game.index("\n}\n", wgpu_start)
        wgpu = game[wgpu_start:wgpu_end]
        native_start = backend.index("impl GameRendererBackend for Gles2GameBackend {")
        native_end = backend.index("\n}\n", native_start)
        native = backend[native_start:native_end]

        for alias in (
            "pub(crate) type BuiltShaderPack = Box<dyn std::any::Any + Send>;",
            "pub(crate) type ShaderPackBuilder = Box<",
            "dyn FnOnce(horizon_shaders::Post, Vec<i32>) -> BuiltShaderPack + Send,",
            "pub(crate) type NativeShaderPack = (",
            "horizon_client::gfx::block_light::LightTable,",
        ):
            require(alias in game, "Object-safe shader-pack alias is missing: " + alias)
        shader_methods = (
            "pack_inputs", "define_pack_macros", "shader_pack_dimension", "set_shader_pack",
            "shader_pack_builder", "install_built_shader_pack", "has_active_shader_pack",
            "drop_shader_packs", "set_native_shader_pack",
        )
        for method in shader_methods:
            require(trait.count(f"fn {method}(") == 1,
                    "GameRendererBackend shader method is missing or duplicated: " + method)
            require(wgpu.count(f"fn {method}(") == 1,
                    "WGPU shader operation forwarding is missing or duplicated: " + method)
            require(f"fn {method}(" not in native,
                    "GLES2 must inherit the unsupported default shader operation: " + method)
        require("fn pack_inputs(&mut self) -> Option<horizon_shaders::GameInputs> { None }" in trait,
                "GLES2 shader inputs must default to unsupported")
        require("fn shader_pack_builder(&self) -> Option<ShaderPackBuilder> { None }" in trait,
                "GLES2 must not fabricate a WGPU pipeline builder")
        require("fn set_shader_pack(" in trait and ") -> Option<(Vec<String>, Vec<String>)> { None }" in trait,
                "GLES2 folder-pack install must default to unsupported")
        require("Err(\"Native GLES2 does not support WGPU shader packs\".to_owned())" in trait,
                "GLES2 native-pack install must return an explicit unsupported error")
        for marker in (
            "let context = Renderer::shader_pack_build_context(self);",
            "Some(Box::new(move |post, block_ids| {",
            "Box::new(context.build(post, &block_ids))",
            "built.downcast::<horizon_client::gfx::PackPost>().ok()?",
            "Renderer::install_built_shader_pack(self, dimension, Some(*built))",
            "Renderer::set_native_shader_pack(self, pack)",
        ):
            require(marker in wgpu, "WGPU shader-pack adapter lost behavior: " + marker)
        for stale in (
            "renderer.set_shader_pack(", "renderer.has_active_shader_pack(",
            "renderer.drop_shader_packs(", "renderer.shader_pack_dimension(",
            "renderer.define_pack_macros(", "renderer.pack_inputs(",
            "renderer.shader_pack_build_context(", "renderer.install_built_shader_pack(",
            "ctx.build(prepared.post, &table)",
        ):
            require(stale not in shader_packs, "shader_packs.rs still calls concrete WGPU API: " + stale)
        require("built: super::BuiltShaderPack," in shader_packs,
                "Worker result must erase concrete PackPost behind Any + Send")

        for method in methods:
            require(trait.count(f"fn {method}(") == 1, "Trait method is missing or duplicated: " + method)
            require(wgpu.count(f"fn {method}(") == 1, "WGPU forwarding method is missing or duplicated: " + method)
            require(native.count(f"fn {method}(") == 1, "GLES2 rejection method is missing or duplicated: " + method)
            start = native.index(f"fn {method}(")
            end = native.index("\n    }", start)
            require("Err(horizon_render_api::RenderBackendError::new(" in native[start:end],
                    "GLES2 must explicitly reject unsupported control: " + method)
            require("Ok(" not in native[start:end],
                    "GLES2 must not report fake success or default state: " + method)
        require(all(signature in trait for signature in signatures),
                "The backend capability signatures must all return explicit fallible Results")

        game_owner_start = game.index("struct Game<'a> {")
        game_owner_end = game.index("\n}", game_owner_start)
        game_owner = game[game_owner_start:game_owner_end]
        require("renderer: Option<Box<dyn GameRendererBackend>>" in game_owner,
                "Game renderer ownership must be the boxed polymorphic backend")
        loading_owner_start = game.index("struct Loading {")
        loading_owner_end = game.index("\n}", loading_owner_start)
        require("renderer: Option<Renderer>" in game[loading_owner_start:loading_owner_end],
                "Loading must retain its separate concrete WGPU fallback owner")
        guard_at = game.find("Android GLES2 world startup is blocked")
        runtime_take_at = game.find("self.gles2.take()")
        require(runtime_take_at >= 0 and "let renderer: Box<dyn GameRendererBackend>" in game
                and guard_at >= 0 and guard_at < runtime_take_at,
                "Loading::finish must retain its fail-closed guard before the staged Runtime transfer")
        require("renderer.wait_idle();" in game and "renderer.suspend_surface();" in game
                and "RenderBackend::recreate_surface(previous)" in game,
                "Loading must drain and fully suspend WGPU before native EGL, with rollback recreation")
        require("drop(backend);" in game and game.index("drop(backend);") < game.index("Box::new(build_wgpu_renderer!())"),
                "Failed GLES2 initialization must drop EGL ownership before WGPU fallback")
        require("Android GLES2 world startup is blocked" in game,
                "Loading-to-Game must remain blocked until the complete native Frame graph exists")
        factory_start = game.index("pub(super) fn build_game_renderer(")
        factory_end = game.index("/// The loading screen's renderer:", factory_start)
        factory = game[factory_start:factory_end]
        require("Android GLES2 Game startup remains disabled until the complete native Frame graph is implemented" in factory
                and "Gles2GameBackend::new(runtime, window.clone())" not in factory
                and "if api == horizon_client::graphics::GraphicsApi::OpenGl" in factory,
                "Game recreation factory must not instantiate GLES2 while the native Frame graph is incomplete")
        require("+ GameSplitBackend" in game and "mod split_backend;" in game,
                "GameRendererBackend must expose the opaque split-screen capability contract")
        split = (target / files[5]).read_text(encoding="utf-8")
        split_windows = (target / files[6]).read_text(encoding="utf-8")
        split_players = (target / files[7]).read_text(encoding="utf-8")
        packs = (target / files[8]).read_text(encoding="utf-8")
        require("GameSplitBackend::split_take_back" in split and "GameSplitBackend::split_restore_compositor" in split
                and "GameSplitBackend::split_wait_idle(old.as_mut());" in split
                and "GameSplitBackend::split_wait_in_flight(renderer.as_mut());" in split,
                "split transitions must preserve compositor and renderer on rollback")
        require("GameSplitCompositor" in split_windows and "GameSplitBackend::split_compositor" in split_windows,
                "split windows must use opaque backend compositor operations")
        require(split_players.index("GameSplitBackend::split_supported(renderer.as_ref())?") < split_players.index("let seat = self.free_seat()"),
                "players::join must reject GLES2 before profile/options writes")
        require("GameRendererBackend::recreate(" in split_players and "build_renderer(" not in split_players,
                "split guests must use the polymorphic backend factory")
        require("GameSplitBackend::split_wait_idle(renderer.as_mut());" in split_players,
                "guest disconnect must drain the renderer before destruction")
        require("GameRendererBackend::recreate(" in packs and "Some(textures)" in packs,
                "WGPU resource-pack reload must preserve PreparedTextures through recreate")
        require("Resource-pack reload is disabled on GLES2" in packs and "build_renderer(" not in packs,
                "GLES2 reload must remain gated and packs.rs must avoid concrete WGPU APIs")
        for method in methods:
            require(f"super::GameRendererBackend::{method}(" in control,
                    "Control socket does not dispatch through backend capability: " + method)
        require("r.multi_draw" not in control, "Control socket still reads WGPU multi_draw directly")

    print("Android 5 Game renderer debug-control/diagnostics/shader-pack patcher and idempotence: PASS")


if __name__ == "__main__":
    main()
