package org.libsdl.app;

import android.app.Activity;
import android.app.ActivityManager;
import android.app.AlertDialog;
import android.app.ProgressDialog;
import android.Manifest;
import android.content.ClipboardManager;
import android.content.ContentValues;
import android.content.ClipData;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.database.Cursor;
import android.os.Build;
import android.os.Environment;
import android.net.Uri;
import android.os.AsyncTask;
import android.os.Bundle;
import android.os.SystemClock;
import android.provider.MediaStore;
import android.provider.OpenableColumns;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;

import java.io.BufferedReader;
import java.io.BufferedInputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.OutputStreamWriter;
import java.io.RandomAccessFile;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.Locale;
import java.util.Map;
import java.util.zip.ZipEntry;
import java.util.zip.ZipFile;
import java.util.zip.ZipInputStream;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** Imports the user's own disc and runs the pinned PS1 tools on the phone. */
public final class BootstrapActivity extends Activity {
    private static final int REQUEST_DISC = 42;
    private static final int REQUEST_LOG_STORAGE = 43;
    private static final String BIN_NAME = "Crash Bandicoot (USA).bin";
    private static final String CUE_NAME = "Crash Bandicoot (USA).cue";
    private static final String BOOT_EXE_NAME = BIN_NAME + ".boot.exe";
    private static final String TOOL_VERSION = "ps1recomp-49c4a516-armv7-api22-v1";
    private static final String RUNTIME_CONFIG_VERSION = "crash1-runtime-config-v4";
    private static final String CLANG_VERSION = "llvmorg-20.1.8-ndk28.2.13676358-armv7-api22-elf-only-v4";
    private static final String MODULE_BUILD_VERSION = "pavo-module-v3-cxx20-o0-fmt-header-only-bsymbolic-functions-runtime-fingerprint";
    private static final Pattern CUE_FILE = Pattern.compile(
        "(?im)^\\s*FILE\\s+(?:\\\"([^\\\"]+)\\\"|([^\\s]+))\\s+(?:BINARY|MOTOROLA|WAVE)\\b"
    );

