#!/usr/bin/env python3
"""Add an explicit maximum-performance preset without touching render resolution."""
from pathlib import Path
import sys

REPLACEMENTS = (
    (
        """pub enum Preset {
    Performance,
    Balanced,""",
        """pub enum Preset {
    FullPerformance,
    Performance,
    Balanced,""",
        "preset enum",
    ),
    (
        """pub const ALL: [Preset; 5] = [
        Preset::Performance,
        Preset::Balanced,
        Preset::Quality,
        Preset::Ultra,
        Preset::Custom,
    ];""",
        """pub const ALL: [Preset; 6] = [
        Preset::Performance,
        Preset::Balanced,
        Preset::Quality,
        Preset::FullPerformance,
        Preset::Ultra,
        Preset::Custom,
    ];""",
        "preset choices",
    ),
    (
        """        match self {
            Preset::Performance => "performance",""",
        """        match self {
            Preset::FullPerformance => "full_performance",
            Preset::Performance => "performance",""",
        "preset serialization name",
    ),
    (
        """        match self {
            Preset::Performance => "Performance",""",
        """        match self {
            Preset::FullPerformance => "Maximum Performance",
            Preset::Performance => "Performance",""",
        "preset menu label",
    ),
    (
        """        match preset {
            Preset::Performance => (8, 6, "false", 2, false, 0, 0, 0.5, false, 3),""",
        """        match preset {
            Preset::FullPerformance => (2, 5, "false", 2, false, 0, 0, 0.25, false, 0),
            Preset::Performance => (8, 6, "false", 2, false, 0, 0, 0.5, false, 3),""",
        "maximum-performance vanilla settings",
    ),
    (
        """    g.preset = preset;
    g.cave_culling = true;
    g.animated_textures = true;
    g.chunk_updates = 0;
    g.upload_budget_kib = 0;
    g.sky = true;
    g.fog = true;
    g.weather = true;""",
        """    if preset == Preset::FullPerformance {
        s.smooth_lighting = false;
        s.chunk_fade = 0.0;
        s.vignette = false;
        s.improved_transparency = false;
        s.menu_blur = 0;
        g.dither_cutout_mips = false;
        g.fxaa = false;
        g.taa = false;
        g.hdr = false;
    }
    g.preset = preset;
    g.cave_culling = true;
    g.animated_textures = preset != Preset::FullPerformance;
    g.chunk_updates = if preset == Preset::FullPerformance { 4 } else { 0 };
    g.upload_budget_kib = if preset == Preset::FullPerformance { 2048 } else { 0 };
    if preset == Preset::FullPerformance {
        g.lod_distance = 0;
    }
    g.sky = preset != Preset::FullPerformance;
    g.fog = preset != Preset::FullPerformance;
    g.weather = preset != Preset::FullPerformance;
    // Resolution scale is intentionally not assigned: this preset never changes it.""",
        "maximum-performance renderer settings",
    ),
    (
        """#[cfg(test)]
mod tests {
    use super::*;
""",
        """#[cfg(test)]
mod tests {
    #[test]
    fn maximum_performance_keeps_resolution_and_disables_costly_effects() {
        let mut settings = crate::settings::Settings::default();
        settings.horizon.resolution_scale = 137;
        settings.horizon.lod_distance = 128;
        apply_preset(Preset::FullPerformance, &mut settings);
        assert_eq!(settings.horizon.resolution_scale, 137);
        assert_eq!(settings.horizon.lod_distance, 0);
        assert_eq!(settings.render_distance, 2);
        assert_eq!(settings.simulation_distance, 5);
        assert_eq!(settings.particles, 2);
        assert_eq!(settings.clouds, "false");
        assert!(!settings.smooth_lighting);
        assert_eq!(settings.chunk_fade, 0.0);
        assert!(!settings.vignette);
        assert!(!settings.improved_transparency);
        assert_eq!(settings.menu_blur, 0);
        assert!(!settings.entity_shadows);
        assert!(settings.horizon.entity_culling);
        assert!(!settings.horizon.animated_textures);
        assert!(!settings.horizon.sky);
        assert!(!settings.horizon.fog);
        assert!(!settings.horizon.weather);
        assert!(!settings.horizon.dither_cutout_mips);
        assert!(!settings.horizon.fxaa);
        assert!(!settings.horizon.taa);
        assert!(!settings.horizon.hdr);
        assert_eq!(settings.horizon.chunk_updates, 4);
        assert_eq!(settings.horizon.upload_budget_kib, 2048);
    }

    #[test]
    fn maximum_performance_preserves_explicit_entity_culling_choice() {
        let mut settings = crate::settings::Settings::default();
        settings.horizon.entity_culling = false;
        apply_preset(Preset::FullPerformance, &mut settings);
        assert!(!settings.horizon.entity_culling);
    }

    #[test]
    fn standard_preset_preserves_user_effect_settings() {
        let mut settings = crate::settings::Settings::default();
        settings.horizon.entity_culling = true;
        settings.horizon.fxaa = true;
        settings.horizon.taa = true;
        settings.horizon.hdr = true;
        settings.horizon.dither_cutout_mips = true;
        settings.horizon.resolution_scale = 137;
        apply_preset(Preset::Performance, &mut settings);
        assert!(settings.horizon.entity_culling);
        assert!(settings.horizon.fxaa);
        assert!(settings.horizon.taa);
        assert!(settings.horizon.hdr);
        assert!(settings.horizon.dither_cutout_mips);
        assert_eq!(settings.horizon.resolution_scale, 137);
    }
    use super::*;
""",
        "maximum-performance regression test",
    ),
)

