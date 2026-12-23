#!/usr/bin/env python3
"""Verify bounded Frame v1 field-44 dynamic and field-45 colored GLES2 lighting."""
import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from android5_glsl_contract import prepare_fragment_shader, prepare_precision_shader

repo = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser()
parser.add_argument("upstream_root", type=Path)
parser.add_argument("--require-glslang", action="store_true")
args = parser.parse_args()
root = args.upstream_root.resolve()


def read(base: Path, relative: str) -> str:
    path = base / relative
    if not path.is_file():
        raise SystemExit(f"BLOCKED: required colored-light source is missing: {path}")
    return path.read_text(encoding="utf-8")


def raw_glsl(source: str, name: str) -> str:
    match = re.search(
        rf"const char\s*\*\s*{re.escape(name)}\s*=\s*R\"GLSL\((.*?)\)GLSL\";",
        source,
        re.DOTALL,
    )
    if not match:
        raise SystemExit(f"BLOCKED: cannot extract GLES2 shader {name}")
    shader = match.group(1).strip()
    return shader if shader.startswith("#version") else "#version 100\n" + shader + "\n"


abi_generator = read(repo, "patches/horizon-078/renderer-frame-v1-abi.py")
wire_schema = json.loads(read(repo, "patches/horizon-078/android5-frame-v1-wire-schema.json"))
source_map = read(repo, "patches/horizon-078/android5-migration-source-map.json")
native_generator = read(repo, "patches/horizon-078/gles2-native-build.py")
weather_check = read(repo, "patches/horizon-078/gles2-weather-pass-check.py")
abi = read(root, "crates/horizon-client-render/src/gles2_frame_v1.rs")
terrain_wgsl = read(root, "crates/horizon-client-render/src/terrain.wgsl")
entity_wgsl = read(root, "crates/horizon-client-render/src/entity.wgsl")
native = read(root, "crates/horizon-android/gles2_native.rs")
egl = read(root, "crates/horizon-client/src/android/gles2_egl.rs")
terrain_h = read(root, "crates/horizon-android/gles2-native/gles2_terrain_renderer.h")
terrain_cpp = read(root, "crates/horizon-android/gles2-native/gles2_terrain_renderer.cpp")
frame_abi_h = read(root, "crates/horizon-android/gles2-native/horizon_gles2_frame_v1.h")
bridge_h = read(root, "crates/horizon-android/gles2-native/horizon_gles2_bridge.h")
bridge_cpp = read(root, "crates/horizon-android/gles2-native/horizon_gles2_bridge.cpp")
template_h = read(repo, "tools/gles2-hud-prototype/app/src/main/cpp/gles2_terrain_renderer.h")
template_cpp = read(repo, "tools/gles2-hud-prototype/app/src/main/cpp/gles2_terrain_renderer.cpp")
template_frame_abi_h = read(repo, "tools/gles2-hud-prototype/app/src/main/cpp/horizon_gles2_frame_v1.h")
template_bridge_h = read(repo, "tools/gles2-hud-prototype/app/src/main/cpp/horizon_gles2_bridge.h")
template_bridge_cpp = read(repo, "tools/gles2-hud-prototype/app/src/main/cpp/horizon_gles2_bridge.cpp")
colored_light_test = read(repo, "tools/gles2-hud-prototype/app/src/test/cpp/gles2_colored_light_policy_test.cpp")
dynamic_light_test = read(repo, "tools/gles2-hud-prototype/app/src/test/cpp/gles2_dynamic_light_contract_test.cpp")
frame_abi_test = read(repo, "tools/gles2-hud-prototype/app/src/test/cpp/horizon_gles2_frame_v1_test.cpp")
rust_fixture_test = read(repo, "tools/gles2-hud-prototype/app/src/test/cpp/horizon_gles2_frame_v1_rust_fixture_test.cpp")
shader_contract_test = read(repo, "tools/test_android5_colored_light_shader_contract.py")
read(root, "crates/horizon-android/gles2-native/gles2_lightning_batch_contract.h")
read(root, "crates/horizon-android/gles2-native/gles2_terrain_partition.h")

blockers = []

field45 = next((field for field in wire_schema.get("fields", []) if field.get("id") == 45), None)
if not field45 or field45.get("max_count") != 16:
    blockers.append("Frame v1 field 45 wire schema must bound colored_lights to max_count=16")
field44 = next((field for field in wire_schema.get("fields", []) if field.get("id") == 44), None)
if not field44 or field44.get("max_count") != 16:
    blockers.append("Frame v1 field 44 wire schema must bound dynamic_lights to max_count=16")
