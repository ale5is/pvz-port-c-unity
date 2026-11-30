# Crash N. Sane Trilogy — Android port workstream

This directory contains the isolated workstream for investigating and adapting Crash Bandicoot N. Sane Trilogy for Android, with the Motorola Moto G20 (Unisoc T700, Mali-G52 MP1, 4 GB RAM) as the minimum reference device.

## Non-negotiable goals

- First target: a reproducible Android ARM64 build and a diagnostic APK.
- First game milestone: boot Crash 1 and render a playable level.
- Performance target: 30 FPS at the default Low/Performance preset on the Moto G20, subject to hardware validation.
- Optional targets: 45/60 FPS and higher visual quality on stronger devices.
- Configurable resolution, textures, shadows, effects and frame-rate cap.
- Keep Crash 1, Crash 2 and Crash 3 as separate test gates before declaring trilogy support.

## Repository boundaries

The parent repository is the existing PavoHorizon/Horizon project. Do not place Crash code in its existing `android/`, `scripts/`, `mod/`, `.github/workflows/` or root documentation without an explicit shared-build reason. All Crash-specific source, scripts and documentation belong below `ports/crash-nst-android/`. The existing PavoHorizon `main` branch and its workflows must remain unchanged.

Branch: `port/crash-nst-android`

## Architecture decision (provisional)

1. **Primary investigation: Peanuts Native / nxnative runtime.** A Crash profile already exists in the Peanuts Native development line. The upstream profile identifies title ID `0100D1B006744000`, base version 1.0.0, Alchemy/NVN, Havok, FMOD and Bink 2. It has been demonstrated on Snapdragon 8 Gen 1 / Adreno 730, not on Mali.
2. **Graphics candidate: PanVK for Android Mali-kbase.** The current PanVK-kbase project documents Mali-G52 support and test runs on G52 MC2. The Moto G20's exact G52 MP1 + Unisoc kernel combination remains untested.
3. **Fallback: targeted compatibility work or a partial Alchemy runtime reconstruction using legally extracted assets.** Do not start a full game reimplementation before the runtime and graphics feasibility gates fail with evidence.
4. **SDL3/Godot are not assumed to be drop-in ports.** They are possible hosts for a future partial reconstruction, not engines that can directly load the full proprietary game logic.

## Important constraints

- The upstream Peanuts Native player guide currently documents Android 13+, Snapdragon/Adreno, Vulkan 1.3 and 12 GB RAM as its supported baseline. The Moto G20 is outside that baseline. Android 11 compatibility, Mali support and 4 GB memory must be treated as engineering work, not assumed.
- PanVK support for the Mali-G52 family does not prove compatibility with this exact MP1 device, the vendor kbase ABI, placed memory maps, all required Vulkan features or Crash's shader set.
- The Crash profile contains one geometry shader. PanVK v7/Bifrost feature gaps must be tested against the actual runtime path.
- A successful GitHub Actions build is not a device test and cannot establish 30 FPS.
- Never commit game dumps, keys, firmware, encrypted/decrypted ROM files, proprietary archives, extracted copyrighted assets, generated game packs or shader caches. GitHub Actions may compile our code and publish our own APK/log artifacts, but it must not receive the user's ROM or keys.

## Planning documents

- [Detailed implementation plan and estimates](docs/PORTING_PLAN.md)
- [Moto G20 compatibility gates](docs/MOTO_G20_COMPATIBILITY.md)
- [GitHub Actions and release design](docs/GITHUB_ACTIONS.md)

## Status

Planning and upstream investigation only. No Crash runtime has been integrated, no APK has been built, and no Moto G20 performance test has been run.
