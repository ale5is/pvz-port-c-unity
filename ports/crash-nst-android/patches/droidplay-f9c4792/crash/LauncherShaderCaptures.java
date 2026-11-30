package org.nxnative.android;

import android.app.AlertDialog;
import android.content.Intent;
import android.net.Uri;
import android.provider.DocumentsContract;
import android.util.Log;
import android.view.View;
import android.widget.LinearLayout;
import android.widget.TextView;
import java.io.File;
import java.io.FileInputStream;
import java.io.IOException;
import java.io.OutputStream;
import java.security.MessageDigest;
import java.util.Locale;
import java.util.zip.ZipEntry;
import java.util.zip.ZipOutputStream;

/**
 * Exports only the two runtime-generated Crash NST GLSLC captures.
 * The export is deliberately narrow: no recursive directory walk and no game assets.
 */
final class LauncherShaderCaptures {
    static final int EXPORT = 24;
    static final String PREF = "shader_capture_for";
    static final String TITLE_ID = "0100D1B006744000";
    static final String VERTEX = "5bd75993ec1facc2.glslc";
    static final String PIXEL = "88e276f8d34c2fbc.glslc";
    static final long MAX_FILE_BYTES = 16L * 1024L * 1024L;
    static final long MAX_TOTAL_BYTES = 32L * 1024L * 1024L;
    private static final int BUFFER = 32 * 1024;

    final Launcher l;

    LauncherShaderCaptures(Launcher launcher) { l = launcher; }

    View rows(final Launcher.Game g) {
        if (g == null || !TITLE_ID.equalsIgnoreCase(g.id)) return null;
        LinearLayout box = new LinearLayout(l);
        box.setOrientation(LinearLayout.VERTICAL);
        TextView h = l.caps("Crash shader captures");
        h.setPadding(0, l.px(18), 0, l.px(6));
        box.addView(h);
        TextView description = l.text(
            "Export the two runtime-generated GLSLC files for the Crash first-run build. No ROM, keys, saves or other game files are included.",
            11, Launcher.TEXT2, 400);
        description.setLineSpacing(0, 1.2f);
        description.setPadding(0, 0, 0, l.px(8));
        box.addView(description);
        TextView action = l.pill("Export shader captures…", Launcher.LIFT, Launcher.TEXT);
        action.setOnClickListener(new View.OnClickListener() {
            public void onClick(View v) { export(g); }
        });
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(-2, l.px(40));
        box.addView(action, lp);
        return box;
    }

    void export(final Launcher.Game g) {
        if (g == null || !TITLE_ID.equalsIgnoreCase(g.id)) {
            l.toast("Shader export is available only for Crash NST");
            return;
        }
        final File dir = new File(g.dir, "glslc_capture");
        if (!new File(dir, VERTEX).isFile() || !new File(dir, PIXEL).isFile()) {
            l.toast("Crash has not generated both shader captures yet. Run the game through its first startup, then try again.");
            return;
        }
        Runnable go = new Runnable() {
            public void run() {
                Intent intent = new Intent(Intent.ACTION_CREATE_DOCUMENT)
                    .addCategory(Intent.CATEGORY_OPENABLE)
                    .setType("application/zip")
                    .putExtra(Intent.EXTRA_TITLE, "Crash-NST-GLSLC-captures.zip");
                l.app.edit().putString(PREF, g.id).apply();
                try { l.startActivityForResult(intent, EXPORT); }
                catch (android.content.ActivityNotFoundException e) {
                    l.app.edit().remove(PREF).apply();
                    l.toast("No document picker is available on this device");
                }
            }
        };
        String running = l.runningGame();
        if (running != null && running.equalsIgnoreCase(g.id)) {
            new AlertDialog.Builder(l, LauncherSaves.DIALOG)
                .setTitle(g.name + " is running")
                .setMessage("Close the game before exporting its shader captures so the files are not being written during export.")
                .setPositiveButton("Close game", (dialog, which) -> {
                    l.endGame();
                    l.ui.postDelayed(go, 600);
                })
                .setNegativeButton("Cancel", null)
                .show();
        } else {
            go.run();
        }
    }

    boolean result(int request, int result, Intent data) {
        if (request != EXPORT) return false;
        String id = l.app.getString(PREF, null);
        l.app.edit().remove(PREF).apply();
        if (result != android.app.Activity.RESULT_OK || data == null || data.getData() == null) return true;
        if (!TITLE_ID.equalsIgnoreCase(id)) {
            l.toast("The selected game is not Crash NST; export cancelled");
            return true;
        }
        Launcher.Game selected = null;
        for (Launcher.Game candidate : l.scan()) {
            if (TITLE_ID.equalsIgnoreCase(candidate.id)) { selected = candidate; break; }
        }
        if (selected == null) {
            l.toast("Crash NST is no longer installed on this device");
            return true;
        }
        exportTo(selected, data.getData());
        return true;
    }

