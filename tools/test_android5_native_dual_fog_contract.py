"""Source and reference-math checks for native GLES2 dual fog."""
import math
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
TERRAIN_CPP = (
    ROOT / "upstream/horizon-078/crates/horizon-android/gles2-native/gles2_terrain_renderer.cpp"
).read_text(encoding="utf-8")


def shader_source(name):
    marker = f'const char* {name} = R"GLSL('
    start = TERRAIN_CPP.index(marker) + len(marker)
    end = TERRAIN_CPP.index('\n)GLSL";', start)
    return TERRAIN_CPP[start:end]


def dual_fog_factor(relative_position, fog_range):
    """Reference the shader's spherical and cylindrical linear fog ramps."""
    x, y, z = relative_position
    spherical = math.sqrt(x * x + y * y + z * z)
    cylindrical = max(math.sqrt(x * x + z * z), abs(y))
    environmental = min(1.0, max(0.0, (spherical - fog_range[0]) /
                                 max(fog_range[1] - fog_range[0], 0.0001)))
    distance = min(1.0, max(0.0, (cylindrical - fog_range[2]) /
                            max(fog_range[3] - fog_range[2], 0.0001)))
    return max(environmental, distance)


class NativeDualFogContractTests(unittest.TestCase):
    def test_vertex_exports_spherical_and_cylindrical_distances(self):
        vertex = shader_source("kVertexShader")
        self.assertIn(
            "#if PAVO_FRAGMENT_HIGHP\nvarying highp vec2 v_fog_distance;\n"
            "#else\nvarying mediump vec2 v_fog_distance;\n#endif",
            vertex,
        )
        self.assertIn("length(camera_relative_position)", vertex)
        self.assertIn(
            "max(length(camera_relative_position.xz), abs(camera_relative_position.y))",
            vertex,
        )
        self.assertNotIn("v_distance", vertex)

    def test_solid_shadow_and_translucent_use_both_ranges(self):
        for name in (
            "kSolidFragmentShader",
            "kEntityShadowFragmentShader",
            "kTranslucentFragmentShader",
        ):
            with self.subTest(shader=name):
                fragment = shader_source(name)
                self.assertIn(
                    "#if PAVO_FRAGMENT_HIGHP\nvarying highp vec2 v_fog_distance;\n"
                    "#else\nvarying mediump vec2 v_fog_distance;\n#endif",
                    fragment,
                )
                self.assertIn(
                    "(v_fog_distance.x - u_fog_range.x) / environmental_span",
                    fragment,
                )
                self.assertIn(
                    "(v_fog_distance.y - u_fog_range.z) / distance_span",
                    fragment,
                )
                self.assertIn("float fog = max(environmental_fog, distance_fog);", fragment)
                self.assertNotIn("v_distance", fragment)

    def test_reference_math_uses_distinct_metrics_and_maximum_ramp(self):
        fog_range = (0.0, 20.0, 0.0, 10.0)
        # Pure vertical displacement: spherical=6, cylindrical=6.
        self.assertAlmostEqual(dual_fog_factor((0.0, 6.0, 0.0), fog_range), 0.6)
        # Horizontal plus vertical displacement: spherical=10, cylindrical=8.
        self.assertAlmostEqual(dual_fog_factor((8.0, 6.0, 0.0), fog_range), 0.8)
        # The distance ramp wins over the environmental ramp.
        self.assertAlmostEqual(dual_fog_factor((0.0, 12.0, 0.0), fog_range), 1.0)

    def test_entity_batch_validates_all_four_fog_range_values(self):
        self.assertIn("!finite(fog_color, 4) || !finite(fog_range, 4)", TERRAIN_CPP)


if __name__ == "__main__":
    unittest.main()
