#!/usr/bin/env python3
"""Test the target-specific Game renderer owner and guarded Loading handoff."""

from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]
PATCHER = ROOT / "patches/horizon-078/renderer-game-android-owner.py"


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def run(source: Path) -> None:
    result = subprocess.run(
        [sys.executable, str(PATCHER), str(source)],
        text=True,
        capture_output=True,
    )
    if result.returncode:
        raise AssertionError(f"Game owner patcher failed\n{result.stdout}\n{result.stderr}")


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="android5-game-owner-") as temporary:
        source = Path(temporary)
        game_file = source / "crates/horizon-client/src/game.rs"
        game_file.parent.mkdir(parents=True)
        split_file = game_file.parent / "game/split_android.rs"
        split_file.parent.mkdir(parents=True)
        split_file.write_text("pub(super) struct Split;\n", encoding="utf-8")
        (game_file.parent / "game/split.rs").write_text("pub(super) struct Split;\n", encoding="utf-8")
        native_backend_file = game_file.parent / "android/gles2_game_backend.rs"
        native_backend_file.parent.mkdir(parents=True)
        native_backend_file.write_text(
            "pub(crate) struct Gles2GameBackend;\n"
            "impl Gles2GameBackend { pub(crate) fn new(_runtime: super::gles2_egl::Runtime, _window: Arc<Window>) -> Self { Self } }\n"
            "impl GameRendererBackend for Gles2GameBackend {\n"
            "fn recreate(&self, _window: Arc<Window>, _offscreen: bool, _pack: &PackResources, _gui: &UiResources, _api: GraphicsApi) -> Result<Box<dyn GameRendererBackend>> { Ok(Box::new(Self)) }\n"
            "fn set_world_assets(&mut self, _pack: &PackResources, _prepared: Option<PreparedTextures>) -> Result<()> { Ok(()) }\n"
            "fn configure_hud(&mut self, _atlas: &HudAtlas) {}\n"
            "}\n",
            encoding="utf-8",
        )
        game_file.write_text(
            '''use std::sync::Arc;
struct Renderer;
struct Window;
struct PackResources;
struct HudAtlas;
struct UiResources { atlas: HudAtlas }
struct Runtime;
mod gles2_egl { pub struct Runtime; }
struct PreparedTextures;
struct Loaded { pack: PackResources, renderer_cpu: Option<PreparedTextures> }
struct Options { offscreen: bool }
struct Settings;
struct GraphicsApi;
type Result<T> = std::result::Result<T, String>;
#[cfg(not(target_os = "android"))]
mod split;
#[cfg(target_os = "android")]
#[path = "game/split_android.rs"]
mod split;
struct Game<'a> {
    renderer: Option<Renderer>,
    pack: PackResources,
    gui: UiResources,
    options: Options,
    settings: Settings,
    marker: &'a (),
}
trait NativeGameRenderBackend {}
trait GameRendererBackend: NativeGameRenderBackend {
    fn recreate(&self, window: Arc<Window>, offscreen: bool, pack: &PackResources, gui: &UiResources, api: GraphicsApi) -> Result<Box<dyn GameRendererBackend>>;
    fn set_world_assets(&mut self, pack: &PackResources, prepared: Option<PreparedTextures>) -> Result<()>;
    fn configure_hud(&mut self, atlas: &HudAtlas);
}
impl GameRendererBackend for Renderer {
    fn recreate(&self, _window: Arc<Window>, _offscreen: bool, _pack: &PackResources, _gui: &UiResources, _api: GraphicsApi) -> Result<Box<dyn GameRendererBackend>> { Ok(Box::new(Renderer)) }
    fn set_world_assets(&mut self, _pack: &PackResources, _prepared: Option<PreparedTextures>) -> Result<()> { Ok(()) }
    fn configure_hud(&mut self, _atlas: &HudAtlas) {}
}
include!("android/gles2_game_backend.rs");
fn build_renderer(_window: Arc<Window>, _offscreen: bool, _pack: &PackResources, _gui: &UiResources, _previous: Option<&Renderer>, _prepared: Option<PreparedTextures>, _api: GraphicsApi) -> Result<Renderer> { Ok(Renderer) }
fn rendering_api(_settings: &Settings) -> GraphicsApi { GraphicsApi }
impl Game<'_> {
    /// The renderer for the window, with the current block sprites, GUI
    /// atlas and world border texture.
    fn new_renderer(&self, window: Arc<Window>) -> Result<Renderer> {
        self.renderer_for(window, &self.pack, &self.gui)
    }
    fn renderer_for(&self, window: Arc<Window>, pack: &PackResources, gui: &UiResources) -> Result<Renderer> {
        build_renderer(window, self.options.offscreen, pack, gui, self.renderer.as_ref(), None, rendering_api(&self.settings))
    }
    fn apply_settings(&mut self) {}
}
struct Loading {
    renderer: Option<Renderer>,
    gles2: Option<super::gles2_egl::Runtime>,
    options: Option<Options>,
    gui: Option<UiResources>,
    window: Option<Arc<Window>>,
}
impl Loading {
    fn finish(&mut self, loaded: Loaded) -> Result<()> {
        #[cfg(target_os = "android")]
        if self.gles2.is_some() {
            return Err("Android GLES2 startup is blocked".into());
        }
        let options = self.options.take().ok_or("loading already finished")?;
        let gui = self.gui.take().ok_or("missing GUI")?;
        let window = self.window.clone().ok_or("window closed")?;
        let renderer_at = std::time::Instant::now();
        macro_rules! build_wgpu_renderer { () => {{ build_renderer(window.clone(), options.offscreen, &loaded.pack, &gui, self.renderer.as_ref(), loaded.renderer_cpu, rendering_api(&Settings))? }}; }
        let renderer = build_wgpu_renderer!();
        let renderer_ms = renderer_at.elapsed().as_millis();
        let mut game = Game { renderer: None, pack: loaded.pack, gui, options, settings: Settings, marker: &() };
        game.renderer = Some(renderer);
        let _ = renderer_ms;
        Ok(())
    }
}
''',
            encoding="utf-8",
        )

        rustfmt = shutil.which("rustfmt")
        if rustfmt:
            subprocess.run([rustfmt, "--edition", "2024", "--config", "skip_children=true", str(game_file)], check=True)
            subprocess.run([rustfmt, "--edition", "2024", "--config", "skip_children=true", str(native_backend_file)], check=True)

        run(source)
        output = game_file.read_text(encoding="utf-8")
        game_struct = output[output.index("struct Game<'a> {"):output.index("\n}", output.index("struct Game<'a> {"))]
        loading_struct = output[output.index("struct Loading {"):output.index("\n}", output.index("struct Loading {"))]
        require(
            '#[cfg(not(target_os = "android"))]\ntype GameRenderer = Renderer;\n#[cfg(target_os = "android")]\ntype GameRenderer = Box<dyn GameRendererBackend>;' in output,
            "GameRenderer alias must preserve concrete desktop WGPU and box the Android backend",
        )
        require("renderer: Option<GameRenderer>" in game_struct and "renderer: Option<Renderer>" not in game_struct,
                "Game must store the target-specific renderer owner")
        require("renderer: Option<Renderer>" in loading_struct and "gles2: Option<super::gles2_egl::Runtime>" in loading_struct,
                "Loading must retain its separate WGPU fallback and EGL Runtime")
        require(
            "fn new_renderer(&self, window: Arc<Window>) -> Result<GameRenderer>" in output
            and "fn renderer_for(" in output
            and "GameRendererBackend::recreate(" in output
            and "build_renderer(" in output,
            "renderer recreation must use WGPU context reuse on desktop and backend recreation on Android",
        )
        require(
            "if self.gles2.is_some()" in output
            and output.index("if self.gles2.is_some()") < output.index("self.options.take()"),
            "Loading must remain fail-closed before consuming state or the EGL Runtime",
        )
        require(
            '#[cfg(not(target_os = "android"))]\n        let renderer: GameRenderer = build_wgpu_renderer!();' in output
            and "Gles2GameBackend::new(runtime, window.clone())" in output
            and "GameRendererBackend::set_world_assets(&mut backend, &loaded.pack, loaded.renderer_cpu)" in output
            and "GameRendererBackend::configure_hud(&mut backend, &gui.atlas)" in output
            and "game.renderer = Some(renderer);" in output,
            "Loading must prepare a target-correct Game owner without removing its Android guard",
        )

        first = output
        run(source)
        require(game_file.read_text(encoding="utf-8") == first, "Game owner patcher must be idempotent")
        if rustfmt:
            for path in (game_file, native_backend_file):
                result = subprocess.run(
                    [rustfmt, "--edition", "2024", "--config", "skip_children=true", "--check", str(path)],
                    text=True,
                    capture_output=True,
                )
                if result.returncode:
                    raise AssertionError(f"rustfmt rejected {path.name}: {result.stdout}\n{result.stderr}")

    print("PASS: desktop WGPU/Android GLES2 Game owner split, backend recreation and fail-closed Loading handoff")


if __name__ == "__main__":
    main()
