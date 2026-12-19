# Horizon 0.7.8 Android 5 GLES2 renderer integration

Status: implementation in progress; host/source contract checks pass, but the full live-renderer gate and physical-device acceptance remain open. The first explicit ARMv7/API-22 build reached NDK `clang++` and exposed missing native-header copies; the patcher now copies and tracks those headers, and a tagged rerun must verify the fix. This is not a playable-client claim.

Pinned upstream source:
- Repository: https://github.com/starling-client/starling
- Revision: `68a2c4dd1b9a9e511ad3758a79ab772b6f9e5b29`

## Finding: the backend seam is above Renderer construction, not inside upload_mesh

The upstream `horizon-client-render::gfx::Renderer` is a concrete wgpu implementation. It owns the wgpu instance, adapter, surface, device, queue, pipelines, textures, section arenas, LOD storage, entity/weather/sky/HUD resources, frame timing, screenshots and surface lifecycle. Its public constructor is asynchronous and creates all of those resources together.

The game does not interact with terrain upload alone. It also:
- constructs and replaces renderers through `build_renderer`, `loading_renderer`, `Game::renderer_for` and Android launcher setup;
- calls section and LOD lifecycle methods (`upload`, `remove_columns`, `clear_lods`, `queue_lods`, `upload_lods`, `start_occlusion`);
- calls frame methods (`render`, `resize`, `suspend_surface`, `recreate_surface`, `release_surface`);
- reads diagnostics and state (section counts, GPU timings, screenshots, adapter information);
- accesses public fields directly, including `device`, `queue`, `config`, `info`, `hud`, `screenshot`, `screenshot_result`, `gamma`, `fullbright`, `animated_textures`, `drawn_sections`, `section_draws`, `section_draw_calls`, `uploaded_bytes`, `gpu_times`, `last_wait` and `multi_draw`.

This means replacing `Renderer` with a small trait that only exposes `upload(SectionMesh)` and `render(Frame)` is not a safe first patch. It would either break many game call sites or leak wgpu types back through the trait, defeating the separation. The render crate also has `#![forbid(unsafe_code)]`; EGL/GLES2 FFI must remain in an Android host/native boundary.

## Required migration shape

1. **Keep the current wgpu Renderer intact.** PC and existing Android Vulkan/OpenGL behavior remain the reference backend.
2. **Introduce a client-facing renderer owner above backend construction.** The owner selects a backend once, at renderer creation, and owns the common lifecycle. The existing wgpu renderer initially remains behind the owner without changing its draw behavior.
3. **Move backend-specific public-field access behind typed operations.** In particular, remove direct `wgpu::Device`, `wgpu::Queue` and `wgpu::SurfaceConfiguration` exposure from game/UI call sites. HUD resource setup must become a backend operation rather than reaching into `renderer.hud` and `renderer.device`.
4. **Separate common render inputs from GPU resources.** The common boundary should accept prepared assets, frame data, section mesh updates/removals, LOD updates, resize and lifecycle events. It must not expose wgpu handles or EGL handles.
5. **Add the GLES2 implementation in the Android host/native layer.** It owns EGL context/surface and GLES objects, recreates them on window changes, and consumes the already-tested CPU terrain conversion. The Rust render crate remains safe Rust.
6. **Connect real world resources and passes incrementally.** First terrain atlas + lightmap + section VBO storage + visibility ranges; then camera/projection/fog; then translucent ordering; then block entities, weather, sky, HUD and menus. Unsupported features must be explicitly disabled or given a fallback, never silently drawn as if supported.
7. **Add device-level verification.** Build and static checks are not enough: capture logs for EGL/GLES initialization, upload a real section, present multiple frames, test suspend/resume, and verify the TV's Mali-450 output.

## First GLES2 milestone (before calling the port playable)

- GLES2 context creation and Android window lifecycle.
- Real section mesh upload and replacement/removal.
- Correct atlas tile addressing, lightmap channel ordering and emission.
- Camera matrices and world-space section origins.
- Solid depth pass and back-to-front translucent pass across visible sections.
- No wgpu object or unsafe EGL call in the shared CPU adapter.
- A diagnostic scene generated from actual Horizon world meshes, not synthetic test quads.

## Current reusable work

