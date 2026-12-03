#!/usr/bin/env python3
"""Patch the Android launcher to submit its existing HUD through native GLES2."""
import argparse
from pathlib import Path
p=argparse.ArgumentParser()
p.add_argument("source",type=Path)
root=p.parse_args().source.resolve()
lp=root/"crates/horizon-client/src/android/launcher.rs"
pp=root/"crates/horizon-client/src/android/launcher_pages.rs"
ls=lp.read_text(encoding="utf-8")
ps=pp.read_text(encoding="utf-8")

def once(src,old,new,label):
    n=src.count(old)
    if n!=1:
        raise SystemExit("{} anchor count {}".format(label,n))
    return src.replace(old,new)

ls=once(ls,"    renderer: Option<Renderer>,\n    gui: Option<game::UiResources>,",
"    renderer: Option<Renderer>,\n    gles2: Option<super::gles2_egl::Runtime>,\n    gui: Option<game::UiResources>,","field")

old=("        if let (Some(renderer), Some(window)) = (&mut self.renderer, &self.window) {\n"
"            if let Some(size) = crate::display::prepare(window)? {\n"
"                renderer.resize(size[0], size[1]);\n"
"            }\n"
"            renderer.recreate_surface()?;\n"
"            let size = window.inner_size();\n"
"            renderer.resize(size.width, size.height);\n"
"            return Ok(());\n"
"        }")
new=("        if let (Some(renderer), Some(window)) = (&mut self.gles2, &self.window) {\n"
"            let generation = renderer.window_generation();\n"
"            renderer.resume(generation, window).map_err(anyhow::Error::msg)?;\n"
"            return Ok(());\n"
"        }\n"+old)
ls=once(ls,old,new,"resume")

old=("        // Discover the adapter limit before packing any shared sprites.\n"
"        let mut renderer = game::loading_renderer(\n"
"            window.clone(),\n            false,\n            None,\n            None,\n            None,\n"
"            if self.catalog.config.renderer == crate::catalog::RendererMode::OpenGl {\n"
"                horizon_client::graphics::GraphicsApi::OpenGl\n"
"            } else {\n                horizon_client::graphics::GraphicsApi::Auto\n            },\n        )?;\n"
"        let gui = game::UiResources {\n"
"            atlas: HudAtlas::build(&atlas_root)?,\n"
"            panorama: Arc::new(horizon_client::gfx::panorama::Faces {\n"
"                size: 1,\n                pixels: [0u8; 4].repeat(6),\n            }),\n"
"            sounds: Some(horizon_client::sound_events::SoundRegistry::load(\n"
"                &atlas_root,\n            )),\n        };\n"
"        renderer.set_loading_ui(&gui.atlas, gui.panorama.as_ref())?;\n"
"        self.renderer = Some(renderer);\n"
"        self.window = Some(window);\n"
"        self.gui = Some(gui);")
new=("        let gui = game::UiResources {\n"
"            atlas: HudAtlas::build(&atlas_root)?,\n"
"            panorama: Arc::new(horizon_client::gfx::panorama::Faces {\n"
"                size: 1,\n                pixels: [0u8; 4].repeat(6),\n            }),\n"
"            sounds: Some(horizon_client::sound_events::SoundRegistry::load(&atlas_root)),\n"
"        };\n"
"        if self.catalog.config.renderer == crate::catalog::RendererMode::OpenGl {\n"
"            let renderer = super::gles2_egl::Runtime::new(&window).map_err(anyhow::Error::msg)?;\n"
"            self.gles2 = Some(renderer);\n"
"            self.renderer = None;\n"
"            self.window = Some(window);\n"
"            self.gui = Some(gui);\n"
"            return Ok(());\n"
"        }\n"
"        let mut renderer = game::loading_renderer(window.clone(), false, None, None, None,\n"
"            horizon_client::graphics::GraphicsApi::Auto)?;\n"
"        renderer.set_loading_ui(&gui.atlas, gui.panorama.as_ref())?;\n"
"        self.renderer = Some(renderer);\n"
"        self.gles2 = None;\n"
"        self.window = Some(window);\n"
"        self.gui = Some(gui);")
ls=once(ls,old,new,"open")
ls=once(ls,"            self.renderer = None;\n            self.window = None;\n            self.gui = None;",
"            self.gles2 = None;\n            self.renderer = None;\n            self.window = None;\n            self.gui = None;","handoff")
ls=once(ls,"            renderer: None,\n            gui: None,","            renderer: None,\n            gles2: None,\n            gui: None,","constructor")

old=("        if let Some(renderer) = &mut self.renderer {\n"
"            renderer.suspend_surface();\n"
"        }")
new=("        if let Some(renderer) = &mut self.gles2 {\n"
"            let generation = renderer.window_generation();\n"
"            if let Err(error) = renderer.suspend(generation) {\n"
"                log::error!(\"Native GLES2 launcher suspend failed: {error}\");\n"
"            }\n"
"        }\n"+old)
ls=once(ls,old,new,"suspend")
lp.write_text(ls,encoding="utf-8")
