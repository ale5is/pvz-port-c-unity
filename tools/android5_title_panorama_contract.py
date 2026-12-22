"""Behavioral source contract for the Android GLES2 title panorama path."""
from pathlib import Path


def _read(root: Path, relative: str, blockers: list[str]) -> str:
    path = root / relative
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        blockers.append(f"missing title-panorama integration source: {relative}")
        return ""


def _method(source: str, signature: str, next_signature: str) -> str:
    start = source.find(signature)
    end = source.find(next_signature, start + len(signature)) if start >= 0 else -1
    return source[start:end if end >= 0 else len(source)] if start >= 0 else ""


def title_panorama_blockers(root: Path) -> list[str]:
    root = Path(root)
    blockers: list[str] = []
    header = _read(root, "crates/horizon-android/gles2-native/horizon_gles2_bridge.h", blockers)
    bridge = _read(root, "crates/horizon-android/gles2-native/horizon_gles2_bridge.cpp", blockers)
    native = _read(root, "crates/horizon-android/gles2_native.rs", blockers)
    sky_header = _read(root, "crates/horizon-android/gles2-native/gles2-sky-background.h", blockers)
    sky_cpp = _read(root, "crates/horizon-android/gles2-native/gles2-sky-background.cpp", blockers)
    panorama_source = _read(root, "crates/horizon-client-render/src/gfx/panorama.rs", blockers)
    runtime = _read(root, "crates/horizon-client/src/android/gles2_egl.rs", blockers)
    game = _read(root, "crates/horizon-client/src/game.rs", blockers)

    ffi = (
        "pavo_gles2_initialize_title_panorama",
        "pavo_gles2_set_title_panorama",
        "pavo_gles2_draw_title_panorama",
    )
    for name in ffi:
        if header.count(name) != 1 or name not in native or name not in bridge:
            blockers.append(f"title panorama FFI must be declared and implemented exactly once: {name}")
    for marker in (
        "handle->sky_background.initialize_title_panorama()",
        "handle->sky_background.set_title_panorama(size, rgba, length)",
        "handle->sky_background.draw_title_panorama(view_proj)",
    ):
        if marker not in bridge:
            blockers.append("native bridge does not invoke the title panorama renderer: " + marker)
    if 'native.join("gles2-sky-background.cpp")' not in _read(root, "crates/horizon-android/build.rs", blockers):
        blockers.append("Cargo must compile the GLES2 title panorama implementation")
    for marker in (
        "const FACE_ORDER: [u8; 6] = [1, 3, 5, 4, 0, 2];",
        "faces.reduced(256)",
        "for row in data.chunks_exact((w * 4) as usize).rev()",
    ):
        if marker not in panorama_source:
            blockers.append("Vanilla panorama face order, Android reduction or vertical flip changed: " + marker)
    for marker in (
        "bool initialize_title_panorama();",
        "bool set_title_panorama(std::uint32_t size, const std::uint8_t* rgba, std::size_t length);",
        "bool draw_title_panorama(const float view_proj[16]);",
    ):
        if marker not in sky_header:
            blockers.append("GLES2 sky renderer header is missing: " + marker)
    initialize = _method(sky_cpp, "bool Gles2SkyBackground::initialize_title_panorama()", "bool Gles2SkyBackground::set_title_panorama(")
    upload = _method(sky_cpp, "bool Gles2SkyBackground::set_title_panorama(", "bool Gles2SkyBackground::draw_title_panorama(")
    draw = _method(sky_cpp, "bool Gles2SkyBackground::draw_title_panorama(", "void Gles2SkyBackground::abandon_context(")
    if "panorama_program_ && panorama_vertex_buffer_ && panorama_texture_" not in initialize:
        blockers.append("Title panorama GPU initialization must be idempotent across repeated menu bundle updates")
    if "while (glGetError() != GL_NO_ERROR)" not in initialize:
        blockers.append("Title panorama initialization must isolate stale GL errors before allocating resources")
    for marker in (
        "GL_TEXTURE_CUBE_MAP_POSITIVE_X + face",
        "length != face_bytes * 6u",
        "glPixelStorei(GL_UNPACK_ALIGNMENT, previous_unpack_alignment)",
    ):
        if marker not in upload:
            blockers.append("Six-face panorama upload is missing validation/state restoration: " + marker)
    for marker in (
        "glDisable(GL_DEPTH_TEST)", "glDisable(GL_BLEND)", "glDisable(GL_CULL_FACE)",
        "glDisable(GL_SCISSOR_TEST)", "glDepthMask(GL_FALSE)", "glDrawArrays(GL_TRIANGLES, 0, 36)",
        "if (depth_enabled) glEnable(GL_DEPTH_TEST); else glDisable(GL_DEPTH_TEST);",
        "if (blend_enabled) glEnable(GL_BLEND); else glDisable(GL_BLEND);",
        "if (cull_enabled) glEnable(GL_CULL_FACE); else glDisable(GL_CULL_FACE);",
        "if (scissor_enabled) glEnable(GL_SCISSOR_TEST); else glDisable(GL_SCISSOR_TEST);",
    ):
        if marker not in draw:
            blockers.append("Title panorama draw is missing its isolated GL state contract: " + marker)

    for marker in (
        "title_panorama: Option<Arc<horizon_client::gfx::panorama::Faces>>",
        "title_panorama_context_generation: Option<u64>",
        "pub(crate) fn set_title_panorama(",
        "fn ensure_title_panorama_current(",
        "Mat4::perspective_rh(85.0f32.to_radians(), aspect, 0.05, 10.0)",
        "Mat4::from_rotation_x(std::f32::consts::PI)",
        "Mat4::from_rotation_x(pitch.to_radians())",
        "Mat4::from_rotation_y(yaw.to_radians())",
    ):
        if marker not in runtime:
            blockers.append("Runtime is missing the exact vanilla panorama/resource contract: " + marker)

    recovery = _method(runtime, "fn ensure_context_current(", "pub(crate) fn initialize(")
    if (not recovery or recovery.find("set_title_panorama") < 0
            or "self.title_panorama_context_generation = Some(generation);" not in recovery
            or recovery.find("set_title_panorama") > recovery.find("self.context_generation = generation")):
        blockers.append("EGL context recovery must re-upload retained panorama faces before committing the new generation")

    loading_draw = _method(runtime, "pub(crate) fn draw_pages_at(", "pub(crate) fn present(")
    if not loading_draw:
        blockers.append("Loading GLES2 frame submission is missing")
    else:
        begin = loading_draw.find("self.egl.begin_frame(")
        panorama = loading_draw.find("draw_title_panorama(")
        hud = loading_draw.find("self.renderer.draw_hud(")
        if min(begin, panorama, hud) < 0 or not begin < panorama < hud:
            blockers.append("Loading must draw the title panorama after clear and before its HUD")
        if "panorama_yaw: f32" not in loading_draw or "panorama_pitch: f32" not in loading_draw:
            blockers.append("Loading GLES2 must consume the vanilla panorama yaw/pitch, not a hard-coded camera")

    game_frame = _method(runtime, "pub(crate) fn render_terrain_and_hud(", "pub(crate) fn update_lightmap(")
    if 'Some("title panorama frames")' in game_frame:
        blockers.append("Frame.title is still rejected instead of using the native panorama pass")
    begin = game_frame.find("self.begin_frame(")
    panorama = game_frame.find("draw_title_panorama(")
    hud = game_frame.find("self.draw_hud(")
    preflight = game_frame.find("ensure_title_panorama_current(")
    if min(begin, panorama, hud, preflight) < 0 or not preflight < begin < panorama < hud:
        blockers.append("Game title frames must validate/recover panorama before clear and draw it before HUD")

    set_ui = _method(game, "fn set_ui(&mut self, mut gui: UiResources, root: PathBuf)", "fn about_to_wait(")
    if "renderer.set_title_panorama(bundle.panorama.clone())" not in set_ui:
        blockers.append("Loading::set_ui must upload the exact menu bundle panorama to its EGL Runtime")
    loading_draw_game = _method(game, "    fn draw(&mut self)", "    fn finish(&mut self, loaded: Loaded)")
    if "let panorama_yaw = frame.yaw;" not in loading_draw_game or "animation_tick, panorama_yaw, 10.0" not in loading_draw_game:
        blockers.append("Loading must reuse loading_frame's vanilla scrolling yaw and 10-degree pitch for GLES2")
    if ("renderer.draw_pages_at(" not in loading_draw_game
            or ".and_then(|()| renderer.present(generation))" not in loading_draw_game
            or "Horizon GLES2 loading HUD frame failed" not in loading_draw_game):
        blockers.append("Loading must draw and present each GLES2 panorama/HUD frame and fail startup on draw errors")
    if "self.gles2.take()" in game and "Gles2GameBackend::new(" in game:
        # The eventual handoff may consume the Runtime, but only after the existing
        # complete-Frame guard is replaced by a separate, verified migration.
        pass
    return blockers