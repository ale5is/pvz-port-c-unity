package dev.horizon.android;

public final class HorizonActivity extends android.app.NativeActivity {
    private static final int REQUEST_RECORD_AUDIO = 4102;

    static { System.loadLibrary("horizon_android"); }

    private native void nativeDocumentResult(int request, int result, String uri);

    /**
     * Keep the game edge-to-edge on Android 5+.
     *
     * IMMERSIVE_STICKY hides both status and navigation bars, then lets Android
     * reveal them temporarily on an edge swipe. We deliberately do not consume
     * or replace Android's Back callback here: NativeActivity/winit must receive
     * the same system Back event used by the rest of the game.
     */
    private int immersiveFlags() {
        return android.view.View.SYSTEM_UI_FLAG_FULLSCREEN
                | android.view.View.SYSTEM_UI_FLAG_HIDE_NAVIGATION
                | android.view.View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY
                | android.view.View.SYSTEM_UI_FLAG_LAYOUT_STABLE
                | android.view.View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN
                | android.view.View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION;
    }

    private void applyImmersiveMode() {
        // FLAG_FULLSCREEN also hides the status bar at the Window level. The
        // sticky UI flags hide the navigation bar on API 19+ (including 5.1).
        getWindow().addFlags(android.view.WindowManager.LayoutParams.FLAG_FULLSCREEN);
        final android.view.View decor = getWindow().getDecorView();
        decor.setSystemUiVisibility(immersiveFlags());
    }

    @Override protected void onCreate(android.os.Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        final android.view.View decor = getWindow().getDecorView();
        decor.setOnSystemUiVisibilityChangeListener(visibility -> {
            final int required = android.view.View.SYSTEM_UI_FLAG_FULLSCREEN
                    | android.view.View.SYSTEM_UI_FLAG_HIDE_NAVIGATION;
            if ((visibility & required) != required) {
                decor.setSystemUiVisibility(immersiveFlags());
            }
        });
        applyImmersiveMode();
        if (android.os.Build.VERSION.SDK_INT >= 23
                && checkSelfPermission(android.Manifest.permission.RECORD_AUDIO)
                != android.content.pm.PackageManager.PERMISSION_GRANTED) {
            requestPermissions(
                    new String[] { android.Manifest.permission.RECORD_AUDIO },
                    REQUEST_RECORD_AUDIO);
        }
    }

    @Override protected void onResume() {
        super.onResume();
        applyImmersiveMode();
    }

    @Override public void onWindowFocusChanged(boolean hasFocus) {
        super.onWindowFocusChanged(hasFocus);
        if (hasFocus) applyImmersiveMode();
    }

    @Override protected void onActivityResult(int request, int result, android.content.Intent data) {
        super.onActivityResult(request, result, data);
        if (request != 4101) return;
        nativeDocumentResult(request, result,
                data == null || data.getData() == null ? null : data.getData().toString());
    }
}
