#!/usr/bin/env python3
"""Give Android Game the GLES2 backend owner while keeping desktop WGPU concrete."""

from pathlib import Path
import argparse
import re


OWNER_ALIAS = '''#[cfg(not(target_os = "android"))]
type GameRenderer = Renderer;
#[cfg(target_os = "android")]
type GameRenderer = Box<dyn GameRendererBackend>;

'''
ANDROID_RENDERER_BLOCK = '''#[cfg(not(target_os = "android"))]
        let renderer: GameRenderer = build_wgpu_renderer!();
        #[cfg(target_os = "android")]
        let renderer: GameRenderer = {
            let runtime = self
                .gles2
                .take()
                .ok_or("Android EGL Runtime was not transferred to Loading")?;
            let mut backend = Gles2GameBackend::new(runtime, window.clone());
            GameRendererBackend::set_world_assets(&mut backend, &loaded.pack, loaded.renderer_cpu)?;
            GameRendererBackend::configure_hud(&mut backend, &gui.atlas);
            Box::new(backend)
        };'''


def replace_once(source: str, old: str, new: str, label: str) -> str:
    if new in source:
        return source
    count = source.count(old)
    if count != 1:
        raise SystemExit(f"FAIL: expected exactly one {label} anchor, found {count}")
    return source.replace(old, new, 1)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("source_root", type=Path)
    args = parser.parse_args()

    root = args.source_root.resolve()
    game_path = root / "crates/horizon-client/src/game.rs"
    native_backend_path = root / "crates/horizon-client/src/android/gles2_game_backend.rs"
    split_path = root / "crates/horizon-client/src/game/split_android.rs"
    renderer_template = Path(__file__).resolve().parent / "game/renderer_for_android_owner.rs"
    if not game_path.is_file() or not native_backend_path.is_file() or not split_path.is_file() or not renderer_template.is_file():
        raise SystemExit("FAIL: Android Game owner migration requires Game, native backend, split adapter and renderer template")

    source = game_path.read_text(encoding="utf-8")
    original = source
    native_backend = native_backend_path.read_text(encoding="utf-8")
    if "trait GameRendererBackend:" not in source or "fn recreate(" not in source:
        raise SystemExit("FAIL: object-safe GameRendererBackend recreation contract is missing")
    if "impl GameRendererBackend for Renderer" not in source or 'include!("android/gles2_game_backend.rs")' not in source:
        raise SystemExit("FAIL: WGPU and native GLES2 backend adapters must exist before changing Game ownership")
    if ("pub(crate) fn new(" not in native_backend or
            "impl GameRendererBackend for Gles2GameBackend" not in native_backend or
            "fn recreate(" not in native_backend or
            "fn set_world_assets(" not in native_backend):
        raise SystemExit("FAIL: native GLES2 Game backend lacks construction, recreation or asset installation")
    if '#[cfg(target_os = "android")]\n#[path = "game/split_android.rs"]\nmod split;' not in source:
        raise SystemExit("FAIL: Android single-window split adapter must be selected before changing Game ownership")

    if OWNER_ALIAS not in source:
        source = replace_once(source, "struct Game<'a> {", OWNER_ALIAS + "struct Game<'a> {", "GameRenderer type alias")
    elif source.count(OWNER_ALIAS) != 1:
        raise SystemExit("FAIL: GameRenderer target alias is duplicated")

    game_start = source.find("struct Game<'a> {")
    game_end = source.find("\n}", game_start)
    loading_start = source.find("struct Loading {", game_start)
    loading_end = source.find("\n}", loading_start)
    if min(game_start, game_end, loading_start, loading_end) < 0:
        raise SystemExit("FAIL: could not isolate Game and Loading renderer fields")
    game_fields = source[game_start:game_end]
    if len(re.findall(r"^\s+renderer: Option<Renderer>,\s*$", game_fields, re.MULTILINE)) == 1:
        game_fields = re.sub(r"^(\s+)renderer: Option<Renderer>,\s*$", r"\1renderer: Option<GameRenderer>,", game_fields, count=1, flags=re.MULTILINE)
        source = source[:game_start] + game_fields + source[game_end:]
    elif len(re.findall(r"^\s+renderer: Option<GameRenderer>,\s*$", game_fields, re.MULTILINE)) != 1:
        raise SystemExit("FAIL: Game must have exactly one target-specific renderer owner")
    loading_start = source.find("struct Loading {", source.find("struct Game<'a> {"))
    loading_end = source.find("\n}", loading_start)
    loading_fields = source[loading_start:loading_end]
    if (len(re.findall(r"^\s+renderer: Option<Renderer>,\s*$", loading_fields, re.MULTILINE)) != 1 or
            "gles2: Option<super::gles2_egl::Runtime>," not in loading_fields):
        raise SystemExit("FAIL: Loading must retain its separate WGPU fallback and EGL Runtime owners")

    renderer_start = source.find("    /// The renderer for the window, with the current block sprites, GUI")
    renderer_end = source.find("    fn apply_settings(&mut self) {", renderer_start)
    if renderer_start < 0 or renderer_end < 0:
        raise SystemExit("FAIL: could not isolate Game renderer recreation methods")
    renderer_scope = source[renderer_start:renderer_end]
    renderer_template = renderer_template.read_text(encoding="utf-8")
    if "Result<GameRenderer>" not in renderer_scope:
        renderer_template = "".join("    " + line if line.strip() else line for line in renderer_template.splitlines(keepends=True))
        source = source[:renderer_start] + renderer_template + "\n" + source[renderer_end:]
    else:
        for marker in ("Result<GameRenderer>", "GameRendererBackend::recreate(", "build_renderer("):
            if marker not in renderer_scope:
                raise SystemExit("FAIL: target-specific renderer recreation is incomplete: " + marker)

    finish_start = source.find("    fn finish(&mut self, loaded: Loaded)")
    if finish_start < 0:
        raise SystemExit("FAIL: could not locate Loading::finish")
    finish_end = source.find("\n    }\n}", finish_start)
    if finish_end < 0:
        raise SystemExit("FAIL: could not isolate Loading::finish")
    finish = source[finish_start:finish_end]
    guard_at = finish.find("if self.gles2.is_some()")
    consume_at = finish.find("self.options.take()")
    if guard_at < 0 or consume_at < 0 or guard_at > consume_at:
        raise SystemExit("FAIL: Loading GLES2 guard must remain before consuming options or EGL Runtime")
    if finish.count("let renderer = build_wgpu_renderer!();") == 1:
        finish = finish.replace("let renderer = build_wgpu_renderer!();", ANDROID_RENDERER_BLOCK, 1)
        source = source[:finish_start] + finish + source[finish_end:]
    elif finish.count(ANDROID_RENDERER_BLOCK) != 1:
        raise SystemExit("FAIL: Loading::finish must construct exactly one target-specific GameRenderer")
    if finish.count("game.renderer = Some(renderer);") != 1:
        raise SystemExit("FAIL: Loading::finish must transfer the target-specific GameRenderer exactly once")
    if finish.find("if self.gles2.is_some()") > finish.find("self.options.take()"):
        raise SystemExit("FAIL: Loading fail-closed guard moved after state consumption")

    if source != original:
        game_path.write_text(source, encoding="utf-8")

    # Re-read the committed output and enforce the dual-backend ownership contract.
    source = game_path.read_text(encoding="utf-8")
    game_start = source.find("struct Game<'a> {")
    game_end = source.find("\n}", game_start)
    game_fields = source[game_start:game_end]
    if (len(re.findall(r"^\s+renderer: Option<GameRenderer>,\s*$", game_fields, re.MULTILINE)) != 1 or
            re.search(r"^\s+renderer: Option<Renderer>,\s*$", game_fields, re.MULTILINE)):
        raise SystemExit("FAIL: Game does not use the target-specific GameRenderer owner")
    if OWNER_ALIAS not in source or source.count(OWNER_ALIAS) != 1:
        raise SystemExit("FAIL: desktop WGPU / Android GLES2 GameRenderer aliases are missing or duplicated")
    if "GameRendererBackend::recreate(" not in source or "Gles2GameBackend::new(runtime, window.clone())" not in source:
        raise SystemExit("FAIL: Android Game owner is not recreated/transferred through the native backend")
    if "if self.gles2.is_some()" not in source or source.find("if self.gles2.is_some()") > source.find("self.options.take()"):
        raise SystemExit("FAIL: Loading-to-Game guard must remain fail-closed before state consumption")

    print("PASS: desktop Game keeps WGPU Renderer; Android Game owns GLES2 through GameRendererBackend; Loading guard remains active")


if __name__ == "__main__":
    main()
