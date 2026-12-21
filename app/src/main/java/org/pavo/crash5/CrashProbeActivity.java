package org.pavo.crash5;

import android.app.Activity;
import android.opengl.GLSurfaceView;
import android.os.Bundle;
import android.view.Gravity;
import android.widget.FrameLayout;
import android.widget.TextView;

import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.nio.ShortBuffer;

import javax.microedition.khronos.egl.EGLConfig;
import javax.microedition.khronos.opengles.GL10;

public final class CrashProbeActivity extends Activity {
    private ProbeSurface surface;

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);

        FrameLayout root = new FrameLayout(this);
        surface = new ProbeSurface();
        root.addView(surface, new FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.MATCH_PARENT,
            FrameLayout.LayoutParams.MATCH_PARENT));

        TextView label = new TextView(this);
        label.setText("Android 5.1 / ARMv7 / GLES2\nPS1 VRAM presentation probe");
        label.setTextColor(0xffffffff);
        label.setBackgroundColor(0x99000000);
        label.setPadding(16, 12, 16, 12);
        FrameLayout.LayoutParams labelParams = new FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.WRAP_CONTENT,
            FrameLayout.LayoutParams.WRAP_CONTENT,
            Gravity.TOP | Gravity.CENTER_HORIZONTAL);
        root.addView(label, labelParams);
        setContentView(root);
    }

    @Override
    protected void onPause() {
        if (surface != null) {
            surface.queueEvent(new Runnable() {
                @Override public void run() {
                    NativeBridge.nativeShutdown();
                }
            });
            surface.onPause();
        }
        super.onPause();
    }

    @Override
    protected void onResume() {
        super.onResume();
        if (surface != null) surface.onResume();
    }

    private final class ProbeSurface extends GLSurfaceView {
        ProbeSurface() {
            super(CrashProbeActivity.this);
            setEGLContextClientVersion(2);
            setEGLConfigChooser(8, 8, 8, 8, 0, 0);
            setRenderer(new ProbeRenderer());
            setRenderMode(GLSurfaceView.RENDERMODE_CONTINUOUSLY);
        }
    }

    private static final class ProbeRenderer implements GLSurfaceView.Renderer {
        private static final int VRAM_W = 1024;
        private static final int VRAM_H = 512;
        private static final int DISPLAY_W = 320;
        private static final int DISPLAY_H = 240;
        private final ByteBuffer vram = ByteBuffer
            .allocateDirect(VRAM_W * VRAM_H * 2)
            .order(ByteOrder.nativeOrder());
        private boolean ready;

        ProbeRenderer() {
            fillTestPattern();
        }

        private static short ps1Color(int red, int green, int blue) {
            return (short)((red & 31) | ((green & 31) << 5) | ((blue & 31) << 10));
        }

        private void fillTestPattern() {
            ShortBuffer pixels = vram.asShortBuffer();
            for (int y = 0; y < VRAM_H; y++) {
                for (int x = 0; x < VRAM_W; x++) {
                    int r = 0, g = 0, b = 0;
                    if (x < DISPLAY_W && y < DISPLAY_H) {
                        int bar = x / 40;
                        if (bar == 0) r = 31;
                        else if (bar == 1) g = 31;
                        else if (bar == 2) b = 31;
                        else if (bar == 3) { r = 31; g = 31; }
                        else if (bar == 4) { g = 31; b = 31; }
                        else if (bar == 5) { r = 31; b = 31; }
                        else { r = g = b = 31; }
                        if (((x / 8) ^ (y / 8)) % 2 != 0) {
                            r >>= 1; g >>= 1; b >>= 1;
                        }
                    }
                    pixels.put(y * VRAM_W + x, ps1Color(r, g, b));
                }
            }
        }

        @Override
        public void onSurfaceCreated(GL10 gl, EGLConfig config) {
            NativeBridge.nativeContextLost();
            ready = NativeBridge.nativeInit();
            if (ready) {
                NativeBridge.nativeClear(0.02f, 0.02f, 0.02f, 1.0f);
            }
        }

        @Override
        public void onSurfaceChanged(GL10 gl, int width, int height) {
            NativeBridge.nativeResize(width, height);
        }

        @Override
        public void onDrawFrame(GL10 gl) {
            NativeBridge.nativeClear(0.02f, 0.02f, 0.02f, 1.0f);
            if (ready) {
                ready = NativeBridge.nativePresent(vram, 0, 0, DISPLAY_W, DISPLAY_H);
            }
        }
    }
}
