#!/usr/bin/env python3
"""Static regression checks for the patched Crash 2 Android 5.1 project."""

from pathlib import Path
import sys


def require(source: str, needle: str, label: str) -> None:
    if needle not in source:
        raise SystemExit(f"Crash 2 Android contract failed: {label}")


def main() -> None:
    root = Path(sys.argv[1] if len(sys.argv) > 1 else "build/crash2-upstream")
    base = root / "android/app/src/main/java/io/github/crash2recomp"
    disc = (base / "DiscImporter.java").read_text(encoding="utf-8")
    staging = (base / "RuntimeStaging.java").read_text(encoding="utf-8")
    activity = (base / "Crash2SDLActivity.java").read_text(encoding="utf-8")
    launcher = (base / "LauncherActivity.java").read_text(encoding="utf-8")
    build = (base / "BuildService.java").read_text(encoding="utf-8")
    gradle = (root / "android/app/build.gradle").read_text(encoding="utf-8")
    manifest = (root / "android/app/src/main/AndroidManifest.xml").read_text(encoding="utf-8")

    require(disc, "fileMatcher.group(1) != null ? fileMatcher.group(1) : fileMatcher.group(2)", "quoted and unquoted CUE FILE names")
    require(disc, "Set<String> uniqueNames = new HashSet<>();", "duplicate disc filenames rejected")
    require(disc, "disc plus at least 3 GB", "disc import checks free space before copying")
    require(disc, "Disc import stopped to preserve 3 GB", "unknown-size imports enforce free space while streaming")
    require(disc, "hashedFiles.add(cue);", "CUE metadata participates in the disc identity")
    require(disc, "hash(hashedFiles)", "CUE and track data are hashed together")
    require(disc, "static String hashImportedDisc(Path entry)", "BuildService can revalidate imported disc bytes")
    require(build, "DiscImporter.hashImportedDisc(entry.toPath())", "build resume rehashes the imported disc")
    require(build, "private File recoverImportedDisc(File entry, String expectedHash)", "interrupted disc swaps recover from their backup")
    require(build, "disc = recoverImportedDisc(disc, discHash)", "build restores the disc version recorded in preferences")
    require(build, 'directory.getName() + ".previous"', "disc recovery targets the transactional backup")
    require(build, "Imported disc contents changed or are corrupt", "changed disc data cannot reuse stale build state")
    require(disc, "Files.exists(backup) && !Files.exists(destination)", "interrupted disc swap recovers its backup")
    require(disc, "AtomicMoveNotSupportedException | UnsupportedOperationException", "API22 filesystem move fallback")

    require(staging, "rollback.exists() && !live.exists()", "interrupted toolchain activation recovers its rollback")
    require(staging, "markerMatches(staged, version)", "staged toolchain is verified before activation")
    require(staging, "bundled toolchain version marker is empty", "empty bundled toolchain version is rejected")
    require(staging, "catch (IOException unreadable)", "unreadable live markers do not block rollback recovery")
    require(staging, "markerMatches(live, version)", "active toolchain is validated before cleanup")
    require(staging, "deleteTree(rollback);", "verified toolchain cleans the previous rollback")
    require(staging, "toolchain.failed", "interrupted failed activation is quarantined and cleaned after recovery")
    require(activity, "expectedHash.equals(sha256(destination))", "bundled OpenBIOS is checked by content, not size alone")
    require(activity, "openbios.bin.previous", "OpenBIOS replacement keeps a rollback copy")
    require(activity, "output.getFD().sync();", "OpenBIOS staging is flushed before activation")
    require(build, "REQUIRED_INTERNAL_FREE_BYTES", "internal toolchain storage is checked")
    require(build, "new StatFs(getFilesDir().getPath())", "internal storage free-space check uses the correct volume")
    require(build, "getSystemService(NOTIFICATION_SERVICE)", "notification service remains API 22 compatible")
    if "getSystemService(NotificationManager.class)" in build:
        raise SystemExit("Crash 2 API22 contract failed: class-based system service lookup remains")
    if build.count("getSystemService(NOTIFICATION_SERVICE)") < 2:
        raise SystemExit("Crash 2 API22 contract failed: both notification lookups must use legacy service names")
    require(build, "formatCommand(args)", "command logging avoids API26 String.join")
    require(build, "private static String formatCommand(List<String> args)", "command logging uses API22-safe StringBuilder")
    if "String.join(" in build:
        raise SystemExit("Crash 2 API22 contract failed: String.join is unavailable on API22")
    require(launcher, 'new RandomAccessFile(log, "r")', "log view reads only the final 128 KiB on low-memory devices")
    if "Files.readAllBytes(log.toPath())" in launcher:
        raise SystemExit("Crash 2 memory contract failed: log viewer must not load the full build log")
    require(launcher, 'action("Copy log"', "build log can be copied to the clipboard")
    require(launcher, 'action("Save to Downloads"', "build log can be saved directly to Downloads")
    require(launcher, "handlePendingFailureLog()", "pending failure logs are exported on app resume")
    require(launcher, "MediaStore.Downloads.EXTERNAL_CONTENT_URI", "modern Android uses the Downloads MediaStore")
    require(launcher, "Environment.getExternalStoragePublicDirectory", "Android 5.1 exports logs to public Downloads")
    require(launcher, "BUILD-FAILED.txt", "failed operations persist a marker for automatic log export")
    require(manifest, 'android.permission.WRITE_EXTERNAL_STORAGE" android:maxSdkVersion="28"', "API22-28 Downloads export has the correct legacy permission")
    require(build, "A build is already running.", "duplicate BuildService starts are rejected")
    require(build, "stopSelfResult(latestStartId)", "service shutdown respects cancel and duplicate start IDs")
    require(build, "private volatile int latestStartId", "service tracks the newest start command")
    if build.count("void onDestroy()") != 1:
        raise SystemExit("Crash 2 lifecycle contract failed: BuildService must declare exactly one onDestroy method")
    require(build, "worker.shutdownNow();", "service destruction interrupts any remaining worker tasks")
    require(build, "Build cancelled during toolchain staging.", "toolchain staging observes cancellation")
    require(build, 'new File(failureRoot, "BUILD-FAILED.txt")', "build failures survive app closure")
    require(build, "Log.getStackTraceString(error)", "build failure logs include a stack trace")
    require(activity, "getSystemService(VIBRATOR_SERVICE)", "vibrator service remains API 22 compatible")
    require(gradle, "version '3.22.1'", "Gradle uses the installed Android SDK CMake version")

    repo_root = Path(__file__).resolve().parents[3]
    armv7_patch = (repo_root / "ports/crash-android5/patches/crash2recomp-android-armv7-api22.patch").read_text(encoding="utf-8")
    require(armv7_patch, 'rm -rf "$ASSETS/framework/recompiler/lib/ELFIO/doc"', "unused ELFIO documentation is excluded from on-device assets")
    require(armv7_patch, 'rm -rf "$ASSETS/framework/runtime/tests"', "runtime test sources are excluded from on-device assets")

    print("Crash 2 Android 5.1 storage/import/API22 contracts: PASS")


if __name__ == "__main__":
    main()
