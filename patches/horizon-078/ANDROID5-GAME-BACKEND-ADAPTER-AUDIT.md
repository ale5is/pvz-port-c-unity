# Android 5 Game backend adapter audit

Status (2026-12-23): **the active clean-source Loading-to-Game Runtime transfer, live-renderer readiness gate, host/API-22 integration and ARMv7/API-22 native-library build all passed GitHub Actions #1991**. The artifact is a native library plus C++ runtime and metadata, not an APK. Full device gameplay, Mali-450 visual parity, APK packaging and performance acceptance are still unverified.

## Historical implementation checkpoints (superseded where they conflict with the current state below)

- The partial Runtime decodes camera/projection, eye, fog and distance values from the validated Frame v1 packet and builds the shared `gfx::View::screen` projection. The Game backend adapter and active render callsite are prepared, but Loading retains the EGL Runtime and its world-entry guard remains active. Unsupported Frame families remain fail-closed before clear; this is not proof of playable hardware gameplay or complete Frame/pass parity.
- Vanilla water surfaces and underwater fog are implemented: water quads use the translucent terrain pass, boat-water depth writes use the dedicated overlay-13 water-mask material, and `native_frame_fog` selects the biome water-fog colour with Horizon's `[-8, 96]` ranges while underwater. The remaining water-related gap is optional shader-pack water-plane reflection, which is rejected before frame clear when `Frame.water_plane` is present. Complete entity/hand material parity, generic particles, post-processing, menu blur and shader-pack custom stages remain unsupported and must fail closed. Frame field 58 has a dedicated GLES2 border owner with PackResources forcefield handoff, context-loss restoration, pre-clear VBO preparation and ordered draw after weather/before see-through. Vanilla lightning has a bounded Frame v1 field-48 additive SDR pass; OIT and HDR settings are explicitly rejected by the GLES2 adapter before uploads or frame clear because its OIT graph and HDR alpha-mark/resolve are not implemented.
- The experimental `renderer-loading-game-handoff.py` can preinitialize world assets and transfer the existing EGL Runtime, but it is now classified `deferred-required`, excluded from the active workflow and guarded by a static check. Do not apply it until the complete Frame pass graph, Game consumer inventory and Android target compile are validated. `Loading::finish` remains fail-closed; desktop retains its concrete WGPU renderer.
- CI #1825 completed both jobs successfully. The host job passed the Frame v1 Rust validator/C++ `FrameViewV1` fixture and HUD adapter tests; the source-integration job passed the Game consumer Rust compile, section-upload tests and cloud VBO EGL-generation tests. The optional ARMv7/API-22 client library build was skipped, so this is not Android target compilation. No APK packaging or Android 5.1 Mali-450 device validation has been performed.
- CI #1827 passed the host audit and source-integration tests, including the Android split adapter, Game consumer host compile and cloud VBO EGL-generation tests. Its first ARMv7/API-22 client-library compile of the boxed Android Game owner failed with 389 errors, primarily trait dispatch on `Box<dyn GameRendererBackend>` and direct WGPU-only Game consumers. The boxed-owner patcher was removed from the active workflow; the concrete WGPU owner remains until those consumers are migrated. This is a real Android target compile failure, not an APK or device result.
- CI #1829 used the reverted concrete Game owner and reduced the ARMv7/API-22 compile to 8 errors, all caused by two already-generated `queue_lods` methods retaining the one-parameter `horizon_client::Result<T>` alias instead of `std::result::Result<(), GameLodQueueFailure>`. The LOD cutout patcher now repairs both existing signatures and avoids duplicate method insertion. CI #1831 exposed a second clean-source ordering issue: the bounded-queue patcher runs before the later cutout migration, so fresh remove_column has no queue invalidation block to extend. The queue patcher now installs the conditional at the detail-revision commit point and still repairs the known partial state. The cutout patcher subsequently replaces remove_column and clear_lods, so both replacement templates now reset pending bytes and in-flight byte/operation counters. The queue and cutout fixtures pass on a fresh 68a2c4d worktree, including idempotence and partial-adapter recovery; a new ARMv7 CI run must verify the correction.
- Shader-pack and native-shader operations dispatch through `GameRendererBackend`; GLES2 rejects them before WGPU pack work. The WGPU split-window compositor remains desktop-only. The Android single-window `Split` adapter preserves the shared HUD and delegates events to `Game`. Game retains a concrete WGPU sidecar for desktop-only services and a separate event-thread native backend slot for Android; the premature boxed-owner experiment that produced 389 ARMv7 compile errors remains reverted. The desktop WGPU factories/fallback are cfg-gated away from Android.
- At this historical checkpoint, the active 67-patcher clean-source chain excluded the Loading-to-Game transfer. This was superseded by the active handoff patcher and passing clean-source workflow #1979; source/host checks still do not prove runtime compatibility on the Philips/Mali-450 hardware.

Historical audit notes below describe earlier checkpoints and are superseded where they conflict with the current 2026-12-23 state. The active clean-source workflow runs `renderer-loading-game-handoff.py`; #1991 passed its ownership/order checks and live-renderer integration gate, plus the fresh ARMv7/API-22 native-library build.

## Historical architecture and compatibility analysis (2026-12-20)

The following design analysis records the state before the active native Game
slot and Loading-to-Game handoff were completed. Treat its statements that the
Runtime is not stored in Game, Game does not dispatch to GLES2, or the
Loading-to-Game guard is still active as historical only. Current generated
source and ownership status is recorded in the implementation sections near
the end of this audit, especially “separate native Game backend slot”, “active
Game frame dispatch”, “active Game streaming dispatch”, “active entity
extraction dispatch”, and the GitHub #1991 checkpoint. The compatibility
constraints below (event-thread ownership, no Runtime `Send`/`Sync`, and
preserving the desktop WGPU owner) remain normative.

The renderer extraction work has a useful backend-neutral shape:

- `FrameFamily` and `GameRenderBackend` combine borrowed frame submission with terrain and LOD contracts.
- The WGPU `Renderer` has implementations for `RenderBackend`, `TerrainStreamBackend<SectionMesh>`, and `LodStreamBackend<SectionMesh>`.
- Game's intended handle can therefore be a lifetime-generic trait object, provided the concrete object remains on its owning thread.

The legacy generic contracts still do not match Runtime. A separate native-only contract and concrete Runtime adapters have now been added by `gles2-native-stream-adapter.py`; that is a real adapter boundary, but it is not yet the composite Game backend and does not migrate Game's streaming loop.

The C bridge now exposes `pavo_gles2_frame_v1_read_fields`: it receives the owned GLES2 handle, binds the descriptor once, validates it, performs the native pre-clear vanilla entity/material/atlas gate against the live atlas and fragment-highp capability, then fills a fixed 71-entry field-view table for native dispatch. The table contains only schema metadata and borrowed byte spans; it is not a typed `Frame` reconstruction, does not own payload memory, and does not imply any render pass is complete. The caller must keep the Rust `FrameArena` alive for the entire read/draw operation.
The Rust FFI view entries themselves are now non-`Copy` and their raw fields are private. This is important: a `PhantomData` on the outer table alone was insufficient while an individual `Copy` view could be copied out and passed to an unsafe decoder after the table was dropped. The native build patcher now initializes the 71-entry array with `std::array::from_fn`, and `check_android5_frame_v1_abi.py` rejects a `Copy` derive or publicly exposed raw pointer. This closes the safe-code escape route; the payload remains valid only while the non-copy view is borrowed from its FrameArena-bound table.

The FrameArena writer now borrows the original `Frame` vertex slices for fields 39/40/49/50/51/52/54 rather than copying them into its payload storage. The arena retains the frame borrow for the full descriptor/view lifetime, validates pointer identity and 4-byte alignment for only those vertex fields, and continues to charge every borrowed byte to the 16 MiB logical aggregate budget. The native bridge consumes that same 71-field table for 13 material passes using a fixed 16,380-vertex staging array; it also prepares the crumbling atlas from at most ten unique borrowed stage quads before the clear. End Portal remains in the default batch to preserve vanilla material order, but overlay 9/10 quads use an empty dynamic-light context while ordinary default quads retain field-44 lighting. The hand pass inherits frame fog and dynamic lighting. This is a native entity-field consumer, not a whole-frame native submit: Rust still orders terrain, skies, lightning, weather, hand, outlines and HUD, and `pavo_gles2_submit_frame_v1` remains outstanding.

