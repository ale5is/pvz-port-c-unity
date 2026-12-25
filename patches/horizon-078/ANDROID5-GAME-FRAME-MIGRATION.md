# Android 5 GLES2: complete Game frame migration

Status as of 2026-12-24: **partial Frame v1 implementation, not yet playable or
device-validated**. Native GLES2 consumers cover terrain/LOD, sky/background,
six-face title panorama, End sky, sun/moon, stars/dark disc, weather/clouds/
lightning, the classic End-dragon additive eyes/rays, world border, selection/
glowing outlines, supported entity/block-entity material groups, selected
particles/hand materials, screen quads and HUD. The clean-source chain installs
the single-owner Launcher → Loading → Game EGL Runtime handoff. Historical
GitHub run #2031 passed host audit/contract (28/28), Android API-22 source
integration (79/79), the live GLES2 readiness gate and an ARMv7/API-22 native-
library build; that artifact does not validate the latest entity changes. Run
#2040 on `479dc2eadcf138bf4f63a8a01dcb6a70cee49fb3` stopped because the entity
overlay checker ran before the later patcher generated `gles2_game_backend.rs`;
the workflow now runs that checker immediately after the backend generator.
This ordering fix awaits a fresh clean-source run. This is not complete Frame
parity, APK installation, device playability or a 60 FPS result. Earlier runs
#1991/#1995/#1999 are historical.

The blanket Android `Loading::finish` rejection is no longer active. Loading
initializes the existing Runtime and world assets in place, retains it through
`start_game`, and transfers that same event-thread owner to Game exactly once.
Unsupported Frame families/settings still fail closed before framebuffer
clear. Desktop retains its concrete WGPU renderer/sidecar and split compositor;
Android uses the separate native GLES2 Game backend slot. Game entity and
block-entity extraction now shares the active backend, and the CPU frustum is
computed through `GameRendererBackend::camera_frustum` using the active physical
framebuffer aspect; this restores off-screen entity culling on Android while
preserving the same WGPU frustum math.

## Backend-neutral Game diagnostics (2026-12-19)

`GameRendererBackend` now exposes a `GameRendererDiagnostics` snapshot used by
`game/control.rs::control_status`. The WGPU adapter preserves its existing
adapter/vendor/driver/device, allocator, draw, section-memory and LOD values.
The GLES2 adapter reports its backend identity, framebuffer size and suspension
state through `RenderBackend`, while WGPU-only values remain unavailable rather
than being fabricated. Native LOD quad/level fields serialize as null when the
backend cannot report them; the no-renderer case retains its prior zero/empty
defaults. Shader-pack/native-shader operations already dispatch through
`GameRendererBackend` and GLES2 rejects them before WGPU work. The desktop WGPU
split compositor is isolated behind an Android single-window `Split` adapter.
The desktop path retains the concrete WGPU `Renderer` sidecar; Android's active
Game backend owns the event-thread GLES2 Runtime. The first Android boxed-owner
experiment produced 389 ARMv7 compile errors and remains reverted. The current
Loading-to-Game transfer preserves the single EGL owner; remaining fail-closed
behavior is per-frame rejection of unsupported materials/passes, not the old
blanket handoff guard.

The EGL surface-loss latch stays set across OS suspension in Loading, Game and
Launcher. Each owner clears it only after its existing Runtime resumes or its
backend surface is recreated and resized successfully. Launcher also suppresses
queued redraws, redraw scheduling and page drawing while the surface is lost;
failed GLES2 suspension/resume propagates to the app error/exit path. These are
source/CI contracts, not evidence of a successful Android device run.

Shader-pack execution is now an explicit `GameRendererBackend` capability:
WGPU reports support and GLES2 refuses it. A non-empty picked pack is rejected
before WGPU pack work; the unsupported path clears stale CPU `pack_ids`, drops
the pending pack job, and disables `shader_pack_lighting` (invalidating sections
when that flag changes) so a future backend switch cannot retain WGPU pack
state. It returns before `pack_inputs`, pack-atlas allocation or queue submission.
Native-pack polling is
rejected before fingerprinting, file reads, installation, LabPBR toggles or
resource reloads; option and failure paths also skip WGPU-only calls when the
backend refuses shader packs. Pack inputs, build context, install/drop and
native-shader operations now dispatch through the object-safe backend
capability. WGPU preserves its existing implementation; GLES2 returns
unsupported before WGPU work. Shader packs no longer require a concrete Game
renderer owner, although the desktop split compositor still does.

The Runtime now has a supported vanilla sky slice: daytime Overworld
sky/sunrise before Frame field-52 sun/moon, six-face title panorama, End sky and
flash, night stars, and the dark disc after stars. Sky-blocked/underwater frames
suppress the appropriate sky/celestial draws. Nether has no skybox pass upstream:
the frame clears to its resolved fog colour, preserves `nether_lighting` in
entity shading and uses conservative fog-distance culling. Custom shader-pack
sky stages remain unsupported; Nether visual parity on hardware is not
established.

## Frame data that must survive the backend switch

The Game backend must consume the actual frame built by Horizon. It must not
construct a substitute title/loading frame or silently omit optional-looking
inputs whose values affect world appearance.

| Frame input / subsystem | Required GLES2 behavior |
|---|---|
| camera, eye, yaw/pitch, FOV, first-person, bob and spin | Match world projection, view transform and held-item orientation |
| sky, skybox, end sky and sky sprite | Render the active dimension's sky and horizon transitions |
| fog, underwater, sky blocked, depth far | Match distance fog, water fog and dimension-specific visibility |
| terrain sections and LOD | Draw opaque and translucent meshes with depth, culling, atlas UVs, light and correct LOD fade |
| water plane and water surface | Preserve water height, tint, depth sorting and underwater state |
| entities and block entities | Preserve transforms, model/texture selection, animation, lighting and translucency |
| weather and weather time | Render rain/snow with the current world time and camera-relative placement |
| dynamic lights | Apply current light sources to entity vertices and rain/snow weather using the same frame's lightmap |
| clouds and lightning | Clouds use the compact upstream mesh and default 128-chunk range; Frame v1 field 48 drives seeded vanilla bolts through the additive GLES2 entity path. The classic Frame.additive End-dragon eyes/rays use overlay 2 and the fs_celestial-equivalent additive mode. Both paths are SDR-only; OIT/HDR settings are rejected before uploads or clear. |
| hand and held item | A constrained first-person hand/item pass now consumes Frame v1 fields 54/55 with the upstream hand FOV and bob; finish remaining materials/arm variants and reference validation |
| outline and selection | Preserve target block/entity outline, depth test and line width |
| screen effects and portal | Preserve hurt, fire, pumpkin, powder-snow, portal and other overlays |
| shaders and post effects | Either implement equivalent GLES2 passes or explicitly reject unsupported configurations; never silently claim parity |
| HUD | Draw the actual live HUD batch after the world passes, with correct scaling and safe-area dimensions |

The table is a migration checklist, not evidence that these passes currently
exist in GLES2. A missing implementation must remain a visible blocker. The
first-person hand row is now partially implemented: supported vanilla entity
and item-glint overlays are drawn from the validated field-54 vertex stream;
unknown overlays and reserved layer bits still fail closed before the
surface clear; the native backend rejects HDR/OIT settings, while tier/OIT
metadata on supported entity/additive slices is inert in SDR. Vanilla light-giving particle quads on overlays 0/15 retain
their HDR-tier hint and render as ordinary SDR particles; no HDR emission is
claimed.

The remaining preflight guards are capability-specific, not terrain fields 19
or 70:

- Active shader-pack inputs and `entity_spans` are rejected because the GLES2
  shader-pack material/shadow stages are absent. `Frame::shadow_only` is inert
  for vanilla when no native pack shadow pass is active; active pack inputs still
  fail closed at the `field57` capability gate.
- Non-empty `post_effects` remain rejected until their render-target chain exists
  in GLES2. Game now gates `menu_blur` and `menu_blur_cache` through
  `GameRendererBackend::supports_menu_blur`: WGPU keeps the existing blur, while
  GLES2 submits neither request and continues drawing the world behind menus.
  The Runtime still fails closed if a non-empty blur request reaches it anyway.
  This is a fallback gate, not a GLES2 blur implementation; the Loading-to-Game
  handoff is active, but post effects/blur remain unsupported.
- A present `water_plane` is rejected; the pinned producer requests it only for
  a shader-pack water mirror, which is already outside the supported path.
- Vanilla title panorama frames are admitted through the dedicated six-face
  GLES2 background pass with generation-aware resource reupload; custom
  shader-pack panorama remains unsupported. Vanilla End portal/gateway overlays 9/10 are admitted through
  the dedicated animated 15/16-layer portal shader, with atlas rectangles,
  precision limits, quad layout and shader time validated before clear.

Frame v1 field 19 (`cave_culling`) is implemented by retaining
`SectionMesh.visibility`, updating Horizon's `Occlusion` graph, and preparing
the visible section-key set before clear. Field 70 (`chunk_fade`) is consumed
as the per-section fade-in duration; it remains distinct from distant-LOD
retirement fade. See the field-19 section and terrain fade contract below.

The native fog/section-distance helper receives `Frame::title` through Frame v1
field 20 (`BOOL32`) rather than reading the original Rust `Frame` inside the
render transaction. The title flag is consumed by the dedicated panorama pass;
invalid/missing panorama resources fail before framebuffer clear.

These guards are safety checks, not implementations. They must be removed only
after the matching native passes consume the real frame data and have regression
coverage.

## Terrain opaque and cutout batches

The native section path now carries three CPU/GPU batches: opaque solid quads,
alpha-tested cutout solid quads, and translucent quads. Horizon's four-vertex
quads are expanded to six GLES2 triangle vertices before partitioning. The
existing solid-range payload begins with a two-word marker (`u32::MAX`, then a
partition-safe flag) so the native adapter knows whether the pinned `Sides`
metadata permits two solid passes. The flag is set only when `Sides` reports a
safe split and its opaque ranges form a contiguous prefix before cutout ranges.
This matters because Horizon's overlap proof can fall back to legacy ordering;
those meshes must keep one ordered solid batch. A flagged mesh whose vertices
are not actually grouped, or whose side range crosses the partition boundary,
fails the upload before replacing resident buffers.

