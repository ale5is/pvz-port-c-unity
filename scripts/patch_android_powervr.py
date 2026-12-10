#!/usr/bin/env python3
"""Port Starling's PowerVR Rogue recovery and BXM shader interface fix to Horizon 0.7.8."""

from pathlib import Path
import sys


def replace_once(source: str, old: str, new: str, label: str) -> str:
    old_count, new_count = source.count(old), source.count(new)
    # Some patched blocks intentionally contain the original anchor as a prefix.
    if new_count == 1 and old_count <= 1:
        return source
    if old_count == 1 and new_count == 0:
        return source.replace(old, new, 1)
    raise SystemExit(
        f"{label}: expected one original or patched block "
        f"(original={old_count}, patched={new_count})"
    )


OLD_OPEN_DEVICE = '''async fn open_device(
    window: &Arc<Window>,
    offscreen: bool,
    api: GraphicsApi,
    layers: u32,
) -> Result<Opened> {
    // A software adapter (WARP, llvmpipe) is a last resort: a later backend may
    // have the real GPU (#3978: a Fermi GPU with no Vulkan and no DX12 driver
    // still has OpenGL).
    match open_device_with(window, offscreen, api, layers, false).await {
        Ok(opened) => Ok(opened),
        Err(first) => match open_device_with(window, offscreen, api, layers, true).await {
            Ok(opened) => {
                log::warn!(
                    "Horizon renderer: no GPU adapter could be used ({first}); \\
                     rendering on the CPU, which is slow"
                );
                Ok(opened)
            }
            Err(_) => Err(first),
        },
    }
}
/// \x60open_device\x60, taking an adapter of the CPU type (software rendering) only
/// when \x60allow_cpu\x60.
'''
NEW_OPEN_DEVICE = '''async fn open_device(
    window: &Arc<Window>,
    offscreen: bool,
    api: GraphicsApi,
    layers: u32,
) -> Result<Opened> {
    let wgpu_backend = std::env::var_os("WGPU_BACKEND").is_some();
    let mut api = api.with_env();
    if api == GraphicsApi::Auto
        && !wgpu_backend
        && cfg!(target_os = "android")
        && let Some(gpu) = vulkan_gpu_name(window)
            .await
            .filter(|name| rogue_vulkan_crashes(name))
    {
        log::warn!(
            "Horizon renderer: {gpu}'s Vulkan driver is known to crash or draw terrain in pieces; \\
             Auto uses OpenGL ES on this GPU"
        );
        api = GraphicsApi::OpenGl;
    }
    // A software adapter (WARP, llvmpipe) is a last resort: a later backend may
    // have the real GPU (#3978: a Fermi GPU with no Vulkan and no DX12 driver
    // still has OpenGL).
    match open_device_with(window, offscreen, api, layers, false).await {
        Ok(opened) => Ok(opened),
        Err(first) => match open_device_with(window, offscreen, api, layers, true).await {
            Ok(opened) => {
                log::warn!(
                    "Horizon renderer: no GPU adapter could be used ({first}); \\
                     rendering on the CPU, which is slow"
                );
                Ok(opened)
            }
            Err(_) => Err(first),
        },
    }
}
/// The name of the GPU Vulkan would give, asked before any device exists.
async fn vulkan_gpu_name(window: &Arc<Window>) -> Option<String> {
    let instance = wgpu::Instance::new(instance_descriptor(
        wgpu::Backends::VULKAN,
        Some(window),
        false,
    ));
    let adapter = instance
        .request_adapter(&wgpu::RequestAdapterOptions {
            power_preference: wgpu::PowerPreference::HighPerformance,
            force_fallback_adapter: false,
            ..Default::default()
        })
        .await
        .ok()?;
    Some(adapter.get_info().name)
}
/// PowerVR Rogue (GE8320, GE8322, GE8300...) has Vulkan drivers known to crash
/// on the first submission or render terrain in pieces. PowerVR BXM is not Rogue.
fn rogue_vulkan_crashes(gpu: &str) -> bool {
    gpu.contains("PowerVR Rogue")
}
/// \x60open_device\x60, taking an adapter of the CPU type (software rendering) only
/// when \x60allow_cpu\x60.
'''

