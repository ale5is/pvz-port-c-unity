#!/usr/bin/env python3
"""Port Starling's opt-in Android render-submit thread to pinned Horizon 0.7.8."""
from pathlib import Path
import sys

SUBMIT_RS = r'''//! Finish, submit and present eligible frames on a dedicated thread.
use std::ops::Deref;
use std::sync::{Arc, Mutex, mpsc};
use std::sync::atomic::{AtomicBool, AtomicU64, Ordering};
use std::thread::JoinHandle;
use std::time::{Duration, Instant};
use wgpu::{CommandEncoder, Queue as WgpuQueue, SurfaceTexture};

struct Job {
    encoder: CommandEncoder,
    surface: SurfaceTexture,
}

pub struct Queue {
    queue: WgpuQueue,
    jobs: Option<mpsc::Sender<Job>>,
    handle: Option<JoinHandle<()>>,
    pending: AtomicBool,
    done: Mutex<mpsc::Receiver<()>>,
    waited: AtomicU64,
    lost: Arc<AtomicBool>,
}

impl Queue {
    pub fn new(queue: WgpuQueue, threaded: bool, lost: Arc<AtomicBool>) -> Self {
        let (done_tx, done_rx) = mpsc::channel::<()>();
        let mut this = Self {
            queue, jobs: None, handle: None, pending: AtomicBool::new(false),
            done: Mutex::new(done_rx), waited: AtomicU64::new(0), lost,
        };
        if !threaded { return this; }
        let (jobs, receiver) = mpsc::channel::<Job>();
        let queue = this.queue.clone();
        let lost = this.lost.clone();
        match std::thread::Builder::new().name("Horizon render submit".into()).spawn(move || {
            for job in receiver {
                let commands = job.encoder.finish();
                queue.submit([commands]);
                if !lost.load(Ordering::Relaxed) { queue.present(job.surface); }
                let _ = done_tx.send(());
            }
        }) {
            Ok(handle) => { this.jobs = Some(jobs); this.handle = Some(handle); }
            Err(error) => log::warn!("Horizon renderer: no submit thread ({error}); submitting in place"),
        }
        this
    }

    pub fn threaded(&self) -> bool { self.jobs.is_some() }

    pub fn submit_frame(&self, encoder: CommandEncoder, surface: SurfaceTexture) {
        self.wait();
        if let Some(jobs) = &self.jobs {
            let job = Job { encoder, surface };
            match jobs.send(job) {
                Ok(()) => {
                    self.pending.store(true, Ordering::Release);
                    return;
                }
                Err(error) => {
                    let job = error.0;
                    self.queue.submit([job.encoder.finish()]);
                    if !self.lost.load(Ordering::Relaxed) { self.queue.present(job.surface); }
                    return;
                }
            }
        }
        self.queue.submit([encoder.finish()]);
        if !self.lost.load(Ordering::Relaxed) { self.queue.present(surface); }
    }

    pub fn present(&self, surface: SurfaceTexture) {
        self.wait();
        self.queue.present(surface);
    }

    pub fn wait(&self) {
        if !self.pending.load(Ordering::Acquire) { return; }
        let done = self.done.lock().unwrap_or_else(std::sync::PoisonError::into_inner);
        if !self.pending.load(Ordering::Acquire) { return; }
        let started = Instant::now();
        done.recv().expect("Horizon renderer: submit thread stopped");
        self.pending.store(false, Ordering::Release);
        let nanos = u64::try_from(started.elapsed().as_nanos()).unwrap_or(u64::MAX);
        self.waited.fetch_add(nanos, Ordering::Relaxed);
    }

    pub fn take_waited(&self) -> Duration {
        Duration::from_nanos(self.waited.swap(0, Ordering::Relaxed))
    }

    pub fn raw(&self) -> &WgpuQueue {
        self.wait();
        &self.queue
    }
}

impl Deref for Queue {
    type Target = WgpuQueue;
    fn deref(&self) -> &WgpuQueue { self.wait(); &self.queue }
}

impl Drop for Queue {
    fn drop(&mut self) {
        self.wait();
        self.jobs.take();
        if let Some(handle) = self.handle.take() { let _ = handle.join(); }
    }
}
'''

