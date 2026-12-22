# Crash 3 Android 5.1 runtime integration audit

Updated 2026-12-22. All integration changes are isolated to `port/crash-trilogy-android5-armv7`; no upstream or desktop branch was modified.

## Pinned source

- Game: `alexbeavs-ps1-ports/crash-bandicoot-3-warped-recomp`, `e6984dd0e73bdf21f36095b525c91739d2ce90f2`.
- Framework: `Alexbeav/psxrecomp`, `b3bb8c59cbd2446f6fd74234a0f3638ba6113e32`.
- SDL: 3.4.10, pinned by the framework dependency manifest.
- Device target: Android 5.1/API22, ARMv7 `armeabi-v7a`, Mali-450, GLES2, 1 GiB RAM.

## Verified

- ARMv7 fiber context switch under QEMU: PASS.
- Fiber state preservation: callee-saved core registers, VFP d8-d15, FPSCR rounding mode and AAPCS stack alignment: PASS.
- NDK `armv7a-linux-androideabi22-clang` compile: PASS; object is ELF32 ARM.
- Android game configuration script: PASS.
- Android CMake configure with API22 / armeabi-v7a: PASS.
- Full runtime source compiled and linked, but the first post-build artifact lookup failed because the framework helper overwrote the early `OUTPUT_NAME=main` setting with the game's `EXE_NAME`. The correction now sets `OUTPUT_NAME=main` after `psxrecomp_add_game_runtime()` returns; a focused regression test pins that ordering.

Relevant CI run: https://github.com/ale5is/pvz-port-c-unity/actions/runs/50937251226

## Android-specific integration applied in CI

The scripts under `ports/crash-android5/scripts/` modify clean checkouts of the pinned upstream repositories:
- PSXRecomp's runtime target becomes an Android `SHARED` library named `libmain.so`; desktop remains `add_executable`.
- Android system links include `android`, `log`, `EGL`, `GLESv2`, threads and `CMAKE_DL_LIBS`.
- The desktop GL context path fails closed on Android; the CPU PS1 rasterizer is selected.
- `main.cpp` explicitly selects SDL's `opengles2` renderer for software presentation on Android. SDL 3.4.10's registered GLES2 renderer name is `opengles2`.
- Crash 3's Android profile disables desktop recomp UI, setup wizard, Vulkan, netplay and Rewind. It uses `[video] renderer = "software"`.
- Desktop CMake settings are preserved.

The patch file `patches/psxrecomp-crash3-android5-shared-gles2.patch` contains the GL fail-closed changes; exact CMake and SDL presenter edits are applied by `scripts/apply_psxrecomp_android5.py`. Product options are applied by `scripts/apply_crash3_android5_config.py`.

## Important limits

- The checked-out game repository has no generated game C. CI therefore configures a framework/setup host, not a playable Crash 3 title.
- The retail disc and BIOS are user-supplied. Neither is committed, downloaded, embedded in the APK, or included in CI.
- The next build gate must prove that the shared library links. APK packaging then needs the SDL Android Java activity, minSdk 22, GLES2 manifest feature and only the ARMv7 ABI.
- A successful host build or APK packaging check is not proof of a game boot. Real device validation on the Mali-450 remains required.
- The initial CPU rasterizer may not reach 60 FPS. Do not lower resolution or claim performance without measurements on the target device.

## Licensing

The selected game project/framework declares PolyForm Noncommercial 1.0.0. Preserve all notices and do not imply commercial redistribution permission. Retail disc and BIOS remain user-supplied.


## SDL3 Android APK packaging

The pinned SDL 3.4.10 Android integration uses the Java Activity/JNI shim; a native .so by itself is not an installable Android app. A product shell now lives under `ports/crash-android5/android-project/app/`; CI copies the Java/resources/wrapper from the pinned SDL template and overlays this product configuration. It packages the already-verified native build outputs rather than compiling a second copy through Gradle:

1. Start from SDL's matching android-project template so the Java org.libsdl.app.SDLActivity implementation stays version-matched to the SDL native library. Add a small product Activity subclass rather than editing SDLActivity directly.
2. Configure the Activity to load SDL3 followed by the app library whose Android CMake output name is main (libmain.so), and pass no desktop-only startup arguments.
3. Build the native `psx-runtime` target with the pinned CMake/NDK configuration first, then package the exact `libmain.so` and `libSDL3.so` outputs as prebuilt JNI libraries. This avoids a second independent CMake build and ensures the APK contains the same ELF objects that passed the native checks.
4. Set minSdk 22, request GLES 2.0 in the manifest (android:glEsVersion="0x00020000"), and keep the Activity landscape/fullscreen policy aligned with the game window. Do not declare Vulkan as a required feature.
5. The bootstrap Activity stages the patched `game.toml` into `getFilesDir()`, imports the user's own SCPH-1001 BIOS through Android's document picker, verifies its expected size and SHA-256, then imports the CUE and every referenced track file into app-private `disc/` storage. Disc data and BIOS are never bundled. Generated game C/assets and save data remain private/external inputs.
6. Build and inspect the APK (manifest SDK/GL requirements, `lib/armeabi-v7a/libmain.so`, `libSDL3.so`, the game config asset, and absence of arm64/x86 ABIs, Vulkan-only dependencies, or API>22 imports). Then install/launch on a device; APK assembly alone is not a gameplay test.

SDL documents API 21 as its Android minimum, so API 22 is within the stated SDL3 platform floor. Its documented Android flow requires the Java SDLActivity shim and a shared library named main; this aligns with the native target currently being built. The SDL3 AAR route is an alternative (Prefab + find_package(SDL3 CONFIG)), but should only be selected if the exact SDL 3.4.10 AAR is pinned and its Java/native versions are kept identical. References: https://wiki.libsdl.org/SDL3/README-android and https://github.com/libsdl-org/SDL/blob/main/docs/README-android.md.

**SDL library-loading constraint:** SDL 3.4.10's `SDLActivity.getLibraries()` loads `SDL3` and then `main`, and `getMainSharedObject()` invokes `SDL_main` from `libmain.so`. The framework's previous CMake defaults forced `SDL_SHARED=OFF` and `SDL_STATIC=ON`, which would embed static SDL into `libmain.so` without providing the `libSDL3.so` JNI library expected by the Java activity. The Android integration patcher now selects `SDL_SHARED=ON` and `SDL_STATIC=OFF` only for Android; desktop keeps its original static preference. CI now requires both ARMv7 shared libraries and checks that `libmain.so` has a `DT_NEEDED` dependency on `libSDL3.so`.

**Writable storage constraint:** the SDL Android activity loads `libmain.so` from `ApplicationInfo.nativeLibraryDir`, which is read-only. PSXRecomp's normal path resolver anchors settings, BIOS/disc caches, memory cards and saves beside `argv[0]`; using that default on Android would point those writes into the APK's native-library directory. The Android-only resolver now uses `SDL_GetPrefPath("Pavo", "Crash3")` and frees SDL's returned buffer. If SDL cannot provide the writable app-private directory, startup fails closed instead of falling back to the read-only library path. Desktop path resolution is unchanged.

**Current status:** the stub-backed native runtime is now verified. Run [#50945571976](https://github.com/ale5is/pvz-port-c-unity/actions/runs/50945571976) completed successfully: QEMU fiber smoke, NDK API22 compile, Android CMake configure, `libmain.so` and `libSDL3.so` both passed ELF32/ARM/DYN checks, and `libmain.so` has `DT_NEEDED: libSDL3.so` plus only Android system GLES2/EGL dependencies. Commit `d45b24f9` adds the writable-storage correction; its native run [#50946282820](https://github.com/ale5is/pvz-port-c-unity/actions/runs/50946282820) is still in progress at last check. Commit `ed0438e7` adds the SDL3 3.4.10 API22 ARMv7 APK shell and SAF import bootstrap; run [#50947253893](https://github.com/ale5is/pvz-port-c-unity/actions/runs/50947253893) is building the complete native+APK workflow. Do not call it playable: `PSXRECOMP_REQUIRE_GAME_C=OFF` deliberately builds a stub-backed runtime host, and generated Crash 3 game C is still absent.
