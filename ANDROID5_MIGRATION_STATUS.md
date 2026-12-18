# Android 5.1 GLES2 migration status

## Target and pinned source

- Repository: `ale5is/pvz-port-c-unity`
- Working branch: `port/android-5-low-end`
- Horizon source: `upstream/horizon-078`, pinned upstream commit `68a2c4dd1b9a9e511ad3758a79ab772b6f9e5b29`
- Target: Android 5.1 / API 22, `armeabi-v7a`, GLES2 and GLSL ES 1.00, including Mali-450-class hardware.
- Keep the HUD/hotbar unchanged; no hotbar redesign is part of this port.

## Completed and statically verified

- Native EGL ownership, suspend/resume, context generations, and retry-safe recovery.
- Rust/C++ GLES2 bridge and the 71-field Frame v1 ABI schema/descriptor validation.
- Terrain section upload, bounded LOD queues, cutout-column visibility, cave-occlusion handoff, retirement fades, and CPU recovery staging.
- Native sky background, celestial bodies/stars, weather, world border, and line/debug renderer integration.
- Shared HUD atlas patch upload, animated sprite blending, retry-safe animation state, and native HUD buffer limits.
- Backend-neutral Game service calls, object-safe `GameRendererBackend` ownership, WGPU fallback, and event-thread GLES2 Game adapter.
- Native GLES2 launcher pages and single-owner Launcher → Loading EGL Runtime transfer, including rollback on failed startup.
- Static integration and patcher tests listed in the diagnostic workflow pass.

## Still incomplete — do not remove the startup guard

`Loading::finish` deliberately remains fail-closed for the native GLES2 path. The launcher can transfer its EGL Runtime into Loading, but world entry is not yet enabled.

The GLES2 frame path still rejects unsupported Frame content rather than silently dropping it. Remaining work includes the full screen/post-effect and water passes, glowing/entity outline behavior, unsupported entity and hand material cases, shader-pack/colored-light paths, and any other fields/pass families not yet consumed by the native renderer. The 71-field ABI schema being validated does **not** mean all 71 fields are rendered.

### Screen pass audit (Frame v1 field 56)

- Field 56 is a stream of 200-byte `ScreenQuadV1` records: four 48-byte vertices followed by a blend tag (`0 = alpha`, `1 = vignette`) and sampling flags (`bit 0 = linear`, `bit 1 = clamp`). The serializer and validator already agree on this layout.
- Upstream `screen.wgsl` treats vertex positions as clip-space directly. `gfx.rs` draws one indexed quad per record after the first-person hand and before the debug crosshair/HUD, selecting one of eight blend/sampling pipeline variants.
- The existing native HUD renderer is not a drop-in consumer: its vertex shader converts pixel-space GUI coordinates, and its draw-run ABI does not carry per-quad sampling. Reusing it without a dedicated conversion/pass would change screen-effect placement or filtering.
- The next implementation should add a dedicated GLES2 screen pass using the shared entity atlas, preserve per-quad alpha/vignette blending and nearest/linear + repeat/clamp sampling, and match the upstream pass order. `post_effects` and menu blur remain independently fail-closed until their own pipeline exists.

Next work should audit each remaining Frame v1 field against its producer, decoder, native consumer, and pass order; add one complete pass at a time; and keep unsupported content fail-closed until parity is implemented. Remove the Loading guard only after the complete Frame graph and all Game/launcher consumers are migrated.

## Validation boundary

- Verified: static ABI, native-link, renderer-integration, LOD, HUD, launcher-handoff, and patcher/idempotence checks.
- Not claimed: Rust/NDK compilation, APK packaging, Android 5.1 installation, Mali-450 runtime behavior, or 60 FPS. Those have not been run in this migration slice.
- Follow `ANDROID5_CONTINUATION_RULES.md` and `upstream/horizon-078/AGENTS.md` before further changes.