def replace_once(source, old, new, label):
    count = source.count(old)
    if count != 1:
        raise SystemExit(f"{label}: expected one source block, found {count}")
    return source.replace(old, new, 1)

def patch_graphics(path):
    s = path.read_text(encoding="utf-8")
    s = replace_once(s, "sync::atomic::{AtomicU32, Ordering},",
        "sync::atomic::{AtomicBool, AtomicU32, Ordering},", "graphics atomics")
    s = replace_once(s,
        "static REPORTED: [AtomicU32; 2] = [AtomicU32::new(0), AtomicU32::new(0)];",
        "static REPORTED: [AtomicU32; 2] = [AtomicU32::new(0), AtomicU32::new(0)];\nstatic SUBMIT_THREAD: AtomicBool = AtomicBool::new(cfg!(target_os = \"android\"));\n\npub fn submit_thread_wanted() -> bool { SUBMIT_THREAD.load(Ordering::Relaxed) }",
        "submit-thread state")
    s = replace_once(s,
        "    pub shadow_cache: bool,\n    /// The graphics API (Windows only; see `GraphicsApi`).",
        "    pub shadow_cache: bool,\n    /// Finish and submit eligible Android frames on a separate thread. Next start.\n    pub submit_thread: bool,\n    /// The graphics API (Windows only; see GraphicsApi).",
        "Graphics field")
    s = replace_once(s, "            shadow_cache: false,\n            api: GraphicsApi::Auto,",
        "            shadow_cache: false,\n            submit_thread: cfg!(target_os = \"android\"),\n            api: GraphicsApi::Auto,", "Graphics default")
    s = replace_once(s, "        g\n    }\n    pub fn parse(text: &str) -> Self {",
        "        SUBMIT_THREAD.store(g.submit_thread, Ordering::Relaxed);\n        g\n    }\n    pub fn parse(text: &str) -> Self {", "Graphics load")
    s = replace_once(s, '                "shadowCache" => g.shadow_cache = flag(g.shadow_cache),',
        '                "shadowCache" => g.shadow_cache = flag(g.shadow_cache),\n                "submitThread" => g.submit_thread = flag(g.submit_thread),', "Graphics parse")
    s = replace_once(s, 'shadowCache:{}\\ngraphicsApi:{}',
        'shadowCache:{}\\nsubmitThread:{}\\ngraphicsApi:{}', "Graphics serialize key")
    s = replace_once(s, "            bool_text(self.shadow_cache),\n            self.api.name(),",
        "            bool_text(self.shadow_cache),\n            bool_text(self.submit_thread),\n            self.api.name(),", "Graphics serialize value")
    s = replace_once(s, "    pub fn save(&self, dir: &Path) {\n        let _ = fs::write(dir.join(FILE), self.serialize());",
        "    pub fn save(&self, dir: &Path) {\n        SUBMIT_THREAD.store(self.submit_thread, Ordering::Relaxed);\n        let _ = fs::write(dir.join(FILE), self.serialize());", "Graphics save")
    path.write_text(s, encoding="utf-8")

def patch_ui(path):
    s = path.read_text(encoding="utf-8")
    s = replace_once(s, "    BatteryMode,\n    ShadowCache,", "    BatteryMode,\n    ShadowCache,\n    SubmitThread,", "UI enum")
    s = replace_once(s, '            H::ResolutionScale => labelled("Resolution Scale", format!("{}%", g.resolution_scale)),',
        '            H::SubmitThread => labelled("Submit Thread", on_off(g.submit_thread)),\n            H::ResolutionScale => labelled("Resolution Scale", format!("{}%", g.resolution_scale)),', "UI label")
    s = replace_once(s, "            H::ShadowCache => g.shadow_cache = !g.shadow_cache,",
        "            H::ShadowCache => g.shadow_cache = !g.shadow_cache,\n            H::SubmitThread => g.submit_thread = !g.submit_thread,", "UI toggle")
    s = replace_once(s, "            Item::Horizon(H::ShadowCache) => g.shadow_cache,",
        "            Item::Horizon(H::ShadowCache) => g.shadow_cache,\n            Item::Horizon(H::SubmitThread) => g.submit_thread,", "UI switch")
    s = replace_once(s, "                    | H::ShadowCache\n                    | H::GraphicsApi",
        "                    | H::ShadowCache\n                    | H::SubmitThread\n                    | H::GraphicsApi", "UI preset handling")
    s = replace_once(s,
        '            h(\n                H::ShadowCache,\n                Saves,\n                "Reuses the pack shadow map when sun, view and world match. Off by default.",\n            ),',
        '            h(\n                H::ShadowCache,\n                Saves,\n                "Reuses the pack shadow map when sun, view and world match. Off by default.",\n            ),\n            h(\n                H::SubmitThread,\n                None,\n                "Finishes and submits eligible non-VSync frames on another thread. May stutter on some GPUs; next start.",\n            ),',
        "UI row")
    path.write_text(s, encoding="utf-8")

