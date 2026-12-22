#!/usr/bin/env python3
"""Test the Android single-window adapter for the desktop WGPU split module."""

from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]
PATCHER = ROOT / "patches/horizon-078/renderer-game-android-split.py"


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def run(patcher: Path, source: Path) -> None:
    result = subprocess.run(
        [sys.executable, str(patcher), str(source)],
        text=True,
        capture_output=True,
    )
    if result.returncode:
        raise AssertionError(
            f"Android split patcher failed\nstdout: {result.stdout}\nstderr: {result.stderr}"
        )


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="android5-game-split-") as temporary:
        source = Path(temporary)
        client_dir = source / "crates/horizon-client/src"
        game_dir = client_dir / "game"
        (game_dir / "split").mkdir(parents=True)
        (client_dir / "game.rs").write_text(
            "mod split;\nstruct Game<'a> { marker: &'a (), split_hud: split::Hud }\n",
            encoding="utf-8",
        )
        (game_dir / "split.rs").write_text(
            "pub(super) struct WgpuCompositor;\n"
            "pub(super) struct Split<'a> { pub(super) host: super::Game<'a> }\n",
            encoding="utf-8",
        )
        (game_dir / "split/hud.rs").write_text(
            "use super::*;\n"
            "pub(super) struct Hud;\n"
            "impl Game<'_> { fn draw_split_hud(&self) {} }\n"
            "impl<'a> Split<'a> { fn prompt_join(&mut self) {} }\n",
            encoding="utf-8",
        )

        rustfmt = shutil.which("rustfmt")
        if rustfmt:
            for path in (client_dir / "game.rs", game_dir / "split.rs", game_dir / "split/hud.rs"):
                formatted = subprocess.run(
                    [rustfmt, "--edition", "2024", "--config", "skip_children=true", str(path)],
                    text=True,
                    capture_output=True,
                )
                if formatted.returncode:
                    raise AssertionError(f"could not format fixture {path.name}: {formatted.stdout}\n{formatted.stderr}")

        run(PATCHER, source)
        game_source = (client_dir / "game.rs").read_text(encoding="utf-8")
        android_split = (game_dir / "split_android.rs").read_text(encoding="utf-8")
        hud_source = (game_dir / "split/hud.rs").read_text(encoding="utf-8")
        require(
            '#[cfg(not(target_os = "android"))]\nmod split;' in game_source
            and '#[cfg(target_os = "android")]\n#[path = "game/split_android.rs"]\nmod split;' in game_source,
            "Game must select the unchanged WGPU split module on desktop and the single-window adapter on Android",
        )
        require(
            "pub(super) struct Split<'a>" in android_split
            and "pub(super) host: Game<'a>" in android_split
            and "pub(super) fn new(mut host: Game<'a>, _res: &'a Arc<Resources>)" in android_split,
            "Android Split adapter must preserve the session wrapper and accept mutable host ownership for fallback normalization",
        )
        clear_guest = android_split.find("host.options.split_guest = false;")
        construct_host = android_split.find("Self { host }")
        require(
            clear_guest >= 0 and construct_host > clear_guest,
            "Android single-window fallback must clear split-guest semantics before returning the host Game",
        )
        require(
            all(marker not in android_split for marker in ("wgpu::", "Compositor", "Window::new", "create_window")),
            "Android single-window adapter must not construct a WGPU compositor or extra window",
        )
        for method in ("suspended", "resumed", "window_event", "device_event", "about_to_wait", "exiting"):
            require(f"self.host.{method}(" in android_split, f"Android Split must delegate {method} to Game")
        require(
            "pub(super) use hud::Hud;" in android_split
            and "fn draw_split_hud(&self)" in hud_source
            and "pub(super) fn options_path() -> Option<std::path::PathBuf>" in android_split,
            "Android must keep the shared split HUD data/draw adapter available",
        )
        require(
            '#[cfg(not(target_os = "android"))]\nimpl<\'a> Split<\'a>' in hud_source,
            "multi-window Split-only HUD controls must remain desktop-only",
        )

        first_game = game_source
        first_hud = hud_source
        first = android_split
        run(PATCHER, source)
        require((client_dir / "game.rs").read_text(encoding="utf-8") == first_game,
                "Game split module selection must be idempotent")
        require((game_dir / "split/hud.rs").read_text(encoding="utf-8") == first_hud,
                "desktop-only Split HUD controls must be gated exactly once")
        require((game_dir / "split_android.rs").read_text(encoding="utf-8") == first,
                "Android split patcher must be idempotent")

        if rustfmt:
            for path in (client_dir / "game.rs", game_dir / "split_android.rs", game_dir / "split/hud.rs"):
                result = subprocess.run(
                    [rustfmt, "--edition", "2024", "--check", str(path)],
                    text=True,
                    capture_output=True,
                )
                if result.returncode:
                    raise AssertionError(f"rustfmt rejected {path.name}: {result.stdout}\n{result.stderr}")

    print("PASS: Android split patcher preserves desktop compositor, delegates one-window events and is idempotent.")


if __name__ == "__main__":
    main()
