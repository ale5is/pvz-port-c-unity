from __future__ import annotations

import re
import sys
from pathlib import Path

if len(sys.argv) != 2:
    raise SystemExit("usage: check_android5_entity_overlay.py <horizon-source-root>")

root = Path(sys.argv[1]).resolve()
repo = Path(__file__).resolve().parents[1]
runtime_path = root / "crates/horizon-client/src/android/gles2_egl.rs"
runtime = runtime_path.read_text(encoding="utf-8")
shader = (repo / "tools/gles2-hud-prototype/app/src/main/cpp/gles2_terrain_renderer.cpp").read_text(encoding="utf-8")
vanilla = (root / "crates/horizon-client-render/src/overlay.rs").read_text(encoding="utf-8")
generated_shader_path = root / "crates/horizon-android/gles2-native/gles2_terrain_renderer.cpp"
if not generated_shader_path.is_file() or generated_shader_path.read_text(encoding="utf-8") != shader:
    raise SystemExit("Android native build must compile the exact checked GLES2 terrain/entity shader source")

guard = "!matches!(overlay, 0 | 1 | 5 | 7 | 8 | 9 | 10 | 11 | 12 | 13 | 14 | 15 | 16..=31 | 32 | 33 | 34 | 35 | 36) || tier_or_oit != 0"
filter_list = "&[0, 1, 5, 7, 8, 9, 10, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 36]"
if runtime.count(guard) != 1 or runtime.count(filter_list) != 1:
    raise SystemExit("GLES2 Runtime must admit the exact vanilla overlay set and route hurt/TNT/creeper overlays through the default entity pass")
if "overlay != 1 && overlay != 5" in runtime or "&[0, 7, 8, 9, 10, 36]" in runtime:
    raise SystemExit("GLES2 Runtime still rejects or drops vanilla OverlayTexture material groups")

alpha_values = [242, 229, 216, 203, 191, 178, 165, 152, 140, 127, 114, 101, 89, 76, 63]
vanilla_table = re.search(r"let vanilla = \[\s*([0-9,\s]+)\s*\];", vanilla)
if vanilla_table is None:
    raise SystemExit("Pinned OverlayTexture regression oracle is missing its vanilla alpha table")
upstream_alpha = [int(value) for value in re.findall(r"\d+", vanilla_table.group(1))]
if upstream_alpha != [255, *alpha_values]:
    raise SystemExit(f"GLES2 white overlay alpha table differs from pinned OverlayTexture oracle: {upstream_alpha}")
shader_start = shader.find("float white_overlay_alpha(float column)")
shader_end = shader.find("vec4 entity_overlay_texel(float overlay)", shader_start)
overlay_end = shader.find("void main()", shader_end)
if min(shader_start, shader_end, overlay_end) < 0:
    raise SystemExit("GLES2 entity fragment shader is missing its OverlayTexture helpers")
white_shader = shader[shader_start:shader_end]
actual_alpha = [int(value) for value in re.findall(r"return\s+(\d+)\.0\s*/\s*255\.0", white_shader)]
if actual_alpha != alpha_values:
    raise SystemExit(f"GLES2 white overlay alpha table differs from pinned OverlayTexture: {actual_alpha}")
overlay_shader = shader[shader_end:overlay_end]
for marker in (
    "overlay == 1.0 || overlay == 8.0",
    "178.0 / 255.0",
    "overlay == 5.0",
    "63.0 / 255.0",
    "overlay >= 16.0 && overlay < 32.0",
    "white_overlay_alpha(overlay - 16.0)",
):
    if marker not in overlay_shader:
        raise SystemExit("GLES2 entity OverlayTexture shader is missing " + marker)
if "HURT_TEXEL: [u8; 4] = [255, 0, 0, 0xB2]" not in vanilla or "pub fn white_alpha(u: u32)" not in vanilla:
    raise SystemExit("Pinned upstream OverlayTexture oracle changed; re-audit the native shader")
if shader.count("color.rgb = mix(overlay_color.rgb, color.rgb, overlay_color.a);") != 1:
    raise SystemExit("Entity overlay must be mixed exactly once before lighting")
mix_at = shader.find("color.rgb = mix(overlay_color.rgb, color.rgb, overlay_color.a);")
light_at = shader.find("color.rgb *= light;", mix_at)
glint_at = shader.find("if ((overlay == 7.0", light_at)
if not (0 <= mix_at < light_at < glint_at):
    raise SystemExit("OverlayTexture must be applied before lightmap and glint")
if "u_direct_uv > 0.5 ? entity_overlay_texel(overlay) : vec4(1.0)" not in shader:
    raise SystemExit("Terrain materials must not inherit entity OverlayTexture effects")

print("GLES2 hurt-red/TNT-flash/creeper-swell overlay parity, upstream alpha table and pre-lightmap ordering: PASS")
