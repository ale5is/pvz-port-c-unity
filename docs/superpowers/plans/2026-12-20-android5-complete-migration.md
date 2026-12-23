# Horizon 0.7.8 Android 5.1 GLES2 Complete Migration Plan

> **For agentic workers:** Execute each workstream as a small, independently reviewed change. Follow `ANDROID5_CONTINUATION_RULES.md`, the pinned `upstream/horizon-078/AGENTS.md`, and the TDD/verification skills. Use the existing audit files as the source of exact callsites and ABI contracts.

**Goal:** Deliver a playable Horizon 0.7.8 Android 5.1 client on ARMv7/GLES2 while retaining the desktop WGPU renderer unchanged.

**Architecture:** Keep WGPU as the desktop renderer and add the independent native GLES2/EGL backend for Android. Share CPU-side frame, mesh, resource and gameplay contracts; keep backend-specific GPU resources and lifecycle ownership separate. The single-owner Loading → Game handoff is installed for the current supported baseline; each unsupported Frame family must still fail closed before framebuffer clear.

**Tech Stack:** Rust, C++17, Android NDK, API 22, ARMv7, EGL, OpenGL ES 2.0, GLSL ES 1.00, Python patchers/checkers, GitHub Actions.

**Spec:** `docs/superpowers/specs/2026-12-20-android5-complete-migration-design.md`

## Global Constraints

- Upstream source is exactly `68a2c4dd1b9a9e511ad3758a79ab772b6f9e5b29`.
- Android target is Android 5.1 / API 22 / `armeabi-v7a` / GLES2 / GLSL ES 1.00.
- Desktop keeps its WGPU renderer and existing behavior.
- Preserve 1280×720 output and the user's configured chunk distance; do not lower either to improve FPS.
- Low-effects mode is optional and explicit; normal mode does not silently remove effects.
- Keep the HUD/hotbar unchanged.
- No APK build or physical-device test without explicit authorization.
- Preserve the installed single-owner Loading → Game transfer; do not bypass per-frame fail-closed checks for unsupported Frame families, assets or consumers.
- Distinguish static checks, host tests, C++ compilation, Rust host compilation, ARMv7/API-22 library build, APK packaging and device testing.

## Review Focus

- A clean pinned source tree versus a source tree that already contains a later Android policy edit: patchers must reject unknown states and preserve intentional feature flags.
- A Frame field with a valid ABI descriptor but no native pass: reject before clear rather than silently omit it.
- A failed upload or context-generation change: retain the exact CPU source and retry without double-accounting or losing resources.
- A resource-pack reload that exceeds memory or fails halfway: retain the prior live pack and release staged allocations.
- Desktop-only diagnostics, shader packs, compositor and splitscreen paths reached from Android: reject or gate explicitly without changing WGPU desktop behavior.

---

## Workstream 0 — Reproducible patcher chain (completed; maintain on every change)

**Files:** `tools/android5_patch.py`, `tools/check_android5_platform_dependencies.py`, `tools/check_android5_opensl_audio.py`, `tools/test_android5_sprite_policy_patcher.py`, `patches/horizon-078/android-opensl-audio.py`, `patches/horizon-078/android5-sprite-policy.py`, `.github/workflows/pavohorizon-078-android22-diagnostic.yml`.

**Interfaces:** the API-22 bootstrap accepts the pinned source's original build-feature line or the exact already-configured ARMv7 `audio,android5-low-memory` line. The final Android build still enables the intended audio and low-memory features.

