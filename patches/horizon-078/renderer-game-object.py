#!/usr/bin/env python3
"""Install backend-neutral Game renderer operations without prematurely replacing its WGPU owner."""
import argparse
import re
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("source", type=Path)
root = parser.parse_args().source.resolve()
game = root / "crates/horizon-client/src/game.rs"
options = root / "crates/horizon-client/src/game/options.rs"
remote = root / "crates/horizon-client/src/game/remote.rs"
chat = root / "crates/horizon-client/src/game/chat.rs"
control = root / "crates/horizon-client/src/game/control.rs"
native_hooks = root / "crates/horizon-client/src/game/native_hooks.rs"
saving = root / "crates/horizon-client/src/game/saving.rs"
block_entity_anims = root / "crates/horizon-client/src/game/block_entity_anims.rs"
render_tick = root / "crates/horizon-client/src/game/render_tick.rs"
if any(not path.is_file() for path in (game, options, remote, chat, control, native_hooks, saving, block_entity_anims, render_tick)):
    raise SystemExit("Missing Game, options, remote, chat, control, native-hooks, saving or block-entity consumer source")
source = game.read_text(encoding="utf-8")
source_original = source
options_source = options.read_text(encoding="utf-8")
options_original = options_source
remote_source = remote.read_text(encoding="utf-8")
remote_source_original = remote_source
chat_source = chat.read_text(encoding="utf-8")
chat_source_original = chat_source
control_source = control.read_text(encoding="utf-8")
control_source_original = control_source
native_hooks_source = native_hooks.read_text(encoding="utf-8")
native_hooks_source_original = native_hooks_source
saving_source = saving.read_text(encoding="utf-8")
saving_source_original = saving_source
block_entity_anims_source = block_entity_anims.read_text(encoding="utf-8")
block_entity_anims_source_original = block_entity_anims_source
render_tick_source = render_tick.read_text(encoding="utf-8")
render_tick_source_original = render_tick_source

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

