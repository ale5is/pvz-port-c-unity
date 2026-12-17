#!/usr/bin/env python3
"""Exercise display backend patching, checker coverage and byte-idempotence."""
from __future__ import annotations

from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


workspace = Path(__file__).resolve().parents[1]
if len(sys.argv) != 2:
    raise SystemExit("usage: test_android5_display_backend_patcher.py <horizon-source-root>")
upstream = Path(sys.argv[1]).resolve()
patcher = workspace / "patches/horizon-078/renderer-display-backend.py"
checker = workspace / "tools/check_android5_display_backend.py"
loading_template = workspace / "patches/horizon-078/renderer-loading-gles2.py"
if "pub(crate) trait GameRendererBackend:" not in loading_template.read_text(encoding="utf-8"):
    raise SystemExit("FAIL: renderer-loading-gles2 template must expose GameRendererBackend within the crate")


def run(command: list[str], expected: int = 0) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    if result.returncode != expected:
        raise SystemExit(
            f"Unexpected exit {result.returncode} (wanted {expected}): {' '.join(command)}\n"
            f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        )
    return result


with tempfile.TemporaryDirectory(prefix="android5-display-backend-") as temporary:
    root = Path(temporary)
    game_dir = root / "crates/horizon-client/src/game"
    android_dir = root / "crates/horizon-client/src/android"
    game_dir.mkdir(parents=True)
    android_dir.mkdir(parents=True)
    shutil.copy2(upstream / "crates/horizon-client/src/game/android_input.rs", game_dir / "android_input.rs")
    shutil.copy2(upstream / "crates/horizon-client/src/android/display.rs", android_dir / "display.rs")
    shutil.copy2(upstream / "crates/horizon-client/src/android/launcher.rs", android_dir / "launcher.rs")
    game_path = root / "crates/horizon-client/src/game.rs"
    game_source = (upstream / "crates/horizon-client/src/game.rs").read_text(encoding="utf-8")
    trait_anchor = "struct Game<'a> {"
    trait_fixture = """trait GameRendererBackend:
    horizon_render_api::NativeGameRenderBackend<
        horizon_client_render::gfx::HorizonFrameFamily,
        horizon_client::mesher::SectionMesh,
    >
{
    fn screen_size(&self) -> [u32; 2];
}

"""
    if game_source.count(trait_anchor) != 1 or "trait GameRendererBackend:" in game_source:
        raise SystemExit("Fixture setup expected pristine Game source without GameRendererBackend")
    game_source = game_source.replace(trait_anchor, trait_fixture + trait_anchor, 1)
    game_path.write_text(game_source, encoding="utf-8")

    run([sys.executable, str(patcher), str(root)])
    run([sys.executable, str(checker), str(root)])
    generated = (
        game_path,
        android_dir / "display.rs",
        game_dir / "android_input.rs",
    )
    first = {path: path.read_bytes() for path in generated}
    run([sys.executable, str(patcher), str(root)])
    for path, content in first.items():
        if path.read_bytes() != content:
            raise SystemExit(f"FAIL: patcher is not byte-idempotent for {path.relative_to(root)}")
    run([sys.executable, str(checker), str(root)])

    # The checker must reject a regression to concrete WGPU state and must not
    # accept accidental normalization of Loading's intentionally ignored Err.
    display_path = android_dir / "display.rs"
    content = display_path.read_text(encoding="utf-8")
    content = content.replace(
        "let current_size = crate::game::GameRendererBackend::screen_size(renderer);",
        "let current_size = [renderer.config.width, renderer.config.height];",
        1,
    )
    display_path.write_text(content, encoding="utf-8")
    run([sys.executable, str(checker), str(root)], expected=1)
    display_path.write_bytes(first[display_path])

    game_content = game_path.read_text(encoding="utf-8")
    game_content = game_content.replace(
        "let _ = crate::display::apply(w, r);",
        "if let Err(error) = crate::display::apply(w, r) { self.error = Some(error.into()); }",
        1,
    )
    game_path.write_text(game_content, encoding="utf-8")
    run([sys.executable, str(checker), str(root)], expected=1)

print("PASS: display backend patcher is byte-idempotent; checker covers backend dispatch, three callers, None guards and distinct error policies.")
