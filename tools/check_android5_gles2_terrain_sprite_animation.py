#!/usr/bin/env python3
"""Guard the Frame v1 field63 -> transactional GLES2 terrain animation path."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
native = (ROOT / "patches/horizon-078/gles2-native-build.py").read_text(encoding="utf-8")
terrain = (ROOT / "patches/horizon-078/gles2-terrain-adapter.py").read_text(encoding="utf-8")
backend = (ROOT / "patches/horizon-078/game/gles2_game_backend.rs").read_text(encoding="utf-8")
backend_checker = (ROOT / "patches/horizon-078/renderer-gles2-game-backend.py").read_text(encoding="utf-8")
abi = (ROOT / "patches/horizon-078/renderer-frame-v1-abi.py").read_text(encoding="utf-8")
game_source = (ROOT / "upstream/horizon-078/crates/horizon-client/src/game.rs").read_text(encoding="utf-8")
workflow = (ROOT / ".github/workflows/pavohorizon-078-android22-diagnostic.yml").read_text(encoding="utf-8")

def section(source: str, start: str, end: str) -> str:
    a = source.find(start)
    b = source.find(end, a + len(start))
    if a < 0 or b < 0:
        raise SystemExit(f"Missing source boundary: {start!r} -> {end!r}")
    return source[a:b]

runtime = section(native, "pub(crate) struct Runtime {", "impl Drop for Runtime")
initialize = section(runtime, "pub(crate) fn initialize(", "/// Release only the native window surface")
frame = section(runtime, "let native_frame_fields = self.renderer.validate_frame_v1", "let relative_origin = [0.0f32; 3];")
animation = section(runtime, "fn update_sprite_animations(&mut self, tick: u64)", "pub(crate) fn update_atlas_layer")
restore_current = section(runtime, "fn ensure_context_current(&mut self)", "pub(crate) fn initialize(")
restore_resume = section(runtime, "pub(crate) fn resume(", "pub(crate) fn is_initialized(")
atlas_update = section(runtime, "pub(crate) fn update_atlas_layer(", "fn frame_sequence_is_monotonic")

checks = {
    "Game::frame ticks already enter Frame v1 field63 as an exact U64": (
        "ticks: self.ticks" in game_source
        and "push_frame_bytes(&mut fields, &mut accumulated_payload_bytes, 63, 1, &frame.ticks.to_le_bytes())?;" in abi
    ),
    "Frame v1 scalar decoder validates field 63 as one 8-byte U64": (
        "decode_frame_v1_u64(field: &NativeFrameFieldViewV1" in native
        and "frame_v1_field_bytes(field, expected_id, 8)" in native
        and "decode_frame_v1_u64(bytes, field.element_count)" in native
        and "pub fn decode_frame_v1_u64(bytes: &[u8], element_count: u32)" in terrain
        and "u64::from_le_bytes(scalar)" in terrain
    ),
    "Runtime decodes field63 after native Frame validation without narrowing": (
        "self.renderer.validate_frame_v1(packet.descriptor(), generation)?" in frame
        and "decode_frame_v1_u64(native_frame_fields.field(63)?, 63)" in frame
        and "let frame_ticks: u32" not in frame
        and "let frame_ticks: f32" not in frame
    ),
    "CachedAssets retains cloned RenderAssets terrain animations": (
        "sprite_animations: Vec<horizon_client_render::sprites::SpriteAnimation>" in native
        and "sprite_animations: &[horizon_client_render::sprites::SpriteAnimation]" in initialize
        and "cached_animations.extend_from_slice(sprite_animations)" in initialize
        and "sprite_animations: cached_animations" in initialize
        and "&pack.render.animations," in backend
    ),
    "Runtime owns one tracker and reusable changed-layer staging": (
        "sprite_animation_tracker: horizon_client_render::gles2_terrain::Gles2SpriteAnimationTracker" in native
        and "sprite_animation_updates: Vec<horizon_client_render::gles2_terrain::AnimatedSpriteUpdate>" in native
        and "self.sprite_animation_tracker.collect_updates(" in animation
    ),
    "Tracker preserves active-layer culling and incremental committed state": (
        "active_layers: &[u32]" in terrain
        and "active_layers.binary_search(&animation.layer).is_err()" in terrain
        and "for (layer, blend) in self.pending_blends.drain(..)" in terrain
        and "self.last_blends.clear();" not in section(terrain, "pub fn commit_updates", "pub fn abort_updates")
    ),
    "Changed layers upload through Runtime checked atlas update path": (
        "self.update_atlas_layer(generation, update.layer, &update.pixels)" in animation
        and "self.renderer.update_atlas_layer(layer, rgba)?" in atlas_update
        and "assets.animated_layers.insert(layer, replacement)" in atlas_update
        and atlas_update.find("self.renderer.update_atlas_layer(layer, rgba)?")
        < atlas_update.find("assets.animated_layers.insert(layer, replacement)")
    ),
    "Every upload precedes tracker commit and any error aborts the batch": (
        animation.find("for update in &updates") >= 0
        and animation.find("self.update_atlas_layer(") < animation.find("self.sprite_animation_tracker.commit_updates()")
        and "self.sprite_animation_tracker.abort_updates();" in animation
        and animation.find("self.sprite_animation_tracker.abort_updates();")
        < animation.find("return Err(error);")
        and animation.find("self.sprite_animation_tracker.commit_updates();")
        < animation.find("updates.clear();")
    ),
    "Animation uploads run before framebuffer clear": (
        frame.find("self.update_sprite_animations(frame_ticks)?;") >= 0
        and frame.find("self.update_sprite_animations(frame_ticks)?;")
        < frame.find("self.begin_frame(generation, frame_clear)?")
    ),
    "Resource-pack atlas installation resets tracker only after successful GL init": (
        initialize.find("self.renderer.initialize(generation, sprite_pixels") >= 0
        and initialize.find("self.cached_assets = Some(cached_assets);") >= 0
        and initialize.find("self.cached_assets = Some(cached_assets);")
        < initialize.find("self.sprite_animation_tracker.reset();", initialize.find("self.cached_assets = Some(cached_assets);"))
        < initialize.find("self.initialized = true;")
    ),
    "Rejected resource-pack/layout replacement invalidates stale tracker identities": (
        "resource-pack/layout replacement invalidates acknowledged blend" in initialize
        and initialize.find("self.sprite_animation_tracker.reset();")
        < initialize.find("GLES2 atlas replacement is unsupported")
    ),
    "EGL context recovery replays animated pixels without clearing their cache or tracker": (
        restore_current.count("for (layer, pixels) in &assets.animated_layers") == 1
        and restore_resume.count("for (layer, pixels) in &assets.animated_layers") == 1
        and "sprite_animation_tracker.reset" not in restore_current
        and "sprite_animation_tracker.reset" not in restore_resume
    ),
    "Rust tests cover first/unchanged/interpolated blend, retry, reload and culling": all(
        name in terrain for name in (
            "animation_tracker_uploads_first_blend_skips_unchanged_and_tracks_interpolation",
            "animation_tracker_aborts_whole_batch_and_retries_every_layer_after_upload_failure",
            "animation_tracker_reset_after_resource_pack_layout_replacement_forces_first_upload",
            "animation_tracker_does_not_acknowledge_inactive_layers",
        )
    ),
    "Host-compiled Rust helper decodes full-width U64 and rejects malformed scalar shapes": (
        "horizon_client_render::gles2_terrain::decode_frame_v1_u64(bytes, field.element_count)" in native
        and "pub fn decode_frame_v1_u64(bytes: &[u8], element_count: u32)" in terrain
        and "frame_v1_u64_tick_decoder_preserves_full_width_values" in terrain
        and "frame_v1_u64_tick_decoder_rejects_invalid_count_and_payload_size" in terrain
        and "u32::MAX as u64 + 1" in terrain
        and "u64::MAX" in terrain
    ),
    "Game backend no longer duplicates animation clock/state": (
        "&pack.render.animations," in backend
        and "sprite_animation_states" not in backend
        and "animate_block_textures" not in backend
        and "frame.ticks" not in backend
        and "must live in Runtime" in backend_checker
    ),
    "Host Rust tracker tests run after generated workspace API crates exist": (
        workflow.count("- name: Run GLES2 terrain sprite-animation tracker Rust tests") == 1
        and workflow.find("- name: Install backend-neutral frame and lifecycle API")
        < workflow.find("- name: Run GLES2 terrain sprite-animation tracker Rust tests")
        and workflow.find("- name: Route Android display scaling through GameRendererBackend")
        < workflow.find("- name: Run GLES2 terrain sprite-animation tracker Rust tests")
        < workflow.find("- name: Run Rust Android5 sprite decode and resample budget tests")
        and "cargo test -p horizon-client-render --lib gles2_terrain::tests" in workflow
    ),
}
failed = [name for name, passed in checks.items() if not passed]
for name, passed in checks.items():
    print(("PASS: " if passed else "FAIL: ") + name)
if failed:
    raise SystemExit("GLES2 Frame field63 sprite-animation integration is incomplete: " + "; ".join(failed))
print("PASS: Frame v1 field63 drives retry-safe GLES2 terrain sprite animation before framebuffer clear.")
