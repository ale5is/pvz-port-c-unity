# Starling Submit Thread Android port

## Upstream reference

- Starling release: https://github.com/starling-client/starling/releases/tag/v0.9.1
- Upstream renderer queue: https://github.com/starling-client/starling/blob/v0.9.1/crates/sunrise-client-render/src/gfx/submit.rs
- PavoHorizon base: Starling/Horizon source pinned at `68a2c4dd1b9a9e511ad3758a79ab772b6f9e5b29` (Horizon 0.7.8 renderer/API baseline).

Starling v0.9.1 reports about 5% more FPS on its Adreno 740 superflat benchmark (314 vs 299 FPS). This is an upstream, device- and scene-specific result, not a prediction for PavoHorizon or a 2 GiB phone.

## PavoHorizon adaptation

The Android build patch wraps the pinned `wgpu::Queue` in a queue that can finish, submit and present eligible window frames on a dedicated worker thread.

- The Advanced graphics setting is named **Submit Thread**. It defaults on for Android and is saved in the graphics settings; changing it takes effect on the next renderer start.
- If thread creation fails, the renderer falls back to synchronous submission.
- A single completion channel is reused instead of allocating a new channel per frame. The render thread waits before its next queue access, preserving submission order, and records the time spent waiting.
- The worker is not started for offscreen renderers.
- Frames remain synchronous when presentation is FIFO/VSync, during first-frame startup or reconfiguration, or when screenshot/readback, HDR, GPU timers/stages, occlusion culling or pass timing is active.
- If a device stutters with the worker enabled, turn **Submit Thread** off and restart.

This patch does not lower render resolution, render distance, chunk distance, texture quality or simulation distance. It changes eligible frame submission scheduling only.

## Validation

A successful ARM64 build proves that the adapted source compiles and packages; it does not prove a frame-rate improvement or runtime stability on a physical phone.

For an A/B test, keep the same phone, world, camera path, resource packs, resolution, render distance and VSync mode. Warm the device to a stable thermal state, record at least three minutes with Submit Thread on, then repeat with it off and restart between runs. Compare average and p95/p99 frame time, CPU/GPU time, slow-frame events, memory pressure and thermal status. Do not combine the upstream 5% result with PavoHorizon measurements or claim sustained 60 FPS without device data.

The pinned Horizon source already contains an opt-in local Android performance recorder at `crates/horizon-client/src/android/performance.rs`. It writes bounded JSONL reports locally (up to 30 minutes and 8 MiB, retaining the latest three); its timing notes warn that GPU timestamps may be unavailable and that nested CPU spans must not be summed.

## Additional quality-preserving Android optimizations

The staged Android build also applies two reviewed patches from the isolated Android optimization branch:

### Low-memory safeguards

- Reads `/proc/meminfo` once and classifies devices with at most 3 GiB RAM (or unavailable memory information) as low-memory.
- Uses sequential resource preparation on those devices to reduce peak memory during loading; this can increase loading time but does not lower in-game quality.
- Enables Android entity visibility culling by default on new installs while respecting an explicitly saved player preference.
- Enables Android performance hints (ADPF) by default; detailed GPU profiling remains off unless requested.
- On Android memory warnings, clears decoded audio samples and releases optional render targets such as menu blur, post effects, OIT, frame scaling and opaque output. Those targets are lazily recreated when the corresponding feature is used again.
- Does not clamp render distance, simulation distance, FPS, or resolution scale.

### Indirect terrain multi-draw

Horizon 0.7.8 disabled Android indirect terrain multi-draw. The port restores the earlier 0.7.7 path only when the player enables GPU batching and the adapter/device advertise both `INDIRECT_FIRST_INSTANCE` and `INDIRECT_EXECUTION`. Unsupported devices retain direct draws. The default Late Sky setting is unchanged.

These are separate from Submit Thread: memory safeguards are automatic on low-memory Android devices, while multi-draw remains opt-in and capability-gated.
