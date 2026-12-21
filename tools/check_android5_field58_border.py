from pathlib import Path
import sys


REPO = Path(__file__).resolve().parents[1]
ROOT = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else REPO / "upstream/horizon-078"
NATIVE = ROOT / "crates/horizon-android/gles2-native"
blockers = []


def read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except OSError as error:
        blockers.append(f"Missing field58 input {path}: {error}")
        return ""


def require(source: str, markers: tuple[str, ...], description: str) -> None:
    for marker in markers:
        if marker not in source:
            blockers.append(f"{description} is missing {marker}")


runtime = read(ROOT / "crates/horizon-client/src/android/gles2_egl.rs")
native_rs = read(ROOT / "crates/horizon-android/gles2_native.rs")
frame_api = read(ROOT / "crates/horizon-client-render/src/gles2_frame_v1.rs")
build_rs = read(ROOT / "crates/horizon-android/build.rs")
border_cpp = read(NATIVE / "gles2_border_renderer.cpp")
border_header = read(NATIVE / "gles2_border_renderer.h")
bridge_cpp = read(NATIVE / "horizon_gles2_bridge.cpp")
bridge_header = read(NATIVE / "horizon_gles2_bridge.h")
frame_header = read(NATIVE / "horizon_gles2_frame_v1.h")
game_backend = read(REPO / "patches/horizon-078/game/gles2_game_backend.rs")
abi_patcher = read(REPO / "patches/horizon-078/renderer-frame-v1-abi.py")
native_patcher = read(REPO / "patches/horizon-078/gles2-native-build.py")
cpp_test = read(REPO / "tools/gles2-hud-prototype/app/src/test/cpp/horizon_gles2_frame_v1_test.cpp")
cmake = read(REPO / "tools/gles2-hud-prototype/app/src/main/cpp/CMakeLists.txt")
shader_checker = read(REPO / "tools/check_gles2_border_shaders.py")
live_checker = read(REPO / "tools/check_android5_live_renderer_integration.py")
workflow = read(REPO / ".github/workflows/pavohorizon-078-android22-diagnostic.yml")

require(game_backend, (
    "&pack.forcefield.2", "pack.forcefield.0", "pack.forcefield.1",
    "if self.improved_transparency", "Native GLES2 does not support Improved Transparency (OIT)",
    "if self.hdr_enabled", "Native GLES2 currently supports SDR only",
), "GLES2 Game backend forcefield handoff / pre-clear rejection")

require(runtime, (
    "forcefield_mips: Arc<[u8]>", "forcefield_width: u32", "forcefield_height: u32",
    "forcefield_levels: u32", "fn forcefield_mip_chain(",
    "horizon_client_render::mipmap::generate(",
    "forcefield_chain_matches_the_vanilla_linear_light_and_alpha_generator",
    "forcefield_mips.len().checked_mul(3)?", "forcefield_pixels.len()",
    "MAX_GLES2_ATLAS_PEAK_BYTES", "assets.forcefield_levels",
    "&assets.forcefield_mips, assets.forcefield_width, assets.forcefield_height,",
), "Runtime forcefield retention, mip generation and EGL recovery")
if runtime.count("self.renderer.initialize_border(") < 3:
    blockers.append("Runtime must initialize the retained forcefield texture on initial load, EGL recovery and resume")
prepare_at = runtime.find("self.renderer.prepare_border(&border.vertices, border.rebuilt)?;")
clear_at = runtime.find("self.begin_frame(generation, frame_clear)?", prepare_at)
weather_at = runtime.find("self.renderer.draw_weather(", clear_at)
draw_at = runtime.find("self.renderer.draw_border(", weather_at)
see_through_at = runtime.find("&frame_see_through", draw_at)
if not (0 <= prepare_at < clear_at < weather_at < draw_at < see_through_at):
    blockers.append("Runtime must prepare border VBO before clear and draw after weather before see-through")
if "world-border geometry yet" in native_rs or "world-border geometry yet" in runtime:
    blockers.append("The obsolete field58 unsupported gate remains installed")

require(native_rs, (
    "pub(crate) struct FrameV1Border", "pub(crate) fn decode_frame_v1_border(",
    "field.field_id != 58", "field.value_type != 35", "field.element_type != 35",
    "field.element_stride != 364", "gles2_frame_v1::decode_border_draw(bytes, field.element_count)",
    "pub(crate) fn initialize_border(", "pub(crate) fn prepare_border(",
    "pub(crate) fn draw_border(",
), "Native typed field58 decoder and Runtime bridge")
require(frame_api, (
    "pub fn decode_border_draw(", "fn validate_border_arena(",
    "typed_border_decoder_preserves_vertex_transforms_and_ordered_sides",
    "offset != 368", "bytes[364..368].iter().any(|byte| *byte != 0)",
), "Host-testable Frame v1 border wire decoder")
require(abi_patcher, (
    "OPTIONAL_BORDER_DRAW",
    "decode_border_draw(", "typed_border_decoder_preserves_vertex_transforms_and_ordered_sides",
), "Frame v1 border schema and decoder generator")

