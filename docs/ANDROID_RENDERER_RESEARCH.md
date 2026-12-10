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
check image correctness. The profile defaults entity visibility culling on for new Android installs and preserves the player's saved culling choices; cave culling keeps its upstream default. These are visibility optimizations, not distance or simulation limits.

### 3. FrameScale is not dynamic resolution

The Android `gfx/frame_scale.rs` helper allocates a reusable render target and
copies it to the native surface content rectangle when the presentation
surface dimensions/content rectangle differ. It is not a feedback controller
and does not automatically change render scale based on GPU load.

The current low-memory profile does not force a 75% render scale: it preserves the player's selected world resolution. A future adaptive-resolution feature would need delayed GPU timings, hysteresis and safe bounds, and must avoid oscillating when GPU timestamps are unavailable. It should be a separate opt-in change with visual and thermal tests.

### 4. Indirect multi-draw remains a separate optimization

The current Pavo patch restores the 0.7.7 opt-in GPU-batching path around indirect terrain multi-draw. Android must be out of compatibility mode before it requests `INDIRECT_FIRST_INSTANCE`; the adapter must advertise that feature and `INDIRECT_EXECUTION` must also be present before multi-draw is used. Unsupported adapters retain direct draws. This does not enable GPU occlusion culling and should not be conflated with it.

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


## Additional Rust Android projects

### Kestrel

https://github.com/NepThunder/Kestrel is a detached Starling-engine fork that
packages the same Rust Minecraft Java 26.3 client with a WASM mod SDK and
in-launcher mod catalog. Its renderer and Android performance report are
derived from the Starling codebase, so it is useful for app architecture and
mod integration, but it is not an independent renderer-performance result.

### Rayan-XOO/Horizon

https://github.com/Rayan-XOO/horizon is another Android port of the Horizon
Rust client. Its README reports about 2.2 GiB RAM use and recommends 4 GiB or
more, with render distance 4–6 on weaker devices. That is an important warning:
a low render distance alone does not prove the full app fits in a 2 GiB phone.

Its renderer contains two different GPU-culling ideas which must not be
confused:

- The older depth-box occlusion pass (`HORIZON_GPU_CULL`) is explicitly
  opt-in on Android. The source documents an Adreno tiler correctness issue:
  sections could disappear briefly while blocks changed. Adreno's test-in-
  shader path is used instead of the forced early-depth path for that case.
- The newer `gpu_culling.rs` is a separate compute-based terrain path. It moves
  near solid-section visibility filtering and indirect draw-list construction
  from the render-thread CPU to GPU compute. It requires
  `MULTI_DRAW_INDIRECT_COUNT`, compute shaders, at least eight storage buffers
  per shader stage, compatible indirect first-instance behavior and compatible
  arena layouts. It has asynchronous readbacks, CPU fallback for unsafe frames,
  explicit out-of-video-memory shutdown and extensive CPU-reference/shader tests.

The newer pass is exposed as Off / On / Auto. Auto uses 240-frame median windows,
requires the CPU to be at least 1.3 times the GPU time and above 1.5 ms for two
windows, then runs a trial. It keeps the trial only when the slower side improves
by at least 3%; rejected trials are undone and retried after 5 minutes, then
20 minutes, then not again during that run. Missing GPU timestamps leave Auto
unchanged. This is a strong design for avoiding a GPU-side optimization on a
GPU-bound phone.

The same fork has Dynamic Resolution. It uses delayed GPU timestamps, a median
window with at least eight samples, a 5% margin around the target frame time,
5-point scale steps, and a one-second settling period. Its gentler shader-pack
mode uses longer windows, larger steps and an eight-second settling period.
It keeps the configured scale as the floor and moves up only when the projected
pixel cost still fits under the target.

**Porting assessment:** these two features are high-value research targets,
especially GPU Culling Auto for CPU-bound scenes and Dynamic Resolution for
GPU-bound scenes. They are not small patches: the compute culler is a separate
multi-thousand-line module plus WGSL, settings, UI, lifecycle/fallback handling
and renderer integration. Rayan's renderer has diverged substantially from the
pinned Starling renderer, so copying only its module would be unsafe. First
compare the dependency versions and renderer data structures; then port behind
capability checks and Off-by-default settings, with a CPU reference and device
tests. Dynamic Resolution is the smaller and more realistic first port.

### Horizon Thor

https://github.com/CIB/horizon-thor is another Android build of the Rust
Horizon client. Its inspected renderer has capability-gated indirect
multi-draw, but the inspected revision does not expose the same separate
compute-based GPU culling implementation or Starling's opt-in Android
performance report. It is useful as an alternate Android integration reference,
not yet as evidence of a better 2 GiB performance profile.

### Weft

https://github.com/Weft-Rust/Weft is a separate Rust voxel sandbox, not a
Minecraft-compatible port and not a reader of Minecraft worlds. Its GPU
terrain generation, distant terrain and Android Vulkan support are useful
engine research, but its world/game architecture cannot be transplanted into
PavoHorizon while preserving Minecraft behavior and save compatibility.


### Pomme

https://github.com/PommeMC/Client is a separate Minecraft Java client rewritten
in Rust and Vulkan, with an early arm64 Android APK project. Its Android README
says the port is early, has no singleplayer on Android yet, and has only been
tested through an emulator; it explicitly warns that emulator performance says
nothing about real phones. Therefore its desktop renderer and chunk allocator
are worth studying, but its current Android branch is not evidence of 2 GiB
phone compatibility.

Useful source areas include `pomme-client/src/renderer/chunk/` (mesh buffers,
mesh columns, block lighting and a TLSF allocator), `renderer/distant/`
(GPU distant terrain and worker pipeline), and the custom GPU allocator. The
renderer has an occlusion graph and chunk mesh packing. These are possible
memory/allocator references, not code to transplant without matching the
world's data model.

### Torch Client

https://github.com/torch-client/torch-client has a real arm64 Android APK in
release `v0.1.14` (about 48 MB). It is a Rust Minecraft client using Bevy
0.19, with an Android NativeActivity, touch controls and a mobile build
feature set. Its README's 700 MB versus 2.3 GB memory and 400 versus 180 FPS
figures are not identified as measurements from a 2 GiB Android phone, so they
must not be treated as such.

Useful ideas to inspect include Bevy's render scheduling, the separate GPU
benchmark scene, Android performance hints (`src/platform/perf_hint.rs`),
render-range controls and optional renderer features. Its renderer uses wgpu
29 rather than the pinned Starling wgpu 30.0.1, and Bevy's render graph is
structurally different from Horizon's custom renderer. Treat it as an
architecture/performance reference rather than a drop-in patch.

### Crust

https://github.com/11adyy/crust is a standalone voxel engine, not a Minecraft
client, and its README identifies Windows as the primary development/release
target. Its compute frustum/Hi-Z culling, packed quads, shared GPU arenas,
indirect-count draws, asynchronous mesh workers and bounded streaming queues
are useful renderer research. There is no verified Android build or mobile
benchmark in the inspected repository, so it is not an Android-port candidate
at this stage.
