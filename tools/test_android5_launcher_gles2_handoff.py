#!/usr/bin/env python3
"""Verify Launcher/Loading EGL handoff patcher replay is byte-for-byte stable."""
from pathlib import Path
import difflib
import re
import subprocess
import sys

if len(sys.argv) != 2:
    raise SystemExit("usage: test_android5_launcher_gles2_handoff.py <horizon-source-root>")

workspace = Path(__file__).resolve().parents[1]
root = Path(sys.argv[1]).resolve()
relative_files = (
    "crates/horizon-client/src/android/launcher.rs",
    "crates/horizon-client/src/android/launcher_pages.rs",
    "crates/horizon-client/src/android/game_launch.rs",
    "crates/horizon-client/src/game.rs",
)
paths = [root / relative for relative in relative_files]
patchers = (
    workspace / "patches/horizon-078/launcher-gles2-ui.py",
    workspace / "patches/horizon-078/launcher-gles2-runtime-handoff.py",
)
if any(not path.is_file() for path in paths) or any(not patcher.is_file() for patcher in patchers):
    raise SystemExit("Missing Launcher/Loading source or runtime handoff patcher")

for patcher in patchers:
    result = subprocess.run(
        [sys.executable, str(patcher), str(root)],
        check=False,
        capture_output=True,
        text=True,
    )
    if result.returncode:
        raise SystemExit(f"{patcher.name} upgrade failed:\n{result.stdout}\n{result.stderr}")
before_replay = [path.read_bytes() for path in paths]
for patcher in patchers:
    result = subprocess.run(
        [sys.executable, str(patcher), str(root)],
        check=False,
        capture_output=True,
        text=True,
    )
    if result.returncode:
        raise SystemExit(f"{patcher.name} replay failed:\n{result.stdout}\n{result.stderr}")
    after = [path.read_bytes() for path in paths]
    if after != before_replay:
        chunks = []
        for path, old, new in zip(paths, before_replay, after):
            if old != new:
                chunks.append("".join(difflib.unified_diff(
                    old.decode("utf-8").splitlines(keepends=True),
                    new.decode("utf-8").splitlines(keepends=True),
                    fromfile=str(path) + ":before",
                    tofile=str(path) + ":after",
                    n=2,
                )))
        raise SystemExit(f"{patcher.name} replay changed generated source:\n" + "\n".join(chunks)[:12000])

launcher_text = paths[0].read_text(encoding="utf-8")
launcher_pages_text = paths[1].read_text(encoding="utf-8")

def method_scope(source: str, signature: str) -> str:
    start = source.find(signature)
    if start < 0:
        raise SystemExit("Missing Launcher method: " + signature)
    next_method = re.search(r"\n    (?:pub(?:\(super\))? )?fn [A-Za-z_][A-Za-z0-9_]*\(", source[start + len(signature):])
    end = start + len(signature) + next_method.start() + 1 if next_method else len(source)
    return source[start:end]

if "surface_lost: bool" not in launcher_text or "surface_lost: false" not in launcher_text:
    raise SystemExit("Launcher must own and initialize its persistent lost-surface latch")
fail_closed_suspend = """        let suspend_error = if let Some(renderer) = &mut self.gles2 {
            let generation = renderer.window_generation();
            renderer.suspend(generation).err()
        } else {
            None
        };
        if let Some(error) = suspend_error {
            self.fail(error);
            events.exit();
            return;
        }
"""
suspended = method_scope(launcher_text, "    fn suspended(&mut self, events: &ActiveEventLoop)")
if not (0 <= suspended.find("self.surface_lost = true;") < suspended.find(fail_closed_suspend) < suspended.find("self.fail(error);") < suspended.find("events.exit();")):
    raise SystemExit("Launcher GLES2 suspend failure must terminate the event loop instead of continuing on the old EGL surface")
if 'log::error!("Native GLES2 launcher suspend failed:' in launcher_text:
    raise SystemExit("Launcher must not swallow a native EGL suspend failure")
wait_start = launcher_text.find("fn about_to_wait(&mut self, events: &ActiveEventLoop)")
wait_end = launcher_text.find("fn exiting(", wait_start)
if wait_start < 0 or wait_end < 0:
    raise SystemExit("Could not isolate Launcher::about_to_wait")
wait = launcher_text[wait_start:wait_end]
lost_guard_start = wait.find("if self.surface_lost {")
lost_guard_end = wait.find("\n        }", lost_guard_start)
lost_guard = wait[lost_guard_start:lost_guard_end] if lost_guard_start >= 0 and lost_guard_end >= 0 else ""
if (
    "events.set_control_flow(ControlFlow::Wait);" not in lost_guard
    or "return;" not in lost_guard
    or wait.find("window.request_redraw();") < lost_guard_end
):
    raise SystemExit("Launcher must stop scheduling redraws after a native EGL failure")
resume = method_scope(launcher_text, "    fn resumed(&mut self, events: &ActiveEventLoop)")
if not (0 <= resume.find("game.resumed(events);") < resume.find("self.surface_lost = false;") < resume.find("if let Err(error) = self.open(events)") < resume.find("self.surface_lost = true;") < resume.find("events.exit();") < resume.rfind("self.surface_lost = false;")):
    raise SystemExit("Launcher must clear surface_lost only after a successful EGL reopen")
restore = method_scope(launcher_text, "    fn restore_launcher(&mut self, events: &ActiveEventLoop)")
restore_open_start = restore.find("if let Err(error) = self.open(events)")
restore_open = restore[restore_open_start:] if restore_open_start >= 0 else ""
if not (0 <= restore_open.find("if let Err(error) = self.open(events)") < restore_open.find("self.surface_lost = true;") < restore_open.find("self.fail(error);") < restore_open.find("events.exit();") < restore_open.find("return;") < restore_open.find("self.surface_lost = false;")):
    raise SystemExit("Launcher restore path must clear surface_lost only after reopening succeeds")
event_start = launcher_text.find("fn window_event(")
event_end = launcher_text.find("fn device_event(", event_start)
if event_start < 0 or event_end < 0:
    raise SystemExit("Could not isolate Launcher::window_event")
events = launcher_text[event_start:event_end]
if not (0 <= events.find("if self.surface_lost && matches!(&event, WindowEvent::RedrawRequested)") < events.find("return;") < events.find("if crate::documents::handle_event(&event)")):
    raise SystemExit("Launcher must ignore already-queued redraws after a native EGL failure")
draw_start = launcher_pages_text.find("pub(super) fn draw_pages(&mut self) -> Result<()> {")
draw_end = launcher_pages_text.find("fn draw_pages_with(", draw_start)
if draw_start < 0 or draw_end < 0:
    raise SystemExit("Could not isolate Launcher::draw_pages")
draw = launcher_pages_text[draw_start:draw_end]
guard = draw.find("if self.surface_lost { return Ok(()); }")
native_draw = draw.find("r.draw_pages(generation,batch,atlas,[width,height])")
native_present = draw.find("r.present(generation)")
if min(guard, native_draw, native_present) < 0 or not guard < native_draw < native_present:
    raise SystemExit("Launcher draw dispatcher must reject the failed EGL latch before drawing or presenting")

print("PASS: Launcher UI and Launcher/Loading EGL Runtime handoff patchers are idempotent.")
print("PASS: Launcher native EGL suspend failures stop the event loop instead of continuing on the old surface.")
print("PASS: Launcher error latch blocks redraw scheduling, queued redraws, draw and present.")
