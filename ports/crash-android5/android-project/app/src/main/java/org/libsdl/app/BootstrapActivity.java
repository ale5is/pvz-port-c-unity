package org.libsdl.app;

import android.app.Activity;
import android.app.AlertDialog;
import android.app.ProgressDialog;
import android.Manifest;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.ContentValues;
import android.content.pm.PackageManager;
import android.os.Build;
import android.os.Environment;
import android.provider.MediaStore;
import android.widget.ScrollView;
import android.widget.TextView;
import android.content.Intent;
import android.database.Cursor;
import android.net.Uri;
import android.os.AsyncTask;
import android.os.Bundle;
import android.provider.OpenableColumns;
import android.widget.Toast;

import java.io.BufferedReader;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.PrintWriter;
import java.io.StringWriter;
import java.io.RandomAccessFile;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.Locale;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** Imports user-owned BIOS/disc files into SDL's writable app-private directory. */
public final class BootstrapActivity extends Activity {
    private static final int REQUEST_BIOS = 41;
    private static final int REQUEST_DISC = 42;
    private static final String BIOS_RELATIVE_PATH = "bios/SCPH1001.BIN";
    private static final String BIOS_SHA256 = "71af94d1e47a68c11e8fdb9f8368040601514a42a5a399cda48c7d3bff1e99d3";
    private static final String DISC_CUE_NAME = "Crash Bandicoot - Warped (USA).cue";
    private static final long DISC_TRACK_SIZE = 285130608L;
    private static final String DISC_TRACK_SHA1 = "ae57f60f577c610476c7b8885bd76a6bea20d9de";
    private static final Pattern CUE_FILE = Pattern.compile(
        "(?im)^\\s*FILE\\s+(?:\\\"([^\\\"]+)\\\"|([^\\s]+))\\s+(?:BINARY|MOTOROLA|WAVE)\\b"
    );

