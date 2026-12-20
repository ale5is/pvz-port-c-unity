#!/usr/bin/env python3
"""Guard the concrete renderer call sites that an Android GLES2 factory must replace."""
import sys
from pathlib import Path

if len(sys.argv) != 2:
    raise SystemExit("usage: check_android5_renderer_callsite_inventory.py <horizon-source-root>")

root = Path(sys.argv[1]).resolve()


def read(relative: str) -> str:
    path = root / relative
    if not path.is_file():
        raise SystemExit(f"FAIL: missing upstream source: {relative}")
    return path.read_text(encoding="utf-8")


def require(source: str, label: str, markers: tuple[str, ...]) -> None:
    missing = [marker for marker in markers if marker not in source]
    if missing:
        raise SystemExit(f"FAIL: {label}: missing {missing}")
    print(f"PASS: {label}")


def require_order(source: str, label: str, markers: tuple[str, ...]) -> None:
    positions = [source.find(marker) for marker in markers]
    if any(position < 0 for position in positions):
        missing = [marker for marker, position in zip(markers, positions) if position < 0]
        raise SystemExit(f"FAIL: {label}: missing {missing}")
    if positions != sorted(positions):
        raise SystemExit(f"FAIL: {label}: source order changed")
    print(f"PASS: {label}")


game = read("crates/horizon-client/src/game.rs")
launcher = read("crates/horizon-client/src/android/launcher.rs")
gfx = read("crates/horizon-client-render/src/gfx.rs")

require(
    game,
    "Loading retains a concrete WGPU fallback and the source exposes both construction paths",
    (
        "renderer: Option<Renderer>",
        "fn build_renderer(",
        "previous: Option<&Renderer>",
        ") -> Result<Renderer>",
        "pub(crate) fn loading_renderer(",
    ),
)
if "pub(crate) trait GameRendererBackend:" in game:
    require(
        game,
        "Game renderer lifecycle and streaming calls use backend-neutral operations",
        (
            "GameRendererBackend::evict_columns(renderer,",
            "GameRendererBackend::queue_lods(",
            "GameRendererBackend::upload_lods(",
            "GameRendererBackend::set_world_assets(",
            "renderer.render_game_frame(",
            "fn upload_section(",
            "horizon_render_api::RenderBackend::suspend_surface(renderer)",
            "horizon_render_api::RenderBackend::recreate_surface(renderer)",
        ),
    )
    stale_wgpu_fields = (
        "renderer.device", "renderer.hud", "renderer.info", "renderer.gpu_times",
        "renderer.config", "renderer.metrics().width", "renderer.metrics().height",
    )
    present_wgpu_fields = [marker for marker in stale_wgpu_fields if marker in game]
    if present_wgpu_fields:
        raise SystemExit(f"FAIL: Game still reads concrete WGPU-only fields: {present_wgpu_fields}")
    print("PASS: Game no longer reads concrete WGPU-only renderer fields")
    if game.count("GameRendererBackend::clear_sections(r, self.world.layout())") != 3:
        raise SystemExit("FAIL: world and dimension clears must all use the fallible backend capability")
    print("PASS: all world/dimension clears use the fallible backend capability")
    if "+ GameSplitBackend" in game:
        owner_start = game.find("struct Game<'a> {")
        owner_end = game.find("\n}", owner_start)
        owner = game[owner_start:owner_end]
        require(
            owner,
            "Final Game owner is the boxed polymorphic backend",
            ("renderer: Option<Box<dyn GameRendererBackend>>",),
        )
        require(
            game,
            "Loading keeps the staged EGL Runtime transfer behind the Frame-graph guard",
            (
                "self.gles2.take()",
                "let renderer: Box<dyn GameRendererBackend>",
                "game.renderer = Some(renderer);",
                "Box::new(build_wgpu_renderer!())",
            ),
        )
        guard_at = game.find("Game still lacks the complete native Frame pass graph")
        runtime_take_at = game.find("self.gles2.take()")
        if guard_at < 0 or runtime_take_at < 0 or guard_at > runtime_take_at:
            raise SystemExit("FAIL: Game owner must keep Loading Runtime transfer fail-closed until the native Frame graph is complete")
    else:
        require(
            game,
            "Pre-final backend stage keeps the concrete Game owner until the final trait-object patcher",
            ("renderer: Option<Renderer>",),
        )
else:
    # The workflow runs this inventory before renderer-game-trait-object.py on
    # the clean pinned checkout. Keep that pre-patcher baseline check explicit.
    require(
        game,
        "Pinned Game renderer lifecycle and streaming call sites remain visible before backend extraction",
        (
            "renderer.upload(key, &mesh)",
            "renderer.remove_columns(",
            "renderer.suspend_surface()",
            "renderer.recreate_surface()",
            "renderer.render(&frame)",
            "renderer.set_world_assets(",
            "renderer.queue_lods(",
            "renderer.upload_lods(",
        ),
    )
    require(
        game,
        "Pinned Game still exposes the WGPU-specific fields that the backend patcher must extract",
        (
            "renderer.device", "renderer.hud", "renderer.info", "renderer.gpu_times", "renderer.config",
        ),
    )
launcher_lifecycle = (
    "horizon_render_api::RenderBackend::suspend_surface(renderer)" in launcher
    and "horizon_render_api::RenderBackend::recreate_surface(renderer)?" in launcher
)
launcher_markers = [
    "renderer: Option<Renderer>",
    "game::loading_renderer(",
    "renderer.set_loading_ui(&gui.atlas, gui.panorama.as_ref())?",
]
launcher_markers.extend(
    (
        "horizon_render_api::RenderBackend::suspend_surface(renderer)",
        "horizon_render_api::RenderBackend::recreate_surface(renderer)?",
    ) if launcher_lifecycle else ("renderer.suspend_surface();", "renderer.recreate_surface()?" )
)
require(launcher, "Android launcher has its own concrete renderer owner", tuple(launcher_markers))
require_order(
    launcher,
    "Android loading renderer is constructed before launcher ownership",
    (
        "game::loading_renderer(",
        "renderer.set_loading_ui(",
        "self.renderer = Some(renderer);",
    ),
)
require(
    gfx,
    "Current renderer owns wgpu resources and is not an EGL-compatible handle",
    (
        "pub struct Renderer {",
        "instance: wgpu::Instance",
        "adapter: wgpu::Adapter",
        "surface: Option<wgpu::Surface<'static>>",
        "pub device: wgpu::Device",
        "pub queue: wgpu::Queue",
        "pub fn render(&mut self, frame: &Frame) -> Result<bool>",
    ),
)

print(
    "Renderer call-site inventory passed: launcher, loading, world construction, "
    "streaming, lifecycle and wgpu-specific field accesses are accounted for."
)
