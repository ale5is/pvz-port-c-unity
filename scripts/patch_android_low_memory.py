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
    replacements = [
        ("render_distance: 12,", "render_distance: if cfg!(target_os = \"android\") { 6 } else { 12 },", "Android render distance"),
        ("simulation_distance: 12,", "simulation_distance: if cfg!(target_os = \"android\") { 4 } else { 12 },", "Android simulation distance"),
        ("max_fps: 120,", "max_fps: if cfg!(target_os = \"android\") { 60 } else { 120 },", "Android frame cap"),
        ("smooth_lighting: true,", "smooth_lighting: !cfg!(target_os = \"android\"),", "Android smooth lighting"),
        ('clouds: "true".into(),', 'clouds: (if cfg!(target_os = \"android\") { "false" } else { "true" }).into(),', "Android clouds"),
        ("particles: 0,", "particles: if cfg!(target_os = \"android\") { 2 } else { 0 },", "Android particles"),
        ("entity_distance: 1.0,", "entity_distance: if cfg!(target_os = \"android\") { 0.5 } else { 1.0 },", "Android entity distance"),
        ("entity_shadows: true,", "entity_shadows: !cfg!(target_os = \"android\"),", "Android entity shadows"),
        ("biome_blend: 2,", "biome_blend: if cfg!(target_os = \"android\") { 0 } else { 2 },", "Android biome blend"),
        ('graphics_preset: "fancy".into(),', 'graphics_preset: (if cfg!(target_os = \"android\") { "fast" } else { "fancy" }).into(),', "Android graphics preset"),
        ("mipmap_levels: 4,", "mipmap_levels: if cfg!(target_os = \"android\") { 2 } else { 4 },", "Android mipmaps"),
        ("weather_radius: 10,", "weather_radius: if cfg!(target_os = \"android\") { 3 } else { 10 },", "Android weather radius"),
        ("chunk_fade: 0.75,", "chunk_fade: if cfg!(target_os = \"android\") { 0.0 } else { 0.75 },", "Android chunk fade"),
        ("vignette: true,", "vignette: !cfg!(target_os = \"android\"),", "Android vignette"),
        ("menu_blur: 5,", "menu_blur: if cfg!(target_os = \"android\") { 0 } else { 5 },", "Android menu blur"),
    ]
    for old, new, label in replacements:
        source = replace_idempotent(source, old, new, label)
    return source


def patch_graphics(source: str) -> str:
    replacements = [
        ('Preset::Performance => (8, 6, "false", 2, false, 0, 0, 0.5, false, 3),', 'Preset::Performance => if cfg!(target_os = "android") { (6, 4, "false", 2, false, 0, 2, 0.5, false, 3) } else { (8, 6, "false", 2, false, 0, 0, 0.5, false, 3) },', "Android Performance preset"),
        ('    g.cave_culling = true;\n    g.animated_textures = true;\n    g.chunk_updates = 0;\n    g.upload_budget_kib = 0;\n    g.sky = true;\n    g.fog = true;\n    g.weather = true;', '    g.cave_culling = true;\n    g.entity_culling = cfg!(target_os = "android");\n    g.far_detail = if cfg!(target_os = "android") { FarDetail::Reduced } else { FarDetail::Full };\n    g.animated_textures = !cfg!(target_os = "android");\n    g.chunk_updates = if cfg!(target_os = "android") { 8 } else { 0 };\n    g.upload_budget_kib = if cfg!(target_os = "android") { 2048 } else { 0 };\n    g.texture_budget_mib = if cfg!(target_os = "android") { 96 } else { 0 };\n    g.workers = if cfg!(target_os = "android") { 2 } else { 0 };\n    g.resolution_scale = if cfg!(target_os = "android") { 75 } else { 100 };\n    g.sky = true;\n    g.fog = true;\n    g.weather = !cfg!(target_os = "android");', "Android Performance preset renderer limits"),
        ("preset: Preset::Custom,", "preset: if cfg!(target_os = \"android\") { Preset::Performance } else { Preset::Custom },", "Android graphics preset"),
        ("far_detail: FarDetail::Full,", "far_detail: if cfg!(target_os = \"android\") { FarDetail::Reduced } else { FarDetail::Full },", "Android far detail"),
        ("entity_culling: false,", "entity_culling: cfg!(target_os = \"android\"),", "Android entity culling"),
        ("chunk_updates: 0,", "chunk_updates: if cfg!(target_os = \"android\") { 8 } else { 0 },", "Android chunk update count"),
        ("upload_budget_kib: 0,", "upload_budget_kib: if cfg!(target_os = \"android\") { 2048 } else { 0 },", "Android upload budget"),
        ("texture_budget_mib: 0,", "texture_budget_mib: if cfg!(target_os = \"android\") { 96 } else { 0 },", "Android texture budget"),
        ("weather: true,", "weather: !cfg!(target_os = \"android\"),", "Android weather rendering"),
        ("animated_textures: true,", "animated_textures: !cfg!(target_os = \"android\"),", "Android animated textures"),
        ("workers: 0,", "workers: if cfg!(target_os = \"android\") { 2 } else { 0 },", "Android chunk workers"),
        ("resolution_scale: 100,", "resolution_scale: if cfg!(target_os = \"android\") { 75 } else { 100 },", "Android render scale"),
    ]
    for old, new, label in replacements:
        source = replace_idempotent(source, old, new, label)
    source = replace_idempotent(
        source,
        "                \"textureBudgetMiB\" => {\n                    g.texture_budget_mib = number(g.texture_budget_mib).min(16384);\n                }",
        "                \"textureBudgetMiB\" => {\n                    let budget = number(g.texture_budget_mib).min(16384);\n                    g.texture_budget_mib = if cfg!(target_os = \"android\") && budget == 0 { 96 } else { budget };\n                }",
        "Android zero texture budget fallback",
    )
    return source


