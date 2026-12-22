# Crash 3 Android 5.1 runtime integration audit

Audited 2026-12-22 against:
- Game project: `alexbeavs-ps1-ports/crash-bandicoot-3-warped-recomp` at `e6984dd0e73bdf21f36095b525c91739d2ce90f2`.
- Framework: `Alexbeav/psxrecomp` at `b3bb8c59cbd2446f6fd74234a0f3638ba6113e32`.
- SDL: release 3.4.0 Android documentation and headers. Framework source vendors SDL3 3.4.10.

## What is confirmed

1. SDL3 Android supports minimum API 21, so API 22 is inside its documented floor.
2. SDL Android uses a Java `SDLActivity` + JNI bridge and expects the app's native game library to be a shared library named `libmain.so`.
3. SDL's Android project supports CMake; the Gradle app can point externalNativeBuild at the game CMake project.
4. The PSXRecomp runtime has a CPU software rasterizer (`gpu_sw_renderer.c`) and the normal window/presentation loop uses SDL_Renderer when the selected video renderer is neither OpenGL nor Vulkan.
5. Game config parser accepts `[video] renderer = "software"` and maps it to renderer mode 0.
6. SDL3 Android provides GLES2 headers and the Android project declares OpenGL ES 2.0 as its minimum required feature.
7. The Crash 3 project currently pins desktop OpenGL in `game.toml`, and its CMake forces the desktop recomp UI, setup wizard and Vulkan on. Those defaults are not suitable for Mali-450 GLES2/API22.
8. The framework runtime CMake currently creates `add_executable(${target} ...)`, so it does not yet emit the `libmain.so` Android requires.
9. `gpu_gl_renderer.c` is compiled unconditionally and includes SDL's desktop `SDL_opengl.h`; it dynamically loads GL 3.x entry points and also contains direct desktop GL calls including `glGetTexImage`, `glReadBuffer`, and `glClearDepth`, which are not GLES2 APIs. Simply linking GLESv2 is not enough to make this renderer a valid GLES2 backend.
10. `main.cpp` creates an SDL OpenGL context only when renderer mode 1 is selected. In software mode it creates a normal SDL window and SDL_Renderer; this is the viable first Android path.

## Patch prepared

`ports/crash-android5/patches/crash3-android5-gles2-game-config.patch`:
- For Android only, disables the desktop recomp UI, setup wizard, Vulkan and netplay.
- Keeps production/debug settings conservative.
- Changes Crash 3's video mode from OpenGL to software.
- Leaves all non-Android desktop project settings unchanged.

The patch is validated by GitHub Actions before being considered applicable.

## Required next patch — framework Android host

The framework needs an Android-specific target branch in `runtime/runtime.cmake`:
- Build the runtime target as `SHARED`, output name `main`; retain `add_executable` unchanged for desktop.
- Link Android system libraries required by the SDL/NDK host (at minimum validate `android`, `log`, `EGL`, `GLESv2`, `Threads::Threads`, and `CMAKE_DL_LIBS` as applicable).
- Skip desktop OpenGL package resolution on Android.
- Keep the existing PSX CPU software rasterizer and SDL_Renderer presentation path.
- Do not claim the desktop GL renderer is GLES2. Either exclude it behind an explicit software-only build and supply audited inert stubs for every referenced GL API, or add a proper GLES2 renderer port. The latter is a separate project and is not needed for first boot.

The Android app wrapper must vendor the pinned SDL3 `android-project` Java activity/manifest and point Gradle CMake at a controlled top-level Android build. The app must stage the game config and allow the user to import their own disc and BIOS; neither input belongs in the repository/APK.

## No-game-data CI strategy

Crash 3's CMake normally requires generated game C. GitHub CI does not have the user's retail disc or BIOS, and must not invent or bundle them. First create a framework-only / stub runtime target that proves:
- CMake configures with Android NDK API 22 and `armeabi-v7a`.
- The shared `libmain.so` links against the pinned SDL3 Android build.
- The ARMv7 fiber backend is linked into that library.
- The APK declares minSdk 22 and GLES2 and contains only ARMv7 native libraries.
This is a host/runtime packaging gate, not a Crash 3 boot test. The real title build follows when the user's local legal disc/BIOS generation output is available.

## Performance and device constraints

- Target: Android 5.1/API22, ARMv7, Mali-450, GLES2, 1 GiB RAM.
- The initial CPU rasterizer path may be too slow for 60 FPS; do not reduce game resolution or claim a frame rate without measuring.
- Disable high-resolution textures, supersampling, interpolation, Vulkan, OpenXR, desktop UI, and background compile workers in the initial device profile.
- Measure peak RSS, Java heap, native heap, frame pacing and thermal throttling on the actual device before optimizing.

## Legal and licensing

The selected Crash 3 project/framework is PolyForm Noncommercial 1.0.0 according to its repository license. Preserve notices and do not imply commercial redistribution permission. Retail disc and BIOS remain user-supplied.
