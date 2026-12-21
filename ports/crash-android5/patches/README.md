# PSXRecomp ARMv7 patch set

These are proposed first-stage patches for the pinned dguillot PSXRecomp Android framework and a game-project template. They have **not** been applied to upstream or validated by a full framework build yet.

## Files

- `psxrecomp-android-armv7.patch`: adds the `linux-armv7` overlay ABI tag and ARMv7 Android target to the overlay compiler.
- `psxrecomp-game-template-armv7.patch`: changes the game app ABI filters/cache path to ARMv7 and selects the CPU software renderer.

## Apply

From a checkout of `dguillot-gh/psxrecomp-android` at the audited Android branch commit `2299384c6df4e2b3c6f42304452908248af43a07`:

```sh
git apply /path/to/ports/crash-android5/patches/psxrecomp-android-armv7.patch
```

From a game-project checkout created from the matching Android template (the example hunk uses the Tomba template paths):

```sh
git apply /path/to/ports/crash-android5/patches/psxrecomp-game-template-armv7.patch
```

## Build assumptions

- Android NDK clang wrapper: `armv7a-linux-androideabi22-clang` (pass its full path with the script's `--gcc` option).
- Android NDK sysroot from the same NDK release used by Gradle.
- Pass `--target-os android --target-arch armv7 --android-sysroot <NDK sysroot> --gcc <NDK>/toolchains/llvm/prebuilt/<host>/bin/armv7a-linux-androideabi22-clang` to `compile_overlays.py`.
- The script already skips host `ctypes` loading for Android shards; the device/runtime performs the actual ABI/load checks.
- Set `renderer = "software"` for Mali-450. The hardware GL path requests GLES3 and is not supported by Mali-450.
- The game app manifest already declares GLES2; keep it that way.
- This does not port every native source file. The complete runtime, generated game C, JNI/SDL3 host, ARMv7 overlay loading, and API22 Java behavior still need an NDK build and device validation.

## Important

The shared framework is PolyForm Noncommercial 1.0.0. Respect its license. These patches are based on public source metadata and are a porting proposal, not an upstream-approved change.

- `psxrecomp-armv7-force-software-renderer.patch`: pins the Android ARMv7 runtime to the SDL software presentation path even if saved settings or CLI request OpenGL/Vulkan. See its companion explanation; it is a proposal and has not been applied or built.

- `ps1recomp-armv7-write-guard.patch`: separate PS1Recomp patch that compiles out its x86-64 Linux single-step write-guard on non-x86 targets while preserving no-op hooks and the VBlank state variables. It does not change gameplay code. Patch applicability is checked separately against pinned PS1Recomp source.

- `psxrecomp-armv7-fiber.patch`: proposed ARMv7 Thumb/VFP context-switch backend for the PSXRecomp runtime's cooperative BIOS fibers. The Crash 2 CI applies it, executes a register/FPSCR/stack-alignment smoke test under QEMU, then cross-builds the full ARMv7 runtime.

- `tcc-armv7-atomic-size.patch`: changes TinyCC's `__atomic_is_lock_free` implementation and alias parameters to `size_t`, matching Clang's 32-bit ARM builtin signature. The Crash 2 fetch/build patch stages it as `0203-armv7-atomic-size.patch` and includes it in the toolchain build stamp.

- `tinycc-armv7-atomic-size.patch`: changes TinyCC's `__atomic_is_lock_free` size parameter to `__SIZE_TYPE__`, matching Clang's 32-bit ARM builtin signature while retaining the native 64-bit type on arm64. This was identified from the first full Android toolchain build failure at `lib/stdatomic.c:103`.