The branch already contains:
- a Rust CPU adapter that packs Horizon sprite layers into a 2D GLES2 atlas;
- Horizon quad-to-triangle conversion, material/emission extraction and `Sides` visibility-range conversion;
- translucent quad sorting helper;
- GLSL ES 1.00 terrain shaders;
- separate 24-byte `TerrainVertexV1`/`HorizonTerrainVertex` FFI, 48-byte Rust CPU staging and 60-byte native VBO layouts, with explicit conversion between them;
- a separate NativeActivity prototype that draws synthetic quads.
- an event-thread EGL/GLES2 Runtime connected to the Android Launcher → Loading ownership path, with generation checks and context recovery;
- a bounded Frame v1 field-40 glowing-entity outline pass using four-vertex quads, a shared entity atlas, silhouette/Sobel/separable-blur/composite stages;
- a Frame v1 field-56 screen-effects pass using 200-byte quad records and the shared HUD atlas, ordered after hand and before crosshair/HUD;
- Loading HUD batch submission and EGL presentation through the native Runtime, with draw failures propagated as fatal Loading errors;
- additional Frame v1 consumers for terrain/LOD, sprite animation, sky, stars, weather, lightning, screen effects, world border, crumbling overlays, hand and the existing HUD path.

Field 56 now has the same 256-quad limit at every boundary: Rust encoder preflight rejects 257 before byte reservation, `FrameArena` rejects it before arena storage, and the generated decoder/native validator/GLES2 VBO enforce the same cap. Generated Rust tests accept 256 and reject 257, including a storage-gate assertion. Menu blur and custom post-effect chains remain unsupported and fail closed; this does not lower display resolution or chunk distance.

Frame field 57 `PackInputs` also has a pure fail-closed predicate before `begin_frame`: vanilla/default inputs are accepted, while active packs with unknown or known biome metadata are rejected before the framebuffer is cleared. The regression covers the active-pack biome sentinel with mod parameters as well, so unsupported shader-pack stages cannot be silently dropped.

The first tagged ARMv7/API-22 build (`50524108570`) reached the NDK C++ compiler and stopped because `gles2_terrain_renderer.cpp` and `horizon_terrain_adapter.cpp` included `gles2_lightning_batch_contract.h` and `gles2_terrain_partition.h`, but `gles2-native-build.py` did not copy those headers into `crates/horizon-android/gles2-native`. The patcher and generated `build.rs` now copy/track both headers, and the vendored snapshot contains byte-identical copies. This fix is not considered verified until a subsequent tagged ARMv7 build passes.

The native EGL Loading path is not yet a native Game-world renderer. `Game` deliberately retains its concrete WGPU `Renderer` while desktop splitscreen compositor/session paths and remaining renderer-replacement lifecycle references still consume WGPU-owned state. The eight control-socket debug commands now dispatch through fallible `GameRendererBackend` capabilities; GLES2 explicitly rejects unsupported controls. `Loading::finish` rejects the GLES2 Loading-to-Game handoff before consuming Loading state whenever the native Runtime is present. This keeps startup recoverable and prevents claiming Android GLES2 world support before the complete Frame pass graph and Game consumer migration are verified.

The Android Loading path now uses the native Runtime, and the Runtime contains a growing subset of real Frame v1 consumers. The complete 71-field transaction is not finished, and the native Runtime is deliberately not transferred into Game yet. Loading → Game remains fail-closed. The prototype's synthetic atlas and geometry must not be mistaken for the game's assets or world.

### Frame v1 field 45 — colored lights (2026-12-19)

Field 45 now has a bounded Rust-to-C++ consumer: the decoder and C++ Frame validator enforce the 16-record/32-byte contract, native fixed arrays retain camera-relative position/radius and RGB/intensity, and cached GLES2 vertex uniforms apply radius falloff in terrain, ordinary-entity and overlay-14 entity-shadow passes. The Runtime copies validated records before the frame clear. Field 46 emissive layers remain fail-closed. GLSL link, host C++ and ARMv7 CI checks are required before device readiness; no APK or physical-device validation is claimed.

## Remaining integration milestones and completion count

The NativeActivity renderer remains an isolated GLES2 proof of concept, while the separate Android EGL Runtime is now connected to Launcher/Loading. The eight gates below remain open at different levels: several have source implementations and static checks, but none is a playable-release gate. The current change adds a host C++ contract test and includes the entity-outline translation unit in both the Android Cargo build and prototype CMake target.

