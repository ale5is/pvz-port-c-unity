# PavoHorizon native mod bundle

This bundle targets the pinned Horizon 0.7.8 source and native hooks API 80.

## Simple Voice Chat
The bundle contains the API-80 adaptation of Simple Voice Chat 2.6.x client protocol compatibility version 20, including:
- Standard `voicechat:*` custom payload receive/send for Java servers.
- Horizon dedicated-server relay mirroring through `horizon:mod_net` when advertised.
- CPAL Android audio backend and vendored libopus 1.4 sources.
- Runtime Android microphone permission request.
- Remote-client lifecycle, server host resolution and reconnect handling.

## Jade
The API-80 adaptation provides a configurable in-world look-at overlay for blocks, mobs, dropped items, armor stands, item frames, paintings, boats, minecarts, falling blocks and block/item display entities. It also includes:
- Block names, registry IDs, mod namespaces, coordinates, block-state properties, hardness, harvest tools and supported crop/redstone/note-block/TNT/beehive details.
- Optional block-entity details for supported vanilla containers and special blocks.
- Entity health, armor, equipment, effects, villager profession, tame state, horse stats, supported variants and entity access states.
- Chicken egg, armadillo scute, sniffer digging and allay duplication cooldowns.
- Optional water/lava targeting, block access states, entity reach, ignore lists, profiles, overlay anchors, opacity and four themes.
- Persistent settings, keybinds and /jade commands.
- Native mods compiled into Horizon can register local block/entity detail callbacks with crate::game::jade::register_client_block_provider, crate::game::jade::register_client_entity_provider and crate::game::jade::register_client_item_provider.

The provider callbacks are a compile-time client extension point only. They do not yet implement Jade's server request/data protocol, server-side provider registration, or dynamic third-party mod loading. Other parity gaps include the full draggable configuration editor/profile browser, original theme sprites/nine-slice rendering, boss-bar overlap, TTS, perspective-camera targeting, recipe/uses screens and complete accessibility providers. Some block-entity and entity details remain partial. This is not full Jade-Horizon feature parity.

Upstream reference: https://github.com/Joeypc6/Jade-Horizon, revision `9f63f5c78c5e4938d4544c9567e06feb45649656`. Jade is licensed CC BY-NC-SA 4.0; this adaptation is non-commercial and must retain the same licence. See `LICENSE` and `THIRD_PARTY_NOTICES.md`.

The JourneyMap Android workflow builds a public `arm64-v8a` APK for Horizon 0.7.8 with `minSdkVersion 28` (Android 9). This task does not target Android 5.1/API 22 or `armeabi-v7a`. The APK must pass package, ABI, min-SDK and APK Signature Scheme v2 checks. Only a successful workflow run with its artifact checks passing should be treated as a valid build. Runtime behavior still requires installation and testing on physical Android devices.


## JourneyMap

The PavoHorizon JourneyMap adaptation is integrated as a built-in native mod for the pinned Horizon 0.7.8 hooks API 80. Its visible name is **JourneyMap**; the internal `atlas` identifier and existing `/atlas` setting keys are retained for saved-setting and compatibility continuity. The implementation includes the shared minimap/world-map terrain store, cave and surface cuts, biome and topography layers, lighting, water depth, map panning/zoom, waypoints, radar markers, map settings pages and Android Back/touch input handling.

The API-415 upstream reference is kept separately under `atlas-upstream/` for comparison and standalone core-logic tests; it is not injected into the Android bundle. Pavo's active API-80 implementation lives in `atlas.rs`, `atlas_bridge.rs` and the native HUD/screen adapters. The upstream and adapted core test suites are separate and both are required. Device acceptance still requires installing the built APK and checking the minimap, full-screen map, touch gestures, waypoints and layer consistency on the target Android hardware. See `docs/ATLAS_PORT_PLAN.md` for implementation details and remaining validation work.
