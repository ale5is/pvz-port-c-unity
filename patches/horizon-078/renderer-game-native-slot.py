#!/usr/bin/env python3
"""Add a separate event-thread native backend slot without disturbing WGPU services."""
import os
import sys
import tempfile
from pathlib import Path

if len(sys.argv) != 2:
    raise SystemExit("usage: renderer-game-native-slot.py <horizon-source-root>")

game_path = Path(sys.argv[1]).resolve() / "crates/horizon-client/src/game.rs"
if not game_path.is_file():
    raise SystemExit("Missing Game source: " + str(game_path))

source = game_path.read_text(encoding="utf-8")
if "trait GameRendererBackend:" not in source:
    raise SystemExit("GameRendererBackend must be installed before adding the native Game slot")

game_start = source.find("struct Game<'a> {")
game_end = source.find("\n}", game_start)
if game_start < 0 or game_end < 0:
    raise SystemExit("Could not isolate Game renderer owner")
owner = source[game_start:game_end]
field_anchor = "    renderer: Option<Renderer>,\n"
field_new = field_anchor + "    /// Event-thread GLES2 backend; WGPU-only Game services remain on `renderer`.\n    native_backend: Option<Box<dyn GameRendererBackend>>,\n"
if field_new in owner and owner.count(field_new) == 1:
    pass
elif owner.count(field_anchor) == 1:
    owner = owner.replace(field_anchor, field_new, 1)
    source = source[:game_start] + owner + source[game_end:]
else:
    raise SystemExit("Game renderer owner field is missing or ambiguous")

initializer_anchor = "            window: None,\n            renderer: None,\n            entity_vertices: Vec::new(),"
initializer_new = "            window: None,\n            renderer: None,\n            native_backend: None,\n            entity_vertices: Vec::new(),"
if source.count(initializer_new) == 1:
    pass
elif source.count(initializer_anchor) == 1:
    source = source.replace(initializer_anchor, initializer_new, 1)
else:
    raise SystemExit("Game's initial WGPU/native backend slots are missing or ambiguous")

helpers = '''impl Game<'_> {
    fn game_backend_from<'a>(
        renderer: &'a Option<Renderer>,
        native_backend: &'a Option<Box<dyn GameRendererBackend>>,
    ) -> Option<&'a dyn GameRendererBackend> {
        renderer
            .as_ref()
            .map(|renderer| renderer as &dyn GameRendererBackend)
            .or_else(|| native_backend.as_deref())
    }

    fn game_backend_mut_from<'a>(
        renderer: &'a mut Option<Renderer>,
        native_backend: &'a mut Option<Box<dyn GameRendererBackend>>,
    ) -> Option<&'a mut (dyn GameRendererBackend + 'static)> {
        if let Some(renderer) = renderer.as_mut() {
            Some(renderer)
        } else {
            native_backend.as_deref_mut()
        }
    }

    /// The active frame/stream backend. The concrete WGPU owner remains
    /// separate because desktop-only services still need its device and
    /// compositor; Android GLES2 owns only the native slot on the EGL thread.
    fn game_backend(&self) -> Option<&dyn GameRendererBackend> {
        Self::game_backend_from(&self.renderer, &self.native_backend)
    }

    fn game_backend_mut(&mut self) -> Option<&mut (dyn GameRendererBackend + 'static)> {
        Self::game_backend_mut_from(&mut self.renderer, &mut self.native_backend)
    }
}

'''
helper_anchor = "impl Game<'_> {\n    fn eye_position(&self) -> Option<[f64; 3]> {\n"
if helpers in source:
    pass
elif source.count(helper_anchor) == 1:
    source = source.replace(helper_anchor, helpers + helper_anchor, 1)
else:
    raise SystemExit("Could not locate the first Game impl for active-backend accessors")

if source.count("native_backend: Option<Box<dyn GameRendererBackend>>") != 1:
    raise SystemExit("Game must own exactly one optional native backend slot")
if source.count("native_backend: None,") != 1:
    raise SystemExit("Game must initialize exactly one native backend slot")
if source.count("fn game_backend(&self) -> Option<&dyn GameRendererBackend>") != 1:
    raise SystemExit("Game active-backend shared accessor is missing or duplicated")
if source.count("fn game_backend_mut(&mut self) -> Option<&mut (dyn GameRendererBackend + 'static)>") != 1:
    raise SystemExit("Game active-backend mutable accessor is missing or duplicated")
if source.count("fn game_backend_mut_from<'a>(") != 1 or source.count("fn game_backend_from<'a>(") != 1:
    raise SystemExit("Game disjoint-field active-backend helpers are missing or duplicated")
if source.count("renderer: Option<Renderer>,") < 2:
    raise SystemExit("The separate Loading WGPU owner must remain concrete")

original = game_path.read_text(encoding="utf-8")
if source != original:
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", newline="", dir=game_path.parent,
        prefix=game_path.name + ".", suffix=".tmp", delete=False,
    ) as temporary:
        temporary.write(source)
        temporary_path = Path(temporary.name)
    os.replace(temporary_path, game_path)

print("Game now has an event-thread native backend slot and active-backend accessors; the concrete WGPU service owner is preserved.")