1. **Backend ownership boundary — partial:** `GameRendererBackend` and its WGPU/GLES2 adapters are prepared, including fallible debug-control capabilities, but `Game.renderer` deliberately remains the concrete WGPU `Renderer` while desktop splitscreen compositor/session consumers and a few replacement-lifecycle references remain WGPU-bound. Loading retains its separate WGPU fallback; native Loading → Game ownership transfer remains fail-closed.
2. **Android EGL backend lifecycle — source integrated:** Launcher → Loading transfers one event-thread EGL Runtime; resize, suspend/resume, generation checks and context-loss recovery pass static lifecycle checks. The first ARMv7 build reached C++ compilation but failed on two missing copied headers; the patcher fix is pending a tagged rebuild and device validation.
3. **Real resource bridge — partial:** packed 2D atlas, lightmap, animated sprite layers, bounded caches and context recovery are connected. Font/glyph, glint/portal and every remaining texture/material consumer still need completion and verification.
4. **Real section residency — source integrated:** section upload/eviction, bounded queues, LOD revisions, cutout policy and recovery are connected to the native Runtime. Game does not consume that Runtime until the complete frame transaction is ready.
5. **World camera and opaque pass — partial:** camera-relative terrain and the opaque/visibility path exist in the Runtime; a complete 71-field transaction and real-world Game handoff are still missing.
6. **Translucency correctness — partial:** entity/material groups and ordering infrastructure exist, but every vanilla overlay, block entity, particle and water/glass case still requires parity validation.
7. **Remaining game rendering — partial:** field 40 glowing outline, screen, sky, stars, weather, lightning, border, crumbling, hand and Loading HUD paths are wired. Remaining block entities, particles, fonts, menus, screenshots, optional features and the full HUD contract must not be silently omitted.
8. **Target-device acceptance and APK — not started:** APK packaging and installation on the Philips QM152E require separate authorization. After authorization, load a real world, test repeated frames and pause/resume, inspect EGL/GLES logs, and tune memory/performance on Mali-450. Only this gate permits calling the APK playable.

A milestone may contain several code commits and CI iterations. The count is eight major integration gates, not eight guaranteed small edits. Device acceptance depends on the physical TV and cannot be completed by CI alone.

## Acceptance rule

Do not label any artifact "playable" until the Android client loads a real world, uploads and draws real Horizon sections, survives window pause/resume, and reports no fatal EGL/GLES errors on the target Android 5.1 ARMv7 device. A successful APK build only proves packaging and compilation.

## Pinned-source call-site inventory (verified against the locked revision)

The backend migration must preserve more than the visible terrain draw. A source inspection of `crates/horizon-client-render/src/gfx.rs` at the pinned revision confirms these renderer operations are public and called from the game:

- Construction/replacement: `Renderer::new`, `Renderer::new_with_context`, `background_context`, `activate_replacement`.
- Surface lifecycle: `release_surface`, `suspend_surface`, `recreate_surface`, `resize`.
- World residency: `upload`, `clear_sections`, `remove_columns`, `queue_lods`, `upload_lods`, `start_occlusion`.
- Frame/presentation: `render`, `wait_in_flight`.
- Resource/configuration: `set_world_assets`, `set_present_mode`, `set_texture_filtering`, `set_mipmap_levels`, shader-pack and HDR configuration.
- Visibility/diagnostics: `section_count`, `resident_sections`, `lod_quads`, `section_vertex_bytes`, `gpu_stage_times`.

The game-side call sites in the same revision still depend directly on concrete renderer state. Examples include:

- `renderer.config.width/height` to size loading HUD batches;
- `renderer.info` passed to `lod_distance_capped`;
- `renderer.hud` and `renderer.device` for HUD atlas animation and text shader setup;
- `renderer.last_wait` and `renderer.gpu_times` for frame timing;
- `renderer.screenshot` and `renderer.drawn_sections` for screenshot/debug state;
- direct lifecycle and mesh calls during Android window changes and streaming.

The HUD setup and screen-size accesses have already been partially moved behind methods by the branch's patch scripts. The remaining accesses are not all interchangeable: for example, `wgpu::AdapterInfo` is not a portable capability type, and GLES2 must not fabricate a wgpu adapter merely to satisfy `lod_distance_capped`. The next boundary change therefore needs an explicit backend-neutral capability snapshot (only the fields actually consumed by game policy), plus typed timing/screenshot/debug accessors. It must not expose a wgpu handle through a nominally backend-neutral interface.

### Implementation order derived from the call sites

