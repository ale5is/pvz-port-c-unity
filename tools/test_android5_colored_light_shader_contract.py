"""Small CPU oracle for the GLES2 field-45 additive lightmap contract."""
import re
import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from android5_glsl_contract import prepare_fragment_shader


ROOT = Path(__file__).resolve().parents[1]
SHADER = ROOT / "tools/gles2-hud-prototype/app/src/main/cpp/gles2_terrain_renderer.cpp"


def combine_lightmap_and_colored_light(lightmap, colored_light):
    """Mirror entity.wgsl::entity_vertex's add-then-clamp RGB operation."""
    return tuple(min(base + extra, 1.0) for base, extra in zip(lightmap, colored_light))


class ColoredLightShaderContractTests(unittest.TestCase):
    def test_derivative_shader_variant_declares_gles2_extension_after_version(self):
        source = "#version 100\nprecision mediump float;\nvoid main(){ float x=dFdx(1.0); }\n"
        prepared = prepare_fragment_shader(source, derivatives=True)
        self.assertTrue(prepared.startswith(
            "#version 100\n#extension GL_OES_standard_derivatives : enable\n"
        ))
        self.assertIn("dFdx(1.0)", prepared)

    def test_no_derivative_shader_variant_uses_the_existing_fallback(self):
        source = "#version 100\nprecision mediump float;\n#ifdef PAVO_NO_STANDARD_DERIVATIVES\nvoid main(){gl_FragColor=vec4(1.0);}\n#endif\n"
        prepared = prepare_fragment_shader(source, derivatives=False)
        self.assertTrue(prepared.startswith(
            "#version 100\n#define PAVO_NO_STANDARD_DERIVATIVES 1\n"
        ))
        self.assertNotIn("#extension GL_OES_standard_derivatives", prepared)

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


if __name__ == "__main__":
    unittest.main()
