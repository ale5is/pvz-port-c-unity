package org.libsdl.app;

import android.app.Activity;
import android.app.AlertDialog;
import android.app.ProgressDialog;
import android.content.ClipData;
import android.content.Intent;
import android.database.Cursor;
import android.net.Uri;
import android.os.AsyncTask;
import android.os.Bundle;
import android.provider.OpenableColumns;
import android.widget.Toast;

import java.io.BufferedReader;
import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.util.ArrayList;
import java.util.Locale;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** Imports the user's own Crash 1 disc and PS1Recomp boot executable. */
public final class BootstrapActivity extends Activity {
    private static final int REQUEST_DISC = 42;
    private static final String CUE_NAME = "Crash Bandicoot (USA).cue";
    private static final String BOOT_EXE_NAME = "Crash Bandicoot (USA).bin.boot.exe";
    private static final Pattern CUE_FILE = Pattern.compile(
        "(?im)^\\s*FILE\\s+(?:\\\"([^\\\"]+)\\\"|([^\\s]+))\\s+(?:BINARY|MOTOROLA|WAVE)\\b"
    );

    private boolean pickerActive;

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        if (!stageGameConfig()) {
            showFatal("The game configuration is missing from this APK. Reinstall a complete build.");
            return;
        }
        continueBootstrap();
    }

    private boolean stageGameConfig() {
        File config = new File(getFilesDir(), "game.toml");
        if (config.isFile() && config.length() > 0) return true;
        try (InputStream input = getAssets().open("game.toml");
             FileOutputStream output = new FileOutputStream(config)) {
            byte[] buffer = new byte[32768];
            int count;
            while ((count = input.read(buffer)) != -1) output.write(buffer, 0, count);
            output.getFD().sync();
            return config.length() > 0;
        } catch (Exception error) {
            return false;
        }
    }

    private void continueBootstrap() {
        if (!discReady()) chooseDisc();
        else launchGame();
    }

    private void chooseDisc() {
        if (pickerActive) return;
        new AlertDialog.Builder(this)
            .setTitle("Import your Crash 1 disc")
            .setMessage("Select your own USA disc CUE, every track file it references, and the matching PS1Recomp .boot.exe extracted from that same disc. Files are copied into private app storage; no game data is included in this APK.")
            .setCancelable(false)
            .setPositiveButton("Choose disc files", (dialog, which) -> {
                Intent intent = new Intent(Intent.ACTION_OPEN_DOCUMENT);
                intent.addCategory(Intent.CATEGORY_OPENABLE);
                intent.setType("*/*");
                intent.putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true);
                pickerActive = true;
                startActivityForResult(intent, REQUEST_DISC);
            })
            .setNegativeButton("Exit", (dialog, which) -> finish())
            .show();
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        if (requestCode != REQUEST_DISC) return;
        pickerActive = false;
        if (resultCode != RESULT_OK || data == null) {
            new AlertDialog.Builder(this)
                .setTitle("Disc import required")
                .setMessage("Crash 1 needs your own CUE, all referenced track files, and the matching .boot.exe before it can start.")
                .setPositiveButton("Try again", (dialog, which) -> chooseDisc())
                .setNegativeButton("Exit", (dialog, which) -> finish())
                .show();
            return;
        }
        ArrayList<Uri> selected = new ArrayList<>();
        ClipData clips = data.getClipData();
        if (clips != null) {
            for (int i = 0; i < clips.getItemCount(); i++) selected.add(clips.getItemAt(i).getUri());
        } else if (data.getData() != null) {
            selected.add(data.getData());
        }
        if (selected.isEmpty()) {
            chooseDisc();
            return;
        }
        new ImportTask(selected).execute();
    }

    private final class ImportTask extends AsyncTask<Void, Void, String> {
        private final ArrayList<Uri> uris;
        private ProgressDialog progress;

        ImportTask(ArrayList<Uri> uris) { this.uris = uris; }

        @Override
        protected void onPreExecute() {
            progress = new ProgressDialog(BootstrapActivity.this);
            progress.setMessage("Copying and checking your disc files…");
            progress.setCancelable(false);
            progress.show();
        }

        @Override
        protected String doInBackground(Void... ignored) {
            try { return importDisc(uris); }
            catch (Exception error) {
                return error.getMessage() == null ? error.toString() : error.getMessage();
            }
        }

        @Override
        protected void onPostExecute(String error) {
            if (progress != null) progress.dismiss();
            if (error != null) {
                new AlertDialog.Builder(BootstrapActivity.this)
                    .setTitle("Import failed")
                    .setMessage(error)
                    .setPositiveButton("Retry", (dialog, which) -> chooseDisc())
                    .setNegativeButton("Exit", (dialog, which) -> finish())
                    .show();
            } else {
                continueBootstrap();
            }
        }
    }

    private String importDisc(ArrayList<Uri> uris) throws Exception {
        File staging = new File(getFilesDir(), "disc.importing");
        deleteTree(staging);
        if (!staging.mkdirs()) return "Could not create temporary private disc storage.";

        int cueCount = 0;
        int bootCount = 0;
        for (Uri uri : uris) {
            String name = displayName(uri);
            if (name == null || name.length() == 0 || name.contains("/") ||
                    name.contains("\\") || name.equals("..")) {
                deleteTree(staging);
                return "The document provider returned an unsafe file name.";
            }
            String lower = name.toLowerCase(Locale.ROOT);
            File target;
            if (lower.endsWith(".cue")) {
                if (++cueCount > 1) {
                    deleteTree(staging);
                    return "Select exactly one CUE file.";
                }
                target = new File(staging, CUE_NAME);
            } else if (lower.endsWith(".boot.exe")) {
                if (++bootCount > 1) {
                    deleteTree(staging);
                    return "Select exactly one matching .boot.exe file.";
                }
                target = new File(staging, BOOT_EXE_NAME);
            } else {
                target = new File(staging, name);
            }
            copyUri(uri, target);
        }

        if (cueCount != 1 || bootCount != 1) {
            deleteTree(staging);
            return "Select one .cue, every track file it references, and the matching .boot.exe generated from the same Crash 1 disc.";
        }
        if (!discReady(staging)) {
            deleteTree(staging);
            return "The CUE references track files that were not selected, or the boot executable is empty. Select all files together.";
        }

        File target = new File(getFilesDir(), "disc");
        File backup = new File(getFilesDir(), "disc.previous");
        deleteTree(backup);
        if (target.exists() && !target.renameTo(backup)) {
            deleteTree(staging);
            return "Could not safely replace the previously imported disc.";
        }
        if (!staging.renameTo(target)) {
            if (backup.exists()) backup.renameTo(target);
            deleteTree(staging);
            return "Could not finish moving the imported disc into private storage.";
        }
        deleteTree(backup);
        return null;
    }

    private boolean discReady() {
        return discReady(new File(getFilesDir(), "disc"));
    }

    private boolean discReady(File directory) {
        File cue = new File(directory, CUE_NAME);
        File boot = new File(directory, BOOT_EXE_NAME);
        if (!cue.isFile() || cue.length() == 0 || !boot.isFile() || boot.length() == 0) return false;
        try (BufferedReader reader = new BufferedReader(new InputStreamReader(
                new java.io.FileInputStream(cue), "UTF-8"))) {
            String line;
            boolean foundTrack = false;
            while ((line = reader.readLine()) != null) {
                Matcher match = CUE_FILE.matcher(line);
                if (match.find()) {
                    foundTrack = true;
                    String track = match.group(1) != null ? match.group(1) : match.group(2);
                    if (track.contains("/") || track.contains("\\") || track.equals("..")) return false;
                    if (!new File(directory, track).isFile()) return false;
                }
            }
            return foundTrack;
        } catch (Exception error) {
            return false;
        }
    }

    private String displayName(Uri uri) {
        try (Cursor cursor = getContentResolver().query(uri,
                new String[]{OpenableColumns.DISPLAY_NAME}, null, null, null)) {
            if (cursor != null && cursor.moveToFirst()) {
                int column = cursor.getColumnIndex(OpenableColumns.DISPLAY_NAME);
                if (column >= 0) return cursor.getString(column);
            }
        } catch (Exception ignored) { }
        return null;
    }

    private void copyUri(Uri uri, File target) throws Exception {
        File temporary = new File(target.getParentFile(), target.getName() + ".importing");
        try (InputStream input = getContentResolver().openInputStream(uri);
             FileOutputStream output = new FileOutputStream(temporary)) {
            if (input == null) throw new IllegalStateException("Could not open a selected document.");
            byte[] buffer = new byte[65536];
            int count;
            while ((count = input.read(buffer)) != -1) output.write(buffer, 0, count);
            output.getFD().sync();
        }
        if (target.exists() && !target.delete()) {
            temporary.delete();
            throw new IllegalStateException("Could not replace an imported file.");
        }
        if (!temporary.renameTo(target)) {
            temporary.delete();
            throw new IllegalStateException("Could not finish copying a selected file.");
        }
    }

    private void deleteTree(File file) {
        if (file.isDirectory()) {
            File[] children = file.listFiles();
            if (children != null) for (File child : children) deleteTree(child);
        }
        if (file.exists()) file.delete();
    }

    private void launchGame() {
        Toast.makeText(this, "Disc imported. Starting Crash 1…", Toast.LENGTH_SHORT).show();
        startActivity(new Intent(this, Crash1Activity.class));
        finish();
    }

    private void showFatal(String message) {
        new AlertDialog.Builder(this)
            .setTitle("Crash 1 setup error")
            .setMessage(message)
            .setCancelable(false)
            .setPositiveButton("Exit", (dialog, which) -> finish())
            .show();
    }
}