def replace_once(source: str, old: str, new: str, label: str) -> str:
    old_count, new_count = source.count(old), source.count(new)
    if old_count == 1 and new_count == 0:
        return source.replace(old, new, 1)
    if old_count == 0 and new_count == 1:
        return source
    raise SystemExit(f"{label}: expected one original or patched block (original={old_count}, patched={new_count})")

def patch(source: str) -> str:
    for old, new, label in REPLACEMENTS:
        source = replace_once(source, old, new, label)
    return source

def self_test() -> None:
    sample = """pub enum Preset {
    Performance,
    Balanced,
    Quality,
    Ultra,
    #[default]
    Custom,
}
impl Preset {
    pub const ALL: [Preset; 5] = [
        Preset::Performance,
        Preset::Balanced,
        Preset::Quality,
        Preset::Ultra,
        Preset::Custom,
    ];
    pub fn name(self) -> &'static str {
        match self {
            Preset::Performance => "performance",
            Preset::Balanced => "balanced",
        }
    }
    pub fn label(self) -> &'static str {
        match self {
            Preset::Performance => "Performance",
            Preset::Balanced => "Balanced",
        }
    }
}
        match preset {
            Preset::Performance => (8, 6, "false", 2, false, 0, 0, 0.5, false, 3),
    g.preset = preset;
    g.cave_culling = true;
    g.animated_textures = true;
    g.chunk_updates = 0;
    g.upload_budget_kib = 0;
    g.sky = true;
    g.fog = true;
    g.weather = true;
#[cfg(test)]
mod tests {
    use super::*;
"""
    patched = patch(sample)
    assert "Preset::FullPerformance" in patched
    assert "Preset::Performance,\n        Preset::Balanced" in patched
    assert "Preset::Quality,\n        Preset::FullPerformance,\n        Preset::Ultra" in patched
    assert "maximum_performance_keeps_resolution_and_disables_costly_effects" in patched
    assert "Maximum Performance" in patched
    assert "animated_textures = preset != Preset::FullPerformance" in patched
    assert "upload_budget_kib = if preset == Preset::FullPerformance { 2048 }" in patched
    assert "s.smooth_lighting = false" in patched
    assert "g.taa = false" in patched
    assert "standard_preset_preserves_user_effect_settings" in patched
    assert "maximum_performance_preserves_explicit_entity_culling_choice" in patched
    assert "g.entity_culling = preset == Preset::FullPerformance" not in patched
    assert "g.resolution_scale =" not in patched
    assert patch(patched) == patched
    print("Maximum Performance preset patch self-test passed; render resolution is untouched.")

def main() -> None:
    if len(sys.argv) == 2 and sys.argv[1] == "--self-test":
        self_test()
        return
    if len(sys.argv) != 2:
        raise SystemExit("usage: patch_android_full_performance.py HORIZON_STAGE | --self-test")
    path = Path(sys.argv[1]).resolve() / "crates/horizon-client-render/src/graphics.rs"
    if not path.is_file():
        raise SystemExit(f"Graphics settings source not found: {path}")
    original = path.read_text(encoding="utf-8")
    patched = patch(original)
    if patched != original:
        path.write_text(patched, encoding="utf-8")
    print("Maximum Performance preset added; resolution scale is preserved.")

if __name__ == "__main__":
    main()
