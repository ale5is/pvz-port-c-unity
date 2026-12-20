# Horizon 0.7.8 Android 5.1 GLES2 migration — architecture design

**Status:** approved architecture; implementation remains in progress.

## Goal

Make the pinned Horizon 0.7.8 client usable on Android 5.1 / API 22, ARMv7
(`armeabi-v7a`) and a GLES 2.0 / GLSL ES 1.00 Mali-450 GPU, while preserving
the existing desktop WGPU renderer and the desktop behavior of the upstream
client.

The performance target is 60 FPS at the device's 1280×720 output resolution
and the user's configured chunk distance. Those two settings must not be
reduced to manufacture an FPS result. An explicit optional low-effects mode is
allowed. The HUD and hotbar layout are out of scope and must remain unchanged.

## Fixed source and device

- Repository: `ale5is/pvz-port-c-unity`.
- Branch: `port/android-5-low-end`.
- Upstream source: `upstream/horizon-078`, pinned commit
  `68a2c4dd1b9a9e511ad3758a79ab772b6f9e5b29`.
- Device target: Philips QM152E, Android 5.1 / API 22, ARMv7, Mali-450 MP,
  1 GiB RAM and 1280×720 output.
- Graphics API: GLES 2.0 and GLSL ES 1.00. Do not assume GLES3, Vulkan or
  vertex texture fetch.

## Architecture decision

Keep two real renderer implementations behind backend-neutral CPU contracts:

1. **Desktop:** retain Horizon's existing WGPU `Renderer`, its `Device`,
   `Queue`, surfaces, pipelines, resources, WGSL path, compositor and existing
   desktop behavior. Android work must not replace, weaken or silently alter
   this path.
2. **Android 5:** use the native GLES2 Runtime, EGL ownership and GLSL ES 1.00
   shaders. It owns its own GL resources, upload queue, context/surface
   lifecycle and pass graph. It must not construct a fake WGPU device or claim
   unsupported WGPU capabilities.
3. **Shared CPU layer:** gameplay, world state, CPU meshes, frame data,
   resource descriptions, animation state, policies and renderer-neutral
   contracts. Shared types must not import WGPU, EGL or raw GLES handles.

This is an additive second backend, not a conversion of WGPU into GLES2.
The intended final Game owner is target-specific: desktop retains the concrete
WGPU `Renderer`, while Android will own `Box<dyn GameRendererBackend>`. That
owner switch is deliberately deferred until all direct WGPU-only Game
consumers are migrated or desktop-gated. The first Android boxed-owner attempt
produced 389 ARMv7 compile errors across gameplay, diagnostics, packs, settings
and UI callsites, so it was reverted rather than adding fake WGPU fields or
blindly rewriting hundreds of calls. Shader-pack/native-shader operations
already dispatch through the backend contract and GLES2 rejects unsupported
packs before WGPU work. The Android split adapter keeps one host window and
delegates events to `Game`, while the desktop WGPU compositor remains unchanged.

The Android EGL Runtime currently remains owned by Loading. The
`Loading::finish` GLES2 guard is fail-closed and must remain until the complete
Frame graph, world-asset handoff, Game consumers and lifecycle are ready.

## Contracts and ownership

### Frame v1

- Preserve the existing 71-field Frame v1 schema and its Rust/C++ wire layout.
- For every field, record its producer, encoder, ABI descriptor, native
  decoder, consumer, render pass, order, limits and failure behavior.
- Schema validation is not render coverage. No field is complete until the
  native consumer uses its payload correctly in the correct pass.
- Validate composite spans and nested payload bounds before allocation,
  pointer use, GL work or framebuffer clear. Borrowed views must not outlive
  the Rust `FrameArena` that owns their bytes.
- Reject unsupported non-default inputs before clear/present. Never silently
  drop a pass, return fabricated metrics or report a successful no-op.

### GLES2 renderer

- Use only GLES2 core operations and verified extensions; compile/link actual
  GLSL ES 1.00 programs.
- Convert integer/array/flat-varying desktop data to explicit CPU-packed
  attributes and 2D atlas sampling where required.
