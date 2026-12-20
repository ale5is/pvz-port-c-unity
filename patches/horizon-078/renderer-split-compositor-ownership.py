#!/usr/bin/env python3
"""Make splitscreen compositor Surface transfers fail-safe in Horizon 0.7.8."""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path


def replace_once(source: str, old: str, new: str, label: str) -> str:
    old_count = source.count(old)
    new_count = source.count(new)
    if new_count:
        remainder = source.replace(new, "", 1)
        if new_count != 1 or old in remainder:
            raise SystemExit(f"{label} is partially migrated or ambiguous")
        return source
    if old_count != 1:
        raise SystemExit(f"{label} precondition failed: expected one original block, found {old_count}")
    return source.replace(old, new, 1)


def write_if_changed(path: Path, source: str) -> None:
    if path.read_text(encoding="utf-8") == source:
        return
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", newline="", dir=path.parent,
        prefix=path.name + ".", suffix=".tmp", delete=False,
    ) as temporary:
        temporary.write(source)
        temporary_path = Path(temporary.name)
    os.replace(temporary_path, path)


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit("usage: renderer-split-compositor-ownership.py <horizon-source-root>")

    root = Path(sys.argv[1])
    compositor_path = root / "crates/horizon-client-render/src/gfx/compositor.rs"
    gfx_path = root / "crates/horizon-client-render/src/gfx.rs"
    if not compositor_path.is_file():
        raise SystemExit("Missing Horizon crates/horizon-client-render/src/gfx/compositor.rs source")
    if not gfx_path.is_file():
        raise SystemExit("Missing Horizon crates/horizon-client-render/src/gfx.rs source")

    compositor = compositor_path.read_text(encoding="utf-8")
    gfx = gfx_path.read_text(encoding="utf-8")

    old_previous_context = "            previous.map(Self::replacement_context),\n"
    new_previous_context = (
        "            previous.map(|renderer| {\n"
        "                if offscreen {\n"
        "                    renderer.background_context()\n"
        "                } else {\n"
        "                    renderer.replacement_context()\n"
        "                }\n"
        "            }),\n"
    )
    gfx = replace_once(
        gfx, old_previous_context, new_previous_context,
        "Renderer::new offscreen/onscreen replacement Surface ownership",
    )

    old_release_surface = """    pub fn release_surface(&mut self) {
        *self
            .spare_surface
            .get_mut()
            .unwrap_or_else(std::sync::PoisonError::into_inner) = self.surface.take();
    }
"""
    new_release_surface = """    pub fn release_surface(&mut self) {
        let mut spare = self
            .spare_surface
            .lock()
            .unwrap_or_else(std::sync::PoisonError::into_inner);
        if spare.is_none() {
            *spare = self.surface.take();
        } else {
            // A repeated release is a no-op. If both slots are occupied, retain both
            // Surfaces rather than destroying the spare or the renderer's live Surface.
            debug_assert!(
                self.surface.is_none(),
                "spare and live Surface are both occupied"
            );
        }
    }
"""
    gfx = replace_once(
        gfx, old_release_surface, new_release_surface,
        "Renderer::release_surface idempotent Surface transfer",
    )

    old_compositor_struct = """pub struct Compositor {
    surface: wgpu::Surface<'static>,
    device: wgpu::Device,
    queue: wgpu::Queue,
    config: wgpu::SurfaceConfiguration,
    present_modes: Vec<wgpu::PresentMode>,
    suspended: bool,
}
"""
    new_compositor_struct = old_compositor_struct + """
struct PreparedCompositor {
    config: wgpu::SurfaceConfiguration,
    present_modes: Vec<wgpu::PresentMode>,
    suspended: bool,
}
"""
    compositor = replace_once(
        compositor, old_compositor_struct, new_compositor_struct,
        "PreparedCompositor ownership state",
    )

    old_factory = """    pub fn compositor(&self, window: Arc<Window>) -> Result<Compositor> {
        // The surface this renderer set aside for its successor (`release_surface`), else a new
        // one: a window can't keep two.
        let spare = self
            .spare_surface
            .lock()
            .unwrap_or_else(std::sync::PoisonError::into_inner)
            .take();
        let surface = match spare {
            Some(surface) => surface,
            None => self.instance.create_surface(window.clone())?,
        };
        Compositor::new(
            surface,
            &self.adapter,
            &self.device,
            &self.queue,
            window.inner_size().into(),
        )
    }
"""
    new_factory = """    pub fn compositor(&self, window: Arc<Window>) -> Result<Compositor> {
        // Validate and configure a borrowed spare before transferring ownership out of the
        // renderer. If validation fails, the Surface remains in spare_surface for the next try.
        let size = window.inner_size().into();
        let mut spare = self
            .spare_surface
            .lock()
            .unwrap_or_else(std::sync::PoisonError::into_inner);
        if let Some(surface) = spare.as_ref() {
            let prepared = Compositor::prepare(surface, &self.adapter, &self.device, size)?;
            surface.configure(&self.device, &prepared.config);
            let surface = spare
                .take()
                .expect("spare Surface remains locked after validation");
            Ok(Compositor::from_configured(
                surface,
                &self.device,
                &self.queue,
                prepared,
            ))
        } else {
            drop(spare);
            let surface = self.instance.create_surface(window.clone())?;
            Compositor::new(surface, &self.adapter, &self.device, &self.queue, size)
        }
    }
"""
    compositor = replace_once(compositor, old_factory, new_factory, "Renderer::compositor Surface handoff")

    old_take_back = """    pub fn take_back(&self, compositor: Compositor) {
        *self
            .spare_surface
            .lock()
            .unwrap_or_else(std::sync::PoisonError::into_inner) = Some(compositor.surface);
    }
"""
    new_take_back = """    pub fn take_back(&self, compositor: Compositor) -> Result<(), Compositor> {
        let mut spare = self
            .spare_surface
            .lock()
            .unwrap_or_else(std::sync::PoisonError::into_inner);
        if spare.is_some() {
            return Err(compositor);
        }
        *spare = Some(compositor.surface);
        Ok(())
    }
"""
    compositor = replace_once(compositor, old_take_back, new_take_back, "Renderer::take_back ownership transfer")

    old_constructor = """    pub fn new(
        surface: wgpu::Surface<'static>,
        adapter: &wgpu::Adapter,
        device: &wgpu::Device,
        queue: &wgpu::Queue,
        size: [u32; 2],
    ) -> Result<Self> {
        let caps = surface.get_capabilities(adapter);
        // ponytail: a plain texture copy needs the offscreen frames' format; a blit pass would
        // take any surface format (Rgba8Unorm on some Linux drivers).
        if !caps.usages.contains(wgpu::TextureUsages::COPY_DST) {
            return Err("surface does not support copying offscreen frames".into());
        }
        let format = wgpu::TextureFormat::Bgra8Unorm;
        if !caps.formats.contains(&format) {
            return Err(format!(
                "splitscreen needs a {format:?} surface; this one offers {:?}",
                caps.formats
            )
            .into());
        }
        let max = device.limits().max_texture_dimension_2d;
        let config = wgpu::SurfaceConfiguration {
            usage: wgpu::TextureUsages::RENDER_ATTACHMENT | wgpu::TextureUsages::COPY_DST,
            format,
            width: size[0].clamp(1, max),
            height: size[1].clamp(1, max),
            present_mode: wgpu::PresentMode::Fifo,
            desired_maximum_frame_latency: 2,
            alpha_mode: wgpu::CompositeAlphaMode::Opaque,
            view_formats: vec![],
            color_space: wgpu::SurfaceColorSpace::default(),
        };
        surface.configure(device, &config);
        Ok(Compositor {
            surface,
            device: device.clone(),
            queue: queue.clone(),
            config,
            present_modes: caps.present_modes,
            suspended: !super::drawable_size(size[0], size[1], max),
        })
    }
"""
    new_constructor = """    pub fn new(
        surface: wgpu::Surface<'static>,
        adapter: &wgpu::Adapter,
        device: &wgpu::Device,
        queue: &wgpu::Queue,
        size: [u32; 2],
    ) -> Result<Self> {
        let prepared = Self::prepare(&surface, adapter, device, size)?;
        surface.configure(device, &prepared.config);
        Ok(Self::from_configured(surface, device, queue, prepared))
    }

    fn prepare(
        surface: &wgpu::Surface<'static>,
        adapter: &wgpu::Adapter,
        device: &wgpu::Device,
        size: [u32; 2],
    ) -> Result<PreparedCompositor> {
        let caps = surface.get_capabilities(adapter);
        // ponytail: a plain texture copy needs the offscreen frames' format; a blit pass would
        // take any surface format (Rgba8Unorm on some Linux drivers).
        if !caps.usages.contains(wgpu::TextureUsages::COPY_DST) {
            return Err("surface does not support copying offscreen frames".into());
        }
        let format = wgpu::TextureFormat::Bgra8Unorm;
        if !caps.formats.contains(&format) {
            return Err(format!(
                "splitscreen needs a {format:?} surface; this one offers {:?}",
                caps.formats
            )
            .into());
        }
        let max = device.limits().max_texture_dimension_2d;
        let config = wgpu::SurfaceConfiguration {
            usage: wgpu::TextureUsages::RENDER_ATTACHMENT | wgpu::TextureUsages::COPY_DST,
            format,
            width: size[0].clamp(1, max),
            height: size[1].clamp(1, max),
            present_mode: wgpu::PresentMode::Fifo,
            desired_maximum_frame_latency: 2,
            alpha_mode: wgpu::CompositeAlphaMode::Opaque,
            view_formats: vec![],
            color_space: wgpu::SurfaceColorSpace::default(),
        };
        Ok(PreparedCompositor {
            config,
            present_modes: caps.present_modes,
            suspended: !super::drawable_size(size[0], size[1], max),
        })
    }

    fn from_configured(
        surface: wgpu::Surface<'static>,
        device: &wgpu::Device,
        queue: &wgpu::Queue,
        prepared: PreparedCompositor,
    ) -> Self {
        Compositor {
            surface,
            device: device.clone(),
            queue: queue.clone(),
            config: prepared.config,
            present_modes: prepared.present_modes,
            suspended: prepared.suspended,
        }
    }
"""
    compositor = replace_once(compositor, old_constructor, new_constructor, "Compositor::new capability/config preparation")

    write_if_changed(gfx_path, gfx)
    write_if_changed(compositor_path, compositor)
    print(
        "Splitscreen compositor Surface ownership patched: validate/configure before spare transfer; "
        "take_back rejects an occupied spare without replacing it."
    )


if __name__ == "__main__":
    main()
