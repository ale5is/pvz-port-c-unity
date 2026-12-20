# Android 5.1 GLES2 migration status

## Target and pinned source

- Repository: `ale5is/pvz-port-c-unity`
- Working branch: `port/android-5-low-end`
- Horizon source: `upstream/horizon-078`, pinned upstream commit `68a2c4dd1b9a9e511ad3758a79ab772b6f9e5b29`
- Target: Android 5.1 / API 22, `armeabi-v7a`, GLES2 and GLSL ES 1.00, including Mali-450-class hardware.
- Keep the HUD/hotbar unchanged; no hotbar redesign is part of this port.
- Desktop keeps the existing WGPU renderer. Android GLES2 is an additive backend, not a replacement for WGPU.
- Performance target: 60 FPS at 1280×720 and the configured chunk distance. Do not lower either setting; an explicit optional low-effects mode is allowed.
- Master architecture: [`docs/superpowers/specs/2026-12-20-android5-complete-migration-design.md`](docs/superpowers/specs/2026-12-20-android5-complete-migration-design.md).
- Master workstream plan: [`docs/superpowers/plans/2026-12-20-android5-complete-migration.md`](docs/superpowers/plans/2026-12-20-android5-complete-migration.md).

## Completed and statically verified

- Native EGL ownership, suspend/resume, context generations, and retry-safe recovery.
- Rust/C++ GLES2 bridge and the 71-field Frame v1 ABI schema/descriptor validation.
- Terrain section upload, bounded LOD queues, cutout-column visibility, cave-occlusion handoff, retirement fades, and CPU recovery staging.
- Native sky background, celestial bodies/stars, weather, world border, and line/debug renderer integration.
- Shared HUD atlas patch upload, animated sprite blending, retry-safe animation state, and native HUD buffer limits.
- Backend-neutral Game service calls, object-safe `GameRendererBackend` contract, WGPU fallback, and staged event-thread GLES2 Game adapter. Shader-pack operations now dispatch through the contract: WGPU preserves its existing pipeline builder, while GLES2 rejects folder/native WGPU packs before allocation or worker submission. The native handoff is still guarded.
- WGPU-only control-socket A/B renderer controls dispatch through fallible backend capabilities; native GLES2 explicitly rejects unsupported controls without changing Game.renderer ownership.
- Native GLES2 launcher pages and single-owner Launcher → Loading EGL Runtime transfer, including rollback on failed startup.
- The partial Runtime decodes camera/projection, eye, fog and distance from the validated Frame v1 packet; `gfx::View::screen` is shared with WGPU, camera-relative section/LOD math remains f64 until the final shader coordinates, and the Runtime no longer accepts duplicate external camera/MVP/fog/distance arguments.
- The Frame v1 encoder now runs an allocation-free first pass over a fixed 71-entry stack layout, sizing every field and all five composite payloads and checking aligned storage plus descriptors against 16 MiB before payload `Vec` allocation. It verifies the legacy packet's field counts/lengths/offsets. The second pass still allocates the field Vecs and copies into the aligned arena; peak memory is not yet reduced.
- The API-22 bootstrap now preserves the ARMv7 `audio,android5-low-memory` feature set, and the platform-dependency checker requires both features while retaining its WGPU target-isolation checks.

## Still incomplete — do not remove the startup guard

`Loading::finish` deliberately remains fail-closed for the native GLES2 path. The launcher can transfer its EGL Runtime into Loading, but world entry is not yet enabled. `Game.renderer` remains a concrete WGPU owner because the remaining Game service consumers, desktop compositor/splitscreen and full asset/runtime handoff are not migrated.

The GLES2 frame path still rejects unsupported Frame content rather than silently dropping it. Frame v1 field 45 colored lights and field 56 screen quads now have native consumers. Remaining gaps include post-processing/menu blur, water, glowing/entity outline behavior, unsupported entity and hand material cases, custom shader-pack execution (GLES2 rejects WGPU shader packs before GPU work), desktop splitscreen's WGPU-only compositor/session path, and any other fields/pass families not yet consumed by the native renderer. The 71-field ABI schema being validated does **not** mean all 71 fields are rendered.

