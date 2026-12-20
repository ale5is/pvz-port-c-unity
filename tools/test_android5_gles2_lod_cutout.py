#!/usr/bin/env python3
"""Replay the native LOD cutout patcher twice against generated-source fixtures."""
import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("source", type=Path, help="unpatched generated Horizon source root")
args = parser.parse_args()
root = args.source.resolve()
repo = Path(__file__).resolve().parents[1]
patcher = repo / "patches/horizon-078/gles2-native-lod-cutout.py"
checker = repo / "tools/check_android5_gles2_lod_cutout.py"
relative = [
    "crates/horizon-client/src/android/gles2_egl.rs",
    "crates/horizon-client/src/android/gles2_game_backend.rs",
    "crates/horizon-android/gles2_native.rs",
    "crates/horizon-android/gles2-native/gles2_terrain_renderer.h",
    "crates/horizon-android/gles2-native/gles2_terrain_renderer.cpp",
    "crates/horizon-android/gles2-native/horizon_gles2_bridge.h",
    "crates/horizon-android/gles2-native/horizon_gles2_bridge.cpp",
]

with tempfile.TemporaryDirectory(prefix="android5-lod-cutout-") as temporary:
    fixture = Path(temporary) / "horizon-078"
    for item in relative:
        source = root / item
        if not source.is_file():
            raise SystemExit(f"Missing fixture source: {source}")
        target = fixture / item
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)

    # Recreate the previously installed fade-out-only native renderer so the
    # patcher must add the missing near-section fade-in transition rather than
    # merely accepting a source that already contains the final implementation.
    native_cpp_path = fixture / relative[4]
    native_cpp = native_cpp_path.read_text(encoding="utf-8")
    final_near_fade = (
        "        const std::uint32_t fade_code = entry.second.lod_dying\n"
        "            ? Gles2LodFade::fade_out(entry.second.lod_dying_at, 0u, lod_now)\n"
        "            : (entry.second.lod_shown_at != Gles2LodFade::TimePoint{}\n"
        "                ? Gles2LodFade::fade_in(entry.second.lod_shown_at, 0u, lod_now) : 0u);\n"
        "        visible.push_back({distance_squared, &entry.second,\n"
        "                           {relative_origin[0], relative_origin[1], relative_origin[2]},\n"
        "                           entry.first, fade_code, 0u, visibility, false});\n"
    )
    previous_near_fade = (
        "        const std::uint32_t fade_code = entry.second.lod_dying\n"
        "            ? Gles2LodFade::fade_out(entry.second.lod_dying_at, 0u, lod_now) : 0u;\n"
        "        visible.push_back({distance_squared, &entry.second,\n"
        "                           {relative_origin[0], relative_origin[1], relative_origin[2]},\n"
        "                           entry.first, fade_code, 0u, visibility, false});\n"
    )
    if native_cpp.count(final_near_fade) != 1:
        raise SystemExit("Native renderer fixture must contain one final near-section fade block")
    native_cpp = native_cpp.replace(final_near_fade, previous_near_fade, 1)
    final_retiring_state = (
        "    if (retiring) {\n"
        "        it->second.lod_dying = true;\n"
        "        it->second.lod_dying_at = Gles2LodFade::Clock::now();\n"
        "    } else {\n"
        "        it->second.lod_dying = false;\n"
        "        it->second.lod_dying_at = Gles2LodFade::TimePoint{};\n"
        "        it->second.lod_shown_at = Gles2LodFade::Clock::now();\n"
        "    }\n"
    )
    previous_retiring_state = (
        "    it->second.lod_dying = retiring;\n"
        "    it->second.lod_dying_at = retiring ? Gles2LodFade::Clock::now() : Gles2LodFade::TimePoint{};\n"
    )
    if native_cpp.count(final_retiring_state) != 1:
        raise SystemExit("Native renderer fixture must contain one final section-retirement state block")
    native_cpp = native_cpp.replace(final_retiring_state, previous_retiring_state, 1)
    native_cpp_path.write_text(native_cpp, encoding="utf-8")

    for _ in range(2):
        if _ == 0:
            subprocess.run([sys.executable, str(patcher), str(fixture)], check=True)
            snapshot = {item: (fixture / item).read_bytes() for item in relative}
            patched_native_cpp = (fixture / relative[4]).read_text(encoding="utf-8")
            if final_near_fade not in patched_native_cpp or final_retiring_state not in patched_native_cpp:
                raise SystemExit("LOD patcher did not restore near-section fade-in and retirement reset")
            backend = (fixture / relative[1]).read_text(encoding="utf-8")
            queue_result = "-> std::result::Result<(), GameLodQueueFailure>"
            if backend.count(queue_result) != 2 or "-> Result<(), GameLodQueueFailure>" in backend:
                raise SystemExit("The GameRendererBackend queue method and native helper must use the std Result with GameLodQueueFailure")
        else:
            subprocess.run([sys.executable, str(patcher), str(fixture)], check=True)
            changed = [item for item in relative if (fixture / item).read_bytes() != snapshot[item]]
            if changed:
                raise SystemExit(f"Cutout patcher replay is not byte-identical: {changed}")
    subprocess.run([sys.executable, str(checker), str(fixture)], check=True)
    # A second checker run catches accidental fixture mutation by validation.
    subprocess.run([sys.executable, str(checker), str(fixture)], check=True)

print("Android 5 GLES2 native LOD cutout patcher fixture/idempotence: OK")