For safe grouped sections, the adapter stores separate opaque and cutout VBOs
and rebases cutout side ranges to the cutout buffer. `draw_sections` submits the
no-discard opaque shader first, the alpha-tested cutout shader second, then the
translucent batch in its later phase. Both solid phases use reversed-Z
`GEQUAL`, depth writes, back-face culling and no blending. The translucent
phase uses back-face culling, `GEQUAL`, depth writes and Horizon's alpha blend.
These states match the pinned `gfx.rs` terrain pipelines, including WGPU alpha blending (source-alpha RGB and one/one-minus-source-alpha alpha factors). Far LOD uploads retain the single solid batch path. When any LOD is visible, native dispatch disables the material split globally and submits each partitioned section's opaque and cutout buffers adjacent with the same alpha-tested shader, in coarse-to-near section order. Without visible LODs, it follows WGPU `[Part::Opaque, Part::Cutout, Part::All]`: stable grouped sections use global opaque then cutout phases, fading grouped sections submit both buffers adjacent with the `Part::All` shader during the cutout phase, and interleaved/unsafe legacy sections remain last. New sections begin the WGPU section fade-in only when the native LOD cache is non-empty; reuploads preserve both the original fade-in origin and `section_uploaded` timestamp instead of restarting either fade. The `Frame::chunk_fade` per-section visibility ramp remains separate from the independent distant-LOD retirement fade. Regression coverage exercises grouped partitions, fade-in/fade-out/visible-LOD draw modes, interleaved legacy fallback, malformed per-quad markers, cutout-only geometry, and range rebasing or rejection at the boundary. This closes the native section's opaque/cutout
partition and LOD-fade phase gap; cave visibility, water mirror, OIT/HDR and
the other guarded frame passes remain separate work.

## Entity adapter gaps that must not be mistaken for parity

The transient GLES2 entity adapter has one verified material-data correction and several remaining parity gaps:

- **Entity HDR tier is preserved independently from vertex-colour alpha.** The pinned `entity.wgsl` extracts it from `(overlay >> 16) & 0xff` in `vs_entity`; the low 16 bits select the overlay. The GLES2 ABI carries both values in adjacent floats. Horizon does not add emissive RGB in this entity shader: `fs_hdr_mark` runs after entity rendering, discards tier 0 and transparent texels, and writes only the framebuffer alpha marker `0.7 * (4 - min(tier, 4)) / 4`. A correct GLES2 port therefore needs the corresponding alpha-only framebuffer pass and compatible HDR resolve; treating this as an additive colour pass is incorrect. In the pinned renderer, `hdr_mark_pipeline` replays the same entity indices after the colour draw, uses `fs_hdr_mark`, `BlendState::REPLACE`, `ColorWrites::ALPHA`, and the entity depth comparison `GreaterEqual`; lightning has a separate mark pipeline with the same alpha-only replacement mask. This is distinct from `gfx/hdr.rs`'s UI alpha-clear and hand-alpha-scale pipelines, which use `fs_clear_alpha` and their own blend behavior. The GLES2 port must preserve the entity mark's depth-tested replay and alpha replacement rather than borrowing the hand's constant-alpha blend. The current GLES2 material pass deliberately does not derive emission from entity alpha or apply terrain emission to direct-UV entities.
- **The source glint UV, overlay id and packed HDR tier now cross the Rust/C++ vertex ABI.** The entity vertex is 60 bytes: attribute 6 reads the adjacent `opaque_layer` and `entity_tier` floats as a vec2, while attribute 7 carries `glint_uv`. This preserves the low 16-bit overlay and bits 16..23 tier from `Vertex::layer` without exceeding GLES2's eight guaranteed attributes. Terrain draws continue to interpret attribute 6/7 through their terrain-specific data path.
- **The entity overlay/HDR varying now has a consistent GLES2 type.** The vertex shader and both fragment shaders exchange a `vec2`, and fragment logic reads the overlay from `.x`; the previous scalar/vector mismatch could prevent shader linking. Entity material shading no longer derives emission from vertex-colour alpha flags or applies terrain emission to direct-UV entity draws. `entity_tier` is consumed by the dedicated End sky/flash celestial shader only; the generic entity framebuffer-alpha HDR mark and HDR resolve are still missing.
- The upstream glint path is two distinct cases, not one generic tint: overlays 7, 8 and 33 sample the repeating item-glint texture at `Vertex::glint_uv`; overlay 36 samples the separate repeating armour-glint texture after `armor_glint_uv`. That armour transform scales model UVs by `0.16`, rotates them by `0.17453292` radians (10 degrees), then subtracts `(ticks % 110000) / 110000` from U and adds `(ticks % 30000) / 30000` to V. `ticks` is the `globals.time.w` glint clock, whose common period is 330000. The GLES2 bridge computes both normalized scroll offsets on the CPU before uniform upload, keeping shader inputs within `[0, 1]` even on devices that provide only the GLES2-minimum `mediump` fragment precision. Both paths use `glint_over`: with `g = globals.fog_ends.w * sampled_glint`, output RGB is `base.rgb + g.rgb * g.rgb` and output alpha is `max(base.a, globals.fog_ends.w)`. The GLES2 runtime now exports and owns both HUD atlas textures: repeating item glint (`atlas.glint`) and repeating armour glint (`atlas.glint_armor`). `Backend::ensure_hud_initialized` uploads both before any entity draw; the bridge passes their texture names plus `Frame::glint_alpha` and `Frame::glint_ticks` to the entity renderer. Item overlays 7/8/33 sample unit 2 at `Vertex::glint_uv`; armour overlay 36 samples unit 3 after the exact upstream 0.16 scale, 10-degree rotation and independent U/V scroll periods. TerrainDrawBindings saves/restores units 2 and 3. `Gles2HudRenderer` remains the sole owner of both textures and invalidates both on EGL context loss.
- Item glint is rendered for default-material overlays 7/8 and translucent-item overlay 33; armour glint is rendered for default-material overlay 36. Both use Horizon's `glint_over` RGB/alpha composition, with overlay 36 using the separate armour texture and animated UV transform.
- The converter preserves all four packed normal components through the direct-UV attributes, applying WGPU-compatible Snorm8x4 clamping (-128 maps to -1.0). The GLES2 vertex stage consumes them to produce per-vertex front/back colours and a flat-per-quad cull flag. These colour/normal varyings use highp when fragment high precision is available and fall back to mediump on GLES2 devices without it. The fragment stage only selects those colours and applies culling; it does not reinterpret or relight normals.

