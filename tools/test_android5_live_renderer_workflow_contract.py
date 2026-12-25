"""Regression tests for Android 5 workflow contract false positives."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from android5_workflow_contract import workflow_contract_blockers

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github/workflows/pavohorizon-078-android22-diagnostic.yml"
PINNED_MANIFEST_PATCHER = ROOT / "patches/horizon-078/android5-prepare-pinned-manifest.py"
LIVE_RENDERER_CHECKER = ROOT / "tools/check_android5_live_renderer_integration.py"
LINE_RENDERER = ROOT / "tools/gles2-hud-prototype/app/src/main/cpp/gles2-line-renderer.cpp"
DIAGNOSTIC_GATE = "if: github.event_name == 'workflow_dispatch' && inputs.run_validation && inputs.build_diagnostic_apk"


class WorkflowContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.workflow = WORKFLOW.read_text(encoding="utf-8")

    def test_current_armv7_low_memory_library_workflow_is_accepted(self):
        self.assertEqual(workflow_contract_blockers(self.workflow), [])

    def test_armv7_feature_set_is_checked_exactly(self):
        armv7 = "--target armv7-linux-androideabi --lib --no-default-features --features audio,android5-low-memory"
        broken = self.workflow.replace(armv7, armv7.replace("--features audio,android5-low-memory", "--features audio"), 1)
        self.assertTrue(any("low-memory Android feature" in item for item in workflow_contract_blockers(broken)))

    def test_armv7_library_uses_optimized_release_profile(self):
        self.assertIn("build --release --manifest-path crates/horizon-android/Cargo.toml", self.workflow)
        self.assertIn('source_so="target/armv7-linux-androideabi/release/libhorizon_android.so"', self.workflow)
        self.assertIn('echo "profile=release"', self.workflow)
        self.assertIn('echo "opt_level=3"', self.workflow)
        self.assertIn('echo "lto=thin"', self.workflow)

    def test_debug_profile_artifact_is_rejected(self):
        armv7 = "cargo \"+$RUST_TOOLCHAIN\" build --release --manifest-path crates/horizon-android/Cargo.toml --target armv7-linux-androideabi"
        broken = self.workflow.replace(armv7, armv7.replace("build --release --manifest-path", "build --manifest-path"), 1)
        self.assertTrue(any("optimized release-profile" in item for item in workflow_contract_blockers(broken)))

    def test_native_library_artifact_upload_is_not_mistaken_for_apk_upload(self):
        self.assertIn("Upload the ARMv7 API-22 native library artifact", self.workflow)
        self.assertNotIn("Build API-22 ARMv7 diagnostic APK", self.workflow)
        self.assertFalse(any("Diagnostic APK workflow" in item for item in workflow_contract_blockers(self.workflow)))

    def test_android_runtime_cpu_tests_are_not_silently_filtered_to_zero(self):
        self.assertIn("run_android5_native_runtime_tests.py", self.workflow)
        self.assertNotIn("cargo test -p horizon-client-render --lib frame_v1_player_camera_tests", self.workflow)
        self.assertNotIn("cargo test -p horizon-client-render --lib distant_terrain_fog_culling_tests", self.workflow)
        self.assertIn("Run vanilla block-entity and entity-material regressions", self.workflow)
        self.assertIn("cargo test -p horizon-client-render --lib block_entity_render::tests", self.workflow)
        self.assertIn("cargo test -p horizon-client-render --lib gfx::entity_batch::tests", self.workflow)

    def test_android_resource_preparation_uses_the_exact_pinned_mojang_manifest(self):
        self.assertIn("Pin Mojang manifest used for Android resource preparation", self.workflow)
        self.assertIn("android5-prepare-pinned-manifest.py", self.workflow)
        patcher = PINNED_MANIFEST_PATCHER.read_text(encoding="utf-8")
        self.assertIn("pins['manifest_sha1']", patcher)
        self.assertIn("piston-meta.mojang.com/v1/packages/", patcher)

    def test_partial_diagnostic_apk_sequence_is_rejected(self):
        broken = self.workflow + "\n      - name: Upload API-22 ARMv7 diagnostic APK\n        uses: actions/upload-artifact@v4\n"
        self.assertTrue(any("complete guarded prepare/build/upload" in item for item in workflow_contract_blockers(broken)))

    def test_complete_diagnostic_apk_sequence_requires_manual_dispatch(self):
        guarded = self.workflow + f"\n      - name: Prepare official game tables and resources\n        {DIAGNOSTIC_GATE}\n      - name: Build API-22 ARMv7 diagnostic APK\n        {DIAGNOSTIC_GATE}\n      - name: Upload API-22 ARMv7 diagnostic APK\n        {DIAGNOSTIC_GATE}\n"
        self.assertFalse(any("Diagnostic APK workflow" in item for item in workflow_contract_blockers(guarded)))

    def test_pinned_atlas_measurement_runs_even_when_gameplay_gate_is_incomplete(self):
        prepare_start = self.workflow.index("- name: Prepare pinned official Minecraft resources for public APK")
        measure_start = self.workflow.index("- name: Measure pinned vanilla 26.3 Android 5 HUD atlas")
        build_start = self.workflow.index("- name: Build optimized public ARMv7 API-22 GLES2 APK")
        prepare = self.workflow[prepare_start:measure_start]
        measure = self.workflow[measure_start:build_start]
        build = self.workflow[build_start:]
        self.assertNotIn("steps.live_renderer_gate.outcome == 'success'", prepare)
        self.assertNotIn("steps.live_renderer_gate.outcome == 'success'", measure)
        self.assertIn("steps.live_renderer_gate.outcome == 'success'", build)

    def test_resource_validation_measures_the_full_atlas_without_building_an_apk(self):
        prepare_start = self.workflow.index("- name: Prepare pinned official Minecraft resources for public APK")
        measure_start = self.workflow.index("- name: Measure pinned vanilla 26.3 Android 5 HUD atlas")
        apk_start = self.workflow.index("- name: Build optimized public ARMv7 API-22 GLES2 APK")
        sdk_start = self.workflow.index("- name: Install Android 35 packaging SDK")
        prepare = self.workflow[prepare_start:measure_start]
        measure = self.workflow[measure_start:apk_start]
        sdk_end = self.workflow.index("\n      - name:", sdk_start + 1)
        sdk_install = self.workflow[sdk_start:sdk_end]
        resource_marker = "contains(github.event.head_commit.message, '[android5-resource-validation]')"
        self.assertIn(resource_marker, prepare)
        self.assertIn(resource_marker, measure)
        self.assertNotIn(resource_marker, sdk_install)
        self.assertIn("- name: Upload Android 5 HUD atlas measurement", self.workflow)
        upload_start = self.workflow.index("- name: Upload Android 5 HUD atlas measurement")
        upload = self.workflow[upload_start:]
        self.assertIn("if: success()", upload)
        self.assertIn(resource_marker, upload)
        self.assertIn("dist/ANDROID5-HUD-ATLAS-MEASUREMENT.txt", upload)
        self.assertNotIn(resource_marker, self.workflow[apk_start:])

    def test_public_apk_path_installs_android_sdk_manager_before_sdkmanager_calls(self):
        setup_start = self.workflow.index("- name: Install API-22 NDK and Rust ARMv7 target")
        configure_start = self.workflow.index("- name: Configure ARMv7 Android API-22 cross-compilation")
        sdk_start = self.workflow.index("- name: Install Android 35 packaging SDK")
        setup = self.workflow[setup_start:configure_start]
        sdk_install = self.workflow[sdk_start:]
        apk_marker = "contains(github.event.head_commit.message, '[android5-apk-validation]')"
        self.assertIn(apk_marker, setup)
        self.assertIn("inputs.build_armv7_apk", setup)
        self.assertIn('sdkmanager --install "platforms;android-35"', sdk_install)

    def test_android5_emulator_smoke_uses_ps_not_unavailable_pidof(self):
        self.assertIn("adb shell ps", self.workflow)
        self.assertIn("grep -F dev.horizon.android.dev", self.workflow)
        self.assertNotIn("adb shell pidof", self.workflow)

    def test_live_renderer_gate_matches_the_actual_single_line_wgpu_blend_call(self):
        checker = LIVE_RENDERER_CHECKER.read_text(encoding="utf-8")
        line_renderer = LINE_RENDERER.read_text(encoding="utf-8")
        expected = "glBlendFuncSeparate(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA, GL_ONE, GL_ONE_MINUS_SRC_ALPHA);"
        self.assertIn(expected, " ".join(line_renderer.split()))
        self.assertIn(expected, checker)
        self.assertIn('line_cpp_normalized = " ".join(line_cpp.split())', checker)
        self.assertNotIn(expected + ";", checker)

    def test_unprotected_diagnostic_step_is_rejected(self):
        unguarded = self.workflow + "\n      - name: Build API-22 ARMv7 diagnostic APK\n        if: github.event_name == 'push'\n"
        self.assertTrue(any("complete guarded prepare/build/upload" in item for item in workflow_contract_blockers(unguarded)))


if __name__ == "__main__":
    unittest.main()
