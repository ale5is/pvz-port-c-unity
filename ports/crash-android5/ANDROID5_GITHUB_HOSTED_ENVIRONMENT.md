# Crash 1 Android 5.1 GitHub-hosted environment

## Policy

The public Crash 1 Android 5.1 build/test pipeline uses GitHub-hosted `ubuntu-24.04` x86_64 runners only. It does not require a local PC, CachyOS, a remote server, a self-hosted runner, or Chat On Steroids.

GitHub-hosted runners are ephemeral. Each job starts its own runner and emulator process. The reusable state is the SDK/tool files, API 22 ARMv7 system image, pinned QEMU1 emulator files, and the AVD configuration stored in GitHub Actions cache.

## Shared environment

The composite action at `.github/actions/crash1-android22-env/action.yml` is the single source of truth for setup and cache validation. The Crash 1 tool-build, Clang-build, API 22 smoke-test, bootstrap APK, and touch-controls APK workflows call that action.

Pinned components:

- Ubuntu 24.04 x86_64
- Java 17
- Android SDK command-line tools 22.0 (build 15859902), cached before setup to avoid repeat downloads
- Platform Tools / ADB
- Android platform 34 (Gradle compile SDK)
- Build Tools 34.0.0
- NDK 28.2.13676358
- CMake 3.22.1
- System image `system-images;android-22;google_apis;armeabi-v7a`
- Android Emulator 28.0.25 archive `emulator-linux-5395263.zip`, which retains the classic QEMU1 ARM engine
- AVD `crash1-api22-armv7`

The QEMU1 emulator is launched with `-no-accel` and installed under `$ANDROID_HOME/emulator-28.0.25`. Its executable architecture and dynamic dependencies are checked after cache restore. The AVD config is recreated deterministically from the action on every job.

## Cache

The SDK is stored under the runner user's writable `$HOME/.android/sdk` rather than the preinstalled root-owned `/usr/local/lib/android/sdk`; this is required for cache restoration to restore file modes and timestamps. The shared cache key is:

```
crash1-android22-linux-x64-home-sdk-cmdline-tools-22.0-ndk28.2.13676358-cmake3.22.1-bt34.0.0-api22-googleapis-armv7-qemu1-28.0.25-avd-r3
```

The key includes OS/architecture, SDK/NDK/CMake/Build Tools versions, API/ABI, QEMU1 emulator version, and AVD configuration revision. A single environment-preparation job warms the cache before parallel build jobs start. The action restores the cache, validates each required executable/package/image, and asks `sdkmanager` to install only missing components. If an exact-key cache is incomplete, it removes only the damaged component, invalidates that exact cache entry through the GitHub Actions cache API, repairs the environment, and saves a replacement. Prefix restore permits a compatible older cache to be used as a starting point when the key is deliberately versioned forward.

The cache includes the API 22 system image and QEMU1 emulator files. Java 17 is selected on every runner using `actions/setup-java@v4`; on GitHub-hosted Ubuntu this uses the runner tool cache where available.

## Emulator and snapshots

The AVD is configured as ARM / `armeabi-v7a`, explicitly targets API 22, uses a 1 GiB data partition and guest RAM, 480x800, one virtual CPU, and GPU disabled for the compiler/module smoke test. The actual gameplay renderer remains GLES2; disabling AVD GPU acceleration is only a headless compiler-smoke configuration.

Snapshots are intentionally not enabled yet. They will be cached only after the pinned QEMU1 engine completes a cold boot, the guest reports SDK 22 and ABI `armeabi-v7a`, ADB is stable, and a save/restore cycle is proven on this exact emulator/system-image pair. Until then every smoke job performs a cold boot; no unverified snapshot is trusted.

## Required smoke evidence

A passing environment smoke must show:

- `adb devices` lists the running emulator.
- `getprop ro.build.version.sdk` returns `22`.
- `getprop ro.product.cpu.abi` returns `armeabi-v7a`.
- `sys.boot_completed` becomes `1`.
- The ARMv7 compiler runs on the guest and links/runs a C++ test.
- The versioned native-module fixture loads with `dlopen` and reports its ABI checks.
- APK validation confirms min SDK 22, ARMv7 native libraries, and no bundled user disc data.

A build-only pass or successful QEMU process launch is not evidence that Android booted or that the game is playable.

## Emulator compatibility results

- The pinned QEMU1 emulator 28.0.25 starts the API 22 ARMv7 AVD, but its `QEMU1 main loop` hangs and the watchdog terminates the process before ADB becomes available. The API 22 system image and AVD metadata were verified; changing the AVD target, data partition, GPU mode, and disabling acceleration did not fix QEMU1.
- An isolated compatibility probe with Android Emulator 29.0.11 (build 5598178), using its default QEMU2 engine and the **same** `google_apis;armeabi-v7a` API 22 image, successfully booted on `ubuntu-24.04`. ADB reported `emulator-5554 device`, `sys.boot_completed=1`, `ro.build.version.sdk=22`, and `ro.product.cpu.abi=armeabi-v7a`. Run: https://github.com/ale5is/pvz-port-c-unity/actions/runs/51644695965
- QEMU2 is only an experimental fallback at present. It does not change the Android version, ABI, or system image, but it does not satisfy the original QEMU1-engine requirement. The main QEMU1 smoke remains a hard gate until that requirement is explicitly relaxed.

The actual bootstrap APK has not yet been installed in the emulator: the main pipeline's package and APK-install jobs are correctly skipped when the required QEMU1 smoke fails. No older APK is substituted or described as current/runtime-tested.

The separate private-input workflow is not called by these public GitHub-hosted workflows. Private disc/generated-game inputs must not be uploaded to a public runner or included in public artifacts.
