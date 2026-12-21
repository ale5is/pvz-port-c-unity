use std::env;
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
        "gles2_glint_phase.h",
        "gles2_lightning_batch_contract.h",
        "gles2_terrain_partition.h",
        "gles2_terrain_renderer.h",
        "gles2_section_visibility.h",
        "gles2_terrain_renderer.cpp",
        "gles2-sky-background.h",
        "gles2-sky-background.cpp",
        "gles2_hud_renderer.h",
        "gles2_hud_renderer.cpp",
        "gles2_hud_runs.h",
        "gles2_weather_renderer.h",
        "gles2_weather_renderer.cpp",
        "gles2-stars-renderer.h",
        "gles2-stars-renderer.cpp",
        "gles2_border_renderer.h",
        "gles2_border_renderer.cpp",
        "gles2_entity_outline_renderer.h",
        "gles2_entity_outline_renderer.cpp",
        "gles2_entity_outline_contract.h",
        "gles2-line-renderer.h",
        "gles2-line-renderer.cpp",
        "horizon_terrain_adapter.h",
        "horizon_terrain_adapter.cpp",
        "horizon_gles2_bridge.h",
        "horizon_gles2_frame_v1.h",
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
        .file(native.join("gles2-sky-background.cpp"))
        .file(native.join("gles2_hud_renderer.cpp"))
        .file(native.join("gles2_weather_renderer.cpp"))
        .file(native.join("gles2-stars-renderer.cpp"))
        .file(native.join("gles2_border_renderer.cpp"))
        .file(native.join("gles2_entity_outline_renderer.cpp"))
        .file(native.join("gles2-line-renderer.cpp"))
        .file(native.join("horizon_terrain_adapter.cpp"))
        .file(native.join("horizon_gles2_bridge.cpp"))
        .file(native.join("horizon_egl_owner.cpp"))
        .compile("pavo_horizon_gles2");

    println!("cargo:rustc-link-lib=EGL");
    println!("cargo:rustc-link-lib=GLESv2");
    println!("cargo:rustc-link-lib=android");
    println!("cargo:rustc-link-lib=log");
}
