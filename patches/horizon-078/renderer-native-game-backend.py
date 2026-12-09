#!/usr/bin/env python3
"""Compose the event-thread native contracts without imposing WGPU Send semantics."""
import argparse
import re
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("source", type=Path)
root = parser.parse_args().source.resolve()
api = root / "crates/horizon-render-api/src/lib.rs"
if not api.is_file():
    raise SystemExit("Missing horizon-render-api; install the backend and native stream APIs first")

source = api.read_text(encoding="utf-8")
for marker in (
    "pub trait FrameFamily",
    "pub trait RenderBackend<Frame>",
    "pub trait NativeTerrainStreamBackend<Mesh>",
    "pub trait NativeLodStreamBackend<Mesh>",
    "fn queue_native_lod(",
    "fn upload_queued_native_lods(",
):
    if marker not in source:
        raise SystemExit("Native game backend prerequisite is missing: " + marker)

trait_marker = "pub trait NativeGameRenderBackend<Frames: FrameFamily, Mesh>"
if trait_marker not in source:
    composite = """/// Event-thread-owned complete backend contract for native renderers.
///
/// This is intentionally separate from GameRenderBackend: native implementations
/// may own EGL/GL state and therefore must not inherit WGPU's convenience stream
/// traits or any Send/Sync requirement. Frame values remain borrowed from Game.
pub trait NativeGameRenderBackend<Frames: FrameFamily, Mesh>:
    for<'frame> RenderBackend<Frames::Frame<'frame>>
    + NativeTerrainStreamBackend<Mesh>
    + NativeLodStreamBackend<Mesh>
{
}

impl<T, Frames, Mesh> NativeGameRenderBackend<Frames, Mesh> for T
where
    Frames: FrameFamily,
    T: for<'frame> RenderBackend<Frames::Frame<'frame>>
        + NativeTerrainStreamBackend<Mesh>
        + NativeLodStreamBackend<Mesh>,
{
}

/// Object-safe native backend handle. Its lifetime is the owning event thread's
/// Game lifetime; the handle deliberately has no Send/Sync bound.
pub type NativeGameBackendHandle<'a, Frames, Mesh> =
    dyn NativeGameRenderBackend<Frames, Mesh> + 'a;

"""
    anchor = "pub type GameBackendHandle<'a, Frames, Mesh> = dyn GameRenderBackend<Frames, Mesh> + 'a;\n"
    if source.count(anchor) != 1:
        raise SystemExit("Could not uniquely locate the existing WGPU GameBackendHandle")
    source = source.replace(anchor, anchor + "\n" + composite, 1)

tests_anchor = "    #[test]\n    fn window_generation_rejects_stale_and_future_work() {"
if "native_game_backend_is_object_safe_without_send_bounds" not in source:
    tests = """    struct BorrowedNativeFrame<'a>(&'a [u8]);
    struct BorrowedNativeFrameFamily;

    impl super::FrameFamily for BorrowedNativeFrameFamily {
        type Frame<'frame> = BorrowedNativeFrame<'frame>;
    }

    #[allow(dead_code)]
    fn native_game_backend_is_object_safe_without_send_bounds(
        _backend: &mut super::NativeGameBackendHandle<
            '_, BorrowedNativeFrameFamily, Vec<u8>
        >,
    ) {
    }

    #[allow(dead_code)]
    fn native_game_backend_dispatches_every_stream_operation(
        backend: &mut super::NativeGameBackendHandle<
            '_, BorrowedNativeFrameFamily, Vec<u8>
        >,
        frame: &BorrowedNativeFrame<'_>,
        mesh: &Vec<u8>,
    ) {
        let _ = super::RenderBackend::render_frame(backend, frame);
        super::RenderBackend::resize(backend, 1, 1);
        super::RenderBackend::suspend_surface(backend);
        let _ = super::RenderBackend::recreate_surface(backend);
        super::RenderBackend::release_surface(backend);
        let _ = super::RenderBackend::backend_info(backend);
        let generation = super::WindowGeneration::INITIAL;
        let _ = super::NativeTerrainStreamBackend::upload_native_section(
            backend, generation, (0, 0, 0), mesh, [0.0; 3],
        );
        let _ = super::NativeTerrainStreamBackend::evict_native_columns(
            backend, generation, &[],
        );
        let _ = super::NativeTerrainStreamBackend::update_native_occlusion(
            backend, generation, [0.0; 3], 128.0,
        );
        let _ = super::NativeTerrainStreamBackend::set_native_world_layout(
            backend, generation, -4, 24,
        );
        let revision = super::NativeTerrainStreamBackend::native_lod_detail_revision(backend);
        let _ = super::NativeTerrainStreamBackend::native_lod_detail_columns(backend);
        let _ = super::NativeLodStreamBackend::supports_cutout_columns(backend);
        let _ = super::NativeLodStreamBackend::set_native_cutout_columns(
            backend, generation, None,
        );
        let _ = super::NativeLodStreamBackend::upload_native_lod(
            backend, generation, revision, (0, 0, 0), mesh,
        );
        let _ = super::NativeLodStreamBackend::queue_native_lod(
            backend, generation, revision, (0, 0, 0), mesh.clone(),
        );
        let _ = super::NativeLodStreamBackend::queue_native_lod_removal(
            backend, generation, (0, 0, 0),
        );
        let _ = super::NativeLodStreamBackend::upload_queued_native_lods(
            backend, generation, std::time::Duration::from_millis(2),
        );
        let _ = super::NativeLodStreamBackend::remove_native_lod(
            backend, generation, (0, 0, 0),
        );
        let _ = super::NativeLodStreamBackend::clear_native_lods(backend, generation);
    }

"""
    if source.count(tests_anchor) != 1:
        raise SystemExit("Could not uniquely locate renderer API tests for native object-safety fixture")
    source = source.replace(tests_anchor, tests + tests_anchor, 1)

