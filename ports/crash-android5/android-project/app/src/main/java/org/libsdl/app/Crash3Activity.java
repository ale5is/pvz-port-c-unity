package org.libsdl.app;

/** SDL3 native activity for the ARMv7 Crash 3 runtime. */
public final class Crash3Activity extends SDLActivity {
    @Override
    protected String[] getArguments() {
        // game.toml, BIOS and disc are staged in SDL_GetPrefPath("Pavo", "Crash3").
        return new String[0];
    }
}
