# JourneyMap — PavoHorizon Android implementation plan

## Product target and upstream reference

The product being implemented in PavoHorizon is **JourneyMap**. Horizon Atlas 0.3.0 at https://github.com/MrCloudy2/horizon-atlas is the historical feature/reference implementation only; Atlas is not the final product name. Its MIT licence permits adaptation with the copyright and licence notice retained.

Atlas already provides:
- A minimap and explored-world map, persisted per world, server and dimension.
- Waypoint sets, named and temporary waypoints, deathpoints, labels, distance and 3D markers.
- Mob, player, dropped-item and other-entity radar; optional mob faces, player faces and item icons.
- Auto, cave and height-layer map modes.
- Coordinates, biome, time, facing, dimension, light and weather information.
- Day/night map lighting; block light from torches and lava remains visible at night.
- Optional map sharing with an Atlas-enabled Horizon server.

## Compatibility boundary

Do not copy Atlas 0.3.0's .hnmod directly into this Android build.

- PavoHorizon is pinned to Starling/Horizon 68a2c4dd1b9a9e511ad3758a79ab772b6f9e5b29, native hooks API 80.
- Atlas 0.3.0 is pinned to Horizon 9f42064c11efe7ef3e5ed2baad7ddc2a3b36eea0 and hooks API 415.
- Atlas also reads internal world, chunk, entity, biome, map-texture and server state; those assumptions must be checked against the pinned 0.7.8 source.
- Pavo's Android launcher currently does not load arbitrary native .hnmod files. The map must be ported into the same statically compiled mixin bundle path used by Pavo's Jade and Simple Voice Chat integrations.

## API-80 compatibility audit

A direct comparison of Atlas 0.3.0's 23 injection targets with the pinned Horizon 0.7.8 native hook registry found 17 exact target matches and 6 missing targets:

- `native_screen_mouse_dragged_pre`: no API-80 equivalent. The Pavo adapter reconstructs drag deltas from successive frame cursor positions while Atlas has a captured mouse button; this still needs an Android touch/pointer test.
- `native_screen_mouse_scrolled_pre`: no published API-80 screen-wheel hook. The map uses its registered `[` / `]` zoom keybinds instead; do not assume the gameplay `native_wheel` hook fires over a screen.
- `native_screen_key_pressed_pre`: no published API-80 screen-key hook. Pavo routes the existing `native_key` callback while its Atlas modal screen is open and does not handle map controls outside Atlas.
- `native_screen_char_typed_pre`: no published API-80 character hook. Pavo converts physical key names received by `native_key` into basic characters for the waypoint editor; Android IME committed text is not covered yet.
- `native_camera_pose_now`: no direct API-80 equivalent. Audit the render camera/player state before implementing world-space waypoint labels; omit camera-dependent labels in the first port if needed.
- `native_level_unload`: use the existing `native_world_lifecycle` hook (API 44) and handle the final-close/failure phases explicitly; do not reuse the newer no-argument helper unchanged.

The 17 remaining Atlas injection targets exist in the API-80 registry. This count only confirms hook-name availability; it does not prove matching signatures or compatible game data structures. The bridge still needs a field/type audit and an Android compile.

## Biome capture and persistence status

The API-80 bridge captures biome data at the exact height represented by the active map cut, using the pinned Horizon 0.7.8 data structures:

- `Chunk::world_surface` selects the surface height when the surface map is active. For cave/height maps, the scanner uses the stored terrain column height from that same cut, then `Chunk::biome` reads the quart-biome ID at that exact Y.
- `world_biomes!(game)` resolves the active world's biome table, including data-pack replacements and additions.
- Grass uses `Biomes::grass(id, x, z)` so the dark-forest and swamp modifiers are applied. Foliage, dry foliage and water use the resolved `BiomeInfo` values.
- `BiomeTile` is independent from terrain `Tile` and stores the biome ID plus all four 24-bit tint colours for each of the 256 columns.
- Biome stores are keyed by `Cut`, so surface and each cave/height slice cannot overwrite one another. Surface keeps the original `biomes/` directory and its `JMB1` files; each `belowY` cut stores its biome tiles in `belowY/biomes/`. Each store uses the existing PackBits codec, atomic temporary-file replacement, dirty-write retention and a 512-tile LRU target. Terrain and biome cut stores use deterministic least-recently-used eviction and normally keep at most four cuts resident. If every candidate has unsaved data and the disk rejects writes, the cache deliberately grows rather than discard explored data; this is a fail-safe exception, not a hard memory bound.
- Terrain and biome discovery now apply cache admission control. If every resident region/tile is dirty and cannot be written, new background scans pause instead of allowing RAM use to grow without bound; already resident regions can still be updated. Completed terrain/biome tiles remain pending until a cache slot can be persisted. Biome reads also distinguish transient I/O errors from missing files and refuse to overwrite an unreadable saved tile.
- Partial scan bookkeeping is pruned to a 16-chunk radius around the player, limiting abandoned in-progress tiles on low-memory devices.
- World-map biome tint composition loads each required biome chunk tile once per 128×128 map image and reuses its local 16×16 samples, rather than performing a biome-store lookup for every visible pixel. This reduces repeated cache/LRU work while preserving the same grass, foliage and water colour selection.
- Terrain scans now resume column-by-column under the 2.5 ms frame budget instead of completing all 256 columns before checking time. A partial `Tile` is held privately per cut/chunk/revision and becomes visible to the minimap and world map only after all columns are complete. Changing terrain-scan settings or the dimension invalidates partial work; travelling prunes distant partial progress even on frames that return early at the budget. The scan still reads only already-loaded chunks and does not request or generate chunks. This bounds ordinary scan work per frame, although a single unusually tall cave-column traversal remains indivisible.
- Biome scans read only already-loaded chunks and use a separate revision cache per cut. The 1.8 ms frame budget is checked per column, not only after a full 256-column chunk. Incomplete work is retained as a resumable partial tile and published atomically only after all columns finish, so slow devices neither exceed the whole-chunk budget nor starve the same chunk by restarting at column zero. A world-revision or terrain-scan-setting change invalidates partial and completed biome samples. Distant scan bookkeeping is pruned without deleting persistent map data.
- Terrain and biome cut stores now use deterministic least-recently-used eviction, and retain their recency metadata when a world folder is temporarily held after a failed save. When the oldest cut cannot be saved, eviction tries the next-oldest candidate; dirty data is never discarded merely to satisfy the resident-cache target. During persistent disk failures the cache can temporarily exceed four cuts by design: preserving unsaved exploration takes priority over a hard memory cap. Background scanning of both the surface and every 16-block cave/height cut is enabled by default, so the map keeps those layers populated even while the player is elsewhere; either scan can be disabled in Block Map settings to reduce work on constrained devices.
- Missing region/biome files are cached as absent, but transient read errors (for example, a temporary device or permission failure) are not. The map retries those reads later instead of permanently treating a temporarily unreadable explored area as unexplored. Terrain writes are also blocked while an existing region is unreadable: the scanner cannot create an empty replacement region and accidentally erase the other explored chunks in that same region. Directory-index read failures likewise remain retryable rather than being cached as an empty map folder.
- Switching to a dimension with no known coordinate transform keeps the last valid world-map centre. The minimap does not pretend the player's coordinates belong to the other dimension when conversion is unavailable.

