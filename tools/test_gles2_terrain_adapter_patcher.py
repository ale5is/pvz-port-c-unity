#!/usr/bin/env python3
"""Exercise the Horizon GLES2 terrain adapter generator without building Horizon."""
from pathlib import Path
import hashlib
import re
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]
PATCHER = ROOT / "patches/horizon-078/gles2-terrain-adapter.py"
SOURCE_LIB = ROOT / "upstream/horizon-078/crates/horizon-client-render/src/lib.rs"
SOURCE_ADAPTER = ROOT / "upstream/horizon-078/crates/horizon-client-render/src/gles2_terrain.rs"
LEGACY_ADAPTER_SHA256 = "8daf562d8e82b7a96e56139ff66c49106c2b3b626d4d949fcdfca6d1da514ec6"


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="pavo-gles2-terrain-patcher-") as temporary:
        target = Path(temporary)
        source_dir = target / "crates/horizon-client-render/src"
        source_dir.mkdir(parents=True)
        (source_dir / "lib.rs").write_bytes(SOURCE_LIB.read_bytes())

        subprocess.run([sys.executable, str(PATCHER), str(target)], check=True)
        lib = (source_dir / "lib.rs").read_text(encoding="utf-8")
        adapter_path = source_dir / "gles2_terrain.rs"
        adapter = adapter_path.read_text(encoding="utf-8")
        assert lib.count("pub mod gles2_terrain;\n") == 1
        for marker in (
            "fn solid_parts_are_grouped(sides: &Sides) -> bool",
            "sides.every(Part::Opaque",
            "sides.every(Part::Cutout",
            "pub opaque: Vec<Gles2TerrainVertex>",
            "pub cutout: Vec<Gles2TerrainVertex>",
            "packed.push(u32::MAX)",
            "packed.push(u32::from(partitioned))",
            "drop(append);",
            "fn packed_solid_ranges_match_native_triangle_vertex_units()",
            "fn converts_safe_grouped_quads_into_distinct_opaque_and_cutout_batches()",
            "fn preserves_legacy_order_when_cutout_overlap_makes_partition_unsafe()",
            "#[cfg(test)]\npub struct Gles2SectionPayload",
            "#[cfg(test)]\npub struct Gles2SectionQueue",
            "#[cfg(test)]\npub fn convert_mesh(",
            "#[cfg(test)]\npub fn sort_translucent_back_to_front(",
            "pub fn visible_solid_triangle_ranges_packed(",
        ):
            assert marker in adapter, f"generated terrain adapter is missing {marker}"

        # The 48-byte CPU converter/queue are regression references only. The
        # production Rust -> C++ upload path uses the 24-byte FFI record and
        # native C++ expands it into the 60-byte GLES2 VBO record.
        for symbol in (
            "pub const OPAQUE_LAYER_BIT",
            "pub const SPRITE_LAYER_MASK",
            "pub const MAX_PENDING_SECTIONS",
            "pub struct AtlasGrid",
            "impl AtlasGrid",
            "pub struct Gles2MaterialFlags",
            "pub fn decode_material_flags(",
            "pub fn blend_animation_rgba(",
            "pub fn animated_sprite_update(",
            "pub struct Gles2TerrainMesh",
            "pub struct Gles2SectionPayload",
            "impl Gles2SectionPayload",
            "pub struct Gles2SectionQueue",
            "impl Gles2SectionQueue",
            "fn append_triangle_list(",
            "pub fn convert_vertex(",
            "pub fn convert_vertex_with_uv_step(",
            "pub fn convert_mesh(",
            "pub fn convert_mesh_with_uv_step(",
            "pub fn convert_section(",
            "pub fn sort_translucent_back_to_front(",
            "pub fn visible_solid_triangle_ranges(",
        ):
            pattern = r"(?m)^#\[cfg\(test\)\]\n(?:#\[[^\n]+\]\n)*" + re.escape(symbol)
            assert len(re.findall(pattern, adapter)) == 1, (
                f"reference-only symbol must be cfg(test): {symbol}"
            )
        assert len(re.findall(
            r"(?m)^#\[cfg\(test\)\]\n#\[repr\(C\)\]\n#\[derive\([^\n]+\)\]\npub struct Gles2TerrainVertex\s*\{",
            adapter,
        )) == 1
        assert adapter.count("#[cfg(test)]\nuse crate::mesher::{SectionMesh, TerrainVertex};") == 1
        assert adapter.count("#[cfg(test)]\nuse std::collections::VecDeque;") == 1
        assert "pub fn visible_solid_triangle_ranges_packed(" in adapter
        assert "#[cfg(test)]\npub fn visible_solid_triangle_ranges_packed(" not in adapter
        for production_symbol in (
            "pub struct AnimatedSpriteUpdate",
            "pub fn blend_animation_rgba_into(",
            "pub fn animated_sprite_update_into(",
            "pub struct Gles2SpriteAnimationTracker",
            "pub fn animation_blend_changed(",
            "pub fn decode_frame_v1_u64(",
        ):
            assert f"#[cfg(test)]\n{production_symbol}" not in adapter, (
                f"live GLES2 helper must remain available in production: {production_symbol}"
            )

        before = adapter_path.read_bytes()
        subprocess.run([sys.executable, str(PATCHER), str(target)], check=True)
        assert adapter_path.read_bytes() == before, "terrain adapter patcher is not idempotent"
        assert (source_dir / "lib.rs").read_text(encoding="utf-8").count(
            "pub mod gles2_terrain;\n"
        ) == 1

    # The checked-in pinned vendor snapshot carries the exact previous adapter.
    # The generator must upgrade this known legacy file, but continue refusing
    # unknown pre-existing implementations.
    legacy = SOURCE_ADAPTER.read_text(encoding="utf-8")
    assert hashlib.sha256(legacy.encode("utf-8")).hexdigest() == LEGACY_ADAPTER_SHA256, (
        "the pinned vendor adapter changed; review and update the explicit legacy migration fixture"
    )
    with tempfile.TemporaryDirectory(prefix="pavo-gles2-terrain-legacy-") as temporary:
        target = Path(temporary)
        source_dir = target / "crates/horizon-client-render/src"
        source_dir.mkdir(parents=True)
        (source_dir / "lib.rs").write_bytes(SOURCE_LIB.read_bytes())
        adapter_path = source_dir / "gles2_terrain.rs"
        adapter_path.write_text(legacy, encoding="utf-8")

        subprocess.run([sys.executable, str(PATCHER), str(target)], check=True)
        upgraded = adapter_path.read_text(encoding="utf-8")
        assert ("#[cfg(test)]\n#[repr(C)]\n#[derive(Clone, Copy, Debug, PartialEq)]\n"
                "pub struct Gles2TerrainVertex") in upgraded
        assert "pub fn visible_solid_triangle_ranges_packed(" in upgraded
        assert "pub fn convert_mesh(" not in upgraded.replace("#[cfg(test)]\npub fn convert_mesh(", "")
        once = adapter_path.read_bytes()
        subprocess.run([sys.executable, str(PATCHER), str(target)], check=True)
        assert adapter_path.read_bytes() == once, "legacy adapter upgrade is not idempotent"

    print("PASS: Horizon terrain adapter partition patcher generates stable, idempotent Rust source")


if __name__ == "__main__":
    main()
