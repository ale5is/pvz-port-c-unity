# Android 5 EGL lifecycle and native-window ownership contract

Status (2026-12-23): the native EGL owner and Rust Runtime are integrated into the Android Launcher → Loading → Game event-thread path. Launcher transfers the same owner to Loading; Loading reattaches it and transfers it to Game after startup. The Game backend uses that Runtime and enforces window/context generations. #1984 and #1987 passed the clean-source lifecycle/readiness checks. No physical API-22 suspend/resume or Mali-450 context-loss test has been performed.

Sections below preserve the original pre-integration source audit. Statements that Launcher/Game handoff is unimplemented are historical and are superseded by the current status and the dated integration checkpoint at the end of this document.

- Upstream: `starling-client/starling`
- Revision: `68a2c4dd1b9a9e511ad3758a79ab772b6f9e5b29`
- Target: Android 5.1 / API 22 / ARMv7 / GLES 2.0
- Existing owner: Android `Launcher` before game start, then `Game`; both currently own the concrete wgpu `Renderer`.

## Source behavior that must be preserved

The Android launcher creates its native `Window`, prepares display scaling, and calls `game::loading_renderer(...)` before assigning the renderer to `self.renderer`. The loading renderer is therefore a real rendering owner, not just a static bootstrap screen.

When the launcher resumes with an existing window/renderer, it prepares the display, calls `recreate_surface()`, then resizes to the current window dimensions. When the game is active, `Game::suspended` marks the surface lost, releases touch/input state, pauses the game as appropriate, and calls `suspend_surface()`. `Game::resumed` clears the lost flag, synchronizes pause state, prepares display scaling, resizes, recreates the surface, resizes again using the current window size, and resets frame timing. `Game::exiting` calls shutdown.

A GLES2 backend must serve both launcher and game paths. Replacing only the Game renderer leaves the installer/loading UI on the old backend. Creating an EGL context independently while wgpu still owns/presents the same native window is not a valid coexistence strategy.

## Required ownership model

One Android render owner controls the complete EGL tuple:

- `EGLDisplay`
- `EGLConfig` selected with an ES 2 renderable bit

The native EGL owner prefers an RGBA8888 ES2 window config, then an RGB888-compatible config that does not require alpha, then RGB565; all three choices retain a 16-bit depth buffer. Apply the selected config's `EGL_NATIVE_VISUAL_ID` to the acquired `ANativeWindow` before creating the surface; do not assume every Android 5/Mali display supports alpha-capable windows.
- `EGLContext` created with client version 2
- `EGLSurface` created from the current `ANativeWindow`
- GLES objects created in that context (programs, textures, buffers, framebuffers)

Only the owner thread may create, make-current, resize/recreate, present, or destroy these objects. The native window must remain acquired for as long as an EGL window surface references it. The owner must release its acquired native-window reference after destroying the EGL surface that uses it. The owner must not call GL deletion functions after the context has been destroyed or while another context is current.

EGL/GL FFI and unsafe calls belong in the isolated Android native/FFI layer. Do not weaken `#![forbid(unsafe_code)]` in `horizon-client-render` to put EGL calls there.

## Lifecycle state machine

| State | Meaning | Allowed operations |
|---|---|---|
| `Detached` | No native window or EGL surface is owned | Initialize display/config/context; attach a valid window |
| `Attached(g)` | Window and EGL surface belong to generation `g`; context is current on owner thread | Resize viewport, draw, swap |
| `Suspended(g)` | Generation `g` is no longer presentable; context/resources may be retained only if EGL permits | Stop frame submission; detach current surface if required |
| `Recreating(g+1)` | Old surface is invalid or detached; new native window/surface is being installed | Recreate surface, make current, restore viewport |
| `ShuttingDown` | No new frame or attach requests accepted | Destroy surface, GL resources, context, display in dependency order |
| `Destroyed` | All EGL and native-window references released | No operations |

The generation is a monotonically increasing unsigned integer. Increment it whenever a new native window is attached or an old window is replaced. Every queued resize/draw/present request carries the generation it was created against. Reject stale requests whose generation differs from the active generation. This prevents delayed work from presenting to a destroyed or replaced Android window.

