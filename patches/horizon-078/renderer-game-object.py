#!/usr/bin/env python3
"""Install backend-neutral Game renderer operations and its object-safe owner slot."""
import argparse
import re
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("source", type=Path)
root = parser.parse_args().source.resolve()
game = root / "crates/horizon-client/src/game.rs"
options = root / "crates/horizon-client/src/game/options.rs"
if not game.is_file() or not options.is_file():
    raise SystemExit("Missing Game or Game options source")
source = game.read_text(encoding="utf-8")
source_original = source
options_source = options.read_text(encoding="utf-8")
options_original = options_source

def once(text, old, new, label):
    count = text.count(old)
    if count != 1:
        raise SystemExit(f"{label}: expected one anchor, found {count}")
    return text.replace(old, new, 1)

trait_anchor = "    fn configure_hud(&mut self, atlas: &HudAtlas);\n"
trait_methods = """    /// Clear the previous dimension's section residency and install its new vertical layout.
    fn clear_sections(
        &mut self,
        layout: horizon_client_render::chunk::ColumnLayout,
    ) -> std::result::Result<(), horizon_render_api::RenderBackendError>;
"""
if "fn clear_sections(\n        &mut self,\n        layout: horizon_client_render::chunk::ColumnLayout," not in source:
    source = once(source, trait_anchor, trait_anchor + "\n" + trait_methods, "GameRendererBackend section/layout contract")
else:
    duplicate_lod_method = """    /// Apply the active backend's safe far-terrain distance limit.
    fn lod_distance_capped(&self, distance: u32) -> u32;
"""
    if duplicate_lod_method in source:
        source = source.replace(duplicate_lod_method, "", 1)

# lod_distance_capped already belongs to RenderBackend, inherited through
# NativeGameRenderBackend. Redeclaring it here makes method syntax ambiguous
# for the concrete WGPU Renderer, which also has an inherent method.
renderer_impl_start = source.find("impl GameRendererBackend for Renderer {")
renderer_impl_end = source.find("\n}", renderer_impl_start)
if renderer_impl_start < 0 or renderer_impl_end < 0:
    raise SystemExit("Could not isolate WGPU GameRendererBackend adapter")
renderer_impl = source[renderer_impl_start:renderer_impl_end]
duplicate_impl_lod = """    fn lod_distance_capped(&self, distance: u32) -> u32 {
        Renderer::lod_distance_capped(self, distance)
    }
"""
if duplicate_impl_lod in renderer_impl:
    renderer_impl = renderer_impl.replace(duplicate_impl_lod, "", 1)
    renderer_impl = renderer_impl.replace("\n\n\n    fn upload_wait(", "\n\n    fn upload_wait(", 1)
    source = source[:renderer_impl_start] + renderer_impl + source[renderer_impl_end:]

visible_trait = """    /// Block entities whose section has crossed the vanilla fade-in visibility threshold.
    fn visible_block_entities(
        &self,
        fade_seconds: f32,
    ) -> Box<dyn Iterator<Item = &([i32; 3], u32)> + '_>;

"""
if "fn visible_block_entities(\n        &self,\n        fade_seconds: f32," not in source:
    source = once(source, "    fn clear_sections(", visible_trait + "    fn clear_sections(", "object-safe visible block-entity iterator")

