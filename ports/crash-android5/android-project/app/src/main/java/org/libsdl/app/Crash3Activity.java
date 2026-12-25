package org.libsdl.app;

import android.os.Bundle;
import android.util.Log;

import java.io.File;
import java.io.FileOutputStream;
import java.nio.charset.StandardCharsets;

/** SDL3 native activity for the ARMv7 Crash 3 runtime. */
public final class Crash3Activity extends SDLActivity {
    @Override
    protected String[] getArguments() {
        // game.toml, BIOS and disc are staged in SDL_GetPrefPath("Pavo", "Crash3").
        return new String[0];
    }

    @Override
    protected void onCreate(Bundle state) {
        try {
            super.onCreate(state);
        } catch (Exception | LinkageError error) {
            File data = new File(new File(getFilesDir(), "Pavo"), "Crash3");
            File log = new File(data, "Crash3-runtime.log");
            try (FileOutputStream output = new FileOutputStream(log, true)) {
                output.write(("\nCrash 3 Java activity startup failed\n"
                        + Log.getStackTraceString(error)).getBytes(StandardCharsets.UTF_8));
                output.getFD().sync();
            } catch (Exception ignored) { }
            finish();
        }
    }

    @Override
    protected void onDestroy() {
        boolean cleanExit = isFinishing();
        try {
            super.onDestroy();
        } finally {
            if (cleanExit) {
                File marker = new File(
                        new File(new File(getFilesDir(), "Pavo"), "Crash3"),
                        "RUNTIME-IN-PROGRESS.txt");
                if (marker.exists()) marker.delete();
            }
        }
    }
}
