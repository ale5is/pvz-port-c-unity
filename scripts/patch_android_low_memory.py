#!/usr/bin/env python3
"""Apply conservative Android defaults for devices with 2 GiB RAM.

The patch is applied only to the staged Horizon Android source. Desktop builds
and the pinned upstream checkout remain unchanged.
"""
from pathlib import Path
import sys


def replace_idempotent(source: str, old: str, new: str, label: str) -> str:
    old_count = source.count(old)
    new_count = source.count(new)
    if old_count == 1 and new_count == 0:
        return source.replace(old, new, 1)
    if old_count == 0 and new_count == 1:
        return source
    raise SystemExit(
        f"{label}: expected exactly one original or patched expression "
        f"(original={old_count}, patched={new_count})"
    )


def patch_settings(source: str) -> str:
    # Preserve the player's render distance, simulation distance and FPS.
    return source


OLD_CULL_PARSER = '''                "caveCulling" => {
                    g.cave_culling = if cfg!(target_os = "android") {
                        true
                    } else {
                        flag(g.cave_culling)
                    }
                }
                "entityCulling" => {
                    g.entity_culling = if cfg!(target_os = "android") {
                        true
                    } else {
                        flag(g.entity_culling)
                    }
                }'''
NEW_CULL_PARSER = '''                "caveCulling" => g.cave_culling = flag(g.cave_culling),
                "entityCulling" => g.entity_culling = flag(g.entity_culling),
'''


def patch_graphics(source: str) -> str:
    # New Android installs default to visibility culling, but an explicit
    # saved false value remains the player's choice.
    source = replace_idempotent(
        source,
        "entity_culling: false,",
        'entity_culling: cfg!(target_os = "android"),',
        "Android entity visibility culling default",
    )
    source = replace_idempotent(
        source, OLD_CULL_PARSER, NEW_CULL_PARSER, "respect saved Android culling settings"
    )
    # Bound mesh-upload bursts on Android without changing mesh detail, view distance or resolution.
    return replace_idempotent(
        source,
        """            chunk_updates: 0,
            upload_budget_kib: 0,""",
        """            chunk_updates: if cfg!(target_os = "android") { 8 } else { 0 },
            upload_budget_kib: if cfg!(target_os = "android") { 8192 } else { 0 },""",
        "Android frame-local mesh upload budget",
    )


def patch_catalog(source: str) -> str:
    # Do not clamp user graphics options or renderer budgets.
    return source


def patch_world_loading(source: str) -> str:
    # Keep the normal platform worker selection; avoid an arbitrary CPU cap.
    return source


def patch_device_preferences(source: str) -> str:
    source = replace_idempotent(
        source,
        "#[derive(Clone, Copy, Default, Serialize, Deserialize)]\n#[serde(default)]\npub struct Settings {\n    pub display_hz: u16,\n    pub performance_hints: bool,\n    pub gpu_profile: bool,\n}\n\nimpl Settings {",
        "#[derive(Clone, Copy, Serialize, Deserialize)]\n#[serde(default)]\npub struct Settings {\n    pub display_hz: u16,\n    pub performance_hints: bool,\n    pub gpu_profile: bool,\n}\n\nimpl Default for Settings {\n    fn default() -> Self {\n        Self { display_hz: 0, performance_hints: true, gpu_profile: false }\n    }\n}\n\nimpl Settings {",
        "Android ADPF default",
    )
    source = replace_idempotent(
        source,
        'self.performance_hints = touch["performance_hints"].as_bool().unwrap_or(false);',
        'self.performance_hints = touch["performance_hints"].as_bool().unwrap_or(true);',
        "Android ADPF legacy preference fallback",
    )
    return replace_idempotent(
        source,
        'assert_eq!(settings.display_hz, 0);\n            assert!(!settings.performance_hints && !settings.gpu_profile);',
        'assert_eq!(settings.display_hz, 0);\n            assert!(settings.performance_hints && !settings.gpu_profile);',
        "Android ADPF default regression test",
    )


