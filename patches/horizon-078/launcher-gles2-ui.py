#!/usr/bin/env python3
"""Patch the Android launcher to submit its existing HUD through native GLES2."""
import argparse
import re
from pathlib import Path
p=argparse.ArgumentParser()
p.add_argument("source",type=Path)
root=p.parse_args().source.resolve()
lp=root/"crates/horizon-client/src/android/launcher.rs"
pp=root/"crates/horizon-client/src/android/launcher_pages.rs"
ls=lp.read_text(encoding="utf-8")
ps=pp.read_text(encoding="utf-8")

def once(src,old,new,label):
    if src.count(new)==1:
        return src
    n=src.count(old)
    if n!=1:
        raise SystemExit("{} pristine/installed anchor count {}".format(label,n))
    return src.replace(old,new)

def once_in_method(src,signature,old,new,label):
    start=src.find(signature)
    if start<0:
        raise SystemExit("{} method signature missing".format(label))
    next_method=re.search(r"\n    (?:pub(?:\(super\))? )?fn [A-Za-z_][A-Za-z0-9_]*\(",src[start+len(signature):])
    end=(start+len(signature)+next_method.start()+1) if next_method else len(src)
    method=once(src[start:end],old,new,label)
    return src[:start]+method+src[end:]

field_old="    renderer: Option<Renderer>,\n    gui: Option<game::UiResources>,"
field_legacy="    renderer: Option<Renderer>,\n    gles2: Option<super::gles2_egl::Runtime>,\n    gui: Option<game::UiResources>,"
field_new="    renderer: Option<Renderer>,\n    gles2: Option<super::gles2_egl::Runtime>,\n    surface_lost: bool,\n    gui: Option<game::UiResources>,"
if ls.count(field_new)==1:
    pass
elif ls.count(field_legacy)==1:
    ls=ls.replace(field_legacy,field_new,1)
elif ls.count(field_old)==1:
    ls=ls.replace(field_old,field_new,1)
else:
    raise SystemExit("field pristine/legacy/installed anchor count {}, {}, {}".format(ls.count(field_old),ls.count(field_legacy),ls.count(field_new)))

old=("        if let (Some(renderer), Some(window)) = (&mut self.renderer, &self.window) {\n"
"            if let Some(size) = crate::display::prepare(window)? {\n"
"                horizon_render_api::RenderBackend::resize(renderer, size[0], size[1]);\n"
"            }\n"
"            horizon_render_api::RenderBackend::recreate_surface(renderer)?;\n"
"            let size = window.inner_size();\n"
"            horizon_render_api::RenderBackend::resize(renderer, size.width, size.height);\n"
"            return Ok(());\n"
"        }")
new=("        if let (Some(renderer), Some(window)) = (&mut self.gles2, &self.window) {\n"
"            let generation = renderer.window_generation();\n"
"            renderer.resume(generation, window).map_err(std::io::Error::other)?;\n"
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
"            let renderer = super::gles2_egl::Runtime::new(&window).map_err(std::io::Error::other)?;\n"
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
"            self.renderer = None;\n            self.window = None;\n            self.gui = None;","handoff")
constructor_old="            renderer: None,\n            gui: None,"
constructor_legacy="            renderer: None,\n            gles2: None,\n            gui: None,"
constructor_new="            renderer: None,\n            gles2: None,\n            surface_lost: false,\n            gui: None,"
if ls.count(constructor_new)==1:
    pass
elif ls.count(constructor_legacy)==1:
    ls=ls.replace(constructor_legacy,constructor_new,1)
elif ls.count(constructor_old)==1:
    ls=ls.replace(constructor_old,constructor_new,1)
else:
    raise SystemExit("constructor pristine/legacy/installed anchor count {}, {}, {}".format(ls.count(constructor_old),ls.count(constructor_legacy),ls.count(constructor_new)))

