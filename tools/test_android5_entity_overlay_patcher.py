from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PATCHER = ROOT / "patches/horizon-078/gles2-entity-overlay-textures.py"
CHECKER = ROOT / "tools/check_android5_entity_overlay.py"
UPSTREAM = ROOT / "upstream/horizon-078"
RELATIVE = "crates/horizon-client/src/android/gles2_egl.rs"

OLD_ENTITY_PREDICATE = "frame.entities.iter().any(|vertex| {\n            let overlay = vertex.layer & 0xffff;\n            let tier_or_oit = vertex.layer & 0x01ff_0000;\n            !matches!(overlay, 0 | 1 | 5 | 6 | 7 | 8 | 9 | 10 | 11 | 12 | 13 | 14 | 15 | 16..=31 | 32 | 33 | 34 | 35 | 36) || tier_or_oit != 0\n        })"
OLD_ADDITIVE_PREDICATE = "frame.additive.iter()\n            .any(|vertex| (vertex.layer & 0x01ff_ffff) != 0)"
OLD_FILTER = "&[0, 7, 8, 9, 10, 36]"
OLD_ERROR = "entity overlays outside vanilla default, hurt-red, TNT-flash, creeper-swell, beacon beam, item-glint, armor-glint, End portal, water-mask, shadow, particle, translucent-item, text, breaking-crack or EnergySwirl materials; HDR tiers or OIT materials"


def run(*args: str, success: bool = True) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(args, capture_output=True, text=True)
    if (result.returncode == 0) != success:
        raise SystemExit(f"Unexpected result for {' '.join(args)}\nstdout={result.stdout}\nstderr={result.stderr}")
    return result


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="android5-entity-overlay-") as temp:
        root = Path(temp)
        generated = root / RELATIVE
        generated.parent.mkdir(parents=True, exist_ok=True)
        generated.write_text("\n".join(("if !super::gles2_native::entity_quad_metadata_is_valid(frame.entities)", OLD_ENTITY_PREDICATE, OLD_ADDITIVE_PREDICATE, OLD_FILTER, OLD_ERROR, "frame_glint_alpha, frame_glint_ticks, true, false, false, false, false,")) + "\n", encoding="utf-8")
        overlay_source = root / "crates/horizon-client-render/src/overlay.rs"
        overlay_source.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(UPSTREAM / "crates/horizon-client-render/src/overlay.rs", overlay_source)
        beacon_source = root / "crates/horizon-client-render/src/block_entity_render.rs"
        beacon_source.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(UPSTREAM / "crates/horizon-client-render/src/block_entity_render.rs", beacon_source)
        entity_shader = root / "crates/horizon-client-render/src/entity.wgsl"
        entity_shader.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(UPSTREAM / "crates/horizon-client-render/src/entity.wgsl", entity_shader)
        for relative in (
            "crates/horizon-client-render/src/gfx.rs",
            "crates/horizon-client-render/src/gfx/entity_batch.rs",
            "crates/horizon-client/src/android/gles2_game_backend.rs",
        ):
            destination = root / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(UPSTREAM / relative, destination)
        generated_shader = root / "crates/horizon-android/gles2-native/gles2_terrain_renderer.cpp"
        generated_shader.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / "tools/gles2-hud-prototype/app/src/main/cpp/gles2_terrain_renderer.cpp", generated_shader)
        build_script = root / "crates/horizon-android/build.rs"
        build_script.parent.mkdir(parents=True, exist_ok=True)
        build_script.write_text(
            'cc::Build::new().file(native.join("gles2_terrain_renderer.cpp"));\n',
            encoding="utf-8",
        )

        red = run(sys.executable, str(CHECKER), str(root), success=False)
        if "admit the exact vanilla entity/additive overlay set" not in red.stderr:
            raise SystemExit("TDD RED did not fail on the unpatched overlay gate")
        print("TDD RED: pristine Runtime overlay guard/filter fails the parity checker")

        run(sys.executable, str(PATCHER), str(root))
        patched = generated.read_text(encoding="utf-8")
        run(sys.executable, str(CHECKER), str(root))
        run(sys.executable, str(PATCHER), str(root))
        if generated.read_text(encoding="utf-8") != patched:
            raise SystemExit("Overlay patcher is not byte-idempotent")
        if OLD_ENTITY_PREDICATE in patched or OLD_ADDITIVE_PREDICATE in patched or OLD_FILTER in patched or OLD_ERROR in patched:
            raise SystemExit("Overlay patcher left a stale guard/filter/diagnostic")

        conflict = root / "conflict"
        conflict_file = conflict / RELATIVE
        conflict_file.parent.mkdir(parents=True, exist_ok=True)
        new_entity_guard = "frame.entities.iter().any(|vertex| !entity_overlay_supported(vertex.layer))"
        conflict_file.write_text(patched + "\n" + new_entity_guard, encoding="utf-8")
        run(sys.executable, str(PATCHER), str(conflict), success=False)

    print("Entity OverlayTexture/Beacon admission patcher TDD, exact replacements, idempotence and conflict rejection: PASS")


if __name__ == "__main__":
    main()
