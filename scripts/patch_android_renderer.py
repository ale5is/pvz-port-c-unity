#!/usr/bin/env python3
"""Enable capability-gated indirect terrain multi-draw on Android Vulkan.

Horizon 0.7.8 suppresses INDIRECT_FIRST_INSTANCE on every Android backend and
vetoes multi-draw after device creation. Request only that feature on Android
Vulkan when the adapter advertises it; do not enable unrelated compute features
or MAPPABLE_PRIMARY_BUFFERS. The renderer still checks INDIRECT_EXECUTION, so
unsupported adapters retain the existing direct-draw fallback.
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
            & (if mobile {
                if adapter.get_info().backend == wgpu::Backend::Vulkan {
                    // Restore 0.7.7's indirect-draw path, but select it automatically by
                    // Vulkan capability instead of relying on the unused GPU_BATCHING flag.
                    wgpu::Features::INDIRECT_FIRST_INSTANCE
                } else {
                    wgpu::Features::empty()
                }
            } else if compatibility {
                wgpu::Features::empty()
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
    return replace_once(source, OLD, NEW, "Android indirect terrain multi-draw")


def self_test() -> None:
    sample = OLD_FEATURES + "\n" + OLD + "\n"
    patched = patch(sample)
    mobile_branch = NEW_FEATURES.split("if mobile {", 1)[1].split("} else if compatibility", 1)[0]
    assert NEW_FEATURES in patched
    assert NEW in patched
    assert "adapter.get_info().backend == wgpu::Backend::Vulkan" in mobile_branch
    assert "INDIRECT_FIRST_INSTANCE" in mobile_branch
    assert "MAPPABLE_PRIMARY_BUFFERS" not in mobile_branch
    assert "INDIRECT_EXECUTION" in patched
    assert 'let multi_draw = !cfg!(target_os = "android")' not in patched
    assert patch(patched) == patched
    print("Android Vulkan indirect-draw patch self-test passed; feature and downlevel checks preserve direct-draw fallback.")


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
    print("Android renderer: indirect terrain multi-draw auto-enabled only on Vulkan adapters advertising both required capabilities; others retain direct draws.")


if __name__ == "__main__":
    main()