A surface-only recreation may retain the context and GL resources only if the EGL implementation and context lifecycle permit it. If context loss is reported, rebuild every GL object from CPU-owned source data; never assume texture or buffer names survive.

The native owner exposes a context-generation counter through `pavo_egl_context_generation`. It increments when `pavo_egl_resume` has to recreate an `EGL_CONTEXT_LOST` context. The Rust `Runtime::resume` compares this value: unchanged means surface-only resume and existing resources remain valid; changed means the old GLES2 backend is replaced and `is_initialized()` becomes false. Separately, the runtime now owns a `WindowGenerationClock`: initial attachment is generation 1 and every successful surface resume advances it, even when the GL context survives. Initialization, suspend/resume, frame begin, section upload/removal/clear, draw, present, lightmap and animated-atlas update methods require the caller's expected `WindowGeneration` and reject stale generations before any EGL/GL operation. This is an enforced runtime API boundary and is now called by the live Launcher/Loading/Game chain: Loading preflights world assets on its existing Runtime, starts Game, and transfers that same owner exactly once into `Game.native_backend`; Game frame/stream operations dispatch through `GameRendererBackend` on the event thread. This is source-level integration, not physical-device proof of suspend/resume or context-loss recovery. The runtime now retains the initial sprite-atlas pixels, lightmap pixels, and uploaded section vertex/range payloads in CPU memory. Texture recovery storage is independently capped at 32 MiB (terrain recovery storage has its own 32 MiB cap); atlas/lightmap dimensions and byte counts are validated before allocating retained copies. Horizon's lightmap contract is exactly 16×16 RGBA because live lightmap updates upload a fixed 16×16 texture. Animated atlas updates must address an existing source layer and provide exactly one sprite's RGBA pixels. On a changed context generation it creates a fresh GLES2 backend, reinitializes textures, replays every cached section, and only then marks itself initialized. `remove_column` and `clear_sections` keep the CPU cache in sync. This closes the prototype runtime's mesh/texture-loss gap; animated atlas updates are forwarded through the active Game backend and retained for EGL recovery. Physical context-loss replay still requires target-device validation. This counter tracks GL context validity, not native-window generations.

## Event mapping

1. **Initial launcher start:** create window -> acquire native-window reference -> initialize EGL display/config/context -> create window surface -> make current -> set viewport -> create loading/UI resources -> first present.
2. **Launcher pause:** stop frame submissions -> detach current surface as required -> mark generation non-presentable. Keep the context only if it is valid and the backend's policy explicitly allows retention.
3. **Launcher resume:** verify current native window -> if replaced, increment generation and acquire new reference -> destroy old surface -> create new surface -> make current -> query actual drawable size -> set viewport -> resume frames.
4. **Game launch:** transfer the same backend owner or explicitly shut down the launcher renderer before constructing the game renderer. Do not leave two independent EGL owners presenting the same window.
5. **Game suspend/resume:** preserve Horizon's pause/input semantics, but route surface transitions through the same owner and generation checks. Resize only after the new surface is current and its drawable dimensions are known.
6. **Return to launcher:** stop game submissions and release game-only GL resources before launcher resources are restored. Reuse the owner only through an explicit ownership transfer; otherwise fully tear down and recreate.
7. **Exit:** stop submissions -> destroy EGL surface -> release native-window reference -> delete GL resources while context is current (or before context teardown) -> destroy context -> terminate display.

## Failure handling

- Treat `EGL_BAD_NATIVE_WINDOW`, `EGL_CONTEXT_LOST`, failed `eglMakeCurrent`, and failed `eglSwapBuffers` as lifecycle transitions, not as ignorable frame errors.
- On `EGL_CONTEXT_LOST`, invalidate all GPU handles and rebuild from CPU-side atlas, lightmap, mesh and shader data.
- Destroying a lost `EGLContext` is still a checked lifecycle operation. If `eglDestroyContext` fails, preserve its handle, report the EGL error, and stop before creating a replacement or releasing ownership that depends on successful cleanup. A later owner-thread lifecycle call may retry destruction.
- On a failed attach/recreate, do not continue drawing against the previous generation. Keep the app paused or surface-less and report the failure to the existing Android diagnostics path.
- Do not busy-loop while detached or suspended. Frame scheduling must stop until a valid surface is attached.
- Shutdown must be idempotent: repeated pause/exit callbacks must not double-release the native window or destroy an EGL handle twice.

