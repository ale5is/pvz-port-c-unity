#!/usr/bin/env python3
"""Exercise the Frame v1 screen-pass patcher's insertion and idempotence."""
from pathlib import Path
import json
import subprocess
import sys
import tempfile
import runpy

ROOT = Path(__file__).resolve().parents[1]
PATCHER = ROOT / "patches/horizon-078/gles2-screen-pass.py"
CHECKER = runpy.run_path(str(ROOT / "tools/check_android5_screen_pass.py"))


def fixture(root: Path, *, existing_decoder: bool = False) -> tuple[Path, Path]:
    native = root / "crates/horizon-android/gles2_native.rs"
    runtime = root / "crates/horizon-client/src/android/gles2_egl.rs"
    native.parent.mkdir(parents=True)
    runtime.parent.mkdir(parents=True)
    native_source = """fn frame_v1_field_bytes() {}
pub(crate) fn decode_frame_v1_f64x6_records(
    field: &NativeFrameFieldViewV1,
) {}
unsafe extern \"C\" {
    fn pavo_gles2_draw_hud(
}
impl Backend {
    pub(crate) fn draw_hud(
}
"""
    if existing_decoder:
        native_source += """
pub(crate) fn decode_frame_v1_screen_quads(
    _field: &NativeFrameFieldViewV1,
) -> Result<Vec<ScreenQuadV1>, String> { Ok(Vec::new()) }
"""
    native.write_text(native_source, encoding="utf-8")
    runtime.write_text(
        """        } else if !frame.screen.is_empty() || !frame.post_effects.effects.is_empty()
            || frame.menu_blur.is_some()
        {
            Some(\"screen effects, post-processing, or menu blur\")
        let native_frame_fields = self.renderer.validate_frame_v1(packet.descriptor(), generation)?;
        self.renderer.ensure_hud_initialized(&frame_hud)?;
        self.begin_frame(generation, frame_clear)?;
        // gfx.rs opens a separate depth-cleared, depth-disabled pass for the
""",
        encoding="utf-8",
    )
    return native, runtime


def main() -> None:
    schema = json.loads((ROOT / "patches/horizon-078/android5-frame-v1-wire-schema.json").read_text(encoding="utf-8"))
    screen_field = next((field for field in schema.get("fields", []) if field.get("id") == 56), None)
    max_screen_quads = screen_field.get("max_count") if screen_field else None
    assert isinstance(max_screen_quads, int) and max_screen_quads > 0
    renderer = (ROOT / "tools/gles2-hud-prototype/app/src/main/cpp/gles2_hud_renderer.cpp").read_text(encoding="utf-8")
    extract_shader = CHECKER["cpp_string_initializer"]
    vertex_shader = extract_shader(renderer, "kScreenVertexShader")
    fragment_shader = extract_shader(renderer, "kScreenFragmentShader")
    assert "gl_Position=vec4(a_position,0.0,1.0)" in vertex_shader
    assert "SCREEN_VARYING_PRECISION highp" in vertex_shader
    assert "fract(f)" in fragment_shader and "u_vignette>0.5" in fragment_shader

    with tempfile.TemporaryDirectory(prefix="pavo-screen-pass-") as temporary:
        root = Path(temporary)
        native, runtime = fixture(root)
        command = [sys.executable, str(PATCHER), str(root)]
        first = subprocess.run(command, capture_output=True, text=True, check=False)
        assert first.returncode == 0, first.stderr
        once_native = native.read_bytes()
        once_runtime = runtime.read_bytes()
        second = subprocess.run(command, capture_output=True, text=True, check=False)
        assert second.returncode == 0, second.stderr
        assert native.read_bytes() == once_native, "native patcher is not idempotent"
        assert runtime.read_bytes() == once_runtime, "runtime patcher is not idempotent"
        native_text = native.read_text(encoding="utf-8")
        runtime_text = runtime.read_text(encoding="utf-8")
        for marker in (
            "decode_frame_v1_screen_quads",
            "ScreenQuadV1",
            f"field.element_count > {max_screen_quads}",
            "quad.blend_tag = blend",
            "mod frame_v1_screen_quad_decoder_tests",
            "decodes_all_four_vertices_and_preserves_blend_and_sampling",
            "rejects_bad_descriptors_and_oversized_batches_before_reading_payload",
            "rejects_nonfinite_vertices_unknown_tags_and_invalid_atlas_rectangles",
            "pavo_gles2_supports_screen_quads",
            "ensure_screen_quads_supported",
            "pavo_gles2_draw_screen_quads",
            "pub(crate) fn draw_screen_quads",
        ):
            assert marker in native_text, marker
        assert native_text.count("pub(crate) fn decode_frame_v1_screen_quads(") == 1
        assert native_text.count("mod frame_v1_screen_quad_decoder_tests {") == 1
        assert "!frame.screen.is_empty()" not in runtime_text
        assert "Some(\"post-processing or menu blur\")" in runtime_text
        assert "decode_frame_v1_screen_quads(native_frame_fields.field(56)?)?;" in runtime_text
        assert runtime_text.index("ensure_hud_initialized(&frame_hud)") < runtime_text.index(
            "ensure_screen_quads_supported"
        ) < runtime_text.index("self.begin_frame(generation, frame_clear)")
        assert runtime_text.index("draw_screen_quads(&frame_screen_quads") < runtime_text.index(
            "gfx.rs opens a separate depth-cleared"
        )

    # Partial-state regression: a previously generated decoder with no tests
    # must gain only the test module, never a second decoder definition.
    with tempfile.TemporaryDirectory(prefix="pavo-screen-pass-partial-") as temporary:
        root = Path(temporary)
        native, runtime = fixture(root, existing_decoder=True)
        before = native.read_text(encoding="utf-8")
        assert before.count("pub(crate) fn decode_frame_v1_screen_quads(") == 1
        assert before.count("mod frame_v1_screen_quad_decoder_tests {") == 0
        command = [sys.executable, str(PATCHER), str(root)]
        first = subprocess.run(command, capture_output=True, text=True, check=False)
        assert first.returncode == 0, first.stderr
        native_text = native.read_text(encoding="utf-8")
        assert native_text.count("pub(crate) fn decode_frame_v1_screen_quads(") == 1
        assert native_text.count("mod frame_v1_screen_quad_decoder_tests {") == 1
        assert "_field: &NativeFrameFieldViewV1" in native_text
        assert "-> Result<Vec<ScreenQuadV1>, String> { Ok(Vec::new()) }" in native_text
        assert "decodes_all_four_vertices_and_preserves_blend_and_sampling" in native_text
        assert native_text.count("pub(crate) fn decode_frame_v1_screen_quads(") == before.count(
            "pub(crate) fn decode_frame_v1_screen_quads("
        )
        once_native = native.read_bytes()
        second = subprocess.run(command, capture_output=True, text=True, check=False)
        assert second.returncode == 0, second.stderr
        assert native.read_bytes() == once_native, "partial-state patcher is not idempotent"

    with tempfile.TemporaryDirectory(prefix="pavo-screen-pass-conflict-") as temporary:
        root = Path(temporary)
        native, runtime = fixture(root)
        native.write_text("missing generated insertion anchors", encoding="utf-8")
        failed = subprocess.run(
            [sys.executable, str(PATCHER), str(root)],
            capture_output=True,
            text=True,
            check=False,
        )
        assert failed.returncode != 0, "patcher must reject an unknown generated native source"
        assert runtime.exists()

    print("Frame v1 screen-pass patcher tests passed.")


if __name__ == "__main__":
    main()