impl_anchor = """impl GameRendererBackend for Renderer {
    fn configure_hud(&mut self, atlas: &HudAtlas) {
        Renderer::configure_hud(self, atlas);
    }

    fn visible_block_entities(
        &self,
        fade_seconds: f32,
    ) -> Box<dyn Iterator<Item = &([i32; 3], u32)> + '_> {
        Box::new(Renderer::visible_block_entities(self, fade_seconds))
    }
}"""
impl_replacement = """impl GameRendererBackend for Renderer {
    fn configure_hud(&mut self, atlas: &HudAtlas) {
        Renderer::configure_hud(self, atlas);
    }

    fn visible_block_entities(
        &self,
        fade_seconds: f32,
    ) -> Box<dyn Iterator<Item = &([i32; 3], u32)> + '_> {
        Box::new(Renderer::visible_block_entities(self, fade_seconds))
    }

    fn screen_size(&self) -> [u32; 2] {
        Renderer::screen_size(self)
    }

    fn display_changed(&mut self) -> bool {
        Renderer::display_changed(self)
    }

    fn wants_water_plane(&self) -> bool {
        Renderer::wants_water_plane(self)
    }

    fn set_pass_timing(&mut self, on: bool) {
        Renderer::set_pass_timing(self, on);
    }

    fn native_shadow(&self) -> bool {
        Renderer::native_shadow(self)
    }

    fn invalidate_menu_blur(&mut self) {
        Renderer::invalidate_menu_blur(self);
    }

    fn has_cached_menu_blur(&self, radius: f32) -> bool {
        Renderer::has_cached_menu_blur(self, radius)
    }

    fn set_detailed_gpu_timing(&mut self, enabled: bool) {
        Renderer::set_detailed_gpu_timing(self, enabled);
    }

    fn apply_ui_settings(
        &mut self,
        settings: &horizon_client::settings::Settings,
        hdr_marker: &std::path::Path,
    ) {
        self.gamma = settings.gamma;
        self.fullbright = settings.extras.fullbright;
        self.improved_transparency = settings.improved_transparency;
        self.set_present_mode(settings.vsync, settings.horizon.present_mode);
        self.animated_textures = settings.horizon.animated_textures
            && !horizon_client::ui_theme::motion::game_animations_disabled();
        self.screenshot_quality = settings.horizon.screenshot_quality;
        self.set_mipmap_levels(settings.mipmap_levels.max(0) as u32);
        self.set_texture_filtering(
            settings.file.int("textureFiltering"),
            settings.file.int("maxAnisotropyBit"),
        );
        self.set_world_post(
            settings.horizon.resolution_scale as f32 / 100.0,
            settings.horizon.fxaa,
            settings.horizon.taa,
            settings.horizon.upscaling.ratio(),
        );
        self.set_hdr(
            settings.horizon.hdr,
            settings.horizon.paper_white_nits() as f32,
            settings.horizon.peak_nits() as f32,
            settings.horizon.hdr_black_level as f32 / 100.0,
            settings.horizon.hdr_ui_brightness as f32 / 100.0,
            hdr_marker,
        );
    }

    fn set_hdr_calibration(
        &mut self,
        calibration: Option<(u32, f32, f32)>,
    ) {
        Renderer::set_hdr_calibration(
            self,
            calibration.map(|(step, nits, band)| horizon_client::gfx::HdrCalibration {
                step,
                nits,
                band,
            }),
        );
    }

    fn render_game_frame(
        &mut self,
        frame: &horizon_client_render::frame::Frame<'_>,
        _hud: &HudBatch,
        _atlas: &HudAtlas,
        gamma: f32,
        fullbright: bool,
        _framebuffer_size: [u32; 2],
    ) -> std::result::Result<bool, horizon_render_api::RenderBackendError> {
        // Frame already borrows its HudBatch. Keep the explicit live settings
        // synchronized even when callers render without an options change.
        self.gamma = gamma;
        self.fullbright = fullbright;
        horizon_render_api::RenderBackend::render_frame(self, frame)
    }

    fn clear_sections(
        &mut self,
        layout: horizon_client_render::chunk::ColumnLayout,
    ) -> std::result::Result<(), horizon_render_api::RenderBackendError> {
        Renderer::clear_sections(self, layout);
        Ok(())
    }
}"""
impl_replacement_with_upload_wait = impl_replacement[:-1] + """

    fn upload_wait(&self) -> Duration {
        self.last_wait
    }
}"""
if impl_anchor in source:
    source = once(source, impl_anchor, impl_replacement, "WGPU GameRendererBackend adapter")
