#!/usr/bin/env python3
"""Check the generated Game upload helper and its WGPU-only call boundary."""
import sys
from pathlib import Path

if len(sys.argv) != 2:
    raise SystemExit("usage: check_android5_game_stream_upload.py <horizon-source-root>")
root = Path(sys.argv[1]).resolve()
game_path = root / "crates/horizon-client/src/game.rs"
helper_path = root / "crates/horizon-client/src/game/stream_upload.rs"
if not game_path.is_file() or not helper_path.is_file():
    raise SystemExit("BLOCKED: generated Game streaming helper is missing")
game = game_path.read_text(encoding="utf-8")
helper = helper_path.read_text(encoding="utf-8")

for marker in (
    "mod stream_upload;",
    "stream_upload::drain(",
    "renderer.upload_section(key, mesh, eye_in_section)",
    "renderer.upload_wait()",
    "self.streaming.free(outcome.free);",
):
    if marker not in game:
        raise SystemExit(f"BLOCKED: Game WGPU adapter is missing {marker}")
for marker in (
    "pending.extract_if(.., |(key, _)| fresh.contains(key) || !loaded(*key))",
    "pending.sort_unstable_by_key(|(key, _)| std::cmp::Reverse(distance(key)))",
    "budget.allows(bytes, started.elapsed())",
    "budget.record(bytes)",
    "Duration::from_millis(2)",
    "pending.push((key, mesh));",
    "pub(super) free: Vec<(SectionKey, Mesh)>",
    "automatic_desktop_queue_keeps_its_two_millisecond_slice",
    "failed_upload_retains_source_mesh_and_unvisited_queue",
):
    if marker not in helper:
        raise SystemExit(f"BLOCKED: backend-neutral upload helper is missing {marker}")
if "wgpu::" in helper or "winit::" in helper or "gles2_" in helper or "Runtime" in helper:
    raise SystemExit("BLOCKED: CPU upload policy acquired a graphics backend dependency")
if game.count("stream_upload::drain(") != 1:
    raise SystemExit("BLOCKED: Game must have exactly one section upload drain call")
if ("fn upload_wait(&self) -> Duration { Duration::ZERO }" not in game
        or "fn upload_wait(&self) -> Duration {\n        self.last_wait\n    }" not in game):
    raise SystemExit("BLOCKED: WGPU wait timing must be exposed through GameRendererBackend")
print("PASS: Game section upload policy is backend-neutral, fallible, and adapted through WGPU.")