- [x] Identify the CI failure: the OpenSL checker replayed the API-22 bootstrap against a vendored `android_build.py` whose ARMv7 feature line already included `android5-low-memory`; the old anchor did not match.
- [x] Update the bootstrap to accept the exact target line without removing `android5-low-memory`.
- [x] Add a regression assertion that the ARMv7 feature line retains both `audio` and `android5-low-memory`.
- [x] Align the platform dependency checker with the exact ARMv7 feature set; keep its WGPU target-isolation and narrator checks intact.
- [x] Run Python syntax compilation for the modified scripts and replay the API-22 bootstrap against an isolated copy of the vendored source.
- [x] Replay API-22 bootstrap → platform dependency split → platform dependency checker in an isolated fixture; all checks pass.
- [x] Run `python3 tools/test_android5_opensl_audio_patcher.py` on Python 3.12; the isolated fixture reports pass and explicitly states that no Android compilation was performed.
- [x] Run `python3 tools/check_android5_opensl_audio.py`; API-22 bootstrap → platform dependency split → OpenSL patcher, CPAL target gating, mixer callback and idempotence/overwrite fixtures pass.
- [x] Identify the next CI failure in runs 1818 and 1819: `test_android5_sprite_policy_patcher.py` expected the old `audio` feature selection, but the API-22 bootstrap already supplies `audio,android5-low-memory`.
- [x] Normalize the sprite-policy test fixture from pristine, API22-intermediate or already-final feature state to the supported API22-intermediate state, then exercise the real sprite patcher migration and second-run idempotence.
- [x] Run `tools/test_android5_sprite_policy_patcher.py upstream/horizon-078`, then apply `android5-sprite-policy.py` to an isolated patched source copy and run `tools/check_android5_sprite_memory.py` against that copy; both pass without modifying the pinned vendor snapshot.
- [x] Python 3.12 syntax compilation passes for the sprite test, patcher and checker.
- [x] Run the Rust sprite decode/resample tests and terrain animation tracker tests in CI; run 1820 passed both plus the Frame v1 camera/fog regressions. The local Windows host Cargo attempt remains blocked by missing Windows SDK `kernel32.lib`.
- [x] Run the complete configured diagnostic patcher chain from a fresh copy of the pinned source and verify its patcher/checker stages, idempotence and negative fixtures. GitHub run #1982 passed the Android integration job 79/79; the non-blocking live-readiness report separately caught a missing audit heading, now corrected pending a fresh run.
- [x] Confirm the GitHub diagnostic workflow reaches the steps after OpenSL; run 1820 passed sprite policy, animation, decode/resample and Frame v1 regressions before exposing the later Game consumer compile failure.
- [x] Reproduce the Game consumer compile failure on a fresh pinned Horizon checkout; fix `renderer-game-trait-object.py` to recompute trait byte offsets after shader-pack method insertion.
- [x] Extend the trait-object patcher regression to assert intact `queue_lods`/`upload_lods` method boundaries and parse the generated Game Rust with `rustfmt` after both patcher passes.
- [x] Parse-check the actual Game and GLES2 backend files after the patcher in the diagnostic workflow; replay the pinned-source patcher chain through native LOD cutout locally and confirm both modules parse.
- [x] Fix the next Cargo error exposed by the corrected trait: own the selected shader-pack name before `all_sections_changed()` and pass `&picked` to `NativeShaders::picking`; extend the patcher regression and parse-check `shader_packs.rs`.
- [x] Verify the Game trait and shader-pack borrow fixes in CI; run #1832 compiled the Game WGPU consumer boundary and section-upload tests successfully.
- [x] Keep the migration source map anchored to the clean pinned upstream checkout, not the vendored port snapshot; restore the upstream callsite/type locations, 324/28/188 module counts and generated-target list.
- [x] Run `tools/check_android5_audit_closure.py --upstream-root <clean-68a2c4d-checkout>` and `tools/check_android5_vendor_source_integrity.py` separately; both pass while the migration audit correctly remains open.
- [x] Correct the Frame v1 compile-fixture stubs to mirror `crate::border_render::BorderTransforms` and the `crate::gfx::lightning::Bolt` re-export; local static/parser checks pass, pending CI Cargo verification.
- [x] Reproduce CI #1831's LOD queue patcher failure from a fresh pinned `68a2c4d` worktree; confirm the fresh `remove_column` method has no queue invalidation block at the queue-patcher stage.
- [x] Make `gles2-native-lod-queue.py` install the revision-conditional invalidation at the fresh-source commit point while extending the known older partial block; make its fixture self-contained for pre-queue and post-queue inputs.
- [x] Make `gles2-native-lod-cutout.py` preserve pending and in-flight byte/operation resets in both its replacement `remove_column` and `clear_lods` methods; add fixture and checker assertions for exactly one reset per counter.
- [x] Replay the ordered queue/cutout dependency chain from clean pinned upstream and run both queue and cutout idempotence fixtures plus the LOD backend checker; all pass locally.
- [x] Re-run the complete diagnostic patcher chain and obtain a post-fix GitHub host + ARMv7/API-22 CI result. GitHub run #1832 passed all patcher/source integration steps, host audit/contracts, Rust tests and the ARMv7/API-22 native-library build; no APK was produced. On the current Windows host, Cargo/rustc/rustfmt are available via the user Cargo bin path, but Cargo linking is blocked by missing Windows SDK `kernel32.lib`; NDK and GLSL compilers remain unavailable.

**Acceptance:** the OpenSL checker passes on the real workflow source root; the Android 5 bootstrap preserves the low-memory feature; desktop CPAL remains available off Android; OpenSL is selected only for Android; no ARMv7 build claim is made by a static-only run.

## Workstream 1 — Shared CPU contracts and Frame v1 completeness

**Primary audits:** `patches/horizon-078/ANDROID5-GLES2-MASTER-REPLACEMENT-AUDIT.md`, `patches/horizon-078/ANDROID5-GAME-FRAME-MIGRATION.md`, `patches/horizon-078/ANDROID5-GAME-BACKEND-ADAPTER-AUDIT.md`.