old=("        if let Some(renderer) = &mut self.renderer {\n"
"            horizon_render_api::RenderBackend::suspend_surface(renderer);\n"
"        }")
suspend_legacy=("        if let Some(renderer) = &mut self.gles2 {\n"
"            let generation = renderer.window_generation();\n"
"            if let Err(error) = renderer.suspend(generation) {\n"
"                log::error!(\"Native GLES2 launcher suspend failed: {error}\");\n"
"            }\n"
"        }\n")
suspend_new=("        let suspend_error = if let Some(renderer) = &mut self.gles2 {\n"
"            let generation = renderer.window_generation();\n"
"            renderer.suspend(generation).err()\n"
"        } else {\n"
"            None\n"
"        };\n"
"        if let Some(error) = suspend_error {\n"
"            self.fail(error);\n"
"            events.exit();\n"
"            return;\n"
"        }\n")
if ls.count(suspend_new + old)==1:
    pass
elif ls.count(suspend_legacy)==1:
    ls=ls.replace(suspend_legacy,suspend_new,1)
elif ls.count(old)==1:
    ls=ls.replace(old,suspend_new+old,1)
else:
    raise SystemExit("Launcher native suspend pristine/legacy/installed anchor mismatch")

ls=once(
    ls,
    "    fn suspended(&mut self, events: &ActiveEventLoop) {\n",
    "    fn suspended(&mut self, events: &ActiveEventLoop) {\n        self.surface_lost = true;\n",
    "Launcher surface-loss latch before game dispatch",
)

resume_game_new="""        if let Some(game) = &mut self.game {
            game.resumed(events);
            self.surface_lost = false;
            return;
        }"""
resume_game_old="""        if let Some(game) = &mut self.game {
            game.resumed(events);
            return;
        }"""
resume_game_old_return="""        if let Some(game) = &mut self.game {
            return game.resumed(events);
        }"""
if ls.count(resume_game_new)==1:
    pass
elif ls.count(resume_game_old)==1:
    ls=ls.replace(resume_game_old,resume_game_new,1)
elif ls.count(resume_game_old_return)==1:
    ls=ls.replace(resume_game_old_return,resume_game_new,1)
else:
    raise SystemExit("Launcher Game-resume latch pristine/legacy/installed anchor mismatch")

open_old="""        if let Err(error) = self.open(events) {
            self.fail(error);
            events.exit();
        }"""
open_new="""        if let Err(error) = self.open(events) {
            self.surface_lost = true;
            self.fail(error);
            events.exit();
            return;
        }
        self.surface_lost = false;"""
ls=once_in_method(
    ls,
    "    fn restore_launcher(&mut self, events: &ActiveEventLoop)",
    open_old,
    open_new,
    "Launcher restore resume surface state",
)
ls=once_in_method(
    ls,
    "    fn resumed(&mut self, events: &ActiveEventLoop)",
    open_old,
    open_new,
    "Launcher resumed surface state",
)
if ls.count(open_new)!=2:
    raise SystemExit("Launcher restore/resumed EGL reopen paths must both fail closed")

ls=once(ls,
    """    fn window_event(&mut self, events: &ActiveEventLoop, id: WindowId, event: WindowEvent) {
        if crate::documents::handle_event(&event) {""",
    """    fn window_event(&mut self, events: &ActiveEventLoop, id: WindowId, event: WindowEvent) {
        if self.surface_lost && matches!(&event, WindowEvent::RedrawRequested) {
            return;
        }
        if crate::documents::handle_event(&event) {""",
    "Launcher queued redraw guard")

ls=once(ls,
    """        if let Some(game) = &mut self.game {
            game.about_to_wait(events);
            self.restore_launcher(events);
            return;
        }
        crate::diagnostics::heartbeat("launcher", || serde_json::json!({}));""",
    """        if let Some(game) = &mut self.game {
            game.about_to_wait(events);
            self.restore_launcher(events);
            return;
        }
        if self.surface_lost {
            events.set_control_flow(ControlFlow::Wait);
            return;
        }
        crate::diagnostics::heartbeat("launcher", || serde_json::json!({}));""",
    "Launcher about_to_wait redraw gate")


