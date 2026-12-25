#!/usr/bin/env python3
"""Exercise Frame v1 HUD patch installation and idempotence on isolated source fixtures."""
import subprocess
import sys
import tempfile
from pathlib import Path

repo = Path(__file__).resolve().parents[1]
patcher = repo / "patches/horizon-078/gles2-frame-v1-hud-check.py"

with tempfile.TemporaryDirectory(prefix="pavo-frame-v1-hud-") as temporary:
    root = Path(temporary)
    native = root / "crates/horizon-android/gles2_native.rs"
    runtime = root / "crates/horizon-client/src/android/gles2_egl.rs"
    native.parent.mkdir(parents=True)
    runtime.parent.mkdir(parents=True)
    native.write_text(
        "struct NativeFrameFieldViewV1;\n"
        "pub(crate) fn decode_frame_v1_entity_vertices(\n",
        encoding="utf-8",
    )
    runtime.write_text(
        "        let native_frame_fields = self.renderer.validate_frame_v1(packet.descriptor(), generation)?;\n"
        "        self.renderer.ensure_hud_initialized(hud)?;\n"
        "        self.draw_hud(generation, hud, framebuffer_size)?;\n",
        encoding="utf-8",
    )

    def apply():
        result = subprocess.run(
            [sys.executable, str(patcher), str(root)],
            check=False,
            capture_output=True,
            text=True,
        )
        if result.returncode:
            raise SystemExit(result.stdout + result.stderr)

    apply()
    first_native = native.read_text(encoding="utf-8")
    first_runtime = runtime.read_text(encoding="utf-8")
    assert first_native.count("pub(crate) fn validate_frame_v1_hud_payload(") == 1
    assert first_native.count("frame_v1_hud_nested(bytes, 0, 36)?") == 1
    assert first_native.count("frame_v1_hud_nested(bytes, 28, 28)?") == 1
    assert first_native.count("frame_v1_hud_nested(bytes, 20, 24)?") == 1
    assert "hud.wire_blends.iter().enumerate()" in first_native
    assert "pub(crate) fn decode_frame_v1_hud_batch(" in first_native
    assert "decode_hud_batch_payload(bytes)" in first_native
    assert "decode_frame_v1_hud_batch(hud_field)?;" in first_runtime
    assert "rebind_frame_v1(frame_hud_batch, frame_hud)?;" in first_runtime
    assert "self.renderer.ensure_hud_initialized(&frame_hud)?;" in first_runtime
    assert "self.renderer.upload_hud_patches(&frame_hud)?;" in first_runtime
    assert "frame_hud.patches.clear();" in first_runtime
    assert "self.draw_hud(generation, &frame_hud, framebuffer_size)?;" in first_runtime
    assert "frame.hud.blur_at" not in first_runtime
    assert "frame_hud_batch.blur_at != 0" in first_runtime
    adapter = (repo / "patches/horizon-078/gles2-hud-adapter.py").read_text(encoding="utf-8")
    assert "Frame v1 HUD cannot resolve inline player profiles" not in adapter
    assert "frame_v1_rebind_keeps_resolved_inline_profile_geometry" in adapter
    assert "frame_v1_hud_read_u32(vertices, at + 32)? != expected_text" in first_native
    assert "serialized_end > vertex_count as u32" in first_native
    assert "x_end > hud.atlas_width || y_end > hud.atlas_height" in first_native
    assert "patch_count != hud.base_patch_count" in first_native
    assert "\\n" not in first_native
    assert first_runtime.count("validate_frame_v1_hud_payload(hud_field, &frame_hud)?;") == 1
    assert "validate_frame_v1_hud_payload(hud_field, hud)?;" not in first_runtime
    assert first_runtime.index("decode_frame_v1_hud_batch(hud_field)?;") < first_runtime.index("rebind_frame_v1(frame_hud_batch, frame_hud)?;") < first_runtime.index("validate_frame_v1_hud_payload(hud_field, &frame_hud)?;")
    assert first_runtime.index("self.renderer.ensure_hud_initialized(&frame_hud)?;") < first_runtime.index("self.renderer.upload_hud_patches(&frame_hud)?;") < first_runtime.index("frame_hud.patches.clear();") < first_runtime.index("self.draw_hud(generation, &frame_hud, framebuffer_size)?;")

    apply()
    assert native.read_text(encoding="utf-8") == first_native
    assert runtime.read_text(encoding="utf-8") == first_runtime

print("Frame v1 HUD patcher installs once and is idempotent.")