The decoder itself now also treats End Portal overlays 9/10 as unlit metadata, so a nearby field-44 dynamic light cannot leak into the GLES2 shader's zero-light inputs. The pre-clear validator still requires canonical zero source light/color/UV metadata; the decoder suppression is an additional defense at the native conversion boundary. The regression fixture covers both overlays with a nearby light and an ordinary default overlay control.

## Backend-neutral frame-family and native composite contracts

The borrowed `HorizonFrameFamily` identity now lives in
`horizon-client-render/src/frame.rs`, beside the CPU-only `Frame<'a>`
definition. The WGPU module re-exports that identity rather than owning it.
This lets a future native implementation name the exact same lifetime-indexed
frame family without importing WGPU implementation modules.

A native-only `NativeGameRenderBackend` composition has also been added to
`horizon-render-api`. It combines the generic frame/lifecycle contract with
the native terrain and LOD contracts and deliberately has no `Send` or
`Sync` supertrait. Its compile-time dispatch fixture now exercises the full
frame/lifecycle surface (`render_frame`, resize, suspend, recreate, release
and backend identity) as well as borrowed frames, terrain upload/eviction,
dimension layout, revision-aware LOD upload/queue, queued removal, budgeted
drain and clear. The static checker requires each lifecycle and streaming call in that
fixture, rejects cross-thread ownership bounds, and verifies that the diagnostic
workflow installs the frame, terrain, stream and LOD prerequisites before the
composite backend patcher and its checker. The LOD recovery checker also guards
queue-removal coalescing, byte/count preflight, stale-revision disposal, failed
upload restoration and bounded drain progress. These are source-contract guards;
they have not been executed as tests in this implementation pass.

These are API-boundary improvements only. Game deliberately retains its
concrete `Option<Renderer>` owner while remaining gameplay, compositor, agent
and split-screen consumers still read WGPU-owned state. The WGPU renderer
implements `GameRendererBackend`, so frame, HUD, settings, section/LOD,
metrics/diagnostics, screenshot requests and shader-pack operations now use the
neutral contract without prematurely erasing those remaining concrete
services. Shader-pack compilation retains the WGPU builder in its worker and
type-erases the built artifact; GLES2 rejects folder/native WGPU packs before
GPU allocation or worker submission. The GLES2 adapter is generated
separately; it is not stored in Game and no `gles2_egl::Runtime` is handed off.
The Loading-to-Game guard must remain in place until the remaining service
consumers, complete Frame pass graph and event-thread ownership transfer are
real.

## Exact incompatibilities

### 1. Terrain upload omits data and errors required by GLES2

Current neutral contract in `renderer-terrain-api.py`:

- `upload_section(key, mesh)` has no eye position and returns no `Result`.
- `evict_columns(columns)` returns no `Result`.

The Game-side `GameRendererBackend` composes the native `NativeTerrainStreamBackend` contract instead: its `evict_columns(columns)` returns `Result`. Remote view-range eviction and `ForgetLevelChunk` now enqueue removals and call the Game backend method; failures remain in `pending_column_evictions` and are retried before the next streamed upload. The convenience `TerrainStreamBackend` methods above remain lossy and are not used by those remote handlers.

Actual GLES2 staging method in `gles2-native-build.py`:

- `Runtime::upload_horizon_section(generation, key, mesh, eye_in_section)` needs the current window generation and eye position to calculate visible solid face ranges.
- Upload can fail on stale generation, detached surface, context loss, memory budget, allocation, or GL errors.
- `Runtime::remove_column(generation, x, z)` can also fail and must not be silently ignored.

The new `NativeTerrainStreamBackend` carries `WindowGeneration`, `SectionKey`, and `eye_in_section`, and returns `Result<(), RenderBackendError>`. `Runtime` implements it by forwarding to `upload_horizon_section`; column eviction is generation-scoped and propagates failures. The older `TerrainStreamBackend` remains unchanged for WGPU and must not be mistaken for the native contract.

### 2. LOD contract does not express Runtime's upload queue

Current neutral contract in `renderer-lod-api.py`:

- `queue_lods` accepts meshes but has no generation or failure result.
- `upload_lods(budget)` returns no result.
- `clear_lods()` returns no result.
- `lod_detail_columns()` returns a plain vector.

GLES2 implements `NativeLodStreamBackend` for generation-scoped upload, removal, clear, bounded queueing and retry ownership. The separate `gles2-native-lod-cutout.py` migration now ports the WGPU cutout-column behavior: Runtime suppresses full-detail sections covered by far LOD, retains unloaded section GPU/CPU data while a cutout still covers the column, fades released sections for the upstream 600 ms interval, and removes native buffers and recovery entries together after expiry. Cutout publication is staged after Game admits every replacement mesh/removal and is committed only after Runtime's bounded queue drains. The behavior is implemented and fixture-checked, but the live Game loop still cannot reach Runtime until the complete Frame/lifecycle adapter is installed.

### 3. Bounded native LOD queue is now staged, but not connected to Game

The new `gles2-native-lod-queue.py` patcher adds a queue directly to the EGL-owner Runtime:

- Maximum 24 pending operations and 8 MiB of queued CPU mesh data.
- Upload replacement coalesces older pending upload/removal operations for the same tile.
- A rejected upload returns ownership of its original CPU mesh with the error; it is not silently dropped when the queue is full or the window generation is stale. The native trait expresses this as `Result<(), (RenderBackendError, Mesh)>`.
- Removal coalesces pending operations for that tile and queues an explicit removal.
- Queue capacity and byte limits are checked before mutating existing pending work.
- Each operation carries its `WindowGeneration`; stale work is rejected.
- Pending operations are discarded when the EGL window generation advances on resume; Game must resubmit current streaming work.
- The 8 MiB limit accounts for the reserved capacity of both vertex vectors, not only their initialized lengths.
- Upload scheduling uses a real elapsed-time budget and processes at least one operation when work exists.
- Queue accounting is recomputed from each queued mesh's actual reserved vertex capacities before enqueue, removal and upload; the measured capacity must also match the per-operation recorded byte count, and the total must match the tracked counter and remain below the hard cap. Before an upload is popped or sent to GL, its byte subtraction is checked while the operation remains queued; the new counter is committed only after the GPU operation succeeds, so an accounting error cannot requeue an already-uploaded mesh.
- Queue capacity calculations use checked count and byte arithmetic; impossible count underflow/overflow is surfaced rather than hidden by saturation. Successful dequeue also uses checked subtraction, so accounting underflow is never silently hidden.
- Failed upload/removal is put back at the front of the queue; failures are returned to the caller.
- Clearing native LOD residency also clears pending operations and accounting.
- Column eviction invalidates pending and in-flight LOD work only when the detail revision changes. The later cutout migration preserves that invalidation in its replacement remove_column method and clears both in-flight counters when clear_lods resets residency; regression fixtures assert each counter is reset exactly once.

This is a native low-level queue, not proof that the live Game scheduler uses Runtime. The native trait exposes `supports_cutout_columns()`; Runtime now returns `true` only after the cutout/retirement patcher installs its matching C++ visibility set, section fade state, recovery ownership and generation-checked FFI. `GameRendererBackend::queue_lods` retains the failed source mesh/removals/cutout on rejection and stages the cutout only after all queue admissions succeed. The Runtime commits the pending cutout after the bounded queue drains. This preserves the policy at the adapter boundary; live Game-to-Runtime dispatch is still blocked by the incomplete Frame backend.

### 3. Thread and window generation are part of the contract

GLES2 `Runtime` owns EGL and a native backend that is deliberately `!Send + !Sync`. It is created, resumed, suspended, uploaded to, and drawn on the Android event thread. Every upload/draw operation must use the active `WindowGeneration`.

Do not add `Send` or `Sync` bounds to the Game backend trait, put Runtime into the worker-owned `BackendContext`, or move it through a worker channel. The Loading-to-Game transfer must occur on the event thread. CPU mesh generation may remain on workers; GPU staging and GL calls may not.

### 4. Current Game code still assumes WGPU-only services