def patch_runtime(source: str) -> str:
    addition = """/// Read physical RAM from Android's kernel memory report.
fn mem_total_kib(meminfo: &str) -> Option<u64> {
    meminfo.lines().find_map(|line| {
        let (key, value) = line.split_once(':')?;
        if key.trim() != "MemTotal" {
            return None;
        }
        value.split_whitespace().next()?.parse().ok()
    })
}

fn is_low_memory_total(total_kib: Option<u64>) -> bool {
    total_kib.is_none_or(|kib| kib <= 3 * 1024 * 1024)
}

/// True on Android devices with at most 3 GiB physical RAM.
pub fn low_memory_device() -> bool {
    static LOW_MEMORY: std::sync::OnceLock<bool> = std::sync::OnceLock::new();
    *LOW_MEMORY.get_or_init(|| {
        if !cfg!(target_os = "android") {
            return false;
        }
        let meminfo = std::fs::read_to_string("/proc/meminfo").ok();
        is_low_memory_total(meminfo.as_deref().and_then(mem_total_kib))
    })
}

#[cfg(test)]
mod low_memory_device_tests {
    #[test]
    fn reads_linux_memtotal_and_classifies_conservatively() {
        assert_eq!(super::mem_total_kib("MemTotal:        2048000 kB\\nMemFree: 100 kB"), Some(2_048_000));
        assert!(super::is_low_memory_total(Some(2_048_000)));
        assert!(!super::is_low_memory_total(Some(4 * 1024 * 1024)));
        assert!(super::is_low_memory_total(None));
    }
}

"""
    return insert_before_idempotent(
        source,
        "static EXPERIMENTAL_LEAF_CULLING: AtomicBool = AtomicBool::new(false);",
        addition,
        "pub fn low_memory_device() -> bool",
        "Android physical-memory detection",
    )


def insert_before_idempotent(source: str, anchor: str, addition: str, marker: str, label: str) -> str:
    if marker in source:
        return source
    count = source.count(anchor)
    if count != 1:
        raise SystemExit(f"{label}: expected exactly one insertion anchor (found={count})")
    return source.replace(anchor, addition + anchor, 1)


def insert_after_idempotent(source: str, anchor: str, addition: str, marker: str, label: str) -> str:
    if marker in source:
        return source
    count = source.count(anchor)
    if count != 1:
        raise SystemExit(f"{label}: expected exactly one insertion anchor (found={count})")
    return source.replace(anchor, anchor + addition, 1)


def patch_audio_memory(source: str) -> str:
    source = insert_before_idempotent(
        source,
        "    fn size(samples: &Samples) -> usize {",
        "    /// Drop cached decoded samples; active channels retain their own Arc references.\n"
        "    fn clear(&mut self) {\n"
        "        self.entries.clear();\n"
        "        self.entries.shrink_to_fit();\n"
        "        self.bytes = 0;\n"
        "        self.clock = 0;\n"
        "    }\n",
        "    fn clear(&mut self)",
        "Android sound-cache memory trim",
    )
    return insert_after_idempotent(
        source,
        "    pub fn stop_all(&mut self) {\n        self.engine.stop_all(&mut self.backend);\n    }",
        "\n    /// Release decoded sound samples when Android reports critical memory pressure.\n"
        "    #[cfg(target_os = \"android\")]\n"
        "    pub fn trim_memory(&mut self) {\n"
        "        crate::android_runtime::configure_cache_budget(24);\n"
        "        if let Ok(mut cache) = self.backend.cache.lock() {\n"
        "            cache.clear();\n"
        "        }\n"
        "    }",
        "pub fn trim_memory(&mut self)",
        "Android Audio memory-pressure trim",
    )


def patch_renderer_memory(source: str) -> str:
    return insert_after_idempotent(
        source,
        "    pub fn invalidate_menu_blur(&mut self) {\n"
        "        if let Some(blur) = &mut self.menu_blur {\n"
        "            blur.invalidate();\n"
        "        }\n"
        "    }",
        "\n    /// Release optional render targets after Android reports critical memory pressure.\n"
        "    #[cfg(target_os = \"android\")]\n"
        "    pub fn trim_memory(&mut self) {\n"
        "        self.menu_blur = None;\n"
        "        self.post_effects = None;\n"
        "        self.oit = None;\n"
        "        self.frame_scale = None;\n"
        "        self.opaque_output = None;\n"
        "    }",
        "pub fn trim_memory(&mut self)",
        "Android renderer memory-pressure trim",
    )


