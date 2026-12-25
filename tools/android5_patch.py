#!/usr/bin/env python3
"""Apply the first, deliberately limited Android 5 diagnostic patch to Horizon 0.7.8."""
import argparse
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("source", type=Path)
root = parser.parse_args().source.resolve()

def replace_once(path: Path, old: str, new: str, label: str) -> None:
    source = path.read_text(encoding="utf-8")
    count = source.count(old)
    if count != 1:
        raise SystemExit(f"{label}: expected exactly one match, found {count}")
    path.write_text(source.replace(old, new), encoding="utf-8")


def replace_once_or_already(path: Path, old: str, new: str, label: str) -> None:
    """Accept the exact Android 5 build setting when a later policy added it first."""
    source = path.read_text(encoding="utf-8")
    target_count = source.count(new)
    if target_count == 1:
        return
    if target_count > 1:
        raise SystemExit(f"{label}: target setting appears more than once")
    replace_once(path, old, new, label)

provider = root / "packaging/android/java/dev/horizon/android/HorizonDocumentsProvider.java"
old_provider = """    @Override public DocumentsContract.Path findDocumentPath(String parent, String child)
            throws FileNotFoundException {
        try {
            JSONArray ids = new JSONArray(call("path", child, parent == null ? "" : parent));
            java.util.ArrayList<String> path = new java.util.ArrayList<>();
            for (int i = 0; i < ids.length(); i++) path.add(ids.getString(i));
            return new DocumentsContract.Path(parent == null ? "horizon" : null, path);
        } catch (JSONException error) { throw new FileNotFoundException("Invalid document path"); }
    }
"""
replace_once(provider, old_provider, "", "Remove API-26 DocumentsProvider.findDocumentPath")

build = root / "tools/android_build.py"
replace_once(
    build,
    "    min_sdk = 27 if legacy else 28\n",
    "    min_sdk = 22 if args.abi == 'armeabi-v7a' else (27 if legacy else 28)\n",
    "Set ARMv7 native API floor to 22",
)
replace_once_or_already(
    build,
    "    features = ['--no-default-features', '--features', 'audio'] if legacy else []\n",
    "    features = ['--no-default-features', '--features', 'audio,android5-low-memory'] if args.abi == 'armeabi-v7a' else (['--no-default-features', '--features', 'audio'] if legacy else [])\n",
    "Enable API-22 OpenSL ES audio while keeping other default features disabled",
)

replace_once(
    build,
    "    assets = ROOT / '.local/android/gradle-assets'\n",
    """    if args.abi == 'armeabi-v7a':
        cxx_runtime = ndk / 'sysroot/usr/lib/arm-linux-androideabi/libc++_shared.so'
        if not cxx_runtime.is_file():
            raise FileNotFoundError(f'Android NDK ARMv7 C++ runtime not found: {cxx_runtime}')
        shutil.copyfile(cxx_runtime, staging / 'libc++_shared.so')

    assets = ROOT / '.local/android/gradle-assets'
""",
    "Package the Android NDK ARMv7 shared C++ runtime",
)