field46 = next((field for field in wire_schema.get("fields", []) if field.get("id") == 46), None)
if not field46 or field46.get("max_count") != 32:
    blockers.append("Frame v1 field 46 wire schema must bound emissive_layers to max_count=32")
if "rejects frames with dynamic or colored lights" in source_map:
    blockers.append("Migration source map still incorrectly rejects Frame v1 field 45 colored lights")
if "field-45 colored lights are consumed independently" not in source_map:
    blockers.append("Migration source map does not document the field-44 weather / field-45 colored-light split")
for field_id in (44, 45, 46):
    field = next((item for item in wire_schema.get("fields", []) if item.get("id") == field_id), None)
    if not field or field.get("optional") is not False or field.get("empty_count_means_none") is not False:
        blockers.append(f"Frame v1 slice field {field_id} must preserve the required empty-slice contract")

for label, source in (("Frame v1 generator", abi_generator), ("generated Frame v1 ABI", abi)):
    for marker in (
        "decode_colored_lights_into",
        "STRIDE: usize = 32",
        "crate::dynamic_light::MAX",
        "0.25..=16.0",
        "colored_light_decoder_preserves_camera_relative_vec4_pairs_without_allocating",
        "colored_light_decoder_rejects_wrong_stride_oversized_count_and_invalid_values",
    ):
        if marker not in source:
            blockers.append(f"{label} is missing the bounded field-45 decoder contract: {marker}")
if (
    "fn preflight_colored_light_count(count: usize)" not in abi_generator
    or "preflight_colored_light_count(frame.colored_lights.len())?" not in abi_generator
    or "colored_light_encoder_accepts_sixteen_and_rejects_seventeen" not in abi_generator
    or "let colored_lights = [[" not in abi_generator
    or "colored_lights: &colored_lights" not in abi_generator
):
    blockers.append("Frame v1 encoder does not reject more than 16 colored-light records")
if (
    "preflight_colored_light_count(frame.colored_lights.len())?" not in abi
    and "if frame.colored_lights.len() > crate::dynamic_light::MAX" not in abi
):
    blockers.append("Generated Frame v1 encoder does not reject more than 16 colored-light records")
for marker in (
    "pub light_color: [f32; 4],",
    "std::mem::size_of::<Gles2WeatherVertex>() == 56",
    "std::mem::offset_of!(Gles2WeatherVertex, light_color) == 40",
    "fn weather_vertex_light_color(",
    "dynamic_light::level_at(position, dynamic_lights)",
    "lightmap: &[u8; 16 * 16 * 4]",
    "light_color: weather_vertex_light_color(position, sky_light, block_light, dynamic_lights, lightmap)?",
):
    if marker not in native:
        blockers.append("Rust field-44 weather lightmap bridge is missing " + marker)
if "Frame v1 dynamic block lights are active" in native:
    blockers.append("Rust field-44 weather decoder still rejects dynamic block lights")

for label, source, markers in (
    ("WGPU terrain shader", terrain_wgsl, (
        "fn native_colored_light(pos: vec3<f32>) -> vec3<f32>",
        "rgb += color.rgb * max(0.0, 1.0 - distance(pos, at.xyz) / at.w) * color.a;",
        "out.color = vec4(min(out.color.rgb + color.rgb * native_colored_light(pos), vec3(1.0)), out.color.a);",
    )),
    ("WGPU entity shader", entity_wgsl, (
        "fn dynamic_block_light(pos: vec3<f32>) -> f32",
        "level = max(level, l.w - distance(pos, l.xyz));",
        "let l = vec2(max(f32(light.y), dynamic_block_light(position)), f32(light.x));",
        "fn native_colored_light(pos: vec3<f32>) -> vec3<f32>",
        "out.light_color = vec4(min(out.light_color.rgb + native_colored_light(position), vec3(1.0)), out.light_color.a);",
        "@fragment fn fs_entity_shadow(in: Out) -> @location(0) vec4<f32>",
        "color *= in.light_color;",
    )),
):
    for marker in markers:
        if marker not in source:
            blockers.append(f"{label} is missing its field-45 lighting contract: {marker}")
unlit_match = re.search(r"let unlit = (.*?);", entity_wgsl, re.DOTALL)
if not unlit_match or "overlay == 14u" in unlit_match.group(1):
    blockers.append("WGPU entity overlay 14 must remain lit by field 45, not classified as unlit")