The capture and persistence code has unit tests for codec round trips, invalid/truncated data and per-chunk reload. The active Pavo core suite now runs in CI, including scan-filter and biome-colour helper coverage; Android packaging remains a separate validation stage. The chunk bridge now applies the Block Map filters during the actual loaded-chunk scan: flowers, plants/crops, leaves, stained glass and the configurable obsidian roof are filtered before selecting the visible column block, so filtered vegetation reveals the next eligible block below instead of leaving a hole. The accurate colour mode uses the active chunk biome's grass, foliage and water tints; Vanilla mode preserves the base map palette. Flower matching is based on known flower IDs and block classes rather than a broad `flower` substring, so flowering-azalea leaves are not accidentally hidden when flowers are disabled. Stained glass and stained-glass panes receive their dye colour when the Display Stained Glass option is enabled; disabling it makes those transparent blocks reveal the next eligible block below. Accurate colour mode also applies biome grass tints to grass blocks/grass plants and foliage tints to leaves, vines and azalea foliage. The JourneyMap-style Blend Grass, Blend Foliage and Blend Water controls are independent, so each tint family can be disabled without changing the others. Crop visibility has its own Show Crops setting rather than being coupled to the general plant filter. The first biome-colour presentation pass is now wired into both the full-screen world-map tile compositor and the minimap image compositor. A `Biome Colour Map` option is available under Block Map settings and a `Biome` toggle is present in the world-map toolbar. The compositors preserve terrain relief/light contrast while applying the correct stored grass, foliage or water tint according to each texel's terrain kind; both image caches include the biome-store revision so a newly scanned chunk refreshes without a terrain rescan. The light-level overlay now reads the same persisted packed sky/block-light byte in both the minimap and full-screen world-map compositor, including zoomed-out region overviews; both use one shared threshold predicate and restrict red marks to exposed land columns. This avoids the former minimap-only live-light path, which could disagree with the saved map or show different results between the two views. At the farthest zoom, each world-map texel uses a pre-aggregated aligned 8×8 chunk summary from its region overview; the summary is updated whenever a chunk changes, so a sparse explored chunk remains visible without 64 region lookups per pixel. At closer zooms, the compositor visits every covered chunk (at most 4×4), preserving explored terrain without approximate sample bias. Sky and block-light nibbles are averaged independently so byte carries cannot corrupt the packed light value. The world-map compositor also preserves incomplete status across its terrain and light-overlay passes, ensuring a partially loaded layer image is retried rather than cached as finished. The map toolbar now exposes both `Biome` and `Topo` directly. Its `Radar`, `Grid` and `Info` quick controls now toggle their respective overlays in place instead of navigating away to a settings page; the detailed settings pages remain reachable through `Options`. The settings hub now separates `Map Layers` from `Block Map`: the layer page groups biome/topography palettes, terrain relief, surface lighting and the light-level overlay, while Block Map retains map selection, cave/surface scanning and terrain-feature capture. The existing option keys and stored values are unchanged, so this menu reorganization does not migrate or discard saved settings. `Topo` activates the existing elevation palette with eight-block contour lines in the shared shading path used by the minimap and world map; `Biome` uses the stored world tints. These two colour palettes are mutually exclusive, while lighting remains an independent overlay/control. Water columns are now captured by the chunk bridge as `WATER` when the fluid is visible from above, with contiguous fluid depth stored in `Tile.depth`; waterlogged/sturdy-top blocks retain their own map colour. The scan follows Horizon's own minimap/vanilla MapItem rules and distinguishes water from lava, so the shared minimap and world-map compositor can finally apply the existing water-depth shading. This remains terrain shading, not a separate user-selectable water layer. Fluid depth now counts only contiguous blocks of the same fluid and includes the chunk's minimum Y coordinate, avoiding mixed water/lava depths and a missed bottommost block. Cave and height-layer shading now uses each column's captured propagated skylight (high nibble) and block light (low nibble); propagated skylight is scaled by the current day/night brightness, while block light remains independent. This preserves light entering cave cuts through openings without making sealed underground columns look like full daylight. Surface maps continue to follow the day/night clock or the forced day/night setting. Each terrain column now stores propagated skylight in the high nibble and emitted block light in the low nibble. New region files use the `ATL4` format; `ATL3` and `ATL2` files remain readable, with their legacy light byte interpreted as block light and no captured skylight. Shading scales captured skylight by the live day/night brightness, while block light remains independent, so exposed cave cuts can retain skylight without making sealed underground columns look like daytime. Biomes now follow the active cut's actual mapped column height rather than always borrowing the surface biome; surface files remain backward-compatible and cave-cut files are isolated by height. This still needs Android runtime verification. Water visibility is independently selectable, and cave biome tint has its own opt-in layer control: it applies only to `Cut::Below` maps, leaving the surface biome toggle independent. Both map views include the cave-layer choice in their image invalidation paths and reuse persisted biome samples without rescanning. The Info page now renders live coordinate, biome name, facing, dimension, chunk, sky/block-light and live weather rows under the minimap, with configurable alignment, text scale and background opacity. Independent minimap presets remain unsupported by this API-80 port. Biome lookup reads only the already-loaded player chunk and never loads or generates chunks.

