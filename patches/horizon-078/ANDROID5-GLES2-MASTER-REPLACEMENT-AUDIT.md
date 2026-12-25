# Android 5.1 GLES2 — master replacement audit

Status (2026-12-23): **the active clean-source patcher chain installs the single-owner Loading-to-Game EGL Runtime transfer, passes the live GLES2 integration readiness gate, and successfully builds the ARMv7/API-22 native library in GitHub Actions run #2031**. The run passed host audit/contract (28/28), Android source integration (79/79), active Game entity/block-entity dispatch and frustum-culling checks, and uploaded ARMv7 library artifact `17668959619`. This is not complete Horizon feature parity or physical-device acceptance: unsupported Frame/material families remain fail-closed, and APK/gameplay/device/60 FPS validation has not been performed.
This document is the authoritative replacement map for the Android 5.1 / API 22 / ARMv7 / GLES 2.0 port. It records both implemented partial GLES2 passes and remaining replacement work; an individual pass does not establish a complete Game backend.

## Fixed scope and upstream

- Product: PavoHorizon Minecraft Android 5.1 low-memory port.
- Repository/branch: `ale5is/pvz-port-c-unity`, `port/android-5-low-end`.
- Branch base for this weather-pass implementation: `7095e3c3b4ad46033ed6d398a2dc42c66c7099a3` (2026-12-14).
- Vendored upstream: `horizon-rust/horizon`, pinned commit `68a2c4dd1b9a9e511ad3758a79ab772b6f9e5b29`.
- Device target: Philips QM152E, MT5861, Mali-450 MP, Android 5.1/API 22, ARMv7 32-bit, GLES 2.0, 1 GB physical RAM; application memory can be around 192 MB.
- Desktop WGPU must remain intact for non-Android targets. Do not globally replace WGPU, remove desktop functionality, or change unrelated Android/ARM64/PvZ/Unity/JourneyMap work.

## Audit method and proof boundary

The audit cross-checked the pinned upstream Game owner and render call sites (`game.rs`, `game/render_tick.rs`, Android `launcher.rs`), the WGPU renderer and its full `Frame` contract (`horizon-client-render/src/gfx.rs`), streaming (`streaming.rs`), sprite animation (`sprites.rs`), HUD/atlas (`hud.rs`), and the existing Android patchers, native EGL/GLES2 owner, contracts and static checkers in this repository.

The native C++ renderer and Rust Runtime are connected to Game through the active clean-source Loading-to-Game handoff. GitHub Actions #1991 passed the live integration readiness gate, host audit/contract (28/28), Android API-22 integration (79/79), and a fresh ARMv7/API-22 native-library compile with artifact checksum/upload. These are source/host/compile proofs only; they do not establish full Frame feature parity, Mali-450 rendering, or gameplay correctness on hardware.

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
| Sky / dimension background | WGPU sky, panorama, End sky, stars, sunrise fan, sun/moon, dark disc | Daytime Overworld sky/sun/moon/sunrise, End sky/flash, night stars, dark disc and the six-face title panorama use ordered GLES2 passes; sky-blocked frames suppress sky/celestial draws. Nether has no skybox pass upstream and uses the fog-colour clear, with `nether_lighting` preserved in entity shading and conservative fog-distance culling. | Supported sky draws use upstream fog, blend/depth/tier equations; unsupported shader-pack variants are rejected before clear. Title panorama resources are generation-aware and reuploaded after EGL context recreation. Nether visual parity still needs device validation. |
| Fog / visibility | WGPU fog uniforms, sky blocking, depth-far and cave/occlusion integration | GLES2 fog uniforms/equations for distance/environment/water/blindness/darkness/night vision; depth-far and sky visibility. | Correct water/Nether/Overworld fog and camera visibility. |
| Terrain near chunks | WGPU solid/translucent terrain pipelines, indirect/indexed draws, texture arrays, material bind groups | GLES2 atlas sampling and vertex attributes, opaque/cutout/translucent programs, depth/cull/blend, UV conversion, lighting, section ranges and batching. | Real `SectionMesh` only; no synthetic geometry; correct opaque/cutout/translucent order and visible face ranges. |
| Terrain streaming | Game's pending upload policy and WGPU `upload/remove_columns` | Extract policy-neutral scheduler; GLES2 upload/remove adapter with generation, eye-in-section, Result and ownership return on failure. | Preserve mobile/desktop policy, replacement/coalescing, loaded-chunk filtering, nearest-first order, frame budget, source-mesh release only after accepted upload. |
| Far terrain / LOD | WGPU LOD residency, detail revisions, coverage, queue and upload methods | Runtime dimension-aware section layout and complete-column metadata, revision-aware bounded LOD queue and GLES2 tile draws/fades. | Exact vertical layout; stale revision rejection; removed/cutout tile handling; existing 2 ms upload slice; no holes after recovery. |
| GPU queries / timing / metrics | Direct `device`, `info`, `last_wait`, `gpu_times`, `drawn_sections`, screenshot state and adapter fields | Neutral capability/metrics snapshots; GLES2 CPU/present timing explicitly distinct from WGPU GPU timing. | Game no longer reads WGPU fields; no fabricated GPU timing or renderer info. |
| Occlusion / frustum | WGPU occlusion queries, visibility buffers and indirect draw assumptions | CPU/frustum visibility and GLES2-compatible section culling; conservative fallback where query support is unavailable. | No unsupported query objects; correct visible sections and no camera-inside-block regressions. |
| Block light / lightmap | WGPU lightmap texture and update path | GLES2 16×16 RGBA lightmap upload from the same frame inputs: sky, darkness, gamma, night vision, flicker and boss darkening. | Lightmap is initialized before first world frame and re-uploaded only when values change. |
| Block/sprite atlas and pack textures | WGPU texture arrays, mipmaps, sampler flags, PBR maps, forcefield and pack-specific texture bindings | GLES2 terrain atlas remains separate; the shared HudAtlas/entity/weather texture uses nearest/clamp sampling to match the WGPU `Atlas` sampler; entity direct-UV batches bind that exact shared atlas, while terrain uses its own atlas. | Correct sprite indices, filtering, animation frames and context recovery; memory caps before allocation; entity/weather must never sample the block terrain atlas. |
| Sprite animations | WGPU atlas animation updates | Connect existing `SpriteAnimation.blend(tick)` / RGBA blend adapter to live Game ticks and upload changed atlas layers on EGL owner thread. | Animation updates are collected, uploaded, committed only after success; retry after failure/context loss. |
| Entities / models | WGPU entity shader, material bind groups, GPU buffers and entity batch | GLES2 entity vertex ABI/programs and explicit render-type groups preserving overlay, normals, UV, glint, lighting, depth, cull and blend semantics. Entity batches now bind the shared HudAtlas with direct UVs instead of the terrain block atlas. | Every upstream overlay/render stage accounted for; no generic translucent approximation used for opaque/cutout. |
| Entity HDR / emissive / colored light | WGPU alpha-only HDR mark + resolve, entity tier, colored lights and emissive layers | Field 45 colored lights are consumed by terrain and the currently admitted lit entity-batch shaders, including the dedicated overlay-14 entity-shadow shader; this is not full entity material or opaque/cutout parity. The End sky/flash celestial shader consumes its own tier-derived destination-alpha mark. Generic entity HDR mark/resolve and emissive-layer passes remain missing or explicitly rejected. | No emission inferred from vertex alpha; generic entity tier/material data not silently dropped. |
| Entity render grouping / OIT | WGPU entity batch groups, `EntitySpan`, OIT capability graph and composite | Reproduce the ten ordered overlay/render-type groups, pack-span extraction and OIT only if GLES2 render targets/blending support it. Otherwise reject improved-transparency and pack entity stages with actionable reason. | No duplicate/missing pack geometry; no pretending classic alpha blending is OIT. |
| Block entities | WGPU model render path, animation, textures and lighting | GLES2 model batches for chests/signs/block entities and their animated states, using the same CPU model transforms and texture data. | Block entities render in the correct world order with animation/lighting; memory-safe retained buffers. |
| Water / fluids | WGPU water plane/reflection and translucent terrain passes | GLES2 fluid geometry, tint, depth ordering, underwater fog and boat-water mask. Optional mirror only if a valid bounded FBO path is implemented. | Water and fluid surfaces are visible and correctly sorted; unsupported reflection path is explicit. |
| Weather / particles | WGPU weather pipeline, rain/snow, lightning and particle vertex buffers | Vanilla rain/snow fields 42/43 have a connected GLES2 ES 1.00 pass; Frame v1 field 48 expands bounded seeded vanilla lightning geometry into an alpha-preserving additive shader mode. Generic particles remain pending. | Weather and lightning source contracts, blend/depth/order and bounded geometry are statically checked; OIT/HDR settings are rejected before native frame mutation; generic particles remain fail-closed. |
| Clouds / celestial / dynamic lights | WGPU cloud mesh, lightning, sun/moon, colored/dynamic lights | GLES2 compact cloud mesh matches upstream fast/fancy geometry; sky/celestial passes, vanilla lightning SDR additive pass, Frame v1 field-44 dynamic block lights and field-45 colored lights are connected through terrain plus entity/weather paths, including overlay-14 entity shadows. Field 46 emissive layers are applied to solid/cutout terrain. This is not full entity geometry/material parity. | Default cloud range fits the bounded CPU/GPU mesh budget; lightning uses 224 quads per bolt, f64 camera subtraction and `SRC_ALPHA/ONE`; unsupported OIT/HDR remains rejected. |
| Hand / held items | WGPU hand pass and hand-specific projection/depth clear | A constrained GLES2 hand/item pass consumes Frame v1 fields 54/55, uses hand FOV plus bob/view, clears reversed-Z depth with full-surface state restoration, and draws supported entity/item-glint overlays through the shared atlas. Other material/arm variants and HDR/OIT remain unsupported. | Static pass-order/ABI/state checks and ARMv7 native compile; still requires visual/reference fixtures and device validation before claiming hand parity. |
| Outlines / debug / glowing entities | WGPU line buffers, selection/high-contrast outline, debug gizmos and `EntityOutline` silhouette/edge/blur composite | GLES2 camera-relative line/triangle passes preserve selection stroke width, primary/secondary ordering, before/after-translucent placement and debug depth modes. Frame field 40 uses the dedicated silhouette → Sobel → separable blur → blit renderer with two transactionally replaced RGBA8 targets; it is prepared before framebuffer clear and drawn after hand/before crosshair. Each target is capped at 4 megapixels/16 MiB and input at 65,536 vertices. | Host C++ outline contract and ARMv7 native build pass; target replacement and GL work stay on the EGL owner thread. Visual/reference parity and context-loss soak remain device acceptance work. |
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

## Remaining work at the 2026-12-23 checkpoint

The current clean-source chain installs the event-thread GLES2 Game backend and transfers the same EGL Runtime from Loading to Game after `start_game`; the live-renderer readiness checker passed in #1991 and #1999. Game retains its concrete WGPU sidecar for desktop-only services; Android has no WGPU fallback. Runs #1991 and #1999 passed the Game consumer checks, including active backend routing for entity/block-entity extraction, animated block-entity ticks, campfire particle visitation, surface lifecycle and UI sizing, plus fresh ARMv7/API-22 native-library cross-compilation. #1999 completed host audit/contract 28/28 and Android integration/build 79/79. These checks validate generated source, host contracts and target compilation, not physical gameplay.

Frame coverage remains partial. Native consumers include the terrain/entity/weather/cloud/water-mask/selection-outline/glowing-entity-outline/hand/HUD subset, field-44 dynamic lights, field-45 colored lights, field-46 emissive terrain layers, field-48 vanilla lightning, field-53 stars, field-56 screen quads, field-58 world border, field-60 game time and field-61 End portal/gateway sprites, plus EnergySwirl overlay 34 and Beacon overlay 6. Generic vanilla particles are wired through `ParticleEngine` into the shared entity vertex/span stream; shader-pack `entity_spans`, HDR/OIT, post-processing, optional shader-pack water-plane reflection, remaining entity/hand material parity and other unsupported Frame families remain fail-closed before framebuffer clear. `shadow_only` is ignored when no native shader-pack shadow pass is active; it contains only the first-person local-player model, which vanilla WGPU also omits in that mode. The 71-field ABI schema being validated does not imply that every field or render stage has a native consumer.

Remaining work:

1. Complete the remaining Frame v1 producer/decoder/native-consumer/pass contracts, especially unsupported entity material groups, block-entity material/animation parity, shader-pack entity spans and shadow-map support, HDR/OIT and post effects. Implement one complete pass family at a time and retain pre-clear fail-closed validation.
2. Continue mandatory clean-upstream host Rust, C++17 and GLSL ES 1.00 checks through GitHub Actions. This Windows host lacks `link.exe`, a C++ compiler and `glslangValidator`, so do not claim those native compile tests ran locally.
3. APK packaging and Android 5.1/Mali-450 runtime validation remain separate, authorization-gated work. #1991, #1995 and #1999 produced only native ARMv7 libraries; #1995 artifact `17616447350` and #1999 artifact `17617243407` were independently inspected and hash-verified. No APK, device install, visual parity, RAM/thermal measurement or 60 FPS result is established.

## Non-goals / safeguards

- Do not change the hotbar or invent a replacement HUD layout.
- Do not reduce visual quality by silently dropping features; use explicit settings/capability fallbacks only where required for the device.
- Do not create a second unbounded mesh/texture queue.
- Do not move EGL/GL objects to workers or make Runtime `Send`/`Sync`.
- Do not claim FPS, RAM or playable status without measured evidence.
- Do not compile or package an APK during this audit phase.


## Deep source-level map — exact pinned files and call sites

This section was checked against the complete pinned upstream files at
`horizon-rust/horizon@68a2c4dd1b9a9e511ad3758a79ab772b6f9e5b29`.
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
The earlier audit revision at `3cbc6821a4948fd2dde50196821b9fa0670b6272`
contained only this document relative to its parent. The current head adds
explicit fail-closed checks and documentation for cave visibility and section
fade; it still does not implement the missing Game renderer passes. Do not
interpret passing native GLES2 checks as Game integration.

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


---

## 8. Re-audit supplement — 2026-12-12, exact current branch

This supplement supersedes stale branch-head references above. It was checked
against repository head `90ff7ad51000a94dd613996aebac8359e6deae9f`, whose
parent chain includes:

- `deba8f8e9fd6457983a7b55cb9ffd91e539b0875` — adds fail-closed rejection for
  unsupported cave visibility and section fade in the native frame transaction.
- `ed34cce623f769de9a7043c52ae4eaa90b99b45d` — adds static assertions for
  those rejection paths.
- `90ff7ad51000a94dd613996aebac8359e6deae9f` — documents the remaining
  terrain visibility/fade blockers.

The re-audit confirms these commits are guards/documentation, not a complete
renderer implementation. No APK, full Android client build, or device test was
run as part of this audit.

### 8.1 Exact current source boundaries

| Source | Verified current location | What it owns now | Required complete replacement |
|---|---|---|---|
| Pinned upstream `crates/horizon-client/src/game.rs` | `Game.renderer` at line 2274; `build_renderer` at 19968; `loading_renderer` at 20025; render path around 14687 | Game state, concrete WGPU construction/ownership, world update and render dispatch | Replace Android renderer ownership and every renderer-dependent call with the single event-thread GLES2 owner; preserve desktop WGPU construction and Game simulation. Split CPU asset preparation from GL upload. |
| Pinned upstream `crates/horizon-client/src/android/launcher.rs` | `Launcher.renderer` at line 42; `open` 320; `resumed` 682; `suspended` 692; `exiting` 1003 | Creates and owns the Loading renderer/window before Game exists | Select Android GLES2 before Loading creation; create EGL once; transfer that same Runtime into Game; preserve normal suspend vs context loss; destroy GL before EGL and release native window last. |
| Pinned upstream `crates/horizon-client-render/src/gfx.rs` | `Frame` 451; `Renderer` 650; `upload` 4712; `clear_sections` 5013; `update_lightmap` 5744; `animate` 5809; `render` 5821; `draw_frame` 5916 | Complete WGPU frame construction, GPU resource ownership, terrain/LOD, visibility, and pass graph | Preserve the entire CPU Frame contract and implement each GLES2 pass/resource/lifecycle operation. Do not route Android through WGPU or replace this with a terrain-only draw. |
| Pinned upstream `crates/horizon-client-render/src/gfx/entity_batch.rs` | `MATERIALS = 10`; material grouping starts at line 25; `OIT_ENTITY` bit at line 22 | Ordered overlay/render-type grouping and optional OIT merge | Preserve ten material groups and ordering; implement missing dedicated passes or reject unsupported OIT before drawing. |
| Pinned upstream `crates/horizon-client-render/src/gfx/occlusion.rs` | `Occlusion` at 520; graph updates at 582+ | Worker-backed visibility graph, changed-section propagation and camera/radius search | Port the graph/visibility contract to CPU/native GLES2 or keep cave culling rejected. Directional face-range culling is not equivalent. |
| Pinned upstream `crates/horizon-client-render/src/streaming.rs` | `free` 961; `forget` 967; priority queue 987+ | Worker scheduling, mesh lifetime, unloaded-column cleanup and nearest-first priorities | Extract policy without moving GL to workers; preserve `Streaming::free`, requeue, key replacement, eviction, budgets and error ownership. |
| Pinned upstream `crates/horizon-client-render/src/sprites.rs` | `SpriteAnimation` 13; `blend` 33; `pixels` 63 | Existing sprite animation source of truth | Reuse it; upload only changed atlas pixels on the EGL owner thread and commit animation state only after upload succeeds. |
| Pinned upstream `crates/horizon-client-render/src/hud.rs` | `animate_sprites` 2030; `upload_patches` 2084; `prepare` 2117; draw 2164+ | CPU HUD batching, text/glyph patches, animation and ordered draw runs | Connect live Game HUD batches, atlas patching, text, clipping/scissor, blend runs, safe-area scaling and interaction; prototype HUD alone is not enough. |
| Pinned upstream `crates/horizon-android/Cargo.toml` / `build.rs` | Android package dependency and native build boundary | Android cdylib and system link setup | Keep API-22-safe ARMv7 dependencies and GLES2/EGL native links; avoid introducing desktop-only WGPU or newer Android symbols into the Android link. |

### 8.2 Full Frame contract — no field may silently disappear

The pinned `gfx.rs:451-620` Frame was inspected field-by-field. The backend
must consume or explicitly reject every one of these groups:

1. Camera and projection: `camera`, `yaw`, `pitch`, `fov_degrees`,
   `eye`, `eye_rotation`, `first_person`, `bob`, `spin`,
   `hand_fov_degrees`.
2. Dimension and sky: `sky`, `title`, `sky_blocked`, `skybox`,
   `end_sky`, `end_sky_sprite`, `dark_disc`, `stars`, `celestial`,
   `shadow_scene_revision`, `shadow_cache`.
3. Fog, distance and fluids: `distance`, `detail_distance`,
   `distant_terrain`, `depth_far`, `underwater`, `water_plane`,
   `water_fog`, `environment_fog`, `fog`.
4. Visibility and terrain: `cave_culling`, `chunk_fade`, section
   visibility from `SectionMesh.visibility`, section bounds/ranges, terrain
   solid/translucent/cutout data and dimension layout.
5. Selection/debug: `outline`, `outline_after_terrain`,
   `outline_high_contrast`, `debug_lines`, `debug_lines_on_top`,
   `debug_crosshair`, `border`.
6. Entities/materials: `entities`, `entity_spans`, `glowing`,
   `shadow_only`, `additive`, `see_through`, `hand`,
   `glint_alpha`, `glint_ticks`, `nether_lighting`, `dynamic_lights`,
   `colored_lights`, `emissive_layers`.
7. World effects: `weather`, `weather_time`, `clouds`, `lightning`,
   `game_time`, `shader_game_time`, `ticks`.
8. GUI and post: `hud`, `screen`, `pack`, `menu_blur`,
   `menu_blur_cache`, `post_effects`, `end_portal_sprites`,
   `crumbling_sprite`.
9. Lighting controls: `darkness`, `night_vision`, `block_flicker`,
   `boss_darken`.

A field being empty in one captured frame is not proof that its pass can be
omitted. The backend must either draw it correctly or return a capability error
before the frame is cleared/presented.

### 8.3 Newly verified blockers: cave visibility and section fade

**Cave visibility**

- Upstream `gfx.rs:4712+` uploads `mesh.visibility` into
  `Renderer.occlusion`; `start_occlusion` updates the graph around the
  camera. Upstream `gfx/occlusion.rs:520-635` maintains section face
  visibility, changed edits, asynchronous graph search, camera origin/radius,
  graph invalidation and conservative fallback.
- Native `Gles2TerrainRenderer` currently performs directional visible-face
  range culling. It does not consume the full graph or its worker/update
  semantics.
- Therefore `Frame::cave_culling == true` must be rejected before clear/present
  until the graph and its update lifecycle are ported. Do not remove the guard
  by mapping it to face-range culling or by disabling the frame flag silently.

**Per-section chunk fade**

- Upstream `gfx.rs:4712-4750` records `section_uploaded` timestamps on
  first upload; `gfx.rs:5000+` computes elapsed time; `gfx.rs:6490-6555`
  passes the per-section visibility into section instances. The configured
  `Frame::chunk_fade` duration controls this transition independently of the
  distant LOD fade.
- Current C++ `SectionBuffers` has LOD transition timestamps
  (`lod_shown_at`, `lod_dying_at`) but no section `uploaded_at` timestamp.
  The terrain uniform/draw path has no upstream-equivalent per-section
  visibility value. The Rust-to-C++ `pavo_gles2_draw_sections` ABI currently
  accepts MVP, camera, fog, max distance and solid/translucent switches only;
  it does not pass `Frame::chunk_fade` or per-section upload age.
- The native transaction in `patches/horizon-078/gles2-native-build.py:2080+`
  rejects non-finite or non-zero chunk fade at the same preflight boundary as
  cave culling. Keep this rejection until section timestamps, duration,
  visibility uniform/vertex data and recovery behavior are connected end-to-end.

These two guards are required correctness barriers, not defects to remove.

### 8.4 Exact repository files to modify during implementation

The source checkout is generated by the diagnostic workflow from the pinned
upstream commit. Implementation therefore means editing the patchers below,
not editing a nonexistent checked-in Horizon Rust tree.

| Implementation block | Repository files that must change together |
|---|---|
| Backend factory, Game owner and Loading transfer | `patches/horizon-078/renderer-game-object.py`, `renderer-game-dispatch.py`, `renderer-game-lifecycle.py`, `renderer-loading-gles2.py`, `renderer-gles2-event-thread.py`, `renderer-native-game-backend.py`; corresponding `tools/check_android5_game_renderer_object.py`, `check_android5_game_backend_dispatch.py`, `check_android5_game_lifecycle_dispatch.py`, `check_android5_event_thread_ownership.py`, `check_android5_native_game_backend.py`, and `check_android5_live_renderer_integration.py`.
| Backend-neutral Game frame and capabilities | `renderer-backend-api.py`, `renderer-frame-contract.py`, `renderer-frame-family-neutral.py`, `renderer-frame-inputs.py`, `renderer-capabilities-api.py`, `renderer-feature-api.py`, `renderer-query-api.py`, `renderer-metrics-api.py`, `renderer-opaque-context.py`, `renderer-unified-backend.py`; corresponding frame/backend/capability/ownership checks.
| Terrain and LOD streaming | `renderer-terrain-api.py`, `renderer-lod-api.py`, `renderer-unified-lod-backend.py`, `gles2-native-stream-adapter.py`, `gles2-native-lod-queue.py`, `renderer-native-game-backend.py`, `gles2-native-build.py`; corresponding terrain, LOD, queue recovery, generation and ownership checks.
| GLES2 native terrain ABI and passes | `tools/gles2-hud-prototype/app/src/main/cpp/gles2_terrain_renderer.h/.cpp`, `horizon_terrain_adapter.h/.cpp`, `horizon_gles2_bridge.h/.cpp`, `patches/horizon-078/gles2-terrain-adapter.py`, `gles2-native-build.py`; update embedded shader validation and native ABI checks with every ABI change.
| Cave visibility and section fade | Upstream contract in `gfx.rs` and `gfx/occlusion.rs`; repository `gles2-native-build.py`; C++ terrain renderer header/source; C ABI bridge header/source; shader uniforms; `ANDROID5-GAME-FRAME-MIGRATION.md`; `check_android5_live_renderer_integration.py`; add focused CPU/native regression tests.
| Entities, block entities, HDR, OIT and pack spans | `gles2-native-build.py`, `gles2_terrain_renderer.cpp/.h` or a dedicated GLES2 entity renderer, `horizon_gles2_bridge.cpp/.h`, `renderer-frame-inputs.py`, `renderer-feature-api.py`, `renderer-visible-block-entities.py`; entity grouping/material/HDR/OIT tests.
| HUD, atlas, sprites and lightmap | `gles2-hud-adapter.py`, `renderer-hud-boundary.py`, `renderer-loading-gles2.py`, `gles2_hud_renderer.cpp/.h`, `horizon_gles2_bridge.cpp/.h`, `gles2-native-build.py`; HUD buffer, patch upload, sprite animation, lightmap and context-recovery checks.
| EGL lifecycle and recovery | `horizon_egl_owner.cpp/.h`, `horizon_gles2_bridge.cpp/.h`, `gles2-native-build.py`, `gles2-egl-diagnostics.py`, `renderer-loading-gles2.py`; EGL suspend/context-loss/abandoned-handle/owner-reinitialization tests.
| Build integration and safety gate | `.github/workflows/pavohorizon-078-android22-diagnostic.yml`, `.github/workflows/pavohorizon-gles2-native-checks.yml`, `tools/check_android5_live_renderer_integration.py`; keep source validation separate from the optional diagnostic APK dispatch. |

Do not edit generated upstream files in a local temporary workflow checkout as
the only source of a fix: the next workflow run recreates that checkout. Every
upstream Rust change must be encoded in its deterministic patcher and guarded
by a checker.

### 8.5 Implementation order — dependency-safe, no skipped stages

1. **Freeze contracts and ownership:** finalize CPU-only `Frame`, render
   capabilities/errors, window generation and event-thread owner. Keep
   WGPU as the desktop implementation. Runtime must remain `!Send + !Sync`.
2. **Complete Loading ownership:** Android backend selection occurs before
   Loading creates renderer resources; create one EGL Runtime and transfer the
   same owner to Game on the event thread. No worker may own or receive it.
3. **Complete asset transaction:** upload/reload block atlas, HUD atlas,
   panorama, glint textures, forcefield, font/glyph patches, lightmap,
   sprite-animation data, model/pack assets and world resources. Preserve the
   old world until all required new resources are ready.
4. **Finish streaming policy:** extract the exact Game pending-upload/LOD
   policy; preserve key replacement, loaded-chunk filtering, nearest-first
   order, time/byte/count budgets, source-mesh ownership, eviction retries,
   complete-column coverage, cutout semantics and stale-revision rejection.
5. **Finish terrain visibility and fade:** port cave graph and per-section fade
   from upstream; update Rust/C++ ABI and shaders together; retain both
   fail-closed guards until regression tests pass.
6. **Implement the full world pass graph:** camera/depth, sky, fog, opaque and
   cutout terrain, translucent terrain/fluid, entities and block entities,
   weather/particles/clouds/lightning, dynamic/colored/emissive lights,
   outlines, hand/items, screen/portal/post effects, shader-pack capability
   policy, live HUD, and presentation in upstream order.
7. **Finish lifecycle and recovery:** normal suspend/resume, forced context
   loss, world/pack reload, resize, shutdown and resource replay. Rebuild all
   mandatory GL names from CPU-owned recovery data before reporting Ready.
8. **Strengthen integration gate:** instantiate the actual Game backend and
   submit a fully populated real Frame; reject any remaining Android-path
   direct WGPU access or silently ignored Frame field.
9. **Only after source work and audit gates pass:** run the final ARMv7/API22
   native/client compilation and package the playable APK; then validate on
   the Philips QM152E. Native prototype success or a diagnostic APK is not a
   gameplay pass.

### 8.6 Audit proof boundary and untouched items

- Verified by source inspection: repository tree, current branch head, pinned
  upstream Frame and selected Game/Launcher/renderer/streaming/animation/HUD
  sources, native Rust/C++ ABI signatures, current fail-closed preflight,
  integration checker and workflow build gates.
- Not claimed: complete review of every upstream Rust source line, successful
  patcher execution, Cargo/NDK compilation, APK packaging, runtime rendering,
  FPS/RAM measurements, or Philips TV gameplay.
- No source implementation, gameplay behavior, hotbar, or desktop WGPU path
  was changed by this audit update.


## 9. One-pass implementation handoff — exact workflow and remaining seams

This section was checked against the complete repository directory listings and
the current `.github/workflows/pavohorizon-078-android22-diagnostic.yml`
(456 lines). It records the deterministic patch order and the remaining
integration work so implementation does not need another discovery pass.

### 9.1 Existing workflow patch order (preserve this dependency order)

The workflow currently applies these transformations in this order. A change
to an earlier contract requires re-running every downstream patcher/checker
from a clean pinned checkout; do not test by applying only the final patcher.

| Workflow lines | Patcher(s) | Required verification |
|---|---|---|
| 110-111 | `platform-dependency-split.py` | `check_android5_platform_dependencies.py` |
| 115-119 | `gles2-egl-diagnostics.py`; `gles2-native-build.py` | EGL diagnostics, native link and renderer checks |
| 123-124 | `gles2-probe-bootstrap.py` | `check_android5_gles2_probe.py` |
| 137-145 | `gles2-hud-adapter.py`; `gles2-terrain-adapter.py`; `renderer-hud-boundary.py` | terrain animation buffers, HUD atlas/animation, lightmap |
| 148-160 | `renderer-gles2-event-thread.py`; `renderer-frame-contract.py`; `renderer-frame-inputs.py`; `renderer-types-crate.py` | event-thread ownership, Frame contract/family, render-types crate |
| 165-178 | `renderer-backend-api.py`; `renderer-terrain-api.py`; `renderer-unified-backend.py`; `renderer-frame-family-neutral.py` | backend API, terrain API, unified backend, family-neutral contract |
| 182-214 | `renderer-game-dispatch.py`; `renderer-game-lifecycle.py`; `renderer-debug-timing.py`; `renderer-query-api.py`; `renderer-metrics-api.py`; `renderer-capabilities-api.py`; `renderer-feature-api.py`; `renderer-visible-block-entities.py` | each matching dispatch/query/metrics/capability/feature checker |
| 219-244 | `renderer-lod-api.py`; `renderer-unified-lod-backend.py`; `gles2-native-stream-adapter.py`; `gles2-native-lod-queue.py`; `renderer-native-game-backend.py`; `renderer-frustum-api.py`; `renderer-frustum-followup.py`; `renderer-opaque-context.py` | LOD, native stream, native backend, frustum and replacement-context checks |
| 251-258 | `launcher-gles2-ui.py`; `renderer-loading-gles2.py`; `renderer-game-object.py` | Game owner checker and Loading/Launcher lifecycle checks |
| 281-285 | no patcher: final ownership/integration gate | `check_android5_event_thread_ownership.py`, tooling integrity and `check_android5_live_renderer_integration.py` |
| 316-362 | native and Rust regression tests | render types, atlas, HUD, terrain, GLSL ES 1.00, native ABI, limits, LOD recovery |
| 368-374 | Android ARMv7/API22 Rust checks | `cargo check` for client and Android cdylib |

Important: the existing workflow is already capable of running many
compile/static tests. Its diagnostic APK step is explicitly conditional and
labels the artifact as an EGL/GLES2 surface probe, not a playable game. Do not
change its description or call that APK a gameplay build.

### 9.2 Remaining code seams — exact responsibility and acceptance

| Seam | Current code boundary | Required code change | Acceptance condition |
|---|---|---|---|
| Runtime as Game backend | `renderer-game-object.py` and `renderer-game-native-slot.py` keep the desktop WGPU owner separate from Android's native slot. `renderer-gles2-game-backend.py` implements `GameRendererBackend` over the native frame, terrain and LOD contracts; active frame/stream/entity/surface/UI dispatch is installed. | Complete the remaining Frame/material passes and resource/UI lifecycle coverage. Keep unsupported features explicit until their GLES2 implementation is complete. | Source checks prove Android installs one native Runtime and leaves `Game.renderer=None`; desktop retains WGPU. Physical lifecycle/gameplay validation remains open. |
| Loading-to-Game transfer | `renderer-loading-gles2.py` creates and uses GLES2 for Loading HUD; `renderer-loading-game-handoff.py` preflights assets, starts Game, then transfers the same Runtime exactly once into `Game.native_backend`. | Validate the existing single-use event-thread transfer on API-22 hardware; do not create a second EGL context or move Runtime through the WGPU worker. | Source/CI checks prove one owner identity across handoff; target-device suspend/resume and context-loss acceptance remain outstanding. |
| Complete live frame | `gles2-native-build.py::render_terrain_and_hud` is a partial transaction with fail-closed checks. | Replace the partial function with a staged frame transaction: validate all capabilities first; prepare CPU frame resources; clear; render all ordered world passes; draw HUD; present once; report frame result. No early clear before capability validation. | A real captured Game Frame exercises every non-empty pass and returns success only after present; any unsupported field returns an error before touching the current backbuffer. |
| Game state services | Game frame, terrain, LOD, settings, frustum, visible block entities, metrics and control-status diagnostics route through `GameRendererBackend` where migrated. The default CPU frustum now uses the active backend's physical framebuffer aspect, restoring Android entity/block-entity culling. `GameRendererDiagnostics` preserves WGPU values and leaves unavailable GLES2 values null. Shader-pack support is explicit (WGPU true, GLES2 false); unsupported packs reject before WGPU pack work. Screenshots remain unsupported on GLES2. | Finish remaining service capabilities, resource/UI lifecycle and screenshot behavior; keep unsupported operations explicit. The Loading-to-Game Runtime handoff is already integrated. | Source checkers verify active dispatch, CPU frustum, shader-pack preflight and honest unavailable metrics. |
| Frame data bridge | `renderer-frame-inputs.py` and `gles2-native-build.py` currently cover only a subset of full Frame data. | Add explicit native CPU-side representations for all Frame groups in §8.2; validate lengths, finite floats, enum/range values, index counts and ownership before crossing FFI. | ABI contract tests round-trip every field group and reject malformed pointers/counts. |
| Section fade / cave visibility | Frame v1 `chunk_fade` is decoded and passed to opaque/translucent terrain draws; the bounded LOD queue retains cutout columns through fade/release. Entity and block-entity culling now uses the active backend CPU frustum. The upstream cave visibility graph is still absent. | Port the upstream cave graph and worker-safe change propagation; retain the existing section/LOD fade and generation checks. | Golden CPU tests match upstream visibility/fade values; stale generations cannot revive old visibility. |
| Entity and effects path | Native GLES2 now connects vanilla entity and block-entity geometry through Frame field 39, the admitted overlay/material groups, particle overlay 15, item/text/shadow/water-mask/crumbling/End-flash paths, weather, compact clouds, sky/celestial, outline/debug, hand subset, HUD and Frame field58 world border. Shader-pack spans/shadow-only, OIT/HDR, remaining material variants, full particle parity and post effects remain incomplete. | Add remaining dedicated GLES2 effect/material passes with retained buffers, texture/overlay mapping, depth/blend/cull state restoration and per-pass caps. | CPU block-entity/entity-batch unit tests and active-backend source checks; image comparisons against WGPU reference frames and target-device validation remain required. |
| Atlas/lightmap/HUD | Loading and live Game submit HUD batches through the same EGL Runtime; Game backend forwards active sprite-animation updates and the Runtime retains CPU atlas/lightmap sources for context recovery. Full text/scissor/blur and all GUI screen lifecycle parity remain incomplete. | Complete remaining HUD text/animation/scissor/GUI screen coverage; keep GL updates on the owner thread and CPU sources for recovery. | Loading and live Game HUD share one context generation; animation time and incremental glyph/atlas patches survive resize/recovery. |
| Memory / 1 GB target | Streaming and queue contracts exist, but full GPU residency and frame scratch are not yet proven against 1 GB system memory. | Enforce explicit CPU/GPU byte budgets, bounded queue counts, maximum section and atlas sizes, evict-before-allocate, reuse scratch and avoid duplicate full mesh copies. | Stress test records peak RSS/GPU allocation under world travel and repeated context loss; allocation failure preserves old world and recovers without OOM. |
| Shader-pack compatibility | Frame includes pack inputs/spans, but native GLES2 has no equivalent full shader-pack pipeline. | Declare GLES2 pack capability matrix; do not pretend WGPU packs can run unchanged. Provide deterministic user-facing unsupported-pack behavior or a separately specified ES2 pack path. | Each pack feature is either validated on GLES2 or rejected before rendering; no silent shader substitution. |

### 9.3 One-pass edit grouping (implementation batches)

The full implementation is one coordinated migration, but edits must be staged
in dependency order inside the same branch so each batch has a coherent compile
boundary:

**Batch A — ownership and backend completeness**
- Modify `renderer-native-game-backend.py`, `renderer-game-object.py`,
  `renderer-game-dispatch.py`, `renderer-game-lifecycle.py`,
  `renderer-loading-gles2.py`, `renderer-gles2-event-thread.py`.
- Add or extend API types in `renderer-backend-api.py`,
  `renderer-capabilities-api.py`, `renderer-query-api.py`,
  `renderer-metrics-api.py`, `renderer-feature-api.py`,
  `renderer-opaque-context.py`.
- Extend all corresponding checkers; prove desktop WGPU selection is unchanged.

**Batch B — complete frame model and FFI**
- Modify `renderer-frame-contract.py`, `renderer-frame-family-neutral.py`,
  `renderer-frame-inputs.py`, `gles2-native-build.py`,
  `horizon_gles2_bridge.h/.cpp`, and native renderer headers/sources.
- Define versioned ABI structs for camera, fog, sky, terrain visibility,
  entities/materials, weather/effects, HUD and post-processing; use explicit
  counts/strides and generation IDs. Avoid passing Rust-owned Vec internals.
- Add FFI validation tests and shader contract checks.

**Batch C — scene rendering parity**
- Extend `gles2_terrain_renderer.cpp/.h` and add separate native modules for
  sky, entity/effect and screen/post passes; update `CMakeLists.txt`,
  `horizon_gles2_bridge.cpp/.h`, and embedded shader checks.
- Implement pass state setup/restore, ordering, depth, blending, culling,
  texture units, GLES2 precision and maximum texture/vertex limits.
- Keep unsupported features rejected until each pass has parity tests.

**Batch D — streaming, LOD, visibility and recovery**
- Modify `gles2-native-stream-adapter.py`, `gles2-native-lod-queue.py`,
  `renderer-lod-api.py`, `renderer-unified-lod-backend.py`,
  `gles2-native-build.py`, C++ terrain adapter/renderer and EGL owner.
- Preserve mesh ownership, retries, section generations, cave graph,
  per-section fade, LOD transitions, column eviction and context recovery.
- Add deterministic stress and context-loss tests.

**Batch E — Game services, HUD, compatibility and resource limits**
- Modify `renderer-hud-boundary.py`, `gles2-hud-adapter.py`,
  `renderer-visible-block-entities.py`, Game callsite patchers and Android
  dependency/build patchers.
- Migrate all direct WGPU services; implement HUD/atlas/lightmap/font,
  screenshot, metrics and capability policy; cap memory and disable only
  explicitly unsupported optional features with visible diagnostics.
- Keep audio/network/gameplay behavior intact unless Android API 22 itself
  requires a narrowly scoped compatibility shim.

### 9.4 Final acceptance gates before the first playable APK

All conditions are mandatory:

1. Patchers apply cleanly to the exact pinned upstream commit from a fresh
   checkout and are idempotence-tested where designed.
2. All static checker scripts pass, including the live integration gate.
3. Rust unit tests and C++ native tests pass; GLSL ES 1.00 shaders compile.
4. ARMv7 `cargo check` passes for `horizon-client` and
   `horizon-android`; native CMake link uses API 22 and GLES2 only.
5. A complete live Game Frame can render every pass family; no fail-closed
   guard is removed merely to make Loading transition.
6. Context-loss tests recreate all GL resources from CPU-owned state and
   render again without stale handles.
7. A low-memory stress run verifies bounded allocations and no duplicate
   mesh retention.
8. Only then create a separately labelled playable APK and test it on the
   target Philips QM152E. A diagnostic probe APK is not accepted as proof.

The requested single-pass delivery means these batches are completed in order
on the same branch before handing off the result. It does not mean skipping
intermediate verification or claiming device compatibility without a device
run.


## 10. Resolved source-to-source replacement specification

This is the implementation specification, not another discovery checklist.
Every row names the existing source boundary, the exact replacement surface,
the required data flow, and its prerequisite. The upstream revision is fixed
to `horizon-rust/horizon@68a2c4dd1b9a9e511ad3758a79ab772b6f9e5b29`.
Do not substitute a newer upstream revision without regenerating all anchors.

### 10.1 Ownership and dispatch — exact replacements

| Existing source | Replace / extend | Concrete target behavior | Must run after |
|---|---|---|---|
| `crates/horizon-client/src/game.rs::Game.renderer` | Existing concrete `Option<Renderer>` owner | Control-status diagnostics, LOD stats, shader-pack/native-shader operations and display/frame/lifecycle calls now dispatch through `GameRendererBackend`; GLES2 rejects unsupported packs before WGPU work. The Android single-window `Split` adapter isolates the desktop WGPU compositor while preserving the shared HUD. The remaining change is target-specific ownership: desktop retains concrete `Renderer`; Android stores `Box<dyn GameRendererBackend>` and recreates through the backend. Then transfer the single event-thread Runtime from Loading. Do not add a second renderer field or remove the Loading guard before the full Frame graph is ready. | backend API, frame family, native backend composition, Android split adapter, full Game consumer inventory |
| `game.rs::build_renderer` / `loading_renderer` | Existing construction sites currently construct concrete WGPU `Renderer` | Split construction by `GraphicsApi`: desktop path remains exactly the current WGPU constructor; Android GLES2 path constructs `Runtime` on the window event thread after EGL is current. Build the atlas/pack CPU assets before selecting the GPU owner. | Runtime constructor and CPU asset conversion |
| `game.rs::Loading` renderer and transition to `Game` | `renderer-loading-gles2.py` loading owner and transition block | Store the GLES2 Runtime in a single-use handoff slot. At transition, move—not recreate—the owner into Game. Keep WGPU fallback handoff only for non-Android. Reject duplicate transfer and mismatched `WindowGeneration`. | Game backend trait + Runtime owner |
| `game.rs::ApplicationHandler for Game` | Existing normal frame call, five loading-frame calls, lifecycle calls, direct renderer services | Route live Game frame only through `render_game_frame`; route lifecycle, metrics, queries, screenshots, section/LOD streaming and capabilities through trait methods. Keep Loading-only rendering on its own HUD operation. | trait method inventory and all API adapters |
| `crates/horizon-client/src/android/launcher.rs::Launcher.renderer` | Existing WGPU-specific Launcher field and `open/resumed/suspended/exiting` calls | Keep launcher UI on its GLES2 loading/HUD Runtime path, with explicit ownership and no GL work on worker threads. Release/abandon before EGL destruction. | Runtime lifecycle |
| `renderer-gles2-event-thread.py` / `renderer-native-game-backend.py` | Existing thread marker and WGPU stream adapters | Add Runtime implementation for all native traits. All GL calls assert owner thread and active generation. Worker jobs return CPU-owned meshes only; workers never retain a Runtime or GL handle. | backend API, terrain API, LOD API |

### 10.2 Backend trait — complete method inventory

The Game backend trait is not complete until it exposes every Game-facing
renderer operation below. Use these method families; do not expose WGPU types
in the shared trait.

| Method family | Required methods / values | GLES2 implementation |
|---|---|---|
| Frame | `render_game_frame(frame, hud, atlas, framebuffer_size) -> Result<FrameOutcome, RenderBackendError>` | Full validation and ordered pass graph, draw HUD, present exactly once; no `bool` that conflates skipped and presented frames. |
| Surface | `window_generation`, `resize`, `suspend_surface`, `recreate_surface`, `release_surface` | Forward to Runtime/EGL owner; generation increments on window replacement; context generation increments on EGL context recreation. |
| Terrain streaming | `upload_section(generation,key,mesh,eye_in_section)`, `evict_columns`, `clear_sections(layout)`, `update_occlusion(camera,distance)` | Copy/convert validated CPU mesh data to native retained buffers. Remote range changes and `ForgetLevelChunk` enqueue fallible backend evictions; failed removals remain queued and retry before new streamed uploads. No stale-generation upload is accepted. |
| LOD | `section_lod_revision`, `lod_detail_columns`, `queue_lods`, `upload_lods(budget)`, `clear_lods`, `lod_distance_capped` | Retain failed work and retry; nearest-first; respect upload time/byte budget; detail revision rejects stale async jobs. |
| HUD/assets | `configure_hud`, `update_hud`, `upload_atlas_patches`, `update_lightmap`, `update_animated_layers` | CPU asset source survives EGL loss; GPU upload occurs on owner thread; commit animation/patch state only after successful upload. |
| Queries/capabilities | `capabilities`, `supports_feature`, `query_section`, `query_visibility` | Return real GLES2 limits and explicit unsupported feature results; never claim WGPU/shader-pack support by default. |
| Diagnostics | `metrics`, `last_error`, `request_screenshot` | Real timings/counters and readback only when implemented; unsupported screenshot mode returns typed error, not an empty success. |
| Lifetime | `abandon_context`, `recover_context`, `shutdown` | Abandon GL names without deleting in a lost context; release normally while context current; destroy EGL last. |

Use a typed frame outcome:
`Presented { context_generation, frame_index }` or
`Skipped { reason }`. A failed frame is `Err`; it must not be reported as
presented. Preserve existing WGPU behavior behind the same trait.

### 10.3 Full Frame conversion — field-to-native ownership map

The upstream `gfx::Frame<'_>` is borrowed CPU data. The bridge must copy only
what must outlive the Rust call and must never retain Rust slice pointers.
Introduce a versioned, C-compatible frame descriptor with fixed-width scalar
fields, explicit pointer/count pairs, and a context generation. The descriptor
is valid only for the duration of one synchronous native call.

| Upstream `Frame` fields | Native replacement component | Conversion / validation |
|---|---|---|
| `camera,yaw,pitch,fov_degrees,eye,eye_rotation,first_person,bob,spin,hand_fov_degrees` | `Gles2CameraState` + camera matrices | Convert f64 world positions to camera-relative f32 only after origin subtraction; reject non-finite values; preserve separate world and hand projection. |
| `sky,title,sky_blocked,skybox,end_sky,end_sky_sprite,dark_disc,celestial,stars` | `Gles2SkyPass` | Explicit sky mode enum; panorama faces and End sprite UVs; star and celestial buffers; apply blocked/dimension clear rules before terrain. |
| `distance,detail_distance,distant_terrain,depth_far,underwater,water_plane,water_fog,environment_fog,fog` | `Gles2FogState` + fluid pass state | Convert each optional fog source with the same precedence as upstream; validate start/end and far plane; water plane remains optional and dimension-aware. |
| `cave_culling,chunk_fade` + uploaded `SectionMesh.visibility` | `Gles2VisibilityState` stored per section | Keep current fail-closed checks until the graph and section timestamps are ported; then pass per-section mask and upload timestamp to C++/shader. |
| `outline,outline_after_terrain,outline_high_contrast,debug_lines,debug_lines_on_top,debug_crosshair,border` | `Gles2OverlayPass` | Preserve world/camera-relative coordinate convention, width, depth-test mode, ordering and border rebuild revision. |
| `entities,glowing,entity_spans,weather,dynamic_lights,colored_lights,clouds,lightning,additive,see_through,shadow_only,hand` | `Gles2EntityPass`, `Gles2WeatherPass`, `Gles2CloudPass`, `Gles2LightningPass`, `Gles2HandPass` | Use explicit vertex layouts and counts; preserve material runs and ordering; do not flatten semantically different buffers into one blend mode. Frame field 46 emissive metadata is a separate bounded terrain overlay path. |
| `glint_alpha,glint_ticks,nether_lighting` | Entity/terrain material uniforms | Match upstream time modulo/phase and item/armour glint textures; restore texture-unit and blend state after each pass. |
| `hud,screen,menu_blur,menu_blur_cache,post_effects,end_portal_sprites,crumbling_sprite` | `Gles2HudPass`, `Gles2ScreenPass`, `Gles2PostPass` | Screen quads and portal/crumbling UVs remain distinct from HUD; unsupported post chains are rejected before clear/present. |
| `pack` | `Gles2PackCapabilities` and pack-input descriptor | Never reinterpret WGPU pipeline objects as GLES2 programs. Accept only an explicitly implemented ES2 pack subset; reject all other active pack requirements before beginning the frame. |
| `game_time,shader_game_time,ticks,weather_time,darkness,night_vision,block_flicker,boss_darken` | `Gles2FrameClock` + lightmap inputs | Keep integer ticks and fractional clocks separate; calculate lightmap with upstream equations; use frame ticks for HUD/entity animation. |
| `end_portal_sprites,crumbling_sprite` | Portal/crumbling material inputs | Preserve exact UV rectangles and repeat semantics; do not infer from atlas defaults. |

### 10.4 Native ABI replacement — concrete descriptor contract

Replace the current scalar-only terrain draw entry point
`pavo_gles2_draw_sections(handle,mvp,camera,fog,...)` as the sole Game frame
entry with a versioned frame entry point. Existing specialized upload APIs can
remain for incremental streaming, but the live frame is submitted atomically.

C header contract (fixed-width types; all pointers borrowed for this call):

```c
typedef struct PavoGles2Slice {
    const void* data;
    uint32_t count;
    uint32_t stride;
} PavoGles2Slice;

typedef struct PavoGles2FrameV1 {
    uint32_t struct_size;
    uint32_t abi_version;       /* 1 */
    uint64_t window_generation;
    uint64_t context_generation;
    uint64_t frame_index;
    uint32_t flags;
    uint32_t sky_mode;
    float camera[3];
    float yaw_pitch_fov[3];
    float eye[3];
    float eye_rotation[2];
    float depth_far;
    float fog_color[4];
    float fog_range[2];
    float water_fog[3];
    float distance;
    float detail_distance;
    float chunk_fade_seconds;
    float glint_alpha;
    float glint_ticks;
    float game_time;
    float shader_game_time;
    uint64_t ticks;
    PavoGles2Slice terrain_solid;
    PavoGles2Slice terrain_cutout;
    PavoGles2Slice terrain_translucent;
    PavoGles2Slice entities;
    PavoGles2Slice glowing;
    PavoGles2Slice additive;
    PavoGles2Slice see_through;
    PavoGles2Slice shadow_only;
    PavoGles2Slice hand;
    PavoGles2Slice weather;
    PavoGles2Slice lightning;
    PavoGles2Slice clouds;
    PavoGles2Slice debug_lines;
    PavoGles2Slice debug_lines_on_top;
    PavoGles2Slice debug_crosshair;
    PavoGles2Slice outline;
    PavoGles2Slice entity_spans;
    PavoGles2Slice dynamic_lights;
    PavoGles2Slice colored_lights;
    PavoGles2Slice emissive_layers;
    PavoGles2Slice screen_quads;
} PavoGles2FrameV1;

int pavo_gles2_render_frame(
    PavoGles2Handle* handle,
    const PavoGles2FrameV1* frame,
    const PavoGles2HudFrame* hud,
    PavoGles2FrameResult* result);
```

The descriptor above is the top-level envelope, not permission to treat all
slice elements as the same vertex type. Each slice has a documented exact
stride/type in the ABI header; the bridge rejects wrong stride, overflow,
misalignment, null with nonzero count, count above configured cap, stale
generation, unknown flags and non-finite scalar values. Optional/complex data
(sky panorama faces, pack inputs, border transforms, post-chain graph and
sprite animation patches) use separately versioned typed descriptors referenced
by the frame envelope; no Rust enum, `Vec`, `Option`, trait object, bool layout
or Rust pointer ownership crosses the ABI.

The native call is transactional:
1. Validate the complete descriptor and capabilities without clearing.
2. Stage/copy transient CPU data into bounded reusable scratch.
3. Ensure EGL context and matching generations.
4. Begin frame and clear using the resolved sky/fog policy.
5. Execute pass graph in upstream order.
6. Draw HUD and overlays.
7. Present once; set `Presented` only after successful EGL swap.
8. On any error, invalidate the frame-ready token and preserve retryable CPU
   source; never present a partial frame.

### 10.5 Pass graph — exact order and state ownership

The native renderer must implement these ordered passes, not one generic
terrain/entity draw. Each pass owns and restores every GL state it changes
(program, active texture/bindings, array buffers, blend equation/function,
depth test/function/mask, cull, scissor, polygon offset, colour mask, viewport).

1. Frame validation, context/generation and resource readiness.
2. Clear / dimension background / title panorama / End sky.
3. Sky dome, dark disc, stars, celestial.
4. Opaque solid terrain and cutout terrain; preserve section visibility and
   front-to-back policy.
5. Late sky where upstream's dimension/material ordering requires it.
6. Translucent terrain back-to-front, then water/fluid plane and water fog.
7. Block entities and world entities, split by upstream material groups.
8. Lightning, weather, clouds, particles and additive geometry in their
   specified relative order.
9. World border, outlines, glowing silhouettes and debug lines.
10. First-person hand/held item with its own FOV and depth clear.
11. Screen effects, portal/crumbling overlays and supported post effects.
12. HUD, text and GUI overlays.
13. Single EGL swap.

Do not merge steps just because they share a shader or vertex structure.
`gfx/entity_batch.rs` establishes ten material groups (ordinary, polygon-offset
text, breaking, translucent breaking, water mask, energy swirl, shadow,
translucent particles, translucent items, OIT entities). The native renderer
must preserve that material classification and order; it must not route every
entity through the existing single `draw_entity_batch` blend path.

### 10.6 Cave culling and chunk fade — exact end-to-end replacements

**Cave graph.** Upstream `Renderer::upload` calls
`occlusion.set(key, mesh.visibility)`; `start_occlusion(camera,distance)`
updates the asynchronous worker; `Occlusion::update` collects finished
searches, propagates edits and invalidates a graph whose origin cannot see the
new camera. Port the following data and transitions:
- section visibility is a u64 face-connectivity mask, keyed by section key;
- column clear/unload updates every section to `ALL_VISIBLE` and invalidates
  old graph membership;
- camera section/radius changes start a worker search without blocking the
  render thread;
- changed and changed-late section keys propagate into an in-flight graph;
- no usable graph means frustum-only rendering, never hide all sections;
- a worker result from an old world/layout generation is discarded.
Native replacements: `CachedSection.visibility_mask`,
`Runtime::update_occlusion`, `Runtime::upload_section`,
`Runtime::evict_columns`, a CPU `OcclusionGraph` module, and a per-section
visibility uniform/branch in both terrain shaders. Keep the fail-closed guard
until parity tests cover open-face connectivity, edits during worker search,
camera relocation, column unload and dimension change.

**Chunk fade.** Upstream `Renderer::upload` inserts first-upload time in
`section_uploaded` only for a new section without an existing LOD fade.
At draw, `fade_millis(frame.chunk_fade)` and
`chunk_visibility(now - uploaded_at, fade_ms)` produce the per-section
visibility multiplier; replacement/remesh must preserve the original timestamp.
Native replacements: `CachedSection.uploaded_at`,
`Runtime::upload_section` preserving it for resident keys,
`Runtime::clear_sections/evict_columns` removing it, frame duration in the
ABI, and a shader uniform that multiplies section alpha/visibility without
changing LOD fade. Test zero duration, first upload, remesh, eviction/reload,
world-generation reset and elapsed time beyond duration. Keep the guard until
Rust/C++/shader values agree with upstream golden cases.

### 10.7 Memory and 32-bit constraints — replacement policy

For ARMv7/1 GB, every persistent allocation has an owner and a hard cap:
- terrain recovery CPU copy: retain the existing 32 MiB cap; count Vec capacity,
  not len; evict oldest/farthest recoverable sections before accepting new data;
- texture/atlas recovery CPU copy: retain the existing 32 MiB cap; atlas
  dimensions must be clamped before allocation and checked with overflow-safe
  multiplication;
- per-frame entity/weather/debug scratch: reuse capacity, cap vertex counts,
  reject over-cap frames before clear;
- GPU VBOs: grow geometrically only up to per-buffer and total configured caps;
  on allocation failure, keep prior valid buffers and return typed failure;
- upload queue: nearest-first, bounded bytes and a 2 ms default per-frame slice;
  preserve failed/unaccepted meshes for retry without duplicate ownership;
- all `size_t` to GLsizei/int conversions use checked conversion; no truncation;
- no allocation uses a product of untrusted width/height/count without
  checked multiplication.
Acceptance requires an instrumented stress test for exploration, dimension
switch, repeated atlas animation, repeated EGL context loss and maximum legal
frame input. Record peak CPU recovery bytes, GPU buffer bytes, queue bytes and
largest single allocation.

### 10.8 Shader and feature capability matrix

| Feature family | GLES2 path | Rule until validated |
|---|---|---|
| Terrain solid/cutout/translucent | Existing ES 1.00 terrain shaders; extend for section visibility/fade | Keep current shader checks; add parity scenes for atlas animation, fog, lighting and blend order. |
| Sky/panorama/End/celestial | New dedicated ES 1.00 shaders and retained textures | Reject active modes until all required textures and geometry are resident. |
| Entity material groups/glint | Extend native entity renderer and split shader variants | Reject unknown overlays, HDR tiers, OIT and pack spans; never drop them. |
| Water/fluid | Dedicated fluid draw state and water plane/fog inputs | Reject frame requiring water until both depth and blend order match. |
| Weather/cloud/lightning/particles | Vanilla rain/snow, compact clouds and bounded vanilla lightning now have separate Frame v1 GLES2 consumers; generic particles and native shader-pack weather remain unsupported. | Accept the implemented vanilla rain/snow, clouds and classic SDR lightning paths; reject OIT/HDR settings, colored dynamic-light weather and generic particles before frame clear. |
| Hand/held item | Dedicated hand projection/depth pass | Reject non-empty hand until its own FOV and ordering are implemented. |
| Outline/debug/border | Dedicated line/outline/border buffers | Reject non-empty geometry until depth and high-contrast semantics are implemented. |
| Screen/post/menu blur | Dedicated screen quad path; only explicitly supported effects | Reject any unsupported chain/cache request before clear. |
| Shader packs | Only a separately declared ES2 subset | WGPU pack pipelines are never assumed compatible. |

### 10.9 Verifier suite — exact new checks to add

The existing `check_android5_live_renderer_integration.py` remains the final
fail-closed gate; extend it rather than replacing it with a weaker marker scan.
Add the following independent checks and run them before ARMv7 compilation:

| New checker | Exact files/contracts it verifies | Required negative test |
|---|---|---|
| `check_android5_game_backend_complete.py` | Game trait method inventory; WGPU and Runtime impls; no Android Game WGPU concrete access; Loading-to-Game single-owner handoff | Remove one trait impl or insert direct `Renderer::` Game call; checker fails. |
| `check_android5_frame_abi.py` | Rust `repr(C)` and C header field order/types; ABI version/size; slice stride/count; no Rust-owned type crossing | Wrong stride, null+count, overflow, stale generation and non-finite field each fail. |
| `check_android5_frame_pass_graph.py` | Pass enum/order and one call per non-empty Frame family; validation before clear; one present | Delete a pass or present twice; checker fails. |
| `check_android5_cave_visibility.py` | `SectionMesh.visibility` upload, worker graph, edit propagation, generation invalidation and shader mask | Stale worker result and missing face connection are rejected. |
| `check_android5_chunk_fade.py` | first upload timestamp, remesh preservation, eviction reset, Frame duration ABI and shader multiplier | Remesh resets timestamp or old generation reuses it; test fails. |
| `check_android5_entity_materials.py` | Ten upstream entity material classes, per-class draw state/order, glint textures, overlays and OIT rejection | Unknown overlay or tier is silently routed to ordinary material; test fails. |
| `check_android5_egl_single_owner.py` | Runtime identity through Loading/Game, owner thread, window/context generations, abandon/drop ordering | Second EGL owner or GL call from worker thread; test fails. |
| `check_android5_memory_budget.py` | CPU/GPU caps, 32-bit checked conversions, queue and scratch reuse | Overflow, over-cap upload or duplicate retry ownership; test fails. |
| `check_android5_feature_capabilities.py` | Frame feature-to-capability mapping and reject-before-clear behavior | Unsupported post effect/entity overlay is silently skipped; test fails. |

Each checker must have positive fixtures and at least one mutation/negative
fixture. A source-marker checker alone is insufficient for ABI layout, numeric
visibility/fade behavior, rendering order or memory accounting; those require
Rust/C++ unit tests and reference-value comparisons.

### 10.10 Dependency DAG and clean-checkout integration order

```text
Pinned upstream + platform API22 split
  -> EGL owner + native bridge lifetime
  -> Runtime owner/thread/generation contract
  -> render-api + frame family + backend capabilities
  -> GameRendererBackend complete method surface
  -> WGPU adapter (desktop regression baseline)
  -> Runtime adapter (Android)
  -> Loading -> Game single-owner handoff
  -> Frame ABI + CPU conversion + descriptor validation
  -> terrain/atlas/lightmap/HUD resource transaction
  -> section/LOD streaming + bounded retries
  -> cave visibility + section fade
  -> sky + terrain/fluid + entity materials
  -> weather/cloud/lightning/particles + hand + outlines
  -> screen/post + HUD + single present
  -> complete feature capability matrix
  -> all static checkers + Rust/C++/shader tests
  -> ARMv7/API22 cargo check + native link
  -> playable APK packaging and target-device validation
```

No downstream patcher may run against a partially patched source tree after
an upstream anchor changes. The integration test must always start from a
fresh checkout of the pinned commit, apply patchers in workflow order, then run
the complete checker/test set. Desktop regression tests must verify that
non-Android `rendering_api(settings)`, WGPU construction, shader packs,
screenshots and surface lifecycle remain unchanged.

### 10.11 Completion state

The original audit and this specification now resolve the design choices,
source boundaries, ABI envelope, per-frame field ownership, pass order,
visibility/fade algorithms, memory policy, feature policy, dependency DAG and
required verifier suite. They do **not** claim that the replacement patchers
have been implemented, compiled or passed. The remaining work after this
document is implementation against these fixed contracts, followed by the
specified clean-checkout tests. Do not describe the migration as complete or
the APK as playable until those tests and the target-device run succeed.


## 11. Re-audit of the actual patcher chain and current source state (2026-12-12)

This section records a second pass against the current branch head and the exact
workflow order. It distinguishes an existing implementation, an adapter/API
prototype, a static guard, and an unimplemented gameplay path. A patcher being
present in the workflow is not evidence that it connects the native renderer
to the live Game.

### 11.1 Confirmed integration chain

The current workflow applies these relevant stages in order:

1. platform dependency split and native EGL/GLES2 build integration;
2. CPU Frame extraction and frame-input extraction;
3. backend-neutral frame/lifecycle API, terrain API, unified backend and frame-family API;
4. Game frame dispatch and lifecycle call-site rewrites;
5. metrics, capabilities, feature queries, block-entity visibility and LOD APIs;
6. native terrain/LOD adapters and native composite backend contracts;
7. frustum and opaque replacement-context contracts;
8. launcher GLES2 UI, Loading GLES2 HUD/lifecycle, Game object wrapper;
9. static live-renderer integration gate;
10. native/shader checks and (only on an explicit manual validation dispatch) ARMv7 cargo checks and optional diagnostic APK packaging.

The workflow's final integration gate is
`tools/check_android5_live_renderer_integration.py`. It deliberately exits
with status 2 while any live-frame or Loading-to-Game blocker remains. The
workflow does not currently demonstrate a playable renderer. The APK path is
explicitly labelled a diagnostic EGL/GLES2 surface probe.

### 11.2 Patcher-by-patcher findings

| Patcher / group | What the source actually changes | What it does not implement |
|---|---|---|
| `platform-dependency-split.py` | Separates target-specific GPU dependencies. | Does not supply a GLES2 Game renderer. |
| `gles2-native-build.py` | Copies C++ EGL/terrain/HUD sources, links the native library, generates Rust Runtime and CPU-side helpers, including a partial Frame transaction. | Does not translate the complete Horizon Frame into a native frame ABI or draw every pass. |
| `gles2-hud-adapter.py`, `gles2-terrain-adapter.py` | Extract CPU-side HUD and terrain data for native upload. | Do not create the complete world render graph. |
| `renderer-frame-contract.py`, `renderer-frame-inputs.py` | Move CPU frame types and several input types out of WGPU implementation modules. | Do not prove that every Frame input is consumed by GLES2. |
| `renderer-backend-api.py`, `renderer-terrain-api.py`, `renderer-lod-api.py`, `renderer-unified-backend.py`, `renderer-unified-lod-backend.py`, `renderer-frame-family-neutral.py` | Add neutral contracts and WGPU-side adapters for frame, lifecycle, terrain and LOD responsibilities. | Do not provide a complete Runtime implementation of the composed Game backend. |
| `renderer-game-dispatch.py`, `renderer-game-lifecycle.py`, `renderer-game-android-split.py` | Rewrite selected Game/Launcher calls through neutral trait methods and select an Android single-window Split adapter. Later active-frame/stream/entity patchers install Android native-slot dispatch while preserving the desktop WGPU sidecar. | Some WGPU-only services remain explicit capabilities; the Loading-to-Game Runtime handoff is installed by a later patcher and is not a blanket fail-closed guard. |
| `renderer-native-game-backend.py`, `renderer-gles2-game-backend.py` | Compose native terrain/LOD/frame contracts, add WGPU adapters and install `Gles2GameBackend` over the event-thread Runtime. | The backend contract is integrated, but full Frame/material parity and device acceptance remain incomplete. |
| `renderer-opaque-context.py` | Makes WGPU replacement context opaque and backend-tagged. | Its payload is `Box<dyn Any + Send>`; it is not a legal transport for the deliberately `!Send + !Sync` EGL Runtime. Runtime must not cross this worker replacement context. |
| `renderer-loading-gles2.py`, `renderer-loading-game-handoff.py` | The first patcher adds Loading HUD/surface lifecycle; the later handoff patcher preflights world assets, starts Game and transfers the same Runtime exactly once. | The older fail-closed guard is superseded; unsupported Frame fields/material families still reject before clear. |
| `renderer-game-active-frame.py`, `renderer-game-active-entities.py` | Route live Frame submission, CPU frustum culling, vanilla/mod block-entity extraction, animation ticks and campfire particles through the active backend. | Full material/particle parity and target-device performance remain open. |
| `renderer-game-object.py` | Adds an object-safe Game backend owner abstraction. | Object safety and a boxed WGPU owner are not proof that Runtime implements the complete contract or that all WGPU-only Game services are migrated. |

### 11.3 Current blockers (2026-12-23)

The following remain open; the Loading-to-Game Runtime transfer itself is no
longer a blocker:

- **Frame/pass parity:** Frame v1 ABI and a staged Runtime consumer exist, but
  not every Frame field/material family has a GLES2 pass. Non-empty shader-pack
  `EntitySpan`, OIT/HDR, unsupported hand/entity materials, optional water
  reflection, menu blur and unsupported post effects still reject before
  framebuffer clear. `shadow_only` is inert for vanilla when no native pack
  shadow pass is active; active shader-pack inputs remain fail-closed.
- **Visual coverage:** vanilla block-entity geometry, admitted entity overlays,
  particle overlay 15 and selected special passes are connected, but end-to-end
  WGPU reference-image parity for all entity, block-entity, particle and hand
  families has not been demonstrated.
- **Resource/UI lifecycle:** full HUD text, scissor, inventory/screens, chat,
  tooltips and resource-pack replacement/context-recovery coverage remain open.
- **Performance and memory:** bounded queues/caches and active CPU frustum culling
  exist, but total peak RSS/GPU residency and a sustained 60 FPS have not been
  measured on the Philips QM152E/Mali-450 or a representative API-22 device.
- **Release acceptance:** no diagnostic/gameplay APK installation or physical
  device playthrough has been completed in this validation checkpoint.

### 11.3a Historical blocker snapshot (2026-12-13; superseded)

**A. No live Android Runtime-to-Game ownership transfer.**
The Android Loading state can own `gles2_egl::Runtime` and draw its HUD.
The current `Loading::finish` guard rejects the native path before consuming
Loading state or handing a renderer to Game. There is no completed, tested
same-event-thread transfer of that Runtime into a Game owner.

**B. No complete Runtime implementation of the Game backend.**
The native composite contract exists, and the WGPU renderer has adapters for
some of its streaming traits. There is no verified implementation for
`gles2_egl::Runtime` that covers the complete borrowed Frame, lifecycle,
streaming, queries, capabilities, screenshots, HUD, resources and shutdown
surface. The Game dispatch still depends on WGPU-only helpers and fields.

**C. No complete Frame ABI.**
The live native section draw bridge remains a narrow parameter API
(`mvp`, camera position, fog colour/range, maximum distance and solid/
translucent flags). It is not a versioned descriptor carrying the complete
Frame. Section meshes, atlas/lightmap data and HUD data cross separate
interfaces. The proposed `PavoGles2FrameV1` envelope in §10 is a design
target, not an existing complete ABI. Before implementation, each variable
length family needs a defined element layout, stride, alignment, count,
ownership, lifetime, generation, null/empty semantics and checked byte-size
rule. The descriptor must not contain Rust references, `Vec`, `String`,
trait objects, or pointer-sized assumptions that differ on ARMv7.

**D. The pass graph is not implemented.**
Current native code provides terrain-section and HUD drawing primitives.
There is no complete sequence for sky/dimension, terrain material phases,
water, entities and block entities, clouds/lightning, generic particles,
first-person hand, screen/post effects and menu blur with one authoritative
present. Vanilla rain/snow fields 42/43 and outline/debug fields 29–34 now have
individual connected GLES2 passes, but these partial passes do not complete the
Game frame graph. Other unsupported inputs remain rejected before clear; that
is correct safety behavior, not gameplay parity.

**E. Streaming policy is not connected to Runtime.**
The native section/LOD adapters and bounded native queue are staged, but Game
still owns the WGPU streaming policy and its WGPU metadata assumptions. The
Game adapter must preserve pending replacement, loaded-chunk filtering,
nearest-first ordering, frame byte/time limits, `Streaming::free` ownership,
column eviction, dimension layout, complete-column coverage, detail revision,
cutout semantics and the existing 2 ms LOD upload slice. Runtime currently
reports cutout-column support as false. No native Game scheduling parity has
been demonstrated.

**F. Visibility and section fade remain separate blockers.**
Directional visible-face ranges are not Horizon cave-occlusion graph parity.
LOD tile fade is not per-section `Frame::chunk_fade`. The current native
transaction rejects `cave_culling` and active `chunk_fade`; the bridge lacks
the complete visibility graph edits/worker results and per-section upload
timestamp/transition data. Keep both rejections.

**G. Game services still tied to WGPU.**
The call-site inventory identifies direct and aliased reads for renderer
configuration, device, HUD, screenshot, adapter info, GPU timings, wait
timing, drawn section counts, menu blur, occlusion and resource replacement.
A method-dispatch trait alone does not remove these dependencies. Each must
be moved behind a neutral snapshot/capability/resource contract or remain in
an explicitly non-Android branch. No fake GPU timing or WGPU device may be
introduced.

**H. Shader/material parity is incomplete.**
Terrain ES 1.00 shaders, entity/HUD primitives, shared-atlas entity sampling,
vanilla sky background/dark-disc, outline/debug triangles and rain/snow passes
exist with static source-contract checks. Entity HDR framebuffer alpha marking/resolve, all ten entity material
groups, overlay-specific glint/armour glint, OIT semantics, pack entity spans,
fluids, sky variants, particles, hand, outlines and post effects are not
complete as an end-to-end GLES2 pass set. Unsupported overlays/features must
remain explicit capability failures.

**I. Memory target is not device-validated.**
The code has bounded queue/cache policies and checked arithmetic in selected
paths. Those bounds do not yet establish a total peak memory budget for
decoded resources, CPU conversion scratch, retained recovery meshes, GPU
buffers, HUD atlases, textures, shader/program objects, Java/native overhead
and Android process memory. The 1 GiB physical RAM / low application heap
target needs measured peak values on the Philips QM152E or a representative
Mali-450/API-22 device. No such measurement is recorded.

### 11.4 Missing acceptance artifacts for a genuinely complete audit-to-implementation handoff

The nine §10.9 checker names are a required future suite, not all existing
files. The repository currently has useful checkers for API shape, frame
extraction, backend ownership, shader compilation, EGL lifetime, terrain and
LOD queue contracts. It does not yet have the complete independent suite
specified in §10.9 for: full Game backend completeness, Frame ABI layout,
full pass-graph coverage, cave visibility parity, per-section chunk fade,
entity material parity, single-owner handoff, aggregate memory budget and
feature-capability rejection. Existing marker checks must not be counted as
numeric ABI/layout or render-reference tests.

Before the implementation can be integrated in one clean run, the handoff
must contain:

- a source-level call-site ledger for every WGPU field/method/helper read from
  Game, Loading, Android Launcher and replacement/worker code, with its
  chosen neutral API or explicit non-Android cfg;
- exact Rust and C++ declarations for every Frame slice and resource descriptor,
  with ABI version, fixed-width integer types, alignment/stride assertions and
  ARMv7 tests;
- an explicit ordered pass graph whose inputs map to the pinned upstream
  Frame fields and whose failure path rejects before clear/present;
- concrete Runtime implementations for every required trait method, not just
  trait declarations or WGPU adapters;
- deterministic patchers with pristine/already-patched/ambiguous-source
  behavior, and clean-checkout idempotence tests;
- positive and negative fixtures for every checker, plus numeric/reference
  tests for ABI, fade, visibility, material blending and memory accounting;
- a measured aggregate memory budget and a target-device validation plan.

### 11.5 Correct completion statement

The source audit and replacement specification now identify the current
patcher behavior, concrete integration blockers, missing ABI/pass/streaming
contracts and the acceptance evidence still required. The implementation is
not complete, and this branch must remain fail-closed. Do not enable Android
world-renderer selection, remove the Loading handoff guard, or label a
diagnostic APK as playable until every §11.3 blocker is resolved and the
§11.4 evidence passes on a clean checkout of the pinned upstream revision.


## 12. Field-level replacement ledger against the pinned upstream Frame

Source of truth: `horizon-rust/horizon` revision
`68a2c4dd1b9a9e511ad3758a79ab772b6f9e5b29`, file
`crates/horizon-client-render/src/gfx.rs`, the complete `pub struct Frame<'a>`
definition. This ledger names the original field, its required GLES2 consumer,
and the acceptance condition. “Target” names are implementation destinations
to be created/extended; they are not claims that the consumer exists today.

### 12.1 Camera, projection and dimension

| Original Frame field | Required replacement consumer | Acceptance condition |
|---|---|---|
| `camera`, `yaw`, `pitch`, `fov_degrees` | Rust frame conversion + GLES2 frame globals | Camera-relative view/projection matches upstream for perspective and camera movement; finite/range checks. |
| `eye`, `eye_rotation`, `first_person` | Camera/hand pass input | Eye position and rotation differ correctly in third-person; first-person-only passes are gated identically. |
| `bob`, `spin` | Matrix builder in GLES2 frame encoder | World projection receives bob and spin; hand projection excludes world-only spin as upstream does. |
| `sky`, `nether_lighting` | Sky/environment uniform encoder | Dimension lighting and sky selection match the original dimension state. |
| `title` | Panorama/title pass selector | Title draws panorama plus HUD, not ordinary world sky/terrain. |

### 12.2 Terrain distance, fog, sky and visibility

| Original Frame field | Required replacement consumer | Acceptance condition |
|---|---|---|
| `shadow_scene_revision`, `shadow_cache` | Shader-pack shadow capability/cache key | Revision invalidates cached shadow data; unsupported shadow cache must be explicitly rejected. |
| `distance`, `detail_distance`, `distant_terrain`, `depth_far` | Frustum/fog and LOD selection | Same full-detail radius, far-tile range and depth plane; no integer overflow. |
| `underwater`, `water_plane`, `water_fog` | Fluid/fog state + optional mirror pass | Underwater fog and water-plane consumers agree; mirror is capability-gated, never silently omitted. |
| `cave_culling` | CPU occlusion graph + section visibility ranges | Must reproduce graph traversal, invalidation, camera updates and conservative fallback; keep rejected until then. |
| `sky_blocked`, `skybox`, `end_sky`, `end_sky_sprite`, `dark_disc` | Sky clear + skybox/End/dark-disc passes | Correct clear colour and pass suppression for Nether, End, fluids and blocked-sky effects. |
| `environment_fog`, `fog` | Fog uniform encoder and terrain/entity fragment variants | Exact start/end, mode, colour and alpha; all affected materials consume same frame fog. |

### 12.3 Selection, debug and HUD

| Original Frame field | Required replacement consumer | Acceptance condition |
|---|---|---|
| `outline`, `outline_after_terrain`, `outline_high_contrast` | Block selection line pass | Correct camera-relative vertices, width, depth and ordering; high-contrast underlay. |
| `debug_lines`, `debug_lines_on_top`, `debug_crosshair` | Three distinct line/axis passes | Depth-tested and always-on-top sets remain separate; crosshair projection excludes bob/fog as specified upstream. |
| `hud` | Existing GLES2 HUD atlas/page renderer | Glyph, skin, map and atlas patches upload even when a world frame is skipped; UI order and clipping match. |
| `glint_alpha`, `glint_ticks` | Entity/item glint uniforms | Accessibility strength and animation phase match; do not derive them from the most recently drawn HUD. |

### 12.4 Entities, weather and dynamic lighting

| Original Frame field | Required replacement consumer | Acceptance condition |
|---|---|---|
| `entities` | Entity material batch renderer | Preserve vertex layout, atlas UVs, per-quad material grouping and draw ordering. |
| `glowing` | Entity outline target/pass | Team-colour silhouette visible through walls and drawn after hand as upstream. |
| `entity_spans` | Shader-pack entity span dispatcher | Span offsets/counts remain in bounds and map to the exact entity slice. |
| `weather`, `weather_time` | `Gles2WeatherRenderer` consumes Frame v1 fields 42/43 through Rust decode/FFI and shared HudAtlas/lightmap | Vanilla rain/snow geometry, exact animation phase/UV texel sampling, lighting/fog, alpha blend, depth/order, pre-clear allocation and context recovery are source-checked; generic particles/clouds/lightning remain independent unsupported inputs. |
| `dynamic_lights`, `colored_lights`, `emissive_layers` | Bounded GLES2 light/emissive uniform or texture buffers | Preserve nearest-first ordering, fixed maxima, count validation and camera-relative positions. |
| `clouds` | Cloud mesh cache + GLES2 cloud pass | Retained mesh invalidates on input change; correct fog, blend and depth policy. |
| `lightning` | Frame v1 field-48 bolt records, seeded geometry and additive pass | Bounded vanilla 224-quad geometry and additive order are connected in SDR; optional HDR alpha mark/resolve is not implemented, and OIT/HDR settings fail closed. |
| `additive`, `see_through`, `shadow_only` | Separate additive, no-depth name-tag, and shadow-only passes | Blend/depth semantics and pack-only shadow usage preserved independently. |
| `celestial`, `stars` | Sun/moon/End flash and star passes | Camera-relative geometry, rotation and brightness preserved; draw order behind world as required. |
| `hand`, `hand_fov_degrees` | First-person hand/item pass | Separate hand projection/FOV and depth clear; must not inherit world bob/spin incorrectly. |

### 12.5 Screen effects, shader packs and world border

| Original Frame field | Required replacement consumer | Acceptance condition |
|---|---|---|
| `screen` | Full-screen effect quad pass | Per-quad blend mode, sampling mode, order and vignette semantics preserved. |
| `pack` | Shader-pack compatibility layer | Every PackInputs field is consumed or capability rejected before clear; no silent vanilla fallback. |
| `border` | World-border geometry/uniform cache | Rebuild only when flagged, validate side indices, preserve transforms and nearest-first ordering. |
| `menu_blur`, `menu_blur_cache` | Low-resolution blur target/cache | Radius, cache invalidation and paused-menu reuse preserved; if unavailable, feature must be rejected or deliberately disabled by capability before gameplay. |
| `post_effects` | Ordered post-chain interpreter or capability rejection | Chain ordering, inputs, sampling and target lifetime preserved; arbitrary pack effects cannot be declared supported by a marker. |

### 12.6 Time, lightmap and chunk fade

| Original Frame field | Required replacement consumer | Acceptance condition |
|---|---|---|
| `game_time`, `shader_game_time`, `ticks` | Frame time uniform block | Distinct game/shader clocks and integer ticks preserved without precision/overflow surprises. |
| `end_portal_sprites`, `crumbling_sprite` | Atlas-rect uniform encoder | UV rectangles retain origin/size semantics and are checked against atlas dimensions. |
| `darkness`, `night_vision`, `block_flicker`, `boss_darken` | CPU lightmap generator + GLES2 lightmap texture upload | Pixel-for-pixel comparison against upstream 16×16 RGBA output across edge cases. |
| `chunk_fade` | Per-section upload timestamp + visibility attribute | Fade begins at first accepted upload, survives replacement correctly and matches the upstream duration; LOD fade is not a substitute. |

### 12.7 Concrete native destinations and required expansions

The current native source set has terrain and HUD renderers plus EGL ownership.
The following expansions are required; the table is the target decomposition
for the implementation patchers:

| New/expanded native unit | Owns | Must not own |
|---|---|---|
| `gles2_frame_abi.h/.cpp` | Versioned fixed-width frame descriptor, slices, bounds validation, ABI assertions | Rust references, STL containers in exported ABI, renderer state |
| `gles2_frame_encoder.rs` (generated/installed into Horizon render crate) | Borrowed Frame validation, conversion to ABI slices, generation/lifetime token | EGL calls or C++ object ownership |
| `gles2_frame_state.h/.cpp` | Camera, projection, fog, time and dimension uniforms | Resource streaming policy |
| `gles2_sky_renderer.h/.cpp` | Vanilla sky, End sky, dark disc, celestial and stars | Shader-pack arbitrary post effects |
| `gles2_entity_renderer.h/.cpp` | Entity batches, material groups, glowing outline, hand, additive and see-through | Game entity simulation |
| `gles2_effect_renderer.h/.cpp` | Weather, lightning, clouds, selection/debug lines, screen quads, border | World/chunk residency |
| `gles2_post_renderer.h/.cpp` | Supported fixed post effects and menu blur | Claiming arbitrary shader-pack compatibility |
| `gles2_occlusion.h/.cpp` | CPU cave graph and visible section ranges | LOD upload queue |
| `gles2_section_fade.h/.cpp` | Per-section upload time and fade factor | LOD tile fade clock |
| `gles2_resource_cache.h/.cpp` | Texture/program/buffer budget, context-generation invalidation | Game streaming decisions |
| `gles2_frame_graph.h/.cpp` | Ordered pass scheduling and one final present | Creating a second EGL owner |

The ABI must use explicit `uint32_t`/`int32_t`/`uint64_t` and IEEE
`float` fields, explicit version/size, and pointer+count+stride slices.
Every slice must validate null/count combinations, multiplication overflow,
alignment, maximum count, generation and byte range before dereference. The
exported structs need compile-time `sizeof`/`offsetof` assertions in C++ and
matching Rust layout tests for `armv7-linux-androideabi`. Any pointer is valid
only for the duration of the synchronous draw call; native code must not retain
borrowed Rust pointers after return.

### 12.8 GLES2 feature decision matrix

| Feature family | Android GLES2 policy until implementation and reference tests exist |
|---|---|
| Vanilla terrain solid/cutout/translucent | Implement first; preserve depth, culling, alpha cutoff, translucent sorting and fog. |
| Vanilla HUD and loading HUD | Keep supported only for the exact tested atlas/page formats. |
| Vanilla entities and hand | Partial: the field-54/55 first-person hand pass now admits the shader-verified vanilla hurt-red (1/8) and white-flash (16–31) overlays in addition to its previously admitted ordinary/glint subset. Unsupported material groups, HDR/OIT and reserved bits remain fail-closed; the broader entity material set is still partial. |
| Vanilla sky background, title panorama, End sky, stars, dark disc, rain/snow, clouds and lightning | Connected GLES2 ES 1.00 passes with source-contract checks and ARMv7 compilation in #1991/#1999. Nether has no skybox upstream: it uses the resolved fog-colour clear, `nether_lighting` entity shading and conservative fog-distance culling. This is not proof of full dimension/gameplay parity; device visuals remain unverified. |
| Dynamic/colored lights and emissive layers | Fields 44/45/46 have native terrain/entity/weather consumers; colored lights use max_count 16 and fixed Rust/C++ storage, emissive layers use max_count 32, atomic decoding, live atlas bounds and cached vertex uniforms for solid/cutout terrain. #1991 passed the host C++/GLSL and ARMv7/API-22 build. Translucent terrain intentionally bypasses emissive layers. |
| Water mirror, HDR, OIT, PBR maps, shader-pack post chains | Capability false unless a GLES2 implementation with explicit fallback semantics is verified. |
| Cave culling and chunk fade | Capability false / reject active Frame request until parity is implemented. |
| Screenshots, menu blur, readback, GPU timers | Must return explicit unsupported/capability result; never return fabricated data. |

### 12.9 Pass order required for the frame graph

The implementation must derive exact conditional branches from the pinned
`Renderer::draw_frame` and its helpers, then encode the following dependency
order (conditional passes may be skipped only when their Frame input says so):

1. Validate frame version, generation, every slice and every required capability.
2. Process atlas/lightmap/resource updates and pending section uploads.
3. Prepare camera matrices, frame globals, fog and dimension clear.
4. Render optional shadow/pack preparation only when supported.
5. Render sky background: title panorama OR vanilla sky/End sky/dark disc and celestial/stars.
6. Render optional water mirror before the main world if the selected pack requests it.
7. Render terrain solid/cutout and required material subpasses.
8. Render translucent terrain in the upstream ordering/sort policy.
9. Render late particles, deferred outline/debug geometry, vanilla rain/snow, then see-through entities in the exact upstream relative order; the compact cloud and bounded SDR lightning passes are connected, while generic particles and optional OIT/HDR variants remain gated.
10. Render opaque/translucent entity material groups, block entities and pack entity spans.
11. Render selection/debug geometry at its specified depth/order.
12. Clear/prepare hand depth and render the supported first-person hand/item subset with its own FOV; reject unknown overlays/HDR/OIT until their material passes exist.
13. Render glowing entity outlines and full-screen camera effects in their specified order.
14. Render HUD and screen UI last.
15. Submit once and present once; advance frame generation only after successful ownership-safe completion.

This is the required dependency graph, not a claim that native code currently
implements it. Exact upstream order must be checked against `draw_frame`
before a pass is marked complete; the ordered list above is a decomposition
guide, not permission to approximate order-sensitive effects.

### 12.10 Audit closure rule for every field

No Frame field is considered audited-to-implementation-ready until its row has:
(a) exact upstream producer/callsite, (b) exact native ABI representation,
(c) exact GLES2 consumer and shader, (d) explicit unsupported policy if not
implemented, (e) positive and negative tests, and (f) a reference comparison
or documented reason why a pixel comparison is not applicable. A checker that
only searches for a symbol name is insufficient evidence.


## 13. Concrete ABI v1 proposal and patcher dependency closure

This section closes the design ambiguity left by the top-level ABI envelope in
§10.4. It defines the exact first ABI boundary to implement. It does not claim
that the C/Rust declarations have already been installed.

### 13.1 Exported C-compatible layouts

The exported ABI is synchronous and borrowed: Rust owns all memory, calls the
native draw entry point on the EGL owner thread, and all pointers become
invalid to native code when that call returns. Native code must never retain
these pointers. C++ owns only GPU objects and copies data into bounded GPU
buffers before returning.

Required header declarations (names and field order are normative):

```c
#include <stdint.h>
#include <stddef.h>

typedef struct PavoGles2SliceV1 {
    const void *data;       /* pointer valid only during draw_frame_v1 */
    uint32_t count;          /* element count, not byte count */
    uint32_t stride;         /* bytes per element */
    uint32_t alignment;      /* required source alignment, power of two */
    uint32_t reserved;       /* must be zero */
} PavoGles2SliceV1;

typedef struct PavoGles2Mat4V1 {
    float column_major[16];  /* IEEE-754 binary32 */
} PavoGles2Mat4V1;

typedef struct PavoGles2FrameV1 {
    uint32_t struct_size;
    uint32_t abi_version;    /* exactly 1 */
    uint32_t flags;
    uint32_t generation;

    float camera[3];
    float eye[3];
    float yaw;
    float pitch;
    float fov_degrees;
    float hand_fov_degrees;
    float depth_far;
    float distance;
    float detail_distance;
    float game_time;
    float shader_game_time;
    uint64_t ticks;
    float glint_alpha;
    float glint_ticks;

    PavoGles2Mat4V1 view_projection;
    PavoGles2Mat4V1 hand_view_projection;
    float fog_color[4];
    float fog_range[4];
    float water_fog[4];
    float light_effects[4];  /* darkness, night vision, flicker, boss darken */

    uint32_t clear_rgba8;
    uint32_t framebuffer_width;
    uint32_t framebuffer_height;
    uint32_t reserved0;

    PavoGles2SliceV1 terrain_solid;
    PavoGles2SliceV1 terrain_cutout;
    PavoGles2SliceV1 terrain_translucent;
    PavoGles2SliceV1 entities;
    PavoGles2SliceV1 entity_spans;
    PavoGles2SliceV1 glowing;
    PavoGles2SliceV1 weather;
    PavoGles2SliceV1 lightning;
    PavoGles2SliceV1 additive;
    PavoGles2SliceV1 see_through;
    PavoGles2SliceV1 shadow_only;
    PavoGles2SliceV1 celestial;
    PavoGles2SliceV1 hand;
    PavoGles2SliceV1 screen_quads;
    PavoGles2SliceV1 debug_lines;
    PavoGles2SliceV1 debug_lines_on_top;
    PavoGles2SliceV1 debug_crosshair;
    PavoGles2SliceV1 outline_lines;
    PavoGles2SliceV1 dynamic_lights;
    PavoGles2SliceV1 colored_lights;
    PavoGles2SliceV1 emissive_layers;
    PavoGles2SliceV1 border_vertices;
    PavoGles2SliceV1 border_sides;

    uint32_t feature_bits;
    uint32_t reserved1[7];
} PavoGles2FrameV1;

int32_t pavo_gles2_draw_frame_v1(
    PavoGles2Handle *handle,
    const PavoGles2FrameV1 *frame);
```

The struct above is the mandatory scalar/geometry envelope for the vanilla
frame path. Complex borrowed data that cannot be represented as a flat slice
must use a versioned fixed-width subdescriptor, also passed by pointer+count+
stride, not a native STL object. Required subdescriptors include:

- sky/environment: sky kind, skybox/blocked/title/End flags, End atlas rect,
  dark-disc flag, stars matrix and brightness, celestial state;
- fog: mode, environmental start/end, colour/alpha, underwater state and
  water plane;
- clouds: input revision and bounded vertex/index slices;
- lightning: per-bolt geometry/age data and count;
- HUD: page/patch/glyph slices and atlas generation;
- border: transforms, rebuilt flag and side-index slice;
- pack inputs: an explicitly versioned supported subset; arbitrary pack
  objects or Rust references never cross the ABI;
- post effects: a list of supported effect opcodes and scalar parameters.
  Unknown opcode or unsupported chain returns UNSUPPORTED before clear.

The ABI v1 uses `uint32_t generation`; the Rust owner must reject
generation reuse while an earlier generation remains live and recreate the
renderer generation before wraparound. The upstream `ticks: u64` is preserved
as `uint64_t ticks` without truncation. C++ validates all float fields with
`isfinite`.

### 13.2 ABI layout and validation rules

For the 32-bit ARMv7 target:

- `sizeof(void*) == 4`, `sizeof(uint32_t) == 4`, `sizeof(uint64_t) == 8`,
  `sizeof(float) == 4`; compile-time assertions enforce these.
- Every exported struct has explicit `sizeof` and `offsetof` assertions in
  C++ and matching Rust `#[repr(C)]` tests. Do not rely on compiler-default
  packing changes; do not add `#pragma pack`.
- `PavoGles2SliceV1` requires `reserved == 0`, `count == 0` iff data may be
  null, `stride >= sizeof(element)`, power-of-two alignment, aligned pointer,
  and checked `count * stride` not exceeding the per-slice cap.
- Every pointer+count range is validated before any dereference. Empty slices
  are represented by `count=0`; a nonzero count with null data is invalid.
- Maximum counts are fixed by capability/configuration, not trusted from the
  caller. Any overflow, invalid enum, NaN/Inf, stale generation, bad reserved
  field or unsupported feature returns a typed error without clearing.
- The Rust encoder owns temporary flattened arrays until the synchronous native
  call returns. C++ copies to persistent GPU buffers and does not store the
  input pointers.
- Return codes: `OK=0`, `UNSUPPORTED=1`, `INVALID_ARGUMENT=2`,
  `STALE_GENERATION=3`, `OUT_OF_MEMORY=4`, `CONTEXT_LOST=5`,
  `GL_ERROR=6`. Rust converts every nonzero code into a typed error; no
  ignored return values.

### 13.3 One owner and thread contract

- The winit Android event thread creates and owns EGL display, context, surface
  and the GLES2 Runtime. No worker may call EGL or GL.
- Worker threads may prepare CPU mesh/atlas data only. They submit immutable
  owned messages to the event thread.
- The Runtime is `!Send + !Sync`; it must never be placed in
  `BackendContext<Box<dyn Any + Send>>`, sent through a channel, or captured by
  a worker closure.
- Loading-to-Game transition transfers the Runtime by a same-thread move from
  the Android Loading owner to the Game backend owner. The transition must
  preserve EGL context generation and must not construct a second Runtime.
- On pause/surface loss: stop draws, detach surface, preserve only CPU recovery
  data and explicitly retained resource descriptors. On resume: reacquire
  window surface, recreate context-dependent GL objects, re-upload from CPU
  recovery sources, then permit draw.
- Shutdown order: stop event submissions; release Game backend resources;
  release Loading/GUI resources; destroy EGL surface; destroy EGL context;
  terminate display. Every step is idempotent and generation-checked.

### 13.4 Deterministic patcher dependency graph

The implementation patchers must run in this dependency order; the workflow
must fail immediately if any precondition or postcondition fails:

1. `platform-dependency-split.py`: establish Android-only dependency features.
2. `renderer-frame-contract.py` then `renderer-frame-inputs.py`: extract all
   CPU Frame types; compile the neutral frame crate.
3. `renderer-backend-api.py`: install neutral lifecycle and frame trait.
4. `renderer-terrain-api.py` and `renderer-lod-api.py`: install residency,
   revision, queue and eviction contracts.
5. `renderer-unified-backend.py`, `renderer-unified-lod-backend.py`,
   `renderer-frame-family-neutral.py`: compose borrowed frame and stream APIs.
6. `renderer-native-game-backend.py`: compose event-thread native traits;
   remove any false implication that the WGPU adapter is the native backend.
7. `renderer-game-dispatch.py`, `renderer-game-lifecycle.py`,
   `renderer-game-object.py`: migrate Game calls and object ownership while
   retaining the incomplete-backend guard.
8. Implement ABI v1 header, Rust encoder and C++ validator; then install
   `gles2-native-build.py` and compile-time layout tests.
9. Implement the Game backend for Runtime and same-thread Loading handoff;
   only after all methods exist may the handoff guard be reconsidered.
10. Implement terrain/streaming, cave graph, chunk fade, sky, entities,
    effects, HUD, lightmap and post passes in dependency order.
11. Add per-feature capabilities and fail-closed handling for every unsupported
    Frame field.
12. Run clean-checkout patcher/idempotence tests, host unit tests, C++ tests,
    shader compile checks and ARMv7/API-22 cargo checks.
13. Only after all static and compile gates pass, permit an APK build. A
    diagnostic APK remains explicitly non-playable.

### 13.5 Patcher quality gates

Every patcher must support these modes in tests:

- pristine upstream: applies exactly once and produces expected source;
- already patched: exits successfully without duplicating code;
- partial/ambiguous source: exits nonzero before writing any file;
- wrong upstream revision: rejects with a clear pinned-revision mismatch;
- idempotence: applying twice yields byte-identical output;
- atomicity: stage all outputs in memory/temp files and replace only after all
  anchors and postconditions pass;
- isolation: desktop source/configuration remains byte-identical except for
  explicitly backend-neutral declarations required by both targets.

The current patchers are a mixture of strict-anchor scripts and partial
idempotent scripts. They must be normalized to these gates before being called
a deterministic complete patcher set.


### 12.11 Explicit rows for Frame fields previously grouped but not individually mapped

The pinned upstream declaration contains exactly 71 public fields. The first
draft grouped some fields in prose or in a combined row; that is not sufficient
for an implementation handoff. These rows make the omitted individual names
explicit. The inventory checker added to the workflow independently enforces
the complete 71-field source declaration.

| Original Frame field | Required replacement consumer | Acceptance condition |
|---|---|---|
| `yaw`, `pitch`, `fov_degrees` | Camera view/projection encoder | Match upstream camera yaw/pitch/FOV including aspect ratio and depth plane; reject NaN/Inf and invalid FOV. |
| `eye_rotation`, `first_person` | Entity camera and hand-pass state | Preserve third-person entity eye rotation and first-person-only behavior; hand view must not infer this from camera position. |
| `spin` | World projection pose | Apply to world and frustum projection only, not hand projection. |
| `shadow_cache` | Pack shadow-cache key/validity | Reuse only on exact revision/key match; otherwise rebuild or return unsupported. |
| `detail_distance`, `distant_terrain`, `depth_far` | Terrain radius, LOD policy and projection far plane | Preserve independent full-detail/far-tile/far-plane semantics and avoid integer conversion overflow. |
| `water_plane` | Optional pack water mirror camera/pass | Preserve plane height and mirrored frustum; capability false if mirror pass is absent. |
| `skybox`, `end_sky`, `end_sky_sprite` | Dimension-specific sky clear and End-sky texture pass | Nether clears to fog; End clears black and samples the correct resident sprite; absent sprite is handled explicitly. |
| `water_fog`, `fog`, `dark_disc` | Fog state and sky suppression | Preserve fog mode, colour, environmental/render ranges, and dark-disc predicate. |
| `outline_after_terrain`, `outline_high_contrast` | Block outline pass scheduler | Draw before/after translucent terrain exactly as requested; high-contrast underlay has separate width/depth behavior. |
| `debug_lines_on_top`, `debug_crosshair` | Always-on-top line pass and independent crosshair projection | Keep depth-tested lines separate from overlay lines; crosshair uses hand projection without bob and without fog. |
| `glint_ticks` | Entity/item glint phase uniform | Preserve the upstream glint scroll clock independently of HUD sprite animation. |
| `nether_lighting` | Frame-global lighting mode | Match the Nether cardinal-lighting mode and do not conflate it with sky selection. |
| `weather_time` | Weather animation clock | Preserve the typed weather time input and phase; frame game time is not an interchangeable substitute. |
| `colored_lights`, `emissive_layers` | Bounded colored-light and emissive uniform/texture buffers | Preserve fixed maxima, nearest-first ordering where applicable, packed layer IDs and explicit overflow behavior. |
| `see_through`, `shadow_only` | Separate name-tag and pack-shadow geometry batches | See-through text draws without depth; shadow-only geometry is consumed only by supported pack shadow passes. |
| `stars` | Sky rotation/brightness pass | Preserve optional matrix and brightness; absent stars must not leave stale uniforms or buffers. |
| `hand_fov_degrees` | Independent hand projection | Match HUD FOV and clear hand depth before drawing; never reuse world FOV blindly. |
| `shader_game_time` | Pack/global shader clock | Preserve normalized shader time independently of raw game time and tick count. |
| `crumbling_sprite` | Destroy-stage atlas rectangle | Preserve rectangle dimensions and repeat-from-origin UV semantics. |
| `ticks` | 64-bit frame clock | Preserve full `u64` through Rust/C ABI; do not narrow to 32-bit or float for modulo-sensitive animation. |
| `night_vision`, `block_flicker`, `boss_darken` | Lightmap CPU calculation and texture upload | Pixel-compare all three inputs and combinations against upstream 16×16 lightmap generation. |
| `menu_blur_cache` | Paused-menu blur target/cache | Reuse only if radius, dimensions, scene generation and source target all match; otherwise redraw or reject before clear. |

### 12.12 Complete pinned Frame field inventory

The exact upstream `Frame<'a>` declaration at the pinned revision contains 71
fields, in this order:

```text
camera, yaw, pitch, fov_degrees, eye, eye_rotation, first_person, bob, spin,
sky, shadow_scene_revision, shadow_cache, distance, detail_distance,
distant_terrain, depth_far, underwater, water_plane, cave_culling, title,
sky_blocked, skybox, end_sky, end_sky_sprite, environment_fog, water_fog, fog,
dark_disc, outline, outline_after_terrain, outline_high_contrast, debug_lines,
debug_lines_on_top, debug_crosshair, hud, glint_alpha, glint_ticks,
nether_lighting, entities, glowing, entity_spans, weather, weather_time,
dynamic_lights, colored_lights, emissive_layers, clouds, lightning, additive,
see_through, shadow_only, celestial, stars, hand, hand_fov_degrees, screen,
pack, border, game_time, shader_game_time, end_portal_sprites,
crumbling_sprite, ticks, darkness, night_vision, block_flicker, boss_darken,
menu_blur, menu_blur_cache, chunk_fade, post_effects
```

The new workflow step `check_android5_frame_field_inventory.py` checks this
exact set, rejects missing/extra/duplicate fields and runs immediately after
the two Frame extraction patchers. This prevents a future upstream field from
silently disappearing during extraction; it does not claim that every field
has a GLES2 renderer yet.

## 14. Verified patcher corrections and remaining integration blockers

### 14.1 Corrections made in this branch

- Added `tools/check_android5_frame_field_inventory.py`, pinned to the 71
  upstream Frame fields, and wired it immediately after
  `renderer-frame-inputs.py` and the existing Frame contract checker.
- Changed `renderer-game-dispatch.py` to validate its final missing-renderer
  error anchor before writing `game.rs`. Previously it wrote the transformed
  file and only then checked that final anchor, allowing a failed patcher to
  leave a partially modified source tree.
- Changed `renderer-game-lifecycle.py` to stage and validate both Game and
  Android Launcher source texts before writing either file. Previously it
  wrote each file inside the validation loop, so a later Launcher failure
  could leave Game modified and Launcher untouched.
- Made both dispatch and lifecycle patchers accept their fully migrated
  output as an idempotent input. The dispatch patcher now recognizes exactly
  one pristine or migrated missing-renderer branch; the lifecycle patcher
  recognizes already-routed lifecycle calls and the already-boxed recreation
  error path rather than failing on a second application.

These changes improve fail-before-write behavior; they do not yet provide a
filesystem-wide atomic transaction if the operating system fails during the
final writes. The patcher suite still needs a shared atomic staging helper and
pristine/already-patched/partial-anchor/idempotence tests.

### 14.2 Verified upstream draw path facts

Inspection of the pinned `gfx.rs` shows the live WGPU `draw_frame` path
does substantially more than draw terrain:

- It handles suspended/lost/outdated/suboptimal swapchain states and can skip
  drawing while still uploading HUD atlas patches or section copies.
- It chooses window, offscreen, scaled, screenshot and HDR targets; menu blur
  cache has a separate fast path.
- It updates animated textures and the 16×16 lightmap before frame globals.
- It derives separate world, hand and debug-crosshair projections.
- It computes fog from explicit fog data, underwater state or render distance.
- It builds dynamic/colored-light and emissive uniform arrays with bounded
  maxima.
- It creates camera and optional water-mirror frusta, runs cave occlusion,
  fog radius and visible-section collection, then separately collects shadow
  visibility for shader packs.
- It computes per-section upload fade separately from LOD fade.
- It groups terrain draws, handles optional split opaque/cutout paths and GPU
  occlusion-query phases, and sorts translucent work.
- It has a distinct entity material batch with ten material groups, including
  text depth-bias, breaking cracks, water mask, energy swirl, entity shadows,
  translucent particles/items and optional OIT entities.
- It separately schedules weather, lightning, additive geometry, clouds,
  celestial bodies, hand, glowing outlines, screen effects, HUD, shader-pack
  passes and post chains.

A terrain-only GLES2 renderer is therefore not a compatible replacement for
this draw path. Each listed stage must be implemented or explicitly rejected
before any frame clear/present.

### 14.3 Remaining source-to-source implementation blockers

The following are still not implemented by the branch's current native Runtime
and must remain hard blockers:

1. Runtime does not implement the complete object-safe Game backend; current
   native composite contracts and WGPU adapters are not a GLES2 implementation.
2. No complete `PavoGles2FrameV1` C header/Rust encoder/C++ validator is
   installed. §13 is the proposed contract, not compiled ABI evidence.
3. The Game-to-Loading-to-Game handoff does not transfer a single !Send EGL
   owner on the event thread.
4. The native pass graph does not reproduce the WGPU draw ordering and all
   alternate target paths (offscreen, screenshot, HDR, blur cache and pack).
5. Cave occlusion graph parity is missing; native face-range culling is not a
   substitute for `SectionOcclusionGraph`.
6. Section first-upload fade is missing from the C ABI and native section
   storage; existing LOD fade timestamps do not satisfy `chunk_fade`.
7. All ten entity material groups, OIT, hand, see-through text, glowing
   outlines and pack shadow-only geometry are not implemented as a full set.
8. Sky/End, stars, clouds, weather, lightning, water mirror, screen effects,
   world border, menu blur and post-chain parity remain incomplete.
9. The native GLES2 shader/material inventory is not yet mapped one-to-one to
   the pinned upstream WGSL and shader-pack inputs.
10. No reference-scene pixel/behavior suite establishes parity for the above,
    and no physical Mali-450/1-GB memory or context-loss acceptance run exists.

The live integration gate must continue to reject Game handoff and playable APK
packaging until each blocker has a concrete implementation and a positive and
negative test. The surface-probe artifact remains diagnostic only.


## 15. Concrete Game and Android Launcher WGPU escape-hatch inventory

Source: pinned upstream revision
`68a2c4dd1b9a9e511ad3758a79ab772b6f9e5b29`.
The following direct consumers explain why the existing Game field cannot
honestly be replaced by a GLES2 Runtime merely because `render_frame` and
surface lifecycle calls were routed through traits.

### 15.1 Game direct renderer consumers

| Upstream line(s) | Direct dependency | Required neutral replacement |
|---|---|---|
| 7,742; 9,715; 9,743; 9,776; 10,242; 14,356; 14,825; 16,604; 17,538; 17,562; 17,572; 17,706; 17,713; 20,762 | `renderer.config.width/height` for HUD batches, GUI layout, resize and window sizing | Backend-neutral `surface_size()` query returning validated physical/logical dimensions; no concrete config access. |
| 10,570 | `native_shadow()` | Explicit `supports_native_shadow()` capability and pack shadow contract; false unless the full shadow path exists. |
| 10,679 | `visible_block_entities(chunk_fade)` | Frame-owned visible block-entity extraction result, or a backend-neutral visibility contract that preserves chunk-fade and cave visibility. |
| 11,827; 11,931; 12,157 | `clear_sections(world.layout())` | Terrain backend operation with world-layout generation and retry-safe failure semantics. |
| 14,669; 14,672; 14,681 | `drawn_sections`, `screenshot`, concrete `ScreenshotRequest` mutation | Backend metrics query plus typed screenshot request API; screenshot support must be capability-gated. |
| 14,697 | `display_changed()` | Neutral surface-change signal tied to EGL/window generation. |
| 14,711; 14,758; 14,795; 14,810 | Loading HUD dimensions and direct `render(loading_frame)` | Loading and Game must submit through the same event-thread backend owner; no independent WGPU Loading renderer. |
| 14,856; 14,864 | `invalidate_menu_blur()`, `has_cached_menu_blur()` | Explicit blur-cache capability and cache-generation API; reject cache requests if GLES2 has no equivalent target. |
| 14,913 | `start_occlusion(camera, radius)` | Backend-neutral occlusion graph update; native implementation must match the upstream face graph and conservative fallback. |
| 15,231 | `camera_frustum(fov, yaw, pitch, bob * spin)` | Shared CPU camera/frustum implementation with parity tests; do not query a WGPU renderer for camera math. |
| 15,347 | `wants_water_plane()` | Capability-driven water mirror query, with mirror rendering and mirrored frustum implemented together. |
| 15,478–15,479 | `set_pass_timing()` and `render(&frame)` | Frame submission and timing through the same backend trait; no mixed direct WGPU render path. |
| 15,939; 16,156 | `renderer.info` used for LOD distance capping | Backend-neutral capabilities and explicit maximum supported LOD distance; do not expose WGPU adapter metadata as the GLES2 limit. |
| 15,959 | `clear_lods()` | Neutral LOD queue clear with deferred retry on backend failure. |
| 16,085; 16,145 | `upload(section, mesh)` | Native terrain upload with mesh format, atlas generation, world generation and typed failure. |
| 16,123 | `last_wait` | Backend-neutral CPU wait metric; GPU wait must not be reported as if GLES2 supplied WGPU timing. |
| 16,153 | `remove_columns()` | Generation-safe native column eviction; keep pending evictions until confirmed. |
| 16,162 | `lod_detail_revision()` | Backend-neutral detail revision tied to world generation. |
| 16,185; 16,189 | `queue_lods()`, `upload_lods(2 ms)` | Bounded LOD queue API with explicit per-frame budget and event-thread upload. |
| 16,211; 16,224; 16,229; 16,234; 17,110; 17,250 | Suspend, resize and recreate calls | Event-thread-only EGL lifecycle with generation invalidation and context-loss recovery. |
| 18,045–18,046; 20,729; 20,755; 20,775 | `info.name/backend` serialized into diagnostics | Migrated to `GameRendererDiagnostics`: WGPU preserves adapter/vendor/driver/device/memory and LOD measurements; GLES2 returns backend-neutral identity/size and leaves unsupported values null. |
| 18,138–18,191 | `last_wait`, `gpu_times`, timing history and reset | Capability-aware timing API; unsupported GPU timers return unavailable, not fabricated numbers. |
| 18,304 | `set_detailed_gpu_timing()` | Optional backend timing request with explicit unsupported result. |
| 18,339 | `suspended` field | Neutral lifecycle state / surface generation query. |
| 19,989–20,019; 20,054–20,079 | Renderer construction, HUD sprite animation and `renderer.device` text shader | Replace worker-created WGPU renderer with one EGL-thread Runtime; CPU assets are staged separately and uploaded on owner thread. |
| 20,507 | `device.poll(wait_indefinitely())` | Remove WGPU polling; EGL/GL synchronization must be explicit and bounded. |
| 20,525; 20,530 | Loading renderer recreate/resize | Same Runtime lifecycle owner as Game; no parallel Loading renderer. |
| 20,660 | `set_loading_ui(atlas, panorama)` | GLES2 loading UI resource upload and panorama capability; atlas generation and ownership explicit. |
| 20,834–20,868 | Sprite animation, text shader, sprite-layout match, world assets and text shader creation | Backend-neutral asset descriptors plus event-thread upload; WGPU device references must not escape into Game. |
| 20,872; 20,960 | Release/suspend renderer surface | Ordered shutdown/suspend on the EGL owner thread. |
| 21,031 | `info.backend == wgpu::Backend::Gl` | Remove WGPU-GL detection; native GLES2 must be identified by its own backend capability, not wgpu's GL adapter. |

The line ranges are source anchors for the pinned revision, not claims that the
current patchers already replace these usages. In particular, the existence
of a neutral API for some methods does not remove direct field reads such as
`config`, `info`, `device`, `gpu_times`, `suspended` and `screenshot`.

### 15.2 Android Launcher direct renderer consumers

| Upstream line(s) | Direct dependency | Required neutral replacement |
|---|---|---|
| 329; 333; 724 | Concrete resize dimensions | Shared backend-neutral surface size and resize contract. |
| 331 | Concrete `recreate_surface()` | Same event-thread EGL generation/recovery contract as Game. |
| 372 | `set_loading_ui(atlas, panorama)` | Shared GLES2 loading HUD resource contract; no second renderer instance. |
| 699 | `suspend_surface()` | Shared lifecycle owner and idempotent suspend. |

### 15.3 Consequence for Game ownership

The current dispatch patcher intentionally retains
`renderer: Option<Renderer>` in Game and retains a concrete WGPU renderer in
Loading. This is a correct fail-closed interim state, not a completed backend
switch. Before changing those fields, the implementation must migrate every
consumer above, plus the agent/diagnostics/pack consumers, into neutral APIs
and prove that the native Runtime implements every required method. The
integration checker must enumerate actual field accesses, not just method
call markers.


## 16. Pinned upstream shader inventory and GLES2 conversion policy

A recursive tree inspection of the pinned upstream commit found 46 shader-like
files across the whole repository: 42 WGSL files, two standalone GLSL fragment
shaders and two standalone GLSL vertex shaders. Of those, 24 WGSL modules are
the Horizon client-render runtime shader set. The remaining files include
shader-pack templates/samples, Naga polyfills and wgpu-hal GLES presentation
shaders; they must not be mistaken for Horizon's game shader coverage.

### 16.1 Runtime shader module inventory

| Upstream shader module | Size (lines) | Entry points / role | GLES2 disposition |
|---|---:|---|---|
| `border.wgsl` | 36 | Border vertex/fragment | Port border geometry and fog/blend explicitly; no native equivalent is counted yet. |
| `entity.wgsl` | 514 | Entity, sky-celestial, lightning, cloud, weather, outline, shadow, HDR mark, energy swirl and water-mask entry points | Requires separate material/pass variants; cannot collapse to one terrain shader. |
| `gfx/animate.wgsl` | 49 | Compute texture animation | No GLES2 compute; CPU patch upload or explicit unsupported capability. |
| `gfx/cull.wgsl` | 115 | Occlusion box vertex/fragment with atomic result path | Replace with CPU occlusion or disable GPU query/cull optimization; do not silently skip visibility. |
| `gfx/entity_outline.wgsl` | 61 | Quad, Sobel, blur X/Y and blit | Requires render targets and multiple passes; capability-gate if memory budget cannot hold them. |
| `gfx/flatten.wgsl` | 77 | Compute flatten/compaction with atomics and runtime array length | No GLES2 compute/atomics; CPU implementation required or feature rejected. |
| `gfx/frame_gen/interpolation.wgsl` | 804 | 12 compute entry points | Frame generation unsupported on GLES2; disable through capability before frame submission. |
| `gfx/frame_gen/optical_flow.wgsl` | 538 | 7 compute entry points, workgroup barriers and atomics | Frame generation unsupported; do not attempt GLSL ES 1.00 translation. |
| `gfx/pack_post.wgsl` | 64 | Fullscreen blit/copy/downsample | Only fixed copy/downsample subsets can be ported; arbitrary pack post remains unsupported. |
| `gfx/panorama.wgsl` | 19 | Panorama cube | Port only if cube texture, sampler and rotation match; otherwise title panorama capability false. |
| `gfx/stars.wgsl` | 20 | Stars | Port simple vertex/fragment path and compare sky rotation/brightness. |
| `hdr.wgsl` | 206 | HDR clear-alpha and resolve | GLES2 fallback requires explicit LDR/tier policy; do not claim HDR parity. |
| `hdr_stats.wgsl` | 74 | HDR statistics | Unsupported unless equivalent bounded readback/statistics path exists. |
| `hud.wgsl` | 90 | HUD, crosshair and End portal | Existing native HUD adapter must prove all three semantics, not only atlas quads. |
| `menu_blur.wgsl` | 33 | Menu blur | Multi-pass render-target cost; reject/cache-disabled unless memory and parity tests pass. |
| `oit.wgsl` | 167 | OIT shared functions and storage | OIT unsupported without its full multi-target pipeline and blend semantics. |
| `oit_border.wgsl` | 14 | OIT border bounds/transmittance/accumulate | Unsupported with OIT. |
| `oit_clouds.wgsl` | 29 | OIT cloud bounds/transmittance/accumulate | Unsupported with OIT. |
| `oit_features.wgsl` | 62 | Entity/shadow/weather/swirl/lightning OIT stages | Unsupported with OIT. |
| `oit_world.wgsl` | 58 | OIT bounds/transmittance/accumulate/cull/composite | Unsupported with OIT. |
| `post_chain.wgsl` | 135 | Invert, blit, bits, convolution, box blur and spiderclip | Only individually ported fixed effects may be enabled; unknown pack chain must fail closed. |
| `screen.wgsl` | 70 | Camera screen effects, blur and vignette | Dedicated GLES2 clip-space quad pass consumes Frame field 56; post-chain and menu blur remain separate. |
| `terrain.wgsl` | 677 | Terrain solid/cutout/translucent, mirror, sky, dark disc and debug lines | Highest priority port; includes derivative-based sampling and many distinct variants. |
| `world_post.wgsl` | 134 | Copy, FXAA and TAA | FXAA may be a bounded GLES2 option; TAA needs history targets and invalidation, otherwise unsupported. |

### 16.2 GLES2 hard incompatibilities

The upstream shader set contains capabilities that GLSL ES 1.00 cannot
directly reproduce:

- Compute stages and workgroup execution: animation compute, flattening,
  frame interpolation and optical flow require CPU alternatives or are
  disabled.
- Storage buffers, atomics, workgroup barriers and runtime array length:
  flatten/culling/frame-generation paths need CPU replacements or removal
  behind explicit capability checks.
- OIT: multiple accumulation/transmittance/bounds passes and their blend
  equations are not represented by ordinary alpha blending. Do not map OIT
  materials to normal translucent blending and call it equivalent.
- HDR: alpha marking, tiered output and resolve require a documented LDR
  degradation path with tests, not just clamping shader values.
- Texture gradients: terrain uses `textureSampleGrad`; GLES2 needs a verified
  `EXT_shader_texture_lod`-class path or a deliberate non-gradient sampling
  fallback. Runtime extension detection and visual tests on Mali-450 are
  required; a shader that compiles on desktop is not proof of API-22 support.
- Texture load/sample variants and render-target formats must be mapped to
  GLES2 texture formats, filtering and framebuffer completeness rules.
- Post chains, blur, Sobel and TAA require multiple targets; the memory budget
  must include every simultaneously live target, not only terrain VBOs.

### 16.3 Required shader migration matrix

For each of the 24 runtime modules, implementation must record:
source entry point, source bindings and resource type, vertex attributes,
uniform layout, texture format/filter/wrap, blend equation, depth test/write,
culling, target format, draw order, extension requirement, fallback policy,
and at least one positive plus one negative test. Each translated shader
must be compiled as GLSL ES 1.00 (or a separately detected extension variant)
and run through a headless EGL/GLES2 compile/link test. The Mali-450 acceptance
test must exercise the exact extension path selected at runtime.

The existing workflow's terrain shader checks cover only the native terrain
shader files. They do not establish coverage for entity, sky, HUD, weather,
clouds, border, OIT, HDR, blur, screen, pack post or world-post modules.


## 17. Current native shader and bridge coverage versus upstream

Direct inspection of the branch's current native source confirms that the
GLES2 terrain bridge is a narrow terrain submission API, not a Frame ABI.

### 17.1 Current native terrain vertex contract

`Gles2TerrainVertex` in
`tools/gles2-hud-prototype/app/src/main/cpp/gles2_terrain_renderer.h`
is 60 bytes with asserted offsets:

| Offset | Field | Meaning |
|---:|---|---|
| 0 | `position[3]` | Local terrain position |
| 12 | `uv[2]` | Sprite UV |
| 20 | `atlas_origin[2]` | Atlas tile origin |
| 28 | `atlas_scale[2]` | Atlas tile scale |
| 36 | `color[4]` | Packed vertex colour |
| 40 | `emission` | Emission scalar |
| 41 | `material_flags` | Material flags |
| 42 | `light[2]` | Packed light coordinates |
| 44 | `opaque_layer` | Opaque/cutout classification |
| 48 | `entity_tier` | Preserved tier metadata |
| 52 | `glint_uv[2]` | Glint UV |

The assertions establish the native struct's internal layout, but they do not
establish equivalence to upstream `Vertex`, `SectionMesh`, the full Frame,
or all ten entity material groups. The current bridge exports separate
section/LOD upload calls and one terrain draw call; it has no frame descriptor,
entity-span descriptor, sky/effect lists, screen-quad list or post-chain list.

### 17.2 Current native terrain shader contract

The current external GLSL ES 1.00 terrain files expose:

- Vertex attributes: position, UV, atlas origin/scale, colour, light,
  material and opaque classification.
- Vertex uniforms: MVP, section origin and camera position.
- Fragment uniforms: terrain atlas, lightmap, atlas size, sprite size,
  fog colour and fog range.
- Solid and translucent fragment variants sample atlas/lightmap, apply
  emission and distance fog; solid additionally uses the opaque/cutout alpha
  rule, translucent retains sampled alpha and discards near-zero alpha.

The C++ renderer also declares runtime uniform locations for Nether lighting,
direct UV, LOD fade, glint textures and glint phase. Those locations do not
prove that every upstream entity, HUD, sky or post shader is implemented.
The embedded native shader source and its program creation sites must be
audited independently from the external terrain shader files.

### 17.3 Existing bridge signatures do not carry the Frame

The current bridge's terrain draw entry point is:

```c
int pavo_gles2_draw_sections(
    PavoGles2Handle* handle,
    const float mvp[16],
    const float camera_position[3],
    const float fog_color[4],
    const float fog_range[2],
    float max_distance, int draw_solid, int draw_translucent);
```

The API has no arguments for any of the following: sky/dimension state,
hand projection, weather/time, lightning, cloud input, celestial/stars,
entity material groups, glowing silhouettes, see-through text, debug lines,
selection outline, dynamic/colored lights, emissive layers, water mirror,
screen effects, shader pack inputs, world border, menu blur, post effects,
64-bit ticks, section upload timestamp or cave visibility graph generation.
This is direct ABI evidence for the blockers in §§12–14.

### 17.4 Required native implementation boundary

Do not extend `pavo_gles2_draw_sections` into a long positional argument list.
Introduce the versioned `PavoGles2FrameV1` envelope and typed subdescriptors
from §13, validate all slices before any GL state mutation, then dispatch
through the frame graph. Keep the existing terrain call as an internal pass
helper during migration, not as the public Game backend contract.


## 18. One-GiB memory audit: measured constants, caps and missing budget owner

This section distinguishes upstream constants from a proposed low-memory profile.
It does not treat a cap as proof that total process memory fits in 1 GiB.

### 18.1 Pinned upstream memory facts

| Resource | Pinned source evidence | Current value / implication |
|---|---|---|
| Block sprite top-mip budget | `sprites.rs::DEFAULT_TEXTURE_BUDGET` | 256 MiB default; resource-pack layers are downsampled to fit the configured cap. |
| LabPBR map budget | `sprites.rs::MAX_MAP_BYTES` | One quarter of the default sprite budget (64 MiB) per map; only loaded when a native shader pack requests maps. |
| Block sprite pixels in the source comment | `game.rs::load_core` | About 32 MB for the render resource set cited there; this is an example, not a guaranteed maximum. |
| Face visibility data | `game.rs::load_core` | About 19 MB; loaded for meshing and block-entity visibility. |
| UI atlas and panorama | `game.rs::load_resources` | Full bundle cited as 144 MB; server/headless mode omits pixels, but normal client UI does not. |
| Android disposable caches | `android_runtime.rs::cache_budgets` | Default 80 MiB total: 16 MiB mesh cache + 64 MiB decoded sound cache. |
| Android cache override | `android_runtime.rs::configure_cache_budget` | Launcher passes `cache_budget_mib`; 0 means default 80 MiB; nonzero total is capped at 1,024 MiB and split 20% mesh / 80% sound. |
| Android worker count | `graphics.rs::requested_worker_threads` + `android_runtime.rs::limit_workers` | Automatic count is `cores - 2`, clamped to 1–4; launcher may impose a further `worker_limit`. |
| Upload pressure | `gfx/upload_budget.rs` | Android uploads are bounded to 8 MiB default, then 1–4 MiB and 1–3 ms depending on frame state and batching. |
| Terrain arena | `gfx/arena.rs` | Grows in pages, may move pages to host-visible system memory when video memory is full; not a total-RAM cap. |
| Atlas side limit | `android_runtime.rs::ATLAS_LIMIT` | Defaults to 16,384 unless configured; this is a dimension cap, not a byte budget. |

### 18.2 Known live memory subtotal (not a total process estimate)

The explicit source figures of 32 MB sprite pixels, 19 MB face visibility,
144 MB UI atlas/panorama and 80 MiB Android caches already total about 275 MiB
before world meshes, Java/ART, native libraries, audio/device buffers, frame
targets, driver allocations and allocator fragmentation. Optional LabPBR maps
can add up to two 64 MiB map budgets, depending on the selected pack. The
256 MiB sprite budget is a cap, not an additional allocation to add on top of
the cited 32 MB example.

Therefore a 1-GiB device cannot be considered safe from these constants alone.
The project has no evidence in this branch of a whole-process peak-RSS /
PSS budget measured on the target Philips device while loading a world,
joining a server, changing dimensions and opening the inventory.

### 18.3 Android5 ARMv7 sprite policy implemented; remaining profile tuning

The implemented sprite controls and remaining device-tuning candidates are:

| Setting / owner | State | Reason |
|---|---:|---|
| Launcher `worker_limit` | Candidate: 1 | Prevent concurrent chunk decode/mesh peaks on the small heap. |
| Launcher `cache_budget_mib` | Candidate: 16 | 3.2 MiB mesh cache + 12.8 MiB sound cache under current 20/80 split. |
| Horizon block texture array | Enforced: 2 MiB | Per-load `SpriteLoadPolicy`; fails before final atlas allocation if even 16px layers exceed this limit. |
| PNG decode scratch | Enforced: 2 MiB per image | Checked before decoder output/RGBA allocations; counts decoder output bytes plus expanded RGBA bytes. |
| Native animation frames | Enforced: 8 MiB cumulative per load | Checked before decode; counts normalized square frames and rejects source frame sides above 1,024px. |
| Resampled sprite frames | Enforced: 4 MiB cumulative per finish | Checked after final layer size is selected and before `finish` allocates resized copies for still or animated sprites. |
| Animation mip-chain resampling | Fallible; static fallback | A failed frame resample keeps the already-loaded atlas sprite static and excludes it from the active-animation mask; it does not abort resource loading or advertise a missing animation. |
| Policy/allocation failures | Fail closed | Typed errors bypass the normal missing-texture fallback; corrupt or absent files retain the existing fallback behavior. |
| Sprite disk cache | Enforced: off | No cache open/read/parse/clone/serialize/save; still-texture deduplication is also off to avoid its frame clone. |
| LabPBR maps | Enforced: off | No optional map decode; material-stage shader packs that require them are refused. |
| Native shader packs | Enforced: disabled | Android5 returns from `tick_native_shader_pack` before fingerprinting or `Pack::read`, avoiding the WGPU-only shader-pack parsing path on the low-memory GLES2 profile. |
| External WGPU shader packs | Enforced: disabled | `shader_pack_inputs`, `read_shader_options`, and the options read/write entry points return before `Pack::open`, filesystem probes, CPU/GPU workers or renderer calls. |
| Resource-pack reload | Enforced: disabled | Rejected before `stage_pack` resolves the new root or starts RenderAssets, HUD-atlas and panorama work; the active pack stays loaded, the rejected selection is not staged, and the reason is shown. |
| LOD distance | Candidate: 0 | Avoid far-terrain meshes and extra GPU residency until a measured budget permits them. |
| Post chains / positive-radius menu blur / TAA / HDR / OIT / shader packs | Candidate: off or unsupported | Android5 suppresses WGPU post-chain and menu-blur requests while desktop WGPU retains them. The Android `Some(0.0)` stationary-overlay sentinel is not a blur request; the GLES2 backend redraws the world and does not cache menu backgrounds. |
| Animated texture compute | Candidate: CPU patch path with a bounded upload budget | GLES2 has no compute stage; do not allocate compute-only resources. |
| Render scale | Candidate: 50–67% initial test range | Reduce framebuffer and depth/colour target bytes; exact setting depends on device resolution. |
| Chunk upload | Candidate: 1 MiB / 1 ms under 22 ms frame time; otherwise 2 MiB / 2 ms | Avoid upload spikes; must be tuned by measured frame pacing. |

The sprite rows above are implemented through an immutable policy passed to
every initial Game load and every resource reload. The policy is enabled only
by the dedicated `android5-low-memory` Cargo feature. `tools/android5_patch.py`
sets the API-22 minimum SDK for the `armeabi-v7a` build, and the diagnostic
workflow enables this feature only for that ARMv7/API-22 library build. It is
not inferred from generic Android 32-bit architecture, pointer width or a
runtime GPU query; desktop and modern Android ABI feature selection retain the
normal policy. On Android5 the native shader loader refuses material stages
that require LabPBR. On modern profiles, a runtime-discovered material stage
records its requirement on Game and the next explicit load policy includes
LabPBR without a process-global flag.

The 2 MiB block texture array budget is only the finished sprite array limit;
it does not bound PNG decode peak. The separate 2 MiB per-image scratch and
8 MiB cumulative normalized-frame limits constrain those decode allocations.
During finalization, the loader retains native frames while creating resized
frame copies; the separate 4 MiB resampled-frame cap bounds that additional
allocation before it begins.
The animation mip-chain consumer propagates resampling errors and leaves only
the affected sprite static; it marks a layer animated only after its chains
were successfully constructed.
The native GLES2 2 MiB packed-atlas limit and 68 MiB + 1 KiB materialization
peak remain separate handoff limits and are not added to or substituted for
the sprite decode limits. These bounds still do not prove a 1-GiB whole-process
memory ceiling. Launcher worker/cache settings, LOD distance, render scale and
upload pacing remain candidates pending measurements on the target device.

The Android5 reload gate is a build-profile guarantee for the API-22 ARMv7
target, not a runtime renderer-capability probe. The current Game path still
uses its existing renderer selection; the standalone native GLES2 diagnostic
Runtime is not evidence that a live Game GLES2 backend is selected. The gate
therefore conservatively disables resource-pack reload throughout this
explicit low-memory build profile, before any replacement assets are staged.

### 18.3.1 Backend-neutral Android display scaling

`renderer-display-backend.py` moves the shared Android `display::apply` helper
behind `GameRendererBackend`: it checks `RenderBackend::is_suspended`, reads
the current dimensions through `GameRendererBackend::screen_size`, updates the
window render size, and dispatches `RenderBackend::resize`. The helper no longer
reads `Renderer.config`, `Renderer.suspended`, or a concrete WGPU `Renderer`,
and it does not create, suspend, release, or recreate EGL objects.

The Game touch/display path, Launcher, and Loading all use the same helper.
Their previous error behavior is preserved: Game and Launcher reset the scale
and report the error, while Loading remains best-effort. `check_android5_display_backend.py`
checks the three callsites, None guards, capability-only dispatch and absence
of WGPU/EGL lifecycle access; `test_android5_display_backend_patcher.py`
checks idempotence and the caller policies.

This is only a backend-neutral service migration. It does not replace
`Game.renderer`, select the native GLES2 Game backend, or remove the existing
fail-closed Loading-to-Game handoff. The render-scale range above remains a
device-tuning candidate, not a validated Philips QM152E setting.

### 18.4 Required memory acceptance test

Measure and record at least:

1. Cold launch to title screen, including peak during resource decode.
2. New world creation and first chunk radius.
3. Sustained movement through new chunks with the worker queue full.
4. Dimension change and old-section eviction.
5. Join a server with no resource pack, then with a resource pack enabled
   before join, then with a pack enabled after join.
6. HUD atlas updates, skin/map changes and animated textures.
7. Pause/menu open and close with all blur/post features disabled.
8. Background/resume and EGL context recreation.
9. Repeated world entry/exit to detect retained cache growth.

Record Java heap, native heap, total PSS, peak RSS, GL texture bytes where
available, terrain VBO bytes, atlas bytes, cache bytes, worker queue depth,
allocation failures and frame-time percentiles. Acceptance requires no OOM,
no texture corruption, no stale EGL objects, no unbounded growth after repeated
world transitions, and enough reserved headroom for Android system services.


## 19. Terrain streaming and mesh conversion: exact data contract and losses

Pinned sources:
- `crates/horizon-client-render/src/mesher.rs`
- `crates/horizon-client-render/src/streaming.rs`
- `crates/horizon-client-render/src/chunk.rs`
- `crates/horizon-client-render/src/gfx/resident.rs`
- Current branch `horizon_terrain_adapter.h/.cpp`,
  `gles2_terrain_renderer.h/.cpp` and `horizon_gles2_bridge.h`.

### 19.1 Upstream CPU mesh formats

Upstream `TerrainVertex` is exactly 24 bytes:
position `[f32;3]`, UV `[u16;2]`, layer `u16`, light `u16`,
colour `u32`. UVs use `UV_STEPS=32768`; distant LOD tiled UVs use
`TILED_UV_STEPS=32`. The high layer bit is `OPAQUE_LAYER`; the packed
colour alpha carries both emission tier and fluid-face metadata.

Upstream entity `Vertex` is a different format: float position/UV, layer,
colour, light, normal and glint UV. It must not be reinterpreted as a terrain
vertex.

### 19.2 Upstream SectionMesh fields that must survive upload

| Field | Meaning | Current GLES2 bridge status |
|---|---|---|
| `solid` | Solid/cutout terrain vertices | Present as a separate upload slice. |
| `sides` | Per-face sorted ranges for back-face/eye culling | Optional first/count ranges exist; the no-range upload path loses this optimization. |
| `translucent` | Translucent terrain vertices | Present as a separate upload slice. |
| `visibility: u64` | Six-face VisGraph connectivity (36 directional connections) | Not present in the current C ABI upload arguments; native cave culling cannot reproduce upstream graph without it. |
| `block_entities` | World position and state ID for block-entity renderers | Not present in the terrain upload ABI; must be forwarded to the Game/block-entity renderer separately. |
| `lights` | World position and state ID of light-emitting blocks | Not present in the terrain upload ABI; required for pack block-light extraction. |
| `sprite_layers` | Compact list of atlas layers used by the section | Not present in the C ABI; needed for animated atlas-layer activity and cache invalidation. |
| `bounds` | Tight local AABB of actual mesh geometry | Not present in the current section upload ABI; fallback full-section bounds are less precise and can increase overdraw. |
| `keep` | Retain old far mesh while clipped replacements fade in | Not represented by a terrain section upload flag; LOD replacement semantics must remain separate. |

The current C ABI upload takes key, solid vertices, translucent vertices
and optional solid-side ranges. It does not carry the complete SectionMesh.
Consequently, successful VBO upload is not evidence that section semantics
were migrated.

### 19.3 Current CPU conversion expansion and memory impact

The current C++ adapter validates the source 24-byte vertex layout, converts
each four-vertex quad into six triangle-list vertices, and expands each output
vertex to the 60-byte `Gles2TerrainVertex` layout. Per quad this is:

- Upstream input: 4 × 24 = 96 bytes.
- GLES2 converted output: 6 × 60 = 360 bytes.
- Conversion ratio: 3.75× the source quad bytes, before temporary vector
  capacity, VBO allocation and retained source mesh memory.

The expansion is correct for the current non-indexed triangle draw path, but
is a major peak-RAM and GPU-buffer cost on a 1-GiB device. The next terrain
optimization audit must compare:
1. indexed quad draw (four vertices plus six 16-bit indices),
2. a compact terrain-specific GLES2 vertex layout that avoids repeating
   per-sprite atlas origin/scale on every vertex,
3. per-section atlas layer/material metadata rather than a 60-byte expanded
   vertex, and
4. bounded conversion scratch reused across uploads rather than allocating
   two new `std::vector<Gles2TerrainVertex>` buffers for each section.

Do not change this layout until visual parity tests cover UV seams, atlas
gutter, cutout alpha, fluid faces, emission and translucent blending.

### 19.4 Required terrain pipeline ownership

The implementation must preserve this sequence:

1. World/section mutation increments the correct column/section revision.
2. Streaming snapshots immutable chunk/biome/light data for worker meshing.
3. Worker mesh carries sequence/revision so stale results are discarded.
4. Mesh includes both terrain vertex groups and all SectionMesh metadata.
5. Upload queue applies per-frame byte/time/count budgets on the EGL owner
   thread; a failed upload remains pending and must not evict the previous
   resident mesh.
6. Native section store atomically swaps the new solid/translucent buffers,
   metadata and upload timestamp.
7. Resident visibility uses tight bounds, frustum, distance and cave graph.
8. Solid/cutout draws preserve side ranges and material split; translucent
   draws preserve upstream sort/blend/depth policy.
9. Eviction and dimension-layout changes are generation-safe and retryable.
10. Context loss invalidates GPU handles but retains only bounded CPU recovery
    data; resources are re-uploaded before the next frame.

The current adapter has a terrain data conversion and native VBO store, but
this entire pipeline is not yet demonstrated end-to-end for a Game-owned
GLES2 Runtime.


## 20. Exact upstream frame preparation and render-pass dependency graph

Pinned source: `crates/horizon-client-render/src/gfx.rs`, especially
`draw_frame` (5810 onward). This graph records the order and dependencies
that a GLES2 frame scheduler must preserve. It is not a claim that the native
renderer already implements these passes.

### 20.1 Pre-pass transaction (before any world clear)

1. Trim/compact GPU arena, sorted indices and flat cache; abort if suspended.
2. Configure/recover surface and acquire it. Timeout/occluded/outdated/lost/
   validation states skip or recreate rather than drawing into an invalid
   target. GLES2 must map EGL_BAD_SURFACE, EGL_CONTEXT_LOST, zero-size and
   swap failure into explicit frame outcomes.
3. Select window/offscreen/HDR/scaled target. Screenshot and Android frame
   scaling can introduce extra colour/depth targets.
4. Handle menu-blur cached path as an early-return frame: HUD prepare/draw,
   cached blur blit, atlas uploads, present. This path does not run the world
   passes and therefore needs its own parity tests.
5. Start GPU timing only when supported; animate HUD sprites; update lightmap.
6. Build camera views, projection, TAA jitter, title panorama, fog and sky
   globals; derive hand and crosshair projections separately.
7. Build primary and mirror frusta; calculate camera section, water mirror,
   cave culling, fog-cull radius and section visibility.
8. Build LOD visibility and shadow-camera visibility; sort LODs and shadow
   sections by their required distance/light order.
9. Build active animated sprite-layer mask from visible terrain, LOD and
   shadow lists; update atlas animation before drawing.
10. Compute section fade from first-upload timestamps and LOD fade state;
    build section-instance records and ordered draw lists.
11. Prepare debug lines, weather, selection outline, entity material batches,
    clouds, lightning, glowing outline, stars, End sky, celestial geometry,
    world border, screen effects and HUD vertices.
12. Stage every upload before the first render pass. If upload/validation
    fails, preserve old resident resources and do not partially present.

### 20.2 World pass graph

| Order | Pass / operation | Inputs and dependency | GLES2 migration requirement |
|---:|---|---|---|
| 0 | Optional shader-pack sky/shadow prepasses | Pack-specific frame and shadow camera | Reject packs until the exact program/resource graph is supported. |
| 1 | Shadow-map solid terrain | Shadow-visible sections, light frustum, section visibility/fade | No native equivalent yet; reject native/pack shadow feature explicitly. |
| 2 | Sky clear and title panorama | Sky/dimension state, title yaw/pitch, panorama cube | Clear policy differs for title, End sky, underwater and blocked sky. |
| 3 | Stars and celestial sky | Star rotation/brightness, celestial quads, End sky sprites | Must preserve dimension-specific order and depth behavior. |
| 4 | Water mirror target | Mirrored camera/frustum, terrain, entities and sky | Requires offscreen colour/depth target and reflection sampling; reject if no complete mirror pipeline. |
| 5 | Material pre-terrain copies | Opaque colour/depth snapshots | Shader-pack material stage only; not equivalent to ordinary alpha blend. |
| 6 | Solid terrain phase 1 | Frustum, cave visibility, side ranges, solid/cutout, depth | GLES2 terrain currently handles only a subset; preserve phase order and alpha cutoff. |
| 7 | Occlusion query/phase 2 | Depth from phase 1 and visibility result | GLES2 CPU fallback must be conservative; no stale graph result may hide newly visible sections. |
| 8 | Stars/sky at far depth | Existing depth buffer and dimension rules | Must not overwrite terrain depth or appear over opaque world geometry. |
| 9 | Water mask | Boat/water-mask entity quads | Depth-only mask before translucent terrain; ordinary alpha draw is wrong. |
| 10 | Lightning and debug-depth lines | Lightning bolts, debug lines with depth | Frame field 32 uses the GLES2 triangle line renderer with vanilla GEQUAL/fog; lightning remains unsupported. |
| 11 | Material opaque copies / deferred pack stage | Opaque colour/depth after solid terrain | Feature-gated pack path only. |
| 12 | Translucent terrain | Sorted translucent section ranges and correct depth policy | Back-to-front; no depth writes where upstream disables them; preserve water/glass order. |
| 13 | OIT accumulation/transmittance/composite | Entity, terrain, clouds and feature OIT lists | Unsupported unless every target, blend equation and composite stage exists. |
| 14 | Entity material groups | Ordinary, text, crack, translucent crack, water mask, swirl, shadow, translucent particle/item and OIT | Separate ordered runs; no flattening to one generic entity shader. |
| 15 | Weather/clouds/border | Weather vertices/time, cloud mesh, border transforms | Their relative order and blend/depth states are distinct. |
| 16 | Translucent particles after translucent terrain | Particle quads with depth writes | Explicitly after translucent terrain so they do not hide glass/water behind them. |
| 17 | Hand and first-person items | Hand projection/FOV, bob pose, glint, overlays | Separate projection; do not use world camera projection. |
| 18 | Glowing entity outline | Glow mask, Sobel, blur X/Y, composite | Multi-target memory and pass graph; unsupported until implemented. |
| 19 | Debug lines on top, crosshair and 3D HUD | Separate no-depth/hand projection, GUI state | Frame fields 33/34 use the GLES2 triangle line renderer; the remaining 3D HUD stays separate. |
| 20 | Screen effects and post chain | Frame screen quads, pack post, native post, TAA/FXAA | Each effect requires target ownership and deterministic order. |
| 21 | Final LDR/HDR/frame-scale/readback/present | Target conversion, optional screenshot, Android surface | LDR GLES2 fallback must be explicit; handle swap failure/context loss. |

The exact sub-order of shader-pack-specific passes is program-dependent; a
generic GLES2 backend must not pretend to support unknown pack passes. The
safe initial feature set is a documented vanilla subset with unsupported
Frame flags rejected before the first clear.

### 20.3 Resource/target lifetime rules

- A pass may read a target only after the producing pass has completed.
- A depth copy used by translucent/material/OIT stages must represent the
  solid pass that actually ran, not a previous frame.
- Mirror, outline, blur, TAA, screenshot and post targets are separately
  budgeted; lazily allocated targets must be released on feature disable,
  resize and context loss.
- FBO completeness and texture format support must be checked at allocation.
- If a target allocation fails, either select a predeclared lower tier before
  frame begin or reject the feature; never continue with an incomplete FBO.
- Every target is tagged with surface generation, size, format and feature
  owner; stale-generation objects cannot be bound after EGL recreation.

## 21. Entity, item, particle and material conversion ledger

Pinned source: `gfx/entity_batch.rs` and `gfx.rs::draw_frame`.

### 21.1 Ten upstream material groups and exact ordering

| Group index | Overlay / class | Required draw semantics |
|---:|---|---|
| 0 | Ordinary entity quads | Standard entity lighting, atlas sampling, depth and blend. |
| 1 | World text / polygon offset (35) | Depth bias toward camera; not ordinary entity depth. |
| 2 | Breaking cracks (11) | Crack atlas and overlay blend. |
| 3 | Translucent breaking cracks (12) | Separate alpha/depth behavior. |
| 4 | Boat water mask (13) | Depth-only mask before translucent terrain. |
| 5 | Energy swirl (34) | Scrolled UV; light bytes encode sprite origin and colour encodes size. |
| 6 | Entity shadows (14) | Shadow-specific alpha and world placement. |
| 7 | Translucent particles (15) | Draw after translucent terrain with depth writes as upstream requires. |
| 8 | Translucent items (32) and glint items (33) | No-depth-write translucent item pass; preserve glint UV/phase. |
| 9 | OIT entity marker (`1 << 24`) | Only with full OIT; includes translucent/emissive/eyes/breeze render types. |

Additional streams are not members of those ten groups and must remain distinct:
additive quads, first-person hand, see-through text, shadow-only entity quads,
glowing entity mask, lightning, weather, clouds and celestial quads.

### 21.2 Vertex and batch invariants

- Entity `Vertex` is not the 24-byte terrain `TerrainVertex`; it carries
  position, float UV, layer/overlay, colour, light, normal and glint UV.
- Entity grouping is by consecutive runs, preserving run order inside each
  material; a material migration must preserve the original per-run order.
- HDR tier bits occupy the high layer bits and must survive material routing.
- OIT uses bit 24 only when improved transparency is enabled; otherwise the
  bit is ignored and the quad remains in the normal material path.
- Additive dragon-eye quads can be moved into OIT group 9 with normal removed
  and the additive overlay stripped; all other additive quads remain additive.
- Shadow-only quads are appended at the combined buffer tail for pack shadow
  rendering and must not leak into ordinary entity rendering.
- Entity spans identify which pack programs consume each entity range; when a
  pack handles entities, those spans are excluded from Horizon's own draw.

### 21.3 Required entity migration files and tests

The GLES2 replacement needs independent CPU batch conversion and GL draw
modules, rather than extending the terrain VBO struct:
`entity_vertex.rs`, `entity_batch.rs`, `entity_materials.rs`,
`entity_renderer.cpp` and versioned entity span descriptors in the Frame ABI.
Tests must cover all ten groups, mixed runs, empty runs, tier bits, OIT on/off,
additive eyes, shadow-only tail, glint, see-through text, water mask and
translucent particles after terrain. Pixel/ordering fixtures must compare
against the pinned upstream behavior. Until that passes, any non-empty
`entities`, `additive`, `hand`, `see_through`, `shadow_only` or
`glowing` list must cause a pre-clear unsupported-feature error unless its
specific pass is implemented.

### 21.4 Beacon beam overlay 6 — implemented subset (2026-12-20)

Pinned `block_entity_render.rs::beam` emits both the rotating solid beam and
the translucent glow as ordinary entity quads with `layer = 6`. The low u16 of
`Vertex::light` stores the quantized atlas V origin and the high u16 stores the
quantized sprite V height; the source UV's V coordinate scrolls beyond the
sprite, so the entity shader wraps it with
`origin + fract(v) * height`. The solid quad colour uses alpha 255 while the
glow uses alpha 32. In the pinned `entity.wgsl`, overlay 6 is unlit and the
sampled atlas texel is multiplied by the interpolated vertex colour, preserving
that glow alpha for the ordinary entity blend.

The GLES2 default entity batch now admits overlay 6. Before `begin_frame`, the
native preflight validates complete uniform quads, a nonzero packed V height,
an in-range origin-plus-height, identical packed metadata and colour across
each quad, and zero normals. The converter keeps the two packed u16 values in
the spare glint-UV attribute (no ninth GLES2 vertex attribute), clears the
lightmap and normal slots, and preserves the original RGBA8 vertex colour.
The fragment shader uses the exact WGPU fract-based V wrap before atlas
sampling, treats the beam as unlit, and preserves `v_color.a` for overlay 6
only; other direct-UV entity materials continue to normalize their packed
alpha flags to one. The solid and glow remain in the upstream default entity
group/order; HDR tiers, OIT and shader-pack entity spans are not enabled.

The generated-source checker now compares the pinned WGPU wrap and colour
multiplication, checks the GLES2 preflight/converter/filter/shader route, and
runs a numeric UV-wrap oracle. The Rust converter fixture covers the 0.25/0.5
packed V range, normalized spare-attribute values, zeroed light/normal slots,
the glow alpha byte 32, and malformed mixed/empty/out-of-range metadata. The
diagnostic workflow explicitly runs this Rust test on the host and the existing
embedded-shader GLSL ES 1.00 checks. The local Windows host cannot execute the
Cargo test because its MSVC linker/Windows SDK is unavailable; no Rust test or
GLSL compile result is claimed until CI completes.

## 22. HUD, atlas, animation and resource-pack lifecycle

### 22.1 HUD contract

Upstream HUD preparation stages atlas patches, dynamic vertex data and
uniforms before drawing. The renderer also supports a split draw range for
menu blur, pack text and normal GUI. The GLES2 implementation must preserve:

- dynamic font/glyph patches and bounds validation;
- GUI scale, window scale, screenshot zoom and Android content rectangle;
- per-run blend/depth states and vertex order;
- crosshair, hotbar, screens, menus, tooltips, item icons, maps and text;
- End portal and crumbling sprite effects;
- glint alpha/ticks and animated atlas layers;
- menu blur cache invalidation when radius, target size, world or surface
  generation changes.

### 22.2 Sprite animation contract

Upstream animation uses tick-based frame sampling and optional interpolation
in thousandths between current and next frames. Only visible section/LOD/
shadow sprite layers are marked active when culling is enabled. GLES2 has no
compute stage, so the accepted replacement is a bounded CPU patch list:
calculate only changed frames, blend into reusable scratch, merge adjacent
atlas rectangles where safe, and upload under the same per-frame byte/time
budget as other texture updates. Animation state advances only after the
corresponding patch is accepted; a failed upload must be retried without
skipping frames.

### 22.3 Resource-pack lifecycle cases

The native atlas and terrain resources must be keyed by resource generation,
not just texture dimensions. Acceptance fixtures must cover:

1. Enter world with vanilla resources.
2. Join server with no pack.
3. Enable a server pack before joining.
4. Enable a pack after joining.
5. Replace pack while world remains loaded.
6. Disconnect while pack download/decode/upload is pending.
7. Dimension change while a pack is active.
8. EGL context loss while pack atlas upload is pending.
9. Return to vanilla resources and verify old pack textures are not reused.

The known regression where enabling a server pack before joining can leave
some server textures missing must be a dedicated negative/positive fixture.
It is not sufficient to validate only that the terrain shader compiles or
that vanilla atlas upload succeeds.

## 23. EGL ownership, API-22 lifecycle and device acceptance

### 23.1 Single-owner rule

Exactly one event-thread owner may create, bind, mutate or destroy the EGL
context, surface, GL program, texture, buffer, framebuffer and query objects.
Worker threads may decode PNGs, parse resource metadata and mesh immutable
CPU snapshots, but may not call GLES2 or retain raw GL object names. All
cross-thread requests are immutable CPU descriptors with generation numbers.

### 23.2 Lifecycle state machine

| State/event | Required behavior | Forbidden behavior |
|---|---|---|
| No surface / initial open | Create display/config/context/surface on owner thread; query GLES version/extensions; compile/link baseline shaders; validate FBOs. | Creating GL objects from worker thread. |
| Resume / surface available | Attach native window, create or recreate EGL surface, query physical/content size, increment surface generation. | Reusing surface-sized targets from old generation. |
| Resize / content rect change | Update viewport and projection; recreate only size-dependent targets; retain reusable world buffers. | Full world reload for ordinary resize. |
| Pause / surface lost | Stop frame submission, release EGLSurface, retain CPU state and bounded recoverable world resources. | Calling GL after context/surface is invalid. |
| EGL_CONTEXT_LOST | Invalidate every GL name and target, recreate context, increment context generation, re-upload from bounded CPU recovery state. | Deleting stale names in the new context or presenting old-generation FBOs. |
| Destroy / exit | Drain owner-thread GL commands, release objects, destroy surface/context/display in order. | Cross-thread teardown or blocking forever on a worker. |
| Allocation/FBO failure | Return typed error; preserve old world state where possible; lower quality only via explicit predeclared tier. | Continue with incomplete framebuffer or partially swapped buffers. |

### 23.3 Philips QM152E / Mali-450 acceptance matrix

The project must not claim device support from desktop EGL or emulator-only
results. Record actual device model, Android build, EGL vendor/version,
GL_RENDERER, GL_VERSION, extension string, maximum texture size, max vertex
attributes, framebuffer formats, precision range and available memory.

Required tests:
- API-22 ARMv7 install, cold launch, title, world creation and exit.
- GLSL ES 1.00 compile/link for every enabled shader variant.
- Terrain solid/cutout/translucent, water, glass, animated texture, lightmap,
  fog, entities, items, particles, weather, sky, End and HUD.
- Server resource-pack timing cases in §22.3.
- Pause/resume, orientation/size change, surface destruction and context loss.
- 30-minute movement through new chunks, dimension travel and repeated world
  enter/exit.
- Peak PSS/RSS, GL allocation estimates, VBO bytes, queue depth, upload bytes,
  frame-time p50/p95/p99 and dropped-frame count.
- No crash, OOM, missing textures, stale GL names, corrupted atlas, unbounded
  memory growth or silent omission of unsupported frame features.

A test report must attach raw logs, screenshots, GL capability dump, memory
trace, source commit and APK SHA-256. Until a real QM152E report exists, the
target-device acceptance item remains open even if all static checks pass.

## 24. Final audit-to-implementation handoff checklist

The audit is ready to drive implementation only when every row below has a
named source anchor, replacement owner, patcher, verifier and acceptance test.
This section is the explicit closure checklist; unchecked rows are real audit
gaps, not implied approvals.

| Workstream | Required concrete artifact | Closure condition |
|---|---|---|
| Game/Launcher ownership | Full field/method access ledger and desktop/Android selection proof | No Android Game/Launcher direct WGPU renderer field or device access remains. |
| Frame ABI | C/Rust v1 headers, exact size/alignment/offset assertions, slice element layouts and lifetime rules | Rust and C++ independently verify every offset, stride, enum and overflow case. |
| Pass graph | Per-pass input/output descriptor, target lifetime, state and order table | Every Frame field consumed or rejected before clear; all enabled passes have fixtures. |
| Terrain | Full SectionMesh descriptor, metadata bridge, upload queue, resident eviction and retry | No lost visibility/block-entity/light/sprite/bounds/keep metadata; context recovery proven. |
| Entity | Independent vertex ABI, ten material groups, spans, draw order and shaders | Positive/negative tests for every group and unsupported overlay. |
| Shader coverage | 24-module entrypoint/binding/state mapping plus GLES2 source and compile tests | All enabled variants compile/link/run; unsupported variants rejected by capability. |
| HUD/UI | Atlas patch, animation, screens/menu/text/crosshair/hotbar and transitions | Pixel fixtures and resize/context-loss tests pass. |
| Effects | Sky, fog, lightmap, water, weather, lightning, border, outline and post | Each feature has an explicit implementation or typed rejection. |
| Memory | Byte ownership/budget ledger for Java/native/CPU/GPU/driver and scratch | Measured peak PSS/RSS on target device within budget with headroom. |
| EGL | Owner-thread state machine, generation invalidation and failure recovery | Context/surface loss stress passes on API 22/Mali-450. |
| Build integration | Deterministic patchers, idempotence, clean checkout and fail-closed workflow | All patchers apply twice cleanly; tests pass; live gate only opens on full support. |
| Runtime acceptance | Device matrix and reproducible evidence bundle | QM152E report and artifact hashes attached; no diagnostic probe represented as game. |

No APK build or device test has been performed as part of this audit update.
The sections above complete the source-level render, material, HUD, resource
lifecycle and EGL inventories. They do not close implementation acceptance:
ABI code, backend code, shader ports, patcher suite, target-device evidence and
the live integration gate remain explicit work items.


## 25. Proposed interface decisions: ABI, Frame dispatch and shader ownership

This section closes architecture choices that were previously left to
implementation time. It is a source-level contract, not a claim that the ABI
or every pass is already implemented.

### 25.1 Rust/C ABI v1

Do not pass Rust references, Vec, String, trait objects, implicit-layout
enums, bool, usize, closures or GPU handles through C. All frame data is
borrowed only for one synchronous call; C++ must copy anything it retains.
C++ never frees Rust pointers and never stores a pointer into Frame.

The proposed ABI-v1 descriptor packet is:
- PavoSliceV1: data pointer, element_count u32, element_stride u32,
  element_type u32. ARMv7 layout: size 16, align 4, offsets 0/4/8/12.
- PavoFrameFieldV1: field_id u32, value_type u32, PavoSliceV1 payload.
  ARMv7 layout: size 24, align 4, offsets 0/4/8/12/16/20.
- PavoGles2FrameV1: struct_size u32, abi_version u32,
  window_generation u32, frame_id u64, drawable_width u32,
  drawable_height u32, field_count u32, frame_flags u32,
  fields pointer. ARMv7 offsets 0/4/8/16/24/28/32/36/40,
  size 48, alignment 8.
- ABI version is exactly 1. Fields are sorted by field_id. Duplicate IDs,
  unknown required IDs, invalid types, stale generations, zero dimensions,
  misaligned pointers, missing required fields, overflow in count*stride,
  and non-finite required floats reject before clear or GL mutation.
- A zero-length slice carries no readable elements. A non-empty slice needs
  non-null data, nonzero stride, and checked byte length within UINT32_MAX
  and SIZE_MAX. C++ copies retained payloads into bounded owned memory.
- Rust and C++ must independently assert sizeof, alignof and offsetof in the
  ARMv7 build. The 32-bit target, not desktop x64, is authoritative.

This packet is the selected design proposal over a monolithic struct with dozens of pointer members:
it permits additive optional fields while preserving stable field identity.
Field IDs and value types are frozen for ABI v1; a semantic/layout change
requires ABI v2. The exact upstream Rust source type for each Frame field and its nested payload records is recorded in
`patches/horizon-078/android5-frame-v1-source-schema.json`;
`tools/check_android5_frame_source_schema.py` verifies all 71 Frame fields
and the nested payload record/enum declarations against the pinned upstream
checkout. The serializer, C header and paired ARMv7 layout assertions still
need implementation before ABI v1 can be frozen.

### 25.2 Exact pinned Frame source schema and dispatch (71 fields)

The authoritative declaration is
`crates/horizon-client-render/src/gfx.rs`, pinned upstream commit
`68a2c4dd1b9a9e511ad3758a79ab772b6f9e5b29`, lines 451–601.
The exact Rust types below are copied from that declaration. This table
supersedes any earlier inferred/grouped type descriptions. The ABI encoder
must serialize values field-by-field; it must never cast a Rust Frame,
glam type, Vec, Option, enum or reference to a C struct.

| # | Field | Exact Rust source type | ABI v1 wire representation | GLES2 owner / rule |
|---:|---|---|---|---|
| 1 | camera | DVec3 | F64[3] | Camera origin; preserve f64 until camera-relative conversion |
| 2 | yaw | f32 | F32 | Camera orientation |
| 3 | pitch | f32 | F32 | Camera orientation |
| 4 | fov_degrees | f32 | F32 | World projection |
| 5 | eye | DVec3 | F64[3] | Eye position; preserve f64 |
| 6 | eye_rotation | [f32; 2] | F32[2] | Yaw/pitch pair; not quaternion |
| 7 | first_person | bool | BOOL32 | Camera mode |
| 8 | bob | Mat4 | F32[16], column-major | World projection transform; serialize matrix columns explicitly |
| 9 | spin | Mat4 | F32[16], column-major | World projection transform; excluded from hand projection |
| 10 | sky | Sky | SKY_V1 record | Environment sky record: sky_color[3], fog_color[3], sky_light_factor, sky_light_color[3], block_light_tint[3], ambient_light_color[3], sun_angle, moon_angle, star_angle, star_brightness, sunrise_color[4], cloud_color[4], sky_light_level, fog_start, fog_end, cloud_fog_end (all F32) |
| 11 | shadow_scene_revision | (u64, u64) | U64[2] | Shadow cache invalidation key |
| 12 | shadow_cache | bool | BOOL32 | Reject true until equivalent cache exists |
| 13 | distance | f32 | F32 | Fog/render distance |
| 14 | detail_distance | f32 | F32 | Full-detail terrain/LOD boundary |
| 15 | distant_terrain | bool | BOOL32 | Reject true until distant LOD path exists |
| 16 | depth_far | f32 | F32 | Projection far plane |
| 17 | underwater | bool | BOOL32 | Fog/lightmap state |
| 18 | water_plane | Option<f32> | OPTIONAL_F32 | Reject Some until water mirror pass exists |
| 19 | cave_culling | bool | BOOL32 | Reject true until VisGraph-equivalent graph is connected |
| 20 | title | bool | BOOL32 | Reject true until panorama/title pass exists |
| 21 | sky_blocked | bool | BOOL32 | Sky clear/pass selection |
| 22 | skybox | bool | BOOL32 | Dimension skybox state |
| 23 | end_sky | bool | BOOL32 | Reject true until End sky pass exists |
| 24 | end_sky_sprite | Option<[f32; 4]> | OPTIONAL_F32[4] | Reject Some until End atlas pass exists |
| 25 | environment_fog | Option<(f32, f32)> | OPTIONAL_F32[2] | Fog parameters |
| 26 | water_fog | [f32; 3] | F32[3] | Water fog colour |
| 27 | fog | Option<crate::fog::FogData> | OPTIONAL_FOG_V1 | FogData record: color[4], environmental_start/end, render_distance_start/end, sky_end, cloud_end |
| 28 | dark_disc | bool | BOOL32 | Vanilla dark-disc pass in the GLES2 sky renderer |
| 29 | outline | Vec<[f64; 6]> | SLICE_F64[6] | World outline line segments; bounded CPU line pass |
| 30 | outline_after_terrain | bool | BOOL32 | Outline ordering |
| 31 | outline_high_contrast | bool | BOOL32 | Black 7px underlay plus teal primary outline |
| 32 | debug_lines | &'a [[f32; 8]] | SLICE_F32[8] | Depth-tested debug line pass |
| 33 | debug_lines_on_top | &'a [[f32; 8]] | SLICE_F32[8] | Overlay debug line pass |
| 34 | debug_crosshair | &'a [[f32; 8]] | SLICE_F32[8] | No-fog hand projection; drawn after world and the supported hand pass, before HUD |
| 35 | hud | &'a HudBatch | HUD_BATCH_V1 | Dedicated HUD record, vertices/patches/blend runs/end portal/time/blur index |
| 36 | glint_alpha | f32 | F32 | Item/entity glint strength |
| 37 | glint_ticks | f32 | F32 | Glint phase clock |
| 38 | nether_lighting | bool | BOOL32 | Entity/cardinal lighting mode |
| 39 | entities | &'a [Vertex] | ENTITY_VERTEX_SLICE | Entity material stream; preserve order |
| 40 | glowing | &'a [Vertex] | ENTITY_VERTEX_SLICE | Separate glow silhouette stream; reject non-empty initially |
| 41 | entity_spans | &'a [pack_draw::EntitySpan] | ENTITY_SPAN_SLICE | Pack ownership/stage spans; reject non-empty while packs unsupported |
| 42 | weather | &'a [crate::weather::Vertex] | WEATHER_VERTEX_SLICE | Consumed by the vanilla rain/snow GLES2 pass; each vertex samples the current lightmap after applying field-44 dynamic block light |
| 43 | weather_time | crate::weather::Time | WEATHER_TIME_V1 | Consumed by the vanilla rain/snow phase decoder; values: F32[4] |
| 44 | dynamic_lights | &'a [[f32; 4]] | SLICE_F32[4] | Bounded nearest-first dynamic light list; consumed by terrain vertex uniforms, entity vertices and per-vertex weather lightmap sampling |
| 45 | colored_lights | &'a [crate::dynamic_light::Colored] | COLORED_LIGHT_SLICE | Each Colored = [[f32; 4]; 2], stride 32, max_count 16; bounded Rust decoder, C++ Frame validator and fixed native arrays feed cached terrain/ordinary-entity/entity-shadow shader uniforms |
| 46 | emissive_layers | &'a [[u32; 4]] | SLICE_U32[4] | Required-empty-legal, stride 16, max_count 32; records `[base, overlay, 0, 0]` are sorted/validated before clear and applied to solid/cutout terrain via fixed cached vertex uniforms; translucent terrain is unchanged |
| 47 | clouds | Option<crate::clouds::Input<'a>> | OPTIONAL_CLOUDS_V1 | Explicit texture dimensions/bitset, uv, camera DVec3, time i64, partial_tick f64, range i32, fast bool, color[4]; reject Some initially |
| 48 | lightning | lightning::Input<'a> | LIGHTNING_INPUT_V1 | Bolt slice (at F64[3], seed i64) plus uv F32[2]; reject non-empty bolt list initially |
| 49 | additive | &'a [Vertex] | ENTITY_VERTEX_SLICE | Additive material stream; reject non-empty initially |
| 50 | see_through | &'a [Vertex] | ENTITY_VERTEX_SLICE | Depth-disabled text stream; reject non-empty initially |
| 51 | shadow_only | &'a [Vertex] | ENTITY_VERTEX_SLICE | Inert for vanilla without a native pack shadow pass; active pack inputs remain rejected by field57 before clear |
| 52 | celestial | &'a [Vertex] | ENTITY_VERTEX_SLICE | Daytime Overworld sun/moon and End flash use the shared celestial shader after their respective backgrounds; overlay 2, supported tier values, zero normals, no OIT/reserved bits and normalized UVs. |
| 53 | stars | Option<(Mat4, f32)> | OPTIONAL_STARS_V1 | F32[16] matrix + brightness F32; reject Some initially |
| 54 | hand | &'a [Vertex] | ENTITY_VERTEX_SLICE | Validated first-person hand/item stream; supported vanilla entity/glint overlays are drawn after see-through text |
| 55 | hand_fov_degrees | f32 | F32 | Dedicated hand projection FOV; validated and consumed with bob/view; unsupported hand material classes remain rejected |
| 56 | screen | &'a [crate::screen_effects::ScreenQuad] | SCREEN_QUAD_SLICE | Consumed as at most 256 200-byte Frame v1 quads by the shared-HudAtlas GLES2 screen pass; clip-space positions, alpha/vignette blend, nearest/linear and clamp/repeat sampling are preserved. |
| 57 | pack | pack_uniforms::PackInputs | PACK_INPUTS_V1 | Exact PackInputs record; reject enabled/non-default shader-pack inputs until pack backend |
| 58 | border | Option<BorderDraw> | OPTIONAL_BORDER_V1 | 16 BorderVertex[5], rebuilt bool, BorderTransforms, side index slice; reject Some initially |
| 59 | game_time | f32 | F32 | Frame clock |
| 60 | shader_game_time | f32 | F32 | Shader-pack day fraction |
| 61 | end_portal_sprites | [[f32; 4]; 2] | F32[8] | End portal atlas rects; reject non-default portal use until pass exists |
| 62 | crumbling_sprite | [f32; 4] | F32[4] | Block-breaking atlas rect |
| 63 | ticks | u64 | U64 | Tick clock |
| 64 | darkness | (f32, f32) | F32[2] | Lightmap darkness parameters |
| 65 | night_vision | f32 | F32 | Lightmap night vision |
| 66 | block_flicker | f32 | F32 | Lightmap torch flicker |
| 67 | boss_darken | f32 | F32 | Boss overlay darkening |
| 68 | menu_blur | Option<f32> | OPTIONAL_F32 | Reject Some until blur target graph exists |
| 69 | menu_blur_cache | bool | BOOL32 | Reject true until generation-keyed blur cache exists |
| 70 | chunk_fade | f32 | F32 | Reject nonzero until upload timestamps and fade shader exist |
| 71 | post_effects | crate::post_chain::Request<'a> | POST_REQUEST_V1 | Ordered effect IDs, resource-root identifier, blur radius, Globals; reject non-empty effects |

#### Nested records required by the Frame ABI

The following are not opaque Rust memory blobs. They must be encoded as
explicit little-endian scalar fields and bounded slices:

- `FogData` (fog.rs): color F32[4], environmental_start/end,
  render_distance_start/end, sky_end, cloud_end (six F32 values).
- `HudBatch` (hud.rs): HudVertex slice; scale/width/height; bounded glyph
  Patch records (x/y/width/height/RGBA byte slice); ordered Blend runs
  (start/end + tagged Blend payload); EndPortalFill (sprites F32[8],
  game_time F32); glint_alpha, game_time, blur_at. inline_profiles JSON
  must be excluded from native rendering ABI and remain CPU/UI-owned.
- `EntitySpan` (gfx/pack_draw.rs): start u32, stage u32, id i32,
  translucent/hidden/player/emissive BOOL32. Packs remain rejected initially.
- Entity `Vertex` (mesher.rs): pos F32[3], uv F32[2], layer u32,
  color u32, light u32, normal i8[4], glint_uv F32[2]. Exact 44-byte
  source layout must be asserted, not confused with 24-byte TerrainVertex.
- `weather::Vertex`: pos F32[3], uv F32[2], rect F32[4],
  animation F32[4], bases U32[4], color/light/snow U32; Time is F32[4].
- `clouds::Input`: texture width/height + packed bool texels, uv F32[2],
  camera F64[3], time I64, partial_tick F64, range I32, fast BOOL32,
  color F32[4].
- `lightning::Input`: Bolt array where each Bolt is at F64[3] + seed I64,
  followed by uv F32[2].
- `ScreenQuad`: four ScreenVertex values (pos F32[2], uv F32[2],
  rect F32[4], color F32[4]), Blend tag and sampling U32.
- `PackInputs`: day_time I64, rain/thunder F32, eye_in I32, blindness F32,
  eye_light I32[2], hide_gui BOOL32, brightness F32, biome/category/
  precipitation I32, temperature/rainfall F32, biome_known BOOL32,
  held_items/held_light I32[2], mod_params F32[32]. Reject shader-pack
  consumption in the initial profile.
- `BorderDraw`: 16 BorderVertex values (each F32[5]), rebuilt BOOL32,
  BorderTransforms (color F32[4], model_offset F32[3], texture_offset F32),
  and bounded side indices U32. Reject initially.
- Source vertex layouts carrying `#[repr(C)]` + `bytemuck::Pod` have these
  exact sizes from their pinned field lists: `HudVertex` 36 bytes,
  entity/item/effect `mesher::Vertex` 44 bytes, `TerrainVertex` 24 bytes,
  `weather::Vertex` 80 bytes, `weather::Time` 16 bytes and
  `ScreenVertex` 48 bytes. `BorderVertex` is the alias `[f32; 5]`
  (20 bytes). C++ static_asserts and Rust size/offset tests must independently
  verify every copied layout; never infer entity stride from terrain stride.
- `Sky` is 32 F32 scalars/vectors (128 serialized bytes) and `FogData`
  is 10 F32 values (40 serialized bytes); both are serialized field-by-field,
  not copied as Rust struct memory.
- `HudBatch.inline_profiles` is CPU/UI metadata, not a renderer buffer:
  upstream `Game::hud` calls `resolve_inline_profiles` before returning
  the batch. Keep that resolution on the Rust/Game side and do not send profile
  JSON across the native ABI. This is verified at
  `crates/horizon-client/src/game.rs` around the batch return.
- `post_chain::Request`: ordered effect identifiers and menu blur radius;
  filesystem Path is never passed as a raw pointer. Resolve a root token on
  the Rust side. Globals: camera_block_pos I32[3], glint_alpha F32,
  camera_offset F32[3], game_time F32, use_rgss BOOL32. Reject non-empty
  effect chains initially.
- `Sky` (environment.rs) is a 16-field record, not an enum: sky_color
  F32[3], fog_color F32[3], sky_light_factor F32, sky_light_color F32[3],
  block_light_tint F32[3], ambient_light_color F32[3], sun_angle,
  moon_angle, star_angle, star_brightness F32, sunrise_color/cloud_color
  F32[4], sky_light_level, fog_start, fog_end, cloud_fog_end F32.
- `HudVertex` (hud.rs): pos F32[2], uv F32[2], color U32, depth F32,
  glint_uv F32[2], text U32. `hud::Blend` tags Alpha=0, Invert=1,
  Additive=2, Depth=3 + scissor U32[4], Vignette=4, EndPortal=5.
- `BorderTransforms`: color F32[4], model_offset F32[3], texture_offset F32;
  `BorderVertex` is F32[5]. `TerrainVertex` is pos F32[3], uv U16[2],
  layer U16, light U16, color U32 (24 bytes).
- These exact layouts and enum discriminants must be asserted by generated
  schema tests against the pinned source before ABI v1 is frozen.

The field IDs are the row numbers 1–71 in this table; numeric value tags
are frozen in `patches/horizon-078/android5-frame-v1-wire-schema.json`.
Optional scalar/record values use `element_count=0` for None and `1` for Some;
non-optional slices use zero for an empty slice. Booleans use canonical 0/1
u32; all integer and float scalars are little-endian; NaN and infinity are
rejected for camera/projection/fog/geometry. Composite payloads use an
8-byte-aligned field-local arena with u32 offsets/counts, never nested raw
pointers. Slice count, stride, alignment, offset and byte length are checked
before allocation. This is the proposed serialization contract, not a Rust/C
layout cast.

### 25.3 Terrain and entity descriptor decisions

Terrain and entity data remain separate ABIs. Terrain descriptors must carry
world/dimension generation, section key, mesh revision, upload sequence,
solid range, six side ranges, translucent range/order, visibility u64,
block-entity CPU descriptors, lights, sprite-layer usage, bounds, keep policy,
source and converted byte counts, atlas generation and window/context
generation. Upload is transactional: allocate and validate replacement,
upload all buffers, atomically swap metadata; on failure retain the old
resident mesh and return ownership of the failed CPU payload.

Entity descriptors preserve source order, material run, overlay ID, HDR tier,
normal, UV, glint UV, light, colour and EntitySpan association. Entity Vertex
must never be reinterpreted as TerrainVertex. The current entity converter
is partial and does not satisfy the full descriptor.

### 25.4 Definitive owner for each of the 24 runtime shader modules

| Module | Replacement owner | Initial GLES2 policy |
|---|---|---|
| border.wgsl | Border pass | Reject border |
| entity.wgsl | Entity material renderer | Only individually validated variants |
| gfx/animate.wgsl | CPU sprite animation | Bounded dirty-rectangle patches |
| gfx/cull.wgsl | CPU visibility | Conservative fallback; no occlusion parity claim |
| gfx/entity_outline.wgsl | Glow/outline target graph | Native GLES2 silhouette/Sobel/separable-blur/blit pass with bounded RGBA8 targets; visual device parity pending |
| gfx/flatten.wgsl | CPU flatten/post | Reject pending output parity and budget |
| gfx/frame_gen/interpolation.wgsl | Frame generation | Reject/disabled |
| gfx/frame_gen/optical_flow.wgsl | Frame generation | Reject/disabled |
| gfx/pack_post.wgsl | Shader-pack post | Reject |
| gfx/panorama.wgsl | Title panorama | Native GLES2 six-face cube-map pass; custom WGPU shader-pack panorama remains unsupported |
| gfx/stars.wgsl | Sky renderer | Native GLES2 night-stars pass; custom WGPU shader-pack sky stages remain unsupported |
| hdr.wgsl | HDR resolve | SDR-only; reject HDR |
| hdr_stats.wgsl | HDR statistics | Reject/disabled |
| hud.wgsl | HUD renderer | Only existing tested batch types |
| menu_blur.wgsl | Menu target graph | Reject/disabled |
| oit.wgsl | OIT target graph | Reject improved transparency |
| oit_border.wgsl | OIT border | Reject |
| oit_clouds.wgsl | OIT clouds | Reject |
| oit_features.wgsl | OIT features | Reject |
| oit_world.wgsl | OIT world | Reject |
| post_chain.wgsl | Post-chain renderer | Reject non-empty chain |
| screen.wgsl | Screen effects | Dedicated GLES2 clip-space pass consumes Frame field 56; post-chain and menu blur remain separate rejected capabilities |
| terrain.wgsl | Terrain renderer | Only validated terrain variants |
| world_post.wgsl | World post | Reject |

These are not 24 interchangeable fragment shaders. Compute/workgroup stages,
multi-target blending, depth copies and full-screen composites require CPU
fallbacks or a complete target graph. The native terrain GLSL only covers a
subset of terrain and does not prove WGSL parity.

### 25.5 Backend operation-to-owner matrix

| Upstream family | Replacement owner | Contract |
|---|---|---|
| Launcher/loading/world construction | Android renderer factory + one EGL owner | Serialized WGPU/EGL surface handoff |
| Frame render/draw_frame | Frame dispatcher | Validate all fields before clear; ordered passes; one present |
| resize/display_changed | EGL owner + target manager | Drawable size and generation-tagged targets |
| suspend/recreate/release | EGL owner | Owner-thread state transitions and context recovery |
| upload/clear_sections/remove_columns | Terrain residency manager | Revision-safe transactional bounded uploads |
| queue_lods/upload_lods/clear_lods | Native bounded queue | Nearest-first, revision/generation checks, retry and budget |
| visible_block_entities | CPU scene extraction | Separate descriptors and resource ownership |
| camera_frustum/start_occlusion | CPU frustum/visibility | Conservative; no stale false-negative visibility |
| menu blur/cache | Menu target manager | Disabled initially; keyed by size/world/generation |
| screenshot/readback | Readback service | Reject until format/stride/sync contract exists |
| metrics/GPU timing | Neutral metrics | CPU timing only; never fake GPU timing |
| sprite animation/lightmap | CPU update service | Dirty patches; fixed 16x16 RGBA lightmap |
| shader packs/HDR/OIT/TAA/post | Capability manager | Reject until all shaders, targets and passes exist |
| entities/hand/weather/clouds/particles | Dedicated scene passes | Separate vertex/material ABI and exact order |
| HUD/text/atlas | HUD resource owner | Patch bounds, font cache, GUI scale and generation recovery |

### 25.6 Initial supported profile

The first profile is GLES 2.0 / GLSL ES 1.00, SDR, reversed-Z world depth
(near=1, far=0; clear 0 and `GL_GEQUAL`), no TAA,
HDR, OIT, shader packs, menu blur, post chain, reflection, glow outline,
frame generation, title panorama or End sky. Atlas animation uses bounded
CPU dirty-rectangle patches. Terrain supports only validated solid/cutout
and later translucent variants with matching sort/depth semantics. Entity
groups are enabled individually only after fixtures. Cave culling and chunk
fade remain disabled until their metadata and algorithms exist. Unsupported
Frame fields fail closed with a typed error. Desktop WGPU remains the default
outside Android.

This is the target profile, not proof of current implementation. A playable
release requires all mandatory vanilla terrain, entities, HUD, transitions
and lifecycle tests to pass.

## 26. External acceptance evidence after source readiness

After all source-level audit gaps in §§27–30 are closed, the following
additional evidence must still be gathered through execution and hardware
acceptance:
1. Clean-checkout execution of all patchers and checkers against the pinned
   upstream revision, with command logs and commit IDs.
2. ARMv7/API-22 native and Rust compilation after source integration.
3. Playable APK packaging only after the live integration gate passes.
4. Philips QM152E installation and capture of EGL/GL capabilities, shader
   logs, terrain/entity/HUD screenshots, resource-pack cases, lifecycle traces
   and 30-minute stability.
5. PSS/RSS and GPU allocation measurements in a representative world.
6. Desktop WGPU regression validation.

A missing device, unavailable runtime or failed build must be reported as
pending/failed, never replaced by a synthetic pass. The 1-GiB profile remains
a candidate until measured on the target device.

## 27. Audit coverage checkpoint — source inventory mapped; closure not yet established

The earlier declaration that the source audit and one-pass migration
specification were closed was too broad. The detailed ledgers in §§29–39 and
§§67–86 are valuable source references, but their existence did not prove that
every cross-document path, caller, patcher invocation, dependency and
platform-specific blocker had been checked against the live checkout.

**Do not treat this audit as closed.** The current source map, patcher graph and
migration sequence are now machine-checked separately. A subsystem is not
considered covered merely because a document mentions it: source paths and
symbols must exist, caller markers must match, patcher files must be classified
and their workflow state must agree, and every dependency must be resolved or
explicitly blocked with an acceptance condition. The pinned revision remains
`68a2c4dd1b9a9e511ad3758a79ab772b6f9e5b29`.

The existing source-level deliverables provide the following detailed
references, but their completeness is subject to the new cross-checks:

1. **Frame ABI:** `android5-frame-v1-wire-schema.json` defines all 71 field
   IDs, 36 value tags, 25 nested record layouts, optional semantics, strides,
   offsets and bounds. The generated Rust encoder/validator and matching C++
   validator implement the schema, paired layout checks, finite-value
   validation (47 fields / 58 spans), typed errors and two-pass aggregate
   validation. The patcher and native test sources are named in §§69–74.
2. **Shader inventory and interfaces:** the pinned source manifest covers
   all 24 runtime WGSL modules, 128 entry points and 139 bindings; the core
   interface manifest records 22 structs and 11 uniform layouts across ten
   modules. The exact source checker and shader conversion/rejection policy
   are recorded in §§16–17 and §§30–33.
3. **Pass and resource contracts:** the field ledger, pass dependencies,
   render-target lifetimes, texture/sampler rules, material groups, effects,
   HUD, atlas and resource-pack behavior are specified in §§12, 16–24 and
   30–39. Unsupported features remain explicit capability failures.
4. **Game/Loading/Launcher mapping:** the call-site inventory and patcher
   ownership map identify the pinned source locations, replacement seams,
   method contracts and the single event-thread EGL owner requirement;
   see §§29, 39 and `ANDROID5-RENDERER-CALLSITE-INVENTORY.md`.
5. **Streaming and lifecycle:** terrain, LOD, visibility, mesh ownership,
   upload/eviction, generation invalidation, suspend/resume and context-loss
   contracts are specified in the streaming and EGL documents and §39.
6. **Memory and feature policy:** bounded allocation policies, capability
   negotiation, the 1-GiB candidate profile and the fail-closed first-playable
   feature matrix are recorded in §§18, 23, 28 and 36.
7. **Execution order and verification:** the ordered patcher units,
   dependencies, source checker locations, malformed-input fixtures,
   acceptance gates and rollback behavior are consolidated in §39 and the
   implementation handoff documents.

The new machine-readable maps explicitly retain unresolved implementation
dependencies, including the full Frame consumer, world pass graph, EGL
Loading→Game owner transfer, live streaming/LOD policy, final API-22 package
metadata, and the unvalidated API-22 audio backend. No candidate backend or
unimplemented pass is promoted to a proven implementation.

### Machine-checked audit evidence index

The final evidence index preserves the named audit deliverables consumed by
the closure checker:

- **every Frame field** and its exact pinned source type, wire tag, stride and
  replacement consumer;
- **shader migration ledger** and **shader source inventory** for all runtime
  modules, entry points and bindings;
- **Call-site map** for Game, Loading, Launcher and EGL ownership;
- **Patch sequence** with patcher dependencies and deterministic source
  anchors;
- **nested payload manifest**, **25 nested records**, and the canonical Frame
  wire schema;
- **paired ARMv7 size/offset assertions** and **paired Rust/C++ assertions**;
- **source vertex stride inventory** for the pinned vertex formats.

These labels point to the detailed contracts and checkers cited above; they
are not claims that all corresponding gameplay consumers have been
implemented.

## 28. Implementation readiness and external acceptance checklist

This checklist is intentionally **not** the source-map integrity test. It
tracks implementation and runtime acceptance independently. An unchecked
item means the corresponding code path or target-device evidence is not yet
complete; a green documentation checker does not convert it into a completed
implementation dependency.

- [x] Pinned Frame source schema: all 71 field names/types and nested payload
  declarations are recorded and checked against the pinned source.
- [x] Source vertex stride inventory and native conversion layouts are
  documented and covered by source/ABI checks.
- [x] Frame ABI v1 schema, generated Rust encoder/validator, native C++
  validator, field IDs/tags, byte order, optional semantics, finite spans,
  nested layouts and typed error contract are implemented in source.
- [x] Rust host-side Frame ABI tests and native C++ ABI/finite-span fixtures
  pass in the recorded CI runs.
- [ ] Rust encoder and full Horizon cdylib cross-compile for
  `armv7-linux-androideabi` / API 22 (the `armv7-api22` CI job remains
  skipped).
- [x] Pinned shader source inventory: 24 modules, 128 entry points and 139
  bindings are checked; core interfaces and conversion/rejection contracts
  are recorded.
- [ ] Complete GLSL ES 1.00 implementations and positive/negative
  compile/link/reference tests for every mandatory vanilla pass.
- [ ] Native Frame consumer and complete render graph for the first playable
  vanilla profile.
- [ ] Connect terrain/LOD streaming, entity/material groups, HUD, resources
  and dimension transitions to the live Game frame path.
- [ ] Transfer one EGL Runtime from Launcher/Loading into Game and prove
  suspend/resume/context-loss behavior on Android; keep the fail-closed
  Loading → Game guard until this passes.
- [ ] Execute the complete patcher sequence on a clean checkout of the pinned
  source and verify every generated source file and static checker.
- [ ] Compile the integrated Horizon ARMv7/API-22 target without creating a
  diagnostic APK.
- [ ] Validate gameplay, resource-pack transitions, lifecycle recovery,
  stability and measured PSS/RSS on a Philips QM152E or representative
  Mali-450/API-22 device.
- [ ] Verify the desktop WGPU path remains functional after integration.

**Current boundary:** source inventories and contracts are extensive, but audit
closure is not declared while any source/caller/patcher reference remains
unresolved. The GLES2 gameplay migration and target-device acceptance remain
open. No playable APK or device result is claimed. Do not remove the fail-closed
guard or label the build playable until implementation and external acceptance
items above pass.

## 29. Exact one-shot source replacement map

This is the file-level implementation map for the pinned source. The first
column is the source of truth; the second is the required replacement; the
third states whether an existing patcher already performs it. A patcher that
only creates an abstraction seam is not counted as implementing the renderer.

| Pinned source file / owner | Required one-shot replacement and connection | Current patcher/status |
|---|---|---|
| `crates/horizon-client-render/src/gfx.rs::Frame<'a>, BorderDraw, Renderer::draw_frame` | Extract the CPU Frame into `frame.rs`; retain WGPU Renderer for desktop; connect a native Frame dispatcher that consumes every supported Frame field and runs the ordered GLES2 passes. | `renderer-frame-contract.py`, `renderer-frame-inputs.py` extract CPU inputs; no complete GLES2 Frame dispatcher exists. |
| `crates/horizon-client-render/src/gfx.rs::Renderer::new/render/upload/clear_sections/remove_columns/queue_lods/upload_lods` | Keep WGPU implementation desktop-only; replace Android calls with one Game-owned `GameRenderBackend` backed by the event-thread Runtime. | API/trait patchers create seams; Game still has direct WGPU field reads and the Loading-to-Game guard remains fail-closed. |
| `crates/horizon-client/src/game.rs::Game.renderer` | Own one object-safe backend on Android for the entire Ready lifetime; retain concrete WGPU on desktop; route world construction, render, upload, eviction, LOD, queries, metrics, lifecycle and shutdown through the backend. | Deferred: ARMv7 rejected the premature boxed owner with 389 errors from direct WGPU consumers and trait dispatch. Keep `Option<Renderer>` until all consumers are migrated or desktop-gated, then retry the Android-only owner. |
| `crates/horizon-client/src/game.rs::Loading::prepare_renderer/resumed/draw/finish` | Keep CPU preparation on workers; create/resume EGL only on the event thread; draw loading HUD; atomically transfer the same Runtime into Game; on failure retain a defined no-surface state and never fall back to WGPU on Android GLES2. | `renderer-loading-gles2.py` routes loading HUD/lifecycle and deliberately rejects finish until the complete Game Frame graph exists. |
| `crates/horizon-client/src/android/launcher.rs` and `launcher_pages.rs` | Launcher OpenGL selection creates native Runtime; draw pages, touch dimensions, activation, suspend/resume and return-to-Launcher use the same event-thread owner and explicit surface handoff. | `launcher-gles2-ui.py` covers a HUD/UI subset; verify full input, modal, atlas and lifecycle coverage before acceptance. |
| `crates/horizon-client/src/android/gles2_egl.rs` | Rust owner for EGL Runtime, native handle, context/window generations, per-call generation checks, CPU recovery cache and typed error propagation. | `gles2-native-build.py` generates the module and native link; the Runtime exists but is not yet Game-owned/fully connected. |
| `crates/horizon-android/gles2-native/horizon_egl_owner.{h,cpp}` | Sole EGL owner: API-22 ES2 config, surface attach/detach, context-loss classification, owner-thread enforcement, swap/present and teardown. | Existing native owner covers the probe/runtime lifecycle; application callbacks and full Game owner handoff remain to be connected. |
| `crates/horizon-android/gles2-native/horizon_gles2_bridge.{h,cpp}` | Versioned C ABI, typed errors, Frame descriptor validation, synchronous borrowed-input consumption, owned-copy rules, no Rust references crossing C. | Existing bridge exposes terrain/HUD calls; the proposed Frame ABI is not implemented or layout-asserted. |
| `crates/horizon-client-render/src/mesher.rs::TerrainVertex/SectionMesh` | Convert exact 24-byte terrain vertices plus all SectionMesh metadata; preserve six side ranges, translucent ranges, visibility, block entities, lights, sprite layers, bounds and keep semantics. | `gles2-terrain-adapter.py` handles CPU vertex/atlas conversion; metadata-complete upload and Game streaming integration remain incomplete. |
| `crates/horizon-client-render/src/mesher.rs::Vertex` and `gfx/pack_draw.rs::EntitySpan` | Separate 44-byte entity ABI and material-run conversion; preserve order, overlays, HDR tiers, glint UVs, normal/light and pack span ownership. | Existing entity adapter covers selected overlays; complete material and shader-pack paths are not implemented. |
| `crates/horizon-client-render/src/hud.rs::HudBatch/HudVertex/Blend`, `font.rs::Patch` | Upload glyph patches before draw; preserve vertex order, GUI scale, text flag, glint UV, all Blend modes, scissor/depth and End portal fill. Keep `inline_profiles` resolved by Game before native submission. | `gles2-hud-adapter.py` and loading/launcher patchers cover a subset; full HUD parity and all blend fixtures remain open. |
| `crates/horizon-client-render/src/sprites.rs` and `font.rs` | One atlas owner with explicit dimensions/gutters, texture generation, animation dirty rectangles, font patch bounds and context-loss replay. | Atlas/animation helpers exist; full live Game/resource-pack ownership and recovery are not proven. |
| `crates/horizon-client-render/src/light.rs` and `gfx.rs::update_lightmap` | Derive the 16x16 RGBA lightmap from the same Frame/game inputs; update only on changed pixels and retain bounded recovery bytes. | CPU lightmap cache helper exists; Game-driven frame connection and parity fixtures remain open. |
| `crates/horizon-client-render/src/environment.rs::Sky`, `fog.rs::FogData`, `gfx.rs::draw_frame` | Sky clear, dimension skybox, blocked sky, sunrise, dark disc, fog modes and far-depth sky ordering; support ordinary Overworld before claiming playable. | No complete native sky/fog pass; current partial transaction rejects sky/fog cases. |
| `crates/horizon-client-render/src/gfx.rs::draw_frame` + `gfx/terrain_source.rs` | Solid/cutout terrain, six-side culling, atlas sampling, alpha cutoff, fog/lightmap, LOD and translucent ordering with the exact pass state. | Native terrain subset exists; global translucent order, cave graph, full metadata and full material parity remain incomplete. |
| `crates/horizon-client-render/src/gfx.rs::entity_batch.rs`, `entity_source.rs`, `entity.wgsl` | Implement all mandatory vanilla entity/item/particle material groups and ordered passes, including text, cracks, water mask, shadows, swirl, glint and hand. | Selected passes exist; complete entity/material/frame pass graph remains incomplete. |
| `crates/horizon-client-render/src/weather.rs`, `clouds.rs`, `gfx/lightning.rs` | Dedicated weather, cloud and lightning geometry/time passes with bounded retained buffers and correct blend/depth order. | Vanilla rain/snow fields 42/43 connect to `Gles2WeatherRenderer`; compact clouds and bounded seeded SDR lightning are connected; generic particles and OIT/HDR variants remain fail-closed. |
| `crates/horizon-client-render/src/screen_effects.rs`, `border_render.rs`, `gfx/pack_uniforms.rs`, `gfx/pack_draw.rs` | Implement screen overlays and border; explicitly reject shader packs until their uniforms, entity spans, shadows and post stages are supported. | Owner/rejection policy documented; complete screen/border passes and pack gating are not fully implemented. |
| `crates/horizon-client-render/src/post_chain.rs` and WGSL post modules | Either implement a finite supported set with target lifetime/format tests or reject every request before clear. | No full GLES2 post-target graph; keep non-empty chains unsupported. |
| `tools/gles2-hud-prototype/app/src/main/cpp/gles2_terrain_renderer.cpp`, `gles2_hud_renderer.cpp` | Extract reusable native renderers into the Android cdylib; add separate native Frame/pass scheduler and shader programs without changing WGPU desktop. | `gles2-native-build.py` copies existing terrain/HUD C++; no complete native Frame renderer source exists. |
| `patches/horizon-078/gles2-terrain.vert`, `gles2-terrain-solid.frag`, `gles2-terrain-translucent.frag` and embedded shader strings | Maintain one source of truth for GLSL ES 1.00 variants; compile/link every required program and validate runtime extensions/precision on Mali-450. | Terrain shaders compile in native checks; no full 24-module replacement ledger/program suite exists. |

### 29.1 Required patcher dependency order

The existing workflow order is the authoritative order for the preparatory
patchers: API-22/platform split; EGL/native bridge; HUD and terrain CPU
adapters; Frame/type/backend API extraction; Game dispatch/lifecycle/query/
capability/feature/streaming/Lod adapters; native composite backend; frustum
and opaque context; Launcher/loading UI; Game owner object. Reordering these
steps can invalidate anchors or produce a trait that does not match Runtime.

The one-shot implementation must add the missing renderer work before
removing the existing fail-closed Loading::finish guard. In particular, the
following new implementation units are required and do not currently exist
as complete patchers/modules:

1. A generated Frame ABI header plus Rust serializer and paired ARMv7 layout
   assertions for every field and nested record.
2. A native GLES2 Frame/pass scheduler consuming the ABI packet and owning
   all required render targets/state transitions.
3. Complete GLSL ES 1.00 programs and fixtures for every pass in the declared
   first playable profile; unsupported shader-pack/OIT/HDR/post paths remain
   explicit capability failures.
4. A metadata-complete terrain/LOD residency transaction wired to Game's
   existing pending upload and unload policy.
5. A complete entity/material converter and native draw dispatch for all
   vanilla groups required by the first playable profile.
6. Sky/fog, screen/HUD/text, weather/clouds/lightning and dimension lifecycle
   passes required for ordinary vanilla gameplay.
7. A single Loading/Launcher/Game event-thread Runtime handoff with failure
   rollback and desktop WGPU regression checks.

Do not treat the preparatory patcher chain as a complete migration recipe
until these seven implementation units have exact APIs, field mappings,
state/order contracts and fixtures added to this audit.


## 30. Exact pinned runtime WGSL entry-point and binding inventory

A machine-readable source inventory now records all 24 runtime modules,
entry-point stages/names, exact parameter/return signatures, group/binding numbers, variable names/types,
source line counts and GLES2-incompatible feature markers:
`patches/horizon-078/android5-wgsl-source-inventory.json`.
`tools/check_android5_wgsl_source_inventory.py` re-reads the pinned upstream
checkout and compares this inventory in CI. This is source inventory, not a
claim that these programs have been translated to GLSL ES.

| Runtime WGSL module | Exact entry points (stage:name) | Binding declarations |
|---|---|---:|
| border.wgsl | vertex:vs_border, fragment:fs_border | 4 |
| entity.wgsl | vertex:vs_entity, vertex:vs_entity_sky, vertex:vs_lightning, vertex:vs_cloud, fragment:fs_entity, fragment:fs_entity_shadow, fragment:fs_outline, fragment:fs_hdr_mark, fragment:fs_celestial, fragment:fs_sky_celestial, fragment:fs_energy_swirl, fragment:fs_water_mask, vertex:vs_weather, fragment:fs_weather | 10 |
| gfx/animate.wgsl | compute:animate | 3 |
| gfx/cull.wgsl | vertex:vs_box, fragment:fs_box | 7 |
| gfx/entity_outline.wgsl | vertex:vs_quad, fragment:fs_sobel, fragment:fs_blur_x, fragment:fs_blur_y, fragment:fs_blit | 2 |
| gfx/flatten.wgsl | compute:flatten, compute:flatten_seen | 5 |
| gfx/frame_gen/interpolation.wgsl | compute:prepare_pass, setup_pass, reconstruct_previous_depth_pass, game_motion_vector_field_pass, game_field_pyramid_first_pass, game_field_pyramid_pass, optical_flow_vector_field_pass, disocclusion_mask_pass, interpolate_pass, inpainting_pyramid_first_pass, inpainting_pyramid_pass, inpainting_pass | 34 |
| gfx/frame_gen/optical_flow.wgsl | compute:prepare_luma, luma_pyramid, scd_histogram_pass, scd_divergence_pass, search_pass, filter_flow, scale_pass | 11 |
| gfx/pack_post.wgsl | vertex:vs_full, fragment:fs_blit, fragment:fs_blit_color, vertex:vs_uv, fragment:fs_copy, fragment:fs_down | 3 |
| gfx/panorama.wgsl | vertex:vs_panorama, fragment:fs_panorama | 3 |
| gfx/stars.wgsl | vertex:vs_stars, fragment:fs_stars | 1 |
| hdr.wgsl | vertex:vs_hdr, fragment:fs_clear_alpha, fragment:fs_hdr | 4 |
| hdr_stats.wgsl | vertex:vs_stats, fragment:fs_stats | 9 |
| hud.wgsl | vertex:vs_main, fragment:fs_main, fragment:fs_crosshair, fragment:fs_end_portal | 5 |
| menu_blur.wgsl | vertex:vs_main, fragment:fs_main | 3 |
| oit.wgsl | shared functions; no entry point in this module | 5 |
| oit_border.wgsl | fragment:fs_oit_border_bounds, fs_oit_border_transmittance, fs_oit_border_accumulate | 0 |
| oit_clouds.wgsl | fragment:fs_oit_cloud_bounds, fs_oit_cloud_transmittance, fs_oit_cloud_accumulate | 0 |
| oit_features.wgsl | fragment:fs_oit_entity_bounds, fs_oit_entity_transmittance, fs_oit_entity_accumulate, fs_oit_shadow_bounds, fs_oit_shadow_transmittance, fs_oit_shadow_accumulate, fs_oit_weather_bounds, fs_oit_weather_transmittance, fs_oit_weather_accumulate, fs_oit_swirl_bounds, fs_oit_swirl_transmittance, fs_oit_swirl_accumulate, fs_oit_lightning_bounds, fs_oit_lightning_transmittance, fs_oit_lightning_accumulate | 0 |
| oit_world.wgsl | fragment:fs_oit_bounds, fs_oit_transmittance, fs_oit_accumulate, fs_oit_cull, fs_oit_composite | 0 |
| post_chain.wgsl | vertex:vs_quad, vertex:vs_quad_gl, vertex:vs_rotscale, fragment:fs_invert, fs_blit, fs_bits, fs_color_convolve, fs_box_blur, fs_spiderclip | 7 |
| screen.wgsl | vertex:vs_screen, fragment:fs_screen, fs_screen_blur, fs_vignette, fs_vignette_blur | 3 |
| terrain.wgsl | vertex:vs_terrain, vs_terrain_flat, vs_terrain_opaque, vs_terrain_cutout, vs_terrain_flat_opaque, vs_terrain_flat_cutout; fragment:fs_solid, fs_solid_mirror, fs_cutout_static, fs_opaque, fs_translucent; vertex:vs_sky; fragment:fs_sky, fs_dark_disc; vertex:vs_line; fragment:fs_line; vertex:vs_debug_line; fragment:fs_debug_line | 15 |
| world_post.wgsl | vertex:vs_post, fragment:fs_copy, fs_fxaa, fs_taa | 5 |

The pinned inventory contains 128 declared entry points and 139 group/binding
declarations across these modules. Some modules share helpers and have no
entry point of their own (notably `oit.wgsl`); the entry points in the OIT
feature modules still require the shared OIT equations and target graph.

### 30.1 Exact initial profile shader decision

The first playable profile cannot simply compile every listed shader. It must
select and test a coherent subset:

- Terrain: implement solid, cutout, sky, fog and the required dimension
  clear behavior from `terrain.wgsl`; do not expose translucent terrain
  until global sorting and depth-write semantics pass.
- Entity: finish ordinary entities/items and remaining vanilla overlays,
  complete first-person hand material/arm parity, particles and the weather/cloud/lightning passes from
  the entity module with independent material variants and correct order.
- HUD: implement `vs_main/fs_main`, `fs_crosshair` and
  `fs_end_portal` if End portal HUD content is in scope; otherwise return
  an explicit unsupported-feature result for that content.
- Screen and border: implement screen overlay/vignette and border programs or
  explicitly scope out those vanilla effects with a tested user-visible
  fallback.
- Stars/panorama: stars and title panorama are separate pipelines; the first
  profile must state whether title screens and celestial sky are supported.
- Compute animation, culling atomics, flattening, frame generation, HDR stats,
  OIT, menu blur and arbitrary post chains remain unsupported until a CPU
  replacement or complete GLES2 target graph is specified and tested.
- `world_post.wgsl` copy/FXAA may be selected independently; TAA requires
  history targets, invalidation and resize/context-loss behavior and remains
  disabled until those are implemented.

The source inventory deliberately does not claim binding semantics, texture
formats, uniform offsets, precision qualifiers, blend/depth state or framebuffer
lifetimes are already translated. Those exact contracts and per-entrypoint
fixtures remain mandatory items in §28 before the one-shot migration is ready.


## 31. Core WGSL uniform and vertex interface schema

The machine-readable manifest
`patches/horizon-078/android5-wgsl-core-interface.json` records the exact
field types, IO locations, interpolation attributes and source lines for the
core terrain/entity/HUD/screen/border/post interfaces. The checker
`tools/check_android5_wgsl_core_interface.py` compares those declarations
against the pinned source and calculates the offsets/sizes of 11 uniform
records. This is the source interface contract; it does not claim that a GLSL
ES 1.00 program or GL uniform uploader exists.

### 31.1 Uniform record layouts

Offsets below follow WGSL host-shareable uniform layout rules (16-byte
alignment for vec4/matrices/arrays) and are verified by the source checker.
They must still be independently confirmed by Naga/reflection fixtures and
paired C++ upload tests before the native uploader is written.

**Terrain and entity `Globals`** are identical, 2,160 bytes total
(135 vec4 slots, 16-byte alignment):

| Field | Type | Byte offset | Size |
|---|---|---:|---:|
| view_proj | mat4x4<f32> | 0 | 64 |
| fog_color | vec4<f32> | 64 | 16 |
| fog | vec4<f32> | 80 | 16 |
| sky_color | vec4<f32> | 96 | 16 |
| misc | vec4<f32> | 112 | 16 |
| inverse_view | mat4x4<f32> | 128 | 64 |
| sunrise | vec4<f32> | 192 | 16 |
| sun | vec4<f32> | 208 | 16 |
| fog_ends | vec4<f32> | 224 | 16 |
| end_portal_sprites | array<vec4<f32>, 2> | 240 | 32 |
| time | vec4<f32> | 272 | 16 |
| crumbling_sprite | vec4<f32> | 288 | 16 |
| outline_params | vec4<f32> | 304 | 16 |
| dynamic_lights | array<vec4<f32>, 16> | 320 | 256 |
| colored_lights | array<array<vec4<f32>, 2>, 16> | 576 | 512 |
| colored_count | vec4<u32> | 1088 | 16 |
| emissive_layers | array<vec4<u32>, 32> | 1104 | 512 |
| emissive_count | vec4<u32> | 1616 | 16 |
| sunrise_fan | array<vec4<f32>, 32> | 1632 | 512 |
| filtering | vec4<f32> | 2144 | 16 |

Other uniform records:

| WGSL record | Fields / offsets | Total size |
|---|---|---:|
| border Globals | view_proj mat4x4 at 0 | 64 |
| Border | color vec4 at 0; offset vec4 at 16 | 32 |
| Hud | size vec4 at 0; end_portal array<vec4,3> at 16 | 64 |
| CloudInfo | offset vec4 at 0; colors array<vec4,4> at 16 | 80 |
| WeatherTime | values vec4 at 0 | 16 |
| Stars | clip_from_sky mat4x4 at 0; color vec4 at 64 | 80 |
| HDR Params | seven f32 at 0,4,8,12,16,20,24; share/start/full/calibration vec4 at 32/48/64/80 | 96 |
| Taa | reproject mat4x4 at 0; jitter vec4 at 64 | 80 |
| Blur | size_dir vec4 at 0; radius vec4 at 16 | 32 |

The 2,160-byte Globals must not be uploaded as one monolithic GLES2 uniform
record. GLES2 minimum vertex/fragment uniform-vector limits are lower than
the source record's 135 vec4 slots, and fragment limits are particularly
small. Split by pass/stage into only the active uniforms; keep dynamic/
colored lights, emissive layers and sunrise-fan data in bounded textures or
CPU-expanded draw data if the queried hardware limits require it. Query
`GL_MAX_VERTEX_UNIFORM_VECTORS`, `GL_MAX_FRAGMENT_UNIFORM_VECTORS`,
`GL_MAX_VARYING_VECTORS`, `GL_MAX_VERTEX_ATTRIBS`,
`GL_MAX_TEXTURE_SIZE` and fragment highp support at Runtime creation.
No limit may be assumed from a desktop driver.

### 31.2 Vertex attribute contracts

| Pipeline entry point | Attribute locations and source types |
|---|---|
| terrain `vs_terrain` | 0 position vec3<f32>; 1 uv vec2<u32>; 2 layer u32; 3 color vec4<f32>; 4 light vec2<u32>; 5 section origin vec4<f32> |
| terrain `vs_terrain_flat` | builtin vertex_index plus locations 0–4 above; section slot/origin comes from storage arrays in the WGSL path |
| entity `vs_entity` / `vs_entity_sky` | 0 position vec3<f32>; 1 uv vec2<f32>; 2 packed overlay u32; 3 color vec4<f32>; 4 light vec4<u32>; 5 normal vec4<f32>; 6 glint_uv vec2<f32> |
| lightning `vs_lightning` | entity locations 0–5 plus 7 bolt offset vec3<f32> |
| clouds `vs_cloud` | entity locations 0–5 plus CloudInfo uniform |
| weather `vs_weather` | 0 position vec3<f32>; 1 uv vec2<f32>; 2 rect vec4<f32>; 3 animation vec4<f32>; 4 bases vec4<u32>; 5 color vec4<f32>; 6 light vec4<u32>; 7 snow u32 |
| HUD `vs_main` | 0 pos vec2<f32>; 1 uv vec2<f32>; 2 color vec4<f32>; 3 depth f32; 4 glint_uv vec2<f32> |
| screen `vs_screen` | 0 pos vec2<f32>; 1 uv vec2<f32>; 2 rect vec4<f32>; 3 color vec4<f32> |
| sky `vs_sky` | builtin vertex_index; no vertex buffer attributes |

GLES2 has no integer vertex attribute API in GLSL ES 1.00. Convert all
integer attributes to explicitly normalized or non-normalized float
attributes in the CPU adapter; define exact scale/rounding and validate the
round trip. Do not reinterpret u16/u32 as float bits.

### 31.2.1 Native entity conversion ABI (distinct from upstream Vertex)

The pinned upstream `mesher::Vertex` is 44 bytes. The preparatory
`gles2-native-build.py` converter expands it into a separate 60-byte
`#[repr(C)] Gles2EntityVertex`; these two sizes must never be conflated.

| Native field | Offset | Size | Source |
|---|---:|---:|---|
| position | 0 | 12 | Vertex.pos |
| uv | 12 | 8 | Vertex.uv |
| atlas_origin | 20 | 8 | Vertex.normal[0..2] / 127 |
| atlas_scale | 28 | 8 | Vertex.normal[2..4] / 127 |
| color | 36 | 4 | Vertex.color little-endian RGBA8 |
| emission | 40 | 1 | currently zero; not terrain emission |
| material_flags | 41 | 1 | low byte of Vertex.layer |
| light | 42 | 2 | sky/block bytes after dynamic-light adjustment |
| opaque_layer | 44 | 4 | low 16-bit overlay as exact float integer |
| entity_tier | 48 | 4 | Vertex.layer bits 16..23 as exact float integer |
| glint_uv | 52 | 8 | Vertex.glint_uv |
| **Total** | | **60** | paired Rust size/offset assertions in patcher |

The converter expands each complete source quad (4 × 44 bytes) to six
triangle-list vertices (6 × 60 bytes), so the output is 360 bytes per quad
versus 176 source bytes, before scratch/capacity overhead. It preserves the
source order and repeats per-quad fields on all six vertices. It computes
dynamic block light on CPU using at most 16 lights; this is a CPU cost and
must be included in the per-frame budget. The converter rejects non-finite
position/UV/glint inputs and incomplete quads.

This is a CPU conversion contract only. There is no complete native entity
GLSL program/pass in the prototype yet. The WGSL source entry-point attributes
listed in §31.2 are not the final native GL attribute layout; the GLSL
variant must be authored against this 60-byte record and the eight guaranteed
GLES2 attribute slots, then link-tested on the target driver.

### 31.3 Varying limits and flat interpolation

The source interface has more varyings than GLES2's minimum guarantees:
`TerrainOut` has locations 0–10 (11 varyings), and entity `Out` has
locations 0–13 (14 varyings). HUD and screen each have four; border has one.
WGSL `@interpolate(flat)` appears on terrain layer/emission/fade/emissive
layer and entity overlay/wrap/weather_rect/cull/tier fields. GLSL ES 1.00
has neither integer varyings nor `flat` interpolation qualifiers.

Required translation:
- Split entity entry points into material-specific shader variants so each
  uses only its actual varyings; do not carry weather, cloud, outline, shadow
  and normal fields through every material.
- Split terrain solid/cutout/opaque/sky/debug variants and pack related
  scalar values into a minimal set of vec4 varyings.
- Convert small integer IDs to highp float only when every vertex of the
  primitive receives the same value and the integer is exactly representable;
  otherwise use a per-draw uniform or a texture lookup.
- Prove no interpolation seam across every quad and no precision loss for
  layer, overlay, emission, fade, cull and HDR tier values.
- Query actual varying and attribute limits before creating programs; reject
  unsupported hardware before clearing the first frame.

### 31.4 Resource binding conversion

- Terrain group 0 bindings 0–12 include Globals, sprite texture array and
  sampler, lightmap and sampler, seven additional sprite arrays and emission
  thresholds. GLES2 has no 2D texture arrays: convert sprite layers to the
  bounded 2D atlas and per-sprite rectangle/layer mapping; the additional
  arrays require an explicit CPU atlas packing decision.
- Terrain group 1 bindings 0–1 are storage arrays for flat-section slots and
  origins. GLES2 cannot bind storage buffers; use the non-flat per-section
  draw path or CPU-expanded origin attributes. Do not emulate with an
  unbounded uniform array.
- Entity group 0 bindings 0–7 are Globals, atlas/sampler, lightmap/sampler,
  item glint/sampler and armour glint texture. Group 1 bindings 0–1 are
  CloudInfo and WeatherTime. Each native pass binds only the resources it
  actually consumes.
- HUD bindings 0–4 are Hud uniform, atlas/sampler and glint texture/sampler.
- Screen uses group 0 bindings 1, 2 and 4 (atlas, nearest sampler, linear
  sampler); the omitted binding numbers are intentional, not missing entries.
- Border uses Globals, forcefield texture/sampler and Border uniform.
- World post uses world texture/sampler, history texture, depth texture and
  TAA uniform. History/depth targets are required only if TAA is enabled.

The WGSL source inventory and core-interface manifest are machine-checked.
The following are still required before one-shot readiness: reflected uniform
offset fixtures, GLES2 per-variant varying/attribute budgets, precision
analysis, actual GLSL ES 1.00 programs and runtime link tests on the target
driver. Do not equate a source interface inventory with a working shader port.


## 32. Exact depth, blend, cull and target state contract

The pinned renderer uses reverse depth for the world and a separate forward
depth convention for the HUD model pass. Replacing this with one global
`GL_LEQUAL` state is incorrect.

### 32.1 Depth convention and clear values

- World, terrain and entity depth format: `Depth32Float`; world depth is
  cleared to **0.0** and the ordinary depth comparison is **GreaterEqual**.
  GLES2 mapping: `glClearDepthf(0.0f)`, `glDepthFunc(GL_GEQUAL)`.
- Pipelines without depth testing use `Always`; GLES2 mapping:
  `glDepthFunc(GL_ALWAYS)`. Depth writes remain independently enabled or
  disabled as shown below.
- HUD model pipeline uses a distinct forward depth attachment cleared to
  **1.0**, compare **LessEqual**, depth writes enabled. GLES2 mapping:
  `glClearDepthf(1.0f)`, `glDepthFunc(GL_LEQUAL)`. Do not reuse world depth
  without the exact attachment switch/clear.
- World clear/compare source: `gfx.rs` around lines 7729–7733 and
  `specialized_pipeline` around 2084–2094. HUD model source:
  `hud.rs` around lines 1906–1912 and 2223–2227.

### 32.2 Required core pipeline state table

| Pass/pipeline | Cull | Depth compare | Depth write | Blend / write mask | Source anchor |
|---|---|---|---|---|---|
| Terrain solid | Back | GEQUAL | On | Replace | gfx.rs 2165–2175 |
| Terrain opaque/cutout | Back | GEQUAL | On | Replace | gfx.rs 2183–2230 |
| Terrain translucent | Back | GEQUAL | On | Alpha blend | gfx.rs 2285–2295 |
| Mirrored water terrain | Front | GEQUAL | On | Replace | gfx.rs 2274–2284 |
| Sky | None | Always | Off | Replace | gfx.rs 2296–2306 |
| Dark disc | None | Always | Off | Alpha blend | gfx.rs 2307–2317 |
| Block outline | None | GEQUAL | On | Alpha blend | gfx.rs 2318–2328 |
| Secondary outline | None | GEQUAL | Off | Alpha blend | gfx.rs 2329–2340 |
| Debug lines | None | GEQUAL | Off | Alpha blend | gfx.rs 2341–2351 |
| Debug lines on top | None | Always | Off | Alpha blend | gfx.rs 2352–2362 |
| Water mask | None | GEQUAL | On | Color write mask empty (depth-only) | gfx.rs 2956–2967 |
| Breaking cracks | Back | GEQUAL | Off | CRUMBLING blend; bias constant 10, slope 1 | gfx.rs 2968–2980 |
| Entity shadows | Back | GEQUAL | Off | Alpha blend; bias constant 128, slope 0.015 | gfx.rs 2981–3005 |
| Translucent items | None | GEQUAL | Off | Alpha blend | gfx.rs 3006–3018 |
| Clouds | Back | GEQUAL | On | Alpha blend | gfx.rs 3019–3027 |
| See-through text | Back | Always | Off | Alpha blend | gfx.rs 3028–3040 |
| Polygon-offset text | Back | GEQUAL | On | Alpha blend; bias constant 10, slope 1 | gfx.rs 3041–3056 |
| Ordinary entities | None | GEQUAL | On | Alpha blend | gfx.rs 3057–3065 |
| Energy swirl | None | GEQUAL | Off | One, One additive | gfx.rs 3066–3086 |
| HDR mark | None | GEQUAL | Off | Replace; alpha-only color write | gfx.rs 3087–3098 |
| Lightning | None | GEQUAL | Off | SrcAlpha, One additive | gfx.rs 3109–3155 |
| Celestial bodies | None | Always | Off | Color One,One; alpha Zero,OneMinusSrcAlpha | gfx.rs 3188–3237 |
| World border | None | GEQUAL | On | Color SrcAlpha,One; alpha One,Zero; bias constant 3, slope 3 | gfx.rs 3401–3455 |
| Screen effects | None | No depth attachment | Off | Alpha or vignette blend | gfx.rs 3467–3523 |
| HUD | Default/no depth | No depth attachment | Off | Alpha blend | hud.rs 1928 |
| HUD model | Default/no cull | LEQUAL | On | Alpha blend | hud.rs 1929–1934 |
| HUD invert crosshair | No depth | Off | OneMinusDst, OneMinusSrc; alpha One,Zero | hud.rs 1935–1953 |
| HUD additive highlight | No depth | Off | One,One additive | hud.rs 1954–1968 |
| HUD vignette | No depth | Off | Zero,OneMinusSrc; alpha Zero,One | hud.rs 1969–1986 |
| HUD End portal | No depth | Off | Replace | hud.rs 1987–1993 |

`ALPHA_BLENDING` maps to separate factors:
color `SRC_ALPHA, ONE_MINUS_SRC_ALPHA`; alpha `ONE,
ONE_MINUS_SRC_ALPHA`. `CRUMBLING_BLEND` maps to color
`DST_COLOR, SRC_COLOR` and alpha `ONE, ZERO`. These factors must be
translated with `glBlendFuncSeparate`; a single `glBlendFunc` loses alpha
parity. Use `glBlendEquation(GL_FUNC_ADD)` for these source pipelines.

### 32.3 Mandatory implementation rules

1. The Runtime must track a complete GL state cache: depth enable/function/
   write mask/clear value, cull enable/face/front winding, blend enable/
   separate factors/equation, color mask, viewport/scissor, active texture,
   texture/sampler policy, array/element buffers and framebuffer.
2. Every pass declares all state it needs; no pass may depend on leaked state
   from the preceding pass. Reset/restore at pass boundaries or use a verified
   state cache.
3. Water mask is depth-only; do not accidentally write its color target.
   HDR mark is alpha-only; do not overwrite RGB.
4. Reversed world depth and forward HUD-model depth are separate conventions.
   Their clear values and comparisons must be tested independently.
5. Polygon bias constants are not numerically portable between WGPU and GL.
   Derive GLES2 `glPolygonOffset(factor, units)` from measured depth precision
   and test the 10/1, 128/0.015 and 3/3 cases against source screenshots;
   do not copy WGPU integer constants blindly.
6. Translucent terrain writes depth in the pinned pipeline. Its correctness
   depends on upstream water-tier order; do not disable depth writes as a
   generic transparency optimization.
7. The source render target removes the sRGB suffix. GLES2 must use a matching
   linear RGBA target and explicit output/gamma policy, not silently switch
   to an sRGB framebuffer.

This state matrix closes the source-side pipeline state inventory for the
listed core passes. Full render-pass scheduling, framebuffer lifetime,
OIT/post targets and all remaining material-specific pipelines still require
their own pass fixtures before the one-shot migration readiness checklist can
be marked complete.


## 33. Texture, framebuffer and sampler format contract

Pinned source: `crates/horizon-client-render/src/gfx.rs` around
1916–1938, 2410–2527, 2588–2683, 3287–3319, 3916–3934,
4465–4487 and 7594–7607.

| Resource | Source format/dimensions | Usage/filtering | GLES2 replacement |
|---|---|---|---|
| Surface/offscreen frame | non-sRGB 8-bit BGRA8/RGBA8; current surface config dimensions; 1 mip/sample | render target; offscreen may also be sampled/copied | RGBA8 renderable target when extension permits; BGRA only with extension. Otherwise fail exact-color profile or explicitly scoped lower-precision fallback. |
| World depth | Depth32Float, same dimensions as frame, 1 mip/sample | depth attachment + texture binding + copy source | Depth renderbuffer for base profile; sampled depth/post effects disabled. Query depth format extensions and precision; never claim Depth32Float parity. |
| Block sprites | RGBA8Unorm D2Array layers, square sprite_size, prepared mip_levels; layers split by device limit | sampled; copy dst/src when required; sprite sampler | 2D atlas with per-layer UV rects, exact layer map, per-mip gutters and cutout-safe mip generation. |
| Unused sprite fallback | 1x1 RGBA8Unorm D2Array | sampled | 1x1 RGBA8 fallback texture. |
| Lightmap | 16x16 RGBA8Unorm | texture + copy dst; linear min/mag | 16x16 RGBA texture; linear filtering; exact 256-pixel update. |
| Shared HUD atlas | atlas_width × atlas_height RGBA8Unorm, 1 mip, D2 | sampled + copy dst/src; dimensions checked against max texture size | One RGBA atlas; preserve source atlas coordinates, GUI scale and generation. |
| Item/armor glint | independent RGBA8Unorm D2 textures, 1 mip | Repeat U/V, linear min/mag | Two separate repeat/linear textures; never merge their phase/UV domains. |
| Forcefield | square RGBA8Unorm D2, prepared mip levels | Repeat U/V, linear min, nearest mag, linear mip filter | Mipmapped repeat texture; preserve mip chain and alpha. |
| Water mirror | `config.format.remove_srgb_suffix()`, size from `native_post::reflection_size(world)`, 1 mip/sample | color render+sample; Depth32Float depth attachment | Disabled in first profile until a half-resolution FBO, reflected camera, clipping plane and context/resize lifecycle are implemented. |

### 33.1 GLES2 capability gates

The first profile must query, not assume:

- `GL_OES_rgb8_rgba8` or equivalent renderable 8-bit RGBA support;
- `GL_OES_depth_texture`, `GL_OES_depth24`,
  `GL_OES_packed_depth_stencil` and the actual depth renderbuffer formats;
- `GL_MAX_TEXTURE_SIZE`, `GL_MAX_RENDERBUFFER_SIZE`,
  `GL_MAX_VERTEX_TEXTURE_IMAGE_UNITS`, `GL_MAX_TEXTURE_IMAGE_UNITS`;
- `GL_EXT_texture_filter_anisotropic` only if anisotropy is requested;
- framebuffer completeness for every color/depth pair and each required
  render-target resize/recreation.

GLES2 core does not guarantee a renderable RGBA8 target or a 32-bit float
depth attachment. The source's 8-bit non-sRGB color policy must not silently
become RGBA4, and its Depth32Float reverse-Z buffer must not silently become
a lower-precision buffer. If the device lacks the exact base-profile formats,
the capability manager must either choose a separately tested fallback with
an explicit quality/precision limitation or reject startup before the first
frame. Depth sampling, mirror, TAA, HDR and post effects remain disabled
until their exact target formats and read/write semantics are supported.

### 33.2 Allocation and lifecycle contract

- Every FBO owns its color/depth attachments and records width, height,
  format, generation and estimated bytes. Check `glCheckFramebufferStatus`
  immediately after creation and resize.
- Resize is transactional: allocate and validate a complete replacement,
  switch only after success, then delete old objects. On failure keep the last
  valid target or return a typed render error; never bind an incomplete FBO.
- Context loss invalidates every GL name. Recreate from bounded CPU source
  pixels/metadata; do not reuse stale names.
- Resource-pack replacement increments atlas generation and invalidates
  all UV/texture references before the next draw. Upload atlas and all
  dependent metadata as one transaction.
- Each target has an explicit lifetime interval in the render graph. Reuse
  storage only when lifetimes do not overlap; do not alias world depth with
  HUD depth, mirror depth or post history.
- Memory accounting includes color bytes, depth bytes, mip levels, atlas
  staging, duplicate old/new allocations during transactional replacement,
  FBO attachments and driver overhead. The 1-GiB candidate profile must
  include the resize/reload peak, not only steady-state resident bytes.

This closes source format/dimension/sampler inventory for the listed core
resources. The target device extension report, FBO tests and measured memory
peaks remain execution acceptance and are not available from source alone.


## 35. Proposed Frame ABI v1 wire schema

The machine-readable schema is
`patches/horizon-078/android5-frame-v1-wire-schema.json`. It now fixes all
71 field IDs, 36 numeric value tags, optional count semantics, little-endian
encoding, descriptor offsets/sizes, nested record layouts and the composite
payload-arena rule. It distinguishes the 44-byte upstream entity Vertex from
the 60-byte converted GLES2 entity record and records the exact offsets for
both.

The wire schema remains the authoritative source contract. Its first
implementation slice is now present in this branch: the native C++ descriptor
and validator live in
`tools/gles2-hud-prototype/app/src/main/cpp/horizon_gles2_frame_v1.h`;
the bridge exposes descriptor validation; the schema-parity checker covers
all 71 field tags, strides, names and optional flags; and the native test
covers valid and malformed descriptors. The patcher
`patches/horizon-078/renderer-frame-v1-abi.py` installs Rust `repr(C)`
descriptors, schema tables, a bounded aligned `FrameArena` payload packer,
validation and ARMv7 layout assertions into the pinned render crate. Its
fixture verifies installation, idempotence and refusal to overwrite
unowned source.

This is ABI foundation work, not a frozen end-to-end ABI. The Rust patcher
has not yet been run by the manual ARMv7 validation job; field-specific
encoders for all nested records, Rust/C++ round-trip fixtures for every
payload, and the actual Game-to-native Frame submission are still open.
Do not remove fail-closed behavior or call ABI v1 frozen until ARMv7 layout
assertions and cross-language fixtures pass.

Hard caps in the schema are provisional fail-closed limits: 16 MiB total
Frame payload, 8 MiB per field, 32 effect IDs of at most 128 UTF-8 bytes and
65,536 cloud bitmap pixels. These caps prevent unbounded allocations but
must be exercised against representative vanilla gameplay before claiming
the first profile is playable. Exceeding a cap returns a typed error before
clear; it must never truncate or silently drop data.

## 34. Render-target lifetime and aliasing map

This map connects the render graph in §20 to the resource formats in §33.
It distinguishes the mandatory vanilla target set from optional graphs that
must remain disabled until their complete target lifecycle is implemented.

| Target/resource | First writer | Last reader | Lifetime / resize key | Initial profile |
|---|---|---|---|---|
| Surface/offscreen color | sky clear / first world pass | final world/HUD composite and present | drawable width/height + surface generation | Required |
| World depth | first world depth clear | last world/entity/weather depth-tested pass; post depth reader only if enabled | drawable width/height + depth-format capability + context generation | Required |
| HUD model depth | HUD model pass clear | end of HUD model pass | drawable width/height + HUD pipeline generation | Required only when model-depth HUD elements are submitted |
| Block sprite atlas | resource-pack atlas upload | final terrain/entity draw using that atlas generation | pack generation + dimensions + mip layout | Required |
| Shared HUD/font atlas | HUD atlas upload | final HUD/text/screen draw using atlas | GUI atlas generation + dimensions | Required |
| Lightmap | CPU lightmap update/upload | last terrain/entity draw of frame | world/lightmap revision | Required |
| Item glint / armor glint | texture creation/pack reload | last glint item/entity pass | resource-pack generation | Required when those material groups are supported |
| Water mirror color/depth | mirrored world pass | terrain/entity material reflection sample | half-resolution world size + mirror plane + context generation | Disabled initially |
| Shader-pack shadow map | shadow clear/pass | shader-pack material/entity passes | shadow resolution + pack generation | Disabled initially |
| OIT bounds/transmittance/accumulation | OIT world/entity/cloud/particle passes | OIT composite | drawable size + OIT format capability + context generation | Disabled initially |
| Entity outline mask/blur targets | glowing entity mask | outline sobel/blur/blit | drawable size + outline scale + context generation | Disabled initially |
| HDR output/statistics | HDR resolve/statistics | final tone-map/present | drawable size + HDR format/capability | Disabled initially |
| TAA history previous/next | TAA history update | next-frame reproject/interpolate | drawable size + camera/world/history generation | Disabled initially |
| Menu blur/cache | menu background capture/blur | menu composite | drawable size + menu/world/pack generation | Disabled initially |
| Screenshot/readback staging | explicit readback request | CPU consumer | requested dimensions/format/row pitch + request ID | Unsupported until readback ABI exists |

### 34.1 Aliasing and transaction rules

- Never alias world depth with HUD model depth, water mirror depth, shadow map,
  TAA history or readback storage.
- The only reusable transient color target may be aliased after the prior
  pass's last reader has completed and its lifetime is proven disjoint.
  Source/target aliasing inside one post effect is forbidden unless that
  effect is explicitly in-place safe.
- Every target has a monotonically increasing generation. A bind/sample
  request with an old generation fails before issuing GL commands.
- Allocate replacement attachments, attach, check completeness, set draw
  buffers/viewport, clear-test and only then publish the new generation.
  Keep old valid targets alive until the new set is complete.
- On allocation failure, reduce resolution only through a declared fallback
  tier; never leave half the target set updated. Record actual allocated bytes
  and the old+new peak during resize.
- Context loss invalidates all target names and all FBO attachments; recovery
  rebuilds from the CPU resource registry and publishes a new generation.
- The base profile must not allocate optional OIT/HDR/TAA/outline/mirror/blur
  targets at all. Feature rejection occurs before allocation and before clear.

The source pass graph and target lifetimes are documented; actual GLES2 FBO
format combinations, completeness and resize/context-loss tests remain
execution acceptance.


## 36. First-playable vanilla feature acceptance matrix

The first release profile may disable optional shader-pack and post-processing
features, but it may not claim ordinary vanilla gameplay while rejecting
normal Overworld/Nether/End frames, common entities or the HUD.

| Feature | First-playable scope | Current source/renderer status | Required closure evidence |
|---|---|---|---|
| Solid terrain | Required | Native terrain path and Game-side Frame upload/dispatch are generated; the final Loading→Game Runtime handoff remains deferred | Camera movement, chunk boundaries, all six face directions, distance/fog and resize fixtures |
| Cutout terrain (leaves/plants) | Required | Opaque/cutout shader semantics, LOD cutout partition and native pass dispatch are connected; full visual/device parity remains unverified | Alpha threshold, mip/gutter, foliage and transparent-texel fixture |
| Translucent terrain (water/glass/ice) | Required | Native alpha-blend/depth-write pass and global back-to-front ordering are connected for near sections and far LOD tiles; full material/device parity remains unverified | Water/glass overlap, depth-write, sort order and adjacent chunk fixture |
| Overworld sky/sunrise/fog | Required | Basic native sky/background and fog-state path exists; full day/night, sunrise and fog parity remains incomplete | Day/night, sunrise, sky blocked, fog start/end, far depth and camera-height fixtures |
| Nether and End transitions | Required | Dimension flags/sky/portal passes not complete | Enter/exit each dimension, sky/fog, portal sprite, respawn and context-loss fixtures |
| Ordinary entities/mobs/players | Required | Common native entity material subset and 44-byte source-to-60-byte CPU converter are connected; full ten-group parity is incomplete | All ten material groups, animation, lighting, culling, overlay, alpha and ordering fixtures |
| Items, dropped items and first-person hand | Required | Constrained Frame v1 hand pass now draws supported vanilla entity/item-glint overlays with field-55 FOV, bob/view and reversed-Z depth clear; dropped-item and remaining hand/material parity incomplete | Item atlas UV, every hand/arm material, depth, glint phase, alpha and visual reference fixtures |
| Block entities | Required | CPU metadata inventoried; renderer-owned extraction/draw path incomplete | Chest/sign/furnace and resource-pack texture ownership fixture |
| Particles | Required | `ParticleEngine` appends camera-facing vertices as `PARTICLES` spans and destroy cracks as `DESTROY`; GLES2 draws particles after translucent terrain and before deferred outlines/clouds/weather. Full particle material parity is still unverified | Sprite sets, alpha/additive/translucent ordering, light/fog, bounded stream and context-loss fixtures |
| Vanilla rain/snow | Required | Frame v1 fields 42/43 are consumed by the connected GLES2 weather pass; no device/visual validation yet | Rain/snow, exact animation, alpha/depth/fog/light and context-loss fixtures |
| Clouds and lightning | Required | Compact clouds and bounded SDR lightning pass connected; HDR mark/OIT remain unsupported | Cloud time/color, lightning geometry, f64 camera origin and dimension fixture |
| HUD crosshair/hotbar/health/armor/food/experience | Required | HUD prototype/adapter covers a subset; complete in-game batch parity unproven | GUI scale, hotbar texture, overlays, scissor, blend and resize screenshots |
| Text/chat/tooltips/inventory/screens | Required | Font patch and HUD batch contracts inventoried; full native UI screen coverage incomplete | Unicode glyph patch, chat profile, tooltip, inventory, modal and input fixture |
| Resource packs (local/server) | Required | Atlas conversion exists; lifecycle/replacement is incomplete; pre-enabled server-pack texture regression remains a known case | Vanilla/no-pack, pre-enabled, post-join enable, replacement, disconnect, dimension and context-loss matrix |
| Pause/resume/window resize/context loss | Required | EGL owner and generation model exist; Game/Launcher single-owner handoff incomplete | Pause/resume loops, surface replacement, context loss and full resource replay |
| Launcher/loading screens | Required | Launcher/loading UI patchers create partial GLES2 seams | Cold start, loading progress, failure/retry and Runtime transfer fixture |
| World border | Required when encountered | Source state/vertex contract documented; native border pass incomplete | Distance, alpha, mip/filter, depth bias and world-border transition fixture |
| Shader packs / arbitrary GLSL or WGSL pack stages | Excluded initially | Explicitly unsupported | Typed rejection before clear; no silent fallback |
| HDR / OIT / TAA / frame generation / arbitrary post chain | Excluded initially | Explicitly unsupported | Typed capability rejection and no optional target allocation |
| Water reflection / shadow-map shader-pack passes | Excluded initially | Explicitly unsupported | Typed rejection before allocation |
| Menu blur / screenshot readback | Excluded initially | Unsupported until target/readback contract exists | Typed rejection and no stale resource use |
| Cave culling / chunk fade / distant terrain | Excluded initially | Missing parity metadata/algorithm | Feature remains disabled; no false visibility or fake fade |

This matrix is the release-scope decision. Required rows marked incomplete are
implementation blockers, not acceptable release exclusions. Optional rows
must fail closed with a user-visible capability message and must not allocate
their target graphs. A first playable claim is prohibited until every
Required row has source-to-native implementation fixtures and passes on the
target device.

## 37. Machine-checkable audit of the proposed Frame wire schema (2026-12-12)

The companion file `patches/horizon-078/android5-frame-v1-wire-schema.json`
was parsed and checked structurally against its own declarations during this
audit pass. This is a schema consistency check only; it is not a Rust/C++ ABI
implementation or an ARMv7 layout test.

### 37.1 Results

| Check | Observed result | Interpretation |
|---|---:|---|
| JSON parse | Pass | File is valid JSON. |
| Frame fields | 71 | IDs cover 1 through 71. |
| Unique field IDs | 71/71 | No duplicate IDs. |
| Unique field names | 71/71 | No duplicate names. |
| Field value-type references | 71/71 valid | Every field references one of the 36 declared value-type IDs. |
| Record layouts | 25 | All declared record layouts were structurally traversable. |
| Record field offsets | Monotonic and within declared record size | No overlap/out-of-bounds condition was found by the basic ordered-offset check. |
| ARMv7 top-level Frame descriptor | 48 bytes, 8-byte alignment | Declared offsets end at byte 48; `frame_id` is aligned at 16 and `fields` is at 40. |

### 37.2 What this check does not prove

The structural check does not prove that the schema matches Rust `repr(C)`
or C++ compiler layout, that nested arena offsets are correctly serialized,
that every field's nested encoding is complete, or that the native consumer
validates every descriptor before issuing GL commands. It also does not prove
that 64-bit alignment is identical across the actual ARMv7 NDK toolchain.
Those require generated declarations plus compile-time `sizeof`,
`alignof`, and `offsetof` assertions in both languages and runtime
round-trip/malformed-input tests.

The proposed ABI therefore remains **unfrozen** until all of the following
are implemented and pass on the exact Android NDK/ARMv7 target:

1. Generate the C header and Rust wire structs from this JSON (or validate
   checked-in generated files against it); do not hand-maintain divergent
   layouts.
2. Assert every top-level and nested record size, alignment and field offset
   in Rust and C++.
3. Add round-trip fixtures for all 71 fields, including empty/non-empty
   slices, optional values, nested arrays, UTF-8 strings and maximum legal
   payloads.
4. Add malformed fixtures for duplicate/out-of-order IDs, unknown required
   IDs, bad tags, bad stride/alignment, null pointer with nonzero count,
   invalid nested offsets, overflow, stale window generation, invalid
   dimensions and NaN/infinity.
5. Verify that native code copies retained data into bounded owned storage
   synchronously and never retains a Rust borrow beyond the call.
6. Prove every rejection happens before framebuffer clear, resource mutation
   or present.

### 37.3 Schema issues to resolve before freezing

- The schema currently labels the 48-byte top-level descriptor as ARMv7 with
  8-byte alignment. The exact NDK ABI/compiler flags must be used to verify
  `u64` alignment; if the C compiler lays it out differently, generate
  explicit padding or a fixed-width byte wire representation rather than
  relying on implicit compiler padding.
- The descriptor's pointer-bearing outer envelope is valid only as a
  same-process, same-call ABI. Nested payloads must continue to use arena
  offsets and fixed-width counts; never serialize native pointers inside the
  nested records.
- The current hard limits are proposed caps, not device-derived maxima. They
  must be tested against representative vanilla scenes and the 1-GiB peak
  memory budget before they can become release constants.
- A schema field being present is not proof of a renderer consumer. The
  field-to-pass ledger in §§12, 25 and 36 remains authoritative for feature
  coverage, and any unconsumed mandatory field must reject the frame.

## 38. Final audit closure and exact handoff boundary

This revision closes the source-level audit package as a design/handoff
document: the pinned upstream revision, ownership seams, concrete Game and
Launcher call-site groups, all 71 Frame inputs, native data contracts,
shader/material inventory, core pipeline state, texture/FBO lifetimes,
streaming/visibility/fade rules, memory policy, patcher ordering, and
required verifier/acceptance suite are recorded in this file and its
companion schema.

It does **not** close implementation readiness. The following are still
explicitly uncompleted engineering work, not missing prose to be guessed at:

- Runtime must implement the complete Game backend and be transferred from
  Loading to Game as the same event-thread-owned EGL instance.
- The complete Frame ABI must be generated, compiled and validated on ARMv7.
- Every mandatory vanilla pass and every required Frame field must be wired
  to real GLES2 draws in the specified order.
- Game streaming, section metadata, cave visibility and per-section fade
  must be integrated without changing upstream ownership/retry semantics.
- Required entity/material, HUD/font, resource-pack and context-recovery
  paths must pass positive and negative fixtures.
- Aggregate memory must be measured on the target Philips QM152E or a
  representative Mali-450/API-22 device.
- The final integration gate, Rust/C++/shader tests, ARMv7/API-22 link and
  real-device gameplay acceptance must pass from a clean checkout.

### 38.1 One-pass implementation rule

The implementation handoff must begin from the pinned upstream commit and
apply the exact workflow patch order in §§9, 10 and 11. It must implement
complete dependency groups rather than stop after adding traits or adapters.
Each group must add its positive/negative tests before the next dependent
group is enabled. The final clean-checkout run must execute all gates in one
workflow; a partial or diagnostic APK is never a substitute for the playable
acceptance matrix.

### 38.2 Scope protections

- Keep desktop WGPU unchanged and prove its regression baseline.
- Keep Android 5.1/API22/ARMv7/GLES2 isolated from ARM64, Android newer APIs,
  Unity/PvZ work and unrelated JourneyMap changes.
- Do not modify the hotbar design or substitute a prototype HUD for the
  upstream in-game HUD.
- Do not remove fail-closed guards to make a build appear successful.
- Do not package or claim a playable APK until every required gate passes.

**Final status:** source-level replacement audit and one-pass handoff
specification are closed at this revision; implementation, ABI freeze,
playable build and Philips-device validation remain open. This is the
accurate completion boundary.


## 39. Final one-pass implementation contract closure (2026-12-12)

This section resolves the remaining *design handoff* ambiguity called out in
§29.1: it binds the seven implementation units to concrete source owners,
interfaces, data flow, ordering, failure behavior and test artifacts. It does
not claim those implementation units have been coded. The implementation
must follow these contracts rather than inventing new seams during the port.

### 39.1 Unit A — generated Frame ABI and Rust encoder

**Authoritative input:** `android5-frame-v1-wire-schema.json`, cross-checked
against `android5-frame-v1-source-schema.json` and the pinned upstream
`gfx.rs::Frame<'a>`.

**Files to create or generate:**
- `crates/horizon-android/gles2-native/horizon_gles2_frame_v1.h`
  (generated C declarations and fixed-width descriptors);
- `crates/horizon-android/gles2-native/horizon_gles2_frame_v1.cpp`
  (native descriptor/slice validation);
- generated Rust module `gles2_frame_v1.rs` in the patched render crate
  (encoder, borrowed slices and validation);
- Rust and C++ layout tests generated from the same schema.

**Required boundary:** one synchronous call
`horizon_gles2_submit_frame_v1(const PavoGles2FrameV1*, PavoGles2Result*)`.
The pointer is valid only for that call. Native code must validate the
complete descriptor, all required field IDs, tag/stride/count/alignment,
nested arena offsets, arithmetic overflow, finite floats and window/context
generation before reading payload data or issuing GL calls. Any data retained
after return must be copied into explicitly bounded native-owned storage.
No Rust reference, `Vec`, `String`, trait object, C++ STL container or
pointer-sized nested offset may cross the ABI.

**Generation rule:** generate declarations, constants and layout assertions
from the schema; never hand-maintain a second field list. ARMv7 tests must
assert `sizeof`, `alignof` and every `offsetof` for the top-level
descriptor and all nested records. Test all 71 fields, empty and non-empty
slices, nested arrays, UTF-8, max legal payload, unknown optional/required
IDs, duplicate IDs, null-plus-count, invalid stride, overflow, stale
generation, invalid dimensions and NaN/infinity.

**Failure rule:** return a typed error and leave the current backbuffer,
resource registry and active atlas generation unchanged. ABI rejection must
happen before clear, upload, resource deletion or present.

### 39.2 Unit B — native Frame transaction and pass graph

**Files:** add `gles2_frame_graph.{h,cpp}`,
`gles2_frame_state.{h,cpp}`, `gles2_sky_renderer.{h,cpp}`,
`gles2_effect_renderer.{h,cpp}`, `gles2_post_renderer.{h,cpp}`
and `gles2_resource_cache.{h,cpp}` under
`crates/horizon-android/gles2-native/`. Keep the existing terrain and HUD
renderers as subordinate pass owners; do not make either the frame owner.

**Single entry:** `submit_frame_v1(validated_frame, runtime_resources)`.
It performs, in order: (1) validate capabilities and target dimensions;
(2) resolve CPU-side frame state and resource generations; (3) prepare or
transactionally allocate required targets; (4) clear once; (5) dimension
sky/fog and celestial base; (6) opaque/solid/cutout terrain; (7) required
block/entity material groups in upstream order; (8) translucent terrain and
fluids in upstream ordering; (9) weather, particles, clouds and lightning;
(10) outlines, selection/debug and world border; (11) first-person hand and
screen effects supported by the base profile; (12) complete HUD/text; and
(13) exactly one final present. The detailed pass order and state for each
pass remain governed by §§20 and 32; this list is a top-level schedule, not
permission to collapse source subpasses.

Each pass declares and restores its own depth, cull, blend, color-mask,
scissor, texture, buffer and framebuffer state. No pass relies on inherited
GL state. The frame graph validates the complete non-empty pass set before
step (4). A failure after clear aborts the frame without present and marks
the frame transaction failed; it must not report a successful frame.

**Unsupported profile:** shader-pack stages, OIT, HDR, TAA/frame generation,
water reflection, arbitrary post chains, screenshot readback and menu blur
remain rejected unless their complete target, shader, lifecycle and fixture
sets are implemented. Reject before clear and before optional target
allocation. No silent omission or fake fallback.

### 39.3 Unit C — metadata-complete terrain and LOD residency

**Owners:** upstream `game.rs` pending uploads and
`horizon-client-render/src/gfx/streaming.rs`, `mesher.rs`,
`chunk.rs`, `gfx/resident.rs`; patched Android adapters
`gles2-native-stream-adapter.py`, `gles2-native-lod-queue.py`;
native `horizon_terrain_adapter.{h,cpp}` and
`gles2_terrain_renderer.{h,cpp}`.

**Contract:** the Game-side scheduler owns policy; Runtime owns GL
allocation/upload/deletion. An upload request carries world/dimension
generation, section identity and coordinates, mesh revision, complete
vertex/index data, six directional face ranges, translucent ranges, cutout
classification, visibility metadata, block-entity metadata, bounds and
required sprite/material references. It must preserve source mesh semantics;
a reduced vertex-only payload is not accepted as a complete section.

The scheduler preserves replacement/coalescing, loaded-chunk filtering,
nearest-first order, existing byte/time budgets, the 2 ms LOD upload slice,
dimension-specific vertical layout, complete-column coverage, detail
revision, cutout-column semantics and `Streaming::free` ownership. A failed
upload returns ownership to the CPU scheduler without losing or double-freeing
the mesh. Eviction is generation-scoped and cannot delete a newer revision.

LOD tile residency and per-section `Frame::chunk_fade` are separate
contracts. Section fade stores first successful upload time by
(world-generation, section identity); remesh preserves that time, eviction
clears it, and a new world generation resets it. Cave visibility must consume
the upstream occlusion graph/edit propagation and worker results; directional
face ranges alone are not equivalent. Until both are implemented, the
existing fail-closed feature checks stay enabled.

**Tests:** synthetic and captured meshes for all six faces, translucent
ranges, cutout, block entities, dimension changes, replacement, stale
revision, queue pressure, failed upload ownership return, eviction, remesh
fade preservation, fade expiry, cave graph edits and stale worker result.

### 39.4 Unit D — entity/material conversion and draw dispatch

**Files:** CPU conversion adjacent to the patched
`gfx/entity_batch.rs`, `entity_source.rs`, `entity_materials.rs`;
native `gles2_entity_renderer.{h,cpp}`; effect-specific geometry in
`gles2_effect_renderer.{h,cpp}`. The entity renderer is not to be folded
into the terrain renderer.

**Contract:** retain the upstream 44-byte source Vertex layout and the
documented 60-byte converted GLES2 record as distinct types. Every entity
span carries checked start/count, material stage, overlay/tier, texture
generation and source ordering. Implement the ten upstream material groups
with their independent depth, blend, cull, polygon offset, overlay, glint,
armor-glint, normal/light and alpha behavior. Preserve pack-span boundaries.
Block entities, dropped/held items, hand, text, cracks, water mask, shadows,
energy swirl, see-through, lightning and glowing effects must route to their
own defined pass/material contracts; unknown required stages fail validation.

OIT is not approximated with ordinary alpha blending. If OIT is not part of
the base profile, reject frames that require it before clear. Likewise reject
HDR mark/resolve or pack-only stages not supported by the selected profile.

**Tests:** one fixture per material group, overlapping translucent order,
glint phase and separate armor-glint texture, overlay/tier validation,
shadow/text depth bias, water mask color-write mask, HDR alpha-only mask,
unknown stage rejection and span overflow.

### 39.5 Unit E — sky, fog, weather, effects and dimension passes

**Files:** `gles2_sky_renderer.{h,cpp}`,
`gles2_effect_renderer.{h,cpp}`, `gles2_frame_state.{h,cpp}`;
shader sources under `patches/horizon-078/` with a single authoritative
embedded/generated copy in the native build.

**Required first profile:** Overworld sky/fog/day-night/sunrise and
celestial bodies; Nether and End sky/dimension transitions; dark disc and
stars where required; water/underwater fog; weather, particles, clouds,
lightning, selection/debug geometry and world border. Geometry, timing,
camera-relative transforms and blend/depth state must map to the upstream
Frame fields in §§12, 20, 25 and 32. Do not substitute static colors or
generic translucent draws for source-specific behavior.

Water reflection, shadow-map shader-pack stages, arbitrary shader-pack
uniforms and optional post-processing remain excluded until their complete
target graphs are implemented. A feature flag alone is not proof of support:
the capability validator must reject every non-empty unsupported input.

**Tests:** dimension entry/exit and respawn, sky blocked/unblocked, sunrise,
fog variants, rain/snow, cloud timing, lightning, particle blend ordering,
world-border depth/alpha and resize/context recovery.

### 39.6 Unit F — complete HUD, fonts, atlas and resource-pack lifecycle

**Owners:** upstream `hud.rs`, `font.rs`, `sprites.rs`, Game resource
activation; patched `gles2-hud-adapter.py`,
`renderer-hud-boundary.py`, `renderer-visible-block-entities.py`;
native `gles2_hud_renderer.{h,cpp}` and
`gles2_resource_cache.{h,cpp}`.

**Contract:** submit the actual Game HUD batch, not a loading-screen or
prototype-only batch. Preserve vertex order, GUI scale, viewport/safe area,
scissor, all blend modes, depth/model elements, text flags, glint UVs,
End portal fill, crosshair, hotbar, health, armor, food, experience,
inventory, chat, tooltips, modal screens and Unicode glyph patches. This
contract does not authorize changing the hotbar appearance.

Atlas replacement is transactional: prepare pixels and metadata on CPU;
on the EGL owner thread allocate/upload the new atlas and dependent
references; publish a new generation only after all uploads succeed; then
release the previous generation. On failure retain the previous atlas.
Animation dirty rectangles and lightmap changes are uploaded on the EGL
owner thread. Context recovery replays bounded CPU source data.

Resource-pack fixtures must cover vanilla/no-pack, local pack, server pack
enabled before joining, server pack enabled after joining, pack replacement,
disconnect, dimension change, pause/resume and context loss. In particular,
the known regression where a pre-enabled server pack causes missing server
textures is a release-blocking case and must be reproduced/fixed, not waived.

**Tests:** HUD reference captures at multiple GUI scales, Unicode/font patch
bounds, every blend/scissor mode, atlas generation swap rollback, animation
dirty rectangles, lightmap parity, all resource-pack lifecycle cases and
context-loss replay.

### 39.7 Unit G — one EGL Runtime across Launcher, Loading and Game

**Owners:** `android/launcher.rs`, patched `game.rs` construction and
`ApplicationHandler` paths, `gles2_egl.rs`, native EGL owner,
`renderer-loading-gles2.py`, `renderer-game-object.py`,
`renderer-game-dispatch.py` and `renderer-game-lifecycle.py`.

**Contract:** create Runtime only on the Android event/render thread after
the EGL context and surface are current. Runtime is `!Send + !Sync`.
Loading uses that Runtime for loading UI; transition moves the exact same
owner once into Game. The handoff carries the current window/context
generation and is rejected if stale, duplicated, incomplete or performed
off-thread. No boxed `Any + Send` worker replacement context may contain
Runtime. Launcher return, pause, resume, resize, surface loss, context loss,
exit and drop all use the same owner state machine from §23.

Failure rollback is explicit: if initialization or handoff fails, stop
submitting frames, release GL resources while the context is valid where
possible, abandon invalid names after context loss, release the native window
in order, and return a typed startup/render error. Never create a second
EGL owner and never fall back to WGPU on Android GLES2. Desktop WGPU
construction and behavior remain unchanged.

**Tests:** assert owner identity before/after Loading-to-Game transfer;
duplicate transfer; stale window generation; wrong-thread create/use/drop;
pause/resume; surface replacement; context loss; Launcher return; failure
at each initialization stage; desktop WGPU regression baseline.

### 39.8 Cross-unit dependency and integration order

The implementation dependency order is now normative:

1. Freeze source schema and generate ABI declarations/tests (Unit A).
2. Implement Runtime-owned resources, GL state and frame transaction
   validation/targets (Unit B foundations); keep live Game handoff blocked.
3. Implement complete terrain/LOD scheduler and ownership (Unit C).
4. Implement entity/material dispatch and required effects (Units D/E).
5. Implement complete HUD, atlas, font, animation and pack transactions
   (Unit F).
6. Complete sky/fog/weather/dimension coverage and the final pass schedule
   (Unit E), then connect the full Frame transaction.
7. Implement same-owner Launcher/Loading/Game transfer (Unit G) only after
   Runtime implements every required backend method and the complete
   mandatory frame graph.
8. Run every static, Rust, C++, shader, ABI, fixture, idempotence and desktop
   regression gate from a clean checkout. Keep the live integration gate
   fail-closed until all are green.
9. Only then run the single ARMv7/API-22 package build, followed by device
   acceptance. Device absence is reported as unverified, never inferred.

Any change to the schema or an upstream source anchor invalidates generated
ABI tests and every downstream patcher/checker; rerun the complete chain.
Patcher writes must be atomic: stage output, validate all anchors and
postconditions, then replace the target. A partially transformed source is
a hard failure. Each patcher must pass pristine, already-patched, ambiguous
anchor, injected failure and idempotence fixtures.

### 39.9 Single-work acceptance manifest

The one-shot migration is accepted only when all of the following artifacts
exist and pass together:

- generated C/Rust ABI declarations and ARMv7 size/alignment/offset asserts;
- complete Runtime implementation of every Game backend method;
- one-owner event-thread handoff proof;
- complete 71-field validation/consumption map and native Frame encoder;
- pass-graph coverage checker and per-pass positive/negative fixtures;
- terrain metadata/LOD/streaming ownership tests;
- cave visibility and per-section fade numeric reference tests;
- ten-group entity/material tests and shader compile/link fixtures;
- complete HUD/font/atlas/resource-pack lifecycle tests;
- FBO format/completeness, resize and context-loss tests;
- aggregate CPU/GPU/native/Java peak-memory accounting and device measurement;
- clean-checkout patcher idempotence and all integration checkers;
- desktop WGPU regression tests;
- ARMv7/API-22 link/package result and Philips/Mali-450 gameplay evidence.

**Final handoff boundary:** after §39, no further architectural decision is
intentionally deferred to the migration implementer. The contracts, owners,
interfaces, ordering, rejection behavior and required evidence are specified.
The code units and tests listed above are still implementation work. This
document is therefore a closed one-pass implementation specification, not a
claim that migration, APK build, memory target or device gameplay is complete.


## 40. Implementation progress — Frame v1 ABI foundation (2026-12-12)

The first migration unit is now partially implemented on this branch:

| Artifact | Current state | Evidence / remaining gate |
|---|---|---|
| C++ Frame descriptor structs | Added to native prototype and included by the bridge | Android NDK native compile/test is running through `pavohorizon-gles2-native-checks`; full ARMv7 offset set is now asserted |
| C++ descriptor validator | Added; checks ABI version, generation, dimensions, ordered 71 IDs, tags, exact strides, null/empty rules, alignment and bounded byte totals | Validation-only API; it does not submit or draw a Frame |
| C++ bridge validation entry | Exposed as `pavo_gles2_validate_frame_v1` | Not yet connected to a Game frame submission |
| Schema parity checker | Added for all 71 field names, value tags, strides and optional flags | Runs in the native checks and audit workflow |
| Rust ABI patcher | Added; installs `repr(C)` descriptors, tables, validator, ARMv7 layout assertions and bounded aligned `FrameArena` packing | Patcher fixture passed the audit-closure job; full Rust module compilation is reserved for the manual ARMv7 validation job |
| Rust patcher safety tests | Added for idempotence and refusing unowned destination files | Runs in audit-closure |
| Rust payload round trips | Not implemented | Need fixtures for every field and nested arena record |
| Game-to-native Frame call | Not implemented | Must be wired only after pass graph and Runtime are complete |

The C++ descriptor foundation and Rust arena packer are not a complete frame
renderer. Individual Frame v1 fields 29–34 and 42/43 are now decoded and
consumed by dedicated outline/debug and vanilla rain/snow passes, while the
Runtime still rejects the remaining unsupported Frame inputs before clear.
The native terrain/HUD prototype remains a diagnostic subsystem, not a playable
Game backend. The Loading-to-Game owner handoff guard must remain in place.

**Next implementation dependency:** finish the per-field and nested-record
encoders/round-trip tests, then connect the validated packet to a native
Frame transaction. Do not skip ahead to Game handoff. This progress table
supersedes earlier statements in this document that the descriptor types
have not yet been created; it does not supersede the outstanding blockers in
§§11, 14, 36 and 39.


## 41. Frame v1 ABI foundation — verified CI evidence (2026-12-12)

The Frame v1 foundation has advanced beyond the initial descriptor slice:

- `NestedArenaBuilder` now appends aligned nested slices and length-prefixed
  UTF-8 into a bounded per-field arena. It rejects mismatched element
  count/stride lengths and checks the 8 MiB field cap.
- `FrameArena` owns the aligned payload storage and 71 ordered field
  descriptors for the lifetime of the borrowed Frame packet.
- The Android native owner patcher now exposes
  `Backend::validate_frame_v1`. It checks event-thread ownership, requires
  the active `WindowGeneration`, and converts its u64 generation to the
  ABI's u32 with checked conversion before calling
  `pavo_gles2_validate_frame_v1`.
- The native cdylib copy list and link checker now include
  `horizon_gles2_frame_v1.h` and the Rust-to-C++ validation bridge.

**Verified checks:**

- [GLES2 native renderer checks — run 49037768430](https://github.com/ale5is/pvz-port-c-unity/actions/runs/49037768430): success. The Android NDK ARMv7/API-22 native library configured and compiled; embedded GLSL ES 1.00 checks, native renderer checks, schema parity checker, Frame v1 C++ descriptor tests, HUD limits, terrain shader checks, glint tests and LOD fade tests all passed.
- [Android 5 audit-closure checks — run 49037768484](https://github.com/ale5is/pvz-port-c-unity/actions/runs/49037768484): success. The audit inventory, pinned Frame/WGSL source manifests, native ABI/schema parity, Rust patcher idempotence and overwrite-protection fixtures passed.

**Still not verified:** the manual `armv7-api22` validation job was skipped
because it requires an explicit `workflow_dispatch` with
`run_validation=true`. Therefore the generated Rust ABI module, its Rust
unit tests, the Rust-to-C++ FFI wrapper, full Horizon cdylib link, Game
Frame submission, pass graph, gameplay parity and Philips/Mali-450 device
behavior have not been compiled or demonstrated by these two successful
runs. The diagnostic APK was not built.

This closes the first native ABI foundation milestone only. It does not
close the complete Android 5 GLES2 migration or authorize removing the
fail-closed Game handoff guard.


## 42. Frame v1 typed access and host Rust compilation milestone (2026-12-12)

The ABI foundation now includes the next layer needed by the eventual pass
scheduler:

- C++ `FrameFieldId` enumerates the 71 wire fields; CI compares every
  enumerator and numeric ID against the JSON schema.
- `FrameViewV1` binds only after full descriptor validation and provides
  checked scalar and slice access without aliasing casts for scalar reads.
  It retains a borrowed pointer and must not outlive the Frame packet.
- Native tests cover scalar decode, typed array access, empty slices,
  stale generation, malformed field metadata, count semantics and byte caps.
- Rust `NestedArenaBuilder` writes 8-byte-aligned nested slices and
  length-prefixed UTF-8; `FrameArena` retains the backing storage and
  descriptor pointers for the complete synchronous call.
- The Rust native-owner patcher exposes a validation method tied to the
  active EGL owner thread and generation, with checked u64-to-u32 conversion.

**Verified CI:**

- [Native renderer checks — run 49038145175](https://github.com/ale5is/pvz-port-c-unity/actions/runs/49038145175): success. ARMv7/API-22 NDK native compilation, embedded GLSL compilation/checks, schema/field-ID parity, Frame v1 descriptor and typed-view tests, renderer/HUD/terrain checks, glint and LOD tests all passed.
- [Audit closure and Rust ABI fixture — run 49038121311](https://github.com/ale5is/pvz-port-c-unity/actions/runs/49038121311): success. The patcher-generated Rust module compiled with stable `rustc`; its arena/layout/nested-payload tests passed, and idempotence/overwrite-protection fixtures passed.

The Rust module compile above is a host compile of the generated module. The
manual ARMv7 Rust target validation job is still skipped; it must verify
`repr(C)` size/alignment/offset assertions on the actual
`armv7-linux-androideabi` target and compile the full Horizon cdylib.

**Still missing before Game integration:** a field-specific encoder from
`crate::frame::Frame` for all 71 fields and every nested record, cross-language
Rust/C++ round-trip fixtures for those payloads, and a native
`submit_frame_v1` transaction that consumes the validated view. The typed
view and arena are foundations; they do not render a frame. Do not connect
the Game dispatch or remove the fail-closed Loading handoff yet.


## 43. ABI fixture boundary correction (2026-12-12)

The generated Rust `FrameArena::new` constructor accepts pre-encoded opaque
payloads. It validates descriptor shape, field order, value tags, strides,
counts, alignment and aggregate memory bounds. It does **not** encode
`crate::gfx::Frame`, validate the semantics of nested offsets, or establish
that the payload bytes preserve the source frame.

The prior test name `arena_owns_aligned_payloads_and_validates_complete_frame`
could be read as proving more than it does. It is now named
`abi_fixture_owns_aligned_payloads_and_validates_descriptor_shape_only`,
and the constructor documentation explicitly limits its proof boundary.
Zero-filled field payloads are ABI-layout fixtures only, never a valid
substitute for a live Frame encoder.

Change: commit
[99ca6af1b9f98b991b1fd96e75d4b71238f8bb8c](https://github.com/ale5is/pvz-port-c-unity/commit/99ca6af1b9f98b991b1fd96e75d4b71238f8bb8c).

This correction does not close Unit A. The field-specific Rust encoder,
nested-record round trips, native Frame transaction and Game dispatch remain
unimplemented. The fail-closed handoff stays enabled.


## 44. Composite Frame payload extent — mandatory ABI correction

The original descriptor had no byte length for a field payload. That made
composite records unsafe: HUD, clouds, lightning, screen quads, border data,
and post-effect requests contain nested offsets/counts, but native code could
not prove that those offsets stayed inside the Rust allocation. A pointer plus
the fixed header stride is not a bound for the nested arena.

The Frame descriptor now carries `PavoSliceV1.payload_bytes`, the complete
readable extent beginning at `data`:

- ARMv7 `PavoSliceV1`: 20 bytes, alignment 4; `payload_bytes` offset 16.
- ARMv7 `PavoFrameFieldV1`: 28 bytes, alignment 4.
- `PavoGles2FrameV1`: remains 48 bytes, alignment 8.
- Validation requires `payload_bytes >= element_count * element_stride`,
  `payload_bytes <= 8 MiB`, and aggregate payload extents <= 16 MiB.
- Zero-count optional/collection fields must have a zero extent.
- Native typed array reads check the full array extent before exposing a view.
- Rust arena descriptors publish the actual owned byte-vector length, not
  merely the fixed-record header size.

Files updated: native ABI header and C++ tests, Rust ABI patcher/generator,
Rust patch checker, native ABI checker, and the authoritative wire schema.

This is a prerequisite for nested serializers; it does not pretend that the
71-field Frame encoder or native pass consumer has been completed. Keep the
runtime fail-closed until those components exist and their round-trip tests pass.


## 45. Exact payload extent policy by field

The new `payload_bytes` bound is not a blanket permission to append arbitrary
data to every field. Only fields with nested arena data may extend beyond the
fixed top-level record:

- 35 `hud`: vertices, font pixel patches, blend runs.
- 47 `clouds`: bitmap bytes.
- 48 `lightning`: bolt records.
- 56 `screen`: screen-quad vertex arrays.
- 58 `border`: border side indices.
- 71 `post_effects`: bounded UTF-8 effect IDs.

Every scalar, flat array and fixed record must have exact
`payload_bytes == element_count * element_stride`. Rust and native validators
reject an oversized extent on a non-composite field. Rust and C++ tests cover
both accepted nested HUD extents and rejected scalar over-allocation.


## 46. Native nested-span reader

`FrameViewV1::read_composite` exposes the full bounded byte extent only for
the six composite field IDs. `FrameViewV1::read_nested_span` then resolves a
nested offset/count/stride tuple with:
- exact schema stride matching;
- zero-count/zero-offset handling;
- 8-byte offset alignment;
- checked 64-bit count × stride multiplication;
- checked offset + byte range against the parent field's `payload_bytes`.

The C++ fixture exercises a HUD vertex span, rejects an unaligned offset and
an out-of-bounds range, and verifies empty-slice behavior. This provides the
safe primitive required by the future native HUD/cloud/lightning/screen/border/
post decoders; it is not itself those decoders or a complete frame consumer.


## 47. Composite wire headers are now byte-exact

The parent field arena and the embedded record headers use different slice
types. `NestedSliceV1` (16 bytes) is only a Rust-side builder descriptor;
the wire header is `NestedSliceRefV1` (offset + count, 8 bytes). Stride and
element type are fixed by the containing record schema. Confusing these two
would shift every following HUD/cloud/lightning/border/post field.

The wire schema now records byte offsets and sizes for the HUD (84 bytes),
cloud input (88), lightning input (16), border draw (364), post request (52),
screen quad (200), font patch (24), HUD blend run (28), HUD blend (20),
lightning bolt (32), UTF-8 reference (8), and post globals (36). The native
and Rust validators treat only Frame IDs 35, 47, 48, 58 and 71 as composite;
ID 56 is a flat array of 200-byte screen quads and must have exact payload
extent. Static checking rejects out-of-record fields and overlapping ranges.

This closes the record-layout ambiguity, not the field encoder or native
decoder. No Frame submission path is enabled by this change.


## 48. Rust-side nested arena preflight

The Rust ABI generator now emits concrete `repr(C)` wire structs for the
composite headers and checks their sizes against the schema. It also validates
owned composite payloads before they can be placed in a Frame packet:

- HUD: vertex, font-patch and blend-run spans; patch pixel byte counts;
  ordered vertex ranges and blend tags; finite HUD/portal floats.
- Clouds: bitmap dimensions capped at 65,536 pixels, exact bitmap byte count,
  canonical bitmap booleans and finite camera/UV/color/time inputs.
- Lightning: bounded bolt span, finite world positions and UV.
- Border: rebuilt boolean, finite vertices/transforms and side indices 0..3.
- Post effects: at most 32 UTF-8 IDs, each 1..128 bytes, bounded references,
  finite blur/globals and canonical RGSS boolean.
- Screen: exact 200-byte records, finite vertex attributes, valid blend and
  sampling tags. Screen field 56 remains a flat array, not a nested arena.

Malformed-range/tag tests now exercise each decoder. These checks operate on
Rust-owned bytes before descriptor construction. The native consumer must
still repeat the same validation for untrusted FFI packets, then decode and
execute the complete pass graph; neither has been completed by this section.


## 49. Updated FrameArena proof boundary

The earlier section 43 described `FrameArena::new` as descriptor-only
validation. That statement is superseded: it now validates the five nested
composite header families and flat screen-quad tags before allocating the
borrowed ABI packet. It still does not serialize the actual upstream
`gfx::Frame`, and these checks are not a substitute for native-side
revalidation. The C++ bridge currently exports validation only, not a
`pavo_gles2_submit_frame_v1` transaction.


## 50. Native-side composite revalidation

The C++ ABI validator now repeats the Rust-owned composite checks on the
borrowed FFI payload before accepting a frame: bounded nested spans, HUD
vertex/patch/run ranges, cloud bitmap and camera values, lightning positions,
border sides, post-effect UTF-8 references, screen blend/sampling tags, and
finite float data. The native bridge therefore no longer treats a valid
top-level descriptor as proof that nested offsets are safe.

The C++ test covers malformed nested spans and tags directly, plus a malformed
HUD reference passed through the top-level `validate_frame` path. Rust and
native validators use the same five composite IDs; screen quads remain a
flat fixed-stride array. This still validates data; it does not yet decode
all fields into a complete renderer transaction.


## 51. Typed native nested-array access

`FrameViewV1::read_composite_header<T>` now requires `sizeof(T)` to equal
the parent field's fixed schema stride. `read_nested_array<T>` additionally
requires the caller's schema stride to equal `sizeof(T)`, validates the
nested offset/count range and alignment, and only then returns a typed view.
The HUD vertex fixture verifies the 36-byte record path and rejects a
35-byte mismatch. This is a decoding primitive; field-specific decoders still
need to populate renderer inputs and the native transaction.


## 52. Upstream Frame v1 encoder added (Android target)

The generated Rust ABI module now includes an Android-only
`encode_frame(&crate::gfx::Frame, ...)` entry point that constructs all 71
ordered field payloads from the pinned upstream `Frame`. It serializes the
flat vertex/entity/weather/pack/lightmap fields and builds the five composite
arenas (HUD, clouds, lightning, border, post effects), including their nested
offset/count references. It rejects HUD inline profile metadata rather than
silently dropping it; Game must resolve those CPU-owned profiles first.
Post-effect resource-root identity is an explicit `post_root_token` input.

The encoder is guarded by `target_os = "android"`; host ABI fixture tests do
not compile that target-specific path. It must be cross-compiled against the
pinned Horizon source and connected to Runtime before this can be called
migration-ready. The native transaction/pass graph and the fail-closed
renderer gate remain outstanding.


## 53. ARMv7 cross-compilation gate

The Android API-22 diagnostic workflow now supports an explicit
`[armv7-validation]` push marker in addition to manual dispatch. The next
marked run is intended to compile the Android-only 71-field encoder against
the pinned Horizon source for ARMv7/API22. The job must pass before the
encoder can be treated as build-verified; it does not validate device
rendering or replace the remaining Runtime/native pass-graph integration.


## 54. Re-run Android 5 compile after EGL guard checker correction

The first marker-triggered ARMv7 run reached the EGL ownership audit but stopped
because its expected guard-call count was stale (17 versus the 18 actual
guarded Runtime paths). The source guards themselves all passed their
individual checks. The checker now expects 18; a second marker-triggered run
will continue through the Android renderer patch, Rust ARMv7 cross-check and
cdylib link so the new Frame encoder can be compiled rather than inferred.


## 55. LOD checker correction before ARMv7 compile

The second ARMv7 run passed the EGL lifecycle audit and native backend
integration steps, then stopped at a stale LOD ordering assertion: the renderer
intentionally uses allocation-free `std::sort` with a total ordering instead
of `std::stable_sort` on the 1 GB target. The checker now validates the
current total-order comparator (coarse LOD, fade level, then map key).


## 56. Terrain backend checker aligned with current upload API

The next ARMv7 run passed native renderer compilation and EGL ownership, then
stopped in the terrain contract checker because it still required an obsolete
`renderer.upload_section(*key, mesh, eye_in_section)?` call. The current
patcher emits the ownership-safe `renderer.upload_section(key, &mesh,
eye_in_section)` call and retains failed meshes for retry. The checker now
validates the current call shape.


## 57. Historical: boxed Game renderer ownership covered every WGPU creation path

Superseded by the 2026-12-20 ARMv7/API-22 compile: the boxed owner was later
found to be premature because hundreds of direct WGPU consumers remained. The
active Game owner is concrete WGPU again; see the reverted-experiment section.

The Android validation run passed the backend contract, terrain streaming,
ABI installation, Game frame dispatch, Launcher lifecycle and loading HUD
steps. It then found that Game constructs its WGPU renderer in three separate
paths (two direct assignments and one match arm), while the object-safe owner
patcher only boxed one. The patcher and checker now require all three
construction paths to produce the `Box<dyn GameRendererBackend>`; Loading's
separate concrete WGPU fallback remains unchanged.


## 58. Historical: box the post-GLES2 WGPU fallback binding (reverted)

The ownership patcher was still matching the pre-GLES2 name `Ok(r)`, while
the loading-GLES2 patcher deliberately renames the fallback binding to
`Ok(renderer)`. The three Game construction paths are now matched against
the actual post-loading-patcher source: two direct `self.renderer` statements
and one `Ok(renderer)` match arm. All three are boxed; Loading's own renderer
remains concrete.


## 59. Historical: correct Game ownership patch after Loading GLES2 rewrite (reverted)

The ownership patcher now targets the actual source produced by the preceding
Loading GLES2 step: the WGPU fallback match arm is named `Ok(renderer)`, not
the earlier `Ok(r)`. Its postconditions require two direct Game renderer
assignments plus that one match arm to be boxed, while preserving Loading's
separate concrete fallback. The Python patcher syntax and exact marker strings
were corrected before retrying the ARMv7 workflow.


## 60. HUD animation parity checker corrected

The Android pipeline now passes Game renderer object ownership, all three
WGPU construction paths, and the backend contract steps. It then stopped at a
stale HUD interpolation assertion: the adapter performs the same rounded
thousandth blend in-place using `*a` (avoiding a third pixel buffer), while
the checker still searched for the old by-value variable spelling. The
checker now verifies the actual in-place equation.


## 61. Live-renderer gate marker alignment

The latest manual-gate diagnostic reached the live-renderer gate after all
Game backend ownership, Loading EGL lifecycle, terrain streaming, HUD atlas
replacement and animation checks passed. Two reported items were stale
assertions rather than missing draw calls: the End-sky fail-closed reason now
includes “or End sky sprite”, and Loading uses the animated
`draw_pages_at(..., animation_tick)` API before `present`. The gate now
accepts those exact current source contracts. The partial frame still rejects
unsupported passes; no fail-closed condition was removed.


## 62. ARMv7 workflow trigger restored to manual-only

The temporary `[armv7-validation]` push trigger was reverted after the live
renderer gate correctly rejected source-push compilation of a non-playable
renderer. The ARMv7/API-22 job again requires an explicit manual
`workflow_dispatch` with `run_validation=true`; diagnostic APK preparation,
packaging and upload remain additionally gated by `build_diagnostic_apk`.
No gate was removed and no diagnostic APK was produced.


## 63. Runtime now exercises the source Frame v1 encoder before clearing

The partial GLES2 Runtime now obtains the current EGL drawable size, converts
the active 64-bit window generation to the ABI's checked 32-bit generation,
increments a monotonic frame sequence, encodes all 71 source Frame fields,
and synchronously calls the native `validate_frame_v1` entry point before
`begin_frame` clears the surface. The packet remains alive for the complete
native validation call and is then dropped; native code retains no Rust
pointers. Post-effect root token is zero because the current partial path
rejects post effects before reaching the encoder.

This connects the encoder to the real Android frame path and makes malformed
or unsupported serialized data fail before presentation. It is still only
validation, not a native frame consumer or complete pass graph. The
fail-closed unsupported-pass guard remains in place.


## 58. Correct Game renderer Result-arm spelling from pinned source

The ARMv7 run reached Game renderer ownership and exposed a patcher inventory
assumption: the third upstream construction path is spelled
`Ok(r) => self.renderer = Some(r)`, not `Ok(renderer)`. The source patcher
and its checker now match the exact pinned Horizon 0.7.8 source spelling and
still require two direct assignments plus one Result match arm to be boxed.


## 64. Inline HUD profile data remains an explicit fail-closed input

Before Frame v1 encoding, Runtime now rejects a HUD batch whose
`inline_profiles` list is nonempty. Those profile references are CPU-owned
and must be resolved by Game before native submission; the encoder does not
silently omit them. This check occurs before any EGL back-buffer clear.


## 59. Re-run exact Game ownership patcher on ARMv7

The pinned-source patcher now handles the actual `Ok(r)` match arm. Run the
full Android API-22 validation on this exact branch head; the preceding
`11d9df0` workflow only completed audit-closure because the ARMv7 job was
not selected. This marker deliberately schedules the cross-compile gate.


## 60. EGL lifecycle guard inventory: 19 guarded operations

The next ARMv7 attempt passed SDK/NDK setup, native GLES2 compilation,
embedded GLSL ES 1.00 compilation, Frame ABI checks, HUD buffer bounds and
native LOD/glint tests. It then stopped at the EGL lifecycle checker because
the generated Runtime now has 19 guarded surface-attachment operations, while
the checker still expected 18. The source inventory was counted directly;
the checker now expects all 19.


## 61. Optional stars presence uses canonical bool32 encoder

The new host-side encoder test caught a stale field-53 conversion: the
production encoder used `u32::from(bool)` while the generated ABI module and
checker define the explicit `bool32` wire conversion. Field 53 now calls
`bool32(frame.stars.is_some())`, matching the fixed-width BOOL32 schema.


## 65. Host compilation of the complete Frame encoder

The ABI patcher test fixture now provides minimal type-compatible upstream
Frame modules and compiles the generated `gles2_frame_v1.rs` as a Rust test
crate with the Android encoder helpers enabled under `cfg(test)`. CI confirms
that the full source encoder compiles, and all Rust arena/layout tests pass.
This is a host compile against exact field-shaped fixtures, not an ARMv7
cross-compile or a substitute for compiling the pinned Horizon crate.


## 66. End sky and End flash use the native GLES2 celestial pass

The End-sky dome is now prepared before framebuffer clear: the six
camera-centered 16×16 tiled faces are built from the upstream atlas UV
rectangle, converted to native entity vertices and cached by UV. Its source
and converted counts are included in the pre-clear CPU/GPU capacity reserve.
The dome is drawn through the dedicated celestial shader, not the ordinary
entity material path. It uses the same `vs_entity` vertex transform as the
upstream `celestial_pipeline`. Its vertices use the exact upstream celestial overlay
2 and zero packed light; `entity.wgsl` makes overlay 2 unlit, so the dome does
not sample the dynamic world lightmap. This is required for parity: a nominal
`0x0F0F` light coordinate is not guaranteed to return white after gamma,
darkness, night-vision and boss-fog lightmap updates. The shader uses
`GL_ALWAYS`, disables depth writes and
scissor, applies additive RGB with destination-alpha attenuation, and bypasses
normal normalization, entity alpha cutout, glint and fog. The shared path also
consumes Frame v1 field 52 only when `end_sky` is active, drawing the End flash
after the dome with the upstream tier-derived alpha mark. The field-52 input is
validated for complete quads, overlay 2, tiers 0–4, zero normals, normalized UVs
and absence of OIT/reserved bits. The C++ path requires overlay 2 for both the
generated End dome and field-52 End flash; it rejects overlay 0 rather than
depending on a fullbright lightmap coordinate. The pure geometry builder has
host assertions for all 6 faces, vertex count, positions, UVs, tint, overlay 2
and zero packed light.

This is deliberately not Overworld sky parity: the Overworld skybox/sun/moon,
sky occlusion, dark disc, stars, Nether sky and title panorama remain
fail-closed. The background-only shader source does not bypass that gate.
Vanilla rain/snow and outline/debug are covered by the later Frame v1 passes in
§39; water, clouds, lightning, generic particles, post, border and remaining
first-person passes are still incomplete.

## 67. Re-audit against branch head 70220a1 (2026-12-13)

This section is a historical snapshot of branch head `70220a1` (2026-12-13).
Its per-feature status below is superseded by the later dated reconciliations,
especially §§94–96. It does not change the acceptance boundary in §§36 and 39.

### 67.1 Exact branch and workflow evidence

Audited branch: `port/android-5-low-end`.

Audited branch head:
`70220a1b8614350340b91d9b1ce8933bb8cc2214`.

Pinned upstream remains:
`horizon-rust/horizon@68a2c4dd1b9a9e511ad3758a79ab772b6f9e5b29`.

Verified workflows at this head:

- Native renderer run [49048675958](https://github.com/ale5is/pvz-port-c-unity/actions/runs/49048675958), run #650: success. Its job completed the Android NDK ARMv7 native GLES2 library configuration/compile, embedded GLSL ES 1.00 compile, Frame v1 metadata/descriptor validation, native ABI/overlay/texture checks, HUD allocation limits, terrain shader contract, glint and LOD tests.
- Audit closure run [49048675984](https://github.com/ale5is/pvz-port-c-unity/actions/runs/49048675984), run #1352: audit-closure success. It checked the static inventory, exact pinned Frame fields/types, 24 WGSL entry points and bindings, core shader interfaces, Frame ABI metadata and Rust patcher idempotence/conflict behavior.
- The `armv7-api22` job in run #1352 was **skipped**. These two successful runs therefore do not prove that the generated Android-only Rust encoder or complete Horizon cdylib cross-compiles for `armv7-linux-androideabi`.

The audit-closure step is explicitly named “static only; not migration-ready”.
Do not reinterpret its green result as live-renderer acceptance.

### 67.2 Changes since the prior audited head

At this historical head, the branch had added a native End-sky draw path and
tests for its CPU geometry builder. The implementation:

- builds six camera-centered tiled faces using the upstream End-sky atlas UV rectangle;
- caches converted native entity vertices and rebuilds them when the UV rectangle changes;
- draws through the existing native entity batch path before terrain;
- updates the active frame lightmap before drawing the fullbright End-sky vertices;
- rejects an End-sky sprite if the End-sky frame flag is absent.

The exact implementation is generated by
`patches/horizon-078/gles2-native-build.py` in
`Runtime::draw_end_sky` and `Runtime::render_terrain_and_hud`.
At that head this was one additional pass. The later Runtime source now also
contains selected Overworld sky/celestial, cloud, weather and lightning paths;
see §§94–96 for their current partial scope and remaining limitations. This
historical paragraph must not be used as the current pass inventory. Block
outline/debug geometry is handled by the separate Frame fields 29–34 line pass.

### 67.3 Historical real-frame support boundary

The current Runtime path remains deliberately named
`render_terrain_and_hud` and explicitly rejects unsupported Frame inputs
before framebuffer clear. The supported path is still a subset:

- terrain section solid and translucent draws using the current native
  terrain renderer and staged Horizon meshes;
- the currently implemented entity/material batches, including the
  tested item/armor glint paths and selected overlays;
- the current GLES2 HUD batch and atlas update path;
- lightmap generation from the active Horizon Frame;
- bounded block outlines (including high-contrast strokes), depth-tested and
  on-top debug lines, and the no-fog crosshair pass from Frame fields 29–34;
- End sky under the specific flag/sprite conditions described above.

The list in this historical section is superseded. Current source-level support
and rejection status is recorded in §§94–96. In particular, clouds, vanilla
weather, lightning and selected celestial/sky draws now have Runtime/Frame
decoders, preparation and draw calls. They remain partial passes inside a
Runtime that is not handed off to Game; their presence does not establish full
sky/weather parity or playable integration. The supported hand subset consumes
fields 54/55; this does not close the remaining entity/hand graph.

This list is derived from the current pre-clear rejection chain in
`gles2-native-build.py`; it is the operative guard, not a claim that each
rejected subsystem has a complete replacement.

### 67.4 Remaining implementation units — no prose-only closure

The migration is still blocked on these concrete code and test deliverables:

1. **ARMv7 ABI build:** run the manual `armv7-api22` job with validation
   enabled and diagnostic APK packaging disabled. Confirm generated
   `repr(C)` layout assertions, Android-only Frame encoder, Rust-to-C++
   FFI and full Horizon cdylib link on the target.
2. **Native Frame consumer:** implement the C++ field decoders and
   `pavo_gles2_submit_frame_v1`/equivalent transaction; native validation
   alone is not a consumer. Keep Rust packet storage alive only for the
   synchronous call and copy any retained data into bounded native-owned
   resources.
3. **Complete pass graph:** replace the partial transaction with a validated
   pass schedule that consumes every required Frame field and establishes
   and restores GL state for every pass. No clear/present is allowed if a
   required pass is unsupported or fails.
4. **World passes:** implement and test Overworld sky/celestial/fog,
   dimension transitions, weather, clouds, lightning, water/underwater,
   border, particles, dynamic lights and the required portal/screen behavior.
5. **Entities/materials:** finish all ten material groups, animation,
   lighting, culling, overlays, alpha, depth and ordering; add positive and
   negative source-to-native fixtures for each group.
6. **Terrain visibility:** connect cave visibility and per-section fade to
   the live Game visibility graph and streaming lifecycle; preserve retry,
   eviction, dimension and context-generation semantics.
7. **HUD and resources:** resolve inline profile inputs in Game, complete
   font/text/chat/inventory/screen parity, atlas animations and local/server
   resource-pack transactions. Specifically test a server pack enabled
   before joining, enabled after joining, replaced, disconnected and replayed
   after context loss.
8. **Owner handoff:** retain one event-thread-owned EGL Runtime from Loading
   through Game; exercise pause/resume, resize, surface replacement, failed
   initialization and context loss without creating a second owner or
   invoking Android WGPU fallback.
9. **Acceptance evidence:** run all positive/negative fixtures, desktop WGPU
   regression tests, clean-checkout patcher/idempotence checks, aggregate
   memory accounting and the full ARMv7/API-22 link. Then perform gameplay
   acceptance on Philips QM152E or a representative Mali-450/API-22 device.
   Device evidence cannot be inferred from emulator or compile results.

### 67.5 Exact status

- Source inventory and one-pass architecture/handoff specification:
  **closed**.
- Native C++ GLES2 diagnostic library and embedded shaders:
  **verified at run #650**.
- Static source/schema/patcher audit:
  **verified at run #1352**.
- End-sky subset:
  **implemented in source and covered by host geometry tests**.
- Android-only Rust encoder cross-compile at ARMv7/API22:
  **not verified by run #1352 (job skipped)**.
- Native Frame submission/pass graph and complete vanilla gameplay:
  **not implemented**.
- Playable APK and Philips/Mali-450 device acceptance:
  **not verified; must remain blocked**.

The next implementation gate is the explicit ARMv7/API-22 Rust/cdylib
validation, followed by the native Frame consumer and complete pass graph.
Do not remove the Loading-to-Game fail-closed guard until those dependencies
and the required vanilla feature matrix pass.

## 68. Frame v1 scalar finite-value validation gap (2026-12-13)

A deeper review of the generated Rust validator and native C++ validator found
a safety gap not covered by the current schema-parity checks.

### 68.1 Observed implementation

Both validators enforce descriptor shape, field order/type/stride, optional
counts, pointer/null rules, alignment, payload extents and aggregate byte
caps. Semantic finite-value checks are currently dispatched only for the
composite fields 35 (HUD), 47 (clouds), 48 (lightning), 58 (border), 71
(post effects), plus flat screen field 56.

The composite validators check many of their embedded floats. However, the
ordinary top-level scalar/array records and the flat terrain/entity/weather
payload families do not receive a general finite-value scan in
`validate_frame`. The Rust `FrameArena::new` calls this same validator,
so it does not close the gap before FFI either.

### 68.2 Affected field families

The missing top-level finite checks include, at minimum:

- camera/eye F64 vectors (1, 5), yaw/pitch/FOV/eye rotation and bob/spin
  matrices (2–4, 6, 8–9);
- Sky (10), distance/detail distance/depth far (13–14, 16), optional water
  plane and End-sky UV (18, 24), environment/water fog and optional FogData
  (25–27);
- glint alpha/ticks (36–37), source entity vertices (39–40, 49–52, 54),
  weather vertices/time (42–43), dynamic and colored light arrays (44–45);
- optional stars matrix/brightness (53), hand FOV (55), mixed PackInputs
  float members (57), global/shader time and portal/crumbling UVs (59–62),
  darkness/night vision/flicker/boss darkening (64–67), optional menu blur
  and chunk fade (68, 70).

This list excludes integer/boolean-only members inside mixed records. The
field-local float byte ranges must be explicit; a blanket scan of an entire
mixed record would misinterpret integer bits as floats.

### 68.3 Required correction before ABI freeze

1. Add explicit finite-span metadata to
   `android5-frame-v1-wire-schema.json` for each float-bearing field,
   including record stride and repeated-array behavior. Mixed records must
   list only their float byte ranges.
2. Generate/validate the same span table in Rust and C++. Decode little-endian
   F32/F64 values without unaligned aliasing and reject NaN and either
   infinity with a dedicated, matching `NonFinite` Frame error.
3. Apply the finite-span check after pointer/extent validation and before a
   Frame is accepted. Keep nested composite checks for their own offset/tag
   semantics; finite checks do not replace those checks.
4. Add malformed fixtures for NaN, +infinity and -infinity in every top-level
   scalar, vector, matrix and repeated record family, plus valid boundary
   finite values. Include mixed PackInputs and source vertex layouts to prove
   integer fields are not scanned as floats.
5. Verify both Rust-owned FrameArena construction and direct C++ FFI
   validation reject the same malformed packet before any clear, upload,
   resource mutation or present.

Until this correction and paired Rust/C++ tests pass, the Frame v1 validator
must not be described as semantically validating all 71 fields. Its current
proof is descriptor safety plus composite/screen semantic validation.
This is an ABI freeze blocker and supersedes any broad reading of the finite
value statement in §25.2.


## 69. Finite-span ABI correction — exact wire offsets and paired implementation contract

This section resolves the byte-layout investigation required by §68. It is
an exact implementation map derived from the checked-in Frame v1 wire schema
and its record encodings. It does **not** claim that the finite-span validator
has already been implemented. The ABI remains unfrozen until the Rust and C++
validators consume this map and the negative fixtures pass.

### 69.1 Canonical finite-span representation

Add a top-level schema member `finite_validation` keyed by field ID. Each
entry must declare:

- `element_stride`: exact wire stride already used by `FIELD_STRIDES`;
- `repeat`: `element_count` for ordinary flat slices, or `one` for scalar,
  vector, matrix and optional fixed records;
- `spans`: ordered byte ranges `{offset, width, kind}`, where `kind` is
  `f32` or `f64`; the range is relative to one element;
- `presence`: `always` or `when_count_is_one` for optional values.

All ranges are half-open. A validator must check
`offset + width <= element_stride`, require width to be a multiple of the
selected scalar width, and use checked arithmetic for every element and span.
The table must contain no integer, bool, packed color, normal, index, offset,
count, tag, pointer or UTF-8 bytes. No inferred C/C++ struct padding is part
of the wire format.

### 69.2 Exact top-level field map

The following is the normative finite-span map. `(offset,width)` is in bytes
per element; `f32` and `f64` specify the decoder. A range with multiple
scalars is scanned at the indicated scalar width.

| IDs | Field / wire element | Stride | Kind and ranges |
|---|---|---:|---|
| 1, 5 | camera, eye — F64X3 | 24 | f64 (0,24) |
| 2, 3, 4, 13, 14, 16, 36, 37, 55, 59, 60, 65, 66, 67, 70 | scalar F32 | 4 | f32 (0,4) |
| 6 | eye_rotation — F32X2 | 8 | f32 (0,8) |
| 8, 9 | bob, spin — column-major MAT4 | 64 | f32 (0,64) |
| 10 | SkyV1 | 128 | f32 (0,128) |
| 18 | optional water_plane — F32 | 4 | f32 (0,4), when count=1 |
| 24 | optional end_sky_sprite — F32X4 | 16 | f32 (0,16), when count=1 |
| 25 | optional environment_fog — F32X2 | 8 | f32 (0,8), when count=1 |
| 26 | water_fog — F32X3 | 12 | f32 (0,12) |
| 27 | optional FogDataV1 — F32[10] | 40 | f32 (0,40), when count=1 |
| 29 | repeated outline F64X6 | 48 | f64 (0,48), repeat element_count |
| 32, 33, 34 | repeated debug line F32X8 | 32 | f32 (0,24), f32 (28,4), repeat element_count; packed ARGB bytes [24,28) are excluded from finite-float validation; each GLES2 pass is capped at 16,384 records and oversized frames fail before clear |
| 39, 40, 49, 50, 51, 52, 54 | repeated EntityVertexV1 | 44 | f32 (0,20), f32 (36,8), repeat element_count |
| 42 | repeated WeatherVertexV1 | 80 | f32 (0,52), repeat element_count |
| 43 | WeatherTimeV1 | 16 | f32 (0,16) |
| 44 | repeated dynamic-light F32X4 | 16 | f32 (0,16), repeat element_count |
| 45 | repeated ColoredLightV1 | 32 | f32 (0,32), repeat element_count |
| 53 | optional StarsV1 (MAT4 + brightness) | 68 | f32 (0,68), when count=1 |
| 57 | PackInputsV1 | 208 | f32 (8,8), f32 (20,4), f32 (36,4), f32 (52,8), f32 (80,128) |
| 61 | End portal sprites — F32X8 | 32 | f32 (0,32) |
| 62 | crumbling sprite — F32X4 | 16 | f32 (0,16) |
| 64 | darkness — F32X2 | 8 | f32 (0,8) |
| 68 | optional menu_blur — F32 | 4 | f32 (0,4), when count=1 |

Fields 7, 11, 12, 15, 17, 19–23, 28, 30–31, 38, 41, 46, 63 and 69 have no
top-level floating-point spans. Field 56 is already validated by the
ScreenQuadV1 validator (each 200-byte quad has its first 192 bytes as F32);
do not double-count it in the top-level table. Fields 35, 47, 48, 58 and 71
are nested composites and retain their record-aware validators. Their nested
integer headers and byte payloads must never be scanned as floats.

### 69.3 Mixed-record offsets — why whole-record scanning is forbidden

The entity wire record is exactly 44 bytes:
position F32[3] at 0..12, UV F32[2] at 12..20, layer U32 at 20..24,
color U32 at 24..28, light U32 at 28..32, normal I8[4] at 32..36,
glint UV F32[2] at 36..44. Therefore only 0..20 and 36..44 are finite spans.

The weather wire record is exactly 80 bytes:
position F32[3] at 0..12, UV F32[2] at 12..20, rectangle F32[4] at
20..36, animation F32[4] at 36..52, bases U32[4] at 52..68, and
color/light/snow packed U32 values at 68..80. Therefore only 0..52 is scanned.

PackInputs is exactly 208 bytes:
day_time I64 at 0..8; rain/thunder F32 at 8..16; eye_in I32 at 16..20;
blindness F32 at 20..24; eye_light I32[2] at 24..32; hide_gui BOOL32 at
32..36; brightness F32 at 36..40; biome/category/precipitation I32[3] at
40..52; temperature/rainfall F32 at 52..60; biome_known BOOL32 at 60..64;
held_items/held_light I32[2] at 64..80; mod_params F32[32] at 80..208.
Only 8..16, 20..24, 36..40, 52..60 and 80..208 are scanned.

### 69.4 Required implementation algorithm

1. Extend the JSON schema with the map in §69.2. Reject schema entries whose
   field ID is absent, whose stride differs from the existing field stride,
   whose range exceeds the stride, whose scalar width is invalid, or whose
   repeat/presence mode contradicts the field's collection/optional metadata.
2. In `renderer-frame-v1-abi.py`, derive Rust constants from the schema;
   do not maintain a second handwritten Rust list. For each field, emit a
   compact span descriptor table with scalar kind, offset and width. The
   runtime loop first completes the existing pointer/extent/stride checks,
   then scans the declared spans over the declared elements.
3. Decode F32/F64 from little-endian byte arrays using
   `from_le_bytes`/bit conversion. Never cast an arbitrary payload pointer
   to `float*` or `double*`; payload addresses are not guaranteed to meet
   native alignment. Preserve exact f64 checks for world coordinates.
4. Add `NonFinite` to the Rust and C++ `FrameError` enums at the same numeric
   ordinal, append it without renumbering existing values, and return it
   with the offending field ID. Composite validators must also map their
   non-finite result to this error rather than `InvalidCount`.
5. Generate the matching C++ constexpr span table from the same schema in
   the native header generator. C++ reads bytes with `memcpy` into a local
   `uint32_t`/`uint64_t`, converts the bit pattern with `memcpy` into a
   local float/double, then calls `std::isfinite`. It must not reinterpret
   potentially unaligned payload memory.
6. Run the scan in both Rust `FrameArena::new` validation and native
   `validate_frame`, after structural range validation and before
   `FrameViewV1::bind` succeeds. The Runtime already calls native validation
   before `begin_frame`; retain that ordering. No clear, GL upload, texture
   mutation, draw or present may precede validation.
7. Keep composite offset/tag/UTF-8/bitmap validation separate. The new
   finite-span table is additive; it does not replace nested arena validation.

### 69.5 Minimum paired fixture matrix

For every declared scalar kind and every field family, construct byte-exact
valid and invalid fixtures. For every float span, test a finite normal value,
the largest/smallest finite representable values where meaningful, NaN,
positive infinity and negative infinity. For repeated records, corrupt the
first, middle and last record independently. For optional fields, test both
count=0 (no bytes/no scan) and count=1. For mixed entity/weather/PackInputs
records, set all integer-only regions to bit patterns that would be NaN or
infinity if misread as floats, and verify the frame remains accepted; then
inject NaN/±Inf into each declared float region and verify rejection.

The same serialized packet corpus must be consumed by:
- Rust `FrameArena::new` tests;
- native C++ `validate_frame` tests;
- the exported Rust-to-C++ validation bridge test.

For each malformed packet, assert the same `NonFinite` error and field ID
from Rust and C++, and assert the Runtime has not called clear/upload/draw/
present. Add schema coverage checks proving every float-bearing top-level
field is declared and every declared span is in-bounds. Add a negative
checker fixture that deliberately changes one offset/stride and must fail.
Keep the existing descriptor, composite, field-order, ABI layout and
encoder 1..71 exactly-once checks.

### 69.6 Current CI evidence after the §68 discovery

The latest checked runs on this branch are:

- Native renderer run **49049290000**: success. The job completed NDK
  configuration/compile of the native ARMv7 GLES2 library, GLSL ES 1.00
  compile, Frame metadata checks, native ABI/overlay/texture checks, HUD
  allocation limits, terrain shader contract, Frame descriptor/fail-closed
  tests, glint and LOD tests.
- Audit closure run **49049290036**: audit-closure success. Its static
  inventory, pinned Frame types, WGSL entry points/bindings, shader interface,
  Frame metadata and patcher idempotence steps passed. Its separate
  `armv7-api22` job was **skipped**.

The source branch at the time of this check contains the §68 finite-value
gap; neither green run executes the §69 finite-span algorithm or its paired
fixtures. These results must not be reported as proof that the Frame
validator rejects NaN/±Inf in every float-bearing field.

### 69.7 Audit closure decision

The byte-offset investigation is now complete and the exact finite-span
replacement map is specified. The following are still open implementation
gates, not missing audit prose:

- paired Rust/C++ finite-span scanners and typed error propagation are now implemented; final nested-composite fixtures and native test execution remain to be verified;
- matching `NonFinite` errors and unaligned-safe scanners;
- Rust/native shared malformed fixture matrix and pre-GL side-effect proof;
- actual ARMv7/API22 Rust encoder and full cdylib cross-compile;
- native Frame consumer and full vanilla pass graph;
- Game/Loading owner transfer, complete feature parity and real device
  acceptance.

Therefore the **source inventory and replacement specification are complete
for the inspected scope**, but the **GLES2 migration is not complete and is
not yet safe to switch on**. Do not remove the fail-closed Loading → Game
guard, publish a playable claim, or claim Philips/Mali-450 validation until
all gates above pass.


## 70. Finite validation implementation seam — exact current functions and error propagation

This section records the final source-level dependency discovered while
turning §69 into code. It prevents an incomplete implementation from adding
a top-level scanner while still losing the required error identity in nested
records.

### 70.1 Exact Rust generator locations

File: `patches/horizon-078/renderer-frame-v1-abi.py`.

- `rust_source(schema)` derives the 71 field type/stride/name arrays near
  the start of the generated module. The new `finite_validation.fields`
  table must be validated and emitted from this function; no handwritten
  second Rust table is acceptable.
- Generated `FrameError` is currently declared beside the ABI structs and
  ends at `InvalidCount`. Append `NonFinite`; never insert it between
  existing variants because the enum is `repr(u32)` and crosses FFI.
- Generated `finite_f32s` currently returns `InvalidCount` for NaN/Inf.
  Change that semantic result to `NonFinite`; the same applies to the
  explicit F64 checks in cloud and lightning composite validators.
- `validate_hud_arena`, `validate_clouds_arena`,
  `validate_lightning_arena`, `validate_border_arena`,
  `validate_post_arena` and `validate_screen_quads` are the nested
  validators. Their structural errors remain their existing typed errors;
  only a non-finite scalar returns `NonFinite`.
- `FrameArena::new` performs owned-payload validation before copying into
  aligned arena storage. Call the top-level finite scanner in its field loop
  after byte-length/stride validation and before calculating/allocating the
  final arena.
- Generated unsafe `validate_frame` performs descriptor pointer/count/
  extent validation. Call the same finite scanner only after the payload
  pointer and readable byte extent have passed all checks, and before
  returning `FrameError::Ok`.
- `encode_frame` must not sanitize invalid frame floats. The ABI rejects
  invalid source values so a caller cannot mistake substituted defaults for
  source state.

### 70.2 Exact C++ validator changes

File: `tools/gles2-hud-prototype/app/src/main/cpp/horizon_gles2_frame_v1.h`.

- `FrameError` currently ends at `InvalidCount`; append `NonFinite` at
  the same ordinal as the Rust enum.
- `finite_f32_range` already uses `memcpy`, which is safe for unaligned
  float reads on the supported little-endian Android ABI. Add a matching
  `finite_f64_range`; do not reinterpret payload pointers as scalar
  pointers.
- Add the schema-generated flattened finite-span descriptors keyed by
  field ID. A field's repeated element count and stride come from the
  validated descriptor, never from untrusted offsets in the payload.
- Current `validate_composite_payload` returns `bool`. This is
  insufficient because it collapses malformed structure and non-finite
  values into the same `InvalidCount` error at `validate_frame`.
  Change it to return `FrameError` (or a result carrying that enum);
  each nested validator must return its structural error unchanged and
  return `NonFinite` for a failed finite scalar check.
- `validate_screen_quads` likewise needs typed error propagation so a
  non-finite vertex is not reported as a generic count error.
- In `validate_frame`, preserve the existing validation order:
  descriptor and payload pointer checks; checked count × stride; payload
  byte bounds; composite/screen semantic validation or top-level finite
  spans; aggregate frame byte cap; success. No GL call is made by this
  function.

### 70.3 Bridge and pre-GL proof

Files:
- `tools/gles2-hud-prototype/app/src/main/cpp/horizon_gles2_bridge.cpp`
- generated Android Rust module installed by
  `patches/horizon-078/gles2-native-build.py`.

The exported `pavo_gles2_validate_frame_v1` already returns the numeric
`FrameError` and writes the offending field ID. Preserve that ABI and
verify the new enum ordinal in both languages with compile-time assertions.
The Runtime currently encodes the Frame and invokes this bridge before
`begin_frame`; the live source checker must prove the order remains
encode → native validate → clear. A malformed-packet test must additionally
prove no upload, draw, resource mutation or present call is reachable after
a failed validation.

### 70.4 Required test source locations

- Rust unit tests are generated in the `#[cfg(test)] mod tests` inside
  `renderer-frame-v1-abi.py`; add direct `FrameArena::new` fixtures and
  scanner tests there.
- C++ native tests belong beside the existing ABI/descriptor tests in
  `tools/gles2-hud-prototype/app/src/main/cpp`; compile them in the
  native renderer workflow, not only in an Android APK.
- Extend `tools/check_android5_frame_v1_abi_patch.py` to verify schema
  coverage, generator output, exact Rust/C++ error ordinal, unaligned-safe
  F32/F64 decoding, all field 1–71 encoder coverage and the negative
  offset/stride fixture.
- The native build workflow must compile the C++ validator and execute its
  malformed corpus. The audit-closure workflow remains static-only and
  cannot substitute for that test.
- The explicit Android API-22 validation workflow must run with
  `run_validation=true` and `build_diagnostic_apk=false` to prove the
  Rust encoder, bridge and Horizon cdylib compile for ARMv7 without
  producing an APK.

### 70.5 Important correction to the completion boundary

The schema metadata commit alone does not implement the finite scanner.
Likewise, changing only Rust does not secure direct C++ FFI callers, and
changing only C++ does not secure `FrameArena::new`. All three layers
(schema generator, Rust owned/borrowed validation, native C++ validation)
and the paired fixture corpus must land and pass together before the Frame
ABI can be frozen. The native Frame consumer, full pass graph, Game owner
transfer and device acceptance remain separate blockers after that.


## 71. Latest schema metadata and CI recheck (2026-12-13)

### 71.1 Schema metadata commit

The finite-span map from §69.2 is now stored in the canonical schema file:

- File: `patches/horizon-078/android5-frame-v1-wire-schema.json`
- Commit: `768e4f3cbde1f19894fc9fe80d1ff30c989c84f8`
- Added `finite_validation.fields` keyed by field ID, with element stride,
  repeat mode and explicit F32/F64 byte ranges.
- This is metadata only. The Rust generator and C++ validator do not yet
  consume the table; no new finite-scan behavior is claimed.

### 71.2 CI evidence for the schema commit

- Native renderer run #657, ID `49049965064`: **success**. The schema metadata
  check, native ARMv7 configuration/compile, embedded GLSL ES 1.00 compile,
  native ABI/overlay/texture checks, HUD allocation limits, terrain shader
  contract, Frame descriptor/fail-closed tests, glint and LOD tests all passed.
  This validates the native diagnostic library and existing checks only; it
  does not run the new finite-span scanner because that scanner is not yet
  implemented.
- Android 5 API-22 diagnostic run #1359, ID `49049965168`: audit-closure
  succeeded, including the static inventory, exact pinned Frame types,
  WGSL inventory, shader interfaces, Frame ABI metadata and patcher
  idempotence. Its separate `armv7-api22` job was skipped. This is not an
  ARMv7 Rust/cdylib cross-compile.

### 71.3 Current branch and honest closure boundary

The schema change, Rust/C++ scanners, typed `NonFinite` propagation and initial malformed-packet fixtures are committed on `port/android-5-low-end`. The remaining proof is to run the generated Rust host test suite, the expanded native C++ test suite, the schema-parity checker and the explicit ARMv7/API22 cross-compile. The finite validation is implemented in source but is not yet verified by CI.

The broader migration remains blocked independently by the native Frame
consumer, complete render-pass graph, terrain visibility/streaming parity,
all entity/material groups, complete HUD/resource-pack lifecycle, and one
event-thread EGL owner spanning Launcher → Loading → Game. The audit does
not authorize removing the fail-closed guard or claiming a playable
Android 5.1 build.


## 72. Finite-span schema integrity checker added (2026-12-13)

A machine-checkable schema gate was added to
`tools/check_android5_frame_v1_abi_patch.py` in commit
`f646c8aecc477d8f59880212dae964988f191852`.

It now reads the canonical JSON schema and checks:

- every expected top-level float-bearing field is represented exactly once;
- nested composite fields and the separately validated screen-quad field
  are not accidentally duplicated in the flat span table;
- every field ID exists in the 71-field schema;
- every span's stride matches the field's wire type;
- optional, scalar and repeated-array modes match the field's schema;
- scalar kind, positive width, alignment-to-scalar-width and byte bounds
  are valid.

A direct validation of the committed JSON metadata found 47 finite-span
field entries, no missing or extra IDs, and no out-of-bounds spans. This
checks the metadata only. It does not prove the Python checker itself has
passed CI, because no workflow run was returned for the checker-only
commit, and it does not prove that either runtime validator consumes the
table.

### Remaining finite-validation work after this checker

1. Make `renderer-frame-v1-abi.py` validate and emit the schema spans.
2. Add the Rust scanner to both `FrameArena::new` and borrowed
   `validate_frame`, with the same typed `NonFinite` result.
3. Add C++ span descriptors and an unaligned-safe F32/F64 scanner.
4. Refactor nested C++ validators to preserve typed errors rather than
   collapsing non-finite input into `InvalidCount`.
5. Add shared malformed-packet fixtures and run native tests plus the
   explicit ARMv7/API22 cross-compile.


## 73. Frame v1 finite-span scanner implementation and paired fixtures (2026-12-13)

This section supersedes the earlier statements in §§69–72 that the scanners
were still only specified. The implementation now exists in the branch;
the tests must still complete successfully before the ABI is considered
verified.

### 73.1 Committed implementation

- Schema source of truth:
  `patches/horizon-078/android5-frame-v1-wire-schema.json` now contains
  `finite_validation.fields` for 47 top-level float-bearing fields.
- Rust generator:
  `patches/horizon-078/renderer-frame-v1-abi.py` emits the finite-span
  table from the schema and scans each declared scalar using
  `from_le_bytes`/bit conversion. The scan is connected to both
  `FrameArena::new` and borrowed `validate_frame`.
- C++ validator:
  `tools/gles2-hud-prototype/app/src/main/cpp/horizon_gles2_frame_v1.h`
  contains the corresponding flattened span table, uses `memcpy` for
  unaligned F32/F64 decoding, scans repeated records and returns
  `FrameError::NonFinite`.
- Both Rust and C++ append `NonFinite` as ordinal 16 and assert the ABI
  value at compile time.
- Composite and screen validation now distinguish non-finite values from
  malformed structure. The C++ preflight checks nested HUD, clouds,
  lightning, border, post and screen float regions before the existing
  structural validators collapse malformed payloads to their structural
  error.
- The post-effect finite range was narrowed to bytes 28..48 so the integer
  `use_rgss` flag at 48..52 is not interpreted as an F32.
- Rust fixtures exercise every scalar in every top-level span with NaN,
  positive infinity and negative infinity; repeated elements, empty
  optionals, mixed integer fields, owned FrameArena and borrowed FFI
  validation are also covered.
- Native C++ fixtures cover F32/F64, repeated records, mixed EntityVertex,
  WeatherVertex and PackInputs integer ranges, plus nested HUD/cloud/
  lightning/border/post and screen data.

### 73.2 Schema and source parity checker

`tools/check_android5_frame_v1_abi_patch.py` now checks:
- exact top-level float-field coverage (47 fields);
- field IDs, stride, repeat mode and in-bounds spans;
- C++ table parity against the JSON schema;
- generated Rust scanner and negative-fixture test presence;
- C++ F32/F64 scanners, composite/screen finite checks and error ordinal.

The JSON table was independently inspected: 47 entries, no missing or
unexpected IDs, and no out-of-bounds ranges.

### 73.3 Validation status — do not overstate

Native renderer run #677, ID `49050404301`, was triggered by the first
paired native fixture commit. At the latest poll it was still installing
the Android NDK; its C++ compile/test result is therefore pending. That run
does not include the subsequent clouds/lightning F64 fixture additions and
the final explicit PackInputs fixture initializer correction.

Android 5 API-22 diagnostic run #1380, ID `49050545286`, completed with
**audit-closure success**. Its `tools/test_android5_frame_v1_abi_patcher.py`
step compiled the generated Rust Frame v1 module and executed the generated
Rust unit tests successfully; that test invokes the schema coverage and
Rust/C++ span-table parity checker before compiling. The separate
`armv7-api22` job was skipped. Therefore host Rust compilation and tests are
verified, but the Android ARMv7 Rust/cdylib cross-compile is not.

Native renderer run #677, ID `49050404301`, compiled the C++ renderer but
failed in the native ABI test at the malformed HUD fixture: its old offset
80 had become valid after the test arena was expanded to 124 bytes. The
fixture was corrected to offset 120 in commit `7e3eadf0d55b1a6f7782cfb638c5cdf27dcfaa96`.
The later native run #681 was cancelled before executing tests. A fresh
native run on the corrected latest C++ fixtures is still required. The
schema-parity checker itself passed as part of run #1380, including the
47-field map and 58 exact C++ span descriptors.

### 73.4 Remaining acceptance work for this correction

1. The generated Rust module and finite-span Rust unit tests passed in run
   #1380; preserve that result while any later code changes are made.
2. Rerun the native workflow on the corrected C++ test file, including the
   latest cloud/lightning F64 and PackInputs integer-region cases.
3. Rerun the audit-closure workflow after the final checker/schema update so
   the error-code metadata assertion is covered too.
4. Run the explicit ARMv7/API22 Rust encoder + Horizon cdylib cross-compile
   with diagnostic APK creation disabled.

Even when these five checks pass, this only closes the Frame finite-value
validator. The native Frame consumer, full render-pass graph, complete
vanilla feature parity, Game/Loading single-owner handoff and device
acceptance remain separate migration blockers.


### 73.5 Boundary and final fixture expansion

The generated Rust tests now check maximum finite F32 and F64 values in every
declared span, in addition to NaN and both infinities. The native C++ fixture
also accepts maximum finite F32/F64 values and isolates the F64 camera record
from the shared yaw fixture so one field cannot mask another field's result.

The native fixture additionally covers:
- repeated three-element F64 outline arrays with a non-finite value in the
  middle record;
- integer bit patterns that would resemble NaN/Inf if incorrectly scanned
  in EntityVertex, WeatherVertex and PackInputs;
- optional CloudsInput and nested LightningBolt F64 coordinates;
- nested HUD, screen, border and post-effect non-finite values.

The schema now records `error_code=NonFinite`, `error_ordinal=16`,
little-endian IEEE-754 encoding, 47 finite-bearing field entries and 58
individual spans. The schema checker validates those counts and the
C++ table's exact row-for-row parity.

The latest code changes after run #1380 add the max-finite fixtures and
stronger checker assertions. They still require a final workflow run on the
same final branch head; do not carry forward the earlier Rust host-test
success as proof for these later test-only changes.


### 73.6 Nested Rust fixtures added after run #1380

Added a generated Rust test covering typed `NonFinite` propagation from
HUD, clouds, lightning F64 bolt coordinates, world border, post effects and
screen quads. This complements the per-span top-level tests and C++ nested
fixtures. The test is required by the ABI checker and must pass in the next
host test run; run #1380 predates this addition and cannot be used as its
evidence.


## 74. Two-pass FFI validation ordering — aggregate cap before payload reads

The native finite-span tests exposed a real validation-ordering defect.
The validator previously scanned each payload immediately after validating
that field, before it had examined later descriptors and calculated the
complete Frame byte total. A later field could therefore make the aggregate
Frame exceed its 16 MiB cap only after an earlier declared payload had
already been dereferenced.

The C++ fixture intentionally uses a small backing buffer with large
declared extents to prove the aggregate-cap rejection occurs before payload
reads. The first finite-scanner integration failed this test with a
segmentation fault. This was not a renderer issue; it was an ABI validator
ordering bug.

### Correction

Both borrowed validators now use two passes:

1. **Descriptor-only pass:** validate frame header, all 71 IDs/tags/strides,
   counts, pointer presence/alignment, per-field byte extents, composite
   extent rules and the aggregate 16 MiB cap. No payload bytes are read.
2. **Semantic pass:** only after every descriptor passes, scan top-level
   finite spans and nested composite/screen payloads for structure and
   non-finite values.

Files:
- `patches/horizon-078/renderer-frame-v1-abi.py` — generated Rust
  `validate_frame` now performs descriptor/aggregate validation before
  constructing any payload slices.
- `tools/gles2-hud-prototype/app/src/main/cpp/horizon_gles2_frame_v1.h`
  — native `validate_frame` performs the same two-pass sequence.
- `tools/check_android5_frame_v1_abi_patch.py` — checks that aggregate
  extent validation textually precedes the semantic payload-read pass.
- `tools/gles2-hud-prototype/app/src/test/cpp/horizon_gles2_frame_v1_test.cpp`
  — retains the large declared-payload aggregate-cap regression case.

The FFI contract still requires the caller to keep each declared payload
range readable for the synchronous call; a raw pointer cannot prove its
allocation size. The two-pass order ensures the validator rejects invalid
aggregate extents before dereferencing any of those pointers.

The previous native run #701 compiled the native library and shaders but
failed the C++ fixture with a segmentation fault in the large aggregate
payload test. The two-pass fix is now in source; the next native workflow
must pass the full descriptor/finite/composite fixture before this ordering
correction is considered verified.


## 75. Final finite-validator verification and audit handoff status (2026-12-13)

### 75.1 Final CI results on the finite-span/two-pass correction

The latest code/schema head used for verification is
`91c48ac412853e2b2f6df5b3122f837079517ac7`.

- Native renderer run #708, ID `49051301434`: **success**. It passed
  schema/ABI metadata verification, Android NDK ARMv7 native configuration,
  native GLES2 C++ compilation, GLSL ES 1.00 compilation, renderer ABI and
  texture checks, HUD allocation limits, terrain shader contract, the
  complete Frame v1 native ABI/finite-span/fail-closed test executable,
  armor-glint tests and LOD fade tests. This includes the two-pass
  aggregate-before-payload-read correction.
- Android 5 diagnostic/audit run #1400, ID `49051301444`: audit-closure
  **success**. It passed static inventory integrity, exact pinned upstream
  Frame field/type verification, all 24 runtime WGSL entry points/bindings,
  core shader interfaces, native Frame ABI metadata, and the Rust Frame v1
  patcher host compile/unit tests, including the finite-span tests and
  schema/C++ table parity checker.
- The separate `armv7-api22` job in #1400 was **skipped**. The Rust encoder
  and full Horizon cdylib therefore still lack target ARMv7/API22
  cross-compile evidence. The native C++ GLES2 library did compile for
  ARMv7 in #708.

### 75.2 Audit deliverables closed

For the inspected pinned source revision, the audit now provides the
handoff specification required to implement the port as one coordinated
migration rather than piecemeal renderer-call substitutions:

- pinned upstream revision and exact Game/Launcher/renderer source ownership;
- 71-field Frame v1 schema, field IDs/types/strides, composite layouts,
  finite spans, Rust/C++ ABI/error parity and validation order;
- all 24 runtime WGSL entry points and bindings, core shader interfaces,
  terrain/HUD/entity shader contracts, texture and render-target policy;
- Game/Loading/Launcher call-site map and backend ownership/handoff contract;
- EGL thread ownership, surface/context generations, suspend/resume and
  context-loss recovery requirements;
- terrain streaming, LOD scheduling, mesh ownership/retry and visibility
  contracts;
- atlas, fonts, HUD, entities/material groups, world passes, weather,
  fluids, hand, screen effects and resource-pack lifecycle replacement units;
- memory/allocation limits, capability negotiation and explicit
  fail-closed behavior for unsupported stages;
- ordered implementation units, dependency relationships, source patcher
  locations, negative/positive fixture requirements and acceptance gates.

The detailed one-pass contract is in §39 and the source-level replacement
maps and later corrections throughout this document. No architecture choice
for the inspected scope is intentionally deferred to the integration step.

### 75.3 What this closure does not claim

**The audit specification is closed; the GLES2 gameplay migration is not.**
The following are implementation/acceptance work, not missing source
inventory:

1. implement the native Frame consumer and complete pass graph;
2. finish all vanilla world/entity/material/HUD/resource passes and connect
   them to the live Game frame and streaming lifecycle;
3. transfer one EGL Runtime from Loading to Game and remove the fail-closed
   guard only after the complete feature matrix passes;
4. run the manual ARMv7/API22 Rust encoder + Horizon cdylib cross-compile;
5. validate gameplay on a Philips QM152E or representative Mali-450/API22
   device with measured memory and rendering evidence.

No playable APK was built or claimed. No device result is inferred from CI.
The audit can now serve as the single implementation handoff, but the
existing Loading → Game fail-closed guard must remain until all five
implementation/acceptance gates pass.


## 76. Final audit reconciliation and latest branch verification (2026-12-13)

This section supersedes stale “audit not finished” language in earlier
drafts, including the former wording in §§27–28. Those passages conflated
source-specification closure with gameplay migration readiness.

The final source/schema/checker revision verified here is
`c0b23a2542b673c1ec898ff0aafeabc8abe139c0`. The subsequent audit-document
reconciliation is documentation-only and does not alter the tested renderer,
ABI generator or native validator.

- Native GLES2 renderer run #719, ID `49054171947`: **success**. It
  configured and compiled the Android ARMv7 native renderer, compiled the
  embedded GLSL ES 1.00 shaders, and passed the Frame v1 ABI/finite-span/
  fail-closed test executable, texture and overlay lifecycle checks, HUD
  allocation limits, terrain shader contract, armor-glint tests and LOD
  timing tests.
- Android 5 audit workflow run #1411, ID `49054171988`: **audit-closure
  success**. It passed the static inventory checker, exact pinned Frame
  field/type verification, all 24 WGSL runtime modules/entry points/bindings,
  core WGSL interface checks, Frame ABI metadata validation and the Rust
  Frame v1 patcher idempotence/conflict test.
- The `armv7-api22` job in #1411 was **skipped**. Earlier run #1400
  (#49051301444) did execute the Rust Frame v1 host compile/unit tests,
  including finite-span and Rust/C++ schema parity checks; it also skipped
  the target ARMv7/API-22 cdylib job. Do not represent host tests as target
  cross-compilation evidence.
- The native ARMv7 C++ renderer compile in #719 is verified, but it does not
  compile the Rust Horizon cdylib or prove the app's live renderer selection.

No APK was generated and no device test was performed. The source audit is
closed for the pinned source scope; implementation and target acceptance
remain open exactly as listed in §28.


## 77. Reconciliation against actual branch head — 2026-12-13

This section supersedes the branch-head identifiers in the earlier audit
sections where they differ from the live branch. The current branch
`port/android-5-low-end` resolves to
`434ee16abe4714538d40cdba6a1af2370415a54e`. The audit file fetched at this
head still contains an older embedded head reference (`90ff7ad...`); that
reference is historical and must not be used as the current revision.

### 77.1 Direct source inspection at the current head

The following exact files were fetched from the current branch:

- `patches/horizon-078/gles2-native-build.py` (114,647 bytes).
- `patches/horizon-078/renderer-frame-v1-abi.py` (77,417 bytes).
- `tools/gles2-hud-prototype/app/src/main/cpp/horizon_gles2_bridge.cpp`
  (11,484 bytes).
- `tools/gles2-hud-prototype/app/src/main/cpp/horizon_gles2_frame_v1.h`
  (Frame v1 validation and typed descriptor definitions).

The native bridge contains validation and separate terrain, entity and HUD
draw entry points. It does not contain a
`pavo_gles2_submit_frame_v1` complete-frame consumer. The Rust generator
contains a partial ordered terrain/entity/HUD transaction and explicitly
labels it as not a complete Horizon Frame renderer. These facts are confirmed
by the current source, not inferred from the audit text.

### 77.2 Audit completeness versus implementation-code completeness

The audit specification is extensive and closes the source inventory,
field/ABI contracts, pass ordering, ownership rules, memory policy, and
implementation dependency order for the pinned upstream revision. However,
it does **not** yet contain every final source replacement needed to perform
the entire migration by applying code verbatim. In particular, the
specification must not be mistaken for completed implementation files.

The following implementation code is still absent or partial and must be
written and tested before the audit can be labelled a fully executable,
one-pass replacement package:

1. **Native Frame consumer:** a C++ decoder for all Frame v1 top-level and
   nested records, a single synchronous
   `pavo_gles2_submit_frame_v1` transaction, retained-resource ownership,
   and typed failure propagation. The current bridge only validates the
   descriptor and exposes separate drawing operations.
2. **Complete pass implementations:** concrete GLES2 shaders, geometry
   builders, state setup/restoration, resource bindings and draw functions
   for every mandatory vanilla pass in §§20–23 and §36. The current partial
   transaction must not be relabelled as complete.
3. **World/dimension passes:** Overworld/Nether/End sky and celestial
   geometry, environment fog, clouds, weather, lightning, fluids/water,
   underwater effects, border, particles and portal/screen effects.
4. **Entity/material completion:** all ten upstream material/render groups,
   pack spans, block entities, overlay variants, HDR/emissive handling and
   OIT policy, with unsupported features rejected before any surface clear.
5. **Visibility and terrain metadata:** live cave-visibility graph and
   per-section fade integration, plus complete SectionMesh metadata
   preservation through upload, replacement, eviction and context recovery.
6. **HUD and assets:** live Game HUD/text/chat/inventory/menu integration,
   font/glyph patching, sprite animation, atlas updates and transactional
   local/server resource-pack install/reload/replay.
7. **Single-owner application integration:** actual Launcher → Loading →
   Game Runtime transfer, all Game renderer consumers migrated behind the
   backend contract, and no WGPU construction or fallback on the Android
   GLES2 execution path.
8. **Target proof:** Rust Horizon cdylib cross-compile for
   `armeabi-v7a` / API 22, full native link and clean-checkout patcher
   application/idempotence tests. Device acceptance remains a separate
   hardware requirement.

### 77.3 Required label for the current audit

Until every item in §77.2 has exact replacement source, deterministic
patchers, positive and negative fixtures, and successful clean-checkout CI,
the correct status is:

- source inventory and architecture/ABI specification: **closed**;
- Frame v1 encoding and validation foundation: **implemented, with the
  verification boundary stated in §§75–76**;
- native GLES2 diagnostic renderer: **implemented and native-CI verified
  for the covered subset**;
- complete source replacement package: **not yet complete**;
- complete GLES2 gameplay migration: **not implemented/accepted**.

Do not remove the fail-closed Loading → Game guard, build a playable APK,
or claim Android 5.1 gameplay readiness while any §77.2 item remains open.


## 78. Live verification after audit reconciliation (2026-12-13)

This section records the branch and CI state after §77 was committed. It
supersedes the branch-head value stated in §77, which described its parent
revision rather than the new live head.

### 78.1 Repository and upstream identity

- Repository: `ale5is/pvz-port-c-unity`.
- Branch: `port/android-5-low-end`.
- Verified branch head: `eca9bcd94d46cb1c08c8bafb103cae4803fa1b9e`.
- `upstream/horizon-078` is an ordinary tracked working snapshot with port overlays, not a gitlink.
- `.gitmodules` contains only `sources/jade-horizon`; it has no Horizon entry.
- The diagnostic workflow clones `horizon-rust/horizon` and checks out
  `68a2c4dd1b9a9e511ad3758a79ab772b6f9e5b29` directly. The earlier vendor
  import records `horizon-rust/horizon` as its source URL; the historical
  audit records both URLs resolving to the same commit object. Keep the pinned
  commit SHA and the separately recorded vendor-tree hash authoritative.

### 78.2 CI executed for the verified head

Both workflows below were fetched by exact head SHA
`eca9bcd94d46cb1c08c8bafb103cae4803fa1b9e`, event `push`, and their job
steps were inspected:

- Native GLES2 renderer workflow **#721**, run ID
  `49057669335`: **success**. The ARMv7/API-22 NDK configuration and native
  C++ compile passed; embedded GLSL ES 1.00 compilation, ABI metadata,
  renderer/texture checks, HUD allocation checks, terrain shader contract,
  Frame v1 native validation tests, armor-glint tests and LOD fade tests
  passed.
- Android 5 diagnostic workflow **#1413**, run ID
  `49057669401`: **audit-closure success**. Static audit inventory,
  pinned upstream Frame field/type verification, all 24 runtime WGSL
  entry points/bindings, core WGSL interfaces, Frame v1 ABI metadata and
  Rust Frame v1 patcher idempotence/conflict tests passed.
- The separate `armv7-api22` job in #1413 was **skipped**. No target
  `armeabi-v7a` / API-22 Rust Horizon cdylib compile or full application
  link is established by these runs.

### 78.3 Current implementation boundary

The latest CI confirms the covered native renderer and audit tooling remain
green after §77. It does not change the source-coverage facts in §77.2:
there is still no complete native Frame consumer,
`pavo_gles2_submit_frame_v1`, complete vanilla pass graph, or live
Launcher → Loading → Game GLES2 owner transfer. The existing native bridge
continues to expose validation and separate terrain/entity/HUD operations.

Accordingly, the current verified status remains:

- audit/source inventory and ABI specification: **historically marked closed
  at that time; this status is superseded by §87 and is not a current closure
  declaration**;
- covered native GLES2 C++ renderer and shaders: **compiled and checked by
  run #721**;
- static audit and Frame v1 patcher checks: **passed by run #1413**;
- Rust ARMv7/API-22 cdylib and full app link: **not verified**;
- complete playable GLES2 migration and device acceptance:
  **not implemented/accepted**.

No APK build or Philips QM152E device test is claimed by this update.


## 79. Physical upstream vendoring and current replacement-package boundary — 2026-12-13

### 79.1 Vendored source is now present in the branch

The complete pinned Horizon source tree was copied into this repository by
GitHub Actions run **49059168298**, which completed with conclusion
`success`. The resulting commit is
`c1f5f8d909b61ee69e70dcb0e2e10361d1d82087`.

The committed Git tree was queried recursively at that exact commit and
returned:

| Check | Verified result |
|---|---:|
| Entries under `upstream/horizon-078/` | 5,301 |
| Ordinary file blobs | 4,529 |
| Directories | 772 |
| Git submodule entries below that path | 0 |
| `Cargo.toml` | Present |
| `tools/android_build.py` | Present |
| Upstream `LICENSE` | Present |

The path is therefore ordinary tracked source, not a gitlink. The vendored
revision is pinned to
`68a2c4dd1b9a9e511ad3758a79ab772b6f9e5b29`; do not update it implicitly
while preparing the GLES2 migration. The exact source URL used by the
vendoring workflow is `https://github.com/horizon-rust/horizon.git`.
Earlier references to `horizon-rust/horizon` resolve the same pinned
commit object, but the vendoring workflow's repository URL is the provenance
to record for this copy.

### 79.2 The last native-check run is not a code result

Native renderer workflow run **49059168153** failed in its environment
installation step before any renderer validation or compilation step ran.
The log reports:

`Error on ZipFile unknown archive`

while `sdkmanager` was downloading/unpacking Android NDK
`28.2.13676358`. All later validation and compile steps were skipped.
The run checked out parent commit
`5ebf065bc04bb1e401d60e27970a8aba1ea79934`, not the subsequent vendoring
commit. It must not be cited as either a renderer source failure or a
successful validation of the current vendored tree.

### 79.3 Executable patcher inventory versus complete replacement code

The diagnostic workflow contains the ordered patcher sequence for the
current source transformation. The implementation scripts are individually
stored under `patches/horizon-078/`; the workflow is the executable order
and the paired checks are under `tools/`. The principal stages include:

1. API-22 platform/dependency adaptation and native EGL/GLES2 linking:
   `android5_patch.py`, `platform-dependency-split.py`,
   `gles2-egl-diagnostics.py`, `gles2-native-build.py`,
   `gles2-probe-bootstrap.py`.
2. CPU HUD/terrain adapters and neutral renderer types:
   `gles2-hud-adapter.py`, `gles2-terrain-adapter.py`,
   `renderer-hud-boundary.py`, `renderer-gles2-event-thread.py`,
   `renderer-frame-contract.py`, `renderer-frame-inputs.py`,
   `renderer-types-crate.py`.
3. Frame/lifecycle/streaming backend contracts:
   `renderer-backend-api.py`, `renderer-terrain-api.py`,
   `renderer-unified-backend.py`, `renderer-frame-family-neutral.py`,
   `renderer-frame-v1-abi.py`, `renderer-game-dispatch.py`,
   `renderer-game-lifecycle.py`, `renderer-debug-timing.py`,
   `renderer-query-api.py`, `renderer-metrics-api.py`,
   `renderer-capabilities-api.py`, `renderer-feature-api.py`,
   `renderer-visible-block-entities.py`, `renderer-lod-api.py`,
   `renderer-unified-lod-backend.py`,
   `gles2-native-stream-adapter.py`,
   `gles2-native-lod-queue.py`, `renderer-native-game-backend.py`,
   `renderer-frustum-api.py`, `renderer-frustum-followup.py`,
   `renderer-opaque-context.py`, `renderer-game-object.py`.
4. Launcher/loading integration:
   `launcher-gles2-ui.py` and `renderer-loading-gles2.py`.
5. Validation:
   the `check_android5_*.py` and `check_gles2_*.py` scripts named in
   `.github/workflows/pavohorizon-078-android22-diagnostic.yml`.

This list identifies the actual checked-in transformation code; it does not
convert a source checker or interface declaration into a completed renderer.
The workflow's live-frame gate intentionally rejects the current incomplete
Game path.

### 79.4 Code that still has to exist before the audit can be called complete

The following eight replacement groups remain implementation blockers. They
are not satisfied by the vendored upstream tree, the interface patchers, the
Frame v1 schema, or a successful source-inventory check:

1. **Frame submission:** implement the native complete-frame consumer,
   including `pavo_gles2_submit_frame_v1`, complete typed decoding of the
   71-field Frame contract and all nested records, retained-resource policy,
   and one synchronous transaction with typed errors.
2. **Pass graph:** implement every mandatory first-playable vanilla pass
   with concrete GLES2 shaders, geometry, state setup/restoration and resource
   bindings. A list of passes or an interface is not their implementation.
3. **World and dimensions:** implement Overworld/Nether/End sky and
   celestial rendering, fog, clouds, weather, lightning, fluids, underwater
   effects, particles, border and portal/screen effects.
4. **Entity/material pipeline:** implement all ten upstream material/render
   groups, entity spans, block entities, overlays, emissive/HDR behavior and
   the declared OIT policy; unsupported optional combinations must be
   rejected before any framebuffer clear.
5. **Visibility/terrain metadata:** connect the live cave-visibility graph
   and section fade metadata through upload, replacement, eviction and
   context recovery.
6. **HUD/assets:** connect live Game text, chat, inventory and menus; font
   and glyph patches; sprite animation; atlas updates; and transactional
   local/server resource-pack install, reload and replay.
7. **Single-owner app integration:** transfer the same EGL Runtime from
   Loading to Game on the Android event thread, migrate every Game renderer
   consumer and prove the Android path does not construct or fall back to
   WGPU.
8. **Target proof:** execute patchers on a clean checkout of this vendored
   revision, compile the complete Rust `armeabi-v7a` / API-22 cdylib and
   native link, and run positive/negative fixtures. Philips QM152E device
   acceptance remains a separate later step.

Until these groups have concrete source replacements, deterministic
patcher/fixture coverage and successful clean-checkout CI, the audit is
**not complete as a one-pass replacement package**. Keep the fail-closed
Loading → Game guard. Do not build or publish a playable APK during this
audit phase.


## 80. Final exhaustive reconciliation of the remaining replacement code (2026-12-13)

This section closes the **audit work** by recording the exact remaining code
seams, the upstream source responsibilities, the existing repository
components, the required replacement interfaces, and the acceptance tests.
It supersedes the older branch-head and CI status in §§77–79 where they
differ. It does not claim that missing renderer implementations have been
written.

### 80.1 Exact branch and fresh CI evidence

- Repository: `ale5is/pvz-port-c-unity`.
- Branch: `port/android-5-low-end`.
- Head: `527e343afd18b01da51a279488451b9292ba18c0`.
- Parent: `4f76f480a515c23a133d0f6f6bc0d59b97c8bc2d`.
- Upstream source remains the vendored Horizon 0.7.8 tree at
  `68a2c4dd1b9a9e511ad3758a79ab772b6f9e5b29`.

Fresh runs triggered by this head:

| Workflow | Run | Result | What the result proves |
|---|---:|---|---|
| PavoHorizon GLES2 native renderer checks | `49064851104` (#771) | **success** | Frame ABI metadata, Android NDK ARMv7 C++ renderer compile, embedded GLSL ES 1.00 compile, native renderer ABI/overlay/texture lifecycle checks, HUD 32-bit allocation checks, terrain shader contract, Frame v1 native validation fixtures, glint phase and LOD fade tests. |
| PavoHorizon Android 5 API-22 diagnostic | `49064851076` (#1447) | **audit-closure success** | Static audit inventory, exact pinned Frame field/type verification, all 24 runtime WGSL entry points/bindings, core WGSL interfaces, Frame v1 ABI metadata and Rust patcher idempotence/conflict tests. |
| Separate `armv7-api22` job in #1447 | same run | **skipped** | No Rust Horizon cdylib/API-22 target link was performed. |

The native run #771 followed the previous failed checker run. The prior
failure expected `finite_values(fog_range, 2)`; the source now validates
four fog values and the checker was corrected to `finite_values(fog_range,
4)`. The rerun passed the complete listed native job. This is native C++
ARMv7 compilation and native/shader validation, not a Rust cdylib build or
gameplay proof.

### 80.2 Frame v1 consumer — exact missing source and interface

**Pinned source inputs**

- `upstream/horizon-078/crates/horizon-client-render/src/gfx.rs`:
  `Frame<'a>` at line 451; it contains the 71 fields enumerated in §30
  and the typed wire schema.
- `upstream/horizon-078/crates/horizon-client/src/game.rs`:
  `Game::render` and the frame construction path in the main Game impl.
- `patches/horizon-078/renderer-frame-v1-abi.py`: generated Rust encoder.
- `patches/horizon-078/gles2-native-build.py`: Runtime currently encodes
  the live Frame and invokes native validation before clearing.
- `tools/gles2-hud-prototype/app/src/main/cpp/horizon_gles2_frame_v1.h`:
  `FrameViewV1::bind`, `read_scalar_typed`, `read_array_bytes`,
  `read_array_element_typed`, `read_composite`,
  `read_composite_header`, `read_nested_span` and
  `read_nested_element`.

ABI-v1 `frame_flags` is currently reserved and must be zero. Both the C++
validator and generated Rust validator reject any nonzero value with the
appended `InvalidFrameFlags` error (ordinal 17), preserving the existing
error ordinals 0–16. `FrameViewV1::bind` also clears its previous borrowed
descriptor after a failed rebind; regression tests cover both behaviors.
Both validators also check the descriptor pointer's native alignment before reading it,
then check the field-array pointer alignment before creating a slice or iterating;
misaligned inputs return `MisalignedDescriptor` (ordinal 18). Rust and C++ tests
exercise both malformed pointer cases before any payload access.

The C++ `FrameViewV1` byte/span accessors now clear every supplied output
(pointer, byte count, element count and stride) before attempting a read. A
failed read therefore cannot leave a stale pointer or stale count from a prior
successful call, including when one of the peer output arguments is null.
Regression coverage checks wrong field types, invalid nested ranges and
partially-null output argument lists.

The HUD adapter also carries `HudBatch::blur_at`, but the native HUD draw ABI
has no framebuffer-blur operation. Runtime now rejects a nonzero HUD blur
boundary before frame clear, rather than silently dropping the background blur.

The CPU HUD adapter now propagates whether `HudAtlas` contains a custom
resource-pack `core/text` shader. Since the native HUD program does not execute
that shader, Runtime rejects the frame before clear when it is present instead
of rendering resource-pack text with the vanilla fallback shader.

The Android 5 resource bootstrap now gives the shared HUD/entity/weather atlas
a 4096-pixel upper bound instead of the former fixed 2048-pixel ceiling. This
preserves the full-resolution GUI and its 2047×1024 dynamic text slot; it does
not claim every GLES2 device supports 4096. The native HUD upload still queries
the live `GL_MAX_TEXTURE_SIZE` and rejects an oversized atlas.
The 64 MiB CPU RGBA limit (4096×4096) is a provisional ceiling, not a measured
requirement of the full pinned 26.3 resource set. The launcher-only emulator
smoke log showed 4096×3072 (48 MiB), but that does not include the full game
resource tree. The opt-in APK-validation CI path is configured to prepare the exact pinned 26.3 resources and run the same
Android `HudAtlas::pack_with_limit` / `fit_mobile_atlas` / `mobile_layout` path,
recording pre-fit decoded bytes, post-fit bytes, final dimensions and allocated
CPU bytes before APK compilation. The GPU texture uses the same final dimensions;
Mali-450 GPU allocation still requires hardware measurement. Final dimensions and CPU bytes are logged
for device-side memory review.

Runtime also detects active shader packs through the pinned `PackInputs`
contract (`biome != 0` or `biome_known`), which is distinct from post-effect
requests and entity spans. Since this partial backend does not execute shader
pack terrain/entity stages or their uniforms, those frames now fail closed
before clear instead of silently falling back to vanilla GLES2 rendering.

The partial Game frame path also validates entity material metadata before
clearing: each entity/additive/see-through batch must contain complete quads,
all four vertices of each quad must carry one identical `layer`, and reserved
bits 25–31 must be zero. The converter repeats this validation defensively.
The `see_through` group (name tags drawn without depth) uses the native
entity draw's `GL_ALWAYS` depth mode with depth writes disabled, after the
completed world passes and before HUD. The pinned name-tag builder emits overlay
layer 2 for this pipeline; that is the only accepted see-through overlay, with
no HDR/OIT tier bits. Its quads still pass the same uniform layer/reserved-bit
checks. Before HUD GL initialization or the framebuffer
clear, Runtime computes the maximum six-vertex staging requirement for the
three entity batches with checked arithmetic and reserves the reusable CPU
buffer. Overflow, partial quads or allocation failure abort before clear.

- `tools/gles2-hud-prototype/app/src/main/cpp/horizon_gles2_bridge.h/.cpp`:
  exports `pavo_gles2_validate_frame_v1` and independent terrain/entity/HUD
  operations, but no full-frame submit export.

**Required replacement**

Add one synchronous native entry point, with the descriptor pointer borrowed
only for the duration of the call:

```cpp
int pavo_gles2_submit_frame_v1(
    PavoGles2Handle* handle,
    const pavo::gles2::abi_v1::PavoGles2FrameV1* frame,
    std::uint32_t expected_window_generation,
    std::uint32_t* error_field_id);
```

The implementation must:

1. reject a null handle/frame and validate the exact window generation;
2. bind `FrameViewV1` and preserve its typed `FrameError` and field ID;
3. decode every scalar, array and nested arena through the typed
   `FrameViewV1` methods (never reinterpret Rust payload memory as C++
   structs and never use unchecked offset arithmetic);
4. validate feature/capability support and all required resources before
   clearing the current framebuffer;
5. execute the complete pass graph in the source order specified in §§20,
   32, 34 and 36, restoring GL state between passes;
6. keep all GL calls on the EGL owner thread and all Rust pointers strictly
   borrowed for the call;
7. return an error before presentation if any required pass or upload fails;
8. present exactly once after all mandatory passes and HUD work succeed.

The matching Rust FFI wrapper belongs beside
`Backend::validate_frame_v1` in the generated native backend. Runtime's
public Game entry point must become one call to this transaction; separate
terrain/entity/HUD drawing calls remain internal pass helpers, not a second
Game-side render graph.

**Negative fixtures required**

- wrong ABI version, stale generation, field ID order/tag/stride mismatch;
- every top-level field with wrong scalar/array/composite type;
- every nested offset/count/stride/alignment overflow and invalid UTF-8 ref;
- non-finite F32/F64 values, including mixed records with integer fields;
- aggregate payload over 16 MiB rejected before any payload read;
- unsupported mandatory feature rejected before `begin_frame`;
- simulated pass failure proves no stale/incomplete back buffer is presented.

### 80.3 Complete pass graph — exact renderer replacement units

**Existing native files**

- `gles2_terrain_renderer.h/.cpp`: terrain section/LOD programs and
  entity-batch primitive.
- `gles2_hud_renderer.h/.cpp`: HUD vertex, run and patch renderer.
- `horizon_egl_owner.h/.cpp`: EGL context, surface, owner-thread and swap
  lifecycle.
- `horizon_gles2_bridge.cpp`: currently exposes the primitives listed in
  §80.2.

**Required new/expanded implementation files**

- `gles2_world_renderer.h/.cpp`: frame-scoped world pass owner, camera and
  projection conversion, sky/fog state, world background and dimension
  geometry.
- `gles2_entity_renderer.h/.cpp`: explicit entity material groups, per-pass
  vertex conversion and draw state.
- `gles2_effect_renderer.h/.cpp`: water, weather, lightning, particles,
  outlines, hand, screen overlays and post-effect capability handling.
- `gles2_resource_cache.h/.cpp`: generation-scoped textures, FBOs, retained
  CPU source assets, transactional reload and context-loss replay.
- `horizon_gles2_bridge.h/.cpp`: add the submit function and typed error
  mapping; keep existing ABI exports stable.
- `patches/horizon-078/gles2-native-build.py`: install every new source,
  header and Rust module into the pinned Android cdylib.
- `tools/gles2-hud-prototype/app/src/main/cpp/CMakeLists.txt` and the
  Android build script: include the same source list for standalone native
  validation so test and production source sets cannot diverge.

**Pass order and state ownership**

1. Validate frame descriptors, capabilities, resources, generation and
   framebuffer dimensions before clear.
2. Make the one EGL context current; set viewport and reset all pass state.
3. Update lightmap, sprite animation and dynamic atlas patches.
4. Clear color/depth according to dimension, sky visibility and fog.
5. Draw title panorama or dimension background; Overworld sky, End sky,
   stars/celestial and dark disc as applicable.
6. Draw opaque terrain and opaque entity groups.
7. Draw cutout terrain and cutout entity/material groups with GLES2 alpha
   test emulation.
8. Draw block entities and their animation/material state.
9. Draw translucent terrain, fluids/water, water mask, weather and particles
   in source-defined depth order.
10. Draw lightning, additive geometry, dynamic/colored light contribution,
    emissive layers and supported pack spans.
11. Draw outlines, debug geometry and world border; then draw the supported
    first-person hand/held-item subset with its hand projection/depth clear.
12. Draw screen effects, End portal/crumbling overlays and supported post
    effects; resolve menu blur only when a valid FBO path exists.
13. Draw live HUD, font/glyph patches, text, glint and GUI blend/scissor runs.
14. Swap once; propagate EGL errors and invalidate frame-ready state on error.

Every pass must set the state it consumes: program, framebuffer, viewport,
active texture, texture bindings, vertex attributes, blend equation/function,
depth test/function/write mask, culling/front-face, scissor and polygon offset.
The renderer must restore or re-establish state before the next pass. No pass
may depend on state left by the previous frame.

### 80.4 World, dimension and environment replacement ledger

| Frame fields | Required real draw/CPU operation | Native owner / source inputs | Fail-closed condition |
|---|---|---|---|
| 1–9 | Camera position, yaw/pitch, FOV, eye/rotation, first-person, bob and spin matrices | World renderer; pinned `camera.rs` and `gfx.rs` | Reject invalid matrix/projection or unsupported transform. |
| 10–12, 20–24, 28 | Sky state, shadow revision/cache, title, sky blocking, skybox, End sky/sprite, dark disc | World renderer; dimension and panorama assets | Reject title/sky features until their geometry and assets exist. |
| 13–18, 25–27 | Render/detail distance, depth far, underwater/water plane, environment/water/frame fog | World renderer and terrain shader | Reject invalid ranges; preserve both environmental and distance fog, plus water fog. |
| 19 | Cave culling | Game's live visibility graph + terrain backend | Reject enabled culling until graph data is supplied to the same frame. |
| 42–43 | Vanilla rain/snow geometry and weather clock | `Gles2WeatherRenderer`, shared HudAtlas and terrain lightmap | Consume fields 42/43 and field 44 before clear; each weather vertex receives the upstream max(block,dynamic) lightmap sample and GLSL interpolates its RGBA value. |
| 44–48, 53 | Dynamic/colored lights, emissive layers, clouds, lightning and stars | Effect/world renderer and retained CPU asset cache | Field 44 dynamic lights are consumed by terrain vertex uniforms, entity vertices and weather; field 45 colored lights are consumed by terrain/ordinary-entity/entity-shadow shaders; field 46 is bounded to 32 sorted base/overlay records and applied to solid/cutout terrain before fog, with live atlas validation and unchanged translucent terrain; fields 47/48/53 have dedicated cloud/lightning/star paths. |
| 52, 59–60 | Celestial vertices, game time and shader game time | World/effect renderer | Reject until the dimension/time transforms are implemented. |
| 61–62 | End portal sprite rectangles and crumbling/destroy-stage sprite | Effect renderer and atlas | Reject portal/breaking stages until both UV and shader paths are wired. |
| 64–70 | Darkness, night vision, flicker, boss darkening, menu blur/cache and chunk fade | Lightmap/effect/terrain | No fake blur; chunk fade must be attached to section residency. |

The lightmap CPU equation already exists in
`crates/horizon-client-render/src/gles2_lightmap.rs` and is derived from
`gfx.rs::Renderer::update_lightmap`; it must be invoked by the complete
Frame transaction using the exact frame values. The current Runtime helper
does this for the partial path only.

### 80.5 Entity and material replacement ledger

The upstream Frame stores camera-relative entity vertices, but the renderer
must preserve their per-vertex layer/material/overlay metadata. Do not treat
all entities as translucent geometry. The current GLES2 60-byte vertex ABI
and batch helper are only a primitive.

Required groups and behavior:

- opaque solid entity models with depth writes;
- cutout entity models with alpha discard semantics;
- translucent entities with correct blend/depth ordering;
- item and armour glint with their separate atlas textures and scroll phase;
- translucent items and translucent-layer particles;
- polygon-offset text and see-through text;
- entity shadows and water mask;
- glowing/team-colour silhouettes and post-hand outline;
- additive entities and lightning-related additive geometry;
- block entities, including model transform, texture, lighting and animation;
- shader-pack `EntitySpan` runs and `shadow_only` geometry, or an explicit
  capability error before clear;
- HDR tiers and emissive layers, or explicit capability errors; field 45
  colored lights now feed the bounded terrain/entity/entity-shadow path.
  Never infer emission from alpha;
- OIT only when the required GLES2 target/blend semantics are proven. Classic
  alpha blending must not be labelled OIT.

**Exact code destinations**

- Upstream source: `gfx.rs::Frame`, entity shader/material definitions and
  `draw_frame` pass ordering; `game.rs` model and block-entity frame
  extraction.
- Native implementation: `gles2_entity_renderer.h/.cpp` and the
  `FrameViewV1` decoders for fields 39–41 and 49–55.
- ABI extension: preserve the current 60-byte vertex layout unless a deliberate
  versioned schema change is made; add static size/offset assertions in Rust
  and C++ for every material field.
- Tests: one fixture per material group, exact order assertions, alpha/depth
  write assertions, no duplicate pack-span vertices, and malformed/unsupported
  tier rejection before clear.

### 80.6 Visibility, terrain metadata and LOD replacement ledger

**Pinned source owners**

- `upstream/horizon-078/crates/horizon-client/src/game.rs`: Game's section
  upload queue, visibility graph, culling update and world-layout changes.
- `upstream/horizon-078/crates/horizon-client-render/src/gfx.rs`:
  section residency, visible ranges, culling and chunk fade.
- `upstream/horizon-078/crates/horizon-client-render/src/streaming.rs`:
  mesh ownership, worker free/requeue, priority and nearest-first queue.
- Existing patchers: `renderer-terrain-api.py`, `renderer-lod-api.py`,
  `renderer-frustum-api.py`, `renderer-frustum-followup.py`,
  `renderer-native-game-backend.py`, `gles2-native-stream-adapter.py`
  and `gles2-native-lod-queue.py`.

**Metadata that must survive**

- section key and dimension/world layout (min Y and section count);
- solid, cutout and translucent vertex streams/ranges;
- visible face/side ranges and occlusion visibility;
- camera eye-in-section and frustum state;
- chunk fade start time, configured fade duration and per-section fade;
- complete-column residency and detail revision used by far LOD;
- cutout-column coverage, removed LOD keys and queued upload revision;
- CPU mesh ownership until upload success; rejected meshes returned for retry;
- bounded recovery copies for context loss, with replacement-aware accounting.

Do not convert a failed upload into a successful free. A pending eviction or
LOD clear must block conflicting new uploads until it succeeds. World/dimension
layout changes invalidate old LOD revisions before any new tile is accepted.
Cave culling must use the live visibility graph; a frustum-only approximation
is not equivalent.

### 80.7 HUD, text, atlas and resource-pack replacement ledger

**Pinned source owners**

- `upstream/horizon-078/crates/horizon-client-render/src/hud.rs`:
  `HudAtlas`, `HudBatch`, glyph patches, blend runs, clipping, GUI layout,
  sprite animations and inline profile resolution.
- `upstream/horizon-078/crates/horizon-client-render/src/sprites.rs`:
  `SpriteAnimation::blend`, `pixels`, frame interpolation and sprite data.
- `upstream/horizon-078/crates/horizon-client/src/game.rs`:
  live Game HUD extraction, chat, inventory, menus and resource reload.
- Existing native files: `gles2_hud_renderer.h/.cpp`, atlas/texture adapter,
  and `horizon_gles2_bridge.cpp`.

**Required behavior**

- use the real Game `HudBatch` and `HudAtlas`, not only Loading's HUD;
- preserve glyph patch rectangles, RGBA bytes, clipping, blend/scissor runs,
  GUI scale, safe area, portal fill and text shader fallback;
- resolve `inline_profiles` on the CPU before Frame encoding (currently
  rejected); never drop them from the packet;
- drive sprite animation from Horizon's `Frame::ticks` and exact
  `SpriteAnimation::blend(tick)` output; commit previous animation state
  only after the texture upload succeeds;
- upload font/glyph, skin, GUI and resource-pack atlas patches transactionally;
- keep old world/pack textures alive until all replacement uploads succeed;
- retain bounded CPU source data for context-loss replay and reject a pack
  whose dimensions/format exceed GLES2 or memory limits;
- local and server resource-pack install, reload, rollback and world-switch
  must share the same generation-scoped transaction.

The current HUD renderer is a real GLES2 component but does not by itself
supply Game's asset lifecycle or the full GUI/input behavior. The hotbar is
outside this audit's change scope and must not be modified.

### 80.8 Single EGL owner — exact Launcher/Loading/Game handoff

**Pinned source owners**

- `upstream/horizon-078/crates/horizon-client/src/android/launcher.rs`:
  `Launcher.renderer`, `open()`, `resumed()`, `suspended()` and
  `exiting()`.
- `upstream/horizon-078/crates/horizon-client/src/game.rs`:
  `Game.renderer`, `build_renderer()`, `loading_renderer()`,
  `Loading::finish()`, `start_game()`, Game `ApplicationHandler`
  lifecycle and renderer replacement paths.
- Existing patchers:
  `renderer-backend-api.py`, `renderer-game-dispatch.py`,
  `renderer-game-lifecycle.py`, `renderer-game-object.py`,
  `renderer-loading-gles2.py`, `gles2-native-build.py`.

**Required owner contract**

- `Runtime` owns the EGL display/config/context/surface, native window
  reference, native backend handle, all GL names, resource caches, generation
  clock and frame-ready token.
- `Runtime` remains `!Send + !Sync`; no `Arc<Mutex<Runtime>>`, worker
  ownership, channel transfer or `Any + Send` erasure is allowed.
- Launcher creates one owner on the Android event thread. Loading uses that
  same owner. `Loading::finish` transfers it directly to Game on that same
  thread; it must not construct a second EGL context or WGPU renderer.
- Resize/resume advances or validates window generation. Suspend detaches
  the surface; context loss abandons stale GL names without issuing deletes
  against the lost context. Resume rebuilds all names from bounded CPU caches.
- Game's entire renderer surface (frame, streaming, LOD, world assets,
  metrics/capabilities, screenshot policy, suspend/resume/release) dispatches
  through the backend object. No direct WGPU field or WGPU construction may
  be reached by the Android GLES2 path.
- Desktop WGPU construction, render and lifecycle paths remain unchanged.

The present fail-closed Loading → Game guard is correct and must remain until
all pass and resource gates in this section pass.

**Implementation checkpoint (2026-12-13):** the diagnostic workflow now
installs `launcher-gles2-ui.py` and `launcher-gles2-runtime-handoff.py`.
Launcher OpenGL creates the Runtime on the event thread, suspends that exact
owner before launch, and passes it through `game_launch` into Loading. Loading
reattaches the same Runtime to its resumed window; a failed startup restores
the owner to Launcher. Game now has the object-safe backend slot, but only the
WGPU adapter implements the complete `GameRendererBackend`. The native Runtime
does not yet implement the full Frame contract, so Loading → Game remains
blocked. This closes only the Launcher → Loading half of the single-owner
contract; it does not satisfy the full handoff or gameplay acceptance.

### 80.9 Exact verification and test artifact matrix

| Concern | Required checked-in proof |
|---|---|
| Frame schema, 71 fields, IDs/types/strides and Rust/C++ parity | `patches/horizon-078/android5-frame-v1-wire-schema.json`, `renderer-frame-v1-abi.py`, `tools/check_android5_frame_v1_abi_patch.py` |
| Native Frame descriptor and nested validation | `horizon_gles2_frame_v1.h`, `horizon_gles2_frame_v1_test.cpp` |
| Full native submit and pass graph | New native submit tests plus one fixture for every Frame field/pass; source checker must assert actual calls, not comments |
| Terrain metadata and retries | Existing terrain/LOD adapter tests extended for visibility, cutout, section fade, replacement and context recovery |
| Entity/material groups | New entity renderer fixtures for all ten ordered groups, overlays, pack spans, HDR and OIT capability rejection |
| HUD and resources | New live Game HUD/resource-pack tests for glyph patches, animation retry, rollback and context replay |
| EGL owner/handoff | Existing EGL lifecycle tests plus integration tests proving the same Runtime identity across Launcher, Loading and Game |
| Clean patcher application | Apply the complete workflow sequence twice to a clean copy of the pinned vendored source; second application must be idempotent and conflicting source must fail closed |
| ARMv7/API22 Rust target | Explicit `armv7-api22` workflow job, Rust Frame encoder compile, Horizon cdylib link and native system-library link |
| Device | Separate Philips QM152E/Mali-450/API22 gameplay test; no CI source check substitutes for this |

### 80.10 Exact acceptance boundary and final audit status

The source audit now has explicit, reconciled answers for:

- exact pinned upstream identity and vendored source provenance;
- every one of the 71 Frame fields and nested ABI layouts;
- runtime WGSL entry points, bindings and core interfaces;
- Game/Launcher/Loading source owners and all backend ownership seams;
- exact native Frame decoder APIs and required full-frame C ABI entry point;
- world/dimension pass responsibilities and render order;
- entity/material grouping and unsupported-feature policy;
- terrain visibility, section metadata, LOD revisions, retry and recovery;
- live HUD, text, font/glyph atlas, sprite animation and resource-pack lifecycle;
- single EGL Runtime transfer and Android event-thread rules;
- memory/API-22 constraints, clean-checkout patcher requirements and test matrix;
- exact current CI evidence and the target/device proof still absent.

**Audit status:** source inventory, architecture, ABI contract, source-to-source
replacement map and verification plan are closed for the pinned Horizon
revision. The audit is now a complete technical handoff specification.

**Replacement-code package status:** not complete. The eight implementation
groups in §79.4 and §§80.2–80.8 still require actual production source,
patchers and fixtures. A specification, ABI reader or source checker is not
the implementation.

**Gameplay migration status:** not complete. The native C++ renderer and
shader checks pass, but the Rust Horizon cdylib ARMv7/API-22 link, full
Frame submit/pass graph, single-owner Game integration and physical device
acceptance have not passed. Keep the Loading → Game guard. Do not build or
publish a playable APK as part of this audit.



## 81. Typed optional Frame v1 values and composite arenas — implementation and ARMv7 proof (2026-12-13)

This increment adds concrete native decoder code for optional fixed-size
records and optional nested arenas. It is not a proposed interface.

**Changed source files**

- `tools/gles2-hud-prototype/app/src/main/cpp/horizon_gles2_frame_v1.h`
  — `FrameViewV1::read_optional_value_typed<T>` and
  `FrameViewV1::read_optional_composite`.
- `tools/gles2-hud-prototype/app/src/test/cpp/horizon_gles2_frame_v1_test.cpp`
  — positive, absent, malformed-count and stale-output fixtures.

### 81.1 Fixed-size optional values

The generic method handles all optional fixed-size values whose schema stride
matches the caller's wire type: scalar floats, fixed float tuples, matrices,
and fixed records such as `FogData`. It requires the field's optional flag,
value-type tag, element tag and exact byte extent to match the schema.
Absence is canonical: zero elements, zero payload bytes and a null pointer.
Outputs are reset before every read.

Exact implementation:

```cpp
template <typename T>
bool read_optional_value_typed(
    FrameFieldId id, std::uint32_t expected_value_type,
    T* output, bool* present) const noexcept {
    static_assert(std::is_trivially_copyable_v<T>,
                  "Optional value must be trivially copyable");
    if (output) *output = T{};
    if (present) *present = false;
    if (!output || !present) return false;
    const auto numeric_id = static_cast<std::uint32_t>(id);
    const auto* value = field(id);
    if (!value || numeric_id == 0u || numeric_id > kFieldCount ||
        !kOptionalFields[numeric_id] ||
        value->value_type != expected_value_type ||
        kExpectedValueTypes[numeric_id] != expected_value_type ||
        value->payload.element_stride != sizeof(T) ||
        value->payload.element_type != expected_value_type) return false;
    if (value->payload.element_count == 0u) {
        if (value->payload.payload_bytes != 0u ||
            value->payload.data != nullptr) return false;
        return true;
    }
    if (value->payload.element_count != 1u ||
        value->payload.payload_bytes != sizeof(T) ||
        !value->payload.data) return false;
    std::memcpy(output, value->payload.data, sizeof(T));
    *present = true;
    return true;
}
```

The native fixture covers all eight optional schema fields:
`water_plane` (18), `end_sky_sprite` (24), `environment_fog` (25),
`fog` (27), `clouds` (47), `stars` (53), `border` (58), and
`menu_blur` (68). It tests present values for every family, canonical absence
for water plane/end-sky/clouds/border, an invalid two-element water-plane
descriptor, and clearing of stale output values. `FogDataV1` is pinned to its
40-byte layout with size and offset assertions.

### 81.2 Optional composite arenas

Clouds (field 47) and world border (field 58) are the optional composite
arenas in ABI v1. They need a different accessor because a present arena
contains a fixed header plus bounded nested data. The accessor deliberately
accepts only those two optional composite IDs, returns the full byte extent,
and leaves the output pointer/length empty for a canonical absent value.

Exact implementation:

```cpp
bool read_optional_composite(
    FrameFieldId id, std::uint32_t expected_value_type,
    const std::uint8_t** output, std::uint32_t* byte_count,
    bool* present) const noexcept {
    if (output) *output = nullptr;
    if (byte_count) *byte_count = 0u;
    if (present) *present = false;
    if (!output || !byte_count || !present) return false;
    const auto numeric_id = static_cast<std::uint32_t>(id);
    const bool composite = numeric_id == 47u || numeric_id == 58u;
    const auto* value = field(id);
    if (!composite || !value || numeric_id == 0u ||
        numeric_id > kFieldCount || !kOptionalFields[numeric_id] ||
        value->value_type != expected_value_type ||
        value->payload.element_type != expected_value_type ||
        kExpectedValueTypes[numeric_id] != expected_value_type ||
        value->payload.element_stride != kExpectedStrides[numeric_id])
        return false;
    if (value->payload.element_count == 0u) {
        if (value->payload.payload_bytes != 0u ||
            value->payload.data != nullptr) return false;
        return true;
    }
    if (value->payload.element_count != 1u ||
        value->payload.payload_bytes < value->payload.element_stride ||
        value->payload.payload_bytes > kMaxFieldBytes ||
        !value->payload.data) return false;
    *output = static_cast<const std::uint8_t*>(value->payload.data);
    *byte_count = value->payload.payload_bytes;
    *present = true;
    return true;
}
```

The fixture checks a present Clouds arena and its complete 89-byte bounded
extent, then checks canonical absence and output clearing. Nested record reads
continue through `read_nested_span` / `read_nested_element`, which perform
their own offset, count, stride and extent checks.

### 81.3 Verification

- [GLES2 native renderer checks — run 49091072274](https://github.com/ale5is/pvz-port-c-unity/actions/runs/49091072274): **success**. The ARMv7 Android NDK native EGL/GLES2 library compiled; embedded GLSL ES 1.00 checks passed; the Frame v1 ABI test executable passed with fixtures covering all eight optional fields; terrain/HUD ABI, allocation, glint and LOD checks passed.
- [Android 5 API-22 audit closure — run 49090879035](https://github.com/ale5is/pvz-port-c-unity/actions/runs/49090879035): **success**. Exact pinned Frame schema, WGSL inventory/interface, ABI metadata and patcher idempotence checks passed. The separate ARMv7 Rust cdylib validation job was skipped.

**Proof boundary:** this closes the optional-value and optional-composite
decoder slice only. It does not implement `pavo_gles2_submit_frame_v1`, the
complete vanilla pass graph, live Game resource lifecycle, or same-owner
Loading → Game transfer. The eight blockers in §79.4 remain; keep the
fail-closed handoff and do not claim playable migration.


## 82. Canonical BOOL32 validation — C++ and Rust parity

The Frame v1 schema defines value-type ID 6 as `BOOL32`; all 14 top-level
boolean fields must encode exactly little-endian `0` or `1`. Four-byte
length and correct type tags alone are insufficient. The native C++ validator
now checks the payload before semantic consumers can branch on it and returns
`FrameError::InvalidCount` for any value greater than one:

```cpp
if (kExpectedValueTypes[expected_id] == 6u &&
    read_u32_le(bytes_ptr, 0u) > 1u)
    return fail(FrameError::InvalidCount, expected_id);
```

The C++ regression fixture independently corrupts every BOOL32 field:
`first_person` (7), `shadow_cache` (12), `distant_terrain` (15),
`underwater` (17), `cave_culling` (19), `title` (20),
`sky_blocked` (21), `skybox` (22), `end_sky` (23), `dark_disc` (28),
`outline_after_terrain` (30), `outline_high_contrast` (31),
`nether_lighting` (38), and `menu_blur_cache` (69). Each malformed value
must fail on its own field ID; canonical zero-backed values must still validate.

The Rust `FrameArena` validates its owned byte slices before constructing
the borrowed ABI descriptor, using no unsafe code inside the client-render
crate:

```rust
if payload.element_count != 0 && payload.value_type == 6 &&
    read_u32_le(&payload.bytes, 0).map_or(true, |value| value > 1) {
    return Err(FrameError::InvalidCount);
}
```

Raw descriptor and pointer validation remains in the native C++ bridge, where
the ABI boundary is actually crossed. The Rust crate keeps
`#![forbid(unsafe_code)]`; the patcher test harness now compiles the generated
module under the same forbid lint.

A Rust unit test, `frame_v1_rejects_noncanonical_bool32_fields`, constructs
a valid 71-field arena and corrupts each of the same 14 fields in turn. The
ABI source checker now requires both implementations, the optional-value
accessors, the FogData layout and the regression fixtures, preventing a
one-sided validator change from silently returning.

- [GLES2 native renderer checks — run 49091337911](https://github.com/ale5is/pvz-port-c-unity/actions/runs/49091337911): **success**. ARMv7 native renderer compilation and the C++ Frame v1 validator test, including all 14 malformed BOOL32 cases, passed.
- The Rust regression test is included in the generated module; its execution remains subject to the Rust test/build workflow and is not claimed as passed here.

**Proof boundary:** canonical BOOL32 rejection closes this ABI validation
slice. It does not implement the full native Frame submit, vanilla pass graph,
or Loading → Game handoff. Keep the fail-closed migration guard.

## 71. ARMv7/API-22 compile validation now runs on every migration push

This section supersedes the obsolete manual-only trigger statements in
§§10, 41, 53, 62 and any earlier workflow-status snapshot. The Android
diagnostic workflow's `armv7-api22` job now runs for every push to
`port/android-5-low-end`, as well as an explicit
`workflow_dispatch` with `run_validation=true`. This is required because
source-only audit closure cannot establish that generated Rust, the Frame v1
FFI bridge, the actual HUD adapter, and the Android cdylib compile together
for `armv7-linux-androideabi`.

The job still does **not** build an APK on a normal push. Preparation,
diagnostic APK packaging and artifact upload retain the independent manual
condition requiring both `run_validation=true` and
`build_diagnostic_apk=true`. No APK build or device test is authorized by
this workflow change.

The audit-closure checker was updated to enforce this policy: a migration
push must schedule ARMv7/API-22 compilation, the old manual-only condition
must be absent, and all diagnostic APK steps must remain explicitly gated.
The native C++/GLSL workflow remains a separate check and does not substitute
for the Rust ARMv7 job.

**Current implementation boundary:** even a successful ARMv7 compile only
proves source/link compatibility. It does not complete the live Frame
consumer, the missing sky/opaque/cutout/translucent/weather/cloud/lightning/
celestial/hand/screen/post passes, resource-pack shader semantics,
full Game ownership migration, Loading → Game transfer, or Philips QM152E
gameplay acceptance. Unsupported passes must continue to fail closed.

## 72. ARMv7/API-22 full-source validation restored to manual-only

This section supersedes §71. The repository owner restored the
`armv7-api22` job condition to explicit
`workflow_dispatch` with `run_validation=true`. Respect that decision:
ordinary source pushes run the static audit closure and native GLES2 checks,
but do not launch the long ARMv7 full-source job. The full Android client and
cdylib cross-compilation must be requested explicitly when ready.

The diagnostic APK remains separately gated by both
`run_validation=true` and `build_diagnostic_apk=true`; no APK is produced
by this policy. The audit-closure checker now enforces the manual-only ARMv7
condition and rejects reintroduction of the push trigger.

This is a validation scheduling decision only. It does not establish that the
generated HUD Rust consumer compiles for ARMv7, nor that the Game backend,
complete Frame consumer, pass graph, or Loading → Game handoff is finished.


## 83. Frame v1 encoder bounded-allocation correction (2026-12-13)

The generated Rust Frame v1 serializer previously used infallible Vec::with_capacity and unchecked len() * stride arithmetic in several nested payload builders. This was inconsistent with the 8 MiB per-field / 16 MiB per-frame limits and the 32-bit low-memory target: a malformed or unexpectedly large upstream batch could overflow a byte count or trigger an allocator abort before FrameArena::new had a chance to reject it.

The generator patches/horizon-078/renderer-frame-v1-abi.py now emits the following concrete protections:

- checked_wire_count converts every encoded collection count to the ABI's u32 with try_from.
- checked_wire_bytes computes count * stride with checked_mul and rejects any individual collection above MAX_FIELD_BYTES before its buffer is grown.
- reserve_wire_bytes and reserve_wire_records call try_reserve_exact and propagate allocation failure as FrameError::FieldTooLarge instead of using unchecked vector capacity arithmetic.
- HUD vertices, patch headers and blend runs, cloud bitmap bytes, lightning bolts, border sides, post-effect references, outlines, debug lines, entity/glowing vertices, entity spans, weather vertices, dynamic/colored lights, emissive layers, additive/see-through/shadow/celestial vertices, hand vertices and screen quads now preflight their counts and byte capacities before serialization.
- NestedArenaBuilder::with_header, alignment growth and bounded extension reserve fallibly before copying or resizing nested data.
- FrameArena::new reserves offset metadata, descriptor fields and aligned payload storage fallibly; the final aggregate 16 MiB check remains authoritative.
- A generated Rust regression test covers count conversion, multiplication overflow and the per-field byte cap, including a 32-bit-portable count-overflow branch.

The machine checker tools/check_android5_frame_v1_abi.py now asserts the allocation helpers, nested-arena fallible growth, FrameArena fallible allocations, representative collection reservations and the new regression fixture. The generated Rust test and CI result for the current commit must be checked before treating this correction as validated.

This closes a serializer allocation/overflow hazard only. It does not make the 71-field Frame consumer complete: the active renderer still decodes only a subset of fields, the HUD field remains compared against a separately prepared stream rather than decoded into it, and the full GLES2 pass graph plus Loading → Game handoff remain outstanding. ARMv7/API-22 compilation remains manual-dispatch-only; a static audit or host-side generated-code test is not a substitute for that target build.


## 84. Explicit fail-closed gate for world portal and crumbling materials (2026-12-13)

Frame fields 61 and 62 are not optional feature flags. Upstream Game fills them from atlas sprite metadata on ordinary frames, so rejecting every non-zero value would reject normal gameplay. Their use is conditional on material overlays: End portal/gateway overlays 9 and 10 consume end_portal_sprites; block-breaking/crumbling overlays 11 and 12 consume crumbling_sprite. The pinned source confirms END_PORTAL_LAYER = 9 and the entity shader routes overlays 9/10 to portal sampling and the breaking path to crumbling_uv.

The partial GLES2 transaction now has an explicit preflight branch that rejects any entity vertex whose low 16-bit overlay is in 9..=12, with an actionable error identifying Frame fields 61–62. It runs before the generic overlay allow-list, before begin_frame, and therefore before framebuffer clear or GL mutation. The generic allow-list also continues to exclude these overlays.

tools/check_android5_live_renderer_integration.py now asserts the exact gate and error text. This is a fail-closed correction, not a world portal or crumbling implementation; those material passes remain required in the complete GLES2 renderer. Do not add a non-zero check on fields 61/62 themselves because their atlas rectangles are populated even when no portal or breaking geometry is submitted.

CI for the commit containing this guard must complete before treating the checker change as verified.

## 85. Frame v1 HUD field 35 is now the actual GLES2 draw source (2026-12-13)

This section supersedes the HUD-specific limitation recorded in §83. The
field-35 consumer no longer only compares Frame v1 against a separately
prepared draw list. The runtime now:

1. validates the complete Frame v1 descriptor and obtains the borrowed field
   view for HUD batch 35;
2. decodes the 84-byte HUD header, vertex records (36-byte stride), patch
   headers (24-byte stride), blend records (28-byte stride), and nested RGBA
   ranges into an owned `HudBatch`;
3. validates finite values, canonical BOOL/text values, checked counts and
   offsets, 8-byte nested alignment, patch pixel sizes, blend range ordering,
   atlas bounds, and the unsupported non-zero blur boundary before clear;
4. rebinds that decoded batch into a `Gles2HudFrame`: decoded base glyph
   buffers are owned by the returned frame, while atlas textures and animated
   patch buffers remain borrowed from the prepared template for the draw's
   lifetime;
5. preserves exact serialized `HudBatch::blends` separately from the
   expanded GLES2 draw runs (which include implicit Alpha gaps), then validates
   the re-bound frame against the original Frame v1 bytes;
6. initializes HUD resources and draws the re-bound Frame v1 data, not the
   template's old vertices or base glyph patches.

The adapter rejects a base-patch count mismatch with the prepared atlas batch;
the validator also checks the decoded base-patch count, while animation patches
remain an appended suffix backed by the template's owned animation pixels.
The runtime checks `frame_hud_batch.blur_at` after decoding and before
`begin_frame`; the old direct `frame.hud.blur_at` preflight is removed by
the patcher. The original template now supplies only atlas/glint resources,
custom-text-shader capability, and animation buffers/state.

**Host verification:** workflow run
[49127029683](https://github.com/ale5is/pvz-port-c-unity/actions/runs/49127029683)
on commit `278f56037364495e9e7beb8dc193ce60a5d039ae` completed successfully.
Its `audit-closure` job compiled and ran the generated Frame v1 Rust tests,
installed/compiled the safe HUD adapter, and ran `gles2_hud::tests`
successfully. The `armv7-api22` job was skipped because validation is
manual-dispatch-only. The separate native C++ renderer workflow run
[49127194700](https://github.com/ale5is/pvz-port-c-unity/actions/runs/49127194700)
on descendant commit `fe2681e66226898ee49ed1e1fda6c004e0e830eb` also
completed successfully.

**Still incomplete:** this closes only HUD field 35. The native C++ bridge
still lacks the single full-frame `pavo_gles2_submit_frame_v1` transaction;
the other Frame fields are not all decoded into pass inputs; the sky,
weather, water, lightning, cloud, hand, outline, screen/post-effect and
resource-pack passes remain incomplete or fail-closed; Game still does not
own a complete GLES2 backend through Loading → Game. No ARMv7/API-22 client
compile or physical Philips QM152E gameplay validation is established.

## 87. Source map, patcher graph and unresolved migration dependencies (2026-12-13)

This section supersedes any earlier statement that the complete audit or
one-pass migration specification was closed. The audit now has machine-readable
cross-references, but the source map intentionally retains unresolved
implementation dependencies. A successful inventory check means that the
listed files, symbols, callers, patchers and dependency states are internally
consistent; it does not mean the GLES2 renderer is complete.

### 87.1 Reproducible upstream identity

The canonical pin is recorded in
`android5-upstream-vendor.json`:

- repository checked out by the diagnostic workflow:
  `horizon-rust/horizon`;
- pinned Horizon 0.7.8 commit:
  `68a2c4dd1b9a9e511ad3758a79ab772b6f9e5b29`;
- pinned upstream commit root tree:
  `b7d09a67bb39b52ae14643e753e0982767c293a0`;
- canonical pin manifest field: `upstream_git_tree`;
- local vendor path: `upstream/horizon-078/`;
- committed port-snapshot subtree object:
  `64d7939195d7f6c57f69377193440eeee9e62b4c`;
- canonical pin manifest field: `vendored_git_tree`;
- tracked file count: 4,579;
- snapshot delta against the pinned upstream commit: 50 port-only files and 68 modified upstream files;
- vendor mode: ordinary tracked working snapshot with port overlays, not a Git submodule.

The `.gitmodules` file contains only `sources/jade-horizon`. A command such as
`git -C upstream/horizon-078 rev-parse HEAD` resolves the parent repository,
not the upstream source commit. The local directory is a tracked port snapshot,
not a byte-identical copy of upstream. The updated source checkers therefore
verify the clean CI clone against both the exact upstream commit and its root
tree, while independently verifying the committed port-snapshot subtree hash
and file count. A dirty vendor snapshot is rejected rather than silently
treated as the pinned upstream source.

### 87.1.1 CI validation modes

An ordinary push runs the pinned-source patcher sequence and host contract
checks in `static-only` mode. To request the actual Android 5/API-22 ARMv7
native-library cross-compile from a push, include `[armv7-validation]` in the
commit message; the workflow then installs NDK `27.2.12479018`, the pinned
Horizon Rust toolchain and `armv7-linux-androideabi`, and runs:

`cargo build --manifest-path crates/horizon-android/Cargo.toml --target armv7-linux-androideabi --lib --no-default-features --features audio,android5-low-memory`

This builds the native library only. It does not package an APK or perform
device/emulator acceptance. The equivalent manual trigger is
`workflow_dispatch` with both `run_validation` and `build_armv7_library`
enabled.

### 87.2 Runtime source coverage and classifications

`android5-migration-source-map.json` defines 15 source coverage scopes and 15
classified subsystems. The scopes count the pinned runtime Rust sources for
Game feature modules, Android modules, render modules, world/core/items,
input/assets/protocol and narrator, and also pin the Android Java entrypoints.
For each key subsystem it records exact upstream files, symbol markers,
consumer/caller markers, local patchers/native targets and expected-missing
targets/symbols. The checker rejects missing paths, changed symbols, an
unclassified subsystem, an unowned coverage scope or a dependency ID that
does not resolve.

| Subsystem | Classification | Current migration state |
|---|---|---|
| Game loop and simulation | Reuse | Preserve upstream tick/event/simulation logic; concrete renderer ownership still needs migration. |
| Entity and block-entity simulation | Reuse | CPU/entity logic exists; complete GLES2 entity/material passes do not. |
| World, chunks, meshing and streaming | Adapt | Reuse CPU generation/meshing; native upload, eviction, LOD and cutout policy are not connected to Game. |
| Resources, sprites, fonts and HUD | Adapt | CPU conversion adapters exist; full generation-scoped cache and all resource-pack consumers remain incomplete. |
| Frame v1 | Adapt | Source/wire schemas and partial validators exist; no complete 71-field frame transaction. |
| Renderer and pass graph | Reimplement | GLES2 terrain/HUD primitives exist; complete world/entity/effect/resource renderers remain missing. |
| EGL lifecycle | Reimplement | Native owner prototype exists; one Launcher/Loading/Game owner and complete handoff remain missing. |
| Touch, gamepad, keyboard and IME | Reuse | Upstream Android path exists; final live HUD/backend route needs integration. |
| Built-in audio | Adapt | Reuse mixer; CPAL 0.16 backend is not API-22-compatible. |
| Android package/platform | Adapt | Diagnostic API-22 patch exists; final GLES2-required manifest and full ARMv7 link remain unverified. |
| Narrator | Missing, optional | No Android TTS backend. |
| Simple Voice Chat | Missing/blocked, optional | License evidence is incomplete; source review is withheld. |

The Frame schema remains exact: 71 fields, 24 nested source types, 7 POD
vertex strides, 25 wire records, 36 numeric value tags and a 48-byte ARMv7
descriptor. The WGSL inventory covers 24 modules, 128 entrypoint signatures
and 139 bindings; the core interface covers 22 structs and 11 uniform layouts.
These source contracts do not imply that all corresponding GLES2 passes exist.

The terrain/entity vertex map separately verifies seven layouts and their
ownership boundaries. Frame `TerrainVertexV1` and the actual Rust/C++ terrain
FFI record `HorizonTerrainVertex` are 24 bytes; C++ expands that record into the
native `Gles2TerrainVertex` 60-byte VBO. The similarly named 48-byte Rust
`Gles2TerrainVertex`, its CPU converter and queue are now cfg(test)-only
(`#[cfg(test)]`),
so they remain useful regression references but are absent from production
builds and are not referenced by either native stream/build patcher. The 48-byte
and 60-byte records share a type name but are not interchangeable. The
`terrain-vertex-conversion-owner` dependency is resolved: the sole production
upload path is the 24-byte FFI record expanded by C++ in the native adapter. The
patcher regression test enforces the test-only boundary.

### 87.3 Patcher graph versus actual workflow — historical checkpoint (superseded by #1991)

`android5-patcher-map.json` inventories every Python patcher under
`patches/horizon-078/` and compares its status with actual workflow commands.
The diagnostic workflow now invokes 52 unique patchers. Two additional
patchers are classified under separate optional feature workflows: the native
mod loader/builder and Simple Voice Chat integration/branding. Neither is part
of the vanilla GLES2 renderer baseline. All remaining patchers are explicitly
deferred-required or deferred-optional; none is silently assumed to run.

The workflow now applies the backend-neutral LOD API, native terrain stream
adapter, bounded native LOD queue, unified Frame/terrain/LOD backend, native
Game contract, object-safe Game owner, Loading EGL/HUD path, Launcher GLES2 UI
and `launcher-gles2-runtime-handoff.py`. It also applies the explicit Android5
sprite/resource-pack memory policy and routes Game, Launcher and Loading
display-scale updates through `GameRendererBackend` without direct WGPU config
access. The Launcher patcher suspends and
transfers the exact same `Runtime` into Loading on the event thread; a failed
game startup restores that owner to Launcher. Loading resumes the transferred
owner rather than constructing a second EGL context. The API-22 input patcher
gates permissions, WindowInsets and haptics correctly and fixes controller
device removal; the OpenSL ES patcher restores the vanilla mixer on Android
without compiling CPAL/AAudio for API22. At this historical checkpoint the
generated `Loading -> Game` transition still failed closed before consuming
Loading state; the single-owner handoff was installed and passed in #1991.

At this historical checkpoint the native stream/LOD adapters had active Game
queue/upload call sites while WGPU remained the desktop fallback. End sky and
field-52 End flash used the dedicated celestial shader path, while Overworld
sky, dark-disc, stars, Nether background and title panorama were still deferred.
The current sky path is summarized above and passed clean-source/ARMv7
validation in #1991/#1999. Nether uses the upstream fog-colour clear with no
skybox pass; custom shader-pack sky stages remain unsupported. This historical
note does not prove complete GLES2 world rendering:
unsupported Frame inputs are rejected before clear. Vanilla rain/snow fields
42/43 now have a dedicated pass, but dynamic-light weather, clouds/lightning,
generic particles, water, hand, post-effect, border and custom-pack passes
remain explicit. Deferred capability/query/frustum/metrics and visible
block-entity APIs are not silently assumed to run. The checker rejects
workflow order drift, unclassified patchers, missing patcher files, unresolved
patcher dependencies and dependency cycles.

### 87.4 Historical unresolved dependency snapshot (superseded by #1991/#1999)

At this historical checkpoint the source map recorded 13 explicit dependency
states. The Launcher-to-Loading handoff was installed but Loading-to-Game,
several Frame families and target compilation were still incomplete. Those
handoff and compile statements are superseded by #1991/#1999; the remaining
current gaps are summarized at the top of this audit. Physical input/audio
acceptance, transactional resource-pack replacement, full entity/material
parity, unsupported shader-pack/post-effect families and device performance
measurements remain separate work.
Android narrator and Simple Voice Chat are optional; shader-pack/OIT parity is
explicitly unsupported until implemented or rejected before frame clear.

CPAL 0.15.3/Oboe/OpenSL ES remains a hypothesis for built-in sound, not proven
API-22 compatibility. No ARMv7/API-22 audio build or physical playback test is
claimed. The SVC API-80 adaptation README and the separate game-26.3/hooks-359
clean-room metadata README describe different local trees; both refer to a
missing LICENSE. Neither source is reviewed or reused. SVC is not a vanilla
startup dependency.

### 87.5 Migration sequence and acceptance

`android5-migration-sequence.json` supplies the 17-step topological order from
source pin and API-22 packaging through CPU Frame extraction, GLES2 core,
resources, streaming/LOD, entities, world effects, HUD/loading, one Frame
transaction, EGL owner, Game/Launcher handoff, input/audio and optional feature
policy. It then gates static integration, the ARMv7/API-22 build and Philips
device acceptance. The last two steps remain authorization-required. The
sequence explicitly excludes hotbar changes and preserves desktop WGPU.

The SVC workflow was corrected to consume the vendored tree as a normal tracked
directory rather than attempting to initialize a nonexistent submodule; its
patches now use `git apply --directory=upstream/horizon-078`. Both patch files
passed `git apply --check` against the pinned vendor tree.

**Current audit status:** `tools/check_android5_audit_closure.py` passes with
26 required sections, 101 evidence anchors, 15 source scopes, 15 classified
subsystems, 12 verified terrain/entity vertex ABIs, 28 Cargo crates and 87
reachable path edges, 111 literal documentation path references, 61 classified
patchers (52 in the diagnostic workflow) and 17 topologically ordered
migration steps. It explicitly retains 13 unresolved dependencies. Audit
closure and migration readiness remain OPEN; no compilation was performed.

## 86. Android platform, audio and input source closure (2026-12-13)

The renderer ledger is now accompanied by the separate exact source inventory
in `ANDROID5-PLATFORM-AUDIO-INPUT-AUDIT.md`. It closes the Android API-22
packaging, native Activity/JNI, touch/controller, built-in sound, narrator and
optional Simple Voice Chat dependency map.

Important migration blockers found by reading the pinned source and current
patchers, not inferred from a failed build:

- The upstream Android manifest requires GLES 3.0 and Gradle defaults to
  minSdk 28. The current diagnostic patch lowers ARMv7 to API 22 and permits
  GLES2 installation, but leaves GLES2 `required=false`; the final playable
  manifest must require GLES2.
- The API-22 patcher deliberately disables all default features for ARMv7,
  which also disables built-in sound. The renderer crate uses CPAL 0.16; its
  Android backend raises the minimum to API 26, so built-in audio cannot be
  enabled unchanged on Android 5.1. The optional Simple Voice Chat
  implementation is not source-audited because its claimed MIT LICENSE file
  is absent; do not infer its backend or dependency closure from vanilla audio.
- The existing mixer/sound engine, Ogg decoder, sound registry, music and
  launcher-to-Game audio ownership are reusable. The required change is the
  Android output device/stream backend, with Oboe/OpenSL ES as the leading
  API-16-compatible candidate; this remains unvalidated on ARMv7/API 22.
- Android touch, key, IME and gamepad paths already exist and should be reused;
  their HUD output must be carried by the live GLES2 Frame path. The Android
  narrator has no TTS implementation. SVC microphone capture is a separate,
  optional feature requiring both API-22 capture and playback.

This is a **platform/audio/input inventory checkpoint**, not an audit-closure
declaration. The source map and patcher graph in §87 cross-check its references.
Full ARMv7/API-22 linking, final APK capability metadata, live renderer passes,
audio playback, input devices, context recovery and physical-device acceptance
remain open.

## 88. Pinned Cargo path dependency graph and Android feature activation (2026-12-13)

The source map now links `android5-cargo-path-graph.json`, an inventory rebuilt
from the pinned `upstream/horizon-078` crate manifests. Starting at
`crates/horizon-android/Cargo.toml`, the graph contains 28 reachable crate
manifests and 87 reachable normal, build or target-specific path-dependency
edges. Three path edges declared only under `dev-dependencies` are excluded.
The recorded totals are 28 crates and 87 path edges.
Optional edges remain in the inventory and are explicitly marked, so the
graph records the full manifest reachability while the feature notes describe
which optional edges are enabled by Android's default feature selection.

The feature boundary matters to the migration plan:

- `horizon-android` defaults to `mods` and `audio`; its `controllers` feature
  is empty. `horizon-client` is declared with `default-features = false`, and
  Android forwards `audio` and `mods` to it. The client `controllers` feature
  is therefore not enabled by the Android defaults.
- `horizon-dualsense` is reachable only through optional path edges from
  `horizon-client` and `horizon-client-input`; it is not activated by the
  Android default feature set.
- `horizon-shader-api` is part of the graph through direct, non-optional
  dependencies from `horizon-android`, `horizon-client` and
  `horizon-client-render`. The optional edge from `horizon-mods` is also
  activated by the `index` feature declared on the direct Android/client
  `horizon-mods` dependencies. It must not be described as outside the
  Android compile graph.
- `horizon-narrator` is also a direct, non-optional dependency of Android,
  client and renderer crates. Its source has Windows, macOS and Linux speech
  backends only; the API-22 patch explicitly returns
  `Narrator unavailable on Android: no API-22 TextToSpeech backend is integrated`.
  Its presence in the Cargo graph does not establish Android TTS.
- Simple Voice Chat has no path edge from `horizon-android`; its local source
  trees remain a separate optional integration/workflow concern.

The checker reconstructs the reachable path graph from the pinned manifests
and compares every node, manifest path, edge, alias, dependency section,
optional flag, feature list and default-feature setting with the JSON
inventory. It also checks the feature markers above. This establishes source
graph inventory only: Android API-22 compatibility, target-specific WGPU
removal, native GLES2 linkage and a successful ARMv7 dependency closure remain
unresolved under `android-dependency-closure`. No Cargo build is implied.

## 89. API-22 source integration, audio retry and optional narrator policy (2026-12-13)

The manually dispatched `armv7-api22` job is a **source-integration gate**;
it performs no ARMv7 cross-compilation. It clones the pinned Horizon source, applies the ordered
API-22, dependency-split, EGL/GLES2, Frame, terrain, Loading/Launcher, input and
OpenSL patchers, and runs static/host integration checkers. It does not install
the Android SDK/NDK, add `armv7-linux-androideabi`, invoke `cargo build` or
`tools/android_build.py`, run Gradle, link an Android cdylib, or produce an APK.
Its display name and `run_validation` description now say this explicitly.
The separate migration step `armv7-api22-build` remains
`authorization-required`; no target build was started by this source-only pass.

The OpenSL dependency patch now handles the real patcher order:
`android5_patch.py` → `platform-dependency-split.py` →
`android-opensl-audio.py`. The dependency splitter's Android target section no
longer fools the audio patcher into leaving CPAL global. The patcher moves the
optional CPAL declaration with `move_cpal_to_non_android()` to
`cfg(not(target_os = "android"))`; the checker
replays the complete order and parses the resulting TOML and Cargo.lock. The
workflow's checker also accepts its actual patched source root and verifies
that the generated Rust/C++/build files are present and connected there.

The Android `Audio` adapter now records `output_requested` at construction.
An explicit `set_device` can reopen after an initial OpenSL failure or a failed
queue-recovery attempt, while `Audio::silent` and shared split-screen Audio
instances retain `output_requested = false` and cannot create another OpenSL
engine. The previous early-return condition that made a failed requested
output permanently unretryable is removed from the Android method.

The narrator remains an optional, unavailable feature on API 22. The source
patch returns the explicit error `Narrator unavailable on Android: no API-22
TextToSpeech backend is integrated`; the existing inactive-sink path surfaces
`options.narrator.notavailable`. No Android TTS/JNI implementation or
API-26-only dependency is claimed. A future TTS backend remains a separate
feature project, not a first-playable vanilla blocker.

The migration source map now records `audio` as source-integrated with target
validation pending, `android-audio-output` as `partial`, and
`android-narrator-tts` as `unsupported-explicitly`. The Cargo feature graph
records the OpenSL/CPAL target policy and the explicit narrator policy; the
ordered migration step 13 remains pending until target build and runtime proof.

The Frame v1 checker was also aligned with the current native fog consumer:
`native_frame_fog` resolves explicit `FogData`, underwater water-fog defaults,
and dry environment/sky fog ranges, and its result is passed to the GLES2
terrain draw. The checker now validates that resolver and its regression-test
cases instead of requiring the obsolete direct `frame_sky.fog_color` conversion.
This closes the stale checker expectation only; it does not claim all 71 Frame
fields or the complete world-pass graph are rendered.

**Host/static verification in this pass:**
`check_android5_opensl_audio.py` (full patcher-order fixture plus installed-root
validation), `test_android5_opensl_audio_patcher.py`,
`check_android5_platform_dependencies.py` within that fixture,
`check_android5_frame_v1_abi.py`, `check_android5_audit_closure.py`, and Python
`py_compile` passed. No Rust/C++ compile, ARMv7/API-22 build, APK, or Philips
QM152E test was run. The live renderer integration gate remains open.

## 39. Vanilla rain/snow weather pass — Frame v1 fields 42/43

The next connected world pass is vanilla rain/snow weather. This section records
only that pass; the broader Frame v1 transaction and world renderer remain
partial.

**Resource identity is proven upstream.** `Game::weather_geometry` resolves
`environment/rain` and `environment/snow` from `gui.atlas.sprites`. The Game
passes the same `gui.atlas.pixels`, width and height as `hud_atlas` into
`gfx::Renderer::new`. That constructor creates the single shared atlas texture,
stores `atlas.clone()` in `HudRenderer::atlas_texture`, and binds the same
`atlas_view` as `entity_group` binding 1. `gfx/weather.rs` draws with that
`entity_group`. The Android HUD frame carries those exact `HudAtlas.pixels`
bytes. The native pass therefore borrows the GL texture uploaded by
`Gles2HudRenderer` through the explicitly named
`shared_entity_atlas_texture()` accessor; it does not sample the terrain
sprite-array atlas or rely on a name-based assumption. Entity material draws
now receive that same shared texture and dimensions through the bridge rather
than binding the terrain block atlas. Their direct-UV GLSL branch bypasses
terrain atlas rectangle math, and the shared HudAtlas uses GL_NEAREST to match
the upstream WGPU `Atlas` sampler defaults. The pass also borrows the existing
terrain renderer's 16x16 lightmap texture.

**Frame v1 and CPU conversion.** Field 42 is `WeatherVertexV1` (80 bytes,
four records per quad); field 43 is `WeatherTimeV1` (16 bytes). The Rust Runtime
reads both from validated `NativeFrameFieldViewV1` values, validates the time,
sprite rectangle against the live shared atlas, per-quad metadata, packed
light, snow flag, finite positions and UVs, and the upstream 31x31 maximum.
The CPU phase follows `entity.wgsl::weather_phase`: rain uses the same f32
operation order and signed remainder; snow reconstructs each f64 base from
the two u32 words, adds the f32 drift in f64, casts once to f32, then adds the
fall term. The four source vertices remain four 48-byte FFI vertices. A
retained ushort EBO expands them with upstream `quad_indices` winding
`[0,1,2,0,2,3]`.

**GLES2 state and ordering.** The GLSL ES 1.00 program reproduces
`weather_texel` by rounding the normalized sprite rectangle to texels,
wrapping UVs within that rectangle, and sampling at texel centres from the
shared atlas. It samples the existing lightmap with the upstream sky/block
coordinate order, applies the alpha cutoff, and combines spherical and
cylindrical `linear_fog` with the upstream fog colour alpha. Its state is
reversed-Z `GL_GEQUAL`, depth writes disabled, culling/stencil/scissor/polygon
offset disabled, and `wgpu::BlendState::ALPHA_BLENDING` factors for both RGB
and alpha (`SRC_ALPHA/ONE_MINUS_SRC_ALPHA`, `ONE/ONE_MINUS_SRC_ALPHA`). The
state guard restores the
program, texture units and bindings, VBO/EBO, vertex attributes, depth, blend,
cull, stencil, scissor, polygon offset and colour mask. Runtime ordering is
after translucent terrain, translucent-layer particles and deferred outlines,
before see-through text. Clouds, crumbling overlays, world border, shader-pack
weather and other unsupported passes remain fail-closed before clear.

**Preparation and lifecycle.** Field decoding and Rust `try_reserve_exact`,
shared atlas initialization, weather shader compilation, retained VBO/EBO
allocation and weather upload all happen before `begin_frame` clears the
surface. The current frame's existing lightmap update is also moved into that
pre-clear preparation window. Normal release deletes the weather program and
buffers; EGL abandonment drops their names without issuing GL deletes, and
context recreation rebuilds them on the new owner thread. The atlas and
lightmap remain borrowed from their existing owners and are never deleted by
the weather renderer.

**Explicit limits.** Weather frames with field-44 dynamic block lights are
supported through CPU per-vertex lightmap sampling before the GLES2 pass; this
avoids requiring vertex texture units. Terrain also consumes field 44 through a
cached 16-entry vertex-uniform array and applies the pinned max(level-distance)
rule before lightmap lookup. Entity vertices retain their existing CPU path, so
the direct-UV entity shader explicitly skips a second dynamic-light evaluation.
Field-45 colored lights remain terrain/entity/entity-shadow-only and are not
applied to the weather material. The pass does not add cloud, lightning, water,
particle, hand, screen or post-processing support.

`gles2-weather-pass-check.py` verifies the live field 42/43 decode-to-FFI-to-GL
route, shared-atlas identity for both weather and entity batches, nearest atlas
filtering, UV/time/fog equations, blend/depth state, pre-clear preparation,
pass ordering and release/abandon path.
`test_gles2_weather_pass.py` runs a positive contract and negative fixtures
that deliberately disconnect the decoder, phase, shader UV/fog, entity/weather
resource identity, atlas filtering, ordering, stencil state and context
abandonment. At this historical weather-pass checkpoint these were static
source checks and Python fixtures only; subsequent #1991/#1999 runs compiled
the generated Rust/C++/GLSL path and ARMv7/API-22 native library. No APK or
device test is implied.

## 90. End sky celestial material parity correction (2026-12-14)

The field-52 End-flash integration exposed a material mismatch in the generated
End-sky dome. The pinned upstream `gfx/end_sky.rs` creates its vertices with
`layer: 2` and `light: 0`; `entity.wgsl` treats overlay 2 as unlit and selects
white light directly. The previous generated mesh used overlay 0 and packed
`0x0F0F`, which sampled the mutable world lightmap. That coordinate is not
equivalent to the upstream unlit overlay because gamma, darkness, night vision
and boss-fog inputs can change the lightmap contents.

The canonical `renderer-frame-v1-abi.py` mesh generator now emits overlay 2,
zero packed light and zero normal, with Rust fixture assertions for every
generated vertex. The field-52 validator and C++ draw boundary also reject
nonzero packed light, matching `game/end.rs`'s flash vertices instead of merely
relying on overlay 2 to bypass the lightmap. The native celestial draw rejects
every overlay other than 2. `Runtime::prepare_end_sky` independently validates the generated material
before conversion, so a future generator regression fails before the frame is
cleared. If `end_sky` is active but its atlas sprite is absent, stale cached
dome vertices are released; non-empty field-52 flash geometry without that
resident sprite is rejected before clear.

This is a correctness correction to the End dome/flash slice only. It does not
enable Overworld sun/moon, stars, the full skybox, sky occlusion, dark disc,
Nether sky or title panorama. The Loading-to-Game gate remains closed.

The same pinned descriptor selects `vs_entity` (not `vs_entity_sky`) with
`fs_sky_celestial`. The GLES2 celestial draw therefore retains the ordinary
entity vertex transform and the existing GLES2 clip-space depth conversion;
it changes only the fragment output and celestial depth/blend state. A
`clip.z = 0` special case would not match this pipeline and is explicitly
rejected by the source checker. `GL_ALWAYS` changes the depth comparison, not
the clip-volume test.

## 91. ARMv7/API-22 validation remains static-only (2026-12-14)

The current branch workflow is an explicit `workflow_dispatch` source-
integration job. It applies the configured patcher chain and runs source/host
validators only; it does not install the Android NDK, add
`armv7-linux-androideabi`, invoke Cargo for an Android target, run Gradle,
package an APK or test a device. This supersedes the transient ARMv7-cdylib
workflow experiment and preserves the manual-only policy in §72.

ARMv7/API-22 Rust/C++ cross-compilation therefore remains authorization-
required and unverified. The separate native GLES2 workflow and the source
checks do not substitute for that target build. APK packaging and Philips
QM152E/Mali-450 testing remain separately authorization-gated. The
Loading-to-Game guard remains closed because the complete Frame graph and
resource coverage are still incomplete.

## 92. Vanilla breaking-crack overlays 11/12 (2026-12-14)

The live Frame v1 consumer now admits the two destroy-stage material overlays
that were previously rejected: overlay 11 (`CRUMBLING`) and overlay 12
(`TRANSLUCENT_CRUMBLING`). It decodes field 62 as the destroy-stage atlas
rectangle and validates a finite normalized rectangle with positive width and
height whenever either overlay is present. Every four-vertex quad must have one
uniform overlay/stage-light value, the vanilla white tint, finite position/UV
data and no HDR/OIT/reserved bits. Source block-entity normals may be non-zero;
the converter discards them and writes zero native normal attributes because
the vanilla breaking material is unlit. The packed `Vertex::light` value
is not a lightmap coordinate for these overlays: `breaking::stage_light`
stores the quantized atlas origin in its low/high 16-bit halves. The Rust
adapter transfers those halves to the existing `glint_uv` field as two
normalized values and zeros the lightmap bytes; the 60-byte native vertex ABI
does not change.

The native preflight reconstructs the atlas pixel origin with the same rounding
as `entity.wgsl`, rounds the field-62 sprite extent and copies each unique
destroy-stage rectangle from the live shared atlas into a 256×192 packed
texture (a 4×3 grid of 64×64 slots) using an FBO and `glCopyTexSubImage2D`. This copy and FBO
completeness check happen after HUD atlas initialization but before
`begin_frame` clears the surface. The fragment shader then applies
`floor(fract(uv) * extent)` to local sprite UVs, chooses the slot from the
per-vertex integer stage index and samples the center of the selected texel.
All original quads remain in source order in one draw, including interleaved
destroy stages. The remaining mediump interpolation boundary behavior is not
proven on hardware; a Mali-450 visual test is still required. This avoids relying on optional fragment `highp`, which the
target Mali-450/Utgard path does not provide; the native preflight explicitly
rejects destroy-stage sprites larger than 64×64 rather than allowing mediump
precision to select the wrong atlas pixel.
Overlay 11 and 12 use separate ordered draws with the upstream multiplicative
RGB factors (`DST_COLOR`, `SRC_COLOR`), alpha replacement (`ONE`, `ZERO`),
back-face culling, reversed-Z `GEQUAL`, disabled depth writes and positive
polygon offset `(slope=1, constant=10)`. The opaque pass follows translucent
items and precedes entity shadows/water mask; the translucent pass follows
translucent terrain, translucent-layer particles and deferred outlines, and
precedes weather. Both passes use the shared HUD-owned entity atlas and the
existing fog range.

`tools/check_android5_crumbling_pass.py` compares the Rust transport, native
FBO copy, local-UV shader, FFI and pass order with the pinned upstream `breaking.rs`,
`entity.wgsl` and `gfx.rs` contracts. `tools/test_android5_crumbling_pass.py`
checks packed-origin quantization, sprite extent rounding, negative/positive
projected UVs and texel-center sampling. Generated Rust tests also verify
per-quad stage-origin consistency and reject malformed, tinted, HDR/OIT or
reserved-bit crack payloads; block-entity normals are explicitly discarded. The C++ native workflow compiles the bridge/renderer and GLSL ES
shaders. These source/host/native checks do not prove Android ARMv7 linking or
Mali-450 visual parity; no APK or device test was run. End portal overlays
9/10, energy swirl 34, OIT and the rest of the Frame material graph remain
unsupported, and Loading-to-Game remains fail-closed.

## 93. Remaining Frame passes and the Game handoff stay gated (2026-12-14)

The newly completed native crack pass does not make the Android client
playable. The static live-renderer integration gate passes, but the
`Loading::finish` implementation in `renderer-loading-gles2.py` deliberately
returns an error while `self.gles2` is present. `Gles2Runtime` is still owned by
Loading for its loading/menu surface; it has no `GameRendererBackend`/complete
`RenderBackend<Frame>` implementation installed in Game. The Game trait object
currently has the WGPU adapter only. Do not remove the guard or fall through to
WGPU: that would consume Loading state without a GLES2 world renderer.

The remaining independently reviewed passes are not safe to enable with the
current contracts:

- Daytime Frame field 22 (`skybox`) now draws the vanilla sky background and
  sunrise, followed by field-52 sun/moon. When `sky_blocked` is true, the
  runtime suppresses the sky background, End dome and celestial draw. The dark
  disc and night stars remain rejected; this does not complete the full sky.
- Frame field 48 (`lightning`) now has a bounded decoder and deterministic
  seeded mesh (224 quads per bolt), camera-relative f64 offsets and a classic
  `SRC_ALPHA/ONE` additive pass after additive entities. `Gles2GameBackend`
  records the live Improved Transparency and HDR settings and rejects either
  before sprite uploads or framebuffer clear, so this pass never silently
  substitutes classic blending for WGPU OIT or omits an HDR mark while HDR is
  selected. The GLES2 implementation remains SDR-only; the optional WGPU
  lightning alpha-mark replay and OIT path are not implemented.
- Entity overlay 34 (energy swirl) has per-quad packed atlas origin/extent and
  separate classic/OIT material behavior. The OIT selection state is likewise
  absent from Frame v1; do not infer classic mode from the vertices alone.
- Frame field 58 (`BorderDraw`) is not a line-list pass. Its bounded composite
  arena is decoded by the native Rust Frame consumer, including all 16 vertices,
  side indices and transforms; unique side IDs, aligned nested offsets, exact
  arena tails and finite floats are validated by Rust and C++. The draw pass is
  still unsupported: it needs the forcefield texture/mip chain and a dedicated
  border shader/pipeline. `Gles2LineRenderer` is not a substitute.
- Frame field 61 (End portal sprites) still needs the animated 15/16-layer
  portal material. Fields 47/53 clouds/stars, water-plane/reflection,
  screen/post effects and the remaining dynamic-light/resource-pack paths also
  retain dedicated resource or pass requirements.

The latest pushed native workflow compiles the Android ARMv7 GLES2 C++ library
and exact GLSL ES 1.00 shaders; the host workflow passes Frame v1 validator and
HUD CPU-adapter tests. These are not an Android Rust cdylib build, APK, or
Philips QM152E/Mali-450 gameplay test. The ARMv7/API-22 Rust/native target build
remains authorization-required, APK packaging and device testing remain
separate, and the Game handoff must stay fail-closed until the Overworld and
remaining Frame graph are implemented.

## 94. Vanilla sky, celestial bodies, night stars and dark disc (2026-12-14)

The sky background pass is now reachable for the supported daytime Overworld
case, and the vanilla night-stars and dark-disc passes are integrated through
Frame v1 fields 53 and 28. Frame `skybox` alone no longer rejects the transaction:
the preflight still respects `sky_blocked`. Frame v1 field 53 is decoded
into the exact vanilla star rotation and brightness, while the static mesh is
generated by the pinned upstream `stars::star_triangles()` implementation. The runtime prepares the exact
sky-background program before clear, draws the sky gradient/sunrise after clear,
then draws Frame field 52 through the existing validated overlay-2 celestial
renderer before terrain. This admits the vanilla sun/moon quads generated by
`Game::celestial_geometry`; the End sky dome and End flash continue through the
same shared celestial path. When Frame `sky_blocked` is true, the runtime skips
all sky/celestial draws and uses the frame clear color, matching upstream
`sky_visible` behavior.

The pass ordering is sky background → sun/moon (or End sky/flash) → stars → dark disc → terrain.
The star pass composes the same unjittered view-projection used by the GLES2 world
with the Frame sky rotation, uploads the deterministic radius-100 triangle mesh
once per EGL context, and draws with the upstream SRC_ALPHA/ONE RGB blend,
OVER alpha, `GL_ALWAYS`, no depth writes and no culling. CPU geometry survives
context loss and is uploaded again by the next context's first star frame.
The dark-disc shader is submitted as its own pass after stars, so it cannot
overwrite the celestial/star passes by being folded into the background draw.
At this 2026-12-14 snapshot, clouds and lightning had not yet been connected;
their later Runtime/Frame implementations are recorded in §§95–96. Water and
the remaining world graph stayed fail-closed. This is a partial vanilla sky
pass, not complete Overworld sky parity and not a playable Game backend. The
sky/stars fixtures assert that sky initialization precedes clear and that
the background, celestial, stars and dark-disc draws precede terrain. The complete API-22 diagnostic Python patcher/validator sequence was run
against a clean temporary copy of the pinned upstream source, including the
Game upload-policy helper, sky/stars passes, native-link checker and final
live-renderer integration gate; all Python steps passed. The workflow Cargo
tests were not run locally because this Windows environment has no Rust/Cargo
or C++ toolchain. That run
exposed and fixed a checker ordering bug: its first textual match for
`draw_celestial_batch` was the helper definition, not the Overworld draw call
after the sky background. The ARMv7 native C++/GLSL build passed on the pushed
stars revision. The API-22 full source integration job now runs on pushes to
`port/android-5-low-end` and can also be requested with `workflow_dispatch` and
`run_validation=true`, so the Game helper Cargo tests will be checked on the
next push. No Rust Android target build, APK packaging or device test was
performed.

## 95. Current Game adapter and full-range cloud integration (2026-12-14)

This section supersedes the cloud/adapter status in §94. The diagnostic
patcher chain now installs `Gles2GameBackend` as the object-safe
`GameRendererBackend` implementation. Runtime has concrete
`NativeTerrainStreamBackend` and `NativeLodStreamBackend` implementations; the
LOD adapter forwards the bounded queue, deferred removals, cutout-column
residency and fade/release behavior. Game's upload drain preserves rejected
mesh ownership and the untouched queue tail. This adapter exists in source,
but `Loading::finish` still does not transfer it into a live Game.

The cloud pass is now connected to Frame v1 field 47. Its decoder reads the
wire-format signed i64 tick and i32 range, validates the full 0..=128 Horizon
setting range, and rejects malformed dimensions and non-finite uniforms before
the frame clear. A compact `clouds::Gles2Mesh` mirrors upstream fast/fancy
geometry while storing only position and face shade. It counts emitted quads,
checks the 100,000-cell bound and uses fallible allocation before generating
vertices. The runtime no longer keeps a second expanded cloud staging vector.

The native cloud renderer accepts up to 2,400,216 vertices and splits the
geometry into 16,384-quad draws. Each batch uses local ushort indices
0..=65,535 and advances the vertex attribute base into the shared VBO. The
default cloud range of 128 chunks maps to radius 171 and 91,829 cells; the
Python arithmetic test checks that count, the conservative vertex bound and
the full/partial batch boundaries. Generated Rust tests compare compact fast
and fancy geometry with upstream `Mesh::prepare`, preserve a tick value that
cannot be represented exactly by f64, and reject invalid ranges/coordinates.

The cloud/adapter static checks now pass: Python syntax, the Game backend
patcher fixture, the cloud range/batch test, Game object/dispatch, terrain
upload, stream ownership, LOD/cutout and the live-renderer integration gate.
A separate read-only review found no remaining cloud geometry, allocation or
ushort-index issue. These results do not include Rust test execution, ARMv7
cross-compilation, native C++/GLSL compilation or device rendering.

The live frame remains intentionally fail-closed. The source now includes
selected clouds, weather, lightning and celestial/sky Runtime passes, but
water/underwater, complete entity material parity, generic particles, world
border, post effects and shader-pack custom stages still need GLES2 passes.
The final Loading-to-Game transfer must reuse the same EGL Runtime after world
atlas/HUD assets are initialized on the event thread. Do not remove the guard
or claim a playable Android 5 build until the remaining Frame graph and the
single-owner handoff are implemented and validated.

## 96. Current Runtime/Frame pass inventory and NativeActivity boundary (2026-12-17)

There are two separate GLES2 execution paths in this repository, and their
evidence must be reported independently:

- `tools/gles2-hud-prototype` is a standalone Android `NativeActivity`/EGL
  sample. Its native demo submits synthetic geometry; it does not receive
  Horizon `SectionMesh`, live Game entities or a Game `Frame`. Its surface,
  shader and native compile checks validate that sample and the device's
  GLES2 capabilities only.
- The generated Horizon source produced by `patches/horizon-078` contains a
  partial Runtime/Frame v1 path. `game/gles2_game_backend.rs` implements
  `GameRendererBackend::render_game_frame`,
  `game/gles2_game_runtime_adapter.rs` adapts the Game frame call to Runtime,
  and `gles2-native-build.py` validates and consumes the supported Frame data
  before issuing GLES2 draws. This source path is materially beyond the
  synthetic NativeActivity demo, but it is not yet installed in a live Game.

The current Runtime transaction performs preflight rejection before clearing
the framebuffer, validates/decodes Frame v1 and prepares bounded staging data
before drawing. Its current ordered path includes sky background and selected
celestials/End sky, opaque terrain, supported entity/material overlays and
glint, outline/debug, translucent terrain and particles, crumbling, clouds,
weather, lightning, see-through, a supported hand subset, crosshair and HUD,
then presentation. Clouds (Frame field 47), weather (fields 42/43), lightning
(field 48) and celestial/sky data (including fields 22, 52 and 53 where the
corresponding flags/materials permit) now have Runtime decoders/preparation or
draw calls. These are bounded, conditional implementations; they do not imply
full parity for the associated upstream systems. The operative preflight and
draw sequence is in `gles2-native-build.py` (`Runtime::render_terrain_and_hud`,
including the pre-clear rejection chain and ordered pass calls).

The ownership boundary is still blocking. `Gles2GameBackend` is generated as
an adapter over the event-thread Runtime, but it is not stored in the live
`Game` owner and the Runtime is not transferred from Loading into Game.
`renderer-loading-gles2.py` deliberately keeps `Loading::finish` fail-closed
while `self.gles2` is present. The static gate in
`tools/check_android5_live_renderer_integration.py` enforces that guard. Keep
this gate: removing it would consume Loading without installing a complete
GLES2 world backend. No playable Game integration follows from the presence
of the partial Runtime/Frame consumer.

Hardware evidence is also separate. The Philips QM152E has passed the GLES2
capability/probe suite described in the renderer plan, but that does not test
the generated Runtime transaction, its complete shader set, frame composition,
world assets or sustained gameplay. No Runtime/Frame visual validation on the
Mali-450, playable APK acceptance or full Android 5 gameplay test is established
by these source-level adapters and static checks.

Remaining blockers include full Frame-field disposition and parity, the unused
eye/eye-rotation/first-person camera inputs and complete projection parity,
unsupported water/underwater and portal/border paths,
remaining entity/hand materials, full dynamic/emissive lighting parity,
post-processing and shader-pack stages, plus the single-owner
Loading-to-Game Runtime handoff. Keep unsupported inputs rejected before
clear/present until each required pass has a validated implementation. Native
Activity synthetic rendering, source/host checks, ARMv7 linking and physical
device gameplay are separate validation stages.

## 97. Frame v1 camera/view/sky cross-language fixture (2026-12-17)

The host diagnostic now has a real Rust-to-C++ test path for Frame v1 fields
1–10. The generated Rust unit test constructs `crate::frame::Frame` from the
upstream contract, gives the camera and eye non-round F64 coordinates, assigns
distinct yaw/pitch/FOV and eye-rotation values, sets the first-person flag,
uses asymmetric column-major bob/spin matrices, and fills the 32 sky floats
with values 1 through 32. It calls the production `encode_frame` and
`FrameArena::new` path.

Under `PAVO_FRAME_V1_FIXTURE`, the test-only arena exporter writes the complete
descriptor metadata, all 71 field records (including offsets and byte lengths),
and the aligned arena storage. It iterates the safe `AlignedBytes` storage;
the exporter contains no unsafe code and is absent from non-test builds. The
host C++ runner reconstructs the descriptor and aligned payload pointers,
binds `FrameViewV1`, and compares typed reads for fields 1–10 bit-for-bit.
It also checks descriptor-count truncation, a truncated camera payload, and an
overflowing element count. The Android 5 diagnostic runs the Rust test with
the fixture environment variable, then compiles and executes this C++ runner
immediately afterward.

The patcher self-test keeps its small mock crate only for generator compile and
idempotence coverage; it explicitly removes `PAVO_FRAME_V1_FIXTURE` from its
Cargo subprocess environment, so the mock cannot become the cross-language
fixture source. The actual fixture is emitted only by the pinned upstream
crate's `crate::frame::Frame` test. This new CI path has not yet been executed
for the pending local changes. The shared Windows shell has no `python`
command on PATH, but static checks were run with the bundled Python runtime;
Cargo/Rust and C++ toolchains are not available locally. Treat the
cross-language proof as pending until the diagnostic workflow reports the Rust
test and C++ runner results for the new commit.

## 98. Frame v1 encoder peak-memory blocker (2026-12-17)

The production `encode_frame` path now has an allocation-free first pass:
`frame_layout_for_frame` fills a fixed `[FrameFieldLayout; 71]` stack array with
each field's element count, byte length and aligned offset. It sizes all five
nested payloads (HUD, clouds, lightning, border and post effects), validates
their nested count/length rules, and accounts for final arena alignment plus
the field and top-level descriptors against the 16 MiB cap before creating the
payload `Vec`s. The encoded `FrameArena` metadata is checked against that plan,
and composite size helpers are compared with the existing nested encoders.

This is only the sizing/preflight half, not the direct writer. The second pass
still builds the 71 `OwnedFrameField` payloads and nested temporary buffers;
`FrameArena::new` still allocates a second aligned arena and copies the bytes
while the source allocations remain live. The change therefore rejects
over-budget frames before payload allocation but does **not** yet reduce the
successful-frame peak-memory footprint or establish a 16 MiB peak-memory
guarantee. The next slice must write all 71 payloads directly into the one
preallocated aligned arena. Keep the legacy encoder as the byte-for-byte oracle
until all five composite layouts, exact-limit/reject-before-write behavior,
allocation failures and peak-requested-byte accounting are covered.

The shared Windows environment has Cargo/rustc 1.100.1 and Visual Studio's
linker, but no Windows SDK `kernel32.lib`; local Cargo host tests therefore
cannot link their build scripts. Use the Linux CI Rust jobs for compile/test
acceptance. Do not claim a Rust test result from the failed local attempt.

The Rust→C++ fixture now refers to the extracted CPU contract types at their
actual paths, `crate::frame::LightningInput` and `crate::frame::PackInputs`;
the patcher mock re-exports those same names.

## GameRendererBackend trait-slice correction (2026-12-20)

Runs 1820 and 1821 reached the Game backend consumer compile and failed in the
generated `game.rs` trait block. Replaying the exact ordered patchers against a
fresh clone of pinned Horizon commit `68a2c4dd1b9a9e511ad3758a79ab772b6f9e5b29`
isolated the source: `renderer-game-trait-object.py` inserted shader-pack
methods, then reused the old `trait_end` byte offset when adding debug
capabilities. When `recreate` already existed, that stale offset duplicated a
tail fragment from `queue_lods` after `upload_lods`, producing invalid Rust.

The patcher now re-finds the trait start/end immediately after shader-pack
method insertion, regardless of whether `recreate` needs insertion. Its
regression fixture asserts the complete `queue_lods`/`upload_lods` boundary,
rejects the orphaned tail, and runs `rustfmt` parsing on the generated trait
after both the first and idempotent second patcher pass. The workflow also
parse-checks the actual generated Game and GLES2 backend modules before Cargo.
The full pinned-source patcher chain through native LOD cutout now parses both
modules successfully. CI compile/test acceptance is still pending.

The same patcher now makes `shader_pack_inputs` own the selected pack name
(`active_pack(...).to_owned()`) before calling `all_sections_changed()`, and
passes `&picked` to `NativeShaders::picking`. This resolves the E0502 borrow
reported by run 1822 when the old borrowed name was used after mutating Game
section state. The patcher regression checks both ownership anchors and
parse-checks `shader_packs.rs`; the next CI run must confirm the Cargo borrow
checker result.

The Frame v1 generator output is committed as a port-owned generated file in
`upstream/horizon-078/`; it is not part of the official upstream commit tree.
Its source of truth is `renderer-frame-v1-abi.py` plus
`android5-frame-v1-wire-schema.json`, and the generated file must be refreshed
whenever either changes. The workflow independently applies the patcher to a
clean official upstream checkout and validates that generated output. This keeps vendor-tree identity intact.

## Migration source-map root selection (2026-12-20)

The migration source map describes the **clean pinned upstream checkout** at
`68a2c4dd1b9a9e511ad3758a79ab772b6f9e5b29`, before the ordered Android patchers
run. It must not be validated against `upstream/horizon-078/`, which is the
vendored port snapshot and includes additional port overlay files. Doing so
inflates recursive module counts and makes generated overlay files look like
upstream definitions.

The source map is restored to the clean upstream anchors: 324 Game feature
modules, 28 Android client modules and 188 render-crate modules; Frame,
BorderDraw, EntitySpan, lightning and PackInputs source markers remain at their
pre-patcher locations; Game caller evidence remains the direct WGPU calls that
the patchers are intended to route through backend-neutral APIs; and
`generated_targets` lists files absent from the clean source and created by the
patcher chain. The clean checkout tree is
`b7d09a67bb39b52ae14643e753e0982767c293a0`.

Run `tools/check_android5_audit_closure.py --upstream-root <clean-68a2c4d-checkout>`
for source-map closure, and run `tools/check_android5_vendor_source_integrity.py`
separately for the vendored port snapshot. Both pass locally. This is
inventory integrity only; the migration audit remains open and neither check
performs compilation.

## 99. Game framebuffer-size accessor migration (2026-12-17)

`renderer-game-screen-size.py` now routes Game-owned viewport reads through
`GameRendererBackend::screen_size`: capture, render dispatch, inventory and
creative hotkeys/clicks, inventory drag/target, Android touch `PhysicalSize`,
window-event cursor/title/book/sign/advancement/stats interactions, startup-menu
layout/drag, the four Game-owned Loading overlays, file-fixer cursor sizing,
the Game draw viewport, and the generic surface-size field in the control
diagnostic. The conversions preserve the existing
`Option` early returns, `[1, 1]` / `[1280, 720]` defaults, and window-size
fallbacks. `renderer-game-object.py` remains the owner of the WGPU adapter's
`Renderer::screen_size` implementation; this migration does not rewrite reads
inside that renderer owner.

The ordered workflow may first leave concrete `Renderer::screen_size()`
intermediates in Game methods after `renderer-game-dispatch.py` and
`renderer-game-object.py`. This patcher now accepts those exact intermediate
forms as well as pristine config reads and already-migrated trait calls, then
normalizes them to `GameRendererBackend::screen_size`. The generated
pre-screen-size integration tree was patched and passed the full checker.

The separate `Loading` owner remains isolated and unchanged. Also intentionally
unchanged are the Android surface telemetry field in `game/android_input.rs`,
`game/no_resources.rs`'s separate `Missing` renderer, and `game/packs.rs`'s
old-WGPU-renderer resize handoff. Other WGPU-only control diagnostics remain
owner-specific; only their generic surface-size field is neutralized. The
checker now rejects regressions at migrated parent and child callsites while
asserting those explicit exceptions and renderer-absent fallbacks. The patcher
fixture exercises pristine and ordered intermediate inputs, idempotence, and a
negative direct-read mutation. In `Game::handle_window_event`, the two cursor
`HudBatch` viewports are distinct callsites (the file-fixer path near upstream
line 17024 and the normal cursor path near 17303); both are migrated. The
audited backend-read total in that function is eight: Android touch
`PhysicalSize` 1, cursor `HudBatch` 2, title/book/sign maps 3, and
advancement/stats `map_or` fallbacks 2. The checker asserts each category and
the total, while the fixture verifies both pristine constructors, both migrated
constructors, the eight-read total, and fails when either cursor constructor is
regressed.
No workflow, Frame, Cloud or APK/ARM build is part of this block.

## 100. Frame v1 world-border composite decoding — initial state (2026-12-18)

Frame field 58 is now decoded from the exact native Frame v1 field view before
the partial GLES2 transaction can proceed. The decoder preserves the 16
five-float vertices, rebuilt flag, RGBA status color, three-component model
offset, texture scroll offset and ordered side IDs. It enforces the field ID,
wire type and 364-byte fixed stride; canonical absence/empty-side encodings;
finite float values; a maximum of four unique side IDs; an aligned nested
offset; and an exact arena tail with no ignored trailing bytes. The Rust ABI
validator and native C++ validator enforce the same side-count, alignment,
uniqueness and exact-tail rules.

The initial decoder-only state described above was superseded by section 101.

## 101. Frame v1 vanilla GLES2 world-border pass (2026-12-18)

Field 58 is now connected from the validated Frame v1 view through Runtime and
the native GLES2 owner. `Gles2GameBackend::initialize_world_assets` passes the
original `PackResources.forcefield` RGBA pixels and dimensions into Runtime.
Runtime validates the square power-of-two texture and exact byte length, builds
the exact `gfx::PreparedTextures` mip chain through the shared vanilla
`mipmap::generate` implementation (including transparent-pixel and linear-light
handling), retains that chain in `CachedAssets` under the texture recovery
budget, and recreates every native forcefield mip after EGL context loss. Both the
in-place context-generation recovery path and the surface-resume recovery path
restore the forcefield before committing the new context generation.

The dedicated `Gles2BorderRenderer` owns its GLSL ES 1.00 program, 16-vertex
dynamic VBO, static 24-index side EBO and forcefield texture. The texture uses
repeat wrapping, linear mipmapped minification and nearest magnification; each
level is uploaded from the exact precomputed vanilla mip chain rather than
driver-generated `glGenerateMipmap`. Border UVs span the full depth range, so
the shaders use matching fragment/vertex `highp` varyings; initialization queries
`GL_FRAGMENT_SHADER/GL_HIGH_FLOAT` and requires at least 20 precision bits and
the needed exponent range, failing closed when the driver cannot preserve the
repeat fraction at vanilla UV magnitudes. `prepare` uploads vertices
when Frame says `rebuilt` or when native VBO residency was lost. The draw uses camera-relative model offset,
the shared view-projection matrix and the animated texture offset. It applies
the pinned WGPU border state: reversed-Z `GEQUAL`, depth writes, no culling,
polygon offset 3/3, color blend `SRC_ALPHA, ONE`, alpha blend `ONE, ZERO`, and
all color channels writable. Each requested side is drawn in the exact Frame
side order. Native GL state is restored after the pass.

Runtime prepares the border VBO before `begin_frame` clears the surface and
draws it after rain/snow weather and before the see-through text pass. The
existing Game backend rejects OIT and HDR settings before entering Runtime, so
the border path cannot be submitted under unsupported OIT/HDR render targets.
The field58 unsupported gate has been removed only after texture initialization,
context recovery, pre-clear VBO preparation and ordered draw dispatch were
connected. Loading-to-Game remains guarded by the other outstanding Frame and
Game ownership prerequisites.

The ABI checker and live integration checker now assert the resource handoff,
vanilla mip generation, recovery path, GL owner/state restoration, build source
inclusion and pass order. The diagnostic workflow runs the generated Frame v1
Rust host tests, compiles both embedded border shaders with glslang, compiles the
border renderer as host C++ against GLES2 headers, and builds/runs the C++ Frame
validator fixtures. These checks are source/host validation only; they do not
establish an ARMv7/API-22 Rust build, APK, or Mali-450 visual result.

## Current ownership correction (2026-12-20)

An earlier ARMv7/API-22 GitHub compile exposed 78 `Game` callsites when the
owner was prematurely boxed; that result is historical and must not be treated
as the current consumer inventory. Diagnostics, shader-pack/native-shader
operations, frame submission, streaming and display/lifecycle calls now route
through `GameRendererBackend`. GLES2 rejects unsupported shader packs before
WGPU work. The `renderer-game-android-split.py` patcher selects a single-window
Android adapter and leaves the desktop WGPU split compositor unchanged.
`Game.renderer` remains `Option<Renderer>` until the remaining direct WGPU
consumers are migrated or desktop-gated. The first ARMv7/API-22 compile of a
boxed Android Game owner failed with 389 errors: 273 trait-dispatch failures on
`Box<dyn GameRendererBackend>`, plus direct WGPU field/method access across
gameplay, diagnostics, packs, settings and UI. The boxed-owner patcher was
removed from the active workflow; do not retry it until those consumers compile
against the backend contract. With the concrete owner restored, CI #1829 reduced
the native adapter compile to 8 errors, all from existing `queue_lods` methods
using the wrong one-parameter `Result<T>` alias. The LOD cutout patcher now
normalizes those signatures and avoids duplicate insertion; its local
idempotence fixture passes. `Loading::finish` continues to fail closed; the EGL
Runtime remains in Loading and no Runtime is handed to Game. Host and source
integration passed in CI #1829, while ARMv7/API-22 is pending the corrected LOD
patcher. No APK or device validation is claimed.

## Android5 sprite-policy fixture correction (2026-12-20)

Diagnostic runs 1818 and 1819 both passed the host audit/contract job and
reached the Android5 sprite/resource-pack policy step, where the test fixture
failed before the actual policy patcher ran. The fixture still expected the
pre-API22 `features = ... audio if legacy else []` line even though the API-22
bootstrap now enables `audio,android5-low-memory` for ARMv7. The failure was in
fixture preparation, not in the sprite policy implementation or Rust tests.

`tools/test_android5_sprite_policy_patcher.py` now recognizes the pristine,
API22-intermediate and final profile feature lines, normalizes its isolated
copy to the API22-intermediate state, then runs the actual sprite patcher and
its second-run byte-idempotence check. The exact workflow invocations of this
test and `tools/check_android5_sprite_memory.py` pass locally with Python 3.12.
The Rust sprite/resample tests after this workflow step were skipped in runs
1818/1819 and still require a fresh CI run. A local Windows Cargo attempt found
Visual Studio's `link.exe` but could not link host build scripts because the
Windows SDK `kernel32.lib` was unavailable (LNK1181); it is not a Rust test
result. No Android library build or device validation is claimed here.

## Boxed Android Game owner experiment (reverted 2026-12-20)

The target-specific owner experiment attempted to alias desktop Game to the
concrete WGPU `Renderer` and Android Game to `Box<dyn GameRendererBackend>`.
The first real ARMv7/API-22 compile exposed 389 errors. Most were trait method
dispatch failures on `Box<dyn GameRendererBackend>` and direct WGPU field/method
access across Game, controls, shader packs, settings and UI. The experiment was
removed from the active patcher chain rather than adding fake WGPU state or
blindly rewriting hundreds of callsites.

The current architecture keeps `Game.renderer: Option<Renderer>` concrete while
the remaining WGPU-only consumers are migrated or desktop-gated. The Android
single-window Split adapter remains active, as do shader-pack capability
rejections and the native Runtime/Frame work. Separate ARM compile errors in
the GLES2 adapter (Result signatures, required sprite-layout method, Frame/HUD
bridge, split options path and fog type conversion) are being corrected before
the next ARMv7 run. No APK or device validation is claimed.

## 102. Frame v1 field-44 terrain dynamic block lights (2026-12-20)

The pinned `terrain.wgsl::dynamic_block_light` evaluates at each terrain vertex
the maximum of `light.w - distance(position, light.xyz)` over the nearest-first
camera-relative field-44 list, then multiplies the resulting block-light level
by 16 before taking the maximum with packed block light. The GLES2 terrain
vertex shader now performs the same calculation using `u_dynamic_lights[16]`
and `u_dynamic_light_count`. `world_position - u_camera_position` is the same
camera-relative position passed to the WGPU shader; the result raises only the
block-light component, leaving sky light and the subsequent lightmap lookup
unchanged.

The Runtime validates the field-44 count, finite positions and integer levels
1..=15 before the lightmap update or `begin_frame`, then copies the records
into native fixed storage. The C++ setter repeats the count/pointer/finiteness/
level checks and commits only after the full list validates. Uniform uploads are revision-cached per
program and the arrays are reset on EGL context abandonment/release. The
direct-UV entity path explicitly skips the shader calculation because its
existing CPU converter already applies field 44; weather retains its CPU
per-vertex lightmap sampling so GLES2 vertex texture fetches are not required.

The shared vertex shader's declared uniform budget is 92 vectors (including
32 colored-light vectors, 16 dynamic-light vectors and the 32-entry emissive
table), below GLES2's guaranteed 128-vector minimum. The host C++ contract test
covers the 16-record maximum, invalid and non-finite inputs, transactional
rejection, max-not-sum attenuation, and the 16-units-per-level conversion. The
diagnostic shader checker also verifies the pinned WGPU formula, generated
Rust/FFI call order, cached uniform path and GLSL ES 1.00 source. The Windows
workspace has no local C++ compiler or glslang installation, so native test
execution and shader compilation remain CI checks rather than locally claimed
results.

## 103. ARMv7/API-22 library build and Frame weather fixture correction (2026-12-21)

GitHub Actions run #1953 (`50928480617`) compiled the pinned Horizon 0.7.8 Android native library successfully from repository commit `e98778cabeebd3780e416d936b86720b706692f1`. The build used Rust 1.95.0, NDK 27.2.12479018, `armv7-linux-androideabi`, Android API 22, and the `audio,android5-low-memory` feature set. `cargo build --lib --no-default-features` produced a 140,042,996-byte `libhorizon_android.so`. Inspection of the uploaded binary confirms ELF32, little-endian, ARM, EABI5, soft-float. Its SHA-256 is `7e3860b67d1402c0057f618b3935fae270936380de47e1dbad786ed6fe676434`.

Artifact `17493223089` was uploaded as `horizon-078-android5-armv7-api22-e98778cabeebd3780e416d936b86720b706692f1` (29,331,413-byte ZIP; SHA-256 `94e08e920cd675d2f90a2d7481c0e50bc24efa2d3da9b290f3e4e3dd9fad4051`). The artifact's build metadata explicitly records `apk_built=false` and `device_tested=false`. ELF `DT_NEEDED` inspection found `libc++_shared.so` in addition to Android system libraries; the first artifact contained only the game `.so`, so the workflow now stages the NDK's ARMv7 `libc++_shared.so` and checksums both files with relative paths. This corrects the native-library handoff package, not APK packaging.

The host audit job in #1953 failed only after the Rust Frame v1 fixture test passed, when the C++ `FrameViewV1` reader rejected field 42 with `InvalidCount`. The fixture incorrectly described a single 80-byte weather vertex; the Frame contract requires a complete four-vertex quad. Commit `5ce6b3a0b0f2d4fbbcb3ec6146b44c23f762c469` updates the fixture to assert four 80-byte records. Run #1954 (`50930134370`) for that commit was cancelled before jobs started; the corrected C++ readback still needs a fresh CI result. This is a fixture correction, not a production serializer change.

The successful ARMv7 build is limited to native-library compilation. It does not validate the cancelled commit, full GLES2 Frame pass parity, APK creation, Android 5.1 installation, or Mali-450 rendering. The Loading-to-Game transfer remains deferred and fail-closed while the master migration ledger still lists unsupported Frame families and Game consumers.
## 104. Corrected Frame v1 weather fixture passes the host audit (2026-12-22)

GitHub Actions run #1957 (`50930835597`) on commit `4d34b3a4b72ca13acfd301260762e660d2204715` passed the complete separate host-audit job. The generated Rust Frame v1 validator ran 62 tests with zero failures; the real upstream Frame encoder and direct arena writer remained byte-identical; the C++ `FrameViewV1` fixture accepted the Rust-produced packet and verified populated fields, including the corrected field-42 four-vertex weather quad. The aggregate allocation-budget test also passed, including the assertion that production `encode_frame_fields` does not allocate `OwnedFrameField` values per field. The host job passed its Frame schema/WGSL/ABI, patcher idempotence and C++ readback checks. This is host validation, not an Android build or device result.

The source-integration/optional ARMv7 job in the same run was still executing its world-border pass check when this note was written. Its later source integration, live-readiness report, ARMv7 library output and `libc++_shared.so` artifact must be recorded separately after completion. The migration-readiness gate remains open.
## 105. Full host/source integration and ARMv7 artifact pass (2026-12-22)

GitHub Actions run #1957 (`50930835597`) completed successfully on commit `4d34b3a4b72ca13acfd301260762e660d2204715`. The host-audit job passed 62 generated Rust Frame v1 tests, the real Rust direct-writer/C++ `FrameViewV1` readback, the corrected four-vertex field-42 weather fixture, aggregate allocation-budget tests, and the source/ABI/patcher checks. The source-integration job also passed the HUD/screen-effects compile, Frame field 58 world-border shader/host tests, Game WGPU consumer-boundary compile, EGL-generation VBO recovery tests, and the live integration audit stage. The ARMv7/API-22 native-library build and artifact upload both succeeded.

Artifact `17494239818` (`horizon-078-android5-armv7-api22-4d34b3a4b72ca13acfd301260762e660d2204715`) is 29,782,664 bytes, ZIP SHA-256 `81fbdd70e9236d4f9adf569b7624bdacba9ca9fa01594e753c4017b2f4b969a3`. It contains:

- `libhorizon_android.so`: 140,042,996 bytes; SHA-256 `b4a1aa5134fd3846527a50afd5fdccdfb2eaf813a0f11db74641960c1678d683`.
- `libc++_shared.so`: 1,301,936 bytes; SHA-256 `4df8b2e81690dd1393a94f65c18b41e5b91494b10b21415823a94ab6bb81018a`.

`readelf` confirms both are ELF32 little-endian ARM EABI5 soft-float. The game library's `DT_NEEDED` entries include `libc++_shared.so`, `libEGL.so`, `libGLESv2.so`, `libandroid.so`, `liblog.so`, `libdl.so`, `libm.so`, and `libc.so`; the packaged C++ runtime itself depends only on Android system `libc`, `libm`, and `libdl`. Build metadata records Horizon pin `68a2c4dd1b9a9e511ad3758a79ab772b6f9e5b29`, API 22, NDK 27.2.12479018, Rust 1.95.0, features `audio,android5-low-memory`, `apk_built=false`, and `device_tested=false`.

The live-readiness report still contains two checker false positives: it expects the older `audio`-only feature command and counts three ARMv7 condition occurrences although the current guarded workflow has five; it also mistakes the native-library `actions/upload-artifact@v4` step for a partial diagnostic-APK upload. A new workflow-contract helper and regression tests now correct both. The report also omits a real required Frame blocker: the GLES2 runtime still fail-closes `Frame.title` as `title panorama frames`. The four reported Loading/Runtime handoff blockers therefore do not authorize activating `renderer-loading-game-handoff.py`; the title panorama must be implemented and tested first. Keep that patcher deferred and preserve the one-owner EGL rule.

This run proves native-library compilation and packaging only. It does not prove APK creation, Android 5.1 installation, Mali-450 runtime rendering, 60 FPS, or complete menu/title parity.
## 106. Native GLES2 title panorama and Loading Frame.title pass (2026-12-22)

Implemented `gles2-title-panorama.py` after the vanilla sky-background patcher. The existing native cube-map shader/geometry is now exposed through three checked C ABI calls and owner-thread Rust `Backend` methods. `Runtime` retains the shared `Arc<Faces>` (no second CPU pixel copy), validates exactly six RGBA faces at no more than 256x256 (1.5 MiB), and tracks the EGL context generation. A recreated context reinitializes and reuploads the six faces before committing its generation; a failed upload leaves the title frame fail-closed before surface clear.

`Loading::set_ui` installs `bundle.panorama.clone()` on its EGL owner thread. Loading frames draw the panorama after black clear and before HUD, using the already-computed vanilla `frame.yaw` and 10-degree pitch. Game `Frame.title` now preflights the same resource/projection before clear and draws the cube before all world/HUD passes. Projection matches upstream `panorama.rs`: 85-degree FOV, near/far 0.05/10, X(pi) * X(pitch) * Y(yaw). The native upload preserves upstream cube face order `[1,3,5,4,0,2]`, vertical flip and Android 256px reduction. The GLES2 draw saves/restores the touched GL program, buffer, attribute, cube binding, active texture, depth/color masks, depth function and enable flags.

Added fail-closed source-contract tests and a generated-source checker; TDD was observed (the new contract failed on the pre-integration source, then passed after wiring). The patcher is applied after the sky pass and its generated Runtime/Game sources are checked by rustfmt in CI. The host C++ validation step now syntax-compiles both the sky/panorama renderer and native bridge with `-Wall -Wextra -Werror`.

This completes the title-panorama Frame family only. `renderer-loading-game-handoff.py` remains deferred: the remaining Frame families, Game consumer inventory, one-owner EGL transfer, desktop WGPU preservation and Android target compile must all pass before removing the Loading guard. No APK/device test or Mali-450 visual validation is claimed here.

## 107. Sky/title pass checker separation (2026-12-22)

The first integration run after the title-panorama commit stopped before the new title patcher: the existing sky checker counted `glDrawArrays` in the entire C++ source suffix, so it accidentally included the newly added title draw method in the vanilla sky draw's one-pass assertion. The checker now isolates `Gles2SkyBackground::draw` up to `initialize_title_panorama` and independently asserts exactly one draw call in `draw_title_panorama`. Both `gles2-sky-background-check.py` and `test_gles2_sky_background.py` pass locally; the title patcher is still separately checked for idempotence and the full source contract. No rendering code was changed for this correction.

## 108. Full ARMv7/API-22 source-chain validation after title pass (2026-12-22)

GitHub Actions run #1971 (`51022890561`), repository commit `65a359750a2f4facd053bf4dcc52468b5024389a`, completed successfully in both the host-audit and Android source-integration jobs. The Android job passed the complete configured patcher/checker chain, host Rust/C++/GLSL validations, and the explicitly gated cross-compile using Horizon `68a2c4dd1b9a9e511ad3758a79ab772b6f9e5b29`, Rust 1.95.0, NDK 27.2.12479018, `armv7-linux-androideabi`, and Android API 22 with `audio,android5-low-memory`.

The ARMv7 library build completed and uploaded artifact `17533610415` (29,782,667-byte ZIP; SHA-256 `3d94a21633feb61e3e07ba4dfb0f72de5499a7c2ad10bc7831c84044d2382ec3`). The artifact contains `libhorizon_android.so`, the required ARMv7 NDK `libc++_shared.so`, `SHA256SUMS.txt`, and `BUILD-INFO.txt`. The workflow log confirms the two native libraries were staged and both checksummed with relative paths. The build emitted 153 compiler warnings and no errors.

This validates the current native-library source and packaging boundary only. The artifact metadata explicitly says `apk_built=false` and `device_tested=false`; Android 5.1 installation, Mali-450 visual correctness, complete Frame pass parity, playable world entry, and the 60 FPS target remain unverified. The Loading-to-Game transfer patcher stays deferred and the Android world-entry guard stays active until the missing pass families and Game consumer inventory are closed.

## 109. Launcher-to-Game Runtime transfer and Release ARMv7 build (#1982, 2026-12-22)

GitHub Actions run #1982 (`51198382545`) on repository commit `79799b7def1f3c9e82f05519c153f628b4fd99c9` completed both jobs: host audit/contract 28/28 and Android API-22 source integration/build 79/79. The clean-source workflow now includes `renderer-loading-game-handoff.py`: Loading initializes the existing EGL Runtime, retains ownership until `start_game` returns, and transfers that same event-thread Runtime to Android Game's unique GLES2 backend. The desktop WGPU renderer remains concrete and separately owned. The patcher, ownership, thread-affinity and desktop-WGPU boundary checks passed.

Historical #1982 note: the optional live-renderer readiness report returned `BLOCKED` because `ANDROID5-GAME-BACKEND-ADAPTER-AUDIT.md` lacked its required `Explicitly not done` section. That audit section was added, and the subsequent #1991 live-renderer readiness check passed. Do not carry the #1982 documentation-only blocker forward as current status.

The release native-library build used Rust 1.95.0, NDK 27.2.12479018, API 22, target `armv7-linux-androideabi`, features `audio,android5-low-memory`, opt-level 3 and thin LTO. Artifact [17608511375](https://github.com/ale5is/pvz-port-c-unity/actions/runs/51198382545/artifacts/17608511375) contains `libhorizon_android.so`, `libc++_shared.so`, `SHA256SUMS.txt` and `BUILD-INFO.txt`; ZIP size 3,718,863 bytes, SHA-256 `b9ab9c078b66b4f0261542f41199f21231d8782d76afc6c4aa87ba189e674cac`. The metadata explicitly records `apk_built=false` and `device_tested=false`.

This supersedes the older statement in §108 that the Loading-to-Game patcher remains deferred. The source-level transfer is now installed and target-compiled; incomplete Frame materials/passes and unsupported features still fail closed. No APK, Android 5.1 device launch, Mali-450 visual comparison, 60 FPS, or memory/thermal acceptance is claimed.

## 110. Readiness and ARMv7/API-22 validation after Frame terrain bridge checks (#1984, 2026-12-23)

GitHub Actions run [#1984](https://github.com/ale5is/pvz-port-c-unity/actions/runs/51206708557), commit `60a4e8920edf198dd7929ab724af1c2a84da7420`, completed successfully: host audit/contract 28/28 and Android source-integration/ARMv7 job 79/79. The clean-source live GLES2 readiness check passed (step 66); Frame fields 44/45/46 terrain shader/native bridges passed (67); desktop WGPU consumer-boundary compile and section-upload tests passed (69); cloud VBO EGL-generation residency tests passed (70). Step 68 was skipped because readiness was green.

The ARMv7/API-22 release library build and upload succeeded using Rust 1.95.0, NDK 27.2.12479018, `armv7-linux-androideabi`, API 22 and `audio,android5-low-memory`. Artifact [17610058111](https://github.com/ale5is/pvz-port-c-unity/actions/runs/51206708557/artifacts/17610058111), `horizon-078-android5-armv7-api22-60a4e8920edf198dd7929ab724af1c2a84da7420`, is 3,718,857 bytes with uploaded ZIP SHA-256 `2571e69c5ff882b55e539a0d0c8e349d05460ec0b77e692e74b1234f665d434f`. It contains `libhorizon_android.so`, `libc++_shared.so`, `SHA256SUMS.txt` and `BUILD-INFO.txt`.

`BUILD-INFO.txt` records `apk_built=false` and `device_tested=false`. The run validates the native library and its generated-source/host contracts only. It does not validate APK packaging, Android 5.1 installation, Mali-450 rendering, complete Frame parity, memory/thermal behavior or the 60 FPS target. Unsupported Frame families remain fail-closed.

## 111. API-22 package metadata and manifest contract (#1985, 2026-12-23)

Commit `36ecc4699f2be39721fed3f02355082adc352ee4` corrects the generated Android manifest to require GLES2 (`0x00020000`), matching the integrated native renderer instead of requiring GLES3 or marking GLES2 optional. Commit `a0325b8f5ea2c7cb8eee8d31d3a3f10a6db6de5a` extends the patched-source checker to require that manifest, ARMv7 `minSdk 22`, and absence of API-26-only `DocumentsContract.Path`/`findDocumentPath` from `HorizonDocumentsProvider.java`.

GitHub Actions [#1985](https://github.com/ale5is/pvz-port-c-unity/actions/runs/51210196162) completed with host audit/contract 28/28 and Android API-22 source-integration job 73 successful steps, 6 intentionally skipped ARMv7 build steps, zero failures. It also passed the live GLES2 readiness gate, event-thread EGL Runtime handoff/lifecycle checks, Android Game backend, OpenSL ES, low-memory sprite policy, WGPU desktop boundary, Frame terrain bridge checks, sprite animation/decode budgets, camera/fog regressions, Game section-upload tests and cloud VBO EGL-generation tests. It was static-only: no ARMv7 rebuild, APK or device test.

Run #1987 replays the clean-upstream source integration and host audit with the strengthened manifest/package checker; its outcome is recorded after completion.

## 112. Clean-upstream verification of GLES2-required API-22 packaging (#1987, 2026-12-23)

GitHub Actions [#1987](https://github.com/ale5is/pvz-port-c-unity/actions/runs/51210875229) completed successfully: host audit/contract 28/28; Android API-22 source-integration 73 successful steps, 6 intentionally skipped ARMv7 build steps, zero failures. The clean-upstream patch chain validated the GLES2-required manifest, ARMv7 `minSdk 22`, and removal of API-26-only `DocumentsContract.Path`/`findDocumentPath`. The live GLES2 readiness gate, Frame fields 44/45/46 terrain bridge checks, desktop WGPU section-upload tests, and cloud VBO EGL-generation tests all passed.

This run was static-only and produced no artifact, APK or device result. The ARMv7/API-22 library remains the separately verified #1984 artifact [17610058111](https://github.com/ale5is/pvz-port-c-unity/actions/runs/51206708557/artifacts/17610058111). The manifest/minSdk correction is package metadata; it does not change the already-built native library. APK packaging remains manually gated, and Android 5.1/Mali-450 visual, lifecycle, memory/thermal and 60 FPS acceptance still requires physical-device testing.