elif impl_replacement not in source and impl_replacement_with_upload_wait not in source:
    previous_impl = """impl GameRendererBackend for Renderer {
    fn configure_hud(&mut self, atlas: &HudAtlas) {
        Renderer::configure_hud(self, atlas);
    }

    fn screen_size(&self) -> [u32; 2] {
        Renderer::screen_size(self)
    }

    fn display_changed(&mut self) -> bool {
        Renderer::display_changed(self)
    }

    fn wants_water_plane(&self) -> bool {
        Renderer::wants_water_plane(self)
    }

    fn set_pass_timing(&mut self, on: bool) {
        Renderer::set_pass_timing(self, on);
    }

    fn native_shadow(&self) -> bool {
        Renderer::native_shadow(self)
    }

    fn invalidate_menu_blur(&mut self) {
        Renderer::invalidate_menu_blur(self);
    }

    fn has_cached_menu_blur(&self, radius: f32) -> bool {
        Renderer::has_cached_menu_blur(self, radius)
    }

    fn set_detailed_gpu_timing(&mut self, enabled: bool) {
        Renderer::set_detailed_gpu_timing(self, enabled);
    }

    fn apply_ui_settings(
        &mut self,
        settings: &horizon_client::settings::Settings,
        hdr_marker: &std::path::Path,
    ) {
        self.gamma = settings.gamma;
        self.fullbright = settings.extras.fullbright;
        self.improved_transparency = settings.improved_transparency;
        self.set_present_mode(settings.vsync, settings.horizon.present_mode);
        self.animated_textures = settings.horizon.animated_textures
            && !horizon_client::ui_theme::motion::game_animations_disabled();
        self.screenshot_quality = settings.horizon.screenshot_quality;
        self.set_mipmap_levels(settings.mipmap_levels.max(0) as u32);
        self.set_texture_filtering(
            settings.file.int("textureFiltering"),
            settings.file.int("maxAnisotropyBit"),
        );
        self.set_world_post(
            settings.horizon.resolution_scale as f32 / 100.0,
            settings.horizon.fxaa,
            settings.horizon.taa,
            settings.horizon.upscaling.ratio(),
        );
        self.set_hdr(
            settings.horizon.hdr,
            settings.horizon.paper_white_nits() as f32,
            settings.horizon.peak_nits() as f32,
            settings.horizon.hdr_black_level as f32 / 100.0,
            settings.horizon.hdr_ui_brightness as f32 / 100.0,
            hdr_marker,
        );
    }

    fn set_hdr_calibration(
        &mut self,
        calibration: Option<(u32, f32, f32)>,
    ) {
        Renderer::set_hdr_calibration(
            self,
            calibration.map(|(step, nits, band)| horizon_client::gfx::HdrCalibration {
                step,
                nits,
                band,
            }),
        );
    }

    fn render_game_frame(
        &mut self,
        frame: &horizon_client_render::frame::Frame<'_>,
        _hud: &HudBatch,
        _atlas: &HudAtlas,
        gamma: f32,
        fullbright: bool,
        _framebuffer_size: [u32; 2],
    ) -> std::result::Result<bool, horizon_render_api::RenderBackendError> {
        self.gamma = gamma;
        self.fullbright = fullbright;
        horizon_render_api::RenderBackend::render_frame(self, frame)
    }

    fn clear_sections(
        &mut self,
        layout: horizon_client_render::chunk::ColumnLayout,
    ) -> std::result::Result<(), horizon_render_api::RenderBackendError> {
        Renderer::clear_sections(self, layout);
        Ok(())
    }
}"""
    if previous_impl in source:
        source = once(source, previous_impl, impl_replacement, "WGPU GameRendererBackend visible block-entity adapter")
    else:
        raise SystemExit("WGPU GameRendererBackend adapter is neither pristine nor migrated")

# The options module is part of Game's backend-contract consumer surface too.
# Keep framebuffer queries and HDR calibration behind the neutral API.
def migrate_options(text: str, old: str, new: str, label: str, expected: int = 1) -> str:
    old_count = text.count(old)
    new_count = text.count(new)
    if old_count == expected and new_count == 0:
        return text.replace(old, new)
    if old_count == 0 and new_count == expected:
        return text
    raise SystemExit(
        f"{label}: expected {expected} pristine or migrated anchors, "
        f"found old={old_count}, new={new_count}"
    )

