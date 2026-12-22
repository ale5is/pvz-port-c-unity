#!/usr/bin/env python3
"""Check the shared Game frustum contract and all migrated AABB call sites."""
import sys
import re
from pathlib import Path


if len(sys.argv) != 2:
    raise SystemExit("usage: check_android5_renderer_frustum.py <horizon-source-root>")

root = Path(sys.argv[1]).resolve()
paths = {
    "types": root / "crates/horizon-render-types/src/lib.rs",
    "api": root / "crates/horizon-render-api/src/lib.rs",
    "game_manifest": root / "crates/horizon-client/Cargo.toml",
    "android_manifest": root / "crates/horizon-android/Cargo.toml",
    "game": root / "crates/horizon-client/src/game.rs",
    "gfx": root / "crates/horizon-client-render/src/gfx.rs",
    "resident": root / "crates/horizon-client-render/src/gfx/resident.rs",
    "lod": root / "crates/horizon-client-render/src/gfx/lod.rs",
    "creatures": root / "crates/horizon-client/src/game/creatures.rs",
    "entity_culling": root / "crates/horizon-client/src/game/entity_culling.rs",
    "item_draw": root / "crates/horizon-client/src/game/item_draw.rs",
    "minecarts": root / "crates/horizon-client/src/game/minecarts.rs",
}
missing = [str(path) for path in paths.values() if not path.is_file()]
if missing:
    raise SystemExit("Missing frustum migration inputs: " + ", ".join(missing))
source = {name: path.read_text(encoding="utf-8") for name, path in paths.items()}

required = (
    ("types", "pub struct Frustum {", "GPU-free Frustum value"),
    ("types", "pub const fn new(planes: [[f32; 4]; 6]) -> Self", "fixed-size plane constructor"),
    ("types", "pub fn intersects(&self, min: [f32; 3], max: [f32; 3]) -> bool", "neutral AABB intersection"),
    ("types", "pub fn contains(&self, min: [f32; 3], max: [f32; 3]) -> bool", "neutral AABB containment"),
    ("types", "frustum_intersection_and_containment_preserve_clip_plane_signs", "plane-sign regression test"),
    ("gfx", "pub use horizon_render_types::Frustum;", "renderer compatibility re-export"),
    ("gfx", "bob: [[f32; 4]; 4]", "WGPU concrete renderer fixed-size matrix boundary"),
    ("gfx", "glam::Mat4::from_cols_array_2d(&bob)", "WGPU matrix conversion stays inside renderer"),
    ("game_manifest", 'horizon-render-types = { path = "../horizon-render-types" }', "Game direct neutral-type dependency"),
    ("android_manifest", 'horizon-render-types = { path = "../horizon-render-types" }', "Android direct neutral-type dependency"),
    ("game", "bob: [[f32; 4]; 4]", "Game backend fixed-size matrix boundary"),
    ("game", ") -> horizon_render_types::Frustum", "Game backend neutral return type"),
    ("game", "glam::Mat4::from_cols_array_2d(&bob)", "math conversion stays inside Game implementation"),
    ("game", "view_frustum: Option<horizon_render_types::Frustum>", "Game-owned neutral frustum field"),
    ("game", "(bob * spin).to_cols_array_2d()", "fixed-size camera matrix call"),
    ("game", ".to_array(), (o + glam::Vec3::splat(2.0)).to_array()", "block-entity AABB conversion"),
    ("gfx", "Frustum::intersects(self, min.to_array(), max.to_array())", "renderer Cull adapter"),
    ("resident", "frustum.contains(min.to_array(), (top + Vec3::splat(16.0)).to_array())", "resident AABB conversion"),
    ("lod", "frustum.intersects(min.as_vec3().to_array(), max.as_vec3().to_array())", "LOD AABB conversion"),
    ("creatures", "view.intersects(lo.to_array(), hi.to_array())", "creature AABB conversion"),
    ("entity_culling", ".as_vec3().to_array(),\n                (hi - camera + glam::DVec3::splat(0.5)).as_vec3().to_array(),", "entity AABB conversion"),
    ("item_draw", "view.intersects(lo.to_array(), hi.to_array())", "item AABB conversion"),
    ("minecarts", "view.intersects(lo.as_vec3().to_array(), hi.as_vec3().to_array())", "minecart AABB conversion"),
)
for name, marker, label in required:
    if marker not in source[name]:
        raise SystemExit("Missing " + label + " (" + name + ")")

for name in ("api",):
    for forbidden in ("wgpu::", "winit::", "EGLDisplay", "EGLContext", "GLuint"):
        if forbidden in source[name]:
            raise SystemExit(f"Backend-neutral {name} API leaks implementation type: {forbidden}")
trait_start = source["game"].find("pub(crate) trait GameRendererBackend:")
trait_end = source["game"].find('\ninclude!("android/gles2_game_backend.rs");', trait_start)
if trait_start < 0 or trait_end < 0:
    raise SystemExit("Could not isolate the shared GameRendererBackend contract")
game_trait = source["game"][trait_start:trait_end]
for forbidden in ("wgpu::", "winit::", "EGLDisplay", "EGLContext", "GLuint"):
    if forbidden in game_trait:
        raise SystemExit("GameRendererBackend leaks implementation type: " + forbidden)
for name in ("gfx", "resident", "lod"):
    if re.search(r"\bFrustum\s*\{\s*planes\s*:", source[name]):
        raise SystemExit("Renderer-local Frustum literal remains in " + name)
for name in ("game", "creatures", "entity_culling", "item_draw", "minecarts"):
    if "horizon_client::gfx::Frustum" in source[name] or "view.intersects(lo, hi)" in source[name]:
        raise SystemExit("Game code still depends on the renderer-local Frustum in " + name)
if "fn camera_frustum(" in source["api"]:
    raise SystemExit("Frustum API was incorrectly attached to the WGPU-only RenderBackend trait")
if "bob: glam::Mat4" in game_trait:
    raise SystemExit("GameRendererBackend still accepts a glam matrix across its backend boundary")

print("PASS: Frustum and AABB culling use fixed-size GPU-free render types.")
print("PASS: GameRendererBackend shares one CPU frustum contract across WGPU and GLES2.")
print("PASS: all audited Game, resident and LOD AABB call sites use neutral arrays.")
