# Crash 1 SDL2 Android shell

This app overlay is copied onto the matching `android-project/` template from SDL2 commit `8236e01a9f758d15927624925c6043f84d8a261f` during GitHub Actions.

- Package: `com.pavo.crash1`
- Minimum Android: 5.1 / API 22
- ABI: `armeabi-v7a`
- Renderer requirement: OpenGL ES 2.0
- Native libraries loaded by SDL2 `SDLActivity`: `libSDL2.so`, then `libmain.so`
- No BIOS, CUE, BIN, boot executable, or generated game code is bundled.

On first launch, `BootstrapActivity` imports the user's own Crash 1 USA CUE, every track file referenced by that CUE, and the matching PS1Recomp `.boot.exe` extracted from the same disc. It validates the CUE's referenced files and atomically replaces the app-private `disc/` directory. `game.toml` is copied from APK assets into the same `getFilesDir()` directory returned by SDL2's Android `SDL_GetPrefPath()` implementation.

The `.boot.exe` and generated `recompiled_out.cpp` must correspond to the exact same Crash 1 disc revision used to build `libmain.so`. The current CI package uses `PS1RECOMP_USE_STUB=ON`; it is an app/native integration shell, not a playable Crash 1 build. Never add the user's disc or generated proprietary game code to this public repository or its public CI artifacts.
