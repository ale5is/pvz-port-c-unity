#!/usr/bin/env python3
"""Keep native GLES2 terrain fog metrics identical to Horizon's WGSL contract."""
from math import sqrt
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[1]
upstream = Path(sys.argv[1]).resolve()
wgsl = (upstream / "crates/horizon-client-render/src/terrain.wgsl").read_text(encoding="utf-8")
prototype = (ROOT / "tools/gles2-hud-prototype/app/src/main/cpp/gles2_terrain_renderer.cpp").read_text(encoding="utf-8")
native_path = (
    Path(sys.argv[2]).resolve()
    if len(sys.argv) > 2
    else upstream / "crates/horizon-android/gles2-native/gles2_terrain_renderer.cpp"
)
native = native_path.read_text(encoding="utf-8")


def require(source: str, markers: tuple[str, ...], label: str) -> None:
    for marker in markers:
        if marker not in source:
            raise SystemExit(f"FAIL: {label} is missing fog metric contract: {marker}")


def shader(source: str, name: str) -> str:
    marker = f'const char* {name} = R"GLSL('
    start = source.find(marker)
    if start < 0:
        raise SystemExit(f"FAIL: missing embedded GLES2 shader {name}")
    start += len(marker)
    end = source.find(')GLSL";', start)
    if end < 0:
        raise SystemExit(f"FAIL: unterminated embedded GLES2 shader {name}")
    return source[start:end]


require(wgsl, (
    "out.spherical = length(pos);",
    "out.cylindrical = max(length(pos.xz), abs(pos.y));",
    "linear_fog(spherical, globals.fog.x, globals.fog.y)",
    "linear_fog(cylindrical, globals.fog.z, globals.fog.w)",
), "pinned Horizon terrain.wgsl")


def check_renderer(source: str, label: str) -> None:
    vertex = shader(source, "kVertexShader")
    solid = shader(source, "kSolidFragmentShader")
    shadow = shader(source, "kEntityShadowFragmentShader")
    translucent = shader(source, "kTranslucentFragmentShader")
    energy_swirl = shader(source, "kEnergySwirlFragmentShader")
    def require_dual_precision_distance(shader_source: str, shader_label: str) -> None:
        highp = shader_source.find("varying highp vec2 v_fog_distance;")
        branch = shader_source.rfind("#if PAVO_FRAGMENT_HIGHP", 0, highp)
        fallback = shader_source.find("#else", highp)
        mediump = shader_source.find("varying mediump vec2 v_fog_distance;", fallback)
        end = shader_source.find("#endif", mediump)
        if min(highp, branch, fallback, mediump, end) < 0 or not branch < highp < fallback < mediump < end:
            raise SystemExit(f"FAIL: {shader_label} must export matching highp/mediump fog-distance varyings")

    require_dual_precision_distance(vertex, label + " vertex shader")
    colored_light_marker = (
        "v_colored_light = native_colored_light(camera_relative_position);"
        if label == "GLES2 prototype"
        else "v_colored_light = native_colored_light(world_position - u_camera_position);"
    )
    require(vertex, (
        "vec3 camera_relative_position = world_position - u_camera_position;",
        "v_fog_distance = vec2(",
        "length(camera_relative_position),",
        "max(length(camera_relative_position.xz), abs(camera_relative_position.y)));",
        colored_light_marker,
    ), label + " vertex shader")
    for name, fragment in (
        ("solid", solid),
        ("entity shadow", shadow),
        ("translucent", translucent),
        ("EnergySwirlLayer", energy_swirl),
    ):
        require_dual_precision_distance(fragment, label + " " + name + " fragment")
        fog_combine = (
            "float fog = max(environmental_fog, distance_fog) * u_fog_color.a;"
            if name == "EnergySwirlLayer"
            else "float fog = max(environmental_fog, distance_fog);"
        )
        require(fragment, (
            "float environmental_fog = clamp((v_fog_distance.x - u_fog_range.x) / environmental_span, 0.0, 1.0);",
            "float distance_fog = clamp((v_fog_distance.y - u_fog_range.z) / distance_span, 0.0, 1.0);",
            fog_combine,
        ), label + " " + name + " fragment")
        if "v_distance" in fragment:
            raise SystemExit(f"FAIL: {label} {name} fragment still reuses spherical distance for both fog ranges")
    if "v_distance" in vertex:
        raise SystemExit(f"FAIL: {label} vertex shader still exports the single-distance fog varying")
    if solid.index("color.rgb = mix(u_fog_color.rgb, color.rgb, clamp(u_section_visibility") > solid.index("vec4 emissive_mask ="):
        raise SystemExit(f"FAIL: {label} solid pass applies section visibility after emissive sampling")
    if solid.index("vec4 emissive_mask =") > solid.index("color.rgb = mix(color.rgb, u_fog_color.rgb, fog"):
        raise SystemExit(f"FAIL: {label} solid pass applies fog before the emissive mask")
    if "v_emissive_origin" in translucent:
        raise SystemExit(f"FAIL: {label} translucent pass must remain outside the solid emissive-mask path")


check_renderer(prototype, "GLES2 prototype")
check_renderer(native, "generated Android native renderer")


def linear_fog(distance: float, start: float, end: float) -> float:
    if distance <= start:
        return 0.0
    if distance >= end:
        return 1.0
    return (distance - start) / (end - start)


# This point makes the two metrics observably different. Using the spherical
# value for both ranges incorrectly wins the max and fogs the terrain too early.
x, y, z = 40.0, 30.0, 0.0
spherical = sqrt(x * x + y * y + z * z)
cylindrical = max(sqrt(x * x + z * z), abs(y))
expected = max(linear_fog(spherical, 20.0, 80.0), linear_fog(cylindrical, 30.0, 60.0))
single_metric = max(linear_fog(spherical, 20.0, 80.0), linear_fog(spherical, 30.0, 60.0))
if abs(expected - 0.5) > 1e-6 or abs(single_metric - 2.0 / 3.0) > 1e-6:
    raise SystemExit("FAIL: spherical/cylindrical fog reference case no longer distinguishes the two metrics")

print("PASS: native GLES2 terrain exports Horizon's separate spherical and cylindrical camera-relative distances.")
print("PASS: solid, entity-shadow, translucent and EnergySwirlLayer fog use the matching WGSL ranges.")
print("PASS: field-46 solid mask remains between section visibility and fog; translucent remains unchanged.")
print("PASS: numerical regression distinguishes the two-distance fog result from the old spherical-only result.")
