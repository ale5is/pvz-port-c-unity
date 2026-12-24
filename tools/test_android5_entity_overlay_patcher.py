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

OLD_GUARD = "(overlay != 0 && overlay != 7 && overlay != 8 && overlay != 9 && overlay != 10 && overlay != 11 && overlay != 12 && overlay != 13 && overlay != 14 && overlay != 15 && overlay != 32 && overlay != 33 && overlay != 34 && overlay != 35 && overlay != 36) || tier_or_oit != 0"
OLD_FILTER = "&[0, 7, 8, 9, 10, 36]"
OLD_ERROR = "entity overlays other than item-glint, armor-glint, vanilla End portals, water mask, entity shadows, translucent-layer particles, translucent items, polygon-offset text, breaking cracks and vanilla energy swirls; HDR tiers or OIT materials"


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
        generated.write_text("\n".join((OLD_GUARD, OLD_FILTER, OLD_ERROR)) + "\n", encoding="utf-8")
        overlay_source = root / "crates/horizon-client-render/src/overlay.rs"
        overlay_source.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(UPSTREAM / "crates/horizon-client-render/src/overlay.rs", overlay_source)
        beacon_source = root / "crates/horizon-client-render/src/block_entity_render.rs"
        beacon_source.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(UPSTREAM / "crates/horizon-client-render/src/block_entity_render.rs", beacon_source)
        entity_shader = root / "crates/horizon-client-render/src/entity.wgsl"
        entity_shader.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(UPSTREAM / "crates/horizon-client-render/src/entity.wgsl", entity_shader)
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
        if "admit the exact vanilla overlay set" not in red.stderr:
            raise SystemExit("TDD RED did not fail on the unpatched overlay gate")
        print("TDD RED: pristine Runtime overlay guard/filter fails the parity checker")

        run(sys.executable, str(PATCHER), str(root))
        patched = generated.read_text(encoding="utf-8")
        run(sys.executable, str(CHECKER), str(root))
        run(sys.executable, str(PATCHER), str(root))
        if generated.read_text(encoding="utf-8") != patched:
            raise SystemExit("Overlay patcher is not byte-idempotent")
        if OLD_GUARD in patched or OLD_FILTER in patched or OLD_ERROR in patched:
            raise SystemExit("Overlay patcher left a stale guard/filter/diagnostic")

        conflict = root / "conflict"
        conflict_file = conflict / RELATIVE
        conflict_file.parent.mkdir(parents=True, exist_ok=True)
        conflict_file.write_text(patched + "\n" + patched.splitlines()[0], encoding="utf-8")
        run(sys.executable, str(PATCHER), str(conflict), success=False)

    print("Entity OverlayTexture/Beacon admission patcher TDD, exact replacements, idempotence and conflict rejection: PASS")


if __name__ == "__main__":
    main()