for label, source in (("native Rust generator", native_generator), ("generated native Rust bridge", native)):
    for marker in (
        "decode_frame_v1_colored_lights_into",
        "frame_v1_field_bytes(field, 45, 32)",
        "pavo_gles2_set_colored_lights",
        "lights.as_ptr().cast::<f32>()",
    ):
        if marker not in source:
            blockers.append(f"{label} is missing the field-45 native bridge: {marker}")
for marker in (
    "decode_frame_v1_dynamic_lights",
    "pavo_gles2_set_dynamic_lights",
    "dynamic_lights_are_valid",
):
    if marker not in native_generator and marker not in native:
        blockers.append("Frame v1 field-44 native terrain-light bridge is missing " + marker)
for marker in ("gles2_lightning_batch_contract.h", "gles2_terrain_partition.h"):
    if marker not in native_generator:
        blockers.append("Android native source-copy manifest is missing a required header: " + marker)

for marker in (
    "let mut frame_colored_lights = [[[0.0f32; 4]; 2]; horizon_client_render::dynamic_light::MAX];",
    "decode_frame_v1_colored_lights_into(",
    "native_frame_fields.field(45)?, &mut frame_colored_lights",
    "self.renderer.set_colored_lights(&frame_colored_lights[..frame_colored_light_count])?;",
):
    if marker not in egl and marker not in native_generator:
        blockers.append("Runtime field-45 staging or field-46 fail-closed guard is missing: " + marker)
decode_at = egl.find("decode_frame_v1_colored_lights_into(")
set_at = egl.find("self.renderer.set_colored_lights(")
clear_at = egl.find("self.begin_frame(", set_at)
if decode_at < 0 or set_at < 0 or clear_at < 0 or not decode_at < set_at < clear_at:
    blockers.append("Frame v1 field 45 must decode and copy into native fixed storage before begin_frame clears the surface")
if "native_frame_fields.field(45)?.element_count != 0" in egl:
    blockers.append("Runtime still rejects non-empty Frame v1 field 45")

for label, source in (("native renderer header", terrain_h), ("native renderer template", template_h)):
    for marker in (
        "kMaxDynamicLights = 16",
        "set_dynamic_lights(const float* records, std::size_t count)",
        "decode_gles2_dynamic_light_records(",
        "dynamic_lights_",
        "dynamic_light_count_",
        "dynamic_lights_revision_",
    ):
        if marker not in source:
            blockers.append(f"{label} is missing fixed-capacity field-44 terrain-light storage: {marker}")
    for marker in (
        "kMaxColoredLights = 16",
        "set_colored_lights(const float* records, std::size_t count)",
        "decode_gles2_colored_light_records(",
        "record[3] < 0.25f || record[3] > 16.0f",
        "colored_light_position_radius_",
        "colored_light_color_intensity_",
        "colored_lights_revision_",
    ):
        if marker not in source:
            blockers.append(f"{label} is missing fixed-capacity field-45 storage: {marker}")

for label, source in (("Frame v1 C++ ABI validator", frame_abi_h), ("Frame v1 C++ ABI template", template_frame_abi_h)):
    for marker in (
        "kMaxFrameV1ColoredLights = 16u",
        "expected_id == 45u && payload.element_count > kMaxFrameV1ColoredLights",
        "expected_id == 45u || expected_id == 46u",
    ):
        if marker not in source:
            blockers.append(f"{label} is missing the empty-collection/max-16 field-45 contract: {marker}")