## Integration gates

Before wiring this owner into Horizon:

- [ ] Launcher loading renderer and world renderer both select the same Android backend before GPU resource construction.
- [ ] A single owner controls EGL and the native-window reference across launcher/game transitions.
- [ ] All lifecycle callbacks run on the documented owner thread.
- [x] Runtime generation checks reject stale initialization, lifecycle, frame, upload, draw and present calls.
- [ ] Horizon Game/Launcher pass their active window generation to the runtime.
- [x] Native EGL owner detects context loss and reports a monotonically increasing GL context generation.
- [x] Rust runtime recreates the backend after a generation change and blocks terrain uploads/draws until reinitialized.
- [ ] Launcher/Game callbacks invoke the runtime suspend/resume methods and restore atlas, lightmap, animations and section meshes.
- [x] Runtime context-loss recovery recreates its cached sprite atlas, lightmap and uploaded terrain sections from CPU-owned data.
- [ ] Runtime cache receives the live Game atlas/lightmap and all streaming updates; animated atlas state is still not wired.
- [ ] Desktop wgpu construction and lifecycle remain unchanged.
- [ ] An Android integration test exercises initial attach, suspend/resume, window replacement, context loss and shutdown.

Until these gates are met, the GLES2 NativeActivity prototype remains an isolated renderer experiment. It is not integrated into Horizon's launcher or game loop, and no APK should be described as playable.


## Live Horizon frame integration audit (2026-12-02)

The pinned source was re-opened at `68a2c4dd1b9a9e511ad3758a79ab772b6f9e5b29`. The current native GLES2 runtime is still an isolated implementation; the following are confirmed call-site facts, not assumptions:

- `Game::render` builds one borrowed `Frame` containing the camera, sky/environment, fog, terrain-related state, outline/debug geometry, HUD, entities and spans, glowing geometry, weather, dynamic and colored lights, clouds/lightning, hand/first-person state, screen effects, shader-pack inputs, world border, portal/crumbling sprites, darkness/night vision, boss/menu effects, chunk fade and post effects. It then submits that entire value through `Renderer::render(&frame)`.
- The current GLES2 runtime exposes separate `draw_sections`, `draw_hud`, and `present` operations. Its terrain API accepts an already-built GLES2 vertex stream plus a supplied MVP/camera/fog tuple. Its HUD adapter accepts `HudBatch` and `HudAtlas`. No adapter currently translates the complete Horizon `Frame` into these operations.
- The Android Launcher still creates a concrete wgpu `Renderer` through `game::loading_renderer`, calls `set_loading_ui`, and stores it independently. The Android Game also stores its own `Option<Renderer>`. Replacing only the Game field would leave loading/installer rendering on wgpu and would not provide a single EGL owner.
- The existing event-thread guard intentionally exits the OpenGL renderer-handoff path before the background-context handoff. It is a safety barrier, not a GLES2 selection path. It must remain until the replacement owns the window and can service both launcher and game.
- The GLES2 runtime constructor creates an EGL owner and native backend on the calling thread. Its `!Send + !Sync` ownership and generation checks are deliberate; moving it through the existing background renderer worker would violate the owner-thread contract.

### Required implementation sequence (do not mark complete until all pass)

