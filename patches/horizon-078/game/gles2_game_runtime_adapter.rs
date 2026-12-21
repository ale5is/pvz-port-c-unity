impl Runtime {
    pub(crate) fn is_suspended(&self) -> bool {
        !self.surface_attached
    }

    pub(crate) fn render_game_frame(
        &mut self,
        frame: &horizon_client_render::frame::Frame<'_>,
        hud: &horizon_client_render::hud::HudBatch,
        atlas: &horizon_client_render::hud::HudAtlas,
        gamma: f32,
        fullbright: bool,
        animated_textures: bool,
        framebuffer_size: [u32; 2],
    ) -> Result<bool, String> {
        if framebuffer_size[0] == 0 || framebuffer_size[1] == 0 {
            return Ok(false);
        }

        if self.hud_animation_states.len() != atlas.sprite_animations.len() {
            self.hud_animation_states.resize(
                atlas.sprite_animations.len(),
                (usize::MAX, usize::MAX, u32::MAX),
            );
        }
        let animated_hud_ticks = if animated_textures { frame.ticks } else { 0 };
        let hud_frame = horizon_client_render::gles2_hud::prepare_frame_v1_template(
            atlas,
            animated_hud_ticks,
            &self.hud_animation_states,
            hud.patches.len(),
        )?;
        let fog = native_frame_fog(
            frame.fog,
            frame.underwater,
            frame.environment_fog.map(|(start, end)| [start, end]),
            frame.water_fog,
            frame.sky.fog_color,
            frame.distance,
        );
        let clear = if frame.end_sky && !frame.underwater && !frame.sky_blocked {
            [0.0, 0.0, 0.0, 1.0]
        } else {
            fog.color
        };
        let generation = self.window_generation();
        self.render_terrain_and_hud(
            generation,
            clear,
            frame,
            gamma,
            fullbright,
            animated_textures,
            &hud_frame,
        )?;
        Ok(true)
    }
}