- **Frame field 39 entity face-normal parity:** direct-UV attribute slots 2/3 carry Vertex::normal.xy/zw into the vertex stage. It computes front and back vertex colours per vertex using the two-cardinal-light minecraft_mix_light factor with a 0.4 ambient floor; negative normal.w shades the back colour with the opposite normal. It repurposes the atlas varyings only for direct-UV draws to carry back RGB and a cull flag; the fragment stage selects front/back with gl_FrontFacing and discards back faces for the CULL_BACK marker after alpha testing and before OverlayTexture/lightmap. The native preflight enforces a uniform cull class across each quad to reproduce WGSL's flat Out.cull interpolation while still allowing per-vertex lighting normals. The fragment stage only selects the precomputed front/back colours and applies the flat cull discard; it does not reinterpret or relight normals. No global GL culling state is enabled. Host checks compare the policy to pinned WGSL, test packed-byte and quad-cull invariants, and compile the actual GLES2 shaders. This closes only the face-normal/culling part of vanilla field 39; complete entity material/group parity remains incomplete.
- **Overlay 14 entity-shadow opacity:** the GLES2 shadow fragment now multiplies atlas alpha by the interpolated vertex alpha, matching the pinned WGPU shadow_color path. It no longer resets direct-UV vertex alpha to 1.0, preserving per-block shadow opacity; this does not imply full shadow/material parity.
- **Upstream glint/HDR contract cross-check:** overlay 36 transforms model UVs with the `globals.time.w` scroll clock; Both pass through `glint_over`, which squares the alpha-scaled sample's RGB contribution. `Gles2HudRenderer` owns separate repeating item and armour glint textures; `gles2_hud::prepare` exports both `atlas.glint` and `atlas.glint_armor` through the HUD C ABI, and `glint_armor_texture_` is invalidated on EGL context abandonment. `TerrainDrawBindings` saves/restores units 2 and 3. The upstream entity HDR mark is exactly `0.7 * f32(4u - min(in.tier, 4u)) / 4.0`; it is an alpha-only mark pass, not RGB emission, and remains unsupported in this GLES2 frame.
- The pinned `Frame` also carries `glint_alpha` (accessibility glint strength), `glint_ticks` (the armour-glint scroll clock), `colored_lights`, and `emissive_layers`. The native entity ABI consumes `glint_alpha` for item overlays 7/8/33 and armour overlay 36, plus `glint_ticks` for the armour scroll transform. Field 45 colored lights are decoded before frame clear and applied by terrain and the currently admitted lit entity-batch shaders, including the dedicated overlay-14 shadow shader; this does not imply full entity material or opaque/cutout parity. The shadow pass retains its separate silhouette, depth and blend semantics. Field 46 now has a bounded 32-record path: sorted base/overlay pairs are decoded into fixed Rust storage, checked for canonical type/stride/reserved words and 15-bit layer IDs, then validated against the live packed-atlas layer count by the native setter before an atomic fixed-array commit. Cached vertex uniforms resolve the base sprite from its existing atlas origin and apply the overlay mask RGB by mask alpha to solid/cutout terrain before fog, matching `solid_finish`; translucent terrain deliberately bypasses it. No terrain VBO attribute or stride changed, and unchanged mappings do not trigger another uniform upload.
- **EnergySwirlLayer overlay 34 now has a dedicated Frame v1 consumer and GLES2 pass.** The Rust preflight validates four-vertex quads, consistent overlay/reserved bits, zero normals, equal packed `Vertex::light` origin and `Vertex::color` extent, finite UVs and live-atlas bounds before clear. The converter preserves those two packed u16 pairs without treating them as light/tint, and routes the origin through direct-UV attribute 7 (`a_opaque`); attribute 6 (`a_material`) remains overlay/tier. The native renderer rejects mixed materials and out-of-atlas rectangles, requires fragment highp or an atlas no larger than 512×512, then samples the repeated sprite at texel centres with vanilla alpha cutoff, 128/255 RGB scaling and spherical/cylindrical fog. It uses ONE/ONE additive blending, reversed-Z `GEQUAL`, no culling and no depth writes, ordered after lightning and before generic additive entities. The source checker and CPU packed-rectangle/UV fixtures pass; host C++ and GLSL ES 1.00 highp/mediump compilation pass in run #42 (`50667592814`). Diagnostic run #1848 stopped at audit-tool ordering and Lightning pass-order checks before ARMv7; both corrections now pass locally, and the next push triggers fresh ARMv7 validation.
- **Frame v1 field 56 screen effects now have a native consumer.** The 200-byte `ScreenQuadV1` records are decoded from the validated field view into owned ABI-identical quads; the decoder rejects non-finite vertices, unknown blend/sampling tags, inconsistent/out-of-range atlas rectangles and counts above 256 before clear. The native clip-space pass samples the resident HudAtlas, preserves alpha/vignette blending, nearest/linear filtering and repeat/clamp semantics, and draws after the first-person hand but before crosshair/HUD. A read-only `supports_screen_quads` check now verifies initialized HudAtlas identity and the fragment-highp/512px mediump fallback after HUD initialization but before `begin_frame`; the draw-time gate remains defensive. Post-processing chains and menu blur remain separately unsupported because they require render targets and shader stages not present in GLES2.
- Default entities, translucent items and polygon-offset text use the shared entity program; the End dragon's overlay-2 additive eyes/rays also use that program with u_celestial=2, matching WGPU fs_celestial and SRC_ALPHA/ONE. Overlay 13 water masks use their own depth-only program. Overlay 34 EnergySwirlLayer uses its own dedicated program and pass. This is still not a substitute for Horizon's complete opaque, cutout, translucent, additive, and shader-pack stage semantics.
- **Rust Runtime now calls the native Frame v1 batch consumer before drawing.** The first active geometry consumers now decode entity vertices (field 39), additive vertices (field 49), see-through vertices (field 50), and dynamic-light records (field 44) from those returned byte views using safe decoders in the generated `gles2_frame_v1` module, with explicit little-endian reads and the schema's 44-/16-byte strides. Field 44 now reaches all three supported consumers: terrain's fixed-capacity vertex-uniform array, entity CPU conversion, and weather's CPU per-vertex lightmap sampling. Rust regression tests round-trip every entity-vertex member (position, UV, layer, colour, light, signed normal and glint UV), reject truncated/count-mismatched records, and verify the 16-light native cap. The resulting Horizon vertex/light values feed the existing material conversion and draw batches; these paths no longer source those four inputs directly from `Frame`. The active frame state also comes from ABI fields: glint alpha/ticks (36/37), Nether-lighting BOOL32 (38), End-sky BOOL32 (23), and optional End-sky UV (24). Their safe decoders reject non-finite scalars, noncanonical booleans, malformed lengths and invalid optional counts; generated Rust tests cover present/absent vectors and invalid inputs. Fog color/ranges are now computed from decoded distance (13), underwater BOOL32 (17), environmental fog (25), water-fog RGB (26), and optional `FogDataV1` (27), rather than rereading those values from `Frame`; The lightmap builder now also receives decoded sky data (10), darkness (64), night vision (65), block flicker (66), and boss darkening (67), not the original `Frame` reference; After the ABI bind, `render_terrain_and_hud` has no direct `frame.*` reads: render inputs are consumed from the validated Frame v1 views. Direct access to the original `Frame` remains only in the preflight fail-closed gate and the serializer that produces the ABI packet; the decoder tests cover all seven FogData floats and malformed/non-finite payloads. This is a partial live pass migration, not full field coverage.
 The EGL-owner-thread `Backend::validate_frame_v1` invokes `pavo_gles2_frame_v1_read_fields` for the live `FrameArena` descriptor, then compares all 71 returned IDs, value types, counts, strides, element types, byte lengths and borrowed payload pointers against the Rust descriptor. Any mismatch fails before `begin_frame` can clear the surface. This is a real Rust → C ABI → C++ `FrameViewV1` round trip; it validates and consumes the field table but does not yet turn every nested payload into native render commands or complete the pass graph.