for label, source in (("native GLES2 renderer", terrain_cpp), ("GLES2 renderer template", template_cpp)):
    for marker in (
        'has_gl_extension(extensions, "GL_OES_standard_derivatives")',
        '"#extension GL_OES_standard_derivatives : enable\\n"',
        '"#define PAVO_NO_STANDARD_DERIVATIVES 1\\n"',
    ):
        if marker not in source:
            blockers.append(f"{label} does not preserve both runtime derivative capability variants: {marker}")
    vertex_shader = raw_glsl(source, "kVertexShader")
    if "varying mediump vec3 v_colored_light;" not in vertex_shader:
        blockers.append(f"{label} shared vertex shader does not export interpolated colored light")
    if label == "native GLES2 renderer":
        budget_markers = (
            "// 93 vectors: 10 core (including crumbling) + 32 colored + 16 dynamic",
            "+ 32 emissive + 3 counts.",
        )
        dynamic_position = "world_position - u_camera_position"
        colored_position = "world_position - u_camera_position"
    else:
        budget_markers = (
            "This stage uses at most 92 vertex-uniform vectors",
            "3 light counts and 9 core vectors",
        )
        dynamic_position = "camera_relative_position"
        colored_position = "camera_relative_position"
    for marker in budget_markers + (
        "uniform int u_dynamic_light_count;",
        "uniform vec4 u_dynamic_lights[16];",
        "native_dynamic_block_light(vec3 camera_relative_position)",
        "light.w - length(camera_relative_position - light.xyz)",
        "return level * 16.0;",
        "if (u_direct_uv < 0.5",
        f"v_light.y = max(v_light.y, native_dynamic_block_light({dynamic_position}));",
        "glUniform4fv(uniforms.dynamic_lights",
        "uniforms.dynamic_lights_revision != dynamic_lights_revision_",
        "decode_gles2_dynamic_light_records(records, count, next)",
    ):
        if marker not in source:
            blockers.append(f"{label} is missing the field-44 terrain dynamic-light path: {marker}")
    for marker in (
        "native_colored_light(vec3 camera_relative_position)",
        "u_colored_light_position_radius[16]",
        "u_colored_light_color_intensity[16]",
        "distance_to_light / position_radius.w",
        "color_intensity.rgb * falloff * color_intensity.a",
        "min(accumulated, vec3(1.0))",
        "vec3 camera_relative_position = world_position - u_camera_position;",
        f"v_colored_light = native_colored_light({colored_position})",
        "glUniform4fv(uniforms.colored_light_position_radius",
        "glUniform4fv(uniforms.colored_light_color_intensity",
        "uniforms.colored_lights_revision != colored_lights_revision_",
        "decode_gles2_colored_light_records(records, count, positions, colors)",
    ):
        if marker not in source:
            blockers.append(f"{label} is missing the field-45 shader/uniform path: {marker}")
    if source.count("light = min(light + v_colored_light, vec3(1.0));") < 2:
        blockers.append(f"{label} must apply colored light in both solid and translucent material fragments")
    if "overlay == 12.0" not in source:
        blockers.append(f"{label} lost the vanilla unlit-overlay exclusions for colored light")
    for overlay in (2, 4, 6, 9, 10, 11, 12):
        if source.count(f"overlay == {overlay}.0") < 2:
            blockers.append(f"{label} lost vanilla unlit overlay {overlay} in solid/translucent fragments")
    shadow_fragment = raw_glsl(source, "kEntityShadowFragmentShader")
    if "varying mediump vec3 v_colored_light;" not in shadow_fragment:
        blockers.append(f"{label} entity-shadow fragment does not receive interpolated colored light")
    if "light = min(light + v_colored_light, vec3(1.0));" not in shadow_fragment:
        blockers.append(f"{label} entity-shadow fragment does not add and clamp colored light to the lightmap")
    if "color.rgb *= light;" not in shadow_fragment:
        blockers.append(f"{label} entity-shadow fragment does not shade shadow color with the combined light")
    if "entity.wgsl::shadow_color" not in shadow_fragment:
        blockers.append(f"{label} entity-shadow fragment is missing its WGPU lighting contract reference")
    if "varying highp vec2 v_fog_distance;" not in vertex_shader or "varying mediump vec2 v_fog_distance;" not in vertex_shader:
        blockers.append(f"{label} must preserve highp/mediump dual fog varyings")
    if "max(length(camera_relative_position.xz), abs(camera_relative_position.y))" not in vertex_shader:
        blockers.append(f"{label} must compute cylindrical fog distance separately from spherical distance")

for label, header, implementation in (
    ("native bridge", bridge_h, bridge_cpp),
    ("bridge template", template_bridge_h, template_bridge_cpp),
):
    if "pavo_gles2_set_colored_lights" not in header or "pavo_gles2_set_colored_lights" not in implementation:
        blockers.append(f"{label} does not expose the field-45 copy operation")
    if "pavo_gles2_set_dynamic_lights" not in header or "pavo_gles2_set_dynamic_lights" not in implementation:
        blockers.append(f"{label} does not expose the field-44 terrain-light copy operation")

if "native_frame_fields.field(45)?.element_count != 0" in weather_check:
    blockers.append("Weather validation must not reject field 45; colored lights are consumed by terrain/entity/entity-shadow shaders")
for marker in ("decode_frame_v1_colored_lights_into(", "self.renderer.set_colored_lights(", "native_frame_fields.field(44)?"):
    if marker not in weather_check:
        blockers.append("Weather contract checker is not aligned with the field-45/field-44 split: " + marker)

