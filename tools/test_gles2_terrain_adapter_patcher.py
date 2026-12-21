#!/usr/bin/env python3
"""Exercise the Horizon GLES2 terrain adapter generator without building Horizon."""
from pathlib import Path
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]
PATCHER = ROOT / "patches/horizon-078/gles2-terrain-adapter.py"
SOURCE_LIB = ROOT / "upstream/horizon-078/crates/horizon-client-render/src/lib.rs"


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
        ):
            assert marker in adapter, f"generated terrain adapter is missing {marker}"

        before = adapter_path.read_bytes()
        subprocess.run([sys.executable, str(PATCHER), str(target)], check=True)
        assert adapter_path.read_bytes() == before, "terrain adapter patcher is not idempotent"
        assert (source_dir / "lib.rs").read_text(encoding="utf-8").count(
            "pub mod gles2_terrain;\n"
        ) == 1

    print("PASS: Horizon terrain adapter partition patcher generates stable, idempotent Rust source")


if __name__ == "__main__":
    main()
