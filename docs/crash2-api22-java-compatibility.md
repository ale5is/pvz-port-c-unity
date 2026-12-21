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

Android API22 does not provide `java.nio.file` natively. However, Android's NIO core-library desugaring flavor supplies the `java.nio.file` APIs, `java.util.stream`, and related APIs to older Android versions. The pinned project currently has no core-library desugaring configured, so these references are a real blocker in the current app, but they do not require rewriting the importer if the desugaring configuration is added and validated.

**Preferred fix:** enable `coreLibraryDesugaringEnabled true` in the app module and add `com.android.tools:desugar_jdk_libs_nio:2.0.1`. The project pins Android Gradle Plugin 8.13.2, above the documented AGP 7.4 minimum for API desugaring. Keep the existing staged-import/backup/rollback behavior. Add an API22 runtime test that exercises `Path`, `Files.move`, `Files.walk`, `Files.readAllBytes`, and `File.toPath`; do not assume a successful compile proves the desugared runtime works.

### 2. Java framework methods introduced after API22

- `Crash2SDLActivity.onNativeRumble()` calls `getSystemService(Vibrator.class)`, an API23 overload.
- `BuildService.onCreate()` and `BuildService.update()` call `getSystemService(NotificationManager.class)`, also API23.
- Replace these with the string-service overloads (`VIBRATOR_SERVICE`, `NOTIFICATION_SERVICE`) and explicit casts. The service objects already exist on API22.

### 3. Java library APIs need a separate audit

- `BuildService` calls `String.join`, which is Android API26. Replace it with `android.text.TextUtils.join` (API1) or a small local helper; the NIO desugaring artifact is not a substitute for this `java.lang.String` API.
- The NIO desugaring flavor also includes the stream/function APIs used by `Files.walk`; test recursive deletion on API22 rather than replacing it prematurely.
- `Comparator.comparing` and `Comparator.reverseOrder` should be exercised by the API22 instrumentation/smoke test with the selected desugaring artifact.
- Java language/lambda desugaring alone does not supply missing Android library classes; the separate NIO core-library desugaring dependency is required.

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

1. Enable and package NIO core-library desugaring for `java.nio.file` and streams; replace the API23 class-based service lookups in all app-owned Java sources.
2. Replace the hard-coded ARM64/API28 sysroot, include, linker and diagnostic strings in `BuildService`; replace `String.join` with `TextUtils.join`.
3. Compile the patched APK against compileSdk and run an API22 emulator test (class loading, launcher, disc import, build service, log, save import/export).
4. Test on the actual Android 5.1 device, including storage pressure and process/lifecycle behavior.
5. Measure peak RSS and temporary disk use. API22 installability alone is not proof that the on-device generator is viable on 1 GiB RAM.

## Android platform references

- [Android Developers: Java 11+ APIs available through desugaring with the NIO specification](https://developer.android.com/studio/write/java11-nio-support-table): documents `desugar_jdk_libs_nio:2.0.1` and the `java.nio` package supplied by the NIO flavor.
- [Android Developers: Context.getSystemService](https://developer.android.com/reference/android/content/Context): the class-based overload was added in API23; the string-name overload dates to API1.
