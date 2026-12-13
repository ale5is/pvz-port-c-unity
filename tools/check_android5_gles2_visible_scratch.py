#!/usr/bin/env python3
"""Guard reusable per-frame terrain visibility storage on GLES2."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
header = (ROOT / "tools/gles2-hud-prototype/app/src/main/cpp/gles2_terrain_renderer.h").read_text(encoding="utf-8")
source = (ROOT / "tools/gles2-hud-prototype/app/src/main/cpp/gles2_terrain_renderer.cpp").read_text(encoding="utf-8")

start = source.find("void Gles2TerrainRenderer::draw_sections(")
end = source.find("bool Gles2TerrainRenderer::update_lightmap(", start)
if start < 0 or end < 0:
    raise SystemExit("FAIL: cannot isolate GLES2 draw_sections")
draw = source[start:end]
checks = {
    "VisibleSection records are owned by the renderer": "struct VisibleSection {" in header and "std::vector<VisibleSection> visible_scratch_;" in header,
    "Each frame clears and reuses the persistent vector": "auto& visible = visible_scratch_;" in draw and "visible.clear();" in draw,
    "Vector grows only when current capacity is insufficient": "if (visible.capacity() < visible_capacity_needed)" in draw and "visible.reserve(visible_capacity_needed);" in draw,
    "Allocation failures remain explicit and fail the frame safely": "catch (const std::bad_alloc&)" in draw and "catch (const std::length_error&)" in draw,
    "Solid terrain ordering avoids stable_sort temporary allocations": "std::sort(visible.begin(), visible.end()" in draw and "std::stable_sort(visible.begin(), visible.end()" not in draw,
    "Translucent sections are still sorted back-to-front": "a.distance_squared > b.distance_squared" in draw,
    "Culling still runs before entries enter the scratch vector": "gles2_aabb_intersects_clip(mvp, origin, entry.second.bounds)" in draw and "visible.push_back(" in draw,
}
failed = [name for name, passed in checks.items() if not passed]
for name, passed in checks.items():
    print(("PASS: " if passed else "FAIL: ") + name)
if failed:
    raise SystemExit("GLES2 terrain visibility scratch contract is incomplete: " + "; ".join(failed))
print("PASS: GLES2 terrain reuses visibility storage without changing culling or translucent ordering.")