size_helper=("    fn launcher_framebuffer_size(&self) -> [u32; 2] {\n"
"        if let Some(renderer) = &self.renderer {\n"
"            [renderer.config.width.max(1), renderer.config.height.max(1)]\n"
"        } else if let Some(window) = &self.window {\n"
"            let size = window.inner_size();\n"
"            [size.width.max(1), size.height.max(1)]\n"
"        } else {\n"
"            [1920, 1080]\n"
"        }\n"
"    }\n\n"
"    pub(super) fn ui_density(&self) -> f32 {\n"
"        let Some(gui) = &self.gui else { return 1.0; };\n"
"        let [width, height] = self.launcher_framebuffer_size();\n"
"        let mut batch = HudBatch::new([width, height]);\n"
"        Ui::mobile(&gui.atlas, &mut batch, (0.0, 0.0)).density\n"
"    }")
ui_old=("    pub(super) fn ui_density(&self) -> f32 {\n"
"        let (Some(r), Some(gui)) = (&self.renderer, &self.gui) else {\n"
"            return 1.0;\n"
"        };\n"
"        let mut batch = HudBatch::new([r.config.width, r.config.height]);\n"
"        Ui::mobile(&gui.atlas, &mut batch, (0.0, 0.0)).density\n"
"    }")
if ps.count(size_helper)==1:
    pass
elif ps.count(ui_old)==1:
    ps=ps.replace(ui_old,size_helper)
else:
    raise SystemExit("Could not uniquely locate renderer-dependent UI density")
touch_old=("            let (rw, rh) = self.renderer.as_ref().map_or((1920, 1080), |r| {\n"
"                (r.config.width.max(1), r.config.height.max(1))\n"
"            });")
touch_new="            let [rw, rh] = self.launcher_framebuffer_size();"
if ps.count(touch_new)==1:
    pass
elif ps.count(touch_old)==1:
    ps=ps.replace(touch_old,touch_new)
else:
    raise SystemExit("Could not uniquely locate touch editor framebuffer query")
activate_old=("        let (Some(r), Some(gui)) = (&self.renderer, &self.gui) else {\n"
"            return Ok(());\n"
"        };\n"
"        let mut b = HudBatch::new([r.config.width, r.config.height]);")
activate_new=("        let Some(gui) = &self.gui else { return Ok(()); };\n"
"        let [width, height] = self.launcher_framebuffer_size();\n"
"        let mut b = HudBatch::new([width, height]);")
if ps.count(activate_new)==1:
    pass
elif ps.count(activate_old)==1:
    ps=ps.replace(activate_old,activate_new)
else:
    raise SystemExit("Could not uniquely locate renderer-dependent launcher activation")
old=("    pub(super) fn draw_pages(&mut self) -> Result<()> {\n"
"        // Page drawing borrows `self` mutably (settings and the project modal do), so lend the\n"
"        // renderer and its resources out as plain locals while the frame is built, and put them\n"
"        // back whatever the result is.\n"
"        let Some(mut r) = self.renderer.take() else {\n"
"            return Ok(());\n"
"        };\n"
"        let Some(gui) = self.gui.take() else {\n"
"            self.renderer = Some(r);\n"
"            return Ok(());\n"
"        };\n"
"        let result = self.draw_pages_with(&mut r, &gui);\n"
"        self.renderer = Some(r);\n"
"        self.gui = Some(gui);\n"
"        result\n"
"    }\n\n"
"    /// Draws one launcher frame with the renderer lent out (see `draw_pages`).\n"
"    fn draw_pages_with(&mut self, r: &mut Renderer, gui: &game::UiResources) -> Result<()> {\n"
"        if r.suspended {\n"
"            return Ok(());\n"
"        }")
new=("    pub(super) fn draw_pages(&mut self) -> Result<()> {\n"
"        if self.surface_lost { return Ok(()); }\n"
"        let Some(gui) = self.gui.take() else { return Ok(()); };\n"
"        if let Some(mut r) = self.renderer.take() {\n"
"            let width = r.config.width;\n"
"            let height = r.config.height;\n"
"            let result = if r.suspended { Ok(()) } else {\n"
"                self.draw_pages_with(width,height,&gui,|batch| r.render(&game::loading_frame(batch)))\n"
"            };\n"
"            self.renderer = Some(r); self.gui = Some(gui); return result;\n"
"        }\n"
"        if let Some(mut r) = self.gles2.take() {\n"
"            let Some(window) = self.window.as_ref() else {\n"
"                self.gles2 = Some(r); self.gui = Some(gui); return Ok(());\n"
"            };\n"
"            let size = window.inner_size();\n"
"            let width = size.width.max(1);\n"
"            let height = size.height.max(1);\n"
"            let generation = r.window_generation();\n"
"            let atlas = &gui.atlas;\n"
"            let result = self.draw_pages_with(width,height,&gui,|batch| {\n"
"                r.draw_pages(generation,batch,atlas,[width,height]).map_err(std::io::Error::other)?;\n"
"                r.present(generation).map_err(std::io::Error::other)?;\n"
"                Ok(true)\n"
"            });\n"
"            self.gles2 = Some(r); self.gui = Some(gui); return result;\n"
"        }\n"
"        self.gui = Some(gui); Ok(())\n"
"    }\n\n"
"    fn draw_pages_with(&mut self,width:u32,height:u32,gui:&game::UiResources,\n"
"        mut submit:impl FnMut(&HudBatch)->Result<bool>) -> Result<()> {")
if ps.count(new)==1:
    pass
