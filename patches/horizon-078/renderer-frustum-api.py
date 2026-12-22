#!/usr/bin/env python3
"""Move camera-frustum values and culling math into the GPU-free render-types crate."""
import argparse
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("source", type=Path)
root = parser.parse_args().source.resolve()
types = root / "crates/horizon-render-types/src/lib.rs"
types_manifest = root / "crates/horizon-render-types/Cargo.toml"
api_manifest = root / "crates/horizon-render-api/Cargo.toml"
game_manifest = root / "crates/horizon-client/Cargo.toml"
android_manifest = root / "crates/horizon-android/Cargo.toml"
api = root / "crates/horizon-render-api/src/lib.rs"
gfx = root / "crates/horizon-client-render/src/gfx.rs"
mesher = root / "crates/horizon-client/src/game.rs"
for path in (types, types_manifest, api, gfx, mesher, android_manifest):
    if not path.is_file():
        raise SystemExit(f"Missing frustum migration source: {path}")

t = types.read_text(encoding="utf-8")
tm = types_manifest.read_text(encoding="utf-8")
am = api_manifest.read_text(encoding="utf-8")
gm = game_manifest.read_text(encoding="utf-8")
hm = android_manifest.read_text(encoding="utf-8")
a = api.read_text(encoding="utf-8")
api_dependency = 'horizon-render-types = { path = "../horizon-render-types" }\n'
if api_dependency not in am:
    dependency_anchor = "[dependencies]\n"
    if am.count(dependency_anchor) != 1:
        raise SystemExit("Could not uniquely add horizon-render-types to horizon-render-api")
    am = am.replace(dependency_anchor, dependency_anchor + api_dependency, 1)
if api_dependency not in gm:
    dependency_anchor = "[dependencies]\n"
    if gm.count(dependency_anchor) != 1:
        raise SystemExit("Could not uniquely add horizon-render-types to horizon-client")
    gm = gm.replace(dependency_anchor, dependency_anchor + api_dependency, 1)
if api_dependency not in hm:
    dependency_anchor = "[dependencies]\n"
    if hm.count(dependency_anchor) != 1:
        raise SystemExit("Could not uniquely add horizon-render-types to horizon-android")
    hm = hm.replace(dependency_anchor, dependency_anchor + api_dependency, 1)
g = gfx.read_text(encoding="utf-8")
m = mesher.read_text(encoding="utf-8")

frustum_type = """/// Camera-relative clip planes shared by every rendering backend.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Frustum {
    planes: [[f32; 4]; 6],
}

impl Frustum {
    /// Construct from the six normalized clip planes in left/right/bottom/top/near/far order.
    pub const fn new(planes: [[f32; 4]; 6]) -> Self {
        Self { planes }
    }

    /// Whether the camera-relative box min..max is at least partly inside.
    pub fn intersects(&self, min: [f32; 3], max: [f32; 3]) -> bool {
        !self.planes.iter().any(|p| {
            let v = [
                if p[0] >= 0.0 { max[0] } else { min[0] },
                if p[1] >= 0.0 { max[1] } else { min[1] },
                if p[2] >= 0.0 { max[2] } else { min[2] },
            ];
            p[0] * v[0] + p[1] * v[1] + p[2] * v[2] + p[3] < 0.0
        })
    }

    /// Whether the camera-relative box min..max is entirely inside.
    pub fn contains(&self, min: [f32; 3], max: [f32; 3]) -> bool {
        self.planes.iter().all(|p| {
            let v = [
                if p[0] >= 0.0 { min[0] } else { max[0] },
                if p[1] >= 0.0 { min[1] } else { max[1] },
                if p[2] >= 0.0 { min[2] } else { max[2] },
            ];
            p[0] * v[0] + p[1] * v[1] + p[2] * v[2] + p[3] >= 0.0
        })
    }
}

"""
if "pub struct Frustum" not in t:
    anchor = "#[cfg(test)]\nmod tests {"
    if t.count(anchor) != 1:
        raise SystemExit("Could not uniquely locate horizon-render-types tests")
    t = t.replace(anchor, frustum_type + anchor, 1)
    test_anchor = "    #[test]\n    fn vertex_layouts_match_the_upload_contract() {"
    tests = """    #[test]
    fn frustum_intersection_and_containment_preserve_clip_plane_signs() {
        use super::Frustum;

        let frustum = Frustum::new([
            [1.0, 0.0, 0.0, 1.0],
            [-1.0, 0.0, 0.0, 1.0],
            [0.0, 1.0, 0.0, 1.0],
            [0.0, -1.0, 0.0, 1.0],
            [0.0, 0.0, 1.0, 1.0],
            [0.0, 0.0, -1.0, 1.0],
        ]);
        assert!(frustum.intersects([-0.25; 3], [0.25; 3]));
        assert!(!frustum.intersects([2.0, 0.0, 0.0], [3.0, 0.5, 0.5]));
        assert!(frustum.contains([-0.5; 3], [0.5; 3]));
        assert!(!frustum.contains([-2.0; 3], [0.5; 3]));
    }

"""
    if t.count(test_anchor) != 1:
        raise SystemExit("Could not locate render-types layout test")
    t = t.replace(test_anchor, tests + test_anchor, 1)
