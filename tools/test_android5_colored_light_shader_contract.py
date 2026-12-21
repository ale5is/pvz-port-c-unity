"""CPU oracles for the GLES2 colored-light and weather-light contracts."""
import re
import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from android5_glsl_contract import prepare_fragment_shader, prepare_precision_shader


ROOT = Path(__file__).resolve().parents[1]
SHADER = ROOT / "tools/gles2-hud-prototype/app/src/main/cpp/gles2_terrain_renderer.cpp"
WEATHER_SHADER = ROOT / "tools/gles2-hud-prototype/app/src/main/cpp/gles2_weather_renderer.cpp"
WEATHER_HEADER = ROOT / "tools/gles2-hud-prototype/app/src/main/cpp/gles2_weather_renderer.h"
WEATHER_PATCHER = ROOT / "patches/horizon-078/gles2-native-build.py"


def combine_lightmap_and_colored_light(lightmap, colored_light):
    """Mirror entity.wgsl::entity_vertex's add-then-clamp RGB operation."""
    return tuple(min(base + extra, 1.0) for base, extra in zip(lightmap, colored_light))


def weather_light_level(position, sources):
    """Independent oracle for entity.wgsl::dynamic_block_light."""
    import math
    return max([0.0, *(level - math.dist(position, source) for source, level in sources)])


def sample_weather_lightmap(lightmap, sky_light, block_light, position, sources):
    """Bilinear RGBA8 sample at entity.wgsl's clamped 16x16 lightmap UV."""
    import math
    block = max(block_light, weather_light_level(position, sources) * 16.0)
    uv_x = min(max(block / 256.0 + 0.5 / 16.0, 0.5 / 16.0), 15.5 / 16.0)
    uv_y = min(max(sky_light / 256.0 + 0.5 / 16.0, 0.5 / 16.0), 15.5 / 16.0)
    x = min(max(uv_x * 16.0 - 0.5, 0.0), 15.0)
    y = min(max(uv_y * 16.0 - 0.5, 0.0), 15.0)
    x0, y0 = math.floor(x), math.floor(y)
    x1, y1 = min(x0 + 1, 15), min(y0 + 1, 15)
    tx, ty = x - x0, y - y0
    result = []
    for channel in range(4):
        at = lambda sx, sy: lightmap[(sy * 16 + sx) * 4 + channel] / 255.0
        top = at(x0, y0) + (at(x1, y0) - at(x0, y0)) * tx
        bottom = at(x0, y1) + (at(x1, y1) - at(x0, y1)) * tx
        result.append(top + (bottom - top) * ty)
    return tuple(result)


class ColoredLightShaderContractTests(unittest.TestCase):
    def test_derivative_shader_variant_declares_gles2_extension_after_version(self):
        source = "#version 100\nprecision mediump float;\nvoid main(){ float x=dFdx(1.0); }\n"
        prepared = prepare_fragment_shader(source, derivatives=True, fragment_highp=True)
        self.assertTrue(prepared.startswith(
            "#version 100\n#extension GL_OES_standard_derivatives : enable\n"
            "#define PAVO_FRAGMENT_HIGHP 1\n"
        ))
        self.assertIn("dFdx(1.0)", prepared)

    def test_no_derivative_shader_variant_uses_the_existing_fallback(self):
        source = "#version 100\nprecision mediump float;\n#ifdef PAVO_NO_STANDARD_DERIVATIVES\nvoid main(){gl_FragColor=vec4(1.0);}\n#endif\n"
        prepared = prepare_fragment_shader(source, derivatives=False, fragment_highp=False)
        self.assertTrue(prepared.startswith(
            "#version 100\n#define PAVO_FRAGMENT_HIGHP 0\n"
            "#define PAVO_NO_STANDARD_DERIVATIVES 1\n"
        ))
        self.assertNotIn("#extension GL_OES_standard_derivatives", prepared)

    def test_vertex_precision_variant_uses_the_same_runtime_define(self):
        source = "#version 100\nvoid main(){gl_Position=vec4(0.0);}\n"
        prepared = prepare_precision_shader(source, fragment_highp=False)
        self.assertTrue(prepared.startswith("#version 100\n#define PAVO_FRAGMENT_HIGHP 0\n"))

    def test_entity_shadow_uses_wgpu_additive_clamped_lightmap(self):
        source = SHADER.read_text(encoding="utf-8")
        match = re.search(
            r'const char\s*\*\s*kEntityShadowFragmentShader\s*=\s*R"GLSL\((.*?)\)GLSL";',
            source,
            re.DOTALL,
        )
        self.assertIsNotNone(match, "entity-shadow fragment shader must remain extractable")
        shader = match.group(1)
        self.assertIn("light = min(light + v_colored_light, vec3(1.0));", shader)
        self.assertIn("color.rgb *= light;", shader)

        self.assertEqual(
            combine_lightmap_and_colored_light(
                (0.125, 0.5, 0.875), (0.125, 0.25, 0.25)
            ),
            (0.25, 0.75, 1.0),
        )
        self.assertEqual(
            combine_lightmap_and_colored_light(
                (0.25, 0.5, 0.75), (0.0, 0.0, 0.0)
            ),
            (0.25, 0.5, 0.75),
        )