Frame/terrain/LOD dispatch is now joined by backend-neutral metrics, GPU
samples, HUD setup, settings, screenshot requests and shader-pack operations.
The remaining direct WGPU service consumers must still be inventoried and
moved behind explicit neutral contracts or kept in a WGPU-only branch. In
particular, never synthesize GPU wait timing for GLES2 just to satisfy the WGPU
upload budget.

The in-game `SetResolutionScale` consumer is now a narrow exception to that
remaining list: `renderer-game-resolution-scale.py` adds
`GameRendererBackend::set_world_post(scale, fxaa, taa, upscaling_ratio)`, with
the WGPU adapter forwarding all four values unchanged and returning `true`.
The GLES2 adapter deliberately performs no post-processing change and returns
`false`; the menu logs that unsupported result rather than implying the scale
was applied to world rendering. The caller still clamps and updates both
settings structures before consulting the optional renderer, invalidates the
menu blur after the post-processing attempt, and persists changed settings
afterward even when GLES2 reports unsupported. Its fixture and checker are
ordered immediately after `renderer-game-trait-object.py` in the diagnostic
workflow. This is a source migration only; it does not add GLES2 post-processing.

The next small Frame v1 compatibility slice is menu blur. The
`renderer-game-menu-blur-capability.py` patcher adds
`GameRendererBackend::supports_menu_blur()`: WGPU returns `true`, preserving
the existing cached blur path, while GLES2 returns `false` until a native blur
render target exists. Game now suppresses both `Frame::menu_blur` and
`menu_blur_cache` for a backend that reports unsupported, including the
stationary-overlay fallback; it therefore keeps drawing the world behind the
menu instead of asking the GLES2 Runtime to render or reuse a nonexistent blur
texture. The Runtime's preflight remains fail-closed if a non-empty blur request
somehow reaches it. This is an explicit visual fallback, not a GLES2 blur
implementation, and WGPU menu behavior is unchanged. It is preparatory until
the separate `Game` owner/`Loading::finish` handoff is enabled; the current
fail-closed startup guard still prevents a live GLES2 Game from selecting this
backend.

The existing `renderer-game-trait-object.py` patcher routes the shader-pack
dimension query, both active-pack state checks, both cleanup callsites, pack
installation and worker construction through `GameRendererBackend`. WGPU
forwards the existing `Renderer` behavior; GLES2 returns `None`/`false`, keeps
cleanup as a no-op and rejects pack installation/building. All operations
remain behind `shader_packs_supported`, before CPU/GPU pack work or worker
submission. This is an explicit unsupported capability, not shader-pack
execution on GLES2.

The Game event-loop's detailed GPU timestamp toggle is now dispatched through
`GameRendererBackend::set_detailed_gpu_timing`. The WGPU adapter still calls
`Renderer::set_detailed_gpu_timing` unchanged; GLES2's implementation remains
an explicit no-op because the native renderer has no timestamp-query pool.
This removes one remaining concrete WGPU method call from `Game::idle` without
inventing GPU timing values or changing the existing CPU/presentation metrics.
The dedicated patcher fixture checks red/green behavior, idempotence and the
WGPU/GLES2 capability contract. This is a callsite migration only; Game's
concrete `Option<Renderer>` owner and Loading-to-Game guard remain unchanged.

## EGL suspend, context-loss and native-handle lifetime audit

The current EGL/native ownership path has two distinct suspend outcomes; they must
not be collapsed into one cleanup operation:

- A normal suspend unbinds the current EGL context and destroys only the window
  surface. The EGL context generation remains unchanged, so the GLES2 object
  names and their CPU recovery data remain owned by the existing native backend.
  On resume, the existing context is made current again and the renderer can
  continue using those names after the new surface is attached.
- If EGL reports `EGL_CONTEXT_LOST` while unbinding, the EGL owner invalidates
  and destroys that context. The runtime detects the changed context generation
  on resume, calls the native backend's `abandon()` before replacing it, and
  recreates the renderer from retained CPU assets/section/LOD data. The old GL
  names must only be zeroed; they must never be passed to `glDelete*` in the
  replacement context.
- The native bridge's `pavo_gles2_abandon()` invalidates both terrain and HUD
  renderer names but deliberately retains the opaque C++ handle. Rust's
  `Drop` subsequently calls `pavo_gles2_destroy()`, which can free that
  handle without issuing GL calls against the lost context.
- On ordinary destruction, Rust field order is intentional: the native GLES2
  backend is dropped while the EGL context is still owned, then the EGL owner
  destroys the surface/context/display. Destruction must remain on the Android
  render thread.

This is a source-level lifecycle audit, not a device test. The remaining
validation must exercise both normal suspend/resume (same context generation)
and forced context loss (new generation), including terrain, LOD, HUD and both
glint textures. A successful resume alone is insufficient: verify that the
normal path retains GPU objects and the lost-context path rebuilds them from
CPU data without stale-name reuse.

## Required implementation sequence

1. The native-only terrain and LOD adapter contracts are present; keep the WGPU convenience contracts intact until Game is migrated.
2. Game's section-upload queue policy is now extracted into a CPU-only helper. It preserves pending replacement, unloaded filtering, nearest-first ordering, the existing UploadBudget/desktop burst, WGPU wait input through the backend trait, and `Streaming::free` ownership on success/discard while retaining failed source meshes for retry.
3. Connect that helper to the native queue on the EGL owner thread. The Runtime cutout-column set, retained retiring sections, 600 ms fade/release and context-recovery state are implemented and checked by `gles2-native-lod-cutout.py`; Game still needs the live Runtime adapter.
4. Finish routing LOD detail revision, column eviction, queue replacement and the existing 2 ms per-frame upload policy through the live native Game backend while preserving all WGPU desktop behavior.
5. Make the GLES2 Runtime an event-thread-owned member of Game and implement the complete `GameRenderBackend` frame family without `Send`/`Sync` bounds.
6. Move remaining WGPU-only Game dependencies behind capability-specific operations; preserve desktop WGPU behavior.
7. Implement the complete Frame pass graph and the event-thread Loading-to-Game handoff. Keep the existing fail-closed guard until all of these are real.
8. Run static checks during development; only after all source work is complete, perform one final build and validate gameplay on the actual Android 5.1 Mali-450 TV.

### Limited ARMv7 compile probe (2026-12-14)

The diagnostic workflow now exposes a separately gated, user-authorized
`build_armv7_library` dispatch input and a one-shot `[armv7-validation]`
commit-message trigger. When selected after the full static gate,
it cross-compiles only the `horizon-android` ARMv7/API-22 `cdylib` with the
OpenSL ES audio feature. This is an early compile probe for the generated Rust,
C++ and linker integration; it is not the final application build, does not
package an APK, and does not authorize removing the Loading-to-Game guard.
The final playable build and Android 5.1/Mali-450 acceptance remain later
milestones after the unsupported Frame passes and world-resource handoff are
implemented.

## Frame v1 camera, projection and distance are decoded by the partial Runtime

The wire schema carries the complete camera/projection inputs, and the current
`gles2-native-build.py` Runtime transaction now decodes and consumes the
supported vanilla values from its validated Frame v1 table:

| Field | ID | Wire type | Upstream Rust type |
|---|---:|---|---|
| camera | 1 | F64X3 | `DVec3` |
| yaw / pitch | 2 / 3 | F32 | `f32` |
| FOV | 4 | F32 | `f32` |
| eye / eye rotation | 5 / 6 | F64X3 / F32X2 | `DVec3` / `[f32; 2]` |
| bob / spin | 8 / 9 | MAT4_F32_COL_MAJOR | `Mat4` |
| render distance | 13 | F32 | `f32` |
| detail distance / distant terrain | 14 / 15 | F32 / BOOL32 | `f32` / `bool` |
| depth far | 16 | F32 | `f32` |

`Runtime::render_terrain_and_hud` now accepts the source `Frame` for
preflight/serialization, but no longer accepts duplicate external `camera`,
`mvp`, `fog_color`, `fog_range` or `max_distance` arguments. After native
descriptor validation it decodes field 1 as `f64`, fields 2–4 as yaw/pitch/FOV,
fields 8–9 as column-major bob/spin matrices, fields 13–16 as render/detail/
distant-terrain/depth inputs, and fields 5–7 as a typed player-camera snapshot.
The camera is retained as `f64` through section/LOD origin subtraction and is
also used for camera-relative lightning and outline conversion. Fog is built
from decoded fields 10, 13, 17 and 25–27. The current blocker is the missing
live Game callsite and incomplete pass/asset handoff, not a second external
camera parameter.

