#!/usr/bin/env python3
"""Install the reusable GLES2 C++ backend into Horizon's Android cdylib build."""
import argparse
from pathlib import Path
import shutil
import subprocess

parser = argparse.ArgumentParser()
parser.add_argument("source", type=Path)
root = parser.parse_args().source.resolve()
repo = Path(__file__).resolve().parents[2]
prototype_cpp_source = repo / "tools/gles2-hud-prototype/app/src/main/cpp"
native_cpp_source = repo / "upstream/horizon-078/crates/horizon-android/gles2-native"
destination = root / "crates/horizon-android/gles2-native"
destination.mkdir(parents=True, exist_ok=True)

# The prototype is a shader/test harness, not the production bridge ABI.
# Preserve the checked-in native bridge (sky/stars/LOD/entity signatures) as
# the production source; copy its coupled bridge/renderer files as one compatible set.
# Other reusable renderer modules still come from the prototype tree.
SELECTIVE_NATIVE_FILES = {
    "gles2_terrain_renderer.h",
    "gles2_terrain_renderer.cpp",
    "horizon_gles2_bridge.h",
    "horizon_gles2_bridge.cpp",
    "horizon_gles2_frame_v1.h",
    "gles2-sky-background.h",
    "gles2-sky-background.cpp",
    "gles2-stars-renderer.h",
    "gles2-stars-renderer.cpp",
}

for name in (
    "gles2_mesh_bounds.h",
    "gles2_lod_fade.h",
    "gles2_section_visibility.h",
    "gles2_glint_phase.h",
    "gles2_lightning_batch_contract.h",
    "gles2_end_portal_contract.h",
    "gles2_energy_swirl_contract.h",
    "gles2_terrain_partition.h",
    "gles2_terrain_renderer.h",
    "gles2_terrain_renderer.cpp",
    "gles2_hud_renderer.h",
    "gles2_hud_renderer.cpp",
    "gles2_hud_runs.h",
    "gles2_weather_renderer.h",
    "gles2_weather_renderer.cpp",
    "gles2_border_renderer.h",
    "gles2_border_renderer.cpp",
    "gles2_entity_outline_contract.h",
    "gles2_entity_outline_renderer.h",
    "gles2_entity_outline_renderer.cpp",
    "gles2-line-renderer.h",
    "gles2-line-renderer.cpp",
    "horizon_terrain_adapter.h",
    "horizon_terrain_adapter.cpp",
    "horizon_gles2_bridge.h",
    "horizon_gles2_frame_v1.h",
    "gles2-sky-background.h",
    "gles2-sky-background.cpp",
    "gles2-stars-renderer.h",
    "gles2-stars-renderer.cpp",
    "horizon_gles2_bridge.cpp",
    "horizon_egl_owner.h",
    "horizon_egl_owner.cpp",
):
    source_root = native_cpp_source if name in SELECTIVE_NATIVE_FILES else prototype_cpp_source
    source_file = source_root / name
    if not source_file.is_file():
        raise SystemExit(f"Missing native GLES2 source: {source_file}")
    target = destination / name
    content = source_file.read_bytes()
    if name in SELECTIVE_NATIVE_FILES:
        # These files are one reviewed production ABI/renderer set. The CI
        # target is a clean upstream clone whose same-named files are stale;
        # always install the local set together before checking field markers.
        target.write_bytes(content)
        continue
    if target.exists() and target.read_bytes() != content:
        target.write_bytes(content)
    elif not target.exists():
        target.write_bytes(content)

field46_markers = {
    "gles2_terrain_renderer.cpp": "Gles2TerrainRenderer::set_emissive_layers(",
    "gles2_terrain_renderer.h": "kMaxEmissiveLayers = 32",
    "horizon_gles2_bridge.cpp": "pavo_gles2_set_emissive_layers(",
    "horizon_gles2_bridge.h": "pavo_gles2_set_emissive_layers(",
    "horizon_gles2_frame_v1.h": "kMaxFrameV1EmissiveLayers = 32u",
}
field46_states = {
    name: marker in (destination / name).read_text(encoding="utf-8")
    for name, marker in field46_markers.items()
}
if not all(field46_states.values()):
    if any(field46_states.values()):
        missing = [name for name, present in field46_states.items() if not present]
        raise SystemExit(
            "Partially installed native field-46 backend; refusing a mixed patch: "
            + ", ".join(missing)
        )
    field46_patch = repo / "patches/horizon-078/android5-field46-native.patch"
    if not field46_patch.is_file():
        raise SystemExit(f"Missing reviewed field-46 native patch: {field46_patch}")
    applied = subprocess.run(
        ["git", "apply", "-p1", "--whitespace=nowarn", str(field46_patch)],
        cwd=root, capture_output=True, text=True,
    )
    if applied.returncode != 0:
        raise SystemExit(
            "Could not apply the selective Frame v1 field-46 native patch:\n"
            + applied.stdout + applied.stderr
        )

lightmap_module = root / "crates/horizon-client-render/src/gles2_lightmap.rs"
lightmap_source = r'''//! CPU lightmap generation shared by the Android GLES2 renderer.
//! Equations and pixel order mirror gfx::Renderer::update_lightmap.
use crate::environment::Sky;

/// Build the 16×16 RGBA lightmap. Rows are sky light; columns are block light.
pub fn build(
    sky: &Sky, darkness: f32, gamma: f32, night_vision: f32,
    flicker: f32, boss_darken: f32, fullbright: bool,
) -> [u8; 16 * 16 * 4] {
    // Android GLES drivers are less forgiving of invalid uniforms than the
    // desktop WGPU path. Sanitize frame-derived scalars before any arithmetic
    // so NaN/Inf cannot poison the entire 16x16 upload.
    let finite_or = |value: f32, fallback: f32| {
        if value.is_finite() { value } else { fallback }
    };
    let unit = |value: f32, fallback: f32| finite_or(value, fallback).clamp(0.0, 1.0);
    let darkness = unit(darkness, 0.0);
    let gamma = unit(gamma, 0.0);
    let night_vision = unit(night_vision, 0.0);
    let flicker = finite_or(flicker, 0.0).clamp(-1.0, 1.0);
    let boss_darken = unit(boss_darken, 0.0);
    let brightness = |level: f32| level / (4.0 - 3.0 * level);
    let mut pixels = [0u8; 16 * 16 * 4];
    for s in 0..16 {
        for b in 0..16 {
            let block_level = b as f32 / 15.0;
            let sky_level = s as f32 / 15.0;
            let block_brightness = brightness(block_level) * (1.4 + flicker);
            let sky_brightness = brightness(sky_level) * sky.sky_light_factor;
            let mut color = [
                sky.ambient_light_color[0].max(0.6 * night_vision),
                sky.ambient_light_color[1].max(0.6 * night_vision),
                sky.ambient_light_color[2].max(0.6 * night_vision),
            ];
            for c in 0..3 {
                color[c] += sky.sky_light_color[c] * sky_brightness;
            }
            let parabolic = (2.0 * block_level - 1.0).powi(2);
            for c in 0..3 {
                let block_color = sky.block_light_tint[c]
                    + (1.0 - sky.block_light_tint[c]) * (0.9 * parabolic);
                color[c] += block_color * block_brightness;
                let darkened = color[c] * [0.7, 0.6, 0.6][c];
                color[c] += (darkened - color[c]) * boss_darken;
                color[c] = (color[c] - darkness).clamp(0.0, 1.0);
            }
            let max = color[0].max(color[1]).max(color[2]).max(1e-6);
            let inverted = 1.0 - max;
            let scaled = 1.0 - inverted.powi(4);
            let factor = scaled / max;
            for channel in &mut color {
                let not_gamma = *channel * factor;
                *channel += (not_gamma - *channel) * gamma;
            }
            let i = (s * 16 + b) * 4;
            pixels[i] = (color[0] * 255.0) as u8;
            pixels[i + 1] = (color[1] * 255.0) as u8;
            pixels[i + 2] = (color[2] * 255.0) as u8;
            pixels[i + 3] = 255;
        }
    }
    if fullbright { pixels.fill(255); }
    pixels
}

#[cfg(test)]
mod tests {
    use super::build;
    use crate::environment::Sky;

    #[test]
    fn fullbright_is_opaque_white() {
        let pixels = build(&Sky::default(), 0.0, 0.0, 0.0, 0.0, 0.0, true);
        assert!(pixels.chunks_exact(4).all(|p| p == [255, 255, 255, 255]));
    }

    #[test]
    fn normal_lightmap_has_rgba_alpha() {
        let pixels = build(&Sky::default(), 0.0, 0.0, 0.0, 0.0, 0.0, false);
        assert_eq!(pixels.len(), 16 * 16 * 4);
        assert!(pixels.chunks_exact(4).all(|p| p[3] == 255));
    }

    #[test]
    fn known_sky_and_light_inputs_match_the_wgpu_lightmap_equations() {
        let sky = Sky {
            sky_light_factor: 0.8,
            sky_light_color: [0.2, 0.3, 0.4],
            block_light_tint: [0.4, 0.5, 0.6],
            ambient_light_color: [0.1, 0.2, 0.3],
            ..Sky::default()
        };
        let pixels = build(&sky, 0.1, 0.35, 0.25, 0.05, 0.2, false);
        let sample = (8 * 16 + 7) * 4;
        assert_eq!(&pixels[sample..sample + 4], &[62, 92, 140, 255]);
    }

    #[test]
    fn non_finite_frame_scalars_never_poison_lightmap_bytes() {
        let pixels = build(
            &Sky::default(),
            f32::NAN,
            f32::INFINITY,
            f32::NEG_INFINITY,
            f32::NAN,
            f32::INFINITY,
            false,
        );
        let baseline = build(&Sky::default(), 0.0, 0.0, 0.0, 0.0, 0.0, false);
        assert_eq!(pixels.len(), 16 * 16 * 4);
        assert_eq!(pixels, baseline, "non-finite scalars must use documented safe defaults");
    }
}
'''
if lightmap_module.exists() and lightmap_module.read_text(encoding="utf-8") != lightmap_source:
    raise SystemExit("Existing GLES2 lightmap module differs; refusing to overwrite")
if not lightmap_module.exists():
    lightmap_module.write_text(lightmap_source, encoding="utf-8")

render_lib = root / "crates/horizon-client-render/src/lib.rs"
render_lib_text = render_lib.read_text(encoding="utf-8")
lightmap_decl = "pub mod gles2_lightmap;\n"
if lightmap_decl not in render_lib_text:
    anchor_lib = "pub mod gfx;\n"
    if render_lib_text.count(anchor_lib) != 1:
        raise SystemExit("Could not uniquely expose the GLES2 lightmap module")
    render_lib.write_text(render_lib_text.replace(anchor_lib, anchor_lib + lightmap_decl), encoding="utf-8")

cargo = root / "crates/horizon-android/Cargo.toml"
cargo_text = cargo.read_text(encoding="utf-8")
render_api_dep = 'horizon-render-api = { path = "../horizon-render-api" }\n'
if render_api_dep not in cargo_text:
    dependency_anchor = "[dependencies]\n"
    if cargo_text.count(dependency_anchor) != 1:
        raise SystemExit("Could not uniquely add the render API dependency to horizon-android")
    cargo_text = cargo_text.replace(dependency_anchor, dependency_anchor + render_api_dep)
build_dep = '[build-dependencies]\ncc = "1.2"\n'
if "[build-dependencies]" not in cargo_text:
    cargo_text = cargo_text.rstrip() + "\n\n" + build_dep
elif 'cc = "1.2"' not in cargo_text:
    raise SystemExit("horizon-android already has build-dependencies without the expected cc pin")
cargo.write_text(cargo_text.rstrip() + "\n", encoding="utf-8")

build_rs = root / "crates/horizon-android/build.rs"
build_source = r'''use std::env;
use std::path::PathBuf;

fn main() {
    println!("cargo:rerun-if-changed=build.rs");
    let target = env::var("CARGO_CFG_TARGET_OS").unwrap_or_default();
    if target != "android" {
        return;
    }
    println!("cargo:rustc-link-arg=-Wl,--build-id=sha1");

    let root = PathBuf::from(env::var_os("CARGO_MANIFEST_DIR").expect("manifest directory"));
    let native = root.join("gles2-native");
    for file in [
        "gles2_mesh_bounds.h",
        "gles2_lod_fade.h",
        "gles2_section_visibility.h",
        "gles2_glint_phase.h",
        "gles2_lightning_batch_contract.h",
        "gles2_end_portal_contract.h",
        "gles2_energy_swirl_contract.h",
        "gles2_terrain_partition.h",
        "gles2_terrain_renderer.h",
        "gles2_terrain_renderer.cpp",
        "gles2_hud_renderer.h",
        "gles2_hud_renderer.cpp",
        "gles2_hud_runs.h",
        "gles2_weather_renderer.h",
        "gles2_weather_renderer.cpp",
        "gles2_border_renderer.h",
        "gles2_border_renderer.cpp",
        "gles2_entity_outline_contract.h",
        "gles2_entity_outline_renderer.h",
        "gles2_entity_outline_renderer.cpp",
        "gles2-line-renderer.h",
        "gles2-line-renderer.cpp",
        "horizon_terrain_adapter.h",
        "horizon_terrain_adapter.cpp",
        "horizon_gles2_bridge.h",
        "horizon_gles2_frame_v1.h",
        "gles2-sky-background.h",
        "gles2-sky-background.cpp",
        "gles2-stars-renderer.h",
        "gles2-stars-renderer.cpp",
        "horizon_gles2_bridge.cpp",
        "horizon_egl_owner.h",
        "horizon_egl_owner.cpp",
    ] {
        println!("cargo:rerun-if-changed={}", native.join(file).display());
    }

    cc::Build::new()
        .cpp(true)
        .std("c++17")
        .include(&native)
        .file(native.join("gles2_terrain_renderer.cpp"))
        .file(native.join("gles2_hud_renderer.cpp"))
        .file(native.join("gles2_weather_renderer.cpp"))
        .file(native.join("gles2_border_renderer.cpp"))
        .file(native.join("gles2_entity_outline_renderer.cpp"))
        .file(native.join("gles2-line-renderer.cpp"))
        .file(native.join("horizon_terrain_adapter.cpp"))
        .file(native.join("gles2-sky-background.cpp"))
        .file(native.join("gles2-stars-renderer.cpp"))
        .file(native.join("horizon_gles2_bridge.cpp"))
        .file(native.join("horizon_egl_owner.cpp"))
        .compile("pavo_horizon_gles2");

    println!("cargo:rustc-link-lib=EGL");
    println!("cargo:rustc-link-lib=GLESv2");
    println!("cargo:rustc-link-lib=android");
    println!("cargo:rustc-link-lib=log");
}
'''
upstream_build = '''fn main() {
    // Android tombstones can match a native frame to the exact private symbols.
    // This affects the final ELF only, not code generation or release optimization.
    if std::env::var("CARGO_CFG_TARGET_OS").as_deref() == Ok("android") {
        println!("cargo:rustc-link-arg=-Wl,--build-id=sha1");
    }
}
'''
if build_rs.exists():
    existing_build = build_rs.read_text(encoding="utf-8")
    if existing_build == upstream_build or existing_build == build_source:
        build_rs.write_text(build_source, encoding="utf-8")
    else:
        # Later native-pass patchers append their C++ translation units to this
        # generated build script. Preserve those reviewed additions on reruns,
        # but still repair the complete rerun-if-changed header inventory.
        recognized = (
            "for file in [",
            "native.join(file)",
            '.file(native.join("horizon_gles2_bridge.cpp"))',
            '.file(native.join("horizon_egl_owner.cpp"))',
            'cargo:rustc-link-lib=EGL',
            'cargo:rustc-link-lib=GLESv2',
        )
        if not all(marker in existing_build for marker in recognized):
            raise SystemExit("Existing horizon-android/build.rs differs from the recognized GLES2 build chain; refusing to overwrite")
        header_marker = '        "horizon_gles2_frame_v1.h",\n'
        if header_marker not in existing_build:
            anchor = '        "horizon_gles2_bridge.h",\n'
            if existing_build.count(anchor) != 1:
                raise SystemExit("Could not uniquely add Frame v1 header to the existing Cargo rerun list")
            existing_build = existing_build.replace(anchor, anchor + header_marker, 1)
        if existing_build.count(header_marker) != 1:
            raise SystemExit("Frame v1 header appears more than once in Cargo rerun tracking")
        hud_runs_marker = '        "gles2_hud_runs.h",\n'
        if hud_runs_marker not in existing_build:
            anchor = '        "gles2_hud_renderer.cpp",\n'
            if existing_build.count(anchor) != 1:
                raise SystemExit("Could not uniquely add the HUD run header to the Cargo rerun list")
            existing_build = existing_build.replace(anchor, anchor + hud_runs_marker, 1)
        if existing_build.count(hud_runs_marker) != 1:
            raise SystemExit("HUD run header appears more than once in Cargo rerun tracking")
        for marker, anchor, label in (
            ('        "gles2_section_visibility.h",\n', '        "gles2_terrain_renderer.h",\n', "section visibility header"),
            ('        "gles2_end_portal_contract.h",\n', '        "gles2_lightning_batch_contract.h",\n', "End portal contract header"),
            ('        "gles2_energy_swirl_contract.h",\n', '        "gles2_end_portal_contract.h",\n', "energy-swirl contract header"),
            ('        "gles2_border_renderer.h",\n', '        "gles2_weather_renderer.cpp",\n', "border renderer header"),
            ('        "gles2_border_renderer.cpp",\n', '        "gles2_border_renderer.h",\n', "border renderer source"),
            ('        "gles2_entity_outline_contract.h",\n', '        "gles2_border_renderer.cpp",\n', "entity outline contract header"),
            ('        "gles2_entity_outline_renderer.h",\n', '        "gles2_border_renderer.cpp",\n', "entity outline renderer header"),
            ('        "gles2_entity_outline_renderer.cpp",\n', '        "gles2_entity_outline_renderer.h",\n', "entity outline renderer source"),
        ):
            if marker not in existing_build:
                if existing_build.count(anchor) != 1:
                    raise SystemExit(f"Could not uniquely add {label} to the Cargo rerun list")
                existing_build = existing_build.replace(anchor, anchor + marker, 1)
            if existing_build.count(marker) != 1:
                raise SystemExit(f"Native {label} appears more than once in Cargo rerun tracking")
        border_source = '.file(native.join("gles2_border_renderer.cpp"))'
        if border_source not in existing_build:
            anchor = '.file(native.join("gles2_weather_renderer.cpp"))'
            if existing_build.count(anchor) != 1:
                raise SystemExit("Could not uniquely add border renderer translation unit to the Android build")
            existing_build = existing_build.replace(anchor, anchor + "\n        " + border_source, 1)
        if existing_build.count(border_source) != 1:
            raise SystemExit("Border renderer translation unit appears more than once in the Android build")
        sky_source = '.file(native.join("gles2-sky-background.cpp"))'
        if sky_source not in existing_build:
            anchor = '.file(native.join("horizon_terrain_adapter.cpp"))'
            if existing_build.count(anchor) != 1:
                raise SystemExit("Could not uniquely add sky background renderer translation unit to the Android build")
            existing_build = existing_build.replace(anchor, anchor + "\n        " + sky_source, 1)
        if existing_build.count(sky_source) != 1:
            raise SystemExit("Sky background renderer translation unit appears more than once in the Android build")
        stars_source = '.file(native.join("gles2-stars-renderer.cpp"))'
        if stars_source not in existing_build:
            anchor = sky_source
            if existing_build.count(anchor) != 1:
                raise SystemExit("Could not uniquely add stars renderer translation unit to the Android build")
            existing_build = existing_build.replace(anchor, anchor + "\n        " + stars_source, 1)
        if existing_build.count(stars_source) != 1:
            raise SystemExit("Stars renderer translation unit appears more than once in the Android build")
        outline_source = '.file(native.join("gles2_entity_outline_renderer.cpp"))'
        if outline_source not in existing_build:
            anchor = '.file(native.join("gles2_border_renderer.cpp"))'
            if existing_build.count(anchor) != 1:
                raise SystemExit("Could not uniquely add entity outline renderer translation unit to the Android build")
            existing_build = existing_build.replace(anchor, anchor + "\n        " + outline_source, 1)
        if existing_build.count(outline_source) != 1:
            raise SystemExit("Entity outline renderer translation unit appears more than once in the Android build")
        build_rs.write_text(existing_build, encoding="utf-8")
else:
    build_rs.write_text(build_source, encoding="utf-8")

rust_module = root / "crates/horizon-android/gles2_native.rs"
rust_source = r'''use std::ffi::{CStr, c_char, c_void};
use horizon_render_api::WindowGeneration;
use std::marker::PhantomData;
use std::ptr::NonNull;
use std::thread::{self, ThreadId};

const _: () = assert!(std::mem::size_of::<horizon_client_render::gles2_hud::Gles2HudVertex>() == 36);
const _: () = assert!(std::mem::size_of::<horizon_client_render::gles2_hud::Gles2DrawRun>() == 28);
const _: () = assert!(std::mem::size_of::<horizon_client_render::gles2_hud::Gles2HudPatch>() == 16 + std::mem::size_of::<usize>());

#[repr(C)]
#[derive(Clone, Copy)]
pub(crate) struct HorizonTerrainVertex {
    pub position: [f32; 3],
    pub uv: [u16; 2],
    pub layer: u16,
    pub light: u16,
    pub color: u32,
}
const _: () = assert!(std::mem::size_of::<HorizonTerrainVertex>() == 24);

#[repr(C)]
#[derive(Clone, Copy, Default)]
pub(crate) struct Gles2EntityVertex {
    pub position: [f32; 3],
    pub uv: [f32; 2],
    pub atlas_origin: [f32; 2],
    pub atlas_scale: [f32; 2],
    pub color: [u8; 4],
    pub emission: u8,
    pub material_flags: u8,
    pub light: [u8; 2],
    /// Low 16-bit overlay id; paired with entity_tier in GLES2 attribute 6.
    pub opaque_layer: f32,
    /// HDR tier packed in Vertex::layer bits 16..23; exact as an f32 integer.
    pub entity_tier: f32,
    /// Horizon Vertex::glint_uv. Bound as attribute 7 only for direct-UV entities.
    pub glint_uv: [f32; 2],
}
const _: () = assert!(std::mem::size_of::<Gles2EntityVertex>() == 60);
const _: () = assert!(std::mem::offset_of!(Gles2EntityVertex, uv) == 12);
const _: () = assert!(std::mem::offset_of!(Gles2EntityVertex, atlas_origin) == 20);
const _: () = assert!(std::mem::offset_of!(Gles2EntityVertex, atlas_scale) == 28);
const _: () = assert!(std::mem::offset_of!(Gles2EntityVertex, color) == 36);
const _: () = assert!(std::mem::offset_of!(Gles2EntityVertex, emission) == 40);
const _: () = assert!(std::mem::offset_of!(Gles2EntityVertex, light) == 42);
const _: () = assert!(std::mem::offset_of!(Gles2EntityVertex, opaque_layer) == 44);
const _: () = assert!(std::mem::offset_of!(Gles2EntityVertex, entity_tier) == 48);
const _: () = assert!(std::mem::offset_of!(Gles2EntityVertex, glint_uv) == 52);

#[repr(C)]
#[derive(Clone, Copy, Default)]
pub(crate) struct Gles2WeatherVertex {
    pub position: [f32; 3],
    pub uv: [f32; 2],
    pub rect: [f32; 4],
    pub color: [u8; 4],
    pub light_color: [f32; 4],
}
const _: () = assert!(std::mem::size_of::<Gles2WeatherVertex>() == 56);
const _: () = assert!(std::mem::offset_of!(Gles2WeatherVertex, uv) == 12);
const _: () = assert!(std::mem::offset_of!(Gles2WeatherVertex, rect) == 20);
const _: () = assert!(std::mem::offset_of!(Gles2WeatherVertex, color) == 36);
const _: () = assert!(std::mem::offset_of!(Gles2WeatherVertex, light_color) == 40);

pub(crate) type Gles2CloudVertex = horizon_client_render::clouds::Gles2Vertex;
const _: () = assert!(std::mem::size_of::<Gles2CloudVertex>() == 16);
const _: () = assert!(std::mem::offset_of!(Gles2CloudVertex, face_index) == 12);

/// Match WGPU's Snorm8x4 conversion: -128 and -127 both map to -1.0.
fn snorm8(value: i8) -> f32 {
    f32::from(value.max(-127)) / 127.0
}

/// Horizon's WGSL Out.cull is flat per quad; the GLES2 varying used for the
/// equivalent discard must therefore be constant across all four vertices.
fn entity_culls_back(normal_w: i8) -> bool {
    let normal_w = snorm8(normal_w);
    normal_w > 0.0 && normal_w < 0.5
}

/// Verify quad-local material identity and flat cull mode before any frame can
/// clear the EGL back buffer. Bits 25..31 are reserved by the pinned contract.
pub(crate) fn entity_quad_metadata_is_valid(
    source: &[horizon_client_render::mesher::Vertex],
) -> bool {
    source.len() % 4 == 0 && source.chunks_exact(4).all(|quad| {
        let layer = quad[0].layer;
        let cull_back = entity_culls_back(quad[0].normal[3]);
        layer & 0xfe00_0000 == 0 && quad.iter().all(|vertex| {
            vertex.layer == layer && entity_culls_back(vertex.normal[3]) == cull_back
        })
    })
}

/// Beacon overlay 6 stores its normalized atlas V origin/range in Vertex::light.
/// Validate the packed per-quad payload before begin_frame can clear the last
/// complete image; the converter repeats these checks at the upload boundary.
pub(crate) fn beacon_layers_supported(
    source: &[horizon_client_render::mesher::Vertex],
) -> bool {
    source.len() % 4 == 0 && source.chunks_exact(4).all(|quad| {
        if quad[0].layer & 0xffff != 6 { return true; }
        let packed = quad[0].light;
        let origin = packed & 0xffff;
        let range = packed >> 16;
        range != 0
            && origin + range <= 65536
            && quad.iter().all(|vertex| {
                vertex.layer == quad[0].layer
                    && vertex.light == packed
                    && vertex.normal == [0; 4]
                    && vertex.color == quad[0].color
            })
    })
}

/// Reject non-finite entity payloads before begin_frame clears the presentable
/// back buffer. The converter repeats this check at upload, but that is too late
/// to preserve the previous complete frame after a malformed Frame v1 record.
pub(crate) fn entity_vertices_are_finite(
    source: &[horizon_client_render::mesher::Vertex],
) -> bool {
    source.iter().all(|vertex| {
        vertex.pos.iter().chain(vertex.uv.iter()).chain(vertex.glint_uv.iter())
            .all(|value| value.is_finite())
    })
}

pub(crate) fn dynamic_lights_are_finite(source: &[[f32; 4]]) -> bool {
    source.iter().flatten().all(|value| value.is_finite())
}

pub(crate) fn dynamic_lights_are_valid(source: &[[f32; 4]]) -> bool {
    source.len() <= horizon_client_render::dynamic_light::MAX
        && dynamic_lights_are_finite(source)
        && source.iter().all(|light| {
            light[3] >= 1.0 && light[3] <= 15.0 && light[3].fract() == 0.0
        })
}

/// Maximum reusable triangle staging capacity for entity, additive,
/// see-through, first-person hand, celestial, End-sky and crumbling batches. Every quad
/// expands to six triangle vertices; the largest batch owns the reusable scratch.
/// The TEXT_SEE_THROUGH pipeline emits the unlit name-tag overlay (layer 2)
/// without HDR/OIT tier bits. Other see-through materials need their own pass.
pub(crate) fn see_through_layers_supported(
    source: &[horizon_client_render::mesher::Vertex],
) -> bool {
    source.iter().all(|vertex| {
        (vertex.layer & 0xffff) == 2 && (vertex.layer & 0x01ff_0000) == 0
    })
}

/// The hand pass reuses the native entity/glint shader only for the vanilla
/// material overlays whose depth/blend/texture behavior is already matched.
/// HDR tier, OIT and reserved layer bits require independent passes.
fn hand_layer_supported(layer: u32) -> bool {
    matches!(layer & 0xffff, 0 | 7 | 8 | 32 | 33 | 36)
        && (layer & 0x01ff_0000) == 0
        && (layer & 0xfe00_0000) == 0
}

pub(crate) fn hand_layers_supported(
    source: &[horizon_client_render::mesher::Vertex],
) -> bool {
    source.iter().all(|vertex| hand_layer_supported(vertex.layer))
}

/// The vanilla celestial pass accepts only the unlit sky-body overlay and
/// tier values used by the Overworld sun/moon and End flash. Other overlays or
/// reserved bits need their own pass and must not be silently reinterpreted.
fn celestial_layer_supported(layer: u32) -> bool {
    (layer & 0xffff) == 2
        && ((layer >> 16) & 0xff) <= 4
        && (layer & 0x0100_0000) == 0
        && (layer & 0xfe00_0000) == 0
}

fn celestial_vertex_supported(vertex: &horizon_client_render::mesher::Vertex) -> bool {
    celestial_layer_supported(vertex.layer)
        && vertex.light == 0
        && vertex.normal == [0; 4]
        && vertex.uv.iter().all(|value| value.is_finite() && (0.0..=1.0).contains(value))
}

pub(crate) fn celestial_layers_supported(
    source: &[horizon_client_render::mesher::Vertex],
) -> bool {
    source.iter().all(celestial_vertex_supported)
}

pub(crate) fn crumbling_sprite_supported(rect: [f32; 4]) -> bool {
    rect.iter().all(|value| value.is_finite())
        && rect[0] >= 0.0 && rect[1] >= 0.0
        && rect[2] > 0.0 && rect[3] > 0.0
        && rect[0] + rect[2] <= 1.00001
        && rect[1] + rect[3] <= 1.00001
}

pub(crate) fn end_portal_sprites_supported(
    sprites: [f32; 8], atlas_width: u32, atlas_height: u32,
) -> bool {
    if atlas_width == 0 || atlas_height == 0 { return false; }
    for index in 0..2 {
        let offset = index * 4;
        let rect = [sprites[offset], sprites[offset + 1], sprites[offset + 2], sprites[offset + 3]];
        if !crumbling_sprite_supported(rect)
            || rect[2] * (atlas_width as f32) < 1.0
            || rect[3] * (atlas_height as f32) < 1.0
        {
            return false;
        }
    }
    true
}

pub(crate) fn end_portal_layers_supported(
    source: &[horizon_client_render::mesher::Vertex],
) -> bool {
    source.len() % 4 == 0 && source.chunks_exact(4).all(|quad| {
        let layer = quad[0].layer;
        if !matches!(layer & 0xffff, 9 | 10) { return true; }
        layer & 0x01ff_0000 == 0
            && layer & 0xfe00_0000 == 0
            && quad.iter().all(|vertex| {
                vertex.layer == layer
                    && vertex.pos.iter().all(|value| value.is_finite())
                    && vertex.color == 0
                    && vertex.light == 0
                    && vertex.normal == [0; 4]
                    && vertex.uv == [0.0; 2]
                    && vertex.glint_uv == [0.0; 2]
            })
    })
}

pub(crate) fn shader_game_time_supported(value: f32) -> bool {
    value.is_finite() && (0.0..=1.0).contains(&value)
}

pub(crate) fn crumbling_layers_supported(
    source: &[horizon_client_render::mesher::Vertex],
) -> bool {
    source.len() % 4 == 0 && source.chunks_exact(4).all(|quad| {
        let layer = quad[0].layer;
        if !matches!(layer & 0xffff, 11 | 12) { return true; }
        layer & 0x01ff_0000 == 0
            && layer & 0xfe00_0000 == 0
            && quad.iter().all(|vertex| {
                vertex.layer == layer && vertex.color == 0xffff_ffff
                    && vertex.pos.iter().all(|value| value.is_finite())
                    && vertex.uv.iter().all(|value| value.is_finite() && value.abs() <= 2.0)
                    && vertex.light == quad[0].light
            })
    })
}

pub(crate) fn energy_swirl_layers_supported(
    source: &[horizon_client_render::mesher::Vertex],
    atlas_width: u32,
    atlas_height: u32,
) -> bool {
    fn axis_fits(origin: u16, size: u16, dimension: u32) -> bool {
        if dimension == 0 { return false; }
        let origin_px = (f64::from(origin) / 65535.0 * f64::from(dimension)).round() as u64;
        let size_px = (f64::from(size) / 65535.0 * f64::from(dimension)).round() as u64;
        size_px >= 1 && origin_px.checked_add(size_px).is_some_and(|end| end <= u64::from(dimension))
    }
    source.len() % 4 == 0 && source.chunks_exact(4).all(|quad| {
            let layer = quad[0].layer;
            if layer & 0xffff != 34 { return true; }
            if atlas_width == 0 || atlas_height == 0 { return false; }
            let origin = quad[0].light;
            let size = quad[0].color;
            layer & 0x01ff_0000 == 0
                && layer & 0xfe00_0000 == 0
                && axis_fits(origin as u16, size as u16, atlas_width)
                && axis_fits((origin >> 16) as u16, (size >> 16) as u16, atlas_height)
                && quad.iter().all(|vertex| {
                    vertex.layer == layer && vertex.normal == [0; 4]
                        && vertex.color == size && vertex.light == origin
                        && vertex.pos.iter().all(|value| value.is_finite())
                        && vertex.uv.iter().all(|value| value.is_finite() && value.abs() <= 2.0)
                        && vertex.glint_uv == [0.0; 2]
                })
        })
}

pub(crate) fn end_sky_uv_supported(uv: [f32; 4]) -> bool {
    uv.iter().all(|value| value.is_finite())
        && uv[0] >= 0.0 && uv[1] >= 0.0
        && uv[2] <= 1.0 && uv[3] <= 1.0
        && uv[0] < uv[2] && uv[1] < uv[3]
}

pub(crate) fn entity_scratch_capacity_for_batches(
    counts: [usize; 6],
) -> Result<usize, String> {
    if counts.iter().any(|count| count % 4 != 0) {
        return Err("Horizon entity staging requires complete four-vertex quads".to_owned());
    }
    let max_quads = counts.iter().map(|count| count / 4).max().unwrap_or(0);
    max_quads.checked_mul(6)
        .ok_or_else(|| "Horizon entity staging capacity overflow".to_owned())
}

fn frame_v1_field_bytes<'a>(field: &'a NativeFrameFieldViewV1, expected_id: u32, expected_stride: u32) -> Result<&'a [u8], String> {
    if field.field_id != expected_id || field.element_stride != expected_stride {
        return Err(format!("Frame v1 field {expected_id} has an unexpected ID or stride"));
    }
    let expected_bytes = (field.element_count as usize).checked_mul(expected_stride as usize)
        .ok_or_else(|| format!("Frame v1 field {expected_id} byte count overflow"))?;
    if expected_bytes != field.payload_bytes as usize {
        return Err(format!("Frame v1 field {expected_id} payload length does not match its element count"));
    }
    if expected_bytes == 0 { return Ok(&[]); }
    if field.data.is_null() { return Err(format!("Frame v1 field {expected_id} has a null non-empty payload")); }
    Ok(unsafe { std::slice::from_raw_parts(field.data, expected_bytes) })
}

pub(crate) fn decode_frame_v1_f64x6_records(
    field: &NativeFrameFieldViewV1, expected_id: u32,
) -> Result<Vec<[f64; 6]>, String> {
    let bytes = frame_v1_field_bytes(field, expected_id, 48)?;
    let mut output = Vec::new();
    output.try_reserve_exact(field.element_count as usize)
        .map_err(|_| format!("Frame v1 field {expected_id} allocation failed"))?;
    for record in bytes.chunks_exact(48) {
        let mut values = [0.0f64; 6];
        for (index, value) in values.iter_mut().enumerate() {
            let offset = index * 8;
            let mut raw = [0u8; 8];
            raw.copy_from_slice(&record[offset..offset + 8]);
            *value = f64::from_le_bytes(raw);
            if !value.is_finite() {
                return Err(format!("Frame v1 outline field {expected_id} contains a non-finite endpoint"));
            }
        }
        output.push(values);
    }
    Ok(output)
}

pub(crate) fn decode_frame_v1_line_records(
    field: &NativeFrameFieldViewV1, expected_id: u32,
) -> Result<Vec<[f32; 8]>, String> {
    let bytes = frame_v1_field_bytes(field, expected_id, 32)?;
    let mut output = Vec::new();
    output.try_reserve_exact(field.element_count as usize)
        .map_err(|_| format!("Frame v1 field {expected_id} allocation failed"))?;
    for (line_index, record) in bytes.chunks_exact(32).enumerate() {
        let mut values = [0.0f32; 8];
        for (index, value) in values.iter_mut().enumerate() {
            let offset = index * 4;
            let mut raw = [0u8; 4];
            raw.copy_from_slice(&record[offset..offset + 4]);
            *value = f32::from_le_bytes(raw);
            // The colour at [6] is an opaque packed ARGB word. It may be any
            // 32-bit pattern, including NaN bit patterns, and is never numeric.
            if index != 6 && !value.is_finite() {
                return Err(format!("Frame v1 line field {expected_id} record {line_index} contains a non-finite coordinate or width"));
            }
        }
        let dx = values[3] - values[0];
        let dy = values[4] - values[1];
        let dz = values[5] - values[2];
        if values[7] <= 0.0 || !dx.is_finite() || !dy.is_finite() || !dz.is_finite()
            || dx * dx + dy * dy + dz * dz <= 1.0e-20
        {
            return Err(format!("Frame v1 line field {expected_id} record {line_index} has an invalid width or degenerate segment"));
        }
        output.push(values);
    }
    Ok(output)
}

pub(crate) fn decode_frame_v1_entity_vertices(field: &NativeFrameFieldViewV1, expected_id: u32) -> Result<Vec<horizon_client_render::mesher::Vertex>, String> {
    let bytes = frame_v1_field_bytes(field, expected_id, 44)?;
    horizon_client_render::gles2_frame_v1::decode_entity_vertices(bytes, field.element_count)
        .map_err(|error| format!("Frame v1 entity field {expected_id} decode failed: {error:?}"))
}

// Frame field 40 is the vanilla glowing-entity outline quad stream. Keep its
// four-vertex topology: the GLES2 outline renderer owns the same [0,1,2,0,2,3]
// index pattern as the upstream WGPU entity pass. Expanding to six vertices
// would waste CPU/GPU memory and violate the native outline VBO contract.
pub(crate) const MAX_GLOWING_OUTLINE_VERTICES: usize = 65_536;

pub(crate) fn decode_frame_v1_entity_outline_vertices_into(
    field: &NativeFrameFieldViewV1,
    output: &mut Vec<Gles2EntityVertex>,
) -> Result<(), String> {
    output.clear();
    let bytes = frame_v1_field_bytes(field, 40, 44)?;
    let vertex_count = field.element_count as usize;
    if vertex_count > MAX_GLOWING_OUTLINE_VERTICES || vertex_count % 4 != 0 {
        return Err(format!(
            "Frame v1 glowing outline field 40 must contain complete quads within the {MAX_GLOWING_OUTLINE_VERTICES}-vertex GLES2 budget"
        ));
    }
    output.try_reserve_exact(vertex_count)
        .map_err(|_| "Not enough memory to reserve Frame v1 glowing-outline vertices before frame clear".to_owned())?;

    let read_f32 = |record: &[u8], offset: usize| {
        f32::from_le_bytes(record[offset..offset + 4].try_into().unwrap())
    };
    let mut quad_layer = 0u32;
    for (index, record) in bytes.chunks_exact(44).enumerate() {
        let position = [read_f32(record, 0), read_f32(record, 4), read_f32(record, 8)];
        let uv = [read_f32(record, 12), read_f32(record, 16)];
        let layer = u32::from_le_bytes(record[20..24].try_into().unwrap());
        let color = u32::from_le_bytes(record[24..28].try_into().unwrap());
        if !position.iter().chain(uv.iter()).all(|value| value.is_finite()) {
            return Err(format!("Frame v1 glowing outline vertex {index} contains a non-finite position or UV"));
        }
        if layer & 0xfe00_0000 != 0 {
            return Err(format!("Frame v1 glowing outline vertex {index} contains reserved entity layer bits"));
        }
        if index % 4 == 0 {
            quad_layer = layer;
        } else if layer != quad_layer {
            return Err(format!("Frame v1 glowing outline quad {} mixes entity material metadata", index / 4));
        }
        let mut native = Gles2EntityVertex::default();
        native.position = position;
        native.uv = uv;
        native.color = color.to_le_bytes();
        output.push(native);
    }
    Ok(())
}

pub(crate) fn decode_frame_v1_dynamic_lights_into(
    field: &NativeFrameFieldViewV1,
    output: &mut [[f32; 4]; horizon_client_render::gles2_frame_v1::MAX_DYNAMIC_LIGHTS],
) -> Result<usize, String> {
    let bytes = frame_v1_field_bytes(field, 44, 16)?;
    horizon_client_render::gles2_frame_v1::decode_dynamic_lights_into(bytes, field.element_count, output)
        .map_err(|error| format!("Frame v1 dynamic-light decode failed: {error:?}"))
}

pub(crate) fn decode_frame_v1_dynamic_lights(field: &NativeFrameFieldViewV1) -> Result<Vec<[f32; 4]>, String> {
    let bytes = frame_v1_field_bytes(field, 44, 16)?;
    horizon_client_render::gles2_frame_v1::decode_dynamic_lights(bytes, field.element_count)
        .map_err(|error| format!("Frame v1 dynamic-light decode failed: {error:?}"))
}
pub(crate) fn decode_frame_v1_colored_lights_into(
    field: &NativeFrameFieldViewV1,
    output: &mut [horizon_client_render::dynamic_light::Colored; horizon_client_render::dynamic_light::MAX],
) -> Result<usize, String> {
    let bytes = frame_v1_field_bytes(field, 45, 32)?;
    horizon_client_render::gles2_frame_v1::decode_colored_lights_into(
        bytes, field.element_count, output,
    ).map_err(|error| format!("Frame v1 colored-light decode failed: {error:?}"))
}

pub(crate) fn decode_frame_v1_emissive_layers_into(
    field: &NativeFrameFieldViewV1,
    output: &mut [[u32; 4]; horizon_client_render::gles2_frame_v1::MAX_EMISSIVE_LAYERS],
) -> Result<usize, String> {
    const FIELD_ID: u32 = 46;
    const VALUE_TYPE: u32 = 29;
    const STRIDE: u32 = 16;
    if field.value_type != VALUE_TYPE || field.element_type != VALUE_TYPE {
        return Err("Frame v1 emissive layers have an unexpected value/element type".to_owned());
    }
    if field.element_count == 0 && (field.payload_bytes != 0 || !field.data.is_null()) {
        return Err("Frame v1 empty emissive layers are not canonical".to_owned());
    }
    let count = field.element_count as usize;
    if count > horizon_client_render::gles2_frame_v1::MAX_EMISSIVE_LAYERS {
        return Err("Frame v1 emissive layer count exceeds 32".to_owned());
    }
    let bytes = frame_v1_field_bytes(field, FIELD_ID, STRIDE)?;
    let mut next = [[0u32; 4]; horizon_client_render::gles2_frame_v1::MAX_EMISSIVE_LAYERS];
    let mut previous_base = None;
    for (index, record) in bytes.chunks_exact(STRIDE as usize).enumerate() {
        let mut words = [0u32; 4];
        for (word, chunk) in words.iter_mut().zip(record.chunks_exact(4)) {
            *word = u32::from_le_bytes(chunk.try_into().unwrap());
        }
        if words[2] != 0 || words[3] != 0 {
            return Err(format!("Frame v1 emissive layer record {index} has nonzero reserved words"));
        }
        if words[0] > 0x7fff || words[1] > 0x7fff {
            return Err(format!("Frame v1 emissive layer record {index} exceeds the 15-bit terrain atlas layer range"));
        }
        if previous_base.is_some_and(|previous| words[0] <= previous) {
            return Err("Frame v1 emissive layer base IDs must be strictly increasing".to_owned());
        }
        previous_base = Some(words[0]);
        next[index] = words;
    }
    *output = next;
    Ok(count)
}

// Game::weather_geometry clamps radius to 15 and visits an inclusive 31x31 grid.
const MAX_WEATHER_SOURCE_VERTICES: usize = 31 * 31 * 4;

/// Match entity.wgsl's vertex-stage lightmap sample. The texture is 16×16
/// RGBA8 with linear filtering; the normalized UV is clamped to texel centres.
fn weather_vertex_light_color(
    position: [f32; 3], sky_light: u8, block_light: u8,
    dynamic_lights: &[[f32; 4]], lightmap: &[u8; 16 * 16 * 4],
) -> Result<[f32; 4], String> {
    if dynamic_lights.len() > horizon_client_render::dynamic_light::MAX
        || dynamic_lights.iter().any(|light| {
            light.iter().any(|value| !value.is_finite()) || !(0.0 < light[3] && light[3] <= 15.0)
        })
    {
        return Err("Frame v1 weather dynamic lights exceed the bounded finite source contract".to_owned());
    }
    let dynamic_block = horizon_client_render::dynamic_light::level_at(position, dynamic_lights) * 16.0;
    if !dynamic_block.is_finite() {
        return Err("Frame v1 weather dynamic block light is non-finite".to_owned());
    }
    let block = (block_light as f32).max(dynamic_block);
    // entity.wgsl: clamp(l / 256 + 0.5 / 16, 0.5 / 16, 15.5 / 16).
    // Convert the normalized coordinate to texel space (uv * 16 - 0.5).
    let uv_x = (block / 256.0 + 0.5 / 16.0).clamp(0.5 / 16.0, 15.5 / 16.0);
    let uv_y = (sky_light as f32 / 256.0 + 0.5 / 16.0).clamp(0.5 / 16.0, 15.5 / 16.0);
    let x = (uv_x * 16.0 - 0.5).clamp(0.0, 15.0);
    let y = (uv_y * 16.0 - 0.5).clamp(0.0, 15.0);
    let x0 = x.floor() as usize;
    let y0 = y.floor() as usize;
    let x1 = (x0 + 1).min(15);
    let y1 = (y0 + 1).min(15);
    let tx = x - x0 as f32;
    let ty = y - y0 as f32;
    let mut color = [0.0f32; 4];
    for channel in 0..4 {
        let texel = |sx: usize, sy: usize| lightmap[(sy * 16 + sx) * 4 + channel] as f32 / 255.0;
        let top = texel(x0, y0) + (texel(x1, y0) - texel(x0, y0)) * tx;
        let bottom = texel(x0, y1) + (texel(x1, y1) - texel(x0, y1)) * tx;
        color[channel] = top + (bottom - top) * ty;
    }
    if color.iter().all(|value| value.is_finite()) { Ok(color) }
    else { Err("Frame v1 weather sampled a non-finite lightmap colour".to_owned()) }
}

/// entity.wgsl::weather_phase evaluated on the CPU so GLSL ES 1.00 does not
/// need uint64 arithmetic. Rust's f64 addition rounds the snow base + f32 drift
/// to the same IEEE-754 binary64 result before the final f32 cast.
fn weather_phase(animation: [f32; 4], bases: [u32; 4], snow: bool, time: [f32; 4]) -> Result<[f32; 2], String> {
    let phase = if !snow {
        let ticks = time[0] + animation[1];
        let t = ticks + time[2];
        let step = -t / 32.0;
        let offset = step * animation[0];
        [0.0, offset % 32.0]
    } else {
        let t = time[0] + time[2];
        let u_time = t * 0.01;
        let du = u_time * animation[2];
        let v_time = t * animation[3];
        let dv = v_time * 0.001;
        let base_u = f64::from_bits(u64::from(bases[0]) | (u64::from(bases[1]) << 32));
        let base_v = f64::from_bits(u64::from(bases[2]) | (u64::from(bases[3]) << 32));
        if !base_u.is_finite() || !base_v.is_finite() || !(0.0..1.0).contains(&base_u)
            || !(0.0..1.0).contains(&base_v)
        {
            return Err("Frame v1 weather snow base is outside the upstream [0,1) range".to_owned());
        }
        let u = (base_u + f64::from(du)) as f32;
        let v = (base_v + f64::from(dv)) as f32;
        let fall_time = time[1] + time[2];
        let fall = -fall_time / 512.0;
        [u, fall + v]
    };
    if phase.iter().all(|value| value.is_finite()) { Ok(phase) }
    else { Err("Frame v1 weather animation produced a non-finite UV phase".to_owned()) }
}

pub(crate) fn decode_frame_v1_weather_vertices_into(
    vertices_field: &NativeFrameFieldViewV1,
    time_field: &NativeFrameFieldViewV1,
    dynamic_lights: &[[f32; 4]],
    lightmap: &[u8; 16 * 16 * 4],
    atlas_width: u32,
    atlas_height: u32,
    output: &mut Vec<Gles2WeatherVertex>,
) -> Result<(), String> {
    output.clear();
    let bytes = frame_v1_field_bytes(vertices_field, 42, 80)?;
    let time_bytes = frame_v1_field_bytes(time_field, 43, 16)?;
    if time_field.element_count != 1 || atlas_width == 0 || atlas_height == 0 {
        return Err("Frame v1 weather requires one time record and a non-empty shared entity atlas".to_owned());
    }
    if vertices_field.element_count as usize > MAX_WEATHER_SOURCE_VERTICES {
        return Err(format!("Frame v1 weather exceeds the vanilla 31×31 column limit ({MAX_WEATHER_SOURCE_VERTICES} vertices)"));
    }
    if bytes.len() % 320 != 0 {
        return Err("Frame v1 weather must contain complete four-vertex quads".to_owned());
    }
    let mut time = [0.0f32; 4];
    for (index, value) in time.iter_mut().enumerate() {
        let offset = index * 4;
        *value = f32::from_le_bytes(time_bytes[offset..offset + 4].try_into().unwrap());
        if !value.is_finite() { return Err("Frame v1 weather time contains a non-finite value".to_owned()); }
    }
    if !(0.0..=131_071.0).contains(&time[0]) || time[0].fract() != 0.0
        || !(0.0..=511.0).contains(&time[1]) || time[1].fract() != 0.0
        || !(0.0..=1.0).contains(&time[2]) || time[3] != 0.0
    {
        return Err("Frame v1 weather time does not match WeatherTime::new".to_owned());
    }
    let quad_count = bytes.len() / 320;
    let output_count = quad_count.checked_mul(4)
        .ok_or_else(|| "Frame v1 weather vertex count overflow".to_owned())?;
    output.try_reserve_exact(output_count)
        .map_err(|_| "Not enough memory to reserve GLES2 weather staging before frame clear".to_owned())?;

    for (quad_index, quad) in bytes.chunks_exact(320).enumerate() {
        let read_f32 = |record: &[u8], offset: usize| {
            f32::from_le_bytes(record[offset..offset + 4].try_into().unwrap())
        };
        let first = &quad[..80];
        let mut rect = [0.0f32; 4];
        let mut animation = [0.0f32; 4];
        let mut bases = [0u32; 4];
        for i in 0..4 {
            rect[i] = read_f32(first, 20 + i * 4);
            animation[i] = read_f32(first, 36 + i * 4);
            bases[i] = u32::from_le_bytes(first[52 + i * 4..56 + i * 4].try_into().unwrap());
        }
        if !rect.iter().chain(animation.iter()).all(|value| value.is_finite()) {
            return Err(format!("Frame v1 weather quad {quad_index} contains non-finite atlas or animation data"));
        }
        let atlas_width_f = atlas_width as f32;
        let atlas_height_f = atlas_height as f32;
        let origin_x = (rect[0] * atlas_width_f).round();
        let origin_y = (rect[1] * atlas_height_f).round();
        let pixel_width = (rect[2] * atlas_width_f).round().max(1.0);
        let pixel_height = (rect[3] * atlas_height_f).round().max(1.0);
        let rect_end_x = origin_x + pixel_width;
        let rect_end_y = origin_y + pixel_height;
        if rect[0] < 0.0 || rect[1] < 0.0 || rect[2] <= 0.0 || rect[3] <= 0.0
            || !origin_x.is_finite() || !origin_y.is_finite()
            || !rect_end_x.is_finite() || !rect_end_y.is_finite()
            || origin_x < 0.0 || origin_y < 0.0
            || rect_end_x > atlas_width_f || rect_end_y > atlas_height_f
        {
            return Err(format!("Frame v1 weather quad {quad_index} has a sprite rectangle outside the live entity atlas"));
        }
        let color_word = u32::from_le_bytes(first[68..72].try_into().unwrap());
        let packed_light = u32::from_le_bytes(first[72..76].try_into().unwrap());
        let snow_word = u32::from_le_bytes(first[76..80].try_into().unwrap());
        if snow_word > 1 || packed_light >> 16 != 0 {
            return Err(format!("Frame v1 weather quad {quad_index} has invalid snow or light flags"));
        }
        let sky_light = (packed_light & 0xff) as u8;
        let block_light = ((packed_light >> 8) & 0xff) as u8;
        if sky_light > 240 || block_light > 240 || sky_light % 16 != 0 || block_light % 16 != 0 {
            return Err(format!("Frame v1 weather quad {quad_index} has invalid packed sky/block light"));
        }
        let phase = weather_phase(animation, bases, snow_word != 0, time)?;
        let mut staged = [Gles2WeatherVertex::default(); 4];
        for vertex_index in 0..4 {
            let record = &quad[vertex_index * 80..(vertex_index + 1) * 80];
            if record[20..36] != first[20..36] || record[36..52] != first[36..52]
                || record[52..68] != first[52..68] || record[68..80] != first[68..80]
            {
                return Err(format!("Frame v1 weather quad {quad_index} mixes per-quad sprite, animation, colour, light or snow metadata"));
            }
            let mut position = [0.0f32; 3];
            let mut uv = [0.0f32; 2];
            for i in 0..3 { position[i] = read_f32(record, i * 4); }
            for i in 0..2 { uv[i] = read_f32(record, 12 + i * 4) + phase[i]; }
            if !position.iter().chain(uv.iter()).all(|value| value.is_finite()) {
                return Err(format!("Frame v1 weather quad {quad_index} vertex {vertex_index} has a non-finite position or animated UV"));
            }
            staged[vertex_index] = Gles2WeatherVertex {
                position,
                uv,
                rect,
                color: color_word.to_le_bytes(),
                light_color: weather_vertex_light_color(position, sky_light, block_light, dynamic_lights, lightmap)?,
            };
        }
        // Keep the Frame v1 four-vertex quad intact. The native retained EBO
        // uses gfx.rs::Renderer::quad_indices [0,1,2, 0,2,3].
        output.extend_from_slice(&staged);
    }
    Ok(())
}
pub(crate) fn decode_frame_v1_f32(field: &NativeFrameFieldViewV1, expected_id: u32) -> Result<f32, String> {{
    let bytes = frame_v1_field_bytes(field, expected_id, 4)?;
    horizon_client_render::gles2_frame_v1::decode_f32_scalar(bytes, field.element_count)
        .map_err(|error| format!("Frame v1 scalar field {expected_id} decode failed: {error:?}"))
}}

pub(crate) fn decode_frame_v1_u64(field: &NativeFrameFieldViewV1, expected_id: u32) -> Result<u64, String> {{
    let bytes = frame_v1_field_bytes(field, expected_id, 8)?;
    horizon_client_render::gles2_terrain::decode_frame_v1_u64(bytes, field.element_count)
        .map_err(|error| format!("Frame v1 U64 field {expected_id} decode failed: {error}"))
}}
pub(crate) fn decode_frame_v1_bool32(field: &NativeFrameFieldViewV1, expected_id: u32) -> Result<bool, String> {{
    let bytes = frame_v1_field_bytes(field, expected_id, 4)?;
    horizon_client_render::gles2_frame_v1::decode_bool32(bytes, field.element_count)
        .map_err(|error| format!("Frame v1 BOOL32 field {expected_id} decode failed: {error:?}"))
}}

pub(crate) fn decode_frame_v1_optional_f32x4(field: &NativeFrameFieldViewV1, expected_id: u32) -> Result<Option<[f32; 4]>, String> {{
    let bytes = frame_v1_field_bytes(field, expected_id, 16)?;
    horizon_client_render::gles2_frame_v1::decode_optional_f32x4(bytes, field.element_count)
        .map_err(|error| format!("Frame v1 optional vector field {expected_id} decode failed: {error:?}"))
}}

pub(crate) fn decode_frame_v1_optional_f32x2(field: &NativeFrameFieldViewV1, expected_id: u32) -> Result<Option<[f32; 2]>, String> {{
    let bytes = frame_v1_field_bytes(field, expected_id, 8)?;
    horizon_client_render::gles2_frame_v1::decode_optional_f32x2(bytes, field.element_count)
        .map_err(|error| format!("Frame v1 optional F32X2 field {expected_id} decode failed: {error:?}"))
}}

pub(crate) fn decode_frame_v1_f32x3(field: &NativeFrameFieldViewV1, expected_id: u32) -> Result<[f32; 3], String> {{
    let bytes = frame_v1_field_bytes(field, expected_id, 12)?;
    horizon_client_render::gles2_frame_v1::decode_f32x3(bytes, field.element_count)
        .map_err(|error| format!("Frame v1 F32X3 field {expected_id} decode failed: {error:?}"))
}}

pub(crate) fn decode_frame_v1_f64x3(field: &NativeFrameFieldViewV1, expected_id: u32) -> Result<[f64; 3], String> {{
    let bytes = frame_v1_field_bytes(field, expected_id, 24)?;
    horizon_client_render::gles2_frame_v1::decode_f64x3(bytes, field.element_count)
        .map_err(|error| format!("Frame v1 F64X3 field {expected_id} decode failed: {error:?}"))
}}

/// Camera/entity-eye values used by upstream shader-pack uniforms and camera overlays.
/// The GLES2 path preserves this snapshot even though shader-pack uniforms are gated.
/// Eye and rotation are intentionally retained for a future supported pack path.
#[allow(dead_code)]
#[derive(Clone, Copy, Debug, PartialEq)]
pub(crate) struct FrameV1PlayerCamera {{
    pub(crate) eye: [f64; 3],
    pub(crate) eye_rotation: [f32; 2],
    pub(crate) first_person: bool,
}}

pub(crate) fn decode_frame_v1_player_camera(
    eye: &NativeFrameFieldViewV1,
    eye_rotation: &NativeFrameFieldViewV1,
    first_person: &NativeFrameFieldViewV1,
) -> Result<FrameV1PlayerCamera, String> {{
    Ok(FrameV1PlayerCamera {{
        eye: decode_frame_v1_f64x3(eye, 5)?,
        eye_rotation: decode_frame_v1_f32x2(eye_rotation, 6)?,
        first_person: decode_frame_v1_bool32(first_person, 7)?,
    }})
}}

pub(crate) fn decode_frame_v1_atlas_rects<const N: usize>(field: &NativeFrameFieldViewV1, expected_id: u32) -> Result<[f32; N], String> {{
    let stride = N.checked_mul(4)
        .and_then(|value| u32::try_from(value).ok())
        .ok_or_else(|| format!("Frame v1 field {expected_id} stride overflow"))?;
    let bytes = frame_v1_field_bytes(field, expected_id, stride)?;
    horizon_client_render::gles2_frame_v1::decode_atlas_rects::<N>(bytes, field.element_count)
        .map_err(|error| format!("Frame v1 atlas rectangle field {expected_id} decode failed: {error:?}"))
}}

pub(crate) fn decode_frame_v1_f32_array<const N: usize>(field: &NativeFrameFieldViewV1, expected_id: u32) -> Result<[f32; N], String> {{
    let stride = N.checked_mul(4)
        .and_then(|value| u32::try_from(value).ok())
        .ok_or_else(|| format!("Frame v1 field {expected_id} stride overflow"))?;
    let bytes = frame_v1_field_bytes(field, expected_id, stride)?;
    horizon_client_render::gles2_frame_v1::decode_f32_array::<N>(bytes, field.element_count)
        .map_err(|error| format!("Frame v1 F32 array field {expected_id} decode failed: {error:?}"))
}}

fn validate_frame_v1_atlas_rects<const N: usize>(name: &str, values: [f32; N]) -> Result<(), String> {{
    if N % 4 != 0 {{
        return Err(format!("Frame v1 {name} atlas rectangle array has an invalid length"));
    }}
    for (index, chunk) in values.chunks_exact(4).enumerate() {{
        let rect: [f32; 4] = chunk.try_into()
            .map_err(|_| format!("Frame v1 {name} atlas rectangle decode failed"))?;
        if rect == [0.0; 4] {{
            continue;
        }}
        let [u, v, width, height] = rect;
        let u_end = u + width;
        let v_end = v + height;
        if !u_end.is_finite() || !v_end.is_finite()
            || u < 0.0 || v < 0.0 || width <= 0.0 || height <= 0.0
            || u_end > 1.00001 || v_end > 1.00001
        {{
            return Err(format!("Frame v1 {name} atlas rectangle {index} is outside normalized atlas bounds"));
        }}
    }}
    Ok(())
}}

pub(crate) fn decode_frame_v1_optional_fogdata(field: &NativeFrameFieldViewV1, expected_id: u32) -> Result<Option<horizon_client_render::fog::FogData>, String> {{
    let bytes = frame_v1_field_bytes(field, expected_id, 40)?;
    horizon_client_render::gles2_frame_v1::decode_optional_fogdata(bytes, field.element_count)
        .map_err(|error| format!("Frame v1 FogData field {expected_id} decode failed: {error:?}"))
}}

#[derive(Clone, Copy)]
pub(crate) struct FrameV1Clouds {{
    pub uv: [f32; 2],
    pub camera: [f64; 3],
    pub time: i64,
    pub partial_tick: f64,
    pub range: i32,
    pub fast: bool,
    pub color: [f32; 4],
}}

pub(crate) fn decode_frame_v1_clouds(
    field: &NativeFrameFieldViewV1,
    texture: &mut (u32, u32, Vec<bool>),
) -> Result<Option<FrameV1Clouds>, String> {{
    if field.field_id != 47 {{
        return Err(format!("Frame v1 cloud decoder received field {{}}", field.field_id));
    }}
    if field.element_count == 0 {{
        if field.payload_bytes != 0 {{
            return Err("Frame v1 absent cloud field contains payload bytes".to_owned());
        }}
        texture.0 = 0;
        texture.1 = 0;
        texture.2.clear();
        return Ok(None);
    }}
    if field.element_count != 1 || field.data.is_null() || field.payload_bytes < 88 {{
        return Err("Frame v1 cloud field has an invalid count, pointer, or header size".to_owned());
    }}
    let bytes = unsafe {{ std::slice::from_raw_parts(field.data, field.payload_bytes as usize) }};
    let read_u32 = |offset: usize| -> Result<u32, String> {{
        let end = offset.checked_add(4).ok_or_else(|| "cloud u32 offset overflow".to_owned())?;
        let raw: [u8; 4] = bytes.get(offset..end).ok_or_else(|| "cloud u32 is outside its arena".to_owned())?
            .try_into().map_err(|_| "cloud u32 has an invalid width".to_owned())?;
        Ok(u32::from_le_bytes(raw))
    }};
    let read_f32 = |offset: usize| -> Result<f32, String> {{ Ok(f32::from_bits(read_u32(offset)?)) }};
    let read_f64 = |offset: usize| -> Result<f64, String> {{
        let end = offset.checked_add(8).ok_or_else(|| "cloud f64 offset overflow".to_owned())?;
        let raw: [u8; 8] = bytes.get(offset..end).ok_or_else(|| "cloud f64 is outside its arena".to_owned())?
            .try_into().map_err(|_| "cloud f64 has an invalid width".to_owned())?;
        Ok(f64::from_le_bytes(raw))
    }};
    let read_i32 = |offset: usize| -> Result<i32, String> {{
        let end = offset.checked_add(4).ok_or_else(|| "cloud i32 offset overflow".to_owned())?;
        let raw: [u8; 4] = bytes.get(offset..end).ok_or_else(|| "cloud i32 is outside its arena".to_owned())?
            .try_into().map_err(|_| "cloud i32 has an invalid width".to_owned())?;
        Ok(i32::from_le_bytes(raw))
    }};
    let read_i64 = |offset: usize| -> Result<i64, String> {{
        let end = offset.checked_add(8).ok_or_else(|| "cloud i64 offset overflow".to_owned())?;
        let raw: [u8; 8] = bytes.get(offset..end).ok_or_else(|| "cloud i64 is outside its arena".to_owned())?
            .try_into().map_err(|_| "cloud i64 has an invalid width".to_owned())?;
        Ok(i64::from_le_bytes(raw))
    }};
    let width = read_u32(0)?;
    let height = read_u32(4)?;
    let bitmap_offset = read_u32(8)? as usize;
    let bitmap_count = read_u32(12)? as usize;
    let expected_bitmap_count = (width as usize).checked_mul(height as usize)
        .ok_or_else(|| "cloud bitmap dimensions overflow".to_owned())?;
    let bitmap_end = bitmap_offset.checked_add(bitmap_count)
        .ok_or_else(|| "cloud bitmap range overflow".to_owned())?;
    if width == 0 || height == 0 || expected_bitmap_count != bitmap_count
        || bitmap_count > 65_536 || bitmap_offset < 88 || bitmap_end > bytes.len()
    {{
        return Err("Frame v1 cloud bitmap reference is outside its bounded arena".to_owned());
    }}
    let bitmap = &bytes[bitmap_offset..bitmap_end];
    if bitmap.iter().any(|value| *value > 1) {{
        return Err("Frame v1 cloud bitmap contains a value other than zero or one".to_owned());
    }}
    texture.2.clear();
    texture.2.try_reserve_exact(bitmap_count)
        .map_err(|_| "Not enough memory to decode the Frame v1 cloud bitmap".to_owned())?;
    texture.2.extend(bitmap.iter().map(|value| *value != 0));
    texture.0 = width;
    texture.1 = height;

    let uv = [read_f32(16)?, read_f32(20)?];
    let camera = [read_f64(24)?, read_f64(32)?, read_f64(40)?];
    let time = read_i64(48)?;
    let partial_tick = read_f64(56)?;
    let range = read_i32(64)?;
    let fast_value = read_u32(68)?;
    let color = [read_f32(72)?, read_f32(76)?, read_f32(80)?, read_f32(84)?];
    if fast_value > 1 || range < 0 || range > 128 || range.checked_mul(16).is_none()
        || uv.iter().any(|value| !value.is_finite())
        || camera.iter().any(|value| !value.is_finite())
        || !partial_tick.is_finite() || color.iter().any(|value| !value.is_finite())
    {{
        return Err("Frame v1 cloud uniforms contain non-finite or invalid values".to_owned());
    }}
    Ok(Some(FrameV1Clouds {{ uv, camera, time, partial_tick, range, fast: fast_value != 0, color }}))
}}

pub(crate) fn decode_frame_v1_lightning(
    field: &NativeFrameFieldViewV1,
    expected_id: u32,
) -> Result<(Vec<horizon_client_render::gles2_frame_v1::LightningBoltV1>, [f32; 2]), String> {{
    let bytes = frame_v1_field_bytes(field, expected_id, 16)?;
    horizon_client_render::gles2_frame_v1::decode_lightning(bytes, field.element_count)
        .map_err(|error| format!("Frame v1 lightning field {{expected_id}} decode failed: {{error:?}}"))
}}

#[derive(Clone, Debug, PartialEq)]
pub(crate) struct FrameV1Border {
    pub vertices: [[f32; 5]; 16],
    pub rebuilt: bool,
    pub color: [f32; 4],
    pub model_offset: [f32; 3],
    pub texture_offset: f32,
    pub sides: Vec<u32>,
}

pub(crate) fn decode_frame_v1_border(field: &NativeFrameFieldViewV1) -> Result<Option<FrameV1Border>, String> {
    if field.field_id != 58 || field.value_type != 35 || field.element_type != 35 || field.element_stride != 364 {
        return Err("Frame v1 border field has an invalid ID, type, or stride".to_owned());
    }
    if field.element_count == 0 {
        if field.payload_bytes != 0 || !field.data.is_null() {
            return Err("Frame v1 absent border field is not canonically empty".to_owned());
        }
        return Ok(None);
    }
    if field.element_count != 1 || field.payload_bytes < 364 || field.data.is_null()
        || field.payload_bytes > 384 {
        return Err("Frame v1 border field has an invalid count, pointer, or arena size".to_owned());
    }
    let bytes = unsafe { std::slice::from_raw_parts(field.data, field.payload_bytes as usize) };
    let (draw, sides) = horizon_client_render::gles2_frame_v1::decode_border_draw(bytes, field.element_count)
        .map_err(|error| format!("Frame v1 border field 58 decode failed: {error:?}"))?
        .ok_or_else(|| "Frame v1 present border unexpectedly decoded as absent".to_owned())?;
    Ok(Some(FrameV1Border {
        vertices: draw.vertices, rebuilt: draw.rebuilt != 0,
        color: draw.transforms.color, model_offset: draw.transforms.model_offset,
        texture_offset: draw.transforms.texture_offset, sides,
    }))
}

pub(crate) fn decode_frame_v1_f32x2(field: &NativeFrameFieldViewV1, expected_id: u32) -> Result<[f32; 2], String> {{
    let bytes = frame_v1_field_bytes(field, expected_id, 8)?;
    horizon_client_render::gles2_frame_v1::decode_f32x2(bytes, field.element_count)
        .map_err(|error| format!("Frame v1 F32X2 field {expected_id} decode failed: {error:?}"))
}}

pub(crate) fn decode_frame_v1_sky(field: &NativeFrameFieldViewV1, expected_id: u32) -> Result<horizon_client_render::environment::Sky, String> {{
    let bytes = frame_v1_field_bytes(field, expected_id, 128)?;
    horizon_client_render::gles2_frame_v1::decode_sky_v1(bytes, field.element_count)
        .map_err(|error| format!("Frame v1 Sky field {expected_id} decode failed: {error:?}"))
}}

pub(crate) fn copy_entity_vertices_into(
    source: &[horizon_client_render::mesher::Vertex],
    dynamic_lights: &[[f32; 4]],
    output: &mut Vec<Gles2EntityVertex>,
) -> Result<(), String> {
    copy_entity_vertices_filtered_into(source, dynamic_lights, output, &[])
}

pub(crate) fn copy_entity_vertices_filtered_into(
    source: &[horizon_client_render::mesher::Vertex],
    dynamic_lights: &[[f32; 4]],
    output: &mut Vec<Gles2EntityVertex>,
    overlay_filter: &[u16],
) -> Result<(), String> {
    // Reuse the Runtime-owned allocation across the normal and specialized batches.
    // clear() retains capacity; try_reserve_exact is a no-op when it already fits.
    output.clear();
    if !beacon_layers_supported(source) {
        return Err("Beacon beam has invalid or mixed packed atlas V-range metadata".to_owned());
    }
    // Match entity.wgsl: each dynamic source loses one block-light level
    // per block of distance; the result is stored in the vertex's 16x light units.
    let dynamic_lights = &dynamic_lights[..dynamic_lights.len().min(16)];
    if dynamic_lights.iter().flatten().any(|value| !value.is_finite()) {
        return Err("Horizon dynamic entity lights contain non-finite values".to_owned());
    }
    if !entity_quad_metadata_is_valid(source) {
        return Err("Horizon entity batch contains a partial quad, mixed per-quad material metadata, or reserved layer bits".to_owned());
    }
    let quads = source.len() / 4;
    let capacity = quads.checked_mul(6)
        .ok_or_else(|| "Horizon entity triangle count overflow".to_owned())?;
    output.try_reserve_exact(capacity)
        .map_err(|_| "Not enough memory to stage Horizon entity vertices".to_owned())?;
    for quad in source.chunks_exact(4) {
        if !overlay_filter.is_empty() && !overlay_filter.contains(&((quad[0].layer & 0xffff) as u16)) {
            continue;
        }
        let mut vertices = [Gles2EntityVertex::default(); 4];
        for (index, vertex) in quad.iter().enumerate() {
            if !vertex.pos.iter().chain(vertex.uv.iter()).chain(vertex.glint_uv.iter()).all(|value| value.is_finite()) {
                return Err("Horizon entity vertex contains non-finite position, UV, or glint data".to_owned());
            }
            let overlay = vertex.layer & 0xffff;
            let beacon = overlay == 6;
            let crumbling = matches!(overlay, 11 | 12);
            let energy_swirl = overlay == 34;
            let packed_uv_metadata = crumbling || energy_swirl || beacon;
            if beacon {
                let origin = vertex.light & 0xffff;
                let range = vertex.light >> 16;
                if range == 0 || origin + range > 65536
                    || vertex.normal != [0; 4]
                    || vertex.color != quad[0].color
                    || vertex.light != quad[0].light
                {
                    return Err("Beacon beam has invalid or mixed packed atlas V-range metadata".to_owned());
                }
            }
            if crumbling && overlay_filter.is_empty() {
                return Err("Crumbling overlays require their dedicated ordered material pass".to_owned());
            }
            if energy_swirl && overlay_filter.is_empty() {
                return Err("Energy-swirl overlays require their dedicated ordered material pass".to_owned());
            }
            if crumbling && vertex.color != 0xffff_ffff {
                return Err("Crumbling overlay has a non-vanilla tint payload".to_owned());
            }
            if energy_swirl && (vertex.normal != [0; 4] || vertex.color != quad[0].color || vertex.light != quad[0].light) {
                return Err("Energy-swirl overlay has mixed packed atlas-origin/size metadata or a non-zero normal".to_owned());
            }
            let dynamic_block_light = if packed_uv_metadata { 0.0 } else { dynamic_lights.iter().fold(0.0f32, |level, light| {
                let distance = (0..3).map(|axis| {
                    (vertex.pos[axis] - light[axis]).powi(2)
                }).sum::<f32>().sqrt();
                level.max(light[3] - distance)
            }).clamp(0.0, 15.0) * 16.0 };
            let packed_light = vertex.light as u16;
            let sky = if packed_uv_metadata { 0 } else { (packed_light & 0xff) as u8 };
            let block = if packed_uv_metadata { 0 } else { ((packed_light >> 8) as f32).max(dynamic_block_light).round() as u8 };
            vertices[index] = Gles2EntityVertex {
                // Horizon entity vertices are already camera-relative. Adding
                // the camera here would translate them twice and break view projection.
                position: vertex.pos,
                uv: vertex.uv,
                // Direct-UV entity draws do not consume terrain atlas bounds.
                // Reuse those four floats to preserve Horizon's packed face normal
                // without requiring attributes beyond GLES2's guaranteed 8 slots.
                atlas_origin: if packed_uv_metadata { [0.0; 2] } else { [
                    snorm8(vertex.normal[0]),
                    snorm8(vertex.normal[1]),
                ] },
                atlas_scale: if packed_uv_metadata { [0.0; 2] } else { [
                    snorm8(vertex.normal[2]),
                    snorm8(vertex.normal[3]),
                ] },
                color: vertex.color.to_le_bytes(),
                // This entity material pass does not consume the terrain emission
                // byte. Entity emissive tier is packed independently in Vertex::layer.
                emission: 0,
                // Preserve the low overlay bits for native shader decisions.
                material_flags: (vertex.layer & 0xff) as u8,
                light: [sky, block],
                // Keep both fields of entity.wgsl's packed layer: the low 16-bit
                // overlay id and the HDR tier in bits 16..23. Attribute 6 reads
                // these adjacent floats as vec2, avoiding a ninth GLES attribute.
                opaque_layer: (vertex.layer & 0xffff) as f32,
                entity_tier: ((vertex.layer >> 16) & 0xff) as f32,
                // Beacon beams pack the sprite V origin/range; breaking stages
                // pack the destroy-stage atlas origin. Both are unlit and reuse
                // the otherwise-unused glint UV slot rather than lightmap bytes.
                glint_uv: if packed_uv_metadata {
                    [
                        (vertex.light & 0xffff) as f32 / 65535.0,
                        (vertex.light >> 16) as f32 / 65535.0,
                    ]
                } else { vertex.glint_uv },
            };
        }
        output.extend_from_slice(&[
            vertices[0], vertices[1], vertices[2],
            vertices[2], vertices[3], vertices[0],
        ]);
    }
    Ok(())
}

pub(crate) fn build_lightning_triangles(
    bolts: &[horizon_client_render::gles2_frame_v1::LightningBoltV1],
    uv: [f32; 2],
    camera: [f64; 3],
    output: &mut Vec<Gles2EntityVertex>,
) -> Result<(), String> {
    output.clear();
    if uv.iter().any(|value| !value.is_finite() || !(0.0..=1.0).contains(value)) {
        return Err("Frame v1 lightning white UV contains an invalid value".to_owned());
    }
    let positions = horizon_client_render::gles2_lightning::build_triangle_positions(bolts, camera)?;
    output.try_reserve_exact(positions.len())
        .map_err(|_| "Not enough memory for the Frame v1 native lightning vertex stream".to_owned())?;
    for position in positions {
        output.push(Gles2EntityVertex {
            position,
            uv,
            atlas_origin: [0.0; 2],
            atlas_scale: [0.0; 2],
            // 0x4c7f7272 in the upstream packed RGBA vertex format.
            color: [0x72, 0x72, 0x7f, 0x4c],
            emission: 0,
            material_flags: 2,
            light: [240, 240],
            opaque_layer: 2.0,
            entity_tier: 4.0,
            glint_uv: [0.0; 2],
        });
    }
    Ok(())
}
#[cfg(test)]
fn copy_entity_vertices(
    source: &[horizon_client_render::mesher::Vertex],
    dynamic_lights: &[[f32; 4]],
) -> Result<Vec<Gles2EntityVertex>, String> {
    let mut output = Vec::new();
    copy_entity_vertices_into(source, dynamic_lights, &mut output)?;
    Ok(output)
}

#[cfg(test)]
mod entity_vertex_tests {
    use super::*;

    #[test]
    fn entity_quads_keep_camera_relative_positions_and_expand_to_triangles() {
        let source = [
            horizon_client_render::mesher::Vertex {
                pos: [1.0, 2.0, 3.0], uv: [0.0, 0.0], layer: 0,
                color: 0xffff_ffff, light: 0, normal: [0; 4], glint_uv: [0.0; 2],
            },
            horizon_client_render::mesher::Vertex {
                pos: [4.0, 2.0, 3.0], uv: [1.0, 0.0], layer: 0,
                color: 0xffff_ffff, light: 0, normal: [0; 4], glint_uv: [0.0; 2],
            },
            horizon_client_render::mesher::Vertex {
                pos: [4.0, 5.0, 3.0], uv: [1.0, 1.0], layer: 0,
                color: 0xffff_ffff, light: 0, normal: [0; 4], glint_uv: [0.0; 2],
            },
            horizon_client_render::mesher::Vertex {
                pos: [1.0, 5.0, 3.0], uv: [0.0, 1.0], layer: 0,
                color: 0xffff_ffff, light: 0, normal: [0; 4], glint_uv: [0.0; 2],
            },
        ];
        let output = copy_entity_vertices(&source, &[]).unwrap();
        assert_eq!(output.len(), 6);
        assert_eq!(output[0].position, [1.0, 2.0, 3.0]);
        assert_eq!(output[1].position, [4.0, 2.0, 3.0]);
        assert_eq!(output[2].position, [4.0, 5.0, 3.0]);
        assert_eq!(output[3].position, output[2].position);
        assert_eq!(output[4].position, [1.0, 5.0, 3.0]);
        assert_eq!(output[5].position, output[0].position);
        assert_eq!(output[0].uv, [0.0, 0.0]);
        assert_eq!(output[2].uv, [1.0, 1.0]);
    }

    #[test]
    fn entity_converter_rejects_non_finite_glint_uv() {
        let source = [horizon_client_render::mesher::Vertex {
            pos: [0.0; 3], uv: [0.0; 2], layer: 7,
            color: 0xffff_ffff, light: 0, normal: [0; 4],
            glint_uv: [f32::NAN, 0.5],
        }; 4];
        assert!(copy_entity_vertices(&source, &[]).is_err());
    }

    #[test]
    fn entity_converter_preserves_glint_uv_overlay_and_hdr_tier() {
        let source = [horizon_client_render::mesher::Vertex {
            pos: [0.0; 3], uv: [0.0; 2], layer: 0x00ab_1234,
            color: 0xfaff_ffff, light: 0, normal: [0; 4],
            glint_uv: [0.25, 0.75],
        }; 4];
        let output = copy_entity_vertices(&source, &[]).unwrap();
        assert_eq!(output[0].glint_uv, [0.25, 0.75]);
        assert_eq!(output[5].glint_uv, [0.25, 0.75]);
        assert_eq!(output[0].opaque_layer, 0x1234 as f32);
        assert_eq!(output[0].entity_tier, 0xab as f32);
        assert_eq!(output[0].emission, 0);
    }

    #[test]
    fn entity_converter_preserves_armor_glint_uv_when_filtered() {
        let source = [horizon_client_render::mesher::Vertex {
            pos: [1.0, 2.0, 3.0], uv: [0.5, 0.25], layer: 36,
            color: 0xffff_ffff, light: 0, normal: [0; 4],
            glint_uv: [0.125, -0.375],
        }; 4];
        let mut output = Vec::new();
        copy_entity_vertices_filtered_into(&source, &[], &mut output, &[36]).unwrap();
        assert_eq!(output.len(), 6);
        for vertex in &output {
            assert_eq!(vertex.opaque_layer, 36.0);
            assert_eq!(vertex.entity_tier, 0.0);
            assert_eq!(vertex.glint_uv, [0.125, -0.375]);
        }
    }

    #[test]
    fn crumbling_converter_preserves_stage_light_origin_and_drops_block_light_semantics() {
        let packed_stage_origin = 0x4000_8000;
        let source = [horizon_client_render::mesher::Vertex {
            pos: [1.0, 2.0, 3.0], uv: [0.25, 0.75], layer: 11,
            // Block-entity breaking keeps source normals; the unlit GLES2
            // adapter must discard them instead of rejecting this geometry.
            color: 0xffff_ffff, light: packed_stage_origin, normal: [1, -1, 64, -64],
            glint_uv: [0.0; 2],
        }; 4];
        assert!(crumbling_layers_supported(&source));
        assert!(crumbling_sprite_supported([0.25, 0.5, 0.0625, 0.0625]));
        assert!(!crumbling_sprite_supported([0.98, 0.5, 0.0625, 0.0625]));
        let mut output = Vec::new();
        copy_entity_vertices_filtered_into(&source, &[], &mut output, &[11]).unwrap();
        assert_eq!(output.len(), 6);
        for vertex in &output {
            assert_eq!(vertex.opaque_layer, 11.0);
            assert_eq!(vertex.light, [0, 0]);
            assert_eq!(vertex.atlas_origin, [0.0; 2]);
            assert_eq!(vertex.atlas_scale, [0.0; 2]);
            assert_eq!(vertex.glint_uv, [32768.0 / 65535.0, 16384.0 / 65535.0]);
        }
        assert!(copy_entity_vertices(&source, &[]).is_err());

        let translucent_source = [horizon_client_render::mesher::Vertex {
            layer: 12, ..source[0]
        }; 4];
        let mut translucent_output = Vec::new();
        copy_entity_vertices_filtered_into(&translucent_source, &[], &mut translucent_output, &[12]).unwrap();
        assert_eq!(translucent_output.len(), 6);
        assert!(translucent_output.iter().all(|vertex| vertex.opaque_layer == 12.0
            && vertex.light == [0, 0]
            && vertex.atlas_origin == [0.0; 2]
            && vertex.atlas_scale == [0.0; 2]
            && vertex.glint_uv == [32768.0 / 65535.0, 16384.0 / 65535.0]));
    }

    #[test]
    fn crumbling_metadata_rejects_mixed_stage_origins_and_non_vanilla_payloads() {
        let mut source = [horizon_client_render::mesher::Vertex {
            pos: [0.0; 3], uv: [0.0; 2], layer: 12,
            color: 0xffff_ffff, light: 0x1234_5678, normal: [0; 4],
            glint_uv: [0.0; 2],
        }; 4];
        assert!(crumbling_layers_supported(&source));
        source[3].light ^= 1;
        assert!(!crumbling_layers_supported(&source));
        source[3].light = source[0].light;
        source[2].normal[0] = 1;
        assert!(crumbling_layers_supported(&source));
        let mut converted = Vec::new();
        copy_entity_vertices_filtered_into(&source, &[], &mut converted, &[12]).unwrap();
        assert_eq!(converted.len(), 6);
        assert!(converted.iter().all(|vertex| vertex.atlas_origin == [0.0; 2]
            && vertex.atlas_scale == [0.0; 2]));
        source[2].color = 0xfffe_ffff;
        assert!(!crumbling_layers_supported(&source));
        source[2].color = 0xffff_ffff;
        source[1].layer |= 0x0100_0000;
        assert!(!crumbling_layers_supported(&source));
        source[1].layer &= !0x0100_0000;
        source[3].uv[0] = 2.01;
        assert!(!crumbling_layers_supported(&source));
    }

    #[test]
    fn end_portal_contract_requires_two_valid_atlas_sprites_and_position_only_quads() {
        let sprites = [0.125, 0.25, 0.0625, 0.0625, 0.5, 0.5, 0.03125, 0.03125];
        assert!(end_portal_sprites_supported(sprites, 256, 256));
        assert!(!end_portal_sprites_supported(sprites, 0, 256));
        assert!(!end_portal_sprites_supported([0.0; 8], 256, 256));
        assert!(!end_portal_sprites_supported(
            [0.98, 0.5, 0.0625, 0.0625, 0.5, 0.5, 0.03125, 0.03125], 256, 256));
        assert!(!end_portal_sprites_supported(
            [0.0, 0.0, 0.001, 0.001, 0.5, 0.5, 0.03125, 0.03125], 256, 256));
        assert!(shader_game_time_supported(0.0));
        assert!(shader_game_time_supported(0.5));
        assert!(shader_game_time_supported(1.0));
        assert!(!shader_game_time_supported(-0.01));
        assert!(!shader_game_time_supported(1.01));
        assert!(!shader_game_time_supported(f32::NAN));

        let portal = [horizon_client_render::mesher::Vertex {
            pos: [1.0, 2.0, 3.0], uv: [0.0; 2], layer: 9,
            color: 0, light: 0, normal: [0; 4], glint_uv: [0.0; 2],
        }; 4];
        assert!(end_portal_layers_supported(&portal));
        let mut non_finite_position = portal;
        non_finite_position[2].pos[1] = f32::NAN;
        assert!(!end_portal_layers_supported(&non_finite_position));
        assert!(!entity_vertices_are_finite(&non_finite_position));
        let gateway = [horizon_client_render::mesher::Vertex { layer: 10, ..portal[0] }; 4];
        assert!(end_portal_layers_supported(&gateway));
        let mut mixed = portal;
        mixed[2].layer = 10;
        assert!(!end_portal_layers_supported(&mixed));
        let mut tinted = portal;
        tinted[1].color = 0xffff_ffff;
        assert!(!end_portal_layers_supported(&tinted));
        let mut tiered = portal;
        tiered[0].layer |= 1 << 16;
        assert!(!end_portal_layers_supported(&tiered));
        let ordinary = [horizon_client_render::mesher::Vertex {
            layer: 0, color: 0xffff_ffff, uv: [0.5, 0.5], ..portal[0]
        }; 4];
        assert!(end_portal_layers_supported(&ordinary));
        let mut non_finite_uv = ordinary;
        non_finite_uv[0].uv[0] = f32::INFINITY;
        assert!(!entity_vertices_are_finite(&non_finite_uv));
    }

    #[test]
    fn energy_swirl_contract_preserves_packed_sprite_origin_and_size() {
        let packed_origin = (16_384u32 << 16) | 8_192u32;
        let packed_size = (8_192u32 << 16) | 4_096u32;
        let source = [horizon_client_render::mesher::Vertex {
            pos: [1.0, 2.0, 3.0], uv: [-0.25, 1.75], layer: 34,
            color: packed_size, light: packed_origin, normal: [0; 4],
            glint_uv: [0.0; 2],
        }; 4];
        assert!(energy_swirl_layers_supported(&source, 1024, 512));
        assert!(energy_swirl_layers_supported(&[], 1024, 512));
        assert!(energy_swirl_layers_supported(&[], 0, 0));
        assert!(!energy_swirl_layers_supported(&source, 0, 512));
        assert!(!energy_swirl_layers_supported(&source, 1024, 0));
        let mut output = Vec::new();
        copy_entity_vertices_filtered_into(&source, &[], &mut output, &[34]).unwrap();
        assert_eq!(output.len(), 6);
        for vertex in &output {
            assert_eq!(vertex.opaque_layer, 34.0);
            assert_eq!(vertex.color, packed_size.to_le_bytes());
            assert_eq!(vertex.light, [0, 0]);
            assert_eq!(vertex.atlas_origin, [0.0; 2]);
            assert_eq!(vertex.atlas_scale, [0.0; 2]);
            assert_eq!(vertex.glint_uv, [8192.0 / 65535.0, 16384.0 / 65535.0]);
        }
        assert!(copy_entity_vertices(&source, &[]).is_err());

        let mut invalid = source;
        invalid[2].light ^= 1;
        assert!(!energy_swirl_layers_supported(&invalid, 1024, 512));
        invalid = source;
        invalid[1].normal[0] = 1;
        assert!(!energy_swirl_layers_supported(&invalid, 1024, 512));
        invalid = source;
        invalid[0].uv[0] = f32::NAN;
        assert!(!energy_swirl_layers_supported(&invalid, 1024, 512));
        invalid = source;
        invalid[0].layer |= 1 << 24;
        assert!(!energy_swirl_layers_supported(&invalid, 1024, 512));
        invalid = source;
        invalid[0].color = 0;
        assert!(!energy_swirl_layers_supported(&invalid, 1024, 512));
        invalid = source;
        invalid[0].light = 0xffff_0000;
        assert!(!energy_swirl_layers_supported(&invalid, 1024, 512));
    }

    #[test]
    fn entity_converter_preserves_vertex_alpha_byte() {
        let source = [horizon_client_render::mesher::Vertex {
            pos: [0.0; 3], uv: [0.0; 2], layer: 0,
            color: 0x8040_2010, light: 0, normal: [0; 4], glint_uv: [0.0; 2],
        }; 4];
        let output = copy_entity_vertices(&source, &[]).unwrap();
        assert_eq!(output.len(), 6);
        assert_eq!(output[0].color, [0x10, 0x20, 0x40, 0x80]);
        assert_eq!(output[5].color[3], 0x80);
    }

    #[test]
    fn entity_converter_applies_horizon_dynamic_block_lighting() {
        let source = [horizon_client_render::mesher::Vertex {
            pos: [3.0, 4.0, 0.0], uv: [0.0; 2], layer: 0,
            color: 0xffff_ffff, light: 0x0201, normal: [0; 4],
            glint_uv: [0.0; 2],
        }; 4];
        let lights = [[0.0, 0.0, 0.0, 14.0]];
        let output = copy_entity_vertices(&source, &lights).unwrap();
        // Distance 5 reduces level 14 to 9; Horizon stores 16 units per level.
        assert_eq!(output[0].light, [1, 144]);
        assert_eq!(output[5].light, [1, 144]);
        let unchanged = copy_entity_vertices(&source, &[]).unwrap();
        assert_eq!(unchanged[0].light, [1, 2]);
    }

    #[test]
    fn entity_converter_rejects_non_finite_dynamic_light_sources() {
        let source = [horizon_client_render::mesher::Vertex {
            pos: [0.0; 3], uv: [0.0; 2], layer: 0,
            color: 0xffff_ffff, light: 0, normal: [0; 4],
            glint_uv: [0.0; 2],
        }; 4];
        let invalid = [[f32::INFINITY, 0.0, 0.0, 15.0]];
        assert!(dynamic_lights_are_finite(&[[0.0, 0.0, 0.0, 15.0]]));
        assert!(!dynamic_lights_are_finite(&invalid));
        assert!(dynamic_lights_are_valid(&[[0.0, 0.0, 0.0, 15.0]]));
        assert!(!dynamic_lights_are_valid(&[[0.0, 0.0, 0.0, 0.0]]));
        assert!(!dynamic_lights_are_valid(&[[0.0, 0.0, 0.0, 15.5]]));
        assert!(!dynamic_lights_are_valid(&[[0.0, 0.0, 0.0, 16.0]]));
        assert!(!dynamic_lights_are_valid(&[[f32::NAN, 0.0, 0.0, 15.0]]));
        assert!(!dynamic_lights_are_valid(&vec![[0.0, 0.0, 0.0, 15.0]; 17]));
        assert!(copy_entity_vertices(&source, &invalid).is_err());
    }

    #[test]
    fn entity_converter_uses_only_the_sixteen_selected_dynamic_sources() {
        let source = [horizon_client_render::mesher::Vertex {
            pos: [0.0; 3], uv: [0.0; 2], layer: 0,
            color: 0xffff_ffff, light: 0, normal: [0; 4],
            glint_uv: [0.0; 2],
        }; 4];
        let mut lights = [[100.0, 0.0, 0.0, 1.0]; 17];
        // The seventeenth source must not bypass Horizon's selected 16-source frame limit.
        lights[16] = [0.0, 0.0, 0.0, 15.0];
        let output = copy_entity_vertices(&source, &lights).unwrap();
        assert_eq!(output[0].light, [0, 0]);
    }

    #[test]
    fn entity_converter_caps_dynamic_block_light_at_fifteen() {
        let source = [horizon_client_render::mesher::Vertex {
            pos: [0.0; 3], uv: [0.0; 2], layer: 0,
            color: 0xffff_ffff, light: 0, normal: [0; 4],
            glint_uv: [0.0; 2],
        }; 4];
        let lights = [[0.0, 0.0, 0.0, 20.0]];
        let output = copy_entity_vertices(&source, &lights).unwrap();
        assert_eq!(output[0].light, [0, 240]);
    }

    #[test]
    fn entity_converter_preserves_packed_normal_for_directional_lighting() {
        let source = [horizon_client_render::mesher::Vertex {
            pos: [0.0; 3], uv: [0.0; 2], layer: 0,
            color: 0xffff_ffff, light: 0, normal: [64, -32, 127, -127],
            glint_uv: [0.0; 2],
        }; 4];
        let output = copy_entity_vertices(&source, &[]).unwrap();
        assert_eq!(output[0].atlas_origin, [64.0 / 127.0, -32.0 / 127.0]);
        assert_eq!(output[0].atlas_scale, [1.0, -1.0]);
        assert_eq!(output[5].atlas_origin, output[0].atlas_origin);
        assert_eq!(output[5].atlas_scale, output[0].atlas_scale);
    }

    fn assert_entity_converter_filters_supported_material_runs_without_reordering_quads() {
        let mut source = [horizon_client_render::mesher::Vertex {
            pos: [0.0, 0.0, 0.0], uv: [0.0; 2], layer: 0,
            color: 0xffff_ffff, light: 0, normal: [0; 4],
            glint_uv: [0.0; 2],
        }; 56];
        for (quad, (index, layer)) in source.chunks_exact_mut(4)
            .zip([0u32, 35, 14, 13, 15, 7, 8, 9, 10, 32, 33, 36, 0, 6].into_iter().enumerate())
        {
            for vertex in quad {
                vertex.layer = layer;
                vertex.pos[0] = index as f32;
                if layer == 6 { vertex.light = 0x8000_4000; }
            }
        }
        let mut output = Vec::new();
        copy_entity_vertices_filtered_into(&source, &[], &mut output, &[0, 7, 8, 9, 10, 36, 6]).unwrap();
        assert_eq!(output.len(), 48);
        assert_eq!(output[0].position[0], 0.0);
        assert_eq!(output[6].position[0], 5.0);
        assert_eq!(output[12].position[0], 6.0);
        assert_eq!(output[18].position[0], 7.0);
        assert_eq!(output[18].opaque_layer, 9.0);
        assert_eq!(output[24].position[0], 8.0);
        assert_eq!(output[24].opaque_layer, 10.0);
        assert_eq!(output[30].position[0], 11.0);
        assert_eq!(output[30].opaque_layer, 36.0);
        assert_eq!(output[36].position[0], 12.0);
        assert_eq!(output[36].opaque_layer, 0.0);
        assert_eq!(output[42].position[0], 13.0);
        assert_eq!(output[42].opaque_layer, 6.0);
        assert!((output[42].glint_uv[0] - 0.25).abs() < 0.00001);
        assert!((output[42].glint_uv[1] - 0.5).abs() < 0.00001);
        assert_eq!(output[42].light, [0, 0]);
        copy_entity_vertices_filtered_into(&source, &[], &mut output, &[35]).unwrap();
        assert_eq!(output.len(), 6);
        assert_eq!(output[0].position[0], 1.0);
        assert_eq!(output[0].opaque_layer, 35.0);
        copy_entity_vertices_filtered_into(&source, &[], &mut output, &[14]).unwrap();
        assert_eq!(output.len(), 6);
        assert_eq!(output[0].position[0], 2.0);
        assert_eq!(output[0].opaque_layer, 14.0);
        copy_entity_vertices_filtered_into(&source, &[], &mut output, &[13]).unwrap();
        assert_eq!(output.len(), 6);
        assert_eq!(output[0].position[0], 3.0);
        assert_eq!(output[0].opaque_layer, 13.0);
        copy_entity_vertices_filtered_into(&source, &[], &mut output, &[15]).unwrap();
        assert_eq!(output.len(), 6);
        assert_eq!(output[0].position[0], 4.0);
        assert_eq!(output[0].opaque_layer, 15.0);
        copy_entity_vertices_filtered_into(&source, &[], &mut output, &[32, 33]).unwrap();
        assert_eq!(output.len(), 12);
        assert_eq!(output[0].position[0], 7.0);
        assert_eq!(output[6].position[0], 8.0);
    }

    #[test]
    fn entity_converter_filters_supported_material_runs_without_reordering_quads() {
        assert_entity_converter_filters_supported_material_runs_without_reordering_quads();
    }

    #[test]
    fn entity_converter_reuses_existing_output_allocation() {
        let source = [horizon_client_render::mesher::Vertex {
            pos: [1.0, 2.0, 3.0], uv: [0.0; 2], layer: 0,
            color: 0xffff_ffff, light: 0, normal: [0; 4],
            glint_uv: [0.0; 2],
        }; 4];
        let mut output = Vec::with_capacity(12);
        let allocation = output.as_ptr();
        copy_entity_vertices_into(&source, &[], &mut output).unwrap();
        assert_eq!(output.len(), 6);
        assert_eq!(output.as_ptr(), allocation);
        copy_entity_vertices_into(&[], &[], &mut output).unwrap();
        assert!(output.is_empty());
        assert_eq!(output.as_ptr(), allocation);
        let invalid = [horizon_client_render::mesher::Vertex {
            pos: [f32::NAN, 0.0, 0.0], uv: [0.0; 2], layer: 0,
            color: 0xffff_ffff, light: 0, normal: [0; 4],
            glint_uv: [0.0; 2],
        }; 4];
        assert!(copy_entity_vertices_into(&invalid, &[], &mut output).is_err());
        assert!(output.is_empty());
        assert_eq!(output.as_ptr(), allocation);
        copy_entity_vertices_into(&source, &[], &mut output).unwrap();
        assert_eq!(output.len(), 6);
        assert_eq!(output.as_ptr(), allocation);
    }

    #[test]
    fn entity_quad_metadata_requires_complete_uniform_quads_and_known_bits() {
        let mut source = [horizon_client_render::mesher::Vertex {
            pos: [0.0; 3], uv: [0.0; 2], layer: 0x0100_0024,
            color: 0, light: 0, normal: [0; 4], glint_uv: [0.0; 2],
        }; 4];
        assert!(entity_quad_metadata_is_valid(&source));
        source[3].layer ^= 1;
        assert!(!entity_quad_metadata_is_valid(&source));
        source[3].layer = source[0].layer | 0x0200_0000;
        assert!(!entity_quad_metadata_is_valid(&source));
        assert!(!entity_quad_metadata_is_valid(&source[..3]));
    }

    #[test]
    fn beacon_overlay_wrap_is_validated_before_clear_and_preserved_in_glint_uv() {
        let packed_wrap = 0x8000_4000u32; // v origin 0.25, v range 0.5.
        let mut source = [horizon_client_render::mesher::Vertex {
            pos: [0.0; 3], uv: [0.0; 2], layer: 6,
            color: 0xff20_80ff, light: packed_wrap, normal: [0; 4],
            glint_uv: [0.0; 2],
        }; 4];
        assert!(beacon_layers_supported(&source));
        let mut output = Vec::new();
        copy_entity_vertices_filtered_into(&source, &[], &mut output, &[6]).unwrap();
        assert_eq!(output.len(), 6);
        assert!((output[0].glint_uv[0] - 0.25).abs() < 0.00001);
        assert!((output[0].glint_uv[1] - 0.5).abs() < 0.00001);
        assert_eq!(output[0].light, [0, 0]);
        assert_eq!(output[0].atlas_origin, [0.0; 2]);
        assert_eq!(output[0].atlas_scale, [0.0; 2]);

        // BeaconRenderer's solid beam uses alpha 255 and its glow uses 32.
        // Unlike other direct-UV entity materials, overlay 6 must retain that
        // alpha because the upstream entity shader multiplies it into texel.a.
        let glow = [horizon_client_render::mesher::Vertex {
            pos: [0.0; 3], uv: [0.0; 2], layer: 6,
            color: 0x2020_80ff, light: packed_wrap, normal: [0; 4],
            glint_uv: [0.0; 2],
        }; 4];
        copy_entity_vertices_filtered_into(&glow, &[], &mut output, &[6]).unwrap();
        assert_eq!(output[0].color[3], 0x20);

        source[3].light ^= 1;
        assert!(!beacon_layers_supported(&source));
        assert!(copy_entity_vertices_filtered_into(&source, &[], &mut output, &[6]).is_err());
        source[3].light = packed_wrap;
        source[0].normal[0] = 1;
        assert!(!beacon_layers_supported(&source));
        source[0].normal = [0; 4];
        source[0].light = 0x0000_4000; // Empty V range.
        assert!(!beacon_layers_supported(&source));
        source[0].light = 0xffff_8000; // Origin + range exceeds the atlas.
        assert!(!beacon_layers_supported(&source));
        // The default entity material batch includes Beacon overlay 6 without
        // reordering it relative to the other admitted material runs.
        assert_entity_converter_filters_supported_material_runs_without_reordering_quads();
    }

    #[test]
    fn see_through_accepts_only_the_name_tag_overlay_without_hdr_or_oit() {
        let mut source = [horizon_client_render::mesher::Vertex {
            pos: [0.0; 3], uv: [0.0; 2], layer: 2,
            color: 0, light: 0, normal: [0; 4], glint_uv: [0.0; 2],
        }; 4];
        assert!(see_through_layers_supported(&source));
        source[0].layer = 0;
        assert!(!see_through_layers_supported(&source));
        source[0].layer = 2 | (1 << 16);
        assert!(!see_through_layers_supported(&source));
        assert!(see_through_layers_supported(&[]));
    }

    #[test]
    fn hand_materials_accept_only_supported_vanilla_entity_and_glint_overlays() {
        for overlay in [0u32, 7, 8, 32, 33, 36] {
            assert!(hand_layer_supported(overlay), "overlay {overlay}");
        }
        for overlay in [2u32, 13, 14, 15, 35, 99] {
            assert!(!hand_layer_supported(overlay), "overlay {overlay}");
        }
        assert!(!hand_layer_supported(7 | (1 << 16))); // HDR tier
        assert!(!hand_layer_supported(8 | (1 << 24))); // OIT tag
        assert!(!hand_layer_supported(36 | 0x0200_0000)); // reserved bits
        assert!(hand_layers_supported(&[]));
    }

    #[test]
    fn celestial_materials_accept_only_sky_body_overlay_and_known_tiers() {
        for tier in [0u32, 1, 4] {
            assert!(celestial_layer_supported(2 | (tier << 16)), "tier {tier}");
        }
        assert!(!celestial_layer_supported(0));
        assert!(!celestial_layer_supported(7));
        assert!(!celestial_layer_supported(2 | (5 << 16)));
        assert!(!celestial_layer_supported(2 | 0x0100_0000)); // OIT tag
        assert!(!celestial_layer_supported(2 | 0x0200_0000));
        let valid = horizon_client_render::mesher::Vertex {
            pos: [0.0; 3], uv: [0.0; 2], layer: 2, color: 0xffff_ffff,
            light: 0, normal: [0; 4], glint_uv: [0.0; 2],
        };
        assert!(celestial_vertex_supported(&valid));
        let invalid_light = horizon_client_render::mesher::Vertex { light: 0x0f0f, ..valid };
        assert!(!celestial_vertex_supported(&invalid_light));
        let invalid_normal = horizon_client_render::mesher::Vertex { normal: [0, 0, 0, 1], ..valid };
        assert!(!celestial_vertex_supported(&invalid_normal));
        let invalid_uv = horizon_client_render::mesher::Vertex { uv: [1.1, 0.5], ..valid };
        assert!(!celestial_vertex_supported(&invalid_uv));
        assert!(celestial_layers_supported(&[]));
    }

    #[test]
    fn end_sky_atlas_uv_must_be_a_finite_normalized_rectangle() {
        assert!(end_sky_uv_supported([0.0, 0.0, 1.0, 1.0]));
        assert!(!end_sky_uv_supported([-0.01, 0.0, 0.5, 1.0]));
        assert!(!end_sky_uv_supported([0.0, 0.0, 1.01, 1.0]));
        assert!(!end_sky_uv_supported([0.0, 0.0, 0.0, 1.0]));
        assert!(!end_sky_uv_supported([0.5, 0.0, 0.4, 1.0]));
        assert!(!end_sky_uv_supported([f32::NAN, 0.0, 1.0, 1.0]));
    }

    #[test]
    fn entity_scratch_capacity_is_checked_before_frame_clear() {
        assert_eq!(entity_scratch_capacity_for_batches([0, 4, 8, 12, 16, 20]).unwrap(), 30);
        assert_eq!(entity_scratch_capacity_for_batches([0, 0, 0, 0, 0, 0]).unwrap(), 0);
        assert!(entity_scratch_capacity_for_batches([3, 0, 0, 0, 0, 0]).is_err());
        assert!(entity_scratch_capacity_for_batches([usize::MAX - 3, 0, 0, 0, 0, 0]).is_err());
    }

    #[test]
    fn entity_converter_rejects_partial_quads_and_non_finite_vertices() {
        let partial = [horizon_client_render::mesher::Vertex {
            pos: [0.0; 3], uv: [0.0; 2], layer: 0,
            color: 0, light: 0, normal: [0; 4], glint_uv: [0.0; 2],
        }; 3];
        assert!(copy_entity_vertices(&partial, &[]).is_err());
        let invalid = [horizon_client_render::mesher::Vertex {
            pos: [f32::NAN, 0.0, 0.0], uv: [0.0; 2], layer: 0,
            color: 0, light: 0, normal: [0; 4], glint_uv: [0.0; 2],
        }; 4];
        assert!(copy_entity_vertices(&invalid, &[]).is_err());
    }
}

#[cfg(test)]
mod frame_v1_player_camera_tests {
    use super::*;

    fn field(id: u32, stride: u32, bytes: &[u8]) -> NativeFrameFieldViewV1 {
        NativeFrameFieldViewV1 {
            field_id: id, value_type: 0, element_count: 1,
            element_stride: stride, element_type: 0, payload_bytes: bytes.len() as u32,
            data: bytes.as_ptr(),
        }
    }

    #[test]
    fn player_camera_decoder_preserves_eye_rotation_and_first_person() {
        let eye = [1_600_000_000.125f64, 70.25, -1_600_000_000.625]
            .into_iter().flat_map(f64::to_le_bytes).collect::<Vec<_>>();
        let rotation = [123.25f32, -47.5]
            .into_iter().flat_map(f32::to_le_bytes).collect::<Vec<_>>();
        let first_person = 1u32.to_le_bytes();
        let decoded = decode_frame_v1_player_camera(
            &field(5, 24, &eye), &field(6, 8, &rotation), &field(7, 4, &first_person),
        ).unwrap();
        assert_eq!(decoded.eye, [1_600_000_000.125, 70.25, -1_600_000_000.625]);
        assert_eq!(decoded.eye_rotation, [123.25, -47.5]);
        assert!(decoded.first_person);
        let third_person = decode_frame_v1_player_camera(
            &field(5, 24, &eye), &field(6, 8, &rotation), &field(7, 4, &0u32.to_le_bytes()),
        ).unwrap();
        assert!(!third_person.first_person);
    }

    #[test]
    fn player_camera_decoder_rejects_malformed_fields_instead_of_defaulting() {
        let eye = [1.0f64, 2.0, 3.0].into_iter().flat_map(f64::to_le_bytes).collect::<Vec<_>>();
        let rotation = [0.0f32, f32::NAN].into_iter().flat_map(f32::to_le_bytes).collect::<Vec<_>>();
        let first_person = 2u32.to_le_bytes();
        assert!(decode_frame_v1_player_camera(
            &field(5, 24, &eye), &field(6, 8, &rotation), &field(7, 4, &1u32.to_le_bytes()),
        ).is_err());
        assert!(decode_frame_v1_player_camera(
            &field(5, 24, &eye), &field(6, 8, &[0; 8]), &field(7, 4, &first_person),
        ).is_err());
        let invalid_eye = [1.0f64, f64::INFINITY, 3.0]
            .into_iter().flat_map(f64::to_le_bytes).collect::<Vec<_>>();
        assert!(decode_frame_v1_player_camera(
            &field(5, 24, &invalid_eye), &field(6, 8, &[0; 8]), &field(7, 4, &1u32.to_le_bytes()),
        ).is_err());
        assert!(decode_frame_v1_player_camera(
            &field(5, 16, &eye), &field(6, 8, &[0; 8]), &field(7, 4, &1u32.to_le_bytes()),
        ).is_err());
    }
}

#[cfg(test)]
mod emissive_layer_frame_v1_tests {
    use super::*;

    fn payload(records: &[[u32; 4]]) -> Vec<u8> {
        records.iter().flat_map(|record| record.iter().flat_map(|word| word.to_le_bytes())).collect()
    }

    fn field(bytes: &[u8], count: u32) -> NativeFrameFieldViewV1 {
        NativeFrameFieldViewV1 {
            field_id: 46, value_type: 29, element_count: count,
            element_stride: 16, element_type: 29, payload_bytes: bytes.len() as u32,
            data: if bytes.is_empty() { std::ptr::null() } else { bytes.as_ptr() },
        }
    }

    #[test]
    fn emissive_layer_decoder_accepts_empty_single_and_full_fixed_capacity() {
        let mut output = [[99u32; 4]; horizon_client_render::gles2_frame_v1::MAX_EMISSIVE_LAYERS];
        assert_eq!(decode_frame_v1_emissive_layers_into(&field(&[], 0), &mut output).unwrap(), 0);
        assert!(output.iter().all(|record| *record == [0; 4]));

        let one = payload(&[[7, 19, 0, 0]]);
        assert_eq!(decode_frame_v1_emissive_layers_into(&field(&one, 1), &mut output).unwrap(), 1);
        assert_eq!(output[0], [7, 19, 0, 0]);

        let maximum = (0..32u32).map(|index| [index, index + 64, 0, 0]).collect::<Vec<_>>();
        let bytes = payload(&maximum);
        assert_eq!(decode_frame_v1_emissive_layers_into(&field(&bytes, 32), &mut output).unwrap(), 32);
        assert_eq!(&output[..32], maximum.as_slice());
    }

    #[test]
    fn emissive_layer_decoder_rejects_bad_descriptors_records_and_count_atomically() {
        let valid = payload(&[[2, 8, 0, 0], [7, 11, 0, 0]]);
        let mut output = [[0xfeed_beefu32; 4]; horizon_client_render::gles2_frame_v1::MAX_EMISSIVE_LAYERS];
        let preserved = output;

        let mut wrong = field(&valid, 2);
        wrong.field_id = 45;
        assert!(decode_frame_v1_emissive_layers_into(&wrong, &mut output).is_err());
        wrong = field(&valid, 2);
        wrong.value_type = 28;
        assert!(decode_frame_v1_emissive_layers_into(&wrong, &mut output).is_err());
        wrong = field(&valid, 2);
        wrong.element_type = 28;
        assert!(decode_frame_v1_emissive_layers_into(&wrong, &mut output).is_err());
        wrong = field(&valid, 2);
        wrong.element_stride = 20;
        assert!(decode_frame_v1_emissive_layers_into(&wrong, &mut output).is_err());
        wrong = field(&valid[..valid.len() - 1], 2);
        assert!(decode_frame_v1_emissive_layers_into(&wrong, &mut output).is_err());
        wrong = field(&[0; 16], 1);
        wrong.data = std::ptr::null();
        assert!(decode_frame_v1_emissive_layers_into(&wrong, &mut output).is_err());
        wrong = field(&[], 0);
        wrong.data = valid.as_ptr();
        assert!(decode_frame_v1_emissive_layers_into(&wrong, &mut output).is_err());

        let too_many_records = (0..33u32).map(|index| [index, index + 64, 0, 0]).collect::<Vec<_>>();
        let too_many_bytes = payload(&too_many_records);
        assert!(decode_frame_v1_emissive_layers_into(&field(&too_many_bytes, 33), &mut output).is_err());

        for invalid in [
            vec![[2, 8, 1, 0]],
            vec![[2, 8, 0, 1]],
            vec![[0x8000, 8, 0, 0]],
            vec![[2, 0x8000, 0, 0]],
            vec![[2, 8, 0, 0], [2, 9, 0, 0]],
            vec![[7, 8, 0, 0], [2, 9, 0, 0]],
        ] {
            let bytes = payload(&invalid);
            assert!(decode_frame_v1_emissive_layers_into(&field(&bytes, invalid.len() as u32), &mut output).is_err());
            assert_eq!(output, preserved, "invalid emissive records must not partially replace the output");
        }
        assert_eq!(output, preserved);
    }
}

#[cfg(test)]
mod weather_vertex_tests {
    use super::*;

    fn append_f32(bytes: &mut Vec<u8>, values: &[f32]) {
        for value in values { bytes.extend_from_slice(&value.to_le_bytes()); }
    }

    fn weather_quad(snow: u32) -> Vec<u8> {
        let mut bytes = Vec::new();
        let positions = [[1.0, 2.0, 3.0], [2.0, 2.0, 3.0], [2.0, 1.0, 3.0], [1.0, 1.0, 3.0]];
        let uvs = [[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]];
        let base_u = 0.5f64.to_bits();
        let base_v = 0.25f64.to_bits();
        for i in 0..4 {
            append_f32(&mut bytes, &positions[i]);
            append_f32(&mut bytes, &uvs[i]);
            append_f32(&mut bytes, &[0.25, 0.5, 0.125, 0.125]);
            append_f32(&mut bytes, &[2.0, 3.0, 0.25, -0.5]);
            for word in [base_u as u32, (base_u >> 32) as u32, base_v as u32, (base_v >> 32) as u32] {
                bytes.extend_from_slice(&word.to_le_bytes());
            }
            bytes.extend_from_slice(&0x80ff_ffffu32.to_le_bytes());
            bytes.extend_from_slice(&((32u32 << 8) | 16).to_le_bytes());
            bytes.extend_from_slice(&snow.to_le_bytes());
        }
        bytes
    }

    fn field(id: u32, stride: u32, count: u32, bytes: &[u8]) -> NativeFrameFieldViewV1 {
        NativeFrameFieldViewV1 {
            field_id: id, value_type: 0, element_count: count,
            element_stride: stride, element_type: 0, payload_bytes: bytes.len() as u32,
            data: bytes.as_ptr(),
        }
    }

    fn gradient_lightmap() -> [u8; 16 * 16 * 4] {
        let mut pixels = [0u8; 16 * 16 * 4];
        for sky in 0..16 {
            for block in 0..16 {
                let at = (sky * 16 + block) * 4;
                pixels[at] = (block * 10) as u8;
                pixels[at + 1] = (sky * 10) as u8;
                pixels[at + 2] = ((block + sky) * 5) as u8;
                pixels[at + 3] = 255;
            }
        }
        pixels
    }

    #[test]
    fn rain_phase_matches_weather_wgsl_operation_order_and_signed_remainder() {
        let phase = weather_phase([2.0, 3.0, 0.25, -0.5], [0; 4], false, [100.0, 200.0, 0.5, 0.0]).unwrap();
        assert_eq!(phase, [0.0, -6.46875]);
    }

    #[test]
    fn snow_phase_rounds_double_base_plus_float_drift_before_f32_cast() {
        let u = 0.5f64.to_bits();
        let v = 0.25f64.to_bits();
        let bases = [u as u32, (u >> 32) as u32, v as u32, (v >> 32) as u32];
        let animation = [0.0, 0.0, 0.25, -0.5];
        let time = [100.0, 200.0, 0.5, 0.0];
        let phase = weather_phase(animation, bases, true, time).unwrap();
        let t = time[0] + time[2];
        let expected_u = (f64::from_bits(u) + f64::from((t * 0.01) * animation[2])) as f32;
        let expected_v = -((time[1] + time[2]) / 512.0)
            + (f64::from_bits(v) + f64::from((t * animation[3]) * 0.001)) as f32;
        assert_eq!(phase[0].to_bits(), expected_u.to_bits());
        assert_eq!(phase[1].to_bits(), expected_v.to_bits());
    }

    #[test]
    fn weather_frame_v1_decoder_expands_upstream_quad_winding_and_preserves_resource_rect() {
        let vertices = weather_quad(0);
        let time_bytes = [100.0f32, 200.0, 0.5, 0.0].into_iter()
            .flat_map(f32::to_le_bytes).collect::<Vec<_>>();
        let vertices_field = field(42, 80, 4, &vertices);
        let time_field = field(43, 16, 1, &time_bytes);
        let lightmap = [255u8; 16 * 16 * 4];
        let mut output = Vec::new();
        decode_frame_v1_weather_vertices_into(
            &vertices_field, &time_field, &[], &lightmap, 256, 256, &mut output,
        ).unwrap();
        assert_eq!(output.len(), 4);
        assert_eq!(output[0].position, [1.0, 2.0, 3.0]);
        assert_eq!(output[1].position, [2.0, 2.0, 3.0]);
        assert_eq!(output[2].position, [2.0, 1.0, 3.0]);
        assert_eq!(output[3].position, [1.0, 1.0, 3.0]);
        assert_eq!(output[0].rect, [0.25, 0.5, 0.125, 0.125]);
        assert_eq!(output[0].color, [255, 255, 255, 128]);
        assert_eq!(output[0].light_color, [1.0; 4]);
        assert_eq!(output[0].uv, [0.0, -6.46875]);
    }

    #[test]
    fn weather_decoder_fails_closed_for_invalid_snow_flags_and_missing_atlas_extent() {
        let vertices = weather_quad(2);
        let time_bytes = [100.0f32, 200.0, 0.5, 0.0].into_iter()
            .flat_map(f32::to_le_bytes).collect::<Vec<_>>();
        let vertices_field = field(42, 80, 4, &vertices);
        let time_field = field(43, 16, 1, &time_bytes);
        let lightmap = [255u8; 16 * 16 * 4];
        let mut output = Vec::new();
        assert!(decode_frame_v1_weather_vertices_into(
            &vertices_field, &time_field, &[], &lightmap, 256, 256, &mut output,
        ).is_err());
        assert!(output.is_empty());
        let valid = weather_quad(0);
        let valid_field = field(42, 80, 4, &valid);
        assert!(decode_frame_v1_weather_vertices_into(
            &valid_field, &time_field, &[], &lightmap, 0, 256, &mut output,
        ).is_err());
        assert!(output.is_empty());
        decode_frame_v1_weather_vertices_into(
            &valid_field, &time_field, &[[1.0, 2.0, 3.0, 15.0]], &lightmap, 256, 256, &mut output,
        ).unwrap();
        assert_eq!(output.len(), 4, "field-44 dynamic light must be consumed by weather staging");
        assert!(output.iter().all(|vertex| vertex.light_color == [1.0; 4]));
        assert!(decode_frame_v1_weather_vertices_into(
            &valid_field, &time_field, &[[1.0, 2.0, 3.0, 16.0]], &lightmap,
            256, 256, &mut output,
        ).is_err());
        assert!(output.is_empty(), "invalid field-44 source must fail before frame clear");
    }

    #[test]
    fn dynamic_light_uses_max_source_and_one_level_per_block_falloff() {
        let lights = [[0.0, 0.0, 0.0, 12.0], [4.0, 0.0, 0.0, 8.0]];
        assert_eq!(horizon_client_render::dynamic_light::level_at([1.0, 0.0, 0.0], &lights), 11.0);
        assert_eq!(horizon_client_render::dynamic_light::level_at([3.0, 0.0, 0.0], &lights), 9.0);
        assert_eq!(horizon_client_render::dynamic_light::level_at([20.0, 0.0, 0.0], &lights), 0.0);
    }

    #[test]
    fn weather_light_sample_uses_max_of_multiple_sources_and_bilinear_lightmap() {
        let lightmap = gradient_lightmap();
        let lights = [[0.0, 0.0, 0.0, 12.0], [4.0, 0.0, 0.0, 8.0]];
        let color = weather_vertex_light_color([1.0, 0.0, 0.0], 64, 32, &lights, &lightmap).unwrap();
        // The first source wins at level 11 (176 light units); packed block 32
        // is dimmer. Sky 64 selects row 4. Values are independent texel oracles.
        assert_eq!(color, [110.0 / 255.0, 40.0 / 255.0, 75.0 / 255.0, 1.0]);
    }

    #[test]
    fn weather_samples_each_quad_corner_independently() {
        let lightmap = gradient_lightmap();
        let lights = [[0.0, 0.0, 0.0, 12.0]];
        let left = weather_vertex_light_color([0.0, 0.0, 0.0], 64, 0, &lights, &lightmap).unwrap();
        let right = weather_vertex_light_color([4.0, 0.0, 0.0], 64, 0, &lights, &lightmap).unwrap();
        assert_eq!(left[0], 120.0 / 255.0);
        assert_eq!(right[0], 80.0 / 255.0);
        assert_ne!(left, right);
    }

    #[test]
    fn weather_lightmap_uv_clamps_to_first_and_last_texel_centres() {
        let lightmap = gradient_lightmap();
        let dark = weather_vertex_light_color([100.0, 0.0, 0.0], 0, 0, &[], &lightmap).unwrap();
        let bright = weather_vertex_light_color([0.0, 0.0, 0.0], 240, 240, &[], &lightmap).unwrap();
        assert_eq!(dark, [0.0, 0.0, 0.0, 1.0]);
        assert_eq!(bright, [150.0 / 255.0, 150.0 / 255.0, 150.0 / 255.0, 1.0]);
    }
}

#[cfg(test)]
mod cloud_frame_v1_tests {
    use super::*;

    fn payload(time: i64, range: i32) -> Vec<u8> {
        let mut bytes = vec![0u8; 92];
        bytes[0..4].copy_from_slice(&2u32.to_le_bytes());
        bytes[4..8].copy_from_slice(&2u32.to_le_bytes());
        bytes[8..12].copy_from_slice(&88u32.to_le_bytes());
        bytes[12..16].copy_from_slice(&4u32.to_le_bytes());
        bytes[16..20].copy_from_slice(&0.25f32.to_le_bytes());
        bytes[20..24].copy_from_slice(&0.75f32.to_le_bytes());
        for (index, value) in [1.0f64, 2.0, 3.0].into_iter().enumerate() {
            bytes[24 + index * 8..32 + index * 8].copy_from_slice(&value.to_le_bytes());
        }
        bytes[48..56].copy_from_slice(&time.to_le_bytes());
        bytes[56..64].copy_from_slice(&0.5f64.to_le_bytes());
        bytes[64..68].copy_from_slice(&range.to_le_bytes());
        bytes[68..72].copy_from_slice(&0u32.to_le_bytes());
        for (index, value) in [0.8f32, 0.9, 1.0, 0.75].into_iter().enumerate() {
            bytes[72 + index * 4..76 + index * 4].copy_from_slice(&value.to_le_bytes());
        }
        bytes[88..92].copy_from_slice(&[1, 0, 1, 1]);
        bytes
    }

    fn field(bytes: &[u8]) -> NativeFrameFieldViewV1 {
        NativeFrameFieldViewV1 {
            field_id: 47, value_type: 0, element_count: 1,
            element_stride: 88, element_type: 0, payload_bytes: bytes.len() as u32,
            data: bytes.as_ptr(),
        }
    }

    #[test]
    fn cloud_decoder_preserves_signed_i64_time_and_i32_range_from_the_wire() {
        // This tick value cannot be represented exactly by f64.
        let time = -9_007_199_254_740_993i64;
        let bytes = payload(time, 8);
        let mut texture = (0, 0, Vec::new());
        let decoded = decode_frame_v1_clouds(&field(&bytes), &mut texture).unwrap().unwrap();
        assert_eq!(decoded.time, time);
        assert_eq!(decoded.range, 8i32);
        assert_eq!(decoded.partial_tick, 0.5);
        assert_eq!(texture, (2, 2, vec![true, false, true, true]));
    }

    #[test]
    fn cloud_decoder_rejects_negative_overflowing_and_out_of_settings_ranges_before_mesh_work() {
        let mut texture = (0, 0, Vec::new());
        let negative = payload(42, -1);
        assert!(decode_frame_v1_clouds(&field(&negative), &mut texture).is_err());
        let overflow = payload(42, i32::MAX);
        assert!(decode_frame_v1_clouds(&field(&overflow), &mut texture).is_err());
        let unsupported = payload(42, 129);
        assert!(decode_frame_v1_clouds(&field(&unsupported), &mut texture).is_err());
    }
}

#[cfg(test)]
mod entity_quad_metadata_tests {
    use super::*;

    fn vertex(normal_w: i8) -> horizon_client_render::mesher::Vertex {
        horizon_client_render::mesher::Vertex {
            pos: [0.0; 3],
            uv: [0.0; 2],
            layer: 0,
            color: 0xffff_ffff,
            light: 0,
            normal: [0, 0, 127, normal_w],
            glint_uv: [0.0; 2],
        }
    }

    #[test]
    fn signed_normalized_byte_clamps_minus_128() {
        assert_eq!(snorm8(-128), -1.0);
        assert_eq!(snorm8(-127), -1.0);
        assert_eq!(snorm8(127), 1.0);
        assert!(!entity_culls_back(-128));
    }

    #[test]
    fn entity_quad_requires_uniform_flat_cull_mode() {
        let mut quad = [vertex(1); 4];
        assert!(entity_quad_metadata_is_valid(&quad));
        quad[3].normal[3] = 0;
        assert!(!entity_quad_metadata_is_valid(&quad));
        quad[3].normal[3] = 127;
        assert!(!entity_quad_metadata_is_valid(&quad));
    }

    #[test]
    fn entity_quad_allows_per_vertex_lighting_modes_when_cull_mode_matches() {
        let quad = [vertex(0), vertex(-127), vertex(127), vertex(-63)];
        assert!(entity_quad_metadata_is_valid(&quad));
    }
}

#[cfg(test)]
mod border_frame_v1_tests {
    use super::*;

    fn payload(sides: &[u32]) -> Vec<u8> {
        let mut bytes = vec![0u8; if sides.is_empty() { 364 } else { 368 + sides.len() * 4 }];
        for (index, value) in [0.25f32, 0.5, 0.75, 1.0].into_iter().enumerate() {
            bytes[324 + index * 4..328 + index * 4].copy_from_slice(&value.to_le_bytes());
        }
        for (index, value) in [12.0f32, -3.5, 8.25].into_iter().enumerate() {
            bytes[340 + index * 4..344 + index * 4].copy_from_slice(&value.to_le_bytes());
        }
        bytes[352..356].copy_from_slice(&0.125f32.to_le_bytes());
        if !sides.is_empty() {
            bytes[356..360].copy_from_slice(&368u32.to_le_bytes());
            bytes[360..364].copy_from_slice(&(sides.len() as u32).to_le_bytes());
            for (index, side) in sides.iter().enumerate() {
                bytes[368 + index * 4..372 + index * 4].copy_from_slice(&side.to_le_bytes());
            }
        }
        bytes
    }

    fn field(bytes: &[u8]) -> NativeFrameFieldViewV1 {
        NativeFrameFieldViewV1 {
            field_id: 58, value_type: 35, element_count: 1,
            element_stride: 364, element_type: 35, payload_bytes: bytes.len() as u32,
            data: bytes.as_ptr(),
        }
    }

    #[test]
    fn border_decoder_preserves_vertices_transforms_and_unique_side_order() {
        let mut bytes = payload(&[3, 1, 0]);
        for index in 0..16 * 5 {
            let value = index as f32 * 0.125;
            bytes[index * 4..index * 4 + 4].copy_from_slice(&value.to_le_bytes());
        }
        bytes[320..324].copy_from_slice(&1u32.to_le_bytes());
        let decoded = decode_frame_v1_border(&field(&bytes)).unwrap().unwrap();
        assert_eq!(decoded.vertices[0], [0.0, 0.125, 0.25, 0.375, 0.5]);
        assert_eq!(decoded.vertices[15][4], 9.875);
        assert!(decoded.rebuilt);
        assert_eq!(decoded.color, [0.25, 0.5, 0.75, 1.0]);
        assert_eq!(decoded.model_offset, [12.0, -3.5, 8.25]);
        assert_eq!(decoded.texture_offset, 0.125);
        assert_eq!(decoded.sides, vec![3, 1, 0]);
    }

    #[test]
    fn border_decoder_accepts_canonical_empty_sides_and_absent_field() {
        let bytes = payload(&[]);
        assert!(decode_frame_v1_border(&field(&bytes)).unwrap().unwrap().sides.is_empty());
        let absent = NativeFrameFieldViewV1 {
            field_id: 58, value_type: 35, element_count: 0,
            element_stride: 364, element_type: 35, payload_bytes: 0,
            data: std::ptr::null(),
        };
        assert!(decode_frame_v1_border(&absent).unwrap().is_none());
    }

    #[test]
    fn border_decoder_rejects_bad_metadata_non_finite_values_and_noncanonical_sides() {
        let valid = payload(&[2]);
        let mut wrong_id = field(&valid);
        wrong_id.field_id = 57;
        assert!(decode_frame_v1_border(&wrong_id).is_err());
        let mut wrong_type = field(&valid);
        wrong_type.value_type = 34;
        assert!(decode_frame_v1_border(&wrong_type).is_err());
        let mut wrong_element_type = field(&valid);
        wrong_element_type.element_type = 34;
        assert!(decode_frame_v1_border(&wrong_element_type).is_err());
        let mut wrong_stride = field(&valid);
        wrong_stride.element_stride = 368;
        assert!(decode_frame_v1_border(&wrong_stride).is_err());
        let mut invalid_flag = valid.clone();
        invalid_flag[320..324].copy_from_slice(&2u32.to_le_bytes());
        assert!(decode_frame_v1_border(&field(&invalid_flag)).is_err());
        let mut non_finite = valid.clone();
        non_finite[0..4].copy_from_slice(&f32::NAN.to_le_bytes());
        assert!(decode_frame_v1_border(&field(&non_finite)).is_err());
        let mut duplicate = payload(&[2, 2]);
        assert!(decode_frame_v1_border(&field(&duplicate)).is_err());
        duplicate = payload(&[4]);
        assert!(decode_frame_v1_border(&field(&duplicate)).is_err());
        duplicate = payload(&[0, 1, 2, 3, 0]);
        assert!(decode_frame_v1_border(&field(&duplicate)).is_err());
        duplicate = payload(&[1]);
        duplicate[356..360].copy_from_slice(&369u32.to_le_bytes());
        assert!(decode_frame_v1_border(&field(&duplicate)).is_err());
        duplicate = payload(&[1]);
        duplicate[356..360].copy_from_slice(&376u32.to_le_bytes());
        duplicate.extend_from_slice(&[0; 8]);
        assert!(decode_frame_v1_border(&field(&duplicate)).is_err());
        duplicate = payload(&[1]);
        duplicate[364] = 1;
        assert!(decode_frame_v1_border(&field(&duplicate)).is_err());
        duplicate = payload(&[1]);
        duplicate.push(0);
        assert!(decode_frame_v1_border(&field(&duplicate)).is_err());
        duplicate = payload(&[]);
        duplicate[356..360].copy_from_slice(&368u32.to_le_bytes());
        assert!(decode_frame_v1_border(&field(&duplicate)).is_err());
    }
}
const _: () = assert!(std::mem::offset_of!(HorizonTerrainVertex, position) == 0);
const _: () = assert!(std::mem::offset_of!(HorizonTerrainVertex, uv) == 12);
const _: () = assert!(std::mem::offset_of!(HorizonTerrainVertex, layer) == 16);
const _: () = assert!(std::mem::offset_of!(HorizonTerrainVertex, light) == 18);
const _: () = assert!(std::mem::offset_of!(HorizonTerrainVertex, color) == 20);

/// Copy Horizon's native SectionMesh vertices into the stable C ABI layout.
/// Mesh workers retain ownership of the source; the returned vectors can be
/// moved to the EGL owner thread without carrying wgpu or GL objects.
pub(crate) fn copy_section_vertices(
    source: &[horizon_client::mesher::TerrainVertex],
) -> Result<Vec<HorizonTerrainVertex>, String> {
    let mut output = Vec::new();
    output.try_reserve_exact(source.len())
        .map_err(|_| "Not enough memory to stage Horizon terrain vertices".to_owned())?;
    output.extend(source.iter().map(|vertex| HorizonTerrainVertex {
        position: vertex.pos,
        uv: vertex.uv().map(|value| (value * horizon_client_render::mesher::UV_STEPS).round() as u16),
        layer: vertex.layer,
        light: vertex.light,
        color: vertex.color,
    }));
    Ok(output)
}

pub(crate) fn visible_solid_ranges(
    sides: &horizon_client::mesher::Sides,
    eye: [f32; 3],
) -> Result<Vec<u32>, String> {
    horizon_client_render::gles2_terrain::visible_solid_triangle_ranges_packed(sides, eye)
        .map_err(str::to_owned)
}

#[repr(C)]
pub(crate) struct NativeFrameFieldViewV1 {
    field_id: u32,
    value_type: u32,
    element_count: u32,
    element_stride: u32,
    element_type: u32,
    payload_bytes: u32,
    data: *const u8,
}

impl NativeFrameFieldViewV1 {
    pub(crate) fn element_count(&self) -> u32 {
        self.element_count
    }
}

#[repr(C)]
pub(crate) struct Gles2BorderTransforms {
    color: [f32; 4],
    model_offset: [f32; 3],
    texture_offset: f32,
}

const _: () = assert!(std::mem::offset_of!(NativeFrameFieldViewV1, data) == 24);
#[cfg(target_pointer_width = "32")]
const _: () = assert!(std::mem::size_of::<NativeFrameFieldViewV1>() == 28);
#[cfg(target_pointer_width = "64")]
const _: () = assert!(std::mem::size_of::<NativeFrameFieldViewV1>() == 32);

/// Keeps borrowed native payload pointers tied to the descriptor/FrameArena lifetime.
pub(crate) struct NativeFrameFieldViews<'frame> {
    fields: [NativeFrameFieldViewV1; 71],
    _frame: std::marker::PhantomData<&'frame horizon_client_render::gles2_frame_v1::PavoGles2FrameV1>,
}

impl NativeFrameFieldViews<'_> {
    pub(crate) fn field(&self, field_id: u32) -> Result<&NativeFrameFieldViewV1, String> {
        if field_id == 0 {
            return Err("Frame v1 field IDs are one-based".to_owned());
        }
        self.fields.get((field_id - 1) as usize)
            .ok_or_else(|| format!("Frame v1 field {field_id} is outside the 71-field schema"))
    }
}

unsafe extern "C" {
    fn pavo_gles2_create() -> *mut c_void;
    fn pavo_gles2_destroy(handle: *mut c_void);
    fn pavo_gles2_abandon(handle: *mut c_void);
    fn pavo_gles2_atlas_preflight(
        handle: *mut c_void, sprite_pixel_bytes: usize, layers: usize,
        sprite_size: i32, packed_bytes: *mut usize,
    ) -> i32;
    fn pavo_gles2_initialize(
        handle: *mut c_void, sprite_pixels: *const u8, sprite_bytes: usize,
        layers: usize, sprite_size: i32, lightmap: *const u8,
        lightmap_width: i32, lightmap_height: i32, uv_steps: f32,
    ) -> i32;
    fn pavo_gles2_initialize_border(
        handle: *mut c_void, mips: *const u8, mip_bytes: usize,
        width: u32, height: u32, levels: u32,
    ) -> i32;
    fn pavo_gles2_prepare_border(handle: *mut c_void, vertices: *const f32, rebuilt: i32) -> i32;
    fn pavo_gles2_draw_border(
        handle: *mut c_void, mvp: *const f32, transforms: *const Gles2BorderTransforms,
        sides: *const u32, side_count: usize,
    ) -> i32;
    fn pavo_gles2_upload_section(
        handle: *mut c_void, key: *const i32,
        solid: *const HorizonTerrainVertex, solid_count: usize,
        translucent: *const HorizonTerrainVertex, translucent_count: usize,
        ranges: *const u32, range_count: usize,
    ) -> i32;
    fn pavo_gles2_upload_lod(
        handle: *mut c_void, key: *const i32,
        solid: *const HorizonTerrainVertex, solid_count: usize,
        translucent: *const HorizonTerrainVertex, translucent_count: usize,
    ) -> i32;
    fn pavo_gles2_remove_lod(handle: *mut c_void, key: *const i32);
    fn pavo_gles2_clear_lods(handle: *mut c_void);
    fn pavo_gles2_remove_column(handle: *mut c_void, x: i32, z: i32);
    fn pavo_gles2_clear_sections(handle: *mut c_void);
    fn pavo_gles2_set_dynamic_lights(handle: *mut c_void, records: *const f32, count: usize) -> i32;
    fn pavo_gles2_set_colored_lights(handle: *mut c_void, records: *const f32, count: usize) -> i32;
    fn pavo_gles2_set_emissive_layers(handle: *mut c_void, records: *const u32, count: usize) -> i32;
    fn pavo_gles2_draw_sections(
        handle: *mut c_void, mvp: *const f32, camera: *const f64,
        fog_color: *const f32, fog_range: *const f32, max_section_distance: f32,
        chunk_fade_ms: u64,
        world_min_y: i32,
        visible_keys: *const [i32; 3], visible_key_count: usize, apply_visibility: i32,
        draw_solid: i32, draw_translucent: i32,
    ) -> i32;
    fn pavo_gles2_initialize_lines(handle: *mut c_void) -> i32;
    fn pavo_gles2_reserve_lines(handle: *mut c_void, line_count: usize) -> i32;
    fn pavo_gles2_draw_lines(
        handle: *mut c_void, line_records: *const f32, line_count: usize,
        mvp: *const f32, fog_color: *const f32, fog_range: *const f32,
        framebuffer_width: f32, framebuffer_height: f32, layer_scale: f32,
        outline: i32, depth_test: i32, depth_write: i32, fog_enabled: i32,
    ) -> i32;
    fn pavo_gles2_draw_entity_batch(
        handle: *mut c_void, vertices: *const Gles2EntityVertex, vertex_count: usize,
        mvp: *const f32, camera: *const f32, fog_color: *const f32, fog_range: *const f32,
        glint_alpha: f32, glint_ticks: f32, additive: i32, see_through: i32, polygon_offset: i32, water_mask: i32, entity_shadow: i32, translucent_item: i32, nether_lighting: i32,
        end_portal_sprites: *const f32, shader_game_time: f32,
    ) -> i32;
    fn pavo_gles2_supports_energy_swirl(handle: *mut c_void, atlas_width: i32, atlas_height: i32) -> i32;
    fn pavo_gles2_prepare_entity_outline(
        handle: *mut c_void, vertices: *const Gles2EntityVertex, vertex_count: usize,
        drawable_width: i32, drawable_height: i32, entity_mvp: *const f32,
    ) -> i32;
    fn pavo_gles2_draw_entity_outline(handle: *mut c_void, mvp: *const f32) -> i32;
    fn pavo_gles2_draw_celestial_batch(
        handle: *mut c_void, vertices: *const Gles2EntityVertex, vertex_count: usize,
        mvp: *const f32, camera: *const f32, nether_lighting: i32,
    ) -> i32;
    fn pavo_gles2_draw_crumbling_batch(
        handle: *mut c_void, vertices: *const Gles2EntityVertex, vertex_count: usize,
        mvp: *const f32, camera: *const f32, fog_color: *const f32, fog_range: *const f32,
        sprite_size: *const f32, translucent: i32,
    ) -> i32;
    fn pavo_gles2_prepare_crumbling_atlas(
        handle: *mut c_void, vertices: *const Gles2EntityVertex, vertex_count: usize,
        sprite_size: *const f32,
    ) -> i32;
    fn pavo_gles2_clear_depth_for_hand(handle: *mut c_void) -> i32;
    fn pavo_gles2_prepare_weather(
        handle: *mut c_void, vertices: *const Gles2WeatherVertex, vertex_count: usize,
    ) -> i32;
    fn pavo_gles2_draw_weather(
        handle: *mut c_void, mvp: *const f32, fog_color: *const f32, fog_range: *const f32,
    ) -> i32;
    fn pavo_gles2_prepare_clouds(
        handle: *mut c_void, vertices: *const Gles2CloudVertex, vertex_count: usize,
    ) -> i32;
    fn pavo_gles2_draw_clouds(
        handle: *mut c_void, mvp: *const f32, offset: *const f32, colors: *const f32,
        white_uv: *const f32, cloud_fog_end: f32,
    ) -> i32;
    fn pavo_gles2_hud_initialize(
        handle: *mut c_void, atlas_rgba: *const u8, atlas_width: i32, atlas_height: i32,
        glint_rgba: *const u8, glint_width: i32, glint_height: i32,
        glint_armor_rgba: *const u8, glint_armor_width: i32, glint_armor_height: i32,
    ) -> i32;
    fn pavo_gles2_upload_hud_patches(
        handle: *mut c_void,
        patches: *const horizon_client_render::gles2_hud::Gles2HudPatch,
        patch_count: usize,
    ) -> i32;
    fn pavo_gles2_hud_release(handle: *mut c_void);
    fn pavo_gles2_draw_hud(
        handle: *mut c_void, gui_width: f32, gui_height: f32, scale: f32, glint_alpha: f32,
        end_portal: *const f32,
        vertices: *const horizon_client_render::gles2_hud::Gles2HudVertex, vertex_count: usize,
        runs: *const horizon_client_render::gles2_hud::Gles2DrawRun, run_count: usize,
        patches: *const horizon_client_render::gles2_hud::Gles2HudPatch, patch_count: usize,
        framebuffer_width: i32, framebuffer_height: i32,
    ) -> i32;
    fn pavo_gles2_update_lightmap(handle: *mut c_void, rgba: *const u8, byte_count: usize) -> i32;
    fn pavo_gles2_update_atlas_layer(
        handle: *mut c_void, layer: u32, rgba: *const u8, byte_count: usize,
    ) -> i32;
    fn pavo_gles2_last_error(handle: *const c_void) -> *const c_char;
    fn pavo_gles2_frame_v1_read_fields(
        frame: *const c_void,
        expected_window_generation: u32,
        output: *mut NativeFrameFieldViewV1,
        output_capacity: u32,
        error_field_id: *mut u32,
    ) -> i32;
}

/// Thin safe owner for the C++ GLES2 backend. Every method must be called on
/// the thread that owns the current EGL context; this is checked before FFI.
pub(crate) struct Backend {
    handle: NonNull<c_void>,
    owner: ThreadId,
    abandoned: bool,
    active_generation: Option<WindowGeneration>,
    hud_initialized: bool,
    _not_send_or_sync: PhantomData<*mut ()>,
}

impl Backend {
    pub(crate) fn new() -> Result<Self, String> {
        let handle = NonNull::new(unsafe { pavo_gles2_create() })
            .ok_or_else(|| "Could not allocate the native GLES2 renderer".to_owned())?;
        Ok(Self {
            handle,
            owner: thread::current().id(),
            abandoned: false,
            active_generation: None,
            hud_initialized: false,
            _not_send_or_sync: PhantomData,
        })
    }

    pub(crate) fn abandon(&mut self) {
        if self.abandoned {
            return;
        }
        if thread::current().id() != self.owner {
            log::error!("Refusing to abandon GLES2 backend outside its EGL owner thread");
            return;
        }
        unsafe { pavo_gles2_abandon(self.handle.as_ptr()) };
        self.active_generation = None;
        self.hud_initialized = false;
        self.abandoned = true;
    }

    fn check_owner(&self) -> Result<*mut c_void, String> {
        if thread::current().id() != self.owner {
            return Err("GLES2 backend called outside its EGL owner thread".to_owned());
        }
        if self.abandoned {
            return Err("GLES2 backend handle was abandoned after context loss".to_owned());
        }
        Ok(self.handle.as_ptr())
    }

    fn native_error(&self) -> String {
        let pointer = unsafe { pavo_gles2_last_error(self.handle.as_ptr()) };
        if pointer.is_null() {
            return "Native GLES2 operation failed without an error message".to_owned();
        }
        unsafe { CStr::from_ptr(pointer) }.to_string_lossy().into_owned()
    }

    /// Compute the exact guttered atlas size on the EGL owner thread without
    /// allocating the packed CPU atlas or any GL texture storage.
    pub(crate) fn preflight_atlas(
        &self, sprite_pixel_bytes: usize, layers: usize, sprite_size: i32,
    ) -> Result<usize, String> {
        let handle = self.check_owner()?;
        let mut packed_bytes = 0usize;
        let ok = unsafe {
            pavo_gles2_atlas_preflight(
                handle, sprite_pixel_bytes, layers, sprite_size, &mut packed_bytes,
            )
        };
        if ok == 1 { Ok(packed_bytes) } else { Err(self.native_error()) }
    }

    /// Bind the actual Frame v1 packet in the native consumer and compare
    /// every returned field view with Rust's descriptor before any GL mutation.
    /// The borrowed payload pointers remain valid because the FrameArena stays
    /// alive in the caller for the entire synchronous render transaction.
    pub(crate) fn validate_frame_v1<'frame>(
        &self,
        frame: &'frame horizon_client_render::gles2_frame_v1::PavoGles2FrameV1,
        generation: WindowGeneration,
    ) -> Result<NativeFrameFieldViews<'frame>, String> {
        let _handle = self.check_owner()?;
        if self.active_generation != Some(generation) {
            return Err("Frame v1 validation requested for a stale EGL window generation".to_owned());
        }
        if frame.field_count != 71 || frame.fields.is_null() {
            return Err("Rust Frame v1 descriptor does not expose exactly 71 fields".to_owned());
        }
        let native_generation = u32::try_from(generation.get())
            .map_err(|_| "EGL window generation exceeds the Frame v1 ABI range".to_owned())?;
        let mut native_fields = std::array::from_fn(|_| NativeFrameFieldViewV1 {
            field_id: 0, value_type: 0, element_count: 0,
            element_stride: 0, element_type: 0, payload_bytes: 0,
            data: std::ptr::null(),
        });
        let mut error_field_id = 0u32;
        let code = unsafe {
            pavo_gles2_frame_v1_read_fields(
                frame as *const _ as *const c_void,
                native_generation,
                native_fields.as_mut_ptr(),
                native_fields.len() as u32,
                &mut error_field_id,
            )
        };
        if code != 0 {
            return Err(format!(
                "Native Frame v1 consumer failed with code {code} at field {error_field_id}"
            ));
        }

        for (index, native) in native_fields.iter().enumerate() {
            // The C++ consumer has validated the descriptor and bounded the
            // 71-entry table. Read the matching Rust descriptor entry only
            // while the FrameArena owner remains alive in the caller.
            let expected = unsafe { &*frame.fields.add(index) };
            if native.field_id != expected.field_id
                || native.value_type != expected.value_type
                || native.element_count != expected.payload.element_count
                || native.element_stride != expected.payload.element_stride
                || native.element_type != expected.payload.element_type
                || native.payload_bytes != expected.payload.payload_bytes
                || native.data != expected.payload.data.cast::<u8>()
            {
                return Err(format!(
                    "Native Frame v1 consumer disagrees with Rust descriptor at field {}",
                    index + 1
                ));
            }
        }
        Ok(NativeFrameFieldViews { fields: native_fields, _frame: std::marker::PhantomData })
    }

    pub(crate) fn initialize(
        &mut self, generation: WindowGeneration, sprite_pixels: &[u8], layers: usize, sprite_size: i32,
        lightmap: &[u8], lightmap_width: i32, lightmap_height: i32, uv_steps: f32,
    ) -> Result<(), String> {
        let handle = self.check_owner()?;
        if self.active_generation.is_some_and(|active| generation < active) {
            return Err(format!(
                "Stale GLES2 initialization generation {} is older than active generation {}",
                generation.get(),
                self.active_generation.unwrap().get(),
            ));
        }
        if layers == 0 || sprite_size <= 0 {
            return Err("Sprite atlas requires at least one layer and a positive sprite size".to_owned());
        }
        let expected_sprite_bytes = layers
            .checked_mul(sprite_size as usize)
            .and_then(|edge| edge.checked_mul(sprite_size as usize))
            .and_then(|pixels| pixels.checked_mul(4))
            .ok_or_else(|| "Sprite atlas dimensions overflow".to_owned())?;
        if sprite_pixels.len() != expected_sprite_bytes {
            return Err("Sprite atlas must contain exactly layers × size × size × 4 RGBA bytes".to_owned());
        }
        let expected = (lightmap_width as usize)
            .checked_mul(lightmap_height as usize)
            .and_then(|pixels| pixels.checked_mul(4))
            .ok_or_else(|| "Lightmap dimensions overflow".to_owned())?;
        if lightmap_width <= 0 || lightmap_height <= 0 || lightmap.len() != expected {
            return Err("Lightmap must contain exactly width × height × 4 RGBA bytes".to_owned());
        }
        let ok = unsafe {
            pavo_gles2_initialize(
                handle, sprite_pixels.as_ptr(), sprite_pixels.len(), layers,
                sprite_size, lightmap.as_ptr(), lightmap_width, lightmap_height, uv_steps,
            )
        };
        if ok == 1 {
            self.active_generation = Some(generation);
            Ok(())
        } else {
            Err(self.native_error())
        }
    }

    pub(crate) fn initialize_border(
        &mut self, mips: &[u8], width: u32, height: u32, levels: u32,
    ) -> Result<(), String> {
        let handle = self.check_owner()?;
        if width == 0 || width != height || !width.is_power_of_two()
            || levels != width.trailing_zeros() + 1 {
            return Err("Forcefield mip chain requires every square power-of-two level".to_owned());
        }
        let expected = (0..levels).try_fold(0usize, |total, level| {
            let edge = (width >> level).max(1) as usize;
            edge.checked_mul(edge)?.checked_mul(4)?.checked_add(total)
        }).ok_or_else(|| "Forcefield mip-chain dimensions overflow".to_owned())?;
        if mips.len() != expected || expected > 16 * 1024 * 1024 {
            return Err("Forcefield mip chain has an invalid byte length or exceeds 16 MiB".to_owned());
        }
        let ok = unsafe { pavo_gles2_initialize_border(handle, mips.as_ptr(), mips.len(), width, height, levels) };
        if ok == 1 { Ok(()) } else { Err(self.native_error()) }
    }

    pub(crate) fn prepare_border(&mut self, vertices: &[[f32; 5]; 16], rebuilt: bool) -> Result<(), String> {
        let handle = self.check_owner()?;
        let ok = unsafe { pavo_gles2_prepare_border(handle, vertices.as_ptr().cast::<f32>(), i32::from(rebuilt)) };
        if ok == 1 { Ok(()) } else { Err(self.native_error()) }
    }

    pub(crate) fn draw_border(
        &mut self, mvp: &[f32; 16], color: [f32; 4], model_offset: [f32; 3],
        texture_offset: f32, sides: &[u32],
    ) -> Result<(), String> {
        let handle = self.check_owner()?;
        let transforms = Gles2BorderTransforms { color, model_offset, texture_offset };
        let ok = unsafe { pavo_gles2_draw_border(handle, mvp.as_ptr(), &transforms, sides.as_ptr(), sides.len()) };
        if ok == 1 { Ok(()) } else { Err(self.native_error()) }
    }

    pub(crate) fn upload_section(
        &mut self, key: [i32; 3], solid: &[HorizonTerrainVertex],
        translucent: &[HorizonTerrainVertex], ranges: &[u32],
    ) -> Result<(), String> {
        let handle = self.check_owner()?;
        if ranges.len() % 2 != 0 {
            return Err("Solid face ranges must contain first/count pairs".to_owned());
        }
        let ok = unsafe {
            pavo_gles2_upload_section(
                handle, key.as_ptr(), solid.as_ptr(), solid.len(),
                translucent.as_ptr(), translucent.len(), ranges.as_ptr(), ranges.len() / 2,
            )
        };
        if ok == 1 { Ok(()) } else { Err(self.native_error()) }
    }

    pub(crate) fn upload_lod(
        &mut self, key: [i32; 3], solid: &[HorizonTerrainVertex],
        translucent: &[HorizonTerrainVertex],
    ) -> Result<(), String> {
        let handle = self.check_owner()?;
        if !(0..=22).contains(&key[2]) {
            return Err("Horizon LOD level must be between 0 and 22".to_owned());
        }
        let ok = unsafe {
            pavo_gles2_upload_lod(
                handle, key.as_ptr(), solid.as_ptr(), solid.len(),
                translucent.as_ptr(), translucent.len(),
            )
        };
        if ok == 1 { Ok(()) } else { Err(self.native_error()) }
    }

    pub(crate) fn remove_lod(&mut self, key: [i32; 3]) -> Result<(), String> {
        let handle = self.check_owner()?;
        unsafe { pavo_gles2_remove_lod(handle, key.as_ptr()) };
        Ok(())
    }

    pub(crate) fn clear_lods(&mut self) -> Result<(), String> {
        let handle = self.check_owner()?;
        unsafe { pavo_gles2_clear_lods(handle) };
        Ok(())
    }

    pub(crate) fn remove_column(&mut self, x: i32, z: i32) -> Result<(), String> {
        let handle = self.check_owner()?;
        unsafe { pavo_gles2_remove_column(handle, x, z) };
        Ok(())
    }

    pub(crate) fn clear_sections(&mut self) -> Result<(), String> {
        let handle = self.check_owner()?;
        unsafe { pavo_gles2_clear_sections(handle) };
        Ok(())
    }

    pub(crate) fn set_dynamic_lights(&mut self, lights: &[[f32; 4]]) -> Result<(), String> {
        let handle = self.check_owner()?;
        let records = if lights.is_empty() { std::ptr::null() } else { lights.as_ptr().cast::<f32>() };
        let ok = unsafe { pavo_gles2_set_dynamic_lights(handle, records, lights.len()) };
        if ok == 1 { Ok(()) } else { Err(self.native_error()) }
    }

    pub(crate) fn set_colored_lights(&mut self, lights: &[[[f32; 4]; 2]]) -> Result<(), String> {
        let handle = self.check_owner()?;
        let records = if lights.is_empty() { std::ptr::null() } else { lights.as_ptr().cast::<f32>() };
        let ok = unsafe { pavo_gles2_set_colored_lights(handle, records, lights.len()) };
        if ok == 1 { Ok(()) } else { Err(self.native_error()) }
    }

    pub(crate) fn set_emissive_layers(
        &mut self, layers: &[[u32; 4]],
    ) -> Result<(), String> {
        let handle = self.check_owner()?;
        let records = if layers.is_empty() { std::ptr::null() } else { layers.as_ptr().cast::<u32>() };
        let ok = unsafe { pavo_gles2_set_emissive_layers(handle, records, layers.len()) };
        if ok == 1 { Ok(()) } else { Err(self.native_error()) }
    }

    pub(crate) fn draw_sections(
        &mut self, mvp: &[f32; 16], camera: &[f64; 3],
        fog_color: &[f32; 4], fog_range: &[f32; 4], max_section_distance: f32,
        chunk_fade_ms: u64,
        world_min_y: i32,
        visible_keys: &[[i32; 3]], apply_visibility: bool,
        draw_solid: bool, draw_translucent: bool,
    ) -> Result<(), String> {
        let handle = self.check_owner()?;
        let visible_keys_ptr = if visible_keys.is_empty() { std::ptr::null() } else { visible_keys.as_ptr() };
        let ok = unsafe {
            pavo_gles2_draw_sections(
                handle, mvp.as_ptr(), camera.as_ptr(), fog_color.as_ptr(),
                fog_range.as_ptr(), max_section_distance, chunk_fade_ms,
                world_min_y,
                visible_keys_ptr, visible_keys.len(), i32::from(apply_visibility),
                i32::from(draw_solid),
                i32::from(draw_translucent),
            )
        };
        if ok == 1 { Ok(()) } else { Err(self.native_error()) }
    }

    pub(crate) fn ensure_lines_initialized(&mut self, line_capacity: usize) -> Result<(), String> {
        let handle = self.check_owner()?;
        let ok = unsafe { pavo_gles2_initialize_lines(handle) };
        if ok != 1 { return Err(self.native_error()); }
        let ok = unsafe { pavo_gles2_reserve_lines(handle, line_capacity) };
        if ok == 1 { Ok(()) } else { Err(self.native_error()) }
    }

    pub(crate) fn draw_lines(
        &mut self, lines: &[[f32; 8]], mvp: &[f32; 16], fog_color: &[f32; 4],
        fog_range: &[f32; 4], framebuffer_width: f32, framebuffer_height: f32,
        layer_scale: f32, outline: bool, depth_test: bool, depth_write: bool,
        fog_enabled: bool,
    ) -> Result<(), String> {
        if lines.is_empty() { return Ok(()); }
        let handle = self.check_owner()?;
        let ok = unsafe {
            pavo_gles2_draw_lines(
                handle, lines.as_ptr().cast(), lines.len(), mvp.as_ptr(),
                fog_color.as_ptr(), fog_range.as_ptr(), framebuffer_width,
                framebuffer_height, layer_scale, i32::from(outline),
                i32::from(depth_test), i32::from(depth_write), i32::from(fog_enabled),
            )
        };
        if ok == 1 { Ok(()) } else { Err(self.native_error()) }
    }

    pub(crate) fn draw_entity_batch(
        &mut self,
        vertices: &[Gles2EntityVertex],
        mvp: &[f32; 16],
        camera: &[f32; 3],
        fog_color: &[f32; 4],
        fog_range: &[f32; 4],
        glint_alpha: f32,
        glint_ticks: f32,
        additive: bool,
        see_through: bool,
        polygon_offset: bool,
        water_mask: bool,
        entity_shadow: bool,
        translucent_item: bool,
        nether_lighting: bool,
        end_portal_sprites: &[f32; 8],
        shader_game_time: f32,
    ) -> Result<(), String> {
        let handle = self.check_owner()?;
        let ok = unsafe {
            pavo_gles2_draw_entity_batch(
                handle, vertices.as_ptr(), vertices.len(), mvp.as_ptr(),
                camera.as_ptr(), fog_color.as_ptr(), fog_range.as_ptr(), glint_alpha, glint_ticks,
                i32::from(additive), i32::from(see_through), i32::from(polygon_offset), i32::from(water_mask), i32::from(entity_shadow), i32::from(translucent_item), i32::from(nether_lighting),
                end_portal_sprites.as_ptr(), shader_game_time,
            )
        };
        if ok == 1 { Ok(()) } else { Err(self.native_error()) }
    }

    pub(crate) fn supports_energy_swirl(&self, atlas_width: u32, atlas_height: u32) -> Result<bool, String> {
        let handle = self.check_owner()?;
        let width = i32::try_from(atlas_width)
            .map_err(|_| "Energy-swirl atlas width exceeds the native GLES2 range".to_owned())?;
        let height = i32::try_from(atlas_height)
            .map_err(|_| "Energy-swirl atlas height exceeds the native GLES2 range".to_owned())?;
        let supported = unsafe { pavo_gles2_supports_energy_swirl(handle, width, height) };
        if supported == 1 { Ok(true) } else { Ok(false) }
    }

    pub(crate) fn prepare_entity_outline(
        &mut self,
        vertices: &[Gles2EntityVertex],
        drawable_size: [u32; 2],
        entity_mvp: &[f32; 16],
    ) -> Result<(), String> {
        let handle = self.check_owner()?;
        let drawable_width = i32::try_from(drawable_size[0])
            .map_err(|_| "GLES2 entity-outline drawable width exceeds the native i32 range".to_owned())?;
        let drawable_height = i32::try_from(drawable_size[1])
            .map_err(|_| "GLES2 entity-outline drawable height exceeds the native i32 range".to_owned())?;
        let vertices_ptr = if vertices.is_empty() { std::ptr::null() } else { vertices.as_ptr() };
        let ok = unsafe {
            pavo_gles2_prepare_entity_outline(
                handle, vertices_ptr, vertices.len(), drawable_width, drawable_height,
                entity_mvp.as_ptr(),
            )
        };
        if ok == 1 { Ok(()) } else { Err(self.native_error()) }
    }

    pub(crate) fn draw_entity_outline(&mut self, mvp: &[f32; 16]) -> Result<(), String> {
        let handle = self.check_owner()?;
        let ok = unsafe { pavo_gles2_draw_entity_outline(handle, mvp.as_ptr()) };
        if ok == 1 { Ok(()) } else { Err(self.native_error()) }
    }

    pub(crate) fn draw_celestial_batch(
        &mut self, vertices: &[Gles2EntityVertex], mvp: &[f32; 16],
        camera: &[f32; 3], nether_lighting: bool,
    ) -> Result<(), String> {
        let handle = self.check_owner()?;
        let ok = unsafe {
            pavo_gles2_draw_celestial_batch(
                handle, vertices.as_ptr(), vertices.len(), mvp.as_ptr(),
                camera.as_ptr(), i32::from(nether_lighting),
            )
        };
        if ok == 1 { Ok(()) } else { Err(self.native_error()) }
    }

    pub(crate) fn draw_crumbling_batch(
        &mut self, vertices: &[Gles2EntityVertex], mvp: &[f32; 16],
        camera: &[f32; 3], fog_color: &[f32; 4], fog_range: &[f32; 4],
        sprite_size: &[f32; 2], translucent: bool,
    ) -> Result<(), String> {
        let handle = self.check_owner()?;
        let ok = unsafe {
            pavo_gles2_draw_crumbling_batch(
                handle, vertices.as_ptr(), vertices.len(), mvp.as_ptr(), camera.as_ptr(),
                fog_color.as_ptr(), fog_range.as_ptr(), sprite_size.as_ptr(), i32::from(translucent),
            )
        };
        if ok == 1 { Ok(()) } else { Err(self.native_error()) }
    }

    pub(crate) fn prepare_crumbling_atlas(
        &mut self, vertices: &[Gles2EntityVertex], sprite_size: &[f32; 2],
    ) -> Result<(), String> {
        let handle = self.check_owner()?;
        let ok = unsafe {
            pavo_gles2_prepare_crumbling_atlas(handle, vertices.as_ptr(), vertices.len(), sprite_size.as_ptr())
        };
        if ok == 1 { Ok(()) } else { Err(self.native_error()) }
    }

    pub(crate) fn clear_depth_for_hand(&mut self) -> Result<(), String> {
        let handle = self.check_owner()?;
        let ok = unsafe { pavo_gles2_clear_depth_for_hand(handle) };
        if ok == 1 { Ok(()) } else { Err(self.native_error()) }
    }

    pub(crate) fn prepare_weather(&mut self, vertices: &[Gles2WeatherVertex]) -> Result<(), String> {
        let handle = self.check_owner()?;
        let ok = unsafe { pavo_gles2_prepare_weather(handle, vertices.as_ptr(), vertices.len()) };
        if ok == 1 { Ok(()) } else { Err(self.native_error()) }
    }

    pub(crate) fn draw_weather(
        &mut self, mvp: &[f32; 16], fog_color: &[f32; 4], fog_range: &[f32; 4],
    ) -> Result<(), String> {
        let handle = self.check_owner()?;
        let ok = unsafe { pavo_gles2_draw_weather(handle, mvp.as_ptr(), fog_color.as_ptr(), fog_range.as_ptr()) };
        if ok == 1 { Ok(()) } else { Err(self.native_error()) }
    }

    pub(crate) fn prepare_clouds(&mut self, vertices: &[Gles2CloudVertex]) -> Result<(), String> {
        let handle = self.check_owner()?;
        let ok = unsafe { pavo_gles2_prepare_clouds(handle, vertices.as_ptr(), vertices.len()) };
        if ok == 1 { Ok(()) } else { Err(self.native_error()) }
    }

    pub(crate) fn draw_clouds(
        &mut self, mvp: &[f32; 16], offset: &[f32; 4], colors: &[[f32; 4]; 4],
        white_uv: &[f32; 2], cloud_fog_end: f32,
    ) -> Result<(), String> {
        let handle = self.check_owner()?;
        let ok = unsafe {
            pavo_gles2_draw_clouds(
                handle, mvp.as_ptr(), offset.as_ptr(), colors.as_ptr().cast::<f32>(),
                white_uv.as_ptr(), cloud_fog_end,
            )
        };
        if ok == 1 { Ok(()) } else { Err(self.native_error()) }
    }

    /// Drop HUD GL objects when the loading atlas is replaced. The next draw
    /// re-uploads the new atlas and glint textures on this EGL owner thread.
    pub(crate) fn invalidate_hud(&mut self) -> Result<(), String> {
        let handle = self.check_owner()?;
        if self.hud_initialized {
            unsafe { pavo_gles2_hud_release(handle) };
            self.hud_initialized = false;
        }
        Ok(())
    }

    pub(crate) fn ensure_hud_initialized(
        &mut self,
        frame: &horizon_client_render::gles2_hud::Gles2HudFrame<'_>,
    ) -> Result<(), String> {
        let handle = self.check_owner()?;
        if !self.hud_initialized {
            let ok = unsafe {
                pavo_gles2_hud_initialize(
                    handle,
                    frame.atlas_rgba.as_ptr(),
                    frame.atlas_width as i32,
                    frame.atlas_height as i32,
                    frame.glint_rgba.as_ptr(),
                    frame.glint_width as i32,
                    frame.glint_height as i32,
                    frame.glint_armor_rgba.as_ptr(),
                    frame.glint_armor_width as i32,
                    frame.glint_armor_height as i32,
                )
            };
            if ok != 1 {
                return Err(self.native_error());
            }
            self.hud_initialized = true;
        }
        Ok(())
    }

    /// Apply glyph and animated-sprite patches before world passes sample the shared HudAtlas.
    /// A failed upload leaves the caller's committed animation state unchanged.
    pub(crate) fn upload_hud_patches(
        &mut self,
        frame: &horizon_client_render::gles2_hud::Gles2HudFrame<'_>,
    ) -> Result<(), String> {
        if frame.patches.is_empty() { return Ok(()); }
        let handle = self.check_owner()?;
        let ok = unsafe {
            pavo_gles2_upload_hud_patches(handle, frame.patches.as_ptr(), frame.patches.len())
        };
        if ok == 1 {
            Ok(())
        } else {
            let error = self.native_error();
            unsafe { pavo_gles2_hud_release(handle) };
            self.hud_initialized = false;
            Err(error)
        }
    }

    pub(crate) fn draw_hud(
        &mut self,
        frame: &horizon_client_render::gles2_hud::Gles2HudFrame<'_>,
        framebuffer_size: [u32; 2],
    ) -> Result<(), String> {
        self.ensure_hud_initialized(frame)?;
        let handle = self.check_owner()?;
        let mut portal = [0.0f32; 12];
        portal[0..4].copy_from_slice(&frame.end_portal.sprites[0]);
        portal[4..8].copy_from_slice(&frame.end_portal.sprites[1]);
        portal[8] = frame.end_portal.game_time;
        let ok = unsafe {
            pavo_gles2_draw_hud(
                handle,
                frame.width,
                frame.height,
                frame.scale,
                frame.glint_alpha,
                portal.as_ptr(),
                frame.vertices.as_ptr(),
                frame.vertices.len(),
                frame.runs.as_ptr(),
                frame.runs.len(),
                frame.patches.as_ptr(),
                frame.patches.len(),
                framebuffer_size[0] as i32,
                framebuffer_size[1] as i32,
            )
        };
        if ok == 1 {
            Ok(())
        } else {
            let error = self.native_error();
            unsafe { pavo_gles2_hud_release(handle) };
            self.hud_initialized = false;
            Err(error)
        }
    }

    pub(crate) fn update_lightmap(&mut self, rgba: &[u8]) -> Result<(), String> {
        let handle = self.check_owner()?;
        let ok = unsafe { pavo_gles2_update_lightmap(handle, rgba.as_ptr(), rgba.len()) };
        if ok == 1 { Ok(()) } else { Err(self.native_error()) }
    }

    pub(crate) fn update_atlas_layer(&mut self, layer: u32, rgba: &[u8]) -> Result<(), String> {
        let handle = self.check_owner()?;
        let ok = unsafe {
            pavo_gles2_update_atlas_layer(handle, layer, rgba.as_ptr(), rgba.len())
        };
        if ok == 1 { Ok(()) } else { Err(self.native_error()) }
    }
}

impl Drop for Backend {
    fn drop(&mut self) {
        if thread::current().id() != self.owner {
            log::error!("Refusing to destroy GLES2 backend outside its EGL owner thread");
            return;
        }
        // abandon() invalidates GL names but deliberately keeps the native
        // handle allocated. destroy() is still required to free that handle;
        // its C++ release() is a no-op after pavo_gles2_abandon().
        unsafe { pavo_gles2_destroy(self.handle.as_ptr()) };
    }
}
'''
rust_source = rust_source.replace("{{", "{").replace("}}", "}")
if rust_module.exists():
    existing_rust = rust_module.read_text(encoding="utf-8")
    if existing_rust != rust_source:
        recognized = (
            "pub(crate) fn initialize(",
            "pub(crate) fn validate_frame_v1",
            "fn pavo_gles2_frame_v1_read_fields(",
            "pub(crate) fn upload_section(",
            "fn check_owner(",
            "fn native_error(",
        )
        if not all(marker in existing_rust for marker in recognized):
            raise SystemExit("Existing gles2_native.rs is not the recognized generated Runtime; refusing to overwrite")
        existing_rust = existing_rust.replace("{{", "{").replace("}}", "}")
        # Replace the old allocating field-44 decoder with the generated fixed-array path.
        if "pub(crate) fn decode_frame_v1_dynamic_lights_into(" not in existing_rust:
            old_start = "pub(crate) fn decode_frame_v1_dynamic_lights(field: &NativeFrameFieldViewV1)"
            old_at = existing_rust.find(old_start)
            old_end = existing_rust.find("\n}\n", old_at)
            new_start = rust_source.find("pub(crate) fn decode_frame_v1_dynamic_lights_into(")
            new_end = rust_source.find("pub(crate) fn decode_frame_v1_colored_lights_into(", new_start)
            if min(old_at, old_end, new_start, new_end) < 0:
                raise SystemExit("Could not safely replace the allocating Frame v1 dynamic-light decoder")
            existing_rust = existing_rust[:old_at] + rust_source[new_start:new_end] + existing_rust[old_end + 3:]
        # Later native patchers extend this generated module. Preserve those
        # additions while synchronizing generated ABI and Frame decoder regions
        # that must match the current C++ bridge and frame call sites.
        def replace_generated_region(existing: str, generated: str, start_marker: str,
                                     end_marker: str, label: str) -> str:
            generated_start = generated.find(start_marker)
            generated_end = generated.find(end_marker, generated_start)
            existing_start = existing.find(start_marker)
            existing_end = existing.find(end_marker, existing_start)
            if min(generated_start, generated_end, existing_start, existing_end) < 0:
                raise SystemExit(f"Could not isolate generated {label} for safe replacement")
            if generated.count(start_marker) != 1 or existing.count(start_marker) != 1:
                raise SystemExit(f"Generated {label} start marker is not unique")
            return existing[:existing_start] + generated[generated_start:generated_end] + existing[existing_end:]

        existing_rust = replace_generated_region(
            existing_rust, rust_source,
            "#[repr(C)]\n#[derive(Clone, Copy, Default)]\npub(crate) struct Gles2WeatherVertex {",
            "pub(crate) type Gles2CloudVertex =", "56-byte GLES2 weather vertex ABI",
        )
        existing_rust = replace_generated_region(
            existing_rust, rust_source,
            "// Game::weather_geometry clamps radius to 15 and visits an inclusive 31x31 grid.",
            "pub(crate) fn decode_frame_v1_f32(", "weather lightmap sampling and Frame v1 decoder",
        )
        existing_rust = replace_generated_region(
            existing_rust, rust_source,
            "#[cfg(test)]\nmod weather_vertex_tests {",
            "#[cfg(test)]\nmod cloud_frame_v1_tests {", "weather vertex ABI and lightmap tests",
        )
        decoder_start_marker = "pub(crate) fn decode_frame_v1_border("
        decoder_end_marker = "pub(crate) fn decode_frame_v1_f32x2("
        new_decoder_start = rust_source.find(decoder_start_marker)
        new_decoder_end = rust_source.find(decoder_end_marker, new_decoder_start)
        old_decoder_start = existing_rust.find(decoder_start_marker)
        old_decoder_end = existing_rust.find(decoder_end_marker, old_decoder_start)
        if min(new_decoder_start, new_decoder_end, old_decoder_start, old_decoder_end) < 0:
            raise SystemExit("Could not isolate the generated Frame v1 border decoder for safe replacement")
        new_decoder = rust_source[new_decoder_start:new_decoder_end]
        existing_rust = existing_rust[:old_decoder_start] + new_decoder + existing_rust[old_decoder_end:]
        outline_decoder_markers = (
            "pub(crate) const MAX_GLOWING_OUTLINE_VERTICES: usize = 65_536;",
            "pub(crate) fn decode_frame_v1_entity_outline_vertices_into(",
        )
        outline_decoder_present = tuple(marker in existing_rust for marker in outline_decoder_markers)
        if not any(outline_decoder_present):
            start = rust_source.find(outline_decoder_markers[0])
            end = rust_source.find(decoder_start_marker, start)
            if min(start, end) < 0 or existing_rust.count(decoder_start_marker) != 1:
                raise SystemExit("Could not isolate the generated Frame v1 field-40 decoder for safe insertion")
            block = rust_source[start:end]
            existing_rust = existing_rust.replace(decoder_start_marker, block + decoder_start_marker, 1)
        elif not all(outline_decoder_present):
            raise SystemExit("Existing gles2_native.rs contains a partial Frame v1 field-40 decoder")
        outline_ffi_markers = (
            "fn pavo_gles2_prepare_entity_outline(",
            "fn pavo_gles2_draw_entity_outline(",
        )
        outline_ffi_present = tuple(marker in existing_rust for marker in outline_ffi_markers)
        if not any(outline_ffi_present):
            start = rust_source.find("    " + outline_ffi_markers[0])
            end = rust_source.find("    fn pavo_gles2_draw_celestial_batch(", start)
            anchor = "    fn pavo_gles2_draw_celestial_batch("
            if min(start, end) < 0 or existing_rust.count(anchor) != 1:
                raise SystemExit("Could not isolate the generated Frame v1 field-40 FFI declarations")
            block = rust_source[start:end]
            existing_rust = existing_rust.replace(anchor, block + anchor, 1)
        elif not all(outline_ffi_present):
            raise SystemExit("Existing gles2_native.rs contains partial Frame v1 field-40 FFI declarations")
        outline_method_markers = (
            "pub(crate) fn prepare_entity_outline(",
            "pub(crate) fn draw_entity_outline(",
        )
        outline_methods_present = tuple(marker in existing_rust for marker in outline_method_markers)
        if not any(outline_methods_present):
            start = rust_source.find("    " + outline_method_markers[0])
            end = rust_source.find("    pub(crate) fn draw_celestial_batch(", start)
            anchor = "    pub(crate) fn draw_celestial_batch("
            if min(start, end) < 0 or existing_rust.count(anchor) != 1:
                raise SystemExit("Could not isolate the generated Frame v1 field-40 backend methods")
            block = rust_source[start:end]
            existing_rust = existing_rust.replace(anchor, block + anchor, 1)
        elif not all(outline_methods_present):
            raise SystemExit("Existing gles2_native.rs contains partial Frame v1 field-40 backend methods")
        if "let visible_keys_ptr = if visible_keys.is_empty()" not in existing_rust:
            method_start_marker = "    pub(crate) fn draw_sections("
            method_end_marker = "    pub(crate) fn ensure_lines_initialized("
            new_method_start = rust_source.find(method_start_marker)
            new_method_end = rust_source.find(method_end_marker, new_method_start)
            old_method_start = existing_rust.find(method_start_marker)
            old_method_end = existing_rust.find(method_end_marker, old_method_start)
            if min(new_method_start, new_method_end, old_method_start, old_method_end) < 0:
                raise SystemExit("Could not isolate the generated generation-safe draw_sections method")
            new_method = rust_source[new_method_start:new_method_end]
            existing_rust = existing_rust[:old_method_start] + new_method + existing_rust[old_method_end:]
        if "fn pavo_gles2_atlas_preflight(" not in existing_rust:
            anchor = "    fn pavo_gles2_abandon(handle: *mut c_void);\n"
            addition = (
                "    fn pavo_gles2_atlas_preflight(\n"
                "        handle: *mut c_void, sprite_pixel_bytes: usize, layers: usize,\n"
                "        sprite_size: i32, packed_bytes: *mut usize,\n"
                "    ) -> i32;\n"
            )
            if existing_rust.count(anchor) != 1:
                raise SystemExit("Could not uniquely add the native atlas preflight declaration")
            existing_rust = existing_rust.replace(anchor, anchor + addition, 1)
        if "pub(crate) fn preflight_atlas(" not in existing_rust:
            anchor = "    /// Bind the actual Frame v1 packet in the native consumer and compare\n"
            addition = (
                "    /// Compute the exact guttered atlas size without allocating CPU or GL storage.\n"
                "    pub(crate) fn preflight_atlas(\n"
                "        &self, sprite_pixel_bytes: usize, layers: usize, sprite_size: i32,\n"
                "    ) -> Result<usize, String> {\n"
                "        let handle = self.check_owner()?;\n"
                "        let mut packed_bytes = 0usize;\n"
                "        let ok = unsafe { pavo_gles2_atlas_preflight(handle, sprite_pixel_bytes, layers, sprite_size, &mut packed_bytes) };\n"
                "        if ok == 1 { Ok(packed_bytes) } else { Err(self.native_error()) }\n"
                "    }\n\n"
            )
            if existing_rust.count(anchor) != 1:
                raise SystemExit("Could not uniquely add the safe atlas preflight method")
            existing_rust = existing_rust.replace(anchor, addition + anchor, 1)
        if "fn pavo_gles2_set_colored_lights(" not in existing_rust:
            anchor = "    fn pavo_gles2_clear_sections(handle: *mut c_void);\n"
            addition = "    fn pavo_gles2_set_colored_lights(handle: *mut c_void, records: *const f32, count: usize) -> i32;\n"
            if existing_rust.count(anchor) != 1:
                raise SystemExit("Could not uniquely add the Frame v1 colored-light native declaration")
            existing_rust = existing_rust.replace(anchor, anchor + addition, 1)
        if "fn pavo_gles2_set_emissive_layers(" not in existing_rust:
            anchor = "    fn pavo_gles2_set_colored_lights(handle: *mut c_void, records: *const f32, count: usize) -> i32;\n"
            addition = "    fn pavo_gles2_set_emissive_layers(handle: *mut c_void, records: *const u32, count: usize) -> i32;\n"
            if existing_rust.count(anchor) != 1:
                raise SystemExit("Could not uniquely add the Frame v1 emissive-layer native declaration")
            existing_rust = existing_rust.replace(anchor, anchor + addition, 1)
        if "pub(crate) fn set_colored_lights(" not in existing_rust:
            anchor = "    pub(crate) fn draw_sections(\n        &mut self, mvp: &[f32; 16], camera: &[f64; 3],\n"
            addition = (
                "    pub(crate) fn set_colored_lights(&mut self, lights: &[[[f32; 4]; 2]]) -> Result<(), String> {\n"
                "        let handle = self.check_owner()?;\n"
                "        let records = if lights.is_empty() { std::ptr::null() } else { lights.as_ptr().cast::<f32>() };\n"
                "        let ok = unsafe { pavo_gles2_set_colored_lights(handle, records, lights.len()) };\n"
                "        if ok == 1 { Ok(()) } else { Err(self.native_error()) }\n"
                "    }\n\n"
            )
            if existing_rust.count(anchor) != 1:
                raise SystemExit("Could not uniquely add the Frame v1 colored-light native method")
            existing_rust = existing_rust.replace(anchor, addition + anchor, 1)
        if "pub(crate) fn set_emissive_layers(" not in existing_rust:
            anchor = "    pub(crate) fn draw_sections(\n        &mut self, mvp: &[f32; 16], camera: &[f64; 3],\n"
            addition = (
                "    pub(crate) fn set_emissive_layers(&mut self, layers: &[[u32; 4]]) -> Result<(), String> {\n"
                "        let handle = self.check_owner()?;\n"
                "        let records = if layers.is_empty() { std::ptr::null() } else { layers.as_ptr().cast::<u32>() };\n"
                "        let ok = unsafe { pavo_gles2_set_emissive_layers(handle, records, layers.len()) };\n"
                "        if ok == 1 { Ok(()) } else { Err(self.native_error()) }\n"
                "    }\n\n"
            )
            if existing_rust.count(anchor) != 1:
                raise SystemExit("Could not uniquely add the Frame v1 emissive-layer native method")
            existing_rust = existing_rust.replace(anchor, addition + anchor, 1)
        if "pub(crate) fn decode_frame_v1_colored_lights_into(" not in existing_rust:
            anchor = "pub(crate) fn decode_frame_v1_dynamic_lights(field: &NativeFrameFieldViewV1) -> Result<Vec<[f32; 4]>, String> {\n"
            start = existing_rust.find(anchor)
            if start < 0:
                raise SystemExit("Could not uniquely locate the Frame v1 dynamic-light decoder")
            end = existing_rust.find("\n}\n", start)
            if end < 0:
                raise SystemExit("Could not isolate the Frame v1 dynamic-light decoder")
            addition = (
                "\n\npub(crate) fn decode_frame_v1_colored_lights_into(\n"
                "    field: &NativeFrameFieldViewV1,\n"
                "    output: &mut [horizon_client_render::dynamic_light::Colored; horizon_client_render::dynamic_light::MAX],\n"
                ") -> Result<usize, String> {\n"
                "    let bytes = frame_v1_field_bytes(field, 45, 32)?;\n"
                "    horizon_client_render::gles2_frame_v1::decode_colored_lights_into(\n"
                "        bytes, field.element_count, output,\n"
                "    ).map_err(|error| format!(\"Frame v1 colored-light decode failed: {error:?}\"))\n"
                "}\n"
            )
            existing_rust = existing_rust[:end + 2] + addition + existing_rust[end + 2:]
        emissive_decoder_marker = "pub(crate) fn decode_frame_v1_emissive_layers_into("
        if emissive_decoder_marker not in existing_rust:
            start = rust_source.find(emissive_decoder_marker)
            end = rust_source.find("\n}\n", start)
            anchor = "// Game::weather_geometry clamps radius to 15 and visits an inclusive 31x31 grid."
            if min(start, end) < 0 or existing_rust.count(anchor) != 1:
                raise SystemExit("Could not isolate the generated Frame v1 field-46 decoder")
            block = rust_source[start:end + 3] + "\n\n"
            existing_rust = existing_rust.replace(anchor, block + anchor, 1)
        emissive_tests_marker = "#[cfg(test)]\nmod emissive_layer_frame_v1_tests {"
        emissive_tests_present = emissive_tests_marker in existing_rust
        if not emissive_tests_present:
            start = rust_source.find(emissive_tests_marker)
            end = rust_source.find("#[cfg(test)]\nmod weather_vertex_tests {", start)
            anchor = "#[cfg(test)]\nmod weather_vertex_tests {"
            if min(start, end) < 0 or existing_rust.count(anchor) != 1:
                raise SystemExit("Could not isolate the generated Frame v1 field-46 decoder tests")
            existing_rust = existing_rust.replace(anchor, rust_source[start:end] + anchor, 1)
        rust_module.write_text(existing_rust, encoding="utf-8")
else:
    rust_module.write_text(rust_source, encoding="utf-8")

generated_rust = rust_module.read_text(encoding="utf-8")
if "{{" in generated_rust or "}}" in generated_rust:
    raise SystemExit("Generated gles2_native.rs contains unresolved escaped Rust braces")

android_main = root / "crates/horizon-client/src/android_main.rs"
main_text = android_main.read_text(encoding="utf-8")
module_decl = '#[path = "../../horizon-android/gles2_native.rs"]\npub(crate) mod gles2_native;\n'
if module_decl not in main_text:
    anchor_main = "mod game;\n"
    if main_text.count(anchor_main) != 1:
        raise SystemExit("Could not uniquely locate Android game module declaration")
    android_main.write_text(main_text.replace(anchor_main, anchor_main + module_decl), encoding="utf-8")

egl_module = root / "crates/horizon-client/src/android/gles2_egl.rs"
egl_source = r'''use horizon_render_api::{WindowGeneration, WindowGenerationClock};
use raw_window_handle::{HasWindowHandle, RawWindowHandle};
use std::ffi::{CStr, c_char, c_void};
use std::ptr::NonNull;
use std::sync::{atomic::{AtomicBool, Ordering}, Arc};
use std::thread::{self, ThreadId};
use std::time::{Duration, Instant};
use winit::window::Window;

static WARNED_EMISSIVE_LAYERS_DISABLED: AtomicBool = AtomicBool::new(false);

fn warn_emissive_layers_disabled(reason: &str) {
    if !WARNED_EMISSIVE_LAYERS_DISABLED.swap(true, Ordering::Relaxed) {
        log::warn!("GLES2 emissive terrain overlays disabled; continuing without them: {reason}");
    }
}

unsafe extern "C" {
    fn pavo_egl_create(native_window: *mut c_void) -> *mut c_void;
    fn pavo_egl_make_current(owner: *mut c_void) -> i32;
    fn pavo_egl_context_generation(owner: *const c_void) -> u64;
    fn pavo_egl_suspend(owner: *mut c_void) -> i32;
    fn pavo_egl_resume(owner: *mut c_void, native_window: *mut c_void) -> i32;
    fn pavo_egl_resize(owner: *mut c_void, width: *mut i32, height: *mut i32) -> i32;
    fn pavo_egl_begin_frame(owner: *mut c_void, r: f32, g: f32, b: f32, a: f32) -> i32;
    fn pavo_egl_swap(owner: *mut c_void) -> i32;
    fn pavo_egl_destroy(owner: *mut c_void);
    fn pavo_egl_last_error(owner: *const c_void) -> *const c_char;
}

struct EglOwner {
    handle: NonNull<c_void>,
    owner: ThreadId,
}

impl EglOwner {
    fn new(window: &Window) -> Result<Self, String> {
        let raw = window.window_handle().map_err(|error| error.to_string())?;
        let native_window = match raw.as_raw() {
            RawWindowHandle::AndroidNdk(handle) => handle.a_native_window.as_ptr(),
            _ => return Err("GLES2 EGL owner requires an Android native window".to_owned()),
        };
        let handle = NonNull::new(unsafe { pavo_egl_create(native_window) })
            .ok_or_else(|| "Could not create an EGL ES2 context and window surface".to_owned())?;
        Ok(Self { handle, owner: thread::current().id() })
    }

    fn check_thread(&self) -> Result<*mut c_void, String> {
        if self.owner != thread::current().id() {
            return Err("EGL operation attempted outside the Android render thread".to_owned());
        }
        Ok(self.handle.as_ptr())
    }

    fn error(&self) -> String {
        let pointer = unsafe { pavo_egl_last_error(self.handle.as_ptr()) };
        if pointer.is_null() {
            return "EGL owner failed without an error message".to_owned();
        }
        unsafe { CStr::from_ptr(pointer) }.to_string_lossy().into_owned()
    }

    fn generation(&self) -> Result<u64, String> {
        let handle = self.check_thread()?;
        Ok(unsafe { pavo_egl_context_generation(handle) })
    }

    fn suspend(&self) -> Result<(), String> {
        let handle = self.check_thread()?;
        if unsafe { pavo_egl_suspend(handle) } == 1 { Ok(()) } else { Err(self.error()) }
    }

    fn resume(&self, window: &Window) -> Result<u64, String> {
        let raw = window.window_handle().map_err(|error| error.to_string())?;
        let native_window = match raw.as_raw() {
            RawWindowHandle::AndroidNdk(handle) => handle.a_native_window.as_ptr(),
            _ => return Err("GLES2 EGL resume requires an Android native window".to_owned()),
        };
        let handle = self.check_thread()?;
        if unsafe { pavo_egl_resume(handle, native_window) } != 1 { return Err(self.error()); }
        self.generation()
    }

    fn make_current(&self) -> Result<u64, String> {
        let handle = self.check_thread()?;
        if unsafe { pavo_egl_make_current(handle) } == 1 {
            Ok(unsafe { pavo_egl_context_generation(handle) })
        } else {
            Err(self.error())
        }
    }

    fn begin_frame(&self, clear: [f32; 4]) -> Result<(), String> {
        let handle = self.check_thread()?;
        let ok = unsafe { pavo_egl_begin_frame(handle, clear[0], clear[1], clear[2], clear[3]) };
        if ok == 1 { Ok(()) } else { Err(self.error()) }
    }

    fn resize(&self) -> Result<[u32; 2], String> {
        let handle = self.check_thread()?;
        let mut width = 0;
        let mut height = 0;
        let ok = unsafe { pavo_egl_resize(handle, &mut width, &mut height) };
        if ok != 1 { return Err(self.error()); }
        Ok([width as u32, height as u32])
    }

    fn present(&self) -> Result<(), String> {
        let handle = self.check_thread()?;
        if unsafe { pavo_egl_swap(handle) } == 1 { Ok(()) } else { Err(self.error()) }
    }
}

impl Drop for EglOwner {
    fn drop(&mut self) {
        if self.owner != thread::current().id() {
            log::error!("Refusing to destroy EGL owner outside its render thread");
            return;
        }
        unsafe { pavo_egl_destroy(self.handle.as_ptr()) };
    }
}

/// Owns one EGL context and one GLES2 renderer. Field order is intentional:
/// Rust drops the GL renderer first, while its EGL context is still current,
/// and only then destroys the EGL surface/context/display.
struct CachedSection {
    solid: Vec<super::gles2_native::HorizonTerrainVertex>,
    translucent: Vec<super::gles2_native::HorizonTerrainVertex>,
    ranges: Vec<u32>,
    sprite_layers: Vec<u16>,
    block_entities: Vec<([i32; 3], u32)>,
    /// Exact upstream VisGraph connectivity, retained for cave-occlusion updates.
    visibility: u64,
    uploaded_at: std::time::Instant,
}

struct CachedLod {
    solid: Vec<super::gles2_native::HorizonTerrainVertex>,
    translucent: Vec<super::gles2_native::HorizonTerrainVertex>,
    sprite_layers: Vec<u16>,
}

const MAX_TERRAIN_RECOVERY_CACHE_BYTES: usize = 32 * 1024 * 1024;
/// Old cached mesh and its replacement coexist until the native upload succeeds.
const MAX_TERRAIN_RECOVERY_CACHE_PEAK_BYTES: usize = 48 * 1024 * 1024;
/// Keep texture recovery copies bounded separately from terrain on 1 GiB devices.
const MAX_ASSET_RECOVERY_CACHE_BYTES: usize = 32 * 1024 * 1024;
/// Exact packed GLES2 atlas bytes, including one-pixel gutters on every sprite.
/// Upstream vanilla has about 1,300 layers at 16px: 666x648 RGBA ~= 1.65 MiB.
/// 2 MiB preserves that atlas with modest layout/count headroom without allowing
/// the raw 32 MiB ceiling to expand into a 40+ MiB packed atlas.
const MAX_GLES2_PACKED_ATLAS_BYTES: usize = 2 * 1024 * 1024;
/// Peak for the native texture set: raw/recovery/packed/GPU atlas, three
/// lightmap copies, and source + generated/cache/GPU forcefield mip storage.
/// 68 MiB leaves the 32 MiB recovery cache and 2 MiB packed-atlas ceiling
/// co-resident; the final 1 KiB is the full 16x16 RGBA lightmap.
// Keep the established atlas-budget symbol for the existing memory gates;
// this peak now includes the forcefield source, cached mip chain and GPU copy.
const MAX_GLES2_ATLAS_PEAK_BYTES: usize = 68 * 1024 * 1024 + 1024;

/// Reserve a monotonically increasing Frame v1 identity without permitting ABA wraparound.
fn next_frame_sequence(current: u64) -> Result<u64, String> {
    current.checked_add(1)
        .ok_or_else(|| "GLES2 Frame v1 sequence exhausted; refusing identity wraparound".to_owned())
}

#[derive(Clone, Copy, Debug, PartialEq)]
struct NativeFrameFog {
    color: [f32; 4],
    range: [f32; 4],
}

/// Conservative GLES2 equivalent of gfx.rs's fog-cull radius for near sections.
/// WGPU tests horizontal chunk columns; the current native backend uses a 3D
/// section-centre sphere. Bound that sphere around every cached section that
/// can be inside WGPU's horizontal radius, so this optimization never drops a
/// section WGPU would retain. `None` vertical bounds means fail closed.
fn gles2_fog_culled_section_distance(
    detail_distance: f32,
    fog: Option<&horizon_client_render::fog::FogData>,
    environment_fog: Option<[f32; 2]>,
    nether_lighting: bool,
    underwater: bool,
    sky_blocked: bool,
    skybox: bool,
    end_sky: bool,
    distant_terrain: bool,
    tiles_live: bool,
    title: bool,
    camera_y: f64,
    max_vertical_section_distance: Option<f64>,
) -> f32 {
    let fog_is_only_cover = nether_lighting
        && environment_fog.is_some()
        && !underwater
        && !sky_blocked
        && !skybox
        && !end_sky
        && !(distant_terrain || tiles_live || title);
    let Some(fog) = fog.filter(|fog| fog.color[3] >= 1.0 && fog.environmental_end > 0.0) else {
        return detail_distance;
    };
    if !fog_is_only_cover {
        return detail_distance;
    }
    let full_radius = (detail_distance / 16.0) as i32;
    let fog_radius = ((fog.environmental_end / 16.0).ceil() as i32).saturating_add(1);
    let visible_radius = full_radius.min(fog_radius);
    if visible_radius >= full_radius {
        return detail_distance;
    }
    let Some(max_vertical) = max_vertical_section_distance.filter(|value| value.is_finite()) else {
        return detail_distance;
    };
    if !camera_y.is_finite() || max_vertical < 0.0 {
        return detail_distance;
    }
    // streaming::in_view_distance permits one column of slack per axis; the
    // extra 2.2 chunks conservatively encloses all accepted column centres.
    let horizontal = (f64::from(visible_radius) + 2.2) * 16.0;
    let centre_bound = horizontal.hypot(max_vertical);
    // C++ adds the section half-diagonal (13.8564) before comparing centres.
    // A non-positive threshold disables its sphere cull, which is fail-closed.
    let native_limit = (centre_bound - 13.856_406_46).max(0.0) as f32;
    detail_distance.min(native_limit)
}

/// Resolve the vanilla fog contract before any GL state is touched. Underwater
/// is a supported vanilla state: it uses the biome water-fog colour and the
/// same fixed start/end range as Horizon, rather than being rejected as a
/// missing water-surface pass.
fn native_frame_fog(
    fog: Option<horizon_client_render::fog::FogData>,
    underwater: bool,
    environment_fog: Option<[f32; 2]>,
    water_fog: [f32; 3],
    sky_fog: [f32; 3],
    distance: f32,
) -> NativeFrameFog {
    let range = if let Some(fog) = fog {
        [fog.environmental_start, fog.environmental_end, fog.render_distance_start, fog.render_distance_end]
    } else if underwater {
        [-8.0, 96.0, -8.0, 96.0]
    } else {
        let [environmental_start, environmental_end] = environment_fog.unwrap_or([1.0e20, 2.0e20]);
        let distance_end = distance;
        let distance_start = (distance_end - distance_end.min(64.0) * 0.25).max(0.0);
        [environmental_start, environmental_end, distance_start, distance_end]
    };
    let color = if let Some(fog) = fog {
        fog.color
    } else if underwater {
        [water_fog[0], water_fog[1], water_fog[2], 1.0]
    } else {
        [sky_fog[0], sky_fog[1], sky_fog[2], 1.0]
    };
    NativeFrameFog { color, range }
}

#[cfg(test)]
mod frame_fog_tests {
    use super::{native_frame_fog, NativeFrameFog};
    use horizon_client_render::fog::FogData;

    #[test]
    fn underwater_frames_use_water_fog_without_requiring_a_water_plane() {
        assert_eq!(
            native_frame_fog(None, true, None, [0.08, 0.24, 0.36], [0.4, 0.5, 0.6], 128.0),
            NativeFrameFog { color: [0.08, 0.24, 0.36, 1.0], range: [-8.0, 96.0, -8.0, 96.0] },
        );
    }

    #[test]
    fn explicit_fog_data_takes_precedence_over_underwater_defaults() {
        let fog = FogData {
            color: [0.2, 0.3, 0.4, 0.7],
            environmental_start: 2.0,
            environmental_end: 18.0,
            render_distance_start: 4.0,
            render_distance_end: 32.0,
            sky_end: 64.0,
            cloud_end: 48.0,
        };
        assert_eq!(
            native_frame_fog(Some(fog), true, Some([1.0, 2.0]), [0.0; 3], [1.0; 3], 96.0),
            NativeFrameFog { color: fog.color, range: [2.0, 18.0, 4.0, 32.0] },
        );
    }

    #[test]
    fn dry_frames_use_environment_and_render_distance_fog() {
        assert_eq!(
            native_frame_fog(None, false, Some([3.0, 24.0]), [0.0; 3], [0.4, 0.5, 0.6], 128.0),
            NativeFrameFog { color: [0.4, 0.5, 0.6, 1.0], range: [3.0, 24.0, 112.0, 128.0] },
        );
    }
}

#[cfg(test)]
mod distant_terrain_fog_culling_tests {
    use super::gles2_fog_culled_section_distance;
    use horizon_client_render::fog::FogData;

    fn opaque_nether_fog() -> FogData {
        FogData {
            color: [0.2, 0.03, 0.03, 1.0],
            environmental_start: 10.0,
            environmental_end: 96.0,
            render_distance_start: 180.0,
            render_distance_end: 192.0,
            sky_end: 192.0,
            cloud_end: 192.0,
        }
    }

    fn distance(
        distant_terrain: bool,
        tiles_live: bool,
        underwater: bool,
        sky_blocked: bool,
        skybox: bool,
        end_sky: bool,
    ) -> f32 {
        let fog = opaque_nether_fog();
        gles2_fog_culled_section_distance(
            192.0, Some(&fog), Some([10.0, 96.0]), true, underwater,
            sky_blocked, skybox, end_sky, distant_terrain, tiles_live, false,
            64.0, Some(48.0),
        )
    }

    #[test]
    fn opaque_nether_fog_reduces_near_section_distance_conservatively() {
        let reduced = distance(false, false, false, false, false, false);
        assert!(reduced < 192.0, "fog should shorten the near-section radius: {reduced}");
        // The circumscribed 3D bound deliberately retains more than WGPU's
        // exact column radius rather than risking a vertically distant omission.
        assert!(reduced > 96.0, "native sphere bound must remain conservative: {reduced}");
    }

    #[test]
    fn distant_terrain_or_live_lod_tiles_keep_the_full_radius() {
        assert_eq!(distance(true, false, false, false, false, false), 192.0);
        assert_eq!(distance(false, true, false, false, false, false), 192.0);
    }

    #[test]
    fn non_nether_non_atmospheric_or_sky_passes_keep_the_full_radius() {
        assert_eq!(
            gles2_fog_culled_section_distance(
                192.0, Some(&opaque_nether_fog()), None, false, false,
                false, false, false, false, false, false, 64.0, Some(48.0),
            ),
            192.0,
        );
        for (underwater, sky_blocked, skybox, end_sky) in [
            (true, false, false, false),
            (false, true, false, false),
            (false, false, true, false),
            (false, false, false, true),
        ] {
            assert_eq!(distance(false, false, underwater, sky_blocked, skybox, end_sky), 192.0);
        }
    }

    #[test]
    fn translucent_or_disabled_fog_and_unknown_vertical_bounds_fail_closed() {
        let mut translucent = opaque_nether_fog();
        translucent.color[3] = 0.5;
        assert_eq!(
            gles2_fog_culled_section_distance(
                192.0, Some(&translucent), Some([10.0, 96.0]), true,
                false, false, false, false, false, false, false, 64.0, Some(48.0),
            ),
            192.0,
        );
        assert_eq!(
            gles2_fog_culled_section_distance(
                192.0, Some(&opaque_nether_fog()), Some([10.0, 96.0]), true,
                false, false, false, false, false, false, false, 64.0, None,
            ),
            192.0,
        );
    }
}

fn asset_recovery_bytes(assets: &CachedAssets) -> Option<usize> {
    assets.animated_layers.values().try_fold(
        assets.sprite_pixels.len()
            .checked_add(assets.lightmap.len())?
            .checked_add(assets.forcefield_mips.len())?,
        |total, pixels| total.checked_add(pixels.len()),
    )
}

/// Build the exact resource-pack mip chain used by gfx::PreparedTextures for
/// misc/forcefield.png. GL_GENERATE_MIPMAP is not equivalent: Horizon's mip
/// generator applies the same linear-light and transparent-pixel treatment.
fn forcefield_mip_chain(pixels: &[u8], width: u32, height: u32) -> Result<(Vec<u8>, u32), String> {
    if width == 0 || width != height || !width.is_power_of_two() {
        return Err("Forcefield mip generation requires a square power-of-two image".to_owned());
    }
    let pixel_count = (width as usize).checked_mul(height as usize)
        .ok_or_else(|| "Forcefield pixel count overflow".to_owned())?;
    let expected_bytes = pixel_count.checked_mul(4)
        .ok_or_else(|| "Forcefield byte count overflow".to_owned())?;
    if pixels.len() != expected_bytes {
        return Err("Forcefield RGBA byte count does not match its dimensions".to_owned());
    }
    let levels = width.trailing_zeros() + 1;
    let expected_mip_bytes = (0..levels).try_fold(0usize, |total, level| {
        let edge = (width >> level).max(1) as usize;
        edge.checked_mul(edge)?.checked_mul(4)?.checked_add(total)
    }).ok_or_else(|| "Forcefield mip-chain size overflow".to_owned())?;
    if expected_mip_bytes > 16 * 1024 * 1024 {
        return Err("Forcefield mip chain exceeds the 16 MiB GLES2 budget".to_owned());
    }
    let mut base_pixels = Vec::new();
    base_pixels.try_reserve_exact(pixel_count)
        .map_err(|_| "Not enough memory to decode forcefield mip input".to_owned())?;
    for rgba in pixels.chunks_exact(4) {
        base_pixels.push([rgba[0], rgba[1], rgba[2], rgba[3]]);
    }
    let has_transparent = base_pixels.iter().any(|pixel| pixel[3] == 0);
    let images = horizon_client_render::mipmap::generate(
        horizon_client_render::mipmap::Image { width, height, pixels: base_pixels },
        levels - 1,
        horizon_client_render::mipmap::Settings { has_transparent, ..Default::default() },
    );
    if images.len() != levels as usize {
        return Err("Horizon forcefield mip generator returned an unexpected level count".to_owned());
    }
    let mut total_bytes = 0usize;
    for (level, image) in images.iter().enumerate() {
        let edge = (width >> level).max(1) as usize;
        if image.width as usize != edge || image.height as usize != edge {
            return Err("Horizon forcefield mip generator returned an invalid level size".to_owned());
        }
        total_bytes = total_bytes.checked_add(edge.checked_mul(edge).and_then(|n| n.checked_mul(4))
            .ok_or_else(|| "Forcefield mip level size overflow".to_owned())?)
            .ok_or_else(|| "Forcefield mip-chain size overflow".to_owned())?;
    }
    if total_bytes != expected_mip_bytes {
        return Err("Horizon forcefield mip chain has an inconsistent total size".to_owned());
    }
    let mut chain = Vec::new();
    chain.try_reserve_exact(total_bytes)
        .map_err(|_| "Not enough memory to retain the forcefield mip chain".to_owned())?;
    for image in images {
        chain.extend(image.pixels.iter().flatten().copied());
    }
    if chain.len() != total_bytes {
        return Err("Horizon forcefield mip chain has an inconsistent byte count".to_owned());
    }
    Ok((chain, levels))
}

#[cfg(test)]
mod forcefield_mip_chain_tests {
    use super::forcefield_mip_chain;

    #[test]
    fn forcefield_chain_matches_the_vanilla_linear_light_and_alpha_generator() {
        let width = 4u32;
        let mut rgba = Vec::new();
        for index in 0..16u8 {
            rgba.extend_from_slice(&[
                index.wrapping_mul(13), index.wrapping_mul(7),
                255u8.wrapping_sub(index.wrapping_mul(9)),
                if index == 0 || index == 5 { 0 } else { 255 },
            ]);
        }
        let base: Vec<[u8; 4]> = rgba.chunks_exact(4)
            .map(|pixel| [pixel[0], pixel[1], pixel[2], pixel[3]])
            .collect();
        let expected_images = horizon_client_render::mipmap::generate(
            horizon_client_render::mipmap::Image { width, height: width, pixels: base },
            2,
            horizon_client_render::mipmap::Settings { has_transparent: true, ..Default::default() },
        );
        let expected: Vec<u8> = expected_images.into_iter()
            .flat_map(|image| image.pixels.into_iter().flatten())
            .collect();
        let (actual, levels) = forcefield_mip_chain(&rgba, width, width).unwrap();
        assert_eq!(levels, 3);
        assert_eq!(actual.len(), 84);
        assert_eq!(actual, expected);
    }

    #[test]
    fn forcefield_chain_rejects_bad_dimensions_and_pixel_lengths() {
        assert!(forcefield_mip_chain(&[0; 16], 2, 4).is_err());
        assert!(forcefield_mip_chain(&[0; 15], 2, 2).is_err());
        assert!(forcefield_mip_chain(&[0; 16], 3, 3).is_err());
    }
}

fn section_recovery_size(
    solid: usize, translucent: usize, ranges: usize, sprite_layers: usize, block_entities: usize,
) -> Option<usize> {
    solid.checked_add(translucent)?
        .checked_mul(std::mem::size_of::<super::gles2_native::HorizonTerrainVertex>())?
        .checked_add(ranges.checked_mul(std::mem::size_of::<u32>())?)?
        .checked_add(sprite_layers.checked_mul(std::mem::size_of::<u16>())?)?
        .checked_add(block_entities.checked_mul(std::mem::size_of::<([i32; 3], u32)>())?)?
        .checked_add(std::mem::size_of::<u64>())
}

fn section_recovery_bytes(section: &CachedSection) -> Option<usize> {
    // Account allocator-reserved storage, not only initialized elements.
    section_recovery_size(
        section.solid.capacity(), section.translucent.capacity(),
        section.ranges.capacity(), section.sprite_layers.capacity(),
        section.block_entities.capacity(),
    )
}

fn lod_recovery_size(solid: usize, translucent: usize, sprite_layers: usize) -> Option<usize> {
    solid.checked_add(translucent)?
        .checked_mul(std::mem::size_of::<super::gles2_native::HorizonTerrainVertex>())
        .and_then(|bytes| bytes.checked_add(sprite_layers.checked_mul(std::mem::size_of::<u16>())?))
}

fn lod_recovery_bytes(tile: &CachedLod) -> Option<usize> {
    // Vec capacity is the actual retained allocation and may exceed its length.
    lod_recovery_size(tile.solid.capacity(), tile.translucent.capacity(), tile.sprite_layers.capacity())
}

fn terrain_recovery_replacement_peak_within_budget(used_bytes: usize, new_bytes: usize) -> bool {
    used_bytes.checked_add(new_bytes)
        .map_or(false, |peak| peak <= MAX_TERRAIN_RECOVERY_CACHE_PEAK_BYTES)
}

fn next_block_entity_revision(current: u64) -> Result<u64, String> {
    current.checked_add(1)
        .ok_or_else(|| "GLES2 block-entity revision exhausted; refusing identity wraparound".to_owned())
}

fn visit_cached_block_entities<'a>(
    sections: impl Iterator<Item = &'a CachedSection>,
    visitor: &mut dyn FnMut(&[i32; 3], u32),
) {
    for section in sections {
        for (position, state) in &section.block_entities {
            visitor(position, *state);
        }
    }
}

#[cfg(test)]
mod terrain_recovery_cache_tests {
    use super::{
        lod_recovery_bytes, lod_recovery_size, section_recovery_bytes,
        section_recovery_size, terrain_recovery_replacement_peak_within_budget,
        next_block_entity_revision, visit_cached_block_entities,
        MAX_TERRAIN_RECOVERY_CACHE_PEAK_BYTES, CachedLod, CachedSection,
    };

    #[test]
    fn replacement_peak_budget_accepts_under_and_exact_but_rejects_over() {
        assert!(terrain_recovery_replacement_peak_within_budget(
            MAX_TERRAIN_RECOVERY_CACHE_PEAK_BYTES - 1, 1));
        assert!(terrain_recovery_replacement_peak_within_budget(
            MAX_TERRAIN_RECOVERY_CACHE_PEAK_BYTES, 0));
        assert!(!terrain_recovery_replacement_peak_within_budget(
            MAX_TERRAIN_RECOVERY_CACHE_PEAK_BYTES, 1));
    }

    #[test]
    fn block_entity_revision_is_monotonic_and_never_wraps() {
        assert_eq!(next_block_entity_revision(0).unwrap(), 1);
        assert_eq!(next_block_entity_revision(u64::MAX - 1).unwrap(), u64::MAX);
        assert!(next_block_entity_revision(u64::MAX).is_err());
    }

    #[test]
    fn resident_block_entity_visitor_includes_all_cached_sections_without_a_boxed_iterator() {
        let first = CachedSection {
            solid: Vec::new(), translucent: Vec::new(), ranges: Vec::new(),
            sprite_layers: Vec::new(),
            block_entities: vec![([1, 2, 3], 7), ([4, 5, 6], 8)],
            uploaded_at: std::time::Instant::now(),
        };
        let second = CachedSection {
            solid: Vec::new(), translucent: Vec::new(), ranges: Vec::new(),
            sprite_layers: Vec::new(),
            block_entities: vec![([-1, 0, 2], 9)],
            uploaded_at: std::time::Instant::now(),
        };
        let sections = [first, second];
        let mut visited = Vec::new();
        visit_cached_block_entities(sections.iter(), &mut |position, state| {
            visited.push((*position, state));
        });
        visited.sort_unstable();
        assert_eq!(visited, vec![([-1, 0, 2], 9), ([1, 2, 3], 7), ([4, 5, 6], 8)]);
    }

    #[test]
    fn section_budget_counts_reserved_capacity_not_only_length() {        let section = CachedSection {
            solid: Vec::with_capacity(17),
            translucent: Vec::with_capacity(9),
            ranges: Vec::with_capacity(5),
            sprite_layers: Vec::with_capacity(7),
            block_entities: Vec::with_capacity(2),
            uploaded_at: std::time::Instant::now(),
        };
        assert_eq!(
            section_recovery_bytes(&section),
            section_recovery_size(
                section.solid.capacity(),
                section.translucent.capacity(),
                section.ranges.capacity(),
                section.sprite_layers.capacity(),
                section.block_entities.capacity(),
            ),
        );
        assert_eq!(section.solid.len(), 0);
        assert!(section_recovery_bytes(&section).unwrap() > 0);
    }

    #[test]
    fn lod_budget_counts_reserved_capacity_not_only_length() {
        let tile = CachedLod {
            solid: Vec::with_capacity(13),
            translucent: Vec::with_capacity(7),
            sprite_layers: Vec::with_capacity(3),
        };
        assert_eq!(
            lod_recovery_bytes(&tile),
            lod_recovery_size(tile.solid.capacity(), tile.translucent.capacity(), tile.sprite_layers.capacity()),
        );
        assert_eq!(tile.solid.len(), 0);
        assert!(lod_recovery_bytes(&tile).unwrap() > 0);
    }

    #[test]
    fn terrain_recovery_size_rejects_integer_overflow() {
        assert!(section_recovery_size(usize::MAX, 1, 0, 0, 0).is_none());
        assert!(lod_recovery_size(usize::MAX, 1, 0).is_none());
        assert!(section_recovery_size(0, 0, usize::MAX, 0, 0).is_none());
        assert!(section_recovery_size(0, 0, 0, usize::MAX, 0).is_none());
        assert!(section_recovery_size(0, 0, 0, 0, usize::MAX).is_none());
    }
}

struct CachedAssets {
    sprite_pixels: Arc<[u8]>,
    /// Pack-owned terrain animations survive independently of the Game backend.
    sprite_animations: Vec<horizon_client_render::sprites::SpriteAnimation>,
    /// Exact Horizon forcefield mip chain; the GL texture is rebuilt after EGL loss.
    forcefield_mips: Arc<[u8]>,
    forcefield_width: u32,
    forcefield_height: u32,
    forcefield_levels: u32,

    layers: usize,
    sprite_size: i32,
    lightmap: Arc<[u8]>,

    lightmap_width: i32,
    lightmap_height: i32,
    uv_steps: f32,
    /// Last successfully uploaded animation pixels are replayed after EGL loss.
    animated_layers: std::collections::HashMap<u32, Arc<[u8]>>,
}

pub(crate) struct Runtime {
    renderer: super::gles2_native::Backend,
    egl: EglOwner,
    context_generation: u64,
    /// EGL generation in which the current back buffer was cleared and drawn.
    frame_context_generation: u64,
    /// Monotonic source-frame identity carried by the borrowed Frame v1 packet.
    frame_sequence: u64,
    /// Last presented player-eye inputs. Shader-pack uniforms are not implemented
    /// by this GLES2 slice; retain the exact inputs for that future supported pass.
    #[allow(dead_code)]
    player_camera: Option<super::gles2_native::FrameV1PlayerCamera>,
    window_generation: WindowGenerationClock,
    surface_attached: bool,
    initialized: bool,
    hud_ready: bool,
    /// Last successfully uploaded atlas animation state, in atlas animation order.
    hud_animation_states: Vec<(usize, usize, u32)>,
    /// Transactional terrain sprite-animation state, committed only after every GL upload.
    sprite_animation_tracker: horizon_client_render::gles2_terrain::Gles2SpriteAnimationTracker,
    /// Reused staging for changed terrain atlas layers.
    sprite_animation_updates: Vec<horizon_client_render::gles2_terrain::AnimatedSpriteUpdate>,
    cached_assets: Option<CachedAssets>,
    /// Reused CPU staging allocation for normal and additive entity batches.
    entity_scratch: Vec<super::gles2_native::Gles2EntityVertex>,
    /// Four-vertex Frame v1 field-40 outline quads; the native EBO expands them.
    glowing_scratch: Vec<super::gles2_native::Gles2EntityVertex>,
    /// Seeded vanilla lightning expanded into a camera-relative additive triangle batch.
    lightning_scratch: Vec<super::gles2_native::Gles2EntityVertex>,
    /// Frame v1 weather quads, CPU-animated before the EGL back buffer is cleared.
    weather_scratch: Vec<super::gles2_native::Gles2WeatherVertex>,
    /// Compact cached cloud geometry; no duplicate generic Vertex staging allocation.
    cloud_mesh: horizon_client_render::clouds::Gles2Mesh,
    /// EGL context generation in which the retained CPU cloud mesh was uploaded.
    cloud_vbo: horizon_client_render::clouds::CloudVboResidency,
    cloud_texture: (u32, u32, Vec<bool>),
    /// Cached camera-centered End sky mesh; only atlas UV changes rebuild it.
    end_sky_cache: Option<([f32; 4], Vec<super::gles2_native::Gles2EntityVertex>)>,
    /// CPU terrain retained for EGL recovery is capped independently of GPU memory.
    recovery_cache_bytes: usize,
    cached_sections: std::collections::HashMap<[i32; 3], CachedSection>,
    /// The exact upstream SectionOcclusionGraph, shared with the WGPU renderer implementation.
    occlusion: Option<horizon_client_render::gfx::occlusion::Occlusion>,
    /// Failed/missing graph updates fall back to drawing every resident section.
    occlusion_update_valid: bool,
    /// Reused, sorted native section keys; one identical set is used by both terrain passes.
    visible_section_keys: Vec<[i32; 3]>,
    apply_occlusion: bool,
    /// Changes whenever resident block-entity positions or states change.
    block_entity_revision: u64,
    /// Active dimension layout and exact section coverage used by far-terrain LOD.
    detail_min_y: i32,
    detail_sections: u32,
    detail_columns: std::collections::HashMap<(i32, i32), std::collections::HashSet<i32>>,
    detail_revision: u64,
    cached_lods: std::collections::HashMap<[i32; 3], CachedLod>,
    retiring_lods: std::collections::HashMap<[i32; 3], (CachedLod, Instant)>,
}

fn shader_pack_inputs_unsupported(pack: &horizon_client_render::frame::PackInputs) -> bool {
    pack.biome != 0 || pack.biome_known
}

fn entity_passes_unsupported(entity_span_count: usize, shadow_only_count: usize) -> bool {
    entity_span_count != 0 || shadow_only_count != 0
}

impl Runtime {
    pub(crate) fn new(window: &Window) -> Result<Self, String> {
        let egl = EglOwner::new(window)?;
        egl.make_current()?;
        let renderer = super::gles2_native::Backend::new()?;
        let context_generation = egl.generation()?;
        Ok(Self {
            renderer, egl, context_generation, frame_context_generation: 0,
            frame_sequence: 0,
            player_camera: None,
            window_generation: WindowGenerationClock::default(),
            surface_attached: true, initialized: false, hud_ready: false,
            hud_animation_states: Vec::new(),
            sprite_animation_tracker: horizon_client_render::gles2_terrain::Gles2SpriteAnimationTracker::default(),
            sprite_animation_updates: Vec::new(),
            cached_assets: None, entity_scratch: Vec::new(), glowing_scratch: Vec::new(), lightning_scratch: Vec::new(), weather_scratch: Vec::new(),
            cloud_mesh: horizon_client_render::clouds::Gles2Mesh::default(),
            cloud_vbo: horizon_client_render::clouds::CloudVboResidency::default(),
            cloud_texture: (0, 0, Vec::new()),
            end_sky_cache: None,
            recovery_cache_bytes: 0,
            cached_sections: std::collections::HashMap::new(),
            occlusion: None, occlusion_update_valid: false,
            visible_section_keys: Vec::new(), apply_occlusion: false,
            block_entity_revision: 0,
            detail_min_y: 0, detail_sections: 0,
            detail_columns: std::collections::HashMap::new(), detail_revision: 0,
            cached_lods: std::collections::HashMap::new(),
            retiring_lods: std::collections::HashMap::new(),
        })
    }

    pub(crate) fn window_generation(&self) -> WindowGeneration {
        self.window_generation.active()
    }

    /// Revision captured by asynchronous far-mesh jobs; reject results from an older layout.
    pub(crate) fn detail_revision(&self) -> u64 {
        self.detail_revision
    }

    /// Rebuild exact vertical section coverage when the active dimension changes.
    pub(crate) fn set_world_layout(
        &mut self, generation: WindowGeneration, min_y: i32, sections: u32,
    ) -> Result<(), String> {
        self.ensure_window_generation(generation)?;
        self.ensure_surface_attached()?;
        if sections == 0 || sections > 1024
            || i64::from(min_y) + i64::from(sections) > i64::from(i32::MAX) + 1
        {
            return Err("Invalid GLES2 world section layout (expected 1..=1024 sections)".to_owned());
        }
        let mut next = std::collections::HashMap::<(i32, i32), std::collections::HashSet<i32>>::new();
        for key in self.cached_sections.keys() {
            // SectionKey.y is the dimension-relative section index shared
            // with Horizon's WGPU SectionMap and Occlusion graph.
            let y = i64::from(key[1]);
            if (0..i64::from(sections)).contains(&y) {
                next.entry((key[0], key[2])).or_default().insert(key[1]);
            }
        }
        let layout_changed = self.detail_min_y != min_y || self.detail_sections != sections;
        let old_complete = self.complete_detail_columns();
        let next_complete = Self::complete_detail_columns_for(&next, sections);
        // A dimension/layout transition invalidates far-tile coverage even if
        // the same x/z columns happen to be complete in both vertical ranges.
        let coverage_changed = layout_changed || old_complete != next_complete;
        let next_revision = if coverage_changed {
            self.detail_revision.checked_add(1)
                .ok_or_else(|| "GLES2 LOD detail revision exhausted".to_owned())?
        } else {
            self.detail_revision
        };
        if coverage_changed {
            let retained_section_bytes = self.cached_sections.values()
                .try_fold(0usize, |total, section| {
                    total.checked_add(section_recovery_bytes(section)
                        .ok_or_else(|| "Horizon section recovery-cache size overflow".to_owned())?)
                        .ok_or_else(|| "Horizon recovery-cache accounting overflow".to_owned())
                })?;
            if self.initialized {
                // Ensure the current context before clearing the old GPU LODs.
                // Context recovery replays the CPU caches; clearing them below
                // then leaves only near-section geometry for the new layout.
                self.ensure_context_current()?;
                self.renderer.clear_lods()?;
            }
            self.cached_lods.clear();
            self.retiring_lods.clear();
            self.recovery_cache_bytes = retained_section_bytes;
        }
        self.detail_min_y = min_y;
        self.detail_sections = sections;
        self.detail_columns = next;
        self.detail_revision = next_revision;
        if layout_changed || self.occlusion.is_none() {
            let mut occlusion = horizon_client_render::gfx::occlusion::Occlusion::new(
                min_y, sections as i32,
            );
            for (key, section) in &self.cached_sections {
                occlusion.set((key[0], key[1], key[2]), section.visibility);
            }
            self.occlusion = Some(occlusion);
            self.occlusion_update_valid = false;
        }
        Ok(())
    }

    /// Schedule the same asynchronous vanilla cave-occlusion search as WGPU.
    pub(crate) fn update_occlusion(
        &mut self, generation: WindowGeneration, camera: [f64; 3], distance: f32,
    ) -> Result<(), String> {
        self.ensure_window_generation(generation)?;
        if !camera.iter().all(|value| value.is_finite()) || !distance.is_finite() || distance < 0.0 {
            self.occlusion_update_valid = false;
            return Err("Horizon cave-occlusion camera/distance is not finite and non-negative".to_owned());
        }
        let Some(occlusion) = self.occlusion.as_mut() else {
            self.occlusion_update_valid = false;
            return Ok(());
        };
        occlusion.update(glam::DVec3::from_array(camera), (distance / 16.0) as i32 + 2);
        self.occlusion_update_valid = true;
        Ok(())
    }

    /// Build one stable, sorted visible-section set before the framebuffer is cleared.
    fn prepare_visible_sections(&mut self, cave_culling: bool) -> Result<(), String> {
        self.visible_section_keys.clear();
        self.apply_occlusion = cave_culling && self.occlusion_update_valid && self.occlusion.is_some();
        if !self.apply_occlusion {
            return Ok(());
        }
        let required = self.cached_sections.len();
        if self.visible_section_keys.capacity() < required {
            self.visible_section_keys.try_reserve_exact(required - self.visible_section_keys.len())
                .map_err(|_| "Not enough memory to reserve cave-occlusion visible-section keys before frame clear".to_owned())?;
        }
        let Some(occlusion) = self.occlusion.as_ref() else {
            self.apply_occlusion = false;
            return Ok(());
        };
        for key in self.cached_sections.keys() {
            if occlusion.contains((key[0], key[1], key[2])) {
                self.visible_section_keys.push(*key);
            }
        }
        self.visible_section_keys.sort_unstable();
        Ok(())
    }

    fn complete_detail_columns_for(
        columns: &std::collections::HashMap<(i32, i32), std::collections::HashSet<i32>>,
        sections: u32,
    ) -> Vec<(i32, i32)> {
        let mut complete: Vec<_> = columns.iter()
            .filter_map(|(&(x, z), ys)| {
                (ys.len() == sections as usize
                    && (0..sections).all(|offset| {
                        ys.contains(&(offset as i32))
                    }))
                    .then_some((x, z))
            })
            .collect();
        complete.sort_unstable();
        complete
    }

    pub(crate) fn complete_detail_columns(&self) -> Vec<(i32, i32)> {
        Self::complete_detail_columns_for(&self.detail_columns, self.detail_sections)
    }

    fn validate_detail_section_upload(&self, key: [i32; 3]) -> Result<(), String> {
        if self.detail_sections == 0 { return Ok(()); }
        let offset = i64::from(key[1]);
        if !(0..i64::from(self.detail_sections)).contains(&offset) {
            return Err("GLES2 section key is outside the active world layout".to_owned());
        }
        let column = (key[0], key[2]);
        let old_len = self.detail_columns.get(&column).map_or(0, |ys| ys.len());
        let had_section = self.detail_columns.get(&column).is_some_and(|ys| ys.contains(&key[1]));
        if !had_section && old_len.checked_add(1) == Some(self.detail_sections as usize)
            && self.detail_revision == u64::MAX
        {
            return Err("GLES2 LOD detail revision exhausted".to_owned());
        }
        Ok(())
    }

    fn set_detail_section(&mut self, key: [i32; 3], meshed: bool) -> Result<(), String> {
        if self.detail_sections == 0 { return Ok(()); }
        let offset = i64::from(key[1]);
        if !(0..i64::from(self.detail_sections)).contains(&offset) {
            return Err("GLES2 section key is outside the active world layout".to_owned());
        }
        let column = (key[0], key[2]);
        let old_len = self.detail_columns.get(&column).map_or(0, |ys| ys.len());
        let had_section = self.detail_columns.get(&column).is_some_and(|ys| ys.contains(&key[1]));
        let was_complete = old_len == self.detail_sections as usize;
        let next_len = match (meshed, had_section) {
            (true, false) => old_len.checked_add(1)
                .ok_or_else(|| "GLES2 detail section count overflow".to_owned())?,
            (false, true) => old_len.checked_sub(1)
                .ok_or_else(|| "GLES2 detail section count underflow".to_owned())?,
            _ => old_len,
        };
        let is_complete = next_len == self.detail_sections as usize;
        let next_revision = if was_complete != is_complete {
            self.detail_revision.checked_add(1)
                .ok_or_else(|| "GLES2 LOD detail revision exhausted".to_owned())?
        } else { self.detail_revision };
        let empty = {
            let ys = self.detail_columns.entry(column).or_default();
            if meshed { ys.insert(key[1]); } else { ys.remove(&key[1]); }
            ys.is_empty()
        };
        if empty { self.detail_columns.remove(&column); }
        self.detail_revision = next_revision;
        Ok(())
    }

    fn ensure_window_generation(&self, expected: WindowGeneration) -> Result<(), String> {
        if self.window_generation.accepts(expected) {
            Ok(())
        } else {
            Err(format!(
                "Stale GLES2 window work: expected generation {}, active generation {}",
                expected.get(),
                self.window_generation.active().get(),
            ))
        }
    }

    fn advance_window_generation(&mut self) -> Result<WindowGeneration, String> {
        let next_value = self.window_generation.active().get()
            .checked_add(1)
            .ok_or_else(|| "GLES2 window generation counter exhausted".to_owned())?;
        let next = WindowGeneration::new(next_value)
            .ok_or_else(|| "GLES2 window generation cannot be zero".to_owned())?;
        if !self.window_generation.advance(next) {
            return Err("GLES2 window generation failed to advance monotonically".to_owned());
        }
        Ok(next)
    }

    fn ensure_surface_attached(&self) -> Result<(), String> {
        if !self.surface_attached {
            return Err("EGL window surface is detached; resume it before rendering or uploading".to_owned());
        }
        Ok(())
    }

    /// Rebuild every GLES object if EGL reports that the driver lost its context
    /// while the native window remained attached.
    fn ensure_context_current(&mut self) -> Result<(), String> {
        let generation = self.egl.make_current()?;
        if generation == self.context_generation {
            return Ok(());
        }
        self.renderer.abandon();
        self.renderer = super::gles2_native::Backend::new()?;
        self.initialized = false;
        self.hud_ready = false;
        self.hud_animation_states.clear();
        // The CPU mesh and source bitmap survive EGL loss. Only the GL VBOs
        // were abandoned, so force their upload in the newly current context.
        self.cloud_vbo.abandon_context();
        if let Some(assets) = self.cached_assets.as_ref() {
            let restore = (|| -> Result<(), String> {
                self.renderer.initialize(
                    self.window_generation.active(), &assets.sprite_pixels, assets.layers, assets.sprite_size,
                    &assets.lightmap, assets.lightmap_width, assets.lightmap_height, assets.uv_steps,
                )?;
                self.renderer.initialize_border(
                    &assets.forcefield_mips, assets.forcefield_width, assets.forcefield_height,
                    assets.forcefield_levels,
                )?;
                for (layer, pixels) in &assets.animated_layers {
                    self.renderer.update_atlas_layer(*layer, pixels)?;
                }
                for (key, section) in &self.cached_sections {
                    self.renderer.upload_section(*key, &section.solid, &section.translucent, &section.ranges)?;
                }
                for (key, tile) in &self.cached_lods {
                    self.renderer.upload_lod(*key, &tile.solid, &tile.translucent)?;
                }
                for (key, (tile, _)) in &self.retiring_lods {
                    self.renderer.upload_lod(*key, &tile.solid, &tile.translucent)?;
                    self.renderer.remove_lod(*key)?;
                }
                Ok(())
            })();
            if let Err(error) = restore {
                self.renderer.abandon();
                self.renderer = super::gles2_native::Backend::new()
                    .map_err(|reset| format!("{error}; additionally failed to reset GLES2 backend: {reset}"))?;
                return Err(error);
            }
            self.initialized = true;
        }
        // Commit the new generation only after every cached GPU resource has
        // been restored. On failure, the next frame must retry recovery.
        self.context_generation = generation;
        let restored_at = Instant::now();
        for (_, retired_at) in self.retiring_lods.values_mut() {
            *retired_at = restored_at;
        }
        Ok(())
    }

    pub(crate) fn initialize(
        &mut self, generation: WindowGeneration, sprite_pixels: &[u8], layers: usize, sprite_size: i32,
        sprite_animations: &[horizon_client_render::sprites::SpriteAnimation],
        forcefield_pixels: &[u8], forcefield_width: u32, forcefield_height: u32,
        lightmap: &[u8], lightmap_width: i32, lightmap_height: i32, uv_steps: f32,
    ) -> Result<(), String> {
        self.ensure_window_generation(generation)?;
        self.ensure_surface_attached()?;
        if layers == 0 || sprite_size <= 0
            || !uv_steps.is_finite() || uv_steps <= 0.0
        {
            return Err("GLES2 atlas requires positive dimensions and finite positive UV steps".to_owned());
        }
        let expected_sprite_bytes = layers
            .checked_mul(sprite_size as usize)
            .and_then(|edge| edge.checked_mul(sprite_size as usize))
            .and_then(|pixels| pixels.checked_mul(4))
            .ok_or_else(|| "GLES2 sprite atlas dimensions overflow".to_owned())?;
        let expected_lightmap_bytes = (lightmap_width as usize)
            .checked_mul(lightmap_height as usize)
            .and_then(|pixels| pixels.checked_mul(4))
            .ok_or_else(|| "GLES2 lightmap dimensions overflow".to_owned())?;
        if sprite_pixels.len() != expected_sprite_bytes
            || lightmap_width != 16 || lightmap_height != 16
            || lightmap.len() != expected_lightmap_bytes
        {
            return Err("GLES2 atlas dimensions must match its pixels and the lightmap must be exactly 16×16 RGBA".to_owned());
        }
        let forcefield_bytes = (forcefield_width as usize).checked_mul(forcefield_height as usize)
            .and_then(|pixels| pixels.checked_mul(4))
            .ok_or_else(|| "Forcefield texture dimensions overflow".to_owned())?;
        if forcefield_width == 0 || forcefield_width != forcefield_height
            || !forcefield_width.is_power_of_two() || forcefield_pixels.len() != forcefield_bytes
            || forcefield_bytes > 16 * 1024 * 1024 {
            return Err("PackResources.forcefield must be a square power-of-two RGBA texture within 16 MiB".to_owned());
        }
        let mut seen_animation_layers = std::collections::HashSet::new();
        seen_animation_layers.try_reserve(sprite_animations.len())
            .map_err(|_| "Not enough memory to validate GLES2 sprite-animation layers".to_owned())?;
        for animation in sprite_animations {
            if animation.layer as usize >= layers {
                return Err(format!("GLES2 sprite animation layer {} is outside the {}-layer atlas", animation.layer, layers));
            }
            if !seen_animation_layers.insert(animation.layer) {
                return Err(format!("GLES2 sprite animation layer {} is duplicated", animation.layer));
            }
            if animation.frame_count() == 0 {
                return Err(format!("GLES2 sprite animation layer {} has no frames", animation.layer));
            }
        }
        // This backend has no transactional PackResources atlas-replacement
        // path. Refuse a second generation rather than overlap old and new
        // raw/packed/GPU atlas allocations on a 1 GiB device.
        if self.initialized || self.cached_assets.is_some() {
            // A resource-pack/layout replacement invalidates acknowledged blend
            // identities even though this backend still rejects the replacement
            // itself until it has a bounded transactional atlas-swap path.
            self.sprite_animation_tracker.reset();
            self.sprite_animation_updates.clear();
            return Err("GLES2 atlas replacement is unsupported; refusing overlapping PackResources generations".to_owned());
        }
        self.ensure_context_current()?;
        let packed_atlas_bytes = self.renderer.preflight_atlas(
            sprite_pixels.len(), layers, sprite_size,
        )?;
        if packed_atlas_bytes > MAX_GLES2_PACKED_ATLAS_BYTES {
            return Err(format!(
                "Packed GLES2 atlas requires {} MiB; limit is {} MiB",
                packed_atlas_bytes / (1024 * 1024),
                MAX_GLES2_PACKED_ATLAS_BYTES / (1024 * 1024),
            ));
        }
        let (forcefield_mips, forcefield_levels) = forcefield_mip_chain(
            forcefield_pixels, forcefield_width, forcefield_height,
        )?;
        let initial_asset_bytes = sprite_pixels.len().checked_add(lightmap.len())
            .and_then(|bytes| bytes.checked_add(forcefield_mips.len()))
            .ok_or_else(|| "GLES2 asset recovery-cache size overflow".to_owned())?;
        if initial_asset_bytes > MAX_ASSET_RECOVERY_CACHE_BYTES {
            return Err(format!(
                "GLES2 texture recovery cache requires {} MiB; limit is {} MiB",
                initial_asset_bytes / (1024 * 1024),
                MAX_ASSET_RECOVERY_CACHE_BYTES / (1024 * 1024),
            ));
        }
        let peak_atlas_bytes = sprite_pixels.len().checked_mul(2)
            .and_then(|raw_copies| packed_atlas_bytes.checked_mul(2)
                .and_then(|packed_copies| raw_copies.checked_add(packed_copies)))
            .and_then(|atlas_bytes| lightmap.len().checked_mul(3)
                .and_then(|lightmap_copies| atlas_bytes.checked_add(lightmap_copies)))
            .and_then(|atlas_bytes| forcefield_pixels.len()
                .checked_add(forcefield_mips.len().checked_mul(3)?)
                .and_then(|forcefield_peak| atlas_bytes.checked_add(forcefield_peak)))
            .ok_or_else(|| "GLES2 raw + packed CPU/GPU atlas peak size overflow".to_owned())?;
        if peak_atlas_bytes > MAX_GLES2_ATLAS_PEAK_BYTES {
            return Err(format!(
                "GLES2 texture materialization peak requires {} MiB; 1 GiB profile limit is {} MiB",
                peak_atlas_bytes / (1024 * 1024),
                MAX_GLES2_ATLAS_PEAK_BYTES / (1024 * 1024),
            ));
        }
        let mut cached_sprites = Vec::new();
        cached_sprites.try_reserve_exact(sprite_pixels.len())
            .map_err(|_| "Not enough memory to retain GLES2 atlas for context recovery".to_owned())?;
        cached_sprites.extend_from_slice(sprite_pixels);
        let mut cached_lightmap = Vec::new();
        cached_lightmap.try_reserve_exact(lightmap.len())
            .map_err(|_| "Not enough memory to retain GLES2 lightmap for context recovery".to_owned())?;
        cached_lightmap.extend_from_slice(lightmap);
        let mut cached_animations = Vec::new();
        cached_animations.try_reserve_exact(sprite_animations.len())
            .map_err(|_| "Not enough memory to retain GLES2 sprite animations".to_owned())?;
        cached_animations.extend_from_slice(sprite_animations);
        let mut cached_forcefield_mips = Vec::new();
        cached_forcefield_mips.try_reserve_exact(forcefield_mips.len())
            .map_err(|_| "Not enough memory to retain the forcefield mip chain for EGL recovery".to_owned())?;
        cached_forcefield_mips.extend_from_slice(&forcefield_mips);
        let cached_assets = CachedAssets {
            sprite_pixels: Arc::from(cached_sprites),
            sprite_animations: cached_animations,
            forcefield_mips: Arc::from(cached_forcefield_mips),
            forcefield_width, forcefield_height, forcefield_levels,
            layers, sprite_size,
            lightmap: Arc::from(cached_lightmap), lightmap_width, lightmap_height, uv_steps,
            animated_layers: std::collections::HashMap::new(),
        };
        self.cloud_mesh = horizon_client_render::clouds::Gles2Mesh::default();
        self.cloud_vbo.abandon_context();
        self.cloud_texture = (0, 0, Vec::new());
        self.renderer.initialize(generation, sprite_pixels, layers, sprite_size,
            lightmap, lightmap_width, lightmap_height, uv_steps)?;
        if let Err(error) = self.renderer.initialize_border(
            &forcefield_mips, forcefield_width, forcefield_height, forcefield_levels,
        ) {
            self.renderer.abandon();
            self.renderer = super::gles2_native::Backend::new()
                .map_err(|reset| format!("{error}; additionally failed to reset GLES2 backend: {reset}"))?;
            return Err(error);
        }
        self.cached_assets = Some(cached_assets);
        // A successful atlas installation is a new resource-pack/layout identity.
        // Reset only the animation clock; animated pixel recovery data remains cached.
        self.sprite_animation_tracker.reset();
        self.initialized = true;
        Ok(())
    }

    /// Release only the native window surface; retain the context and GPU objects when possible.
    pub(crate) fn suspend(&mut self, generation: WindowGeneration) -> Result<(), String> {
        self.ensure_window_generation(generation)?;
        if !self.surface_attached {
            return Ok(());
        }
        self.egl.suspend()?;
        self.surface_attached = false;
        // A recreated Android window has an undefined back buffer even when
        // the EGL context itself survives suspension.
        self.frame_context_generation = 0;
        self.hud_ready = false;
        Ok(())
    }

    /// Reattach to the resumed Android window. If EGL had to recreate its context,
    /// replace the invalid GL backend and require the caller to upload assets again.
    pub(crate) fn resume(&mut self, generation: WindowGeneration, window: &Window) -> Result<bool, String> {
        self.ensure_window_generation(generation)?;
        if self.surface_attached {
            return Err(
                "GLES2 Runtime cannot resume onto a replacement window while the previous EGL surface remains attached; a successful suspend is required first".to_owned(),
            );
        }
        let generation = self.egl.resume(window)?;
        self.advance_window_generation()?;
        self.surface_attached = true;
        let context_changed = generation != self.context_generation;
        if context_changed {
            self.renderer.abandon();
            self.renderer = super::gles2_native::Backend::new()?;
            // Do not commit context_generation yet. If cached GPU restoration
            // fails, the next frame must still detect the generation mismatch
            // and retry recovery instead of remaining permanently uninitialized.
            self.initialized = false;
            self.hud_ready = false;
            self.hud_animation_states.clear();
            // The EGL context owns the cloud VBO. Keep the CPU mesh and source
            // bitmap, but require its upload in the new context generation.
            self.cloud_vbo.abandon_context();
        }
        if self.initialized {
            return Ok(context_changed);
        }
        if let Some(assets) = self.cached_assets.as_ref() {
            let restore = (|| -> Result<(), String> {
                self.renderer.initialize(
                    self.window_generation.active(), &assets.sprite_pixels, assets.layers, assets.sprite_size,
                    &assets.lightmap, assets.lightmap_width, assets.lightmap_height, assets.uv_steps,
                )?;
                self.renderer.initialize_border(
                    &assets.forcefield_mips, assets.forcefield_width, assets.forcefield_height,
                    assets.forcefield_levels,
                )?;
                for (layer, pixels) in &assets.animated_layers {
                    self.renderer.update_atlas_layer(*layer, pixels)?;
                }
                for (key, section) in &self.cached_sections {
                    self.renderer.upload_section(
                        *key, &section.solid, &section.translucent, &section.ranges,
                    )?;
                }
                for (key, tile) in &self.cached_lods {
                    self.renderer.upload_lod(*key, &tile.solid, &tile.translucent)?;
                }
                for (key, (tile, _)) in &self.retiring_lods {
                    self.renderer.upload_lod(*key, &tile.solid, &tile.translucent)?;
                    self.renderer.remove_lod(*key)?;
                }
                Ok(())
            })();
            if let Err(error) = restore {
                self.renderer = super::gles2_native::Backend::new()
                    .map_err(|reset| format!("{error}; additionally failed to reset GLES2 backend: {reset}"))?;
                return Err(error);
            }
            self.initialized = true;
        }
        if context_changed {
            // Commit only after all cached assets, sections and LODs have
            // restored successfully. With no cached assets, the empty context
            // is still a valid committed state.
            self.context_generation = generation;
            let restored_at = Instant::now();
            for (_, retired_at) in self.retiring_lods.values_mut() {
                *retired_at = restored_at;
            }
        }
        Ok(context_changed)
    }

    pub(crate) fn is_initialized(&self) -> bool {
        self.initialized
    }

    /// Animated atlas layers referenced by resident sections, active far tiles,
    /// or LOD tiles retained during their leave/fade transition.
    pub(crate) fn active_animated_layers(&self) -> Vec<u32> {
        let mut layers = Vec::new();
        for section in self.cached_sections.values() {
            layers.extend(section.sprite_layers.iter().map(|&layer| u32::from(layer)));
        }
        for tile in self.cached_lods.values() {
            layers.extend(tile.sprite_layers.iter().map(|&layer| u32::from(layer)));
        }
        for (tile, _) in self.retiring_lods.values() {
            layers.extend(tile.sprite_layers.iter().map(|&layer| u32::from(layer)));
        }
        layers.sort_unstable();
        layers.dedup();
        layers
    }

    /// Block entities whose owning section has crossed vanilla's 0.3 fade-in
    /// visibility threshold. The iterator borrows retained CPU metadata.
    pub(crate) fn visible_block_entities(
        &self,
        fade_seconds: f32,
    ) -> Box<dyn Iterator<Item = &([i32; 3], u32)> + '_> {
        let fade_ms = (f64::from(fade_seconds) * 1000.0).floor().max(0.0) as u64;
        let now = std::time::Instant::now();
        Box::new(
            self.cached_sections
                .values()
                .filter(move |section| {
                    let elapsed_ms = now
                        .saturating_duration_since(section.uploaded_at)
                        .as_millis() as u64;
                    let visibility = if elapsed_ms >= fade_ms {
                        1.0
                    } else {
                        elapsed_ms as f32 / fade_ms as f32
                    };
                    visibility >= 0.3
                })
                .flat_map(|section| section.block_entities.iter()),
        )
    }

    /// Revision of all resident block-entity metadata, independent of fade visibility.
    pub(crate) fn block_entity_revision(&self) -> u64 {
        self.block_entity_revision
    }

    /// Visit every cached block entity without allocating an iterator or Vec.
    pub(crate) fn visit_block_entities(
        &self,
        visitor: &mut dyn FnMut(&[i32; 3], u32),
    ) {
        visit_cached_block_entities(self.cached_sections.values(), visitor);
    }

    /// Reject oversized meshes before allocating duplicate CPU staging buffers.
    fn check_section_cache_budget(
        &self, key: [i32; 3], solid: usize, translucent: usize, ranges: usize,
        sprite_layers: usize, block_entities: usize,
    ) -> Result<(), String> {
        let replacement = section_recovery_size(solid, translucent, ranges, sprite_layers, block_entities)
            .ok_or_else(|| "Horizon section recovery-cache size overflow".to_owned())?;
        let previous = match self.cached_sections.get(&key) {
            Some(section) => section_recovery_bytes(section)
                .ok_or_else(|| "Existing Horizon section recovery-cache size overflow".to_owned())?,
            None => 0,
        };
        let next = self.recovery_cache_bytes.checked_sub(previous)
            .and_then(|used| used.checked_add(replacement))
            .ok_or_else(|| "Horizon section recovery-cache accounting overflow".to_owned())?;
        if !terrain_recovery_replacement_peak_within_budget(self.recovery_cache_bytes, replacement) {
            return Err(format!(
                "Horizon section replacement peak exceeds the 48 MiB old+new recovery-cache budget: {} MiB used, {} MiB new",
                self.recovery_cache_bytes / (1024 * 1024), replacement / (1024 * 1024),
            ));
        }
        if next > MAX_TERRAIN_RECOVERY_CACHE_BYTES {
            return Err(format!(
                "Horizon terrain recovery cache budget exceeded before staging: {} MiB used, {} MiB limit",
                next / (1024 * 1024),
                MAX_TERRAIN_RECOVERY_CACHE_BYTES / (1024 * 1024),
            ));
        }
        Ok(())
    }

    fn check_lod_cache_budget(
        &self, key: [i32; 3], solid: usize, translucent: usize, sprite_layers: usize,
    ) -> Result<(), String> {
        let replacement = lod_recovery_size(solid, translucent, sprite_layers)
            .ok_or_else(|| "Horizon LOD recovery-cache size overflow".to_owned())?;
        let cached = match self.cached_lods.get(&key) {
            Some(tile) => lod_recovery_bytes(tile)
                .ok_or_else(|| "Existing Horizon LOD recovery-cache size overflow".to_owned())?,
            None => 0,
        };
        let retiring = match self.retiring_lods.get(&key) {
            Some((tile, _)) => lod_recovery_bytes(tile)
                .ok_or_else(|| "Retiring Horizon LOD recovery-cache size overflow".to_owned())?,
            None => 0,
        };
        let previous = cached.checked_add(retiring)
            .ok_or_else(|| "Existing Horizon LOD recovery-cache accounting overflow".to_owned())?;
        let next = self.recovery_cache_bytes.checked_sub(previous)
            .and_then(|used| used.checked_add(replacement))
            .ok_or_else(|| "Horizon LOD recovery-cache accounting overflow".to_owned())?;
        if !terrain_recovery_replacement_peak_within_budget(self.recovery_cache_bytes, replacement) {
            return Err(format!(
                "Horizon LOD replacement peak exceeds the 48 MiB old+new recovery-cache budget: {} MiB used, {} MiB new",
                self.recovery_cache_bytes / (1024 * 1024), replacement / (1024 * 1024),
            ));
        }
        if next > MAX_TERRAIN_RECOVERY_CACHE_BYTES {
            return Err(format!(
                "Horizon terrain recovery cache budget exceeded before staging: {} MiB used, {} MiB limit",
                next / (1024 * 1024),
                MAX_TERRAIN_RECOVERY_CACHE_BYTES / (1024 * 1024),
            ));
        }
        Ok(())
    }

    pub(crate) fn begin_frame(&mut self, generation: WindowGeneration, clear: [f32; 4]) -> Result<[u32; 2], String> {
        self.ensure_window_generation(generation)?;
        self.ensure_surface_attached()?;
        // Retry a previously failed resume restoration before rejecting the
        // frame as uninitialized. context_generation remains old until restore
        // succeeds, so ensure_context_current() can safely retry here.
        self.ensure_context_current()?;
        if !self.initialized {
            return Err("GLES2 assets must be initialized before presenting a frame".to_owned());
        }
        // A new frame invalidates any prior HUD-ready token. Only a successful
        // draw_hud() after this clear may make the current back buffer presentable.
        self.hud_ready = false;
        self.frame_context_generation = self.context_generation;
        self.egl.begin_frame(clear)?;
        self.egl.resize()
    }

    pub(crate) fn upload_horizon_section(
        &mut self, generation: WindowGeneration, key: [i32; 3],
        mesh: &horizon_client::mesher::SectionMesh,
        eye_in_section: [f32; 3],
    ) -> Result<(), String> {
        self.ensure_window_generation(generation)?;
        self.ensure_surface_attached()?;
        // The packed range builder reserves two header words plus
        // `sides.quads() * 2` range words. Budget the full allocation before
        // asking it to reserve the range Vec.
        let range_capacity = (mesh.sides.quads() as usize).checked_mul(2)
            .and_then(|count| count.checked_add(2))
            .ok_or_else(|| "Horizon section visible-range capacity overflow".to_owned())?;
        self.check_section_cache_budget(
            key, mesh.solid.len(), mesh.translucent.len(), range_capacity,
            mesh.sprite_layers.len(), mesh.block_entities.len(),
        )?;
        let ranges = super::gles2_native::visible_solid_ranges(&mesh.sides, eye_in_section)?;
        let solid = super::gles2_native::copy_section_vertices(&mesh.solid)?;
        let translucent = super::gles2_native::copy_section_vertices(&mesh.translucent)?;
        let mut sprite_layers = Vec::new();
        sprite_layers.try_reserve_exact(mesh.sprite_layers.len())
            .map_err(|_| "Not enough memory to retain section sprite-layer metadata".to_owned())?;
        sprite_layers.extend_from_slice(&mesh.sprite_layers);
        let mut block_entities = Vec::new();
        block_entities.try_reserve_exact(mesh.block_entities.len())
            .map_err(|_| "Not enough memory to retain section block-entity metadata".to_owned())?;
        block_entities.extend_from_slice(&mesh.block_entities);
        self.upload_section(
            generation, key, solid, translucent, ranges, sprite_layers, block_entities,
            mesh.visibility,
        )
    }

    /// Upload owned CPU staging buffers and retain those same allocations for
    /// context recovery. Passing slices and cloning here doubled resident
    /// terrain memory on the 1 GiB Android target.
    pub(crate) fn upload_section(
        &mut self, generation: WindowGeneration, key: [i32; 3],
        solid: Vec<super::gles2_native::HorizonTerrainVertex>,
        translucent: Vec<super::gles2_native::HorizonTerrainVertex>,
        ranges: Vec<u32>,
        sprite_layers: Vec<u16>,
        block_entities: Vec<([i32; 3], u32)>,
        visibility: u64,
    ) -> Result<(), String> {
        self.ensure_window_generation(generation)?;
        self.ensure_surface_attached()?;
        if !self.initialized { return Err("GLES2 assets must be reinitialized after EGL context loss".to_owned()); }
        let replacement = CachedSection {
            solid, translucent, ranges, sprite_layers, block_entities, visibility,
            uploaded_at: std::time::Instant::now(),
        };
        let next_block_entity_revision = next_block_entity_revision(self.block_entity_revision)?;
        let replacement_bytes = section_recovery_bytes(&replacement)
            .ok_or_else(|| "Horizon section recovery-cache size overflow".to_owned())?;
        let previous_bytes = match self.cached_sections.get(&key) {
            Some(section) => section_recovery_bytes(section)
                .ok_or_else(|| "Existing Horizon section recovery-cache size overflow".to_owned())?,
            None => 0,
        };
        let next_bytes = self.recovery_cache_bytes.checked_sub(previous_bytes)
            .and_then(|used| used.checked_add(replacement_bytes))
            .ok_or_else(|| "Horizon section recovery-cache accounting overflow".to_owned())?;
        if !terrain_recovery_replacement_peak_within_budget(self.recovery_cache_bytes, replacement_bytes) {
            return Err(format!(
                "Horizon section replacement peak exceeds the 48 MiB old+new recovery-cache budget: {} MiB used, {} MiB new",
                self.recovery_cache_bytes / (1024 * 1024), replacement_bytes / (1024 * 1024),
            ));
        }
        if next_bytes > MAX_TERRAIN_RECOVERY_CACHE_BYTES {
            return Err(format!(
                "Horizon terrain recovery cache budget exceeded: {} MiB used, {} MiB limit",
                next_bytes / (1024 * 1024),
                MAX_TERRAIN_RECOVERY_CACHE_BYTES / (1024 * 1024),
            ));
        }
        self.validate_detail_section_upload(key)?;
        self.ensure_context_current()?;
        self.renderer.upload_section(key, &replacement.solid, &replacement.translucent, &replacement.ranges)?;
        self.set_detail_section(key, true)?;
        if let Some(occlusion) = self.occlusion.as_mut() {
            occlusion.set((key[0], key[1], key[2]), replacement.visibility);
        }
        self.cached_sections.insert(key, replacement);
        self.recovery_cache_bytes = next_bytes;
        self.block_entity_revision = next_block_entity_revision;
        Ok(())
    }

    /// Convert a finished Horizon far-tile mesh and stage it on the EGL owner thread.
    pub(crate) fn upload_lod_mesh(
        &mut self, generation: WindowGeneration, expected_detail_revision: u64,
        key: [i32; 3], mesh: &horizon_client::mesher::SectionMesh,
    ) -> Result<(), String> {
        self.ensure_window_generation(generation)?;
        self.ensure_surface_attached()?;
        if expected_detail_revision != self.detail_revision {
            return Err(format!(
                "Discarding stale GLES2 far mesh from detail revision {}; active revision is {}",
                expected_detail_revision, self.detail_revision,
            ));
        }
        self.check_lod_cache_budget(key, mesh.solid.len(), mesh.translucent.len(), mesh.sprite_layers.len())?;
        let solid = super::gles2_native::copy_section_vertices(&mesh.solid)?;
        let translucent = super::gles2_native::copy_section_vertices(&mesh.translucent)?;
        let mut sprite_layers = Vec::new();
        sprite_layers.try_reserve_exact(mesh.sprite_layers.len())
            .map_err(|_| "Not enough memory to retain LOD sprite-layer metadata".to_owned())?;
        sprite_layers.extend_from_slice(&mesh.sprite_layers);
        self.upload_lod(generation, key, solid, translucent, sprite_layers)
    }

    /// Stage and retain far meshes separately from near sections so EGL context
    /// recovery can restore them without interpreting LOD coordinates as chunks.
    pub(crate) fn upload_lod(
        &mut self, generation: WindowGeneration, key: [i32; 3],
        solid: Vec<super::gles2_native::HorizonTerrainVertex>,
        translucent: Vec<super::gles2_native::HorizonTerrainVertex>,
        sprite_layers: Vec<u16>,
    ) -> Result<(), String> {
        self.ensure_window_generation(generation)?;
        self.ensure_surface_attached()?;
        if !self.initialized {
            return Err("GLES2 assets must be reinitialized after EGL context loss".to_owned());
        }
        if !(0..=22).contains(&key[2]) {
            return Err("Horizon LOD level must be between 0 and 22".to_owned());
        }
        let replacement = CachedLod { solid, translucent, sprite_layers };
        let replacement_bytes = lod_recovery_bytes(&replacement)
            .ok_or_else(|| "Horizon LOD recovery-cache size overflow".to_owned())?;
        let previous_cached_bytes = match self.cached_lods.get(&key) {
            Some(tile) => lod_recovery_bytes(tile)
                .ok_or_else(|| "Existing Horizon LOD recovery-cache size overflow".to_owned())?,
            None => 0,
        };
        let previous_retiring_bytes = match self.retiring_lods.get(&key) {
            Some((tile, _)) => lod_recovery_bytes(tile)
                .ok_or_else(|| "Retiring Horizon LOD recovery-cache size overflow".to_owned())?,
            None => 0,
        };
        let previous_bytes = previous_cached_bytes.checked_add(previous_retiring_bytes)
            .ok_or_else(|| "Existing Horizon LOD recovery-cache accounting overflow".to_owned())?;
        let next_bytes = self.recovery_cache_bytes.checked_sub(previous_bytes)
            .and_then(|used| used.checked_add(replacement_bytes))
            .ok_or_else(|| "Horizon LOD recovery-cache accounting overflow".to_owned())?;
        if !terrain_recovery_replacement_peak_within_budget(self.recovery_cache_bytes, replacement_bytes) {
            return Err(format!(
                "Horizon LOD replacement peak exceeds the 48 MiB old+new recovery-cache budget: {} MiB used, {} MiB new",
                self.recovery_cache_bytes / (1024 * 1024), replacement_bytes / (1024 * 1024),
            ));
        }
        if next_bytes > MAX_TERRAIN_RECOVERY_CACHE_BYTES {
            return Err(format!(
                "Horizon terrain recovery cache budget exceeded: {} MiB used, {} MiB limit",
                next_bytes / (1024 * 1024),
                MAX_TERRAIN_RECOVERY_CACHE_BYTES / (1024 * 1024),
            ));
        }
        self.ensure_context_current()?;
        self.renderer.upload_lod(key, &replacement.solid, &replacement.translucent)?;
        self.retiring_lods.remove(&key);
        self.cached_lods.insert(key, replacement);
        self.recovery_cache_bytes = next_bytes;
        Ok(())
    }

    pub(crate) fn remove_lod(&mut self, generation: WindowGeneration, key: [i32; 3]) -> Result<(), String> {
        self.ensure_window_generation(generation)?;
        self.ensure_surface_attached()?;
        if !self.initialized {
            return Err("GLES2 assets must be reinitialized after EGL context loss".to_owned());
        }
        self.ensure_context_current()?;
        self.renderer.remove_lod(key)?;
        if let Some(tile) = self.cached_lods.remove(&key) {
            self.retiring_lods.insert(key, (tile, Instant::now()));
        }
        Ok(())
    }

    pub(crate) fn clear_lods(&mut self, generation: WindowGeneration) -> Result<(), String> {
        self.ensure_window_generation(generation)?;
        self.ensure_surface_attached()?;
        if !self.initialized {
            return Err("GLES2 assets must be reinitialized after EGL context loss".to_owned());
        }
        self.ensure_context_current()?;
        let retained_section_bytes = self.cached_sections.values()
            .try_fold(0usize, |total, section| {
                total.checked_add(section_recovery_bytes(section)
                    .ok_or_else(|| "Horizon section recovery-cache size overflow".to_owned())?)
                    .ok_or_else(|| "Horizon recovery-cache accounting overflow".to_owned())
            })?;
        self.renderer.clear_lods()?;
        self.cached_lods.clear();
        self.retiring_lods.clear();
        self.recovery_cache_bytes = retained_section_bytes;
        Ok(())
    }

    pub(crate) fn remove_column(&mut self, generation: WindowGeneration, x: i32, z: i32) -> Result<(), String> {
        self.ensure_window_generation(generation)?;
        if !self.initialized { return Err("GLES2 assets must be reinitialized after EGL context loss".to_owned()); }
        self.ensure_surface_attached()?;
        self.ensure_context_current()?;
        let removed_bytes = self.cached_sections.iter()
            .filter(|(key, _)| key[0] == x && key[2] == z)
            .try_fold(0usize, |total, (_, section)| {
                total.checked_add(section_recovery_bytes(section)
                    .ok_or_else(|| "Horizon section recovery-cache size overflow".to_owned())?)
                    .ok_or_else(|| "Horizon recovery-cache accounting overflow".to_owned())
            })?;
        let remaining_bytes = self.recovery_cache_bytes.checked_sub(removed_bytes)
            .ok_or_else(|| "Horizon section recovery-cache accounting underflow".to_owned())?;
        let removes_cached_sections = self.cached_sections.keys()
            .any(|key| key[0] == x && key[2] == z);
        let next_block_entity_revision = if removes_cached_sections {
            Some(next_block_entity_revision(self.block_entity_revision)?)
        } else { None };
        let was_complete = self.complete_detail_columns().binary_search(&(x, z)).is_ok();
        let next_revision = if was_complete {
            self.detail_revision.checked_add(1)
                .ok_or_else(|| "GLES2 LOD detail revision exhausted".to_owned())?
        } else { self.detail_revision };
        self.renderer.remove_column(x, z)?;
        if let Some(occlusion) = self.occlusion.as_mut() {
            occlusion.remove_column(x, z);
        }
        self.cached_sections.retain(|key, _| key[0] != x || key[2] != z);
        self.detail_columns.remove(&(x, z));
        self.detail_revision = next_revision;
        self.recovery_cache_bytes = remaining_bytes;
        if let Some(revision) = next_block_entity_revision {
            self.block_entity_revision = revision;
        }
        Ok(())
    }

    pub(crate) fn clear_sections(&mut self, generation: WindowGeneration) -> Result<(), String> {
        self.ensure_window_generation(generation)?;
        if !self.initialized { return Err("GLES2 assets must be reinitialized after EGL context loss".to_owned()); }
        self.ensure_surface_attached()?;
        self.ensure_context_current()?;
        let retained_lod_bytes = self.cached_lods.values()
            .chain(self.retiring_lods.values().map(|(tile, _)| tile))
            .try_fold(0usize, |total, tile| {
                total.checked_add(lod_recovery_bytes(tile)
                    .ok_or_else(|| "Horizon LOD recovery-cache size overflow".to_owned())?)
                    .ok_or_else(|| "Horizon recovery-cache accounting overflow".to_owned())
            })?;
        let next_block_entity_revision = if self.cached_sections.is_empty() {
            None
        } else {
            Some(next_block_entity_revision(self.block_entity_revision)?)
        };
        let had_complete_columns = !self.complete_detail_columns().is_empty();
        let next_revision = if had_complete_columns {
            self.detail_revision.checked_add(1)
                .ok_or_else(|| "GLES2 LOD detail revision exhausted".to_owned())?
        } else { self.detail_revision };
        self.renderer.clear_sections()?;
        if let Some(occlusion) = self.occlusion.as_mut() {
            occlusion.clear();
        }
        self.occlusion_update_valid = false;
        self.visible_section_keys.clear();
        self.apply_occlusion = false;
        self.cached_sections.clear();
        self.detail_columns.clear();
        self.detail_revision = next_revision;
        self.recovery_cache_bytes = retained_lod_bytes;
        if let Some(revision) = next_block_entity_revision {
            self.block_entity_revision = revision;
        }
        Ok(())
    }

    pub(crate) fn draw_sections(
        &mut self, generation: WindowGeneration, mvp: &[f32; 16], camera: &[f64; 3],
        fog_color: &[f32; 4], fog_range: &[f32; 4], max_section_distance: f32,
        chunk_fade_ms: u64,
        draw_solid: bool, draw_translucent: bool,
    ) -> Result<(), String> {        self.ensure_window_generation(generation)?;
        if !self.initialized { return Err("GLES2 assets must be reinitialized after EGL context loss".to_owned()); }
        self.ensure_surface_attached()?;
        self.ensure_context_current()?;
        let expired_bytes = self.retiring_lods.values()
            .filter(|(_, retired_at)| retired_at.elapsed() >= Duration::from_millis(600))
            .try_fold(0usize, |total, (tile, _)| {
                total.checked_add(lod_recovery_bytes(tile)
                    .ok_or_else(|| "Retiring Horizon LOD recovery-cache size overflow".to_owned())?)
                    .ok_or_else(|| "Horizon recovery-cache accounting overflow".to_owned())
            })?;
        let remaining_bytes = self.recovery_cache_bytes.checked_sub(expired_bytes)
            .ok_or_else(|| "Horizon LOD recovery-cache accounting underflow".to_owned())?;
        self.renderer.draw_sections(
            mvp, camera, fog_color, fog_range, max_section_distance, chunk_fade_ms,
            self.detail_min_y,
            &self.visible_section_keys, self.apply_occlusion,
            draw_solid, draw_translucent,
        )?;
        self.retiring_lods.retain(|_, (_, retired_at)| {
            retired_at.elapsed() < Duration::from_millis(600)
        });
        self.recovery_cache_bytes = remaining_bytes;
        Ok(())
    }

    pub(crate) fn draw_hud(
        &mut self,
        generation: WindowGeneration,
        frame: &horizon_client_render::gles2_hud::Gles2HudFrame<'_>,
        framebuffer_size: [u32; 2],
    ) -> Result<(), String> {
        self.ensure_window_generation(generation)?;
        self.ensure_surface_attached()?;
        // Invalidate before context restoration or native drawing: either may
        // fail after a previous frame had set hud_ready.
        self.hud_ready = false;
        self.ensure_context_current()?;
        if self.hud_animation_states.len() != frame.animation_state_count {
            self.hud_animation_states.resize(
                frame.animation_state_count,
                (usize::MAX, usize::MAX, u32::MAX),
            );
        }
        self.renderer.draw_hud(frame, framebuffer_size)?;
        // Commit only the animation frames whose atlas patches were uploaded and
        // drawn successfully. A failed GL update leaves the previous state intact.
        for &(index, state) in &frame.animation_states {
            if let Some(previous) = self.hud_animation_states.get_mut(index) {
                *previous = state;
            }
        }
        self.hud_ready = true;
        Ok(())
    }

    /// Invalidate boot HUD textures when the real resource-pack UI atlas arrives.
    /// Context restoration and GL deletion remain on the EGL owner thread.
    pub(crate) fn invalidate_hud(&mut self, generation: WindowGeneration) -> Result<(), String> {
        self.ensure_window_generation(generation)?;
        self.ensure_surface_attached()?;
        self.hud_ready = false;
        self.ensure_context_current()?;
        self.renderer.invalidate_hud()?;
        self.hud_animation_states.clear();
        Ok(())
    }

    /// Render one launcher's or game's CPU-built HUD page through the native GLES2 path.
    ///
    /// This keeps page construction on the caller while ensuring atlas conversion,
    /// GL submission and presentation stay on the EGL owner thread.
    pub(crate) fn draw_pages(
        &mut self,
        generation: WindowGeneration,
        batch: &horizon_client::hud::HudBatch,
        atlas: &horizon_client::hud::HudAtlas,
        framebuffer_size: [u32; 2],
    ) -> Result<(), String> {
        static ANIMATION_EPOCH: std::sync::OnceLock<Instant> = std::sync::OnceLock::new();
        let tick = ANIMATION_EPOCH.get_or_init(Instant::now).elapsed().as_millis() / 50;
        self.draw_pages_at(generation, batch, atlas, framebuffer_size, tick as u64)
    }

    /// Loading screens can supply their own monotonic animation clock; Game will
    /// use Frame ticks once its complete Frame pass graph is installed.
    pub(crate) fn draw_pages_at(
        &mut self,
        generation: WindowGeneration,
        batch: &horizon_client::hud::HudBatch,
        atlas: &horizon_client::hud::HudAtlas,
        _framebuffer_size: [u32; 2],
        tick: u64,
    ) -> Result<(), String> {
        self.ensure_window_generation(generation)?;
        self.ensure_surface_attached()?;
        self.hud_ready = false;
        self.ensure_context_current()?;
        self.frame_context_generation = self.context_generation;
        self.egl.begin_frame([0.0, 0.0, 0.0, 1.0])?;
        let framebuffer_size = self.egl.resize()?;
        if self.hud_animation_states.len() != atlas.sprite_animations.len() {
            self.hud_animation_states.resize(
                atlas.sprite_animations.len(),
                (usize::MAX, usize::MAX, u32::MAX),
            );
        }
        let frame = horizon_client_render::gles2_hud::prepare_animated(
            batch, atlas, tick, &self.hud_animation_states,
        );
        self.renderer.draw_hud(&frame, framebuffer_size)?;
        // Commit only after native patch upload and HUD draw succeed. A failed
        // GL update is retried on the next frame rather than being skipped.
        for &(index, state) in &frame.animation_states {
            if let Some(previous) = self.hud_animation_states.get_mut(index) {
                *previous = state;
            }
        }
        self.hud_ready = true;
        Ok(())
    }

    pub(crate) fn present(&mut self, generation: WindowGeneration) -> Result<(), String> {
        self.ensure_window_generation(generation)?;
        self.ensure_surface_attached()?;
        if !self.hud_ready {
            return Err("GLES2 frame has no successfully drawn HUD; refusing to present a stale or incomplete back buffer".to_owned());
        }
        // Consume the frame-ready token before any fallible EGL operation. A
        // failed swap or context restoration requires a fresh complete redraw.
        self.hud_ready = false;
        self.ensure_context_current()?;
        // Compare with the generation recorded when this frame's back buffer
        // was cleared, not merely the generation at entry to present(). Recovery
        // may already have happened during an upload or draw earlier this frame.
        if self.context_generation != self.frame_context_generation {
            return Err("GLES2 context changed before presentation; redraw the complete frame on the restored context".to_owned());
        }
        self.egl.present()
    }

    /// Prepare and cache the native End sky dome/flash triangle stream for the
    /// current normalized atlas UV rectangle. Drawing is separate so the frame
    /// preflight can finish before the surface is cleared.
    #[allow(clippy::too_many_arguments)]
    fn prepare_end_sky(&mut self, uv: [f32; 4]) -> Result<(), String> {
        if !super::gles2_native::end_sky_uv_supported(uv) {
            return Err("End sky atlas UV rectangle is outside the normalized atlas".to_owned());
        }
        let rebuild = self.end_sky_cache.as_ref().map_or(true, |(old_uv, _)| *old_uv != uv);
        if rebuild {
            let source = horizon_client_render::gles2_frame_v1::build_end_sky_vertices(uv);
            if source.len() % 4 != 0 {
                return Err("End sky source mesh is not a complete quad stream".to_owned());
            }
            if source.iter().any(|vertex| {
                vertex.layer != 2 || vertex.light != 0 || vertex.normal != [0; 4]
            }) {
                return Err("End sky source mesh must use the vanilla unlit overlay 2 with zero light and normal".to_owned());
            }
            let expected = (source.len() / 4).checked_mul(6)
                .ok_or_else(|| "End sky triangle vertex count overflowed".to_owned())?;
            let mut native = Vec::new();
            native.try_reserve_exact(expected)
                .map_err(|_| "End sky native vertex cache allocation failed".to_owned())?;
            super::gles2_native::copy_entity_vertices_filtered_into(
                &source, &[], &mut native, &[],
            )?;
            if native.len() != expected {
                return Err("End sky conversion did not preserve the complete triangle stream".to_owned());
            }
            self.end_sky_cache = Some((uv, native));
        }
        Ok(())
    }

    fn draw_end_sky(&mut self, uv: [f32; 4], mvp: &[f32; 16]) -> Result<(), String> {
        let Some((_, vertices)) = self.end_sky_cache.as_ref() else {
            return Err("End sky vertex cache was not initialized".to_owned());
        };
        if self.end_sky_cache.as_ref().map(|(cached_uv, _)| *cached_uv) != Some(uv) {
            return Err("End sky vertex cache does not match the current atlas UV".to_owned());
        }
        self.renderer.draw_celestial_batch(vertices, mvp, &[0.0; 3], false)
    }

    pub(crate) fn render_terrain_and_hud(
        &mut self,
        generation: WindowGeneration,
        clear: [f32; 4],
        frame: &horizon_client_render::gfx::Frame<'_>,
        gamma: f32,
        fullbright: bool,
        animated_textures: bool,
        frame_hud: &horizon_client_render::gles2_hud::Gles2HudFrame<'_>,
    ) -> Result<(), String> {
        // NOT a complete Horizon Frame renderer: this path intentionally omits
        // unsupported Horizon passes and must remain fail-closed until Game uses
        // the complete backend-neutral frame graph.
        // Reject unsupported frame inputs before begin_frame clears the surface.
        // This partial path must never silently present a world with dropped passes.
        let unsupported = if frame.title {
            Some("title panorama frames")
        } else if !frame.hud.inline_profiles.is_empty() {
            Some("HUD inline player-profile resolution")
        } else if frame.hud.blur_at != 0 {
            Some("HUD background blur boundary")
        } else if frame_hud.has_custom_text_shader {
            Some("resource-pack core/text shader")
        } else if shader_pack_inputs_unsupported(&frame.pack) {
            // Game::shader_pack_inputs returns PackInputs::default only when no pack is picked;
            // an active pack sets biome=-1 when unknown or biome_known=true when resolved.
            Some("active shader-pack uniforms and custom render stages")
        } else if frame.end_sky_sprite.is_some() && !frame.end_sky {
            Some("an End sky sprite without the End sky flag")
        } else if frame.end_sky && frame.end_sky_sprite.is_none() && !frame.celestial.is_empty() {
            Some("End flash geometry without the resident End sky sprite")
        } else if frame.dark_disc {
            Some("the dark disc")
        } else if entity_passes_unsupported(frame.entity_spans.len(), frame.shadow_only.len()) {
            Some("shader-pack entity spans or shadow-only geometry")
        } else if !super::gles2_native::entity_quad_metadata_is_valid(frame.entities)
            || !super::gles2_native::entity_quad_metadata_is_valid(frame.additive)
            || !super::gles2_native::entity_quad_metadata_is_valid(frame.see_through)
            || !super::gles2_native::entity_quad_metadata_is_valid(frame.hand)
            || !super::gles2_native::entity_quad_metadata_is_valid(frame.celestial)
            || !super::gles2_native::entity_quad_metadata_is_valid(frame.glowing)
        {
            Some("partial entity/celestial/glowing quads, mixed per-quad material metadata, or reserved entity layer bits")
        } else if !super::gles2_native::beacon_layers_supported(frame.entities) {
            Some("beacon beam has invalid or mixed packed atlas V-range metadata")
        } else if frame.glowing.len() > super::gles2_native::MAX_GLOWING_OUTLINE_VERTICES {
            Some("glowing entity outline exceeds the bounded GLES2 four-vertex quad budget")
        } else if !super::gles2_native::end_portal_layers_supported(frame.entities) {
            Some("End portal overlays outside the vanilla position-only four-vertex quad contract")
        } else if !super::gles2_native::crumbling_layers_supported(frame.entities) {
            Some("crumbling overlay metadata, stage origin or vanilla unlit vertex payload")
        } else if !super::gles2_native::energy_swirl_layers_supported(
            frame.entities, frame_hud.atlas_width, frame_hud.atlas_height,
        ) {
            Some("energy-swirl overlay metadata, packed sprite origin/size, or shared-atlas bounds")
        } else if frame.entities.iter().any(|vertex| {
            let overlay = vertex.layer & 0xffff;
            let tier_or_oit = vertex.layer & 0x01ff_0000;
            !matches!(overlay, 0 | 1 | 5 | 6 | 7 | 8 | 9 | 10 | 11 | 12 | 13 | 14 | 15 | 16..=31 | 32 | 33 | 34 | 35 | 36) || tier_or_oit != 0
        }) || frame.additive.iter()
            .any(|vertex| (vertex.layer & 0x01ff_ffff) != 0)
            || !super::gles2_native::see_through_layers_supported(frame.see_through)
        {
            Some("entity overlays outside vanilla default, hurt-red, TNT-flash, creeper-swell, beacon beam, item-glint, armor-glint, End portal, water-mask, shadow, particle, translucent-item, text, breaking-crack or EnergySwirl materials; HDR tiers or OIT materials")
        } else if !super::gles2_native::celestial_layers_supported(frame.celestial) {
            Some("celestial vertices outside the vanilla sky-body overlay or supported HDR tiers")
        } else if !super::gles2_native::hand_layers_supported(frame.hand) {
            Some("first-person hand materials outside the supported vanilla entity/glint batches or HDR/OIT tiers")
        } else if !frame.screen.is_empty() || !frame.post_effects.effects.is_empty()
            || frame.menu_blur.is_some()
        {
            Some("screen effects, post-processing, or menu blur")
        } else if frame.water_plane.is_some() {
            Some("shader-pack water-plane reflection pass")
        } else {
            None
        };
        if let Some(pass) = unsupported {
            return Err(format!("GLES2 partial frame cannot render {pass} yet"));
        }
        // Serialize and validate the exact upstream Frame before the back buffer is cleared.
        // The native validator borrows this packet synchronously and retains no Rust pointers.
        self.ensure_window_generation(generation)?;
        self.ensure_surface_attached()?;
        self.ensure_context_current()?;
        if !self.initialized {
            return Err("GLES2 assets must be initialized before validating a Frame v1 packet".to_owned());
        }
        let drawable_size = self.egl.resize()?;
        let abi_generation = u32::try_from(generation.get())
            .map_err(|_| "Window generation exceeds the Frame v1 ABI u32 range".to_owned())?;
        // Frame IDs are part of the borrowed Frame v1 identity. Never wrap:
        // wrapping would make a stale packet indistinguishable from a new frame.
        // Reserve the next value before encoding, but commit it only after both
        // serialization and native descriptor validation succeed.
        let frame_id = self.frame_sequence;
        let next_sequence = next_frame_sequence(frame_id)?;
        let packet = horizon_client_render::gles2_frame_v1::encode_frame(
            frame, abi_generation, frame_id, drawable_size[0], drawable_size[1], 0,
        ).map_err(|error| format!("Horizon Frame v1 encoding failed: {error:?}"))?;
        let native_frame_fields = self.renderer.validate_frame_v1(packet.descriptor(), generation)?;
        // Decode the complete optional border arena while the FrameArena borrow is live.
        let frame_border = super::gles2_native::decode_frame_v1_border(native_frame_fields.field(58)?)?;
        let frame_ticks = super::gles2_native::decode_frame_v1_u64(native_frame_fields.field(63)?, 63)?;
        let frame_camera = super::gles2_native::decode_frame_v1_f64x3(native_frame_fields.field(1)?, 1)?;
        let frame_player_camera = super::gles2_native::decode_frame_v1_player_camera(
            native_frame_fields.field(5)?, native_frame_fields.field(6)?, native_frame_fields.field(7)?,
        )?;
        let frame_yaw = super::gles2_native::decode_frame_v1_f32(native_frame_fields.field(2)?, 2)?;
        let frame_pitch = super::gles2_native::decode_frame_v1_f32(native_frame_fields.field(3)?, 3)?;
        let frame_fov_degrees = super::gles2_native::decode_frame_v1_f32(native_frame_fields.field(4)?, 4)?;
        let frame_bob_values = super::gles2_native::decode_frame_v1_f32_array::<16>(native_frame_fields.field(8)?, 8)?;
        let frame_spin_values = super::gles2_native::decode_frame_v1_f32_array::<16>(native_frame_fields.field(9)?, 9)?;
        let frame_depth_far = super::gles2_native::decode_frame_v1_f32(native_frame_fields.field(16)?, 16)?;
        let frame_detail_distance = super::gles2_native::decode_frame_v1_f32(native_frame_fields.field(14)?, 14)?;
        let frame_distant_terrain = super::gles2_native::decode_frame_v1_bool32(native_frame_fields.field(15)?, 15)?;
        let frame_cave_culling = super::gles2_native::decode_frame_v1_bool32(native_frame_fields.field(19)?, 19)?;
        let frame_title = super::gles2_native::decode_frame_v1_bool32(native_frame_fields.field(20)?, 20)?;
        let frame_chunk_fade = super::gles2_native::decode_frame_v1_f32(native_frame_fields.field(70)?, 70)?;
        let chunk_fade_ms = (f64::from(frame_chunk_fade) * 1000.0).floor().max(0.0) as u64;
        let frame_hand_fov_degrees = super::gles2_native::decode_frame_v1_f32(native_frame_fields.field(55)?, 55)?;
        let aspect = drawable_size[0] as f32 / drawable_size[1].max(1) as f32;
        if !aspect.is_finite() || aspect <= 0.0
            || frame_fov_degrees <= 0.0 || frame_fov_degrees >= 180.0
            || frame_depth_far <= 0.05 || frame_detail_distance < 0.0
        {{
            return Err("Frame v1 camera projection or detail-distance parameters are outside the GLES2 range".to_owned());
        }}
        let frame_bob = glam::Mat4::from_cols_array(&frame_bob_values);
        let frame_spin = glam::Mat4::from_cols_array(&frame_spin_values);
        let frame_view = horizon_client_render::gfx::View::screen(
            frame_yaw, frame_pitch, frame_fov_degrees, aspect, frame_depth_far,
        );
        let native_mvp = frame_view.view_proj(frame_bob * frame_spin).to_cols_array();
        if frame_hand_fov_degrees <= 0.0 || frame_hand_fov_degrees >= 180.0 {
            return Err("Frame v1 hand FOV is outside the GLES2 projection range".to_owned());
        }
        let hand_projection = glam::Mat4::from_cols_array(
            &horizon_client_render::camera::hand_projection(
                frame_hand_fov_degrees, drawable_size[0] as f32,
                drawable_size[1].max(1) as f32, frame_depth_far,
            ),
        );
        // gfx.rs hand_globals = hand_projection * bob * view; portal/nausea
        // spin is deliberately excluded from the first-person hand.
        let hand_mvp = (hand_projection * frame_bob * frame_view.view).to_cols_array();
        // gfx.rs crosshair_globals = hand_projection * view (no bob, spin or fog).
        let crosshair_mvp = (hand_projection * frame_view.view).to_cols_array();
        if !native_mvp.iter().all(|value| value.is_finite())
            || !hand_mvp.iter().all(|value| value.is_finite())
        {{
            return Err("Frame v1 camera pose produced a non-finite GLES2 view-projection matrix".to_owned());
        }}
        let frame_end_portal_sprites = super::gles2_native::decode_frame_v1_atlas_rects::<8>(native_frame_fields.field(61)?, 61)?;
        let frame_shader_game_time = super::gles2_native::decode_frame_v1_f32(native_frame_fields.field(60)?, 60)?;
        if !super::gles2_native::shader_game_time_supported(frame_shader_game_time) {
            return Err("Frame v1 shader game time is outside the normalized vanilla range".to_owned());
        }
        let frame_crumbling_sprite = super::gles2_native::decode_frame_v1_atlas_rects::<4>(native_frame_fields.field(62)?, 62)?;
        let frame_entities = super::gles2_native::decode_frame_v1_entity_vertices(native_frame_fields.field(39)?, 39)?;
        let has_energy_swirl = frame_entities.iter().any(|vertex| (vertex.layer & 0xffff) == 34);
        if has_energy_swirl && !self.renderer.supports_energy_swirl(
            frame_hud.atlas_width, frame_hud.atlas_height,
        )? {
            return Err("Energy-swirl atlas sampling requires fragment highp or an atlas no larger than 512x512".to_owned());
        }
        if !super::gles2_native::end_portal_layers_supported(&frame_entities) {
            return Err("Frame v1 End portal geometry violates the vanilla position-only quad contract".to_owned());
        }
        let has_end_portal = frame_entities.iter().any(|vertex| matches!(vertex.layer & 0xffff, 9 | 10));
        if has_end_portal {
            if !super::gles2_native::end_portal_sprites_supported(
                frame_end_portal_sprites, frame_hud.atlas_width, frame_hud.atlas_height,
            ) {
                return Err("Frame v1 End portal requires two non-empty normalized sprites in the live shared atlas".to_owned());
            }
            let expected_atlas_bytes = (frame_hud.atlas_width as usize)
                .checked_mul(frame_hud.atlas_height as usize)
                .and_then(|pixels| pixels.checked_mul(4))
                .ok_or_else(|| "Shared entity atlas byte size overflow for End portal".to_owned())?;
            if frame_hud.atlas_rgba.len() != expected_atlas_bytes {
                return Err("Frame v1 End portal requires the live shared entity atlas RGBA pixels".to_owned());
            }
        }
        let has_opaque_crumbling = frame_entities.iter().any(|vertex| (vertex.layer & 0xffff) == 11);
        let has_translucent_crumbling = frame_entities.iter().any(|vertex| (vertex.layer & 0xffff) == 12);
        let has_crumbling = has_opaque_crumbling || has_translucent_crumbling;
        if has_crumbling && !super::gles2_native::crumbling_sprite_supported(frame_crumbling_sprite) {
            return Err("Frame v1 crumbling sprite rectangle is not a finite, non-empty normalized atlas rectangle".to_owned());
        }
        let frame_crumbling_sprite_size = [frame_crumbling_sprite[2], frame_crumbling_sprite[3]];
        let frame_additive = super::gles2_native::decode_frame_v1_entity_vertices(native_frame_fields.field(49)?, 49)?;
        let frame_see_through = super::gles2_native::decode_frame_v1_entity_vertices(native_frame_fields.field(50)?, 50)?;
        let frame_celestial = super::gles2_native::decode_frame_v1_entity_vertices(native_frame_fields.field(52)?, 52)?;
        let frame_hand = super::gles2_native::decode_frame_v1_entity_vertices(native_frame_fields.field(54)?, 54)?;
        for (pass, vertices) in [
            ("entities", frame_entities.as_slice()),
            ("additive entities", frame_additive.as_slice()),
            ("see-through entities", frame_see_through.as_slice()),
            ("celestial entities", frame_celestial.as_slice()),
            ("first-person hand", frame_hand.as_slice()),
        ] {
            if !super::gles2_native::entity_vertices_are_finite(vertices) {
                return Err(format!("Frame v1 {pass} contain non-finite position, UV, or glint data before GLES2 frame clear"));
            }
        }
        // Decode field 40 directly into the four-vertex native outline layout.
        // This avoids a temporary Vec<Vertex> plus six-vertex triangle expansion.
        super::gles2_native::decode_frame_v1_entity_outline_vertices_into(
            native_frame_fields.field(40)?, &mut self.glowing_scratch,
        )?;
        let mut frame_dynamic_lights_storage = [[0.0f32; 4]; horizon_client_render::gles2_frame_v1::MAX_DYNAMIC_LIGHTS];
        let frame_dynamic_light_count = super::gles2_native::decode_frame_v1_dynamic_lights_into(
            native_frame_fields.field(44)?, &mut frame_dynamic_lights_storage,
        )?;
        let frame_dynamic_lights = &frame_dynamic_lights_storage[..frame_dynamic_light_count];
        if !super::gles2_native::dynamic_lights_are_valid(frame_dynamic_lights) {
            return Err("Frame v1 dynamic lights must contain at most 16 finite positions with integer levels 1..=15 before GLES2 frame work".to_owned());
        }
        let mut frame_colored_lights = [[[0.0f32; 4]; 2]; horizon_client_render::dynamic_light::MAX];
        let frame_colored_light_count = super::gles2_native::decode_frame_v1_colored_lights_into(
            native_frame_fields.field(45)?, &mut frame_colored_lights,
        )?;
        let mut frame_emissive_layers = [[0u32; 4]; horizon_client_render::gles2_frame_v1::MAX_EMISSIVE_LAYERS];
        let frame_emissive_layer_count = match native_frame_fields.field(46).and_then(|field| {
            super::gles2_native::decode_frame_v1_emissive_layers_into(field, &mut frame_emissive_layers)
        }) {
            Ok(count) => count,
            Err(error) => {
                warn_emissive_layers_disabled(&error);
                0
            }
        };
        let (frame_lightning_bolts, frame_lightning_uv) = super::gles2_native::decode_frame_v1_lightning(
            native_frame_fields.field(48)?, 48,
        )?;
        // GLES2 is SDR-only: render the vanilla additive bolt pass. The WGPU
        // alpha-only HDR mark is intentionally absent because no HDR target exists.
        super::gles2_native::build_lightning_triangles(
            &frame_lightning_bolts, frame_lightning_uv, frame_camera, &mut self.lightning_scratch,
        )?;
        if native_frame_fields.field(42)?.element_count() != 0 {
            let expected_atlas_bytes = (frame_hud.atlas_width as usize)
                .checked_mul(frame_hud.atlas_height as usize)
                .and_then(|pixels| pixels.checked_mul(4))
                .ok_or_else(|| "Shared entity atlas byte size overflow for weather".to_owned())?;
            if frame_hud.atlas_width == 0 || frame_hud.atlas_height == 0 || frame_hud.atlas_rgba.len() != expected_atlas_bytes {
                return Err("Frame v1 weather requires the live shared entity atlas RGBA pixels and dimensions".to_owned());
            }
        }
        let frame_glint_alpha = super::gles2_native::decode_frame_v1_f32(native_frame_fields.field(36)?, 36)?;
        let frame_glint_ticks = super::gles2_native::decode_frame_v1_f32(native_frame_fields.field(37)?, 37)?;
        let frame_nether_lighting = super::gles2_native::decode_frame_v1_bool32(native_frame_fields.field(38)?, 38)?;
        let frame_sky_blocked = super::gles2_native::decode_frame_v1_bool32(native_frame_fields.field(21)?, 21)?;
        let frame_skybox = super::gles2_native::decode_frame_v1_bool32(native_frame_fields.field(22)?, 22)?;
        let frame_end_sky = super::gles2_native::decode_frame_v1_bool32(native_frame_fields.field(23)?, 23)?;
        let frame_end_sky_sprite = super::gles2_native::decode_frame_v1_optional_f32x4(native_frame_fields.field(24)?, 24)?;
        if frame_end_sky {
            if let Some(uv) = frame_end_sky_sprite {
                self.prepare_end_sky(uv)?;
            } else {
                self.end_sky_cache = None;
            }
        }
        let frame_distance = super::gles2_native::decode_frame_v1_f32(native_frame_fields.field(13)?, 13)?;
        let frame_underwater = super::gles2_native::decode_frame_v1_bool32(native_frame_fields.field(17)?, 17)?;
        let frame_environment_fog = super::gles2_native::decode_frame_v1_optional_f32x2(native_frame_fields.field(25)?, 25)?;
        let frame_water_fog = super::gles2_native::decode_frame_v1_f32x3(native_frame_fields.field(26)?, 26)?;
        let frame_fog_data = super::gles2_native::decode_frame_v1_optional_fogdata(native_frame_fields.field(27)?, 27)?;
        let frame_clouds = super::gles2_native::decode_frame_v1_clouds(
            native_frame_fields.field(47)?, &mut self.cloud_texture,
        )?;
        let frame_sky = super::gles2_native::decode_frame_v1_sky(native_frame_fields.field(10)?, 10)?;
        // Frame v1 fields 29–34 are the only outline/debug-line inputs. The
        // packed ARGB word in each F32X8 record is decoded as opaque bits.
        let frame_outline = super::gles2_native::decode_frame_v1_f64x6_records(native_frame_fields.field(29)?, 29)?;
        let frame_outline_after_terrain = super::gles2_native::decode_frame_v1_bool32(native_frame_fields.field(30)?, 30)?;
        let frame_outline_high_contrast = super::gles2_native::decode_frame_v1_bool32(native_frame_fields.field(31)?, 31)?;
        let frame_debug_lines = super::gles2_native::decode_frame_v1_line_records(native_frame_fields.field(32)?, 32)?;
        let frame_debug_lines_on_top = super::gles2_native::decode_frame_v1_line_records(native_frame_fields.field(33)?, 33)?;
        let frame_debug_crosshair = super::gles2_native::decode_frame_v1_line_records(native_frame_fields.field(34)?, 34)?;
        const MAX_DEBUG_LINE_RECORDS: usize = 16_384;
        for (field_id, count) in [
            (32u32, frame_debug_lines.len()),
            (33u32, frame_debug_lines_on_top.len()),
            (34u32, frame_debug_crosshair.len()),
        ] {
            if count > MAX_DEBUG_LINE_RECORDS {
                return Err(format!("Frame v1 debug line field {field_id} exceeds the GLES2 per-pass safety limit of {MAX_DEBUG_LINE_RECORDS}"));
            }
        }
        let frame_darkness = super::gles2_native::decode_frame_v1_f32x2(native_frame_fields.field(64)?, 64)?;
        let frame_night_vision = super::gles2_native::decode_frame_v1_f32(native_frame_fields.field(65)?, 65)?;
        let frame_block_flicker = super::gles2_native::decode_frame_v1_f32(native_frame_fields.field(66)?, 66)?;
        let frame_boss_darken = super::gles2_native::decode_frame_v1_f32(native_frame_fields.field(67)?, 67)?;
        // Build the exact WGPU lightmap before weather staging. Weather's
        // per-vertex light sample must be evaluated on CPU before frame clear.
        let frame_lightmap = horizon_client_render::gles2_lightmap::build(
            &frame_sky, frame_darkness[1], (gamma - frame_darkness[0]).max(0.0), frame_night_vision,
            frame_block_flicker, frame_boss_darken, fullbright,
        );
        super::gles2_native::decode_frame_v1_weather_vertices_into(
            native_frame_fields.field(42)?, native_frame_fields.field(43)?,
            frame_dynamic_lights, &frame_lightmap, frame_hud.atlas_width,
            frame_hud.atlas_height, &mut self.weather_scratch,
        )?;
        let resolved_frame_fog = native_frame_fog(
            frame_fog_data, frame_underwater, frame_environment_fog, frame_water_fog,
            frame_sky.fog_color, frame_distance,
        );
        // C++ currently uses a 3D section-centre sphere while WGPU's resident
        // selector uses horizontal chunk columns. Bound the sphere around every
        // cached section vertically, and disable this optimization while LODs
        // are live; this is conservative and cannot drop a WGPU-visible section.
        let max_vertical_section_distance = self.cached_sections.keys().map(|key| {
            let section_min_y = f64::from(key[1]) * 16.0;
            (frame_camera[1] - section_min_y)
                .abs()
                .max((frame_camera[1] - (section_min_y + 16.0)).abs())
        }).reduce(f64::max);
        let frame_section_distance = gles2_fog_culled_section_distance(
            frame_detail_distance, frame_fog_data.as_ref(), frame_environment_fog,
            frame_nether_lighting, frame_underwater, frame_sky_blocked,
            frame_skybox, frame_end_sky, frame_distant_terrain,
            !self.cached_lods.is_empty() || !self.retiring_lods.is_empty(),
            frame_title, frame_camera[1], max_vertical_section_distance,
        );
        let native_fog_range = resolved_frame_fog.range;
        let native_fog_color = resolved_frame_fog.color;
        // Validate uniforms shared by every world pass before any atlas/VBO
        // initialization or framebuffer clear. Native draw-time checks remain
        // defensive, but malformed frame inputs must not clear a valid surface.
        if !native_mvp.iter().all(|value| value.is_finite())
            || !native_fog_color.iter().all(|value| value.is_finite())
            || !native_fog_range.iter().all(|value| value.is_finite())
        {
            return Err("GLES2 frame MVP or fog uniforms are non-finite".to_owned());
        }
        // gfx.rs caps the line-list upload at MAX_OUTLINE_EDGES = 256.
        let outline_edges = frame_outline.len().min(256);
        let outline_vertices = horizon_client_render::gfx::outline_vertices(
            &frame_outline[..outline_edges], glam::DVec3::from_array(frame_camera),
        );
        for (index, edge) in outline_vertices.iter().enumerate() {
            let dx = edge[3] - edge[0];
            let dy = edge[4] - edge[1];
            let dz = edge[5] - edge[2];
            let length_squared = dx * dx + dy * dy + dz * dz;
            if !edge.iter().all(|value| value.is_finite())
                || !length_squared.is_finite() || length_squared <= 1.0e-20
            {
                return Err(format!("Frame v1 outline edge {index} is outside the finite GLES2 range or degenerate"));
            }
        }
        let outline_width = horizon_client_render::gfx::outline_width(drawable_size[0]);
        let mut outline_secondary = Vec::<[f32; 8]>::new();
        let mut outline_primary = Vec::<[f32; 8]>::new();
        if !outline_vertices.is_empty() {
            let strokes = if frame_outline_high_contrast { 2usize } else { 1usize };
            let reserve = outline_vertices.len().checked_mul(strokes)
                .ok_or_else(|| "Frame v1 outline stroke count overflow".to_owned())?;
            if frame_outline_high_contrast {
                outline_secondary.try_reserve_exact(outline_vertices.len())
                    .map_err(|_| "Not enough memory to reserve secondary outline strokes".to_owned())?;
            }
            outline_primary.try_reserve_exact(reserve)
                .map_err(|_| "Not enough memory to reserve primary outline strokes".to_owned())?;
            for edge in &outline_vertices {
                let mut line = [0.0f32; 8];
                line[..6].copy_from_slice(edge);
                if frame_outline_high_contrast {
                    let mut black = line;
                    black[6] = f32::from_bits(0xff00_0000);
                    black[7] = 7.0;
                    outline_secondary.push(black);
                    line[6] = f32::from_bits(0xff57_ffe1);
                } else {
                    line[6] = f32::from_bits(0x6600_0000);
                }
                line[7] = outline_width;
                outline_primary.push(line);
            }
        }
        self.frame_sequence = next_sequence;

        // Reserve enough CPU staging for the largest entity material batch before
        // touching HUD/world GL resources. This prevents a later try_reserve failure
        // from leaving a freshly-cleared but only partially-rendered back buffer.
        let end_sky_source_vertices = if frame_end_sky && frame_end_sky_sprite.is_some() {
            self.end_sky_cache.as_ref().map_or(0, |(_, vertices)| (vertices.len() / 6) * 4)
        } else { 0 };
        let required_entity_capacity = super::gles2_native::entity_scratch_capacity_for_batches([
            frame_entities.len(), frame_additive.len(), frame_see_through.len(), frame_hand.len(),
            frame_celestial.len(), end_sky_source_vertices,
        ])?;
        if self.entity_scratch.capacity() < required_entity_capacity {
            let additional = required_entity_capacity - self.entity_scratch.len();
            self.entity_scratch.try_reserve_exact(additional)
                .map_err(|_| "Not enough memory to reserve GLES2 entity staging before frame clear".to_owned())?;
        }
        if !outline_primary.is_empty() || !frame_debug_lines.is_empty()
            || !frame_debug_lines_on_top.is_empty() || !frame_debug_crosshair.is_empty()
        {
            // The same staging VBO is reused per draw call, so reserve the
            // largest batch, not the sum of all passes in the frame.
            let line_capacity = outline_secondary.len()
                .max(outline_primary.len())
                .max(frame_debug_lines.len())
                .max(frame_debug_lines_on_top.len())
                .max(frame_debug_crosshair.len());
            self.renderer.ensure_lines_initialized(line_capacity)?;
        }

        // The entity renderer borrows both HUD-owned repeating item- and armour-glint textures.
        // This is also the exact shared entity atlas bound by gfx.rs::entity_group;
        // weather samples its environment/rain and environment/snow sprite rects.
        // Detect and restore a lost EGL context before deciding whether the
        // unchanged cloud key still has a resident VBO.
        self.ensure_context_current()?;
        if animated_textures {
            self.update_sprite_animations(frame_ticks)?;
        }
        self.renderer.ensure_hud_initialized(&frame_hud)?;
        // Glyph and animated-texture patches share the atlas sampled by entities,
        // weather and clouds. Upload them before any world sampling or backbuffer clear.
        self.renderer.upload_hud_patches(&frame_hud)?;
        frame_hud.patches.clear();
        // Compile/allocate the bounded outline targets and upload the four-vertex
        // field-40 batch before begin_frame clears the presentable back buffer.
        self.renderer.prepare_entity_outline(&self.glowing_scratch, drawable_size, &native_mvp)?;
        // Build/upload the exact upstream cloud mesh before begin_frame. The
        // cached Mesh only rebuilds when its camera/range/texture key changes.
        let cloud_draw = if let Some(clouds) = frame_clouds.as_ref() {
            let input = horizon_client_render::clouds::Input {
                texture: &self.cloud_texture,
                uv: clouds.uv,
                camera: glam::DVec3::from_array(clouds.camera),
                time: clouds.time,
                partial_tick: clouds.partial_tick,
                range: clouds.range,
                fast: clouds.fast,
                color: clouds.color,
            };
            let (rebuilt, uniform) = self.cloud_mesh.prepare(&input)?;
            self.cloud_vbo.prepare_if_needed(self.context_generation, rebuilt, || {
                self.renderer.prepare_clouds(&self.cloud_mesh.vertices)
            })?;
            Some((uniform, clouds.uv))
        } else {
            None
        };
        if has_crumbling {
            // Convert and validate all breaking quads against the live shared
            // atlas, then copy their destroy-stage sprites before begin_frame.
            super::gles2_native::copy_entity_vertices_filtered_into(
                &frame_entities, &[], &mut self.entity_scratch, &[11, 12],
            )?;
            self.renderer.prepare_crumbling_atlas(
                &self.entity_scratch, &frame_crumbling_sprite_size,
            )?;
        }
        // Allocate/compile/upload the complete weather batch before begin_frame clears.
        self.renderer.prepare_weather(&self.weather_scratch)?;
        // Prepare the border VBO before clear. `rebuilt` requests an upload;
        // native residency also forces an upload after EGL context recreation.
        if let Some(border) = frame_border.as_ref() {
            self.renderer.prepare_border(&border.vertices, border.rebuilt)?;
        }
        // Upload the frame's existing lightmap before clear as weather samples it
        // from the shared terrain resource during its later world pass.
        self.update_lightmap(generation, &frame_lightmap)?;
        self.prepare_visible_sections(frame_cave_culling)?;
        // Copy the validated field-44 dynamic block lights into native fixed
        // storage before clear; the terrain vertex shader evaluates the same
        // max(level - distance) rule as Horizon's WGPU path.
        self.renderer.set_dynamic_lights(frame_dynamic_lights)?;
        // Copy the fixed, validated field-45 records into native renderer state
        // before clearing the surface. The C++ side retains no Rust pointers.
        self.renderer.set_colored_lights(&frame_colored_lights[..frame_colored_light_count])?;
        // Field 46 is validated into stack storage first; the C++ bridge checks
        // both atlas indices against the exact packed layer count and commits atomically.
        if let Err(error) = self.renderer.set_emissive_layers(&frame_emissive_layers[..frame_emissive_layer_count]) {
            warn_emissive_layers_disabled(&error);
            self.renderer.set_emissive_layers(&[])?;
        }
        let frame_clear = if frame_end_sky && !frame_underwater && !frame_sky_blocked { [0.0, 0.0, 0.0, 1.0] } else { clear };
        let framebuffer_size = self.begin_frame(generation, frame_clear)?;
        let relative_origin = [0.0f32; 3];
        if frame_end_sky && !frame_underwater && !frame_sky_blocked {
            if let Some(uv) = frame_end_sky_sprite {
                self.draw_end_sky(uv, &native_mvp)?;
            }
        }
        // gfx.rs draws celestial bodies over the sky background and before
        // stars/dark-disc. The same validated overlay-2 path handles the
        // Overworld sun/moon and the End flash; dedicated sky/stars patchers
        // remove their base preflight gates and install those ordered passes.
        if !frame_underwater && !frame_sky_blocked && !frame_celestial.is_empty() {
            super::gles2_native::copy_entity_vertices_into(
                &frame_celestial, &[], &mut self.entity_scratch,
            )?;
            self.renderer.draw_celestial_batch(
                &self.entity_scratch, &native_mvp, &relative_origin, frame_nether_lighting,
            )?;
        }
        // Match Horizon's entity ordering around the opaque and translucent terrain passes.
        // Default entities and polygon-offset text must be visible to the later glass/water draw;
        // translucent items are blended before translucent terrain and do not write depth.
        self.draw_sections(generation, &native_mvp, &frame_camera, &native_fog_color, &native_fog_range, frame_section_distance, chunk_fade_ms, true, false)?;
        // Horizon entity vertices are camera-relative and use direct shared-atlas UVs.
        super::gles2_native::copy_entity_vertices_filtered_into(
            &frame_entities, frame_dynamic_lights, &mut self.entity_scratch, &[0, 1, 5, 6, 7, 8, 9, 10, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 36],
        )?;
        // Keep the vanilla armour-glint overlay 36 in the default material batch;
        // its separate HUD-owned texture and Frame::glint_ticks drive the scroll.
        self.renderer.draw_entity_batch(
            &self.entity_scratch, &native_mvp, &relative_origin, &native_fog_color, &native_fog_range, frame_glint_alpha, frame_glint_ticks, false, false, false, false, false,
            false, frame_nether_lighting, &frame_end_portal_sprites, frame_shader_game_time,
        )?;
        // Text displays use overlay 35 and the upstream TEXT_POLYGON_OFFSET pipeline.
        super::gles2_native::copy_entity_vertices_filtered_into(
            &frame_entities, frame_dynamic_lights, &mut self.entity_scratch, &[35],
        )?;
        self.renderer.draw_entity_batch(
            &self.entity_scratch, &native_mvp, &relative_origin, &native_fog_color, &native_fog_range, frame_glint_alpha, frame_glint_ticks, false, false, true, false, false,
            false, frame_nether_lighting, &frame_end_portal_sprites, frame_shader_game_time,
        )?;
        // Translucent item quads follow the solid entity/text batches and precede
        // translucent terrain, so glass behind a held item remains visible.
        super::gles2_native::copy_entity_vertices_filtered_into(
            &frame_entities, frame_dynamic_lights, &mut self.entity_scratch, &[32, 33],
        )?;
        self.renderer.draw_entity_batch(
            &self.entity_scratch, &native_mvp, &relative_origin, &native_fog_color, &native_fog_range,
            frame_glint_alpha, frame_glint_ticks, false, false, false, false, false, true,
            frame_nether_lighting, &frame_end_portal_sprites, frame_shader_game_time,
        )?;
        // gfx.rs draws opaque breaking quads after translucent items and before
        // entity shadows / the boat depth mask. Their stage origin is carried in
        // Vertex::light and decoded by the dedicated unlit crumbling shader.
        if has_opaque_crumbling {
            super::gles2_native::copy_entity_vertices_filtered_into(
                &frame_entities, &[], &mut self.entity_scratch, &[11],
            )?;
            self.renderer.draw_crumbling_batch(
                &self.entity_scratch, &native_mvp, &relative_origin, &native_fog_color,
                &native_fog_range, &frame_crumbling_sprite_size, false,
            )?;
        }
        // Entity shadows use their dedicated shadow-colour pipeline, before the boat mask.
        super::gles2_native::copy_entity_vertices_filtered_into(
            &frame_entities, frame_dynamic_lights, &mut self.entity_scratch, &[14],
        )?;
        self.renderer.draw_entity_batch(
            &self.entity_scratch, &native_mvp, &relative_origin, &native_fog_color, &native_fog_range, frame_glint_alpha, frame_glint_ticks, false, false, false, false, true,
            false, frame_nether_lighting, &frame_end_portal_sprites, frame_shader_game_time,
        )?;
        // BoatRenderer's WATER_MASK writes depth while masking every colour channel.
        super::gles2_native::copy_entity_vertices_filtered_into(
            &frame_entities, frame_dynamic_lights, &mut self.entity_scratch, &[13],
        )?;
        self.renderer.draw_entity_batch(
            &self.entity_scratch, &native_mvp, &relative_origin, &native_fog_color, &native_fog_range, frame_glint_alpha, frame_glint_ticks, false, false, false, true, false,
            false, frame_nether_lighting, &frame_end_portal_sprites, frame_shader_game_time,
        )?;
        // Match gfx.rs: lightning precedes EnergySwirlLayer and the ordinary
        // additive entity slice; lightning uses SRC_ALPHA/ONE with GEQUAL and does not write depth.
        if !self.lightning_scratch.is_empty() {
            self.renderer.draw_entity_batch(
                &self.lightning_scratch, &native_mvp, &relative_origin,
                &native_fog_color, &native_fog_range, frame_glint_alpha, frame_glint_ticks,
                true, false, false, false, false, false, false,
                &frame_end_portal_sprites, frame_shader_game_time,
            )?;
        }
        // EnergySwirlLayer is a separate unlit ONE/ONE pass. Its packed origin
        // and size are preserved by the dedicated converter; the shared atlas
        // is sampled directly and the pass does not write depth.
        if has_energy_swirl {
            super::gles2_native::copy_entity_vertices_filtered_into(
                &frame_entities, &[], &mut self.entity_scratch, &[34],
            )?;
            self.renderer.draw_entity_batch(
                &self.entity_scratch, &native_mvp, &relative_origin,
                &native_fog_color, &native_fog_range, frame_glint_alpha, frame_glint_ticks,
                false, false, false, false, false, false, frame_nether_lighting,
                &frame_end_portal_sprites, frame_shader_game_time,
            )?;
        }
        // Ordinary additive entities follow the vanilla energy-swirl pass.
        super::gles2_native::copy_entity_vertices_into(
            &frame_additive, frame_dynamic_lights, &mut self.entity_scratch,
        )?;
        self.renderer.draw_entity_batch(
            &self.entity_scratch, &native_mvp, &relative_origin, &native_fog_color, &native_fog_range, frame_glint_alpha, frame_glint_ticks, true, false, false, false, false,
            false, frame_nether_lighting, &frame_end_portal_sprites, frame_shader_game_time,
        )?;
        // gfx.rs's ordinary outline and debug passes follow opaque world draws
        // and precede translucent terrain. High contrast draws black secondary
        // first (no depth write), then the bright primary stroke (depth write).
        if !frame_outline_after_terrain && !outline_primary.is_empty() {
            if frame_outline_high_contrast {
                self.renderer.draw_lines(
                    &outline_secondary, &native_mvp, &native_fog_color, &native_fog_range,
                    framebuffer_size[0] as f32, framebuffer_size[1] as f32,
                    1.0 - 1.0 / 4096.0, true, true, false, true,
                )?;
            }
            self.renderer.draw_lines(
                &outline_primary, &native_mvp, &native_fog_color, &native_fog_range,
                framebuffer_size[0] as f32, framebuffer_size[1] as f32,
                1.0 - 1.0 / 4096.0, true, true, true, true,
            )?;
        }
        self.renderer.draw_lines(
            &frame_debug_lines, &native_mvp, &native_fog_color, &native_fog_range,
            framebuffer_size[0] as f32, framebuffer_size[1] as f32,
            1.0, false, true, false, true,
        )?;
        self.renderer.draw_lines(
            &frame_debug_lines_on_top, &native_mvp, &native_fog_color, &native_fog_range,
            framebuffer_size[0] as f32, framebuffer_size[1] as f32,
            1.0, false, false, false, true,
        )?;
        self.draw_sections(generation, &native_mvp, &frame_camera, &native_fog_color, &native_fog_range, frame_section_distance, chunk_fade_ms, false, true)?;
        // Translucent-layer particles are intentionally late: they write depth after glass/water.
        super::gles2_native::copy_entity_vertices_filtered_into(
            &frame_entities, frame_dynamic_lights, &mut self.entity_scratch, &[15],
        )?;
        self.renderer.draw_entity_batch(
            &self.entity_scratch, &native_mvp, &relative_origin, &native_fog_color, &native_fog_range, frame_glint_alpha, frame_glint_ticks, false, false, false, false, false,
            false, frame_nether_lighting, &frame_end_portal_sprites, frame_shader_game_time,
        )?;
        // LevelRenderer.executeClassicTransparency draws deferred outlines
        // after translucent terrain and translucent particles.
        if frame_outline_after_terrain && !outline_primary.is_empty() {
            if frame_outline_high_contrast {
                self.renderer.draw_lines(
                    &outline_secondary, &native_mvp, &native_fog_color, &native_fog_range,
                    framebuffer_size[0] as f32, framebuffer_size[1] as f32,
                    1.0 - 1.0 / 4096.0, true, true, false, true,
                )?;
            }
            self.renderer.draw_lines(
                &outline_primary, &native_mvp, &native_fog_color, &native_fog_range,
                framebuffer_size[0] as f32, framebuffer_size[1] as f32,
                1.0 - 1.0 / 4096.0, true, true, true, true,
            )?;
        }
        // Translucent breaking quads are deliberately after translucent terrain,
        // translucent particles and deferred outlines, immediately before clouds/weather.
        if has_translucent_crumbling {
            super::gles2_native::copy_entity_vertices_filtered_into(
                &frame_entities, &[], &mut self.entity_scratch, &[12],
            )?;
            self.renderer.draw_crumbling_batch(
                &self.entity_scratch, &native_mvp, &relative_origin, &native_fog_color,
                &native_fog_range, &frame_crumbling_sprite_size, true,
            )?;
        }
        // gfx.rs::executeClassicTransparency: clouds follow translucent terrain,
        // translucent particles and deferred outlines, then rain/snow follows clouds.
        if let Some((uniform, white_uv)) = cloud_draw {
            let cloud_fog_end = frame_fog_data.as_ref().map_or(2048.0, |fog| fog.cloud_end);
            self.cloud_vbo.draw_if_ready(self.context_generation, || {
                self.renderer.draw_clouds(
                    &native_mvp, &uniform.offset, &uniform.colors, &white_uv, cloud_fog_end,
                )
            })?;
        }
        if !self.weather_scratch.is_empty() {
            self.renderer.draw_weather(&native_mvp, &native_fog_color, &native_fog_range)?;
        }
        // LevelRenderer renders the vanilla world border after weather and
        // immediately before the see-through text layer.
        if let Some(border) = frame_border.as_ref() {
            if !border.sides.is_empty() {
                self.renderer.draw_border(
                    &native_mvp, border.color, border.model_offset,
                    border.texture_offset, &border.sides,
                )?;
            }
        }
        // Match LevelRenderer.executeSeeThrough: name tags/text are drawn over
        // the completed world with depth testing forced to ALWAYS and no writes.
        super::gles2_native::copy_entity_vertices_into(
            &frame_see_through, frame_dynamic_lights, &mut self.entity_scratch,
        )?;
        self.renderer.draw_entity_batch(
            &self.entity_scratch, &native_mvp, &relative_origin, &native_fog_color, &native_fog_range, frame_glint_alpha, frame_glint_ticks, false, true, false, false, false,
            false, frame_nether_lighting, &frame_end_portal_sprites, frame_shader_game_time,
        )?;
        // GameRenderer.render3dHud: the hand is camera-relative, uses its own
        // hudFov projection with bob, clears reversed-Z depth to zero, and has
        // no world fog. Its original vertex light/glint data is already baked.
        if !frame_hand.is_empty() {
            super::gles2_native::copy_entity_vertices_into(
                &frame_hand, &[], &mut self.entity_scratch,
            )?;
            self.renderer.clear_depth_for_hand()?;
            self.renderer.draw_entity_batch(
                &self.entity_scratch, &hand_mvp, &relative_origin, &[0.0; 4], &[0.0; 4],
                frame_glint_alpha, frame_glint_ticks, false, false, false, false, false,
                false, frame_nether_lighting, &frame_end_portal_sprites, frame_shader_game_time,
            )?;
        }
        // Horizon's glowing-entity silhouette/Sobel/blur/composite follows the
        // first-person hand and precedes the depth-cleared debug crosshair pass.
        if !self.glowing_scratch.is_empty() {
            self.renderer.draw_entity_outline(&native_mvp)?;
        }
        // gfx.rs opens a separate depth-cleared, depth-disabled pass for the
        // debug crosshair after the hand/screen effects and before the HUD.
        self.renderer.draw_lines(
            &frame_debug_crosshair, &crosshair_mvp, &[0.0; 4], &native_fog_range,
            framebuffer_size[0] as f32, framebuffer_size[1] as f32,
            1.0, false, false, false, false,
        )?;
        self.draw_hud(generation, &frame_hud, framebuffer_size)?;
        self.present(generation)?;
        // Keep the exact decoded player-eye snapshot paired with the last frame
        // actually presented. Upstream camera overlays are already baked into
        // HUD field 35; shader-pack uniforms remain rejected by the active-pack gate.
        self.player_camera = Some(frame_player_camera);
        Ok(())
    }

    pub(crate) fn update_lightmap(&mut self, generation: WindowGeneration, rgba: &[u8]) -> Result<(), String> {
        self.ensure_window_generation(generation)?;
        self.ensure_surface_attached()?;
        // Detect and recover a lost EGL context before considering the cached
        // lightmap equal; the old GL texture may no longer exist after resume.
        self.ensure_context_current()?;
        if !self.initialized { return Err("GLES2 assets must be reinitialized after EGL context loss".to_owned()); }
        let assets = self.cached_assets.as_ref()
            .ok_or_else(|| "GLES2 asset recovery data is unavailable".to_owned())?;
        if rgba.len() != (assets.lightmap_width as usize)
            .checked_mul(assets.lightmap_height as usize)
            .and_then(|pixels| pixels.checked_mul(4))
            .ok_or_else(|| "Updated GLES2 lightmap dimensions overflow".to_owned())?
        {
            return Err("Updated GLES2 lightmap must match the initialized width × height × 4 RGBA dimensions".to_owned());
        }
        // Lightmap pixels often remain identical across adjacent frames. Avoid
        // a 1 KiB recovery-cache allocation and redundant GL texture upload.
        if assets.lightmap.as_ref() == rgba {
            return Ok(());
        }
        let next_asset_bytes = asset_recovery_bytes(assets)
            .and_then(|used| used.checked_sub(assets.lightmap.len()))
            .and_then(|used| used.checked_add(rgba.len()))
            .ok_or_else(|| "GLES2 texture recovery-cache accounting overflow".to_owned())?;
        if next_asset_bytes > MAX_ASSET_RECOVERY_CACHE_BYTES {
            return Err(format!(
                "Updated GLES2 lightmap would exceed the {} MiB texture recovery-cache limit",
                MAX_ASSET_RECOVERY_CACHE_BYTES / (1024 * 1024),
            ));
        }
        let mut replacement = Vec::new();
        replacement.try_reserve_exact(rgba.len())
            .map_err(|_| "Not enough memory to retain updated GLES2 lightmap".to_owned())?;
        replacement.extend_from_slice(rgba);
        let replacement = Arc::from(replacement);
        self.renderer.update_lightmap(rgba)?;
        if let Some(assets) = self.cached_assets.as_mut() {
            assets.lightmap = replacement;
        }
        Ok(())
    }

    /// Collect and upload the visible terrain animation layers as one transaction.
    /// Any failed layer aborts the whole tracker batch; successful earlier uploads
    /// remain in the CPU recovery cache and are safely resent on the next frame.
    fn update_sprite_animations(&mut self, tick: u64) -> Result<(), String> {
        let active_layers = self.active_animated_layers();
        let collect = {
            let assets = self.cached_assets.as_ref()
                .ok_or_else(|| "GLES2 sprite animation definitions are unavailable".to_owned())?;
            self.sprite_animation_tracker.collect_updates(
                &assets.sprite_animations,
                tick,
                &active_layers,
                &mut self.sprite_animation_updates,
            )
        };
        if let Err(error) = collect {
            self.sprite_animation_tracker.abort_updates();
            return Err(error.to_owned());
        }

        // Move the reusable batch out so Runtime::update_atlas_layer can retain
        // its full checked &mut self path without aliasing the staging borrow.
        let mut updates = std::mem::take(&mut self.sprite_animation_updates);
        let generation = self.window_generation.active();
        for update in &updates {
            if let Err(error) = self.update_atlas_layer(generation, update.layer, &update.pixels) {
                self.sprite_animation_tracker.abort_updates();
                self.sprite_animation_updates = updates;
                return Err(error);
            }
        }
        self.sprite_animation_tracker.commit_updates();
        // Keep the outer Vec allocation for reuse, but release per-layer pixel
        // buffers after upload; CachedAssets.animated_layers is the recovery copy.
        updates.clear();
        self.sprite_animation_updates = updates;
        Ok(())
    }

    pub(crate) fn update_atlas_layer(&mut self, generation: WindowGeneration, layer: u32, rgba: &[u8]) -> Result<(), String> {
        self.ensure_window_generation(generation)?;
        self.ensure_surface_attached()?;
        if !self.initialized { return Err("GLES2 assets must be reinitialized after EGL context loss".to_owned()); }
        let assets = self.cached_assets.as_ref()
            .ok_or_else(|| "GLES2 asset recovery data is unavailable".to_owned())?;
        if layer as usize >= assets.layers {
            return Err(format!(
                "Animated GLES2 atlas layer {} is outside the {}-layer atlas",
                layer, assets.layers,
            ));
        }
        let expected_layer_bytes = (assets.sprite_size as usize)
            .checked_mul(assets.sprite_size as usize)
            .and_then(|pixels| pixels.checked_mul(4))
            .ok_or_else(|| "Animated GLES2 atlas layer size overflow".to_owned())?;
        if rgba.len() != expected_layer_bytes {
            return Err("Animated GLES2 atlas layer must contain exactly sprite_size × sprite_size × 4 RGBA bytes".to_owned());
        }
        let previous_layer_bytes = assets.animated_layers.get(&layer).map_or(0, |pixels| pixels.len());
        let next_asset_bytes = asset_recovery_bytes(assets)
            .and_then(|used| used.checked_sub(previous_layer_bytes))
            .and_then(|used| used.checked_add(rgba.len()))
            .ok_or_else(|| "GLES2 texture recovery-cache accounting overflow".to_owned())?;
        if next_asset_bytes > MAX_ASSET_RECOVERY_CACHE_BYTES {
            return Err(format!(
                "Animated GLES2 atlas update would exceed the {} MiB texture recovery-cache limit",
                MAX_ASSET_RECOVERY_CACHE_BYTES / (1024 * 1024),
            ));
        }
        let mut replacement = Vec::new();
        replacement.try_reserve_exact(rgba.len())
            .map_err(|_| "Not enough memory to retain animated GLES2 atlas layer".to_owned())?;
        replacement.extend_from_slice(rgba);
        let replacement = Arc::from(replacement);
        self.ensure_context_current()?;
        self.renderer.update_atlas_layer(layer, rgba)?;
        if let Some(assets) = self.cached_assets.as_mut() {
            assets.animated_layers.insert(layer, replacement);
        }
        Ok(())
    }
}

#[cfg(test)]
mod detail_coverage_tests {
    use super::Runtime;
    use horizon_client_render::frame::PackInputs;
    use std::collections::{HashMap, HashSet};

    #[test]
    fn entity_passes_fail_closed_before_frame_clear() {
        assert!(
            !super::entity_passes_unsupported(0, 0),
            "empty entity spans and no shadow-only geometry are accepted",
        );
        assert!(
            super::entity_passes_unsupported(1, 0),
            "nonempty entity spans must be rejected",
        );
        assert!(
            super::entity_passes_unsupported(0, 1),
            "shadow-only geometry must be rejected",
        );
        assert!(
            super::entity_passes_unsupported(1, 1),
            "either unsupported entity pass is sufficient to reject the frame",
        );
    }

    #[test]
    fn shader_pack_inputs_fail_closed_before_frame_clear() {
        assert!(
            !super::shader_pack_inputs_unsupported(&PackInputs::default()),
            "default PackInputs represents no selected shader pack",
        );

        let active_unknown_biome = PackInputs {
            biome: -1,
            biome_known: false,
            ..PackInputs::default()
        };
        assert!(
            super::shader_pack_inputs_unsupported(&active_unknown_biome),
            "an active pack with an unavailable biome must be rejected",
        );

        let active_known_zero_biome = PackInputs {
            biome: 0,
            biome_known: true,
            ..PackInputs::default()
        };
        assert!(
            super::shader_pack_inputs_unsupported(&active_known_zero_biome),
            "a known biome with registry ID zero must still reject an active pack",
        );

        let active_pack_with_mod_params = PackInputs {
            biome: -1,
            mod_params: [[1.0, 2.0, 3.0, 4.0]; 8],
            ..PackInputs::default()
        };
        assert!(
            super::shader_pack_inputs_unsupported(&active_pack_with_mod_params),
            "mod shader parameters from an active pack must remain behind the same guard",
        );
    }

    #[test]
    fn frame_sequence_is_monotonic_and_never_wraps() {
        assert_eq!(super::next_frame_sequence(0).unwrap(), 1);
        assert_eq!(super::next_frame_sequence(u64::MAX - 1).unwrap(), u64::MAX);
        assert!(super::next_frame_sequence(u64::MAX).is_err());
    }

    #[test]
    fn only_columns_with_every_dimension_section_are_complete() {
        let mut columns = HashMap::<(i32, i32), HashSet<i32>>::new();
        columns.insert((4, 8), [0, 1, 2].into_iter().collect());
        columns.insert((5, 8), [0, 1].into_iter().collect());
        columns.insert((6, 8), [0, 1, 2, 3].into_iter().collect());
        assert_eq!(
            Runtime::complete_detail_columns_for(&columns, 3),
            vec![(4, 8)],
        );
    }

    #[test]
    fn complete_column_order_is_deterministic() {
        let mut columns = HashMap::<(i32, i32), HashSet<i32>>::new();
        columns.insert((9, -2), [0, 1].into_iter().collect());
        columns.insert((-3, 7), [0, 1].into_iter().collect());
        assert_eq!(
            Runtime::complete_detail_columns_for(&columns, 2),
            vec![(-3, 7), (9, -2)],
        );
    }
}

impl Drop for Runtime {
    fn drop(&mut self) {
        // Backend::drop issues GL deletes. They are valid only while this EGL
        // context is current; after suspend or context loss, abandon the GL
        // names and let eglDestroyContext reclaim them instead.
        let current_generation = self.egl.make_current();
        if !self.surface_attached || current_generation != Ok(self.context_generation) {
            self.renderer.abandon();
        }
    }
}
'''
if egl_module.exists() and egl_module.read_text(encoding="utf-8") != egl_source:
    existing_egl = egl_module.read_text(encoding="utf-8")
    required_border_runtime = (
        "fn forcefield_mip_chain(",
        "forcefield_mips: Arc<[u8]>",
        "self.renderer.initialize_border(",
        "self.renderer.prepare_border(&border.vertices, border.rebuilt)?;",
        "self.renderer.draw_border(",
    )
    if not all(marker in existing_egl for marker in required_border_runtime):
        raise SystemExit("Existing android/gles2_egl.rs does not contain the complete field-58 resource/draw path; refusing to overwrite")
    # The checked-in runtime template is the canonical source for Frame v1,
    # CachedSection recovery and cave-occlusion state. Older generated files
    # can contain the field-58 border path yet predate those additions. Keep
    # the border guard above, then regenerate this one generated Rust module;
    # downstream sky/stars/Game/LOD patchers are replayed in workflow order.
    egl_module.write_text(egl_source, encoding="utf-8")
elif not egl_module.exists():
    egl_module.write_text(egl_source, encoding="utf-8")

render_lib = root / "crates/horizon-client/src/android_main.rs"
render_text = render_lib.read_text(encoding="utf-8")
egl_decl = '#[path = "android/gles2_egl.rs"]\npub(crate) mod gles2_egl;\n'
if egl_decl not in render_text:
    anchor_decl = '#[path = "../../horizon-android/gles2_native.rs"]\npub(crate) mod gles2_native;\n'
    if render_text.count(anchor_decl) != 1:
        raise SystemExit("Could not uniquely locate gles2_native module declaration")
    render_text = render_text.replace(anchor_decl, anchor_decl + egl_decl, 1)
# android_main.rs is the horizon-android crate root, not horizon-client's
# lib.rs. Keep the mesher path used by the generated GLES2 module explicit.
mesher_alias = "pub(crate) use horizon_client::mesher;\n"
if mesher_alias not in render_text:
    anchor_alias = egl_decl
    if render_text.count(anchor_alias) != 1:
        raise SystemExit("Could not uniquely locate GLES2 module for the mesher crate-root alias")
    render_text = render_text.replace(anchor_alias, anchor_alias + mesher_alias, 1)
render_lib.write_text(render_text, encoding="utf-8")

android_cargo = root / "crates/horizon-android/Cargo.toml"
android_cargo_text = android_cargo.read_text(encoding="utf-8")
if 'raw-window-handle = "0.6"' not in android_cargo_text:
    marker = 'winit = { version = "0.30.13", features = ["android-native-activity"] }\n'
    if android_cargo_text.count(marker) != 1:
        raise SystemExit("Could not uniquely locate winit dependency for raw-window-handle")
    android_cargo.write_text(android_cargo_text.replace(marker, marker + 'raw-window-handle = "0.6"\n'), encoding="utf-8")
print("Installed reusable GLES2 native sources and Android ARMv7 C++ build integration.")
