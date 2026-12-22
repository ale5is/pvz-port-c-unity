"""Readiness checks for Frame inputs that must work before Loading can hand off to Game."""


def required_frame_gate_blockers(native_frame_runtime: str) -> list[str]:
    """Return blockers for the required title panorama pass.

    Shader-pack-only features may remain explicitly disabled on Android 5, but
    Frame.title is emitted during normal startup/menu navigation and therefore
    cannot remain in the fail-closed list when the GLES2 runtime is handed to Game.
    """
    title_rejected = 'Some("title panorama frames")' in native_frame_runtime
    title_pass_wired = "if frame.title" in native_frame_runtime and "self.renderer.draw_title_panorama(" in native_frame_runtime
    if title_rejected or not title_pass_wired:
        return [
            "GLES2 must render Frame.title through a native title-panorama pass before Loading can transfer the EGL Runtime to Game"
        ]
    return []