#!/usr/bin/env python3
"""Fail-closed source checker for Android5 low-memory sprite/resource-pack policy."""

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
SOURCE = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else ROOT / "upstream/horizon-078"


def require(condition: bool, message: str) -> None:
    if not condition:
        raise SystemExit(f"FAIL: {message}")


def main() -> None:
    sprites = (SOURCE / "crates/horizon-client-render/src/sprites.rs").read_text(encoding="utf-8")
    animate = (SOURCE / "crates/horizon-client-render/src/gfx/animate.rs").read_text(encoding="utf-8")
    assets = (SOURCE / "crates/horizon-client-render/src/assets.rs").read_text(encoding="utf-8")
    game = (SOURCE / "crates/horizon-client/src/game.rs").read_text(encoding="utf-8")
    packs = (SOURCE / "crates/horizon-client/src/game/packs.rs").read_text(encoding="utf-8")
    server_packs = (SOURCE / "crates/horizon-client/src/game/server_packs.rs").read_text(encoding="utf-8")
    shaders = (SOURCE / "crates/horizon-client/src/game/native_shaders.rs").read_text(encoding="utf-8")
    hud = (SOURCE / "crates/horizon-client-render/src/hud.rs").read_text(encoding="utf-8")
    shader_packs = (SOURCE / "crates/horizon-client/src/game/shader_packs.rs").read_text(encoding="utf-8")
    android = (SOURCE / "crates/horizon-android/Cargo.toml").read_text(encoding="utf-8")
    client = (SOURCE / "crates/horizon-client/Cargo.toml").read_text(encoding="utf-8")
    build = (SOURCE / "tools/android_build.py").read_text(encoding="utf-8")
    patcher = (ROOT / "patches/horizon-078/android5-sprite-policy.py").read_text(encoding="utf-8")
    native_patcher = (ROOT / "patches/horizon-078/gles2-native-build.py").read_text(encoding="utf-8")
    android5_patch = (ROOT / "tools/android5_patch.py").read_text(encoding="utf-8")
    workflow = (ROOT / ".github/workflows/pavohorizon-078-android22-diagnostic.yml").read_text(encoding="utf-8")
    tests = sprites[sprites.index("#[cfg(test)]\nmod tests"):]

    require('"horizon/ui-text".into(),\n            2047,\n            1024,\n            vec![0; 2047 * 1024 * 4]' in hud,
            "Android 5 runtime UI text slot must leave the mobile atlas packing gutter")
    require("android5_mobile_ui_text_slot_fits_the_4096px_atlas_with_gutter" in hud
            and "android5_mobile_ui_atlas_widens_when_2048_cannot_fit_without_scaling_ui" in hud,
            "mobile UI atlas needs regression tests for the 4096px ceiling and full-resolution widening")
    require("MAX_ANDROID5_HUD_ATLAS_BYTES: usize = 64 * 1024 * 1024" in android5_patch
            and "configure_atlas_limit(4096)" in android5_patch,
            "Android 5 shared HUD atlas must use the checked 4096px ceiling and 64 MiB CPU budget")
    # This diagnostic label belongs to the patcher source, not generated Rust HUD code.
    require("android5_hud_atlas_bytes(width, height)?" in hud
            and "android5_gui_atlas_byte_budget_accepts_4096_square" in hud
            and "android5_gui_atlas_budget_rejects_oversized_and_overflowing_dimensions" in hud
            and 'assert!(largest.to_string().contains("byte size overflow"));' in hud
            and "Check RGBA byte multiplication overflow on both 32-bit and 64-bit hosts" in android5_patch
            and "android5_pinned_26_3_hud_atlas_dimensions" in hud
            and '#[ignore = "requires the prepared pinned Minecraft 26.3 resource tree"]' in hud
            and "HORIZON_ANDROID5_HUD_ATLAS_RESOURCES" in hud
            and "bytes > MAX_ANDROID5_HUD_ATLAS_BYTES" in hud
            and "GUI atlas byte size overflow" in hud
            and "Android 5 shared GUI atlas:" in hud,
            "Android 5 HUD atlas must enforce checked bytes and measure the real pinned 26.3 resource tree")
    require("fn pack(root: &Path, defaults: &Path, folders: &[&str], full: bool) -> Result<Self> {" in hud
            and "let mobile_limit = Some(crate::android_runtime::atlas_limit().min(MAX_ATLAS_SIZE));" in hud
            and "let mobile_limit = None;" in hud
            and "Self::pack_with_limit(root, defaults, folders, full, mobile_limit)" in hud
            and "fn pack_with_limit(" in hud
            and "mobile_limit: Option<u32>" in hud
            and "let atlas_limit = mobile_limit.unwrap_or(MAX_ATLAS_SIZE);" in hud
            and "Self::fit_mobile_atlas(&mut images, &mut gui_sizes, &flags, limit)?;" in hud
            and "pre_fit_image_bytes" in hud and "post_fit_image_bytes" in hud,
            "Android production and the host measurement test must share fit_mobile_atlas and mobile_layout while preserving desktop defaults")
    prepare_step = workflow.index("- name: Prepare pinned official Minecraft resources for public APK")
    measure_step = workflow.index("- name: Measure pinned vanilla 26.3 Android 5 HUD atlas")
    build_step = workflow.index("- name: Build optimized public ARMv7 API-22 GLES2 APK")
    require(prepare_step < measure_step < build_step
            and "HORIZON_ANDROID5_HUD_ATLAS_RESOURCES:" in workflow
            and "android5_pinned_26_3_hud_atlas_dimensions" in workflow
            and "--ignored --nocapture" in workflow
            and "dist/ANDROID5-HUD-ATLAS-MEASUREMENT.txt" in workflow,
            "CI must measure the prepared 26.3 atlas with the real Android packing path before building the APK and retain the report")
    require("GUI texture '{name}' ({image_width}x{image_height}) exceeds mobile atlas width {width}" in hud,
            "mobile atlas width errors must identify the offending texture and dimensions")

    require("pub struct SpriteLoadPolicy" in sprites, "Sprites must receive an explicit immutable per-load policy")
    require("texture_budget_bytes: ANDROID5_TEXTURE_BUDGET_BYTES" in sprites
            and "ANDROID5_TEXTURE_BUDGET_BYTES: u64 = 2 * 1024 * 1024" in sprites,
            "Android5 block texture output budget must be exactly 2 MiB")
    require("ANDROID5_MAX_PNG_SCRATCH_BYTES: u64 = 2 * 1024 * 1024" in sprites
            and "ANDROID5_MAX_NATIVE_FRAME_BYTES: u64 = 8 * 1024 * 1024" in sprites
            and "ANDROID5_MAX_RESAMPLED_FRAME_BYTES: u64 = 4 * 1024 * 1024" in sprites
            and "ANDROID5_MAX_FRAME_SIDE: u32 = 1024" in sprites,
            "documented per-image scratch, native/resampled frame and frame-side limits are missing")
    require("disk_cache: false" in sprites and "labpbr: false" in sprites
            and "deduplicate_still_textures: false" in sprites
            and "allow_pack_reload: false" in sprites,
            "Android5 policy must disable disk cache, LabPBR, still-frame clones and pack reload")
    configured = sprites[sprites.index("pub fn configured"):sprites.index("pub const fn android5_low_memory")]
    require("disk_cache: true" in configured and "deduplicate_still_textures: true" in configured
            and "allow_pack_reload: true" in configured
            and "max_png_scratch_bytes: None" in configured
            and "max_native_frame_bytes: None" in configured
            and "max_resampled_frame_bytes: None" in configured,
            "normal desktop/modern Android sprite defaults must remain unchanged")
    require("static TEXTURE_BUDGET" not in sprites and "static LABPBR_MAPS" not in sprites
            and "set_texture_budget(" not in sprites and "set_labpbr_maps(" not in sprites,
            "process-global sprite policy atomics/setters must be removed")
    require("collections::{BTreeMap, HashMap}" in sprites,
            "fallible layer index must retain BTreeMap for animation metadata")

    open_png = sprites.index("fn open_png(")
    decode = sprites.index("fn decode(")
    preflight = sprites.index("fn preflight_sprite(")
    read_rgba = sprites.index("fn read_rgba(")
    allocate_decoder = sprites.index("bytes.try_reserve_exact(output_len)", read_rgba)
    allocate_rgba = sprites.index("pixels.try_reserve_exact(rgba_len)", read_rgba)
    require(open_png < read_rgba and preflight < read_rgba,
            "PNG header and animation preflight helpers must precede the decoder allocation path")
    decode_body = sprites[decode:read_rgba]
    require(decode_body.index("open_png(&path)") < decode_body.index("preflight_sprite(")
            < decode_body.index("read_rgba(source"),
            "decode must preflight frame geometry and cumulative bytes before read_rgba allocates")
    require("checked_mul" in sprites[preflight:read_rgba]
            and "checked_add" in sprites[preflight:read_rgba]
            and "frame_count: u32::try_from(count)" in sprites[preflight:read_rgba]
            and "max_frame_side" in sprites[preflight:read_rgba],
            "preflight must use checked dimensions, frame count, frame side and byte arithmetic")
    require("output_buffer_bytes.checked_add(rgba_bytes)" in sprites[preflight:read_rgba],
            "per-image scratch must count decoder output plus expanded RGBA")
    require(allocate_decoder < sprites.index("reader.next_frame(&mut bytes)", read_rgba)
            and allocate_rgba < sprites.index("for pixel in bytes[..info.buffer_size()]", read_rgba),
            "decoder and expanded RGBA buffers must use fallible reservations after preflight")
    require("frame.try_reserve_exact(frame_bytes)" in decode_body,
            "native frame allocation must use the preflighted fallible reservation")
    require("pub(crate) fn resample(frame: &[u8], from: u32, to: u32) -> Result<Vec<u8>>" in sprites
            and "out.try_reserve_exact(output_len)" in sprites,
            "resampled frame allocations must be checked and fallible")
    require("out.extend(resample(&pixels, from, pbr_size)?);" in sprites,
            "sprite layout must propagate fallible LabPBR resampling errors")
    require("source sprite frame length does not match its square dimensions" in sprites,
            "resampling must reject malformed source lengths before indexing pixel bytes")
    require("-> crate::Result<(Vec<Vec<u8>>, u32)>" in animate
            and "crate::sprites::resample(frame, size, edge)?" in animate,
            "animation mip-chain construction must propagate fallible frame resampling")
    require("Err(error)" in animate and "it stays still" in animate,
            "a failed animation resample must leave its sprite static rather than abort resource loading")
    require(animate.count("test animation mip-chain construction should fit the fixture") == 2,
            "both direct animation mip-chain regression tests must handle the fallible result")
    require("for sprite in &sprites" in animate
            and "sprites.iter().map(|sprite| sprite.animation.layer)" in animate,
            "only successfully constructed animation chains may be exposed as animated layers")
    require("animation_source_chains_reject_invalid_frame_lengths" in animate,
            "animation resampling must have a malformed-frame regression test")
    layout = sprites[sprites.index("fn lay_out("):sprites.index("fn insert(")]
    require("fn preflight_resampled_frame_bytes(" in sprites
            and "preflight_resampled_frame_bytes(" in layout
            and layout.index("preflight_resampled_frame_bytes(") < layout.index("resized.try_reserve_exact(self.native.len())"),
            "resampled animation-frame allocation must be bounded before finish creates copies")
    require("resized.try_reserve_exact(self.native.len())" in layout
            and "self.pixels.try_reserve_exact(output_len)" in layout
            and "resized_frames.try_reserve_exact(frames.len())" in layout,
            "final atlas and resized-frame vectors must reserve fallibly after preflight")
    require("self.layers.try_reserve(1)" in sprites
            and "pub layers: HashMap<String, u32>" in sprites
            and "self.native.try_reserve(1)" in sprites
            and "self.mips.try_reserve(1)" in sprites
            and "self.opaque.try_reserve(1)" in sprites
            and "self.translucent.try_reserve(1)" in sprites
            and "self.pbr.try_reserve(1)" in sprites
            and "self.animations.try_reserve(1)" in sprites,
            "sprite metadata vectors and the layer index must reserve before insertion")
    for name in (
        "android5_preflight_accepts_under_and_exact_limits",
        "android5_preflight_rejects_just_over_each_limit",
        "android5_preflight_rejects_invalid_dimensions_and_checked_overflow",
        "android5_resampled_frame_budget_accepts_under_and_exact_limits",
        "android5_resampled_frame_budget_rejects_over_limit_and_overflow",
    ):
        require(name in tests, f"Rust preflight regression test is missing: {name}")

    policy_ctor = sprites[sprites.index("pub const fn android5_low_memory"):sprites.index("impl Default for SpriteLoadPolicy")]
    require("max_png_scratch_bytes: Some(ANDROID5_MAX_PNG_SCRATCH_BYTES)" in policy_ctor
            and "max_native_frame_bytes: Some(ANDROID5_MAX_NATIVE_FRAME_BYTES)" in policy_ctor
            and "max_resampled_frame_bytes: Some(ANDROID5_MAX_RESAMPLED_FRAME_BYTES)" in policy_ctor
            and "max_frame_side: Some(ANDROID5_MAX_FRAME_SIDE)" in policy_ctor,
            "Android5 policy must use the documented checked-preflight constants")

    require("pub fn reload_with_policy" in assets
            and "pub fn reload_for_server_with_policy" in assets
            and "fn load_with(root: &Path, assets: &Assets, draws: bool, policy:" in assets
            and "Sprites::with_policy(root, policy)" in assets,
            "Assets reload and RenderAssets::load_with must carry the explicit policy")
    require("pub sprite_layers: std::collections::HashMap<String, u32>" in assets,
            "RenderAssets must retain the fallibly reservable sprite layer lookup map")
    require("if policy.disk_cache_enabled()" in assets and "sprites.save_disk_cache()" in assets,
            "disk cache save must be unreachable when the Android5 policy disables it")
    require("sprites.try_finish()?" in assets and "sprites.try_finish_without_pixels()?" in assets,
            "final texture-budget failures must propagate from RenderAssets loading")
    with_policy = sprites[sprites.index("pub fn with_policy"):sprites.index("pub fn with_disk_cache")]
    require("if policy.disk_cache" in with_policy and "SpriteCache::open(root)" in with_policy,
            "SpriteCache::open must be guarded by the per-load disk-cache policy")
    load_method = sprites[sprites.index("fn load(&mut self, root: &Path, name: &str)"):sprites.index("fn decode(")]
    require("let cached = if self.policy.disk_cache" in load_method and "else {\n            None" in load_method,
            "Android5 cache-disabled loads must bypass cache lookup and Decoded clones entirely")
    require("struct SpritePolicyError(String)" in sprites
            and "downcast_ref::<SpritePolicyError>()" in sprites,
            "memory-policy/allocation errors must bypass the ordinary missing-texture fallback")

    require("pub(super) fn sprite_load_policy" in game
            and '#[cfg(feature = "android5-low-memory")]' in game
            and "SpriteLoadPolicy::android5_low_memory()" in game
            and "SpriteLoadPolicy::configured(" in game
            and "force_labpbr: bool" in game
            and "picks_native_pack(settings) || force_labpbr" in game,
            "startup must select the low-memory policy only through the dedicated Cargo feature")
    require("assets.reload_with_policy(root, sprite_policy)" in game
            and "assets.reload_for_server_with_policy(root, sprite_policy)" in game
            and "load_core(&root, headless, parallel, progress, sprite_policy)" in game,
            "initial client/server resource loads must receive the explicit policy")
    require("set_texture_budget" not in game and "set_labpbr_maps" not in game,
            "startup must not mutate process-global sprite settings")

    spawn = packs[packs.index("pub(super) fn spawn_pack_reload"):packs.index("pub(super) fn drive_pack_reload")]
    stage = packs[packs.index("pub(super) fn stage_pack("):packs.index("pub(super) struct StagedPack")]
    require(spawn.index("allows_pack_reload") < spawn.index("self.keys.clear()")
            and spawn.index("allows_pack_reload") < spawn.index("PackReload::spawn"),
            "resource-pack reload must be rejected before input mutation and worker creation")
    require("sprite_policy: horizon_client::sprites::SpriteLoadPolicy" in stage
            and stage.index("allows_pack_reload") < stage.index("startup_root")
            and stage.index("allows_pack_reload") < stage.index("HudAtlas::build_over")
            and stage.index("allows_pack_reload") < stage.index("Faces::load")
            and stage.index("allows_pack_reload") < stage.index("assets.reload_with_policy"),
            "stage_pack must reject before root, RenderAssets, HUD atlas or panorama work")
    require("assets.reload_with_policy(&root, sprite_policy)" in stage,
            "staged RenderAssets reload must receive the same policy")
    reload = packs[packs.index("pub(super) fn reload_packs"):packs.index("fn selection_reload_failed")]
    require("ErrorKind::Unsupported" in reload and "resource_error = Some(e.to_string())" in reload,
            "a policy-rejected selection reload must preserve the active pack and report the reason")
    require("let previous = std::mem::replace(&mut self.server_packs.active, server)" in server_packs
            and "self.server_packs.active = previous" in server_packs,
            "failed server-pack reload must restore the previously active pack")

    require('#[cfg(feature = "android5-low-memory")]' in shaders
            and "material shader stages require LabPBR maps" in shaders
            and "needs_labpbr" in shaders
            and "set_labpbr_maps" not in shaders and "labpbr_maps()" not in shaders,
            "native shader code must refuse LabPBR material stages and cannot re-enable maps")
    native_shader_tick = shaders[shaders.index("pub(super) fn tick_native_shader_pack"):]
    require(native_shader_tick.index('cfg!(feature = "android5-low-memory")')
            < native_shader_tick.index("Pack::read(path)"),
            "Android5 native shader packs must return before fingerprinting or parsing pack data")
    read_options = shader_packs[shader_packs.index("pub(super) fn read_shader_options"):shader_packs.index("pub(super) fn write_shader_options")]
    require(read_options.index('cfg!(feature = "android5-low-memory")') < read_options.index("Pack::open"),
            "Android5 shader options must be rejected before Pack::open")
    pack_inputs = shader_packs[shader_packs.index("pub(super) fn shader_pack_inputs"):shader_packs.index("pub(super) fn open_shader_options")]
    require(pack_inputs.index('cfg!(feature = "android5-low-memory")') < pack_inputs.index("active_pack(")
            and pack_inputs.index('cfg!(feature = "android5-low-memory")') < pack_inputs.index("horizon_shader_api::package::is_pack")
            and pack_inputs.index('cfg!(feature = "android5-low-memory")') < pack_inputs.index("std::thread::Builder"),
            "Android5 shader packs must return before selection/file probes or CPU/GPU worker creation")
    picks_native = shader_packs[shader_packs.index("pub(super) fn picks_native_pack"):shader_packs.index("pub(super) struct PackIds")]
    require(picks_native.index('cfg!(feature = "android5-low-memory")') < picks_native.index("std::env::var"),
            "Android5 policy must skip native shader-pack environment and filesystem probes")
    open_options = shader_packs[shader_packs.index("pub(super) fn open_shader_options"):shader_packs.index("pub(super) fn save_shader_options")]
    save_options = shader_packs[shader_packs.index("pub(super) fn save_shader_options"):shader_packs.index("fn shader_pack_failed")]
    write_options = shader_packs[shader_packs.index("pub(super) fn write_shader_options"):shader_packs.index("fn active_pack")]
    require('cfg!(feature = "android5-low-memory")' in open_options
            and 'cfg!(feature = "android5-low-memory")' in save_options
            and 'cfg!(feature = "android5-low-memory")' in write_options,
            "Android5 shader-options read/write UI paths must be disabled")

    require('android5-low-memory = ["horizon-client/android5-low-memory"]' in android
            and "android5-low-memory = []" in client,
            "Android5 feature propagation through the Android and client crates is incomplete")
    armv7_line = next((line for line in build.splitlines() if "features =" in line and "args.abi" in line), "")
    require("args.abi == 'armeabi-v7a'" in armv7_line
            and "audio,android5-low-memory" in armv7_line,
            "android_build.py must enable the policy only in its explicit armeabi-v7a branch")
    require("arm64-v8a" not in armv7_line and "android5-low-memory" not in armv7_line.split("else", 1)[-1],
            "modern Android ABI feature selection must remain unchanged")

    require("MAX_GLES2_PACKED_ATLAS_BYTES: usize = 2 * 1024 * 1024" in native_patcher
            and "MAX_GLES2_ATLAS_PEAK_BYTES: usize = 68 * 1024 * 1024 + 1024" in native_patcher,
            "native packed-atlas and 68-MiB peak caps must remain distinct")
    docs = (ROOT / "patches/horizon-078/ANDROID5-GLES2-MASTER-REPLACEMENT-AUDIT.md").read_text(encoding="utf-8")
    require("8 MiB cumulative normalized-frame limits" in docs
            and "4 MiB resampled-frame cap" in docs
            and "leaves only" in docs and "successfully constructed" in docs
            and "decoder output bytes plus expanded RGBA bytes" in docs
            and "68 MiB + 1 KiB" in docs
            and "2 MiB packed-atlas" in docs
            and "External WGPU shader packs | Enforced: disabled" in docs,
            "audit documentation must distinguish sprite decode limits from native atlas limits")

    patcher_text = patcher
    require("android5-low-memory" in patcher_text and "SpriteLoadPolicy" in patcher_text,
            "source patcher must install the profile feature and policy implementation")
    print("PASS: Android5 sprite decode bounds, per-load policy, cache/LabPBR disablement and early pack reload guard")


if __name__ == "__main__":
    main()
