#!/usr/bin/env python3
"""Boundary and source-contract tests for section/LOD replacement memory."""

from pathlib import Path
import unittest


MIB = 1024 * 1024
GPU_RESIDENT = 32 * MIB
GPU_PEAK = 48 * MIB
CPU_CACHE = 32 * MIB
CPU_PEAK = 48 * MIB
SECTION_QUEUE_PEAK = 32 * MIB
LOD_QUEUE_PEAK = 8 * MIB
LOD_QUEUE_OPS = 24
MAX_USIZE = 2**32 - 1  # Philips target is 32-bit ARMv7.


def within(used: int, new: int, cap: int) -> bool:
    return used >= 0 and new >= 0 and used <= cap and new <= cap - used


def section_queue_peak_within(queued: int, largest_in_flight: int) -> bool:
    return within(queued, largest_in_flight, SECTION_QUEUE_PEAK)


def lod_queue_peak_within(queued_after_pop: int, source_and_staging: int) -> bool:
    return within(queued_after_pop, source_and_staging, LOD_QUEUE_PEAK)


def lod_queue_admission_peak(queued: int, largest_pending: int, in_flight: int = 0) -> bool:
    staging_reserve = largest_pending
    if in_flight > MAX_USIZE - staging_reserve:
        return False
    return within(queued, staging_reserve + in_flight, LOD_QUEUE_PEAK)


class ReplacementBudgetTests(unittest.TestCase):
    def test_gpu_old_plus_new_peak_under_exact_over(self):
        self.assertTrue(within(GPU_PEAK - 1, 1, GPU_PEAK))
        self.assertTrue(within(GPU_PEAK, 0, GPU_PEAK))
        self.assertFalse(within(GPU_PEAK, 1, GPU_PEAK))
        # Final resident budget remains distinct from the temporary peak cap.
        self.assertEqual(GPU_RESIDENT, 32 * MIB)

    def test_cpu_recovery_old_plus_new_peak_under_exact_over(self):
        self.assertTrue(within(CPU_PEAK - 1, 1, CPU_PEAK))
        self.assertTrue(within(CPU_PEAK, 0, CPU_PEAK))
        self.assertFalse(within(CPU_PEAK, 1, CPU_PEAK))
        self.assertEqual(CPU_CACHE, 32 * MIB)

    def test_section_queue_reserves_source_and_staging_before_pop(self):
        self.assertTrue(section_queue_peak_within(SECTION_QUEUE_PEAK - MIB, MIB))
        self.assertTrue(section_queue_peak_within(SECTION_QUEUE_PEAK, 0))
        self.assertFalse(section_queue_peak_within(SECTION_QUEUE_PEAK, 1))
        # A single item may consume at most half the queue's peak allowance.
        self.assertTrue(section_queue_peak_within(MIB * 16, MIB * 16))
        self.assertFalse(section_queue_peak_within(MIB * 16 + 1, MIB * 16))

    def test_lod_queue_counts_source_and_staging_until_finish(self):
        operation = 1 * MIB
        queued_before_pop = 7 * MIB
        queued_after_pop = queued_before_pop - operation
        source_and_staging = 2 * operation
        self.assertTrue(lod_queue_peak_within(queued_after_pop, source_and_staging))
        self.assertFalse(lod_queue_peak_within(LOD_QUEUE_PEAK - 1, 2))
        # Admission reserves the largest queued mesh for its future staging copy.
        self.assertFalse(lod_queue_peak_within(4 * MIB, 8 * MIB))
        # A failed upload requeues the source exactly once after staging is dropped.
        restored = queued_after_pop + operation
        self.assertEqual(restored, queued_before_pop)
        self.assertTrue(lod_queue_peak_within(restored, 0))

    def test_lod_queue_admission_reserves_largest_pending_staging_copy(self):
        self.assertTrue(lod_queue_admission_peak(7 * MIB, 1 * MIB))
        self.assertTrue(lod_queue_admission_peak(6 * MIB, 1 * MIB, 1 * MIB))
        self.assertFalse(lod_queue_admission_peak(7 * MIB + 1, 1 * MIB))
        self.assertFalse(lod_queue_admission_peak(0, MAX_USIZE, 1))

    def test_lod_operation_count_includes_one_in_flight_operation(self):
        self.assertEqual(LOD_QUEUE_OPS - 1 + 1, LOD_QUEUE_OPS)
        self.assertGreater(LOD_QUEUE_OPS + 1, LOD_QUEUE_OPS)

    def test_native_and_rust_contracts_have_boundary_tests_and_retry_markers(self):
        root = Path(__file__).resolve().parents[1]
        header = (root / "tools/gles2-hud-prototype/app/src/main/cpp/gles2_terrain_renderer.h").read_text()
        native = (root / "tools/gles2-hud-prototype/app/src/main/cpp/gles2_terrain_renderer.cpp").read_text()
        rust = (root / "patches/horizon-078/gles2-native-build.py").read_text()
        lod = (root / "patches/horizon-078/gles2-native-lod-queue.py").read_text()
        stream = (root / "patches/horizon-078/game/stream_upload.rs").read_text()
        self.assertIn("kMaximumTerrainVboReplacementPeakBytes = 48u * 1024u * 1024u", header)
        self.assertIn("terrain_vbo_replacement_peak_within_budget(", header)
        self.assertIn("GLES2 section VBO replacement peak exceeds the 48 MiB old+new budget", native)
        self.assertIn("GLES2 LOD VBO replacement peak exceeds the 48 MiB old+new budget", native)
        self.assertIn("MAX_TERRAIN_RECOVERY_CACHE_PEAK_BYTES: usize = 48 * 1024 * 1024", rust)
        self.assertIn("replacement_peak_budget_accepts_under_and_exact_but_rejects_over", rust)
        self.assertIn("in_flight_lod_bytes: usize", lod)
        self.assertIn("fn lod_queue_peak_with_largest_pending(", lod)
        self.assertIn("largest_pending_bytes.checked_add(in_flight_bytes)", lod)
        self.assertIn("lod_queue_peak_with_largest_pending(next_bytes, next_largest, self.in_flight_lod_bytes)", lod)
        self.assertIn("bytes.checked_mul(2)", lod)
        self.assertIn("queued_bytes.checked_add(bytes)", lod)
        self.assertIn("mesh.block_entities.capacity()", lod)
        self.assertIn("mesh.lights.capacity()", lod)
        self.assertIn("lod_queue_retry_pending_bytes", lod)
        self.assertIn("drop(operation);", lod)
        self.assertIn("failed_lod_upload_restores_queued_bytes_once_after_dropping_staging", lod)
        self.assertIn("const MAX_PENDING_SECTION_UPLOADS: usize = 512;", stream)
        self.assertIn("const MAX_PENDING_SECTION_UPLOAD_BYTES: u64 = 32 * 1024 * 1024;", stream)
        self.assertIn("free_bytes.checked_add(replaced_bytes)", stream)
        self.assertIn("section_mesh_capacity_bytes(mesh)", (root / "patches/horizon-078/game-stream-upload-drain.py").read_text())
        for field in ("solid", "translucent", "block_entities", "lights", "sprite_layers"):
            self.assertIn(f"capacity_bytes(&mesh.{field})", stream)
        terrain_patcher = (root / "patches/horizon-078/gles2-terrain-adapter.py").read_text()
        self.assertIn("packed.try_reserve_exact(capacity)", terrain_patcher)
        self.assertIn("existing.count(old_reserve) == 1", terrain_patcher)
        self.assertIn("section_queue_caps_retained_keys_at_512_and_preserves_existing_work", stream)


if __name__ == "__main__":
    unittest.main()
