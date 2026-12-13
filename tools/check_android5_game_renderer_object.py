#!/usr/bin/env python3
"""Verify Game owns a backend object without weakening the GLES2 world-entry gate."""
import re
import sys
from pathlib import Path

if len(sys.argv) != 2:
    raise SystemExit("usage: check_android5_game_renderer_object.py <horizon-source-root>")
root = Path(sys.argv[1]).resolve()
game = (root / "crates/horizon-client/src/game.rs").read_text(encoding="utf-8")

game_start = game.find("struct Game<'a> {")
game_end = game.find("\n}", game_start)
loading_start = game.find("struct Loading {")
loading_end = game.find("\n}", loading_start)
if min(game_start, game_end, loading_start, loading_end) < 0:
    raise SystemExit("FAIL: cannot isolate Game and Loading owners")
game_owner = game[game_start:game_end]
loading_owner = game[loading_start:loading_end]

required = {
    "Game owns the object-safe GameRendererBackend slot": "renderer: Option<Box<dyn GameRendererBackend + 'a>>" in game_owner,
    "Loading keeps its separate concrete WGPU fallback": "renderer: Option<Renderer>" in loading_owner,
    "Loading retains the native GLES2 Runtime until world handoff": "gles2: Option<super::gles2_egl::Runtime>" in loading_owner,
    "The Game backend interface includes section clearing": "fn clear_sections(" in game,
    "The Game backend interface includes backend-specific LOD distance policy": "fn lod_distance_capped(&self, distance: u32) -> u32;" in game,
    "WGPU implements the section/layout operation": "Renderer::clear_sections(self, layout);" in game,
    "WGPU implements the LOD distance operation": "Renderer::lod_distance_capped(self, distance)" in game,
    "The pinned Game renderer success branches box the WGPU fallback exactly twice": game.count("self.renderer = Some(Box::new(r));") == 2 and "self.renderer = Some(r);" not in game,
    "The boxed Game renderer is constructed only after the native handoff guard": "Game still lacks the complete native Frame pass graph and event-thread backend handoff" in game,
    "Loading handoff boxes the WGPU fallback": "game.renderer = Some(Box::new(renderer));" in game,
    "All three world/dimension clears use the backend contract and propagate failures": game.count("GameRendererBackend::clear_sections(r, self.world.layout())") == 3 and game.count("map_err(|error| Box::new(error) as Box<dyn std::error::Error>)?;") == 3,
    "No direct concrete section clear remains": "r.clear_sections(self.world.layout())" not in game,
}
for label, passed in required.items():
    print(("PASS: " if passed else "FAIL: ") + label)
failed = [label for label, passed in required.items() if not passed]

# The live Game portion must not read WGPU-owned fields. Loading's separate
# fallback remains concrete by design and is outside this scope.
game_code = game[game_start:loading_start]
for pattern in (
    r"\b(?:renderer|previous|r)\.(?:device|queue|surface|spare_surface|instance|adapter|config|screenshot_result|screenshot|drawn_sections|last_wait|last_encode|gpu_times|info|hud|suspended)\b",
    r"\b(?:renderer|r)\.(?:render|resize|suspend_surface|recreate_surface|release_surface|upload|remove_columns|start_occlusion|lod_detail_revision|clear_sections)\s*\(",
):
    if re.search(pattern, game_code):
        failed.append("Game still contains a direct WGPU renderer field or method access")
        print("FAIL: Game still contains a direct WGPU renderer field or method access")
        break
else:
    print("PASS: Game's live owner has no audited direct WGPU field/method accesses")

finish_start = game.find("fn finish(&mut self, loaded: Loaded)")
finish_end = game.find("\nenum App {", finish_start)
finish = game[finish_start:finish_end] if finish_start >= 0 and finish_end >= 0 else ""
guard = finish.find("Game still lacks the complete native Frame pass graph and event-thread backend handoff")
consume = finish.find("self.options.take()")
handoff = finish.find("game.renderer = Some(Box::new(renderer));")
if guard < 0 or consume < 0 or handoff < 0 or guard > consume or guard > handoff:
    failed.append("Loading::finish no longer blocks before consuming state or handing off the incomplete GLES2 backend")
    print("FAIL: Loading::finish must remain fail-closed before consuming state and handoff")
else:
    print("PASS: Loading::finish still blocks the incomplete GLES2 Game handoff")

if failed:
    raise SystemExit("Game renderer object boundary is incomplete: " + "; ".join(failed))
print("PASS: object-safe Game renderer boundary is installed; this does not certify a playable GLES2 renderer.")
