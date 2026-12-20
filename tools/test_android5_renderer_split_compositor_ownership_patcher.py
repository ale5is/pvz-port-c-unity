#!/usr/bin/env python3
"""Exercise first insertion, ownership failures and idempotence on pinned Horizon sources."""

from __future__ import annotations

import hashlib
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "upstream/horizon-078"
PATCHER = ROOT / "patches/horizon-078/renderer-split-compositor-ownership.py"
CHECKER = ROOT / "tools/check_android5_renderer_split_compositor_ownership.py"
COMPOSITOR = "crates/horizon-client-render/src/gfx/compositor.rs"
GFX = "crates/horizon-client-render/src/gfx.rs"


def require(condition: bool, message: str) -> None:
    if not condition:
        raise SystemExit(message)


def run_checker(root: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(CHECKER), str(root)],
        capture_output=True,
        text=True,
        check=False,
    )


def copy_fixture(destination: Path) -> None:
    for relative in (COMPOSITOR, GFX):
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(SOURCE / relative, target)


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="android5-split-compositor-ownership-") as temporary:
        root = Path(temporary) / "horizon-078"
        copy_fixture(root)
        compositor_path = root / COMPOSITOR
        gfx_path = root / GFX
        original_compositor = compositor_path.read_text(encoding="utf-8")
        original_gfx = gfx_path.read_text(encoding="utf-8")
        original_digest = digest(compositor_path)
        original_gfx_digest = digest(gfx_path)
        old_config_start = original_compositor.index("        let config = wgpu::SurfaceConfiguration {")
        old_config_end = original_compositor.index("\n        };", old_config_start) + len("\n        };")
        old_config = original_compositor[old_config_start:old_config_end]
        old_constructor_signature = original_compositor[
            original_compositor.index("    pub fn new(\n"):original_compositor.index("    ) -> Result<Self> {", original_compositor.index("    pub fn new(\n"))
            + len("    ) -> Result<Self> {")
        ]

        # These are the actual pinned-source failure modes, not a hand-written model:
        # the spare is taken before Compositor::new can reject capabilities, and
        # take_back unconditionally replaces the existing Option<Surface>.
        require(
            "            .take();\n        let surface = match spare {" in original_compositor,
            "pinned compositor fixture no longer contains the original early Surface extraction",
        )
        require(
            "pub fn take_back(&self, compositor: Compositor) {" in original_compositor
            and "= Some(compositor.surface);" in original_compositor,
            "pinned compositor fixture no longer contains the original unconditional take_back replacement",
        )
        require(
            "            previous.map(Self::replacement_context),\n" in original_gfx,
            "pinned gfx.rs no longer contains the unconditional replacement_context selection",
        )
        require(
            "            .get_mut()\n            .unwrap_or_else(std::sync::PoisonError::into_inner) = self.surface.take();\n" in original_gfx,
            "pinned gfx.rs no longer contains the unconditional release_surface overwrite",
        )
        baseline = run_checker(root)
        require(baseline.returncode != 0, "ownership checker unexpectedly accepted the unsafe pinned source")
        require(
            "validate, configure and only then take" in baseline.stderr,
            "baseline checker failed for an unrelated reason: " + baseline.stderr,
        )

        first = subprocess.run([sys.executable, str(PATCHER), str(root)], capture_output=True, text=True)
        require(first.returncode == 0, "first patcher insertion failed: " + first.stdout + first.stderr)
        require(digest(compositor_path) != original_digest,
                "first patcher pass did not change the real compositor source")
        require(digest(gfx_path) != original_gfx_digest,
                "first patcher pass did not change the real gfx.rs source")
        checked = run_checker(root)
        require(checked.returncode == 0, "checker rejected the patched real-source fixture: " + checked.stdout + checked.stderr)
        migrated_compositor = compositor_path.read_text(encoding="utf-8")
        migrated_gfx = gfx_path.read_text(encoding="utf-8")
        new_config_start = migrated_compositor.index("        let config = wgpu::SurfaceConfiguration {")
        new_config_end = migrated_compositor.index("\n        };", new_config_start) + len("\n        };")
        new_config = migrated_compositor[new_config_start:new_config_end]
        require(new_config == old_config, "WGPU SurfaceConfiguration values changed while extracting capability validation")
        new_constructor_start = migrated_compositor.index("    pub fn new(\n")
        new_constructor_end = migrated_compositor.index("    ) -> Result<Self> {", new_constructor_start) + len("    ) -> Result<Self> {")
        require(
            migrated_compositor[new_constructor_start:new_constructor_end] == old_constructor_signature,
            "Compositor::new public API signature changed",
        )

        migrated = {COMPOSITOR: digest(compositor_path), GFX: digest(gfx_path)}
        second = subprocess.run([sys.executable, str(PATCHER), str(root)], capture_output=True, text=True)
        require(second.returncode == 0, "second patcher pass failed: " + second.stdout + second.stderr)
        require(
            all(digest(root / relative) == expected for relative, expected in migrated.items()),
            "second patcher pass changed an already-migrated ownership output",
        )

        # Offscreen replacements must retain the previous spare for the window;
        # onscreen replacements deliberately move it into ReplacementContext.
        context_selection = (
            "previous.map(|renderer| {\n"
            "                if offscreen {\n"
            "                    renderer.background_context()\n"
            "                } else {\n"
            "                    renderer.replacement_context()\n"
            "                }\n"
            "            })"
        )
        require(migrated_gfx.count(context_selection) == 1,
                "patched Renderer::new does not branch context selection on offscreen")
        release_start = migrated_gfx.index("    pub fn release_surface(&mut self) {")
        release_end = migrated_gfx.index("\n    /// Android destroys the native window", release_start)
        release = migrated_gfx[release_start:release_end]
        require(
            "if spare.is_none()" in release
            and "*spare = self.surface.take();" in release
            and "debug_assert!(\n                self.surface.is_none()," in release
            and release.count("self.surface.take()") == 1,
            "release_surface must make repeated release a no-op and preserve both Surfaces on dual occupancy",
        )
        bad_offscreen = Path(temporary) / "bad-offscreen"
        copy_fixture(bad_offscreen)
        (bad_offscreen / COMPOSITOR).write_text(migrated_compositor, encoding="utf-8")
        bad_offscreen_gfx = bad_offscreen / GFX
        bad_offscreen_source = migrated_gfx.replace(
            "                renderer.background_context()",
            "                renderer.replacement_context()", 1,
        )
        bad_offscreen_gfx.write_text(bad_offscreen_source, encoding="utf-8")
        rejected_offscreen = run_checker(bad_offscreen)
        require(rejected_offscreen.returncode != 0,
                "checker accepted offscreen replacement consuming the spare Surface")
        require("background_context for offscreen" in rejected_offscreen.stderr,
                "offscreen mutation was rejected for an unrelated reason: " + rejected_offscreen.stderr)

        bad_onscreen = Path(temporary) / "bad-onscreen"
        copy_fixture(bad_onscreen)
        (bad_onscreen / COMPOSITOR).write_text(migrated_compositor, encoding="utf-8")
        bad_onscreen_gfx = bad_onscreen / GFX
        bad_onscreen_source = migrated_gfx.replace(
            "                renderer.replacement_context()",
            "                renderer.background_context()", 1,
        )
        bad_onscreen_gfx.write_text(bad_onscreen_source, encoding="utf-8")
        rejected_onscreen = run_checker(bad_onscreen)
        require(rejected_onscreen.returncode != 0,
                "checker accepted onscreen replacement failing to transfer the spare Surface")
        require("replacement_context for onscreen" in rejected_onscreen.stderr,
                "onscreen mutation was rejected for an unrelated reason: " + rejected_onscreen.stderr)

        bad_release = Path(temporary) / "bad-release"
        copy_fixture(bad_release)
        (bad_release / COMPOSITOR).write_text(migrated_compositor, encoding="utf-8")
        bad_release_gfx = bad_release / GFX
        unconditional_release = (
            "    pub fn release_surface(&mut self) {\n"
            "        *self\n"
            "            .spare_surface\n"
            "            .get_mut()\n"
            "            .unwrap_or_else(std::sync::PoisonError::into_inner) = self.surface.take();\n"
            "    }\n"
        )
        require(unconditional_release not in migrated_gfx,
                "patched release_surface unexpectedly retains the unconditional overwrite")
        bad_release_source = migrated_gfx.replace(
            "        if spare.is_none() {\n            *spare = self.surface.take();\n        } else {",
            "        *spare = self.surface.take();\n        if false {\n        } else {", 1,
        )
        require(bad_release_source != migrated_gfx,
                "cannot construct the repeated-release overwrite mutation")
        bad_release_gfx.write_text(bad_release_source, encoding="utf-8")
        rejected_release = run_checker(bad_release)
        require(rejected_release.returncode != 0,
                "checker accepted release_surface overwriting an occupied spare")
        require("transfer only into an empty spare" in rejected_release.stderr,
                "release_surface mutation was rejected for an unrelated reason: " + rejected_release.stderr)

        # Mutation checks: a checker that only recognizes the happy-path spelling
        # must still reject an early take and an overwrite regression.
        bad_order = Path(temporary) / "bad-order"
        copy_fixture(bad_order)
        bad_compositor_path = bad_order / COMPOSITOR
        bad_compositor = migrated_compositor
        take_line = '            let surface = spare\n                .take()\n                .expect("spare Surface remains locked after validation");\n'
        prepare_line = "            let prepared = Compositor::prepare(surface, &self.adapter, &self.device, size)?;\n"
        require(bad_compositor.count(take_line) == 1 and bad_compositor.count(prepare_line) == 1,
                "cannot construct the early-take mutation from the generated fixture")
        bad_compositor = bad_compositor.replace(
            prepare_line,
            take_line + "            let prepared = Compositor::prepare(&surface, &self.adapter, &self.device, size)?;\n",
            1,
        ).replace(take_line + "            Ok(Compositor::from_configured(",
                  "            Ok(Compositor::from_configured(", 1)
        bad_compositor_path.write_text(bad_compositor, encoding="utf-8")
        rejected_order = run_checker(bad_order)
        require(rejected_order.returncode != 0, "checker accepted a spare Surface take moved before validation")
        require("extracts spare_surface before validating" in rejected_order.stderr,
                "early-take mutation was rejected for an unrelated reason: " + rejected_order.stderr)

        bad_ownership = Path(temporary) / "bad-ownership"
        copy_fixture(bad_ownership)
        bad_take_back_path = bad_ownership / COMPOSITOR
        bad_take_back = migrated_compositor
        guard = "        if spare.is_some() {\n            return Err(compositor);\n        }\n"
        require(bad_take_back.count(guard) == 1, "cannot construct the overwrite mutation from the generated fixture")
        bad_take_back_path.write_text(bad_take_back.replace(guard, "", 1), encoding="utf-8")
        rejected_overwrite = run_checker(bad_ownership)
        require(rejected_overwrite.returncode != 0, "checker accepted unconditional spare_surface overwrite")
        require("return the incoming Compositor" in rejected_overwrite.stderr,
                "overwrite mutation was rejected for an unrelated reason: " + rejected_overwrite.stderr)

    print("Android 5 splitscreen compositor Surface ownership first-insertion, rejection and idempotence: PASS")


if __name__ == "__main__":
    main()