native_start = source.find("pub trait NativeGameRenderBackend<")
native_end = source.find("pub type NativeGameBackendHandle", native_start)
native_block = source[native_start:native_end] if native_start >= 0 and native_end >= 0 else ""
native_code = re.sub(r"//[^\n]*|/\*.*?\*/", "", native_block, flags=re.S)
if not native_code or re.search(r"(?<![A-Za-z0-9_])(Send|Sync)(?![A-Za-z0-9_])", native_code):
    raise SystemExit("Native composite backend must remain free of Send/Sync bounds")
for marker in (
    "for<'frame> RenderBackend<Frames::Frame<'frame>>",
    "+ NativeTerrainStreamBackend<Mesh>",
    "+ NativeLodStreamBackend<Mesh>",
):
    if marker not in native_code:
        raise SystemExit("Native composite backend lost a required supertrait: " + marker)
blanket_start = source.find("impl<T, Frames, Mesh> NativeGameRenderBackend<")
blanket_end = source.find("/// Object-safe native backend handle", blanket_start)
blanket = source[blanket_start:blanket_end]
blanket_code = re.sub(r"//[^\n]*|/\*.*?\*/", "", blanket, flags=re.S)
for marker in (
    "T: for<'frame> RenderBackend<Frames::Frame<'frame>>",
    "+ NativeTerrainStreamBackend<Mesh>",
    "+ NativeLodStreamBackend<Mesh>",
):
    if marker not in blanket_code:
        raise SystemExit("Native composite blanket implementation lost a required bound: " + marker)
fixture_start = source.find("fn native_game_backend_dispatches_every_stream_operation(")
fixture_end = source.find("\n    }", fixture_start)
fixture = source[fixture_start:fixture_end] if fixture_start >= 0 and fixture_end >= 0 else ""
for marker in (
    "RenderBackend::render_frame(backend, frame)",
    "RenderBackend::resize(backend, 1, 1)",
    "RenderBackend::suspend_surface(backend)",
    "RenderBackend::recreate_surface(backend)",
    "RenderBackend::release_surface(backend)",
    "RenderBackend::backend_info(backend)",
    "NativeTerrainStreamBackend::upload_native_section(",
    "NativeTerrainStreamBackend::evict_native_columns(",
    "NativeTerrainStreamBackend::set_native_world_layout(",
    "NativeLodStreamBackend::upload_native_lod(",
    "NativeLodStreamBackend::queue_native_lod(",
    "NativeLodStreamBackend::queue_native_lod_removal(",
    "NativeLodStreamBackend::upload_queued_native_lods(",
    "NativeLodStreamBackend::remove_native_lod(",
    "NativeLodStreamBackend::clear_native_lods(",
):
    if marker not in fixture:
        raise SystemExit("Native backend dispatch fixture is incomplete: " + marker)
if source.count("pub type NativeGameBackendHandle<'a, Frames, Mesh>") != 1:
    raise SystemExit("NativeGameBackendHandle alias missing or duplicated")

api.write_text(source, encoding="utf-8")
print("Installed event-thread native composite backend and compile-time borrowed-frame/stream dispatch fixtures.")