def patch_catalog(source: str) -> str:
    source = replace_idempotent(
        source,
        '#[serde(default = "default_true")]\n    pub fast_chunk_upload: bool,',
        '#[serde(default)]\n    pub fast_chunk_upload: bool,',
        "2 GiB profile Fast Chunk Upload default",
    )
    low_memory = """        if horizon_client::android_runtime::low_memory_device() {
            // Preserve any setting already below the mobile ceiling; cap only costly values.
            settings.render_distance = settings.render_distance.min(6);
            settings.simulation_distance = settings.simulation_distance.min(5);
            settings.max_fps = settings.max_fps.min(60);
            settings.smooth_lighting = false;
            settings.clouds = "false".into();
            settings.particles = 2;
            settings.entity_distance = settings.entity_distance.min(0.5);
            settings.entity_shadows = false;
            settings.biome_blend = 0;
            settings.graphics_preset = "fast".into();
            settings.mipmap_levels = settings.mipmap_levels.min(2);
            settings.weather_radius = settings.weather_radius.min(3);
            settings.chunk_fade = 0.0;
            settings.menu_blur = 0;
            settings.horizon.cave_culling = true;
            settings.horizon.entity_culling = true;
            settings.horizon.far_detail = horizon_client::graphics::FarDetail::Reduced;
            settings.horizon.weather = false;
            settings.horizon.animated_textures = false;
            settings.horizon.fxaa = false;
            settings.horizon.taa = false;
            settings.horizon.upscaling = horizon_client::graphics::Upscaling::Native;
            settings.horizon.hdr = false;
            settings.horizon.chunk_updates = if settings.horizon.chunk_updates == 0 {
                8
            } else {
                settings.horizon.chunk_updates.min(8)
            };
            settings.horizon.upload_budget_kib = if self.fast_chunk_upload {
                settings.horizon.upload_budget_kib.max(4096)
            } else if settings.horizon.upload_budget_kib == 0 {
                2048
            } else {
                settings.horizon.upload_budget_kib.min(2048)
            };
            settings.horizon.texture_budget_mib = if settings.horizon.texture_budget_mib == 0 {
                96
            } else {
                settings.horizon.texture_budget_mib.min(96)
            };
            settings.horizon.workers = if settings.horizon.workers == 0 {
                2
            } else {
                settings.horizon.workers.min(2)
            };
            settings.horizon.resolution_scale = settings.horizon.resolution_scale.min(75);
            horizon_client::android_runtime::configure_cache_budget(50);
            horizon_client::android_runtime::configure_worker_limit(2);
        }
"""
    return insert_before_idempotent(
        source,
        "        settings.save(&options_path);",
        low_memory,
        "if horizon_client::android_runtime::low_memory_device()",
        "automatic Android low-memory settings",
    )