for marker in (
    "Gles2DynamicLightDecodeError::TooMany",
    "Gles2DynamicLightDecodeError::MissingRecords",
    "Gles2DynamicLightDecodeError::NonFinite",
    "Gles2DynamicLightDecodeError::InvalidLevel",
    "gles2_dynamic_block_light_level_at({{3.0f, 4.0f, 0.0f}}, lights, 1) == 160.0f",
    "decode_gles2_dynamic_light_records(nullptr, 0, lights)",
    "lights == preserved",
):
    if marker not in dynamic_light_test:
        blockers.append("Host field-44 dynamic-light setter/attenuation test is missing behavior coverage: " + marker)
for marker in (
    "pub(crate) fn dynamic_lights_are_valid(source: &[[f32; 4]]) -> bool",
    "fn entity_converter_rejects_non_finite_dynamic_light_sources()",
    "dynamic_lights_are_valid(&[[0.0, 0.0, 0.0, 15.5]])",
    "dynamic_lights_are_valid(&vec![[0.0, 0.0, 0.0, 15.0]; 17])",
):
    if marker not in native_generator:
        blockers.append("Runtime field-44 preflight does not validate the complete dynamic-light contract: " + marker)

for marker in ("let block = max(f32(light.y), dynamic_block_light(pos));", "return level * 16.0;"):
    if marker not in terrain_wgsl:
        blockers.append("Pinned WGPU terrain dynamic-block-light oracle changed: " + marker)

for marker in (
    "Gles2ColoredLightDecodeError::TooMany",
    "Gles2ColoredLightDecodeError::MissingRecords",
    "Gles2ColoredLightDecodeError::NonFinite",
    "Gles2ColoredLightDecodeError::OutOfRange",
    "decode_gles2_colored_light_records(nullptr, 0, positions, colors)",
    "positions == preserved_positions && colors == preserved_colors",
):
    if marker not in colored_light_test:
        blockers.append("Host colored-light setter-validation test is missing behavior coverage: " + marker)

for marker in (
    "combine_lightmap_and_colored_light",
    "kEntityShadowFragmentShader",
    "light = min(light + v_colored_light, vec3(1.0));",
    "(0.25, 0.75, 1.0)",
):
    if marker not in shader_contract_test:
        blockers.append("CPU reference test is missing the upstream additive/clamped shader contract: " + marker)

for marker in (
    "colored_lights.payload.element_count = 0u",
    "colored_lights.payload.element_count = 16u",
    "colored_lights.payload.element_count = 17u",
    "too_many_colored_lights.error == FrameError::FieldTooLarge",
    "too_many_colored_lights.field_id == 45u",
):
    if marker not in frame_abi_test:
        blockers.append("C++ Frame v1 ABI test is missing field-45 empty/max/overflow coverage: " + marker)

for marker in (
    "fn colored_light_encoder_accepts_sixteen_and_rejects_seventeen",
    "let colored_lights = [[",
    "colored_lights: &colored_lights",
    "const auto& colored_lights = records[44]",
    "expected_colored_light",
):
    if marker not in abi_generator and marker not in rust_fixture_test:
        blockers.append("Rust-to-C++ field-45 encoder fixture is missing: " + marker)

if "MAX_DYNAMIC_LIGHTS: usize = 16" in abi:
    for marker in (
        "fn preflight_dynamic_light_count(count: usize)",
        "preflight_dynamic_light_count(frame.dynamic_lights.len())?",
        "fn dynamic_light_encoder_accepts_sixteen_and_rejects_seventeen",
    ):
        if marker not in abi_generator:
            blockers.append("Frame v1 field-44 encoder is missing its schema-derived count cap: " + marker)
else:
    # The pinned generator version uses the same schema bound as a literal
    # argument to its checked reservation helper; accept that exact upstream
    # implementation as well as the newer named-constant form.
    for marker in (
        "preflight_wire_records(accumulated_payload_bytes, dynamic_light_count, 16)?",
        "let mut dynamic_light_bytes = [0u8; 256];",
        "push_frame_bytes(&mut fields, &mut accumulated_payload_bytes, 44, dynamic_light_count as u32, &dynamic_light_bytes[..dynamic_light_offset])?;",
    ):
        if marker not in abi_generator:
            blockers.append("Frame v1 field-44 encoder/decoder is missing the pinned 16-record bound: " + marker)