1. Replace the concrete renderer ownership in Android Launcher, Loading and Game with one event-thread-owned Android renderer owner. Transfer ownership explicitly between launcher/loading/game; never create two EGL owners for one native window.
2. Add a real frame adapter at the Game render boundary. It must consume the live `Frame` and referenced CPU data, not reconstruct a partial frame from global state. It must preserve frame ordering and report unsupported features rather than silently dropping them.
3. Wire resource creation and updates: block/sprite atlas, GUI atlas, glyph patches, glint/end-portal resources, lightmap, animated sprite updates, section meshes, LOD meshes and eviction. Keep CPU copies for context-loss recovery and avoid duplicate full-atlas allocations on the 1 GiB target.
4. Complete the remaining scene/material passes: shader-pack entity spans/shadow-only, OIT/HDR, unsupported entity/hand variants, optional water reflection, full particle parity, post effects and complete GUI screens. Vanilla block-entity geometry, admitted entity overlays, selected particle/item/text/shadow/crumbling paths, weather, clouds, sky, outlines, world border and HUD are already connected; unsupported families fail closed before clear.
5. Continue validating resize/suspend/resume/window replacement/shutdown through the same EGL owner on the winit event thread. Generation checks and CPU recovery caches are implemented; context-loss replay still needs physical-device exercise.
6. Source-level integration audits now cover Launcher and Game call sites and the ARMv7/API-22 native library has been built in CI. Physical API-22 gameplay, APK installation and performance acceptance remain outstanding. A native probe or blue-screen diagnostic APK is not gameplay validation.

### Current completion status (2026-12-23)

- [x] Native EGL owner, ES2 context creation, context-loss reporting and lifecycle generation guards.
- [x] Native GLES2 terrain/HUD primitives and bounded CPU cache/recovery scaffolding.
- [x] HUD batch/atlas conversion and terrain/entity vertex conversion helpers.
- [x] One EGL Runtime transfers from Launcher into Loading on the event thread and reattaches to the resumed window.
- [x] Loading preflights assets, starts Game and transfers the same Runtime exactly once into the Android `GameRendererBackend` slot.
- [x] Live Game Frame submission and active entity/block-entity/stream/surface/UI dispatch call sites are installed in the clean-source patcher chain.
- [ ] Full vanilla Frame/material pass parity and complete GUI screen coverage.
- [x] Live terrain mesh, lightmap, sprite animation and selected HUD/atlas update call sites are connected to the Runtime.
- [ ] Physical end-to-end suspend/resume and context-loss exercise through the actual API-22 game loop.
- [ ] Playable game validation and sustained 60 FPS on Android 5.1 / Mali-450.

GitHub Actions run #2031 passed host audit/contract, Android API-22 source
integration, the live GLES2 readiness gate and the ARMv7/API-22 native-library
build. No APK packaging, installation or physical-device gameplay test is
claimed by that run.

## Build gate hardening (2026-12-02; historical checkpoint superseded by 2026-12-23)

- Added `tools/check_android5_live_renderer_integration.py`. It fails closed while Game or Launcher still owns a concrete wgpu renderer, while the live Game frame has no GLES2 terrain/HUD submission call sites, or while the Android renderer lacks the required frame-pass inputs.
- Moved the two backend API `cargo test` steps behind this gate in the manually dispatched workflow. Therefore a validation run cannot compile the API, native renderer, Android library, or APK while the live renderer integration gate is unsatisfied.
- The gate is expected to fail against the current source. This is intentional: it makes the remaining integration blockers executable and prevents another diagnostic-only APK from being packaged as progress toward a playable game.
- The workflow remains manual-only, and its `run_validation` input remains false by default. No workflow was dispatched and no compilation was started.

## Loading-worker ownership constraint (verified against the pinned source)

The renderer preparation path is a second, distinct ownership boundary that must be removed for GLES2 rather than worked around:

- Loading::prepare_renderer (around lines 20443–20516) currently checks the previous wgpu adapter, obtains previous.background_context(), suspends the old surface for GL, then spawns a dedicated Renderer preparation worker.
- That worker calls Renderer::new_with_context(...) and waits for the wgpu device to become idle. The native GLES2 Runtime is deliberately !Send + !Sync, so it cannot be captured by this closure or transported in BackendContext (Box<dyn Any + Send>).
- The current renderer-gles2-event-thread.py guard returns before this handoff for GL. This is correct: removing it without replacing the worker path would either move EGL/GL ownership to the wrong thread or contend with the old wgpu surface.
- Loading::finish (around lines 20818–20940) activates a prepared renderer or reuses/builds the loading renderer, then assigns the result to game.renderer. This is the natural event-thread transfer point, but it currently transfers a concrete wgpu Renderer.