- **Native Frame v1 field-view bridge is now exposed as a batch API.** `pavo_gles2_frame_v1_read_fields` binds and validates the packet once, then exports the metadata and borrowed byte span for all 71 schema fields into a caller-owned table. It rejects undersized output buffers, zeroes output on failure, preserves the failing field ID, and documents that payload pointers are valid only while the Rust `FrameArena` remains alive. `NativeFrameFieldViews<'frame>` carries a `PhantomData` borrow of the descriptor, so Rust prevents the field-view table from outliving its packet. This removes the per-field full-packet revalidation cost and gives native pass dispatch a bounded field table; it does not yet decode every nested field into render commands or implement the full pass graph.
- **Frame v1 wire decoding now avoids typed aliasing of Rust-owned storage.** `FrameViewV1` exposes collection payloads as bounded byte spans and copies typed array/nested elements into caller-owned trivially-copyable objects with `memcpy`; it no longer returns `T*` views into serialized Rust byte storage. Array views are restricted to schema-declared collection fields, and failed typed reads leave output counts unchanged. The native ABI test covers byte-span reads, typed element copies, nested HUD element copies, wrong-type/scalar rejection and transactional failure behavior. This is safe ABI decoding infrastructure, not the missing full-frame consumer or render-pass graph.
- **Fixed-size Frame v1 typed reads require exact payload lengths.** Scalar and optional fixed-size value readers reject trailing bytes as well as truncated payloads. Optional fixed-size reads already enforced this rule; the scalar reader now matches it. Variable-length collection and composite arena readers retain bounded-span semantics because their payloads legitimately extend beyond one element header. Regression tests mutate an already-bound descriptor to exercise both reader guards independently of the stricter frame preflight validator.
- **Frame v1 quad-count validation is now implemented and covered by the native C++ ABI test.** Before exposing any collection to the renderer, the validator requires a vertex count divisible by four for fields 39 (`entities`), 40 (`glowing`), 42 (`weather`), 49 (`additive`), 50 (`see_through`), 51 (`shadow_only`), 52 (`celestial`) and 54 (`hand`). This matches Horizon's quad-batch consumers (`as_chunks<4>()` and indexed quad draws) and prevents a malformed tail from being silently ignored. Tests exercise partial-count rejection for every listed field and retain the finite-value checks for entity and weather payloads. This is ABI input validation only; it does not implement the missing draw passes or make the live Frame transaction complete.
- The pinned `gfx/entity_batch.rs` shows why the raw frame slices cannot be treated as render-type buckets: Horizon first groups `frame.entities` into ten ordered material runs using the first vertex's low-16-bit overlay, with a separate `OIT_ENTITY` bit (bit 24) bucket when improved transparency is enabled. The ordinary groups are overlay 0/default, 35 polygon-offset text, 11/12 breaking cracks, 13 water mask, 34 energy swirl, 14 entity shadow, 15 translucent-layer particles, and 32/33 translucent item quads; OIT-tagged entity render types become group 9. With OIT enabled, tagged quads in `frame.additive` (including dragon eyes) are moved into that entity group with their low overlay cleared and normal zeroed, while untagged additive geometry remains in the additive slice. The grouping is by overlay/render-pipeline contract, not by a universal opaque-versus-transparent alpha test. The current GLES2 adapter keeps overlays 0/7/8/36 together in the default entity draw and separates overlay 32/33 translucent items, overlay 35, overlay 14, overlay 13, overlay 15, breaking overlays 11/12, End portals 9/10 and EnergySwirlLayer 34 into their own ordered draws. With native selected, Gles2GameBackend rejects Improved Transparency and gfx.rs forces oit_on=false; tier/OIT metadata is therefore inert in the admitted SDR path. GLES2 retains the vanilla overlay allowlist for frame.entities and admits only overlay 2 in frame.additive, drawing that additive slice with the fs_celestial-equivalent mode 2. Actual OIT merge semantics remain unsupported; treating raw slices as generic batches still loses ordering information.
- `Frame::entity_spans` is a different, orthogonal contract: each `EntitySpan` carries a vertex start, shader render stage, entity/block-entity id, translucent/hidden/player flags and an emissive flag. `PackPost::prepare_entities` uses these runs to split shader-pack-owned geometry out of `Frame::entities`, retaining only the remainder for Horizon's own entity renderer; `draw_entities` then submits each retained run with its own pack program, id and entity colour. A GLES2 backend that ignores spans will double-draw pack geometry or render it with Horizon's default material, and one that treats `EntitySpan` as the vanilla overlay bucket will misclassify it. The native path currently has no equivalent pack split or per-span draw dispatch, so shader-pack entity rendering must remain explicitly unsupported until that contract is implemented.
- The pinned WGPU pipeline definitions also prove that the groups have materially different GL state: the ordinary entity pipeline depth-tests and writes depth; water mask writes depth only (`ColorWrites::empty`); polygon-offset text writes depth with bias; entity shadows are back-face culled, translucent, depth-tested without writes and use a dedicated depth bias; translucent items are blended with no depth writes and are drawn before translucent terrain; energy swirls use one/one additive blending without depth writes; see-through text uses `CompareFunction::Always` with no depth writes; translucent-layer particles draw after translucent terrain through the ordinary entity pipeline, so they do write depth; and breaking cracks use multiplicative RGB blending, alpha replacement, back-face culling, depth testing without writes and their own positive depth bias. These are separate pipeline contracts, not flags that can be recovered from alpha after the vertices have been flattened into one batch. GLES2 now has dedicated default-entity, translucent-item, polygon-offset-text, entity-shadow, water-mask, see-through-text, breaking-crack, End-portal and EnergySwirlLayer state paths; OIT still requires explicit unsupported-feature handling.
- Improved transparency is a separate capability-gated renderer, not just a different blend function. The pinned `gfx/oit.rs` enables it only when `FLOAT32_BLENDABLE` is available; it allocates `Rgba32Float` depth-bounds and `Rgba16Float` coefficient/accumulation targets, draws three stages (depth bounds, transmittance, accumulation) against the opaque world's read-only depth, performs depth culling, and composites the result in a later full-screen pass. The transmittance stage writes two colour targets. The GLES2 backend currently has no equivalent target graph, float-blend capability gate, three-stage entity/terrain execution, or composite. If improved transparency is requested on a device where the full required GLES2 capabilities and targets are unavailable, startup/frame submission must report the unsupported setting rather than silently render the classic translucent approximation as if OIT were active.
- The earlier reusable Rust `Runtime::entity_scratch` vector was superseded by the native Frame v1 material consumer below; the current Runtime no longer retains that converted-vertex vector.
- **Native per-quad Frame entity decoding is now wired into the live GLES2 draw sequence.** `decode_frame_entity_quad_v1` reads one borrowed 44-byte-per-vertex Frame v1 quad, validates finite values, reserved layer bits, flat material/cull metadata, Beacon packing, crumbling tint and dynamic-light bounds, then emits Horizon's native 60-byte vertex layout in `[0,1,2,2,3,0]` order into a fixed six-vertex array. `pavo_gles2_draw_frame_entity_pass_v1` consumes the 71-field view table directly and drives 13 material passes through a fixed 16,380-vertex C++ staging array (~0.94 MiB), flushing bounded chunks to the retained entity VBO. The passes are default (including End Portal), text, translucent item, opaque crumbling, shadow, water mask, Energy Swirl, translucent particle, translucent crumbling, additive, see-through, celestial and hand. End Portal remains in the default batch to preserve source order, but overlays 9/10 suppress field-44 dynamic light per quad; Energy Swirl and crumbling retain packed metadata so those bytes are not interpreted as dynamic lighting. `pavo_gles2_prepare_frame_crumbling_atlas_v1` scans fields 39/62 before clear and retains at most ten unique destroy-stage quads rather than materializing a full Rust entity vector. `FrameArena` now borrows original vertex slices for fields 39/40/49/50/51/52/54; it preserves the full 16 MiB logical aggregate accounting and exact frame lifetime, while only those fields use 4-byte alignment. The native decoder applies the same `snorm8`, packed overlay/tier, glint UV and `max(level - distance) * 16` dynamic-light conversion as Horizon's Rust adapter. C++ fixtures cover ordinary conversion, dynamic lighting, filter omission, Beacon metadata, crumbling, Energy Swirl, multi-quad indexing, dynamic-light bounds, stale contexts, malformed counts, non-finite values, reserved bits and mixed quad metadata; the Rust-to-C++ fixture covers borrowed pointer identity, malformed borrowed fields, fixed-array resources and field families. A separate cache fixture covers repeated reuse, relocated field-view arrays, copied validation metadata, descriptor/frame/generation and field-44 mismatch, failed replacement and invalidation. Local ARMv7/API-22 NDK C++17 syntax, MSVC host fixtures, Frame v1 ABI, borrow-lifetime, aggregate-budget, patcher and workflow-contract checks pass. The clean-source integration CI run is still pending. **Rust still owns top-level frame ordering and field-40 glowing-outline staging; `pavo_gles2_submit_frame_v1` is not implemented**, so this is not yet a complete native frame submit or proof of playable gameplay.
- **The native pre-clear entity-dispatch validator is now part of the single live FrameView bind/read operation.** `pavo_gles2_frame_v1_read_fields` now receives the owned GLES2 handle, binds the exact borrowed Frame descriptor once, prepares the bounded field-44 dynamic-light context, checks fields 39/49/50/52/54 and glowing field 40, and rejects non-empty shader-pack `entity_spans` field 41 before it exposes the 71 field views to Rust. It enforces the vanilla overlay whitelist, Beacon/End Portal/crumbling/Energy Swirl metadata, additive/see-through/celestial/hand restrictions and the glowing-quad cap. It also validates field 61's two End Portal atlas rectangles and field 62's destroy-stage rectangle against normalized bounds, requires both End Portal sprites to occupy at least one live-atlas texel, requires a non-empty crumbling rectangle only when crumbling geometry is present, and asks the live renderer whether exact Energy Swirl sampling is supported by fragment-highp/atlas dimensions. The bridge reports the failing Frame field ID. It deliberately ignores shadow-only field 51 after FrameView's structural validation, matching the vanilla renderer. This avoids rebinding and rescanning the potentially large borrowed Frame arena for a second preflight call and guarantees the native entity gate finishes before Rust field decoding, uploads or framebuffer clear. Quad decoding still requires a successful whole-dispatch preflight; a failed preflight clears the validated mask. Regression fixtures cover valid/invalid End Portal and crumbling atlas rectangles, Energy Swirl capability fail-closed behavior, unsupported overlays, special metadata, tier/OIT restrictions, non-empty shader spans and inert shadow-only data. CI run #51795874508 exposed that the per-field decoder incorrectly reused field 39's overlay filter for pass-separated fields 49/50/52/54; the adapter now applies that filter only to field 39. Local ARMv7/API-22 C++ syntax, ABI, field-lifetime, aggregate-budget and workflow-contract checks pass after the fix; a fresh host/clean-source CI run is pending. **This is only the pre-clear entity gate: Rust still owns entity draw orchestration and `pavo_gles2_submit_frame_v1` is not implemented.**
- Host run #51797957502 reached the resource fixtures and correctly rejected the base Rust fixture's default empty End Portal rectangles. The base fixture now supplies two valid normalized sprite rectangles; the negative cases still verify that empty/out-of-bounds End Portal and crumbling rectangles fail closed. The C++ bridge also now clears its error state on successful validation and reports a concrete error when the handle is unavailable or the descriptor fails. Local checks pass; the next clean-source host run will verify the fixture correction.
- The entity adapter previously created and deleted a GL buffer for each submitted batch. It now retains one event-thread-owned entity VBO, grows it transactionally with a replacement allocation (the old buffer remains usable if growth fails), and orphans the previous data store before `glBufferSubData` when the retained capacity is sufficient, so a queued draw can finish reading the old store without forcing the CPU to overwrite it. The buffer is deleted during normal renderer release and its name/capacity are discarded on EGL context abandonment; this avoids per-batch GL object churn without moving GL work off the context thread. No device benchmark has been run, and reuse may still synchronize with the GPU; treat this as an allocation-churn reduction, not a measured FPS claim.
- The partial GLES2 frame transaction validates unsupported inputs before `begin_frame` clears the surface. It admits vanilla title panorama, End sky, stars/dark disc, field-48 lightning, vanilla water, field-56 screen quads, field-58 world border, and the implemented entity/hand subset. It still rejects shader-pack `entity_spans`, unsupported entity material groups, unsupported hand overlays/HDR/OIT tiers, any non-empty post-effect request and positive-radius menu blur, and shader-pack water-plane reflection frames. `Frame::shadow_only` is deliberately inert: `Game::entity_geometry` places only the first-person local-player model there when no pack is active, and neither vanilla WGPU nor this GLES2 backend draws that buffer without a native shader-pack shadow pass. The Android5 low-memory feature compiles `requested_post_effects` to an empty list, avoiding the default `minecraft:end_of_frame` resource-pack sentinel (which is requested on every in-world frame even when no chain exists); it also disables the WGPU menu-blur request while preserving both behaviors for desktop WGPU. Android's `Some(0.0)` stationary-overlay sentinel is admitted: `Gles2GameBackend::has_cached_menu_blur` is always false, so the world is redrawn and no cached backdrop or blur pass is required. Supported Frame.entities overlays accept HDR-tier bits (16..23) and OIT_ENTITY (24) as inert metadata in the native SDR/OIT-off path; the converter preserves them but the default shader does not interpret them as HDR emission. Frame.additive admits only overlay 2 for dragon eyes/rays and likewise ignores its BRIGHT/VERY_BRIGHT/OIT metadata, using the fs_celestial-equivalent mode 2. Reserved bits 25..31 remain rejected by shared quad validation. Vanilla water surfaces remain admitted through translucent terrain and the boat water-mask pass; underwater fog uses native_frame_fog with the biome water-fog colour and Horizon water-fog ranges. Frame v1 field 46 emissive resource-pack layers use the bounded solid/cutout terrain path. Field 58 world-border geometry uses its dedicated forcefield renderer; field 45 colored lights are consumed by terrain and admitted lit entity batches, including overlay 14's dedicated shadow shader. This limited field-45 coverage does not mean complete entity material, opaque or cutout parity. `Gles2GameBackend` rejects Improved Transparency (OIT) and HDR settings before animated texture uploads or framebuffer mutation; dragon additive geometry and lightning are classic additive SDR only. Frame v1 field 48 decodes bounded seeded bolts and expands the pinned 224-quad geometry per bolt with f64 camera subtraction; it draws before EnergySwirlLayer and ordinary additive entities with `SRC_ALPHA/ONE`, reversed-Z `GEQUAL`, no fog and no depth writes. The optional WGPU HDR alpha-mark replay is not implemented. Sky-blocked frames suppress sky/celestial draws. Daytime Overworld frames draw sky/sunrise and Frame field-52 sun/moon before terrain; End-sky frames use the cached six-face 16×16 dome and upstream celestial blend. Field 62 supplies destroy-stage sprite extents for overlays 11/12; each unique 1–64px sprite is pre-copied into the bounded 256×192 texture before clear, while larger custom sprites fail closed. End portal overlays 9/10 use the dedicated animated 15/16-layer shader with pre-clear atlas/precision validation. The supported hand subset uses field 54/55, upstream bob/view and its dedicated FOV, then draws after see-through text and before the crosshair; it now includes the entity shader's vanilla hurt-red (1/8) and white-flash (16–31) overlays in addition to the previously admitted ordinary/glint subset. These are constrained passes, not complete entity/hand parity or proof of playable gameplay.
- Frame v1 field 53 now drives the vanilla night-stars pass. The decoder accepts only the optional 68-byte matrix/brightness record, validates every float before clear, and composes the Frame sky rotation with the same camera view-projection used by the GLES2 world. The mesh comes from the pinned `LegacyRandom(10842)` generator (up to 1,500 quads on the radius-100 sphere), is retained as CPU data across EGL context loss, and uploads once per native context. The star pass draws after celestial bodies and before the dark disc with `GL_ALWAYS`, no depth writes, no culling, `SRC_ALPHA/ONE` RGB blending and OVER alpha. The dark-disc shader now runs as a separate pass after stars and before terrain, matching the upstream order. Late-sky/TAA remains unsupported.
The shader-pack guard is particularly important: `EntitySpan` records runs for pack programs, while `shadow_only` carries the first-person local-player geometry only for the optional pack shadow pass. Drawing the raw `frame.entities` slice would duplicate pack-owned runs. With no active pack and no native shadow map, the local-player buffer is intentionally not drawn in first person and must not block the vanilla GLES2 frame.
- **Item glint, translucent items, text, entity shadows, boat-water masking and breaking cracks now have dedicated GLES2 passes.** Default entities retain overlays 7/8/36 in the same material batch; overlays 7/8 sample the HUD-owned item-glint texture at `Vertex::glint_uv`, while overlay 36 samples the separate armour-glint texture with the upstream scroll transform using `Frame::glint_ticks`. Both apply `glint_over` using `Frame::glint_alpha`. Overlays 32/33 are filtered into a separate translucent-item batch after opaque terrain and before translucent terrain; it uses alpha blending, disables depth writes, and samples the item-glint texture for overlay 33. Entity overlay 35 is filtered from `Frame::entities` and drawn after default entities with back-face culling, depth writes and reversed-Z polygon offset `(1, 10)`. The shared GLES2 world path now clears depth to 0 and uses `GL_GEQUAL`; its terrain vertex shader remaps WGPU `[0,1]` clip Z to GLES2 `[-1,1]` after MVP. Overlay 14 uses its own shadow-colour fragment shader, preserves the shadow silhouette without alpha discard, enables back-face culling, disables depth writes and applies Horizon's reversed-Z `(constant=128, slope=0.015)` bias as positive GL offset `(0.015, 128)`. Overlay 13 is drawn after shadows and before overlay-15 translucent-layer particles using a dedicated fragment shader that writes zero while the native pass disables all colour channels, keeps depth writes enabled and disables blending; this matches `WATER_MASK` without applying the entity shader's alpha discard. Overlay 15 then uses the ordinary entity shader after translucent terrain, with alpha blending and depth writes, matching the upstream translucent-layer-particle pipeline. Breaking overlays 11/12 use Frame field 62's destroy-stage sprite extent and preserve the packed per-quad stage origin in the existing `glint_uv` slot; before frame clear, native preflight resolves each pixel origin against the live atlas and copies each unique 1 to 64px stage sprite through an FBO into a 256x192 packed texture with ten 64x64 slots, preserving original quad order in one draw. Block-entity source normals are discarded because the vanilla breaking material is unlit. The fragment shader then uses only `mediump` local decal UVs, avoiding optional fragment `highp` on Mali-450. Their dedicated pipeline uses `DST_COLOR/SRC_COLOR` RGB blending, alpha replacement, back-face culling, `GEQUAL`, no depth writes and `(1, 10)` polygon offset. Opaque cracks follow translucent items and precede shadows/water mask; translucent cracks follow translucent terrain and deferred outlines before weather. `Frame::see_through` is converted through the retained scratch vector and drawn after additive geometry, before the HUD. Its state matches the upstream `TEXT_SEE_THROUGH` contract: depth test `ALWAYS`, no depth writes, alpha blending, and back-face culling. `TerrainDrawBindings` saves/restores cull-face mode and polygon-offset factor/units as well as the enable flags, so neither text pass leaks state into the caller. Non-default overlay/HDR/OIT bits in the text vertices remain rejected because their shader/material behavior is not yet implemented.
- The current native `draw_entity_batch` implementation still uses `translucent_program_` for the default (including item glint 7/8 and armour glint 36), translucent items (including overlay 33 glint), polygon-offset, translucent-particle, ordinary additive and celestial batches; `entity_shadow_program_` for overlay 14; `water_mask_program_` for overlay 13; and the dedicated `energy_swirl_program_` for overlay 34. Energy swirls use one/one additive blending without depth writes. The dedicated crumbling path also uses the shared entity program with a material flag/uniform, but owns its own blend/depth/cull/polygon-offset state. Ordinary entities, translucent-layer particles, polygon-offset text and water masks write depth; translucent items, entity shadows, additive, see-through, celestial, EnergySwirlLayer and crumbling geometry do not. See-through and celestial use `GL_ALWAYS`; celestial also disables scissor and uses `glBlendFuncSeparate(GL_ONE, GL_ONE, GL_ZERO, GL_ONE_MINUS_SRC_ALPHA)` with additive equations for both RGB and alpha. The celestial pass uses the same entity vertex transform as upstream `vs_entity`. The `u_celestial` fragment mode 1 returns before normal normalization, alpha cutout, glint and fog; it preserves the upstream premultiplied RGB and tier-derived destination-alpha mark. Mode 2 is selected for every classic additive batch, including dragon overlay-2 eyes/rays and the separately validated Frame v1 lightning payload; it returns `texel * vertex_color * light` including the batch's packed alpha (including lightning-bolt alpha) and bypasses fog, while retaining the additive `SRC_ALPHA/ONE`, `GEQUAL`, no-depth-write state. The `additive` boolean selects both mode 2 and `SRC_ALPHA/ONE` for all classic additive batches; ordinary non-additive batches use the component-specific WGPU alpha-blend factors described below. Crumbling uses a CPU-resolved stage origin copied into the 256x192 packed texture with per-vertex slot indices and separate `DST_COLOR/SRC_COLOR` plus `ONE/ZERO` blend factors. The ordinary default entity batch's GL state and direct-UV shader match the pinned WGPU `Entities` pipeline for the admitted overlay subset; it is not a separate opaque/cutout terrain pass. Remaining entity gaps include HDR/OIT material stages, unsupported hand/entity materials, and shader-pack `EntitySpan`/shadow-map dispatch. Overlay IDs 2/3/4 are not default `Frame.entities` producers: End/dragon additive content uses dedicated `Frame.additive` / `Frame.celestial` slices, clouds use `Frame.clouds`, and overlay 3 has no vanilla producer. Do not infer that `frame.additive` covers every additive material stage or expand the default entity allowlist without a concrete producer.
- Update 2026-12-25: the preceding description of `Frame::see_through` using the retained Rust scratch vector is historical. The active Frame v1 path decodes see-through field 52 directly in the native C++ `NativeFrameEntityPassV1::SeeThrough` pass; no Rust converted-vertex vector is allocated for that pass.
- Ordinary non-additive entity batches now use `glBlendFuncSeparate(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA, GL_ONE, GL_ONE_MINUS_SRC_ALPHA)`, matching WGPU `BlendState::ALPHA_BLENDING` for RGB and alpha independently. Classic dragon-additive/lightning batches retain `SRC_ALPHA/ONE` for both components, matching the pinned additive pipeline. `TerrainDrawBindings` already snapshots and restores all four separate blend factors, so the corrected alpha state cannot leak to the caller.

