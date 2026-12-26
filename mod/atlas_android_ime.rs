pub(super) fn poll(game: &mut crate::game::Game<'_>) {
    if !game.native_on(crate::game::atlas_mod::ID)
        || game.screen != crate::game::Screen::Paused
    {
        return;
    }

    let focused = crate::game::atlas_mod::with(|state| match &state.mode {
        crate::game::atlas_mod::Mode::Edit(_) => true,
        crate::game::atlas_mod::Mode::List => state.filter_focus,
        crate::game::atlas_mod::Mode::Settings(view) => view.searching,
        _ => false,
    });
    if !focused {
        return;
    }

    let here = crate::game::atlas_bridge::here(game);
    for output in crate::platform::poll() {
        match output {
            horizon_client::osk::Output::Text(text) => {
                crate::game::atlas_mod::with(|state| {
                    for c in text.chars() {
                        state.char_typed(c);
                    }
                });
            }
            horizon_client::osk::Output::Backspace => {
                crate::game::atlas_mod::with(|state| {
                    state.key("key.keyboard.backspace", false, here.as_ref(), [
                        crate::game::atlas_mod::DEFAULT_MAP,
                        crate::game::atlas_mod::DEFAULT_CREATE,
                        crate::game::atlas_mod::DEFAULT_LIST,
                        crate::game::atlas_mod::DEFAULT_SETTINGS,
                    ]);
                });
            }
            horizon_client::osk::Output::Enter => {
                crate::game::atlas_mod::with(|state| {
                    state.key("key.keyboard.enter", false, here.as_ref(), [
                        crate::game::atlas_mod::DEFAULT_MAP,
                        crate::game::atlas_mod::DEFAULT_CREATE,
                        crate::game::atlas_mod::DEFAULT_LIST,
                        crate::game::atlas_mod::DEFAULT_SETTINGS,
                    ]);
                });
            }
            horizon_client::osk::Output::Close => crate::platform::hide(),
            horizon_client::osk::Output::Key(winit::keyboard::KeyCode::Space) => {
                crate::game::atlas_mod::with(|state| state.char_typed(' '));
            }
            horizon_client::osk::Output::Key(code) => {
                let key = match code {
                    winit::keyboard::KeyCode::Backspace => Some("key.keyboard.backspace"),
                    winit::keyboard::KeyCode::Enter | winit::keyboard::KeyCode::NumpadEnter => Some("key.keyboard.enter"),
                    winit::keyboard::KeyCode::Tab => Some("key.keyboard.tab"),
                    winit::keyboard::KeyCode::Escape => Some("key.keyboard.escape"),
                    winit::keyboard::KeyCode::Delete => Some("key.keyboard.delete"),
                    winit::keyboard::KeyCode::ArrowUp => Some("key.keyboard.up"),
                    winit::keyboard::KeyCode::ArrowDown => Some("key.keyboard.down"),
                    winit::keyboard::KeyCode::ArrowLeft => Some("key.keyboard.left"),
                    winit::keyboard::KeyCode::ArrowRight => Some("key.keyboard.right"),
                    _ => None,
                };
                if let Some(key) = key {
                    crate::game::atlas_mod::with(|state| {
                        state.key(key, false, here.as_ref(), [
                            crate::game::atlas_mod::DEFAULT_MAP,
                            crate::game::atlas_mod::DEFAULT_CREATE,
                            crate::game::atlas_mod::DEFAULT_LIST,
                            crate::game::atlas_mod::DEFAULT_SETTINGS,
                        ]);
                    });
                }
            }
        }
    }

    let still_focused = crate::game::atlas_mod::with(|state| match &state.mode {
        crate::game::atlas_mod::Mode::Edit(_) => true,
        crate::game::atlas_mod::Mode::List => state.filter_focus,
        crate::game::atlas_mod::Mode::Settings(view) => view.searching,
        _ => false,
    });
    if !still_focused {
        crate::platform::hide();
    }
}