The active clean-source chain now applies this separation: WGPU background preparation remains desktop-only, while Android keeps the existing EGL Runtime on the winit owner thread. `Loading::finish` initializes that Runtime in place before consuming Loading state, calls `start_game`, then transfers the same owner into `Game.native_backend` exactly once. The GLES2 Runtime is never moved through the WGPU `BackendContext + Send` replacement worker. The Launcher retains the same Runtime when game startup returns or fails before Loading takes ownership.

The live integration gate was tightened in commit ba14592584c54b8d5e9f1de6859842553983eab4 and corrected in c3ee5d7395a6d543996276b07c63d39952497f4a: terrain/HUD/launcher checks now require member-call syntax after comment removal, instead of accepting a method declaration, comment or TODO containing the same substring. This makes the gate harder to satisfy accidentally; it does not claim the integration is complete.

## Event-thread ownership regression audit (2026-12-02)

Added `tools/check_android5_event_thread_ownership.py` and placed it immediately before the live-renderer integration gate in the diagnostic workflow. It checks the generated Horizon source for the GL early-return before the background renderer worker, the existing wgpu-only worker handoff, the native backend's owner ThreadId and `!Send + !Sync` marker, per-call owner-thread validation, and the Launcher/Loading/Game handoff anchors.

This audit is intentionally conservative: it proves that the current GLES2 prototype cannot accidentally be moved into the wgpu preparation worker. It does not prove that the prototype has been wired into the launcher or gameplay. The live-renderer gate remains a separate mandatory blocker. The workflow remains manual-only with validation disabled by default; no run or compilation was started.

## Native handle ownership after context loss

The native PavoGles2Handle remains owned by the Rust Backend for its entire lifetime. pavo_gles2_abandon() invalidates terrain and HUD GL names without deleting the opaque handle; this is required when EGL has lost its context and GL deletion is no longer valid. Rust Backend::drop() then calls pavo_gles2_destroy() on the original owner thread. The native destroy path can safely call release() because the abandoned terrain renderer has cleared its owner/context state and the HUD renderer has zeroed its GL names, then it frees the opaque allocation exactly once.

The workflow's check_gles2_abandoned_handle_ownership.py enforces this Rust/C++ ownership contract. The related check_gles2_owner_reinitialization.py enforces that ordinary release() preserves same-context thread ownership, while abandon_context() invalidates it after context loss. These are lifecycle safeguards only; they do not imply that Launcher or Game uses the GLES2 runtime yet.

## Suspend-time context loss and failed unbind

The EGL suspend path must check the result of detaching the current context before releasing the surface or its acquired ANativeWindow reference. If eglMakeCurrent reports EGL_CONTEXT_LOST, invalidate the old context immediately, then destroy the old surface and release the window; the next successful resume creates a new ES2 context and advances the context generation. If unbinding fails for another EGL error, preserve the surface and native-window reference and return failure so the Rust runtime does not mark itself detached while native EGL still owns the window. Surface-destruction failures are also surfaced rather than silently treated as a successful suspend.

The check_gles2_egl_suspend_context_loss.py source audit is part of the manual diagnostic workflow. It verifies the error branches and resource-release ordering; it is not a substitute for exercising suspend/resume on the API-22 device.

## Current integration state (2026-12-23)

The active clean-source chain installs one event-thread EGL Runtime across
Launcher, Loading and Game. Launcher creates it; game startup suspends the
surface and passes the exact Runtime through `game_launch` into Loading; Loading
reattaches that same owner to its resumed winit window. `Loading::finish`
preflights world assets on the existing Runtime, calls `start_game`, then
transfers that same Runtime exactly once into `Game.native_backend`. Android
keeps `Game.renderer = None`; desktop continues to own its concrete WGPU
renderer and split compositor.

`GameRendererBackend` is implemented by both the WGPU adapter and
`Gles2GameBackend`. Game frame, stream, entity/block-entity, surface, inventory
UI and world-icon operations use the active backend where migrated. Entity and
block-entity CPU frustum culling uses the shared backend-neutral
`camera_frustum_for_screen` calculation with the active framebuffer aspect.
Unsupported Frame families, OIT/HDR and shader-pack stages still fail closed
before framebuffer clear. GitHub Actions run #2031 passed source integration,
live readiness and the ARMv7/API-22 native-library build; APK, visual gameplay,
physical lifecycle and performance validation remain outstanding.