settings_old = """        if let Some(r) = self.renderer.as_mut() {
            r.gamma = s.gamma;
            r.fullbright = s.extras.fullbright;
            r.improved_transparency = s.improved_transparency;
            r.set_present_mode(s.vsync, s.horizon.present_mode);
            r.animated_textures = s.horizon.animated_textures
                && !horizon_client::ui_theme::motion::game_animations_disabled();
            r.screenshot_quality = s.horizon.screenshot_quality;
            r.set_mipmap_levels(s.mipmap_levels.max(0) as u32);
            r.set_texture_filtering(
                s.file.int("textureFiltering"),
                s.file.int("maxAnisotropyBit"),
            );
            r.set_world_post(
                s.horizon.resolution_scale as f32 / 100.0,
                s.horizon.fxaa,
                s.horizon.taa,
                s.horizon.upscaling.ratio(),
            );
            r.set_hdr(
                s.horizon.hdr,
                s.horizon.paper_white_nits() as f32,
                s.horizon.peak_nits() as f32,
                s.horizon.hdr_black_level as f32 / 100.0,
                s.horizon.hdr_ui_brightness as f32 / 100.0,
                &Self::options_path().with_file_name(horizon_client::graphics::HDR_MARKER),
            );
        }"""
settings_new = """        let hdr_marker = Self::options_path()
            .with_file_name(horizon_client::graphics::HDR_MARKER);
        if let Some(renderer) = self.renderer.as_mut() {
            renderer.apply_ui_settings(s, &hdr_marker);
        }"""
options_source = migrate_options(
    options_source, settings_old, settings_new,
    "Game::apply_ui_settings renderer delegation",
)

gui_size_old = """        let size = self
            .renderer
            .as_ref()
            .map_or([1280, 720], |r| [r.config.width, r.config.height]);"""
gui_size_new = """        let size = self
            .renderer
            .as_ref()
            .map_or([1280, 720], |renderer| renderer.screen_size());"""
options_source = migrate_options(
    options_source, gui_size_old, gui_size_new,
    "Game options GUI framebuffer query",
)

framebuffer_old = """        let framebuffer = self.renderer.as_ref().map_or([1280, 720], |r| {
            [r.config.width as i32, r.config.height as i32]
        });"""
framebuffer_new = """        let framebuffer = self.renderer.as_ref().map_or([1280, 720], |renderer| {
            let [width, height] = renderer.screen_size();
            [width as i32, height as i32]
        });"""
options_source = migrate_options(
    options_source, framebuffer_old, framebuffer_new,
    "Game options input framebuffer queries", expected=4,
)

calibration_old = """            r.set_hdr_calibration(picture.map(|(step, nits, band)| {
                horizon_client::gfx::HdrCalibration {
                    step: step.number(),
                    nits,
                    band,
                }
            }));"""
calibration_new = """            r.set_hdr_calibration(
                picture.map(|(step, nits, band)| (step.number(), nits, band)),
            );"""
options_source = migrate_options(
    options_source, calibration_old, calibration_new,
    "Game options backend-neutral HDR calibration",
)

for marker in (
    "r.config.width", "r.config.height", "r.gamma", "r.fullbright",
    "r.improved_transparency", "r.set_present_mode(", "r.animated_textures",
    "r.screenshot_quality", "r.set_mipmap_levels(", "r.set_texture_filtering(",
    "r.set_world_post(", "r.set_hdr(",
):
    if marker in options_source:
        raise SystemExit("Game options still accesses a concrete WGPU renderer member: " + marker)
if "renderer.apply_ui_settings(s, &hdr_marker);" not in options_source:
    raise SystemExit("Game::apply_ui_settings is not dispatched through GameRendererBackend")