resident_block_entity_trait = """    /// Revision of all resident block-entity metadata, independent of fade visibility.
    fn block_entity_revision(&self) -> u64;

    /// Visit every resident block entity, including entries whose section is still fading in.
    fn visit_block_entities(&self, visitor: &mut dyn FnMut(&[i32; 3], u32));

"""
resident_block_entity_trait_anchor = """    fn visible_block_entities(
        &self,
        fade_seconds: f32,
    ) -> Box<dyn Iterator<Item = &([i32; 3], u32)> + '_>;

"""
if "fn block_entity_revision(&self) -> u64;" not in source:
    source = once(
        source,
        resident_block_entity_trait_anchor,
        resident_block_entity_trait_anchor + resident_block_entity_trait,
        "object-safe resident block-entity capabilities",
    )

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

    fn matches_sprite_layout(&self, layers: u32) -> bool {
        Renderer::matches_sprite_layout(self, layers)
    }

    fn set_world_assets(
        &mut self,
        pack: &PackResources,
        prepared: Option<horizon_client_render::gfx::PreparedTextures>,
    ) -> std::result::Result<(), horizon_render_api::RenderBackendError> {
        let assets = &pack.render;
        Renderer::set_world_assets(
            self,
            &assets.pixels,
            assets.sprite_size,
            assets.sprite_minimum_size,
            assets.texture_layers,
            &assets.sprite_mips,
            &assets.animations,
            (&pack.forcefield.2, pack.forcefield.0),
            prepared,
        )
        .map_err(|error| horizon_render_api::RenderBackendError::new(
            format!("WGPU world asset setup failed: {error}"),
        ))?;
        Ok(())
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
loading_adapter = """impl GameRendererBackend for Renderer {
    fn configure_hud(&mut self, atlas: &HudAtlas) {
        self.hud.sprite_animations = atlas
            .sprite_animations
            .iter()
            .map(|(rect, animation)| (*rect, animation.clone(), (usize::MAX, 0, 0)))
            .collect();
        self.hud.set_text_shader(&self.device, atlas.text_shader.as_deref());
    }

    fn visible_block_entities(
        &self,
        fade_seconds: f32,
    ) -> Box<dyn Iterator<Item = &([i32; 3], u32)> + '_> {
        Box::new(Renderer::visible_block_entities(self, fade_seconds))
    }
}"""
if impl_anchor in source:
    source = once(source, impl_anchor, impl_replacement, "WGPU GameRendererBackend adapter")
elif loading_adapter in source:
    source = once(source, loading_adapter, impl_replacement, "WGPU GameRendererBackend loading adapter")
elif "for (pos, state) in Renderer::block_entities(self)" in source:
    # The full adapter already includes the allocation-free resident visitor.
    pass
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

# Add unfiltered resident metadata operations to the WGPU adapter. The visible
# iterator remains separate because it applies vanilla's fade-in threshold.
renderer_impl_start = source.find("impl GameRendererBackend for Renderer {")
renderer_impl_end = source.find("\n}", renderer_impl_start)
if renderer_impl_start < 0 or renderer_impl_end < 0:
    raise SystemExit("Could not isolate WGPU GameRendererBackend adapter for resident block entities")
renderer_impl = source[renderer_impl_start:renderer_impl_end]
resident_block_entity_impl = """    fn block_entity_revision(&self) -> u64 {
        Renderer::block_entity_revision(self)
    }

    fn visit_block_entities(&self, visitor: &mut dyn FnMut(&[i32; 3], u32)) {
        for (pos, state) in Renderer::block_entities(self) {
            visitor(pos, *state);
        }
    }
"""
if "fn block_entity_revision(&self) -> u64" not in renderer_impl:
    visible_adapter_anchor = """    fn visible_block_entities(
        &self,
        fade_seconds: f32,
    ) -> Box<dyn Iterator<Item = &([i32; 3], u32)> + '_> {
        Box::new(Renderer::visible_block_entities(self, fade_seconds))
    }
"""
    renderer_impl = once(
        renderer_impl,
        visible_adapter_anchor,
        visible_adapter_anchor + "\n" + resident_block_entity_impl,
        "WGPU resident block-entity adapter",
    )
    source = source[:renderer_impl_start] + renderer_impl + source[renderer_impl_end:]

# The options module is part of Game's backend-contract consumer surface too.
# Keep framebuffer queries and HDR calibration behind the neutral API.
def migrate_options(
    text: str,
    old: str,
    new: str,
    label: str,
    expected: int = 1,
    legacy_new: str | None = None,
    legacy_final: bool = False,
) -> str:
    old_count = text.count(old)
    new_count = text.count(new)
    legacy_count = text.count(legacy_new) if legacy_new else 0
    if old_count == expected and new_count == 0 and legacy_count == 0:
        return text.replace(old, new)
    if old_count == 0 and new_count == expected and legacy_count == 0:
        return text
    if old_count == 0 and new_count == 0 and legacy_count == expected and legacy_new:
        return text if legacy_final else text.replace(legacy_new, new)
    raise SystemExit(
        f"{label}: expected {expected} pristine or migrated anchors, "
        f"found old={old_count}, new={new_count}, legacy_new={legacy_count}"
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
settings_legacy_new = """        let hdr_marker = Self::options_path()
            .with_file_name(horizon_client::graphics::HDR_MARKER);
        if let Some(renderer) = self.renderer.as_mut() {
            renderer.apply_ui_settings(s, &hdr_marker);
        }"""
settings_new = """        let hdr_marker = Self::options_path()
            .with_file_name(horizon_client::graphics::HDR_MARKER);
        if let Some(renderer) = self.renderer.as_mut() {
            super::GameRendererBackend::apply_ui_settings(renderer, s, &hdr_marker);
        }"""
options_source = migrate_options(
    options_source, settings_old, settings_new,
    "Game::apply_ui_settings renderer delegation",
    legacy_new=settings_legacy_new,
)

gui_size_old = """        let size = self
            .renderer
            .as_ref()
            .map_or([1280, 720], |r| [r.config.width, r.config.height]);"""
gui_size_new = """        let size = self
            .renderer
            .as_ref()
            .map_or([1280, 720], |renderer| renderer.screen_size());"""
gui_size_legacy_new = """        let size = self
            .renderer
            .as_ref()
            .map_or([1280, 720], |renderer| super::GameRendererBackend::screen_size(renderer));"""
options_source = migrate_options(
    options_source, gui_size_old, gui_size_new,
    "Game options GUI framebuffer query",
    legacy_new=gui_size_legacy_new,
    legacy_final=True,
)

framebuffer_old = """        let framebuffer = self.renderer.as_ref().map_or([1280, 720], |r| {
            [r.config.width as i32, r.config.height as i32]
        });"""
framebuffer_new = """        let framebuffer = self.renderer.as_ref().map_or([1280, 720], |renderer| {
            let [width, height] = renderer.screen_size();
            [width as i32, height as i32]
        });"""
framebuffer_legacy_new = """        let framebuffer = self.renderer.as_ref().map_or([1280, 720], |renderer| {
            let [width, height] = super::GameRendererBackend::screen_size(renderer);
            [width as i32, height as i32]
        });"""
options_source = migrate_options(
    options_source, framebuffer_old, framebuffer_new,
    "Game options input framebuffer queries", expected=4,
    legacy_new=framebuffer_legacy_new,
    legacy_final=True,
)

calibration_old = """            r.set_hdr_calibration(picture.map(|(step, nits, band)| {
                horizon_client::gfx::HdrCalibration {
                    step: step.number(),
                    nits,
                    band,
                }
            }));"""
calibration_legacy_new = """            r.set_hdr_calibration(
                picture.map(|(step, nits, band)| (step.number(), nits, band)),
            );"""
calibration_new = """            super::GameRendererBackend::set_hdr_calibration(
                r,
                picture.map(|(step, nits, band)| (step.number(), nits, band)),
            );"""
options_source = migrate_options(
    options_source, calibration_old, calibration_new,
    "Game options backend-neutral HDR calibration",
    legacy_new=calibration_legacy_new,
)

for marker in (
    "r.config.width", "r.config.height", "r.gamma", "r.fullbright",
    "r.improved_transparency", "r.set_present_mode(", "r.animated_textures",
    "r.screenshot_quality", "r.set_mipmap_levels(", "r.set_texture_filtering(",
    "r.set_world_post(", "r.set_hdr(",
):
    if marker in options_source:
        raise SystemExit("Game options still accesses a concrete WGPU renderer member: " + marker)
if "super::GameRendererBackend::apply_ui_settings(renderer, s, &hdr_marker);" not in options_source:
    raise SystemExit("Game::apply_ui_settings is not dispatched through GameRendererBackend")
framebuffer_query_count = (
    options_source.count("renderer.screen_size()")
    + options_source.count("super::GameRendererBackend::screen_size(renderer)")
)
if "super::GameRendererBackend::set_hdr_calibration(" not in options_source or "horizon_client::gfx::HdrCalibration" in options_source or framebuffer_query_count != 5:
    raise SystemExit("Game options HDR calibration or framebuffer queries are not backend-dispatched")

old_clear = "            r.clear_sections(self.world.layout());"
new_clear = """            GameRendererBackend::clear_sections(r, self.world.layout())
                .map_err(|error| Box::new(error) as Box<dyn std::error::Error>)?;"""
if old_clear in source:
    count = source.count(old_clear)
    if count != 3:
        raise SystemExit(f"Expected three world/dimension section-clear call sites, found {count}")
    source = source.replace(old_clear, new_clear)
if source.count("GameRendererBackend::clear_sections(r, self.world.layout())") != 3:
    raise SystemExit("World/dimension section clears are neither pristine nor fully backend-dispatched")

# Keep Game's WGPU renderer concrete while legacy Game services still consume
# WGPU-owned state (device, compositor, shader packs, screenshot buffers, etc.).
# The object-safe GameRendererBackend contract and its WGPU adapter are ready,
# but replacing this field before those consumers are migrated creates an
# uncompilable partial abstraction. Loading keeps its separate concrete owner.
game_start = source.find("struct Game<'a> {")
game_end = source.find("\n}", game_start)
if game_start < 0 or game_end < 0:
    raise SystemExit("Could not isolate Game renderer owner")
owner = source[game_start:game_end]
concrete = "    renderer: Option<Renderer>,"
boxed = "    renderer: Option<Box<dyn GameRendererBackend>>,"
if owner.count(concrete) + owner.count(boxed) != 1:
    raise SystemExit("Game must own exactly one concrete or object-safe renderer field")
source = source[:game_start] + owner + source[game_end:]

loading_start = source.find("struct Loading {")
loading_end = source.find("\n}", loading_start)
if loading_start < 0 or loading_end < 0 or concrete not in source[loading_start:loading_end]:
    raise SystemExit("Loading must retain its isolated concrete WGPU fallback renderer")

renderer_for_start = source.find("fn renderer_for(")
renderer_for_end = source.find("\n    fn apply_settings(", renderer_for_start)
if renderer_for_start < 0 or renderer_for_end < 0:
    raise SystemExit("Could not isolate Game::renderer_for concrete WGPU reuse")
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
object_owner = "renderer: Option<Box<dyn GameRendererBackend>>" in source
if object_owner:
    if (renderer_previous_count, renderer_none_count) == (0, 1):
        pass
    elif (renderer_previous_count, renderer_none_count) == (1, 0):
        renderer_for = once(renderer_for, renderer_previous, renderer_none, "keep trait-object recreation backend-neutral")
    else:
        raise SystemExit("Game::renderer_for must not pass a trait object to concrete build_renderer")
elif (renderer_previous_count, renderer_none_count) == (0, 1):
    renderer_for = once(renderer_for, renderer_none, renderer_previous, "restore concrete WGPU renderer reuse")
elif (renderer_previous_count, renderer_none_count) != (1, 0):
    raise SystemExit(
        "Game::renderer_for must preserve the concrete previous WGPU renderer: "
        f"previous={renderer_previous_count}, none={renderer_none_count}"
    )
source = source[:renderer_for_start] + renderer_for + source[renderer_for_end:]

finish_start = source.find("fn finish(&mut self, loaded: Loaded)")
finish_end = source.find("\n/// The application:", finish_start)
if finish_start < 0 or finish_end < 0:
    raise SystemExit("Could not isolate Loading::finish concrete WGPU renderer reuse")
finish_scope = source[finish_start:finish_end]
previous_renderer_pattern = re.compile(
    r"(?m)^\s*&gui,\s*\n\s*self\.renderer\.as_ref\(\),\s*\n"
    r"\s*loaded\.renderer_cpu,\s*\n\s*rendering_api\(&self\.settings\),"
)
previous_none_pattern = re.compile(
    r"(?m)^(\s*&gui,\s*\n\s*)None(,\s*\n\s*loaded\.renderer_cpu,\s*\n"
    r"\s*rendering_api\(&self\.settings\),)"
)
previous_renderer_count = len(list(previous_renderer_pattern.finditer(finish_scope)))
previous_none_count = len(list(previous_none_pattern.finditer(finish_scope)))
if (previous_renderer_count, previous_none_count) == (1, 0):
    pass
elif (previous_renderer_count, previous_none_count) == (0, 1):
    finish_scope, replaced = previous_none_pattern.subn(r"\1self.renderer.as_ref()\2", finish_scope, count=1)
    if replaced != 1:
        raise SystemExit("Could not restore concrete WGPU renderer reuse in Loading::finish")
else:
    raise SystemExit(
        "Loading::finish renderer recreation is neither pristine nor the known temporary no-reuse form: "
        f"previous_renderer={previous_renderer_count}, previous_none={previous_none_count}"
    )
source = source[:finish_start] + finish_scope + source[finish_end:]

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
if (plain_statements, plain_matches, boxed_statements, boxed_matches) == (1, 0, 0, 0):
    pass
elif (plain_statements, plain_matches, boxed_statements, boxed_matches) == (0, 0, 1, 0):
    scope = once(scope, boxed_statement, old_statement, "restore concrete Game renderer construction")
elif (plain_statements, plain_matches, boxed_statements, boxed_matches) == (0, 1, 0, 0):
    pass
elif (plain_statements, plain_matches, boxed_statements, boxed_matches) == (0, 0, 0, 1):
    scope = once(scope, boxed_match, old_match, "restore concrete Game renderer match construction")
else:
    raise SystemExit(
        "Pinned Horizon Game renderer construction inventory changed; expected one concrete Game owner: "
        f"plain_statements={plain_statements}, plain_match_arms={plain_matches}, "
        f"boxed_statements={boxed_statements}, boxed_match_arms={boxed_matches}"
    )
source = source[:game_impl] + scope + source[next_impl:]
if scope.count(old_statement) + scope.count(old_match) != 1:
    raise SystemExit("The pinned Game ApplicationHandler must retain exactly one concrete WGPU owner assignment")

loading_impl_start = source.find("impl Loading {")
loading_impl_end = source.find("\nimpl ApplicationHandler for App", loading_impl_start)
if loading_impl_start < 0 or loading_impl_end < 0:
    raise SystemExit("Could not isolate Loading's concrete renderer construction")
loading_impl = source[loading_impl_start:loading_impl_end]
if loading_impl.count(old_statement) != 1 or boxed_statement in loading_impl:
    raise SystemExit("Loading must retain exactly one concrete WGPU renderer construction")

handoff = "game.renderer = Some(renderer);"
boxed_handoff = "game.renderer = Some(Box::new(renderer));"
if boxed_handoff in source:
    source = once(source, boxed_handoff, handoff, "restore concrete WGPU Loading-to-Game fallback handoff")
elif source.count(handoff) != 1:
    raise SystemExit("Loading-to-Game WGPU fallback handoff is neither pristine nor the known boxed form")

matches_layout_old = ".filter(|r| r.matches_sprite_layout(loaded.pack.render.texture_layers))"
matches_layout_new = ".filter(|r| GameRendererBackend::matches_sprite_layout(r, loaded.pack.render.texture_layers))"
if "GameRendererBackend::matches_sprite_layout(\n                        renderer,\n                        loaded.pack.render.texture_layers," in source:
    pass
else:
    source = migrate_options(
        source, matches_layout_old, matches_layout_new,
        "Loading::finish backend sprite-layout capability",
    )

world_assets_old = """            let assets = &loaded.pack.render;
            renderer.set_world_assets(
                &assets.pixels,
                assets.sprite_size,
                assets.sprite_minimum_size,
                assets.texture_layers,
                &assets.sprite_mips,
                &assets.animations,
                (&loaded.pack.forcefield.2, loaded.pack.forcefield.0),
                loaded.renderer_cpu,
            )?;"""
world_assets_new = "            GameRendererBackend::set_world_assets(&mut renderer, &loaded.pack, loaded.renderer_cpu)?;"
if "GameRendererBackend::set_world_assets(\n                        &mut renderer,\n                        &loaded.pack,\n                        loaded.renderer_cpu," in source:
    pass
else:
    source = migrate_options(
        source, world_assets_old, world_assets_new,
        "Loading::finish backend world-assets capability",
    )

source = migrate_options(
    source,
    "renderer.invalidate_menu_blur();",
    "GameRendererBackend::invalidate_menu_blur(renderer);",
    "Game menu-blur invalidation backend dispatch",
)
source = migrate_options(
    source,
    "renderer.has_cached_menu_blur(r)",
    "GameRendererBackend::has_cached_menu_blur(renderer, r)",
    "Game menu-blur cache backend dispatch",
)
source = migrate_options(
    source,
    "renderer.set_pass_timing(self.debug);",
    "GameRendererBackend::set_pass_timing(renderer, self.debug);",
    "Game pass-timing backend dispatch",
)

# HUD atlas upload and text-shader installation are renderer capabilities, not
# Game's permission to reach into Renderer::hud or Renderer::device. The native
# GLES2 adapter consumes the borrowed atlas with each frame and intentionally
# implements configure_hud as a no-op. Migrate the actual pinned atlas setup,
# rather than relying on the obsolete configure_hud call sites from an earlier
# Horizon snapshot.
build_hud_old = """    renderer.hud.sprite_animations = atlas
        .sprite_animations
        .iter()
        .map(|(rect, animation)| (*rect, animation.clone(), (usize::MAX, 0, 0)))
        .collect();
    renderer
        .hud
        .set_text_shader(&renderer.device, atlas.text_shader.as_deref());"""
build_hud_new = "\n    GameRendererBackend::configure_hud(&mut renderer, atlas);"
build_hud_legacy_new = "\n    renderer.configure_hud(atlas);\n"
loading_hud_old = """    if let Some(atlas) = atlas {
        renderer.hud.sprite_animations = atlas
            .sprite_animations
            .iter()
            .map(|(rect, animation)| (*rect, animation.clone(), (usize::MAX, 0, 0)))
            .collect();
    }"""
loading_hud_new = "    if let Some(atlas) = atlas {\n        GameRendererBackend::configure_hud(&mut renderer, atlas);\n    }"
loading_hud_legacy_new = "    if let Some(atlas) = atlas {\n        renderer.configure_hud(atlas);\n    }"
finish_hud_old = """            renderer.hud.sprite_animations = gui
                .atlas
                .sprite_animations
                .iter()
                .map(|(rect, animation)| (*rect, animation.clone(), (usize::MAX, 0, 0)))
                .collect();
            renderer
                .hud
                .set_text_shader(&renderer.device, gui.atlas.text_shader.as_deref());"""
finish_hud_new = "            GameRendererBackend::configure_hud(&mut renderer, &gui.atlas);"
finish_hud_legacy_new = "\n            renderer.configure_hud(&gui.atlas);\n"
for old, new, label, expected, legacy_new in (
    (build_hud_old, build_hud_new, "build_renderer HUD backend configuration", 1, build_hud_legacy_new),
    (loading_hud_old, loading_hud_new, "loading_renderer HUD backend configuration", 1, loading_hud_legacy_new),
    (finish_hud_old, finish_hud_new, "Loading::finish HUD backend configuration",
     3 if "renderer: Option<Box<dyn GameRendererBackend>>" in source else 2, finish_hud_legacy_new),
):
    source = migrate_options(source, old, new, label, expected=expected, legacy_new=legacy_new)

# Game's loading overlays need only physical framebuffer dimensions. Do not
# expose the concrete WGPU SurfaceConfiguration through the Game owner.
source = migrate_options(
    source,
    "HudBatch::new([renderer.metrics().width, renderer.metrics().height])",
    "HudBatch::new(GameRendererBackend::screen_size(renderer))",
    "Game loading-overlay framebuffer dimensions",
    expected=4,
)
source = migrate_options(
    source,
    ".map(|renderer| renderer.screen_size())",
    ".map(|renderer| GameRendererBackend::screen_size(renderer))",
    "Game loading-window framebuffer dimensions",
)

# Far-terrain policy is already a backend-neutral RenderBackend capability;
# WGPU applies its adapter limit and GLES2 returns its explicit native limit.
source = migrate_options(
    source,
    "renderer.lod_distance_capped(distance)",
    "horizon_render_api::RenderBackend::lod_distance_capped(renderer, distance)",
    "Game far-terrain distance capability",
    legacy_new="horizon_client::graphics::lod_distance_capped(distance, &renderer.info)",
)
source = migrate_options(
    source,
    "renderer.lod_distance_capped(far_distance)",
    "horizon_render_api::RenderBackend::lod_distance_capped(renderer, far_distance)",
    "Game streaming far-terrain distance capability",
    legacy_new="horizon_client::graphics::lod_distance_capped(far_distance, &renderer.info)",
)

# Cave-occlusion work is already represented by the generation-aware native
# terrain contract. Surface loss is a recoverable backend result, not a reason
# to reach into WGPU's private occlusion worker or abort the Game tick.
source = migrate_options(
    source,
    """horizon_client::spans::time("occlusion", || {
                renderer.update_occlusion([camera.x, camera.y, camera.z], (self.streaming.radius * 16) as f32)
            })?;""",
    """horizon_client::spans::time("occlusion", || {
                if let Err(error) = GameRendererBackend::update_occlusion(
                    renderer,
                    camera.to_array(),
                    (self.streaming.radius * 16) as f32,
                ) {
                    log::warn!("Horizon: cave occlusion update deferred: {error}");
                }
            });""",
    "Game cave-occlusion backend dispatch",
    legacy_new="""horizon_client::spans::time("occlusion", || {
                renderer.start_occlusion(camera, (self.streaming.radius * 16) as f32)
            });""",
)

remote_join_leave_old = """        if let Some(r) = self.renderer.as_mut() {
            r.clear_sections(self.world.layout());
        }"""
remote_join_leave_new = """        if let Some(r) = self.renderer.as_mut() {
            super::GameRendererBackend::clear_sections(r, self.world.layout())?;
            self.pending_column_evictions.clear();
        }"""
remote_source = migrate_options(
    remote_source, remote_join_leave_old, remote_join_leave_new,
    "remote join/disconnect section-clear backend dispatch", expected=2,
)

remote_dimension_start = remote_source.find("    fn enter_remote_dimension(")
remote_dimension_end = remote_source.find("\n    /// `ClientChunkCache.Storage.inRange`", remote_dimension_start)
if remote_dimension_start < 0 or remote_dimension_end < 0:
    raise SystemExit("Could not isolate remote dimension transition for backend section-clear dispatch")
remote_dimension = remote_source[remote_dimension_start:remote_dimension_end]
remote_dimension = migrate_options(
    remote_dimension,
    "        reason: horizon_client::level_loading::Reason,\n    ) {",
    "        reason: horizon_client::level_loading::Reason,\n    ) -> Result<()> {",
    "remote dimension transition error propagation",
)
remote_dimension = migrate_options(
    remote_dimension,
    "        let Some(r) = self.remote.as_mut() else {\n            return;\n        };",
    "        let Some(r) = self.remote.as_mut() else {\n            return Ok(());\n        };",
    "remote dimension missing-session success return",
)
remote_dimension = migrate_options(
    remote_dimension,
    "            if let Some(renderer) = self.renderer.as_mut() {\n                renderer.clear_sections(self.world.layout());\n            }",
    "            if let Some(renderer) = self.renderer.as_mut() {\n                super::GameRendererBackend::clear_sections(renderer, self.world.layout())?;\n                self.pending_column_evictions.clear();\n            }",
    "remote dimension section-clear backend dispatch",
)
remote_dimension = migrate_options(
    remote_dimension,
    "        self.apply_settings();\n    }",
    "        self.apply_settings();\n        Ok(())\n    }",
    "remote dimension fallible completion",
)
remote_source = remote_source[:remote_dimension_start] + remote_dimension + remote_source[remote_dimension_end:]

remote_source = migrate_options(
    remote_source,
    """                self.enter_remote_dimension(
                    &p.spawn,
                    false,
                    horizon_client::level_loading::Reason::Other,
                );""",
    """                self.enter_remote_dimension(
                    &p.spawn,
                    false,
                    horizon_client::level_loading::Reason::Other,
                )?;""",
    "remote login dimension transition error propagation",
)
remote_source = migrate_options(
    remote_source,
    "                self.enter_remote_dimension(&p.spawn, true, reason);",
    "                self.enter_remote_dimension(&p.spawn, true, reason)?;",
    "remote respawn dimension transition error propagation",
)

for marker in (
    concrete,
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
    "fn matches_sprite_layout(&self, layers: u32) -> bool",
    "fn set_world_assets(\n        &mut self,\n        pack: &PackResources,",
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
    "GameRendererBackend::clear_sections(r, self.world.layout())",
    "self.renderer = Some(r);",
    handoff,
    "renderer: Option<Renderer>,",
):
    if marker not in source:
        raise SystemExit("Game renderer object postcondition missing: " + marker)

if source.count("GameRendererBackend::clear_sections(r, self.world.layout())") != 3:
    raise SystemExit("Expected all three world/dimension clears to use GameRendererBackend")
if "r.clear_sections(self.world.layout())" in source:
    raise SystemExit("A concrete WGPU section-clear call remains in Game")
if source.count("map_err(|error| Box::new(error) as Box<dyn std::error::Error>)?;") != 3:
    raise SystemExit("World/dimension section-clear failures must propagate; stale previous-dimension meshes must never be rendered")
if "renderer.hud" in source or "renderer.device" in source:
    raise SystemExit("Game still reaches into WGPU HUD/device state instead of GameRendererBackend::configure_hud")
expected_hud_configs = 5 if "renderer: Option<Box<dyn GameRendererBackend>>" in source else 4
if source.count("GameRendererBackend::configure_hud(&mut renderer,") != expected_hud_configs:
    raise SystemExit("All build/loading/world-handoff HUD configurations must use GameRendererBackend")
if (source.count("GameRendererBackend::matches_sprite_layout(r, loaded.pack.render.texture_layers)")
        + source.count("GameRendererBackend::matches_sprite_layout(\n                        renderer,\n                        loaded.pack.render.texture_layers,")) != 1:
    raise SystemExit("Loading::finish must query sprite-layout compatibility through GameRendererBackend")
if (source.count("GameRendererBackend::set_world_assets(&mut renderer, &loaded.pack, loaded.renderer_cpu)?;")
        + source.count("GameRendererBackend::set_world_assets(\n                        &mut renderer,\n                        &loaded.pack,\n                        loaded.renderer_cpu,")) != 1:
    raise SystemExit("Loading::finish must install CPU world assets through GameRendererBackend")
if "renderer.set_world_assets(" in source or "r.matches_sprite_layout(" in source:
    raise SystemExit("Game retains a direct WGPU world-assets or sprite-layout method call")
if source.count("GameRendererBackend::invalidate_menu_blur(renderer);") != 1:
    raise SystemExit("Game menu-blur invalidation must use the backend contract")
if source.count("GameRendererBackend::has_cached_menu_blur(renderer, r)") != 1:
    raise SystemExit("Game menu-blur cache queries must use the backend contract")
if source.count("GameRendererBackend::set_pass_timing(renderer, self.debug);") != 1:
    raise SystemExit("Game pass-timing configuration must use the backend contract")
if ("renderer.invalidate_menu_blur()" in source
        or "renderer.has_cached_menu_blur(" in source
        or "renderer.set_pass_timing(" in source):
    raise SystemExit("Game retains a direct WGPU menu-blur or pass-timing method call")
if source.count("HudBatch::new(GameRendererBackend::screen_size(renderer))") != 4:
    raise SystemExit("All four Game loading overlays must query backend framebuffer dimensions")
if source.count("horizon_render_api::RenderBackend::lod_distance_capped(renderer,") != 2:
    raise SystemExit("Both Game far-terrain distance queries must use the inherited RenderBackend contract")
if source.count("GameRendererBackend::update_occlusion(") != 1:
    raise SystemExit("Game cave occlusion must use the generation-aware backend operation")
if ("r.last_wait" in source or "r.last_encode" in source or "r.gpu_times" in source
        or source.count("horizon_render_api::RenderBackend::take_gpu_times(r)") != 1
        or "renderer.set_screenshot_request(" in source
        or "horizon_render_api::RenderBackend::request_screenshot(" not in source):
    raise SystemExit("Game frame timing, GPU samples and screenshot requests must use RenderBackend capabilities")
if ("renderer.config.width" in source or "renderer.config.height" in source
        or "renderer.metrics().width" in source or "renderer.metrics().height" in source
        or "renderer.info" in source or "renderer.lod_distance_capped(" in source
        or "renderer.start_occlusion(" in source or "renderer.update_occlusion(" in source):
    raise SystemExit("Game retains direct WGPU framebuffer, adapter-info or occlusion access")
if remote_source.count("super::GameRendererBackend::clear_sections(") != 3:
    raise SystemExit("Remote join/disconnect/dimension clears must use GameRendererBackend")
if "r.clear_sections(self.world.layout())" in remote_source or "renderer.clear_sections(self.world.layout())" in remote_source:
    raise SystemExit("Remote Game handlers retain a direct WGPU section-clear call")
if "fn enter_remote_dimension(\n        &mut self,\n        spawn: &play::SpawnInfo,\n        keep_world: bool,\n        reason: horizon_client::level_loading::Reason,\n    ) -> Result<()>" not in remote_source:
    raise SystemExit("Remote dimension transitions must propagate backend section-clear failures")
if "self.enter_remote_dimension(&p.spawn, true, reason)?;" not in remote_source:
    raise SystemExit("Remote respawn must propagate dimension transition failures")
if "horizon_client::level_loading::Reason::Other,\n                )?;" not in remote_source:
    raise SystemExit("Remote login must propagate dimension transition failures")
if remote_source.count("self.pending_column_evictions.clear();") != 3:
    raise SystemExit("Remote join/disconnect/dimension transitions must clear deferred evictions only after successful section clears")

# Child Game modules must consume the same backend capabilities as game.rs;
# screenshots are explicitly rejected by native backends until their capture
# path exists, rather than writing into a WGPU-only request slot.
chat_source = migrate_options(
    chat_source,
    """        renderer.screenshot = Some(horizon_client::gfx::ScreenshotRequest {
            path: path.clone(),
            size: None,
            scaled: true,
        });""",
    """        if !horizon_render_api::RenderBackend::request_screenshot(renderer, path.clone(), None, true) {
            return;
        }""",
    "chat screenshot backend request",
)
control_source = migrate_options(
    control_source,
    """                renderer.screenshot = Some(horizon_client::gfx::ScreenshotRequest {
                    path: path.trim().into(),
                    size: None,
                    scaled: false,
                });""",
    """                if !horizon_render_api::RenderBackend::request_screenshot(
                    renderer,
                    path.trim().into(),
                    None,
                    false,
                ) {
                    return Err("renderer does not support screenshots".into());
                }""",
    "control socket screenshot backend request",
)
native_hooks_source = migrate_options(
    native_hooks_source,
    "HudBatch::new([renderer.config.width, renderer.config.height])",
    "HudBatch::new(super::GameRendererBackend::screen_size(renderer))",
    "native screen-hook framebuffer dimensions",
)
saving_source = migrate_options(
    saving_source,
    "HudBatch::new([renderer.config.width, renderer.config.height])",
    "HudBatch::new(super::GameRendererBackend::screen_size(renderer))",
    "saving screen framebuffer dimensions",
    legacy_new="""        let screen_size = super::GameRendererBackend::screen_size(renderer);
        let mut hud = HudBatch::new(screen_size);""",
    legacy_final=True,
)

if "renderer.screenshot = Some(" in chat_source or "renderer.screenshot = Some(" in control_source:
    raise SystemExit("Game child modules still write the concrete WGPU screenshot slot")
if "horizon_render_api::RenderBackend::request_screenshot(renderer, path.clone(), None, true)" not in chat_source:
    raise SystemExit("Chat screenshot must use the backend request capability")
if "horizon_render_api::RenderBackend::request_screenshot(" not in control_source:
    raise SystemExit("Control socket screenshot must use the backend request capability")
if "renderer.config.width" in native_hooks_source or "renderer.config.height" in native_hooks_source:
    raise SystemExit("Native screen hooks still read WGPU surface dimensions")
if "renderer.config.width" in saving_source or "renderer.config.height" in saving_source:
    raise SystemExit("Saving HUD still reads WGPU surface dimensions")
if "GameRendererBackend::screen_size(renderer)" not in native_hooks_source or "GameRendererBackend::screen_size(renderer)" not in saving_source:
    raise SystemExit("Game child modules must query framebuffer dimensions through the backend")

block_entity_anims_source = migrate_options(
    block_entity_anims_source,
    "        // Read again only when the drawn block entities changed.",
    "        // Read again only when the resident block-entity metadata changed.",
    "animated block-entity residency comment",
)
block_entity_anims_source = migrate_options(
    block_entity_anims_source,
    "let revision = r.block_entity_revision();",
    "let revision = super::GameRendererBackend::block_entity_revision(r);",
    "animated block-entity revision dispatch",
)
block_entity_anims_source = migrate_options(
    block_entity_anims_source,
    """            let mut present: Vec<([i32; 3], Ticker)> = r
                .block_entities()
                .filter_map(|(p, s)| Some((*p, self.be_anims.ticker(*s)?)))
                .collect();""",
    """            let mut present: Vec<([i32; 3], Ticker)> = Vec::new();
            super::GameRendererBackend::visit_block_entities(r, &mut |p, s| {
                if let Some(ticker) = self.be_anims.ticker(s) {
                    present.push((*p, ticker));
                }
            });""",
    "animated block-entity resident iterator dispatch",
)
render_tick_source = migrate_options(
    render_tick_source,
    """            campfire_particles(
                self.res.animate(),
                &mut self.particles,
                &ctx,
                r.block_entities(),
                &|pos| match self.world.block_entities.get(&(pos[0], pos[1], pos[2])) {
                    Some(BlockEntity::Campfire(c)) => c.items.each_ref().map(Option::is_some),
                    _ => [false; 4],
                },
            );""",
    """            let tables = self.res.animate();
            let particles = &mut self.particles;
            super::GameRendererBackend::visit_block_entities(r, &mut |pos, state| {
                let block_entity = (*pos, state);
                campfire_particles(
                    tables,
                    particles,
                    &ctx,
                    std::iter::once(&block_entity),
                    &|pos| match world.block_entities.get(&(pos[0], pos[1], pos[2])) {
                        Some(BlockEntity::Campfire(c)) => c.items.each_ref().map(Option::is_some),
                        _ => [false; 4],
                    },
                );
            });""",
    "campfire block-entity resident iterator dispatch",
)

if ("r.block_entity_revision()" in block_entity_anims_source
        or "r.block_entities()" in block_entity_anims_source
        or "r.block_entities()" in render_tick_source):
    raise SystemExit("Game block-entity consumers retain direct concrete Renderer access")
if ("let Some(r) = &self.renderer else {" not in block_entity_anims_source
        or "self.tick_gateway_servers();" not in block_entity_anims_source
        or "present.sort_unstable_by_key(|(p, _)| *p);" not in block_entity_anims_source
        or "self.be_anims.retain_present(&present);" not in block_entity_anims_source
        or "self.be_anims.present_revision = Some(revision);" not in block_entity_anims_source
        or "if let Some(r) = &self.renderer {" not in render_tick_source
        or "std::iter::once(&block_entity)" not in render_tick_source):
    raise SystemExit("Block-entity backend migration changed a renderer=None fallback")
if ("fn block_entity_revision(&self) -> u64;" not in source
        or "fn visit_block_entities(&self, visitor: &mut dyn FnMut(&[i32; 3], u32));" not in source
        or "Renderer::block_entity_revision(self)" not in source
        or "for (pos, state) in Renderer::block_entities(self)" not in source):
    raise SystemExit("GameRendererBackend is missing the complete resident block-entity contract")

if source != source_original:
    game.write_text(source, encoding="utf-8")
if options_source != options_original:
    options.write_text(options_source, encoding="utf-8")
if remote_source != remote_source_original:
    remote.write_text(remote_source, encoding="utf-8")
if chat_source != chat_source_original:
    chat.write_text(chat_source, encoding="utf-8")
if control_source != control_source_original:
    control.write_text(control_source, encoding="utf-8")
if native_hooks_source != native_hooks_source_original:
    native_hooks.write_text(native_hooks_source, encoding="utf-8")
if saving_source != saving_source_original:
    saving.write_text(saving_source, encoding="utf-8")
if block_entity_anims_source != block_entity_anims_source_original:
    block_entity_anims.write_text(block_entity_anims_source, encoding="utf-8")
if render_tick_source != render_tick_source_original:
    render_tick.write_text(render_tick_source, encoding="utf-8")
print("Game retains its concrete WGPU owner until legacy services are migrated; frame/settings/terrain operations use the backend contract and Loading remains fail-closed.")
