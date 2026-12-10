#!/usr/bin/env python3
"""Restore Android's opt-in indirect draw path and Starling's GPU-specific sky order.

Horizon 0.7.8 vetoes multi-draw on Android. Restore 0.7.7's opt-in,
capability-gated path: GPU batching must be enabled and the adapter must support it.
Also use Starling 0.9.1's measured Late Sky default: normal sky order on Mali,
Late Sky on other adapters. Neither change alters resolution or world detail.
"""
from pathlib import Path
import sys

OLD_FEATURES = '''        | (adapter.features()
            & (if compatibility || mobile {
                wgpu::Features::empty()
            } else {
                wgpu::Features::INDIRECT_FIRST_INSTANCE
                    | if mobile {
                        wgpu::Features::empty()
                    } else {
                        wgpu::Features::MAPPABLE_PRIMARY_BUFFERS
                    }
            } | wgpu::Features::TEXTURE_FORMAT_16BIT_NORM
                | wgpu::Features::TEXTURE_ADAPTER_SPECIFIC_FORMAT_FEATURES
                | wgpu::Features::RG11B10UFLOAT_RENDERABLE
                | wgpu::Features::SUBGROUP
                | wgpu::Features::VERTEX_WRITABLE_STORAGE
                | wgpu::Features::CLEAR_TEXTURE
                | wgpu::Features::TEXTURE_ATOMIC));'''
NEW_FEATURES = '''        | (adapter.features()
            & (if compatibility {
                wgpu::Features::empty()
            } else if mobile {
                // Match 0.7.7: Android batching is opt-in (compatibility=false); request
                // this only when the adapter advertises it. Multi-draw also
                // requires INDIRECT_EXECUTION after device creation.
                wgpu::Features::INDIRECT_FIRST_INSTANCE
            } else {
                wgpu::Features::INDIRECT_FIRST_INSTANCE | wgpu::Features::MAPPABLE_PRIMARY_BUFFERS
            } | wgpu::Features::TEXTURE_FORMAT_16BIT_NORM
                | wgpu::Features::TEXTURE_ADAPTER_SPECIFIC_FORMAT_FEATURES
                | wgpu::Features::RG11B10UFLOAT_RENDERABLE
                | wgpu::Features::SUBGROUP
                | wgpu::Features::VERTEX_WRITABLE_STORAGE
                | wgpu::Features::CLEAR_TEXTURE
                | wgpu::Features::TEXTURE_ATOMIC));'''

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
OLD_LATE_SKY = "            late_sky_on: true,"
NEW_LATE_SKY = '            late_sky_on: !adapter_info.name.to_ascii_lowercase().contains("mali"),'


def replace_once(source: str, old: str, new: str, label: str) -> str:
    old_count, new_count = source.count(old), source.count(new)
    if old_count == 1 and new_count == 0:
        return source.replace(old, new, 1)
    if old_count == 0 and new_count == 1:
        return source
    raise SystemExit(
        f"{label}: expected one original or patched block "
        f"(original={old_count}, patched={new_count})"
    )


def patch(source: str) -> str:
    source = replace_once(
        source, OLD_FEATURES, NEW_FEATURES, "Android indirect-first-instance feature request"
    )
    source = replace_once(source, OLD, NEW, "Android indirect terrain multi-draw")
    return replace_once(source, OLD_LATE_SKY, NEW_LATE_SKY, "GPU-specific Late Sky default")


def self_test() -> None:
    sample = OLD_FEATURES + "\n" + OLD + "\n" + OLD_LATE_SKY + "\n"
    patched = patch(sample)
    mobile_branch = NEW_FEATURES.split("} else if mobile {", 1)[1].split("} else {", 1)[0]
    assert NEW_FEATURES in patched
    assert NEW in patched
    assert "if compatibility" in NEW_FEATURES
    assert "INDIRECT_FIRST_INSTANCE" in mobile_branch
    assert "MAPPABLE_PRIMARY_BUFFERS" not in mobile_branch
    assert "INDIRECT_EXECUTION" in patched
    assert 'let multi_draw = !cfg!(target_os = "android")' not in patched
    assert NEW_LATE_SKY in patched
    assert 'contains("mali")' in NEW_LATE_SKY
    assert patch(patched) == patched
    print("Android renderer patch self-test passed; indirect draws remain opt-in and capability-gated; Late Sky defaults by GPU vendor.")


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
    print("Android renderer: restored 0.7.7 opt-in, capability-gated indirect terrain multi-draw; unsupported GPUs retain direct draws.")


if __name__ == "__main__":
    main()
