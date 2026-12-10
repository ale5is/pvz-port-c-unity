# Android performance profile (2 GiB RAM target)

The Android optimization branch improves the renderer and runtime without reducing the player's chosen visual range or image resolution. It does **not** force a lower render distance, simulation distance, world resolution, FPS cap, texture budget, particle setting, shadow setting, mipmap level, weather setting, or graphics preset. Existing `options.txt` and `horizon-graphics.txt` choices are preserved.

The Android build applies only behavior-level optimizations that do not intentionally change the picture: capability-gated indirect terrain multi-draw, entity visibility culling, Android-appropriate GPU memory allocation hints, ADPF scheduling hints, efficient resource preparation, and memory-pressure cleanup. The patch is applied to the staged Horizon 0.7.8 source only; the pinned upstream checkout, desktop build, and stable branch remain unchanged. CI includes an idempotence/self-test for the patch.

## No forced graphics or distance limits

| Setting | Behavior |
|---|---|
| Render distance | Player-selected value; no automatic cap |
| Simulation distance | Player-selected value; no automatic cap |
| World render resolution | Player-selected value; no automatic downscale |
| FPS limit / VSync | Player-selected value; no forced 60 FPS cap |
| Texture budget / mipmaps | Engine and player settings; no 96 MiB clamp |
| Chunk workers | Horizon's normal hardware-aware selection; no fixed 2-worker clamp |
| Clouds, weather, particles, shadows, animated textures | Player-selected values are preserved |
| Chunk upload budget | Horizon 0.7.8's adaptive frame-time budget is retained; it is not a chunk-distance cap |

The launcher also exposes optional **Super Performance Mode**, **Battery Performance Mode** and **Max FPS Mode** controls. They are not part of this branch's low-memory defaults and must not be silently enabled for the benchmark: their descriptions indicate changes to clouds/particles or VSync/FPS behavior. Keep the same user-selected mode and visual options for every A/B run; do not use a preset that changes the picture or frame cap as evidence for the base optimization.

Entity visibility culling is enabled on Android. It skips drawing entities hidden behind opaque terrain; it does not remove entities from simulation, change entity distance, or reduce chunk distance. Horizon's cave culling remains enabled as before.

Horizon 0.7.8's existing Android chunk-upload budget is retained: under normal conditions it is bounded by the upstream frame-aware policy (2 MiB / 2 ms when GPU batching is off, 4 MiB / 3 ms when on), and it tightens when frame time is already high or the player is interacting. This limits work submitted in one frame to reduce stalls; it does not cap render distance, simulation distance, chunk generation workers, or world resolution.

## Runtime and memory behavior

On Android, JourneyMap's terrain discovery now runs every 2 frames with a 1.2 ms budget, biome capture every 4 frames with a 0.8 ms budget, portal/new-chunk discovery every 4 frames with 0.6 ms budgets, and minimap/map-tile uploads every 2 frames. Desktop scheduling is unchanged. This trades a small delay in newly explored map data for fewer frame-time spikes; map persistence and completed tile data are unchanged.

The entity radar samples the world every 100 ms instead of 50 ms, caps visible markers at 256 instead of 1,000, and selects the nearest markers before sorting them. This reduces repeated entity traversal and sorting on crowded servers while retaining the closest players and mobs.

JourneyMap's Android cache limits are also lower without deleting saved exploration: region cache 32 (desktop 160), overview cache 1,024 (desktop 4,096), biome tiles 256 (512), visible map tiles 96 (180), region reads 3 per frame (8), and shared-map region cache 2 (8). Evicted regions remain persisted on disk and are loaded again when needed. The combined theoretical cache ceilings are roughly 173 MiB lower; actual savings depend on how much of each cache is occupied.

JourneyMap keeps its existing bounded caches and paced discovery/upload work to avoid large bursts while preserving saved exploration. Cache eviction removes only disposable in-memory entries; persisted map data remains on disk. Fast Chunk Upload remains opt-in. The Android memory-pressure handler can temporarily reduce disposable cache growth after the OS reports critical memory pressure; it does not impose a permanently smaller graphics or chunk-distance configuration.

## Android scheduler hints and upload policy

Android Performance Hint Manager (ADPF) is enabled by default for new installs. On Android 12+ (API 31+) devices that expose the API, the client reports CPU-side frame work (including submission waits, not GPU execution time) against a 60 FPS target so Android can schedule CPU work more appropriately. The API is dynamically loaded; unsupported Android versions/devices simply do not create a session. Existing explicit user opt-outs remain respected. ADPF is a scheduling hint, not a frame-rate guarantee, and it does not replace GPU profiling.

