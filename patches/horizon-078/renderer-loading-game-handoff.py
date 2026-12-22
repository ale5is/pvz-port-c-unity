#!/usr/bin/env python3
"""Transfer the already-owned Android GLES2 Runtime from Loading into Game."""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

if len(sys.argv) != 2:
    raise SystemExit("usage: renderer-loading-game-handoff.py <horizon-source-root>")

game_path = Path(sys.argv[1]).resolve() / "crates/horizon-client/src/game.rs"
if not game_path.is_file():
    raise SystemExit("Missing Game source: " + str(game_path))
source = game_path.read_text(encoding="utf-8")
required_owner = (
    "native_backend: Option<Box<dyn GameRendererBackend>>",
    "fn game_backend_mut_from<'a>(",
)
for marker in required_owner:
    if marker not in source:
        raise SystemExit("Install the native Game owner/backend before Loading handoff: " + marker)
backend_path = game_path.parent / "android/gles2_game_backend.rs"
if not backend_path.is_file():
    raise SystemExit("Install android/gles2_game_backend.rs before Loading handoff")
backend_source = backend_path.read_text(encoding="utf-8")
for marker in ("struct Gles2GameBackend", "pub(crate) fn initialize_runtime_world_assets("):
    if marker not in backend_source:
        raise SystemExit("GLES2 Game backend lacks the Loading Runtime initializer: " + marker)

finish_start = source.find("    fn finish(&mut self, loaded: Loaded) -> Result<Option<session::Session>> {")
finish_end = source.find("\n    }\n}\n\n/// The application", finish_start)
if finish_start < 0 or finish_end < 0:
    raise SystemExit("Could not isolate Loading::finish")
finish = source[finish_start:finish_end]

guard = """        #[cfg(target_os = "android")]
        {
            let _ = loaded;
            return Err("Android GLES2 world startup is blocked: Game still lacks the complete native Frame pass graph and event-thread backend handoff".into());
        }
"""
legacy_comment_guard = """        // Keep Loading recoverable until the complete native Frame pass graph
        // and every Game/launcher consumer are implemented and verified.
        #[cfg(target_os = "android")]
        if self.gles2.is_some() {
            return Err("Android GLES2 world startup is blocked: Game still lacks the complete native Frame pass graph and event-thread backend handoff".into());
        }
"""
preflight = """        #[cfg(target_os = "android")]
        {
            if self.gles2.is_none() {
                return Err("Android Loading cannot start Game without its event-thread GLES2 Runtime".into());
            }
            if self.renderer.is_some() || self.prepared_renderer.is_some() {
                return Err("Android Game cannot inherit a WGPU Loading renderer; the native GLES2 Runtime is the sole renderer owner".into());
            }
            Gles2GameBackend::initialize_runtime_world_assets(
                self.gles2.as_mut().ok_or("missing Loading GLES2 Runtime")?,
                &loaded.pack,
            )?;
        }
"""

if preflight in finish:
    if guard in finish:
        raise SystemExit("Loading::finish contains both the old blanket guard and the native Runtime preflight")
elif finish.count(guard) == 1:
    finish = finish.replace(guard, preflight, 1)
else:
    raise SystemExit(
        "Loading::finish must contain one pristine blanket guard or the installed native Runtime preflight; "
        f"found guard={finish.count(guard)}, preflight={finish.count(preflight)}"
    )

# The earlier Game-owner patcher also installed a commented fail-closed
# guard. Remove that legacy guard after the native Runtime preflight exists;
# otherwise it still returns before the shared Loading -> Game startup.
if legacy_comment_guard in finish:
    if finish.count(legacy_comment_guard) != 1:
        raise SystemExit("Loading::finish contains duplicate legacy commented handoff guards")
    finish = finish.replace(legacy_comment_guard, "", 1)
if "Android GLES2 world startup is blocked" in finish:
    raise SystemExit("Loading::finish still contains a legacy blanket Android world-entry guard")