require(border_cpp, (
    "kBorderVertexShader", "kBorderFragmentShader", "varying highp vec2 v_uv;",
    "glGetShaderPrecisionFormat(GL_FRAGMENT_SHADER, GL_HIGH_FLOAT", "highp_precision < 20",
    "highp_range[1] < 10", "GL_REPEAT", "GL_LINEAR_MIPMAP_LINEAR", "GL_NEAREST",
    "glTexImage2D(GL_TEXTURE_2D, static_cast<GLint>(level)",
    "glBufferData(GL_ELEMENT_ARRAY_BUFFER, sizeof(indices), indices, GL_STATIC_DRAW)",
    "glBufferSubData(GL_ARRAY_BUFFER, 0, 16 * 5 * sizeof(float), vertices)",
    "glBlendFuncSeparate(GL_SRC_ALPHA, GL_ONE, GL_ONE, GL_ZERO)", "glDepthFunc(GL_GEQUAL)",
    "glDepthMask(GL_TRUE)", "glDisable(GL_CULL_FACE)", "glPolygonOffset(3.0f, 3.0f)",
    "glDepthRangef(0.0f, 1.0f)", "BorderDrawState state;",
    "glGetIntegerv(GL_UNPACK_ALIGNMENT, &unpack_alignment_)",
    "glPixelStorei(GL_UNPACK_ALIGNMENT, 4)",
    "glPixelStorei(GL_UNPACK_ALIGNMENT, unpack_alignment_)",
    "void Gles2BorderRenderer::abandon_context()", "Border reinitialize",
), "Dedicated GLES2 border renderer and GL state/resource lifecycle")
if "glGenerateMipmap(GL_TEXTURE_2D)" in border_cpp or "varying mediump vec2 v_uv;" in border_cpp:
    blockers.append("Border texture must use the exact vanilla mip chain and highp UV interpolation")
require(border_header, (
    "class Gles2BorderRenderer", "static_assert(sizeof(Gles2BorderTransforms) == 32)",
    "bool initialize(", "bool prepare(", "bool draw(", "void release()", "void abandon_context()",
), "Native border renderer interface")
require(bridge_cpp, (
    "pavo_gles2_initialize_border", "pavo_gles2_prepare_border", "pavo_gles2_draw_border",
    "handle->border_renderer.release()", "handle->border_renderer.abandon_context()",
), "Native bridge border lifecycle")
require(bridge_header, (
    "pavo_gles2_initialize_border", "pavo_gles2_prepare_border", "pavo_gles2_draw_border",
), "Native bridge border declarations")
require(frame_header, (
    "validate_border_arena", "offset != 368u", "b[364] || b[365] || b[366] || b[367]",
    "std::uint32_t seen = 0u;", "(seen & (1u << side))", "side >= 4u",
), "C++ FrameView field58 arena validator")
require(cpp_test, (
    "border_arena", "duplicate_sides", "unaligned_offset", "noncanonical_gap", "dirty_border_padding",
), "C++ field58 validator fixtures")
require(build_rs, (
    'native.join("gles2_border_renderer.cpp")', '"gles2_border_renderer.h"',
), "Android native build integration")
require(native_patcher, (
    '"gles2_border_renderer.h"', '"gles2_border_renderer.cpp"',
    '.file(native.join("gles2_border_renderer.cpp"))',
    "Frame v1 border field has an invalid ID, type, or stride",
), "Native source copy, compilation and Cargo rerun tracking")
require(cmake, 'gles2_border_renderer.cpp', "Prototype native CMake integration")
require(shader_checker, (
    "kBorderVertexShader", "kBorderFragmentShader", "glslangValidator", "varying highp vec2 v_uv;",
), "Host GLES2 border shader compiler check")
require(live_checker, (
    "Frame 58 source resource handoff", "fragment highp capability preflight",
    "pixel unpack state capture", "draw after weather but before see-through text",
), "Full live-renderer field58 integration checker")
require(workflow, (
    "Verify and host-test the Frame v1 field58 world-border pass",
    "cargo test -p horizon-client-render --lib gles2_frame_v1::tests",
    "-fsyntax-only \"$NATIVE/gles2_border_renderer.cpp\"",
    "horizon_gles2_frame_v1_test.cpp", "check_gles2_border_shaders.py",
), "CI host Rust/C++/shader tests")

if blockers:
    print("FAIL: Frame v1 field58 world-border pass is incomplete")
    for blocker in blockers:
        print(f" - {blocker}")
    raise SystemExit(1)

print("PASS: Frame v1 field58 resource retention, typed ABI, GLES2 renderer, context recovery, pass order and host-test wiring")
