# Android Submit Thread: port and validation

## Origin

The implementation is adapted from Starling 0.9.1, commit `8eb271b31629aa7941618596b70ca93fc576fcb5`, specifically its render queue worker in `crates/sunrise-client-render/src/gfx/submit.rs`. Starling reported about 5% more FPS in one CPU-bound Adreno 740 superflat test (314 vs 299 FPS) and explicitly warns that the feature can cause stuttering. This is a device- and scene-specific result, not a PavoHorizon performance guarantee.

## PavoHorizon port

The port is applied to the pinned Horizon 0.7.8 source by `scripts/patch_android_submit_thread.py`.

- Adds an Advanced graphics setting named **Submit Thread**, enabled by default on Android and saved as `submitThread` in `horizon-graphics.txt`.
- The setting applies at the next game start, because the worker is created with the renderer.
- The worker owns frame command-encoder finalization, queue submission and surface presentation.
- Queue access on the render thread waits for the outstanding worker frame before issuing later queue operations, preserving GPU queue ordering.
- Offscreen renderers do not create the worker.
- The ordinary synchronous renderer remains the fallback.

## Conservative eligibility

The worker is used only for window frames when the present mode is not FIFO (VSync off), and only when all of these conditions hold:

- the first renderer frame has already completed;
- no Android graphics-startup marker is pending;
- the surface does not need reconfiguration;
- no screenshot/readback or GPU error-scope check is active;
- GPU frame timers/stages and occlusion-culling callbacks are absent;
- HDR and shader-pack pass timing are inactive.

All other frames use the original synchronous path. In particular, normal VSync/FIFO gameplay does not use this worker, matching Starling's own eligibility gate. The UI setting can be disabled if a device exhibits stuttering.

## Validation still required

1. Confirm the Android ARM64 CI build compiles the patched renderer and runs the patch self-test.
2. Test on a real Android phone with VSync off and a reproducible scene; compare Submit Thread On/Off with the same world, resolution, render distance, resource packs and thermal state.
3. Compare p50/p95/p99 frame time and CPU time, not only average FPS. Reject the change on any visual corruption, crash, sustained stutter or memory regression.
4. Repeat with VSync/FIFO to confirm behavior is unchanged.
5. Do not claim a 60 FPS result without a sustained physical-device measurement.

No resolution, render distance, simulation distance or visual-quality setting is changed by this feature.