if "let mut frame_dynamic_lights_storage = [[0.0f32; 4];" not in egl:
    blockers.append("Runtime must decode Frame v1 field-44 into fixed stack storage")
dynamic_decode_at = egl.find("decode_frame_v1_dynamic_lights_into(")
dynamic_set_at = egl.find("self.renderer.set_dynamic_lights(frame_dynamic_lights)?;")
dynamic_clear_at = egl.find("self.begin_frame(", dynamic_set_at)
if dynamic_decode_at < 0 or dynamic_set_at < 0 or dynamic_clear_at < 0 or not dynamic_decode_at < dynamic_set_at < dynamic_clear_at:
    blockers.append("Frame v1 field 44 must be validated and copied to native terrain uniforms before begin_frame clears the surface")

if blockers:
    for blocker in blockers:
        print("BLOCKED:", blocker)
    raise SystemExit(1)

compiler = shutil.which("c++") or shutil.which("g++")
if args.require_glslang and not compiler:
    raise SystemExit("BLOCKED: a C++17 compiler is required for the field-44 dynamic-light contract test")
dynamic_cpp_test_passed = False
if compiler:
    with tempfile.TemporaryDirectory(prefix="pavo-field44-cpp-") as temporary:
        executable = Path(temporary) / "gles2-dynamic-light-contract-test"
        result = subprocess.run(
            [compiler, "-std=c++17", "-Wall", "-Wextra", "-Werror", "-pedantic",
             "-I", str(repo / "tools/gles2-hud-prototype/app/src/main/cpp"),
             str(repo / "tools/gles2-hud-prototype/app/src/test/cpp/gles2_dynamic_light_contract_test.cpp"),
             "-o", str(executable)], capture_output=True, text=True,
        )
        if result.returncode != 0:
            raise SystemExit("BLOCKED: field-44 dynamic-light C++ contract test did not compile:\n" + result.stdout + result.stderr)
        result = subprocess.run([str(executable)], capture_output=True, text=True)
        if result.returncode != 0:
            raise SystemExit("BLOCKED: field-44 dynamic-light C++ contract test failed:\n" + result.stdout + result.stderr)
        dynamic_cpp_test_passed = True

validator = shutil.which("glslangValidator")
if args.require_glslang and not validator:
    raise SystemExit("BLOCKED: glslangValidator is required for the field-45 GLES2 shader contract")
if validator:
    fragment_names = (
        "kSolidFragmentShader",
        "kTranslucentFragmentShader",
        "kEntityShadowFragmentShader",
    )
    with tempfile.TemporaryDirectory(prefix="pavo-field45-glsl-") as temporary:
        temp = Path(temporary)
        for label, source in (("vendored", terrain_cpp), ("prototype", template_cpp)):
            for highp in (True, False):
                precision = "highp" if highp else "mediump"
                vertex_path = temp / (label + "_colored_lights_" + precision + ".vert")
                vertex_path.write_text(
                    prepare_precision_shader(raw_glsl(source, "kVertexShader"), fragment_highp=highp),
                    encoding="utf-8",
                )
                for name in fragment_names:
                    for derivatives in (True, False):
                        derivative = "derivatives" if derivatives else "fallback"
                        variant = precision + "_" + derivative
                        fragment_path = temp / (label + "_" + name + "_" + variant + ".frag")
                        fragment = prepare_fragment_shader(
                            raw_glsl(source, name), derivatives=derivatives, fragment_highp=highp
                        )
                        fragment_path.write_text(fragment, encoding="utf-8")
                        result = subprocess.run(
                            [validator, "-l", str(vertex_path), str(fragment_path)],
                            capture_output=True,
                            text=True,
                        )
                        if result.returncode != 0:
                            raise SystemExit(
                                f"BLOCKED: {label} GLES2 {name} ({variant}) does not link with the colored-light vertex shader:\n"
                                + result.stdout + result.stderr
                            )

print("PASS: Frame v1 field 44 dynamic block light is consumed by terrain/entity/weather; field 45 colored light is consumed by terrain/entity/entity-shadow; both are bounded and copied before frame clear. Field 46 has its own bounded terrain-overlay path.")
if dynamic_cpp_test_passed:
    print("PASS: field-44 native C++ contract test (16-light bound, atomic validation and max-distance attenuation).")
else:
    print("SKIP: field-44 native C++ contract test (no C++ compiler available).")
if validator:
    print("PASS: GLES2 prototype and vendored colored-light vertex/solid/translucent/entity-shadow shaders link across highp/mediump and derivative/fallback variants.")
