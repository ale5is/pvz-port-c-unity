from pathlib import Path
import re
import unittest


SOURCE = Path(__file__).resolve().parents[1] / "app/src/main/java/org/libsdl/app/BootstrapActivity.java"


class Crash1StorageRecoveryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = SOURCE.read_text(encoding="utf-8")

    def method(self, signature, next_signature):
        start = self.source.index(signature)
        end = self.source.index(next_signature, start)
        return self.source[start:end]

    def test_directory_and_file_swaps_recover_without_discarding_backups(self):
        self.assertIn(
            "return !backup.exists() || target.exists() || backup.renameTo(target);",
            self.source,
        )
        self.assertIn("private boolean recoverFileSwap(File target, File backup)", self.source)

    def test_disc_swap_recovers_and_invalidates_old_build_before_new_disc_commit(self):
        method = self.method("private String importDisc(", "private boolean generatedReady()")
        old_disc = method.index("discDirectory.renameTo(backup)")
        invalidate = method.index('deleteTree(new File(gameRoot, "generated"))')
        new_disc = method.index("staging.renameTo(discDirectory)")
        self.assertLess(old_disc, invalidate)
        self.assertLess(invalidate, new_disc)
        for artifact in (
            "generated.previous",
            "game.toml.previous",
            "libcrash1game.so.previous",
            "libcrash1game.so.sha256.previous",
        ):
            self.assertIn(artifact, method)

    def test_disc_recovery_runs_on_startup_and_rolls_back_invalid_replacement(self):
        method = self.method("private boolean discReady()", "private boolean discReady(File directory)")
        self.assertIn('new File(gameRoot, "disc.previous")', method)
        self.assertIn("if (!ready && backup.exists())", method)
        self.assertIn("backup.renameTo(discDirectory)", method)

    def test_generated_pair_recovers_both_directory_and_config(self):
        method = self.method("private boolean generatedReady()", "private boolean discReady()")
        self.assertIn("recoverDirectorySwap(generatedDirectory, generatedBackup)", method)
        self.assertIn("recoverFileSwap(config, configBackup)", method)
        self.assertIn("return generatedReady();", method)

    def test_module_and_hash_marker_are_recovered_as_one_transaction(self):
        self.assertIn("private boolean recoverModuleSwap(", self.source)
        self.assertIn("if (!markerBackup.exists())", self.source)
        self.assertIn("expectedInputs + sha256File(module)", self.source)
        self.assertIn(
            "recoverModuleSwap(module, marker, backup, markerTemp, markerBackup, expectedInputs)",
            self.source,
        )

    def test_large_tool_asset_hashing_and_staging_run_off_the_ui_thread(self):
        on_create = self.method("protected void onCreate(", "private void prepareToolsAsync()")
        self.assertIn("prepareToolsAsync();", on_create)
        prepare = self.method("private void prepareToolsAsync()", "private void continueBootstrap()")
        self.assertIn("doInBackground", prepare)
        self.assertIn("return stageTools();", prepare)
        self.assertIn("ProgressDialog", prepare)

    def test_tool_assets_are_reused_only_when_their_hashes_match(self):
        method = self.method("private boolean stageTools()", "private void continueBootstrap()")
        self.assertIn('sha256Asset("tools/ps1Analyzer")', method)
        self.assertIn('sha256Asset("tools/ps1Recomp")', method)
        self.assertIn("expectedMarker.equals(readText(marker))", method)

    def test_unknown_size_disc_import_and_asset_staging_preserve_storage_reserve(self):
        copy_uri = self.method("private void copyUri(", "private void copyFile(")
        copy_asset = self.method("private void copyAsset(", "private void copyAssetTree(")
        self.assertIn("gameRoot.getUsableSpace() < 128L * 1024L * 1024L", copy_uri)
        self.assertIn("gameRoot.getUsableSpace() < 128L * 1024L * 1024L", copy_asset)

    def test_imported_disc_names_match_runtime_config_paths(self):
        bin_match = re.search(r'private static final String BIN_NAME = "([^"]+)";', self.source)
        cue_match = re.search(r'private static final String CUE_NAME = "([^"]+)";', self.source)
        self.assertIsNotNone(bin_match)
        self.assertIsNotNone(cue_match)
        bin_name = bin_match.group(1)
        cue_name = cue_match.group(1)

        config_path = SOURCE.parents[7] / "prepare_android_game_config.py"
        config_script = config_path.read_text(encoding="utf-8")
        exe_path = re.search(r'^ANDROID_EXE_PATH = "([^"]+)"$', config_script, re.MULTILINE)
        cue_path = re.search(r'^ANDROID_CUE_PATH = "([^"]+)"$', config_script, re.MULTILINE)
        self.assertIsNotNone(exe_path)
        self.assertIsNotNone(cue_path)
        self.assertEqual(exe_path.group(1), f"disc/{bin_name}.boot.exe")
        self.assertEqual(cue_path.group(1), f"disc/{cue_name}")

        importer = self.method("private String importDisc(", "private boolean generatedReady()")
        self.assertIn("new File(staging, CUE_NAME)", importer)
        self.assertIn("rewriteCueBinReference(cueText, originalBinName)", importer)
        config_rewriter = self.method(
            "private void rewriteGameConfig(", "private static String ensureRequiredTable("
        )
        self.assertIn(".append(BOOT_EXE_NAME)", config_rewriter)
        self.assertIn(".append(CUE_NAME)", config_rewriter)

    def test_text_markers_use_rollback_safe_atomic_replacement(self):
        method = self.method("private void writeTextAtomically(", "private boolean recoverDirectorySwap(")
        self.assertIn('destination.getName() + ".previous"', method)
        self.assertIn("destination.renameTo(backup)", method)
        self.assertIn("backup.renameTo(destination)", method)
        self.assertIn("output.getFD().sync()", method)


if __name__ == "__main__":
    unittest.main()