    private File gameRoot;
    private File discDirectory;
    private File toolsDirectory;
    private File compilerDirectory;
    private File operationStateFile;
    private boolean pickerActive;
    private String pendingLogText;
    private String pendingLogName;

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        gameRoot = new File(new File(getFilesDir(), "Pavo"), "Crash1");
        discDirectory = new File(gameRoot, "disc");
        toolsDirectory = new File(getFilesDir(), "crash1-tools");
        compilerDirectory = new File(getFilesDir(), "crash1-compiler");
        operationStateFile = new File(gameRoot, "BUILD-IN-PROGRESS.txt");
        installCrashHandler();
        if (!gameRoot.isDirectory() && !gameRoot.mkdirs()) {
            showFatal("Could not create private Crash 1 storage.");
            return;
        }
        prepareToolsAsync();
    }

    private void setOperationState(String stage) throws Exception {
        writeTextAtomically(operationStateFile,
            stage + "\nStarted: " + new java.util.Date().toString() + "\n");
    }

    private void clearOperationState() {
        if (operationStateFile != null && operationStateFile.exists()) operationStateFile.delete();
    }

    private String readOperationState() {
        try { return readText(operationStateFile).trim(); }
        catch (Exception ignored) { return "Build was running; stage details could not be read."; }
    }

    private boolean stageTools() {
        File backup = new File(getFilesDir(), "crash1-tools.previous");
        if (!recoverDirectorySwap(toolsDirectory, backup)) return false;
        File marker = new File(toolsDirectory, "TOOL-VERSION.txt");
        String expectedMarker;
        try {
            expectedMarker = TOOL_VERSION + "\n"
                    + sha256Asset("tools/ps1Analyzer") + "\n"
                    + sha256Asset("tools/ps1Recomp") + "\n"
                    + sha256Asset("tools/data/psyq_signatures.toml") + "\n"
                    + sha256Asset("tools/data/psyq_metadata.toml") + "\n";
        } catch (Exception error) {
            return false;
        }
        if (marker.isFile()) {
            try {
                if (expectedMarker.equals(readText(marker)) &&
                        new File(toolsDirectory, "ps1Analyzer").canExecute() &&
                        new File(toolsDirectory, "ps1Recomp").canExecute() &&
                        new File(toolsDirectory, "data/psyq_signatures.toml").length() > 0 &&
                        new File(toolsDirectory, "data/psyq_metadata.toml").length() > 0) {
                    deleteTree(backup);
                    return true;
                }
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
            writeTextAtomically(version, expectedMarker);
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
            while ((count = input.read(buffer)) != -1) {
                output.write(buffer, 0, count);
                if (gameRoot.getUsableSpace() < 128L * 1024L * 1024L) {
                    throw new java.io.IOException("Asset staging stopped to preserve 128 MiB for analysis and compilation.");
                }
            }
            output.getFD().sync();
        }
    }

    private void prepareToolsAsync() {
        new AsyncTask<Void, Void, Boolean>() {
            private ProgressDialog progress;

            @Override
            protected void onPreExecute() {
                progress = new ProgressDialog(BootstrapActivity.this);
                progress.setMessage("Preparing bundled Crash 1 tools…");
                progress.setCancelable(false);
                progress.show();
            }

            @Override
            protected Boolean doInBackground(Void... ignored) {
                return stageTools();
            }

            @Override
            protected void onPostExecute(Boolean ready) {
                if (progress != null) progress.dismiss();
                if (isFinishing()) return;
                if (!ready) {
                    showFatal("The ARMv7 analyzer/recompiler tools are missing or could not be prepared.");
                    return;
                }
                continueAfterToolStaging();
            }
        }.executeOnExecutor(AsyncTask.THREAD_POOL_EXECUTOR);
    }

    private void continueAfterToolStaging() {
        if (operationStateFile.isFile()) {
            String interruptedStage = readOperationState();
            showFailure("Previous build was interrupted", "Interrupted operation: " + interruptedStage,
                "Android closed the app while it was working. The saved logs are shown below. "
                    + "Copy the report or save it to Downloads before retrying. The imported disc and "
                    + "completed generated files are preserved.",
                () -> { clearOperationState(); continueBootstrap(); }, true);
            return;
        }
        // SDL_GetPrefPath("Pavo", "Crash1") resolves to files/Pavo/Crash1,
        // which is exactly gameRoot. Keep crash markers and native logs there.
        File runtimeStateFile = new File(gameRoot, "RUNTIME-IN-PROGRESS.txt");
        if (runtimeStateFile.isFile()) {
            File runtimeLogFile = new File(gameRoot, "Crash1-runtime.log");
            String runtimeState = runtimeLogFile.isFile()
                ? readTail(runtimeLogFile) : readTail(runtimeStateFile);
            showFailure("Previous game session was interrupted", "Native Crash 1 runtime",
                "The previous native game session did not shut down normally. Its saved runtime log "
                    + "is included below. Copy the report or save it to Downloads before restarting.\n\n"
                    + runtimeState,
                () -> { deleteTree(runtimeStateFile); startGame(); }, true);
            return;
        }
        continueBootstrap();
    }

    private void continueBootstrap() {
        if (!discReady()) {
            chooseDisc();
        } else {
            new RecompileTask().execute();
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
                deleteTree(new File(gameRoot, "disc.importing"));
                return exceptionDetails(error);
            }
        }

        @Override protected void onPostExecute(String error) {
            if (progress != null) progress.dismiss();
            if (error != null) {
                showFailure("Import failed", "BIN/CUE import", error,
                    () -> chooseDisc(), true);
            } else {
                new RecompileTask().execute();
            }
        }
    }

    private String importDisc(ArrayList<Uri> uris) throws Exception {
        File backup = new File(gameRoot, "disc.previous");
        if (!recoverDirectorySwap(discDirectory, backup)) {
            return "Could not recover the previous imported disc safely.";
        }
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

        long availableBytes = gameRoot.getUsableSpace();
        long selectedBytes = 0L;
        boolean hasUnknownSize = false;
        for (Uri uri : uris) {
            try (Cursor cursor = getContentResolver().query(
                    uri, new String[]{OpenableColumns.SIZE}, null, null, null)) {
                if (cursor == null || !cursor.moveToFirst()) {
                    hasUnknownSize = true;
                    continue;
                }
                int sizeColumn = cursor.getColumnIndex(OpenableColumns.SIZE);
                long size = sizeColumn >= 0 ? cursor.getLong(sizeColumn) : -1L;
                if (size < 0L || size > Long.MAX_VALUE - selectedBytes) {
                    hasUnknownSize = true;
                } else {
                    selectedBytes += size;
                }
            }
        }
        long reserveBytes = 128L * 1024L * 1024L;
        if (availableBytes < reserveBytes || selectedBytes > availableBytes - reserveBytes) {
            deleteTree(staging);
            return "Not enough free private storage to import the selected disc while preserving 128 MiB for analysis and compilation."
                + (hasUnknownSize ? " At least one selected document did not report its size." : "");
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

        deleteTree(backup);
        if (discDirectory.exists() && !discDirectory.renameTo(backup)) {
            deleteTree(staging);
            return "Could not safely replace the previously imported disc.";
        }
        deleteTree(new File(gameRoot, "generated"));
        deleteTree(new File(gameRoot, "generated.previous"));
        new File(gameRoot, "game.toml").delete();
        new File(gameRoot, "game.toml.previous").delete();
        new File(gameRoot, "libcrash1game.so").delete();
        new File(gameRoot, "libcrash1game.so.new").delete();
        new File(gameRoot, "libcrash1game.so.previous").delete();
        new File(gameRoot, "libcrash1game.so.sha256").delete();
        new File(gameRoot, "libcrash1game.so.sha256.new").delete();
        new File(gameRoot, "libcrash1game.so.sha256.previous").delete();
        if (!staging.renameTo(discDirectory)) {
            if (backup.exists()) backup.renameTo(discDirectory);
            deleteTree(staging);
            return "Could not finish moving the imported disc into private storage.";
        }
        deleteTree(backup);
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

    private final class RecompileTask extends AsyncTask<Void, String, String> {
        private ProgressDialog progress;
        @Override protected void onPreExecute() {
            progress = new ProgressDialog(BootstrapActivity.this);
            progress.setMessage("Preparing the on-device build…");
            progress.setCancelable(false);
            progress.show();
        }

        @Override protected String doInBackground(Void... ignored) {
            try {
                if (!generatedReady()) {
                    setOperationState("Analyzing BIN and generating C++");
                    publishProgress("Analyzing the disc and generating C++ on this phone…");
                    String error = runOnDeviceRecompiler();
                    if (error != null) return error;
                }
                if (gameModuleReady()) return null;
                setOperationState("Extracting ARMv7 compiler toolchain");
                publishProgress("Preparing the ARMv7 C++ compiler (first run may take a few minutes)…");
                String error = stageCompilerToolchain();
                if (error != null) return error;
                setOperationState("Compiling and linking native Crash 1 game module");
                publishProgress("Compiling and linking the native Crash 1 module on this phone…");
                return compileGameModule();
            }
            catch (Exception error) {
                return exceptionDetails(error);
            }
        }

        @Override protected void onProgressUpdate(String... messages) {
            if (progress != null && messages.length > 0) progress.setMessage(messages[0]);
        }

        @Override protected void onPostExecute(String error) {
            if (progress != null) progress.dismiss();
            clearOperationState();
            if (error != null) {
                showFailure("On-device build failed", "Disc analysis / C++ compilation", error,
                    () -> new RecompileTask().execute(), true);
            } else {
                startGame();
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
            writer.write(RUNTIME_CONFIG_VERSION);
            writer.write("\n");
            writer.write(sha256File(generatedCpp));
            writer.write("\n");
            writer.write(sha256File(gameConfig));
            writer.write("\n");
        }

        File old = new File(gameRoot, "generated");
        File backup = new File(gameRoot, "generated.previous");
        if (!recoverDirectorySwap(old, backup)) {
            deleteTree(staging);
            return "Could not recover the previous generated build.";
        }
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
        if (!recoverFileSwap(configTarget, configBackup)) {
            deleteTree(old);
            if (backup.exists()) backup.renameTo(old);
            return "Could not recover the previous private game configuration.";
        }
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
        builder.environment().put("PS1RECOMP_DATA_DIR", new File(toolsDirectory, "data").getAbsolutePath());
        builder.environment().put("LD_LIBRARY_PATH", getApplicationInfo().nativeLibraryDir);
        Process process = builder.start();
        Thread outputReader = captureProcessOutput(process, log);
        long deadline = SystemClock.elapsedRealtime() + (30L * 60L * 1000L);
        while (SystemClock.elapsedRealtime() < deadline) {
            try {
                int exitCode = process.exitValue();
                joinProcessOutput(outputReader);
                return exitCode;
            }
            catch (IllegalThreadStateException stillRunning) { Thread.sleep(250L); }
        }
        process.destroy();
        try { process.waitFor(); } catch (InterruptedException interrupted) {
            Thread.currentThread().interrupt();
        }
        joinProcessOutput(outputReader);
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
        // The Android runtime resolves the generated DSO from the SDL private
        // working directory; keep this as a root TOML key before any section.
        output.append("game_module_path = \"libcrash1game.so\"\n");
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
        // Keep Java's on-device rewrite in lockstep with prepare_android_game_config.py:
        // merge missing required keys, preserve unrelated analyzer metadata, and reject
        // conflicting or duplicate Crash-specific values instead of silently booting bad state.
        String rewritten = output.toString();
        rewritten = ensureRequiredTable(rewritten, "memory_init", new String[][] {
            {"0x80055864", "\"0x1F801800\""},
            {"0x80055868", "\"0x1F801801\""},
            {"0x8005586C", "\"0x1F801802\""},
            {"0x80055870", "\"0x1F801803\""}
        });
        rewritten = ensureRequiredTable(rewritten, "bss_mirrors", new String[][] {
            {"cd_sync_byte", "\"0x8005587C\""},
            {"cd_ready_byte", "\"0x8005587D\""},
            {"cd_command_byte", "\"0x800555C1\""}
        });
        rewritten = ensureRequiredTable(rewritten, "timing", new String[][] {
            {"rcnt_tick_addr", "\"0x80034520\""},
            {"rcnt_ticks_per_vblank", "16"},
            {"gpu_env_addr", "\"0x80054A6C\""},
            {"intr_stack_top", "\"0x8005494C\""}
        });
        try (OutputStreamWriter writer = new OutputStreamWriter(
                new FileOutputStream(destination), StandardCharsets.UTF_8)) {
            writer.write(rewritten);
        }
    }

    private static String ensureRequiredTable(String text, String tableName, String[][] required) {
        Pattern headerPattern = Pattern.compile("^\\s*\\[([^\\]]+)\\]\\s*(?:#.*)?$");
        Pattern entryPattern = Pattern.compile("^\\s*\"?([A-Za-z0-9_]+)\"?\\s*=\\s*(.*?)\\s*(?:#.*)?$");
        String[] lines = text.split("\\r?\\n", -1);
        boolean[] found = new boolean[required.length];
        String section = "";
        int headerIndex = -1;
        int insertAt = lines.length;

        for (int i = 0; i < lines.length; i++) {
            String trimmed = lines[i].trim();
            Matcher header = headerPattern.matcher(trimmed);
            if (header.matches()) {
                if (tableName.equals(section) && insertAt == lines.length) insertAt = i;
                String nextSection = header.group(1).trim();
                if (tableName.equals(nextSection)) {
                    if (headerIndex >= 0) {
                        throw new IllegalArgumentException("Analyzer TOML contains duplicate [" + tableName + "] tables.");
                    }
                    headerIndex = i;
                }
                section = nextSection;
                continue;
            }
            if (!tableName.equals(section)) continue;

            Matcher entry = entryPattern.matcher(lines[i]);
            if (!entry.matches()) continue;
            String key = entry.group(1);
            for (int j = 0; j < required.length; j++) {
                if (!required[j][0].equals(key)) continue;
                if (found[j]) {
                    throw new IllegalArgumentException("Analyzer TOML contains duplicate [" + tableName + "]." + key + " keys.");
                }
                found[j] = true;
                if (!required[j][1].equals(entry.group(2).trim())) {
                    throw new IllegalArgumentException("Analyzer TOML [" + tableName + "]." + key + " conflicts with the required Android runtime value.");
                }
            }
        }

        if (headerIndex < 0) {
            StringBuilder appended = new StringBuilder(text);
            if (appended.length() > 0 && appended.charAt(appended.length() - 1) != '\n') appended.append('\n');
            appended.append("\n[").append(tableName).append("]\n");
            appendMissingRequiredEntries(appended, required, found);
            return appended.toString();
        }

        StringBuilder merged = new StringBuilder(text.length() + 256);
        for (int i = 0; i < lines.length; i++) {
            if (i == insertAt) appendMissingRequiredEntries(merged, required, found);
            merged.append(lines[i]);
            if (i < lines.length - 1) merged.append('\n');
        }
        if (insertAt == lines.length) {
            if (merged.length() > 0 && merged.charAt(merged.length() - 1) != '\n') merged.append('\n');
            appendMissingRequiredEntries(merged, required, found);
        }
        return merged.toString();
    }

    private static void appendMissingRequiredEntries(StringBuilder output, String[][] required, boolean[] found) {
        for (int i = 0; i < required.length; i++) {
            if (found[i]) continue;
            String key = required[i][0];
            if (key.startsWith("0x")) key = "\"" + key + "\"";
            output.append(key).append(" = ").append(required[i][1]).append('\n');
        }
    }
    private boolean generatedReady() {
        File generatedDirectory = new File(gameRoot, "generated");
        File generatedBackup = new File(gameRoot, "generated.previous");
        File configBackup = new File(gameRoot, "game.toml.previous");
        File config = new File(gameRoot, "game.toml");
        if (!recoverDirectorySwap(generatedDirectory, generatedBackup)
                || !recoverFileSwap(config, configBackup)) return false;
        File cpp = new File(generatedDirectory, "recompiled_out.cpp");
        File generatedConfig = new File(generatedDirectory, "game.toml");
        File boot = new File(discDirectory, BOOT_EXE_NAME);
        File marker = new File(generatedDirectory, "TOOL-VERSION.txt");
        boolean toolVersionMatches = false;
        boolean configMatches = false;
        try {
            String expectedGeneratedMarker = TOOL_VERSION + "\n" + RUNTIME_CONFIG_VERSION + "\n"
                + sha256File(cpp) + "\n"
                + sha256File(generatedConfig) + "\n";
            toolVersionMatches = marker.isFile() && readText(marker).equals(expectedGeneratedMarker);
        } catch (Exception ignored) { }
        try {
            // The generated directory and root config are committed in two
            // renames. Refuse a mixed pair if Android killed the app between them.
            configMatches = generatedConfig.isFile() && config.isFile()
                    && sha256File(generatedConfig).equals(sha256File(config));
        } catch (Exception ignored) { }
        boolean ready = cpp.isFile() && cpp.length() >= 1024 && config.isFile() && config.length() > 0 &&
                generatedConfig.isFile() && configMatches && boot.isFile() && boot.length() > 0
                && toolVersionMatches;
        if (!ready && (generatedBackup.exists() || configBackup.exists())) {
            if (generatedBackup.exists()) {
                deleteTree(generatedDirectory);
                if (!generatedBackup.renameTo(generatedDirectory)) return false;
            }
            if (configBackup.exists()) {
                deleteTree(config);
                if (!configBackup.renameTo(config)) return false;
            }
            return generatedReady();
        }
        if (ready) {
            deleteTree(generatedBackup);
            deleteTree(configBackup);
        }
        return ready;
    }

    private boolean discReady() {
        File backup = new File(gameRoot, "disc.previous");
        if (!recoverDirectorySwap(discDirectory, backup)) return false;
        boolean ready = discReady(discDirectory);
        if (!ready && backup.exists()) {
            deleteTree(discDirectory);
            if (!backup.renameTo(discDirectory)) return false;
            ready = discReady(discDirectory);
        }
        if (ready) deleteTree(backup);
        return ready;
    }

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
            while ((count = input.read(buffer)) != -1) {
                output.write(buffer, 0, count);
                if (gameRoot.getUsableSpace() < 128L * 1024L * 1024L) {
                    throw new java.io.IOException("Disc import stopped to preserve 128 MiB for analysis and compilation.");
                }
            }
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

    private String stageCompilerToolchain() throws Exception {
        if (!compilerDirectory.exists() && !compilerDirectory.mkdirs()) {
            return "Could not create private compiler storage.";
        }
        File toolchain = new File(compilerDirectory, "toolchain");
        File backup = new File(compilerDirectory, "toolchain.previous");
        if (!recoverDirectorySwap(toolchain, backup)) {
            return "Could not recover the previous compiler installation.";
        }
        File includeTarget = new File(compilerDirectory, "include");
        File includeBackup = new File(compilerDirectory, "include.previous");
        if (!recoverDirectorySwap(includeTarget, includeBackup)) {
            return "Could not recover the previous compiler headers.";
        }
        File compiler = new File(toolchain, "bin/clang++");
        File linker = new File(toolchain, "bin/ld.lld");
        File resource = new File(toolchain, "lib/clang/20/include/stdint.h");
        File sysroot = new File(toolchain, "sysroot/usr/include/c++/v1/vector");
        File headers = new File(compilerDirectory, "include/runtime/ps1_runtime_macros.h");
        File headerMarker = new File(compilerDirectory, "include/BUILD-INFO.txt");
        File moduleWrapper = new File(compilerDirectory, "recomp_game_module.cpp");
        File toolchainInfo = new File(toolchain, "BUILD-INFO.txt");
        File compilerSmokeMarker = new File(compilerDirectory, "COMPILER-SMOKE-OK.txt");
        File archiveMarker = new File(compilerDirectory, "COMPILER-ARCHIVE-SHA256.txt");
        String packagedCompilerSha = readAssetFirstToken("compiler/clang-armv7-api22.zip.sha256");
        String packagedWrapperSha = sha256Asset("compiler/recomp_game_module.cpp");
        String expectedSmokeMarker = CLANG_VERSION + "\n" + runtimeLinkFingerprint();
        if (compiler.isFile() && compiler.canExecute() && linker.isFile() && linker.canExecute()
                && new File(toolchain, "bin/clang").canExecute() && resource.isFile()
                && sysroot.isFile() && headers.isFile() && headerMarker.isFile()
                && toolchainInfo.isFile() && archiveMarker.isFile()
                && readText(archiveMarker).trim().equalsIgnoreCase(packagedCompilerSha)
                && moduleWrapper.isFile() && moduleWrapper.length() > 0
                && sha256File(moduleWrapper).equalsIgnoreCase(packagedWrapperSha)
                && readText(toolchainInfo).contains("llvmorg-20.1.8")
                && readText(headerMarker).equals(CLANG_VERSION + "\n")) {
            String smokeError = null;
            if (!compilerSmokeMarker.isFile()
                    || !readText(compilerSmokeMarker).equals(expectedSmokeMarker)) {
                smokeError = runCompilerSmokeTest();
            }
            if (smokeError == null) {
                deleteTree(backup);
                deleteTree(includeBackup);
            }
            return smokeError;
        }

        deleteTree(compilerSmokeMarker);
        File zip = new File(compilerDirectory, "clang-armv7-api22.zip");
        File zipSha = new File(compilerDirectory, "clang-armv7-api22.zip.sha256");
        copyAsset("compiler/clang-armv7-api22.zip", zip);
        copyAsset("compiler/clang-armv7-api22.zip.sha256", zipSha);
        String expectedSha = readFirstToken(zipSha);
        if (!sha256File(zip).equalsIgnoreCase(expectedSha)) {
            deleteTree(zip);
            deleteTree(zipSha);
            return "The bundled ARMv7 compiler archive failed its SHA-256 check.";
        }

        long expandedBytes = 0L;
        try (ZipFile archive = new ZipFile(zip)) {
            java.util.Enumeration<? extends ZipEntry> entries = archive.entries();
            while (entries.hasMoreElements()) {
                long size = entries.nextElement().getSize();
                if (size > 0) expandedBytes += size;
            }
        }
        long requiredBytes = expandedBytes > 0 ? expandedBytes + (64L * 1024L * 1024L)
            : zip.length() * 6L;
        if (getFilesDir().getUsableSpace() < requiredBytes) {
            return "Not enough free storage to unpack the on-device compiler. Required about "
                + (requiredBytes / (1024L * 1024L)) + " MiB.";
        }

        File staging = new File(compilerDirectory, "toolchain.importing");
        deleteTree(staging);
        if (!staging.mkdirs()) return "Could not create temporary compiler storage.";
        String stagingCanonical = staging.getCanonicalPath();
        String stagingRoot = stagingCanonical + File.separator;
        try (ZipInputStream input = new ZipInputStream(
                new BufferedInputStream(new FileInputStream(zip)))) {
            ZipEntry entry;
            byte[] buffer = new byte[65536];
            while ((entry = input.getNextEntry()) != null) {
                File output = new File(staging, entry.getName());
                String canonicalOutput = output.getCanonicalPath();
                if (!canonicalOutput.equals(stagingCanonical)
                        && !canonicalOutput.startsWith(stagingRoot)) {
                    deleteTree(staging);
                    return "The compiler archive contains an unsafe path.";
                }
                if (canonicalOutput.equals(stagingCanonical)) {
                    input.closeEntry();
                    continue;
                }
                if (entry.isDirectory()) {
                    if (!output.isDirectory() && !output.mkdirs()) {
                        deleteTree(staging);
                        return "Could not create a compiler directory.";
                    }
                } else {
                    File parent = output.getParentFile();
                    if (parent != null && !parent.isDirectory() && !parent.mkdirs()) {
                        deleteTree(staging);
                        return "Could not create a compiler directory.";
                    }
                    try (FileOutputStream stream = new FileOutputStream(output)) {
                        int count;
                        while ((count = input.read(buffer)) != -1) stream.write(buffer, 0, count);
                        stream.getFD().sync();
                    }
                }
                input.closeEntry();
            }
        }

        File stagedCompiler = new File(staging, "bin/clang++");
        File stagedClang = new File(staging, "bin/clang");
        File stagedLinker = new File(staging, "bin/ld.lld");
        File stagedBuiltins = new File(staging, "lib/clang/20/lib/linux/arm/libclang_rt.builtins-arm-android.a");
        File stagedTargetBuiltins = new File(staging,
                "lib/clang/20/lib/armv7a-unknown-linux-android22/libclang_rt.builtins.a");
        File stagedUnwind = new File(staging, "lib/clang/20/lib/linux/arm/libunwind.a");
        File stagedCrt = new File(staging, "sysroot/usr/lib/arm-linux-androideabi/22/crtbegin_so.o");
        File stagedCxx = new File(staging, "sysroot/usr/lib/arm-linux-androideabi/libc++_shared.so");
        if (!stagedCompiler.isFile() || !stagedClang.isFile() || !stagedLinker.isFile()
                || !new File(staging, "BUILD-INFO.txt").isFile()
                || !new File(staging, "sysroot/usr/include/c++/v1/vector").isFile()
                || !new File(staging, "lib/clang/20/include/stdint.h").isFile()
                || !stagedBuiltins.isFile() || !stagedTargetBuiltins.isFile()
                || !stagedUnwind.isFile() || !stagedCrt.isFile() || !stagedCxx.isFile()
                || !readText(new File(staging, "BUILD-INFO.txt")).contains("llvmorg-20.1.8")) {
            deleteTree(staging);
            return "The compiler archive is incomplete or has an unexpected layout.";
        }
        if (!stagedCompiler.setExecutable(true, true) || !stagedClang.setExecutable(true, true)
                || !stagedLinker.setExecutable(true, true)) {
            deleteTree(staging);
            return "Could not mark the ARMv7 compiler binaries executable.";
        }
        deleteTree(backup);
        if (toolchain.exists() && !toolchain.renameTo(backup)) {
            deleteTree(staging);
            return "Could not preserve the previous compiler installation.";
        }
        if (!staging.renameTo(toolchain)) {
            if (backup.exists()) backup.renameTo(toolchain);
            deleteTree(staging);
            return "Could not activate the compiler installation.";
        }
        deleteTree(backup);

        File includeStaging = new File(compilerDirectory, "include.importing");
        deleteTree(includeStaging);
        copyAssetTree("compiler/include", includeStaging);
        if (!new File(includeStaging, "runtime/ps1_runtime_macros.h").isFile()
                || !new File(includeStaging, "runtime/pavo_recomp_api.h").isFile()
                || !new File(includeStaging, "fmt/format.h").isFile()
                || !new File(includeStaging, "SDL2/SDL.h").isFile()) {
            deleteTree(includeStaging);
            return "The runtime, fmt, or SDL2 headers are missing from this APK.";
        }
        writeTextAtomically(new File(includeStaging, "BUILD-INFO.txt"), CLANG_VERSION + "\n");
        deleteTree(includeBackup);
        if (includeTarget.exists() && !includeTarget.renameTo(includeBackup)) {
            deleteTree(includeStaging);
            return "Could not preserve the previous compiler headers.";
        }
        if (!includeStaging.renameTo(includeTarget)) {
            if (includeBackup.exists()) includeBackup.renameTo(includeTarget);
            deleteTree(includeStaging);
            return "Could not activate the compiler headers.";
        }
        deleteTree(includeBackup);
        copyAsset("compiler/recomp_game_module.cpp", moduleWrapper);
        writeTextAtomically(archiveMarker, packagedCompilerSha + "\n");
        deleteTree(zip);
        deleteTree(zipSha);
        return runCompilerSmokeTest();
    }

    private String runCompilerSmokeTest() throws Exception {
        File smokeDirectory = new File(compilerDirectory, "smoke");
        deleteTree(smokeDirectory);
        if (!smokeDirectory.mkdirs()) return "Could not create the private compiler smoke-test directory.";
        File temporary = new File(smokeDirectory, "tmp");
        if (!temporary.mkdirs()) return "Could not create the private compiler temporary directory.";
        File source = new File(smokeDirectory, "smoke.cpp");
        File executable = new File(smokeDirectory, "smoke");
        File compileLog = new File(smokeDirectory, "compile.log");
        File runLog = new File(smokeDirectory, "run.log");
        writeTextAtomically(source, "#include <cstdio>\n#include <vector>\n"
            + "int main() { std::vector<int> v{5, 7, 11}; "
            + "if (v.size() != 3) return 1; "
            + "const char s[] = {80, 65, 86, 79, 45, 65, 80, 73, 50, 50, 45, 51, 0}; "
            + "std::puts(s); return 0; }\n");

        File toolchain = new File(compilerDirectory, "toolchain");
        File sysroot = new File(toolchain, "sysroot");
        File compiler = new File(toolchain, "bin/clang++");
        String runtimePath = new File(sysroot, "usr/lib/arm-linux-androideabi").getAbsolutePath()
            + ":" + getApplicationInfo().nativeLibraryDir + ":/system/lib";
        ArrayList<String> command = new ArrayList<>();
        command.add(compiler.getAbsolutePath());
        command.add("--target=armv7a-linux-androideabi22");
        command.add("--sysroot=" + sysroot.getAbsolutePath());
        command.add("-resource-dir=" + new File(toolchain, "lib/clang/20").getAbsolutePath());
        command.add("-B" + new File(toolchain, "bin").getAbsolutePath());
        command.add("-fuse-ld=lld");
        command.add("-stdlib=libc++");
        command.add("-L" + new File(sysroot, "usr/lib/arm-linux-androideabi/22").getAbsolutePath());
        command.add("-L" + new File(sysroot, "usr/lib/arm-linux-androideabi").getAbsolutePath());
        command.add("-std=c++20");
        command.add("-O0");
        command.add(source.getAbsolutePath());
        command.add("-o");
        command.add(executable.getAbsolutePath());
        ProcessBuilder compileBuilder = new ProcessBuilder(command);
        compileBuilder.directory(smokeDirectory);
        compileBuilder.redirectErrorStream(true);
        compileBuilder.environment().put("LD_LIBRARY_PATH", runtimePath);
        compileBuilder.environment().put("TMPDIR", temporary.getAbsolutePath());
        Process compile = compileBuilder.start();
        Thread compileOutputReader = captureProcessOutput(compile, compileLog);
        long compileDeadline = SystemClock.elapsedRealtime() + 5L * 60L * 1000L;
        boolean compileFinished = false;
        while (SystemClock.elapsedRealtime() < compileDeadline) {
            try { compile.exitValue(); compileFinished = true; break; }
            catch (IllegalThreadStateException stillRunning) { Thread.sleep(200L); }
        }
        if (!compileFinished) {
            compile.destroy();
            try { compile.waitFor(); } catch (InterruptedException interrupted) {
                Thread.currentThread().interrupt();
            }
            joinProcessOutput(compileOutputReader);
            String log = readTail(compileLog);
            deleteTree(smokeDirectory);
            return "The packaged ARMv7 Clang smoke compile timed out.\n" + log;
        }
        joinProcessOutput(compileOutputReader);
        if (compile.exitValue() != 0 || !executable.isFile()
                || !executable.setExecutable(true, true) || !executable.canExecute()
                || !verifyArmElf32(executable)) {
            String log = readTail(compileLog);
            deleteTree(smokeDirectory);
            return "The packaged ARMv7 Clang could not compile/link a C++ smoke program from app-private storage.\n" + log;
        }

        ProcessBuilder runBuilder = new ProcessBuilder(executable.getAbsolutePath());
        runBuilder.directory(smokeDirectory);
        runBuilder.redirectErrorStream(true);
        runBuilder.environment().put("LD_LIBRARY_PATH", runtimePath);
        runBuilder.environment().put("TMPDIR", temporary.getAbsolutePath());
        Process run = runBuilder.start();
        Thread runOutputReader = captureProcessOutput(run, runLog);
        long runDeadline = SystemClock.elapsedRealtime() + 30L * 1000L;
        boolean runFinished = false;
        while (SystemClock.elapsedRealtime() < runDeadline) {
            try { run.exitValue(); runFinished = true; break; }
            catch (IllegalThreadStateException stillRunning) { Thread.sleep(100L); }
        }
        if (!runFinished) {
            run.destroy();
            try { run.waitFor(); } catch (InterruptedException interrupted) {
                Thread.currentThread().interrupt();
            }
        }
        joinProcessOutput(runOutputReader);
        String output = runFinished ? readText(runLog).trim() : "timed out";
        int exit = runFinished ? run.exitValue() : 124;
        deleteTree(smokeDirectory);
        if (exit != 0 || !output.equals("PAVO-API22-3")) {
            return "The app-private ARMv7 C++ smoke executable failed to run (exit " + exit + "): " + output;
        }
        writeTextAtomically(new File(compilerDirectory, "COMPILER-SMOKE-OK.txt"),
            CLANG_VERSION + "\n" + runtimeLinkFingerprint());
        return null;
    }

    private String compileGameModule() throws Exception {
        File source = new File(new File(gameRoot, "generated"), "recompiled_out.cpp");
        File wrapper = new File(compilerDirectory, "recomp_game_module.cpp");
        if (!source.isFile() || source.length() == 0) return "The generated C++ source is missing.";
        if (!wrapper.isFile() || wrapper.length() == 0) return "The generated-game module ABI wrapper is missing.";
        String sourceSha = sha256File(source);
        File module = new File(gameRoot, "libcrash1game.so");
        File marker = new File(gameRoot, "libcrash1game.so.sha256");
        String configPath = new File(gameRoot, "game.toml").getAbsolutePath();
        File config = new File(configPath);
        if (!config.isFile()) return "The generated private game configuration is missing.";
        String expectedInputs = CLANG_VERSION + "\n" + MODULE_BUILD_VERSION + "\n"
            + sourceSha + "\n" + sha256File(config)
            + "\n" + sha256File(wrapper) + "\n" + runtimeLinkFingerprint();
        File backup = new File(gameRoot, "libcrash1game.so.previous");
        File markerTemp = new File(gameRoot, "libcrash1game.so.sha256.new");
        File markerBackup = new File(gameRoot, "libcrash1game.so.sha256.previous");
        if (!recoverModuleSwap(module, marker, backup, markerTemp, markerBackup, expectedInputs)) {
            return "Could not recover the previous game module safely.";
        }
        if (module.isFile() && module.length() > 0 && verifyArmElf32(module)
                && marker.isFile()
                && readText(marker).equals(expectedInputs + sha256File(module) + "\n")) return null;

        File toolchain = new File(compilerDirectory, "toolchain");
        File clang = new File(toolchain, "bin/clang++");
        File sysroot = new File(toolchain, "sysroot");
        File include = new File(compilerDirectory, "include");
        File output = new File(gameRoot, "libcrash1game.so.new");
        File log = new File(gameRoot, "compiler.log");
        File temporary = new File(gameRoot, "tmp");
        File home = new File(gameRoot, "compiler-home");
        deleteTree(temporary);
        deleteTree(home);
        if (!temporary.mkdirs() || !home.mkdirs())
            return "Could not prepare private temporary storage for Clang.";
        ActivityManager activityManager = (ActivityManager) getSystemService(ACTIVITY_SERVICE);
        if (activityManager == null) return "Android memory information is unavailable; refusing an unsafe compiler launch.";
        ActivityManager.MemoryInfo memoryInfo = new ActivityManager.MemoryInfo();
        activityManager.getMemoryInfo(memoryInfo);
        long minimumCompileMemory = 192L * 1024L * 1024L;
        if (memoryInfo.lowMemory || memoryInfo.availMem < minimumCompileMemory) {
            return "Android reports less than 192 MiB of available memory. Close other apps and retry the on-device C++ build.";
        }
        long minimumCompileStorage = 128L * 1024L * 1024L;
        if (gameRoot.getUsableSpace() < minimumCompileStorage) {
            return "Less than 128 MiB of private storage remains for the compiled game module. Free space and retry.";
        }
        deleteTree(output);

        ArrayList<String> command = new ArrayList<>();
        command.add(clang.getAbsolutePath());
        command.add("--target=armv7a-linux-androideabi22");
        command.add("--sysroot=" + sysroot.getAbsolutePath());
        command.add("-resource-dir=" + new File(toolchain, "lib/clang/20").getAbsolutePath());
        command.add("-B" + new File(toolchain, "bin").getAbsolutePath());
        command.add("-fuse-ld=lld");
        command.add("-std=c++20");
        command.add("-DFMT_HEADER_ONLY");
        command.add("-stdlib=libc++");
        // Generated PS1 code is one large translation unit; O0 materially
        // reduces compiler peak memory on 1-GiB Android 5.1 devices.
        command.add("-O0");
        command.add("-g0");
        command.add("-fPIC");
        command.add("-shared");
        command.add("-march=armv7-a");
        command.add("-mthumb");
        command.add("-mfpu=vfpv3-d16");
        command.add("-mfloat-abi=softfp");
        command.add("-I" + include.getAbsolutePath());
        command.add("-I" + new File(include, "SDL2").getAbsolutePath());
        command.add("-L" + getApplicationInfo().nativeLibraryDir);
        command.add("-Wl,-rpath-link," + getApplicationInfo().nativeLibraryDir);
        command.add("-L" + new File(sysroot, "usr/lib/arm-linux-androideabi").getAbsolutePath());
        command.add("-L" + new File(sysroot, "usr/lib/arm-linux-androideabi/22").getAbsolutePath());
        command.add("-Wl,--no-undefined");
        // Generated code exports recomp_dispatch; bind its own calls locally
        // so the host's forwarding symbol cannot interpose and recurse.
        command.add("-Wl,-Bsymbolic-functions");
        command.add("-Wl,-soname,libcrash1game.so");
        command.add("-o");
        command.add(output.getAbsolutePath());
        command.add(source.getAbsolutePath());
        command.add(wrapper.getAbsolutePath());
        command.add("-lmain");
        command.add("-lc++_shared");
        command.add("-ldl");
        command.add("-lm");

        ProcessBuilder builder = new ProcessBuilder(command);
        builder.directory(gameRoot);
        builder.redirectErrorStream(true);
        Map<String, String> environment = builder.environment();
        environment.put("HOME", home.getAbsolutePath());
        environment.put("TMPDIR", temporary.getAbsolutePath());
        environment.put("LD_LIBRARY_PATH", new File(sysroot, "usr/lib/arm-linux-androideabi").getAbsolutePath()
            + ":" + getApplicationInfo().nativeLibraryDir + ":/system/lib");
        environment.put("PATH", new File(toolchain, "bin").getAbsolutePath() + ":/system/bin:/system/xbin");
        Process process = builder.start();
        Thread outputReader = captureProcessOutput(process, log);
        long deadline = SystemClock.elapsedRealtime() + (30L * 60L * 1000L);
        boolean finished = false;
        while (SystemClock.elapsedRealtime() < deadline) {
            try { process.exitValue(); finished = true; break; }
            catch (IllegalThreadStateException stillRunning) { Thread.sleep(500L); }
        }
        if (!finished) {
            process.destroy();
            try { process.waitFor(); } catch (InterruptedException interrupted) {
                Thread.currentThread().interrupt();
            }
            joinProcessOutput(outputReader);
            deleteTree(output);
            return "The on-device C++ compile exceeded 30 minutes.\n" + readTail(log);
        }
        joinProcessOutput(outputReader);
        if (process.exitValue() != 0) {
            deleteTree(output);
            return "Clang++ failed with exit code " + process.exitValue() + ".\n" + readTail(log);
        }
        if (!output.isFile() || output.length() < 65536 || !verifyArmElf32(output)) {
            deleteTree(output);
            return "Clang++ did not produce a valid 32-bit ARM game module.\n" + readTail(log);
        }

        deleteTree(backup);
        deleteTree(markerBackup);
        String finalMarker = expectedInputs + sha256File(output) + "\n";
        writeTextAtomically(markerTemp, finalMarker);
        if (module.exists() && !module.renameTo(backup)) {
            deleteTree(output);
            deleteTree(markerTemp);
            return "Could not preserve the previous game module.";
        }
        if (!output.renameTo(module)) {
            if (backup.exists()) backup.renameTo(module);
            deleteTree(output);
            deleteTree(markerTemp);
            return "Could not activate the newly compiled game module.";
        }
        if (marker.exists() && !marker.renameTo(markerBackup)) {
            deleteTree(module);
            if (backup.exists()) backup.renameTo(module);
            deleteTree(markerTemp);
            return "Could not preserve the previous module marker.";
        }
        if (!markerTemp.renameTo(marker)) {
            if (markerBackup.exists()) markerBackup.renameTo(marker);
            deleteTree(module);
            if (backup.exists()) backup.renameTo(module);
            deleteTree(markerTemp);
            return "Could not finalize the compiled module marker.";
        }
        deleteTree(backup);
        deleteTree(markerBackup);
        return null;
    }

    private boolean gameModuleReady() throws Exception {
        File source = new File(new File(gameRoot, "generated"), "recompiled_out.cpp");
        File wrapper = new File(compilerDirectory, "recomp_game_module.cpp");
        File compilerSmokeMarker = new File(compilerDirectory, "COMPILER-SMOKE-OK.txt");
        File module = new File(gameRoot, "libcrash1game.so");
        File marker = new File(gameRoot, "libcrash1game.so.sha256");
        if (!source.isFile() || !wrapper.isFile() || !compilerSmokeMarker.isFile()
                || !readText(compilerSmokeMarker).equals(CLANG_VERSION + "\n" + runtimeLinkFingerprint())) return false;
        File config = new File(gameRoot, "game.toml");
        if (!config.isFile()) return false;
        String expectedInputs = CLANG_VERSION + "\n" + MODULE_BUILD_VERSION + "\n"
            + sha256File(source) + "\n" + sha256File(config)
            + "\n" + sha256File(wrapper) + "\n" + runtimeLinkFingerprint();
        File backup = new File(gameRoot, "libcrash1game.so.previous");
        File markerTemp = new File(gameRoot, "libcrash1game.so.sha256.new");
        File markerBackup = new File(gameRoot, "libcrash1game.so.sha256.previous");
        if (!recoverModuleSwap(module, marker, backup, markerTemp, markerBackup, expectedInputs)) return false;
        return module.isFile() && module.length() > 0 && verifyArmElf32(module)
                && marker.isFile()
                && readText(marker).equals(expectedInputs + sha256File(module) + "\n");
    }

    private String runtimeLinkFingerprint() throws Exception {
        StringBuilder fingerprint = new StringBuilder();
        String[] libraries = {"libmain.so", "libSDL2.so", "libc++_shared.so"};
        for (String name : libraries) {
            File library = new File(getApplicationInfo().nativeLibraryDir, name);
            if (!library.isFile() || library.length() == 0) {
                throw new IllegalStateException("Required runtime library is missing: " + name);
            }
            fingerprint.append(name).append('=').append(sha256File(library)).append('\n');
        }
        return fingerprint.toString();
    }

    private boolean verifyArmElf32(File file) {
        byte[] header = new byte[20];
        try (InputStream input = new FileInputStream(file)) {
            if (input.read(header) != header.length) return false;
        } catch (Exception error) { return false; }
        return header[0] == 0x7f && header[1] == 'E' && header[2] == 'L' && header[3] == 'F'
            && header[4] == 1 && header[5] == 1
            && (header[16] & 0xff) == 3 && header[17] == 0
            && (header[18] & 0xff) == 40 && (header[19] & 0xff) == 0;
    }

    private String sha256File(File file) throws Exception {
        MessageDigest digest = MessageDigest.getInstance("SHA-256");
        try (InputStream input = new BufferedInputStream(new FileInputStream(file))) {
            byte[] buffer = new byte[65536];
            int count;
            while ((count = input.read(buffer)) != -1) digest.update(buffer, 0, count);
        }
        StringBuilder hex = new StringBuilder();
        for (byte value : digest.digest()) hex.append(String.format(Locale.ROOT, "%02x", value & 0xff));
        return hex.toString();
    }

    private String sha256Asset(String assetPath) throws Exception {
        MessageDigest digest = MessageDigest.getInstance("SHA-256");
        try (InputStream input = getAssets().open(assetPath)) {
            byte[] buffer = new byte[65536];
            int count;
            while ((count = input.read(buffer)) != -1) digest.update(buffer, 0, count);
        }
        StringBuilder result = new StringBuilder(64);
        for (byte value : digest.digest()) result.append(String.format(Locale.ROOT, "%02x", value & 0xff));
        return result.toString();
    }

    private String readAssetFirstToken(String assetPath) throws Exception {
        try (BufferedReader reader = new BufferedReader(new InputStreamReader(
                getAssets().open(assetPath), StandardCharsets.UTF_8))) {
            String line = reader.readLine();
            if (line == null || line.trim().isEmpty())
                throw new IllegalStateException("The packaged compiler checksum is empty.");
            String[] fields = line.trim().split("\\s+");
            return fields[0];
        }
    }

    private String readFirstToken(File file) throws Exception {
        String value = readText(file).trim();
        int space = value.indexOf(' ');
        return space < 0 ? value : value.substring(0, space);
    }

    private void copyAssetTree(String assetPath, File destination) throws Exception {
        String[] children = getAssets().list(assetPath);
        if (children != null && children.length > 0) {
            if (!destination.isDirectory() && !destination.mkdirs()) {
                throw new IllegalStateException("Could not create " + destination.getAbsolutePath());
            }
            for (String child : children) copyAssetTree(assetPath + "/" + child, new File(destination, child));
        } else {
            copyAsset(assetPath, destination);
        }
    }

    private boolean recoverModuleSwap(File module, File marker, File backup,
            File markerTemp, File markerBackup, String expectedInputs) throws Exception {
        if (backup.exists()) {
            if (!markerBackup.exists()) {
                deleteTree(module);
                if (!backup.renameTo(module)) return false;
                deleteTree(markerTemp);
                return true;
            }
            if (module.isFile() && marker.isFile()
                    && readText(marker).equals(expectedInputs + sha256File(module) + "\n")) {
                deleteTree(backup);
                deleteTree(markerBackup);
                deleteTree(markerTemp);
                return true;
            }
            deleteTree(module);
            deleteTree(marker);
            if (!backup.renameTo(module)) return false;
            if (!markerBackup.renameTo(marker)) return false;
            deleteTree(markerTemp);
            return true;
        }
        if (markerBackup.exists()) {
            if (!marker.exists()) {
                if (!markerBackup.renameTo(marker)) return false;
            } else {
                deleteTree(markerBackup);
            }
        }
        deleteTree(markerTemp);
        return true;
    }

    private void writeTextAtomically(File destination, String value) throws Exception {
        File backup = new File(destination.getParentFile(), destination.getName() + ".previous");
        if (backup.exists() && !destination.exists() && !backup.renameTo(destination)) {
            throw new IllegalStateException("Could not recover " + destination.getName());
        }
        if (backup.exists() && destination.exists()) deleteTree(backup);
        File temporary = new File(destination.getParentFile(), destination.getName() + ".writing");
        try (FileOutputStream output = new FileOutputStream(temporary)) {
            output.write(value.getBytes(StandardCharsets.UTF_8));
            output.getFD().sync();
        }
        if (destination.exists() && !destination.renameTo(backup)) {
            deleteTree(temporary);
            throw new IllegalStateException("Could not preserve " + destination.getName());
        }
        if (!temporary.renameTo(destination)) {
            if (backup.exists()) backup.renameTo(destination);
            deleteTree(temporary);
            throw new IllegalStateException("Could not activate " + destination.getName());
        }
        deleteTree(backup);
    }

    private void startGame() {
        try {
            startActivity(new Intent(this, Crash1Activity.class));
            finish();
        } catch (Exception error) {
            showFailure("Could not start Crash 1", "Game launch",
                exceptionDetails(error), () -> new RecompileTask().execute(), true);
        }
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

    private String readTail(File file) {
        if (!file.isFile()) return "Compiler log was not created.";
        try (RandomAccessFile input = new RandomAccessFile(file, "r")) {
            long length = input.length();
            long start = Math.max(0L, length - (24L * 1024L));
            input.seek(start);
            byte[] bytes = new byte[(int) (length - start)];
            input.readFully(bytes);
            return new String(bytes, StandardCharsets.UTF_8);
        } catch (Exception error) {
            return "Could not read compiler log: " + error.getMessage();
        }
    }

    // File-based ProcessBuilder redirection requires API 26. Drain the child
    // pipe ourselves so this bootstrap remains compatible with API 22.
    private Thread captureProcessOutput(final Process process, final File log) {
        Thread reader = new Thread(new Runnable() {
            @Override public void run() {
                FileOutputStream output = null;
                try (InputStream input = process.getInputStream()) {
                    try { output = new FileOutputStream(log); }
                    catch (Exception logUnavailable) { output = null; }
                    byte[] buffer = new byte[8192];
                    int count;
                    long written = 0L;
                    final long maximumLogBytes = 4L * 1024L * 1024L;
                    while ((count = input.read(buffer)) != -1) {
                        if (output != null && written < maximumLogBytes) {
                            try {
                                int keep = (int) Math.min((long) count, maximumLogBytes - written);
                                output.write(buffer, 0, keep);
                                written += keep;
                            } catch (Exception logWriteFailed) {
                                try { output.close(); } catch (Exception ignored) { }
                                output = null;
                            }
                        }
                    }
                } catch (Exception ignored) { }
                finally {
                    if (output != null) {
                        try { output.getFD().sync(); } catch (Exception ignored) { }
                        try { output.close(); } catch (Exception ignored) { }
                    }
                }
            }
        }, "Crash1-process-output");
        reader.setDaemon(true);
        reader.start();
        return reader;
    }

    private void joinProcessOutput(Thread reader) {
        if (reader == null) return;
        try { reader.join(5000L); }
        catch (InterruptedException interrupted) { Thread.currentThread().interrupt(); }
    }

    private boolean recoverDirectorySwap(File target, File backup) {
        return !backup.exists() || target.exists() || backup.renameTo(target);
    }

    private boolean recoverFileSwap(File target, File backup) {
        return !backup.exists() || target.exists() || backup.renameTo(target);
    }

    private void deleteTree(File file) {
        if (file.isDirectory()) {
            File[] children = file.listFiles();
            if (children != null) for (File child : children) deleteTree(child);
        }
        if (file.exists()) file.delete();
    }

    private void showFatal(String message) {
        showFailure("Crash 1 setup error", "Application startup", message,
            () -> finish(), false);
    }

    private void showFailure(String title, String stage, String message,
            Runnable retry, boolean canRetry) {
        String report = buildFailureReport(stage, message);
        String fileName = "Crash1-error-" + System.currentTimeMillis() + ".txt";
        File privateReport = new File(getFilesDir(), fileName);
        try {
            writeTextAtomically(privateReport, report);
        } catch (Exception ignored) { }
        String savedAt = exportFailureReport(fileName, report);
        pendingLogText = report;
        pendingLogName = fileName;

        TextView details = new TextView(this);
        details.setText(message + "\n\n" + (savedAt == null
            ? "The report is available to copy. Saving to Downloads may require storage permission on older Android versions."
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
        if (canRetry) dialog.setNegativeButton("Retry", (d, which) -> retry.run());
        else dialog.setNegativeButton("Exit", (d, which) -> finish());
        dialog.show();
        if (savedAt == null && Build.VERSION.SDK_INT >= 23 && Build.VERSION.SDK_INT < 29) {
            requestLogExport();
        }
    }

    private String buildFailureReport(String stage, String message) {
        StringBuilder report = new StringBuilder(8192);
        report.append("PAVO CRASH 1 ERROR REPORT\n")
            .append("Time: ").append(new java.util.Date().toString()).append('\n')
            .append("Stage: ").append(stage).append('\n')
            .append("Android: ").append(Build.VERSION.RELEASE).append(" (API ")
            .append(Build.VERSION.SDK_INT).append(")\n")
            .append("Device: ").append(Build.MANUFACTURER).append(' ')
            .append(Build.MODEL).append('\n')
            .append("ABI: ").append(Build.CPU_ABI).append('\n')
            .append("App: com.pavo.crash1\n\n")
            .append("ERROR\n------\n").append(message).append("\n\n");
        if (operationStateFile != null && operationStateFile.isFile()) {
            report.append("Last operation state\n--------------------\n")
                .append(readOperationState()).append('\n');
        }
        appendLogFile(report, "Native runtime state",
            new File(gameRoot, "RUNTIME-IN-PROGRESS.txt"));
        appendLogFile(report, "Native runtime output",
            new File(gameRoot, "Crash1-runtime.log"));
        appendLogFile(report, "Analyzer output", new File(new File(gameRoot, "generated"), "analyzer.log"));
        appendLogFile(report, "Analyzer output (current attempt)",
            new File(new File(gameRoot, "generated.importing"), "analyzer.log"));
        appendLogFile(report, "Recompiler output", new File(new File(gameRoot, "generated"), "recompiler.log"));
        appendLogFile(report, "Recompiler output (current attempt)",
            new File(new File(gameRoot, "generated.importing"), "recompiler.log"));
        appendLogFile(report, "Compiler output", new File(gameRoot, "compiler.log"));
        appendLogFile(report, "Compiler smoke output", new File(new File(compilerDirectory, "smoke"), "compile.log"));
        appendLogFile(report, "Compiler smoke run", new File(new File(compilerDirectory, "smoke"), "run.log"));
        report.append("\nDisc contents, BIN/CUE data, and generated game source are not included.\n");
        return report.toString();
    }

    private void appendLogFile(StringBuilder report, String label, File file) {
        if (!file.isFile()) return;
        report.append("\n").append(label).append("\n");
        report.append("--------------------\n");
        report.append(readTail(file)).append('\n');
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
            if (Build.VERSION.SDK_INT >= 23 && checkSelfPermission(Manifest.permission.WRITE_EXTERNAL_STORAGE)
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
        Toast.makeText(this, path == null ? "Could not save the log. Use Copy log instead." :
            "Error log saved to Downloads", Toast.LENGTH_LONG).show();
    }

    @Override
    public void onRequestPermissionsResult(int requestCode, String[] permissions, int[] grantResults) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults);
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
            clipboard.setPrimaryClip(ClipData.newPlainText("Crash 1 error log", pendingLogText));
            Toast.makeText(this, "Error log copied", Toast.LENGTH_SHORT).show();
        }
    }

    private String exceptionDetails(Throwable error) {
        java.io.StringWriter buffer = new java.io.StringWriter();
        java.io.PrintWriter writer = new java.io.PrintWriter(buffer);
        error.printStackTrace(writer);
        writer.flush();
        return buffer.toString();
    }

    private void installCrashHandler() {
        final Thread.UncaughtExceptionHandler previous = Thread.getDefaultUncaughtExceptionHandler();
        Thread.setDefaultUncaughtExceptionHandler(new Thread.UncaughtExceptionHandler() {
            @Override public void uncaughtException(Thread thread, Throwable error) {
                String report = buildFailureReport("Uncaught Java exception on " + thread.getName(),
                    exceptionDetails(error));
                String name = "Crash1-crash-" + System.currentTimeMillis() + ".txt";
                try { writeTextAtomically(new File(getFilesDir(), name), report); }
                catch (Exception ignored) { }
                exportFailureReport(name, report);
                if (previous != null) previous.uncaughtException(thread, error);
            }
        });
    }
}