- The default entity batch admits vanilla OverlayTexture materials 1/8 (hurt red), 5 (primed-TNT white flash), and 16–31 (creeper swell). The GLES2 fragment shader reproduces the pinned `overlay.rs` hurt texel and all 15 white-row alpha values, applies the overlay after the entity alpha cutout and before lightmap/glint, and leaves terrain sampling unchanged. The same batch now admits Beacon overlay 6: its packed `Vertex::light` low/high u16 values are validated as a nonempty in-range sprite V origin/height and transported through the spare glint-UV attribute; the fragment shader applies the exact WGPU `origin + fract(v) * range` wrap before sampling. The beacon remains unlit. Crucially, `BeaconRenderer` emits an opaque solid beam (`alpha=255`) and a translucent glow (`alpha=32`); GLES2 direct-UV alpha normalization now preserves vertex alpha for overlay 6 only, while continuing to normalize flag alpha for other direct-UV entity materials. The native converter regression checks the glow byte, and the source checker compares the wrap and vertex-colour multiplication against pinned `entity.wgsl` plus a numeric wrap oracle. HDR tiers, OIT and shader-pack stages remain unsupported; this slice does not claim full entity-material parity.

Do not repurpose remaining overlay/material bytes to hide the omissions. Remaining HDR and material-stage support needs deliberate CPU/GLES2 contracts and shader changes, GLES2 attribute-budget accounting, layout assertions, and regression coverage before claiming entity parity.

### Remote chunk eviction boundary

`drop_remote_chunks_out_of_range` and `ClientboundForgetLevelChunk` no longer call `Renderer::remove_columns` directly. They enqueue coordinates in `pending_column_evictions` and invoke the fallible Game backend `evict_columns` operation; the queue is cleared only after success. `Game::update_world` retries pending removals before accepting new streamed uploads. World/dimension resets discard obsolete coordinates only after an active backend successfully clears all section residency; if no backend is present or that clear fails, the eviction queue remains intact. This uses the native `GameRendererBackend` contract; the older infallible `TerrainStreamBackend::evict_columns` convenience adapter is not used by these remote handlers.

## Frame ordering and state isolation

The backend must establish all GL state it relies on for each pass. In
particular, depth test/write, blend equation/function, culling, scissor,
viewport, texture bindings, active texture unit, shader program, vertex
attributes and framebuffer must not leak between passes or survive an EGL
context recreation as stale GL names.

Required ordering is:

1. Validate owner thread and window generation; make the EGL context current.
2. Apply framebuffer dimensions and viewport.
3. Update lightmap and frame-dependent texture/animation state.
4. Clear color/depth using the active dimension's frame state.
5. Render sky/background and fog state.
6. Render opaque terrain and opaque entities with depth writes.
7. Render cutout terrain/entities with the correct alpha test emulation.
8. Render translucent terrain, water, weather and particles in the appropriate
   depth-sorted order.
9. Render outlines, hand, screen effects, portal and post effects.
10. Render the live HUD and publish the frame.
11. Present exactly once; propagate EGL swap errors to the Game error path.

This ordering may be refined to match the pinned WGPU pass graph, but passes
must not be omitted merely to make the first frame appear.

## CPU/GPU asset handoff

The GLES2 Game backend needs the complete CPU-side world assets before its
first frame:

- block atlas pixels, sprite size, minimum sprite size and texture layer count;
- sprite mip chains and animation metadata;
- forcefield texture and dimensions;
- GUI atlas, glint atlases, font cache reset and text shader compatibility;
- PBR normal/specular data policy (supported equivalent or explicit fallback);
- lightmap generated from the same `Frame.sky`, darkness, gamma,
  night-vision, flicker and boss-darkening values as WGPU;
- terrain section and LOD meshes, including translucent geometry and material
  flags;
- entity/model textures and all per-frame animation resources.

CPU preparation may run off-thread. EGL/GL object creation and upload must run
on the event thread while the correct Runtime context is current. Retain CPU
source data needed for recovery; never retain stale GL object names as recovery
state.

## Runtime ownership and failure behavior

The `Runtime` is `!Send + !Sync`. Loading owns it on the event thread, then
transfers it directly to Game on that same thread. No worker, channel payload,
or `Box<dyn Any + Send>` may own it.

On suspend, detach the EGL surface but preserve CPU resources. On resume, verify
the window generation, recreate the context/surface, rebuild all GL resources,
replay cached terrain and assets, restore viewport and only then permit draw.
Any failed mandatory asset upload or unsupported required pass must stop the
frame with an actionable error; it must not present an apparently valid but
incomplete blue/empty world.

## Required integration gate

A complete integration must demonstrate all of the following in source:

- Game owns the native Runtime for the full Ready state.
- Every Game frame path dispatches to the backend-neutral Frame contract.
- The GLES2 implementation consumes the real Frame values listed above.
- All required pass categories have actual draw call sites, not comments or
  string literals in a test fixture.
- Streaming section/LOD uploads and removals target that same Runtime.
- Loading-to-Game handoff transfers the Runtime, not a WGPU renderer.
- Resize, suspend, resume, context recovery and destruction are event-thread
  safe and generation-checked.
- Missing pass implementations remain fail-closed.
- One final build and real Philips QM152E Android 5.1 validation are performed
  only after implementation and static audits are complete.

## Current blockers

The dual-owner architecture and the event-thread Launcher → Loading → Game
Runtime transfer are now installed. Desktop retains its concrete WGPU
`Game.renderer` sidecar and split compositor; Android populates the separate
native GLES2 backend slot and does not construct a WGPU fallback. The earlier
single boxed-owner experiment remains reverted; it is not the current
architecture or a reason to defer the handoff.

The current blockers are in the Frame/pass contract, not the Runtime transfer:

- Shader-pack `entity_spans` and shadow-map dispatch remain unsupported and
  must fail closed before framebuffer clear. Vanilla `Frame::shadow_only` is
  inert when no native pack shadow pass is active.
- Improved Transparency/OIT, HDR entity alpha-mark replay/resolve, remaining
  entity opaque/cutout and specialized material groups, and unsupported hand
  overlays/material tiers are not implemented.
- Non-empty post effects/menu blur and shader-pack water-plane reflection still
  lack their required GLES2 render-target/pass graphs.
- Transactional live atlas/resource-pack replacement is still rejected before
  mutating the active Runtime. Terrain fog now carries separate camera-relative
  spherical and cylindrical distances through the GLES2 vertex/fragment path;
  the generated-source checker compares both against the pinned WGSL equations.
- Physical Android 5.1/Mali-450 validation has not been performed. No APK,
  playable-device result, measured 60 FPS result or full WGPU visual parity is
  claimed. Unsupported required inputs continue to fail closed before clear.


## Frame v1 HUD consistency gate (partial)

The patcher `gles2-frame-v1-hud-check.py` runs after
`gles2-native-build.py` in the Android diagnostic pipeline. It installs
`validate_frame_v1_hud_payload` into the native Rust bridge and calls it
immediately after the native Frame v1 field table has been validated, before
any framebuffer clear or GL resource mutation.

For field 35 (`HUD_BATCH_V1`), this gate checks the composite descriptor,
nested-reference alignment and bounds, checked byte-count arithmetic, and
exact equality between the serialized Frame payload and the live
`Gles2HudFrame` that will be submitted: dimensions/scale, portal parameters,
glint/time/blur values, every vertex, every blend/scissor run, and every base
glyph patch rectangle and RGBA byte. Animated atlas patches appended by
`prepare_animated` are intentionally allowed after the serialized base-patch
prefix; the base prefix must still match exactly.

The Rust ABI patch now exposes the field-35 writer as `encode_hud_batch` and
adds a real writer→decoder round-trip test with 24 vertices, two differently
sized RGBA glyph patches, a depth/scissor run, an additive run, and portal/time
parameters. This exercises the nested arena writer's actual patch-pixel and
record offsets rather than only a hand-built decoder fixture. The test is
present in the host Rust test suite; it still needs execution in CI.

Field 35 is now decoded into an owned `HudBatch` by
`decode_hud_batch_payload` in `renderer-frame-v1-abi.py`. The decoder
validates and copies the 36-byte vertex records, glyph patch headers and RGBA
pixels, ordered blend/depth runs, End-portal parameters, glint/time values and
blur boundary. It uses checked byte/count arithmetic and fallible reservations;
malformed nested references, invalid tags, non-finite values and out-of-range
runs fail before draw.

`gles2-hud-adapter.py` adds `rebind_frame_v1`: it builds the GLES2 vertex
and explicit run arrays from that decoded batch, owns the decoded base glyph
pixels for the duration of the draw, and retains the prepared atlas-animation
buffers and texture references from the template frame. The runtime patcher
now decodes field 35, rebinds it to the prepared atlas template, validates the
result and passes the rebound frame to HUD initialization/draw. Thus the
serialized Frame v1 batch—not the parallel pre-serialization HUD vertex/run/
patch arrays—is the source of the submitted HUD geometry and glyph updates.
The native HUD now also checks that the expanded run list is ordered,
non-overlapping, triangle-aligned and covers every vertex exactly once before
changing GL state. Regression fixtures cover valid coverage, gaps, overlaps,
missing tails, empty runs, partial triangles and null run storage.

This is still a **partial HUD migration**, not shader/material parity or a
complete Game frame. HUD background blur remains explicitly unsupported, and
custom text-shader capability remains a separate CPU asset/unsupported pass.
The live Game call site now submits the actual Frame/HUD batch through
`GameRendererBackend`; Loading → Game transfers the same Runtime after
preflighting world assets. The clean-source host C++/Rust contracts and
ARMv7/API-22 native-library build passed in #1991/#1995; no device visual result
is implied. The patcher retains its idempotence and Rust decoder/rebind/
encoder-round-trip tests.

## Camera-relative LOD range validation

Near terrain sections already used `gles2_camera_relative_origin` to subtract
the `f64` Frame camera before narrowing to GLES2 `f32`. Far LOD tiles had kept
an inline cast, allowing an out-of-range difference to become infinity; the
AABB helper deliberately fails open for invalid bounds, so that tile could
then reach the draw list with invalid coordinates. LOD now uses the same
checked helper and aborts the frame with an explicit error if its relative
origin is non-finite or outside the `f32` range. The native regression fixture
covers a large-world 16-block delta, a finite value beyond `f32`, `f64`
subtraction overflow and NaN. The static terrain checker now follows the
current `finite_floats`/`finite_doubles` implementation and verifies both
near-section and LOD conversions. These checks have not yet been compiled in
this local Windows environment.

## Frame v1 camera and projection inputs

The partial Runtime now reads its camera and projection inputs from the
validated Frame v1 packet: field 1 stays `f64` through terrain submission;
fields 2–4 provide yaw, pitch and FOV; fields 8–9 provide the column-major bob
and spin matrices; field 14 supplies the terrain detail distance; and field 16
supplies the reversed-Z far plane. It constructs the view with the same
`gfx::View::screen` helper as WGPU, uses the live EGL drawable aspect, and
composes `bob * spin` in the same order. The normal fog-color fallback now
comes from decoded Sky field 10. Duplicate external MVP, camera, fog color,
fog range and max-distance arguments have been removed from this Runtime
entry point.

The new `decode_f64x3` decoder has exact-size/count and finite-value tests,
including large world coordinates. The existing `View::screen` tests pin the
projection/view formula bit-for-bit against WGPU's former path. The Game call
site and Loading → Game handoff are now installed; host contracts and the
ARMv7/API-22 native-library build passed in #1991. Remaining Frame passes and
device behavior remain separate acceptance work.

### Frame v1 player-eye inputs (fields 5–7)

The Runtime now decodes fields 5 (`eye`, `F64X3`), 6 (`eye_rotation`, `F32X2`)
and 7 (`first_person`, `BOOL32`) together into a typed player-camera snapshot.
The snapshot is retained by Runtime only after the corresponding frame has
been presented successfully; malformed sizes, non-finite coordinates or
rotations, and non-boolean BOOL32 values fail the frame rather than defaulting.

The pinned WGPU consumers are deliberately distinct from the ordinary world
camera: `gfx/pack_uniforms.rs` uses field 5 for `eyePosition` and
`relativeEyePosition`, field 6 for `playerLookVector` / `playerBodyVector`,
and field 7 for `firstPersonCamera`. Those uniforms belong to shader-pack
rendering, which this GLES2 Runtime does not implement; its existing active
shader-pack gate rejects those frames before Frame encoding or surface clear.
The decoded eye values are therefore preserved, not substituted for fields
1–4 or silently fed into an unrelated vanilla GLES2 pass.

WGPU's `hud_overlays::camera_overlays` also consults `first_person` when it
constructs spyglass/equipment camera overlays. Those resulting draw commands
are already part of the serialized HUD batch (field 35) consumed by GLES2;
the Runtime does not rebuild that overlay list. Although `Game::hand_geometry`
returns no first-person arm/item geometry outside first-person mode, the same
Frame `hand` vector also receives item-activation geometry afterward; upstream
`item_activation_geometry` is hidden by F1 but is not gated by camera mode.
WGPU submits that combined batch whenever it contains vertices. Therefore the
GLES2 hand pass must continue to test only whether field 54 is nonempty: adding
`first_person` to that condition would incorrectly suppress a valid third-person
item-activation animation. The player-camera snapshot and its eye/rotation
members have narrowly scoped `dead_code` allowances because the active shader
pack path is explicitly rejected and no other GLES2 pass consumes those values
yet; field 7 itself continues to drive the upstream HUD-overlay construction.
The player-camera decoder tests cover exact values and reject malformed eye,
rotation and boolean payloads. The ABI checker pins these WGPU/Game use sites,
the mixed hand-batch behavior, and the GLES2 preservation/rejection boundary.
Host Rust tests and Android builds remain unexecuted in this environment.

