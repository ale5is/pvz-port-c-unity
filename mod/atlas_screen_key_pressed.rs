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

    // The global native_key hook is the single source of key actions.
    // This screen hook only consumes the matching UI event. In particular,
    // it must not call state.key(): doing so dispatches M/Escape twice and
    // leaves the paused screen and Atlas mode out of sync.
    let owns_input =
        crate::game::atlas_mod::with(|state| state.owns_screen_input());
    if owns_input {
        *canceled = true;
    }
}
