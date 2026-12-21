from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PATCHER = ROOT / "patches/horizon-078/renderer-loading-android-gles2-only.py"
CHECKER = ROOT / "tools/check_android5_loading_android_gles2_only.py"


def run(*args: str, success: bool = True) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(args, capture_output=True, text=True)
    if (result.returncode == 0) != success:
        raise SystemExit(f"Unexpected result for {' '.join(args)}\nstdout={result.stdout}\nstderr={result.stderr}")
    return result


def main() -> None:
    prepared_root = Path(sys.argv[1]).resolve()
    prepared_game = prepared_root / "crates/horizon-client/src/game.rs"
    if not prepared_game.is_file():
        raise SystemExit("Missing prepared Loading/GLES2 source from the diagnostic patcher chain")

    with tempfile.TemporaryDirectory(prefix="android5-loading-gles2-only-") as temp:
        root = Path(temp)
        game_path = root / "crates/horizon-client/src/game.rs"
        game_path.parent.mkdir(parents=True, exist_ok=True)
        source = prepared_game.read_text(encoding="utf-8")
        prepared_source = source

        # CI invokes this after renderer-loading-gles2.py and the other backend
        # prerequisites have run. Start from that exact prepared state, remove only
        # the Android policy wrapper, and verify this patcher can install it again.
        loading_impl = source.find("impl Loading {")
        resume_start = source.find("    fn resumed(&mut self, event_loop: &ActiveEventLoop) {", loading_impl)
        resume_end = source.find("    fn window_event(", resume_start)
        if min(loading_impl, resume_start, resume_end) < 0:
            raise SystemExit("Could not isolate prepared Loading::resumed fixture")

        early_guard = """        #[cfg(target_os = "android")]
        if self.renderer.is_some() || self.renderer_job.is_some() || self.renderer_job_gl {
            self.error = Some(std::io::Error::other(
                "Android Loading refuses WGPU renderer owners and background renderer jobs; GLES2 Runtime must own the EGL event thread",
            ).into());
            crate::game::exit_app(event_loop);
            return;
        }
"""
        unsupported_guard = """        #[cfg(target_os = "android")]
        if !use_gles2 {
            self.error = Some(std::io::Error::other(
                "Android 5 requires visible OpenGL/GLES2; offscreen and non-OpenGL renderer modes are unsupported",
            ).into());
            crate::game::exit_app(event_loop);
            return;
        }
"""
        desktop_fallback = """        #[cfg(not(target_os = "android"))]
        if !use_gles2 {
            match loading_renderer("""
        fallback = """        if !use_gles2 {
            match loading_renderer("""
        old_finish_guard = """        #[cfg(target_os = "android")]
        if self.gles2.is_some() {
            return Err("Android GLES2 world startup is blocked: Game still lacks the complete native Frame pass graph and event-thread backend handoff".into());
        }
"""
        android_finish_guard = """        #[cfg(target_os = "android")]
        {
            let _ = loaded;
            return Err("Android GLES2 world startup is blocked: Game still lacks the complete native Frame pass graph and event-thread backend handoff".into());
        }
"""
        desktop_finish_body = """        #[cfg(not(target_os = "android"))]
        {
"""
        resume = source[resume_start:resume_end]
        if ("let use_gles2 = !offscreen" not in resume
                or resume.count(early_guard) != 1
                or resume.count(unsupported_guard) != 1
                or resume.count(desktop_fallback) != 1):
            raise SystemExit("Prepared Loading fixture is missing the expected installed GLES2 prerequisites/policy")
        resume = resume.replace(early_guard, "", 1)
        resume = resume.replace(unsupported_guard, "", 1)
        resume = resume.replace(desktop_fallback, fallback, 1)
        source = source[:resume_start] + resume + source[resume_end:]
        finish_signature = "    fn finish(&mut self, loaded: Loaded) -> Result<Option<session::Session>> {"
        finish_start = source.find(finish_signature, source.find("impl Loading {"))
        finish_end = source.find("\n}\n\n/// The application", finish_start)
        if finish_start < 0 or finish_end < 0:
            raise SystemExit("Could not isolate prepared Loading::finish fixture")
        finish = source[finish_start:finish_end]
        installed_finish = android_finish_guard + desktop_finish_body
        if finish.count(installed_finish) != 1:
            raise SystemExit("Prepared Loading fixture is missing the installed Android/desktop finish boundary")
        finish = finish.replace(installed_finish, old_finish_guard, 1)
        source = source[:finish_start] + finish + source[finish_end:]
        game_path.write_text(source, encoding="utf-8")

        red = run(sys.executable, str(CHECKER), str(root), success=False)
        if "reject all WGPU renderer owners/jobs" not in red.stderr:
            raise SystemExit("TDD RED did not detect the missing Android WGPU-owner guard")
        print("TDD RED: Android Loading WGPU owner path correctly fails the guard checker")

        finish_red_root = root / "finish-red"
        finish_red_game = finish_red_root / "crates/horizon-client/src/game.rs"
        finish_red_game.parent.mkdir(parents=True, exist_ok=True)
        finish_red_source = prepared_source.replace(
            android_finish_guard + desktop_finish_body,
            old_finish_guard,
            1,
        ).replace(old_finish_guard, "", 1)
        if finish_red_source == prepared_source:
            raise SystemExit("TDD fixture could not find the existing Loading::finish guard")
        finish_red_game.write_text(finish_red_source, encoding="utf-8")
        finish_red = run(sys.executable, str(CHECKER), str(finish_red_root), success=False)
        if "Loading::finish must fail closed unconditionally on Android" not in finish_red.stderr:
            raise SystemExit("TDD RED did not detect the unguarded WGPU Loading::finish path")
        print("TDD RED: unguarded Loading::finish WGPU construction correctly fails the Android-only checker")

        run(sys.executable, str(PATCHER), str(root))
        run(sys.executable, str(CHECKER), str(root))
        migrated = game_path.read_text(encoding="utf-8")
        run(sys.executable, str(PATCHER), str(root))
        if game_path.read_text(encoding="utf-8") != migrated:
            raise SystemExit("Android GLES2-only Loading patcher is not byte-idempotent")

        conflict = root / "conflict"
        conflict_game = conflict / "crates/horizon-client/src/game.rs"
        conflict_game.parent.mkdir(parents=True, exist_ok=True)
        conflict_game.write_text(
            migrated.replace(
                "if self.renderer.is_some() || self.renderer_job.is_some() || self.renderer_job_gl {",
                "if self.renderer.is_some() || self.renderer.is_some() || self.renderer_job.is_some() || self.renderer_job_gl {",
                1,
            ),
            encoding="utf-8",
        )
        run(sys.executable, str(PATCHER), str(conflict), success=False)

        finish_conflict = root / "finish-conflict"
        finish_conflict_game = finish_conflict / "crates/horizon-client/src/game.rs"
        finish_conflict_game.parent.mkdir(parents=True, exist_ok=True)
        finish_conflict_game.write_text(
            migrated.replace(android_finish_guard, android_finish_guard + android_finish_guard, 1),
            encoding="utf-8",
        )
        run(sys.executable, str(PATCHER), str(finish_conflict), success=False)

    print("Android Loading GLES2-only TDD, unsupported-mode rejection, desktop WGPU preservation and idempotence: PASS")


if __name__ == "__main__":
    main()