OLD_GRAPHICS_MARKER = 'pub const HDR_MARKER: &str = "horizon-hdr-pending";'
NEW_GRAPHICS_MARKER = '''pub const HDR_MARKER: &str = "horizon-hdr-pending";
/// Written before the Android renderer opens its device, removed after its first presented frame.
/// If it survives a process crash, the next start switches Auto/Vulkan to OpenGL ES.
pub const RENDERER_MARKER: &str = "horizon-renderer-pending";'''

OLD_BOOL_TEXT = "fn bool_text(v: bool) -> &'static str {"
NEW_BOOL_TEXT = '''/// If the previous Android start died in the graphics driver before presenting a frame,
/// leave Vulkan for OpenGL ES. An explicit OpenGL choice stays unchanged.
fn after_driver_crash(api: GraphicsApi) -> GraphicsApi {
    match api {
        GraphicsApi::Auto | GraphicsApi::Vulkan => GraphicsApi::OpenGl,
        other => other,
    }
}
fn bool_text(v: bool) -> &'static str {'''

OLD_GRAPHICS_LOAD = '''        if fs::remove_file(dir.join(HDR_MARKER)).is_ok() && g.hdr {
            g.hdr = false;
            g.save(dir);
            log::warn!(
                "the last start ended before HDR output showed a frame; HDR is off now (graphics option hdr, in {FILE})"
            );
        }
        g'''
NEW_GRAPHICS_LOAD = '''        if fs::remove_file(dir.join(HDR_MARKER)).is_ok() && g.hdr {
            g.hdr = false;
            g.save(dir);
            log::warn!(
                "the last start ended before HDR output showed a frame; HDR is off now (graphics option hdr, in {FILE})"
            );
        }
        if fs::remove_file(dir.join(RENDERER_MARKER)).is_ok()
            && cfg!(target_os = "android")
            && after_driver_crash(g.api) != g.api
        {
            g.api = after_driver_crash(g.api);
            g.save(dir);
            log::warn!(
                "the last start ended inside the graphics driver before its first frame; \\
                 the graphics API is OpenGL ES now (Video Settings, or graphicsApi in {FILE})"
            );
        }
        g'''

OLD_GRAPHICS_TESTS = '''mod tests {
    use super::*;
'''
NEW_GRAPHICS_TESTS = '''mod tests {
    use super::*;

    #[test]
    fn a_driver_crash_at_start_leaves_vulkan_for_opengl() {
        assert_eq!(after_driver_crash(GraphicsApi::Auto), GraphicsApi::OpenGl);
        assert_eq!(after_driver_crash(GraphicsApi::Vulkan), GraphicsApi::OpenGl);
        assert_eq!(after_driver_crash(GraphicsApi::OpenGl), GraphicsApi::OpenGl);
        assert_eq!(after_driver_crash(GraphicsApi::Dx12), GraphicsApi::Dx12);
    }
'''

OLD_GFX_MODS = '''mod entity_batch;
mod entity_outline;
mod weather;'''
NEW_GFX_MODS = '''mod entity_batch;
mod entity_outline;
#[cfg(test)]
mod inter_stage_tests;
mod weather;'''

OLD_RENDERER_FIELD = '''    /// The marker file of an HDR output that has not presented a frame yet
    /// (\x60graphics::HDR_MARKER\x60).
    hdr_marker: Option<std::path::PathBuf>,'''
NEW_RENDERER_FIELD = '''    /// The marker file of an HDR output that has not presented a frame yet
    /// (\x60graphics::HDR_MARKER\x60).
    hdr_marker: Option<std::path::PathBuf>,
    /// The marker of a renderer start that has not presented a frame yet.
    start_marker: Option<std::path::PathBuf>,'''

OLD_RENDERER_INIT = "            hdr_marker: None,"
NEW_RENDERER_INIT = '''            hdr_marker: None,
            start_marker: None,'''

OLD_SET_HDR = "    pub fn set_hdr("
NEW_SET_HDR = '''    /// Removes the renderer-start marker once a frame has been presented.
    pub fn forget_start_marker(&mut self, marker: std::path::PathBuf) {
        self.start_marker = Some(marker);
    }
    pub fn set_hdr('''

