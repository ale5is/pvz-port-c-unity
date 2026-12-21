# Crash2Recomp-Android API22 Java compatibility blockers

Audit date: 2026-12-21  
Crash2Recomp-Android source pin: `c50682718390e0f348ea366a9f14f8cb51ec7e47`  
Target: Android 5.1 / API22 / armeabi-v7a.

This is a static source audit. The ARMv7 Gradle/build-script patch is not sufficient to make the app API22-compatible. Do not lower `minSdk` and claim support until these Java/API blockers are resolved and run on API22.

## Confirmed API-floor blockers

### 1. `java.nio.file` is used throughout the application

The project imports and calls API26-era `java.nio.file` classes from:
- `LauncherActivity.java`: `Files.move`, `Files.readAllBytes`, `File.toPath()`.
- `BuildService.java`: `Path`, `Files.readAllBytes`, `Files.move`, `Files.write`, `Files.walk`, `StandardCopyOption`, `AtomicMoveNotSupportedException`.
- `BuildState.java`: `Path`, `Files.createDirectories`, `Files.newOutputStream`, `Files.move`, `Files.isRegularFile`, `Files.newInputStream`.
- `DiscImporter.java`: `Path`, `Files.createDirectories`, `Files.newOutputStream`, `Files.readAllBytes`, `Files.isRegularFile`, `Files.size`, `Files.move`, `Files.walk`, `Files.newInputStream`.
- `RuntimeStaging.java`: `Files.readAllBytes`.

Android API22 does not provide the `java.nio.file` API. These are runtime library references, not Java language syntax, so lowering Gradle `minSdk` does not desugar them into API22 calls.

**Required change:** replace these paths with API22-safe `java.io.File`, `FileInputStream`, `FileOutputStream`, and explicit recursive copy/delete/rename helpers. Preserve the import transaction semantics: stage the complete disc, validate it, back up the prior import, promote the staged directory, and restore the backup if promotion fails. Preserve build-state writes with a temp file and a same-directory rename/backup strategy. Do not weaken disc validation or permit partial imports.

### 2. Java framework methods introduced after API22

- `Crash2SDLActivity.onNativeRumble()` calls `getSystemService(Vibrator.class)`, an API23 overload.
- `BuildService.onCreate()` and `BuildService.update()` call `getSystemService(NotificationManager.class)`, also API23.
- Replace these with the string-service overloads (`VIBRATOR_SERVICE`, `NOTIFICATION_SERVICE`) and explicit casts. The service objects already exist on API22.

### 3. Java library APIs need a separate audit

- `BuildService` calls `String.join` to print the TinyCC command; this must be replaced with an API22-safe join helper if the platform runtime lacks the API.
- `BuildService` and `DiscImporter` use `java.util.stream.Stream` / `Files.walk` for recursive deletion; replace with a recursive `File.listFiles()` walk.
- `Comparator.comparing` and `Comparator.reverseOrder` are Java 8 library methods whose Android API availability must be checked against API22; avoid them in the compatibility implementation.
- The project does not currently declare core-library desugaring. Java 8 source/lambda desugaring alone does not supply missing Android library classes.

### 4. ARM64 assumptions remain in the Java build pipeline

In `BuildService.compileGame()`:
- sysroot path is hard-coded to `lib/aarch64-linux-android/28`;
- compiler define is hard-coded to `__ANDROID_API__=28`;
- include path is `include/aarch64-linux-android`;
- linker search path is `/system/lib64`;
- failure text says `ARM64 compilation failed`.

For the target ABI, the corresponding locations are `lib/arm-linux-androideabi/22`, `__ANDROID_API__=22`, `include/arm-linux-androideabi`, and `/system/lib`. Update these together with the build-tools patch; changing only the NDK command-line target leaves the on-device TCC link broken.

## Existing guarded APIs that are not immediate blockers

- `LauncherActivity.onStart()` uses `Context.RECEIVER_NOT_EXPORTED` only inside an SDK >=33 branch; the API22 path uses the two-argument `registerReceiver`.
- `startForegroundService` is guarded by SDK >=26 and falls back to `startService`.
- `NotificationChannel` and the channel-aware `Notification.Builder` constructor are guarded by SDK >=26.
- The SDLActivity source has explicit SDK checks around newer Android APIs; those paths still need device validation, but the inspected source is not evidence that SDLActivity itself requires API28.
- The app manifest declares GLES2 (`0x00020000`), and its comments state that the software PS1 renderer is presented through SDL's GLES2 renderer.

## Resource constraint for this device class

The published app requires at least 3 GiB of free storage before starting its on-device build. It then translates the disc to C and compiles generated C with TinyCC on the phone. This is a poor fit for a 1 GiB RAM device even after the API/ABI port: no successful memory profile for this target exists. The preferred follow-up is to investigate a host-generated ARMv7 game module/overlay cache so the phone only runs the runtime, while keeping the user's disc and generated game code out of the public repository.

## Required gates before claiming API22 support

1. Replace `java.nio.file` / streams and API23 class-based service lookups in all app-owned Java sources.
2. Replace the hard-coded ARM64/API28 sysroot, include, linker and diagnostic strings in `BuildService`.
3. Compile the patched APK against compileSdk and run an API22 emulator test (class loading, launcher, disc import, build service, log, save import/export).
4. Test on the actual Android 5.1 device, including storage pressure and process/lifecycle behavior.
5. Measure peak RSS and temporary disk use. API22 installability alone is not proof that the on-device generator is viable on 1 GiB RAM.
