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
- Full `libmain.so` build: running in GitHub Actions; do not call it successful until the job reports success and the ELF checks pass.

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