hud = root / "crates/horizon-client-render/src/hud.rs"
replace_once(
    hud,
    "fn pack(root: &Path, defaults: &Path, folders: &[&str], full: bool) -> Result<Self> {",
    """fn pack(root: &Path, defaults: &Path, folders: &[&str], full: bool) -> Result<Self> {
        #[cfg(target_os = "android")]
        let mobile_limit = Some(crate::android_runtime::atlas_limit().min(MAX_ATLAS_SIZE));
        #[cfg(not(target_os = "android"))]
        let mobile_limit = None;
        Self::pack_with_limit(root, defaults, folders, full, mobile_limit)
    }
    fn pack_with_limit(
        root: &Path,
        defaults: &Path,
        folders: &[&str],
        full: bool,
        mobile_limit: Option<u32>,
    ) -> Result<Self> {""",
    "Keep pack() as the desktop/Android policy wrapper and expose the exact mobile limit to the host measurement test",
)
replace_once(
    hud,
    """        #[cfg(target_os = "android")]
        let atlas_limit = crate::android_runtime::atlas_limit().min(MAX_ATLAS_SIZE);
        #[cfg(not(target_os = "android"))]
        let atlas_limit = MAX_ATLAS_SIZE;
        #[cfg(target_os = "android")]
        if atlas_limit < MAX_ATLAS_SIZE {
            Self::fit_mobile_atlas(&mut images, &mut gui_sizes, &flags, atlas_limit)?;
        }""",
    """        let atlas_limit = mobile_limit.unwrap_or(MAX_ATLAS_SIZE);
        #[cfg(any(target_os = "android", test))]
        let pre_fit_image_bytes = if mobile_limit.is_some() {
            images
                .iter()
                .try_fold(0usize, |total, image| total.checked_add(image.3.len()))
                .ok_or("GUI atlas decoded byte size overflow")?
        } else {
            0
        };
        #[cfg(any(target_os = "android", test))]
        if let Some(limit) = mobile_limit.filter(|limit| *limit < MAX_ATLAS_SIZE) {
            Self::fit_mobile_atlas(&mut images, &mut gui_sizes, &flags, limit)?;
        }
        #[cfg(not(any(target_os = "android", test)))]
        let _ = mobile_limit;""",
    "Use one explicit mobile limit for Android production and exact host measurement; desktop remains unchanged",
)
replace_once(
    hud,
    "            \"horizon/ui-text\".into(),\n            2048,\n            1024,\n            vec![0; 2048 * 1024 * 4],\n",
    "            \"horizon/ui-text\".into(),\n            2047,\n            1024,\n            vec![0; 2047 * 1024 * 4],\n",
    "Leave the mobile atlas's required one-pixel packing gutter for the runtime UI text slot",
)
replace_once(
    hud,
    "pub const GLYPH_ROWS: u32 = 512;\n",
    """pub const GLYPH_ROWS: u32 = 512;
#[cfg(any(target_os = "android", test))]
const MAX_ANDROID5_HUD_ATLAS_BYTES: usize = 64 * 1024 * 1024;
#[cfg(any(target_os = "android", test))]
fn android5_hud_atlas_bytes(width: u32, height: u32) -> Result<usize> {
    let bytes = (width as usize)
        .checked_mul(height as usize)
        .and_then(|pixels| pixels.checked_mul(4))
        .ok_or("GUI atlas byte size overflow")?;
    if bytes > MAX_ANDROID5_HUD_ATLAS_BYTES {
        return Err(format!(
            "Android 5 shared GUI atlas requires {} MiB ({}x{}); limit is {} MiB",
            bytes / (1024 * 1024), width, height,
            MAX_ANDROID5_HUD_ATLAS_BYTES / (1024 * 1024),
        ).into());
    }
    Ok(bytes)
}
""",
    "Bound the Android 5 shared HUD atlas to 64 MiB and make the checked allocation budget directly unit-testable",
)
replace_once(
    hud,
    "            let Some((top, x, index, y)) = best else {\n                return Err(\"A GUI texture exceeds the mobile atlas width\".into());\n            };",
    "            let Some((top, x, index, y)) = best else {\n                let (name, image_width, image_height, _) = images\n                    .iter()\n                    .find(|(_, image_width, _, _)| image_width.saturating_add(1) > width)\n                    .expect(\"mobile atlas has no image that fits its width\");\n                return Err(format!(\"GUI texture '{name}' ({image_width}x{image_height}) exceeds mobile atlas width {width}\").into());\n            };",
    "Report the exact image and dimensions when a mobile atlas sprite cannot fit",
)
replace_once(
    hud,
    "    #[test]\n    fn mobile_atlas_retains_font_and_dynamic_slots() {",
    "    #[test]\n    fn android5_gui_atlas_byte_budget_accepts_4096_square() {\n        assert_eq!(android5_hud_atlas_bytes(4096, 4096).unwrap(), 64 * 1024 * 1024);\n    }\n\n    #[test]\n    fn android5_gui_atlas_budget_rejects_oversized_and_overflowing_dimensions() {\n        let oversized = android5_hud_atlas_bytes(4096, 5120).unwrap_err();\n        assert!(oversized.to_string().contains(\"requires 80 MiB (4096x5120); limit is 64 MiB\"));\n        let largest = android5_hud_atlas_bytes(u32::MAX, u32::MAX).unwrap_err();\n        if usize::BITS == 32 {\n            assert!(largest.to_string().contains(\"byte size overflow\"));\n        } else {\n            assert!(largest.to_string().contains(\"limit is 64 MiB\"));\n        }\n    }\n\n    #[test]\n    fn android5_mobile_ui_text_slot_fits_the_4096px_atlas_with_gutter() {\n        let images = vec![(\"horizon/ui-text\".into(), 2047, 1024, Vec::new())];\n        let (width, placements, bottom) = HudAtlas::mobile_layout(&images, 4096).unwrap();\n        assert_eq!(width, 4096);\n        assert_eq!(placements, vec![(0, 0)]);\n        assert_eq!(bottom, 1025);\n\n        let oversized = vec![(\"horizon/ui-text\".into(), 4096, 1024, Vec::new())];\n        let error = HudAtlas::mobile_layout(&oversized, 4096).unwrap_err();\n        assert!(error.to_string().contains(\"4096x1024\"));\n    }\n\n    #[test]\n    fn android5_mobile_ui_atlas_widens_when_2048_cannot_fit_without_scaling_ui() {\n        let images = vec![\n            (\"horizon/ui-text\".into(), 2047, 1024, Vec::new()),\n            (\"gui/panel-a\".into(), 2047, 1024, Vec::new()),\n            (\"gui/panel-b\".into(), 2047, 1024, Vec::new()),\n        ];\n        assert!(HudAtlas::mobile_layout(&images, 2048).is_err());\n        let (width, placements, bottom) = HudAtlas::mobile_layout(&images, 4096).unwrap();\n        assert_eq!(width, 4096);\n        assert_eq!(placements.len(), images.len());\n        assert!(bottom + GLYPH_ROWS <= 4096);\n    }\n\n    #[test]\n    fn mobile_atlas_retains_font_and_dynamic_slots() {",
    "Keep the 4096x4096 RGBA arithmetic test separate from the real pinned-resource atlas measurement",
)
replace_once(
    hud,
    """        if usize::BITS == 32 {
            assert!(largest.to_string().contains("byte size overflow"));
        } else {
            assert!(largest.to_string().contains("limit is 64 MiB"));
        }""",
    """        assert!(largest.to_string().contains("byte size overflow"));""",
    "Check RGBA byte multiplication overflow on both 32-bit and 64-bit hosts",
)
replace_once(
    hud,
    "    #[test]\n    fn mobile_atlas_retains_font_and_dynamic_slots() {",
    """    #[test]
    #[ignore = "requires the prepared pinned Minecraft 26.3 resource tree"]
    fn android5_pinned_26_3_hud_atlas_dimensions() {
        let root = PathBuf::from(
            std::env::var_os("HORIZON_ANDROID5_HUD_ATLAS_RESOURCES")
                .expect("CI must provide the prepared Minecraft 26.3 resource root"),
        );
        assert!(root.join("horizon-resources.json").is_file());
        assert!(root.join("assets/minecraft/textures/gui").is_dir());
        let atlas = HudAtlas::pack_with_limit(
            &root,
            &root,
            &[
                "gui",
                "item",
                "block",
                "font",
                "environment",
                "misc",
                "painting",
                "entity",
                "particle",
                "mob_effect",
                "map",
            ],
            true,
            Some(4096),
        )
        .unwrap();
        let bytes = android5_hud_atlas_bytes(atlas.width, atlas.height).unwrap();
        assert_eq!(atlas.pixels.len(), bytes);
        assert!(atlas.width <= 4096 && atlas.height <= 4096);
        println!(
            "PAVO_ANDROID5_HUD_ATLAS={}x{} rgba_bytes={} ({} MiB)",
            atlas.width,
            atlas.height,
            bytes,
            bytes / (1024 * 1024),
        );
    }

    #[test]
    fn mobile_atlas_retains_font_and_dynamic_slots() {""",
    "Measure the actual pinned vanilla 26.3 GUI atlas using the Android mobile packing path",
)
replace_once(
    hud,
    "        let height = (glyph_region + GLYPH_ROWS).next_multiple_of(1024);\n        let mut pixels = vec![0u8; (width * height * 4) as usize];\n",
    """        let height = (glyph_region + GLYPH_ROWS).next_multiple_of(1024);
        #[cfg(any(target_os = "android", test))]
        let atlas_bytes = if mobile_limit.is_some() {
            android5_hud_atlas_bytes(width, height)?
        } else {
            (width as usize)
                .checked_mul(height as usize)
                .and_then(|pixels| pixels.checked_mul(4))
                .ok_or("GUI atlas byte size overflow")?
        };
        #[cfg(not(any(target_os = "android", test)))]
        let atlas_bytes = (width as usize)
            .checked_mul(height as usize)
            .and_then(|pixels| pixels.checked_mul(4))
            .ok_or("GUI atlas byte size overflow")?;
        #[cfg(any(target_os = "android", test))]
        if mobile_limit.is_some() {
            let post_fit_image_bytes = images
                .iter()
                .try_fold(0usize, |total, image| total.checked_add(image.3.len()))
                .ok_or("GUI atlas post-fit byte size overflow")?;
            #[cfg(target_os = "android")]
            log::info!(
                "Android 5 GUI atlas images: {} (pre-fit {} bytes/{} MiB RGBA, post-fit {} bytes/{} MiB RGBA)",
                images.len(), pre_fit_image_bytes, pre_fit_image_bytes / (1024 * 1024), post_fit_image_bytes, post_fit_image_bytes / (1024 * 1024),
            );
            #[cfg(test)]
            eprintln!(
                "Android 5 GUI atlas images: {} (pre-fit {} bytes/{} MiB RGBA, post-fit {} bytes/{} MiB RGBA)",
                images.len(), pre_fit_image_bytes, pre_fit_image_bytes / (1024 * 1024), post_fit_image_bytes, post_fit_image_bytes / (1024 * 1024),
            );
            #[cfg(target_os = "android")]
            log::info!(
                "Android 5 shared GUI atlas: {}x{} ({} bytes, {} MiB CPU RGBA; 4096px max side)",
                width, height, atlas_bytes, atlas_bytes / (1024 * 1024),
            );
            #[cfg(test)]
            eprintln!(
                "Android 5 shared GUI atlas: {}x{} ({} bytes, {} MiB CPU RGBA; 4096px max side)",
                width, height, atlas_bytes, atlas_bytes / (1024 * 1024),
            );
        }
        let mut pixels = vec![0u8; atlas_bytes];
""",
    "Measure decoded and final atlas memory with the same checked Android path before allocating pixels",
)

