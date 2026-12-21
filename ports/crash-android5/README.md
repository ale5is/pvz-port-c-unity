# Crash Bandicoot Android 5.1 port workspace

Target: Android 5.1/API 22, `armeabi-v7a`, Mali-450, OpenGL ES 2.0, 1 GiB RAM class.

This directory begins with an independently authored GLES2 native-library probe and a PS1 1024x512 VRAM presenter. It is not yet a game port or APK. The native library expects the host app to make an EGL/GLES2 context current before calling its exported functions.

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

No NDK build has been claimed yet; CI/device validation is pending. This is only the GLES2 backend starting point, not an installable APK.

## Current probe API

- `crash5_gles2_init()`: compile/link the GLES2 color shader. Call with a current context.
- `crash5_gles2_resize(width, height)`: set the viewport.
- `crash5_gles2_clear(r, g, b, a)`: clear the color buffer.
- `crash5_gles2_draw_triangles(vertices, count)`: draw interleaved position/RGBA vertices.
- `crash5_gles2_present_vram(vram, x, y, width, height)`: convert a PS1 5:5:5:1 VRAM snapshot to GLES2-supported RGBA 5:5:5:1 and present the selected display rectangle.
- `crash5_gles2_shutdown()`: delete the GL program while the context is current.

Next: verify the packed pixel conversion against known PS1 color vectors, add aspect-fit/letterbox handling, and integrate EGL lifecycle. The PS1Recomp reference renderer uses a CPU software rasterizer, so this presenter is designed to display its completed VRAM rather than reimplement game primitives.

## Status

See [PORT_STATUS.md](PORT_STATUS.md) for exact implementation and validation state.

## Research records

- [Trilogy Android 5.1 technical research](../../docs/crash-trilogy-android5-research.md)
- [Audited upstream revisions and license status](../../docs/crash-trilogy-android5-upstream-pins.md)
