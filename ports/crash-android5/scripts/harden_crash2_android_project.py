#!/usr/bin/env python3
"""Apply fail-closed storage and disc-import hardening to the pinned Crash 2 Android tree."""

from pathlib import Path
import sys


def replace_once(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    count = text.count(old)
    if count != 1:
        raise SystemExit(f"{path}: expected one patch anchor, found {count}: {old[:100]!r}")
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


def main() -> None:
    root = Path(sys.argv[1] if len(sys.argv) > 1 else "build/crash2-upstream")
    java = root / "android/app/src/main/java/io/github/crash2recomp"

    disc = java / "DiscImporter.java"
    replace_once(
        disc,
        "import java.util.ArrayList;\nimport java.util.List;\n",
        "import java.util.ArrayList;\nimport java.util.HashSet;\nimport java.util.List;\nimport java.util.Set;\n",
    )
    replace_once(
        disc,
        r'            "(?im)^\\s*FILE\\s+\"([^\"]+)\"\\s+\\S+");',
        r'            "(?im)^\\s*FILE\\s+(?:\"([^\"]+)\"|(\\S+))\\s+\\S+");',
    )
    replace_once(
        disc,
        """        long total = 0;
        List<String> names = new ArrayList<>();
        for (Uri uri : uris) {
            String name = displayName(resolver, uri);
            if (name.isEmpty() || name.contains("/") || name.contains("\\\\")) {
                throw new IllegalArgumentException("unsafe selected filename: " + name);
            }
            names.add(name);
            total += displaySize(resolver, uri);
        }
""",
        """        long total = 0;
        boolean sizeUnknown = false;
        List<String> names = new ArrayList<>();
        Set<String> uniqueNames = new HashSet<>();
        for (Uri uri : uris) {
            String name = displayName(resolver, uri);
            if (name.isEmpty() || name.contains("/") || name.contains("\\\\")) {
                throw new IllegalArgumentException("unsafe selected filename: " + name);
            }
            if (!uniqueNames.add(name.toLowerCase(Locale.ROOT))) {
                throw new IllegalArgumentException("duplicate selected filename: " + name);
            }
            names.add(name);
            long size = displaySize(resolver, uri);
            if (size <= 0) sizeUnknown = true;
            else total += size;
        }
        if (!sizeUnknown && total > 0) {
            long required = total + 3L * 1024 * 1024 * 1024;
            long available = new android.os.StatFs(staged.toString()).getAvailableBytes();
            if (available < required) {
                deleteTree(staged);
                throw new IOException("Free storage must cover the disc plus at least 3 GB for the build.");
            }
        }
""",
    )
    replace_once(
        disc,
        "            String name = fileMatcher.group(1);\n",
        "            String name = fileMatcher.group(1) != null ? fileMatcher.group(1) : fileMatcher.group(2);\n",
    )
    replace_once(
        disc,
        "        return new DiscSelection(cue, tracks, readSerial(tracks.get(0)), hash(tracks), total);\n",
        """        List<Path> hashedFiles = new ArrayList<>();
        hashedFiles.add(cue);
        hashedFiles.addAll(tracks);
        return new DiscSelection(cue, tracks, readSerial(tracks.get(0)), hash(hashedFiles), total);
""",
    )
    replace_once(
        disc,
        """        } catch (AtomicMoveNotSupportedException unsupported) {
            Files.move(source, target);
        }
""",
        """        } catch (AtomicMoveNotSupportedException | UnsupportedOperationException unsupported) {
            Files.move(source, target);
        }
""",
    )
    replace_once(
        disc,
        """                        output.write(buffer, 0, count);
                        copied += count;
""",
        """                        output.write(buffer, 0, count);
                        if (new android.os.StatFs(staged.toString()).getAvailableBytes()
                                < 3L * 1024 * 1024 * 1024) {
                            throw new IOException("Disc import stopped to preserve 3 GB for the on-device build.");
                        }
                        copied += count;
""",
    )
    replace_once(
        disc,
        """    static void installImportedDirectory(Path staged, Path destination) throws IOException {
""",
        """    static String hashImportedDisc(Path entry) throws IOException {
        String name = entry.getFileName().toString().toLowerCase(Locale.ROOT);
        if (name.endsWith(".cue")) return inspectCue(entry).sha256;
        if (name.endsWith(".chd")) {
            List<Path> paths = new ArrayList<>();
            paths.add(entry);
            return hash(paths);
        }
        throw new IllegalArgumentException("unsupported imported disc entry: " + name);
    }

    static void installImportedDirectory(Path staged, Path destination) throws IOException {
""",
    )
    replace_once(
        disc,
        """        Path backup = destination.resolveSibling(destination.getFileName() + ".previous");
        deleteTree(backup);
        if (Files.exists(destination)) move(destination, backup);
""",
        """        Path backup = destination.resolveSibling(destination.getFileName() + ".previous");
        if (Files.exists(backup) && !Files.exists(destination)) move(backup, destination);
        if (Files.exists(backup)) deleteTree(backup);
        if (Files.exists(destination)) move(destination, backup);
""",
    )

    staging = java / "RuntimeStaging.java"
    replace_once(
        staging,
        """    static File ensureStaged(Context context, Progress progress) throws IOException {
        AssetManager assets = context.getAssets();
        String version = readText(assets, "runtime-toolchain/built.txt").trim();
        File files = context.getFilesDir();
        File live = new File(files, "toolchain");
        File marker = new File(live, "built.txt");
        if (marker.isFile()
                && version.equals(new String(Files.readAllBytes(marker.toPath()), StandardCharsets.UTF_8).trim())) {
            return live;
        }

        File staged = new File(files, "toolchain.staging");
        deleteTree(staged);
        if (!staged.mkdirs()) throw new IOException("cannot create toolchain staging directory");
        int[] copied = {0};
        copyTree(assets, "runtime-toolchain", staged, progress, copied);

        File previous = new File(files, "toolchain.previous");
        deleteTree(previous);
        if (live.exists() && !live.renameTo(previous)) {
            throw new IOException("cannot replace the previous toolchain");
        }
        if (!staged.renameTo(live)) {
            previous.renameTo(live);
            throw new IOException("cannot activate the staged toolchain");
        }
        deleteTree(previous);
        return live;
    }

""",
        """    static File ensureStaged(Context context, Progress progress) throws IOException {
        AssetManager assets = context.getAssets();
        String version = readText(assets, "runtime-toolchain/built.txt").trim();
        if (version.isEmpty()) throw new IOException("bundled toolchain version marker is empty");
        File files = context.getFilesDir();
        File live = new File(files, "toolchain");
        File previous = new File(files, "toolchain.previous");
        File rollback = new File(files, "toolchain.rollback");
        File invalid = new File(files, "toolchain.invalid");
        File failed = new File(files, "toolchain.failed");

        if (rollback.exists() && !live.exists() && !rollback.renameTo(live)) {
            throw new IOException("cannot recover the interrupted toolchain swap");
        }
        if (previous.exists() && !live.exists() && !previous.renameTo(live)) {
            throw new IOException("cannot recover the previous toolchain");
        }
        if (!markerMatches(live, version) && markerMatches(rollback, version)) {
            deleteTree(invalid);
            if (live.exists() && !live.renameTo(invalid)) {
                throw new IOException("cannot preserve the incomplete toolchain");
            }
            if (!rollback.renameTo(live)) {
                if (invalid.exists()) invalid.renameTo(live);
                throw new IOException("cannot restore the verified toolchain rollback");
            }
            deleteTree(invalid);
        }
        if (!markerMatches(live, version) && markerMatches(previous, version)) {
            deleteTree(invalid);
            if (live.exists() && !live.renameTo(invalid)) {
                throw new IOException("cannot preserve the incomplete toolchain");
            }
            if (!previous.renameTo(live)) {
                if (invalid.exists()) invalid.renameTo(live);
                throw new IOException("cannot restore the verified previous toolchain");
            }
            deleteTree(invalid);
        }
        if (markerMatches(live, version)) {
            deleteTree(previous);
            deleteTree(rollback);
            deleteTree(invalid);
            deleteTree(failed);
            return live;
        }

        File staged = new File(files, "toolchain.staging");
        deleteTree(staged);
        if (!staged.mkdirs()) throw new IOException("cannot create toolchain staging directory");
        int[] copied = {0};
        try {
            copyTree(assets, "runtime-toolchain", staged, progress, copied);
        } catch (IOException error) {
            try { deleteTree(staged); } catch (IOException ignored) { }
            throw error;
        } catch (RuntimeException error) {
            try { deleteTree(staged); } catch (IOException ignored) { }
            throw error;
        }
        if (!markerMatches(staged, version)) {
            deleteTree(staged);
            throw new IOException("staged toolchain failed its version marker check");
        }

        deleteTree(rollback);
        if (live.exists() && !live.renameTo(rollback)) {
            deleteTree(staged);
            throw new IOException("cannot preserve the previous toolchain");
        }
        if (!staged.renameTo(live)) {
            if (rollback.exists() && !rollback.renameTo(live)) {
                throw new IOException("cannot activate staged toolchain or restore previous toolchain");
            }
            throw new IOException("cannot activate the staged toolchain");
        }
        if (!markerMatches(live, version)) {
            deleteTree(failed);
            if (!live.renameTo(failed)) {
                throw new IOException("new toolchain failed verification and could not be quarantined");
            }
            if (rollback.exists() && !rollback.renameTo(live)) {
                throw new IOException("new toolchain failed verification and rollback could not be restored");
            }
            deleteTree(failed);
            throw new IOException("activated toolchain failed its version marker check");
        }
        deleteTree(rollback);
        deleteTree(previous);
        deleteTree(invalid);
        deleteTree(failed);
        return live;
    }

    private static boolean markerMatches(File directory, String version) {
        File marker = new File(directory, "built.txt");
        if (!marker.isFile()) return false;
        try {
            return version.equals(new String(
                    Files.readAllBytes(marker.toPath()), StandardCharsets.UTF_8).trim());
        } catch (IOException unreadable) {
            return false;
        }
    }

""",
    )

    activity = java / "Crash2SDLActivity.java"
    old_method = """    private void stageBundledBios(File external) {
        try {
            File source = new File(new File(new File(getFilesDir(), "toolchain"),
                    "framework"), "bios/openbios.bin");
            if (!source.isFile()) return;
            File destination = new File(external, "bios/openbios.bin");
            File parent = destination.getParentFile();
            if (!parent.isDirectory() && !parent.mkdirs()) return;
            if (destination.isFile() && destination.length() == source.length()) return;
            File temporary = new File(parent, "openbios.bin.tmp");
            java.io.InputStream input = null;
            java.io.OutputStream output = null;
            try {
                input = new java.io.FileInputStream(source);
                output = new java.io.FileOutputStream(temporary);
                byte[] buffer = new byte[1024 * 1024];
                int count;
                while ((count = input.read(buffer)) >= 0) output.write(buffer, 0, count);
            } finally {
                if (input != null) try { input.close(); } catch (java.io.IOException ignored) {}
                if (output != null) try { output.close(); } catch (java.io.IOException ignored) {}
            }
            if (!temporary.renameTo(destination)) {
                destination.delete();
                temporary.renameTo(destination);
            }
        } catch (Exception ignored) {
            // The runtime prints its own Bundled BIOS Missing diagnostic.
        }
    }
"""
    new_method = """    private void stageBundledBios(File external) {
        try {
            File source = new File(new File(new File(getFilesDir(), "toolchain"),
                    "framework"), "bios/openbios.bin");
            if (!source.isFile()) return;
            File destination = new File(external, "bios/openbios.bin");
            File parent = destination.getParentFile();
            if (!parent.isDirectory() && !parent.mkdirs()) return;
            File backup = new File(parent, "openbios.bin.previous");
            if (backup.exists() && !destination.exists() && !backup.renameTo(destination)) {
                throw new java.io.IOException("cannot recover the previous OpenBIOS file");
            }
            if (backup.exists() && !backup.delete()) {
                throw new java.io.IOException("cannot remove the stale OpenBIOS backup");
            }
            String expectedHash = sha256(source);
            if (destination.isFile() && destination.length() == source.length()
                    && expectedHash.equals(sha256(destination))) return;

            File temporary = new File(parent, "openbios.bin.tmp");
            try (java.io.InputStream input = new java.io.FileInputStream(source);
                 java.io.FileOutputStream output = new java.io.FileOutputStream(temporary)) {
                byte[] buffer = new byte[64 * 1024];
                int count;
                while ((count = input.read(buffer)) >= 0) output.write(buffer, 0, count);
                output.getFD().sync();
            }
            if (temporary.length() != source.length() || !expectedHash.equals(sha256(temporary))) {
                temporary.delete();
                throw new java.io.IOException("staged OpenBIOS failed its size or SHA-256 check");
            }

            boolean hadDestination = destination.isFile();
            if (hadDestination && !destination.renameTo(backup)) {
                temporary.delete();
                throw new java.io.IOException("cannot preserve the previous OpenBIOS file");
            }
            if (!temporary.renameTo(destination)) {
                if (hadDestination) backup.renameTo(destination);
                temporary.delete();
                throw new java.io.IOException("cannot activate the verified OpenBIOS file");
            }
            if (backup.exists()) backup.delete();
        } catch (Exception error) {
            android.util.Log.e("Crash2SDLActivity", "Failed to stage bundled OpenBIOS", error);
        }
    }

    private static String sha256(File file) throws Exception {
        java.security.MessageDigest digest = java.security.MessageDigest.getInstance("SHA-256");
        try (java.io.InputStream input = new java.io.FileInputStream(file)) {
            byte[] buffer = new byte[64 * 1024];
            int count;
            while ((count = input.read(buffer)) >= 0) digest.update(buffer, 0, count);
        }
        char[] hex = "0123456789abcdef".toCharArray();
        StringBuilder result = new StringBuilder(64);
        for (byte value : digest.digest()) {
            int unsigned = value & 0xff;
            result.append(hex[unsigned >>> 4]);
            result.append(hex[unsigned & 0x0f]);
        }
        return result.toString();
    }
"""
    replace_once(activity, old_method, new_method)

    build_service = java / "BuildService.java"
    replace_once(
        build_service,
        """    private void runBuild(String discPath, String discHash) {
""",
        """    private File recoverImportedDisc(File entry, String expectedHash) throws IOException {
        File directory = entry.getParentFile();
        File parent = directory == null ? null : directory.getParentFile();
        if (directory == null || parent == null) {
            throw new IOException("The imported disc path is invalid. Re-import the disc.");
        }
        File backup = new File(parent, directory.getName() + ".previous");
        String currentHash = null;
        try {
            if (entry.isFile()) currentHash = DiscImporter.hashImportedDisc(entry.toPath());
        } catch (Exception ignored) { }
        if (expectedHash.equals(currentHash)) {
            if (backup.exists()) deleteTree(backup.toPath());
            return entry;
        }
        File backupEntry = new File(backup, entry.getName());
        String backupHash = null;
        try {
            if (backupEntry.isFile()) backupHash = DiscImporter.hashImportedDisc(backupEntry.toPath());
        } catch (Exception ignored) { }
        if (expectedHash.equals(backupHash)) {
            File invalid = new File(parent, directory.getName() + ".invalid");
            deleteTree(invalid.toPath());
            if (directory.exists() && !directory.renameTo(invalid)) {
                throw new IOException("Could not preserve the incomplete imported disc.");
            }
            if (!backup.renameTo(directory)) {
                if (invalid.exists()) invalid.renameTo(directory);
                throw new IOException("Could not restore the previous imported disc.");
            }
            deleteTree(invalid.toPath());
            return new File(directory, entry.getName());
        }
        throw new IOException("Imported disc contents changed or are corrupt. Re-import the Crash 2 disc.");
    }

    private void runBuild(String discPath, String discHash) {
""",
    )
    replace_once(
        build_service,
        """            File disc = requireFile(discPath, "Select a valid Crash 2 disc first.");
""",
        """            if (discPath == null || discPath.trim().isEmpty()) {
                throw new IOException("Select a valid Crash 2 disc first.");
            }
            File disc = new File(discPath);
""",
    )
    replace_once(
        build_service,
        """            if (discHash == null || discHash.length() != 64) {
                throw new IOException("The imported disc hash is missing. Import the disc again.");
            }
""",
        """            if (discHash == null || discHash.length() != 64) {
                throw new IOException("The imported disc hash is missing. Import the disc again.");
            }
            disc = recoverImportedDisc(disc, discHash);
""",
    )
    replace_once(
        build_service,
        "    private static final long REQUIRED_FREE_BYTES = 3L * 1024 * 1024 * 1024;\n",
        "    private static final long REQUIRED_FREE_BYTES = 3L * 1024 * 1024 * 1024;\n"
        "    private static final long REQUIRED_INTERNAL_FREE_BYTES = 1L * 1024 * 1024 * 1024;\n",
    )
    replace_once(
        build_service,
        """            if (new StatFs(external.getPath()).getAvailableBytes() < REQUIRED_FREE_BYTES) {
                throw new IOException("At least 3 GB of free space is required to build the game.");
            }

""",
        """            if (new StatFs(external.getPath()).getAvailableBytes() < REQUIRED_FREE_BYTES) {
                throw new IOException("At least 3 GB of free space is required to build the game.");
            }
            if (new StatFs(getFilesDir().getPath()).getAvailableBytes() < REQUIRED_INTERNAL_FREE_BYTES) {
                throw new IOException("At least 1 GB of free internal storage is required for the toolchain and game module.");
            }

""",
    )

    replace_once(
        build_service,
        'appendLog(log, "compile command: " + String.join(" ", args));',
        'appendLog(log, "compile command: " + formatCommand(args));',
    )
    replace_once(
        build_service,
        """    private String[] environment(File nativeDir, File toolchain, String... extra) {
""",
        """    private static String formatCommand(List<String> args) {
        StringBuilder command = new StringBuilder();
        for (String argument : args) {
            if (command.length() > 0) command.append(' ');
            command.append(argument);
        }
        return command.toString();
    }

    private String[] environment(File nativeDir, File toolchain, String... extra) {
""",
    )

    replace_once(
        build_service,
        "import android.os.StatFs;\n",
        "import android.os.StatFs;\nimport android.util.Log;\n",
    )
    replace_once(
        build_service,
        "import java.io.IOException;\n",
        "import java.io.IOException;\nimport java.io.FileOutputStream;\n",
    )
    replace_once(
        build_service,
        "    private volatile boolean cancelled;\n",
        "    private volatile boolean cancelled;\n    private volatile boolean running;\n    private volatile int latestStartId;\n",
    )
    replace_once(
        build_service,
        """        startForeground(NOTIFICATION, notification("Preparing build…"));
        String disc = intent.getStringExtra(EXTRA_DISC);
        String hash = intent.getStringExtra(EXTRA_DISC_SHA256);
        worker.execute(() -> runBuild(disc, hash));
""",
        """        if (running) {
            update("Busy", "A build is already running.", false, false);
            return START_NOT_STICKY;
        }
        cancelled = false;
        running = true;
        startForeground(NOTIFICATION, notification("Preparing build…"));
        String disc = intent.getStringExtra(EXTRA_DISC);
        String hash = intent.getStringExtra(EXTRA_DISC_SHA256);
        worker.execute(() -> runBuild(disc, hash, startId));
""",
    )
    replace_once(
        build_service,
        """    private void runBuild(String discPath, String discHash) {
        try {
            cancelled = false;
""",
        """    private void runBuild(String discPath, String discHash, int startId) {
        try {
""",
    )
    replace_once(
        build_service,
        """            File external = getExternalFilesDir(null);
            if (external == null) throw new IOException("App storage is unavailable.");
""",
        """            File external = getExternalFilesDir(null);
            if (external == null) external = getFilesDir();
""",
    )
    replace_once(
        build_service,
        """            File toolchain = RuntimeStaging.ensureStaged(this,
                    (path, copied) -> update("Prepare", "Unpacking toolchain file " + copied + "…", false, false));
""",
        """            File toolchain = RuntimeStaging.ensureStaged(this, (path, copied) -> {
                if (cancelled) throw new IllegalStateException("Build cancelled during toolchain staging.");
                update("Prepare", "Unpacking toolchain file " + copied + "…", false, false);
            });
""",
    )
    replace_once(
        build_service,
        """            getSharedPreferences("launcher", MODE_PRIVATE).edit()
                    .putString("built_disc_sha256", discHash).apply();
            update("Done", "Build complete. The game is ready to play.", true, true);
""",
        """            getSharedPreferences("launcher", MODE_PRIVATE).edit()
                    .putString("built_disc_sha256", discHash).apply();
            new File(buildRoot, "BUILD-FAILED.txt").delete();
            update("Done", "Build complete. The game is ready to play.", true, true);
""",
    )
    replace_once(
        build_service,
        """            File external = getExternalFilesDir(null);
            if (external != null) {
                appendLog(new File(new File(external, "build"), "build.log"),
                        "build error: " + message);
            }
            update("Stopped", message, true, false);
        } finally {
            stopForeground(true);
            stopSelf();
""",
        """            File external = getExternalFilesDir(null);
            if (external == null) external = getFilesDir();
            File failureRoot = new File(external, "build");
            File failureLog = new File(failureRoot, "build.log");
            String stack = Log.getStackTraceString(error);
            appendLog(failureLog, "build error: " + message);
            appendLog(failureLog, stack);
            if (!failureRoot.isDirectory()) failureRoot.mkdirs();
            if (!cancelled) {
                try (FileOutputStream output = new FileOutputStream(
                        new File(failureRoot, "BUILD-FAILED.txt"))) {
                    output.write((message + "\\n" + stack).getBytes(
                            java.nio.charset.StandardCharsets.UTF_8));
                    output.getFD().sync();
                } catch (IOException ignored) { }
            }
            update("Stopped", message, true, false);
        } finally {
            stopForeground(true);
            stopSelfResult(latestStartId);
            running = false;
""",
    )
    replace_once(
        build_service,
        """    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
""",
        """    @Override
    public void onDestroy() {
        worker.shutdown();
        super.onDestroy();
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
""",
    )

    replace_once(
        build_service,
        """    public int onStartCommand(Intent intent, int flags, int startId) {
        if (intent == null) return START_NOT_STICKY;
""",
        """    public int onStartCommand(Intent intent, int flags, int startId) {
        latestStartId = startId;
        if (intent == null) return START_NOT_STICKY;
""",
    )

    launcher = java / "LauncherActivity.java"
    replace_once(
        launcher,
        "import android.os.Build;\n",
        "import android.Manifest;\nimport android.content.ClipboardManager;\nimport android.content.ContentValues;\nimport android.content.pm.PackageManager;\nimport android.os.Build;\nimport android.os.Environment;\nimport android.provider.MediaStore;\nimport android.util.Log;\nimport android.widget.Toast;\n",
    )
    replace_once(
        launcher,
        """            buildSuccess = intent.getBooleanExtra(BuildService.EXTRA_SUCCESS, false);
            refreshCurrentPage();
""",
        """            buildSuccess = intent.getBooleanExtra(BuildService.EXTRA_SUCCESS, false);
            if (intent.getBooleanExtra(BuildService.EXTRA_DONE, false) && !buildSuccess) {
                failureLogHandled = false;
                handlePendingFailureLog();
            }
            refreshCurrentPage();
""",
    )
    replace_once(
        launcher,
        """    private String buildMessage = "Import your disc, then build the game.";
""",
        """    private String buildMessage = "Import your disc, then build the game.";
    private static final int REQUEST_LOG_STORAGE = 941;
    private boolean failureLogHandled;
    private boolean pendingLogAutoExport;
    private File pendingLogFile;
    private String pendingLogName;
""",
    )
    replace_once(
        launcher,
        """            registerReceiver(buildReceiver, filter);
        }
    }

    @Override
    protected void onStop() {
""",
        """            registerReceiver(buildReceiver, filter);
        }
        handlePendingFailureLog();
    }

    @Override
    protected void onStop() {
""",
    )
    replace_once(
        launcher,
        """        unregisterReceiver(buildReceiver);
        super.onStop();
    }

    @Override
    protected void onSaveInstanceState(Bundle state) {
""",
        """        unregisterReceiver(buildReceiver);
        super.onStop();
    }

    @Override
    public void onRequestPermissionsResult(int requestCode, String[] permissions, int[] grantResults) {
        if (requestCode == REQUEST_LOG_STORAGE) {
            if (grantResults.length > 0 && grantResults[0] == PackageManager.PERMISSION_GRANTED) {
                exportPendingLog();
            } else {
                Toast.makeText(this, "Storage permission denied. Copy the log or grant access in Settings.",
                        Toast.LENGTH_LONG).show();
            }
            return;
        }
    }

    @Override
    protected void onSaveInstanceState(Bundle state) {
""",
    )
    replace_once(
        launcher,
        """        buildRunning = true;
        buildMessage = "Starting the Android build…";
""",
        """        failureLogHandled = false;
        buildRunning = true;
        buildMessage = "Starting the Android build…";
""",
    )
    replace_once(
        launcher,
        """        content.addView(action("Refresh log", view -> showPage("Log")));
        content.addView(action("Save log…", view -> createDocument(EXPORT_LOG, "crash2-build.log")));
""",
        """        content.addView(action("Refresh log", view -> showPage("Log")));
        content.addView(action("Copy log", view -> copyBuildLog()));
        content.addView(action("Save to Downloads", view -> saveBuildLogToDownloads()));
        content.addView(action("Save log…", view -> createDocument(EXPORT_LOG, "crash2-build.log")));
""",
    )
    replace_once(
        launcher,
        """                File external = getExternalFilesDir(null);
                if (external == null) throw new Exception("App storage is unavailable.");
""",
        """                File external = getExternalFilesDir(null);
                if (external == null) external = getFilesDir();
""",
    )
    replace_once(
        launcher,
        """                buildMessage = "Disc import failed: " + error.getMessage() + " Check the selected files and try again.";
                runOnUiThread(() -> showPage("Setup"));
""",
        """                buildMessage = "Disc import failed: " + error.getMessage() + " Check the selected files and try again.";
                recordOperationFailure("Disc import", error);
                runOnUiThread(() -> showPage("Setup"));
""",
    )
    replace_once(
        launcher,
        """            } catch (Exception error) {
                buildMessage = "Delete failed: " + error.getMessage();
            }
""",
        """            } catch (Exception error) {
                buildMessage = "Delete failed: " + error.getMessage();
                recordOperationFailure("Delete build", error);
            }
""",
    )
    replace_once(
        launcher,
        """            } catch (RuntimeException error) {
                buildMessage = "This device cannot run the bundled builder: " + error.getMessage();
            }
""",
        """            } catch (RuntimeException error) {
                buildMessage = "This device cannot run the bundled builder: " + error.getMessage();
                recordOperationFailure("Native builder probe", error);
            }
""",
    )
    replace_once(
        launcher,
        """            } catch (Exception error) {
                buildMessage = "Memory card import failed: " + error.getMessage();
            }
""",
        """            } catch (Exception error) {
                buildMessage = "Memory card import failed: " + error.getMessage();
                recordOperationFailure("Memory card import", error);
            }
""",
    )
    replace_once(
        launcher,
        """            } catch (Exception error) {
                buildMessage = "Save failed: " + error.getMessage();
            }
""",
        """            } catch (Exception error) {
                buildMessage = "Save failed: " + error.getMessage();
                recordOperationFailure("File export", error);
            }
""",
    )

    replace_once(
        launcher,
        "import java.io.FileOutputStream;\n",
        "import java.io.FileOutputStream;\nimport java.io.RandomAccessFile;\n",
    )
    replace_once(
        launcher,
        """        try {
            byte[] bytes = Files.readAllBytes(log.toPath());
            int start = Math.max(0, bytes.length - 128 * 1024);
            return new String(bytes, start, bytes.length - start, StandardCharsets.UTF_8);
        } catch (Exception error) {
""",
        """        try (RandomAccessFile input = new RandomAccessFile(log, "r")) {
            long length = input.length();
            long start = Math.max(0L, length - 128L * 1024L);
            byte[] bytes = new byte[(int) (length - start)];
            input.seek(start);
            input.readFully(bytes);
            return new String(bytes, StandardCharsets.UTF_8);
        } catch (Exception error) {
""",
    )

    replace_once(
        launcher,
        """    private File buildLog() {
        File external = getExternalFilesDir(null);
        return new File(external == null ? getFilesDir() : external, "build/build.log");
    }
""",
        """    private File buildRoot() {
        File external = getExternalFilesDir(null);
        return new File(external == null ? getFilesDir() : external, "build");
    }

    private void recordOperationFailure(String stage, Throwable error) {
        File root = buildRoot();
        if (!root.isDirectory() && !root.mkdirs()) return;
        String stack = Log.getStackTraceString(error);
        String report = "\\n\\n=== " + stage + " failed at " + new java.util.Date().toString()
                + " ===\\n" + stack + "\\n";
        try (FileOutputStream output = new FileOutputStream(buildLog(), true)) {
            output.write(report.getBytes(StandardCharsets.UTF_8));
            output.getFD().sync();
        } catch (Exception ignored) { }
        try (FileOutputStream output = new FileOutputStream(new File(root, "BUILD-FAILED.txt"))) {
            output.write((stage + "\\n" + stack).getBytes(StandardCharsets.UTF_8));
            output.getFD().sync();
        } catch (Exception ignored) { }
        runOnUiThread(this::handlePendingFailureLog);
    }

    private void handlePendingFailureLog() {
        if (failureLogHandled) return;
        File marker = new File(buildRoot(), "BUILD-FAILED.txt");
        if (!marker.isFile()) return;
        failureLogHandled = true;
        File log = buildLog();
        pendingLogFile = log.isFile() ? log : marker;
        pendingLogName = "Crash2-error-" + marker.lastModified() + ".log";
        pendingLogAutoExport = true;
        if (needsLegacyStoragePermission()) {
            requestPermissions(new String[]{Manifest.permission.WRITE_EXTERNAL_STORAGE}, REQUEST_LOG_STORAGE);
            return;
        }
        exportPendingLog();
    }

    private boolean needsLegacyStoragePermission() {
        return Build.VERSION.SDK_INT >= 23 && Build.VERSION.SDK_INT <= 28
                && checkSelfPermission(Manifest.permission.WRITE_EXTERNAL_STORAGE)
                    != PackageManager.PERMISSION_GRANTED;
    }

    private void copyBuildLog() {
        File log = buildLog();
        if (!log.isFile()) {
            Toast.makeText(this, "There is no build log to copy yet.", Toast.LENGTH_SHORT).show();
            return;
        }
        ClipboardManager clipboard = (ClipboardManager) getSystemService(CLIPBOARD_SERVICE);
        if (clipboard == null) {
            Toast.makeText(this, "Clipboard is unavailable.", Toast.LENGTH_SHORT).show();
            return;
        }
        clipboard.setPrimaryClip(ClipData.newPlainText("Crash 2 build log", readLog(log)));
        Toast.makeText(this, "Last 128 KiB of the log copied.", Toast.LENGTH_SHORT).show();
    }

    private void saveBuildLogToDownloads() {
        File log = buildLog();
        if (!log.isFile()) {
            Toast.makeText(this, "There is no build log to save yet.", Toast.LENGTH_SHORT).show();
            return;
        }
        pendingLogFile = log;
        pendingLogName = "Crash2-build-log-" + System.currentTimeMillis() + ".txt";
        pendingLogAutoExport = false;
        if (needsLegacyStoragePermission()) {
            requestPermissions(new String[]{Manifest.permission.WRITE_EXTERNAL_STORAGE}, REQUEST_LOG_STORAGE);
            return;
        }
        exportPendingLog();
    }

    private void exportPendingLog() {
        if (pendingLogFile == null || pendingLogName == null) return;
        final File source = pendingLogFile;
        final String name = pendingLogName;
        final boolean automatic = pendingLogAutoExport;
        worker.execute(() -> {
            String location = exportLogToDownloads(source, name);
            if (location != null) {
                new File(buildRoot(), "BUILD-FAILED.txt").delete();
                String prefix = automatic ? "Failure log automatically saved to " : "Log saved to ";
                runOnUiThread(() -> Toast.makeText(this, prefix + location,
                        Toast.LENGTH_LONG).show());
            } else {
                runOnUiThread(() -> Toast.makeText(this,
                        "Could not save the log. Use Copy log or Save log… instead.",
                        Toast.LENGTH_LONG).show());
            }
        });
    }

    private String exportLogToDownloads(File source, String name) {
        if (source == null || !source.isFile()) return null;
        try {
            if (Build.VERSION.SDK_INT >= 29) {
                ContentValues values = new ContentValues();
                values.put(MediaStore.MediaColumns.DISPLAY_NAME, name);
                values.put(MediaStore.MediaColumns.MIME_TYPE, "text/plain");
                values.put(MediaStore.Downloads.RELATIVE_PATH, Environment.DIRECTORY_DOWNLOADS);
                Uri destination = getContentResolver().insert(
                        MediaStore.Downloads.EXTERNAL_CONTENT_URI, values);
                if (destination == null) return null;
                try (InputStream input = new FileInputStream(source);
                     OutputStream output = getContentResolver().openOutputStream(destination, "w")) {
                    if (output == null) throw new java.io.IOException("Downloads output cannot be opened.");
                    copy(input, output);
                } catch (Exception error) {
                    getContentResolver().delete(destination, null, null);
                    throw error;
                }
                return "Downloads/" + name;
            }
            if (Build.VERSION.SDK_INT >= 23
                    && checkSelfPermission(Manifest.permission.WRITE_EXTERNAL_STORAGE)
                        != PackageManager.PERMISSION_GRANTED) return null;
            File downloads = Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_DOWNLOADS);
            if (!downloads.isDirectory() && !downloads.mkdirs()) return null;
            File destination = new File(downloads, name);
            try (InputStream input = new FileInputStream(source);
                 FileOutputStream output = new FileOutputStream(destination)) {
                copy(input, output);
                output.getFD().sync();
            }
            return destination.getAbsolutePath();
        } catch (Exception error) {
            return null;
        }
    }

    private File buildLog() {
        File external = getExternalFilesDir(null);
        return new File(external == null ? getFilesDir() : external, "build/build.log");
    }
""",
    )

    manifest = root / "android" / "app" / "src" / "main" / "AndroidManifest.xml"
    replace_once(
        manifest,
        """<manifest xmlns:android="http://schemas.android.com/apk/res/android">
""",
        """<manifest xmlns:android="http://schemas.android.com/apk/res/android">
    <uses-permission android:name="android.permission.WRITE_EXTERNAL_STORAGE" android:maxSdkVersion="28" />
""",
    )

    print("Crash 2 storage, disc-import and BIOS staging hardening applied.")


if __name__ == "__main__":
    main()
