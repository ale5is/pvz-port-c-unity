"""Source and math guards for the native GLES2 Frame v1 field-44 slice."""
import math
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
NATIVE = ROOT / "upstream/horizon-078/crates/horizon-android"
TERRAIN_H = (NATIVE / "gles2-native/gles2_terrain_renderer.h").read_text(encoding="utf-8")
TERRAIN_CPP = (NATIVE / "gles2-native/gles2_terrain_renderer.cpp").read_text(encoding="utf-8")
BRIDGE_H = (NATIVE / "gles2-native/horizon_gles2_bridge.h").read_text(encoding="utf-8")
BRIDGE_CPP = (NATIVE / "gles2-native/horizon_gles2_bridge.cpp").read_text(encoding="utf-8")
RUST_NATIVE = (NATIVE / "gles2_native.rs").read_text(encoding="utf-8")
EGL = (ROOT / "upstream/horizon-078/crates/horizon-client/src/android/gles2_egl.rs").read_text(encoding="utf-8")
FRAME_ABI_GENERATOR = (ROOT / "patches/horizon-078/renderer-frame-v1-abi.py").read_text(encoding="utf-8")
NATIVE_BUILD_PATCHER = (ROOT / "patches/horizon-078/gles2-native-build.py").read_text(encoding="utf-8")


def dynamic_level(position, records):
    """WGPU terrain rule: max(level - Euclidean distance), in block levels."""
    return max([0.0, *(level - math.dist(position, light_position) for light_position, level in records)])


class NativeDynamicLightContractTests(unittest.TestCase):
    def test_fixed_capacity_atomic_decoder_and_revision_state_exist(self):
        for marker in (
            "kMaxDynamicLights = 16",
            "Gles2DynamicLightArray",
            "Gles2DynamicLightDecodeError::TooMany",
            "Gles2DynamicLightDecodeError::MissingRecords",
            "Gles2DynamicLightDecodeError::NonFinite",
            "Gles2DynamicLightDecodeError::InvalidLevel",
            "std::isfinite(record[component])",
            "std::floor(record[3]) != record[3]",
            "output = next;",
            "bool set_dynamic_lights(const float* records, std::size_t count);",
            "dynamic_light_count_",
            "dynamic_lights_revision_",
        ):
            self.assertIn(marker, TERRAIN_H)
        self.assertIn("decode_gles2_dynamic_light_records(records, count, next)", TERRAIN_CPP)
        self.assertIn("dynamic_lights_ == next", TERRAIN_CPP)
        self.assertIn("dynamic_lights_ = next;", TERRAIN_CPP)
        self.assertIn("++dynamic_lights_revision_", TERRAIN_CPP)

    def test_vertex_uniform_budget_is_93_and_below_gles2_minimum(self):
        self.assertIn("kGles2TerrainVertexUniformVectors == 93u", TERRAIN_H)
        self.assertIn("kGles2TerrainVertexUniformVectors <= kGles2MinimumVertexUniformVectors", TERRAIN_H)
        self.assertIn("kGles2MinimumVertexUniformVectors = 128u", TERRAIN_H)
        budget = 10 + (2 * 16) + 16 + 32 + 3
        self.assertEqual(budget, 93)
        self.assertLessEqual(budget, 128)
        for marker in ("uniform int u_dynamic_light_count;", "uniform vec4 u_dynamic_lights[16];"):
            self.assertIn(marker, TERRAIN_CPP)

    def test_shader_uses_max_distance_falloff_for_terrain_only(self):
        for marker in (
            "native_dynamic_block_light(vec3 camera_relative_position)",
            "light.w - length(camera_relative_position - light.xyz)",
            "return level * 16.0;",
            "if (u_direct_uv < 0.5 && u_crumbling < 0.5)",
            "v_light.y = max(v_light.y, native_dynamic_block_light(world_position - u_camera_position));",
        ):
            self.assertIn(marker, TERRAIN_CPP)
        self.assertIn("uniform float u_crumbling;", TERRAIN_CPP)
        self.assertGreaterEqual(TERRAIN_CPP.count("uniforms.dynamic_lights_revision != dynamic_lights_revision_"), 1)
        self.assertIn("glUniform4fv(uniforms.dynamic_lights", TERRAIN_CPP)

    def test_bridge_and_rust_api_are_additive(self):
        for source in (BRIDGE_H, BRIDGE_CPP):
            self.assertIn("pavo_gles2_set_dynamic_lights", source)
        self.assertIn("fn pavo_gles2_set_dynamic_lights(handle: *mut c_void, records: *const f32, count: usize) -> i32;", RUST_NATIVE)
        self.assertIn("pub(crate) fn set_dynamic_lights(&mut self, lights: &[[f32; 4]])", RUST_NATIVE)
        # The pre-existing entity-batch FFI remains the original signature.
        self.assertIn("glint_alpha: f32, glint_ticks: f32, additive: i32, see_through: i32, polygon_offset: i32, water_mask: i32, entity_shadow: i32, translucent_item: i32, nether_lighting: i32,", RUST_NATIVE)

    def test_frame44_uses_fixed_stack_storage_without_vec_allocation(self):
        self.assertIn("decode_frame_v1_dynamic_lights_into(", RUST_NATIVE)
        self.assertIn("decode_dynamic_lights_into(bytes, field.element_count, output)", RUST_NATIVE)
        self.assertIn("let mut frame_dynamic_lights_storage = [[0.0f32; 4];", EGL)
        self.assertIn("let frame_dynamic_lights = &frame_dynamic_lights_storage[..frame_dynamic_light_count];", EGL)
        self.assertNotIn("let frame_dynamic_lights = super::gles2_native::decode_frame_v1_dynamic_lights(", EGL)
        self.assertIn("pub fn decode_dynamic_lights_into(", FRAME_ABI_GENERATOR)
        self.assertIn("pub(crate) fn decode_frame_v1_dynamic_lights_into(", NATIVE_BUILD_PATCHER)
        self.assertIn("let frame_dynamic_lights = &frame_dynamic_lights_storage[..frame_dynamic_light_count];", NATIVE_BUILD_PATCHER)
        self.assertNotIn("let frame_dynamic_lights = super::gles2_native::decode_frame_v1_dynamic_lights(", NATIVE_BUILD_PATCHER)

    def test_frame_lights_are_copied_before_clear_and_existing_setters_remain(self):
        decode_at = EGL.index("decode_frame_v1_dynamic_lights_into(")
        dynamic_at = EGL.index("self.renderer.set_dynamic_lights(frame_dynamic_lights)?;")
        clear_at = EGL.index("self.begin_frame(", dynamic_at)
        self.assertLess(decode_at, dynamic_at)
        self.assertLess(dynamic_at, clear_at)
        self.assertIn("self.renderer.set_colored_lights(&frame_colored_lights[..frame_colored_light_count])?;", EGL)
        self.assertIn("warn_emissive_layers_disabled(&error);", EGL)
        self.assertIn("self.renderer.set_emissive_layers(&[])?;", EGL)

    def test_distance_attenuation_uses_max_not_sum(self):
        sources = [((0.0, 0.0, 0.0), 15.0), ((4.0, 0.0, 0.0), 8.0)]
        self.assertEqual(dynamic_level((3.0, 4.0, 0.0), sources), 10.0)
        self.assertEqual(dynamic_level((20.0, 0.0, 0.0), sources), 0.0)

if __name__ == "__main__":
    unittest.main()