**Primary source areas:** `horizon-render-api`, `horizon-render-types`, `horizon-client-render/src/frame.rs`, Frame v1 encoder/arena patchers, `crates/horizon-android/gles2-native`.

- [ ] Reconcile the 71-field schema against the latest pinned-source producers and the current generated Rust/C++ descriptors.
- [ ] For each field, record producer → encoder → ABI descriptor → native decoder → consumer → pass → ordering → bounds → failure behavior.
- [x] Close Frame v1 field 19 cave culling end-to-end: retain SectionMesh visibility in the recovery cache, reuse Horizon's Occlusion graph, forward generation-checked Game updates, prepare sorted visible keys before clear, and apply the same key filter to opaque/translucent native terrain. The ABI checker and visible/hidden/all-visible C++ fixture contracts pass, and GitHub run #1832 compiled the ARMv7/API-22 library; device runtime behavior remains pending.
- [x] Implement Frame v1 field 46 emissive layers as a bounded fixed 32-record mapping. Preserve the upstream base/overlay lookup and solid/cutout fog blend, keep translucent terrain unchanged, validate count/stride/reserved words/layer bounds before clear, and add 0/1/32/33-record plus malformed-packet regressions. The existing 60-byte terrain VBO ABI is unchanged; fixed mapping storage performs no per-frame allocation and skips uniform uploads when unchanged.
- [x] Verify field 46 with CI host C++ contract tests, GLSL ES 1.00 link tests and ARMv7/API-22 native-library compilation. GitHub #1991 passed the host C++/GLSL contracts and the ARMv7/API-22 build; actual mask/fog appearance on Mali-450 Android 5.1 remains device acceptance work.
- [x] Restore terrain fog metric parity independently of field 46: one highp/mediump `vec2` varying carries upstream spherical and cylindrical camera-relative distances; solid, entity-shadow and translucent fragments use the corresponding fog range and upstream maximum. `tools/check_android5_terrain_fog_metrics.py` verifies the pinned WGSL contract, field-46 order, translucent exclusion and a numerical regression case.
- [x] Run the fog-metric checker against generated Android native source and compile/link embedded GLSL ES 1.00 variants in CI. GitHub run #1837 passed the spherical/cylindrical fog regression and colored-light/emissive shader links for highp/mediump and derivative/fallback variants. Mali-450 varying-limit/runtime verification remains pending.
- [x] Complete canonical camera, projection, eye, view, fog and dimension inputs from the actual Game Frame; remove caller-supplied substitute values. The Runtime decodes the validated Frame v1 fields and derives `gfx::View::screen`, camera-relative transforms, hand projection and fog from those inputs; duplicate external camera/MVP/fog/distance arguments are gone. Generated-source and ARMv7/API-22 checks passed in #1991.
- [x] Keep nested-span validation, finite-value validation, canonical BOOL32, arena preflight and borrowed-view lifetime checks paired between Rust and C++. The 71-field C++ `FrameViewV1` reader, Rust encoder/validator, byte-exact fixture and 62 generated Rust tests passed in #1991.
- [x] Add the first allocation-free sizing pass: a fixed 71-entry stack layout computes counts, lengths and aligned offsets for every field and all five nested composites, including descriptor and final-padding overhead, before any payload `Vec` is allocated.
- [x] Compare the planned layout against the legacy encoded `FrameArena` metadata and compare nested composite size formulas against their existing encoders; update the aggregate-budget regression to enforce preflight-before-payload-allocation.
- [x] Add `FrameArenaWriter` over the preflighted `FrameLayout`: allocate the final aligned arena and 71 descriptors once, consume one `OwnedFrameField` at a time into its fixed offset, and drop that payload immediately. Production no longer retains `Vec<OwnedFrameField>` or copies all 71 retained payloads into a second arena; only the current field payload remains alongside the final arena.
- [x] Compile and execute the generated Rust fixture for `FrameArenaWriter`; require byte-for-byte parity with `FrameArena::new`, pointer/offset verification, malformed-field rejection and idempotent patcher application. GitHub run `50775907540` passed the generated Rust Frame v1 test step, which exports a real upstream Frame through both the direct writer and legacy oracle and compares the complete fixture bytes; the following C++ `FrameViewV1` test reads the direct-writer fixture and validates its descriptors/payloads. The host job also passed the patcher idempotence and aggregate-budget checks.
- [x] Convert fixed-record encoders to write directly into destination slices and replace all five nested composite builders (HUD, clouds, lightning, border and post effects) with slice-backed nested writers, removing the per-field temporary Vecs from the production FrameArenaWriter path. The full generated-source Rust/C++ parity suite passed in #1991.
  - [x] Fixed-record direct-write slice: fields 1–28, 30–31, 36–38, 43, 53, 55, 57 and 59–70 now pass borrowed stack byte arrays (including zero-length optional slices) directly to `FrameArenaWriter`; no per-field `Vec` is constructed for these 49 fields on the production writer path. The legacy oracle retains its owned-byte adapter. The real byte-parity fixture includes populated optional fog/water/End-sky/stars/menu-blur records and nonzero weather time.
  - [x] Bounded lighting collections 44/45/46 encode into fixed stack buffers (256/512/512 bytes) under their existing 16/16/32-record caps, then write directly into the final arena. The real parity fixture includes one nonzero record in each collection. This completed the bounded-lighting portion; the 14 large record collections and five nested composites are covered by the following completed slices.
  - [x] Replace the 14 unbounded/large record collections with direct per-record writes into the preflighted final arena: fields 29, 32–34, 39–42, 49–52, 54 and 56. `FramePayloadWriter` writes through the aligned arena in bounded chunks without `unsafe` or a per-field `Vec`; production validation reads one record at a time into a fixed 200-byte stack buffer. The real Frame fixture populates all 14 fields; direct vertex/weather/screen encoders are compared with legacy bytes, and an aligned-chunk test checks neighbouring bytes.
  - [x] Field 48 lightning streams its 16-byte nested header and 32-byte bolt records directly into the final arena, with in-place header fixup, a 32-bolt cap, finite UV/position checks and exact parity against the legacy encoder.
  - [x] Field 58 border streams its 364-byte header and aligned side-index slice directly into the final arena; preflight rejects non-finite vertices/transforms and duplicate/out-of-range sides.
  - [x] Field 47 clouds streams its fixed 88-byte header and boolean bitmap into the final arena, with dimension/product/count preflight and finite UV/camera/partial-tick/color checks.
  - [x] Field 35 HUD streams vertices, RGBA patch data, patch descriptors and blend runs directly; preflight checks finite vertex/header values, patch dimensions and blend ranges. Field 71 post effects streams UTF-8 names and a separate reference table directly; preflight checks effect count/length and finite globals. The fixture contains nonzero data for all five composites and the C++ reader asserts their byte-exact headers, references and nested payloads. Run `50927127068` caught the quad-count contract in the test fixture (not production): vertex fields 39/40/49–52/54 need four-vertex quads. The fixture now uses four records and checks each. GitHub #1991 subsequently passed the generated Frame v1 Rust test group (62/62) and the Rust-produced Frame-to-C++ `FrameViewV1` byte-exact readback, including the direct composite payloads.
  - [x] GitHub run `50920165339` passed the fixed-field/present-optionals host Rust byte-parity fixture and C++ readback plus 73 executed API-22 integration steps (3 skipped; no ARMv7 build). Run `50921534787` passed bounded-lighting/reusable-scratch implementation, host audit and C++ readback; API-22 passed 73 executed steps (3 skipped). Runs `50924618219`, `50925918846`, `50926417326` and `50927127068` exposed and then corrected intermediate fixture/type/quad-count issues. The later #1991 run validates the complete direct-writer source chain and the Rust/C++ fixture; it does not establish all-field gameplay rendering parity.
