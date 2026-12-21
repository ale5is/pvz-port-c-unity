# Crash 2 ARMv7 renderer guard proposal

Applies to the pinned Android framework tree:
`igawa6/Tomba2RecompDS/psxrecomp-v4` at
`bc5b8561e655bd32a6c2c3f6753cc2d47df83014`.

The exact pinned runtime CMake links `GLESv3 EGL android log` and compiles the
optional GL renderer even when the selected game config is software. The
Android manifest declares GLES2 as the feature floor and documents that the
software rasterizer is presented through SDL's GLES2 renderer. The GL renderer
source itself contains ES3-level APIs and must not be selected on Mali-450.

This patch proposes a compile-time ARMv7 guard:
- CMake defines `PSX_ANDROID_FORCE_SOFTWARE_RENDERER=1` only for
  `ANDROID_ABI=armeabi-v7a`.
- Runtime selection forces renderer 0 after config, saved settings, launcher
  seed and CLI have been read, so a stale setting cannot select GL/Vulkan.
- The guard is intentionally scoped to ARMv7 Android and does not change
  desktop, x86 Android or arm64 builds.

The Android target still links GLESv3 as a system library because the pinned
framework currently compiles the GL renderer and its ES3 entry points. This
patch does not claim that a GLES3-capable GPU is available: it prevents the
runtime from requesting that renderer. The SDL3 Android CPU-frame presentation
path must still be tested on the API22/Mali-450 device.

This is a proposed patch, not applied to upstream and not yet verified by
`git apply --check` or a full framework build. Do not replace GLESv3 with
GLESv2 without first separating or stubbing the ES3 GL renderer source.
