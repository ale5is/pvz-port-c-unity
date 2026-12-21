# Android 5.1 / ARMv7 / GLES2 audit

This directory is the GitHub entry point for the Android 5 low-end migration
audit. The linked files are the authoritative documents and machine-readable
inventories; they are not copied here, so each contract has one source of truth.

## Master audit and subsystem inventories

- [Master replacement audit](../ANDROID5-GLES2-MASTER-REPLACEMENT-AUDIT.md)
- [Platform, audio and input audit](../ANDROID5-PLATFORM-AUDIO-INPUT-AUDIT.md)
- [Game/backend adapter audit](../ANDROID5-GAME-BACKEND-ADAPTER-AUDIT.md)
- [Renderer call-site inventory](../ANDROID5-RENDERER-CALLSITE-INVENTORY.md)

## Architecture and lifecycle contracts

- [Frame v1 / Game migration](../ANDROID5-GAME-FRAME-MIGRATION.md)
- [GLES2 backend contract](../ANDROID5-GLES2-BACKEND-CONTRACT.md)
- [EGL lifecycle and ownership](../ANDROID5-EGL-LIFECYCLE-CONTRACT.md)
- [Game streaming and terrain migration](../ANDROID5-GAME-STREAMING-MIGRATION.md)

## Machine-readable migration plan

- [Upstream source map](../android5-migration-source-map.json)
- [Ordered migration sequence](../android5-migration-sequence.json)
- [Patcher inventory](../android5-patcher-map.json)
- [Pinned upstream/vendor metadata](../android5-upstream-vendor.json)

## Validation

Run the static audit-closure verifier from the repository root:

```powershell
..\python-runtime\python.exe tools/check_android5_audit_closure.py
```

A PASS means the audit inventory is internally consistent. It does not mean
the Android port is implemented, that an APK was built, or that device testing
passed.

## Scope and completion state

Target: Horizon 0.7.8, Android 5.1 / API 22, `armeabi-v7a`, GLES2 and Mali-450.
Audit closure and migration readiness remain **OPEN** until every required
Frame field and GLES2 pass has a connected consumer, resource lifecycle and
verified failure/recovery path. APK builds and Philips QM152E device tests are
tracked separately and are not implied by static validation.

The authoritative continuation rules are in
[`ANDROID5_CONTINUATION_RULES.md`](../../../ANDROID5_CONTINUATION_RULES.md),
and pinned upstream agent guidance is in
[`upstream/horizon-078/AGENTS.md`](../../../upstream/horizon-078/AGENTS.md).