### Screen pass audit (Frame v1 field 56)

- Field 56 is a stream of 200-byte `ScreenQuadV1` records: four 48-byte vertices followed by a blend tag (`0 = alpha`, `1 = vignette`) and sampling flags (`bit 0 = linear`, `bit 1 = clamp`). The serializer and validator agree on this layout; the GLES2 consumer bounds it to 256 quads per frame before allocating.
- Upstream `screen.wgsl` treats vertex positions as clip-space directly. `gfx.rs` draws one indexed quad per record after the first-person hand and before the debug crosshair/HUD, selecting one of eight blend/sampling pipeline variants.
- The native HUD draw path remains pixel-space, so field 56 uses a separate clip-space screen shader/pass rather than being routed through HUD vertices or runs.
- The native screen pass consumes the exact 200-byte records after Rust/C++ Frame v1 validation, samples the resident **HudAtlas** uploaded by `pavo_gles2_hud_initialize`, and draws after the first-person hand but before debug crosshair/HUD. It preserves `rect` mapping, shader-side `fract` repeat, texel-centre clamp, nearest/linear filtering, alpha discard, and the vignette `ZERO, ONE_MINUS_SRC_COLOR` blend. It detects fragment `highp`; the mediump fallback is accepted only for atlases up to 512 px per side. It temporarily changes only the shared texture's filter and restores the texture parameters and GL state; it does not allocate a second atlas. A separate 50 KiB VBO is preallocated for at most 256 screen quads so the pass cannot overwrite the HUD renderer's own VBO.
- `post_effects` and menu blur remain independently fail-closed until their own render-target and shader pipelines exist.

Next work should audit each remaining Frame v1 field against its producer, decoder, native consumer, and pass order; add one complete pass at a time; and keep unsupported content fail-closed until parity is implemented. Remove the Loading guard only after the complete Frame graph and all Game/launcher consumers are migrated.

## Validation boundary