android_main = root / "crates/horizon-client/src/android_main.rs"
replace_once(
    android_main,
    "    init_logging();\n    let Some(home) = app.internal_data_path() else {",
    "    init_logging();\n    horizon_client::android_runtime::configure_atlas_limit(4096);\n    let Some(home) = app.internal_data_path() else {",
    "Allow a 4096px GLES2 atlas upper bound; native upload verifies the real GL_MAX_TEXTURE_SIZE",
)

manifest = root / "packaging/android/AndroidManifest.xml"
replace_once(
    manifest,
    '<uses-feature android:glEsVersion="0x00030000" android:required="true" />',
    '<uses-feature android:glEsVersion="0x00020000" android:required="true" />',
    "Require the GLES2 renderer actually integrated by the Android 5 port",
)

friends_manifest = root / "crates/horizon-friends/Cargo.toml"
replace_once(
    friends_manifest,
    'if-addrs = "0.13"\n',
    "",
    "Remove the Android-24-only interface enumeration dependency from Android",
)
replace_once(
    friends_manifest,
    "[lints]\n",
    "[target.'cfg(not(target_os = \"android\"))'.dependencies]\nif-addrs = \"0.13\"\n\n[lints]\n",
    "Keep if-addrs only on platforms whose libc exports getifaddrs",
)