def patch_world_loading(source: str) -> str:
    original = """    let worker_threads = if cfg!(target_os = "android") && !options.execution_role.is_client() {
        (res.threads() / 2).max(2)
    } else if cfg!(target_os = "android") {
        res.threads().min(4)
    } else {
        res.threads()
    };"""
    patched = """    let worker_threads = if cfg!(target_os = "android")
        && horizon_client::android_runtime::low_memory_device()
    {
        2
    } else if cfg!(target_os = "android") && !options.execution_role.is_client() {
        (res.threads() / 2).max(2)
    } else if cfg!(target_os = "android") {
        res.threads().min(4)
    } else {
        res.threads()
    };"""
    return replace_idempotent(
        source,
        original,
        patched,
        "2 GiB Android chunk worker ceiling",
    )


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
    replacements = [
        ("if mib == 0 { 80 } else {", "if mib == 0 { 50 } else {", "Android disposable cache budget"),
        ("assert_eq!(super::cache_budgets(0), (16 << 20, 64 << 20));", "assert_eq!(super::cache_budgets(0), (10 << 20, 40 << 20));", "Android cache budget regression test"),
    ]
    for old, new, label in replacements:
        source = replace_idempotent(source, old, new, label)
    addition = """/// Read the device's physical RAM from Android's kernel memory report.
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
    // Treat unknown memory as low-memory rather than risking an OOM on old devices.
    total_kib.is_none_or(|kib| kib <= 3 * 1024 * 1024)
}

/// True on Android devices with at most 3 GiB physical RAM (or unreadable MemTotal).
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
        assert_eq!(super::mem_total_kib("MemTotal:        2048000 kB\nMemFree: 100 kB"), Some(2_048_000));
        assert!(super::is_low_memory_total(Some(2_048_000)));
        assert!(super::is_low_memory_total(Some(3 * 1024 * 1024)));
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
    settings = root / "crates/horizon-client-render/src/settings.rs"
    graphics = root / "crates/horizon-client-render/src/graphics.rs"
    runtime = root / "crates/horizon-client-render/src/android_runtime.rs"
    catalog = root / "crates/horizon-client/src/android/catalog.rs"
    device_preferences = root / "crates/horizon-client/src/android/device_preferences.rs"
    audio = root / "crates/horizon-client-render/src/audio.rs"
    gfx = root / "crates/horizon-client-render/src/gfx.rs"
    game = root / "crates/horizon-client/src/game.rs"
    world_loading = root / "crates/horizon-client/src/game/world_loading.rs"
    required = (settings, graphics, runtime, catalog, device_preferences, audio, gfx, game, world_loading)
    if not all(path.is_file() for path in required):
        raise SystemExit(f"Staged Horizon Android/renderer sources not found under {root}")
    settings.write_text(patch_settings(settings.read_text(encoding="utf-8")), encoding="utf-8")
    graphics.write_text(patch_graphics(graphics.read_text(encoding="utf-8")), encoding="utf-8")
    runtime.write_text(patch_runtime(runtime.read_text(encoding="utf-8")), encoding="utf-8")
    catalog.write_text(patch_catalog(catalog.read_text(encoding="utf-8")), encoding="utf-8")
    device_preferences.write_text(
        patch_device_preferences(device_preferences.read_text(encoding="utf-8")), encoding="utf-8"
    )
    audio.write_text(patch_audio_memory(audio.read_text(encoding="utf-8")), encoding="utf-8")
    gfx.write_text(patch_renderer_memory(gfx.read_text(encoding="utf-8")), encoding="utf-8")
    game.write_text(patch_game_memory(game.read_text(encoding="utf-8")), encoding="utf-8")
    world_loading.write_text(
        patch_world_loading(world_loading.read_text(encoding="utf-8")), encoding="utf-8"
    )
    print("Android low-memory profile applied on devices <=3 GiB: runtime CPU/GPU caps, 75% world resolution, 96 MiB texture budget, 50 MiB disposable caches, 2 chunk workers, sequential resource loading, ADPF, opt-in Fast Chunk Upload, and memory-warning cleanup.", flush=True)


def self_test() -> None:
    settings = """render_distance: 12,
