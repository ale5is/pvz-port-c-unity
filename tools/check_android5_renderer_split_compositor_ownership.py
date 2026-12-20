#!/usr/bin/env python3
"""Check Surface ownership and validation ordering in the splitscreen compositor."""

import sys
from pathlib import Path


def fail(message: str) -> None:
    raise SystemExit(message)


def main() -> None:
    if len(sys.argv) != 2:
        fail("usage: check_android5_renderer_split_compositor_ownership.py <horizon-source-root>")

    root = Path(sys.argv[1])
    compositor_path = root / "crates/horizon-client-render/src/gfx/compositor.rs"
    source = compositor_path.read_text(encoding="utf-8")

    factory_start = source.find("    pub fn compositor(&self, window: Arc<Window>) -> Result<Compositor> {")
    factory_end = source.find("\n    /// The last offscreen frame", factory_start)
    if factory_start < 0 or factory_end < 0:
        fail("Renderer::compositor is missing or its source boundary changed")
    factory = source[factory_start:factory_end]

    lock = factory.find("let mut spare = self")
    spare_field = factory.find(".spare_surface", lock)
    lock_call = factory.find(".lock()", spare_field)
    borrowed = factory.find("if let Some(surface) = spare.as_ref()")
    validate = factory.find("Compositor::prepare(")
    configure = factory.find("surface.configure(&self.device, &prepared.config)")
    take = factory.find(".take()")
    if min(lock, spare_field, lock_call, borrowed, validate, configure, take) < 0:
        fail("Renderer::compositor must lock, borrow, validate, configure and only then take the spare Surface")
    if not lock < spare_field < lock_call < borrowed < validate < configure < take:
        fail("Renderer::compositor extracts spare_surface before validating and configuring its Surface")
    if factory.count(".take()") != 1:
        fail("Renderer::compositor must have one explicit spare Surface ownership transfer")
    if "drop(spare);" not in factory or "self.instance.create_surface(window.clone())?" not in factory:
        fail("Renderer::compositor must release the empty spare lock before creating a new Surface")
    if "Compositor::new(surface, &self.adapter, &self.device, &self.queue, size)" not in factory:
        fail("Renderer::compositor must preserve the existing fallible WGPU constructor for new surfaces")
    if "if let Some(surface) = spare.as_ref()" not in factory or "surface.configure(&self.device, &prepared.config)" not in factory:
        fail("the spare Surface must be configured while borrowed and still owned by Renderer")

    prepared_start = source.find("    fn prepare(\n", source.find("impl Compositor {"))
    prepared_end = source.find("    fn from_configured(", prepared_start)
    if prepared_start < 0 or prepared_end < 0:
        fail("Compositor::prepare and Compositor::from_configured must separate validation from ownership transfer")
    prepare = source[prepared_start:prepared_end]
    capability = prepare.find("surface.get_capabilities(adapter)")
    copy_dst = prepare.find("wgpu::TextureUsages::COPY_DST")
    format = prepare.find("wgpu::TextureFormat::Bgra8Unorm")
    config = prepare.find("let config = wgpu::SurfaceConfiguration")
    result = prepare.find("Ok(PreparedCompositor {")
    if min(capability, copy_dst, format, config, result) < 0 or not capability < copy_dst < format < config < result:
        fail("Compositor::prepare must validate COPY_DST and Bgra8Unorm before producing the SurfaceConfiguration")
    if "surface.configure(" in prepare:
        fail("Compositor::prepare must validate/build configuration without configuring a borrowed Surface")
    for field in (
        "usage: wgpu::TextureUsages::RENDER_ATTACHMENT | wgpu::TextureUsages::COPY_DST",
        "format,",
        "width: size[0].clamp(1, max)",
        "height: size[1].clamp(1, max)",
        "present_mode: wgpu::PresentMode::Fifo",
        "desired_maximum_frame_latency: 2",
        "alpha_mode: wgpu::CompositeAlphaMode::Opaque",
        "view_formats: vec![]",
        "color_space: wgpu::SurfaceColorSpace::default()",
        "suspended: !super::drawable_size(size[0], size[1], max)",
    ):
        if field not in prepare:
            fail("Compositor::prepare changed existing WGPU configuration behavior: " + field)

    constructor_start = source.find("    pub fn new(\n", source.find("impl Compositor {"))
    constructor_end = source.find("    fn prepare(\n", constructor_start)
    if constructor_start < 0 or constructor_end < 0:
        fail("Compositor::new must retain its public constructor API")
    constructor = source[constructor_start:constructor_end]
    new_prepare = constructor.find("Self::prepare(&surface, adapter, device, size)?")
    new_configure = constructor.find("surface.configure(device, &prepared.config)")
    new_finish = constructor.find("Self::from_configured(surface, device, queue, prepared)")
    if min(new_prepare, new_configure, new_finish) < 0 or not new_prepare < new_configure < new_finish:
        fail("Compositor::new must validate before configuring and constructing the WGPU compositor")

    take_back_start = source.find("    pub fn take_back(&self, compositor: Compositor) -> Result<(), Compositor> {")
    take_back_end = source.find("\n    }", take_back_start)
    if take_back_start < 0 or take_back_end < 0:
        fail("Renderer::take_back must return Result<(), Compositor> so failed ownership transfer returns the Surface")
    take_back = source[take_back_start:take_back_end]
    lock = take_back.find("let mut spare = self")
    spare_field = take_back.find(".spare_surface", lock)
    lock_call = take_back.find(".lock()", spare_field)
    occupied = take_back.find("if spare.is_some()")
    reject = take_back.find("return Err(compositor);")
    store = take_back.find("*spare = Some(compositor.surface);")
    if min(lock, spare_field, lock_call, occupied, reject, store) < 0 or not lock < spare_field < lock_call < occupied < reject < store:
        fail("Renderer::take_back must return the incoming Compositor before any assignment when a spare Surface exists")
    if take_back.count("*spare = Some(") != 1:
        fail("Renderer::take_back must not overwrite or assign more than one spare Surface")

    gfx_path = root / "crates/horizon-client-render/src/gfx.rs"
    gfx = gfx_path.read_text(encoding="utf-8")
    renderer_impl = gfx.find("impl Renderer {", gfx.find("pub struct Renderer"))
    renderer_new_start = gfx.find("    pub async fn new(\n", renderer_impl)
    renderer_new_end = gfx.find("\n    /// Build GPU resources without borrowing the renderer still drawing the menu.", renderer_new_start)
    if min(renderer_impl, renderer_new_start, renderer_new_end) < 0:
        fail("Renderer::new source boundary changed")
    renderer_new = gfx[renderer_new_start:renderer_new_end]
    context_selection = (
        "previous.map(|renderer| {\n"
        "                if offscreen {\n"
        "                    renderer.background_context()\n"
        "                } else {\n"
        "                    renderer.replacement_context()\n"
        "                }\n"
        "            })"
    )
    if renderer_new.count(context_selection) != 1:
        fail("Renderer::new must select background_context for offscreen and replacement_context for onscreen")

    background_start = gfx.find("    pub fn background_context(&self) -> ReplacementContext {")
    replacement_start = gfx.find("    fn replacement_context(&self) -> ReplacementContext {", background_start)
    replacement_end = gfx.find("\n    /// Only the event thread transfers/configures", replacement_start)
    if min(background_start, replacement_start, replacement_end) < 0:
        fail("background_context/replacement_context ownership methods are missing or moved")
    background = gfx[background_start:replacement_start]
    replacement = gfx[replacement_start:replacement_end]
    if "surface: None," not in background or "spare_surface" in background or ".take()" in background:
        fail("background_context must clone GPU handles without consuming a spare or live Surface")
    spare_lock = replacement.find(".spare_surface")
    lock_call = replacement.find(".lock()", spare_lock)
    take = replacement.find(".take()", lock_call)
    if min(spare_lock, lock_call, take) < 0 or not spare_lock < lock_call < take:
        fail("replacement_context must transfer the spare Surface only for the onscreen replacement path")

    release_start = gfx.find("    pub fn release_surface(&mut self) {")
    release_end = gfx.find("\n    /// Android destroys the native window", release_start)
    if release_start < 0 or release_end < 0:
        fail("Renderer::release_surface source boundary changed")
    release = gfx[release_start:release_end]
    release_lock = release.find("let mut spare = self")
    release_field = release.find(".spare_surface", release_lock)
    release_lock_call = release.find(".lock()", release_field)
    empty_guard = release.find("if spare.is_none()")
    transfer = release.find("*spare = self.surface.take();")
    occupied_branch = release.find("} else {", empty_guard)
    dual_guard = release.find("debug_assert!(\n                self.surface.is_none(),", occupied_branch)
    if min(release_lock, release_field, release_lock_call, empty_guard, transfer, occupied_branch, dual_guard) < 0:
        fail("Renderer::release_surface must lock, transfer only into an empty spare and retain both occupied states")
    if not release_lock < release_field < release_lock_call < empty_guard < transfer < occupied_branch < dual_guard:
        fail("Renderer::release_surface can overwrite an existing spare Surface")
    if release.count("self.surface.take()") != 1 or "get_mut()" in release:
        fail("Renderer::release_surface must perform one guarded, mutex-protected Surface transfer")

    print(
        "Splitscreen compositor ownership audit passed: capability/config validation precedes spare transfer; "
        "take_back preserves an occupied spare; offscreen replacement keeps the Surface and onscreen replacement transfers it."
    )


if __name__ == "__main__":
    main()