- [x] Keep the legacy encoder as a test oracle while byte-exact differential tests cover all 71 fields and five composite layouts. GitHub #2006 host steps 21–23 passed the aggregate budget checker, generated Rust Frame v1 tests (largest-aligned/next-unit boundary, reject-before-write, exact payload request, injected pre-reservation failure and peak heap-request accounting), and the real Rust fixture through C++ `FrameViewV1`. The direct writer remains the production path; the legacy oracle remains test-only for regression comparison.
- [ ] Add one failing fixture for each uncovered field family before implementation; assert actual decoded/rendered behavior, not marker strings alone.
- [ ] Run `tools/test_android5_frame_v1_aggregate_budget.py`, generated `cargo test -p horizon-client-render --lib gles2_frame_v1::tests`, C++ `FrameViewV1` fixtures and clean-source patcher tests after each contract slice.
- [x] Extend the real Rust-produced Frame fixture with a non-empty field-46 record `[3, 9, 0, 0]`; the C++ `FrameViewV1` reader now verifies field ID 46's count, 16-byte stride and exact base/overlay/reserved bytes. The patcher fixture test checks both generated Rust and C++ fixture contracts.
- [x] Factor the fragment-highp atlas eligibility rule into a pure C++ helper and add host-contract cases for empty mappings, the exact 512 px boundary, either dimension above the boundary, invalid dimensions and highp-supported large atlases. The setter's decode → highp gate → change detection → state commit order is statically enforced.
- [x] Centralize GLSL ES 1.00 test-source preparation so colored-light/emissive link checks and the exact embedded-shader compiler inject `PAVO_FRAGMENT_HIGHP` into vertex and fragment stages after `#version`/extensions, and exercise highp/mediump plus derivative/fallback variants.
- [x] CI run #1837 (`50651570869`) passed the Rust-to-C++ Frame v1 fixture (step 23), colored-light/emissive GLSL ES 1.00 links across highp/mediump and derivative/fallback variants, the shader-contract unit test, and the spherical/cylindrical fog checker (step 63); the complete source integration continued through Game consumer compilation and cloud VBO context-generation tests (step 66).
- [x] Run the explicit ARMv7/API-22 native-library build after the live integration gate is closed. GitHub #1991 passed the live GLES2 readiness gate and compiled the ARMv7/API-22 native library; no APK was produced. Physical Mali-450 verification remains separate.
- [x] Re-run the explicitly requested ARMv7/API-22 library-only build with `[armv7-validation]`; the workflow checksums and uploads `libhorizon_android.so` with source/toolchain metadata as a GitHub artifact. #1995 uploaded artifact `17616447350` (its separate host job exposed a matcher issue corrected and passed in #1999); #1999 then passed both host and Android jobs and uploaded artifact `17617243407`. No APK or device test is implied.

