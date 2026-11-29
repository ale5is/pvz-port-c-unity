fn atlas_screen_key_pressed(
    game: &crate::game::Game<'_>,
    screen: &crate::game::native_hooks::NativeScreenView<'_>,
    key: &str,
    repeat: bool,
    modifiers: u32,
    canceled: &mut bool,
) {
    let _ = (key, repeat, modifiers);
    if !game.native_on("atlas") || screen.id != "paused" {
        return;
    }

    // native_key already applies Atlas' action. This hook only prevents the
    // same Escape/button press from reaching Horizon's pause-menu handler.
    let owns_input =
        crate::game::atlas_mod::with(|state| state.owns_screen_input());
    if owns_input {
        *canceled = true;
    }
}
