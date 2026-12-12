# Android 5.1 GLES2 — master replacement audit

Status: **audit completed; implementation not yet started from this matrix**.
This document is the authoritative replacement map for the Android 5.1 / API 22 / ARMv7 / GLES 2.0 port. It is not a claim that the listed GLES2 implementations already exist.

## Fixed scope and upstream

- Product: PavoHorizon Minecraft Android 5.1 low-memory port.
- Repository/branch: `ale5is/pvz-port-c-unity`, `port/android-5-low-end`.
- Current branch head audited: `b2cccf6debea245c2dbb7db6b08aa98615cec077`.
- Upstream: `starling-client/starling`, pinned commit `68a2c4dd1b9a9e511ad3758a79ab772b6f9e5b29`.
- Device target: Philips QM152E, MT5861, Mali-450 MP, Android 5.1/API 22, ARMv7 32-bit, GLES 2.0, 1 GB physical RAM; application memory can be around 192 MB.
- Desktop WGPU must remain intact for non-Android targets. Do not globally replace WGPU, remove desktop functionality, or change unrelated Android/ARM64/PvZ/Unity/JourneyMap work.

## Audit method and proof boundary

The audit cross-checked the pinned upstream Game owner and render call sites (`game.rs`, `game/render_tick.rs`, Android `launcher.rs`), the WGPU renderer and its full `Frame` contract (`horizon-client-render/src/gfx.rs`), streaming (`streaming.rs`), sprite animation (`sprites.rs`), HUD/atlas (`hud.rs`), and the existing Android patchers, native EGL/GLES2 owner, contracts and static checkers in this repository.

The native C++ renderer and Rust Runtime are real GLES2 building blocks, but they are not a playable Game backend. The current source-level guard correctly prevents Loading from handing an incomplete GLES2 owner to Game. The native renderer checks passing only prove the native library/shaders/contracts that those checks cover; they do not prove complete frame parity or gameplay.

## Global replacement rule

Do not replace individual `renderer.method()` calls with ad-hoc GL calls. Replace the concrete WGPU ownership seam with one event-thread-owned backend handle, then migrate complete responsibility groups behind explicit interfaces:

- Desktop: existing `gfx::Renderer` and its existing WGPU behavior.
- Android 5: one `gles2_egl::Runtime` / GLES2 backend instance that owns EGL and every GL object.
- Shared: CPU-owned frame values, meshes, atlas pixels, animation state, capabilities, metrics, screenshots and error types.
- Runtime must remain `!Send + !Sync`; it may only be created, used, resumed and destroyed on the Android event/render thread.
- CPU-only preparation may use workers; no EGL/GL handle or Runtime may cross a worker/channel.
- Every GL operation must validate current EGL context and window generation.
- Missing mandatory passes must fail closed before clearing/presenting a frame. No fake WGPU device, queue, timestamps, adapter info or GPU handles.

## Replacement matrix