**Acceptance:** every field is either consumed by its correct native pass or explicitly rejected before frame clear; no ABI pointer outlives its arena; WGPU uses the same CPU frame identity without importing GLES2 implementation details.

## Workstream 2 — GLES2 pass graph and vanilla rendering parity

**Primary audits:** master replacement audit §§20–22 and the current Game frame migration ledger.

**Primary source areas:** `patches/horizon-078/gles2-native-build.py`, `gles2-screen-pass.py`, `gles2-weather-pass-check.py`, native GLES2 renderer sources, generated Frame v1 consumers and GLSL ES 1.00 shaders.

- [ ] Freeze the pass graph and GL state contract: clear/depth, sky/background, celestial/stars, terrain, entities/block entities, weather/clouds/lightning, vanilla translucent water and underwater fog, optional water-plane reflection (fail-closed), hand/items, outlines, screen overlays, debug and HUD.
- [x] Connect the vanilla daytime Overworld sky/sun/moon/sunrise, title panorama, End sky/flash, night stars/dark disc, clouds and bounded SDR lightning passes. Title panorama retains the six shared cube faces, validates 6×RGBA faces at up to 256×256, tracks EGL context generation and reuploads after context recreation; failure remains pre-clear/fail-closed. Nether uses the upstream fog-colour clear (no skybox pass), preserves `nether_lighting` in entity shading and uses conservative fog-distance culling; it is not a missing sky pass. Custom shader-pack sky stages remain unsupported. The clean-source sky/panorama/stars/lightning steps and ARMv7/API-22 builds passed in #1991/#1999; visual parity still needs device reference scenes.
- [x] Vanilla water surfaces use the translucent terrain path, boat-water depth writes use the dedicated overlay-13 water-mask material, and underwater fog uses the same biome water-fog colour and `[-8, 96]` ranges as WGPU.
- [x] Keep optional shader-pack water-plane reflection fail-closed before clear; it remains unsupported until a bounded GLES2 mirror FBO/pass and its resource lifetime are implemented.
- [ ] Finish entity, block-entity, hand and held-item material groups, including supported glint/translucency; keep unsupported variants fail-closed.
- [x] Implement the Frame v1 field58 vanilla world-border pass with bounded pre-clear VBO preparation, retained forcefield mip resources, EGL context recovery and verified ordering after weather/before see-through text.
- [x] Implement the Frame v1 EnergySwirlLayer overlay 34 as a separate unlit ONE/ONE GLES2 pass. Preserve the packed atlas origin/size, validate the live shared-atlas rectangle before clear, sample repeated sprite UVs at texel centres, match vanilla 128/255 tint and fog, disable depth writes, and preserve lightning → swirl → ordinary-additive ordering. The vertex shader sources `v_glint_uv` from direct-UV attribute 7 (`a_opaque`), not attribute 6 (`a_material`). Local source-contract and crumbling regressions pass; Host C++ and GLSL ES 1.00 highp/mediump compilation pass in run #42 (`50667592814`). Diagnostic run #1848 stopped at audit-tool ordering and Lightning pass-order checks before ARMv7; both corrections now pass locally, and the next push triggers fresh ARMv7 validation.
- [x] Implement selection/high-contrast/debug outlines and the glowing-entity outline. Selection strokes preserve the upstream primary/secondary ordering and before/after-translucent placement; field 40 uses the dedicated GLES2 silhouette → Sobel → separable blur → blit pipeline, with two transactionally replaced RGBA8 targets, a 4-megapixel/16-MiB per-target cap, bounded quad input, pre-clear preparation and draw after hand/before crosshair. Host contract checks and the ARMv7 native-library build passed in #1991; visual parity still needs device reference testing.
- [x] Implement vanilla End portal overlays 9/10 and Frame v1 field-56 screen effects. Screen quads preserve the 200-byte ABI, alpha/vignette blend, nearest/linear and repeat/clamp sampling, shared HudAtlas ownership, hand → screen → crosshair → HUD order, and pre-clear fragment-precision capability validation.
- [ ] Implement post-processing and menu blur with their own render-target/shader pipelines; keep both fail-closed before clear until those resources and passes exist.
  - [x] Add `GameRendererBackend::supports_menu_blur`: WGPU preserves the existing blur/cache; GLES2 suppresses `menu_blur` and `menu_blur_cache` so menus continue rendering without requesting an unavailable target. The Loading-to-Game handoff is now enabled; this remains an explicit fallback gate, not a GLES2 blur implementation.
