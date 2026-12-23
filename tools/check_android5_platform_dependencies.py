#!/usr/bin/env python3
"""Check Android target isolation, API-22 audio feature wiring and narrator policy."""
import sys
from pathlib import Path

if len(sys.argv) != 2:
    raise SystemExit("usage: check_android5_platform_dependencies.py <horizon-source-root>")
root = Path(sys.argv[1]).resolve()

def read(relative: str) -> str:
    path = root / relative
    if not path.is_file():
        raise SystemExit(f"FAIL: missing manifest {relative}")
    return path.read_text(encoding="utf-8")

render = read("crates/horizon-client-render/Cargo.toml")
client = read("crates/horizon-client/Cargo.toml")
android = read("crates/horizon-android/Cargo.toml")
android_build = read("tools/android_build.py")
narrator_speech = read("crates/horizon-narrator/src/speech.rs")

def section(source: str, header: str) -> str:
    start = source.find(header)
    if start < 0:
        raise SystemExit(f"FAIL: missing target dependency section {header}")
    end = source.find("\n[", start + len(header))
    return source[start:] if end < 0 else source[start:end]

for label, source in (("renderer", render), ("client", client)):
    base = source.split("\n[target.", 1)[0]
    if '"vulkan"' in base or '"metal"' in base or '"dx12"' in base:
        raise SystemExit(f"FAIL: {label} base dependencies still enable a desktop GPU backend")
    android_section = section(source, '[target.\'cfg(target_os = "android")\'.dependencies]')
    if '"gles"' not in android_section or any(x in android_section for x in ('"vulkan"', '"metal"', '"dx12"')):
        raise SystemExit(f"FAIL: {label} Android target must enable GLES only")
    print(f"PASS: {label} Android backend feature isolation")

for label, source in (("renderer", render), ("client", client), ("Android cdylib", android)):
    normal_dependencies = source.split("\n[dev-dependencies]", 1)[0]
    if '"hlsl-out"' in normal_dependencies:
        raise SystemExit(f"FAIL: {label} normal dependencies still enable HLSL-only shader output")
    print(f"PASS: {label} excludes HLSL-only compiler output from normal builds")

android_base = android.split("\n[target.", 1)[0]
if any(x in android_base for x in ('"vulkan"', '"metal"', '"dx12"')):
    raise SystemExit("FAIL: Android cdylib directly enables a desktop GPU backend")
if '"gles"' not in android_base:
    raise SystemExit("FAIL: Android cdylib must retain wgpu GLES until native GLES2 is fully integrated")
print("PASS: Android cdylib excludes Vulkan, Metal and Direct3D")
print("PASS: Android cdylib retains the WGPU GLES compile feature; the separate Game runtime gate requires native GLES2 and forbids WGPU fallback")

expected_armv7_features = "features = ['--no-default-features', '--features', 'audio,android5-low-memory'] if args.abi == 'armeabi-v7a' else"
if expected_armv7_features not in android_build:
    raise SystemExit("FAIL: ARMv7/API22 build must explicitly enable OpenSL ES audio and android5-low-memory while keeping other defaults disabled")
print("PASS: ARMv7/API22 build configuration enables OpenSL ES audio and the low-memory feature on top of no-default-features")

narrator_policy = 'return Err("Narrator unavailable on Android: no API-22 TextToSpeech backend is integrated".to_owned().into());'
if '#[cfg(target_os = "android")]' not in narrator_speech or narrator_policy not in narrator_speech:
    raise SystemExit("FAIL: Android API22 narrator must fail closed with an explicit unavailable policy, not link a newer TTS backend")
print("PASS: Android API22 narrator is explicitly unavailable; no unsupported TTS backend is assumed")
