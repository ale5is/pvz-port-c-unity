#!/usr/bin/env python3
"""The unified LOD backend patcher must normalize repeated application."""
from pathlib import Path
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]
PATCHER = ROOT / "patches/horizon-078/renderer-unified-lod-backend.py"

OLD_BOUND = "for<'frame> RenderBackend<Frames::Frame<'frame>> + TerrainStreamBackend<Mesh>"
TEST_ANCHOR = "        super::TerrainStreamBackend::update_occlusion(backend, [0.0; 3], 1.0);\n"
TEST_CALLS = """        super::LodStreamBackend::clear_lods(backend);
        super::LodStreamBackend::queue_lods(backend, Vec::new(), Vec::new(), None);
        super::LodStreamBackend::upload_lods(backend, std::time::Duration::from_millis(1));
        let _ = super::LodStreamBackend::lod_detail_columns(backend);
"""


def require(condition: bool, message: str) -> None:
    if not condition:
        raise SystemExit("FAIL: " + message)


with tempfile.TemporaryDirectory(prefix="android5-unified-lod-patcher-") as temp:
    root = Path(temp)
    api = root / "crates/horizon-render-api/src/lib.rs"
    api.parent.mkdir(parents=True)
    repeated = OLD_BOUND + " + LodStreamBackend<Mesh>" * 3
    source = f"""pub trait GameRenderBackend<Frames: FrameFamily, Mesh>:
    {repeated}
{{}}
impl<T, Frames, Mesh> GameRenderBackend<Frames, Mesh> for T
where
    Frames: FrameFamily,
    T: {repeated},
{{}}
#[cfg(test)]
mod tests {{
    fn exercise(backend: &mut dyn Backend) {{
{TEST_ANCHOR}{TEST_CALLS}{TEST_CALLS}    }}
}}
"""
    api.write_text(source, encoding="utf-8")
    command = [sys.executable, str(PATCHER), str(root)]
    first = subprocess.run(command, capture_output=True, text=True)
    require(first.returncode == 0, first.stdout + first.stderr)
    normalized = api.read_bytes()
    text = normalized.decode("utf-8")
    require(text.count("+ LodStreamBackend<Mesh>") == 2,
            "trait and impl must each contain exactly one LOD bound")
    for method in ("clear_lods", "queue_lods", "upload_lods", "lod_detail_columns"):
        require(text.count(f"super::LodStreamBackend::{method}(backend") == 1,
                f"compile-time dispatch must exercise {method} exactly once")
    second = subprocess.run(command, capture_output=True, text=True)
    require(second.returncode == 0, second.stdout + second.stderr)
    require(api.read_bytes() == normalized,
            "second patcher pass must be byte-identical")

print("PASS: unified LOD backend patcher normalizes duplicate bounds/calls and is byte-idempotent.")
