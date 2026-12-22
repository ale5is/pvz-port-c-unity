# Android 5 renderer ownership and surface lifecycle

This note records the ownership boundary in the pinned Horizon 0.7.8 source. The current clean-source patch chain transfers the existing event-thread GLES2 Runtime from Loading into Game; this document remains an architectural constraint, not proof of device rendering or full feature parity.

## Current wgpu ownership

In `crates/horizon-client-render/src/gfx.rs`, `Renderer` owns the complete wgpu graph:

- `Instance`, `Adapter`, `Device`, and `Queue`;
- the live `Surface`, an optional spare surface, and surface configuration;
- pipelines, buffers, textures, frame arenas, upload queues, and presentation state;
- device-loss state and frame-in-flight bookkeeping.

The renderer is not merely a draw function. It creates GPU resources, submits uploads even when a frame is skipped, acquires/presents a surface texture, recovers lost/outdated surfaces, and can temporarily render screenshots offscreen.

## Existing replacement lifecycle

The current Android renderer replacement path has two distinct execution domains:

1. The event/window thread owns the live native window surface. It polls the old device, releases/suspends the surface, and later activates the replacement.
2. A background worker prepares a replacement renderer using a `ReplacementContext`. `background_context()` clones the instance/adapter/device/queue and configuration but deliberately carries no live surface.
3. On successful handoff, `activate_replacement()` transfers/recreates the surface and resizes it for the current window.
4. On Android resume, `recreate_surface()` creates a fresh surface. The Android implementation intentionally drops a spare surface rather than reusing a surface tied to a destroyed native window.

This is deliberate lifecycle behavior. A port must not move EGL window-surface creation, destruction, or presentation onto a worker merely because GPU resources are prepared there.

## Game renderer lifecycle abstraction

The active patch chain no longer leaves the three historical Game lifecycle calls as concrete WGPU accesses:

- `previous.device.poll(...)` and `r.device.poll(...)` are routed through `RenderBackend::wait_idle`.
- `previous.background_context()` is replaced by `RenderBackend::replacement_context`, returning an owned, backend-tagged opaque `BackendContext`. The WGPU constructor performs a checked downcast to `ReplacementContext`; a context from another backend is rejected rather than reinterpreted.
- Surface suspend/recreate/resize/release calls are routed through `RenderBackend` lifecycle methods. The live surface remains on the event/window thread; the opaque replacement context is the worker-preparation boundary.

These changes remove the old direct callsites; they do not make the WGPU renderer itself usable as a GLES2 renderer. The desktop WGPU renderer still owns its device, queue, surfaces, resources and compositor. Android's GLES2 backend has its own EGL Runtime and native GL resources.

## Desktop splitscreen remains WGPU-only; Android uses a single-window wrapper

`renderer-game-android-split.py` now selects `game/split.rs` only for non-Android targets and selects `game/split_android.rs` for Android. The desktop `Split`, `Compositor`, `windows.rs` and `players.rs` implementation remains unchanged and is not exposed as a fake GLES2 capability.

The Android adapter deliberately retains the `Split<'a>` type expected by `session::Session`, `App::Ready`, `Loading::finish`, event callbacks and error reporting, but its only field is the host `Game<'a>`. It delegates `suspended`, `resumed`, `window_event`, `device_event`, `about_to_wait` and `exiting` to that Game. It re-exports the shared `split::Hud` data type and keeps the Game HUD draw implementation available; desktop-only `Split` HUD controls are cfg-gated.

Android has no split compositor or extra-window creation. If a split-guest option or `HORIZON_SPLIT` is requested, the adapter warns and continues in the sole host window. It must also clear `host.options.split_guest` before returning: that flag suppresses host-only quit/save behavior, which would otherwise leave the only Android player unable to quit or save normally. The regression test now checks that the flag is cleared before the wrapper is returned, that the adapter contains no WGPU compositor/extra-window construction, and that patcher replay is idempotent.

`Game.renderer` remains a concrete desktop `Option<Renderer>` alongside the separate native GLES2 Game backend slot. The previous broad boxed-owner attempt is not reintroduced: remaining direct WGPU service consumers must be migrated or explicitly desktop-gated before changing ownership.

## WGPU-only renderer debug controls

The control-socket A/B commands section-draws, section-indirect, sky-order,
settled-terrain, static-cutout, terrain-passes, section-cull and section-sides
dispatch through fallible GameRendererBackend capabilities. The WGPU adapter
forwards to the existing Renderer methods and state without changing their
behavior. Native GLES2 explicitly returns RenderBackendError for every
unsupported setter and state query; it does not report a default value or a
successful no-op. This migration does not change Game.renderer ownership or
the splitscreen path.

## GLES2 backend contract

The GLES2 implementation must own its own graphics objects and lifecycle:

- EGL display/config/context and GLES2 capabilities belong to the GLES2 backend.
- An EGL window surface is tied to the current Android native window and is only created, resized, presented, and destroyed on the thread/domain allowed by the Android window lifecycle.
- Background preparation may build CPU-side meshes, packed atlas data, shader sources, and upload descriptions. It must not touch a window surface or issue GLES calls without a current context on the owning thread.
- Resume creates a new EGL window surface for the new native window; it must not reuse an EGLSurface associated with a destroyed ANativeWindow.
- Context loss is distinct from surface loss. If Android destroys only the window surface, retain/reuse the context only when the platform confirms it remains valid; otherwise rebuild GPU resources from retained CPU-side data.
- Frame submission, resource upload, and presentation need explicit ownership and ordering. A generic `upload/render` trait is insufficient while it hides context affinity, pending uploads, surface loss, and in-flight work.

The existing wgpu renderer remains the PC renderer. The Android GLES2 backend should be a separate implementation behind a narrow, backend-neutral game-facing contract; do not replace wgpu types with fake GLES2 equivalents.

## Required next design sequence

1. Define a CPU-side prepared-renderer payload that can cross to a worker without carrying GPU handles.
2. Define event-thread lifecycle operations: attach native window, suspend/detach surface, resume/recreate surface, resize, and present.
3. Define context-thread operations: create context, upload prepared resources, execute frame, drain/delete resources, and recover context loss.
4. Decide whether Android uses one persistent GL thread or a strictly event-thread-owned context. Enforce that choice in code and tests.
5. Only then migrate game call sites and connect the existing GLES2 terrain/HUD prototypes to real Horizon mesh and atlas data.

## Verification boundary

The ownership audit checks the pinned source after patch application. Passing that static audit only proves that the known wgpu leaks have not silently multiplied; it does not prove compilation, EGL correctness, GLES2 rendering, APK installability, or operation on the Philips QM152E.
