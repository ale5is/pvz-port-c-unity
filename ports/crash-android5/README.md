# Crash Bandicoot Android 5.1 port workspace

Target: Android 5.1/API 22, `armeabi-v7a`, Mali-450, OpenGL ES 2.0, 1 GiB RAM class.

This directory contains an independently authored GLES2 native-library probe, a PS1 1024x512 VRAM presenter, a JNI bridge, and a minimal Android `GLSurfaceView` probe app. It is not yet a game port. The Java app is intended to run on API 22+ with `armeabi-v7a`; its APK build is gated by GitHub Actions. The native library expects the host app to make an EGL/GLES2 context current before calling its exported functions.

## Build with Android NDK

From this directory, configure with an installed Android NDK CMake toolchain:

```sh
cmake -S . -B build-android \
  -DCMAKE_TOOLCHAIN_FILE="$ANDROID_NDK/build/cmake/android.toolchain.cmake" \
  -DANDROID_ABI=armeabi-v7a \
  -DANDROID_PLATFORM=android-22 \
  -DCMAKE_BUILD_TYPE=Release

cmake --build build-android --parallel
```

Output: `build-android/libcrash_android5_gles2.so`.

The GitHub Actions workflow builds the shared library and the Gradle probe APK, then checks that the APK contains `lib/armeabi-v7a/libcrash_android5_gles2.so`. [Latest successful APK artifact (workflow run 77)](https://github.com/ale5is/pvz-port-c-unity/actions/runs/50920173153). The current validation state is tracked in `PORT_STATUS.md`; this APK is only a GLES2 renderer probe, not a game port.

## Install the probe APK

Download `app-debug.apk` from the [latest successful Actions artifact](https://github.com/ale5is/pvz-port-c-unity/actions/runs/50918107917), transfer it to the Android 5.1 device, and install it. With USB debugging enabled, the same APK can be installed from a computer:

```sh
adb install -r app-debug.apk
```

The app toggles between synthetic 16-bit PS1 VRAM bars and a 32-bit ARGB8888 software-frame pattern. It tests APK loading, JNI, EGL/GLES2 context creation, shader compilation, RGB565 texture upload, 4:3 viewport fitting, and the GL draw call. It does not contain Crash game code or assets. The screen must still be checked on the actual Mali-450 device; CI cannot prove driver behavior.

## Current probe API

- `crash5_gles2_init()`: compile/link the GLES2 color shader. Call with a current context.
- `crash5_gles2_resize(width, height)`: fit a centered 4:3 viewport into the surface.
- `crash5_gles2_clear(r, g, b, a)`: clear the color buffer.
- `crash5_gles2_draw_triangles(vertices, count)`: draw interleaved position/RGBA vertices.
- `crash5_gles2_present_vram(vram, x, y, width, height)`: convert a selected rectangle from a stable full 1024x512 PS1 VRAM snapshot to GLES2 RGB565.
- `crash5_gles2_present_rect(pixels, width, height)`: present a tightly packed display rectangle copied under the upstream GPU snapshot mutex; this is the intended race-safe PS1Recomp integration path. PS1 STP is discarded from display output.
- `crash5_gles2_present_argb8888(pixels, width, height)`: present the PSXRecomp software renderer's tightly packed little-endian `0xAARRGGBB` output. The texture upload reads BGRA bytes and the GLSL ES 1.00 shader swaps red/blue.
- `crash5_gles2_shutdown()`: delete GL objects while the context is current.
- `crash5_gles2_context_lost()`: reset handles and release CPU staging memory after EGL destroys the context; makes no GL calls.

The host tests cover RGB565 conversion, strided VRAM rectangles, ARGB8888 little-endian byte layout, PS1 GPUSTAT display dimensions, and 4:3 portrait/landscape viewport fitting. Do not pass PS1Recomp's raw `getDisplayVRAM()` pointer across threads: its current getter is unlocked while the VBlank snapshot writer uses a mutex. Add/use a locked `copyDisplayRect()` upstream and then call `crash5_gles2_present_rect()`. The PS1Recomp reference renderer uses a CPU software rasterizer, so this presenter is designed to display its completed VRAM rather than reimplement game primitives.

## Status

See [PORT_STATUS.md](PORT_STATUS.md) for exact implementation and validation state.

## Research records

- [Trilogy Android 5.1 technical research](../../docs/crash-trilogy-android5-research.md)
- [Audited upstream revisions and license status](../../docs/crash-trilogy-android5-upstream-pins.md)
- [PS1Recomp GPU snapshot / GLES2 integration map](../../docs/ps1recomp-android5-integration-map.md)
- [PS1Recomp ARMv7 build blockers](../../docs/ps1recomp-armv7-blockers.md)
- [Existing PSXRecomp Android framework: ARMv7 feasibility](../../docs/psxrecomp-android-armv7-feasibility.md)
- [Proposed ARMv7 framework/game-template patches](patches/README.md)
