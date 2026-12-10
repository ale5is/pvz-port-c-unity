#!/usr/bin/env python3
"""Enable capability-gated indirect terrain draws on Android.

Horizon already checks both INDIRECT_FIRST_INSTANCE and the adapter's
INDIRECT_EXECUTION downlevel flag. Android was additionally hard-disabled,
forcing one CPU-issued draw per visible section even on devices that expose
the complete supported path. Removing only that platform veto keeps the
existing capability fallback intact.
"""
from pathlib import Path
import sys

OLD = '''        let multi_draw = !cfg!(target_os = "android")
            && device
                .features()
                .contains(wgpu::Features::INDIRECT_FIRST_INSTANCE)
            && adapter
                .get_downlevel_capabilities()
                .flags
                .contains(wgpu::DownlevelFlags::INDIRECT_EXECUTION);'''
NEW = '''        let multi_draw = device
            .features()
            .contains(wgpu::Features::INDIRECT_FIRST_INSTANCE)
            && adapter
                .get_downlevel_capabilities()
                .flags
                .contains(wgpu::DownlevelFlags::INDIRECT_EXECUTION);'''

def patch(source: str) -> str:
    old_count, new_count = source.count(OLD), source.count(NEW)
    if old_count == 1 and new_count == 0:
        return source.replace(OLD, NEW, 1)
    if old_count == 0 and new_count == 1:
        return source
    raise SystemExit(
        f"Android indirect-draw patch: expected one original or patched block "
        f"(original={old_count}, patched={new_count})"
    )

def self_test() -> None:
    sample = OLD + "\n"
    patched = patch(sample)
    assert NEW in patched
    assert patch(patched) == patched
    assert "INDIRECT_FIRST_INSTANCE" in patched
    assert "INDIRECT_EXECUTION" in patched
    assert "!cfg!(target_os = \"android\")" not in patched
    print("Android indirect-draw patch self-test passed; capability checks and fallback preserved.")

def main() -> None:
    if len(sys.argv) == 2 and sys.argv[1] == "--self-test":
        self_test()
        return
    if len(sys.argv) != 2:
        raise SystemExit("usage: patch_android_renderer.py HORIZON_STAGE | --self-test")
    path = Path(sys.argv[1]).resolve() / "crates/horizon-client-render/src/gfx.rs"
    if not path.is_file():
        raise SystemExit(f"Horizon renderer source not found: {path}")
    path.write_text(patch(path.read_text(encoding="utf-8")), encoding="utf-8")
    print("Android renderer: enabled indirect terrain multi-draw when the GPU/device explicitly supports it; unsupported devices retain the direct-draw fallback.")

if __name__ == "__main__":
    main()
