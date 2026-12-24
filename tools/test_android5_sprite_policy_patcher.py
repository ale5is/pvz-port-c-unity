#!/usr/bin/env python3
"""Exercise the Android5 sprite-policy source patcher on an isolated fixture."""

from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
UPSTREAM = ROOT / "upstream/horizon-078"
PATCHER = ROOT / "patches/horizon-078/android5-sprite-policy.py"
SOURCE_ROOT = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else UPSTREAM
FILES = (
    "crates/horizon-client-render/src/sprites.rs",
    "crates/horizon-client-render/src/gfx/animate.rs",
    "crates/horizon-client-render/src/assets.rs",
    "crates/horizon-client-render/src/native_emissive.rs",
    "crates/horizon-client/src/game.rs",
    "crates/horizon-client/src/game/packs.rs",
    "crates/horizon-client/src/game/server_packs.rs",
    "crates/horizon-client/src/game/native_shaders.rs",
    "crates/horizon-client/src/game/shader_packs.rs",
    "crates/horizon-client/Cargo.toml",
    "crates/horizon-android/Cargo.toml",
    "tools/android_build.py",
)


def prepare_fixture(root: Path) -> None:
    for relative in FILES:
        source = SOURCE_ROOT / relative
        target = root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)

    build = root / "tools/android_build.py"
    text = build.read_text(encoding="utf-8")
    old_sdk = "    min_sdk = 27 if legacy else 28\n"
    new_sdk = "    min_sdk = 22 if args.abi == 'armeabi-v7a' else (27 if legacy else 28)\n"
    upstream_features = "    features = ['--no-default-features', '--features', 'audio'] if legacy else []\n"
    api22_features = "    features = ['--no-default-features', '--features', 'audio'] if args.abi == 'armeabi-v7a' else (['--no-default-features', '--features', 'audio'] if legacy else [])\n"
    policy_features = "    features = ['--no-default-features', '--features', 'audio,android5-low-memory'] if args.abi == 'armeabi-v7a' else (['--no-default-features', '--features', 'audio'] if legacy else [])\n"
    if text.count(old_sdk) == 1 and text.count(new_sdk) == 0:
        text = text.replace(old_sdk, new_sdk)
    elif text.count(old_sdk) != 0 or text.count(new_sdk) != 1:
        raise AssertionError("fixture does not have the expected API22 minSdk selection")
    feature_states = [text.count(anchor) for anchor in (upstream_features, api22_features, policy_features)]
    if feature_states == [1, 0, 0]:
        text = text.replace(upstream_features, api22_features)
    elif feature_states == [0, 0, 1]:
        # The API-22 bootstrap now enables the complete profile feature itself.
        # Rewind only this fixture to the supported intermediate state so this
        # test continues to exercise the sprite patcher's feature migration.
        text = text.replace(policy_features, api22_features)
    elif feature_states != [0, 1, 0]:
        raise AssertionError("fixture does not have the expected API22 ARMv7 feature selection")
    build.write_text(text, encoding="utf-8")