The pinned WGPU reference is:

1. `Renderer::views(frame)` creates the screen view from
   `frame.fov_degrees`, `frame.yaw`, `frame.pitch` and
   `frame.depth_far`, using the actual configured framebuffer aspect.
2. `pose = frame.bob * frame.spin`.
3. `view_proj = views.primary().view_proj(pose)`.
4. The screen view uses the shared camera helpers
   `camera::perspective(fov, width, height, 0.05, depth_far, true)` and
   `camera::view_matrix(yaw, pitch)`; matrix data is column-major and the
   projection uses reversed depth.

The existing implementation uses checked F64X3/F32-array decoders and the
same `gfx::View::screen` helper as WGPU; keep this shared formula rather than
adding a second projection implementation. `Backend::draw_sections` and the
FFI use `&[f64; 3]` / `const double[3]`; `Gles2TerrainRenderer::draw_sections`
computes section and LOD world origins in f64, subtracts the decoded camera in
f64, and only then casts camera-relative origins to f32 for the shader. The
shader receives a zero relative-camera uniform. Preserve this precision path.

Use decoded `frame.distance` for render-distance fog, `frame.detail_distance`
for the conservative GLES2 section/fog culling policy, `frame.distant_terrain`
to gate distant terrain, and `frame.depth_far` for projection. Preserve the
configured chunk distance; fog/section culling must be proven conservative and
must not become a user-visible render-distance cap.

Fog and clear follow the WGPU source: fog color/ranges are selected from
`frame.fog`, underwater water fog, or `frame.sky.fog_color` plus
`frame.environment_fog` and `frame.distance`. The partial GLES2 preflight still
rejects title, active shader packs and underwater frames, so its accepted path
uses decoded supported fog data (or black for End sky). The native fog helper
and tests cover explicit fog precedence, underwater defaults and normal
environment/render-distance fog. Keep shader-pack clear and unsupported
underwater paths fail-closed until their complete passes exist.

Gamma and fullbright remain renderer configuration rather than Frame v1
fields; keep them in an explicit typed backend render-settings value. They
must not be guessed from the camera/frame payload.

## Historical Game WGPU call-site inventory (2026-12-13)

The table below records the pre-adapter state used to drive the migration. Its
status is superseded by the 2026-12-14 workflow reconciliation at the end of
this document.

The pinned `game.rs` contains a concrete dependency inventory that must be migrated before `Game.renderer` can become a GLES2 Runtime or a trait object. These are not hypothetical consumers:

| Source area | Concrete WGPU dependency | Required backend-neutral replacement |
|---|---|---|
| `Game::tick_world_icon` | `drawn_sections`, `screenshot` | rendered-section readiness + screenshot request/result capability |
| Loading/progress branches in `Game::render` | `config.width/height`, `render(&loading_frame)` | `surface_size` + loading-frame submission on the same event-thread backend |
| menu blur branch | `invalidate_menu_blur`, `has_cached_menu_blur` | optional menu-blur capability; unsupported must force the non-cached path, never skip world rendering |
| camera/occlusion | `start_occlusion` | capability-gated CPU/native occlusion operation or explicit disabled policy |
| LOD selection | `info`, `lod_detail_revision`, `lod_detail_columns` | backend capability limits and generation-scoped LOD detail query |
| streaming uploads | `upload`, `remove_columns`, `last_wait` | generation-scoped upload/eviction result; no fabricated WGPU wait time |
| pass timing | `set_pass_timing`, `gpu_times`, `set_detailed_gpu_timing` | optional CPU/GPU timing capability, with GLES2 reporting no GPU timings until timer queries exist |
| HUD setup | `hud.sprite_animations`, `hud.set_text_shader(&device, ...)` | HUD atlas preparation owned by Runtime; shader capability must be explicit |
| Loading-to-Game asset replacement | `set_loading_ui`, `set_world_assets`, `device` | typed CPU asset replacement on EGL owner thread and context-generation-aware reupload |
| resize/display changes | `display_changed`, `resize`, `config` | backend-neutral drawable size + generation lifecycle |

The exact pinned call sites include the world icon and progress-frame logic around `game.rs:14669–14864`, occlusion at `14913`, live Frame submission at `15476–15480`, LOD distance/streaming at `15939–16189`, GPU timing at `18304`, HUD setup at `20011–20018` and `20834–20868`, and Loading's WGPU renderer construction/replacement at `20660` and `20800–20868`. These locations are in the pinned upstream revision and should be used as patcher anchors, not replaced by broad text substitutions.

The active workflow runs `renderer-game-dispatch.py`, `renderer-game-object.py`, `renderer-loading-gles2.py`, `renderer-gles2-game-backend.py` and `renderer-game-trait-object.py`. Shader-pack/native-shader calls are routed through object-safe capability methods; GLES2 returns unsupported before any WGPU worker or allocation. The Android split adapter isolates the WGPU compositor and split controls while keeping the desktop `split.rs` unchanged. `Game.renderer` deliberately remains `Option<Renderer>` until the direct WGPU consumers are migrated or capability-gated. The attempted target-specific owner patcher was removed after ARMv7 exposed the outstanding consumer inventory; do not reintroduce it until the owner acceptance gate passes. The Loading-to-Game guard remains mandatory.

The next safe changes are to finish the remaining Game consumers while keeping the owner concrete. In particular:
- Loading progress frames must submit through Runtime while Loading owns EGL; the WGPU replacement worker must remain disabled whenever Runtime exists.
- `set_text_shader` cannot be called through a WGPU `Device`; Runtime must either implement the supported core text shader itself or fail closed for resource-pack custom text shaders.
- Menu blur, screenshots, occlusion and GPU timing are optional capabilities; their absence must choose a correct fallback, not fabricate a successful result.
- World atlas/terrain assets and animation state are CPU inputs; retain them across context loss and re-upload on the EGL owner thread.
- Game's streaming queue must preserve rejected mesh ownership and unloaded column removal semantics while moving the actual upload to Runtime.
- Desktop WGPU and the current Game owner remain unchanged while Android's `Split` adapter stays single-window and delegates winit events to the host Game.
- Do not switch `Game.renderer` to `Box<dyn GameRendererBackend>` until every direct WGPU field/method consumer is migrated or explicitly desktop-gated and the ARMv7 compile reaches a clean baseline.

## Camera-relative terrain transform correction

The Frame view matrix is camera rotation only; `Frame::camera` is not multiplied into `view_proj`. The C++ terrain renderer previously sent absolute section/LOD origins directly to this camera-relative matrix, both in `gl_Position` and in clip-space AABB culling. That makes distant-world coordinates project incorrectly even though distance sorting and fog use the absolute camera position.

The native shader now computes clip coordinates from `world_position - u_camera_position`. Near-section and far-LOD AABB tests likewise use `origin - camera_position`, while the retained absolute origin is still sent to the shader so fog distance remains `length(world_position - u_camera_position)`. The C ABI and Rust Runtime now carry the camera as `f64`; section and LOD origins are formed as `double`, subtracted from the camera in `double`, and only the small relative origin is narrowed to `f32`. Distance sorting also remains `double`. The draw shader receives relative origins and a zero relative-camera uniform, so its fog distance is measured in the same camera-relative space. This preserves world-space section keys and CPU bounds and keeps the WGPU desktop path untouched. `check_gles2_terrain_renderer.py` now rejects a regression to absolute-origin clip transforms and requires both near and LOD culling paths to use the relative origin.

The GLES2 native renderer workflow completed successfully on commit `232358f688549197c927e32e99c6e7dc38df8b17`, including the C++ Android NDK compile, embedded GLSL ES 1.00 shader compile and static ABI/texture/LOD checks. This verifies the native renderer source change; it does not compile the full Horizon Rust Game integration or validate a device frame.

## Historical status (2026-12-13)