OLD_FIRST_FRAME = '''            if self.hdr.is_some()
                && let Some(marker) = self.hdr_marker.take()
            {
                let _ = std::fs::remove_file(marker);
                log::info!("Horizon renderer: HDR output presented its first frame");
            }
            if reconfigure {'''
NEW_FIRST_FRAME = '''            if self.hdr.is_some()
                && let Some(marker) = self.hdr_marker.take()
            {
                let _ = std::fs::remove_file(marker);
                log::info!("Horizon renderer: HDR output presented its first frame");
            }
            if let Some(marker) = self.start_marker.take() {
                let _ = std::fs::remove_file(marker);
            }
            if reconfigure {'''

OLD_GFX_TEST = '''    #[test]
    fn auto_tries_vulkan_then_directx_12_then_opengl() {'''
NEW_GFX_TEST = '''    #[test]
    fn auto_leaves_vulkan_on_powervr_rogue_only() {
        use super::rogue_vulkan_crashes;
        assert!(rogue_vulkan_crashes("PowerVR Rogue GE8320"));
        assert!(rogue_vulkan_crashes("PowerVR Rogue GE8322"));
        assert!(!rogue_vulkan_crashes("PowerVR BXM-8-256"));
        assert!(!rogue_vulkan_crashes("Mali-G57 MC2"));
        assert!(!rogue_vulkan_crashes("Adreno (TM) 610"));
    }
    #[test]
    fn auto_tries_vulkan_then_directx_12_then_opengl() {'''

OLD_GAME_PREPARED = '''    let prepared = Some(prepared.unwrap_or_else(|| prepare_renderer_textures(pack)));
    let mut renderer = pollster::block_on(Renderer::new('''
NEW_GAME_PREPARED = '''    let prepared = Some(prepared.unwrap_or_else(|| prepare_renderer_textures(pack)));
    // If opening the first Android renderer crashes in the driver, the next start uses GLES.
    #[cfg(target_os = "android")]
    let start_marker = previous.is_none().then(|| {
        let marker = Game::options_path().with_file_name(horizon_client::graphics::RENDERER_MARKER);
        let _ = std::fs::write(&marker, "the renderer was starting\\n");
        marker
    });
    let mut renderer = pollster::block_on(Renderer::new('''
OLD_GAME_MARKER_COMMENT = "    // Made here when the worker did not: the renderer's own fallback has no LabPBR maps.\\n"
NEW_GAME_MARKER_COMMENT = OLD_GAME_MARKER_COMMENT + '''    // If opening the first Android renderer crashes in the driver, the next start uses GLES.
    #[cfg(target_os = "android")]
    let start_marker = previous.is_none().then(|| {
        let marker = Game::options_path().with_file_name(horizon_client::graphics::RENDERER_MARKER);
        let _ = std::fs::write(&marker, "the renderer was starting\\n");
        marker
    });
'''
OLD_GAME_RENDERER = "    let mut renderer = pollster::block_on(Renderer::new("
NEW_GAME_RENDERER = '''    // If opening the first Android renderer crashes in the driver, the next start uses GLES.
    #[cfg(target_os = "android")]
    let start_marker = previous.is_none().then(|| {
        let marker = Game::options_path().with_file_name(horizon_client::graphics::RENDERER_MARKER);
        let _ = std::fs::write(&marker, "the renderer was starting\\n");
        marker
    });
    let mut renderer = pollster::block_on(Renderer::new('''

OLD_GAME_SPRITE = '''    renderer.hud.sprite_animations = atlas
'''
NEW_GAME_SPRITE = '''    #[cfg(target_os = "android")]
    if let Some(marker) = start_marker {
        renderer.forget_start_marker(marker);
    }
    renderer.hud.sprite_animations = atlas
'''

OLD_ENTITY_FIELDS = '''    @location(2) spherical: f32,
    @location(3) cylindrical: f32,'''
NEW_ENTITY_FIELDS = '''    @location(2) fog_distance: vec2<f32>,'''


