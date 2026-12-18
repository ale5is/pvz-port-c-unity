# Android GLES2 terrain sprite animation+ßuÁ‚ùÁT Frame v1 field 63

The GLES2 terrain atlas animation clock is owned by Runtime, not by
Gles2GameBackend. Game::frame places the vanilla Game::ticks value in Frame v1
field 63 (U64); Runtime decodes the exact eight little-endian bytes without
narrowing and evaluates the pack's RenderAssets.animations.

## Ownership and upload transaction

- CachedAssets.sprite_animations retains cloned SpriteAnimation definitions.
  Their frame pixels and clips are Arc-backed by Horizon; the cache clone does
  not duplicate the large frame buffers.
- Gles2SpriteAnimationTracker.collect_updates receives the active resident
  atlas layers and returns only blends that differ from the last acknowledged
  upload. The active-layer list is sorted by Runtime before binary-search
  filtering.
- Runtime performs all changed-layer uploads through its checked
  update_atlas_layer path before begin_frame clears the back buffer.
- The tracker commits only after every upload succeeds. Any failure aborts the
  pending batch and returns the error before clear/draw; the next frame retries
  every unacknowledged layer. Atlas pixels from earlier successful uploads are
  retained in CachedAssets.animated_layers, so retries and context restoration
  remain deterministic.
- A successful initial atlas/resource-pack installation resets the tracker.
  The current backend still rejects a second atlas generation fail-closed;
  it does not pretend to support transactional pack replacement.
- EGL context recreation deliberately does not reset the tracker or clear
  animated_layers. Both context-recovery paths replay the last successfully
  uploaded animated pixels into the new GL atlas. The acknowledged blend state
  remains valid because the restored atlas contains that exact cached image.

## Verification

tools/check_android5_gles2_terrain_sprite_animation.py guards the Frame v1
decode, cache ownership, active-layer filtering, upload/abort/commit ordering,
pre-clear placement, resource-install reset, EGL pixel-cache replay and Rust
test coverage. The gles2_terrain::tests Rust suite exercises first upload,
unchanged blend suppression, interpolation changes, abort/retry, reset after
atlas replacement and inactive-layer filtering.

These are host-side contract/Rust checks, not an ARMv7/API-22 build or a
physical Mali-450 device test.
