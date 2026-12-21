#!/usr/bin/env python3
"""Transfer the launcher's suspended EGL Runtime into Loading on the event thread."""
import argparse
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("source", type=Path)
root = parser.parse_args().source.resolve()
launcher_path = root / "crates/horizon-client/src/android/launcher.rs"
launch_path = root / "crates/horizon-client/src/android/game_launch.rs"
game_path = root / "crates/horizon-client/src/game.rs"
launcher = launcher_path.read_text(encoding="utf-8")
launch = launch_path.read_text(encoding="utf-8")
game = game_path.read_text(encoding="utf-8")
launcher_original = launcher
launch_original = launch
game_original = game


def once(source: str, old: str, new: str, label: str) -> str:
    if source.count(new) == 1:
        return source
    count = source.count(old)
    if count != 1:
        raise SystemExit(f"{label}: expected one pristine or installed anchor, found {count}")
    return source.replace(old, new, 1)


if "gles2: Option<super::gles2_egl::Runtime>" not in launcher:
    raise SystemExit("Launcher GLES2 Runtime field must be installed before handoff")
if "gles2: Option<super::gles2_egl::Runtime>" not in game:
    raise SystemExit("Loading GLES2 Runtime owner must be installed before handoff")

launch_old = """pub(crate) fn start(
    request: LaunchRequest,
) -> horizon_client::Result<Box<dyn winit::application::ApplicationHandler>> {"""
launch_new = """pub(crate) fn start(
    request: LaunchRequest,
    gles2: &mut Option<super::gles2_egl::Runtime>,
) -> horizon_client::Result<Box<dyn winit::application::ApplicationHandler>> {"""
launch = once(launch, launch_old, launch_new, "Android game launch Runtime argument")
launch = once(
    launch,
    "let result = crate::game::android_game(request.arguments());",
    "let result = crate::game::android_game_with_gles2(request.arguments(), gles2);",
    "Android game launch Runtime forwarding",
)

game_old = """#[cfg(target_os = "android")]
pub(crate) fn android_game(arguments: Vec<String>) -> Result<Box<dyn ApplicationHandler>> {
    horizon_client::auth::clear_current();
    ensure_factory_touch_layout();
    let mut options = Options::read_arguments(arguments)?.ok_or("missing Android options")?;
    if crate::performance::active() {
        options.spikes = Some(50.0);
    }
    horizon_client::spans::enable(options.spikes.is_some());
    let settings = Settings::load(&std::env::current_dir()?.join("options.txt"));
    let root = options.resources.clone();
    horizon_threads::put_helpers_behind();
    Behaviours::set_cache_dir(std::env::current_dir()?.join(".horizon-cache"));
    Ok(Box::new(loading_app(
        options,
        settings,
        root,
        None,
        Instant::now(),
    )?))
}"""
game_new = """#[cfg(target_os = "android")]
pub(crate) fn android_game(arguments: Vec<String>) -> Result<Box<dyn ApplicationHandler>> {
    let mut gles2 = None;
    android_game_with_gles2(arguments, &mut gles2)
}

#[cfg(target_os = "android")]
pub(crate) fn android_game_with_gles2(
    arguments: Vec<String>,
    gles2: &mut Option<super::gles2_egl::Runtime>,
) -> Result<Box<dyn ApplicationHandler>> {
    horizon_client::auth::clear_current();
    ensure_factory_touch_layout();
    let mut options = Options::read_arguments(arguments)?.ok_or("missing Android options")?;
    if crate::performance::active() {
        options.spikes = Some(50.0);
    }
    horizon_client::spans::enable(options.spikes.is_some());
    let settings = Settings::load(&std::env::current_dir()?.join("options.txt"));
    let root = options.resources.clone();
    horizon_threads::put_helpers_behind();
    Behaviours::set_cache_dir(std::env::current_dir()?.join(".horizon-cache"));
    // Finish every fallible Loading construction step before taking Runtime.
    // On error the caller still owns the suspended EGL context and can resume
    // the launcher surface without creating a second owner.
    let mut app = loading_app(options, settings, root, None, Instant::now())?;
    let App::Loading(loading) = &mut app else {
        return Err("Android game startup did not produce a Loading owner".into());
    };
    loading.gles2 = gles2.take();
    Ok(Box::new(app))
}"""
game = once(game, game_old, game_new, "Android Loading Runtime receiver")

launcher_old = "            let game = match crate::game_launch::start(request) {"
launcher_new = """            // Keep the exact EGL owner alive across Launcher -> Loading.
            // Detach only its window surface; Loading reattaches this same
            // Runtime to the resumed winit window on the same event thread.
            if let Some(renderer) = &mut self.gles2 {
                let generation = renderer.window_generation();
                renderer.suspend(generation).map_err(std::io::Error::other)?;
            }
            let mut gles2 = self.gles2.take();
            let game = match crate::game_launch::start(request, &mut gles2) {"""
launcher = once(launcher, launcher_old, launcher_new, "Launcher Runtime transfer")

error_old = """                Err(error) => {
                    crate::document_store::set_game_active(false);
                    crate::performance::stop();
                    return Err(error);
                }
            };
            // Android has one native window; release its surface before handing it over."""
error_new = """                Err(error) => {
                    // android_game_with_gles2 takes Runtime only after Loading
                    // construction succeeds. If launch failed earlier, restore
                    // the exact owner to the launcher surface before returning.
                    if let (Some(renderer), Some(window)) = (&mut gles2, &self.window) {
                        let generation = renderer.window_generation();
                        if let Err(resume_error) = renderer.resume(generation, window) {
                            log::error!("Could not restore launcher EGL after game-start failure: {resume_error}");
                            self.error = Some(resume_error);
                        }
                    }
                    self.gles2 = gles2;
                    crate::document_store::set_game_active(false);
                    crate::performance::stop();
                    return Err(error);
                }
            };
            // The same Runtime now belongs to Loading; release only the launcher's Arc."""
launcher = once(launcher, error_old, error_new, "Launcher Runtime error recovery")

for marker, source, label in (
    ("android_game_with_gles2(request.arguments(), gles2)", launch, "game_launch forwarding"),
    ("loading.gles2 = gles2.take();", game, "Loading Runtime ownership"),
    ("renderer.suspend(generation)", launcher, "Launcher EGL detach"),
    ("game_launch::start(request, &mut gles2)", launcher, "Launcher Runtime handoff"),
    ("self.gles2 = gles2;", launcher, "Launcher failure recovery"),
):
    if marker not in source:
        raise SystemExit(f"Runtime handoff postcondition missing ({label}): {marker}")

if launcher != launcher_original:
    launcher_path.write_text(launcher, encoding="utf-8")
if launch != launch_original:
    launch_path.write_text(launch, encoding="utf-8")
if game != game_original:
    game_path.write_text(game, encoding="utf-8")
print("Installed single-owner Launcher -> Loading EGL Runtime transfer; Loading -> Game remains fail-closed.")
