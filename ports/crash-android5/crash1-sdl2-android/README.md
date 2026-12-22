# Crash 1 SDL2 Android shell

This app overlay is copied onto the matching `android-project/` template from SDL2 commit `8236e01a9f758d15927624925c6043f84d8a261f` during GitHub Actions.

- Package: `com.pavo.crash1`
- Minimum Android: 5.1 / API 22
- ABI: `armeabi-v7a`
- Renderer requirement: OpenGL ES 2.0
- Native libraries loaded by SDL2 `SDLActivity`: `libSDL2.so`, then `libmain.so`
- No BIOS, CUE, BIN, boot executable, or generated game code is bundled.

On first launch, `BootstrapActivity` imports the user's own Crash 1 USA CUE, every track file referenced by that CUE, and the matching PS1Recomp `.boot.exe` extracted from the same disc. It validates the CUE's referenced files and atomically replaces the app-private `disc/` directory. `game.toml` uses PS1Recomp's `[disc]` table with `exe_path` and `cue_path`; it is copied from APK assets into the same `getFilesDir()` directory returned by SDL2's Android `SDL_GetPrefPath()` implementation.

The `.boot.exe` and generated `recompiled_out.cpp` must correspond to the exact same Crash 1 disc revision used to build `libmain.so`. The current CI package uses `PS1RECOMP_USE_STUB=ON`; it is an app/native integration shell, not a playable Crash 1 build. Never add the user's disc or generated proprietary game code to this public repository or its public CI artifacts.

The installable stub APK is published as the `crash1-android5-api22-armv7-stub-debug-apk` artifact in [GitHub Actions run #50954648689](https://github.com/ale5is/pvz-port-c-unity/actions/runs/50954648689). Download it from that run's **Artifacts** section. Do not mistake it for the final game build.

For a private, user-disc build, from the pinned PS1Recomp checkout place the user's own USA `.bin` at the path expected by `tools/regen_crash.sh`, build its desktop `ps1Analyzer` and `ps1Recomp` tools, and run `tools/regen_crash.sh --recomp`. Then, from the workspace root, run:

```sh
python3 ports/crash-android5/crash1-sdl2-android/prepare_android_game_config.py \
  /path/to/ps1-recomp/configs/crash_recomp.toml \
  ports/crash-android5/crash1-sdl2-android/app/src/main/assets/game.toml
```

This preserves the analyzer-generated `[memory_init]`, `[bss_mirrors]`, `[timing]`, and other runtime sections while changing only `[disc].exe_path` and `[disc].cue_path` to the app-private import names. Build with `PS1RECOMP_USE_STUB=OFF` and keep the generated game code, boot executable, and disc out of the public repository/artifacts.
