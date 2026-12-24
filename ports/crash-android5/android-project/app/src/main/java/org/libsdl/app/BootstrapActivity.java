package org.libsdl.app;

import android.app.Activity;
import android.app.AlertDialog;
import android.app.ProgressDialog;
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
import java.security.MessageDigest;
import java.util.ArrayList;
import java.util.Locale;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** Imports user-owned BIOS/disc files into SDL's writable app-private directory. */
public final class BootstrapActivity extends Activity {
    private static final int REQUEST_BIOS = 41;
    private static final int REQUEST_DISC = 42;
    private static final String BIOS_RELATIVE_PATH = "bios/SCPH1001.BIN";
    private static final String BIOS_SHA256 = "71af94d1e47a68c11e8fdb9f8368040601514a42a5a399cda48c7d3bff1e99d3";
    private static final String DISC_CUE_NAME = "Crash Bandicoot - Warped (USA).cue";
    private static final Pattern CUE_FILE = Pattern.compile(
        "(?im)^\\s*FILE\\s+(?:\\\"([^\\\"]+)\\\"|([^\\s]+))\\s+(?:BINARY|MOTOROLA|WAVE)\\b"
    );

    private boolean pickerActive;
    private File gameRoot;

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        gameRoot = new File(new File(getFilesDir(), "Pavo"), "Crash3");
        if (!gameRoot.isDirectory() && !gameRoot.mkdirs()) {
            showFatal("Could not create the Crash 3 private game directory.");
            return;
        }
        if (!stageGameConfig()) {
            showFatal("The game configuration is missing from this APK. Reinstall a complete build.");
            return;
        }
        continueBootstrap();
    }

    private boolean stageGameConfig() {
        File config = new File(gameRoot, "game.toml");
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
        if (!new File(gameRoot, BIOS_RELATIVE_PATH).isFile()) {
            chooseBios();
        } else if (!discReady()) {
            chooseDisc();
        } else {
            launchGame();
        }
    }

    private void chooseBios() {
        if (pickerActive) return;
        new AlertDialog.Builder(this)
            .setTitle("Import your PlayStation BIOS")
            .setMessage("Select your own SCPH-1001 BIOS dump (512 KiB). It is checked locally and is never included in the APK.")
            .setCancelable(false)
            .setPositiveButton("Choose BIOS", (dialog, which) -> {
                Intent intent = new Intent(Intent.ACTION_OPEN_DOCUMENT);
                intent.addCategory(Intent.CATEGORY_OPENABLE);
                intent.setType("*/*");
                pickerActive = true;
                startActivityForResult(intent, REQUEST_BIOS);
            })
            .setNegativeButton("Exit", (dialog, which) -> finish())
            .show();
    }

    private void chooseDisc() {
        if (pickerActive) return;
        new AlertDialog.Builder(this)
            .setTitle("Import your Crash 3 disc")
            .setMessage("Select the USA disc CUE and every track file it references. The files are copied to private app storage; the original disc image is not included in this APK.")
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
        if (requestCode != REQUEST_BIOS && requestCode != REQUEST_DISC) return;
        pickerActive = false;
        if (resultCode != RESULT_OK || data == null) {
            new AlertDialog.Builder(this)
                .setTitle("Import required")
                .setMessage("Crash 3 needs your own BIOS and disc files before it can start.")
                .setPositiveButton("Try again", (dialog, which) -> continueBootstrap())
                .setNegativeButton("Exit", (dialog, which) -> finish())
                .show();
            return;
        }
        if (requestCode == REQUEST_BIOS) {
            Uri selected = data.getData();
            if (selected == null) {
                chooseBios();
                return;
            }
            new ImportTask("Importing and verifying BIOS…", () -> importBios(selected)).execute();
        } else {
            ArrayList<Uri> selected = new ArrayList<>();
            if (data.getClipData() != null) {
                for (int i = 0; i < data.getClipData().getItemCount(); i++) {
                    selected.add(data.getClipData().getItemAt(i).getUri());
                }
            } else if (data.getData() != null) {
                selected.add(data.getData());
            }
            if (selected.isEmpty()) {
                chooseDisc();
                return;
            }
            new ImportTask("Copying and checking disc files…", () -> importDisc(selected)).execute();
        }
    }

    private interface ImportOperation {
        String run() throws Exception;
    }

    private final class ImportTask extends AsyncTask<Void, Void, String> {
        private final String message;
        private final ImportOperation operation;
        private ProgressDialog progress;

        ImportTask(String message, ImportOperation operation) {
            this.message = message;
            this.operation = operation;
        }

        @Override
        protected void onPreExecute() {
            progress = new ProgressDialog(BootstrapActivity.this);
            progress.setMessage(message);
            progress.setCancelable(false);
            progress.show();
        }

        @Override
        protected String doInBackground(Void... ignored) {
            try { return operation.run(); }
            catch (Exception error) { return error.getMessage() == null ? error.toString() : error.getMessage(); }
        }

        @Override
        protected void onPostExecute(String error) {
            if (progress != null) progress.dismiss();
            if (error != null) {
                new AlertDialog.Builder(BootstrapActivity.this)
                    .setTitle("Import failed")
                    .setMessage(error)
                    .setPositiveButton("Retry", (dialog, which) -> continueBootstrap())
                    .setNegativeButton("Exit", (dialog, which) -> finish())
                    .show();
            } else {
                continueBootstrap();
            }
        }
    }

    private String importBios(Uri uri) throws Exception {
        File target = new File(getFilesDir(), BIOS_RELATIVE_PATH);
        target.getParentFile().mkdirs();
        File temporary = new File(target.getParentFile(), target.getName() + ".tmp");
        copyUri(uri, temporary);
        if (temporary.length() != 524288L || !BIOS_SHA256.equals(sha256(temporary))) {
            temporary.delete();
            return "The selected file is not the expected 512 KiB SCPH-1001 BIOS dump (SHA-256 mismatch).";
        }
        if (target.exists()) target.delete();
        if (!temporary.renameTo(target)) {
            temporary.delete();
            return "Could not move the verified BIOS into app-private storage.";
        }
        return null;
    }

    private String importDisc(ArrayList<Uri> uris) throws Exception {
        File discDir = new File(gameRoot, "disc");
        if (!discDir.exists() && !discDir.mkdirs()) return "Could not create private disc storage.";
        int cueCount = 0;
        for (Uri uri : uris) {
            String name = displayName(uri);
            if (name == null || name.length() == 0 || name.contains("/") || name.contains("\\") || name.equals(".."))
                return "The document provider returned an unsafe file name.";
            File target = new File(discDir, name.toLowerCase(Locale.ROOT).endsWith(".cue") ? DISC_CUE_NAME : name);
            copyUri(uri, target);
            if (name.toLowerCase(Locale.ROOT).endsWith(".cue")) cueCount++;
        }
        if (cueCount != 1) return "Select exactly one .cue file together with every track file it references.";
        if (!discReady()) return "The selected CUE references track files that were not selected. Select the CUE and all referenced BIN/WAVE files together.";
        return null;
    }

    private boolean discReady() {
        File cue = new File(new File(gameRoot, "disc"), DISC_CUE_NAME);
        if (!cue.isFile() || cue.length() == 0) return false;
        try (BufferedReader reader = new BufferedReader(new InputStreamReader(
                new java.io.FileInputStream(cue), "UTF-8"))) {
            String line;
            boolean found = false;
            while ((line = reader.readLine()) != null) {
                Matcher match = CUE_FILE.matcher(line);
                if (match.find()) {
                    found = true;
                    String track = match.group(1) != null ? match.group(1) : match.group(2);
                    if (track.contains("/") || track.contains("\\") || track.equals("..")) return false;
                    if (!new File(cue.getParentFile(), track).isFile()) return false;
                }
            }
            return found;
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
            if (input == null) throw new IllegalStateException("Could not open the selected document.");
            byte[] buffer = new byte[65536];
            int count;
            while ((count = input.read(buffer)) != -1) output.write(buffer, 0, count);
            output.getFD().sync();
        }
        if (target.exists() && !target.delete()) {
            temporary.delete();
            throw new IllegalStateException("Could not replace an existing imported file.");
        }
        if (!temporary.renameTo(target)) {
            temporary.delete();
            throw new IllegalStateException("Could not finish copying a selected file.");
        }
    }

    private String sha256(File file) throws Exception {
        MessageDigest digest = MessageDigest.getInstance("SHA-256");
        try (InputStream input = new java.io.FileInputStream(file)) {
            byte[] buffer = new byte[32768];
            int count;
            while ((count = input.read(buffer)) != -1) digest.update(buffer, 0, count);
        }
        StringBuilder result = new StringBuilder();
        for (byte value : digest.digest()) result.append(String.format(Locale.ROOT, "%02x", value & 0xff));
        return result.toString();
    }

    private void launchGame() {
        Toast.makeText(this, "BIOS and disc imported. Starting Crash 3…", Toast.LENGTH_SHORT).show();
        startActivity(new Intent(this, Crash3Activity.class));
        finish();
    }

    private void showFatal(String message) {
        new AlertDialog.Builder(this)
            .setTitle("Crash 3 setup error")
            .setMessage(message)
            .setCancelable(false)
            .setPositiveButton("Exit", (dialog, which) -> finish())
            .show();
    }
}