if "r.set_hdr_calibration(" not in options_source or "horizon_client::gfx::HdrCalibration" in options_source or "r.screen_size()" not in options_source:
    raise SystemExit("Game options HDR calibration or framebuffer queries are not backend-dispatched")

old_clear = "            r.clear_sections(self.world.layout());"
new_clear = """            GameRendererBackend::clear_sections(r.as_mut(), self.world.layout())
                .map_err(|error| Box::new(error) as Box<dyn std::error::Error>)?;"""
if old_clear in source:
    count = source.count(old_clear)
    if count != 3:
        raise SystemExit(f"Expected three world/dimension section-clear call sites, found {count}")
    source = source.replace(old_clear, new_clear)
if source.count("GameRendererBackend::clear_sections(r.as_mut(), self.world.layout())") != 3:
    raise SystemExit("World/dimension section clears are neither pristine nor fully backend-dispatched")

# Game owns one event-thread backend object. Loading keeps its separate concrete
# WGPU fallback until the complete native Frame pass graph is ready to hand off.
game_start = source.find("struct Game<'a> {")
game_end = source.find("\n}", game_start)
if game_start < 0 or game_end < 0:
    raise SystemExit("Could not isolate Game renderer owner")
owner = source[game_start:game_end]
concrete = "    renderer: Option<Renderer>,"
boxed = "    renderer: Option<Box<dyn GameRendererBackend + 'a>>,"
if owner.count(concrete) == 1 and boxed not in owner:
    owner = once(owner, concrete, boxed, "Game event-thread backend owner")
elif owner.count(boxed) != 1 or concrete in owner:
    raise SystemExit("Game renderer field is neither the concrete input nor one object-safe backend slot")
source = source[:game_start] + owner + source[game_end:]

loading_start = source.find("struct Loading {")
loading_end = source.find("\n}", loading_start)
if loading_start < 0 or loading_end < 0 or concrete not in source[loading_start:loading_end]:
    raise SystemExit("Loading must retain its isolated concrete WGPU fallback renderer")

renderer_for_start = source.find("fn renderer_for(")
renderer_for_end = source.find("\n    fn apply_settings(", renderer_for_start)
if renderer_for_start < 0 or renderer_for_end < 0:
    raise SystemExit("Could not isolate Game::renderer_for WGPU reuse boundary")
renderer_for = source[renderer_for_start:renderer_for_end]
renderer_previous = """            gui,
            self.renderer.as_ref(),
            None,
            rendering_api(&self.settings),"""
renderer_none = """            gui,
            None,
            None,
            rendering_api(&self.settings),"""
renderer_previous_count = renderer_for.count(renderer_previous)
renderer_none_count = renderer_for.count(renderer_none)
if (renderer_previous_count, renderer_none_count) == (1, 0):
    renderer_for = once(renderer_for, renderer_previous, renderer_none, "keep Game renderer recreation behind the backend object boundary")
elif (renderer_previous_count, renderer_none_count) != (0, 1):
    raise SystemExit(
        "Game::renderer_for must stop reaching through the backend object for a concrete WGPU renderer: "
        f"previous_renderer={renderer_previous_count}, previous_none={renderer_none_count}"
    )
source = source[:renderer_for_start] + renderer_for + source[renderer_for_end:]
game_impl = source.find("impl ApplicationHandler for Game<'_>")
next_impl = source.find("\nstruct Loading {", game_impl + 1)
if game_impl < 0 or next_impl < 0:
    raise SystemExit("Could not isolate Game ApplicationHandler renderer construction")
scope = source[game_impl:next_impl]
old_statement = "self.renderer = Some(r);"
old_match = "Ok(r) => self.renderer = Some(r),"
boxed_statement = "self.renderer = Some(Box::new(r));"
boxed_match = "Ok(r) => self.renderer = Some(Box::new(r)),"
plain_statements = scope.count(old_statement)
plain_matches = scope.count(old_match)
boxed_statements = scope.count(boxed_statement)
boxed_matches = scope.count(boxed_match)
if (plain_statements, plain_matches, boxed_statements, boxed_matches) == (0, 0, 1, 0):
    pass