1. Keep the current `Frame` as the shared, CPU-side frame description; it contains game render inputs and does not itself require a wgpu device.
2. Define backend-neutral value types for screen extent, relevant renderer capabilities, frame timing and screenshot completion. Keep GPU handles private to the backend.
3. Move the remaining game-side reads behind narrow methods before introducing a second backend implementation. This makes the existing wgpu path compile against the same contract first.
4. Keep section upload/removal, LOD residency and surface lifecycle as explicit operations on the renderer owner; do not collapse them into a generic byte-buffer API.
5. Only after the wgpu implementation passes the same call-site tests should the Android EGL/GLES2 implementation be selected by the Android launcher.

This inventory is based on the exact upstream revision above. The object-safe backend boundary and Launcher → Loading GLES2 path now exist; Game's native world-render handoff remains fail-closed until the complete Frame graph is consumed.

## Follow-up boundary reduction: adapter policy

The patch script `patches/horizon-078/renderer-hud-boundary.py` now also moves the two game-side far-terrain distance decisions behind `Renderer::lod_distance_capped(distance)`. The wgpu adapter metadata remains inside the current wgpu renderer; game code no longer needs to pass `wgpu::AdapterInfo` into the graphics policy for those two decisions.

This is deliberately a narrow migration, not a claim that adapter metadata is fully backend-neutral. The Android workflow now adds a cross-target `cargo check --target armv7-linux-androideabi -p horizon-client --lib` after applying the source patches. This should compile the patched game and renderer for the target architecture without packaging an APK. Its success remains unverified until GitHub Actions reports a completed run.

## Follow-up boundary reduction: screenshot and section state

The same patch now moves the world-icon screenshot path behind three renderer operations:

- `drawn_section_count()` exposes the last frame's section count as a value, rather than exposing the storage field.
- `has_pending_screenshot()` checks whether another screenshot owns the next frame.
- `request_screenshot(request)` queues a request only when the slot is free and reports whether it accepted it.

This preserves the existing world-icon behavior: it waits until more than ten sections have been drawn, does not overwrite an F2/agent screenshot, and queues the 64×64 icon capture. The game no longer reads or writes `Renderer::drawn_sections` or `Renderer::screenshot` directly at these call sites.

The methods are still implemented by the current wgpu renderer; this is an ownership/API cleanup, not yet a second backend or a backend-neutral screenshot implementation. The patch script asserts the expected upstream call-site counts and fails rather than silently applying to a changed source layout. The cross-target build and the patch itself still need a completed CI run before they can be considered validated.

## Follow-up boundary reduction: frame timing

The game-side upload budget, frame graph, slow-frame diagnostics, and Android performance telemetry now use renderer methods rather than reading or draining timing fields directly:

- `last_wait_duration()` returns the wait time from the previous render.
- `last_encode_duration()` returns the CPU-side encoding time from the previous render.
- `take_latest_gpu_time()` returns the most recent GPU timing sample for the loading-screen graph and drains that sample set.
- `take_gpu_times()` transfers the main-loop GPU timing samples to the game for frame statistics and Android telemetry.

The main loop drains samples once and shares that owned sample vector with the frame graph, GPU-utilization calculation, frame statistics, and Android performance recorder. This preserves the previous behavior of recording the full sample set and clearing the renderer's collection after consumption. The patch asserts the expected upstream call-site counts before replacing them.

This does not yet move frame pacing, GPU timestamp collection, or upload-budget policy into a backend-neutral interface. It only establishes a narrow renderer-owned API so a future backend can implement or omit GPU timing without exposing wgpu's storage layout to game code. CI validation remains pending.

## Follow-up boundary reduction: adapter metadata

Game-side diagnostics and Android renderer-replacement decisions now use four renderer accessors:

- `adapter_name()` supplies the human-readable adapter label.
- `backend_name()` supplies the backend label used in diagnostics.
- `is_gl_backend()` and `is_vulkan_backend()` keep the existing Android surface/replacement decisions without exposing `wgpu::AdapterInfo` or `wgpu::Backend` to those call sites.

The backend checks intentionally preserve the existing policy: OpenGL renderers take the GL-specific path; non-GL renderers are eligible for the Vulkan path only when the previous Vulkan condition is satisfied. This is still a wgpu-backed implementation behind a narrower API, not a GLES2 backend implementation. CI validation remains pending.

## Live-renderer gate: recovery and queue accounting

