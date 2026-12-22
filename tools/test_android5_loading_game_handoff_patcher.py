from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PATCHER = ROOT / "patches/horizon-078/renderer-loading-game-handoff.py"
CHECKER = ROOT / "tools/check_android5_loading_game_handoff.py"

FIXTURE = r'''struct Game<'a> {
    renderer: Option<Renderer>,
    native_backend: Option<Box<dyn GameRendererBackend>>,
}
impl Game<'_> {
    fn game_backend_mut_from<'a>(&'a mut self) -> Option<&'a mut dyn GameRendererBackend> { None }
}
struct Loading {
    gles2: Option<Runtime>,
    renderer: Option<Renderer>,
    prepared_renderer: Option<Renderer>,
    options: Option<Options>,
}
impl Loading {
    fn finish(&mut self, loaded: Loaded) -> Result<Option<session::Session>> {
        // Keep Loading recoverable until the complete native Frame pass graph
        // and every Game/launcher consumer are implemented and verified.
        #[cfg(target_os = "android")]
        if self.gles2.is_some() {
            return Err("Android GLES2 world startup is blocked: Game still lacks the complete native Frame pass graph and event-thread backend handoff".into());
        }
        #[cfg(target_os = "android")]
        {
            let _ = loaded;
            return Err("Android GLES2 world startup is blocked: Game still lacks the complete native Frame pass graph and event-thread backend handoff".into());
        }
        #[cfg(not(target_os = "android"))]
        {
        let handoff_at = Instant::now();
        let options = self.options.take().unwrap();
        let gui = self.gui.take().unwrap();
        let window = self.window.clone().unwrap();
        let renderer_at = Instant::now();
        macro_rules! build_wgpu_renderer { () => { Renderer::new() } }
        let renderer = build_wgpu_renderer!();
        let renderer_ms = renderer_at.elapsed().as_millis();
        let session = session::Session::try_new(loaded, |res| {
            let Some(mut game) = start_game(loaded, options, gui, res)? else { return Ok(None); };
            game.window = Some(window);
            game.renderer = Some(renderer);
            game.world_renderer_ready = true;
            game.apply_settings();
            Ok(Some(game))
        })?;
        Ok(Some(session))
        }
    }
}

/// The application
'''


def run(*args: str, success: bool = True) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(args, capture_output=True, text=True)
    if (result.returncode == 0) != success:
        raise SystemExit(f"Unexpected result for {' '.join(args)}\nstdout={result.stdout}\nstderr={result.stderr}")
    return result


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="android5-loading-game-handoff-") as temp:
        root = Path(temp)
        game_path = root / "crates/horizon-client/src/game.rs"
        game_path.parent.mkdir(parents=True, exist_ok=True)
        game_path.write_text(FIXTURE, encoding="utf-8")
        backend_path = root / "crates/horizon-client/src/android/gles2_game_backend.rs"
        backend_path.parent.mkdir(parents=True, exist_ok=True)
        backend_path.write_text(
            "struct Gles2GameBackend;\nimpl Gles2GameBackend {\n"
            "pub(crate) fn initialize_runtime_world_assets(runtime: &mut Runtime, pack: &PackResources) {}\n"
            "fn initialize_world_assets(&mut self, pack: &PackResources) { Self::initialize_runtime_world_assets(&mut self.runtime, pack); }\n}\n",
            encoding="utf-8",
        )

        red = run(sys.executable, str(CHECKER), str(root), success=False)
        if "blanket Android world-entry guard" not in red.stderr:
            raise SystemExit("TDD RED did not detect the Loading world-entry guard")
        print("TDD RED: blanket Android Loading guard correctly fails the handoff checker")

        run(sys.executable, str(PATCHER), str(root))
        run(sys.executable, str(CHECKER), str(root))
        migrated = game_path.read_text(encoding="utf-8")
        if "Android GLES2 world startup is blocked" in migrated:
            raise SystemExit("Legacy commented or unconditional Android Loading guard survived migration")
        run(sys.executable, str(PATCHER), str(root))
        if game_path.read_text(encoding="utf-8") != migrated:
            raise SystemExit("Loading -> Game handoff patcher is not byte-idempotent")

        conflict = root / "conflict"
        conflict_game = conflict / "crates/horizon-client/src/game.rs"
        conflict_game.parent.mkdir(parents=True, exist_ok=True)
        conflict_game.write_text(migrated.replace(
            "self.gles2.take()",
            "self.gles2.take(); let _duplicate_runtime = self.gles2.take()", 1), encoding="utf-8")
        run(sys.executable, str(PATCHER), str(conflict), success=False)

    print("Loading -> Game handoff TDD, single EGL ownership, desktop WGPU preservation, idempotence and conflict rejection: PASS")


if __name__ == "__main__":
    main()
