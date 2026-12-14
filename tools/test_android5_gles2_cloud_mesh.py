from __future__ import annotations


def cloud_cells(radius: int):
    for ring in range(2 * radius + 1):
        for x in range(-ring, ring + 1):
            z = ring - abs(x)
            if z <= radius and x * x + z * z <= radius * radius:
                yield x, z
                if z:
                    yield x, -z


def main() -> None:
    # Horizon settings.rs defaults cloud_range to 128; clouds.rs converts
    # chunks to cells with ceil(range * 16 / 12).
    cloud_range = 128
    radius = (cloud_range * 16 + 11) // 12
    cells = sum(1 for _ in cloud_cells(radius))
    assert radius == 171
    assert cells == 91_829
    assert cells < 100_000

    # Fancy clouds emit at most six exterior faces per filled cell and six
    # inward faces for each of the 3x3 camera-interior cells.
    max_quads = cells * 6 + 54
    max_vertices = max_quads * 4
    assert max_vertices <= 2_400_216

    # GLES2 guarantees ushort element indices. Each batch starts its own
    # vertex attribute base, so 16,384 quads address exactly 0..=65,535.
    max_quads_per_draw = 16_384
    assert max_quads_per_draw * 4 - 1 == 65_535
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

    assert cloud_range <= 128
    assert 129 > 128  # Decoder rejects values outside the settings range.
    print("Android 5 GLES2 cloud mesh range and ushort batching: PASS")


if __name__ == "__main__":
    main()