| Area / current upstream owner | Existing WGPU-specific item to replace or isolate | Android 5 replacement required | Acceptance condition |
|---|---|---|---|
| Backend construction: `game.rs`, `android/launcher.rs`, `gfx.rs` | `Option<Renderer>`, `Renderer::new`, concrete renderer factories and resource reuse through `previous: Option<&Renderer>` | A shared Android backend factory and one transferred owner. WGPU factory remains desktop-only. Launcher loading UI and Game world renderer must select the same GLES2 owner before either creates surface resources. | No second renderer owns the Android native window; both loading and Game use the same owner/lifetime. |
| Window / EGL lifecycle: launcher and Game suspend/resume/exit | WGPU surface creation, configure, resize, suspend, recreate, release and present | Native `EGLDisplay/EGLConfig/EGLContext/EGLSurface` owner, ES2 config selection, native visual ID, acquired `ANativeWindow` lifetime, viewport and swap. | Event-thread checks; generation increments; stale requests rejected; surface/context loss rebuilds all GL objects; ordered teardown. |
| Game renderer owner and dispatch: `game.rs` | Concrete renderer field, `render`, replacement activation, direct renderer helpers | Object-safe/lifetime-aware Game backend handle implementing frame submission, lifecycle, streaming, asset upload, queries and capabilities. | Loading-to-Game transfer owns Runtime, not WGPU; every Game render path dispatches through backend. |
| Frame contract: `gfx.rs::Frame` and extraction patchers | WGPU-owned frame types and implementation-module references | CPU-only frame contract with no WGPU/winit/EGL types. Preserve every input and borrow/lifetime semantics. | Independent ARMv7 compile; layout tests; no silent field dropping. |
| Camera / projection | WGPU globals, reverse-depth assumptions, view/projection and hand projection | GLES2 forward-depth camera matrices, matching camera eye/yaw/pitch/FOV, first-person, bob/spin, hand FOV and depth conventions. | Camera and held-item alignment match source; depth comparisons and polygon bias translated correctly. |
| Sky / dimension background | WGPU sky, panorama, End sky, stars, sunrise fan, sun/moon, dark disc | GLES2 sky shaders and geometry for Overworld, Nether and End; title panorama; stars/celestial/End flash and horizon. | Correct per-dimension clear and sky; no unsupported title/End frames accepted. |
| Fog / visibility | WGPU fog uniforms, sky blocking, depth-far and cave/occlusion integration | GLES2 fog uniforms/equations for distance/environment/water/blindness/darkness/night vision; depth-far and sky visibility. | Correct water/Nether/Overworld fog and camera visibility. |
| Terrain near chunks | WGPU solid/translucent terrain pipelines, indirect/indexed draws, texture arrays, material bind groups | GLES2 atlas sampling and vertex attributes, opaque/cutout/translucent programs, depth/cull/blend, UV conversion, lighting, section ranges and batching. | Real `SectionMesh` only; no synthetic geometry; correct opaque/cutout/translucent order and visible face ranges. |
| Terrain streaming | Game's pending upload policy and WGPU `upload/remove_columns` | Extract policy-neutral scheduler; GLES2 upload/remove adapter with generation, eye-in-section, Result and ownership return on failure. | Preserve mobile/desktop policy, replacement/coalescing, loaded-chunk filtering, nearest-first order, frame budget, source-mesh release only after accepted upload. |
| Far terrain / LOD | WGPU LOD residency, detail revisions, coverage, queue and upload methods | Runtime dimension-aware section layout and complete-column metadata, revision-aware bounded LOD queue and GLES2 tile draws/fades. | Exact vertical layout; stale revision rejection; removed/cutout tile handling; existing 2 ms upload slice; no holes after recovery. |
| GPU queries / timing / metrics | Direct `device`, `info`, `last_wait`, `gpu_times`, `drawn_sections`, screenshot state and adapter fields | Neutral capability/metrics snapshots; GLES2 CPU/present timing explicitly distinct from WGPU GPU timing. | Game no longer reads WGPU fields; no fabricated GPU timing or renderer info. |
| Occlusion / frustum | WGPU occlusion queries, visibility buffers and indirect draw assumptions | CPU/frustum visibility and GLES2-compatible section culling; conservative fallback where query support is unavailable. | No unsupported query objects; correct visible sections and no camera-inside-block regressions. |
| Block light / lightmap | WGPU lightmap texture and update path | GLES2 16×16 RGBA lightmap upload from the same frame inputs: sky, darkness, gamma, night vision, flicker and boss darkening. | Lightmap is initialized before first world frame and re-uploaded only when values change. |
| Block/sprite atlas and pack textures | WGPU texture arrays, mipmaps, sampler flags, PBR maps, forcefield and pack-specific texture bindings | GLES2 2D atlas with gutter/UV conversion; texture-limit checks; nearest/linear/clamp behavior; explicit PBR fallback/capability. | Correct sprite indices, filtering, animation frames and context recovery; memory caps before allocation. |
| Sprite animations | WGPU atlas animation updates | Connect existing `SpriteAnimation.blend(tick)` / RGBA blend adapter to live Game ticks and upload changed atlas layers on EGL owner thread. | Animation updates are collected, uploaded, committed only after success; retry after failure/context loss. |
| Entities / models | WGPU entity shader, material bind groups, GPU buffers and entity batch | GLES2 entity vertex ABI/programs and explicit render-type groups preserving overlay, normals, UV, glint, lighting, depth, cull and blend semantics. | Every upstream overlay/render stage accounted for; no generic translucent approximation used for opaque/cutout. |
| Entity HDR / emissive / colored light | WGPU alpha-only HDR mark + resolve, entity tier, colored lights and emissive layers | Implement compatible framebuffer alpha mark/resolve if supported, consume entity tier correctly, colored light and emissive passes; otherwise reject those frame features/settings explicitly. | No emission inferred from vertex alpha; tier and material data not silently dropped. |
| Entity render grouping / OIT | WGPU entity batch groups, `EntitySpan`, OIT capability graph and composite | Reproduce the ten ordered overlay/render-type groups, pack-span extraction and OIT only if GLES2 render targets/blending support it. Otherwise reject improved-transparency and pack entity stages with actionable reason. | No duplicate/missing pack geometry; no pretending classic alpha blending is OIT. |
| Block entities | WGPU model render path, animation, textures and lighting | GLES2 model batches for chests/signs/block entities and their animated states, using the same CPU model transforms and texture data. | Block entities render in the correct world order with animation/lighting; memory-safe retained buffers. |
| Water / fluids | WGPU water plane/reflection and translucent terrain passes | GLES2 fluid geometry, tint, depth ordering, underwater fog and boat-water mask. Optional mirror only if a valid bounded FBO path is implemented. | Water and fluid surfaces are visible and correctly sorted; unsupported reflection path is explicit. |
| Weather / particles | WGPU weather pipeline, rain/snow, lightning and particle vertex buffers | GLES2 weather/particle programs with camera-relative placement, time, blending and per-frame budgets. | Rain/snow/particles/lightning match world state and remain within low-memory budgets. |
| Clouds / celestial / dynamic lights | WGPU cloud mesh, lightning, sun/moon, colored/dynamic lights | GLES2 cloud/celestial batches and dynamic-light uniforms/CPU lighting policy. | Correct dimension rules and frame timing; unsupported dynamic/emissive features rejected rather than omitted. |
| Hand / held items | WGPU hand pass and hand-specific projection/depth clear | GLES2 hand/item geometry, arm pose, held item texture/material/glint and hand FOV. | Correct first-person rendering after world passes; no missing held item. |
| Outlines / debug | WGPU line buffers, selection outline, high-contrast outline and debug gizmos | GLES2 line/triangle geometry with camera-relative transforms, widths and depth rules. | Selection, high contrast and debug overlays match intended depth/order; safe buffer bounds. |
| Screen effects / portal / post | WGPU screen quads, portal/fire/pumpkin/powder-snow, menu blur, TAA, post chains | GLES2 fullscreen quads and supported effect shaders; bounded FBO chain only for effects actually supported. | All mandatory vanilla effects work; unsupported shader-pack/TAA/post options fail clearly, not silently. |
| HUD / GUI | WGPU HUD atlas, text shader, batches, glyph patches, blend/depth/scissor runs | Existing CPU HUD adapter + GLES2 HUD renderer, dynamic glyph/atlas patch updates, blend runs, scissor, glint, GUI scale/safe area. | Live in-game HUD and menus, not just prototype HUD; dynamic text/inventory/chat and input interaction work. |
| Menu blur / screenshots | WGPU cached blur, readback and screenshot APIs | GLES2 FBO/readback or explicit unsupported capability with Game-safe fallback. | No direct access to WGPU screenshot fields; menu never samples stale target. |
| Shader packs / resource packs | WGPU pack stages, shadow map, reflection, native post, material and entity spans | GLES2 capability negotiation plus native-pack subset only where every stage is implemented. Otherwise disable/reject unsupported pack features before frame submission. | No false shader-pack parity; no dropped or double-drawn spans. |
| Resource reload / world switch | WGPU `set_world_assets`, replacement activation and resource reuse | Transactional CPU asset preparation, event-thread upload, generation-scoped replacement and old-resource release after successful swap. | No half-installed pack/world; old resources remain valid if new upload fails. |
| Context recovery / memory | WGPU automatic resource ownership vs GLES2 explicit names | CPU source cache for mandatory textures/meshes, bounded recovery storage, transactional recreation and replay. | Recovery never reuses stale GL names or silently resumes with missing geometry. |
| Android dependency graph | Mandatory WGPU in `horizon-client-render` and `horizon-android`, winit Android surface path | Target-specific dependency split: desktop WGPU remains; Android native EGL/GLES2 links only required native/system libs and CPU crates. | ARMv7/API22 link has no accidental Vulkan/Metal/DX12 path or unsupported API dependency. |

