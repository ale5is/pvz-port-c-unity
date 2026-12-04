# Android 5 Game backend adapter audit

Status: **blocked at the Game/streaming boundary**. This audit describes concrete type and call-contract mismatches found in the current patch set; it does not claim a working GLES2 Game renderer.

## Existing abstraction is not yet an adapter for Runtime

The renderer extraction work has a useful backend-neutral shape:

- `FrameFamily` and `GameRenderBackend` combine borrowed frame submission with terrain and LOD contracts.
- The WGPU `Renderer` has implementations for `RenderBackend`, `TerrainStreamBackend<SectionMesh>`, and `LodStreamBackend<SectionMesh>`.
- Game's intended handle can therefore be a lifetime-generic trait object, provided the concrete object remains on its owning thread.

However, the current contracts do not yet match the GLES2 Runtime's actual operations.

## Exact incompatibilities

### 1. Terrain upload omits data and errors required by GLES2

Current neutral contract in `renderer-terrain-api.py`:

- `upload_section(key, mesh)` has no eye position and returns no `Result`.
- `evict_columns(columns)` returns no `Result`.

Actual GLES2 staging method in `gles2-native-build.py`:

- `Runtime::upload_horizon_section(generation, key, mesh, eye_in_section)` needs the current window generation and eye position to calculate visible solid face ranges.
- Upload can fail on stale generation, detached surface, context loss, memory budget, allocation, or GL errors.
- `Runtime::remove_column(generation, x, z)` can also fail and must not be silently ignored.

A WGPU adapter can satisfy the current no-error signature, but a GLES2 adapter cannot preserve these failure semantics without swallowing errors or inventing a generation/eye value. Neither is acceptable.

### 2. LOD contract does not express Runtime's upload queue

Current neutral contract in `renderer-lod-api.py`:

- `queue_lods` accepts meshes but has no generation or failure result.
- `upload_lods(budget)` returns no result.
- `clear_lods()` returns no result.
- `lod_detail_columns()` returns a plain vector.

GLES2 currently exposes per-mesh `upload_lod_mesh(generation, key, mesh)`, `remove_lod(generation, key)`, and `clear_lods(generation)`; it does not yet implement the same queued LOD residency policy as WGPU. The adapter must explicitly own a bounded pending queue, preserve removals/cutout semantics, and report upload failures. It must not claim that the WGPU 2 ms queue behavior exists merely because the trait has similarly named methods.

### 3. Thread and window generation are part of the contract

GLES2 `Runtime` owns EGL and a native backend that is deliberately `!Send + !Sync`. It is created, resumed, suspended, uploaded to, and drawn on the Android event thread. Every upload/draw operation must use the active `WindowGeneration`.

Do not add `Send` or `Sync` bounds to the Game backend trait, put Runtime into the worker-owned `BackendContext`, or move it through a worker channel. The Loading-to-Game transfer must occur on the event thread. CPU mesh generation may remain on workers; GPU staging and GL calls may not.

### 4. Current Game code still assumes WGPU-only services

Even after frame/terrain/LOD dispatch, Game reads renderer metrics, GPU timing, device/HUD resources, screenshot state, occlusion, and renderer configuration. Those accesses must be classified and moved behind explicit neutral contracts or kept in a WGPU-only branch. In particular, never synthesize GPU wait timing for GLES2 just to satisfy the WGPU upload budget.

## Required implementation sequence

1. Extend the neutral terrain API so upload and eviction carry the required generation/context and eye information and return explicit errors. Keep the WGPU adapter behavior unchanged.
2. Add a GLES2 adapter owned directly by the event-thread Game state. It must not require `Send`/ `Sync`.
3. Implement a real bounded GLES2 LOD queue with replacement, removal, cutout and failure semantics, or keep LOD disabled behind an explicit capability until that implementation exists.
4. Migrate the Game streaming loop to a backend-neutral policy that preserves nearest-first ordering, pending replacement behavior, `Streaming::free` ownership, unloaded-column eviction, and per-frame limits without fabricating WGPU timing.
5. Move remaining WGPU-only Game dependencies behind capability-specific operations; preserve desktop WGPU behavior.
6. Implement the complete Frame pass graph and the event-thread Loading-to-Game handoff. Keep the existing fail-closed guard until all of these are real.
7. Run static checks during development; only after all source work is complete, perform one final build and validate gameplay on the actual Android 5.1 Mali-450 TV.

## Explicitly not done

- No GLES2 implementation of the current `GameRenderBackend` handle.
- No error-preserving terrain/LOD adapter.
- No GLES2 pending LOD queue equivalent.
- No migration of the Game streaming loop to Runtime.
- No complete Game frame pass graph or Loading-to-Game transfer.
- No final build, APK, or TV gameplay validation.

This document is a blocking engineering audit, not a claim of completion.