def patch_renderer(path, submit_path):
    s = path.read_text(encoding="utf-8")
    s = replace_once(s, "mod readback;\n", "mod readback;\npub mod submit;\n", "renderer module")
    s = replace_once(s, "    pub queue: wgpu::Queue,", "    pub queue: submit::Queue,", "renderer queue")
    s = replace_once(s, "            None => open_device(&window, offscreen, api, layers).await?,\n        };",
        "            None => open_device(&window, offscreen, api, layers).await?,\n        };\n        let queue = submit::Queue::new(queue, !offscreen && crate::graphics::submit_thread_wanted(), device_lost.clone());",
        "queue wrapper construction")
    clone_uses = s.count("            queue: self.queue.clone(),")
    if clone_uses != 2:
        raise SystemExit(f"expected two raw queue clone sites, found {clone_uses}")
    s = s.replace("            queue: self.queue.clone(),", "            queue: self.queue.raw().clone(),")
    s = replace_once(s, "                    queue: renderer.queue.clone(),",
        "                    queue: renderer.queue.raw().clone(),", "replacement renderer queue clone")
    s = replace_once(s,
        '        let commands = crate::spans::time("encode", || encoder.finish());\n        let first_frame = self.first_frame == FirstFrame::Submit;',
        '        let first_frame = self.first_frame == FirstFrame::Submit;\n        #[cfg(target_os = "android")]\n        let startup_pending = self.startup.is_some();\n        #[cfg(not(target_os = "android"))]\n        let startup_pending = false;\n        let submit_on_worker = self.queue.threaded()\n            && surface_frame.is_some()\n            && self.config.present_mode != wgpu::PresentMode::Fifo\n            && !reconfigure && !first_frame && !startup_pending\n            && checks.is_none() && readback.is_none() && hdr_readback.is_none()\n            && self.gpu_timer.is_none() && self.gpu_stages.is_none()\n            && self.cull.is_none() && self.hdr.is_none() && !self.pass_timing;\n        if submit_on_worker {\n            self.queue.submit_frame(encoder, surface_frame.expect("checked above"));\n            self.last_wait += self.queue.take_waited();\n            self.last_encode = started.elapsed().saturating_sub(self.last_wait);\n            self.visible = visible;\n            self.visible_lods = visible_lods;\n            self.shadow_visible = shadow_visible;\n            return Ok(true);\n        }\n        let commands = crate::spans::time("encode", || encoder.finish());',
        "worker frame gate")
    path.write_text(s, encoding="utf-8")
    submit_path.write_text(SUBMIT_RS, encoding="utf-8")

def self_test():
    assert "Horizon render submit" in SUBMIT_RS
    assert "pub fn submit_frame" in SUBMIT_RS
    print("Android Submit Thread patch source self-test passed.")

def main():
    if len(sys.argv) == 2 and sys.argv[1] == "--self-test":
        self_test()
        return
    if len(sys.argv) != 2:
        raise SystemExit("usage: patch_android_submit_thread.py HORIZON_STAGE | --self-test")
    stage = Path(sys.argv[1]).resolve()
    base = stage / "crates/horizon-client-render/src"
    patch_graphics(base / "graphics.rs")
    patch_ui(base / "graphics_ui.rs")
    patch_renderer(base / "gfx.rs", base / "gfx/submit.rs")
    print("Android Submit Thread patch applied with non-FIFO, callback-free safety gates.")

if __name__ == "__main__":
    main()
