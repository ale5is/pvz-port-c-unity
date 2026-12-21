package org.pavo.crash5;

import java.nio.ByteBuffer;

final class NativeBridge {
    static {
        System.loadLibrary("crash_android5_gles2");
    }

    private NativeBridge() {}

    static native boolean nativeInit();
    static native void nativeContextLost();
    static native void nativeResize(int width, int height);
    static native void nativeClear(float red, float green, float blue, float alpha);
    static native boolean nativePresent(ByteBuffer pixels, int x, int y, int width, int height);
    static native boolean nativePresentArgb8888(ByteBuffer pixels, int width, int height);
    static native void nativeShutdown();
}