- Verified locally in this slice: Python 3.12 syntax checks; isolated API22 bootstrap → platform dependency split → dependency checker; OpenSL and sprite-policy regression bundles; `tools/test_android5_frame_v1_aggregate_budget.py` (which parses generated `rust_source()` in a temporary file); `tools/check_android5_frame_v1_abi.py`; `tools/test_android5_renderer_game_trait_object_patcher.py`; `tools/check_android5_audit_closure.py --upstream-root upstream/horizon-078`; `tools/check_android5_vendor_source_integrity.py`; and `rustfmt` parsing of the pinned-source Game/GLES2 patcher outputs. The Frame sizing pass has not yet completed its Cargo fixture test; CI is the compile/test gate.
- GitHub run `50572947969` (1817): the host audit/contract job passed; the source-integration job failed at the stale platform feature checker before OpenSL. Commit `fcf44f013b7356164621ced7768507333f6af4b2` fixes that checker.
- GitHub run `50573093010` (1818): host audit/contract job succeeded. Source integration failed at step 56 on the stale sprite fixture; commit `38e75dab44f5feb44029b71a2fb117e84954eb6d` corrects it.
- GitHub run `50573664044` (1819): host audit/contract job succeeded; source integration reproduced the same step-56 fixture failure. The fixture correction is included in #1820.
- GitHub run `50612283344` (1820), commit `38e75dab44f5feb44029b71a2fb117e84954eb6d`: host audit/contract job completed successfully. Source integration passed OpenSL, sprite/resource-pack policy, display scaling, EGL ownership, API22 input/permission/haptics, terrain animation, sprite decode/resampling and Frame v1 camera/fog regressions; it then failed at the Game consumer compile due to the malformed trait block described below. This run does not include the newer Frame sizing-pass commit.
- GitHub run `50613004914` (1821), commit `5fd27c07a93b...`: host audit job failed because the generated Frame module had been written into the immutable vendored snapshot, changing its pinned tree hash; the generated file has been restored and the static test now parses `rust_source()` in a temporary file. Source integration reached the Game consumer compile and exposed a stale trait-slice offset in `renderer-game-trait-object.py`; the patcher and tests now recompute the trait boundary and rustfmt-parse the generated source. The next CI run must verify both corrections.
- Reproduced the Game syntax failure by applying the ordered patcher chain to a fresh checkout of pinned Horizon `68a2c4d`; after the trait-boundary fix, `rustfmt` parses `game.rs` and `android/gles2_game_backend.rs` through the native LOD cutout patcher. This is a parser result, not a Cargo compile result.
- GitHub run `50614038743` (1822), commit `797ab5cacb18...`: host audit reached `tools/test_android5_frame_v1_abi_patcher.py` and failed because the fixture lacked the production `border_render::BorderTransforms` module and `gfx::lightning::Bolt` re-export. The fixture now mirrors both; a new CI run is required to verify the Rust compile/tests. The Android source job is at the terrain sprite-animation Rust test (step 58); Game consumer compile step 64 is still pending in this run.
- The Android job in #1822 subsequently passed sprite animation, sprite decode/resample and Frame v1 camera/fog tests, then reached step 64 and failed with E0502 in `game/shader_packs.rs`: `picked` borrowed `self.settings.mods` across `self.all_sections_changed()`. `renderer-game-trait-object.py` now converts the selection to an owned `String` and calls `NativeShaders::picking(&picked)`; its patcher regression and rustfmt checks pass locally. The correction is not yet in CI.
- GitHub run `50614713038` (1823), commit `cce90f1f5427...`: host audit failed because the source map was counted against the vendored port overlay (325 Game modules) instead of the clean upstream checkout (324). The source map has been restored to clean-upstream anchors/counts; a fresh local `68a2c4d` clone now passes audit closure. The Android source job is still running independently.
- The vendored source tree remains at its port-snapshot tree hash `99791165940dc4157de426276fa23320b59652ee`. The audit source map is anchored to clean upstream commit `68a2c4dd1b9a9e511ad3758a79ab772b6f9e5b29`, tree `b7d09a67bb39b52ae14643e753e0982767c293a0`; local `check_android5_audit_closure.py --upstream-root <clean clone>` and `check_android5_vendor_source_integrity.py` pass separately. Do not run source-map closure against the vendored overlay. The audit remains OPEN and no Android compilation is claimed.
- Local host `cargo test -p horizon-client-render --lib android5_ --locked` could not link its build scripts: Visual Studio's `link.exe` is present, but the installed Windows SDK libraries do not expose `kernel32.lib` to the linker (LNK1181). No Rust test result is claimed from that attempt; CI remains the verification path for the skipped sprite Rust tests.
- GitHub run `50523598754` completed successfully in the default `static-only` push mode: host audit/contract tests, generated Frame v1 Rust validator tests, C++ `FrameViewV1` fixture, HUD CPU adapter, Game WGPU-consumer boundary tests and cloud VBO generation tests all passed. This run did not cross-compile ARMv7.
- Commit `8306b0defb74cad0214606008193e18270674aa8` triggered the real NDK/API-22 ARMv7 native-library build. Run `50524108570` reached `armv7a-linux-androideabi22-clang++` and failed because `gles2_lightning_batch_contract.h` and `gles2_terrain_partition.h` were not copied into `crates/horizon-android/gles2-native`. The native-build patcher now copies both headers and tracks them in `build.rs`; the next tagged run must verify the fix before ARMv7 compilation is claimed.
- Not claimed: full current patcher-chain CI pass, ARMv7/API-22 native-library build, APK packaging, Android 5.1 installation, Mali-450 runtime behavior, or 60 FPS.
- Follow `ANDROID5_CONTINUATION_RULES.md` and `upstream/horizon-078/AGENTS.md` before further changes.