- [ ] Keep HDR, OIT and WGPU shader-pack custom stages unsupported until real GLES2 equivalents and their resource lifetimes exist.
- [ ] For each pass, add deterministic CPU fixtures, GLSL ES 1.00 compile/link checks, native C++ tests and visual reference scenes where possible.

**Acceptance:** no Frame field silently disappears; all accepted passes have verified shader, state, resource and ordering behavior; unsupported settings fail before clear/present.

## Workstream 3 — Game and Launcher integration

**Primary audits:** `ANDROID5-GAME-BACKEND-ADAPTER-AUDIT.md`, `ANDROID5_RENDERER_OWNERSHIP.md`, master replacement audit §§15 and 38–39.

**Primary source areas:** `renderer-game-trait-object.py`, `renderer-native-game-backend.py`, `renderer-game-dispatch.py`, `renderer-game-lifecycle.py`, `renderer-loading-gles2.py`, `launcher-gles2-ui.py`, `launcher-gles2-runtime-handoff.py`, `crates/horizon-client/src/game.rs` and `src/game/`.

- [x] Route shader-pack and native-shader operations through `GameRendererBackend`; GLES2 rejects unsupported pack operations before WGPU allocation/worker submission. The patcher regression and CI #1825 Game consumer compile pass.
- [x] Isolate the WGPU split-window compositor as desktop-only and provide Android's single-window `Split` adapter that delegates events to `Game` while preserving the shared HUD type. Local patcher and Rust parser checks pass; CI #1827 also passed the split adapter and Game consumer host compile.
- [x] Migrate `game/debug_lines.rs::debug_chunk_render_line` from the concrete `Renderer.drawn_sections` field to optional `RenderBackend::metrics(r).drawn_sections`; display `?` when GLES2 cannot report it. The dedicated patcher/checker fixture and idempotence test pass locally.
- [x] Route `game/saving.rs::render_closing_save` through the existing HUD-aware `GameRendererBackend::render_game_frame` contract, preserving framebuffer size, loading Frame, HUD batch/atlas, gamma and fullbright. The generic `RenderBackend::render_frame` is deliberately rejected by GLES2 without HUD resources; the dedicated fixture verifies the correct path and idempotence.
- [x] Migrate F3 System Specs adapter identity to a cheap `GameRendererBackend::system_info` snapshot. Preserve WGPU name/vendor/backend/device/driver/HDR formatting, report only known GPU/backend fields on GLES2, and avoid the allocator-heavy diagnostics snapshot in the per-frame overlay.
- [x] Route the separately requested Android performance context through `GameRendererBackend::diagnostics`, retaining WGPU wait/timestamp/stage/allocator telemetry while leaving unavailable GLES2 metrics absent. The patcher fixture and generated-source checker pass; Rustfmt parses Game, Android input and debug-key consumers.
- [x] Migrate standard F3 `Renderer.multi_draw` through `indirect_draws()` (WGPU bool preserved; unsupported GLES2 state displays `unknown`, not `naive`) and shader-pass timing through optional `shader_pass_times()`; query medians only while the standard debug overlay is enabled and never use allocator-heavy diagnostics for the overlay.
- [x] Route `Game::idle` detailed-GPU-timing enablement through `GameRendererBackend::set_detailed_gpu_timing`; WGPU still toggles its existing timestamp pool and GLES2 remains an explicit no-op without fabricating GPU timings.
- [x] Route the shader-pack reload dimension query through `GameRendererBackend::shader_pack_dimension`; WGPU forwards the installed dimension and GLES2 returns `None` while its existing unsupported shader-pack gate remains in force.
- [x] Route both shader-pack cleanup callsites through the existing `GameRendererBackend::drop_shader_packs`; WGPU still drops its pipelines, and GLES2's no-op remains behind the explicit unsupported-pack guard.
- [x] Route both post-install active shader-pack state checks through `GameRendererBackend::has_active_shader_pack`; WGPU preserves the current state and GLES2 returns `false` behind the existing unsupported-pack guard.
- [x] Migrate the Android SmartF3 duplicate: `smartf3_system` uses the cheap adapter identity, and `smartf3_rendering` uses the indirect-state and optional shader-timing capabilities. Both F3 patcher fixtures and generated-source checker assert no remaining direct `r.info`, `r.multi_draw` or `r.shader_pass_times()` access in those methods.
- [x] Exercise the actual clean-checkout first-install order by removing both renderer diagnostics structs from the fixture before running the patcher; install `GameRendererSystemInfo` before the trait anchor and `GameRendererDiagnostics` after it, then verify the second run is byte-identical. This fixes CI #1838 step 49.
- [ ] Finish the remaining direct WGPU Game consumers (agent/UI, settings, screenshot and render services) through backend-neutral capabilities or explicit desktop-only gates. F3 identity/telemetry, shader-pack operations, active frame/stream/entity/surface dispatch and the separate Android native backend slot are already migrated; keep the concrete WGPU sidecar for desktop and do not reintroduce the failed broad boxed-owner conversion.
- [x] Route animated block-entity tick enumeration and campfire particle extraction through `GameRendererBackend`'s allocation-free visitor on the active WGPU/GLES2 backend. Preserve the no-renderer server gateway ticker fallback; the WGPU sidecar is no longer required for these Game ticks. GitHub run #1991 passed the focused generated-source checks: animated ticks retain the no-backend server fallback, campfire particles visit resident block entities without a per-tick collection, and extraction uses the active backend including native GLES2.
- [x] Refresh the live-readiness checker against the current Frame/entity implementation: match the audited opaque/cutout/translucent terrain and additive-entity contract, use the shared entity-span rejection predicate and packed crumbling UV, verify EnergySwirl GL state/program selection, and preserve vanilla lightning → EnergySwirl → ordinary-additive ordering. The generated clean-source checker passed in GitHub #1991.
- [x] Preserve the concrete WGPU `Renderer` sidecar for desktop and use the separate event-thread native Game backend slot for Android; avoid the broad `Box<dyn GameRendererBackend>` owner experiment that produced 389 ARMv7 errors. The active backend slot and its generated-source checks passed the #1991 ARMv7/API-22 build.
- [x] Install the Android Loading-to-Game handoff patcher: preflight the Loading-owned EGL Runtime and assets in place, transfer that same Runtime once after `start_game` returns, and keep desktop WGPU construction/fallback separate. Ownership/order checks, live GLES2 readiness and ARMv7/API-22 native-library compilation passed in #1991. Actual world entry remains fail-closed for unsupported Frame families.
- [ ] Audit remaining Game callsites for direct WGPU field access (screen/world size, multi-draw, gamma/present mode) and route them through existing or narrowly added backend capabilities.
- [ ] Preserve desktop WGPU adapter behavior and run its regression tests after every migration slice.
- [x] Connect the actual Game Frame, world assets, HUD, textures, lightmap, forcefield and sprite animation to the GLES2 Runtime. Loading preflights the PackResources atlas, forcefield and animation clips on its existing EGL owner; the Runtime initializes the placeholder lightmap and replaces it from live Frame sky/gamma/darkness/vision before clear. Game submits the borrowed Frame and HUD atlas through the active GLES2 backend. Unsupported Frame families and second-generation atlas replacement still fail closed.
- [ ] Migrate normal world, world startup/open, pending entry, resource-pack reload, menu, screenshot and HUD paths.
- [x] Keep unsupported desktop-only features explicit on GLES2; no fake compositor, fake device or fabricated metrics. HDR/OIT, WGPU shader packs, post-processing, menu blur and shader-pack water reflection remain explicit capability/Frame gates.