simulation_distance: 12,
max_fps: 120,
smooth_lighting: true,
clouds: "true".into(),
particles: 0,
entity_distance: 1.0,
entity_shadows: true,
biome_blend: 2,
graphics_preset: "fancy".into(),
mipmap_levels: 4,
weather_radius: 10,
chunk_fade: 0.75,
vignette: true,
menu_blur: 5,
"""
    runtime = """let bytes = if mib == 0 { 80 } else { mib.min(1024) } as usize * (1 << 20);\nassert_eq!(super::cache_budgets(0), (16 << 20, 64 << 20));\nstatic EXPERIMENTAL_LEAF_CULLING: AtomicBool = AtomicBool::new(false);\n"""
    graphics = """preset: Preset::Custom,
far_detail: FarDetail::Full,
entity_culling: false,
chunk_updates: 0,
upload_budget_kib: 0,
texture_budget_mib: 0,
weather: true,
animated_textures: true,
workers: 0,
resolution_scale: 100,
Preset::Performance => (8, 6, "false", 2, false, 0, 0, 0.5, false, 3),
    g.cave_culling = true;
    g.animated_textures = true;
    g.chunk_updates = 0;
    g.upload_budget_kib = 0;
    g.sky = true;
    g.fog = true;
    g.weather = true;
                "textureBudgetMiB" => {
                    g.texture_budget_mib = number(g.texture_budget_mib).min(16384);
                }
"""
    catalog = """#[serde(default = "default_true")]
    pub zero_latency_touch: bool,
    #[serde(default = "default_true")]
    pub fast_chunk_upload: bool,\n        settings.save(&options_path);"""
    device_preferences = """#[derive(Clone, Copy, Default, Serialize, Deserialize)]
#[serde(default)]
pub struct Settings {
    pub display_hz: u16,
    pub performance_hints: bool,
    pub gpu_profile: bool,
}

impl Settings {
    pub fn migrate_missing(&mut self, client: &Value, touch: &Value) {
        if client.get("performance_hints").is_none() {
            self.performance_hints = touch["performance_hints"].as_bool().unwrap_or(false);
        }
    }
}
#[cfg(test)]
mod tests {
    fn corrupt() {
        assert_eq!(settings.display_hz, 0);
            assert!(!settings.performance_hints && !settings.gpu_profile);
    }
}"""
    audio = """    fn size(samples: &Samples) -> usize { 0 }
    pub fn stop_all(&mut self) {
        self.engine.stop_all(&mut self.backend);
    }
"""
    gfx = """    pub fn invalidate_menu_blur(&mut self) {
        if let Some(blur) = &mut self.menu_blur {
            blur.invalidate();
        }
    }
"""
    game = """let parallel = threads > 1;
