#!/usr/bin/env python3
"""Guard reusable GLES2 terrain-animation pixel staging."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
adapter = (ROOT / "patches/horizon-078/gles2-terrain-adapter.py").read_text(encoding="utf-8")

checks = {
    "blend API writes into a caller-owned Vec": "pub fn blend_animation_rgba_into(" in adapter,
    "blend API preserves WGPU thousandth rounding": "(u32::from(a) * (1000 - interpolation_millis)" in adapter and "+ 500) / 1000" in adapter,
    "compatibility wrapper delegates to reusable buffer API": "blend_animation_rgba_into(&mut output, current, next, interpolation_millis)?;" in adapter,
    "sprite update API reuses an existing pixel Vec": "pub fn animated_sprite_update_into(" in adapter and "blend_animation_rgba_into(&mut update.pixels, current, next, blend.millis)?;" in adapter,
    "tracker retains output entries across frames": "if changed_count == output.len()" in adapter and "output.truncate(changed_count);" in adapter,
    "tracker no longer clears and drops all pixel buffers per collection": "output.clear();" not in adapter[adapter.find("pub fn collect_updates("):adapter.find("/// Acknowledge the batch")],
    "unit test checks stable capacity across interpolation updates": "animation_blend_output_reuses_capacity_and_preserves_rounding" in adapter and "assert_eq!(output.capacity(), capacity);" in adapter,
    "invalid animation frame inputs remain checked": "animation_blend_output_rejects_invalid_frames_without_panicking" in adapter,
}
failed = [name for name, passed in checks.items() if not passed]
for name, passed in checks.items():
    print(("PASS: " if passed else "FAIL: ") + name)
if failed:
    raise SystemExit("GLES2 terrain animation buffer contract incomplete: " + "; ".join(failed))
print("PASS: terrain animation staging retains pixel allocations across frames.")
