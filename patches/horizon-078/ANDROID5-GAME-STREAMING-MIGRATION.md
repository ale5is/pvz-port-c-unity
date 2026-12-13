# Android 5 GLES2: Game streaming migration contract

Status: design and source audit only. This document does not claim that the
GLES2 renderer is connected to the playable Game loop. The Android OpenGL
handoff must remain fail-closed until the complete contract below is
implemented and statically audited.

Pinned source: Starling `68a2c4dd1b9a9e511ad3758a79ab772b6f9e5b29`.

## Why the existing terrain upload API is not enough

The native GLES2 runtime already accepts section and LOD meshes, removes
columns, keeps a bounded CPU recovery cache, and restores cached geometry
after EGL context loss. Those are resource operations, not the Game streaming
policy. The upstream Game loop still owns policy and reaches directly into a
concrete WGPU `Renderer`.

The current upload block is guarded by `if let Some(renderer) =
self.renderer.as_mut()` and performs all of the following as one coupled
operation:

1. Selects the mobile upload policy from execution role and settings.
2. Chooses the small unbudgeted desktop burst or the budgeted path.
3. Replaces stale pending meshes by key and discards meshes for unloaded
   chunks.
4. Sorts pending meshes far-to-near so popping the end uploads the nearest.
5. Uses frame duration, recent input, WGPU `last_wait`, chunk count and KiB
   settings to limit work per frame.
6. Frees streamed mesh allocations after successful upload or deliberate
   discard.
7. Removes unloaded columns from the GPU renderer.
8. Derives far-terrain distance from renderer information, tracks LOD detail
   revisions, computes covered columns, updates LOD jobs, queues removed and
   cutout tiles, and incrementally uploads finished LODs.

A naive replacement of `renderer.upload` with a GLES2 call would silently
drop these policies. A naive trait object is also not sufficient: Game uses
WGPU-only renderer metadata and services outside this block (device, HUD,
screenshot, blur, occlusion, GPU timing, replacement and resource preparation).

## Required event-thread ownership

The native `Runtime` is deliberately `!Send + !Sync` and owns EGL objects.
It must never be moved through a worker thread, a `BackendContext` whose payload
is `Box<dyn Any + Send>`, or the asynchronous renderer-preparation job.

The valid ownership sequence is:

- Loading creates and owns Runtime on the winit event thread after the window
  exists.
- CPU-only pack preparation may run on workers; it must return ordinary owned
  CPU data, not EGL/GL handles.
- Loading prepares the GLES2 world resources while it still owns the Runtime.
- Loading transfers Runtime directly into Game during `finish`, on the same
  event thread, without an intermediate thread hop.
- Game suspends, resumes, resizes, presents and drops Runtime on that same
  event thread.
- A stale window generation must be rejected before any GL call.
- On context loss, cached CPU geometry and CPU texture data remain the source
  of truth; GL names are recreated, never reused across contexts.

## Backend-neutral streaming adapter

The migration should isolate policy from graphics calls without replacing the
desktop WGPU implementation. The Game update should select one of two
event-thread-owned backends under Android cfg:

- Existing WGPU renderer for desktop and all currently supported paths.
- Native GLES2 Runtime for Android OpenGL selection.

The adapter needs the following semantic operations and metadata. Names here
are contract labels, not an assertion that these methods already exist.

| Contract | Required behavior |
|---|---|
| section upload | Upload one SectionMesh with the same key, face visibility ranges, vertex conversion and error propagation |
| column removal | Remove all section GPU objects and matching recovery-cache entries for each unloaded x/z |
| upload feedback | Supply frame wait/CPU timing inputs to the existing budget policy without fabricating GPU timing |
| LOD detail revision | Increment when the vertical layout or complete/detail-covered section set changes; reject queued jobs captured against an older revision |
| LOD detail columns | Enumerate only complete columns; retain the existing view-distance filter |
| LOD upload | Preserve queue ordering, removed tiles, cutout tiles and the 2 ms per-frame upload slice |
| render capabilities | Supply explicit far-distance limits and LOD capability values, not fake WGPU `RendererInfo` |
| frame submission | Render the same Frame-derived camera, fog, sky, terrain and HUD inputs before presenting |

The native Runtime now accepts the active dimension's `min_y` and section
count, tracks the exact Y-section set for each x/z column, and exposes a
sorted complete-column list plus a revision that changes when either the
vertical layout or complete-column coverage changes. Far-mesh jobs must capture
that revision when scheduled; stale results are rejected before staging, and
queued stale work is discarded on layout or section-coverage changes, column
eviction and section-cache clearing. Layouts are bounded to 1,024 sections and invalid
section keys fail closed. Game must call the layout setter on dimension/world
layout changes before using the native coverage data; this metadata alone
does not connect the Game streaming loop.

For GLES2, `last_wait` has no WGPU queue-wait meaning. The adapter must expose
an explicitly named CPU/GLES presentation timing value or a neutral
`Duration::ZERO` policy input, and document that this changes only pacing,
not upload ordering or byte accounting. Do not pretend GLES2 has WGPU GPU
timestamps.

## Mesh lifetime and memory constraints

- The existing 32 MiB recovery-cache cap remains a hard upper bound on cached
  section and LOD vertex/range capacities.
- Budget checks must run before allocating duplicate converted vertex arrays.
- Upload failure must not commit a new cache entry or free the source mesh as
  if it had uploaded.
