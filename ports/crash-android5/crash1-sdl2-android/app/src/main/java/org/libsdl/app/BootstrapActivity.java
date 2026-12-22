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
import android.os.SystemClock;
import android.provider.OpenableColumns;

import java.io.BufferedReader;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.OutputStreamWriter;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.Locale;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** Imports the user's own disc and runs the pinned PS1 tools on the phone. */
public final class BootstrapActivity extends Activity {
    private static final int REQUEST_DISC = 42;
    private static final String BIN_NAME = "Crash Bandicoot (USA).bin";
    private static final String CUE_NAME = "Crash Bandicoot (USA).cue";
    private static final String BOOT_EXE_NAME = BIN_NAME + ".boot.exe";
    private static final String TOOL_VERSION = "ps1recomp-49c4a516-armv7-api22-v1";
    private static final Pattern CUE_FILE = Pattern.compile(
        "(?im)^\\s*FILE\\s+(?:\\\"([^\\\"]+)\\\"|([^\\s]+))\\s+(?:BINARY|MOTOROLA|WAVE)\\b"
    );

    private File gameRoot;
    private File discDirectory;
    private File toolsDirectory;
    private boolean pickerActive;

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        gameRoot = new File(new File(getFilesDir(), "Pavo"), "Crash1");
        discDirectory = new File(gameRoot, "disc");
        toolsDirectory = new File(getFilesDir(), "crash1-tools");
        if (!gameRoot.isDirectory() && !gameRoot.mkdirs()) {
            showFatal("Could not create private Crash 1 storage.");
            return;
        }
        if (!stageTools()) {
            showFatal("The ARMv7 analyzer/recompiler tools are missing or could not be prepared.");
            return;
        }
        continueBootstrap();
    }

    private boolean stageTools() {
        File marker = new File(toolsDirectory, "TOOL-VERSION.txt");
        if (marker.isFile()) {
            try (BufferedReader reader = new BufferedReader(new InputStreamReader(
                    new FileInputStream(marker), StandardCharsets.UTF_8))) {
                if (TOOL_VERSION.equals(reader.readLine()) &&
                        new File(toolsDirectory, "ps1Analyzer").canExecute() &&
                        new File(toolsDirectory, "ps1Recomp").canExecute() &&
                        new File(toolsDirectory, "data/psyq_signatures.toml").length() > 0 &&
                        new File(toolsDirectory, "data/psyq_metadata.toml").length() > 0) return true;
            } catch (Exception ignored) { }
        }

        File staging = new File(getFilesDir(), "crash1-tools.importing");
        deleteTree(staging);
        File data = new File(staging, "data");
        if (!data.mkdirs()) return false;
        try {
            copyAsset("tools/ps1Analyzer", new File(staging, "ps1Analyzer"));
            copyAsset("tools/ps1Recomp", new File(staging, "ps1Recomp"));
            copyAsset("tools/data/psyq_signatures.toml", new File(data, "psyq_signatures.toml"));
            copyAsset("tools/data/psyq_metadata.toml", new File(data, "psyq_metadata.toml"));
            File version = new File(staging, "TOOL-VERSION.txt");
            try (OutputStreamWriter writer = new OutputStreamWriter(
                    new FileOutputStream(version), StandardCharsets.UTF_8)) {
                writer.write(TOOL_VERSION);
                writer.write("\n");
            }
            File analyzer = new File(staging, "ps1Analyzer");
            File recomp = new File(staging, "ps1Recomp");
            if (!analyzer.setExecutable(true, true) || !recomp.setExecutable(true, true) ||
                    !analyzer.canExecute() || !recomp.canExecute()) {
                deleteTree(staging);
                return false;
            }
        } catch (Exception error) {
            deleteTree(staging);
            return false;
        }

        File backup = new File(getFilesDir(), "crash1-tools.previous");
        deleteTree(backup);
        if (toolsDirectory.exists() && !toolsDirectory.renameTo(backup)) {
            deleteTree(staging);
            return false;
        }
        if (!staging.renameTo(toolsDirectory)) {
            if (backup.exists()) backup.renameTo(toolsDirectory);
            deleteTree(staging);
            return false;
        }
        deleteTree(backup);
        return true;
    }

    private void copyAsset(String asset, File target) throws Exception {
        File parent = target.getParentFile();
        if (parent != null && !parent.isDirectory() && !parent.mkdirs()) {
            throw new IllegalStateException("Could not create tool directory.");
        }
        try (InputStream input = getAssets().open(asset);
             FileOutputStream output = new FileOutputStream(target)) {
            byte[] buffer = new byte[65536];
            int count;
            while ((count = input.read(buffer)) != -1) output.write(buffer, 0, count);
            output.getFD().sync();
        }
    }

    private void continueBootstrap() {
        if (!discReady()) {
            chooseDisc();
        } else if (!generatedReady()) {
            new RecompileTask().execute();
        } else {
            showCompilerPending();
        }
    }

    private void chooseDisc() {
        if (pickerActive) return;
        new AlertDialog.Builder(this)
            .setTitle("Select your Crash 1 disc")
            .setMessage("Choose your own BIN, matching CUE, and every track file referenced by the CUE. The app will analyze the BIN and generate the C++ on this phone. No game data is included in the APK.")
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
                .setMessage("Select the BIN, matching CUE, and all referenced track files to continue.")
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

        @Override protected void onPreExecute() {
            progress = new ProgressDialog(BootstrapActivity.this);
            progress.setMessage("Copying and validating your BIN/CUE…");
            progress.setCancelable(false);
            progress.show();
        }

        @Override protected String doInBackground(Void... ignored) {
            try { return importDisc(uris); }
            catch (Exception error) {
                return error.getMessage() == null ? error.toString() : error.getMessage();
            }
        }

        @Override protected void onPostExecute(String error) {
            if (progress != null) progress.dismiss();
            if (error != null) {
                new AlertDialog.Builder(BootstrapActivity.this)
                    .setTitle("Import failed")
                    .setMessage(error)
                    .setPositiveButton("Retry", (dialog, which) -> chooseDisc())
                    .setNegativeButton("Exit", (dialog, which) -> finish())
                    .show();
            } else {
                new RecompileTask().execute();
            }
        }
    }

    private String importDisc(ArrayList<Uri> uris) throws Exception {
        File staging = new File(gameRoot, "disc.importing");
        deleteTree(staging);
        if (!staging.mkdirs()) return "Could not create temporary private disc storage.";

        Uri cueUri = null;
        Uri binUri = null;
        String originalBinName = null;
        HashSet<String> names = new HashSet<>();
        for (Uri uri : uris) {
            String name = displayName(uri);
            if (name == null || name.length() == 0 || name.contains("/") ||
                    name.contains("\\") || name.equals("..")) {
                deleteTree(staging);
                return "The document provider returned an unsafe file name.";
            }
            if (!names.add(name.toLowerCase(Locale.ROOT))) {
                deleteTree(staging);
                return "Two selected files have the same name; rename them before importing.";
            }
            String lower = name.toLowerCase(Locale.ROOT);
            if (lower.endsWith(".cue")) {
                if (cueUri != null) { deleteTree(staging); return "Select exactly one CUE file."; }
                cueUri = uri;
            } else if (lower.endsWith(".bin")) {
                if (binUri != null) { deleteTree(staging); return "Select exactly one BIN file."; }
                binUri = uri;
                originalBinName = name;
            }
        }
        if (cueUri == null || binUri == null) {
            deleteTree(staging);
            return "Select one BIN and its matching CUE file.";
        }

        for (Uri uri : uris) {
            String name = displayName(uri);
            String lower = name.toLowerCase(Locale.ROOT);
            if (lower.endsWith(".cue")) continue;
            File target = new File(staging, lower.endsWith(".bin") ? BIN_NAME : name);
            copyUri(uri, target);
        }
        String cueText = readDocument(cueUri);
        String rewrittenCue = rewriteCueBinReference(cueText, originalBinName);
        File cue = new File(staging, CUE_NAME);
        try (OutputStreamWriter writer = new OutputStreamWriter(
                new FileOutputStream(cue), StandardCharsets.UTF_8)) {
            writer.write(rewrittenCue);
        }
        if (!discReady(staging)) {
            deleteTree(staging);
            return "The CUE references a track that was not selected. Select the BIN, CUE, and every referenced track together.";
        }

        File backup = new File(gameRoot, "disc.previous");
        deleteTree(backup);
        if (discDirectory.exists() && !discDirectory.renameTo(backup)) {
            deleteTree(staging);
            return "Could not safely replace the previously imported disc.";
        }
        if (!staging.renameTo(discDirectory)) {
            if (backup.exists()) backup.renameTo(discDirectory);
            deleteTree(staging);
            return "Could not finish moving the imported disc into private storage.";
        }
        deleteTree(backup);
        deleteTree(new File(gameRoot, "generated"));
        new File(gameRoot, "game.toml").delete();
        return null;
    }

    private String rewriteCueBinReference(String cueText, String originalBinName) throws Exception {
        StringBuilder output = new StringBuilder();
        String[] lines = cueText.split("\\r?\\n", -1);
        int references = 0;
        for (String line : lines) {
            Matcher match = CUE_FILE.matcher(line);
            if (match.find()) {
                String reference = match.group(1) != null ? match.group(1) : match.group(2);
                if (reference.contains("/") || reference.contains("\\") || reference.equals("..")) {
                    throw new IllegalArgumentException("CUE track paths must be file names in the selected folder.");
                }
                if (reference.equalsIgnoreCase(originalBinName)) {
                    int start = match.group(1) != null ? match.start(1) : match.start(2);
                    int end = match.group(1) != null ? match.end(1) : match.end(2);
                    line = line.substring(0, start) + BIN_NAME + line.substring(end);
                    references++;
                }
            }
            output.append(line).append('\n');
        }
        if (references != 1) throw new IllegalArgumentException("The CUE does not reference the selected BIN exactly once.");
        return output.toString();
    }

    private final class RecompileTask extends AsyncTask<Void, Void, String> {
        private ProgressDialog progress;
        @Override protected void onPreExecute() {
            progress = new ProgressDialog(BootstrapActivity.this);
            progress.setMessage("Analyzing the disc and generating C++ on this phone…");
            progress.setCancelable(false);
            progress.show();
        }

        @Override protected String doInBackground(Void... ignored) {
            try { return runOnDeviceRecompiler(); }
            catch (Exception error) {
                return error.getMessage() == null ? error.toString() : error.getMessage();
            }
        }

        @Override protected void onPostExecute(String error) {
            if (progress != null) progress.dismiss();
            if (error != null) {
                new AlertDialog.Builder(BootstrapActivity.this)
                    .setTitle("On-device generation failed")
                    .setMessage(error)
                    .setPositiveButton("Retry", (dialog, which) -> new RecompileTask().execute())
                    .setNegativeButton("Exit", (dialog, which) -> finish())
                    .show();
            } else {
                showCompilerPending();
            }
        }
    }

    private String runOnDeviceRecompiler() throws Exception {
        File staging = new File(gameRoot, "generated.importing");
        deleteTree(staging);
        if (!staging.mkdirs()) return "Could not create the private generation directory.";
        File analyzerToml = new File(staging, "crash_recomp.toml");
        File analyzerLog = new File(staging, "analyzer.log");
        File gameConfig = new File(staging, "game.toml");
        File generatedCpp = new File(staging, "recompiled_out.cpp");

        File analyzer = new File(toolsDirectory, "ps1Analyzer");
        File recomp = new File(toolsDirectory, "ps1Recomp");
        File bin = new File(discDirectory, BIN_NAME);
        if (!bin.isFile() || bin.length() == 0) return "The imported BIN is missing or empty.";
        if (gameRoot.getUsableSpace() < bin.length() + (128L * 1024L * 1024L))
            return "There is not enough free private storage to analyze this disc safely. Free at least another 128 MB and retry.";

        int analyzerExit = runTool(analyzer, new String[]{bin.getAbsolutePath(), analyzerToml.getAbsolutePath()}, analyzerLog);
        if (analyzerExit != 0) return "ps1Analyzer failed (exit " + analyzerExit + "). Log: " + analyzerLog.getAbsolutePath();
        String analyzerOutput = readText(analyzerLog);
        if (!analyzerOutput.contains("SCUS_949.00"))
            return "The selected image does not identify itself as Crash Bandicoot 1 USA (SCUS-94900).";
        File boot = new File(discDirectory, BOOT_EXE_NAME);
        if (!boot.isFile() || boot.length() == 0) return "The analyzer did not extract a valid boot executable from the selected BIN.";

        rewriteGameConfig(analyzerToml, gameConfig);
        File recompLog = new File(staging, "recompiler.log");
        int recompExit = runTool(recomp, new String[]{gameConfig.getAbsolutePath(), generatedCpp.getAbsolutePath()}, recompLog);
        if (recompExit != 0) return "ps1Recomp failed (exit " + recompExit + "). Log: " + recompLog.getAbsolutePath();
        if (!generatedCpp.isFile() || generatedCpp.length() < 1024) return "The recompiler output is missing or unexpectedly small.";
        try (OutputStreamWriter writer = new OutputStreamWriter(
                new FileOutputStream(new File(staging, "TOOL-VERSION.txt")), StandardCharsets.UTF_8)) {
            writer.write(TOOL_VERSION);
            writer.write("\n");
        }

        File old = new File(gameRoot, "generated");
        File backup = new File(gameRoot, "generated.previous");
        deleteTree(backup);
        if (old.exists() && !old.renameTo(backup)) {
            deleteTree(staging);
            return "Could not safely replace the previous generated build.";
        }
        if (!staging.renameTo(old)) {
            if (backup.exists()) backup.renameTo(old);
            deleteTree(staging);
            return "Could not commit the generated C++ output.";
        }
        File configTarget = new File(gameRoot, "game.toml");
        File configTemp = new File(gameRoot, "game.toml.importing");
        File configBackup = new File(gameRoot, "game.toml.previous");
        deleteTree(configBackup);
        copyFile(new File(old, "game.toml"), configTemp);
        if (configTarget.exists() && !configTarget.renameTo(configBackup)) {
            deleteTree(configTemp);
            deleteTree(old);
            if (backup.exists()) backup.renameTo(old);
            return "Could not preserve the previous private game configuration.";
        }
        if (!configTemp.renameTo(configTarget)) {
            if (configBackup.exists()) configBackup.renameTo(configTarget);
            deleteTree(old);
            if (backup.exists()) backup.renameTo(old);
            return "Could not finish writing the private game configuration.";
        }
        deleteTree(configBackup);
        deleteTree(backup);
        return null;
    }

    private int runTool(File executable, String[] arguments, File log) throws Exception {
        if (!executable.isFile() || !executable.canExecute()) {
            throw new IllegalStateException("The on-device tool is not executable: " + executable.getName());
        }
        ArrayList<String> command = new ArrayList<>();
        command.add(executable.getAbsolutePath());
        for (String argument : arguments) command.add(argument);
        ProcessBuilder builder = new ProcessBuilder(command);
        builder.directory(gameRoot);
        builder.redirectErrorStream(true);
        builder.redirectOutput(log);
        builder.environment().put("PS1RECOMP_DATA_DIR", new File(toolsDirectory, "data").getAbsolutePath());
        builder.environment().put("LD_LIBRARY_PATH", getApplicationInfo().nativeLibraryDir);
        Process process = builder.start();
        long deadline = SystemClock.elapsedRealtime() + (30L * 60L * 1000L);
        while (SystemClock.elapsedRealtime() < deadline) {
            try { return process.exitValue(); }
            catch (IllegalThreadStateException stillRunning) { Thread.sleep(250L); }
        }
        process.destroy();
        return 124;
    }

    private void rewriteGameConfig(File source, File destination) throws Exception {
        String text;
        try (InputStream input = new FileInputStream(source);
             java.io.ByteArrayOutputStream bytes = new java.io.ByteArrayOutputStream()) {
            byte[] buffer = new byte[32768];
            int count;
            while ((count = input.read(buffer)) != -1) bytes.write(buffer, 0, count);
            text = new String(bytes.toByteArray(), StandardCharsets.UTF_8);
        }
        StringBuilder output = new StringBuilder();
        String section = "";
        boolean binaryPath = false;
        boolean hasDisc = false;
        boolean exePath = false;
        boolean cuePath = false;
        String[] lines = text.split("\\r?\\n", -1);
        for (String line : lines) {
            String trimmed = line.trim();
            if (trimmed.startsWith("[") && trimmed.endsWith("]")) {
                section = trimmed.substring(1, trimmed.length() - 1).trim();
                if ("disc".equals(section)) hasDisc = true;
            } else if ("binary".equals(section) && trimmed.matches("path\\s*=.*")) {
                if (binaryPath) throw new IllegalArgumentException("Analyzer TOML contains duplicate binary.path keys.");
                line = "path = \"disc/" + BOOT_EXE_NAME + "\"";
                binaryPath = true;
            } else if ("disc".equals(section) && trimmed.matches("exe_path\\s*=.*")) {
                line = "exe_path = \"disc/" + BOOT_EXE_NAME + "\"";
                exePath = true;
            } else if ("disc".equals(section) && trimmed.matches("cue_path\\s*=.*")) {
                line = "cue_path = \"disc/" + CUE_NAME + "\"";
                cuePath = true;
            }
            output.append(line).append('\n');
        }
        if (!binaryPath) throw new IllegalArgumentException("Analyzer TOML did not contain [binary].path.");
        if (hasDisc && (!exePath || !cuePath)) throw new IllegalArgumentException("Analyzer TOML contains an incomplete [disc] table.");
        if (!hasDisc) {
            output.append("\n[disc]\n");
            output.append("exe_path = \"disc/").append(BOOT_EXE_NAME).append("\"\n");
            output.append("cue_path = \"disc/").append(CUE_NAME).append("\"\n");
        }
        try (OutputStreamWriter writer = new OutputStreamWriter(
                new FileOutputStream(destination), StandardCharsets.UTF_8)) {
            writer.write(output.toString());
        }
    }

    private boolean generatedReady() {
        File cpp = new File(new File(gameRoot, "generated"), "recompiled_out.cpp");
        File config = new File(gameRoot, "game.toml");
        File boot = new File(discDirectory, BOOT_EXE_NAME);
        File marker = new File(new File(gameRoot, "generated"), "TOOL-VERSION.txt");
        boolean toolVersionMatches = false;
        try (BufferedReader reader = new BufferedReader(new InputStreamReader(
                new FileInputStream(marker), StandardCharsets.UTF_8))) {
            toolVersionMatches = TOOL_VERSION.equals(reader.readLine());
        } catch (Exception ignored) { }
        return cpp.isFile() && cpp.length() >= 1024 && config.isFile() && config.length() > 0 &&
                boot.isFile() && boot.length() > 0 && toolVersionMatches;
    }

    private boolean discReady() { return discReady(discDirectory); }

    private boolean discReady(File directory) {
        File cue = new File(directory, CUE_NAME);
        File bin = new File(directory, BIN_NAME);
        if (!cue.isFile() || cue.length() == 0 || !bin.isFile() || bin.length() == 0) return false;
        try (BufferedReader reader = new BufferedReader(new InputStreamReader(
                new FileInputStream(cue), StandardCharsets.UTF_8))) {
            String line;
            boolean foundTrack = false;
            boolean foundBin = false;
            while ((line = reader.readLine()) != null) {
                Matcher match = CUE_FILE.matcher(line);
                if (match.find()) {
                    foundTrack = true;
                    String track = match.group(1) != null ? match.group(1) : match.group(2);
                    if (track.contains("/") || track.contains("\\") || track.equals("..")) return false;
                    if (!new File(directory, track).isFile()) return false;
                    if (track.equalsIgnoreCase(BIN_NAME)) foundBin = true;
                }
            }
            return foundTrack && foundBin;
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

    private String readDocument(Uri uri) throws Exception {
        try (InputStream input = getContentResolver().openInputStream(uri);
             java.io.ByteArrayOutputStream bytes = new java.io.ByteArrayOutputStream()) {
            if (input == null) throw new IllegalStateException("Could not read the selected CUE file.");
            byte[] buffer = new byte[8192];
            int count;
            while ((count = input.read(buffer)) != -1) bytes.write(buffer, 0, count);
            return new String(bytes.toByteArray(), StandardCharsets.UTF_8);
        }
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

    private void copyFile(File source, File destination) throws Exception {
        try (InputStream input = new FileInputStream(source);
             FileOutputStream output = new FileOutputStream(destination)) {
            byte[] buffer = new byte[32768];
            int count;
            while ((count = input.read(buffer)) != -1) output.write(buffer, 0, count);
            output.getFD().sync();
        }
    }

    private void showCompilerPending() {
        File cpp = new File(new File(gameRoot, "generated"), "recompiled_out.cpp");
        String sizeMb = String.format(Locale.US, "%.2f", cpp.length() / (1024.0 * 1024.0));
        new AlertDialog.Builder(this)
            .setTitle("Disc analyzed on this phone")
            .setMessage("ps1Analyzer and ps1Recomp completed locally. Generated C++: " + sizeMb + " MB. The Android ARMv7 C++ compiler/linker and dynamic game-module loader are the next stage, so this build is not launched as a game yet.")
            .setCancelable(false)
            .setPositiveButton("Close", (dialog, which) -> finish())
            .setNegativeButton("Re-select disc", (dialog, which) -> chooseDisc())
            .show();
    }

    private String readText(File file) throws Exception {
        StringBuilder text = new StringBuilder();
        try (BufferedReader reader = new BufferedReader(new InputStreamReader(
                new FileInputStream(file), StandardCharsets.UTF_8))) {
            String line;
            while ((line = reader.readLine()) != null) text.append(line).append('\n');
        }
        return text.toString();
    }

    private void deleteTree(File file) {
        if (file.isDirectory()) {
            File[] children = file.listFiles();
            if (children != null) for (File child : children) deleteTree(child);
        }
        if (file.exists()) file.delete();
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