### Frame v1 distant-terrain fog culling (field 15)

The Runtime decodes field 15 (`distant_terrain`, `BOOL32`) and applies it to
the near-section visibility distance instead of merely retaining the flag.
Pinned `Game::frame` sets it from `self.lod.is_some()`. In `gfx.rs`, the
`FogCullCover` policy permits shortening the near-section radius only in the
Nether with environmental fog, ordinary atmospheric fog, and a fog-colour
clear; it keeps the full radius for Distant terrain, live/retiring LOD tiles,
shader packs, or the title screen. `fog_culled_radius` further requires an
opaque fog colour and positive `FogData.environmental_end`, and uses
`min(detail_distance / 16, ceil(environmental_end / 16) + 1)` chunks.

GLES2 currently culls near sections in C++ with a 3D section-centre sphere,
whereas WGPU's `Resident::visible` tests horizontal chunk columns and leaves
all vertical sections in accepted columns eligible. The Runtime therefore
uses a conservative circumscribed sphere: it bounds horizontal columns using
the pinned `in_view_distance` one-column slack, and bounds vertical distance
from every cached section. This can retain extra sections but cannot cull a
section WGPU would keep. Unknown vertical bounds fail closed to the original
detail distance. Distant terrain or cached/retiring LOD tiles also keep the
full radius, and the independent LOD draw remains outside the near-section
distance limit. The same derived limit is passed to both opaque and
translucent near-section draws. Regression tests cover opaque Nether fog,
Distant terrain, live LODs, non-atmospheric/sky passes, translucent fog, and
unknown bounds; the ABI checker pins the upstream `Game::frame`, `FogCullCover`,
`fog_culled_radius`, and horizontal-column contract.

The decoded `detail_distance` now limits resident near sections only. Far LOD
tiles keep the range selected by Horizon's bounded streaming plan and remain
visible while their 600 ms retirement fade runs; applying the near-section
radius to those tiles had hidden distant terrain and cut off that fade.

### Frame v1 cave culling (field 19) — implemented; ARMv7/API-22 library compile verified

Field 19 is only the `cave_culling` `BOOL32` option. `Game::frame` enables it
when the Horizon setting is on and the camera's current block is not
`solid_render`; it starts the renderer's asynchronous occlusion update while
the frame is prepared. The graph itself is not carried in Frame v1.

The pinned `SectionMesh` does carry the required per-section metadata:
`visibility: u64`, a 36-bit face-connectivity matrix (`a * 6 + b`). WGPU's
`gfx::Renderer::upload` stores that value in `Occlusion`; its render path
updates the graph with the full detail radius and filters resident section
keys with `reachable.contains(key)`. The graph is not a simple neighbor flood
fill: it seeds from the camera (or outside-world sky), propagates through six
connected faces, handles the 60-block distant-ray rule and sky band, and
preserves a completed graph while a worker searches. Newly uploaded/removed
sections propagate partial changes into the current graph so openings become
visible promptly; when no usable graph reaches the camera, `contains` is
conservative and returns visible.

The generated GLES2 Runtime now retains `SectionMesh.visibility` in
`CachedSection` and includes its eight bytes in recovery-cache accounting.
Section uploads update the exact upstream
`horizon_client_render::gfx::occlusion::Occlusion` graph; world-layout changes
rebuild it from the retained masks, and column eviction/LOD retirement remove
the corresponding graph keys. This deliberately reuses Horizon's traversal
instead of implementing a second flood fill. The native Game backend forwards
generation-checked camera and detail-distance updates through
`NativeTerrainStreamBackend::update_native_occlusion` to the same
`Occlusion::update` operation used by WGPU.

At frame time Runtime decodes field 19 and prepares one sorted visible-key set
before `begin_frame` clears the surface. The vector reserves its full required
capacity before clear; allocation failure therefore rejects the frame without
clearing. When cave culling is disabled or no valid graph is available,
`apply_occlusion` remains false and the native renderer draws every resident
section, matching WGPU's conservative no-graph fallback. The same key set and
visibility flag are passed to the C++ terrain renderer. Its allocation-free
`section_key_is_visible` binary search filters the shared section draw loop,
so opaque/cutout and translucent terrain use the identical predicate.

`tools/check_android5_frame_v1_abi.py` now pins the complete producer-to-draw
path: field-19 BOOL32 encoding/decoding, retained visibility masks, graph
updates, world-layout and eviction synchronization, pre-clear visible-set
preparation, native key filtering, and visible/hidden/all-visible C++ fixture
cases. The previous preflight rejection has been removed. The ABI checker
passes locally, and GitHub run #1832 compiled the full native ARMv7/API-22
library with this field-19 path present. At that historical checkpoint Android
5.1 runtime behavior was unverified and the broader Frame graph/handoff were
incomplete; the later #1991 chain installed the handoff, while device behavior
and remaining Frame families are still unverified.

## HUD crosshair shader parity

The native HUD had a dedicated `kCrosshairShader` matching WGPU's
`fs_crosshair` zero-alpha discard rule, but the draw loop sent `Blend::Invert`
through the main `fs_main` program, whose cutout threshold is 0.004. The native
renderer now compiles and owns a separate crosshair program and selects it for
invert runs, preserving the exact zero-alpha behavior. The GLES2 native
workflow also compiles the embedded HUD vertex/main/crosshair/portal shaders
with `glslangValidator` and checks their alpha cutoffs, portal layer colors,
and all six blend/depth mappings against the pinned WGPU HUD source.


## Frame v1 atlas rectangle validation (partial)

Fields 61 and 62 are decoded from the validated Frame v1 field table as finite F32 arrays before any framebuffer clear. A zero rectangle is the canonical missing-sprite sentinel; otherwise width/height must be positive and the rectangle must remain within the normalized atlas. These are atlas configuration values, not portal/crack presence flags: upstream Game always looks up the sprites. World portal/gateway overlays 9/10 are admitted by the dedicated animated 15/16-layer pass only when the two live shared-atlas sprite rectangles, shader time, precision limits and vanilla position-only four-vertex quad contract pass validation. Breaking overlays 11/12 are admitted only when their per-quad stage-light payload and field-62 destroy-stage rectangle pass validation.

## Source-map reconciliation (2026-12-13)

The canonical source/caller list is now
`android5-migration-source-map.json`; the source schema verifier resolves the
vendored tree using its Git tree hash rather than treating
`upstream/horizon-078` as an independent Git checkout. In the pinned upstream
tree, `Frame<'a>` is declared in
`crates/horizon-client-render/src/gfx.rs`; `renderer-frame-contract.py` and
`renderer-frame-inputs.py` extract the CPU contract into `frame.rs` only in the
generated migration tree. A source-only check against the vendor tree must not
mistake the not-yet-generated `frame.rs` for a missing upstream source.

The 71-field source/wire manifests, nested payload layouts and WGSL inventories
remain the reference. Field-35 HUD validation and the field-42/43 vanilla
rain/snow consumer are partial pass consumers; the single
`pavo_gles2_submit_frame_v1` transaction and most other world-pass consumers
remain missing. No new Frame fields or hotbar behavior are changed by this
weather-pass update.

The terrain vertex nested record is `TerrainVertexV1` (24 bytes). The native
terrain FFI uses a separate 24-byte `HorizonTerrainVertex`, then C++ expands it
to the 60-byte VBO layout. The similarly named 48-byte Rust `Gles2TerrainVertex`
and its CPU converter/queue are now `#[cfg(test)]` reference models only; they
are excluded from production builds and are not used by the native FFI patchers.
`android5-migration-source-map.json` and the patcher regression test enforce
these distinct records and their call paths; do not infer FFI compatibility
from matching type names.

The vanilla rain/snow pass decodes `WeatherVertexV1` field 42 (80-byte
records, four vertices per quad) and `WeatherTimeV1` field 43 (16 bytes), then
evaluates the upstream rain/snow phase on the CPU before crossing a 56-byte
GLES2 FFI record. Its atlas is the shared entity atlas: upstream creates one
texture from `gui.atlas.pixels`, assigns that same texture to `HudRenderer`,
and binds the same view in `entity_group`; `environment/rain` and
`environment/snow` rectangles come from that atlas. Before weather staging,
Runtime builds the same 16x16 RGBA8 lightmap as WGPU from the current sky,
darkness, gamma, night-vision, flicker and boss-darkening values. Each weather
vertex applies `dynamic_light::level_at` to Frame v1 field 44, takes the maximum
with its packed block light, clamps the `entity.wgsl` lightmap UV to texel
centres, and bilinearly samples the current lightmap. The 56-byte record carries
that RGBA sample; GLSL ES 1.00 interpolates it per vertex and multiplies the
weather fragment colour, matching the upstream vertex-stage lighting without
requiring GLES2 vertex texture units. Its atlas is the shared entity atlas;
the native pass borrows the matching GL texture, preserves per-quad
rectangles, samples atlas texel centres, applies both upstream fog distances,
uses reversed-Z `GEQUAL` without depth writes, and preserves destination alpha
while blending RGB. Rust validation, atlas upload, shader/VBO/EBO creation,
weather staging and the lightmap upload happen before `begin_frame` clears the
surface. It draws after translucent terrain/particles and deferred outlines,
before see-through text. Field 45 colored lights remain a required Frame slice
(zero count is an empty slice, not `Option::None`) and are consumed by the
terrain, entity and entity-shadow shader paths. Field 44 now also reaches the
terrain vertex shader: Runtime copies the validated camera-relative
`[x, y, z, level]` records into a fixed 16-entry native array before
`begin_frame`; the C++ setter validates finite positions and integer levels
1..=15 transactionally. Cached GLES2 vertex uniforms evaluate
`max(level - distance(position, light)) * 16`, then take the maximum with the
packed block-light value before the existing lightmap lookup. This matches
`terrain.wgsl` without vertex texture fetches. Direct-UV entity draws skip this
shader calculation because their CPU converter already applies field 44. The
shared vertex stage uses 92 uniform vectors, below GLES2's guaranteed minimum
of 128. A host C++ contract test covers the 16-light bound, malformed/non-finite
records, atomic rejection, max-not-sum attenuation and 16-units-per-level
conversion. Clouds now
decode Frame v1 field 47 with its signed i64 tick and i32 range, and use a compact
CPU mesh that matches `clouds::Mesh` without retaining a second generic Vertex
buffer. The decoder accepts Horizon's full 0..=128 setting range, while the
low-memory GLES2 mesh clamps generation to an effective 64 chunks (range 128
therefore produces radius 86 / 23,217 cells). The CPU mesh is bounded at 30,000
cells and 720,216 vertices; native vertex plus ushort-index buffers are checked
against a combined 12 MiB budget before shader or GL buffer allocation. The
renderer uploads a reusable 16-bit index pattern and draws large meshes in
16,384-quad batches. Cloud geometry is
prepared before clear and drawn after translucent terrain/particles/deferred
outlines and before rain/snow, with upstream face shades, fog end, reversed-Z
`GEQUAL`, depth writes, back-face culling and alpha blending. Rust regression
tests compare compact fast/fancy geometry with the upstream mesh, and range,
cell/vertex/byte-budget and ushort-boundary tests cover the default 128 setting.
The seeded vanilla lightning geometry now has a bounded Frame v1 consumer
through the additive GLES2 entity path; other world passes remain unsupported.
Static source-contract
and negative-fixture checks cover the connected route; no NDK/ARMv7/APK or
device build is part of this change.

