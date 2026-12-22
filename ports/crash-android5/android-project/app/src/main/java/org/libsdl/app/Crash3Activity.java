package org.libsdl.app;

/** SDL3 native activity for the ARMv7 Crash 3 runtime. */
public final class Crash3Activity extends SDLActivity {
    @Override
    protected String[] getArguments() {
        // game.toml, BIOS and disc are staged in SDL_GetPrefPath()/getFilesDir().
        return new String[0];
    }
}\n