from __future__ import annotations

from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
CPP = ROOT / "tools/gles2-hud-prototype/app/src/main/cpp/gles2_weather_renderer.cpp"
HEADER = ROOT / "tools/gles2-hud-prototype/app/src/main/cpp/gles2_weather_renderer.h"
PATCHER = ROOT / "patches/horizon-078/renderer-gles2-game-backend.py"

def cloud_cells(radius: int):
    for ring in range(2 * radius + 1):
        for x in range(-ring, ring + 1):
            z = ring - abs(x)
            if z <= radius and x * x + z * z <= radius * radius:
                yield x, z
                if z:
                    yield x, -z


def main() -> None:
    # The Frame v1/settings contract still accepts 0..=128, but the GLES2
    # low-memory profile clamps geometry generation to 64 chunks.
    cloud_range = 128
    effective_range = min(cloud_range, 64)
    radius = (effective_range * 16 + 11) // 12
    cells = sum(1 for _ in cloud_cells(radius))
    assert effective_range == 64
    assert radius == 86
    assert cells == 23_217
    max_native_cells = 30_000
    assert cells <= max_native_cells

    # Fancy clouds emit at most six exterior faces per filled cell and six
    # inward faces for each of the 3x3 camera-interior cells.
    max_native_vertices = max_native_cells * 6 * 4 + 54 * 4
    assert max_native_vertices == 720_216
    max_vertices = (cells * 6 + 54) * 4
    assert max_vertices <= max_native_vertices

    # C++ applies one 12 MiB budget to vertex and ushort index buffers before
    # any GL object/program allocation. Exercise exact byte boundaries.
    max_buffer_bytes = 12 * 1024 * 1024
    within_budget = lambda vertex_bytes, index_bytes: (
        vertex_bytes <= max_buffer_bytes and index_bytes <= max_buffer_bytes - vertex_bytes
    )
    assert within_budget(max_buffer_bytes - 1, 0)  # one byte below
    assert within_budget(max_buffer_bytes, 0)      # exactly at cap
    assert not within_budget(max_buffer_bytes + 1, 0)
    max_index_bytes = min(max_native_vertices // 4, 16_384) * 6 * 2
    assert within_budget(max_native_vertices * 16, max_index_bytes)
    assert max_native_vertices * 16 + max_index_bytes <= max_buffer_bytes

    # GLES2 guarantees ushort element indices. Each batch starts its own
    # vertex attribute base, so 16,384 quads address exactly 0..=65,535.
    max_quads_per_draw = 16_384
    assert max_quads_per_draw * 4 - 1 == 65_535
    max_quads = max_vertices // 4
    for quad_count in (1, max_quads_per_draw, max_quads_per_draw + 1, max_quads):
        batches = (quad_count + max_quads_per_draw - 1) // max_quads_per_draw
        remaining = quad_count
        for _ in range(batches):
            batch_quads = min(remaining, max_quads_per_draw)
            max_local_index = batch_quads * 4 - 1
            assert max_local_index <= 65_535
            assert batch_quads * 6 <= 98_304
            remaining -= batch_quads
        assert remaining == 0

    assert 0 <= cloud_range <= 128
    assert not (0 <= 129 <= 128)  # Input validity remains the original wire/settings range.

    patcher = PATCHER.read_text(encoding="utf-8")
    for marker in (
        "pub const MAX_NATIVE_CLOUD_RANGE_CHUNKS: i32 = 64;",
        "pub const MAX_NATIVE_CLOUD_CELLS: usize = 30_000;",
        "pub const MAX_NATIVE_CLOUD_VERTICES: usize = MAX_NATIVE_CLOUD_CELLS * 6 * 4 + 54 * 4;",
        "if !(0..=128).contains(&input.range)",
        "let effective_range = input.range.min(MAX_NATIVE_CLOUD_RANGE_CHUNKS);",
        "key.radius = (effective_range * 16 + 11) / 12;",
        "vertex_count > MAX_NATIVE_CLOUD_VERTICES",
        "range: 129,",
        "assert!(mesh.prepare(&input).is_err());",
        "range_128_is_clamped_to_64_chunks_and_stays_within_native_cloud_budgets",
    ):
        assert marker in patcher, f"Rust cloud patcher missing {marker}"

    header = HEADER.read_text(encoding="utf-8")
    cpp = CPP.read_text(encoding="utf-8")
    for marker in (
        "kMaxNativeCloudCells = 30'000u",
        "kMaxNativeCloudVertices = kMaxNativeCloudCells * 6u * 4u + 54u * 4u",
        "kMaxNativeCloudBufferBytes = 12u * 1024u * 1024u",
        "cloud_buffer_bytes_within_budget",
        "kMaxNativeCloudVertices == 720'216u",
        "kMaxNativeCloudBufferBytes - 1u",
        "kMaxNativeCloudBufferBytes, 0u",
        "kMaxNativeCloudBufferBytes + 1u",
    ):
        assert marker in header, f"C++ cloud header missing {marker}"
    cloud_prepare = cpp.index("bool Gles2CloudRenderer::prepare(")
    cloud_draw = cpp.index("bool Gles2CloudRenderer::draw(", cloud_prepare)
    cloud_prepare_body = cpp[cloud_prepare:cloud_draw]
    budget_check = cloud_prepare_body.index("if (!cloud_buffer_bytes_within_budget(required, required_index_bytes))")
    for allocation in ("if (!create_program())", "glGenBuffers(2, replacements)", "glBufferData(GL_ARRAY_BUFFER"):
        assert budget_check < cloud_prepare_body.index(allocation), f"cloud byte budget must precede {allocation}"
    assert "count > kMaxNativeCloudVertices" in cpp
    assert "required_index_bytes = required_indices * sizeof(GLushort)" in cpp

    print("Android 5 GLES2 cloud clamp, 30k/720216/12MiB caps and ushort batching: PASS")


if __name__ == "__main__":
    main()