class WeatherDynamicLightContractTests(unittest.TestCase):
    @staticmethod
    def gradient_lightmap():
        pixels = bytearray(16 * 16 * 4)
        for sky in range(16):
            for block in range(16):
                at = (sky * 16 + block) * 4
                pixels[at:at + 4] = bytes((block * 10, sky * 10, (block + sky) * 5, 255))
        return pixels

    def test_dynamic_sources_use_max_and_one_level_per_block_falloff(self):
        sources = (((0.0, 0.0, 0.0), 12.0), ((4.0, 0.0, 0.0), 8.0))
        self.assertEqual(weather_light_level((1.0, 0.0, 0.0), sources), 11.0)
        self.assertEqual(weather_light_level((3.0, 0.0, 0.0), sources), 9.0)
        self.assertEqual(weather_light_level((20.0, 0.0, 0.0), sources), 0.0)

    def test_each_weather_corner_gets_its_own_vertex_light_sample(self):
        lightmap = self.gradient_lightmap()
        sources = (((0.0, 0.0, 0.0), 12.0),)
        left = sample_weather_lightmap(lightmap, 64, 0, (0.0, 0.0, 0.0), sources)
        right = sample_weather_lightmap(lightmap, 64, 0, (4.0, 0.0, 0.0), sources)
        self.assertEqual(left, (120 / 255, 40 / 255, 80 / 255, 1.0))
        self.assertEqual(right, (80 / 255, 40 / 255, 60 / 255, 1.0))
        self.assertNotEqual(left, right)

    def test_lightmap_uv_clamps_to_edge_texel_centres(self):
        lightmap = self.gradient_lightmap()
        dark = sample_weather_lightmap(lightmap, 0, 0, (100.0, 0.0, 0.0), ())
        bright = sample_weather_lightmap(lightmap, 240, 240, (0.0, 0.0, 0.0), ())
        self.assertEqual(dark, (0.0, 0.0, 0.0, 1.0))
        self.assertEqual(bright, (150 / 255, 150 / 255, 150 / 255, 1.0))

    def test_rust_and_gles2_weather_abi_consumes_vertex_rgba_before_clear(self):
        rust = WEATHER_PATCHER.read_text(encoding="utf-8")
        header = WEATHER_HEADER.read_text(encoding="utf-8")
        shader = WEATHER_SHADER.read_text(encoding="utf-8")
        self.assertIn("size_of::<Gles2WeatherVertex>() == 56", rust)
        self.assertIn("offset_of!(Gles2WeatherVertex, light_color) == 40", rust)
        self.assertIn("float light_color[4];", header)
        self.assertIn("sizeof(Gles2WeatherVertex) == 56", header)
        self.assertIn("attribute vec4 a_light_color;", shader)
        self.assertIn("varying highp vec4 v_light_color;", shader)
        self.assertIn("glVertexAttribPointer(4, 4, GL_FLOAT", shader)
        self.assertIn("color *= v_light_color;", shader)
        self.assertNotIn("texture2D(u_lightmap", shader)
        self.assertNotIn("GLES2 weather is unavailable while Frame v1 dynamic block lights are active", rust)
        self.assertIn(
            "&frame_sky, frame_darkness[1], (gamma - frame_darkness[0]).max(0.0), frame_night_vision,",
            rust,
        )
        stage = rust.index("decode_frame_v1_weather_vertices_into(", rust.index("let frame_lightmap ="))
        prepare = rust.index("self.renderer.prepare_weather(&self.weather_scratch)?;", stage)
        clear = rust.index("self.begin_frame(generation, frame_clear)?;", prepare)
        self.assertLess(stage, prepare)
        self.assertLess(prepare, clear)


if __name__ == "__main__":
    unittest.main()
