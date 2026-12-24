package org.libsdl.app;

import android.os.Bundle;
import android.view.ViewGroup;
import android.widget.RelativeLayout;

import java.io.File;

/** SDL2 native activity for the ARMv7 Crash 1 runtime. */
public final class Crash1Activity extends SDLActivity {
    @Override
    protected String[] getArguments() {
        File config = new File(new File(getFilesDir(), "Pavo/Crash1"), "game.toml");
        return new String[] {"--config", config.getAbsolutePath()};
    }

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        // SDLActivity creates mLayout with the SDL surface as its first child.
        // Add the virtual pad last so it is drawn above the game surface.
        if (mLayout != null) {
            Crash1TouchControlsView controls = new Crash1TouchControlsView(this);
            RelativeLayout.LayoutParams params = new RelativeLayout.LayoutParams(
                    ViewGroup.LayoutParams.MATCH_PARENT,
                    ViewGroup.LayoutParams.MATCH_PARENT);
            mLayout.addView(controls, params);
            controls.bringToFront();
            controls.setVisibility(View.VISIBLE);
        }
    }
}
