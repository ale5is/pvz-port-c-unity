#!/usr/bin/env python3
"""Guard the native GLES2 world depth convention against pinned Horizon's reversed-Z."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CPP = ROOT / "tools/gles2-hud-prototype/app/src/main/cpp"
UPSTREAM = ROOT / "upstream/horizon-078/crates/horizon-client-render/src"


def read(path: Path) -> str:
    if not path.is_file():
        raise SystemExit(f"Missing depth-convention source: {path}")
    return path.read_text(encoding="utf-8")


def require(source: str, marker: str, label: str) -> None:
    if marker not in source:
        raise SystemExit(f"Reversed-Z contract mismatch ({label}): missing {marker!r}")


gfx = read(UPSTREAM / "gfx.rs")
require(gfx, "Mat4::perspective_rh(fov_degrees.to_radians(), aspect, far, 0.05)", "pinned world projection")
require(gfx, "wgpu::CompareFunction::GreaterEqual", "world depth comparison")
require(gfx, "wgpu::LoadOp::Clear(0.0)", "world depth clear")

terrain = read(CPP / "gles2_terrain_renderer.cpp")
sections_at = terrain.find("void Gles2TerrainRenderer::draw_sections(")
entity_at = terrain.find("bool Gles2TerrainRenderer::draw_entity_batch(")
if sections_at < 0 or entity_at < 0:
    raise SystemExit("GLES2 terrain/entity draw entry points are missing")
sections = terrain[sections_at:entity_at]
entities = terrain[entity_at:]
require(sections, "glDepthFunc(GL_GEQUAL);", "solid/translucent terrain depth")
require(entities, "glDepthFunc((see_through || celestial) ? GL_ALWAYS : GL_GEQUAL);", "entity/water/shadow/celestial depth")
require(terrain, "clip.z = 2.0 * clip.z - clip.w;", "WGPU [0,1] to GLES [-1,1] clip-depth remap")
require(terrain, "glPolygonOffset(1.0f, 10.0f);", "reversed-Z text depth bias")
require(terrain, "glPolygonOffset(0.015f, 128.0f);", "reversed-Z entity-shadow depth bias")
if "GL_LEQUAL" in sections or "GL_LEQUAL" in entities:
    raise SystemExit("World terrain/entity draw path still contains forward-Z GL_LEQUAL")

egl = read(CPP / "horizon_egl_owner.cpp")
require(egl, "glClearDepthf(0.0f);", "EGL world frame depth clear")
begin = egl.find("extern \"C\" int pavo_egl_begin_frame(")
end = egl.find('extern "C" int pavo_egl_swap(', begin)
if begin < 0 or end < 0 or egl.find("glClearDepthf(1.0f);", begin, end) >= 0:
    raise SystemExit("EGL world frame clear must not restore forward-Z depth")

lines = read(CPP / "gles2-line-renderer.cpp")
require(lines, "glDepthFunc(GL_GEQUAL);", "outline/debug line depth")
require(lines, "2.0 * line_start.z - line_start.w", "outline/debug clip-depth remap")

# HUD is an intentionally separate forward-Z attachment/pass. It clears its
# own depth to 1 and uses LEQUAL; this must not leak into the world pass.
hud = read(CPP / "gles2_hud_renderer.cpp")
require(hud, "glDepthFunc(GL_LEQUAL);", "HUD-local forward-Z depth")
require(hud, "glClearDepthf(1.0f); glClear(GL_DEPTH_BUFFER_BIT);", "HUD-local depth clear")

print("PASS: world terrain/entities/outline/debug share reversed-Z (clear 0, GEQUAL); HUD keeps isolated forward-Z clear 1/LEQUAL.")