Detailed GPU pass profiling remains off by default because collecting extra per-pass timings has overhead. The regular Android performance report remains available for measuring CPU/GPU frame times and memory/thermal behavior.

## Compatibility and user settings

- No render-distance, simulation-distance, world-resolution, FPS, or texture-budget caps are applied by this optimization profile.
- Player graphics settings are not rewritten or saved by the low-memory detector.
- Resource bundle preparation is serialized on devices with at most 3 GiB of RAM to reduce peak startup memory; this may lengthen loading but does not reduce in-world chunk worker count.
- Memory-pressure cleanup runs only after Android reports critical memory pressure; optional caches are not permanently constrained during normal play.

## Android memory-pressure response

Winit forwards Android's critical `onLowMemory` callback to `ApplicationHandler::memory_warning`. The Android app now handles it instead of silently ignoring it:

- The decoded sound cache is cleared and its hash-map allocation is shrunk. Active sounds continue because playing channels retain their own `Arc` references to sample data.
- The disposable cache budget is reduced temporarily for the rest of the session, limiting future cache growth.
- Optional GPU resources are dropped: cached menu blur, vanilla post-effect targets, OIT transparency buffers, frame-scale targets, and opaque output targets. They are recreated lazily if needed.
- The handler also trims a renderer that is being prepared on the loading screen.

This callback is a last-resort response to Android's critical low-memory notification, not a continuous memory monitor. It does not delete worlds, resource packs, JourneyMap's persistent exploration data, or currently playing sounds. Dropping optional GPU targets can cause a one-time rebuild/stutter if those effects are used again.

## FPS expectations and validation

60 FPS means a frame-time budget of 16.67 ms. A software default cannot guarantee that on every 2 GiB phone: GPU class, screen resolution, thermal throttling, world complexity, server load, Android background apps, and resource packs all matter. The goal is to make the default workload appropriate for low-memory phones and then validate real devices.

For acceptance testing, use Horizon 0.7.8's built-in Android performance recorder (no new profiler needs to be ported):
1. In the PavoHorizon launcher, open **Telemetry & Saves** (Spanish: **Telemetría y partidas**) and enable **Record gameplay performance** (Spanish: **Registrar el rendimiento del juego**). The recording begins when you press **Play**.
2. Reproduce the same world, route, camera movement and workload for at least 3 minutes. Keep render distance, simulation distance, resolution, backend, VSync/FPS cap, resource packs and graphics options identical between runs.
3. Return to **Telemetry & Saves** and choose **Export raw performance data (.jsonl)** (Spanish: **Exportar datos de rendimiento sin procesar (.jsonl)**). Copy/share the generated JSONL from Android Files.
4. The report includes frame-time and chunk-build telemetry. The underlying Horizon recorder also records frame/CPU/GPU percentiles, named CPU spans, worker task totals, streaming queues, pending mesh uploads, terrain draw calls, resident sections, GPU allocations, resolution/distance/present mode, and thermal status. **Detailed GPU Pass Profiling** is a separate option; enable it only for a targeted pass investigation because it adds overhead.
5. Repeat the same scene with recording disabled for the final FPS comparison, then repeat after the device cools. Record whether Android power-saving mode or thermal throttling was active.

The recorder is opt-in, retains the three newest reports, and bounds each run to 30 minutes / 8 MiB. Reports omit player coordinates, world names, seeds, chat, account tokens and server addresses; still review a report before sharing it. The full format and limitations are documented in the pinned source at `docs/android-performance.md`.

Do not call the 60 FPS target achieved until a physical 2 GiB device sustains the target in the same workload without crashes or memory kills, with frame-time percentiles and thermal behaviour recorded. A report collected with recording enabled is for diagnosis; the final FPS comparison must also be repeated with recording disabled.
## Renderer code path: indirect terrain multi-draw

The pinned Horizon renderer previously disabled indirect multi-draw on Android in two places: it did not request `INDIRECT_FIRST_INSTANCE`, and it vetoed the path after device creation. The Android build preserves the 0.7.7 opt-in GPU-batching behavior: only when that mode is enabled does it request the feature, and only when the adapter advertises it; it then uses indirect terrain multi-draw only when the device also reports `INDIRECT_EXECUTION`. This lets capable Vulkan mobile GPUs combine terrain section submissions and reduce CPU draw-call overhead. Unsupported devices retain the existing direct-draw path. It does not change resolution, chunk distance, geometry, textures, or the rendered image. The optimization is capability-gated; its actual FPS gain still requires testing on physical devices. The patch leaves the upstream Android Vulkan Late Sky default unchanged; it does not force a different sky order based only on the GPU vendor string.