- No GLES2 implementation of the complete object-safe `GameRendererBackend` Frame contract.
- The low-level native terrain/LOD adapter and bounded queue are now installed by the active patcher chain, but the object-safe Game slot still has only the WGPU implementation. Game does not yet dispatch its frame/streaming calls to the native Runtime.
- Native LOD queue rejection returns the source mesh to its caller; the future Runtime-backed Game adapter must retain or deliberately free it according to streaming ownership rules.
- Runtime now advertises cutout-column support and implements WGPU-compatible cutout masking, retiring-section retention and the 600 ms fade/release path. The Game LOD queue helper stages cutout only after successful queue admission, but the live Game scheduler still uses the WGPU implementation because Runtime's complete Frame/lifecycle backend is unfinished.
- No complete migration of the Game streaming loop to Runtime.
- No complete Game frame pass graph or Loading-to-Game transfer.
- No final build, APK, or TV gameplay validation.

This document is a blocking engineering audit, not a claim of completion.

## Historical workflow reconciliation (2026-12-13)

The executable patcher map is `android5-patcher-map.json`. The diagnostic
workflow now invokes 33 unique patchers, including
`gles2-native-stream-adapter.py`, `gles2-native-lod-queue.py`,
`renderer-native-game-backend.py`, `renderer-game-object.py`,
`renderer-loading-gles2.py`, `gles2-sky-background.py`, `launcher-gles2-ui.py`,
`launcher-gles2-runtime-handoff.py`, `android-api22-input.py` and
`android-opensl-audio.py`.

Game now owns an object-safe `GameRendererBackend` slot, with WGPU remaining its
only installed implementation. Loading owns a separate WGPU fallback plus an
Android GLES2 Runtime for the loading HUD. Launcher OpenGL pages use a native
Runtime, and the exact same Runtime is suspended and transferred from Launcher
into Loading on the event thread; failed game startup restores it to Launcher.
The sky-background shader supports daytime Overworld sky/sun/moon through the
shared celestial path; sky-blocked frames skip sky/celestial draws. Frame v1
night stars and the dark disc now draw in their own ordered passes after the
celestial bodies. End sky and Frame v1 End flash use the same celestial shader
path.
The API22 input patcher applies SDK-specific
permission, insets and haptic guards plus gamepad disconnect cleanup. The
OpenSL ES patcher restores the vanilla mixer output without CPAL/AAudio on
Android, using a worker and SPSC PCM ring. The native C++/GLSL renderer passes
have CI compile coverage, but the generated Android Rust Runtime has not yet
passed an ARMv7/API22 cross-compile; no APK or physical-device test has been
run. The Loading-to-Game
transition remains fail-closed because Runtime does not yet implement the
complete Frame backend.

The native stream and queue patchers now run and their source contracts are
checked, but this does not prove Game uses the native queue: Game's object-safe
backend still dispatches to WGPU. Nearest-first scheduling, cutout residency,
wait-time policy translation and source-mesh ownership must be connected to a
Runtime-backed `GameRendererBackend` before they can be marked complete. The
single complete Frame transaction and full pass graph remain separate required
dependencies. Static live-renderer integration passing is not playable-game
acceptance.

## Current workflow reconciliation (2026-12-14)

The active workflow applies `renderer-game-object.py`,
`renderer-loading-gles2.py` and `renderer-gles2-game-backend.py`. `Game.renderer`
deliberately remains `Option<Renderer>` while the direct WGPU service consumers
listed above are still present. The object-safe `GameRendererBackend` contract
and WGPU adapter are installed, and ordinary/loading frame submission,
settings, section clearing and LOD scheduling use the neutral contract. The
GLES2 `Gles2GameBackend` adapter is generated over the event-thread Runtime,
but it is not yet stored in Game or reached by the live world frame. Loading
still retains both its concrete WGPU fallback and the separate EGL Runtime;
the world handoff guard remains in place.

The Runtime owns the bounded generation-aware LOD queue, including failed-mesh
return, deferred column removal and cutout-column retirement. The
`game-stream-upload-drain.py` helper preserves the failed mesh plus untouched
tail. The current live upload dispatch still targets the WGPU adapter until
the Game owner and its remaining services are migrated.

The Runtime's Frame v1 transaction now connects sky/background, stars,
celestial, weather, compact clouds, outline/debug, terrain, the supported
entity/hand subset and HUD. The cloud field decoder now reads its signed i64
tick and i32 range exactly as encoded. The compact cloud mesh matches upstream
fast/fancy geometry, accepts Horizon's default 128-chunk range under a
100,000-cell bound, and uses GLES2 16-bit index batches of 16,384 quads. The
workflow includes a range/batch arithmetic test and Rust geometry-equivalence
tests in the generated renderer source.

The live static integration gate and the Game/stream/LOD checkers pass on the
generated API-22 source tree. The native C++/GLSL compile has passed. The first
host Game consumer compile found 185 errors from the premature boxed Game
owner; the patcher has since been corrected to preserve the concrete WGPU
owner, and the workflow now runs a dedicated Game consumer compile before the
ARMv7 cross-build. That corrected compile and the ARMv7/API-22 library build
remain pending. No APK or device gameplay validation has run.

`Loading::finish` remains fail-closed. The adapter is implemented but is not
yet installed into a live Game because water-plane reflection, full entity/hand
material parity, generic particles, post effects and shader-pack stages remain
unsupported, and the world-asset transfer still needs its final single-owner
handoff. Vanilla water surfaces, underwater fog, lightning and world-border
passes now have bounded native paths; those do not imply custom reflection,
OIT/HDR or complete entity-material parity. The
concrete WGPU owner must remain isolated from the future Android Game path until
the remaining capability migrations are complete.

## 2026-12-15 LOD patcher replay correction

`renderer-lod-api.py` previously used the still-present `lod_covered_at` anchor
as its only insertion test. Replaying the patcher therefore appended the three
pending native-LOD fields and their constructor initializers again; the local
generated Game source had four copies of each block. The patcher now normalizes
those exact blocks to one occurrence and rejects partial/unrecognized state.
`test_android5_renderer_lod_api_patcher.py` deliberately duplicates both blocks,
verifies repair, then checks byte-identical replay. The LOD backend checker also
requires each field and initializer exactly once. This closes a source-generation
and compile-blocking defect; it does not change the separate fail-closed Game
handoff or certify an Android build.

## 2026-12-15 premature Game object-slot attempt rejected

The first full host compile after temporarily changing `Game.renderer` to
`Option<Box<dyn GameRendererBackend + 'a>>` reported 144 Rust compiler errors
across 33 source files, exposing concrete WGPU service consumers outside the
core `game.rs` frame/streaming paths. They include
`game/packs.rs`, `game/split.rs`, `game/split/players.rs`,
`game/split/windows.rs`, plus Game configuration, device, compositor, screenshot,
agent, shader-pack and renderer-diagnostics access. The `GameRendererBackend`
trait does not represent those WGPU-only services; forcing the object slot would
either fail compilation or require unsafe casts/false GLES2 implementations.
The largest affected source areas also include `game/control.rs`,
`game/shader_packs.rs`, `game/chat.rs`, `game/screens.rs`, `game/debug_keys.rs`,
`game/agent.rs`, `game/block_editor.rs`, `game/debug_options.rs`,
`game/native_hooks.rs`, `game/remote.rs`, and `game/stations.rs`.

The next owner migration must be staged by capability, not by replacing the
field type globally: first separate backend-neutral metrics/framebuffer/surface
operations; then gate or replace shader-pack and compositor/split-screen paths;
then migrate the remaining control, chat, screens, debug, agent, editor, remote
and station consumers. Only after a host compile proves those modules no longer
depend on concrete WGPU-only members should Game's active renderer owner change.

The object-slot attempt and its Box-specific UFCS rewrites were therefore rolled
back. `Game.renderer` remains `Option<Renderer>` in the current generated source,
the WGPU recreation path keeps its previous-renderer reuse, and the WGPU Loading
fallback handoff remains concrete. Since that rollback, shader-pack operations
have moved behind the backend capability and the Android split-window consumer
has been isolated with a single-window adapter. The next change must first
migrate the remaining direct WGPU consumers in Game, control, packs, settings
and UI. Only after those callsites compile through the backend contract should
Android Game ownership switch to `Box<dyn GameRendererBackend>` while desktop
remains concrete. The `Gles2GameBackend` adapter and native Runtime stay
separate; the `Loading::finish` guard still runs before Loading state is
consumed and before any native Runtime transfer.

