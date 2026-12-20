#!/usr/bin/env python3
"""Exercise renderer metrics/capabilities patcher composition and replay."""
from __future__ import annotations

import hashlib
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
METRICS_PATCHER = ROOT / "patches/horizon-078/renderer-metrics-api.py"
CAPABILITIES_PATCHER = ROOT / "patches/horizon-078/renderer-capabilities-api.py"
CHECKER = ROOT / "tools/check_android5_renderer_capabilities.py"
FILES = (
    "crates/horizon-render-api/src/lib.rs",
    "crates/horizon-client-render/src/gfx.rs",
    "crates/horizon-client/src/game.rs",
)

API = '''
pub struct RendererMetrics {
    pub width: u32,
    pub height: u32,
    pub suspended: bool,
    pub drawn_sections: Option<usize>,
    pub screenshot_pending: bool,
    pub last_wait_ns: u64,
    pub pending_gpu_time_samples: usize,
}

pub enum BackendKind { Wgpu, NativeGles2 }
pub struct BackendInfo {
    pub kind: BackendKind,
    pub name: String,
    pub suspended: bool,
}

pub trait RenderBackend<Frame> {
    fn backend_info(&self) -> BackendInfo;
}

#[cfg(test)]
fn backend_info_fixture() {
    let _ = BackendInfo {
            kind: BackendKind::NativeGles2,
            name: "OpenGL ES 2.0".to_owned(),
            suspended: false,
    };
}
'''

GFX = '''
pub struct Renderer;

impl Renderer {
    pub fn adapter_name(&self) -> &str { "fixture" }
    pub fn backend_name(&self) -> String { "fixture".into() }
    pub fn is_gl_backend(&self) -> bool { false }
    pub fn is_vulkan_backend(&self) -> bool { true }
    pub fn lod_distance_capped(&self, distance: u32) -> u32 { distance }
    pub fn take_latest_gpu_time(&mut self) -> Option<u64> { None }
    pub fn take_gpu_times(&mut self) -> Vec<u64> { Vec::new() }
    pub fn last_wait_duration(&self) -> std::time::Duration { std::time::Duration::ZERO }
    pub fn last_encode_duration(&self) -> std::time::Duration { std::time::Duration::ZERO }
    pub fn is_suspended(&self) -> bool { false }
}

impl<'frame> horizon_render_api::RenderBackend<Frame<'frame>> for Renderer {
    fn backend_info(&self) -> horizon_render_api::BackendInfo {
        horizon_render_api::BackendInfo {
            kind: horizon_render_api::BackendKind::Wgpu,
            name: self.info.name.clone(),
            suspended: self.suspended,
        }
    }
}
'''

GAME = '''
struct Game<'a> {
    renderer: Option<Renderer>,
    _marker: std::marker::PhantomData<&'a ()>,
}

// Required Game-side renderer boundary callsites:
renderer.lod_distance_capped(distance)
renderer.lod_distance_capped(far_distance)
r.adapter_name()
r.backend_name()
previous.is_gl_backend()
previous.is_vulkan_backend()
horizon_render_api::RenderBackend::sprite_layout_matches(previous, loaded.pack.render.texture_layers)
r.is_gl_backend()
RenderBackend::metrics(r).last_wait_ns
RenderBackend::metrics(r).last_encode_ns
horizon_render_api::RenderBackend::take_latest_gpu_time(renderer)
horizon_render_api::RenderBackend::take_gpu_times(r)
horizon_render_api::RenderBackend::request_screenshot(
            renderer,
            path,
            Some([64, 64]),
            false,
        )
r.take_screenshot_result()
r.wait_idle()
r.is_suspended()
previous.wait_idle()
previous.restore_after_renderer_handoff()
RenderBackend::metrics(renderer).drawn_sections
RenderBackend::metrics(renderer).screenshot_pending
RenderBackend::metrics(r).last_wait_ns
RenderBackend::metrics(r).last_encode_ns
        renderer.screenshot = Some(horizon_client::gfx::ScreenshotRequest {
            path,
            size: Some([64, 64]),
            scaled: false,
        });

struct Loading {
    renderer: Option<Renderer>,
}

impl Loading {
    fn about_to_wait(&mut self) {}

    fn draw(&mut self) {
        if let Some(renderer) = &mut self.renderer {
            let gpu_times = horizon_render_api::RenderBackend::take_gpu_times(renderer);
            let gpu_times = horizon_render_api::RenderBackend::take_gpu_times(renderer);
            let gpu_times = horizon_render_api::RenderBackend::take_gpu_times(renderer);
            let frame_ms = Some(1.0);
            if let Some(frame_ms) = frame_ms {
                self.frame_graph.record(frame_ms, 0.0, gpu_times.last().copied());
            }
        }
    }

    fn finish(&mut self) {}
}
'''