def patch_gfx(source: str) -> str:
    for old, new, label in (
        (OLD_GFX_MODS, NEW_GFX_MODS, "WGSL inter-stage test module"),
        (OLD_OPEN_DEVICE, NEW_OPEN_DEVICE, "PowerVR Rogue Vulkan fallback"),
        (OLD_RENDERER_FIELD, NEW_RENDERER_FIELD, "renderer-start marker field"),
        (OLD_RENDERER_INIT, NEW_RENDERER_INIT, "renderer-start marker initialization"),
        (OLD_SET_HDR, NEW_SET_HDR, "renderer-start marker method"),
        (OLD_FIRST_FRAME, NEW_FIRST_FRAME, "renderer-start marker first-frame cleanup"),
        (OLD_GFX_TEST, NEW_GFX_TEST, "PowerVR GPU-name test"),
    ):
        source = replace_once(source, old, new, label)
    return source


def patch_graphics(source: str) -> str:
    for old, new, label in (
        (OLD_GRAPHICS_MARKER, NEW_GRAPHICS_MARKER, "renderer marker constant"),
        (OLD_BOOL_TEXT, NEW_BOOL_TEXT, "driver-crash API fallback"),
        (OLD_GRAPHICS_LOAD, NEW_GRAPHICS_LOAD, "driver-crash marker handling"),
        (OLD_GRAPHICS_TESTS, NEW_GRAPHICS_TESTS, "driver-crash fallback test"),
    ):
        source = replace_once(source, old, new, label)
    return source


def patch_game(source: str) -> str:
    if NEW_GAME_PREPARED in source or NEW_GAME_MARKER_COMMENT in source or NEW_GAME_RENDERER in source:
        pass
    elif OLD_GAME_PREPARED in source:
        source = replace_once(source, OLD_GAME_PREPARED, NEW_GAME_PREPARED, "write renderer-start marker before prepared renderer")
    elif source.count(OLD_GAME_MARKER_COMMENT) == 1:
        # Native mixin injections rewrite the texture-preparation expression but leave
        # this unique comment immediately before the first Renderer::new call.
        source = replace_once(source, OLD_GAME_MARKER_COMMENT, NEW_GAME_MARKER_COMMENT, "write renderer-start marker before prepared renderer")
    elif source.count(OLD_GAME_RENDERER) == 1:
        source = replace_once(source, OLD_GAME_RENDERER, NEW_GAME_RENDERER, "write renderer-start marker before Renderer::new")
    else:
        raise SystemExit("write renderer-start marker: expected the prepared-renderer comment or Renderer::new anchor")
    return replace_once(source, OLD_GAME_SPRITE, NEW_GAME_SPRITE, "attach renderer-start marker")


def patch_entity_shader(source: str) -> str:
    source = replace_once(source, OLD_ENTITY_FIELDS, NEW_ENTITY_FIELDS, "pack fog distances into vec2")
    source = source.replace("out.spherical", "out.fog_distance.x")
    source = source.replace("out.cylindrical", "out.fog_distance.y")
    source = source.replace("in.spherical", "in.fog_distance.x")
    source = source.replace("in.cylindrical", "in.fog_distance.y")
    if any(token in source for token in ("out.spherical", "out.cylindrical", "in.spherical", "in.cylindrical")):
        raise SystemExit("entity.wgsl: legacy fog-distance varyings remain")
    return source


def patch_cloud_shader(source: str) -> str:
    return replace_once(
        source, "in.spherical", "in.fog_distance.x", "cloud fog-distance varying"
    )