elif "pub const fn new(planes: [[f32; 4]; 6])" not in t:
    raise SystemExit("Existing Frustum definition has an unexpected shape")

# Expose the neutral Frustum through the existing shared render-data crate.
if "pub use horizon_render_types::Frustum;" not in g:
    import_anchor = "use wgpu::util::DeviceExt;\n"
    if g.count(import_anchor) != 1:
        raise SystemExit("Could not locate gfx.rs imports for Frustum re-export")
    g = g.replace(import_anchor, "pub use horizon_render_types::Frustum;\n" + import_anchor, 1)

old_type = """/// Camera-relative clip planes (`Frustum`).
#[derive(Clone, Copy, Debug)]
pub struct Frustum {
    planes: [Vec4; 6],
}
impl Frustum {
    /// Whether the camera-relative box `min..max` is at least partly inside.
    pub fn intersects(&self, min: Vec3, max: Vec3) -> bool {
        !self.planes.iter().any(|p| {
            let v = Vec3::new(
                if p.x >= 0.0 { max.x } else { min.x },
                if p.y >= 0.0 { max.y } else { min.y },
                if p.z >= 0.0 { max.z } else { min.z },
            );
            p.truncate().dot(v) + p.w < 0.0
        })
    }
    /// Whether the camera-relative box `min..max` is entirely inside. Then
    /// `intersects` accepts every box within it: each plane's distance only
    /// grows from this box's nearest corner to the inner box's farthest, and
    /// rounding keeps that order.
    pub fn contains(&self, min: Vec3, max: Vec3) -> bool {
        self.planes.iter().all(|p| {
            let v = Vec3::new(
                if p.x >= 0.0 { min.x } else { max.x },
                if p.y >= 0.0 { min.y } else { max.y },
                if p.z >= 0.0 { min.z } else { max.z },
            );
            p.truncate().dot(v) + p.w >= 0.0
        })
    }
}
"""
if old_type in g:
    g = g.replace(old_type, "", 1)
elif "pub struct Frustum" in g:
    raise SystemExit("Renderer-local Frustum exists but does not match pinned definition")

old_construct = """        Frustum {
            planes: frustum(views.cull().view_proj(bob)),
        }"""
new_construct = """        Frustum::new(
            frustum(views.cull().view_proj(bob)).map(|plane| plane.to_array()),
        )"""
if old_construct in g:
    g = g.replace(old_construct, new_construct, 1)
elif "Frustum::new(" not in g:
    raise SystemExit("Could not migrate camera_frustum constructor")

# Game stores a concrete WGPU Renderer on desktop, but a native
# GameRendererBackend on Android. The inherent WGPU method would otherwise
# shadow the backend-neutral trait method and keep accepting glam::Mat4.
old_wgpu_camera_frustum = """    pub fn camera_frustum(
        &self,
        fov_degrees: f32,
        yaw: f32,
        pitch: f32,
        bob: Mat4,
        depth_far: f32,
    ) -> Frustum {
        let views = ViewSet::single(self.screen_view(fov_degrees, yaw, pitch, depth_far));
        Frustum::new(
            frustum(views.cull().view_proj(bob)).map(|plane| plane.to_array()),
        )
    }
"""
new_wgpu_camera_frustum = """    pub fn camera_frustum(
        &self,
        fov_degrees: f32,
        yaw: f32,
        pitch: f32,
        bob: [[f32; 4]; 4],
        depth_far: f32,
    ) -> Frustum {
        let views = ViewSet::single(self.screen_view(fov_degrees, yaw, pitch, depth_far));
        Frustum::new(
            frustum(views.cull().view_proj(glam::Mat4::from_cols_array_2d(&bob)))
                .map(|plane| plane.to_array()),
        )
    }
"""
if old_wgpu_camera_frustum in g:
    g = g.replace(old_wgpu_camera_frustum, new_wgpu_camera_frustum, 1)