The host compile also found an independent mutable-borrow defect in the
upload-budget helper (`budget.as_mut()`); the patcher now binds that optional
budget as `mut` and its fixture asserts the generated code. No native Game
handoff, ARMv7/API-22 build, APK, or device gameplay validation is claimed.

## GitHub verification on 2026-12-15 (`e865e2e8`)

The pushed branch was rebuilt from the pinned upstream source by GitHub Actions.
The Android 5 diagnostic run `49581903008` (run 1692) passed both jobs: the
source-integration job, including the full generated native GLES2 link check,
the fail-closed live-renderer gate, and the Game WGPU consumer compile with
section-upload tests; and the separate host contract/audit job. Its ARMv7
Android API-22 NDK setup and Rust cross-compile steps were **skipped** because
the explicit `build_armv7_library` opt-in was not requested. The separate native
renderer run `49581903152` (run 1031) passed its Android NDK C++ EGL/GLES2
compile, embedded GLSL ES 1.00 shader compiles, and ABI/texture/LOD checks.

This confirms that the committed patcher chain reproduces the validated source
integration from a clean pinned checkout; it does not claim an ARMv7 Rust
library build, APK, Loading-to-Game GLES2 handoff, or device gameplay test.

The next push requests the explicit ARMv7/API-22 native-library cross-compile;
the workflow still runs every source gate first and builds no APK.

## Frame v1 field 58 world-border ownership (2026-12-18)

The Game adapter now forwards `PackResources.forcefield` pixels, width and
height from `initialize_world_assets` into Runtime. Runtime builds the exact
vanilla `mipmap::generate` chain (including transparent-pixel and linear-light
handling) and retains a bounded CPU recovery copy in `CachedAssets`; both EGL
context-loss recovery and resumed surface recovery recreate every border GL
mip level before the generation is committed. The native handle owns `Gles2BorderRenderer`, and its release and
abandon operations follow the same EGL owner-thread lifecycle as terrain,
weather and HUD resources.

The renderer owns a GLSL ES 1.00 program, 16-vertex VBO, static side-index EBO
and repeating forcefield texture populated from the exact precomputed vanilla
mip chain (not driver-generated `glGenerateMipmap`). Frame `rebuilt` and lost VBO
residency both trigger upload. Runtime prepares this buffer before the frame
clear, then draws requested sides after weather and before see-through text.
The GLSL shaders preserve the full vanilla border UV range with matching highp
varyings; initialization requires at least 20 fragment highp precision bits
and sufficient exponent range, failing closed if the device cannot retain the
repeat fraction.
The GL state mirrors the pinned WGPU world-border pipeline, including additive
color blending, alpha replacement, reversed-Z depth writes, no culling and
polygon offset. The adapter rejects OIT and HDR before entering Runtime.

This closes the field58 pass itself. Game ownership remains concrete WGPU;
the Android boxed-owner experiment was reverted after CI #1827 found 389
ARMv7 errors from unmigrated WGPU consumers and Box trait dispatch. Other Frame
passes remain unsupported, and Loading-to-Game remains fail-closed until the
complete Frame graph and consumer migration are ready. The split adapter,
Frame/HUD fixes and native backend compile corrections were validated by
GitHub run #1832, including the ARMv7/API-22 native-library build. Physical
Mali-450 validation remains separate.

## 2026-12-20 backend-neutral chunk diagnostics

The remaining `game/debug_lines.rs::debug_chunk_render_line` read
`Renderer.drawn_sections` directly even though the backend-neutral
`RendererMetrics.drawn_sections` is already optional. The Game trait patcher now
queries `horizon_render_api::RenderBackend::metrics(r).drawn_sections` and
renders `?` when the native backend cannot report a visibility count. WGPU
continues to report its real count; GLES2 does not fabricate zero and the path
does not request the heavier allocator diagnostics snapshot.

`test_android5_game_backend_neutral_calls.py` runs the existing Game trait patcher
on a fixture, checks the optional/unknown behavior and byte-identical replay,
then runs `check_android5_game_renderer_object.py` on that fixture.

The closing-save screen in `game/saving.rs` also called `renderer.render`
directly. That would dispatch to `Gles2GameBackend::RenderBackend::render_frame`,
which intentionally rejects Game frames without the HUD atlas. The patcher now
captures the backend framebuffer size and submits the loading frame, HUD batch,
atlas, gamma and fullbright through `GameRendererBackend::render_game_frame`.
This is the existing shared contract implemented by both WGPU and GLES2; the
native implementation still rejects unsupported OIT/HDR before drawing. The
backend-neutral fixture checks the full argument set, the contract checker
rejects a regression to `renderer.render`/generic `render_frame`, and the main
trait-patcher regression asserts both callsites before rustfmt parsing. The
dedicated fixture and checker pass locally; the full Rust parser test reaches
its rustfmt requirement, which is unavailable in this Windows workspace.
These changes remove one direct WGPU field read and one direct WGPU render call;
F3 device/allocator/adapter diagnostics, debug keys, pack recreation and other
consumers remain in the migration inventory.

## 2026-12-20 F3 adapter identity and Android performance telemetry

`game/debug_keys.rs::debug_system_lines` was the per-frame F3 System Specs
consumer of `Renderer.info` and `Renderer.hdr_line()`. It now queries the cheap
`GameRendererBackend::system_info(include_hdr)` snapshot. WGPU preserves the
same adapter name, vendor ID, backend, device type, driver text and optional HDR
line; GLES2 supplies only the known backend name and GPU name and leaves vendor,
device type, driver and HDR absent. The Apple/Metal vendor special case and the
existing device-type suffix/driver first-line formatting are preserved. This
path deliberately does not call `GameRendererBackend::diagnostics()`: that
snapshot generates a WGPU allocator report and gathers section/LOD/GPU-stage
metrics, which would be inappropriate for the per-frame overlay.

`game/android_input.rs::android_performance_context` is a separate, explicitly
requested telemetry operation and now uses the heavier backend diagnostics
snapshot. It retains the prior WGPU surface/world sizes, present mode, wait,
timestamp feature, stage distributions, stage summaries, terrain/draw counts,
resident/uploaded bytes and allocator totals. GLES2's unavailable WGPU-only
metrics remain absent rather than fabricated. The shared trait patcher now
owns both source files; its fixture checks all retained telemetry fields,
rejects direct `r.info`/`r.device`/`r.config` access in the respective paths,
rustfmt-parses Game, Android input and debug-key sources, and proves a second
patcher pass is byte-identical. The generated-source Game renderer checker also
passes the new WGPU/GLES2 identity contracts.

At the point of this audit, remaining F3 consumers included
`debug_performance_lines` reading `Renderer.multi_draw` and `debug_lines.rs`
shader-pass timing reading `Renderer.shader_pass_times()`. The follow-up below
migrates those paths and the Android SmartF3 duplicate. Game ownership and
Loading-to-Game remain fail-closed as documented above.

## 2026-12-20 Standard F3 and SmartF3 performance capabilities

The standard F3 `debug_performance_lines` now reads the already-existing
`GameRendererBackend::indirect_draws()` result: WGPU `Ok(true/false)` retains
`multidrawindirect`/`naive`; a native backend's unsupported `Err` displays
`unknown`, never a fabricated `naive`. The shader-pack timing line uses a
separate `shader_pass_times() -> Option<Vec<(String, f32)>>` capability. WGPU
returns `Some(Renderer::shader_pass_times())`; GLES2 returns `None`. The
standard debug overlay only queries medians while `self.debug` is enabled, so
no timing work or allocator report is triggered by a hidden overlay. WGPU's
`Some(empty)` and native `None` both produce no timing group, without fake
zero-millisecond values.

The Android-only
`crates/horizon-client/src/game/android_bundled/smartf3/native.rs` was a second
F3 path missed by the first adapter-identity migration. Its `smartf3_system` now uses the same
cheap `system_info(false)` capability; its rendering summary uses the same
indirect-state and optional shader timing capabilities. The WGPU strings and
device/vendor formatting are retained, while GLES2 reports only known GPU and
backend identity and leaves unsupported state/timings absent or `unknown`.

