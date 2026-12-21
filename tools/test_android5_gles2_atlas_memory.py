#!/usr/bin/env python3
"""Boundary and layout regression tests for the Android 5 GLES2 terrain atlas."""

import math
import unittest


MIB = 1024 * 1024
PACKED_CAP = 2 * MIB
PEAK_CAP = 68 * MIB + 16 * 16 * 4


def packed_layout(layer_count: int, sprite_size: int, max_texture_size: int = 4096):
    if layer_count <= 0 or sprite_size <= 0 or max_texture_size <= 0:
        raise ValueError("invalid atlas dimensions")
    cell = sprite_size + 2  # one gutter texel on each of four sides
    if cell > max_texture_size:
        raise ValueError("sprite plus gutters exceed GL_MAX_TEXTURE_SIZE")
    columns = min(max_texture_size // cell, max(1, math.ceil(math.sqrt(layer_count))))
    rows = math.ceil(layer_count / columns)
    width, height = columns * cell, rows * cell
    if width > max_texture_size or height > max_texture_size:
        raise ValueError("atlas exceeds GL_MAX_TEXTURE_SIZE")
    return width, height, width * height * 4


def atlas_peak_bytes(raw_bytes: int, packed_bytes: int, lightmap_bytes: int = 16 * 16 * 4):
    # Raw source + raw recovery clone + packed CPU + packed GPU + three lightmaps.
    return 2 * raw_bytes + 2 * packed_bytes + 3 * lightmap_bytes


def packed_within_budget(packed_bytes: int) -> bool:
    return 0 <= packed_bytes <= PACKED_CAP


class AtlasLayoutTests(unittest.TestCase):
    def test_sprite16_gutters_and_multilayer_grid(self):
        self.assertEqual(packed_layout(4, 16), (36, 36, 36 * 36 * 4))
        # Five layers require a partially empty second row; that padding is budgeted.
        self.assertEqual(packed_layout(5, 16), (54, 36, 54 * 36 * 4))
        self.assertEqual(packed_layout(4, 16)[2], 4 * 18 * 18 * 4)

    def test_upstream_vanilla_layer_estimate_fits_two_mib(self):
        # sprites.rs documents vanilla as about 1,300 layers, with 16px base sprites.
        width, height, packed = packed_layout(1300, 16)
        raw = 1300 * 16 * 16 * 4
        self.assertEqual((width, height), (666, 648))
        self.assertEqual(packed, 1_726_272)
        self.assertLess(packed, PACKED_CAP)
        self.assertGreater(packed, raw)  # gutters and row padding are included

    def test_packed_cap_under_exact_and_over(self):
        self.assertTrue(packed_within_budget(PACKED_CAP - 1))
        self.assertTrue(packed_within_budget(PACKED_CAP))
        self.assertFalse(packed_within_budget(PACKED_CAP + 1))

    def test_raw_packed_gpu_and_recovery_copies_fit_peak_cap(self):
        lightmap = 16 * 16 * 4
        raw = 32 * MIB - lightmap
        peak = atlas_peak_bytes(raw, PACKED_CAP, lightmap)
        self.assertEqual(peak, PEAK_CAP)
        self.assertGreater(atlas_peak_bytes(raw, PACKED_CAP + 1, lightmap), PEAK_CAP)

    def test_texture_limit_is_applied_to_full_guttered_dimensions(self):
        with self.assertRaises(ValueError):
            packed_layout(1, 16, max_texture_size=17)


if __name__ == "__main__":
    unittest.main()
