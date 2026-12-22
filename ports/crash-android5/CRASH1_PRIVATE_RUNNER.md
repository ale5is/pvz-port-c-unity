# Crash 1 private GitHub Actions runner

The public `crash1-psxrecomp-armv7-audit.yml` workflow must remain stub-only. The retail BIN/CUE, extracted boot executable, generated `recompiled_out.cpp`, and generated `game.toml` must never enter the public repository, public Actions artifacts, or GitHub-hosted runners.

`../../.github/workflows/crash1-private-armv7.yml` builds the real ARMv7/API22/GLES2 runtime on a self-hosted Windows x64 runner. It is `workflow_dispatch` only and does not upload artifacts. The APK and SHA-256 file are written under the private input directory's `builds` folder.

## One-time runner registration

1. Open this repository on GitHub: **Settings → Actions → Runners → New self-hosted runner**.
2. Select **Windows / x64**. The current PC already has the official Windows x64 runner `2.339.1` extracted at `C:\Users\Administrator\Downloads\trabajo\crash1-private-runner` (release archive SHA-256 verified as `f9db00513c1fd98332b2a58c3a4ddc9598074e90f729f465c71a3057048ec54d`). If setting up another machine, follow GitHub's current download and extraction commands in a folder outside the repository.
3. In PowerShell, run the following from that extracted folder, replacing only the token with the short-lived value shown by GitHub:

   ```powershell
   .\config.cmd --url https://github.com/ale5is/pvz-port-c-unity --token YOUR_SHORT_LIVED_TOKEN --labels crash1-private --name crash1-private-windows --work _work
   ```

   Never paste the token into ChatGPT, a workflow file, or the repository.
4. Before starting the runner, add the existing PortableGit to this PowerShell session's PATH: `$env:Path = "$env:USERPROFILE\Downloads\trabajo\PortableGit\cmd;$env:Path"`. Then run `.\run.cmd` while signed in as the same Windows account that owns `Downloads\trabajo\artifacts\crash1-private`. Do not run it as LocalSystem or another account that cannot read those files. Keep that runner process online while the workflow runs.
5. Confirm GitHub shows the runner as **Idle** with the `crash1-private` label.

The workflow resolves the default private input folder as:

`%USERPROFILE%\Downloads\trabajo\artifacts\crash1-private`

It requires these existing local files:

- `generated\recompiled_out.cpp`
- `generated\app\game.toml`
- `disc\Crash Bandicoot (USA).bin`
- `disc\Crash Bandicoot (USA).cue`
- `disc\Crash Bandicoot (USA).bin.boot.exe`

Do not copy these files into the repository or the runner's `_work` directory manually. The workflow stages only the generated C++ and config into its temporary workspace, then removes them and the build intermediates in an `always()` cleanup step. It also uninstalls the exact NDK, CMake, SDK platform/build-tools packages and Ninja package used by this build. The Python/JDK action tool-cache entries are retained for reuse by other projects. The APK contains game code/config and is kept only in the private `builds` directory; it is not uploaded as an Actions artifact.

## Run the private build

Open **Actions → Crash 1 private build dispatcher → Run workflow** (the small dispatcher is on `main`; it calls the reusable build workflow from `port/crash-trilogy-android5-armv7`). Wait for the self-hosted job to finish. A successful run must pass the `PS1RECOMP_USE_STUB=OFF` + `PS1RECOMP_REQUIRE_GAME_C=ON` configure gate, native link, ELF32/ARM/GLES2 checks, Gradle APK assembly, and APK manifest checks.

Local output:

- `builds\Crash1-Android5-API22-ARMv7-private-debug.apk`
- `builds\Crash1-Android5-API22-ARMv7-private-debug.sha256`

The public hosted workflow remains a separate stub validation. A successful private build proves compilation and packaging only; it does not prove installation, boot, gameplay, audio, performance, or Mali-450 driver compatibility on the phone.

## Security

- Never add a `push`, `pull_request`, or `pull_request_target` trigger to the private workflow.
- Never use `actions/upload-artifact` in the private workflow.
- Do not install this runner for unrelated repositories or allow untrusted workflows to target it.
- Keep the runner online only while needed; stop it with Ctrl+C after the build.
- The runner's workspace cleanup is defense-in-depth, not a substitute for keeping the runner account and machine private.
