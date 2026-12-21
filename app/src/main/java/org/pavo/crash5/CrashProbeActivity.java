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
    private boolean argbMode = true;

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
        label.setOnClickListener(v -> {
            surface.toggleMode();
            argbMode = !argbMode;
            label.setText(argbMode ? "Tap to switch: ARGB8888 software frame" : "Tap to switch: PS1 RGB565 VRAM");
        });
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
        private final ProbeRenderer renderer;

        ProbeSurface() {
            super(CrashProbeActivity.this);
            setEGLContextClientVersion(2);
            setEGLConfigChooser(8, 8, 8, 8, 0, 0);
            renderer = new ProbeRenderer();
            setRenderer(renderer);
            setRenderMode(GLSurfaceView.RENDERMODE_CONTINUOUSLY);
        }

        void toggleMode() {
            queueEvent(new Runnable() {
                @Override public void run() { renderer.toggleMode(); }
            });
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
        private final ByteBuffer argb = ByteBuffer
            .allocateDirect(DISPLAY_W * DISPLAY_H * 4)
            .order(ByteOrder.nativeOrder());
        private boolean ready;
        private boolean useArgb = true;

        ProbeRenderer() {
            fillTestPattern();
            fillArgbPattern();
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

        private void fillArgbPattern() {
            java.nio.IntBuffer pixels = argb.asIntBuffer();
            for (int y = 0; y < DISPLAY_H; y++) {
                for (int x = 0; x < DISPLAY_W; x++) {
                    int bar = x / 40;
                    int r = 0, g = 0, b = 0;
                    if (bar == 0) r = 255;
                    else if (bar == 1) g = 255;
                    else if (bar == 2) b = 255;
                    else if (bar == 3) { r = 255; g = 255; }
                    else if (bar == 4) { g = 255; b = 255; }
                    else if (bar == 5) { r = 255; b = 255; }
                    else { r = g = b = 255; }
                    if (((x / 8) ^ (y / 8)) % 2 != 0) {
                        r >>= 1; g >>= 1; b >>= 1;
                    }
                    pixels.put(y * DISPLAY_W + x,
                        0xff000000 | (r << 16) | (g << 8) | b);
                }
            }
        }

        void toggleMode() {
            useArgb = !useArgb;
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
                ready = useArgb
                    ? NativeBridge.nativePresentArgb8888(argb, DISPLAY_W, DISPLAY_H)
                    : NativeBridge.nativePresent(vram, 0, 0, DISPLAY_W, DISPLAY_H);
            }
        }
    }
}