def test_policy_patcher_is_idempotent_and_profile_scoped() -> None:
    with tempfile.TemporaryDirectory(prefix="android5-sprite-policy-") as temporary:
        fixture = Path(temporary)
        prepare_fixture(fixture)
        subprocess.run([sys.executable, str(PATCHER), str(fixture)], check=True)
        outputs = {relative: (fixture / relative).read_bytes() for relative in FILES}
        subprocess.run([sys.executable, str(PATCHER), str(fixture)], check=True)
        for relative, content in outputs.items():
            if (fixture / relative).read_bytes() != content:
                raise AssertionError(f"policy patcher is not idempotent: {relative}")

        build = (fixture / "tools/android_build.py").read_text(encoding="utf-8")
        if "if args.abi == 'armeabi-v7a'" not in build or "audio,android5-low-memory" not in build:
            raise AssertionError("only the explicit ARMv7 API22 build branch may enable the profile feature")
        if "else (['--no-default-features', '--features', 'audio'] if legacy else [])" not in build:
            raise AssertionError("other legacy/modern Android ABI feature selection changed")

        android = (fixture / "crates/horizon-android/Cargo.toml").read_text(encoding="utf-8")
        client = (fixture / "crates/horizon-client/Cargo.toml").read_text(encoding="utf-8")
        if 'android5-low-memory = ["horizon-client/android5-low-memory"]' not in android:
            raise AssertionError("Android cdylib does not propagate the profile feature")
        if "android5-low-memory = []" not in client:
            raise AssertionError("horizon-client profile feature is missing")

        sprites = (fixture / "crates/horizon-client-render/src/sprites.rs").read_text(encoding="utf-8")
        for marker in (
            "ANDROID5_TEXTURE_BUDGET_BYTES",
            "ANDROID5_MAX_PNG_SCRATCH_BYTES",
            "ANDROID5_MAX_NATIVE_FRAME_BYTES",
            "ANDROID5_MAX_RESAMPLED_FRAME_BYTES",
            "ANDROID5_MAX_FRAME_SIDE",
            "fn preflight_sprite(",
            "fn preflight_resampled_frame_bytes(",
            "struct SpritePolicyError(String)",
            "downcast_ref::<SpritePolicyError>()",
            "pub(crate) fn resample(frame: &[u8], from: u32, to: u32) -> Result<Vec<u8>>",
            "collections::{BTreeMap, HashMap}",
            "self.layers.try_reserve(1)",
            "self.native.try_reserve(1)",
            "self.pixels.try_reserve_exact(output_len)",
            "android5_preflight_accepts_under_and_exact_limits",
            "android5_preflight_rejects_just_over_each_limit",
            "android5_preflight_rejects_invalid_dimensions_and_checked_overflow",
            "android5_resampled_frame_budget_accepts_under_and_exact_limits",
            "android5_resampled_frame_budget_rejects_over_limit_and_overflow",
        ):
            if marker not in sprites:
                raise AssertionError(f"generated sprite policy is missing {marker}")
        configured = sprites[sprites.index("pub fn configured"):sprites.index("pub const fn android5_low_memory")]
        if "disk_cache: true" not in configured or "allow_pack_reload: true" not in configured:
            raise AssertionError("normal desktop/modern Android sprite defaults changed")
        if "max_resampled_frame_bytes: None" not in configured:
            raise AssertionError("normal desktop/modern Android resampled-frame defaults changed")

        if "out.extend(resample(&pixels, from, pbr_size)?);" not in sprites:
            raise AssertionError("sprite layout must propagate fallible LabPBR resampling errors")

        animate = (fixture / "crates/horizon-client-render/src/gfx/animate.rs").read_text(encoding="utf-8")
        if "-> crate::Result<(Vec<Vec<u8>>, u32)>" not in animate:
            raise AssertionError("animation source-chain construction must expose resampling failures")
        if "crate::sprites::resample(frame, size, edge)?" not in animate:
            raise AssertionError("animation source-chain construction must propagate frame resampling failures")
        if "source sprite frame length does not match its square dimensions" not in sprites:
            raise AssertionError("resampling must validate source dimensions before indexing pixel bytes")
        if "Err(error)" not in animate or "it stays still" not in animate:
            raise AssertionError("a failed animation resample must leave the sprite static rather than panic")
        if "for sprite in &sprites" not in animate or "sprites.iter().map(|sprite| sprite.animation.layer)" not in animate:
            raise AssertionError("failed animation resampling must not leave a false animated-layer flag")
        if animate.count("test animation frame resampling should fit the fixture") != 2:
            raise AssertionError("both animation test fixtures must handle the fallible resampler")
        if animate.count("test animation mip-chain construction should fit the fixture") != 2:
            raise AssertionError("both direct source-chain regression fixtures must handle its fallible result")
        if "animation_source_chains_reject_invalid_frame_lengths" not in animate:
            raise AssertionError("malformed animation frame lengths need a fallible source-chain regression test")

        assets = (fixture / "crates/horizon-client-render/src/assets.rs").read_text(encoding="utf-8")
        if "reload_with_policy" not in assets or "Sprites::with_policy(root, policy)" not in assets:
            raise AssertionError("Assets/RenderAssets policy path is incomplete")
        if "pub sprite_layers: std::collections::HashMap<String, u32>" not in assets:
            raise AssertionError("RenderAssets layer index must match the fallibly reservable sprite HashMap")

        native_emissive = (fixture / "crates/horizon-client-render/src/native_emissive.rs").read_text(encoding="utf-8")
        if "collections::{BTreeMap, HashMap}" not in native_emissive or "layers: &HashMap<String, u32>" not in native_emissive:
            raise AssertionError("native emissive lookup must accept the Android5 HashMap while keeping sorted output pairs")

        if "let cached = if self.policy.disk_cache" not in sprites:
            raise AssertionError("cache-disabled Android5 sprite loads must skip lookup and Decoded cloning")
        if "pub layers: HashMap<String, u32>" not in sprites:
            raise AssertionError("Sprites layer index must be the fallibly reservable lookup map")

        packs = (fixture / "crates/horizon-client/src/game/packs.rs").read_text(encoding="utf-8")
        spawn = packs[packs.index("pub(super) fn spawn_pack_reload"):packs.index("pub(super) fn drive_pack_reload")]
        stage = packs[packs.index("pub(super) fn stage_pack"):packs.index("pub(super) struct StagedPack")]
        if spawn.index("allows_pack_reload") > spawn.index("PackReload::spawn"):
            raise AssertionError("reload rejection occurs after worker creation")
        if stage.index("allows_pack_reload") > stage.index("startup_root"):
            raise AssertionError("stage_pack rejection occurs after resource-root materialization")
        if stage.index("allows_pack_reload") > stage.index("HudAtlas::build_over"):
            raise AssertionError("stage_pack rejection occurs after HUD atlas materialization")
        if stage.index("allows_pack_reload") > stage.index("Faces::load"):
            raise AssertionError("stage_pack rejection occurs after panorama materialization")
        reload = packs[packs.index("pub(super) fn reload_packs"):packs.index("fn selection_reload_failed")]
        if "ErrorKind::Unsupported" not in reload or "resource_error = Some(e.to_string())" not in reload:
            raise AssertionError("a rejected selection reload must leave the current pack/selection intact and report the reason")

        shaders = (fixture / "crates/horizon-client/src/game/native_shaders.rs").read_text(encoding="utf-8")
        if "set_labpbr_maps" in shaders or "labpbr_maps()" in shaders:
            raise AssertionError("native shader code can still re-enable process-global LabPBR")
        if "needs_labpbr" not in shaders:
            raise AssertionError("modern runtime-discovered LabPBR requirements are not carried by Game")
        tick = shaders[shaders.index("pub(super) fn tick_native_shader_pack"):]
        if tick.index('cfg!(feature = "android5-low-memory")') > tick.index("Pack::read(path)"):
            raise AssertionError("Android5 native shader packs must be rejected before fingerprint/read allocations")
        game = (fixture / "crates/horizon-client/src/game.rs").read_text(encoding="utf-8")
        if "picks_native_pack(settings) || force_labpbr" not in game:
            raise AssertionError("modern runtime LabPBR reload override is not part of the per-load policy")
        if game.count("fn requested_post_effects(&self) -> Vec<String>") != 2:
            raise AssertionError("Android5 and desktop post-effect request paths must be cfg-separated")
        if ('#[cfg(all(target_os = "android", feature = "android5-low-memory"))]\n'
                '    fn requested_post_effects(&self) -> Vec<String> {\n'
                '        Vec::new()' not in game):
            raise AssertionError("Android5 must not enqueue the default end_of_frame or server post-effect requests")
        if ('#[cfg(not(all(target_os = "android", feature = "android5-low-memory")))]\n'
                '    fn requested_post_effects(&self) -> Vec<String> {\n'
                '        if self.title.is_some() || self.player.is_none()' not in game
                or 'std::iter::once("minecraft:end_of_frame".to_owned())' not in game):
            raise AssertionError("desktop WGPU post-effect request behavior must remain intact")
        if game.count("fn menu_blur(&self) -> Option<f32>") != 2:
            raise AssertionError("Android5 and desktop menu-blur paths must be cfg-separated")
        if ('#[cfg(all(target_os = "android", feature = "android5-low-memory"))]\n'
                '    fn menu_blur(&self) -> Option<f32> {\n'
                '        None' not in game):
            raise AssertionError("Android5 must not request unsupported WGPU menu-blur targets")
        if ('#[cfg(not(all(target_os = "android", feature = "android5-low-memory")))]\n'
                '    fn menu_blur(&self) -> Option<f32> {' not in game
                or '(blurred && radius >= 1.0).then_some(radius)' not in game):
            raise AssertionError("desktop WGPU menu-blur behavior must remain intact")

        shader_packs = (fixture / "crates/horizon-client/src/game/shader_packs.rs").read_text(encoding="utf-8")
        read_options = shader_packs[shader_packs.index("pub(super) fn read_shader_options"):shader_packs.index("pub(super) fn write_shader_options")]
        if read_options.index('cfg!(feature = "android5-low-memory")') > read_options.index("Pack::open"):
            raise AssertionError("Android5 shader options must be rejected before Pack::open")
        pack_inputs = shader_packs[shader_packs.index("pub(super) fn shader_pack_inputs"):shader_packs.index("pub(super) fn open_shader_options")]
        if (pack_inputs.index('cfg!(feature = "android5-low-memory")') > pack_inputs.index("active_pack(")
                or pack_inputs.index('cfg!(feature = "android5-low-memory")') > pack_inputs.index("horizon_shader_api::package::is_pack")
                or pack_inputs.index('cfg!(feature = "android5-low-memory")') > pack_inputs.index("std::thread::Builder")):
            raise AssertionError("Android5 shader packs must return before selection/file probes or CPU/GPU worker creation")
        if "pub(super) fn picks_native_pack" not in shader_packs or "return false;" not in shader_packs:
            raise AssertionError("Android5 policy must not probe native shader-pack paths")


if __name__ == "__main__":
    test_policy_patcher_is_idempotent_and_profile_scoped()
    print("PASS: Android5 sprite-policy patcher is idempotent and scoped to ARMv7 API22")