    void exportTo(final Launcher.Game g, final Uri uri) {
        l.toast("Exporting Crash shader captures…");
        Thread worker = new Thread(new Runnable() {
            public void run() {
                try {
                    File dir = new File(g.dir, "glslc_capture").getCanonicalFile();
                    File vertex = checkedFile(dir, VERTEX);
                    File pixel = checkedFile(dir, PIXEL);
                    long total = vertex.length() + pixel.length();
                    if (total > MAX_TOTAL_BYTES) throw new IOException("combined shader captures exceed the safety limit");

                    Capture a = inspect(vertex);
                    Capture b = inspect(pixel);
                    String manifest = "{\"schema_version\":1,\"title_id\":\"" + TITLE_ID
                        + "\",\"files\":["
                        + a.json() + "," + b.json() + "]}";

                    try (OutputStream raw = l.getContentResolver().openOutputStream(uri, "w")) {
                        if (raw == null) throw new IOException("the selected document provider cannot write this file");
                        try (ZipOutputStream zip = new ZipOutputStream(raw)) {
                            putBytes(zip, "manifest.json", manifest.getBytes("UTF-8"));
                            putFile(zip, a);
                            putFile(zip, b);
                        }
                    }
                    l.ui.post(new Runnable() {
                        public void run() { l.toast("Crash shader captures exported successfully"); }
                    });
                    Log.i(Launcher.TAG, "Crash GLSLC captures exported");
                } catch (final Exception e) {
                    Log.w(Launcher.TAG, "Crash shader export failed", e);
                    try { DocumentsContract.deleteDocument(l.getContentResolver(), uri); }
                    catch (Exception ignored) { /* some providers do not support deletion */ }
                    l.ui.post(new Runnable() {
                        public void run() { l.toast("Shader export failed: " + e.getMessage()); }
                    });
                }
            }
        }, "crash-glslc-export");
        worker.start();
    }

    private File checkedFile(File root, String name) throws IOException {
        File f = new File(root, name);
        File canonical = f.getCanonicalFile();
        if (!canonical.getParentFile().equals(root) || !canonical.isFile())
            throw new IOException("missing or unsafe capture: " + name);
        long size = canonical.length();
        if (size < 0x48 || size > MAX_FILE_BYTES)
            throw new IOException("invalid capture size: " + name);
        return canonical;
    }

    private Capture inspect(File file) throws Exception {
        long size = file.length();
        MessageDigest digest = MessageDigest.getInstance("SHA-256");
        byte[] header = new byte[0x48];
        try (FileInputStream in = new FileInputStream(file)) {
            int at = 0;
            while (at < header.length) {
                int n = in.read(header, at, header.length - at);
                if (n < 0) throw new IOException("truncated GLSLC header: " + file.getName());
                at += n;
            }
            if ((header[0] & 255) != 0x91 || (header[1] & 255) != 0x68
                    || (header[2] & 255) != 0x86 || (header[3] & 255) != 0x19)
                throw new IOException("invalid GLSLC magic: " + file.getName());
            long declared = ((long)(header[0x44] & 255))
                | ((long)(header[0x45] & 255) << 8)
                | ((long)(header[0x46] & 255) << 16)
                | ((long)(header[0x47] & 255) << 24);
            if (declared != size) throw new IOException("GLSLC embedded length mismatch: " + file.getName());
            digest.update(header);
            byte[] buffer = new byte[BUFFER];
            int n;
            while ((n = in.read(buffer)) != -1) digest.update(buffer, 0, n);
        }
        return new Capture(file, size, hex(digest.digest()));
    }

    private void putFile(ZipOutputStream zip, Capture capture) throws IOException {
        zip.putNextEntry(new ZipEntry(capture.file.getName()));
        MessageDigest digest;
        try { digest = MessageDigest.getInstance("SHA-256"); }
        catch (Exception e) { throw new IOException("SHA-256 unavailable", e); }
        long copied = 0;
        byte[] buffer = new byte[BUFFER];
        try (FileInputStream in = new FileInputStream(capture.file)) {
            int n;
            while ((n = in.read(buffer)) != -1) {
                zip.write(buffer, 0, n);
                digest.update(buffer, 0, n);
                copied += n;
            }
        }
        zip.closeEntry();
        if (copied != capture.size || !capture.sha256.equals(hex(digest.digest())))
            throw new IOException("capture changed during export: " + capture.file.getName());
    }

    private void putBytes(ZipOutputStream zip, String name, byte[] bytes) throws IOException {
        zip.putNextEntry(new ZipEntry(name));
        zip.write(bytes);
        zip.closeEntry();
    }

    private static String hex(byte[] bytes) {
        StringBuilder out = new StringBuilder(bytes.length * 2);
        for (byte b : bytes) out.append(String.format(Locale.ROOT, "%02x", b & 255));
        return out.toString();
    }

    private static final class Capture {
        final File file;
        final long size;
        final String sha256;
        Capture(File f, long n, String hash) { file = f; size = n; sha256 = hash; }
        String json() {
            return "{\"name\":\"" + file.getName() + "\",\"size_bytes\":" + size
                + ",\"sha256\":\"" + sha256 + "\"}";
        }
    }
}