def patch_tree(root: Path) -> None:
    render = root / "crates/horizon-client-render/src"
    gfx_path = render / "gfx.rs"
    graphics_path = render / "graphics.rs"
    game_path = root / "crates/horizon-client/src/game.rs"
    entity_path = render / "entity.wgsl"
    clouds_path = render / "oit_clouds.wgsl"
    template_path = Path(__file__).with_name("inter_stage_tests.rs.template")
    test_path = render / "gfx/inter_stage_tests.rs"

    for path, patcher in (
        (gfx_path, patch_gfx),
        (graphics_path, patch_graphics),
        (game_path, patch_game),
        (entity_path, patch_entity_shader),
        (clouds_path, patch_cloud_shader),
    ):
        if not path.is_file():
            raise SystemExit(f"PowerVR compatibility patch: missing source file {path}")
        old = path.read_text(encoding="utf-8")
        new = patcher(old)
        if new != old:
            path.write_text(new, encoding="utf-8")

    if not template_path.is_file():
        raise SystemExit(f"PowerVR compatibility patch: missing test template {template_path}")
    template = template_path.read_text(encoding="utf-8")
    if "static_entity.wgsl" in template:
        raise SystemExit("inter-stage test template must match the 0.7.8 shader set")
    if test_path.exists():
        if test_path.read_text(encoding="utf-8") != template:
            raise SystemExit(f"PowerVR compatibility patch: unexpected existing test file {test_path}")
    else:
        test_path.write_text(template, encoding="utf-8")


def rogue_vulkan_crashes(gpu: str) -> bool:
    return "PowerVR Rogue" in gpu


def after_driver_crash(api: str) -> str:
    return "OpenGl" if api in ("Auto", "Vulkan") else api


def self_test() -> None:
    assert rogue_vulkan_crashes("PowerVR Rogue GE8320")
    assert rogue_vulkan_crashes("PowerVR Rogue GE8322")
    assert not rogue_vulkan_crashes("PowerVR BXM-8-256")
    assert not rogue_vulkan_crashes("Mali-G57 MC2")
    assert not rogue_vulkan_crashes("Adreno (TM) 610")
    assert after_driver_crash("Auto") == "OpenGl"
    assert after_driver_crash("Vulkan") == "OpenGl"
    assert after_driver_crash("OpenGl") == "OpenGl"
    assert after_driver_crash("Dx12") == "Dx12"
    assert replace_once("old", "old", "old-new", "self-test") == "old-new"
    assert replace_once("old-new", "old", "old-new", "self-test") == "old-new"
    game_sample = OLD_GAME_PREPARED + "\n    renderer.hud.sprite_animations = atlas\n"
    patched_game = patch_game(game_sample)
    assert NEW_GAME_PREPARED in patched_game and NEW_GAME_SPRITE in patched_game
    assert patch_game(patched_game) == patched_game
    # Native-mod mixins may rewrite texture preparation; keep the pre-device marker.
    mixed_game_sample = OLD_GAME_MARKER_COMMENT + "    let prepared = Some(injected_prepare(pack));\n" + OLD_GAME_RENDERER + "\n    renderer.hud.sprite_animations = atlas\n"
    patched_mixed_game = patch_game(mixed_game_sample)
    assert NEW_GAME_MARKER_COMMENT in patched_mixed_game and NEW_GAME_SPRITE in patched_mixed_game
    assert patch_game(patched_mixed_game) == patched_mixed_game
    sample = OLD_ENTITY_FIELDS + "\n    out.spherical = 1.0;\n    out.cylindrical = 2.0;\n    let f = in.spherical + in.cylindrical;"
    patched = patch_entity_shader(sample)
    assert "fog_distance: vec2<f32>" in patched
    assert "out.fog_distance.x" in patched and "out.fog_distance.y" in patched
    assert "in.fog_distance.x" in patched and "in.fog_distance.y" in patched
    assert patch_entity_shader(patched) == patched
    template = Path(__file__).with_name("inter_stage_tests.rs.template").read_text(encoding="utf-8")
    assert "static_entity.wgsl" not in template
    assert "const LIMIT" in template
    print("Android PowerVR compatibility patch self-test passed; Rogue fallback and BXM shader packing are ready.")


def main() -> None:
    if len(sys.argv) == 2 and sys.argv[1] == "--self-test":
        self_test()
        return
    if len(sys.argv) != 2:
        raise SystemExit("usage: patch_android_powervr.py <Horizon source root> | --self-test")
    patch_tree(Path(sys.argv[1]).resolve())
    print("Android PowerVR patch applied: Rogue Vulkan fallback, first-frame crash marker and BXM inter-stage shader fix.")


if __name__ == "__main__":
    main()