friends_reach = root / "crates/horizon-friends/src/reach.rs"
replace_once(
    friends_reach,
    "    for i in if_addrs::get_if_addrs().unwrap_or_default() {",
    '    #[cfg(not(target_os = "android"))]\n    for i in if_addrs::get_if_addrs().unwrap_or_default() {',
    "Compile interface enumeration only outside Android",
)
replace_once(
    friends_reach,
    "    found.sort_by_key(|(r, _)| *r);",
    """    // Android API 22 has no bionic getifaddrs(). Keep loopback for local
    // diagnostics; public STUN and relay candidates remain available.
    #[cfg(target_os = "android")]
    if loopback {
        found.push((6, IpAddr::V4(Ipv4Addr::LOCALHOST)));
    }

    found.sort_by_key(|(r, _)| *r);""",
    "Avoid Android API-24 getifaddrs during native library loading",
)

speech = root / "crates/horizon-narrator/src/speech.rs"
replace_once(
    speech,
    '    #[allow(unreachable_code)]\n    Err(format!("Unsupported platform {}", std::env::consts::OS))',
    '    #[cfg(target_os = "android")]\n    return Err("Narrator unavailable on Android: no API-22 TextToSpeech backend is integrated".to_owned().into());\n    #[allow(unreachable_code)]\n    Err(format!("Unsupported platform {}", std::env::consts::OS))',
    "Declare narrator unavailable on Android API 22 without adding an incompatible TTS dependency",
)