The 2026-12-18 static integration run reached the fail-closed gate after the sprite policy, native EGL lifecycle, HUD/terrain adapters and CPU lightning tests had passed. The gate exposed stale assertions in its checker rather than missing implementations:

- Cloud context recovery retains the CPU `Gles2Mesh` and source texture, and calls `CloudVboResidency::abandon_context()` so the VBO is uploaded again for the new EGL generation. Clearing the CPU mesh is unnecessary and would discard valid reusable geometry.
- LOD queue byte accounting measures actual queued capacities, the largest pending mesh and in-flight source/staging duplication through `lod_queue_peak_with_largest_pending`; upload subtraction uses the checked `operation_bytes` value. The old checker expected earlier expressions that the stronger accounting implementation replaced.
- Section staging computes `sides.quads() * 2` with checked arithmetic and preflights that capacity before allocating visible ranges or duplicate vertex buffers. The budget must use the reserved range capacity, not the eventual `ranges.len()`.
- The ordered-frame checker identifies the completed cloud preparation by its returned draw payload (`Some((uniform, clouds.uv))`), not by the generic Rust closure terminator `})?;`, which can occur in unrelated stages and produce a false duplicate-stage failure.

The gate checker now tests those actual invariants and reports missing, duplicated or out-of-order frame transaction stages separately. This is a correction to validation logic, not evidence that the complete renderer is playable. The next CI run must still identify any genuine missing transaction stage; Loading → Game remains fail-closed, and no ARMv7 cross-compile, APK or device test is implied by host/static success.

## 2026-12-19: Frame field 40 and Loading HUD integration

Frame v1 field 40 (`glowing`) now has a direct Rust decoder from its 44-byte wire records into the 60-byte native VBO vertex layout. It preserves four-vertex quad topology, validates finite positions/UVs, per-quad material metadata and reserved layer bits, and caps the batch at 65,536 vertices. The outline MVP, VBO capacity and bounded FBO targets are prepared before the frame clear; the silhouette/Sobel/separable-blur/composite pass runs after the first-person hand and before the crosshair. The renderer reuses the shared entity atlas and has explicit release/abandon context-loss paths.

The Android-only `Loading::draw` path submits the loading HUD batch through the same EGL Runtime and presents it. GLES2 draw/present failures are stored as fatal Loading errors rather than being reduced to log messages. A separate patcher bug was also fixed: the Game trait-object patcher now recomputes `Loading::finish` offsets after editing the source, preserving the preceding native Loading draw/present method. Its regression test asserts that the GLES2 submission, presentation, span cleanup and method boundary survive the patch.

Verification on 2026-12-19: the exact pinned upstream source passed 124 Python commands from the API-22 workflow, including the static live-renderer integration gate, EGL lifecycle checker, native GLES2 source/link inventory and Game trait-object regression test. The local machine has no host C++ compiler, so the new C++ contract test was skipped locally; GitHub CI is configured to require and run it, syntax-check the full outline renderer, and perform the ARMv7/API-22 Rust/native build. No ARMv7 build, APK, or physical-device test has been completed yet. The user explicitly authorized the GitHub ARMv7/API-22 compilation; APK packaging and device testing remain separate gates.

The first GitHub attempt after commit `a5ec2ae` exposed two integration issues before the ARMv7 stage: the host C++ contract runner had been incorrectly listed as running after a patcher even though the host job executes it before patching, and the vendored `gfx.rs` ended with the literal characters `}\n` (introduced in the earlier vendor-snapshot commit `c95af5a0`) instead of a real newline. The runner remains classified as a native test, the invalid validation-order entry was removed, the vendored file ending was repaired, and both Android 5 workflows now run a dedicated vendor-source integrity check. The next GitHub run then exposed that the audit validator did not accept the explicit `authorized` migration state. The validator now permits that state only when a user authorization record is present; physical-device acceptance remains `authorization-required`. A subsequent ABI audit still expected the old entity preflight error text; it now checks the field-40 glowing batch metadata and vertex bound, and the updated 71-field/ARMv7 metadata checker passes locally. The terrain-host Cargo test then exposed a screenshot-result type mismatch: `Renderer::take_screenshot_result` now uses `std::result::Result<[u32; 2], String>` to match its stored field and backend trait, and the vendor integrity check asserts that signature. The ARMv7 build has not yet been confirmed; the next GitHub run must verify the full chain.
