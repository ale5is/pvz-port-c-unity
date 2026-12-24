# Crash 1 Android 5.1 GitHub-hosted environment

## Policy

The public Crash 1 Android 5.1 build/test pipeline uses GitHub-hosted `ubuntu-24.04` x86_64 runners only. It does not require a local PC, CachyOS, a remote server, a self-hosted runner, or Chat On Steroids.

GitHub-hosted runners are ephemeral. Each job starts its own runner and emulator process. The reusable state is the SDK/tool files, API 22 ARMv7 system image, pinned QEMU2 emulator files, and the AVD configuration stored in GitHub Actions cache.

## Shared environment

The composite action at `.github/actions/crash1-android22-env/action.yml` is the single source of truth for setup and cache validation. The Crash 1 tool-build, Clang-build, API 22 smoke-test, bootstrap APK, and touch-controls APK workflows call that action. The Android setup action is conditional on missing/corrupt cached command-line tools; normal cache hits skip it. SDK license files under `$ANDROID_HOME/licenses/` are cached, along with the cleanly initialized AVD user-data image. Exact cache hits skip SDK Manager repository refreshes and package installation; SDK Manager runs only to accept missing licenses or repair missing SDK components.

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
- Android Emulator 29.0.11 archive `emulator-linux-5598178.zip`, using the QEMU2 engine with the unchanged API 22 ARMv7 guest image
- AVD `crash1-api22-armv7`

The QEMU2 emulator is installed under `$ANDROID_HOME/emulator-29.0.11` and launched with `-no-accel` and the SwiftShader software renderer, using the Cortex-A9 ARM guest CPU model. Its version, executable architecture, QEMU subprocesses, and dynamic dependencies are checked after cache restore. The Ubuntu `libpulse0` runtime is installed only if it is absent. The AVD config is recreated deterministically from the action. Before a boot, the action checks that no emulator process is already running in that job and removes only stale `*.lock` files left inside the cached AVD; it refuses to delete locks if a matching emulator process is live. QEMU2 is launched with the Cortex-A9 CPU model, which provides the ARMv7 NEON capability required by the compiler. The warm-up step verifies that the booted guest advertises NEON before it saves the AVD cache. On a cache miss or repair, the environment action boots the API 22 guest once, completes first-boot provisioning, shuts it down cleanly, and saves the initialized `userdata-qemu.img` in the versioned cache. Subsequent jobs restore that clean AVD state and start their own temporary emulator process; no emulator process survives between GitHub-hosted jobs.

## Cache

The SDK is stored under the runner user's writable `$HOME/.android/sdk` rather than the preinstalled root-owned `/usr/local/lib/android/sdk`; this is required for cache restoration to restore file modes and timestamps. The shared cache key is:

```
crash1-android22-linux-x64-home-sdk-cmdline-tools-22.0-ndk28.2.13676358-cmake3.22.1-bt34.0.0-api22-googleapis-armv7-qemu2-29.0.11-build5598178-cpu-cortex-a9-neon-sdk-licenses-warm-avd-r13
```

The key includes OS/architecture, SDK/NDK/CMake/Build Tools versions, API/ABI, QEMU2 emulator version, AVD configuration revision, and the cached SDK license state. A single environment-preparation job warms the cache before parallel build jobs start. The bootstrap and manual QEMU2 probe share one repository/ref concurrency group so they cannot race while restoring or initializing the same versioned AVD cache. The action restores the cache, validates each required executable/package/image, and asks `sdkmanager` to install only missing components. If an exact-key cache is incomplete, it removes only the damaged component, invalidates that exact cache entry through the GitHub Actions cache API, repairs the environment, and saves a replacement. Prefix restore permits a compatible older cache to be used as a starting point when the key is deliberately versioned forward.

The cache includes the API 22 system image and QEMU2 emulator files. Java 17 is selected on every runner using `actions/setup-java@v4`; on GitHub-hosted Ubuntu this uses the runner tool cache where available.

## Emulator and snapshots

The AVD is configured as ARM / `armeabi-v7a`, explicitly targets API 22, uses a 1 GiB data partition and guest RAM, 480x800, one virtual CPU, and host GPU acceleration disabled. QEMU2 uses SwiftShader software rendering for the guest GLES2 path; this is not hardware GPU acceleration. The guest CPU model is explicitly set to `cortex-a9`; the smoke job verifies both the API/ABI identity and the guest's NEON feature before running the instruction-level probe.

Snapshots are intentionally not enabled yet. They will be cached only after the pinned QEMU2 engine completes a cold boot, the guest reports SDK 22 and ABI `armeabi-v7a`, ADB is stable, and a save/restore cycle is proven on this exact emulator/system-image pair. Until then every smoke job performs a cold boot; no unverified snapshot is trusted.

The on-device compiler bundle and its `libc++_shared.so` advertise the ARM NEONv1 ELF attribute. `armeabi-v7a` by itself does not guarantee NEON, so the on-device compiler requires a NEON-capable ARMv7 CPU. The earlier Cortex-A7 QEMU2 profile reported no `neon` token in `/proc/cpuinfo`; that profile is retired. The current r13 profile uses Cortex-A9 and fails closed unless the guest advertises NEON and a compiled NEON instruction probe actually executes and returns its success marker. The physical target must still be checked for NEON before claiming the on-device compiler is compatible with every ARMv7 device.

## Required smoke evidence

A passing environment smoke must show:

- `adb devices` lists the running emulator.
- `getprop ro.build.version.sdk` returns `22`.
- `getprop ro.product.cpu.abi` returns `armeabi-v7a`.
- `sys.boot_completed` becomes `1`.
- A direct NEON instruction probe must execute successfully on the Cortex-A9 guest; this is separate from the generic ARMv7 baseline test.
- A libc-free ARMv7 EABI syscall probe, compiled with VFPv3-D16 and without optional NEON, runs on the guest.
- The packaged ARMv7 compiler runs on the guest and links/runs a C++ test.
- The versioned native-module fixture loads with `dlopen` and reports its ABI checks.
- APK validation confirms min SDK 22, ARMv7 native libraries, and no bundled user disc data.

A build-only pass or successful QEMU process launch is not evidence that Android booted or that the game is playable.

## Emulator compatibility results

- Android Emulator 28.0.25 using classic QEMU1 was tested against the API 22 ARMv7 AVD. It starts but hangs in the QEMU1 main loop before ADB becomes available; this was not fixed by changing AVD target, data partition, GPU mode, or disabling acceleration.
- Android Emulator 29.0.11 (build 5598178) using QEMU2 successfully boots the same google_apis;armeabi-v7a API 22 system image on ubuntu-24.04. The successful probe reported emulator-5554 device, sys.boot_completed=1, SDK 22, and ABI armeabi-v7a. Evidence: https://github.com/ale5is/pvz-port-c-unity/actions/runs/51644695965
- The shared environment and all smoke workflows use QEMU2. The guest remains Android 5.1/API22 ARMv7; only the host-side emulator engine changes. QEMU1 remains documented as an incompatible legacy option, not a blocking dependency.

The QEMU2 boot proof validates the guest identity only. The compiler execution, module dlopen, and actual bootstrap APK installation are separate gates in the main pipeline; they must pass before the environment or APK is called fully validated.

The separate private-input workflow is not called by these public GitHub-hosted workflows. Private disc/generated-game inputs must not be uploaded to a public runner or included in public artifacts.