elif (plain_statements, plain_matches, boxed_statements, boxed_matches) == (1, 0, 0, 0):
    scope = once(scope, old_statement, boxed_statement, "Game WGPU fallback object construction")
elif (plain_statements, plain_matches, boxed_statements, boxed_matches) == (0, 1, 0, 0):
    scope = once(scope, old_match, boxed_match, "Game WGPU fallback match construction")
else:
    raise SystemExit(
        "Pinned Horizon Game renderer construction inventory is not the expected one boxed owner: "
        f"plain_statements={plain_statements}, plain_match_arms={plain_matches}, "
        f"boxed_statements={boxed_statements}, boxed_match_arms={boxed_matches}"
    )
source = source[:game_impl] + scope + source[next_impl:]
if scope.count(boxed_statement) + scope.count(boxed_match) != 1:
    raise SystemExit("The pinned Game ApplicationHandler must install exactly one object-safe fallback owner")

# Loading remains a concrete WGPU fallback owner; it must never be boxed by the
# Game-only assignment rewrite above.
loading_impl_start = source.find("impl Loading {")
loading_impl_end = source.find("\nimpl ApplicationHandler for App", loading_impl_start)
if loading_impl_start < 0 or loading_impl_end < 0:
    raise SystemExit("Could not isolate Loading renderer construction")
loading_impl = source[loading_impl_start:loading_impl_end]
loading_boxed = loading_impl.count(boxed_statement)
loading_plain = loading_impl.count(old_statement)
if (loading_boxed, loading_plain) == (1, 0):
    loading_impl = once(loading_impl, boxed_statement, old_statement, "restore concrete Loading renderer")
elif (loading_boxed, loading_plain) != (0, 1):
    raise SystemExit(f"Loading renderer construction must remain concrete: boxed={loading_boxed}, plain={loading_plain}")
source = source[:loading_impl_start] + loading_impl + source[loading_impl_end:]

# UFCS does not auto-deref Box<dyn GameRendererBackend>. Pass the trait object
# behind the Box explicitly; method-syntax calls continue to use normal autoderef.
game_section_start = source.find("struct Game<'a> {")
game_section_end = source.find("\nstruct Loading {", game_section_start)
if game_section_start < 0 or game_section_end < 0:
    raise SystemExit("Could not isolate Game code for boxed backend UFCS dispatch")
game_section = source[game_section_start:game_section_end]
boxed_ufcs = (
    ("GameRendererBackend", "clear_sections", "r", "as_mut"),
    ("GameRendererBackend", "clear_lods", "renderer", "as_mut"),
    ("GameRendererBackend", "evict_columns", "renderer", "as_mut"),
    ("GameRendererBackend", "queue_lods", "renderer", "as_mut"),
    ("GameRendererBackend", "lod_detail_columns", "renderer", "as_ref"),
    ("GameRendererBackend", "upload_lods", "renderer", "as_mut"),
    ("RenderBackend", "metrics", "renderer", "as_ref"),
    ("RenderBackend", "request_screenshot", "renderer", "as_mut"),
    ("RenderBackend", "suspend_surface", "renderer", "as_mut"),
    ("RenderBackend", "resize", "renderer", "as_mut"),
    ("RenderBackend", "recreate_surface", "renderer", "as_mut"),
    ("RenderBackend", "resize", "r", "as_mut"),
    ("RenderBackend", "metrics", "r", "as_ref"),
)
for trait_name, method, receiver, access in boxed_ufcs:
    pattern = re.compile(
        rf"({re.escape(trait_name)}::{re.escape(method)}\(\s*){re.escape(receiver)}(?=\s*[,\)])"
    )
    game_section = pattern.subn(rf"\1{receiver}.{access}()", game_section)[0]
source = source[:game_section_start] + game_section + source[game_section_end:]

if source.count("\nimpl ApplicationHandler for Game<'_> {") != 1 or "ApplicationHaimpl ApplicationHandler" in source:
    raise SystemExit("Game ApplicationHandler declaration was corrupted or duplicated during backend ownership patching")