The trait patcher owns `debug_keys.rs`, `debug_lines.rs`, and SmartF3 native
source. The generated-source checker and both patcher fixtures assert the main
and SmartF3 callsites, the unknown-vs-naive distinction, debug-gated timing,
absence of direct `r.info`/`r.multi_draw`/`r.shader_pass_times()` reads, and
second-pass byte idempotence. Rustfmt parses the generated Game, Android input,
debug-key and SmartF3 files. This removes these F3-specific concrete WGPU
consumers, but does not complete the broader Game renderer inventory.

The first CI attempt exposed a clean-checkout ordering difference: the fresh
workflow source has neither `GameRendererSystemInfo` nor
`GameRendererDiagnostics`, so the identity struct cannot use the diagnostics
comment as its insertion anchor. The patcher now falls back to the common
`GameRendererBackend` trait comment, inserts the cheap identity struct there,
then installs diagnostics immediately after it. The regression fixture now
removes both structs from its generated source before the first patcher run,
verifies the clean first-install path, and still checks second-pass byte
idempotence.

## 2026-12-20 entity-shadow capability dispatch

The entity extraction path previously called `Renderer::native_shadow()`
through the concrete `self.renderer` owner. The narrow
`renderer-game-native-shadow.py` patcher now routes that query through the
existing `GameRendererBackend::native_shadow` capability. WGPU still forwards
to the exact existing `Renderer::native_shadow` result; GLES2 returns `false`
because custom shader-pack sun shadows are unsupported, so vanilla entity
blob shadows remain enabled when requested. The standalone checker verifies
the trait, both backend implementations and the unique migrated callsite. Its
TDD fixture proves the pre-migration source fails, the patched source passes,
replay is byte-idempotent, and duplicate/ambiguous callsites are rejected.
This removes one concrete WGPU callsite only; it does not change the concrete
Game owner, enable the GLES2 world handoff, or relax the Loading guard.

## 2026-12-20 display-change capability dispatch

The live Game loop's display-change check also used to call the concrete
`Renderer::display_changed()` method. The standalone
`renderer-game-display-changed.py` patcher now routes it through
`GameRendererBackend::display_changed`. WGPU retains the original renderer
method. GLES2 compares its current physical drawable size with `last_size`,
updates the cached size only on change, and returns that change to the existing
UI-settings refresh path. Its checker and TDD fixture verify the trait and
both backend implementations, fail-before/pass-after behavior, idempotence,
and duplicate-call rejection. This is a callsite-only migration; Game still
owns a concrete WGPU renderer and Loading remains fail-closed.

## 2026-12-20 F3 present-mode and valid lightmap capabilities

The remaining standard F3 `debug_fps_line` and Android SmartF3 `smartf3_fps`
consumers no longer read `Renderer.config.present_mode`. The new object-safe
`GameRendererBackend::present_mode_label() -> Option<&'static str>` preserves
the exact WGPU suffixes `(immediate)`, `(mailbox)`, `(fifo)` and `(fifo relaxed)`;
GLES2 returns `None`, so the overlay does not invent a swap/present mode for
the native EGL surface. Neither F3 path calls the heavyweight diagnostics
snapshot.

Both standard F3 and SmartF3 lightmap charts now use the optional borrowed
`lightmap_pixels() -> Option<&[u8; 1024]>` capability. WGPU returns its exact
CPU-side `[u8; 1024]` array. GLES2 borrows the retained 16x16 RGBA bytes from
`Runtime::CachedAssets`; it performs no GL readback and keeps the getter
available during context loss while the CPU recovery cache remains valid.

The native startup path deliberately uploads an all-zero 16x16 placeholder
before the first live Sky lightmap. Therefore `Runtime::initialized` is not a
validity signal: a separate `lightmap_valid` flag starts false and hides that
placeholder. `update_lightmap` sets the flag on the byte-identical fast path
(the already-uploaded placeholder is now confirmed as the live frame value),
or only after a changed value has been successfully uploaded and committed to
the CPU recovery cache. Allocation or GL-update failures do not change the
flag or cached bytes; context loss also does not clear validity, preserving the
last successful CPU image for recovery and the F3 chart.

`renderer-game-trait-object.py` now owns the Runtime field/constructor/update
transaction, the generated Game trait and WGPU adapter, the GLES2 adapter
template, and both F3 callsite migrations. The generated-source checker and
both fixtures verify exact WGPU labels, GLES2 `None`, placeholder-hidden
validity, first/equal update activation, cache/flag preservation on failed
updates and context loss, and absence of direct `present_mode`/`lightmap_pixels`
reads. The first-install fixture removes the new methods/getter before applying
the patcher and verifies byte-identical second-pass output. Focused patcher and
backend-neutral tests, Python syntax checks, patcher-map JSON parsing and
rustfmt parsing of generated Game/GLES2/debug/SmartF3/Runtime sources pass
locally. This is static/source validation only: no full Cargo compile, APK,
ARMv7 build or device run was performed.

## 2026-12-20 separate native Game backend slot

The earlier attempt to replace `Game.renderer` with one boxed trait object was
rejected after the host compile exposed 185 WGPU-only service consumers across
packs, split-screen, compositor, screenshot, agent and diagnostics paths. Do
not repeat that migration by pretending those services exist on GLES2. The
narrow `renderer-game-native-slot.py` patcher instead adds
`native_backend: Option<Box<dyn GameRendererBackend>>` alongside the concrete
WGPU service owner, plus WGPU-first `game_backend()` / `game_backend_mut()`
accessors. Loading retains its independent concrete WGPU/EGL owners. This is a
structural foundation only: no native backend is installed and no Game callsite
uses the accessors yet. The next work must move the core Frame, streaming,
surface lifecycle and resize paths to the active accessor while leaving
WGPU-only optional services guarded on the concrete sidecar; only then can the
Loading handoff guard be reconsidered.

## 2026-12-20 active Game frame dispatch

`renderer-game-active-frame.py` is the first consumer of the dual-owner
accessors. It moves all six `Game::render` submissions (integrated-start
screen, world/file-fixer loading, pending-entry loading, pack-reload loading,
and the live Frame) to `game_backend_mut_from`; display-change detection,
framebuffer-size queries, menu-blur invalidation/cache lookup and cave
occlusion now use the active backend as well. Pending-entry progress is copied
before borrowing the renderer fields mutably, avoiding an overlapping borrow
of `rest_loader`. WGPU remains the first choice and preserves the same methods;
GLES2 can service the Frame path once installed. The focused TDD fixture proves
red/green, all six submissions, idempotence and duplicate-dispatch rejection;
the generated Game source also passes rustfmt parsing. Streaming uploads,
section/LOD lifecycle, block-entity/frustum/input consumers, resize/recreation
and native Runtime transfer are still outstanding, so the Loading guard stays.

## 2026-12-20 active Game streaming dispatch

`renderer-game-active-stream.py` moves the core world-streaming operations to
the dual-owner backend accessors: all three world/dimension section clears,
LOD distance cap and readiness, LOD clear, pending column eviction, headless
mesh readiness, upload budget feedback, section upload, column eviction,
LOD queue/update and incremental LOD upload. The existing `upload_wait()`
feedback, retry retention, 512-key/32 MiB queue bounds, per-frame budget and
WGPU call behavior remain unchanged. The patcher/checker/TDD fixture pass, and
the combined generated Game source passes rustfmt parsing. This still does not
populate `native_backend`; block-entity/frustum/input dispatch, surface
resize/recreation and the Loading Runtime handoff remain separate work.

## 2026-12-20 active entity extraction dispatch

`renderer-game-active-entities.py` moves `Game::entity_geometry`'s native
shader-pack shadow capability and block-entity renderer visibility source to
the active backend slot. Both vanilla and mod block-entity scans retain the
existing chunk-fade visibility, frustum and off-screen exceptions, per-entity
culling, mod geometry submission and breaking overlays. The WGPU implementation
still forwards to its original renderer methods; the GLES2 backend supplies
its retained block-entity list. The focused TDD fixture proves red/green,
idempotence and conflict rejection. Entity vertex/pass policy outside block
entities, input, surface recreation and native Runtime installation remain
unmigrated, so the Loading guard stays closed.

## 2026-12-20 active Game surface lifecycle