## Exact Game call-site groups that must be migrated

The source inventory found these direct renderer responsibilities in `game.rs`:

- Frame/lifecycle: `render`, `resize`, `suspend_surface`, `recreate_surface`, `release_surface`.
- Streaming/LOD: `upload`, `remove_columns`, `clear_lods`, `queue_lods`, `upload_lods`, `lod_detail_revision`, `lod_detail_columns`.
- Loading/menu: `set_loading_ui`, `invalidate_menu_blur`, `has_cached_menu_blur`.
- Diagnostics/queries: `set_pass_timing`, `set_detailed_gpu_timing`, `config`, `device`, `drawn_sections`, `gpu_times`, `last_wait`, `info`, `hud`, `screenshot`.
- Resource/visibility/replacement: `set_world_assets`, `start_occlusion`, renderer handoff/replacement activation and helpers taking `&Renderer`/`&mut Renderer`.

The Android launcher separately calls resize, recreate, loading-UI setup and suspend/recreate operations before Game exists. This path must be migrated together with Game; changing only the Game field is insufficient.

## Frame input completeness checklist

The actual `Frame` contract contains camera and hand transforms; sky and dimension flags; fog and water state; terrain distances and cave culling; outline/debug geometry; HUD; glint; Nether lighting; entities/glowing/entity spans; weather/time; dynamic/colored lights and emissive layers; clouds/lightning; additive/see-through/shadow-only/celestial geometry; stars; hand; screen quads; shader-pack uniforms; world border; game/shader time; End portal/crumbling sprites; ticks; darkness/night vision/flicker/boss darkening; menu blur/cache; chunk fade; and post-effect requests.