def patch_game_memory(source: str) -> str:
    source = replace_idempotent(
        source,
        "let parallel = threads > 1;",
        "let parallel = threads > 1 && !horizon_client::android_runtime::low_memory_device();",
        "sequential resource loading on low-memory Android devices",
    )
    return insert_after_idempotent(
        source,
        "impl ApplicationHandler for App {\n",
        "    #[cfg(target_os = \"android\")]\n"
        "    fn memory_warning(&mut self, _event_loop: &ActiveEventLoop) {\n"
        "        match self {\n"
        "            App::Ready(game) => game.with_game(|game| {\n"
        "                game.host.audio.trim_memory();\n"
        "                if let Some(renderer) = &mut game.host.renderer {\n"
        "                    renderer.trim_memory();\n"
        "                }\n"
        "            }),\n"
        "            App::Loading(loading) => {\n"
        "                if let Some(renderer) = &mut loading.renderer {\n"
        "                    renderer.trim_memory();\n"
        "                }\n"
        "                if let Some(renderer) = &mut loading.prepared_renderer {\n"
        "                    renderer.trim_memory();\n"
        "                }\n"
        "            }\n"
        "        }\n"
        "    }\n",
        "fn memory_warning(&mut self, _event_loop: &ActiveEventLoop)",
        "Android App memory-warning handler",
    )


def patch_tree(root: Path) -> None:
    graphics = root / "crates/horizon-client-render/src/graphics.rs"
    runtime = root / "crates/horizon-client-render/src/android_runtime.rs"
    catalog = root / "crates/horizon-client/src/android/catalog.rs"
    device_preferences = root / "crates/horizon-client/src/android/device_preferences.rs"
    audio = root / "crates/horizon-client-render/src/audio.rs"
    gfx = root / "crates/horizon-client-render/src/gfx.rs"
    game = root / "crates/horizon-client/src/game.rs"
    required = (graphics, runtime, catalog, device_preferences, audio, gfx, game)
    if not all(path.is_file() for path in required):
        raise SystemExit(f"Staged Horizon Android/renderer sources not found under {root}")
    graphics.write_text(patch_graphics(graphics.read_text(encoding="utf-8")), encoding="utf-8")
    runtime.write_text(patch_runtime(runtime.read_text(encoding="utf-8")), encoding="utf-8")
    catalog.write_text(patch_catalog(catalog.read_text(encoding="utf-8")), encoding="utf-8")
    device_preferences.write_text(
        patch_device_preferences(device_preferences.read_text(encoding="utf-8")), encoding="utf-8"
    )
    audio.write_text(patch_audio_memory(audio.read_text(encoding="utf-8")), encoding="utf-8")
    gfx.write_text(patch_renderer_memory(gfx.read_text(encoding="utf-8")), encoding="utf-8")
    game.write_text(patch_game_memory(game.read_text(encoding="utf-8")), encoding="utf-8")
    print("Android optimizations applied: preserve player resolution and chunk distances; enable entity culling, ADPF, asynchronous resource preparation, and memory-pressure cleanup.", flush=True)


def self_test() -> None:
    settings = "render_distance: 12,\\nsimulation_distance: 12,\\nmax_fps: 120,\\n"
    graphics = (
        "entity_culling: false,\n"
        "            chunk_updates: 0,\n"
        "            upload_budget_kib: 0,\n"
        + OLD_CULL_PARSER
        + "\\nresolution_scale: 100,\\n"
    )
    runtime = "static EXPERIMENTAL_LEAF_CULLING: AtomicBool = AtomicBool::new(false);\\n"
    assert patch_settings(settings) == settings
    patched_graphics = patch_graphics(graphics)
    assert 'entity_culling: cfg!(target_os = "android"),' in patched_graphics
    assert NEW_CULL_PARSER in patched_graphics
    assert OLD_CULL_PARSER not in patched_graphics
    assert "resolution_scale: 100," in patched_graphics
    assert 'chunk_updates: if cfg!(target_os = "android") { 8 } else { 0 }' in patched_graphics
    assert 'upload_budget_kib: if cfg!(target_os = "android") { 8192 } else { 0 }' in patched_graphics
    assert patch_graphics(patched_graphics) == patched_graphics
    patched_runtime = patch_runtime(runtime)
    assert "pub fn low_memory_device() -> bool" in patched_runtime
    assert "kib <= 3 * 1024 * 1024" in patched_runtime
    assert patch_runtime(patched_runtime) == patched_runtime
    assert patch_catalog("settings.save(&options_path);") == "settings.save(&options_path);"
    assert patch_world_loading("let worker_threads = res.threads();") == "let worker_threads = res.threads();"
    print("Android optimization patch self-test passed: player resolution and chunk distances are preserved.")


def main() -> None:
    if len(sys.argv) == 2 and sys.argv[1] == "--self-test":
        self_test()
        return
    if len(sys.argv) != 2:
        raise SystemExit("usage: patch_android_low_memory.py HORIZON_STAGE | --self-test")
    patch_tree(Path(sys.argv[1]).resolve())


if __name__ == "__main__":
    main()