# Verify the Game call sites now pass the trait object behind Box to UFCS.
game_section_start = source.find("struct Game<'a> {")
game_section_end = source.find("\nstruct Loading {", game_section_start)
game_section = source[game_section_start:game_section_end] if game_section_start >= 0 and game_section_end > game_section_start else ""
for trait_name, method, receiver, _access in boxed_ufcs:
    pattern = re.compile(
        rf"{re.escape(trait_name)}::{re.escape(method)}\(\s*{re.escape(receiver)}(?=\s*[,\)])"
    )
    if pattern.search(game_section):
        raise SystemExit(f"Game boxed backend UFCS receiver is not dereferenced: {trait_name}::{method}({receiver},")

handoff = "game.renderer = Some(renderer);"
boxed_handoff = "game.renderer = Some(Box::new(renderer));"
if source.count(handoff) == 1 and boxed_handoff not in source:
    source = once(source, handoff, boxed_handoff, "box WGPU fallback at the Loading-to-Game backend boundary")
elif source.count(boxed_handoff) != 1 or handoff in source:
    raise SystemExit("Loading-to-Game WGPU fallback handoff is neither concrete input nor one boxed backend transfer")

for marker in (
    boxed,
    "impl GameRendererBackend for Renderer",
    "fn clear_sections(",
    "fn screen_size(&self) -> [u32; 2]",
    "fn camera_frustum(",
    "fn display_changed(&mut self) -> bool",
    "fn wants_water_plane(&self) -> bool",
    "fn set_pass_timing(&mut self, on: bool)",
    "fn native_shadow(&self) -> bool",
    "fn invalidate_menu_blur(&mut self)",
    "fn has_cached_menu_blur(&self, radius: f32) -> bool",
    "fn set_detailed_gpu_timing(&mut self, enabled: bool)",
    "fn apply_ui_settings(\n        &mut self,\n        settings: &horizon_client::settings::Settings,",
    "fn set_hdr_calibration(\n        &mut self,\n        calibration: Option<(u32, f32, f32)>,",
    "fn render_game_frame(\n        &mut self,\n        frame: &horizon_client_render::frame::Frame<'_>,",
    "self.gamma = settings.gamma;",
    "self.fullbright = settings.extras.fullbright;",
    "self.gamma = gamma;",
    "self.fullbright = fullbright;",
    "horizon_render_api::RenderBackend::render_frame(self, frame)",
    "Renderer::screen_size(self)",
    "Renderer::display_changed(self)",
    "Renderer::wants_water_plane(self)",
    "Renderer::set_pass_timing(self, on)",
    "Renderer::native_shadow(self)",
    "Renderer::invalidate_menu_blur(self)",
    "Renderer::has_cached_menu_blur(self, radius)",
    "Renderer::set_detailed_gpu_timing(self, enabled)",
    "GameRendererBackend::clear_sections(r.as_mut(), self.world.layout())",
    boxed_statement,
    boxed_handoff,
    "renderer: Option<Renderer>,",
):
    if marker not in source:
        raise SystemExit("Game renderer object postcondition missing: " + marker)

if source.count("GameRendererBackend::clear_sections(r.as_mut(), self.world.layout())") != 3:
    raise SystemExit("Expected all three world/dimension clears to use GameRendererBackend")
if "r.clear_sections(self.world.layout())" in source:
    raise SystemExit("A concrete WGPU section-clear call remains in Game")
if source.count("map_err(|error| Box::new(error) as Box<dyn std::error::Error>)?;") != 3:
    raise SystemExit("World/dimension section-clear failures must propagate; stale previous-dimension meshes must never be rendered")

if source != source_original:
    game.write_text(source, encoding="utf-8")
if options_source != options_original:
    options.write_text(options_source, encoding="utf-8")
print("Game owns the object-safe event-thread backend; WGPU remains the boxed fallback and Loading stays fail-closed until the native Frame graph is complete.")
