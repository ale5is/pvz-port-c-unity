# PavoHorizon 1.0.0

PavoHorizon is an Android build based on Horizon 0.7.8, with integrated JourneyMap, Jade and Simple Voice Chat modules. The Android release targets `arm64-v8a` and retains Horizon 0.7.8's minimum Android 9 (API 28). The Pavo application version is independent of the underlying Horizon engine version.

The target is the Android APK, not a dynamically loaded desktop `.hnmod`. Horizon 0.7.8's `launcher/src/native_mods.rs` compiler builds a desktop `horizon-client` executable; its toolchain does not target Android. The Android app has its own `tools/android_build.py` pipeline. This port therefore uses the same pinned `horizon-mixins` source transformation directly on the Android source tree, then compiles `horizon-android`.

## Build

1. Obtain a clean Horizon source checkout at tag `v0.7.8` (commit `68a2c4dd1b9a9e511ad3758a79ab772b6f9e5b29`).
2. Install Rust/Cargo, Python, Android SDK, NDK `28.2.13676358`, build-tools `35.0.0`, and a JDK.
3. Prepare the Android engine data in that checkout once with `python tools/android_prepare.py`.
4. From this repository, run:

```sh
python scripts/build_android_port.py --horizon-source /path/to/starling --abi arm64-v8a --sdk /path/to/Android/Sdk --java-home /path/to/jdk --trust-native-code
```

The script restores the exact pinned `horizon-mixins` source from a hash-verified mirror, compiles its CLI locally, applies the API-80 bundle to a separate staged source tree, copies the prepared engine data, and invokes Horizon's own Android build script. This avoids relying on Cargo's Git transport for the pinned upstream revision. Use `--check-only --trust-native-code` first to type-check without packaging an APK. The trust flag is required because Cargo executes the mod's reviewed build script.

The Opus C/H source is kept under `mod/data/vendor/` because Horizon mixin bundles only permit C/H files inside the `data/` payload area. The mixins staging process places it under `native-data/simple-voice-chat/vendor/`, where the crate build script reads it.

The Android release workflow builds only ARM64 and retains Horizon 0.7.8's minSdk 28, with the persistent v2 signing key (v1 signing is not required at minSdk 28). Real-device installation, microphone permission, audio capture/playback, UDP connection and server interoperability still require runtime testing.

The launcher version is stored in `PAVO_VERSION`. Android in-place updates require the persistent signing key described in [Android updates](docs/ANDROID_UPDATES.md). The current Horizon engine pin remains 0.7.8.

**JourneyMap** is the target map system for PavoHorizon. The historical upstream reference, Horizon Atlas 0.3.0, is vendored under `mod/atlas-upstream/` for feature comparison only; its API-415 `.hnmod` is not copied into Android. The active implementation is adapted into Pavo's built-in API-80 bundle for Horizon 0.7.8 and is branded JourneyMap in the mod metadata and visible HUD. It includes the minimap/world-map and waypoint port, independent capture and persistence of real biome IDs and grass/foliage/water tints, and selectable Biome Colour Map and Topo elevation-contour layers shared by both minimap and world map. The adapted core and menu/HUD behavior are implemented and covered by upstream plus active-core tests. The Android bridge uses change-driven minimap texture uploads, a single nearest-first chunk ordering for background scans and smaller disk-backed LRU caches without restricting exploration range. Physical-device acceptance is still pending; API-80 limitations include the missing screen mouse-wheel hook (Android uses pinch zoom) and runtime validation of camera/IME behavior. Internal `atlas` storage identifiers are retained to preserve existing maps and settings. See [the JourneyMap port plan](docs/ATLAS_PORT_PLAN.md).

## Source layout
- `mod/`: adapted hooks, Rust client, protocol and audio implementation.
- `mod/data/vendor/`: vendored libopus 1.4 C/H sources.
- `scripts/build_android_port.py`: Android source-transform/build pipeline.
- `scripts/package_hnmod.py`: packages a desktop native-mod bundle; it is not the Android APK builder.

See [port status](PORTING_STATUS.md) and [upstream pins](UPSTREAM.md).
