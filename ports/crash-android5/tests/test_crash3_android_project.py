#!/usr/bin/env python3
"""Static contract tests for the SDL3 Android 5.1 APK shell."""
from pathlib import Path
import re
import unittest
import xml.etree.ElementTree as ET


ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "android-project" / "app"


class Crash3AndroidProjectTests(unittest.TestCase):
    def test_gradle_packages_only_prebuilt_armv7_shared_libraries(self):
        gradle = (APP / "build.gradle").read_text(encoding="utf-8")
        self.assertIn("minSdkVersion 22", gradle)
        self.assertIn("targetSdkVersion 28", gradle)
        self.assertIn("abiFilters 'armeabi-v7a'", gradle)
        self.assertIn("jniLibs.srcDirs = ['src/main/jniLibs']", gradle)
        self.assertIn("useLegacyPackaging = true", gradle)
        self.assertIn("sourceCompatibility JavaVersion.VERSION_1_8", gradle)
        self.assertNotIn("externalNativeBuild", gradle)

    def test_manifest_declares_gles2_and_sdl_activity_pair(self):
        manifest = (APP / "src" / "main" / "AndroidManifest.xml").read_text(
            encoding="utf-8"
        )
        root = ET.fromstring(manifest)
        android = "{http://schemas.android.com/apk/res/android}"
        self.assertIn('android:glEsVersion="0x00020000"', manifest)
        self.assertIn('android:name=".BootstrapActivity"', manifest)
        self.assertIn('android:name=".Crash3Activity"', manifest)
        self.assertIn('android:screenOrientation="landscape"', manifest)
        self.assertNotIn("android.permission.INTERNET", manifest)
        self.assertIn('android.permission.WRITE_EXTERNAL_STORAGE', manifest)
        self.assertIn('android:maxSdkVersion="28"', manifest)
        gles = root.find("uses-feature")
        self.assertEqual(gles.attrib[android + "glEsVersion"], "0x00020000")
        self.assertEqual(gles.attrib[android + "required"], "true")
        self.assertFalse(any("vulkan" in node.attrib.get(android + "name", "").lower()
                             for node in root.findall("uses-feature")))

    def test_bootstrap_imports_user_bios_and_cue_track_files_privately(self):
        source = (
            APP / "src" / "main" / "java" / "org" / "libsdl" / "app"
            / "BootstrapActivity.java"
        ).read_text(encoding="utf-8")
        self.assertIn("ACTION_OPEN_DOCUMENT", source)
        self.assertIn("Intent.EXTRA_ALLOW_MULTIPLE", source)
        self.assertIn("getFilesDir()", source)
        self.assertIn('new File(new File(getFilesDir(), "Pavo"), "Crash3")', source)
        self.assertIn('new File(gameRoot, "game.toml")', source)
        self.assertIn('new File(gameRoot, BIOS_RELATIVE_PATH)', source)
        self.assertIn('new File(gameRoot, "disc")', source)
        self.assertNotIn('new File(getFilesDir(), "game.toml")', source)
        self.assertIn('"bios/SCPH1001.BIN"', source)
        self.assertIn("524288L", source)
        self.assertIn("71af94d1e47a68c11e8fdb9f8368040601514a42a5a399cda48c7d3bff1e99d3", source)
        self.assertIn("DISC_CUE_NAME", source)
        self.assertIn("CUE_FILE", source)
        self.assertIn("discReady()", source)
        self.assertIn('new File(gameRoot, "game.toml")', source)
        self.assertIn('new File(gameRoot, "disc.importing")', source)
        self.assertIn("discReady(staging)", source)
        self.assertIn("renameTo(backup)", source)
        bios_import = source.split("private String importBios", 1)[1].split("private String importDisc", 1)[0]
        self.assertIn("new File(gameRoot, BIOS_RELATIVE_PATH)", bios_import)
        self.assertNotIn("new File(getFilesDir(), BIOS_RELATIVE_PATH)", bios_import)
        self.assertIn("getAssets().open(\"game.toml\")", source)
        self.assertIn("match.group(1) != null ? match.group(1) : match.group(2)", source)

    def test_cue_parser_accepts_quoted_track_names_with_spaces(self):
        cue_parser = re.compile(
            r'(?im)^\s*FILE\s+(?:"([^"]+)"|([^\s]+))\s+(?:BINARY|MOTOROLA|WAVE)\b'
        )
        match = cue_parser.search(
            'FILE "Crash Bandicoot - Warped (USA).bin" BINARY\nTRACK 01 MODE2/2352'
        )
        self.assertIsNotNone(match)
        self.assertEqual(match.group(1), "Crash Bandicoot - Warped (USA).bin")

    def test_bootstrap_revalidates_config_and_bios_after_interrupted_updates(self):
        source = (
            APP / "src" / "main" / "java" / "org" / "libsdl" / "app"
            / "BootstrapActivity.java"
        ).read_text(encoding="utf-8")
        self.assertIn('expectedHash = sha256Asset("game.toml")', source)
        self.assertIn("expectedHash.equals(sha256(temporary))", source)
        self.assertIn("private boolean validBios(File file)", source)
        self.assertIn("DISC_TRACK_SIZE = 285130608L", source)
        self.assertIn("DISC_TRACK_SHA1.equals(sha1(dataTrack))", source)
        self.assertIn("import java.io.FileInputStream;", source)
        self.assertIn("fileCount == 1 && trackCount == 1", source)
        bootstrap = source.split("private void continueBootstrap()", 1)[1].split("private boolean validBios", 1)[0]
        self.assertIn("doInBackground", bootstrap)
        self.assertIn("BootstrapActivity.this.discReady()", bootstrap)
        self.assertIn("Verifying BIOS and Crash 3 disc", bootstrap)
        self.assertIn("BIOS_SHA256.equals(sha256(file))", source)
        self.assertIn("if (!biosReady && validBios(biosBackup))", source)

    def test_disc_recovery_restores_previous_valid_copy_and_cleans_stale_backup(self):
        source = (
            APP / "src" / "main" / "java" / "org" / "libsdl" / "app"
            / "BootstrapActivity.java"
        ).read_text(encoding="utf-8")
        method = source.split("private boolean discReady()", 1)[1].split(
            "private boolean discReady(File", 1
        )[0]
        self.assertIn("if (!ready && backup.isDirectory())", method)
        self.assertIn("backup.renameTo(discDir)", method)
        self.assertIn("if (ready && backup.exists()) deleteTree(backup)", method)

    def test_document_copy_preserves_runtime_storage_reserve(self):
        source = (
            APP / "src" / "main" / "java" / "org" / "libsdl" / "app"
            / "BootstrapActivity.java"
        ).read_text(encoding="utf-8")
        method = source.split("private void copyUri(", 1)[1].split(
            "private String sha256(File", 1
        )[0]
        self.assertIn("gameRoot.getUsableSpace() < 128L * 1024L * 1024L", method)
        self.assertIn("Disc import stopped to preserve 128 MiB", method)

    def test_setup_and_import_failures_create_copyable_downloadable_reports(self):
        source = (
            APP / "src" / "main" / "java" / "org" / "libsdl" / "app"
            / "BootstrapActivity.java"
        ).read_text(encoding="utf-8")
        self.assertIn("private void showFailureReport(", source)
        self.assertIn("private String buildErrorReport(", source)
        self.assertIn("private String exportFailureReport(", source)
        self.assertIn("private void copyFailureReport()", source)
        self.assertIn("MediaStore.Downloads.EXTERNAL_CONTENT_URI", source)
        self.assertIn("Environment.DIRECTORY_DOWNLOADS", source)
        self.assertIn("Manifest.permission.WRITE_EXTERNAL_STORAGE", source)
        self.assertIn("requestPermissions(", source)
        self.assertIn("clipboard.setPrimaryClip", source)
        self.assertIn("Crash3-error-", source)
        self.assertIn("PAVO CRASH 3 ERROR REPORT", source)
        self.assertIn("STACK TRACE", source)
        self.assertIn("BIOS and disc contents are not included", source)
        task = source.split("private final class ImportTask", 1)[1].split("private String importBios", 1)[0]
        self.assertIn("buildErrorReport(message, detail, error)", task)
        self.assertIn("showFailureReport", task)

    def test_stub_apk_is_fail_closed_and_does_not_launch_a_missing_game_runtime(self):
        source = (
            APP / "src" / "main" / "java" / "org" / "libsdl" / "app"
            / "BootstrapActivity.java"
        ).read_text(encoding="utf-8")
        launch = source.split("private void launchGame()", 1)[1].split(
            "private void showFatal", 1
        )[0]
        self.assertIn("if (runtimeIsStub())", launch)
        self.assertIn("does not include generated Crash 3 game code", launch)
        self.assertLess(launch.index("if (runtimeIsStub())"), launch.index("startActivity("))
        self.assertIn('getAssets().open("runtime-build-status.txt")', source)
        self.assertIn('!"full".equals(status.trim())', source)
        self.assertIn("catch (Exception missingOrUnreadableStatus)", source)

        workflow = (ROOT.parents[1] / ".github" / "workflows" / "crash3-armv7-fiber.yml").read_text(
            encoding="utf-8"
        )
        self.assertIn("printf 'stub\\n' > \"$APP/app/src/main/assets/runtime-build-status.txt\"", workflow)
        self.assertIn("unzip -p \"$APK\" assets/runtime-build-status.txt | grep -Fxq 'stub'", workflow)

    def test_previous_native_crash_is_reported_and_native_logs_are_included(self):
        source = (
            APP / "src" / "main" / "java" / "org" / "libsdl" / "app"
            / "BootstrapActivity.java"
        ).read_text(encoding="utf-8")
        self.assertIn("showPreviousRuntimeFailure()", source)
        self.assertIn("RUNTIME-IN-PROGRESS.txt", source)
        self.assertIn("Crash3-runtime.log", source)
        self.assertIn("psx_last_run_report.json", source)
        self.assertIn("private String readTail(File file)", source)
        self.assertIn("appendLogTail(report, \"Native runtime log\"", source)
        self.assertIn("marker.delete();", source)
        self.assertIn("private void installCrashHandler()", source)
        self.assertIn("Thread.setDefaultUncaughtExceptionHandler", source)
        self.assertIn("previous.uncaughtException(thread, error)", source)
        self.assertIn("Crash 3 uncaught Java exception", source)

    def test_sdl_activity_uses_default_sdl3_then_main_loader(self):
        source = (
            APP / "src" / "main" / "java" / "org" / "libsdl" / "app"
            / "Crash3Activity.java"
        ).read_text(encoding="utf-8")
        self.assertIn("extends SDLActivity", source)
        self.assertIn("protected String[] getArguments()", source)
        self.assertIn("return new String[0]", source)
        self.assertIn("catch (Exception | LinkageError error)", source)
        self.assertIn("Crash3-runtime.log", source)
        self.assertIn("Log.getStackTraceString(error)", source)
        self.assertIn("protected void onDestroy()", source)
        self.assertIn("boolean cleanExit = isFinishing()", source)
        self.assertIn('"RUNTIME-IN-PROGRESS.txt"', source)
        self.assertIn("if (marker.exists()) marker.delete()", source)


if __name__ == "__main__":
    unittest.main()