wgpu_renderer_old = "        let renderer = build_wgpu_renderer!();"
wgpu_renderer_new = "        #[cfg(not(target_os = \"android\"))]\n        let renderer = Some(build_wgpu_renderer!());"
if wgpu_renderer_new in finish:
    pass
elif finish.count(wgpu_renderer_old) == 1:
    finish = finish.replace(wgpu_renderer_old, wgpu_renderer_new, 1)
else:
    raise SystemExit("Loading::finish must have exactly one desktop WGPU renderer construction")

owner_old = """            game.window = Some(window);
            game.renderer = Some(renderer);
"""
owner_new = """            #[cfg(target_os = "android")]
            {
                let runtime = self.gles2.take().ok_or("Loading GLES2 Runtime was already transferred")?;
                game.native_backend = Some(Box::new(Gles2GameBackend::new(runtime, window.clone())));
                game.renderer = None;
            }
            #[cfg(not(target_os = "android"))]
            {
                game.renderer = renderer;
            }
            game.window = Some(window);
"""
if owner_new in finish:
    pass
elif finish.count(owner_old) == 1:
    finish = finish.replace(owner_old, owner_new, 1)
else:
    raise SystemExit(
        "Loading::finish must transfer the GLES2 Runtime once after Game construction while preserving desktop WGPU; "
        f"found pristine={finish.count(owner_old)}, installed={finish.count(owner_new)}"
    )

# renderer-loading-android-gles2-only.py deliberately wraps the old WGPU
# world-startup body in a desktop-only block. Once the native path is ready,
# the shared Loading -> Game lifecycle must compile on Android too; only the
# WGPU factory invocation and WGPU owner assignment remain cfg-gated above.
desktop_finish_body = """        #[cfg(not(target_os = "android"))]
        {
"""
if desktop_finish_body in finish:
    if finish.count(desktop_finish_body) != 1:
        raise SystemExit("Loading::finish has duplicate desktop-only startup wrappers")
    close_marker = "\n        }"
    close_at = finish.rfind(close_marker)
    if close_at < 0 or finish[close_at:].strip() != "}":
        raise SystemExit("Could not isolate the outer desktop-only Loading::finish wrapper")
    finish = finish.replace(desktop_finish_body, "", 1)
    close_at = finish.rfind(close_marker)
    if close_at < 0 or finish[close_at:].strip() != "}":
        raise SystemExit("Desktop-only Loading::finish wrapper close moved unexpectedly")
    finish = finish[:close_at] + finish[close_at + len(close_marker):]

if finish.count("Gles2GameBackend::initialize_runtime_world_assets(") != 1:
    raise SystemExit("Loading must initialize world assets on its existing Runtime exactly once before state consumption")
if finish.count("self.gles2.take()") != 1:
    raise SystemExit("Loading must transfer EGL Runtime ownership exactly once")
if finish.find("Gles2GameBackend::initialize_runtime_world_assets(") > finish.find("self.options.take()"):
    raise SystemExit("GLES2 world asset preflight must precede Loading state consumption")
if finish.find("self.gles2.take()") < finish.find("start_game("):
    raise SystemExit("Loading must retain EGL Runtime ownership until start_game has returned a Game")
if finish.count("game.native_backend = Some(Box::new(Gles2GameBackend::new(runtime, window.clone())))") != 1:
    raise SystemExit("Game must receive the unique event-thread GLES2 backend")
if finish.count("game.renderer = None;") != 1 or finish.count("game.renderer = renderer;") != 1:
    raise SystemExit("Android must use native GLES2 while desktop retains its WGPU renderer")
if desktop_finish_body in finish:
    raise SystemExit("The shared Loading -> Game startup path must not remain desktop-only")

updated = source[:finish_start] + finish + source[finish_end:]
if updated != source:
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", newline="", dir=game_path.parent,
        prefix=game_path.name + ".", suffix=".tmp", delete=False,
    ) as temporary:
        temporary.write(updated)
        temporary_path = Path(temporary.name)
    os.replace(temporary_path, game_path)

print("Loading now initializes and transfers its single EGL Runtime to Game on Android; desktop WGPU handoff is unchanged.")
