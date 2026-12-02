#!/usr/bin/env python3
"""Regression test for the repeated-ABI Android launcher source patch."""

import importlib.util
from pathlib import Path
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("build_android_port", ROOT / "scripts/build_android_port.py")
if SPEC is None or SPEC.loader is None:
    raise SystemExit("Could not load scripts/build_android_port.py")
BUILD = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(BUILD)


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="pavo-native-builds-patch-") as temp:
        source = Path(temp)
        launcher = source / "launcher" / "src"
        native_dir = launcher / "native_mods"
        native_dir.mkdir(parents=True)
        (launcher / "native_mods.rs").write_text(
            "use std::process::{Command, Stdio};\n"
            "pub fn compile() {}\n",
            encoding="utf-8",
        )
        (native_dir / "crates.rs").write_text("pub fn list() {}\n", encoding="utf-8")
        (launcher / "main.rs").write_text(
            "    fn build_native(&mut self, anyway: bool) {\n"
            "        let _ = anyway;\n"
            "    }\n",
            encoding="utf-8",
        )
        (launcher / "mods_page.rs").write_text(
            "    pub(super) fn native_build(&self, cx: &mut Context<Self>) -> Option<Div> {\n"
            "        None\n"
            "    }\n",
            encoding="utf-8",
        )

        BUILD.patch_pavo_native_builds(source)
        BUILD.patch_pavo_native_builds(source)

        module = (launcher / "pavo_native_builds.rs").read_text(encoding="utf-8")
        main_source = (launcher / "main.rs").read_text(encoding="utf-8")
        page = (launcher / "mods_page.rs").read_text(encoding="utf-8")
        assert module.count("pub const ENABLED: bool = false;") == 1
        assert main_source.count("if !pavo_native_builds::ENABLED {") == 1
        assert page.count("if !pavo_native_builds::ENABLED {") == 1
        assert (launcher / "pavo_native_builds" / "crates.rs").is_file()
        assert not (launcher / "native_mods.rs").exists()
        assert not (launcher / "native_mods").exists()
        assert all("native_mods" not in path.read_text(encoding="utf-8")
                   for path in launcher.rglob("*.rs"))
    with tempfile.TemporaryDirectory(prefix="pavo-cpal-api22-patch-") as temp:
        source = Path(temp)
        render = source / "crates" / "horizon-client-render"
        dualsense = source / "crates" / "horizon-dualsense"
        render.mkdir(parents=True)
        dualsense.mkdir(parents=True)
        render_manifest = render / "Cargo.toml"
        (dualsense / "Cargo.toml").write_text(
            '[dependencies]\ncpal = "0.16"\n',
            encoding="utf-8",
        )
        dualsense_manifest = dualsense / "Cargo.toml"
        render_manifest.write_text(
            '[dependencies]\ncpal = { version = "0.16", optional = true }\n',
            encoding="utf-8",
        )
        BUILD.patch_android_cpal_manifest(source)
        BUILD.patch_android_cpal_manifest(source)
        render_patched = render_manifest.read_text(encoding="utf-8")
        dualsense_patched = dualsense_manifest.read_text(encoding="utf-8")
        assert render_patched.count('cpal = { version = "0.15.3", optional = true }') == 1
        assert dualsense_patched.count('cpal = "0.15.3"') == 1
        assert '"0.16"' not in render_patched + dualsense_patched

    with tempfile.TemporaryDirectory(prefix="pavo-svc-cpal-api22-patch-") as temp:
        bundle = Path(temp)
        svc = bundle / "crates" / "svc_client"
        svc.mkdir(parents=True)
        manifest = svc / "Cargo.toml"
        manifest.write_text('[dependencies]\ncpal = "0.16"\n', encoding="utf-8")
        BUILD.patch_android_mod_bundle_cpal(bundle)
        BUILD.patch_android_mod_bundle_cpal(bundle)
        patched = manifest.read_text(encoding="utf-8")
        assert patched.count('cpal = "0.15.3"') == 1
        assert '"0.16"' not in patched

    print("Android source patch idempotence: launcher, Horizon CPAL and SVC bundle passed.")


if __name__ == "__main__":
    main()
