package com.ale5is.crash1;

final class NativeCore {
    static { System.loadLibrary("pavo_libretro_host"); }
    private NativeCore() {}
    static native void setActivity(MainActivity activity);
    static native void setTouchButton(int id, boolean down);
    static native boolean load(String corePath, String gamePath, String systemDir, String saveDir);
    static native void unload();
    static native void saveRam();
    static native void initGraphics(int width, int height);
    static native void renderFrame(int width, int height);
    static native void setButton(int id, boolean down);
    static native byte[] serialize();
    static native boolean unserialize(byte[] state);
    static native String lastError();
}
