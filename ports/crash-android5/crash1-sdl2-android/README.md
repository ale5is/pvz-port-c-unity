# Crash 1 SDL2 Android shell

This app overlay is copied onto the matching `android-project/` template from SDL2 commit `8236e01a9f758d15927624925c6043f84d8a261f` during GitHub Actions.

> **Important:** the current bootstrap below is an import-and-launch shell for a
> runtime whose game C++ was compiled elsewhere. It is not yet the requested
> install-first app that recompiles a selected disc on the phone. The exact
> gap and required gates are tracked in
> [CRASH1_ON_DEVICE_RECOMPILATION.md](../CRASH1_ON_DEVICE_RECOMPILATION.md).

- Package: `com.pavo.crash1`
- Minimum Android: 5.1 / API 22
- ABI: `armeabi-v7a`
- Renderer requirement: OpenGL ES 2.0
- Native libraries loaded by SDL2 `SDLActivity`: `libSDL2.so`, then `libmain.so`
- No BIOS, CUE, BIN, boot executable, or generated game code is bundled.

On first launch, `BootstrapActivity` imports the user's own Crash 1 USA CUE, every track file referenced by that CUE, and the matching PS1Recomp `.boot.exe` extracted from the same disc. It validates the CUE's referenced files and atomically replaces the app-private `disc/` directory. `game.toml` uses PS1Recomp's `[disc]` table with `exe_path` and `cue_path`; it is copied from APK assets into the same `getFilesDir()` directory returned by SDL2's Android `SDL_GetPrefPath()` implementation.

The `.boot.exe` and generated `recompiled_out.cpp` must correspond to the exact same Crash 1 disc revision used to build `libmain.so`. The current CI package uses `PS1RECOMP_USE_STUB=ON`; it is an app/native integration shell, not a playable Crash 1 build. Never add the user's disc or generated proprietary game code to this public repository or its public CI artifacts.

The latest installable stub APK is in [GitHub Actions run #50970066065](https://github.com/ale5is/pvz-port-c-unity/actions/runs/50970066065): [APK artifact](https://github.com/ale5is/pvz-port-c-unity/actions/runs/50970066065/artifacts/17510446920) (ZIP SHA-256 `fd94dbdf57738ee94480d984b48820e1c7529f0317273e7a8c89a0ca68ee041b`) and [native libraries](https://github.com/ale5is/pvz-port-c-unity/actions/runs/50970066065/artifacts/17510273974) (ZIP SHA-256 `530a7e66c6020e93708f0656fab00bf18bf81552470c330b88ba3013031913de`). Both artifacts are stub-backed; do not mistake them for the final game build.

The public GitHub Actions workflow compiles only the stub-backed runtime/APK shell. Do not upload the disc, extracted boot executable, generated game C++, or private config to this public repository or its artifacts. To compile the actual game code on GitHub, first provide a private GitHub repository or private runner; the current public workflow cannot safely receive these inputs.

For a private, user-disc build, use the pinned PS1Recomp checkout and the user's own USA BIN/CUE pair. Build the desktop ps1Analyzer and ps1Recomp tools from the pinned checkout, then run the analyzer directly on the BIN (it extracts the boot executable from that same disc):

    ps1Analyzer "/private/disc/Crash Bandicoot (USA).bin" /private/crash_recomp.toml
    ps1Recomp /private/crash_recomp.toml /private/recompiled_out.cpp
    python3 ports/crash-android5/crash1-sdl2-android/prepare_android_game_config.py /private/crash_recomp.toml ports/crash-android5/crash1-sdl2-android/app/src/main/assets/game.toml

The helper accepts the analyzer's TOML directly. It preserves generated runtime tables, rewrites the host-specific binary path, and creates the Android [disc] table with app-relative paths. Build with `PS1RECOMP_USE_STUB=OFF` and `PS1RECOMP_REQUIRE_GAME_C=ON` only in a private build environment; the second option makes CMake fail rather than silently selecting the stub if `recompiled_out.cpp` is missing. Keep the generated game code, boot executable, and disc out of the public repository/artifacts.

## Private disc analysis result

The supplied USA BIN was parsed locally: 95 ISO9660 files, SCUS_949.00 extracted from that same BIN, 845 analyzer functions (170 PsyQ matches), and 788 emitted recompilation functions. The 229 masked-hash and 65 full-hash collisions are expected ambiguous keys in the upstream PsyQ database: the matcher drops cross-name collisions rather than selecting a possibly incorrect HLE mapping. Those functions remain for recompilation, reducing HLE coverage; review the 170 matches and 57 HLE entries during runtime validation. The pinned upstream [PsyQ matcher implementation](https://github.com/PS1Recomp/ps1-recomp/blob/49c4a5164149a0b0eeaf1299f7cffa56d5ee1df1/ps1Analyzer/src/psyq_signatures.cpp) documents this collision handling. The private generated C++ and disc files must never be committed or uploaded as public Actions artifacts.

The generated game C++ has **not** yet been compiled into the Android runtime. The successful public workflow remains a stub APK. A real ARMv7 build and physical Mali-450 validation are still required.