    private boolean pickerActive;
    private boolean verificationRunning;
    private String pendingLogText;
    private String pendingLogName;
    private static final int REQUEST_LOG_STORAGE = 43;
    private static boolean crashHandlerInstalled;
    private static final String RUNTIME_MARKER_NAME = "RUNTIME-IN-PROGRESS.txt";
    private static final String RUNTIME_LOG_NAME = "Crash3-runtime.log";
    private static final String CRASH_REPORT_NAME = "psx_last_run_report.json";
    private File gameRoot;

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        gameRoot = new File(new File(getFilesDir(), "Pavo"), "Crash3");
        if (!gameRoot.isDirectory() && !gameRoot.mkdirs()) {
            showFatal("Could not create the Crash 3 private game directory.");
            return;
        }
        installCrashHandler();
        if (showPreviousRuntimeFailure()) return;
        if (!stageGameConfig()) {
            showFatal("The game configuration is missing from this APK. Reinstall a complete build.");
            return;
        }
        continueBootstrap();
    }

    private boolean stageGameConfig() {
        File config = new File(gameRoot, "game.toml");
        File temporary = new File(gameRoot, "game.toml.importing");
        File backup = new File(gameRoot, "game.toml.previous");
        if (backup.exists() && !config.exists() && !backup.renameTo(config)) return false;
        String expectedHash;
        try {
            expectedHash = sha256Asset("game.toml");
        } catch (Exception error) {
            return false;
        }
        if (config.isFile()) {
            try {
                if (expectedHash.equals(sha256(config))) {
                    if (backup.exists()) backup.delete();
                    return true;
                }
            } catch (Exception ignored) { }
        }
        if (backup.isFile()) {
            try {
                if (expectedHash.equals(sha256(backup))) {
                    deleteTree(config);
                    return backup.renameTo(config) && config.isFile();
                }
            } catch (Exception ignored) { }
        }
        try (InputStream input = getAssets().open("game.toml");
             FileOutputStream output = new FileOutputStream(temporary)) {
            byte[] buffer = new byte[32768];
            int count;
            while ((count = input.read(buffer)) != -1) output.write(buffer, 0, count);
            output.getFD().sync();
            if (temporary.length() == 0 || !expectedHash.equals(sha256(temporary))) {
                temporary.delete();
                return false;
            }
            if (backup.exists() && !backup.delete()) return false;
            boolean hadConfig = config.isFile();
            if (hadConfig && !config.renameTo(backup)) return false;
            if (!temporary.renameTo(config)) {
                if (hadConfig) backup.renameTo(config);
                return false;
            }
            if (backup.exists()) backup.delete();
            return config.length() > 0;
        } catch (Exception error) {
            temporary.delete();
            return false;
        }
    }

    private void continueBootstrap() {
        if (verificationRunning || isFinishing()) return;
        verificationRunning = true;
        new AsyncTask<Void, Void, boolean[]>() {
            private ProgressDialog progress;

            @Override
            protected void onPreExecute() {
                progress = new ProgressDialog(BootstrapActivity.this);
                progress.setMessage("Verifying BIOS and Crash 3 disc…");
                progress.setCancelable(false);
                progress.show();
            }

            @Override
            protected boolean[] doInBackground(Void... ignored) {
                File biosFile = new File(gameRoot, BIOS_RELATIVE_PATH);
                File biosBackup = new File(biosFile.getParentFile(), biosFile.getName() + ".previous");
                boolean biosReady = validBios(biosFile);
                if (!biosReady && validBios(biosBackup)) {
                    deleteTree(biosFile);
                    biosReady = biosBackup.renameTo(biosFile) && validBios(biosFile);
                }
                if (biosReady && biosBackup.exists()) biosBackup.delete();
                boolean discReady = biosReady && BootstrapActivity.this.discReady();
                return new boolean[]{biosReady, discReady};
            }

            @Override
            protected void onPostExecute(boolean[] result) {
                if (progress != null) progress.dismiss();
                verificationRunning = false;
                if (isFinishing()) return;
                if (!result[0]) chooseBios();
                else if (!result[1]) chooseDisc();
                else launchGame();
            }
        }.executeOnExecutor(AsyncTask.THREAD_POOL_EXECUTOR);
    }

    private boolean validBios(File file) {
        try {
            return file.isFile() && file.length() == 524288L
                    && BIOS_SHA256.equals(sha256(file));
        } catch (Exception ignored) {
            return false;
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

    private static final class ImportResult {
        final String message;
        final String report;
        ImportResult(String message, String report) {
            this.message = message;
            this.report = report;
        }
    }

    private final class ImportTask extends AsyncTask<Void, Void, ImportResult> {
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
        protected ImportResult doInBackground(Void... ignored) {
            try {
                String error = operation.run();
                return error == null ? null : new ImportResult(
                        error, buildErrorReport(message, error, null));
            } catch (Exception error) {
                String detail = error.getMessage() == null ? error.toString() : error.getMessage();
                return new ImportResult(detail, buildErrorReport(message, detail, error));
            }
        }

        @Override
        protected void onPostExecute(ImportResult result) {
            if (progress != null) progress.dismiss();
            if (result != null) {
                showFailureReport("Import failed", message, result.message, result.report, true);
            } else {
                continueBootstrap();
            }
        }
    }

    private String importBios(Uri uri) throws Exception {
        File target = new File(gameRoot, BIOS_RELATIVE_PATH);
        if (!target.getParentFile().isDirectory() && !target.getParentFile().mkdirs()) {
            return "Could not create private BIOS storage.";
        }
        File temporary = new File(target.getParentFile(), target.getName() + ".tmp");
        File backup = new File(target.getParentFile(), target.getName() + ".previous");
        copyUri(uri, temporary);
        if (temporary.length() != 524288L || !BIOS_SHA256.equals(sha256(temporary))) {
            temporary.delete();
            return "The selected file is not the expected 512 KiB SCPH-1001 BIOS dump (SHA-256 mismatch).";
        }
        if (backup.exists() && !target.exists() && !backup.renameTo(target)) {
            temporary.delete();
            return "Could not recover the previously verified BIOS.";
        }
        if (backup.exists() && !backup.delete()) {
            temporary.delete();
            return "Could not clean the previous BIOS transaction.";
        }
        boolean hadBios = target.isFile();
        if (hadBios && !target.renameTo(backup)) {
            temporary.delete();
            return "Could not preserve the previously verified BIOS.";
        }
        if (!temporary.renameTo(target)) {
            if (hadBios) backup.renameTo(target);
            temporary.delete();
            return "Could not move the verified BIOS into app-private storage.";
        }
        if (backup.exists()) backup.delete();
        return null;
    }

    private String importDisc(ArrayList<Uri> uris) throws Exception {
        File staging = new File(gameRoot, "disc.importing");
        File discDir = new File(gameRoot, "disc");
        File backup = new File(gameRoot, "disc.previous");
        if (!deleteTree(staging) || !staging.mkdirs()) {
            return "Could not create temporary private disc storage.";
        }
        boolean committed = false;
        try {
            int cueCount = 0;
            Set<String> names = new HashSet<>();
            for (Uri uri : uris) {
                String name = displayName(uri);
                if (name == null || name.length() == 0 || name.contains("/") ||
                    name.contains("\\") || name.equals(".") || name.equals("..")) {
                    return "The document provider returned an unsafe file name.";
                }
                boolean cueFile = name.toLowerCase(Locale.ROOT).endsWith(".cue");
                String targetName = cueFile ? DISC_CUE_NAME : name;
                if (!names.add(targetName.toLowerCase(Locale.ROOT))) {
                    return "Two selected documents have the same file name. Select one copy of each disc track.";
                }
                copyUri(uri, new File(staging, targetName));
                if (cueFile) cueCount++;
            }
            if (cueCount != 1) {
                return "Select exactly one .cue file together with every track file it references.";
            }
            if (!discReady(staging)) {
                return "The selected CUE references track files that were not selected. Select the CUE and all referenced BIN/WAVE files together.";
            }
            if (backup.exists() && !discDir.exists() && !backup.renameTo(discDir)) {
                return "Could not recover the previous imported disc.";
            }
            if (backup.exists() && !deleteTree(backup)) {
                return "Could not clean the previous disc transaction.";
            }
            boolean hadDisc = discDir.isDirectory();
            if (hadDisc && !discDir.renameTo(backup)) {
                return "Could not preserve the previously imported disc.";
            }
            if (!staging.renameTo(discDir)) {
                if (hadDisc && !backup.renameTo(discDir)) {
                    return "Could not activate the new disc or restore the previous disc. The previous copy remains in private storage.";
                }
                return "Could not activate the verified disc files.";
            }
            committed = true;
            deleteTree(backup);
            return null;
        } finally {
            if (!committed) deleteTree(staging);
        }
    }

    private boolean discReady() {
        File discDir = new File(gameRoot, "disc");
        File backup = new File(gameRoot, "disc.previous");
        if (!discDir.exists() && backup.isDirectory() && !backup.renameTo(discDir)) return false;
        boolean ready = discReady(discDir);
        if (!ready && backup.isDirectory()) {
            deleteTree(discDir);
            if (!backup.renameTo(discDir)) return false;
            ready = discReady(discDir);
        }
        if (ready && backup.exists()) deleteTree(backup);
        return ready;
    }

    private boolean discReady(File discDir) {
        File cue = new File(discDir, DISC_CUE_NAME);
        if (!cue.isFile() || cue.length() == 0) return false;
        try (BufferedReader reader = new BufferedReader(new InputStreamReader(
                new java.io.FileInputStream(cue), "UTF-8"))) {
            String line;
            int fileCount = 0;
            int trackCount = 0;
            File dataTrack = null;
            while ((line = reader.readLine()) != null) {
                Matcher match = CUE_FILE.matcher(line);
                if (match.find()) {
                    fileCount++;
                    String track = match.group(1) != null ? match.group(1) : match.group(2);
                    if (track.length() == 0 || track.contains("/") ||
                        track.contains("\\") || track.equals(".") || track.equals("..")) return false;
                    dataTrack = new File(discDir, track);
                    if (!dataTrack.isFile() || dataTrack.length() == 0) return false;
                }
                if (line.trim().toUpperCase(Locale.ROOT).startsWith("TRACK ")) trackCount++;
            }
            return fileCount == 1 && trackCount == 1 && dataTrack != null
                    && dataTrack.length() == DISC_TRACK_SIZE
                    && DISC_TRACK_SHA1.equals(sha1(dataTrack));
        } catch (Exception error) {
            return false;
        }
    }

    private boolean deleteTree(File file) {
        if (!file.exists()) return true;
        if (file.isDirectory()) {
            File[] children = file.listFiles();
            if (children == null) return false;
            for (File child : children) {
                if (!deleteTree(child)) return false;
            }
        }
        return file.delete();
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
            while ((count = input.read(buffer)) != -1) {
                output.write(buffer, 0, count);
                if (gameRoot.getUsableSpace() < 128L * 1024L * 1024L) {
                    throw new java.io.IOException("Disc import stopped to preserve 128 MiB for runtime operation.");
                }
            }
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

    private String sha1(File file) throws Exception {
        MessageDigest digest = MessageDigest.getInstance("SHA-1");
        try (InputStream input = new FileInputStream(file)) {
            byte[] buffer = new byte[1024 * 1024];
            int count;
            while ((count = input.read(buffer)) != -1) digest.update(buffer, 0, count);
        }
        StringBuilder result = new StringBuilder();
        for (byte value : digest.digest()) result.append(String.format(Locale.ROOT, "%02x", value & 0xff));
        return result.toString();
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

    private String sha256Asset(String asset) throws Exception {
        MessageDigest digest = MessageDigest.getInstance("SHA-256");
        try (InputStream input = getAssets().open(asset)) {
            byte[] buffer = new byte[32768];
            int count;
            while ((count = input.read(buffer)) != -1) digest.update(buffer, 0, count);
        }
        StringBuilder result = new StringBuilder();
        for (byte value : digest.digest()) result.append(String.format(Locale.ROOT, "%02x", value & 0xff));
        return result.toString();
    }

    private void launchGame() {
        if (runtimeIsStub()) {
            String message = "This APK is currently a bootstrap/runtime stub. It can verify and preserve your BIOS and Crash 3 disc, but it does not include generated Crash 3 game code or an on-device recompiler, so it cannot run the game yet.";
            showFailureReport("Crash 3 runtime not ready", "Launch", message,
                    buildErrorReport("Launch blocked: runtime stub", message, null), false);
            return;
        }
        if (!writeRuntimeMarker()) {
            String message = "Could not create the native runtime recovery marker. The game was not started so a later crash cannot silently lose its report.";
            showFailureReport("Crash 3 startup blocked", "Launch", message,
                    buildErrorReport("Runtime marker", message, null), false);
            return;
        }
        try {
            startActivity(new Intent(this, Crash3Activity.class));
            finish();
        } catch (Exception error) {
            new File(gameRoot, RUNTIME_MARKER_NAME).delete();
            String message = error.getMessage() == null ? error.toString() : error.getMessage();
            showFailureReport("Crash 3 launch failed", "Launch", message,
                    buildErrorReport("Launch", message, error), false);
        }
    }

    private boolean runtimeIsStub() {
        try (BufferedReader reader = new BufferedReader(new InputStreamReader(
                getAssets().open("runtime-build-status.txt"), "UTF-8"))) {
            String status = reader.readLine();
            return status == null || !"full".equals(status.trim());
        } catch (Exception missingOrUnreadableStatus) {
            return true;
        }
    }

    private boolean writeRuntimeMarker() {
        File marker = new File(gameRoot, RUNTIME_MARKER_NAME);
        try (FileOutputStream output = new FileOutputStream(marker)) {
            output.write(("Crash 3 runtime started: " + new java.util.Date().toString() + "\n")
                    .getBytes(StandardCharsets.UTF_8));
            output.getFD().sync();
            return true;
        } catch (Exception error) {
            return false;
        }
    }

    private void installCrashHandler() {
        if (crashHandlerInstalled) return;
        crashHandlerInstalled = true;
        final File crashRoot = gameRoot;
        final Thread.UncaughtExceptionHandler previous =
                Thread.getDefaultUncaughtExceptionHandler();
        Thread.setDefaultUncaughtExceptionHandler((thread, error) -> {
            String report = "Crash 3 uncaught Java exception at "
                    + new java.util.Date().toString() + "\\nThread: " + thread.getName()
                    + "\\n" + stackTrace(error);
            try {
                File marker = new File(crashRoot, RUNTIME_MARKER_NAME);
                try (FileOutputStream output = new FileOutputStream(marker, true)) {
                    output.write(report.getBytes(StandardCharsets.UTF_8));
                    output.getFD().sync();
                }
                File log = new File(crashRoot, RUNTIME_LOG_NAME);
                try (FileOutputStream output = new FileOutputStream(log, true)) {
                    output.write(report.getBytes(StandardCharsets.UTF_8));
                    output.getFD().sync();
                }
            } catch (Exception ignored) { }
            if (previous != null) previous.uncaughtException(thread, error);
            else {
                android.os.Process.killProcess(android.os.Process.myPid());
                System.exit(10);
            }
        });
    }

    private boolean showPreviousRuntimeFailure() {
        File marker = new File(gameRoot, RUNTIME_MARKER_NAME);
        if (!marker.isFile()) return false;
        String markerText = readTail(marker);
        String message = "The previous Crash 3 native session ended without a clean shutdown. The saved native log and crash-handler report are attached.";
        String report = buildErrorReport("Native runtime recovery", message, null)
                + "\nPrevious session marker:\n" + markerText;
        marker.delete();
        showFailureReport("Previous Crash 3 session interrupted", "Native runtime",
                message, report, true);
        return true;
    }

    private String readTail(File file) {
        if (!file.isFile()) return "(file not present)";
        try (RandomAccessFile input = new RandomAccessFile(file, "r")) {
            long length = input.length();
            long start = Math.max(0, length - 32768);
            byte[] bytes = new byte[(int) (length - start)];
            input.seek(start);
            input.readFully(bytes);
            return new String(bytes, StandardCharsets.UTF_8);
        } catch (Exception error) {
            return "(could not read " + file.getName() + ": " + error.toString() + ")";
        }
    }

    private void showFatal(String message) {
        showFailureReport("Crash 3 setup error", "Bootstrap", message,
                buildErrorReport("Bootstrap", message, null), false);
    }

    private void showFailureReport(String title, String stage, String message,
            String report, boolean canRetry) {
        pendingLogName = "Crash3-error-" + System.currentTimeMillis() + ".txt";
        pendingLogText = report;
        try {
            File privateReport = new File(gameRoot, pendingLogName);
            try (FileOutputStream output = new FileOutputStream(privateReport)) {
                output.write(report.getBytes(StandardCharsets.UTF_8));
                output.getFD().sync();
            }
        } catch (Exception ignored) { }
        String savedAt = exportFailureReport(pendingLogName, report);

        TextView details = new TextView(this);
        details.setText("Stage: " + stage + "\n\n" + message + "\n\n" + (savedAt == null
                ? "The report is available to copy. Saving to Downloads may require storage permission."
                : "Log saved: " + savedAt));
        details.setTextIsSelectable(true);
        details.setPadding(24, 16, 24, 16);
        ScrollView scroll = new ScrollView(this);
        scroll.addView(details);
        AlertDialog.Builder dialog = new AlertDialog.Builder(this)
                .setTitle(title)
                .setView(scroll)
                .setPositiveButton("Copy log", (d, which) -> copyFailureReport())
                .setNeutralButton("Save to Downloads", (d, which) -> requestLogExport())
                .setCancelable(false);
        if (canRetry) dialog.setNegativeButton("Retry", (d, which) -> continueBootstrap());
        else dialog.setNegativeButton("Exit", (d, which) -> finish());
        dialog.show();
        if (savedAt == null && Build.VERSION.SDK_INT >= 23 && Build.VERSION.SDK_INT < 29) {
            requestLogExport();
        }
    }

    private String buildErrorReport(String stage, String message, Throwable error) {
        StringBuilder report = new StringBuilder(4096);
        report.append("PAVO CRASH 3 ERROR REPORT\n")
                .append("Time: ").append(new java.util.Date().toString()).append('\n')
                .append("Stage: ").append(stage).append('\n')
                .append("Android: ").append(Build.VERSION.RELEASE).append(" (API ")
                .append(Build.VERSION.SDK_INT).append(")\n")
                .append("Device: ").append(Build.MANUFACTURER).append(' ').append(Build.MODEL).append('\n')
                .append("ABI: ").append(Build.CPU_ABI).append('\n')
                .append("App: com.pavo.crash3\n\n")
                .append("ERROR\n-----\n").append(message).append("\n\n");
        if (error != null) {
            report.append("STACK TRACE\n-----------\n").append(stackTrace(error)).append('\n');
        }
        appendFileSummary(report, "Game configuration", new File(gameRoot, "game.toml"));
        appendFileSummary(report, "BIOS", new File(gameRoot, BIOS_RELATIVE_PATH));
        appendFileSummary(report, "Crash 3 CUE", new File(new File(gameRoot, "disc"), DISC_CUE_NAME));
        appendLogTail(report, "Native runtime log", new File(gameRoot, RUNTIME_LOG_NAME));
        appendLogTail(report, "Native crash-handler report", new File(gameRoot, CRASH_REPORT_NAME));
        report.append("\nBIOS and disc contents are not included in this report.\n");
        return report.toString();
    }

    private void appendLogTail(StringBuilder report, String label, File file) {
        report.append("\n").append(label).append("\n");
        report.append("--------------------\n");
        report.append(readTail(file)).append('\n');
    }

    private void appendFileSummary(StringBuilder report, String label, File file) {
        report.append(label).append(": exists=").append(file.isFile())
                .append(", bytes=").append(file.isFile() ? file.length() : 0).append('\n');
    }

    private static String stackTrace(Throwable error) {
        StringWriter writer = new StringWriter();
        error.printStackTrace(new PrintWriter(writer));
        return writer.toString();
    }

    private String exportFailureReport(String fileName, String report) {
        try {
            if (Build.VERSION.SDK_INT >= 29) {
                ContentValues values = new ContentValues();
                values.put(MediaStore.Downloads.DISPLAY_NAME, fileName);
                values.put(MediaStore.Downloads.MIME_TYPE, "text/plain");
                values.put(MediaStore.Downloads.RELATIVE_PATH, Environment.DIRECTORY_DOWNLOADS);
                Uri uri = getContentResolver().insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, values);
                if (uri == null) return null;
                try (java.io.OutputStream output = getContentResolver().openOutputStream(uri, "w")) {
                    if (output == null) throw new IllegalStateException("Downloads output stream unavailable");
                    output.write(report.getBytes(StandardCharsets.UTF_8));
                    output.flush();
                }
                return "Downloads/" + fileName;
            }
            if (Build.VERSION.SDK_INT >= 23
                    && checkSelfPermission(Manifest.permission.WRITE_EXTERNAL_STORAGE)
                    != PackageManager.PERMISSION_GRANTED) return null;
            File downloads = Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_DOWNLOADS);
            if (!downloads.isDirectory() && !downloads.mkdirs()) return null;
            File target = new File(downloads, fileName);
            try (FileOutputStream output = new FileOutputStream(target)) {
                output.write(report.getBytes(StandardCharsets.UTF_8));
                output.getFD().sync();
            }
            return target.getAbsolutePath();
        } catch (Exception ignored) {
            return null;
        }
    }

    private void requestLogExport() {
        if (pendingLogText == null || pendingLogName == null) return;
        if (Build.VERSION.SDK_INT >= 23 && Build.VERSION.SDK_INT < 29
                && checkSelfPermission(Manifest.permission.WRITE_EXTERNAL_STORAGE)
                != PackageManager.PERMISSION_GRANTED) {
            requestPermissions(new String[]{Manifest.permission.WRITE_EXTERNAL_STORAGE}, REQUEST_LOG_STORAGE);
            return;
        }
        String path = exportFailureReport(pendingLogName, pendingLogText);
        Toast.makeText(this, path == null ? "Could not save the log. Use Copy log instead."
                : "Error log saved to Downloads", Toast.LENGTH_LONG).show();
    }

    @Override
    public void onRequestPermissionsResult(int requestCode, String[] permissions, int[] grantResults) {
        if (requestCode == REQUEST_LOG_STORAGE) {
            if (grantResults.length > 0 && grantResults[0] == PackageManager.PERMISSION_GRANTED) {
                requestLogExport();
            } else {
                Toast.makeText(this, "Storage permission denied. You can still copy the log.",
                        Toast.LENGTH_LONG).show();
            }
        }
    }

    private void copyFailureReport() {
        if (pendingLogText == null) return;
        ClipboardManager clipboard = (ClipboardManager) getSystemService(CLIPBOARD_SERVICE);
        if (clipboard != null) {
            clipboard.setPrimaryClip(ClipData.newPlainText("Crash 3 error log", pendingLogText));
            Toast.makeText(this, "Error log copied", Toast.LENGTH_LONG).show();
        }
    }
}
