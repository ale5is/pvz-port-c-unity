package org.libsdl.app;

/** SDL2 native activity for the ARMv7 Crash 1 runtime. */
public final class Crash1Activity extends SDLActivity {
    @Override
    protected String[] getArguments() {
        // game.toml and the user's disc files are staged in SDL_GetPrefPath().
        return new String[0];
    }
}
