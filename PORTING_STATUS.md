# Port status — PavoHorizon Android

## Simple Voice Chat
- API-80 adapters for key, command, frame and native mod networking hooks.
- Receives standard `voicechat:*` custom payloads from Java servers and sends raw serverbound payloads through the pinned Horizon 0.7.8 connection.
- Mirrors control messages through `horizon:mod_net` when the server advertises Horizon mod networking.
- Remote-client lifecycle detection, server-host resolution, queued reconnect handshakes and player-position updates are implemented.
- Bundled client protocol/session/audio Rust sources and vendored libopus 1.4 sources.
- Android microphone permission is declared and requested at runtime.
- Physical-device microphone, playback, UDP and interoperability tests remain outstanding.

## Jade API-80 adaptation
- Jade is registered as a native mod and has a configurable look-at HUD for blocks, mobs, dropped items, armor stands, item frames, paintings, boats, minecarts, falling blocks, and block/item display entities.
- Native mods compiled into Horizon can register client-side block and entity detail providers through crate::game::jade::register_client_block_provider and crate::game::jade::register_client_entity_provider; callbacks append plain-text rows to the HUD. This is a local compile-time extension point for blocks, entities and dropped items, not yet Jade's remote server-provider protocol or a dynamically loaded plugin API.
- Target selection compares ray distances and keeps block occlusion; each newly added target family has an independent persistent toggle.
- Block information includes translated names, registry IDs, mod namespace, coordinates, relative coordinates, block face, distance, state properties, hardness, harvest tool, crop progress, redstone, note blocks, TNT, beehive honey, block-state amounts and optional access-state labels (open/closed, waterlogged, lit, locked, powered, active, cracked, etc.).
- Optional block-entity data providers read Horizon's loaded client data for chests, furnaces, brewing stands, jukeboxes, lecterns, spawners, trial spawners, vaults, beehives, campfires, crafters, beacons, sculk, command blocks, shelves, signs, brushable blocks, end gateways and mod block entities.
- Entity information includes health, armor, equipment, effects, villager profession, tame state, horse stats, optional variants for axolotls/rabbits/parrots/foxes and registry-backed wolves/cats/frogs/pigs/cows/mooshrooms/chickens/zombie nautiluses, and access states for charged creepers, powered withers, curing zombie villagers, hornless goats, bees, slimes/magma cubes and copper golems, plus configurable baby-growth / breeding information. Growth and breeding details are disabled by default.
- The next-drop provider now reads Horizon's ticking mob timers: chicken next-egg cooldown, armadillo next-scute cooldown and sniffer dig cooldown (the sniffer brain memory TTL). Allay duplication cooldown is shown under breeding details. No client-side timer is fabricated.
- Item and block mod namespaces use independent persistent settings. Item names are taken from Horizon's translated stack tooltip; leather armour icons use the native item renderer and preserve dye components.
- Four selectable overlay themes (dark, light, purple and high contrast) are persisted. Extra entity reach is configurable from 0 to 8 blocks and applies to mob, item, armor-stand, boat, minecart, falling-block and display-entity ray tests. Theme colours use Horizon's RGBA packing, and the incorrect-tool X and health heart explicitly use pure red (`rgba(255, 0, 0, 255)`).
- Background opacity is configurable from 20% to 100% in five steps and by `/jade opacity <20..100>`; it is applied to the overlay panel background. Nine overlay anchors (top/middle/bottom × left/center/right) can be selected in settings or with `/jade position <anchor>`. Next-drop cooldowns are enabled by default and have their own toggle; block access-state labels, entity access states, fluid display and the supported entity-variant provider have independent toggles and are off by default. Jade has configurable overlay and details keybinds, plus `/jade show|hide`, `/jade id on|off`, `/jade coords on|off`, `/jade states on|off`, `/jade theme <name>`, `/jade reach <0..8>`, `/jade set <setting> on|off`, `/jade profile save|load <name>`, `/jade ignore|unignore block|entity|item <id>` and `/jade clear-ignores`.
- Settings are stored through Horizon's native-mod settings directory and are verified after writes. UI labels include eight languages (English, Spanish, Portuguese, French, Italian, German, Japanese and Chinese).
- Still not full parity with Jade-Horizon: no remote server provider protocol / cross-mod provider registration API, no full-screen draggable config editor or profile browser (profiles are command-managed), no theme sprite/nine-slice assets or opacity/scale sliders, and no boss-bar overlap integration, TTS, perspective-camera targeting, recipes/uses or full accessibility provider screens. Ignore lists and profiles are command-managed rather than edited in a dedicated screen. Some block-entity details are generic snapshots rather than every upstream Jade provider.
- Upstream reference: https://github.com/Joeypc6/Jade-Horizon, revision 9f63f5c78c5e4938d4544c9567e06feb45649656.
- Jade is licensed CC BY-NC-SA 4.0; this adaptation is non-commercial and must retain that licence.

## Build
- Pinned Horizon source: `68a2c4dd1b9a9e511ad3758a79ab772b6f9e5b29` (0.7.8, native hooks API 80).
- Android target: ARM64 (`arm64-v8a`) using Horizon 0.7.8's existing minimum Android 9 (API 28). No Android 5.1 or ARMv7 compatibility target is part of this JourneyMap build.
- Application label: `PavoHorizon`; application ID: `com.ale5is.pavohorizon`.
- APK output name: `PavoHorizon-1.0.0.apk`.
- The APK workflow downloads every artifact from the pinned 26.3 manifest before Horizon preparation, verifies SHA-1, retries transient failures, and explicitly requires the LWJGL FreeType jar that previously caused a preparation failure.
- The API-80 bridge no longer relies on a `Remote::save_folder` field absent from Horizon 0.7.8; local world identity uses only the world-icon parent folder. If that path is not ready during a world transition, local scanning pauses and the previous world is detached rather than reusing its key. Remote server-name/domain folder modes read the saved server list once per connection.
- Independent 16-block height bands are pre-mapped by default, including above-ground altitude changes; the surface map remains its own separate cut. The setting is configurable as Always Map Height Layers. Auto mode still selects the surface or current cave slice for the live minimap.
- The obsolete duplicate bridge adapter block was removed; the source audit checks that the active bridge has one definition for each entry point and no unsupported remote save-folder access.
- Terrain, biome and portal scans share one nearest-first loaded-chunk ordering per frame instead of independently allocating and sorting the same chunk list.
- The native frame hook exits immediately while JourneyMap is disabled. On the enabled-to-disabled transition it closes the map, releases Android touch keys, hides the on-screen keyboard and flushes pending map writes once.
- Minimap RGBA texture uploads are change-driven instead of cloning, alpha-processing and uploading the full image on every frame. Opacity and visibility invalidate the image key; a two-second refresh restores the sprite after a GUI-atlas rebuild.
- Android uses smaller per-cut resident LRU caches (16 terrain regions, 512 overview summaries and 128 biome tiles). Dirty data is written before eviction; the full explored map remains on disk, so this does not reduce render distance, loaded chunks or exploration range. Desktop cache limits remain unchanged.
- The APK workflow runs on pushes to the development branch and manual dispatch. A build is validated only after the ARM64 job, package/signature audit, checksum generation and artifact upload all succeed; no GitHub Release is created by this workflow.
- Build #1008 succeeded for commit `1950882019266a1986084fad191a379c1d4a3181` and produced the signed `PavoHorizon-1.0.0-Android-arm64-v8a` artifact. It is a verified baseline; later source changes require their own successful run and artifact.
- Physical-device acceptance remains outstanding for sustained frame pacing, memory use on 2 GB devices, microphone/audio, UDP and server interoperability.