Every field must be consumed by a real pass or cause a capability validation error before the frame begins. It is not acceptable to ignore fields because they are optional or empty in one fixture.

## Existing GLES2 building blocks to reuse, not rewrite blindly

- Native EGL owner and Rust Runtime with suspend/resume/context-generation handling.
- Native terrain and HUD renderers, C ABI bridge and safe CPU conversion adapters.
- Terrain sprite atlas grid/UV conversion, filtering gutter and layer encoding.
- Bounded native section/LOD queues and CPU recovery caches.
- HUD/item/armour glint texture ownership and several specialized entity passes.
- Window generation contract, CPU Frame extraction and neutral render API types.

These components still require full call-site integration and feature parity. Existing standalone checks are not proof of Game integration.

## Required implementation order after this audit

1. Finish the neutral renderer contract and Android-only factory/owner shared by Launcher and Game; keep WGPU desktop path unchanged.
2. Implement the full Runtime backend surface: frame, lifecycle, metrics/capabilities, resource upload/reload and screenshot policy.
3. Connect Game Loading creation and same-thread Runtime transfer to Game; remove the fail-closed handoff only after all required frame passes are implemented.
4. Extract and migrate real Game section streaming and LOD policy without changing ordering, budgets or mesh ownership.
5. Initialize/reload world assets, block atlas, GUI atlas, lightmap, sprite animation, models and pack data on the EGL owner.
6. Implement and wire the complete world frame in upstream render order: camera/sky/fog, terrain, entities/block entities, water, weather/particles/clouds, outlines, hand, screen effects and HUD.
7. Implement explicit capability negotiation for HDR/OIT/shader packs/post effects; reject unsupported combinations before drawing.
8. Add static checks that inspect real dispatch/call sites and prove no direct WGPU use remains on the Android GLES2 execution path.
9. Run CPU/unit/native checks after each implementation block. Do not build a diagnostic APK. Only after the entire integration gate passes, perform the single playable ARMv7/API22 build and then real Philips device validation.