- Keep pass ordering, depth, blend, cull, scissor, framebuffer and sampler
  state explicit. Restore shared GL state after temporary pass changes.
- Preflight all bounded allocations before clearing the frame. On any failure,
  preserve CPU recovery data and leave the last valid resource state intact.
- Keep WGPU shader packs unsupported on GLES2 until a distinct compatible
  shader-pack pipeline exists; reject them before file reads, allocation,
  worker submission or GL work.

### EGL and threads

- One EGL Runtime owner moves Launcher → Loading → Game on the allowed event
  thread; startup rollback returns the same owner to Launcher.
- Window surfaces are bound to the current `ANativeWindow`. Never reuse a
  surface after its native window is destroyed.
- Distinguish surface loss from context loss. Context generations invalidate
  GPU residency; retained CPU meshes, atlases and source data drive recovery.
- Background work may prepare CPU data only. GL calls and window-surface
  operations require the current context and its designated owner thread.

### Streaming and resources

- Keep Game's queue merge, stale/unloaded filtering, nearest-first ordering,
  time budget and `Streaming::free` semantics identical across backends.
- Keep upload/delete queues bounded and generation-aware. Failed uploads retain
  the exact source mesh for retry; no mesh or resource is lost on context loss.
- Resource-pack reload is transactional: prepare and budget first, publish only
  after all required resources are ready, and preserve the previous live pack
  on failure.
- Track CPU, staging, atlas, texture, VBO and framebuffer peaks independently.
  Respect ARMv7 address-space limits and the device's 4096 px texture maximum.

## Migration workstreams and dependency order

1. **Reproducible source chain:** pin and validate the clean upstream input;
   make every bootstrap/patcher deterministic and idempotent; close CI failures
   before extending the chain.
2. **CPU contracts and Frame v1:** freeze the shared frame family, ABI,
   camera/view construction, field validation, ownership and error semantics.
3. **Native pass graph:** complete missing vanilla passes in dependency order,
   using small deterministic fixtures and WGPU output as the reference.
4. **Game/Launcher integration:** migrate WGPU-specific Game consumers without
   changing desktop behavior; connect real Frame, meshes, assets and services
   to the GLES2 Runtime only after contracts are complete.
5. **Streaming, memory and packs:** finish queue ownership, LOD, atlas/texture
   lifetimes, context recovery and transactional resource reload.
6. **Lifecycle and Android platform:** complete the single EGL owner, API-22
   input/audio/permissions, ARMv7 dependency isolation and native linking.
7. **Acceptance and optimization:** validate desktop WGPU regressions, host
   contracts, ARMv7/API-22 library, APK, then physical Mali-450 behavior. Tune
   batching, culling, worker scheduling and memory without lowering output
   resolution or chunk distance.

## Current verified boundary

- The 71-field Frame v1 schema and descriptor validation exist, but the
  migration status explicitly says this does not mean all fields are rendered.
- Terrain/LOD queues, sky, celestial, weather, clouds, selected entity/hand,
  outline/debug, HUD, world border and other selected native passes exist in
  partial form. Water/underwater, full material parity, post effects/menu blur,
  shader-pack custom stages and remaining unsupported Frame families are still
  blockers; consult the live master replacement and Game frame audits for the
  exact per-field status.
- `Game.renderer` remains concrete WGPU; the GLES2 Runtime remains in Loading;
  `Loading::finish` remains guarded.
- Host/static tests, C++ syntax checks, ARMv7 compilation, APK packaging and
  physical-device tests are separate evidence levels. Do not report one as
  another.

## Non-negotiable constraints

- Keep desktop WGPU and its behavior intact.
- Android 5 target remains API 22, ARMv7, GLES2 and GLSL ES 1.00.
- Do not reduce 1280×720 output resolution or configured chunk distance.
- Do not alter HUD/hotbar layout.
- Do not add placeholder passes, fake WGPU objects or false-success fallbacks.
- Do not remove the Loading → Game guard early.
- Do not build an APK or test on the device without explicit authorization.
- Do not claim 60 FPS until measured on the target hardware.
