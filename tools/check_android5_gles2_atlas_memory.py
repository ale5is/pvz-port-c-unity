#!/usr/bin/env python3
"""Fail-closed source checker for packed GLES2 atlas memory preflight."""

from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PATCHER = ROOT / "patches/horizon-078/gles2-native-build.py"
ADAPTER_H = ROOT / "tools/gles2-hud-prototype/app/src/main/cpp/horizon_terrain_adapter.h"
ADAPTER_CPP = ROOT / "tools/gles2-hud-prototype/app/src/main/cpp/horizon_terrain_adapter.cpp"
BRIDGE_H = ROOT / "tools/gles2-hud-prototype/app/src/main/cpp/horizon_gles2_bridge.h"
BRIDGE_CPP = ROOT / "tools/gles2-hud-prototype/app/src/main/cpp/horizon_gles2_bridge.cpp"
TERRAIN_H = ROOT / "tools/gles2-hud-prototype/app/src/main/cpp/gles2_terrain_renderer.h"
TERRAIN_CPP = ROOT / "tools/gles2-hud-prototype/app/src/main/cpp/gles2_terrain_renderer.cpp"


def require(condition: bool, message: str) -> None:
    if not condition:
        raise SystemExit(f"FAIL: {message}")


def main() -> None:
    patcher = PATCHER.read_text(encoding="utf-8")
    adapter_h = ADAPTER_H.read_text(encoding="utf-8")
    adapter_cpp = ADAPTER_CPP.read_text(encoding="utf-8")
    bridge_h = BRIDGE_H.read_text(encoding="utf-8")
    bridge_cpp = BRIDGE_CPP.read_text(encoding="utf-8")
    terrain_h = TERRAIN_H.read_text(encoding="utf-8")
    terrain_cpp = TERRAIN_CPP.read_text(encoding="utf-8")

    require("kMaxPackedTerrainAtlasBytes = 2u * 1024u * 1024u" in terrain_h,
            "native packed atlas cap must remain 2 MiB")
    require("struct Gles2TerrainAtlasLayout" in adapter_h
            and "calculate_gles2_terrain_atlas_layout" in adapter_h,
            "adapter header must expose the allocation-free layout preflight")
    require("const MAX_GLES2_PACKED_ATLAS_BYTES: usize = 2 * 1024 * 1024;" in patcher,
            "Rust packed atlas cap must match the native 2 MiB cap")
    require("packed_terrain_atlas_bytes_within_budget(kMaxPackedTerrainAtlasBytes - 1)" in terrain_h
            and "packed_terrain_atlas_bytes_within_budget(kMaxPackedTerrainAtlasBytes)" in terrain_h
            and "!packed_terrain_atlas_bytes_within_budget(kMaxPackedTerrainAtlasBytes + 1)" in terrain_h,
            "native cap must have under/exact/over compile-time boundary assertions")

    require("constexpr std::size_t gutter = 1;" in adapter_cpp
            and "const std::size_t cell = side + gutter * 2;" in adapter_cpp,
            "layout must count a one-pixel gutter on all four sides")
    layout_fn = adapter_cpp.index("bool calculate_gles2_terrain_atlas_layout(")
    allocate = adapter_cpp.index("built.pixels.assign(layout.packed_bytes, 0)")
    require(layout_fn < allocate, "layout preflight must precede packed CPU allocation")
    require(adapter_cpp.index("packed_terrain_atlas_bytes_within_budget(packed_bytes)") < allocate,
            "packed byte cap must be checked before vector allocation")
    require("checked_product(width, height, &packed_bytes)" in adapter_cpp
            and "checked_product(packed_bytes, 4, &packed_bytes)" in adapter_cpp,
            "packed RGBA size must use checked width × height × 4 arithmetic")

    require("pavo_gles2_atlas_preflight" in bridge_h,
            "native bridge header must expose preflight to Rust")
    for native_file in (
        "gles2_terrain_renderer.h",
        "horizon_terrain_adapter.h",
        "horizon_terrain_adapter.cpp",
        "horizon_gles2_bridge.h",
        "horizon_gles2_bridge.cpp",
    ):
        require(f'"{native_file}"' in patcher,
                f"native build patcher must copy {native_file} into the generated Android build")
    preflight_fn = bridge_cpp.index('extern "C" int pavo_gles2_atlas_preflight(')
    init_fn = bridge_cpp.index('extern "C" int pavo_gles2_initialize(')
    init_preflight = bridge_cpp.index("pavo_gles2_atlas_preflight(", init_fn)
    build = bridge_cpp.index("pavo::build_gles2_terrain_atlas(", init_fn)
    renderer_init = bridge_cpp.index("handle->renderer.initialize(", init_fn)
    require(preflight_fn < init_fn < init_preflight < build < renderer_init,
            "bridge must preflight before packing and before renderer/GL initialization")
    require("handle->atlas.pixels.size() != packed_bytes" in bridge_cpp,
            "bridge must reject layout drift between preflight and materialization")
    require("handle->initialized || !handle->atlas.pixels.empty()" in bridge_cpp
            and "!atlas->pixels.empty()" in adapter_cpp,
            "preflight and packer must fail closed while an old CPU atlas remains, including after abandon")
    require("GLES2 atlas replacement is unsupported" in bridge_cpp,
            "native handle must fail closed on atlas replacement")
    require("!atlas->pixels.empty()" in adapter_cpp,
            "packer must reject an existing CPU atlas before allocating a replacement")

    require("packed_terrain_atlas_bytes_within_budget(byte_size)" in terrain_cpp
            and "packed_terrain_atlas_bytes_within_budget(atlas_bytes)" in terrain_cpp,
            "renderer must enforce packed byte cap before GL texture upload")
    require(terrain_cpp.index("packed_terrain_atlas_bytes_within_budget(atlas_bytes)")
            < terrain_cpp.index("if (!create_programs())"),
            "renderer cap must be checked before program/texture allocation")
    require(terrain_cpp.index("packed_terrain_atlas_bytes_within_budget(byte_size)")
            < terrain_cpp.index("glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA, width, height"),
            "upload helper must fail before glTexImage2D")

    require("fn pavo_gles2_atlas_preflight(" in patcher
            and "pub(crate) fn preflight_atlas(" in patcher,
            "Rust native binding must expose the preflight method")
    require("if \"fn pavo_gles2_atlas_preflight(\" not in existing_rust" in patcher
            and "if \"pub(crate) fn preflight_atlas(\" not in existing_rust" in patcher,
            "patcher must upgrade existing generated gles2_native.rs idempotently")
    require("const MAX_GLES2_PACKED_ATLAS_BYTES: usize = 2 * 1024 * 1024;" in patcher
            and "const MAX_GLES2_ATLAS_PEAK_BYTES: usize = 68 * 1024 * 1024 + 1024;" in patcher,
            "Rust and native memory ceilings must agree")
    rust_preflight = patcher.index("self.renderer.preflight_atlas(")
    rust_init = patcher.rfind("pub(crate) fn initialize(", 0, rust_preflight)
    raw_reserve = patcher.index("cached_sprites.try_reserve_exact(sprite_pixels.len())", rust_init)
    raw_copy = patcher.index("cached_sprites.extend_from_slice(sprite_pixels)", rust_init)
    native_init = patcher.index("self.renderer.initialize(generation, sprite_pixels", rust_init)
    require(rust_preflight < raw_reserve < raw_copy < native_init,
            "Rust preflight must run before recovery-copy allocation and native atlas materialization")
    require("sprite_pixels.len().checked_mul(2)" in patcher
            and "packed_atlas_bytes.checked_mul(2)" in patcher
            and "lightmap.len().checked_mul(3)" in patcher,
            "peak accounting must include raw source/recovery, packed CPU/GPU and three lightmaps")
    require("self.initialized || self.cached_assets.is_some()" in patcher
            and "refusing overlapping PackResources generations" in patcher,
            "Rust must fail closed instead of overlapping atlas generations")

    tests = (ROOT / "tools/test_android5_gles2_atlas_memory.py").read_text(encoding="utf-8")
    require("def packed_within_budget(" in tests
            and "test_packed_cap_under_exact_and_over" in tests
            and "test_sprite16_gutters_and_multilayer_grid" in tests
            and "test_raw_packed_gpu_and_recovery_copies_fit_peak_cap" in tests,
            "regression tests must cover gutters, multilayer layout and under/exact/over boundaries")

    print("PASS: packed atlas layout, raw/CPU/GPU peak accounting, early preflight and replacement fail-closed")


if __name__ == "__main__":
    main()
