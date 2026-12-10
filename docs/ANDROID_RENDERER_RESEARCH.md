# Android renderer research: Starling and low-end devices

This note records a source-level audit against the exact Starling revision used by
`build-horizon-078-svc-jade.yml`:

- Repository: https://github.com/starling-client/starling
- Pinned revision: `68a2c4dd1b9a9e511ad3758a79ab772b6f9e5b29`
- Renderer: `crates/horizon-client-render/src/gfx.rs`
- GPU occlusion implementation: `crates/horizon-client-render/src/gfx/cull.rs`
- Android performance recorder: `crates/horizon-client/src/android/performance.rs`
- Upstream guide: https://github.com/starling-client/starling/blob/68a2c4dd1b9a9e511ad3758a79ab772b6f9e5b29/docs/android-performance.md

## Findings

### 1. A performance recorder is already present upstream

The pinned source includes an opt-in Android performance recorder. It can write
local JSONL reports with one-second frame/CPU/GPU summaries, percentiles, slow
frames, named CPU spans, worker-task timings, upload queues, resident sections,
render settings and thermal status. It uses a bounded background writer, caps a
recording at 30 minutes and 8 MiB, and retains the latest three reports.

The upstream guide describes enabling **Performance recording** in launcher
Settings, playing a reproducible scene, returning to the launcher and exporting
the report from **Performance report**. No automatic upload is required.

This means we should collect reports from the target 2 GiB phone before making
more speculative renderer changes. The report's GPU timing can be unavailable
on devices without the required timestamp features; CPU spans and frame
statistics remain useful.

### 2. GPU occlusion culling is deliberately blocked on Android

The pinned renderer has a GPU occlusion-culling implementation in
`gfx/cull.rs`. It uses a two-phase process, indirect draw instance counts,
fragment-shader storage writes and delayed asynchronous readbacks. Its own
source comments explain that the extra passes can cost more than the hidden
geometry saves, particularly on tile-based mobile GPUs and low draw counts.

There are two explicit Android guards:
- `Cull::supported` immediately returns `None` on Android.
- Renderer initialization filters the culling object out on Android.

The general capability checks also require Vulkan with
`SHADER_EARLY_DEPTH_TEST`, `INDIRECT_FIRST_INSTANCE`, vertex storage and
fragment-writable storage. The Android runtime has a compatibility mode that
is active unless GPU batching is enabled, but removing the two Android guards
would still expose a path that has not been validated on the target phones.

**Decision:** do not enable GPU occlusion culling in the 2 GiB profile yet.
First test the exact target devices, compare GPU frame-time percentiles and
check image correctness. The existing CPU-side frustum/cave/entity culling
remains enabled by the low-memory profile.

### 3. FrameScale is not dynamic resolution

The Android `gfx/frame_scale.rs` helper allocates a reusable render target and
copies it to the native surface content rectangle when the presentation
surface dimensions/content rectangle differ. It is not a feedback controller
and does not automatically change render scale based on GPU load.

The 75% internal render scale in the low-memory profile is a static default.
A future adaptive-resolution feature would need to use delayed GPU timings,
hysteresis and safe bounds, and must avoid oscillating when GPU timestamps are
unavailable. It should be a separate opt-in change with visual and thermal tests.

### 4. Indirect multi-draw remains a separate optimization

The current Pavo patch removes only the unconditional Android veto around
indirect terrain multi-draw. The original feature checks remain mandatory:
`INDIRECT_FIRST_INSTANCE` and `INDIRECT_EXECUTION`. Unsupported adapters
retain direct draws. This does not enable GPU occlusion culling and should not
be conflated with it.

## Validation plan for a 2 GiB phone

1. Install a build from `optimization/android-2gb-60fps-journeymap` and keep
   the same world, route, camera direction, render distance and resource packs
   for every run.
2. Record at least three minutes after the phone reaches a stable thermal state.
3. Export the JSONL performance report. Compare average and p95/p99 frame time,
   CPU/GPU time, mesh/generation spikes, pending uploads, resident sections,
   thermal status and memory pressure.
4. Repeat with the same scene after changing one renderer option only.
5. Treat 60 FPS as achieved only if sustained frame times remain near or below
   16.67 ms without thermal collapse, crashes or Android memory kills.

Do not combine independent benchmark speedups or infer a 60 FPS guarantee from
another phone's measurements. Starling's published Adreno results are useful
evidence for its own test scenes, not a guarantee for 2 GiB Mali/Adreno devices.

## Related upstream references

- Android performance report guide:
  https://github.com/starling-client/starling/blob/68a2c4dd1b9a9e511ad3758a79ab772b6f9e5b29/docs/android-performance.md
- Renderer implementation:
  https://github.com/starling-client/starling/blob/68a2c4dd1b9a9e511ad3758a79ab772b6f9e5b29/crates/horizon-client-render/src/gfx.rs
- GPU occlusion implementation:
  https://github.com/starling-client/starling/blob/68a2c4dd1b9a9e511ad3758a79ab772b6f9e5b29/crates/horizon-client-render/src/gfx/cull.rs
- Android frame timing:
  https://github.com/starling-client/starling/blob/68a2c4dd1b9a9e511ad3758a79ab772b6f9e5b29/crates/horizon-client-render/src/gfx/frame_timing.rs
- Android performance recorder:
  https://github.com/starling-client/starling/blob/68a2c4dd1b9a9e511ad3758a79ab772b6f9e5b29/crates/horizon-client/src/android/performance.rs


### 5. The launcher defaults to Vulkan Compatibility, not GPU Batching

In the pinned Android launcher source, `RendererMode` has three choices:
Vulkan / GPU batching, OpenGL ES / experimental, and Vulkan / compatibility.
The enum's default is **VulkanCompatibility**. The launch request enables
`gpu_batching` only when the user selects Vulkan / GPU batching. The current
Pavo low-memory patch does not change this launcher choice.

The upstream Android performance guide records a device-specific Adreno 710
comparison at 2560×1600 and 16 chunks: flattened GPU index batches measured
38.37 FPS versus 20.09 FPS for per-section indirect draws in that frozen
scene. The automatic Batching path then measured 38.58 FPS and 22.29 ms mean
GPU time at the same spawn; a moving camera flight measured 31.90 FPS and
27.00 ms. These results show that batching can matter substantially, but also
that it did not reach 60 FPS in that demanding fixture.

**Decision:** retain Vulkan Compatibility as the safe default for now. The
target-device acceptance test must compare Compatibility and GPU Batching
with the same world and camera. If Batching is faster and visually correct on
the actual 2 GiB device, it can be recommended for that device; do not assume
Adreno results transfer to Mali or every Vulkan driver.