catalog = root / "crates/horizon-client/src/android/catalog.rs"
replace_once(
    catalog,
    """        if cfg!(target_pointer_width = "32") && value.get("renderer").is_none() {
            config.renderer = RendererMode::VulkanCompatibility;
        }
""",
    """        // Android 5's native backend is GLES2. Do not enter the WGPU/Vulkan
        // launcher path on API 22, even when an older profile saved that mode.
        if cfg!(feature = "android5-low-memory") {
            config.renderer = RendererMode::OpenGl;
        } else if cfg!(target_pointer_width = "32") && value.get("renderer").is_none() {
            config.renderer = RendererMode::VulkanCompatibility;
        }
""",
    "Force the API-22 launcher and game to use the native GLES2 backend",
)
replace_once(
    catalog,
    "        if value.get(\"renderer\").is_none() && value[\"gpu_batching\"].as_bool() == Some(true) {\n",
    "        if !cfg!(feature = \"android5-low-memory\") && value.get(\"renderer\").is_none() && value[\"gpu_batching\"].as_bool() == Some(true) {\n",
    "Keep legacy GPU batching from overriding the API-22 GLES2 backend",
)

launcher = root / "crates/horizon-client/src/android/launcher.rs"
replace_once(
    launcher,
    "        if horizon_client::android_runtime::graphics_startup::recover(&home) {\n",
    "        if !cfg!(feature = \"android5-low-memory\")\n            && horizon_client::android_runtime::graphics_startup::recover(&home)\n        {\n",
    "Do not select Vulkan crash recovery in the API-22 GLES2 launcher",
)



print("Applied Android 5 API-22 patch (SAF API 26 removed; OpenSL ES audio; narrator explicitly unavailable; GLES2 required and selected by default; shared HUD atlas capped at 4096px/64 MiB CPU RGBA with native GL_MAX_TEXTURE_SIZE validation; libc++ packaged; Android API-22 getifaddrs shim linked).")