elif ps.count(old)==1:
    ps=ps.replace(old,new,1)
elif "if let Some(mut r) = self.gles2.take()" in ps and "r.draw_pages(generation,batch,atlas,[width,height])" in ps:
    draw_signature="    pub(super) fn draw_pages(&mut self) -> Result<()> {\n"
    draw_guard=draw_signature+"        if self.surface_lost { return Ok(()); }\n"
    if ps.count(draw_guard)==1:
        pass
    elif ps.count(draw_signature)==1:
        ps=ps.replace(draw_signature,draw_guard,1)
    else:
        raise SystemExit("Could not uniquely add lost-surface guard to installed Launcher draw dispatcher")
else:
    raise SystemExit("draw dispatcher pristine/legacy/installed anchor mismatch")
draw_start=ps.index("    fn draw_pages_with(")
draw_end=ps.index("    /// Material Design 3 Library",draw_start)
draw=ps[draw_start:draw_end]
draw=draw.replace("r.config.width","width").replace("r.config.height","height")
legacy_submit_count=draw.count("r.render(&game::loading_frame(&b))?")
neutral_submit_count=draw.count("submit(&b)?")
if legacy_submit_count == 2 and neutral_submit_count == 0:
    draw=draw.replace("r.render(&game::loading_frame(&b))?","submit(&b)?")
elif legacy_submit_count != 0 or neutral_submit_count != 2:
    raise SystemExit("Expected exactly two pristine or migrated launcher HUD submit sites")
if "r.config." in draw or "r.render(" in draw or "r.suspended" in draw:
    raise SystemExit("Concrete WGPU references remain in shared page builder")
ps=ps[:draw_start]+draw+ps[draw_end:]
if "    gfx::Renderer,\n" in ps:
    ps=once(ps,"    gfx::Renderer,\n","","unused Renderer import")
for marker, source, label in (
    ("surface_lost: bool", ls, "Launcher lost-surface field"),
    ("surface_lost: false", ls, "Launcher lost-surface initialization"),
    ("self.surface_lost = true;", ls, "Launcher suspend latch"),
    ("self.surface_lost = false;", ls, "Launcher resume clears latch"),
    ("game.resumed(events);\n            self.surface_lost = false;", ls, "Launcher game resume clears latch"),
    ("self.surface_lost && matches!(&event, WindowEvent::RedrawRequested)", ls, "Launcher queued redraw guard"),
    ("events.set_control_flow(ControlFlow::Wait)", ls, "Launcher about_to_wait gate"),
    ("if self.surface_lost { return Ok(()); }", ps, "Launcher draw_pages gate"),
):
    if marker not in source:
        raise SystemExit("Launcher lost-surface postcondition missing: " + label)

pp.write_text(ps,encoding="utf-8")
lp.write_text(ls,encoding="utf-8")
