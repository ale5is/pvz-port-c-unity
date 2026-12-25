#!/usr/bin/env python3
"""Exercise Frame v1 Rust patcher output, idempotence and overwrite protection."""
from pathlib import Path
import os
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
PATCHER = ROOT / "patches/horizon-078/renderer-frame-v1-abi.py"
CHECKER = ROOT / "tools/check_android5_frame_v1_abi_patch.py"


def run(script: Path, root: Path, expected: int = 0) -> subprocess.CompletedProcess:
    result = subprocess.run([sys.executable, str(script), str(root)], text=True, capture_output=True)
    if (result.returncode == 0) != (expected == 0):
        raise AssertionError(
            f"{script.name} returned {result.returncode}, expected {expected}\n"
            f"stdout: {result.stdout}\nstderr: {result.stderr}"
        )
    return result


def main() -> None:
    skip_cargo = "--skip-cargo" in sys.argv[1:]
    with tempfile.TemporaryDirectory(prefix="pavo-frame-v1-") as temporary:
        root = Path(temporary)
        source = root / "crates/horizon-client-render/src"
        source.mkdir(parents=True)
        (source / "lib.rs").write_text(r'''#![forbid(unsafe_code)]
extern crate glam;

pub mod environment {
    #[derive(Default)]
    pub struct Sky {
        pub sky_color: [f32; 3], pub fog_color: [f32; 3], pub sky_light_factor: f32,
        pub sky_light_color: [f32; 3], pub block_light_tint: [f32; 3],
        pub ambient_light_color: [f32; 3], pub sun_angle: f32, pub moon_angle: f32,
        pub star_angle: f32, pub star_brightness: f32, pub sunrise_color: [f32; 4],
        pub cloud_color: [f32; 4], pub sky_light_level: f32, pub fog_start: f32,
        pub fog_end: f32, pub cloud_fog_end: f32,
    }
}
pub mod fog {
    #[derive(Default)]
    pub struct FogData {
        pub color: [f32; 4], pub environmental_start: f32, pub environmental_end: f32,
        pub render_distance_start: f32, pub render_distance_end: f32,
        pub sky_end: f32, pub cloud_end: f32,
    }
}
pub mod font {
    #[derive(Default)]
    pub struct Patch { pub x: u32, pub y: u32, pub width: u32, pub height: u32, pub rgba: Vec<u8> }
}
pub mod hud {
    use crate::font;
    #[derive(Clone, Copy)]
    pub enum Blend { Alpha, Invert, Additive, Depth([u32; 4]), Vignette, EndPortal }
    #[derive(Default)]
    pub struct HudVertex {
        pub pos: [f32; 2], pub uv: [f32; 2], pub color: u32, pub depth: f32,
        pub glint_uv: [f32; 2], pub text: u32,
    }
    #[derive(Default)]
    pub struct EndPortalFill { pub sprites: [[f32; 4]; 2], pub game_time: f32 }
    #[derive(Default)]
    pub struct HudBatch {
        pub vertices: Vec<HudVertex>, pub scale: f32, pub width: f32, pub height: f32,
        pub patches: Vec<font::Patch>, pub blends: Vec<(std::ops::Range<u32>, Blend)>,
        pub end_portal: EndPortalFill, pub glint_alpha: f32, pub game_time: f32,
        pub blur_at: u32, pub inline_profiles: Vec<serde_json::Value>,
    }
}
pub mod mesher {
    #[repr(C)]
    #[derive(Clone, Copy, Default, bytemuck::Pod, bytemuck::Zeroable)]
    pub struct Vertex {
        pub pos: [f32; 3], pub uv: [f32; 2], pub layer: u32, pub color: u32,
        pub light: u32, pub normal: [i8; 4], pub glint_uv: [f32; 2],
    }
}
pub mod weather {
    #[derive(Default)]
    pub struct Vertex {
        pub pos: [f32; 3], pub uv: [f32; 2], pub rect: [f32; 4],
        pub animation: [f32; 4], pub bases: [u32; 4],
        pub color: u32, pub light: u32, pub snow: u32,
    }
    #[derive(Default)]
    pub struct Time { pub values: [f32; 4] }
}
pub mod dynamic_light {
    pub const MAX: usize = 16;
    pub type Colored = [[f32; 4]; 2];
}
pub mod clouds {
    use crate::glam::DVec3;
    pub struct Input<'a> {
        pub texture: &'a (u32, u32, Vec<bool>), pub uv: [f32; 2], pub camera: DVec3,
        pub time: i64, pub partial_tick: f64, pub range: i32, pub fast: bool,
        pub color: [f32; 4],
    }
}
pub mod screen_effects {
    #[derive(Clone, Copy)]
    pub enum Blend { Alpha, Vignette }
    #[derive(Default)]
    pub struct ScreenVertex {
        pub pos: [f32; 2], pub uv: [f32; 2], pub rect: [f32; 4], pub color: [f32; 4],
    }
    pub struct ScreenQuad { pub vertices: [ScreenVertex; 4], pub blend: Blend, pub sampling: u32 }
}
pub mod post_chain {
        use std::path::Path;
        #[derive(Default)]
    pub struct Globals {
        pub camera_block_pos: [i32; 3], pub glint_alpha: f32, pub camera_offset: [f32; 3],
        pub game_time: f32, pub use_rgss: bool,
    }
        pub struct Request<'a> {
            pub effects: &'a [String], pub root: &'a Path,
            pub menu_blur_radius: f32, pub globals: Globals,
    }
}
pub mod border_render {
    pub struct BorderTransforms {
        pub color: [f32; 4], pub model_offset: [f32; 3], pub texture_offset: f32,
    }
}
pub mod gfx {
    use crate::{clouds, environment, fog, glam, hud, mesher, post_chain, screen_effects, weather};
        pub mod lightning {
        pub struct Bolt { pub at: [f64; 3], pub seed: i64 }
        #[derive(Default)]
        pub struct Input<'a> { pub bolts: &'a [Bolt], pub uv: [f32; 2] }
    }
    pub struct EntitySpan {
        pub start: u32, pub stage: u32, pub id: i32, pub translucent: bool,
        pub hidden: bool, pub player: bool, pub emissive: bool,
    }
    pub mod pack_draw { pub use super::EntitySpan; }
    pub mod pack_uniforms {
        #[derive(Default)]
        pub struct PackInputs {
            pub day_time: i64, pub rain: f32, pub thunder: f32, pub eye_in: i32,
            pub blindness: f32, pub eye_light: [i32; 2], pub hide_gui: bool,
            pub brightness: f32, pub biome: i32, pub biome_category: i32,
            pub biome_precipitation: i32, pub temperature: f32, pub rainfall: f32,
            pub biome_known: bool, pub held_items: [i32; 2], pub held_light: [i32; 2],
            pub mod_params: [[f32; 4]; 8],
        }
    }
    use self::pack_uniforms::PackInputs;
    pub struct BorderDraw {
        pub vertices: [[f32; 5]; 16], pub rebuilt: bool,
        pub transforms: crate::border_render::BorderTransforms, pub sides: Vec<usize>,
    }
    pub struct Frame<'a> {
        pub camera: glam::DVec3, pub yaw: f32, pub pitch: f32, pub fov_degrees: f32,
        pub eye: glam::DVec3, pub eye_rotation: [f32; 2], pub first_person: bool,
        pub bob: glam::Mat4, pub spin: glam::Mat4, pub sky: environment::Sky,
        pub shadow_scene_revision: (u64, u64), pub shadow_cache: bool,
        pub distance: f32, pub detail_distance: f32, pub distant_terrain: bool,
        pub depth_far: f32, pub underwater: bool, pub water_plane: Option<f32>,
        pub cave_culling: bool, pub title: bool, pub sky_blocked: bool, pub skybox: bool,
        pub end_sky: bool, pub end_sky_sprite: Option<[f32; 4]>,
        pub environment_fog: Option<(f32, f32)>, pub water_fog: [f32; 3],
        pub fog: Option<fog::FogData>, pub dark_disc: bool, pub outline: Vec<[f64; 6]>,
        pub outline_after_terrain: bool, pub outline_high_contrast: bool,
        pub debug_lines: &'a [[f32; 8]], pub debug_lines_on_top: &'a [[f32; 8]],
        pub debug_crosshair: &'a [[f32; 8]], pub hud: &'a hud::HudBatch,
        pub glint_alpha: f32, pub glint_ticks: f32, pub nether_lighting: bool,
        pub entities: &'a [mesher::Vertex], pub glowing: &'a [mesher::Vertex],
        pub entity_spans: &'a [EntitySpan], pub weather: &'a [weather::Vertex],
        pub weather_time: weather::Time, pub dynamic_lights: &'a [[f32; 4]],
        pub colored_lights: &'a [[[f32; 4]; 2]], pub emissive_layers: &'a [[u32; 4]],
        pub clouds: Option<clouds::Input<'a>>, pub lightning: lightning::Input<'a>,
        pub additive: &'a [mesher::Vertex], pub see_through: &'a [mesher::Vertex],
        pub shadow_only: &'a [mesher::Vertex], pub celestial: &'a [mesher::Vertex],
        pub stars: Option<(glam::Mat4, f32)>, pub hand: &'a [mesher::Vertex],
        pub hand_fov_degrees: f32, pub screen: &'a [screen_effects::ScreenQuad],
        pub pack: PackInputs, pub border: Option<BorderDraw>, pub game_time: f32,
        pub shader_game_time: f32, pub end_portal_sprites: [[f32; 4]; 2],
        pub crumbling_sprite: [f32; 4], pub ticks: u64, pub darkness: (f32, f32),
        pub night_vision: f32, pub block_flicker: f32, pub boss_darken: f32,
        pub menu_blur: Option<f32>, pub menu_blur_cache: bool, pub chunk_fade: f32,
        pub post_effects: post_chain::Request<'a>,
    }
}
''' + "\npub mod frame;\n", encoding="utf-8")
        (source / "frame.rs").write_text(
            "pub use crate::gfx::Frame;\n",
            encoding="utf-8",
        )
        # The generated ABI module's upstream-parity snapshots intentionally use
        # the same small dependencies as horizon-client-render. Compile this
        # fixture as a real Cargo crate rather than invoking rustc directly,
        # which cannot resolve the crate dependencies used by the tests.
        (root / "Cargo.toml").write_text(
            "[package]\nname = \"frame-v1-abi-fixture\"\nversion = \"0.0.0\"\nedition = \"2021\"\n\n"
            "[lib]\npath = \"crates/horizon-client-render/src/lib.rs\"\n\n"
            "[dependencies]\nbytemuck = { version = \"1.24\", features = [\"derive\"] }\nglam = \"0.30\"\nserde_json = \"1\"\n\n"
            "[dev-dependencies]\nsha2 = \"0.10.9\"\n",
            encoding="utf-8",
        )

        run(PATCHER, root)
        run(CHECKER, root)
        lib_before = (source / "lib.rs").read_bytes()
        module = source / "gles2_frame_v1.rs"
        generated = module.read_text(encoding="utf-8")
        for marker in (
            "let emissive_layers = [[3u32, 9u32, 0u32, 0u32]];",
            "emissive_layers: &emissive_layers",
            "pub struct PavoGles2FrameV1Derived",
            "pub const FRAME_V1_DERIVED_ABI_VERSION: u32 = 1;",
            "pub const FRAME_V1_DERIVED_HAS_TITLE_MVP: u32 = 1 << 0;",
            "std::mem::offset_of!(PavoGles2FrameV1Derived, frame_id)",
            "pub fn borrowed_slice_v1<T>",
            "pub fn borrowed_bytes_v1(bytes: &[u8], element_stride: u32)",
        ):
            if marker not in generated:
                raise AssertionError("generated Rust/C++ Frame v1 fixture is missing field 46: " + marker)
        cpp_fixture = (ROOT / "tools/gles2-hud-prototype/app/src/test/cpp/horizon_gles2_frame_v1_rust_fixture_test.cpp").read_text(encoding="utf-8")
        for marker in (
            "const auto& emissive_layers = records[45];",
            "expected_emissive_layer{{3u, 9u, 0u, 0u}}",
            "Frame v1 field 46 encoder bytes differ from base/overlay/reserved words",
        ):
            if marker not in cpp_fixture:
                raise AssertionError("C++ Rust-fixture reader is missing field 46: " + marker)
        if not skip_cargo:
            fixture_env = os.environ.copy()
            fixture_env.pop("PAVO_FRAME_V1_FIXTURE", None)
            compiled = subprocess.run(
                ["cargo", "test", "--manifest-path", str(root / "Cargo.toml"), "--no-run"],
                cwd=root, text=True, capture_output=True, env=fixture_env,
            )
            if compiled.returncode != 0:
                raise AssertionError(
                    "generated Rust Frame v1 module did not compile\\n"
                    f"stdout: {compiled.stdout}\\nstderr: {compiled.stderr}"
                )
            executed = subprocess.run(
                ["cargo", "test", "--manifest-path", str(root / "Cargo.toml")],
                cwd=root, text=True, capture_output=True, env=fixture_env,
            )
            if executed.returncode != 0:
                raise AssertionError(
                    "generated Rust Frame v1 unit tests failed\\n"
                    f"stdout: {executed.stdout}\\nstderr: {executed.stderr}"
                )
        module_before = module.read_bytes()

        # A second clean application must not duplicate declarations or rewrite output.
        run(PATCHER, root)
        run(CHECKER, root)
        if (source / "lib.rs").read_bytes() != lib_before:
            raise AssertionError("patcher is not idempotent for lib.rs")
        if module.read_bytes() != module_before:
            raise AssertionError("patcher is not idempotent for generated Rust module")

        # Refuse to overwrite an unrelated source file at the destination.
        module.write_text("// user-owned conflicting file\n", encoding="utf-8")
        run(PATCHER, root, expected=1)
    if skip_cargo:
        print("SKIP: Cargo compile and Rust unit execution were explicitly disabled.")
    else:
        print("PASS: generated Rust Frame v1 module compiles and its arena/layout tests pass.")
    print("PASS: Rust Frame v1 patcher installs atomically, is idempotent and refuses ambiguous ownership.")


if __name__ == "__main__":
    main()