## Non-goals / safeguards

- Do not change the hotbar or invent a replacement HUD layout.
- Do not reduce visual quality by silently dropping features; use explicit settings/capability fallbacks only where required for the device.
- Do not create a second unbounded mesh/texture queue.
- Do not move EGL/GL objects to workers or make Runtime `Send`/`Sync`.
- Do not claim FPS, RAM or playable status without measured evidence.
- Do not compile or package an APK during this audit phase.


## Deep source-level map — exact pinned files and call sites

This section was checked against the complete pinned upstream files at
`starling-client/starling@68a2c4dd1b9a9e511ad3758a79ab772b6f9e5b29`.
Line numbers below refer to that exact upstream revision, not to generated
post-patch files. The repository stores patchers and validation scripts; the
workflow fetches the upstream source into `$RUNNER_TEMP/horizon-078` and
applies them. Therefore these are the actual files that the patchers must
rewrite, not Rust source files currently checked into this repository.

### 1. Game owner and construction

| Upstream file / lines | Exact current code responsibility | Required migration |
|---|---|---|
| `crates/horizon-client/src/game.rs:873+` | `Game` type and its state | Keep simulation/state ownership in Game; replace only its graphics owner and renderer-coupled helpers. |
| `game.rs:2274` | `window: Option<Arc<Window>>`, `renderer: Option<Renderer>` | Replace renderer with one event-thread-owned backend owner/handle. Window lifetime must remain coordinated with EGL owner. |
| `game.rs:2620+` | `pending_uploads: Vec<((i32,i32,i32), SectionMesh)>`, frustum/culler and pack entity state | Preserve this CPU-owned state. Extract scheduling policy and keep meshes owned until backend accepts upload or returns them on failure. |
| `game.rs:19968+` | `build_renderer(... previous: Option<&Renderer> ... api) -> Result<Renderer>` | Split CPU asset preparation from backend-specific resource installation. Replace `previous: &Renderer` reuse with a backend-neutral prepared-resource/reuse description; GLES2 uploads on event thread. |
| `game.rs:20025+` | `loading_renderer(... previous: Option<&Renderer> ... api) -> Result<Renderer>` | Replace with Android Loading backend creation/initialization using the same EGL owner later transferred to Game. Keep WGPU loading factory on desktop. |
| `game.rs` render/update call sites | render, resize, suspend/resume, world asset replacement, screenshot, HUD, metrics, blur, occlusion and streaming | Route every graphics operation through backend methods or neutral snapshots. Do not migrate only `render()`. |

### 2. Android launcher ownership

| Upstream file / lines | Exact current code responsibility | Required migration |
|---|---|---|
| `crates/horizon-client/src/android/launcher.rs:37-45` | `Launcher` owns `window: Option<Arc<Window>>` and `renderer: Option<Renderer>` | Replace concrete WGPU owner with the Android backend owner, created on this event thread. |
| `launcher.rs:320+` | `open()` creates/reuses window and loading renderer | Initialize EGL against the acquired native window; set native visual before EGL surface; no separate EGL context when Loading transitions to Game. |
| `launcher.rs:682+` | `resumed()` | Resume EGL surface, advance window generation, restore viewport; distinguish surface recreation from context loss. |
| `launcher.rs:692+` | `suspended()` | Stop submissions and detach/suspend surface without deleting GL names if context survives. |
| `launcher.rs:1003+` | `exiting()` | Destroy Game/renderer GL resources before EGL context/display and release acquired native window last. |

### 3. Renderer implementation and full frame

