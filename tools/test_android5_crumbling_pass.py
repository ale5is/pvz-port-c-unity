#!/usr/bin/env python3
"""CPU fixtures for the packed destroy-stage atlas and mediump-local sampling."""
from math import floor, isclose
from pathlib import Path
import subprocess
import sys

CHECKER = Path(__file__).with_name("check_android5_crumbling_pass.py")

def stage_light(u: float, v: float) -> tuple[float, float]:
    quantize = lambda value: int(round(max(0.0, min(1.0, value)) * 65535.0))
    packed = quantize(u) | (quantize(v) << 16)
    return (packed & 0xffff) / 65535.0, (packed >> 16) / 65535.0

def copied_origin(origin: tuple[float, float], atlas: tuple[int, int],
                  sprite: tuple[int, int]) -> tuple[int, int]:
    pixel = tuple(floor(origin[i] * atlas[i] + 0.5) for i in range(2))
    assert 0 <= pixel[0] <= atlas[0] - sprite[0]
    assert 0 <= pixel[1] <= atlas[1] - sprite[1]
    return pixel

def crumbling_local_uv(uv: tuple[float, float], sprite: tuple[int, int]) -> tuple[float, float]:
    local = tuple(min(floor((uv[i] - floor(uv[i])) * sprite[i]), sprite[i] - 1) for i in range(2))
    return tuple((local[i] + 0.5) / sprite[i] for i in range(2))

def packed_stage_indices(origins: list[tuple[int, int]]) -> tuple[list[int], list[tuple[int, int]]]:
    unique: list[tuple[int, int]] = []
    indices: list[int] = []
    for origin in origins:
        if origin not in unique:
            if len(unique) == 10:
                raise ValueError("more than ten vanilla destroy stages")
            unique.append(origin)
        indices.append(unique.index(origin))
    return indices, unique

def directional_light_enabled(normal_w: float) -> bool:
    # Horizon's entity shader only applies minecraft_mix_light when abs(w)>=0.5.
    return abs(normal_w) >= 0.5

def packed_slot(stage: int) -> tuple[int, int]:
    assert 0 <= stage < 10
    return (stage % 4) * 64, (stage // 4) * 64

def packed_stage_uv(uv: tuple[float, float], sprite: tuple[int, int], stage: int) -> tuple[float, float]:
    slot_x, slot_y = packed_slot(stage)
    local_x = min(floor((uv[0] - floor(uv[0])) * sprite[0]), sprite[0] - 1)
    local_y = min(floor((uv[1] - floor(uv[1])) * sprite[1]), sprite[1] - 1)
    return ((slot_x + local_x + 0.5) / 256.0, (slot_y + local_y + 0.5) / 192.0)

def main() -> None:
    subprocess.run([sys.executable, str(CHECKER)], check=True)
    for origin in ((0.0, 0.0), (0.5, 0.25), (0.75, 0.5), (0.125, 0.75)):
        packed = stage_light(*origin)
        for atlas in ((256, 256), (1024, 1024), (2048, 1024)):
            for sprite in ((16, 16), (32, 16), (64, 32)):
                pixel_origin = copied_origin(packed, atlas, sprite)
                assert pixel_origin[0] + sprite[0] <= atlas[0]
                assert pixel_origin[1] + sprite[1] <= atlas[1]
                # The shader addresses a 64px slot in the packed atlas. Standard
                # model UVs lie on binary 1/16 steps and remain exact in GLES2
                # mediump; the 16-bit source origin was already resolved on CPU.
                for uv in ((0.0, 0.0), (0.5, 0.5), (1.0, 1.0), (-0.25, 1.25), (1.75, -1.5)):
                    sample = crumbling_local_uv(uv, sprite)
                    assert 0.0 < sample[0] <= 1.0 and 0.0 < sample[1] <= 1.0
                    assert isclose(sample[0] * sprite[0] % 1.0, 0.5, abs_tol=1e-7)
                    assert isclose(sample[1] * sprite[1] % 1.0, 0.5, abs_tol=1e-7)
                    # Quantizing the source model UV to mediump's 10-bit step
                    # preserves these vanilla 1/16-grid sample addresses.
                    mediump_uv = tuple(round(value * 1024.0) / 1024.0 for value in uv)
                    assert crumbling_local_uv(mediump_uv, sprite) == sample
                    packed = packed_stage_uv(uv, sprite, 9)
                    assert 64 / 256 < packed[0] < 128 / 256
                    assert 128 / 192 < packed[1] < 192 / 192
                    assert isclose(packed[0] * 256 - 64, floor((uv[0] - floor(uv[0])) * sprite[0]) + 0.5, abs_tol=1e-7)
                    assert isclose(packed[1] * 192 - 128, floor((uv[1] - floor(uv[1])) * sprite[1]) + 0.5, abs_tol=1e-7)
    assert stage_light(-1.0, 2.0) == (0.0, 1.0)
    for normal_w, expected in ((0.0, False), (1.0 / 127.0, False), (1.0, True), (-1.0, True)):
        assert directional_light_enabled(normal_w) is expected
    # A/B/A keeps source draw order while reusing the first-seen packed slots.
    indices, unique = packed_stage_indices([(8, 16), (24, 32), (8, 16), (40, 48), (24, 32)])
    assert indices == [0, 1, 0, 2, 1]
    assert unique == [(8, 16), (24, 32), (40, 48)]
    assert [packed_slot(index) for index in indices] == [(0, 0), (64, 0), (0, 0), (128, 0), (64, 0)]
    assert [packed_slot(index) for index in range(10)][-1] == (64, 128)
    try:
        packed_stage_indices([(index * 8, 0) for index in range(11)])
    except ValueError:
        pass
    else:
        raise AssertionError("the packed stage atlas must reject an eleventh unique destroy stage")
    print("PASS: 16-bit origin -> CPU pixel copy into the 4x3 packed atlas and GLES2-mediump UV fixtures")
    print("PASS: interleaved A/B/A stages preserve source draw order and reuse their packed slots")

if __name__ == "__main__":
    main()