## GLES2 terrain atlas packed-memory preflight

The native terrain packer places each sprite in an `(S + 2) × (S + 2)` cell:
one duplicated texel on every edge, not just a two-pixel row/column overhead.
For `N` layers and the current `GL_MAX_TEXTURE_SIZE`, it uses
`columns = min(max_texture_size / (S + 2), ceil(sqrt(N)))`,
`rows = ceil(N / columns)`, then allocates the full rectangular
`columns × (S + 2)` by `rows × (S + 2)` RGBA image. Empty cells in a partial
last row are part of the allocation and the byte budget.

Upstream `sprites.rs` documents vanilla as about 1,300 layers at 16px. With
the native layout that estimate is 37 columns × 36 rows, 666 × 648 pixels,
1,726,272 packed bytes (about 1.65 MiB), versus 1,331,200 raw bytes. The
vendored source tree does not contain the downloaded vanilla asset pack, so
the exact runtime layer count is not asserted here. The 2 MiB packed cap
supports the documented ~1,300-layer vanilla atlas with roughly 21% headroom
(and up to the 1,600-layer 16px layout boundary), while rejecting the old
32 MiB raw-cap case that could expand to more than 40 MiB after gutters.

Rust now asks the native layout preflight for the exact packed size before
allocating/copying the raw recovery cache. The C++ bridge repeats the same
preflight before `Gles2TerrainAtlas::pixels.assign`; the terrain renderer
checks the cap again before GL texture/program allocation and before
`glTexImage2D`. The per-atlas peak accounting includes the live raw source,
raw recovery copy, packed CPU atlas, packed GPU texture, and three 16×16
lightmap copies. With the existing 32 MiB raw-plus-lightmap recovery cap and
2 MiB packed cap, the enforced peak ceiling is 68 MiB + 1 KiB (the full
16×16 RGBA lightmap allowance).

Resource-pack replacement is intentionally fail-closed: the current GLES2
backend has no transactional `PackResources` atlas replacement path, and the
upstream `PackResources::load` / `RenderAssets::load` materializes replacement
sprite pixels before the native backend is called. The native handle and Rust
backend reject a second atlas generation rather than allowing old and new
packed CPU/GPU atlases to overlap. Supporting live pack replacement requires
a `PackResources` redesign that preflights sprite metadata before pixel
materialization and coordinates old/new atlas ownership; the current route
cannot guarantee an old-plus-new peak budget without that redesign.

## Frame v1 field 46 — bounded emissive terrain overlays

Field 46 is a required-empty-legal `SLICE_U32X4`, stride 16, capped at 32
records in the schema-derived Rust ABI and native C++ Frame validator. Each
record is `[base_layer, overlay_layer, 0, 0]`. The Rust decoder validates the
descriptor type/stride/length, canonical empty representation, 15-bit layer
range, zero reserved words and strictly increasing base IDs into a fixed
32-record stack array; failures leave its output unchanged. Before clear, the
native setter validates both layer IDs against `handle->atlas.layer_count`,
copies to fixed renderer storage atomically and avoids changing the uniform
revision when the mapping is identical.

The terrain vertex shader derives the base sprite index from the existing
gutter-aware atlas origin and searches the bounded sorted mapping, then passes
the matched overlay origin to the solid/cutout fragment shader. The fragment
shader applies section visibility first, samples the overlay with the same
local UV and gutter clamp, mixes raw mask RGB by mask alpha, and then applies
the existing fog blend; the translucent shader is untouched. The renderer uses
a high-precision varying when fragment `highp` is available. If not, it keeps a
mediump fallback for atlases up to 512px and rejects larger non-empty mappings
before clear rather than sampling a potentially shifted mask. The existing
60-byte GLES2 terrain VBO layout is unchanged; there is no per-frame allocation
or new texture upload. The mapping uses 32 `vec2` vertex-uniform entries and is
uploaded only when its contents change.

Terrain fog parity now preserves both upstream metrics. The vertex shader
exports camera-relative spherical distance `length(pos)` and cylindrical
distance `max(length(pos.xz), abs(pos.y))` as separate varyings. Solid,
entity-shadow, translucent and EnergySwirlLayer fragments apply the matching
WGSL start/end ranges and combine environmental and distance fog in the same
order. The source checker includes a numeric point where the two metrics
produce different results, so reverting to one spherical value fails the gate.

`tools/check_android5_emissive_pass.py` verifies the upstream lookup/blend
contract, generated ABI and Rust decoder/runtime path, pre-clear ordering,
native atlas bounds, fixed-storage update, unchanged VBO ABI and shader source;
CI also links solid/translucent/entity-shadow shader variants with
`glslangValidator` and runs the C++ 0/1/32/33 plus malformed-record contract
test. These source checks do not establish Mali-450 rendering or a device FPS
result; those still require a physical Android 5.1 run.

- **Beacon beam overlay 6:** the GLES2 entity converter validates the packed `Vertex::light` V origin/range across each four-vertex quad before the frame clear, moves the normalized pair into the existing spare `glint_uv` attribute, and treats the beam as unlit. The native entity fragment shader wraps `v_uv.y` with `v0 + fract(v) * range`, matching the pinned `entity.wgsl` and `BeaconRenderer` encoding. The default entity batch admits overlay 6; malformed or mixed wrap metadata remains fail-closed.



## EGL suspend failure: replacement-window guard (2026-12-21)

The native EGL owner intentionally retains its old surface and ANativeWindow when unbind or surface destruction fails. Runtime therefore leaves `surface_attached` true when `EglOwner::suspend` returns an error. Previously, `Runtime::resume` treated that state as a successful no-op (`Ok(false)`), allowing Game/Loading to continue as if the replacement window had been attached. It now returns an error before calling `EglOwner::resume` whenever the previous surface is still attached. This is fail-closed: it never releases retained EGL handles after a failed EGL operation and never reports a different window as ready. The lifecycle checker enforces that guard. Fault injection and physical Android 5.1 validation remain outstanding.

The suspend-failure path now also blocks queued Game/Loading redraws while `surface_lost` is true. Game idle cannot schedule another frame in that state; if the active backend does not confirm suspension, Game records an error and exits. Loading propagates native Runtime suspend errors into its error/exit path. Launcher Runtime handoff uses fallible suspend, and its `resumed()` handler reports failure and exits instead of continuing against a retained old surface. The Launcher sets its own `surface_lost` latch before dispatching suspend to Game or the native Runtime; it uses `ControlFlow::Wait`, rejects queued redraws, and blocks page draw/present until the corresponding Game resume or native reopen succeeds and clears the latch.

On resume, Game and Loading retain the lost-surface latch until the selected
backend has successfully reattached and resized its surface. Native GLES2
resume failure exits before clearing the latch; the desktop WGPU path clears
it only after `recreate_surface` and resize succeed. Launcher applies the same
success-only rule independently to both `restore_launcher` and `resumed`, and
its regression tests replay both reopen paths.


## Historical deferred Loading → Game handoff checkpoint (2026-12-20; superseded by #1991)

At this checkpoint the experimental Runtime-transfer patcher was `deferred-required` and excluded from the active diagnostic workflow. That statement is historical: the active clean-source chain now installs the single-owner handoff, preflights world assets on Loading's Runtime and transfers the same owner to Game after `start_game`; #1991 passed the ownership/readiness checks and ARMv7/API-22 build. Unsupported Frame fields still reject before framebuffer clear; this does not claim complete Frame parity or playable hardware runtime. APK packaging and Philips/Mali-450 validation remain outstanding.

Frame v1 field 44 dynamic lights are bounded to 16 in the wire schema and generated encoder/decoder. The Runtime validates records before lightmap updates, then copies them to fixed native storage before `begin_frame`; the GLES2 terrain vertex shader uses cached uniforms for the upstream `max(level-distance) * 16` rule, and entity/weather retain CPU per-vertex paths. C++17 and GLSL ES 1.00 contract checks run in CI, not locally on this Windows host.

## Title panorama GLES2 pass — implemented; handoff active, visual validation pending

The Android GLES2 path now uploads the exact six vanilla title panorama faces from `UiResources` to the EGL owner thread, draws the panorama before the Loading HUD, and accepts `Frame.title` in the partial Game frame renderer. It uses the upstream 85-degree projection, scrolling yaw and 10-degree pitch; the face loader's native cube order/vertical flip and 256px OpenGL reduction remain unchanged. CPU faces are retained by shared `Arc` and reuploaded after EGL context loss. Native GL state is restored after the cube draw.

The title-panorama-only gate is removed. The clean-source workflow installs `renderer-loading-game-handoff.py`; #1991 passed its source-level Runtime ownership/thread-affinity checks, live GLES2 readiness and ARMv7/API-22 library compile. Remaining Frame families and unsupported settings still fail closed before clear, so this does not establish full vanilla parity or device playability.
