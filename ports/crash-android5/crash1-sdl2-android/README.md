# Crash 1 SDL2 Android shell

This app overlay is copied onto the matching `android-project/` template from SDL2 commit `8236e01a9f758d15927624925c6043f84d8a261f` during GitHub Actions.

> **Status:** the new install-first bootstrap packages the ARMv7 analyzer and
> recompiler and is designed to accept the user's own BIN/CUE, run both tools
> locally, and generate C++ in app-private storage. It still does not compile
> that C++ into a native game module or launch the resulting game. Physical
> Android 5.1 execution of the packaged tools is also pending. The remaining
> gates are tracked in [CRASH1_ON_DEVICE_RECOMPILATION.md](../CRASH1_ON_DEVICE_RECOMPILATION.md).

- Package: `com.pavo.crash1`
- Minimum Android: 5.1 / API 22
- ABI: `armeabi-v7a`
- Renderer requirement: OpenGL ES 2.0
- Native libraries loaded by SDL2 `SDLActivity`: `libSDL2.so`, then `libmain.so`
- No BIOS, CUE, BIN, boot executable, or generated game code is bundled.

On first launch, `BootstrapActivity` imports the user's own Crash 1 USA BIN, its matching CUE, and every track referenced by that CUE through SAF. It rewrites only the selected BIN filename to the app's canonical private name, validates all CUE references, and atomically replaces the app-private `Pavo/Crash1/disc/` directory. The packaged ARMv7 `ps1Analyzer` extracts the boot executable from the BIN; the user does not select a separate `.boot.exe`. The app sets `PS1RECOMP_DATA_DIR`, runs `ps1Analyzer` and `ps1Recomp`, and preserves the generated C++ plus a rewritten `game.toml` under `Pavo/Crash1/generated/` and `Pavo/Crash1/`.

The current APK still carries a stub-backed SDL2 runtime shell; it is not launched after code generation. The generated `recompiled_out.cpp` is not compiled or linked on the phone yet. Never add the user's disc or generated proprietary game code to this public repository or its public CI artifacts.

The latest installable stub APK is in [GitHub Actions run #50970066065](https://github.com/ale5is/pvz-port-c-unity/actions/runs/50970066065): [APK artifact](https://github.com/ale5is/pvz-port-c-unity/actions/runs/50970066065/artifacts/17510446920) (ZIP SHA-256 `fd94dbdf57738ee94480d984b48820e1c7529f0317273e7a8c89a0ca68ee041b`) and [native libraries](https://github.com/ale5is/pvz-port-c-unity/actions/runs/50970066065/artifacts/17510273974) (ZIP SHA-256 `530a7e66c6020e93708f0656fab00bf18bf81552470c330b88ba3013031913de`). Both artifacts are stub-backed; do not mistake them for the final game build.

The public GitHub Actions workflow builds the ARMv7 analyzer/recompiler tools and packages them in an install-first APK alongside the stub runtime shell. It does not receive any user disc, extracted boot executable, generated game C++, or private config. Those files remain only on the phone after import.

The bootstrap no longer asks the user for a separately extracted `.boot.exe`. It selects the BIN, matching CUE and referenced tracks through SAF, extracts the boot executable from the BIN, and invokes the packaged ARMv7 tools in app-private storage. The analyzer data directory is supplied through `PS1RECOMP_DATA_DIR`.

The generated analyzer TOML is rewritten to app-relative paths and used by `ps1Recomp`; the resulting `recompiled_out.cpp` remains private under `files/Pavo/Crash1/generated/`. The next required stage is a self-hosted Android ARMv7 C++ compiler/linker and a versioned runtime module loader. Until those are implemented and tested, the APK deliberately does not launch the stub runtime.
## Virtual touch controls

The SDL2 game activity now places an Android overlay above the SDL surface. It
supports simultaneous pointers and releases held keys when a finger leaves a
button, the gesture is cancelled, or the activity view is detached.

The overlay reuses the runtime's existing keyboard-to-PS1-pad bindings:
- D-pad: Android arrow keys.
- Jump / Cross: Z.
- Spin / Square: A.
- Circle / Triangle: X / S.
- Start: Enter.

This avoids adding a second input path to the emulator. The controls are part
of the install-first APK, but their in-game behavior still requires testing
with the privately generated game module. The public workflow intentionally
builds a stub-backed runtime and must not be described as a playable game APK.

## Private disc analysis result

The supplied USA BIN was parsed locally: 95 ISO9660 files, SCUS_949.00 extracted from that same BIN, 845 analyzer functions (170 PsyQ matches), and 788 emitted recompilation functions. The 229 masked-hash and 65 full-hash collisions are expected ambiguous keys in the upstream PsyQ database: the matcher drops cross-name collisions rather than selecting a possibly incorrect HLE mapping. Those functions remain for recompilation, reducing HLE coverage; review the 170 matches and 57 HLE entries during runtime validation. The pinned upstream [PsyQ matcher implementation](https://github.com/PS1Recomp/ps1-recomp/blob/49c4a5164149a0b0eeaf1299f7cffa56d5ee1df1/ps1Analyzer/src/psyq_signatures.cpp) documents this collision handling. The private generated C++ and disc files must never be committed or uploaded as public Actions artifacts.

The generated game C++ has **not** yet been compiled into the Android runtime. The successful public workflow remains a stub APK. A real ARMv7 build and physical Mali-450 validation are still required.
