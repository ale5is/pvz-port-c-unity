# Crash Bandicoot Android 5.1 — upstream pins and reuse status

Audit date: 2026-12-21. These are investigation pins, not submodules. Re-check upstream before rebasing or importing code.

| Project | Audited commit | License observed | Reuse decision for this branch |
|---|---|---|---|
| [PS1Recomp/ps1-recomp](https://github.com/PS1Recomp/ps1-recomp) | `49c4a5164149a0b0eeaf1299f7cffa56d5ee1df1` | GPL-3.0-or-later | Preferred Crash 1 runtime/recompiler prototype. Preserve GPL notices and assess how it combines with this repository before linking/distributing. |
| [Matteo842/CrashBandicoot-Launcher](https://github.com/Matteo842/CrashBandicoot-Launcher) | `16b0ae4ec41ba5ea702de8c4f6bcb46e3e03b253` | MIT | Android EGL/audio/input implementation reference. Do not import its .NET 10 host wholesale; API 26, ES3+, ARM64/CoreCLR requirements miss the target. |
| [Zumbo06/Crash2Recomp](https://github.com/Zumbo06/Crash2Recomp) | `48036cf3b49dfe4343e5c093d1df8a7b12617f81` | No root LICENSE/LICENCE found | Read-only technical reference for Crash 2 recompilation. Do not copy code unless licensing is clarified. |
| [Purplesmaug96/c3-recomp](https://github.com/Purplesmaug96/c3-recomp) | `80d19341f523da826596be947737396d10b62c17` | MIT (`LICENCE`) for the game project; it vendors/uses PSXRecomp | Game-project files are MIT, but the framework itself is PolyForm Noncommercial 1.0.0; check both licenses before reuse or distribution. |
| [RetroPortingToolKit/psxrecomp](https://github.com/RetroPortingToolKit/psxrecomp) | `76458d969881cbfa5ca11c48be95687dfda04289` | PolyForm Noncommercial 1.0.0 (`LICENSE`) | Promising software-renderer + SDL2 Android presentation path for Crash 2/3; noncommercial-only without a separate license, and no API22/GLES2 port validated. |
| [wurlyfox/c1](https://github.com/wurlyfox/c1) | `52a9988417866792d62954d085c96f4ef4a100d9` | No root LICENSE found | Read-only source/behavior/memory-map reference. Do not copy or vendor. |
| [khasinski/crash-bandicoot-pc](https://github.com/khasinski/crash-bandicoot-pc) | `fc2a1812eae59803e2d205984bb337eab6a3b663` | No open-source license selected in project docs | Read-only architecture/behavior reference. Do not copy or vendor. |

## Important distinction

There are at least three separate runtime families in the candidate projects:

1. **PS1Recomp** — its own MIPS-to-C++ analyzer/recompiler and SDL2/OpenGL PS1 hardware runtime; GPLv3.
2. **mstan/psxrecomp family** — used by Crash2Recomp and c3-recomp; different runtime, build and generated-code integration.
3. **RecompOne** — used by CrashBandicoot-Launcher; MIT project with a .NET Android host.

**License warning:** the newer shared PSXRecomp framework is PolyForm Noncommercial 1.0.0. An MIT game-project license (such as c3-recomp's `LICENCE`) does not override the framework license. Do not treat the full Crash 3 project/runtime as MIT-only; obtain separate permission for commercial use.

Do not mix generated files or runtime assumptions across these families without an explicit compatibility proof.

## Data handling

- Never commit ISO/CUE/BIN/CHD images, PS1 BIOS, extracted game assets, audio, generated per-game C++ from proprietary executables, or runtime caches derived from them.
- Use the user's own disc locally for analysis and generation.
- Keep build outputs, ROM paths, and generated code out of Git unless a specific artifact is demonstrably redistributable.
