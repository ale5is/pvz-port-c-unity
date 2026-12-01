fn atlas_native_minimap(
    game: &crate::game::Game<'_>,
    minimap: &mut Option<crate::game::native_hooks::NativeMinimap>,
) {
    if minimap.is_some() || !game.native_on("atlas") {
        return;
    }

    // Use the actual GUI dimensions so Atlas' percentage size setting behaves
    // identically at every resolution and GUI scale.
    let Some(window) = game.window.as_ref() else {
        return;
    };
    let physical = window.inner_size();
    let gui = horizon_client::hud::HudBatch::new([physical.width, physical.height]);
    let gui_size = [gui.width, gui.height];

    let (enabled, hide_under_screen, hide_under_f3, corner, size, rotate, blocks_per_pixel, round) =
        crate::game::atlas_mod::with(|state| {
            let settings = state.settings();
            let corner = match settings.corner.min(3) {
                0 => horizon_client::extras::Corner::TopLeft,
                1 => horizon_client::extras::Corner::TopRight,
                2 => horizon_client::extras::Corner::BottomLeft,
                _ => horizon_client::extras::Corner::BottomRight,
            };
            (
                settings.minimap,
                settings.hide_under_screen,
                settings.hide_under_f3,
                corner,
                state.mini_side(gui_size),
                state.turning(),
                state.mini_zoom(),
                settings.round,
            )
        });
    if !enabled
        || (hide_under_screen && !game.native_playing())
        || (hide_under_f3 && !game.native_corner_shown(corner))
    {
        return;
    }

    *minimap = Some(crate::game::native_hooks::NativeMinimap {
        corner,
        size,
        blocks_per_pixel,
        rotate,
        round,
    });
}