**Acceptance:** Game host and ARMv7 compilation pass with all direct WGPU consumers migrated or desktop-gated; desktop retains the WGPU owner and Android uses the native backend through the object-safe contract, with one window and no WGPU-only shader-pack/compositor calls. The supported baseline may enter Game through the single-owner handoff; individual unsupported Frame requests remain fail-closed until their native pass exists.

## Workstream 4 — Streaming, LOD, resource packs and memory

**Primary audit:** `patches/horizon-078/ANDROID5-GAME-STREAMING-MIGRATION.md` and master replacement audit §§18–19, 22.

**Primary source areas:** `game-stream-upload-drain.py`, `android5-streaming-mailbox-budget.py`, `gles2-native-stream-adapter.py`, `gles2-native-lod-queue.py`, `gles2-native-lod-cutout.py`, `android5-sprite-policy.py`, terrain/atlas adapters and their tests.

- [ ] Preserve queue merge, stale/unloaded filtering, nearest-first ordering, frame budget and `Streaming::free` semantics.
- [ ] Verify generation-aware upload/delete, bounded queue admission, in-flight accounting, retry identity and retained CPU recovery data.
- [ ] Validate the new Android Mailbox → deferred → Game pending mesh reservation ledger, exact dropped-byte release and save/close worker-drain behavior. The patcher and host regressions are added locally; clean-source CI is pending.
- [ ] Connect complete-column layout/revision metadata and LOD queries to live Game dispatch.
- [ ] Complete atlas, texture, mip/sprite animation, font/model and resource-pack reload lifetimes.
- [ ] Make pack replacement transactional and prove rollback on decode, allocation, upload and context-loss failures.
- [ ] Track peak CPU, staging, atlas, GPU texture, VBO and FBO memory; tune allocations and worker scheduling without reducing output resolution or chunk distance.