impl ApplicationHandler for App {
}
"""
    world_loading = """    let worker_threads = if cfg!(target_os = "android") && !options.execution_role.is_client() {
        (res.threads() / 2).max(2)
    } else if cfg!(target_os = "android") {
        res.threads().min(4)
    } else {
        res.threads()
    };"""
    patched_settings = patch_settings(settings)
    patched_graphics = patch_graphics(graphics)
    patched_runtime = patch_runtime(runtime)
    patched_catalog = patch_catalog(catalog)
    patched_device_preferences = patch_device_preferences(device_preferences)
    patched_audio = patch_audio_memory(audio)
    patched_gfx = patch_renderer_memory(gfx)
    patched_game = patch_game_memory(game)
    patched_world_loading = patch_world_loading(world_loading)
    assert "render_distance: if cfg!(target_os = \"android\") { 6 } else { 12 }," in patched_settings
    assert "max_fps: if cfg!(target_os = \"android\") { 60 } else { 120 }," in patched_settings
    assert 'graphics_preset: (if cfg!(target_os = \"android\") { "fast" } else { "fancy" }).into(),' in patched_settings
    assert "texture_budget_mib: if cfg!(target_os = \"android\") { 96 } else { 0 }," in patched_graphics
    assert "resolution_scale: if cfg!(target_os = \"android\") { 75 } else { 100 }," in patched_graphics
    assert 'Preset::Performance => if cfg!(target_os = "android") { (6, 4, "false", 2, false, 0, 2, 0.5, false, 3) } else {' in patched_graphics
    assert "g.upload_budget_kib = if cfg!(target_os = \"android\") { 2048 } else { 0 };" in patched_graphics
    assert "g.workers = if cfg!(target_os = \"android\") { 2 } else { 0 };" in patched_graphics
    assert "g.entity_culling = cfg!(target_os = \"android\");" in patched_graphics
    assert "g.far_detail = if cfg!(target_os = \"android\") { FarDetail::Reduced } else { FarDetail::Full };" in patched_graphics
    assert "g.texture_budget_mib = if cfg!(target_os = \"android\") && budget == 0 { 96 } else { budget };" in patched_graphics
    assert patch_settings(patched_settings) == patched_settings
    assert '#[serde(default)]\n    pub fast_chunk_upload: bool,' in patched_catalog
    assert '#[serde(default = "default_true")]\n    pub zero_latency_touch: bool,' in patched_catalog
    assert "performance_hints: true" in patched_device_preferences
    assert 'touch["performance_hints"].as_bool().unwrap_or(true)' in patched_device_preferences
    assert 'assert!(settings.performance_hints && !settings.gpu_profile);' in patched_device_preferences
    assert patch_catalog(patched_catalog) == patched_catalog
    assert patch_device_preferences(patched_device_preferences) == patched_device_preferences
    assert "pub fn trim_memory(&mut self)" in patched_audio
    assert "cache.clear();" in patched_audio
    assert patch_audio_memory(patched_audio) == patched_audio
    assert "self.post_effects = None;" in patched_gfx and "self.frame_scale = None;" in patched_gfx
    assert patch_renderer_memory(patched_gfx) == patched_gfx
    assert "let parallel = threads > 1 && !horizon_client::android_runtime::low_memory_device();" in patched_game
    assert "fn memory_warning(&mut self, _event_loop: &ActiveEventLoop)" in patched_game
    assert "game.host.audio.trim_memory();" in patched_game and "game.host.renderer" in patched_game and "loading.prepared_renderer" in patched_game
    assert patch_game_memory(patched_game) == patched_game
    assert "low_memory_device()" in patched_world_loading and "        2\n    } else if cfg!(target_os = \"android\")" in patched_world_loading
    assert patch_world_loading(patched_world_loading) == patched_world_loading
    assert "if mib == 0 { 50 } else {" in patched_runtime
    assert "(10 << 20, 40 << 20)" in patched_runtime
    assert "pub fn low_memory_device() -> bool" in patched_runtime
    assert "kib <= 3 * 1024 * 1024" in patched_runtime
    assert "is_low_memory_total(None)" in patched_runtime
    assert "settings.render_distance = settings.render_distance.min(6);" in patched_catalog
    assert "settings.horizon.resolution_scale = settings.horizon.resolution_scale.min(75);" in patched_catalog
    assert "settings.horizon.weather = false;" in patched_catalog
    assert "settings.horizon.taa = false;" in patched_catalog
    assert "settings.horizon.upscaling = horizon_client::graphics::Upscaling::Native;" in patched_catalog
    assert "if self.fast_chunk_upload" in patched_catalog
    assert "configure_cache_budget(50)" in patched_catalog
    assert "configure_worker_limit(2)" in patched_catalog
    assert patch_graphics(patched_graphics) == patched_graphics
    assert patch_runtime(patched_runtime) == patched_runtime
    assert "else { 12 }" in patched_settings and "else { 100 }" in patched_graphics
    print("Android low-memory patch self-test passed (Android-only values, desktop defaults preserved, idempotent).")


def main() -> None:
    if len(sys.argv) == 2 and sys.argv[1] == "--self-test":
        self_test()
        return
    if len(sys.argv) != 2:
        raise SystemExit("usage: patch_android_low_memory.py HORIZON_STAGE | --self-test")
    patch_tree(Path(sys.argv[1]).resolve())


if __name__ == "__main__":
    main()