- A successful upload may release the streaming-owned source only after the
  GLES2 Runtime has accepted and cached the replacement.
- Replacing a key must subtract the old cached allocation exactly once.
- Removing a column must remove both native geometry and CPU recovery entries.
- Retiring LOD tiles remain accounted until expiry or explicit clear.
- Arithmetic must use checked operations; overflow is an error, never a
  wrapped budget value.
- Removing columns and expiring retired LODs must precompute byte totals with
  checked addition, validate the cache counter with `checked_sub`, and only
  then mutate CPU/GPU residency. Saturating arithmetic and `unwrap_or(usize::MAX)`
  are forbidden in recovery-cache accounting because they conceal invariant
  violations.
- Context recovery replays cached sections and LODs on the owner thread and
  must stop with a visible error if the cache cap prevented retaining required
  data. Never silently resume with holes.

## Migration sequence

1. Add a backend-neutral Game renderer owner that is constructed and consumed
   on the event thread. Keep the existing WGPU renderer field/path unchanged
   for desktop.
2. Move only the section upload policy into a helper parameterized by neutral
   upload operations. Preserve pending replacement, loaded-chunk filtering,
   nearest-first order, frame budget and `Streaming::free` behavior exactly.
3. Add GLES2 implementations for column removal and section upload. Preserve
   source meshes on errors and use the existing bounded recovery cache.
4. Implemented the native Runtime's dimension-aware detail revision and
   complete-column metadata with bounded section-layout tracking. Game still
   needs to call the layout setter and consume those queries; never infer
   coverage from GL object counts.
5. Route LOD update/queue/upload through the adapter while retaining the
   existing 2 ms slice and all removal/cutout behavior.
6. Transfer Runtime from Loading to Game on the event thread; initialize
   atlas, sprite animation, forcefield, lightmap and world assets before the
   first world frame.
7. Migrate every Game render branch (normal world, integrated startup, world
   open, pending entry, pack reload, menu blur, screenshot and HUD) and
   lifecycle path. A world frame is not complete if it only draws terrain.
8. Strengthen the static integration gate to reject any remaining direct
   WGPU dependency on the Android GLES2 execution path.
9. Only after all implementation and audits are complete may one final
   compilation be authorized. Device validation must then cover Android 5.1,
   armeabi-v7a, GLES2/Mali-450, suspend/resume, texture reload, chunk streaming,
   LOD transitions, translucent geometry and real HUD interaction.

## Patcher and workflow cross-check — 2026-12-13

The executable patcher inventory is now `android5-patcher-map.json`; the
complete ordered implementation plan is `android5-migration-sequence.json`.
The current diagnostic workflow invokes 19 unique Horizon patchers. It does
**not** invoke the following existing migration patchers:

- `gles2-native-stream-adapter.py`: creates the `NativeTerrainStreamBackend`
  and `NativeLodStreamBackend` contracts and the Runtime adapters.
- `gles2-native-lod-queue.py`: adds the bounded, generation-aware queue with
  byte/count limits, detail-revision rejection and source-mesh return on error.
- `renderer-native-game-backend.py`: composes the Frame/terrain/LOD operations
  into Game-facing delegation; it is not itself a complete GLES2 renderer.
- `renderer-game-object.py`: moves Game to an object-safe backend slot and
  routes section clears; WGPU remains the only adapter in this patcher.
- `renderer-loading-gles2.py`: routes Loading HUD frames to the Runtime, but
  leaves the world handoff fail-closed and does not implement the full frame.

The remaining deferred API patchers for capabilities, queries, frustum,
metrics, LOD and visible block entities are also listed in the patcher map.
They must be integrated in dependency order, not applied opportunistically or
assumed to be part of the current diagnostic workflow. The source-map checker
validates the exact file inventory and workflow membership.

## Explicit blockers at this revision

- `Game` still stores `Option<Renderer>`; no Game-owned GLES2 Runtime exists.
- The streaming upload and LOD block still requires WGPU renderer metadata.
- `Game::render` still derives framebuffer size and many effects from WGPU.
- Loading's current GLES2 `finish` intentionally returns an error before the
  incomplete world handoff.
- No full patcher sequence, ARMv7 build, APK packaging or Philips QM152E
  validation has been performed for the current checkout. This audit turn
  performs source/inventory/static checks only; it does not modify the hotbar.

This contract is a guard against mistaking a working EGL clear or launcher HUD
for a playable game renderer.

## Terrain vertex ABI ownership (2026-12-13)

Do not confuse the two `Gles2TerrainVertex` names. The Rust adapter generated
by `gles2-terrain-adapter.py` contains a 48-byte CPU staging record; the native
C++ VBO record in `gles2_terrain_renderer.h` is 60 bytes. The native stream
path stages `HorizonTerrainVertex` at 24 bytes in Rust, passes that 24-byte C
ABI record to C++, then `horizon_terrain_adapter.cpp` expands it to the 60-byte
VBO record. The Rust 48-byte adapter is not referenced by
`gles2-native-stream-adapter.py` or `gles2-native-build.py` and is not part of
that FFI path. `check_gles2_terrain_shaders.py` validates the 48-byte CPU
adapter; `check_gles2_terrain_renderer.py` validates the 24-byte FFI and
60-byte native renderer layout. The source map records this as a partial
conversion-ownership dependency until one canonical path is documented and
cross-layout misuse is explicitly rejected.