| Upstream file / lines | Exact current code responsibility | Required migration |
|---|---|---|
| `crates/horizon-client-render/src/gfx.rs:451+` | `Frame<'a>` begins; borrowed full-frame input | Preserve every field and lifetime in CPU-only contract. Audit all fields against draw passes before considering Frame complete. |
| `gfx.rs:650+` | `Renderer` owns WGPU instance/adapter/surface/device/queue and graphics state | Keep this WGPU implementation for desktop. Add a separate GLES2 backend implementation; never make EGL handles masquerade as WGPU objects. |
| `gfx.rs:1744+` / `1784+` | renderer construction paths | WGPU factory stays desktop. Android factory constructs/initializes GLES2 Runtime from the existing EGL owner and CPU-prepared resources. |
| `gfx.rs:3893+` | outline drawing helpers | Port selection/debug outlines with matching camera/depth/line semantics. |
| `gfx.rs:3949-3999` | replacement activation, surface release/suspend/recreate | Separate WGPU lifecycle from EGL lifecycle; implement event-thread/generation-checked EGL lifecycle. |
| `gfx.rs:4048+` | `set_loading_ui` | Implement actual Loading UI on GLES2 or keep Loading from claiming GLES2 readiness until its HUD, panorama and atlas are uploaded. |
| `gfx.rs:4255+` | `set_world_assets` | Replace with transactional CPU asset preparation + event-thread upload + atomic resource swap. |
| `gfx.rs:4709-5170` | occlusion, section upload/draw/residency/release, block entity visibility, LOD revisions, column removal | This entire group needs GLES2 counterparts. Preserve section keys, visible ranges, cutout and complete-column semantics, not just raw vertex uploads. |
| `gfx.rs:5216-5588` | HDR, display, post, shader packs, pack inputs and GPU timing | Add capability-gated GLES2 behavior. Unsupported features must return explicit capability errors. |
| `gfx.rs:5744+` | `update_lightmap` | Port exact 16x16 RGBA formula and dirty detection; upload only changed pixels on EGL owner thread. |
| `gfx.rs:5809+` | `animate` | Preserve tick and active-layer culling; route changed animation pixels to GLES2 atlas upload. |
| `gfx.rs:5821+` | `render` | Implement top-level GLES2 frame submission, upload patch handling and frame error propagation. |
| `gfx.rs:5916+` | `draw_frame` begins full render graph | This is the principal pass-parity source. Build explicit GLES2 pass sequence; do not replace with a blank clear or terrain-only draw. |
| `gfx.rs:8933+` | WGPU readback/screenshot pipeline | Add GLES2 framebuffer readback only where supported; otherwise expose unsupported screenshot capability and safe caller fallback. |

### 4. Streaming, animation and HUD source functions

| Upstream file / lines | Exact current code responsibility | Required migration |
|---|---|---|
| `crates/horizon-client-render/src/streaming.rs:625+` | Streaming owner construction | Keep generation/meshing and worker scheduling CPU-side; no GL Runtime in worker state. |
| `streaming.rs:961-1014` | free, forget, submit and requeue mesh ownership | Preserve allocation lifetime and retry semantics when GLES2 rejects or cannot allocate an upload. |
| `streaming.rs:1952-2400` | range, priority, distance bands, queue ordering | Preserve vanilla/mobile policy and nearest-first upload order; GLES2 upload budget must be independent of fake WGPU wait times. |
| `crates/horizon-client-render/src/sprites.rs:13-66` | `SpriteAnimation`, `blend(tick)`, `pixels(frame)` | Use these exact animation inputs; don't build a parallel animation clock. |
| `crates/horizon-client-render/src/hud.rs:2021+` | text shader and animated sprite setup | Move shader setup behind HUD backend capabilities; retain animation state. |
| `hud.rs:2030+` | `animate_sprites(... tick)` | Port animation selection/interpolation and dirty rectangles to GLES2 atlas uploads. |
| `hud.rs:2084+` | `upload_patches` | Upload glyph/font/skin/UI atlas patches with bounds checks and generation validation. |
| `hud.rs:2117+` | `prepare` | Separate CPU batch preparation from GLES2 buffer/texture uploads. |
| `hud.rs:2164+` / `2182+` | HUD draw and range draw | Implement ordered blend/depth/scissor runs, not only a simple quad renderer. |

### 5. Critical integration contracts that must exist before switching Android

The following are the concrete interfaces the implementation needs to connect.
Names are proposed contract names, not claims that all are already implemented.

