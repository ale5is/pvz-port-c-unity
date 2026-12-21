#!/usr/bin/env python3
"""Positive and negative source-contract fixtures for the rain/snow GLES2 pass."""

from __future__ import annotations

import argparse
import importlib.util
import shutil
import tempfile
from pathlib import Path


CHECKER_PATH = Path(__file__).with_name("gles2-weather-pass-check.py")
SPEC = importlib.util.spec_from_file_location("gles2_weather_pass_check", CHECKER_PATH)
if SPEC is None or SPEC.loader is None:
    raise RuntimeError("cannot load GLES2 weather checker")
CHECKER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(CHECKER)


def copy_fixture(source_root: Path, upstream_root: Path, fixture_root: Path) -> tuple[Path, Path]:
    repo_copy = fixture_root / "repo"
    upstream_copy = fixture_root / "upstream"
    for relative in CHECKER.REPO_FILES:
        source = source_root / relative
        target = repo_copy / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
    for relative in CHECKER.UPSTREAM_FILES:
        source = upstream_root / relative
        target = upstream_copy / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
    return repo_copy, upstream_copy


def mutate_and_expect_failure(repo_root: Path, upstream_root: Path, relative: str,
                              old: str, new: str, expected: str) -> None:
    path = (repo_root if not relative.startswith("upstream/") else upstream_root) / (
        relative.removeprefix("upstream/") if relative.startswith("upstream/") else relative
    )
    original = path.read_text(encoding="utf-8")
    if old not in original:
        raise AssertionError(f"fixture mutation anchor missing in {relative}: {old!r}")
    changed = original.replace(old, new)
    if changed == original:
        raise AssertionError(f"fixture mutation did not change {relative}: {old!r}")
    path.write_text(changed, encoding="utf-8")
    try:
        errors = CHECKER.check(repo_root, upstream_root)
        if not any(expected in error for error in errors):
            raise AssertionError(f"checker missed {relative} mutation; expected {expected!r}, got {errors!r}")
    finally:
        path.write_text(original, encoding="utf-8")