elif new_wgpu_camera_frustum not in g:
    raise SystemExit("Could not migrate the inherent WGPU camera_frustum matrix boundary")

# GameRendererBackend is the live Game abstraction. Keep frustum generation
# there so both WGPU and GLES2 use the same CPU culling contract; do not add a
# WGPU-only method to RenderBackend (the native backend does not own that type).
old_game_method = """    fn camera_frustum(
        &self,
        fov_degrees: f32,
        yaw: f32,
        pitch: f32,
        bob: glam::Mat4,
        depth_far: f32,
    ) -> horizon_client_render::gfx::Frustum {
        let [width, height] = self.screen_size();
        horizon_client_render::gfx::camera_frustum_for_screen(
            fov_degrees,
            yaw,
            pitch,
            bob,
            depth_far,
            width as f32 / height.max(1) as f32,
        )
    }
"""
new_game_method = """    fn camera_frustum(
        &self,
        fov_degrees: f32,
        yaw: f32,
        pitch: f32,
        bob: [[f32; 4]; 4],
        depth_far: f32,
    ) -> horizon_render_types::Frustum {
        let [width, height] = self.screen_size();
        horizon_client_render::gfx::camera_frustum_for_screen(
            fov_degrees,
            yaw,
            pitch,
            glam::Mat4::from_cols_array_2d(&bob),
            depth_far,
            width as f32 / height.max(1) as f32,
        )
    }
"""
if old_game_method in m:
    m = m.replace(old_game_method, new_game_method, 1)
elif new_game_method not in m:
    raise SystemExit("Could not uniquely migrate GameRendererBackend's shared CPU frustum method")

# Game uses only backend-neutral Frustum and fixed-size coordinate arrays.
old_field = "view_frustum: Option<horizon_client::gfx::Frustum>,"
new_field = "view_frustum: Option<horizon_render_types::Frustum>,"
if old_field in m:
    m = m.replace(old_field, new_field, 1)
elif new_field not in m:
    raise SystemExit("Could not locate Game view_frustum field")

old_call = """        self.view_frustum = self
            .renderer
            .as_ref()
            .map(|r| r.camera_frustum(fov_degrees, yaw, pitch, bob * spin, depth_far));"""
new_call = """        self.view_frustum = self
            .renderer
            .as_ref()
            .map(|r| r.camera_frustum(fov_degrees, yaw, pitch, (bob * spin).to_cols_array_2d(), depth_far));"""
if old_call in m:
    m = m.replace(old_call, new_call, 1)
elif new_call not in m:
    raise SystemExit("Could not locate Game camera_frustum call")

old_intersects = "v.intersects(o - glam::Vec3::ONE, o + glam::Vec3::splat(2.0))"
new_intersects = "v.intersects((o - glam::Vec3::ONE).to_array(), (o + glam::Vec3::splat(2.0)).to_array())"
if old_intersects in m:
    m = m.replace(old_intersects, new_intersects, 1)
elif new_intersects not in m:
    raise SystemExit("Could not locate Game frustum intersection call")

if old_field in m or old_game_method in m:
    raise SystemExit("GameRendererBackend still depends on the renderer-local Frustum or glam matrix API")
if "pub struct Frustum" in g:
    raise SystemExit("Renderer-local Frustum definition remains after extraction")
if "wgpu::" in a or "winit::" in a or "glam::" in a:
    raise SystemExit("RenderBackend API leaks renderer implementation or math-library types")

types.write_text(t, encoding="utf-8")
api_manifest.write_text(am, encoding="utf-8")
game_manifest.write_text(gm, encoding="utf-8")
android_manifest.write_text(hm, encoding="utf-8")
api.write_text(a, encoding="utf-8")
gfx.write_text(g, encoding="utf-8")
mesher.write_text(m, encoding="utf-8")
print("Moved Frustum planes and AABB culling into horizon-render-types; GameRendererBackend now uses a fixed-size matrix contract shared by WGPU and GLES2.")
