#!/usr/bin/env python3
"""Contract tests for the single-call native C++ Frame v1 GLES2 consumer."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def require(source: str, marker: str, label: str) -> None:
    if marker not in source:
        raise SystemExit(f"FAIL: {label}: missing {marker!r}")


def ordered(source: str, markers: tuple[str, ...], label: str) -> None:
    positions = [source.find(marker) for marker in markers]
    if any(position < 0 for position in positions) or positions != sorted(positions):
        raise SystemExit(f"FAIL: {label}: required native pass order is incomplete or out of order")


def main() -> None:
    cpp = (ROOT / "tools/gles2-hud-prototype/app/src/main/cpp/horizon_gles2_bridge.cpp").read_text()
    header = (ROOT / "tools/gles2-hud-prototype/app/src/main/cpp/horizon_gles2_bridge.h").read_text()
    frame_header = (ROOT / "tools/gles2-hud-prototype/app/src/main/cpp/horizon_gles2_frame_v1.h").read_text()
    abi_generator = (ROOT / "patches/horizon-078/renderer-frame-v1-abi.py").read_text()
    native_build = (ROOT / "patches/horizon-078/gles2-native-build.py").read_text()

    require(frame_header, "struct alignas(8) PavoGles2FrameV1Derived", "C++ derived ABI")
    require(abi_generator, "pub struct PavoGles2FrameV1Derived", "Rust derived ABI")
    require(header, "pavo_gles2_submit_frame_v1(", "C++ submit declaration")
    require(cpp, 'extern "C" int pavo_gles2_submit_frame_v1(', "C++ submit implementation")
    require(native_build, "fn pavo_gles2_submit_frame_v1(", "Rust submit FFI")
    require(native_build, "pub(crate) fn submit_frame_v1(", "Rust submit wrapper")

    submit_start = cpp.find('extern "C" int pavo_gles2_submit_frame_v1(')
    submit_end = cpp.find('\nextern "C" ', submit_start + 20)
    if submit_start < 0:
        raise SystemExit("FAIL: native submit function is missing")
    submit = cpp[submit_start:submit_end if submit_end > submit_start else len(cpp)]
    ordered(submit, (
        "FrameViewV1 view;",
        "view.bind(frame, derived->window_generation)",
        "view.read_all_fields(",
        "validate_frame_v1_derived(",
        "prepare_frame_v1_resources(",
        "glClear(",
        "pavo_gles2_draw_sections(",
        "pavo_gles2_draw_hud(",
    ), "preflight, prepare, clear and draw ordering")

    runtime_start = native_build.find("pub(crate) fn render_terrain_and_hud(")
    runtime_end = native_build.find("pub(crate) fn update_lightmap(", runtime_start)
    if runtime_start < 0 or runtime_end < 0:
        raise SystemExit("FAIL: Rust frame runtime is missing")
    runtime = native_build[runtime_start:runtime_end]
    require(runtime, "self.renderer.submit_frame_v1(", "single native frame submission")
    if "self.renderer.validate_frame_v1(" in runtime:
        raise SystemExit("FAIL: Rust still decodes the 71 Frame v1 field views")
    if "pavo_gles2_frame_v1_read_fields(" in native_build:
        raise SystemExit("FAIL: Rust FFI still exposes the old per-frame field-view call")
    if "self.begin_frame(generation" in runtime:
        raise SystemExit("FAIL: Rust clears the back buffer before native Frame v1 preflight")
    require(runtime, "self.present(generation)", "EGL swap remains in Rust after native submit")

    ordered(submit, (
        "pavo_gles2_draw_title_panorama(",
        "pavo_gles2_draw_sky_background(",
        "pavo_gles2_draw_stars(",
        "pavo_gles2_draw_celestial_batch(",
        "pavo_gles2_draw_sections(",
        "pavo_gles2_draw_entity_batch(",
        "pavo_gles2_draw_clouds(",
        "pavo_gles2_draw_weather(",
        "pavo_gles2_draw_border(",
        "pavo_gles2_draw_screen_quads(",
        "pavo_gles2_draw_hud(",
    ), "vanilla pass ordering")

    print("Android 5 native Frame v1 consumer contract: PASS")


if __name__ == "__main__":
    main()
