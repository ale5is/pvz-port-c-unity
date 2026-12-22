package org.libsdl.app;

import java.io.File;

/** SDL2 native activity for the ARMv7 Crash 1 runtime. */
public final class Crash1Activity extends SDLActivity {
    @Override
    protected String[] getArguments() {
        File config = new File(new File(getFilesDir(), "Pavo/Crash1"), "game.toml");
        return new String[] {"--config", config.getAbsolutePath()};
    }
}