def require(condition: bool, message: str) -> None:
    if not condition:
        raise SystemExit(message)


def snapshot(root: Path) -> dict[str, str]:
    return {
        item: hashlib.sha256((root / item).read_bytes()).hexdigest()
        for item in FILES
    }


def run(command: list[str], label: str) -> None:
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    require(
        result.returncode == 0,
        f"{label} failed:\n{result.stdout}\n{result.stderr}",
    )


def make_fixture(root: Path) -> None:
    for relative, content in zip(FILES, (API, GFX, GAME), strict=True):
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")


def check_fields(root: Path, label: str) -> None:
    api = (root / FILES[0]).read_text(encoding="utf-8")
    gfx = (root / FILES[1]).read_text(encoding="utf-8")
    game = (root / FILES[2]).read_text(encoding="utf-8")
    api_start = api.find("pub struct RendererMetrics {")
    api_end = api.find("\n}", api_start)
    require(api_start >= 0 and api_end >= 0, f"{label}: RendererMetrics API struct is missing")
    metrics_api = api[api_start:api_end]
    require(
        metrics_api.count("pub last_encode_ns: u64,") == 1,
        f"{label}: RendererMetrics.last_encode_ns is duplicated or missing",
    )
    require(
        metrics_api.count("pub integrated_gpu: bool,") == 1,
        f"{label}: RendererMetrics.integrated_gpu is duplicated or missing",
    )
    metrics_start = gfx.find("pub fn metrics(&self) -> horizon_render_api::RendererMetrics")
    metrics_end = gfx.find("\n    }\n", metrics_start)
    require(metrics_start >= 0 and metrics_end >= 0, f"{label}: WGPU metrics accessor is missing")
    metrics_impl = gfx[metrics_start:metrics_end]
    require(
        metrics_impl.count("integrated_gpu: self.info.device_type == wgpu::DeviceType::IntegratedGpu") == 1,
        f"{label}: integrated_gpu initializer is missing or duplicated in Renderer::metrics",
    )
    require(
        metrics_impl.count("last_encode_ns: self.last_encode.as_nanos()") == 1,
        f"{label}: last_encode_ns initializer is missing or duplicated in Renderer::metrics",
    )
    loading_start = game.find("impl Loading {")
    loading_draw_start = game.find("fn draw(&mut self)", loading_start)
    loading_draw_end = game.find("\n    fn finish(", loading_draw_start)
    require(loading_start >= 0 and loading_draw_start >= 0 and loading_draw_end > loading_draw_start,
            f"{label}: could not isolate Loading::draw")
    loading_draw = game[loading_draw_start:loading_draw_end]
    gpu_sample = "let gpu_times = horizon_render_api::RenderBackend::take_gpu_times(renderer);"
    require(loading_draw.count(gpu_sample) == 1,
            f"{label}: Loading::draw must collapse duplicate GPU sample drains to exactly one")
    require(loading_draw.index(gpu_sample) < loading_draw.index("self.frame_graph.record("),
            f"{label}: Loading must drain GPU samples before frame-graph recording")
    run([sys.executable, str(CHECKER), str(root)], f"{label} capabilities checker")


def exercise(label: str) -> None:
    with tempfile.TemporaryDirectory(prefix="android5-renderer-capabilities-") as temporary:
        fixture = Path(temporary) / "horizon-078"
        make_fixture(fixture)
        metrics_command = [sys.executable, str(METRICS_PATCHER), str(fixture)]
        capabilities_command = [sys.executable, str(CAPABILITIES_PATCHER), str(fixture)]
        run(metrics_command, f"{label} metrics pass")

        # Reproduce the failing intermediate tree: the metrics pass has already
        # installed encode timing, but the capabilities initializer is absent.
        gfx_path = fixture / FILES[1]
        gfx = gfx_path.read_text(encoding="utf-8")
        integrated_initializer = (
            "            integrated_gpu: self.info.device_type == wgpu::DeviceType::IntegratedGpu\n"
            "                && !self.info.name.starts_with(\"Apple\"),\n"
        )
        require(gfx.count(integrated_initializer) == 0, "Metrics-only fixture unexpectedly already has integrated_gpu")
        require(gfx.count("last_encode_ns: self.last_encode.as_nanos()") == 1, "Metrics pass did not create encode timing")

        run(capabilities_command, f"{label} capabilities pass")
        check_fields(fixture, label)

        first = snapshot(fixture)
        run(metrics_command, f"{label} metrics replay")
        run(capabilities_command, f"{label} capabilities replay")
        require(first == snapshot(fixture), f"{label}: patcher composition is not byte-idempotent")
        check_fields(fixture, label + " replay")


exercise("metrics -> capabilities")
print("PASS: renderer metrics -> capabilities composition declares each field once in Renderer::metrics and replays idempotently.")