**Acceptance:** no lost meshes or stale-generation uploads; queue saturation is bounded and retried when the queue drains, while individually oversized meshes are explicitly rejected before upload; failed pack reload retains the previous live pack; memory peaks are measured rather than inferred from isolated caps.

## Workstream 5 — EGL lifecycle and API-22 platform closure

**Primary audits:** `ANDROID5_RENDERER_OWNERSHIP.md`, `ANDROID5-EGL-LIFECYCLE-CONTRACT.md`, `ANDROID5-PLATFORM-AUDIO-INPUT-AUDIT.md`.

**Primary source areas:** `renderer-loading-gles2.py`, `launcher-gles2-runtime-handoff.py`, `gles2-native-build.py`, `android-api22-input.py`, `android-opensl-audio.py`, Android manifest/build scripts and NDK link configuration.

- [x] Prove the source-level single EGL Runtime owner across Launcher → Loading → Game and startup rollback. The active handoff/ownership checks and ARMv7/API-22 build passed in #1991; physical suspend/resume and context-loss behavior remain device acceptance work.
- [ ] Verify surface destruction/recreation, suspend/resume, context loss, generation invalidation and resource re-upload on the owning thread.
- [x] Implement API-22 permission, storage, WindowInsets, haptics, touch, gamepad and Back-key compatibility. The source patcher/checkers and API-22 integration build passed; physical device event/cancellation/reconnect behavior remains unverified.
- [x] Compile/link OpenSL ES and confirm the source-level mixer lifecycle, bounded queue-failure recovery and desktop CPAL target gating. The ARMv7/API-22 native-library build linked the Android backend; actual speaker playback, pause/resume and route recovery remain device acceptance work.
- [x] Remove Android runtime dependencies on unsupported API levels and isolate desktop GPU dependencies without changing desktop target features. The API-22 dependency and WGPU target-split checks passed in #1991.
- [x] Keep narrator and shader-pack features explicitly unavailable on Android until compatible implementations exist; the source checker enforces the fail-closed policy.

**Acceptance:** full Rust Android native library builds for ARMv7/API 22; native dependencies and ELF symbols meet API 22; no unsafe surface/context ownership; APK packaging remains a separate authorized stage.

## Workstream 6 — Acceptance, optimization and device validation

- [ ] Run the complete desktop WGPU regression suite and compare desktop behavior against the pre-port baseline.
- [ ] Run host Rust tests, C++ syntax/behavior tests, GLSL ES 1.00 compiler checks, patcher chain and static contract checkers.
- [x] Run the explicitly requested ARMv7/API-22 native-library build in CI and record source/toolchain/artifact metadata. GitHub #2007 built the ARMv7 shared library and uploaded artifact `17622554930` from source commit `4fdc3543252af7c95555808f2122b6916e179504`; no APK was built.
- [ ] Only after explicit authorization, package an APK and test installation/launch on Android 5.1.
- [ ] Only after explicit authorization, validate the Philips QM152E: launcher, world entry, terrain, entities, water, HUD, packs, audio, input, suspend/resume, context loss and long-session stability.
- [ ] Measure frame-time percentiles, CPU/GPU time where available, RSS/PSS, memory peaks, draw calls, uploads, thermals and sustained FPS at 1280×720 and the configured chunk distance.
- [ ] Tune batching, culling, queue scheduling, buffer reuse, shader complexity and optional low-effects settings. Do not lower resolution or chunk distance.

**Acceptance:** 60 FPS is reported only if sustained device measurements support it; every unavailable feature is listed; static CI, ARMv7 build, APK and device results remain separate.

---

## Integration policy

- Work on one bounded slice at a time; write the failing behavior test first, observe the expected failure, implement the smallest correction, rerun the focused test and relevant suite, then commit.
- Re-run the ordered patcher chain from a fresh copy of the exact pinned upstream source whenever a patcher or dependency changes.
- Keep the patcher map, workflow, source map, audit and migration status synchronized with interface or ordering changes.
- Integrate parallel work only after the shared interface and owner are stable; do not parallelize edits to the same patcher, Frame schema or pass-order file.
- Before each commit, inspect `git status`, `git diff --check`, the full diff and the expected branch HEAD. Use a compare-and-swap ref update when pushing through GitHub APIs.
