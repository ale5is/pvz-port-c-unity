#!/usr/bin/env python3
"""Exercise the Frame v1 screen-pass patcher's insertion and idempotence."""
from pathlib import Path
import subprocess
import sys
import tempfile
import runpy

ROOT = Path(__file__).resolve().parents[1]
PATCHER = ROOT / "patches/horizon-078/gles2-screen-pass.py"
CHECKER = runpy.run_path(str(ROOT / "tools/check_android5_screen_pass.py"))


def fixture(root: Path) -> tuple[Path, Path]:
    native = root / "crates/horizon-android/gles2_native.rs"
    runtime = root / "crates/horizon-client/src/android/gles2_egl.rs"
    native.parent.mkdir(parents=True)
    runtime.parent.mkdir(parents=True)
    native.write_text(
        """fn frame_v1_field_bytes() {}\n+
pub(crate) fn decode_frame_v1_f64x6_records(\n+    field: &NativeFrameFieldViewV1,\n+) {}\n+
unsafe extern \"C\" {\n+    fn pavo_gles2_draw_hud(\n+}\n+
impl Backend {\n+    pub(crate) fn draw_hud(\n+}\n+""",
        encoding="utf-8",
    )
    runtime.write_text(
        """        } else if !frame.screen.is_empty() || !frame.post_effects.effects.is_empty()
            || frame.menu_blur.is_some()
        {
            Some(\"screen effects, post-processing, or menu blur\")
        let native_frame_fields = self.renderer.validate_frame_v1(packet.descriptor(), generation)?;
        // gfx.rs opens a separate depth-cleared, depth-disabled pass for the
""",
        encoding="utf-8",
    )
    return native, runtime


def main() -> None:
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
            "field.element_count > 256",
            "quad.blend_tag = blend",
            "pavo_gles2_draw_screen_quads",
            "pub(crate) fn draw_screen_quads",
        ):
            assert marker in native_text, marker
        assert "!frame.screen.is_empty()" not in runtime_text
        assert "Some(\"post-processing or menu blur\")" in runtime_text
        assert "decode_frame_v1_screen_quads(native_frame_fields.field(56)?)?;" in runtime_text
        assert runtime_text.index("draw_screen_quads(&frame_screen_quads") < runtime_text.index(
            "gfx.rs opens a separate depth-cleared"
        )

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
