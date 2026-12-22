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

import java.io.BufferedReader;
import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.FileInputStream;
import java.io.IOException;
import java.util.Map;
import java.util.ArrayList;
import java.util.Locale;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** Imports a user's own Crash 1 disc and recompiles it on the device. */
public final class BootstrapActivity extends Activity {
    private static final int REQUEST_DISC = 42;
    private static final String CUE_NAME = "Crash Bandicoot (USA).cue";
    private static final String BIN_NAME = "Crash Bandicoot (USA).bin";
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
        if (!stageRecompilerTools()) {
            showFatal("The on-device analyzer/recompiler tools are missing or could not be prepared.");
            return;
        }
        continueBootstrap();
    }

    private boolean stageRecompilerTools() {
        try {
            File root = new File(getFilesDir(), "recompiler-tools");
            File data = new File(root, "data");
            if (!data.isDirectory() && !data.mkdirs()) return false;
            for (String name : new String[]{"ps1Analyzer", "ps1Recomp"}) {
                File target = new File(root, name);
                if (!target.isFile() || target.length() == 0) {
                    copyAsset("tools/" + name, target);
                }
                if (!target.setExecutable(true, true)) return false;
            }
            for (String name : new String[]{"psyq_signatures.toml", "psyq_metadata.toml"}) {
                File target = new File(data, name);
                if (!target.isFile() || target.length() == 0) copyAsset("tools/data/" + name, target);
            }
            return new File(root, "ps1Analyzer").canExecute() &&
                new File(root, "ps1Recomp").canExecute() &&
                new File(data, "psyq_signatures.toml").length() > 0 &&
                new File(data, "psyq_metadata.toml").length() > 0;
        } catch (Exception error) { return false; }
    }

    private void copyAsset(String asset, File target) throws IOException {
        File parent = target.getParentFile();
        if (parent != null && !parent.isDirectory() && !parent.mkdirs())
            throw new IOException("Could not create private tool directory.");
        File temporary = new File(parent, target.getName() + ".new");
        try (InputStream input = getAssets().open(asset);
             FileOutputStream output = new FileOutputStream(temporary)) {
            byte[] buffer = new byte[32768];
            int count;
            while ((count = input.read(buffer)) != -1) output.write(buffer, 0, count);
            output.getFD().sync();
        }
        if (target.exists() && !target.delete()) throw new IOException("Could not replace private tool.");
        if (!temporary.renameTo(target)) throw new IOException("Could not install private tool.");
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
        else runRecompiler();
    }

    private void chooseDisc() {
        if (pickerActive) return;
        new AlertDialog.Builder(this)
            .setTitle("Import your Crash 1 disc")
            .setMessage("Select your own USA BIN, its matching CUE, and every track file referenced by the CUE. The app will analyze the BIN and generate the native C++ locally on this phone. No game data is included in this APK.")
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
                .setMessage("Crash 1 needs your own BIN, matching CUE, and all referenced track files.")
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
        int binCount = 0;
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
            } else if (lower.endsWith(".bin")) {
                if (++binCount > 1) {
                    deleteTree(staging);
                    return "Select exactly one BIN disc image.";
                }
                target = new File(staging, BIN_NAME);
            } else {
                target = new File(staging, name);
            }
            copyUri(uri, target);
        }

        if (cueCount != 1 || binCount != 1) {
            deleteTree(staging);
            return "Select one BIN, its matching CUE, and every track file referenced by that CUE.";
        }
        if (!discReady(staging)) {
            deleteTree(staging);
            return "The CUE references track files that were not selected, or the BIN is empty. Select all files together.";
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
        File bin = new File(directory, BIN_NAME);
        if (!cue.isFile() || cue.length() == 0 || !bin.isFile() || bin.length() < 2352L * 17L) return false;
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

    private void runRecompiler() {
        new RecompileTask().execute();
    }

    private final class RecompileTask extends AsyncTask<Void, String, String> {
        private ProgressDialog progress;
        @Override protected void onPreExecute() {
            progress = new ProgressDialog(BootstrapActivity.this);
            progress.setMessage("Analyzing your disc on this phone…");
            progress.setCancelable(false);
            progress.show();
        }
        @Override protected String doInBackground(Void... ignored) {
            File root = new File(getFilesDir(), "recompiler-tools");
            File disc = new File(getFilesDir(), "disc");
            File bin = new File(disc, BIN_NAME);
            File work = new File(getFilesDir(), "recompile-work");
            deleteTree(work);
            if (!work.mkdirs()) return "Could not create the private build workspace.";
            File config = new File(work, "crash1.toml");
            File cpp = new File(work, "recompiled_out.cpp");
            try {
                if (disc.getUsableSpace() < bin.length() + (64L * 1024L * 1024L))
                    return "Not enough free storage to analyze this disc safely. Free at least another 64 MB and retry.";
                ProcessBuilder analyzer = new ProcessBuilder(
                    new File(root, "ps1Analyzer").getAbsolutePath(),
                    bin.getAbsolutePath(), config.getAbsolutePath());
                Map<String, String> env = analyzer.environment();
                env.put("PS1RECOMP_DATA_DIR", new File(root, "data").getAbsolutePath());
                analyzer.redirectErrorStream(true).redirectOutput(new File(work, "analyzer.log"));
                Process first = analyzer.start();
                if (first.waitFor() != 0 || !config.isFile() || config.length() == 0)
                    return "Disc analysis failed. Details: " + readTail(new File(work, "analyzer.log"));
                String analyzerLog = readTail(new File(work, "analyzer.log"));
                if (!analyzerLog.contains("SCUS_949.00"))
                    return "The selected disc does not identify itself as Crash Bandicoot 1 USA (SCUS-94900).";

                ProcessBuilder recomp = new ProcessBuilder(
                    new File(root, "ps1Recomp").getAbsolutePath(),
                    config.getAbsolutePath(), cpp.getAbsolutePath());
                recomp.redirectErrorStream(true).redirectOutput(new File(work, "recompiler.log"));
                Process second = recomp.start();
                if (second.waitFor() != 0 || !cpp.isFile() || cpp.length() < 1024)
                    return "C++ generation failed. Details: " + readTail(new File(work, "recompiler.log"));

                File generated = new File(getFilesDir(), "generated");
                if (!generated.isDirectory() && !generated.mkdirs()) return "Could not create private generated-code storage.";
                File finalCpp = new File(generated, "recompiled_out.cpp");
                File staged = new File(generated, "recompiled_out.cpp.new");
                File backup = new File(generated, "recompiled_out.cpp.previous");
                copyFile(cpp, staged);
                if (backup.exists() && !backup.delete()) return "Could not clear the old generated-source backup.";
                if (finalCpp.exists() && !finalCpp.renameTo(backup)) return "Could not preserve the previous generated source.";
                if (!staged.renameTo(finalCpp)) {
                    if (backup.exists()) backup.renameTo(finalCpp);
                    return "Could not commit the generated source.";
                }
                if (backup.exists()) backup.delete();
                return "Analysis and C++ generation completed on this phone.\n\nGenerated source: " + finalCpp.length() + " bytes.\n\nThe Android C++ compile/link stage and game-module loader are not integrated yet; the app will not start the old precompiled runtime as if it were this build.";
            } catch (Exception error) {
                return "On-device recompilation failed: " + error.toString();
            }
        }
        @Override protected void onPostExecute(String result) {
            if (progress != null) progress.dismiss();
            new AlertDialog.Builder(BootstrapActivity.this)
                .setTitle(result != null && result.startsWith("Analysis and C++ generation completed") ? "Generation complete" : "Build stopped")
                .setMessage(result == null ? "Unknown error." : result)
                .setCancelable(false)
                .setPositiveButton("Exit", (dialog, which) -> finish())
                .show();
        }
    }

    private void copyFile(File source, File target) throws IOException {
        try (InputStream input = new FileInputStream(source); FileOutputStream output = new FileOutputStream(target)) {
            byte[] buffer = new byte[65536]; int count;
            while ((count = input.read(buffer)) != -1) output.write(buffer, 0, count);
            output.getFD().sync();
        }
    }

    private String readTail(File file) {
        if (!file.isFile()) return "No tool log was produced.";
        try (BufferedReader reader = new BufferedReader(new InputStreamReader(new FileInputStream(file), "UTF-8"))) {
            String line; StringBuilder tail = new StringBuilder();
            while ((line = reader.readLine()) != null) {
                if (tail.length() > 2500) tail.delete(0, tail.length() - 1500);
                tail.append(line).append('\n');
            }
            return tail.toString();
        } catch (Exception error) { return error.toString(); }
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
