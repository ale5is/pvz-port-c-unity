# Android low-memory profile (2 GiB RAM target)

The Android build applies a conservative profile to the staged Horizon source. At game startup it reads `/proc/meminfo`; devices reporting at most 3 GiB of physical RAM receive runtime caps, while devices above that threshold keep their selected graphics settings. If the memory report cannot be read, the conservative profile is used. It does not edit the pinned upstream checkout, desktop build, or stable branch. The patch is idempotent and has a dedicated self-test in CI.

## Base defaults and automatic low-memory profile

| Area | Android default |
|---|---:|
| Render distance | 6 chunks |
| Simulation distance | 4 chunks |
| Frame-rate cap | 60 FPS |
| World internal render scale | 75% maximum on low-memory devices; UI/HUD surface remains at native scale |
| Texture top-mip budget | 96 MiB |
| Chunk worker threads | 2 |
| Mesh uploads | 8 sections / 2 MiB per frame (subject to the engine's tighter adaptive frame budget) |
| Particles | Minimal |
| Clouds, weather rendering, animated textures, entity shadows | Off |
| Smooth lighting and biome blend | Off / 0 |
| Entity render distance | 0.5 |
| Mipmaps | 2 |
| Far terrain detail | Reduced |
| Entity and cave culling | On |

On Android, JourneyMap's terrain discovery now runs every 2 frames with a 1.2 ms budget, biome capture every 4 frames with a 0.8 ms budget, portal/new-chunk discovery every 4 frames with 0.6 ms budgets, and minimap/map-tile uploads every 2 frames. Desktop scheduling is unchanged. This trades a small delay in newly explored map data for fewer frame-time spikes; map persistence and completed tile data are unchanged.

The entity radar samples the world every 100 ms instead of 50 ms, caps visible markers at 256 instead of 1,000, and selects the nearest markers before sorting them. This reduces repeated entity traversal and sorting on crowded servers while retaining the closest players and mobs.

JourneyMap's Android cache limits are also lower without deleting saved exploration: region cache 32 (desktop 160), overview cache 1,024 (desktop 4,096), biome tiles 256 (512), visible map tiles 96 (180), region reads 3 per frame (8), and shared-map region cache 2 (8). Evicted regions remain persisted on disk and are loaded again when needed. The combined theoretical cache ceilings are roughly 173 MiB lower; actual savings depend on how much of each cache is occupied.

These settings reduce both GPU work and CPU-side chunk generation/meshing pressure. The engine's existing Android upload scheduler continues to apply its frame-time-aware 1–3 ms upload budget and 1–4 MiB hard cap; the profile adds a stricter 2 MiB default cap. Fast Chunk Upload is now opt-in for this low-memory build: its 4 MiB override is not enabled by default, but users can still turn it on if chunk-upload stutter is worse than the additional per-frame memory traffic. The existing Android mesh/sound cache is reduced to 50 MiB total (10 MiB mesh + 40 MiB sound) for this profile; these are disposable decoded-audio and empty-mesh caches, not the total RAM or VRAM budget.

## Android scheduler hints and upload policy

Android Performance Hint Manager (ADPF) is enabled by default for new installs. On Android 13+ devices that expose the API, the client reports actual main-thread frame work against a 60 FPS target so Android can schedule CPU work more appropriately. The API is dynamically loaded; unsupported Android versions/devices simply do not create a session. Existing explicit user opt-outs remain respected. ADPF is a scheduling hint, not a frame-rate guarantee, and it does not replace GPU profiling.

Detailed GPU pass profiling remains off by default because collecting extra per-pass timings has overhead. The regular Android performance report remains available for measuring CPU/GPU frame times and memory/thermal behavior.

## Compatibility and user settings

- The automatic caps run only on Android devices with at most 3 GiB of physical RAM; desktop and larger Android devices retain their normal settings.
- Existing options.txt and horizon-graphics.txt values are loaded first. On low-memory devices, values above the caps are lowered and saved through the launcher's existing settings flow; values already below a cap are preserved.
- Fast Chunk Upload remains an explicit opt-in. When enabled, its 4 MiB upload allowance is retained; otherwise the low-memory profile caps uploads at 2 MiB per frame.
- Resource bundle loading is sequential on low-memory devices to reduce peak RAM while the UI atlas and world tables are prepared. This can lengthen startup; the two chunk workers remain available once the world is running.
- The 75% limit applies to the world's internal render target, not the touch UI/HUD surface. High-resolution block textures are downscaled to fit the 96 MiB atlas budget rather than dropping texture layers; shader packs and PBR maps still need separate testing.

## Android memory-pressure response

Winit forwards Android's critical `onLowMemory` callback to `ApplicationHandler::memory_warning`. The Android app now handles it instead of silently ignoring it:

- The decoded sound cache is cleared and its hash-map allocation is shrunk. Active sounds continue because playing channels retain their own `Arc` references to sample data.
- The disposable mesh/sound cache budget is reduced from 50 MiB to 24 MiB for the rest of the session, limiting future cache growth.
- Optional GPU resources are dropped: cached menu blur, vanilla post-effect targets, OIT transparency buffers, frame-scale targets, and opaque output targets. They are recreated lazily if needed.
- The handler also trims a renderer that is being prepared on the loading screen.

This callback is a last-resort response to Android's critical low-memory notification, not a continuous memory monitor. It does not delete worlds, resource packs, JourneyMap's persistent exploration data, or currently playing sounds. Dropping optional GPU targets can cause a one-time rebuild/stutter if those effects are used again.

## FPS expectations and validation

60 FPS means a frame-time budget of 16.67 ms. A software default cannot guarantee that on every 2 GiB phone: GPU class, screen resolution, thermal throttling, world complexity, server load, Android background apps, and resource packs all matter. The goal is to make the default workload appropriate for low-memory phones and then validate real devices.

For acceptance testing, record a performance report from the Android performance diagnostics while playing the same reproducible world/route for at least 3 minutes. Check average and 1% low frame times, CPU/GPU timings, chunk generation/meshing spikes, memory pressure, and sustained thermal behaviour. Do not call the 60 FPS target achieved until this device test passes without crashes or memory kills.
## Renderer code path: indirect terrain multi-draw

The pinned Horizon renderer previously disabled indirect multi-draw on Android unconditionally, even when the selected GPU/device exposed both required capabilities. That forced the CPU to issue terrain section draws individually. The Android build patch now removes only this extra platform veto: Horizon still enables the path only when the device reports `INDIRECT_FIRST_INSTANCE` and `INDIRECT_EXECUTION`. Devices that do not expose both capabilities continue using the existing direct-draw path. This is a real renderer submission-path optimization, not a graphics-setting change. It is compile-validated by the Android workflow; its FPS benefit must still be measured on supported physical GPUs, and it does not guarantee that every Android GPU supports indirect draws.