def run(repo_root: Path, upstream_root: Path) -> None:
    errors = CHECKER.check(repo_root, upstream_root)
    if errors:
        raise AssertionError("positive weather source contract failed:\n" + "\n".join(errors))

    with tempfile.TemporaryDirectory(prefix="gles2-weather-contract-") as temp:
        fixture_repo, fixture_upstream = copy_fixture(repo_root, upstream_root, Path(temp))
        cases = (
            ("patches/horizon-078/gles2-native-build.py",
             "self.renderer.upload_hud_patches(&frame_hud)?;", "// shared HUD atlas preupload disconnected",
             "Frame v1 glyph/animation atlas patches before shared-atlas sampling and framebuffer clear"),
            ("patches/horizon-078/gles2-native-build.py",
             "self.renderer.prepare_weather(&self.weather_scratch)?;", "// weather prepare disconnected",
             "Rust Frame v1 weather consumer"),
            ("patches/horizon-078/gles2-native-build.py",
             "if !native_mvp.iter().all(|value| value.is_finite())\n            || !native_fog_color.iter().all(|value| value.is_finite())",
             "// MVP validation removed",
             "pre-clear Runtime MVP/fog validation"),
            ("upstream/crates/horizon-client/src/android/gles2_egl.rs",
             "if !native_mvp.iter().all(|value| value.is_finite())\n            || !native_fog_color.iter().all(|value| value.is_finite())",
             "// generated Runtime MVP validation removed",
             "generated Runtime pre-clear MVP/fog validation"),
            ("patches/horizon-078/gles2-native-build.py",
             "time[0] + animation[1]", "time[0]", "Rust Frame v1 weather consumer"),
            ("tools/gles2-hud-prototype/app/src/main/cpp/gles2_weather_renderer.cpp",
             "fract(v_uv)", "fract(v_rect.xy)", "fract(v_uv)"),
            ("tools/gles2-hud-prototype/app/src/main/cpp/gles2_weather_renderer.cpp",
             "max(linear_fog(v_spherical", "min(linear_fog(v_spherical", "max(linear_fog(v_spherical"),
            ("upstream/crates/horizon-client-render/src/gfx.rs",
             "hud.atlas_texture = Some(atlas.clone());", "hud.atlas_texture = None;", "shared entity atlas identity"),
            ("patches/horizon-078/gles2-native-build.py",
             "self.renderer.draw_weather(&native_mvp, &native_fog_color, &native_fog_range)?;",
             "// weather draw disconnected", "weather after translucent particles"),
            ("patches/horizon-078/gles2-native-build.py",
             "horizon_client_render::dynamic_light::level_at(position, dynamic_lights) * 16.0",
             "0.0", "Rust Frame v1 weather consumer"),
            ("patches/horizon-078/gles2-native-build.py",
             "self.update_lightmap(generation, &frame_lightmap)?;",
             "// lightmap upload moved after clear", "Rust Frame v1 weather consumer"),
            ("tools/gles2-hud-prototype/app/src/main/cpp/gles2_weather_renderer.cpp",
             "color *= v_light_color;", "color *= vec4(1.0);", "native weather GLSL/state/lifecycle"),
            ("tools/gles2-hud-prototype/app/src/main/cpp/gles2_weather_renderer.h",
             "sizeof(Gles2WeatherVertex) == 56", "sizeof(Gles2WeatherVertex) == 48", "native weather renderer header"),
            ("patches/horizon-078/gles2-native-build.py",
             '.file(native.join("gles2_weather_renderer.cpp"))', "// weather C++ not compiled",
             "Rust Frame v1 weather consumer"),
            ("tools/gles2-hud-prototype/app/src/main/cpp/CMakeLists.txt",
             "    gles2_weather_renderer.cpp\n", "", "native CMake HUD/weather compilation sources"),
            ("tools/gles2-hud-prototype/app/src/main/cpp/horizon_gles2_bridge.cpp",
             "handle->weather_renderer.abandon_context();", "// abandon disconnected", "abandon_context"),
            ("tools/gles2-hud-prototype/app/src/main/cpp/gles2_weather_renderer.cpp",
             "glDisable(GL_STENCIL_TEST);", "// stencil not disabled", "glDisable(GL_STENCIL_TEST)"),
            ("tools/gles2-hud-prototype/app/src/main/cpp/gles2_weather_renderer.cpp",
             "GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA, GL_ONE, GL_ONE_MINUS_SRC_ALPHA",
             "GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA, GL_ZERO, GL_ONE",
             "native weather GLSL/state/lifecycle"),
            ("tools/gles2-hud-prototype/app/src/main/cpp/horizon_gles2_bridge.cpp",
             "handle->hud_renderer.shared_entity_atlas_texture(),\n            handle->hud_renderer.shared_entity_atlas_width()",
             "handle->renderer.lightmap_texture(),\n            handle->hud_renderer.shared_entity_atlas_width()",
             "entity draw shared-atlas arguments"),
            ("tools/gles2-hud-prototype/app/src/main/cpp/gles2_terrain_renderer.cpp",
             "atlas_override ? atlas_override : atlas_texture_", "atlas_texture_",
             "entity renderer shared atlas sampling"),
            ("tools/gles2-hud-prototype/app/src/main/cpp/gles2_hud_renderer.cpp",
             "GL_CLAMP_TO_EDGE, GL_NEAREST", "GL_CLAMP_TO_EDGE, GL_LINEAR",
             "actual shared entity atlas upload/filter"),
            ("patches/horizon-078/gles2-frame-v1-hud-check.py",
             "self.renderer.upload_hud_patches(&frame_hud)?;", "// shared atlas preupload disconnected",
             "Frame v1 HUD patch preupload before world sampling"),
            ("patches/horizon-078/gles2-frame-v1-hud-check.py",
             "frame_hud.patches.clear();", "// HUD draw would upload after world passes",
             "Frame v1 HUD patch preupload before world sampling"),
            ("upstream/crates/horizon-client/src/android/gles2_egl.rs",
             "// Detect and restore a lost EGL context before deciding whether the\n        // unchanged cloud key still has a resident VBO.\n        self.ensure_context_current()?;",
             "// Detect and restore a lost EGL context before deciding whether the\n        // unchanged cloud key still has a resident VBO.\n        // EGL context check removed",
             "EGL context must be checked before sprite-animation and cloud/HUD GPU preparation"),
            ("patches/horizon-078/renderer-gles2-game-backend.py",
             "if !mesh_rebuilt && !self.needs_upload(generation) {",
             "if true {", "host-testable clouds module VBO generation residency and real-mesh regression"),
            ("patches/horizon-078/renderer-gles2-game-backend.py",
             "pub struct CloudVboResidency", "struct CloudVboResidency",
             "host-testable clouds module VBO generation residency and real-mesh regression"),
            ("patches/horizon-078/renderer-gles2-game-backend.py",
             "assert!(!rebuilt, \"the real Gles2Mesh retains its same-key CPU geometry\");",
             "// same-key CPU mesh behavior not exercised",
             "host-testable clouds module VBO generation residency and real-mesh regression"),
            ("patches/horizon-078/renderer-gles2-game-backend.py",
             "assert!(!residency.is_ready(11));",
             "assert!(residency.is_ready(11));",
             "host-testable clouds module VBO generation residency and real-mesh regression"),
            ("patches/horizon-078/gles2-native-build.py",
             "cloud_vbo: horizon_client_render::clouds::CloudVboResidency,",
             "cloud_vbo: CloudVboResidency,", "Runtime cloud VBO residency callsites"),
            ("patches/horizon-078/gles2-native-build.py",
             "self.cloud_vbo.draw_if_ready(self.context_generation, || {",
             "self.renderer.draw_clouds(", "Runtime cloud VBO residency callsites"),
            ("upstream/crates/horizon-client/src/android/gles2_egl.rs",
             "self.cloud_vbo.abandon_context();\n        if let Some(assets)",
             "if let Some(assets)", "cloud VBO context-loss invalidation"),
            ("upstream/crates/horizon-client/src/android/gles2_egl.rs",
             "self.cloud_vbo.abandon_context();\n        }\n        if self.initialized",
             "}\n        if self.initialized", "resume cloud VBO invalidation"),
        )
        for case in cases:
            mutate_and_expect_failure(fixture_repo, fixture_upstream, *case)

    print(f"PASS: rain/snow source contract and {len(cases)} negative disconnection/resource/shader/order/lifecycle fixtures")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo-root", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--upstream-root", type=Path)
    args = parser.parse_args()
    repo_root = args.repo_root.resolve()
    upstream_root = (args.upstream_root or repo_root / "upstream/horizon-078").resolve()
    run(repo_root, upstream_root)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