`renderer-game-active-surface.py` routes Android Game suspend, resume, surface
recreation, display-scale/physical resize and both normal/file-fixer
`WindowEvent::Resized` paths through the active backend. Touch and cursor
viewport sizing, backend diagnostics, frame metrics/GPU-time collection and
detailed GPU timing also use the active slot. WGPU remains first in the dual
owner and its existing lifecycle methods are preserved. TDD covers the
concrete-to-active transition, idempotence and duplicate dispatch rejection.
This is callsite routing only: it does not prove EGL context-generation
recovery under device loss, and the native backend slot remains empty.

## 2026-12-20 active inventory UI sizing

`renderer-game-active-inventory-ui.py` routes both inventory drag hit-testing
and inventory target selection through `game_backend_from`, retaining the
physical framebuffer dimensions used by `HudBatch` and the existing slot
selection rules. This removes two concrete WGPU renderer reads from Android
inventory/touch interactions without changing inventory semantics. Focused
TDD covers the transition, sizing parity, idempotence and duplicate dispatch.
The same patcher also routes mouse-capture cursor warp coordinates through the
active backend framebuffer size, keeping pointer centering correct on GLES2.

## 2026-12-20 active world-icon and desktop WGPU ownership

`renderer-game-active-world-icon.py` routes the optional automatic world-icon
screenshot path through the active backend while retaining the rendered-section
threshold, screenshot arbitration, 64x64 output and non-HUD capture settings.
GLES2 reports no rendered-section count, so this optional icon is skipped rather
than querying the desktop WGPU sidecar.

`renderer-game-desktop-wgpu-fallback.py` marks `new_renderer` and `renderer_for`
as desktop-only and makes Android `Game::resumed` fail closed if Loading has
not supplied its native backend. The concrete WGPU sidecar remains available to
desktop-only services and desktop window replacement; Android cannot silently
fall back to WGPU. The live-renderer gate now validates this dual-owner contract
instead of requiring a single boxed owner. This does not open `Loading::finish`:
the GLES2 frame graph and Runtime transfer remain blocked by the outstanding
HUD atlas patch upload and unsupported entity-material/pass contracts.

## Deferred Loading → Game handoff checkpoint (2026-12-20)

The experimental `renderer-loading-game-handoff.py` patcher was added but is now classified `deferred-required` and removed from the active workflow. `Loading::finish` retains the Android fail-closed guard while the Frame pass graph and Game consumer inventory are incomplete. The prepared `Gles2GameBackend` and its asset initializer remain available for later integration, but the current diagnostic chain does not transfer EGL ownership into Game. Desktop WGPU construction and its compositor/window-replacement path remain unchanged.

This was the deferred-handoff checkpoint on 2026-12-20 and is superseded by the active clean-source handoff chain validated in #1979 and #1982. Do not use its old patcher counts or statements that the handoff patcher is excluded as current status. Unsupported shader-pack spans, shadow-only, HDR/OIT, post-processing, water-plane reflection and other unimplemented Frame families remain fail-closed before framebuffer clear.

Frame v1 field 44 dynamic lights are bounded to 16 by the wire schema and generated encoder/decoder. The Runtime validates the list before lightmap updates, then copies it to fixed native storage before `begin_frame`; terrain uses cached vertex uniforms for the pinned `max(level-distance) * 16` block-light rule, while entities and weather use the matching CPU per-vertex paths. The C++17 contract and GLSL ES 1.00 variants are mandatory CI checks; they were not executed locally because this Windows host has no C++ compiler or `glslangValidator`.

## Explicitly not done

The source-level Loading-to-Game handoff is installed and target-compiled, but the following acceptance work is not complete:

- No APK has been packaged; the current workflow publishes only `libhorizon_android.so`, `libc++_shared.so`, checksums and build metadata.
- No Android 5.1 emulator or Philips QM152E/Mali-450 device has installed or launched the client.
- No visual reference comparison has established vanilla parity for all entity/block-entity materials, hand/held-item variants, outlines, or unsupported Frame families.
- HDR, OIT, shader-pack entity spans/shadow-only passes, post-processing/menu blur and optional shader-pack water-plane reflection remain unsupported and must fail closed.
- No device-side EGL context-loss/suspend-resume soak, memory/thermal measurement, or 60 FPS benchmark has been completed.

The independent readiness checker in run #1982 reported this section missing and therefore returned `BLOCKED`; its only emitted blocker was the missing audit heading. The ARMv7/API-22 library build and the source-level ownership tests nevertheless completed successfully. Run #1983 subsequently re-evaluated the corrected audit on a clean checkout and passed the live GLES2 integration readiness checker (step 66). That run was `static-only`; it did not repeat the ARMv7 build.

## GitHub Actions #1982 — release ARMv7/API-22 and ownership source checks (2026-12-22)

Repository commit `79799b7def1f3c9e82f05519c153f628b4fd99c9` completed both jobs: host audit 28/28 and Android API-22 integration/build 79/79. The clean-source workflow installed the Launcher → Loading → Game event-thread EGL Runtime transfer and checked that desktop WGPU construction/ownership remains separate. The source ownership and thread-affinity checks passed; they do not establish real device rendering.

The ARMv7 `release` library build used Rust 1.95.0, NDK 27.2.12479018, API 22, `armv7-linux-androideabi`, and `audio,android5-low-memory`, with opt-level 3 and thin LTO. Artifact [17608511375](https://github.com/ale5is/pvz-port-c-unity/actions/runs/51198382545/artifacts/17608511375) contains the native library and its C++ runtime plus checksums and build metadata. ZIP size is 3,718,863 bytes; the upload digest is `b9ab9c078b66b4f0261542f41199f21231d8782d76afc6c4aa87ba189e674cac`. `BUILD-INFO.txt` explicitly records `apk_built=false` and `device_tested=false`.

The non-blocking live-renderer readiness step returned `BLOCKED` in #1982 solely because this audit lacked the `Explicitly not done` section. The Android integration job continued and passed all 79 steps, including the ARMv7 release build and artifact upload. This documentation correction was verified by #1983: host audit 28/28, Android source integration 79/79, and the live GLES2 readiness checker passed. #1983 was a normal push and therefore skipped ARMv7 NDK setup, compilation and artifact upload. A fresh `[armv7-validation]` run is required to pair the now-green readiness gate with a newly built library artifact.

## GitHub Actions #1983 — readiness contract corrected (2026-12-23)

Commit `516695c01231a63d57b2d882a9c79c28a371ef66` completed run [#1983](https://github.com/ale5is/pvz-port-c-unity/actions/runs/51204764114): host audit/contract 28/28 and Android API-22 source integration 79/79. The clean-upstream generated-source live GLES2 readiness checker passed at step 66; the former missing-heading blocker is closed. The run used `VALIDATION_MODE=static-only`, so the ARMv7 build and artifact upload steps were skipped. No APK or device result is implied.

## GitHub Actions #1990 — platform dependency split validation (2026-12-23)

Commit 4102293d14a31279e369b014c75a8e2eb4379e36 passed the host audit/contract job and the full configured Android API-22 source integration sequence. The workflow was static-only; its ARMv7 build steps were skipped, and it produced no artifact. The next commit explicitly requests a fresh ARMv7/API-22 native-library build. This remains a native library validation, not APK packaging or device testing.


## GitHub Actions #1991 — active Game consumers and ARMv7/API-22 artifact (2026-12-23)

Commit `64e35c76e853ef6f507fd4486d70627b90369507` passed host audit/contract (28/28) and Android API-22 integration plus ARMv7 native-library job (79/79). The live GLES2 readiness gate and latest Game consumer checks passed, including entity/block-entity dispatch, animated block-entity ticks, allocation-free campfire particle visitation, surface lifecycle and UI sizing. Artifact [17614607536](https://github.com/ale5is/pvz-port-c-unity/actions/runs/51216664943/artifacts/17614607536) contains the ARMv7/API-22 native library, C++ runtime, checksums and build metadata; ZIP SHA-256: `a40e0c16f2704315e0641a54a0b73c9e1d8c409e7b2b0c03d767cde98d4d5590`. `BUILD-INFO.txt` records `apk_built=false` and `device_tested=false`. This does not establish APK packaging or device gameplay.