1. **Backend factory and owner:** create one Android `Runtime` after the native
   window exists; Loading owns it initially; Loading's finish transfers that
   same object directly to Game on the same event thread. Desktop continues
   constructing WGPU `Renderer`.
2. **Frame backend:** `render_frame(&Frame)`, `resize`, `suspend`,
   `resume/recreate`, `shutdown`, `window_generation`, and explicit
   `capabilities/metrics`. The frame family must preserve borrowed references.
3. **Resource transaction:** CPU-prepared block atlas, HUD atlas, panorama,
   glint, PBR inputs, lightmap, font patches and pack assets are uploaded on the
   EGL owner thread. Replace old resources only after all mandatory new
   resources are ready.
4. **Terrain streaming:** upload real `SectionMesh` by section key with
   eye-in-section and expected generation; return ownership/error on failure;
   evict columns; clear old world; expose resident sections and detail revision.
5. **LOD:** set dimension min-Y/section count; compute complete detail columns;
   queue/remove/upload LOD with expected revision; preserve cutout-column
   coverage and incremental time budget.
6. **Frame passes:** camera/depth; dimension sky; fog; opaque terrain; cutout;
   translucent terrain/fluid; entities/block entities; weather/particles;
   clouds/lightning; hand/item; outlines; screen effects; HUD; present.
   Preserve the upstream ordering and all frame inputs.
7. **Recovery:** retain bounded CPU source data for mandatory textures and
   meshes; invalidate all old GL names after context loss; recreate and replay
   resources before reporting Ready.
8. **Memory policy:** one bounded queue for each ownership stage, hard byte
   caps before allocation, reuse CPU buffers, avoid duplicate full atlas copies,
   and never retain a second copy of every section mesh in addition to the
   streaming pool and Runtime recovery cache.

### 6. Workflow reality and validation gaps

The current branch contains patchers/checkers/docs and the separate native
prototype; it does not contain the fetched Horizon Rust source tree. The
workflow `.github/workflows/pavohorizon-078-android22-diagnostic.yml`
downloads the pinned upstream source and applies patchers to a temporary
checkout. Consequently, a code change must update the correct patcher(s),
their ordering in that workflow, and the static/runtime checks together.

The workflow's existing diagnostic path deliberately is not a playable APK.
The current branch head `3cbc6821a4948fd2dde50196821b9fa0670b6272`
contains only the master audit document relative to its parent; it did not
change renderer implementation. Do not interpret passing native GLES2 checks
as Game integration.

### 7. Implementation sequence with exact dependency order

A. Correct the patch pipeline and contracts first:
- make backend selection happen before Loading renderer creation;
- create a single Runtime owner on the Android event thread;
- remove the asynchronous renderer-preparation path's ability to own EGL;
- transfer the same owner Loading -> Game;
- preserve WGPU factory under non-Android cfg.

B. Complete the actual data contracts:
- remove WGPU implementation-module types from the shared Frame contract;
- move HUD batches/atlas patches, post requests, material and pack inputs to
  CPU-only contracts;
- replace direct Game reads of `device`, `hud`, `info`, `gpu_times`,
  `config`, `last_wait`, `screenshot`, `drawn_sections` with explicit
  backend methods/snapshots.

C. Connect real streamed world data:
- adapt the existing pending-upload policy;
- connect real `SectionMesh` uploads/removals;
- connect dimension layout and LOD coverage/revision;
- connect block entity visibility and culling;
- test stale generation and upload retry paths.

D. Connect all frame resources and passes:
- block/HUD atlases, glyph patches, sprite animations and lightmap;
- camera/sky/fog/terrain/fluid;
- entity and block entity materials/animations;
- weather/particles/clouds/lightning;
- hand/items/outlines/effects/HUD;
- screenshots and supported shader-pack subset.

E. Only after A-D:
- remove the fail-closed Loading -> Game blocker;
- add an integration gate that constructs the real Game backend and submits a
  fully populated real Frame;
- run ARMv7/API22 validation and then a playable device test. No diagnostic
  APK is a substitute for that test.