## Pavo API-80 implementation status

The active Pavo mixin now wires the portable Atlas core into the built-in Android bundle:

- The existing Horizon minimap/radar renderer remains in place; Atlas continues to supply its terrain texture, radar dots and waypoint markers.
- `M` opens the full-screen world map using the published `screen_render_post` hook. It uses a modal paused-screen container with the pause menu hidden, rather than depending on the unavailable API-415 mod-screen hooks. In a normal singleplayer world this pauses the local world; multiplayer remains server-driven.
- The published API-80 mouse press/release hooks handle map buttons and waypoint markers. Android menu touches are routed through the same cursor and mouse-button path: finger press, movement and release pan the map once, with the frame bridge as the single consumer of cursor deltas. The direct touch handler must not pan the map a second time.
- Drag pans the map; `[` / `]` zoom; `Space` recentres; `B` creates a waypoint at the player; right-click creates one at the map pointer; `U` opens the waypoint list; `D` toggles drawing and `Z` undoes a stroke.
- The root mixin manifest is audited against the pinned API-80 hook registry by `scripts/check_atlas_api80.py`. Unsupported screen-wheel, screen-key and character hooks are not registered.

This is implementation status, not a device acceptance result. The Android build and a real in-game test of opening the map, panning, zooming, saving a waypoint, and seeing it on both map views are still required before calling the feature complete.

## Port order

1. Keep the current built-in Horizon Minimap available as a fallback.
2. Port Atlas's map data model, per-world/per-server persistence and waypoint manager.
3. Port the entity scan and radar (mobs, players, dropped items), with configurable categories and vertical fade.
4. Port world-map screen interactions, dimension switching, cave/layer modes and waypoint markers.
5. Port day/night shading and block-light contribution.
6. Add mobile-safe defaults: conservative map cache, capped update frequency, reduced entity scan rate, and settings to disable faces/icons and world-map background updates.
7. Add a Pavo built-in toggle and test the map on Android ARM64 before enabling it by default.

## Core test coverage

The workflow keeps two distinct test targets: `mod/atlas-upstream/Cargo.toml` protects the pinned upstream reference, while `mod/atlas-active-tests/Cargo.toml` compiles the exact adapted source injected by PavoHorizon (`mod/atlas.rs`). Both are required: passing upstream tests alone does not validate the active API-80 implementation. The active core also covers recovery from a lost pointer-up when the map closes, including clearing an in-progress slider and captured pointer buttons.

## Acceptance checks

- Waypoints survive closing and reopening a world and are isolated between worlds/servers and dimensions.
- Players and mobs appear with separate symbols and can be toggled independently.
- The map visibly darkens at night and lit blocks remain visible.
- The minimap and world map agree on player position, rotation, dimension and waypoint state.
- No duplicate minimap is drawn when Atlas is enabled.
- No unbounded queues or per-frame full-world scans; measure memory, CPU time and FPS on the target Android device.
- Existing Jade and Simple Voice Chat toggles and settings continue to work.

## Jade relationship

Jade remains a separate look-at information module. Atlas supplies map navigation and entity radar; it does not need to be registered as a Jade provider. Keep the two independent in the in-game Mods list.
