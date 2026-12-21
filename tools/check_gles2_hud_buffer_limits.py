#!/usr/bin/env python3
"""Fail closed if GLES2 HUD buffer sizes can overflow on 32-bit Android."""
import re
import sys
from pathlib import Path

if len(sys.argv) != 2:
    raise SystemExit("usage: check_gles2_hud_buffer_limits.py <native-cpp-root>")

source = (Path(sys.argv[1]).resolve() / "gles2_hud_renderer.cpp").read_text(encoding="utf-8")
code = re.sub(r"/\*.*?\*/|//[^\n]*", "", source, flags=re.S)
start = code.find("bool Gles2HudRenderer::draw(")
end = code.find("\nvoid Gles2HudRenderer::release()", start)
if start < 0 or end < 0:
    raise SystemExit("BLOCKED: cannot isolate GLES2 HUD draw()")
draw = code[start:end]

required = (
    "std::numeric_limits<GLsizeiptr>::max()",
    "frame.vertex_count > static_cast<std::size_t>(std::numeric_limits<GLsizei>::max())",
    "bytes > gl_sizeiptr_max",
    "vertex_capacity_ > gl_sizeiptr_max / 2",
    "glBufferData(GL_ARRAY_BUFFER, static_cast<GLsizeiptr>(new_capacity)",
    "vertex_capacity_ = new_capacity;",
    "Could not allocate the GLES2 HUD vertex buffer",
    "Could not upload the GLES2 HUD vertex data",
)
missing = [item for item in required if item not in draw]
if missing:
    raise SystemExit("BLOCKED: HUD draw lacks safe 32-bit buffer handling: " + ", ".join(missing))

allocation = draw.find("glBufferData(")
allocation_check = draw.find("if (glGetError() != GL_NO_ERROR)", allocation)
capacity_commit = draw.find("vertex_capacity_ = new_capacity;", allocation)
if not (0 <= allocation < allocation_check < capacity_commit):
    raise SystemExit("BLOCKED: capacity must only advance after successful GL allocation")

upload = draw.find("glBufferSubData(")
upload_check = draw.find("if (glGetError() != GL_NO_ERROR)", upload)
if not (0 <= upload < upload_check):
    raise SystemExit("BLOCKED: HUD vertex upload failure is not checked")

preflight = draw.find("for (std::size_t i = 0; i < frame.run_count; ++i)")
first_gl_mutation = draw.find("glBindTexture(GL_TEXTURE_2D, atlas_texture_)")
if not (0 <= preflight < first_gl_mutation):
    raise SystemExit("BLOCKED: HUD draw runs must be validated before mutating GL state")
if draw.count('"HUD draw run exceeds vertex buffer"') != 1:
    raise SystemExit("BLOCKED: HUD draw runs must be validated once, before GL state mutation")
late_draw = draw.find("glUseProgram(program_)")
late_invalid_return = draw.find('"HUD draw run exceeds vertex buffer"', late_draw)
if late_invalid_return >= 0:
    raise SystemExit("BLOCKED: HUD draw has a late validation return after binding GL state")

for marker in (
    "HUD portal uniforms must contain only finite values",
    "HUD vertex data must contain only finite values",
    "std::isfinite(vertex.position[0])",
    "std::isfinite(vertex.uv[0])",
    "std::isfinite(vertex.glint_uv[1])",
):
    if marker not in draw:
        raise SystemExit("BLOCKED: HUD finite-input validation is missing " + marker)

if "run.blend > 5" not in draw:
    raise SystemExit("BLOCKED: unsupported HUD blend modes are not rejected during preflight")
if "run.first_vertex % 3 != 0 || run.vertex_count % 3 != 0" not in draw:
    raise SystemExit("BLOCKED: HUD triangle ranges must contain complete, aligned triangles")

patch_start = code.find("bool Gles2HudRenderer::upload_patches(")
patch_end = code.find("\nbool Gles2HudRenderer::bind_or_check_owner_thread(", patch_start)
if patch_start < 0 or patch_end < 0:
    raise SystemExit("BLOCKED: cannot isolate the shared HUD atlas patch uploader")
patches = code[patch_start:patch_end]
patch_preflight = patches.find("for (std::size_t i = 0; i < patch_count; ++i)")
patch_validation = patches.find("if (!patch.rgba || patch.width == 0 || patch.height == 0", patch_preflight)
patch_empty = patches.find("if (patch_count == 0)", patch_preflight)
patch_bind = patches.find("glBindTexture(GL_TEXTURE_2D, atlas_texture_)")
patch_upload = patches.find("glTexSubImage2D(")
if not (0 <= patch_preflight < patch_validation < patch_empty < patch_bind < patch_upload):
    raise SystemExit("BLOCKED: every HUD glyph patch must be validated before the first atlas upload")
if patches.count("if (!patch.rgba || patch.width == 0 || patch.height == 0") != 1:
    raise SystemExit("BLOCKED: HUD glyph patches must be validated exactly once in the shared atlas uploader")
if "HudTextureUploadState upload_state(GL_TEXTURE0);" not in patches:
    raise SystemExit("BLOCKED: HUD glyph patch uploader must preserve the shared GLES2 texture state")
if "if (glGetError() != GL_NO_ERROR)" not in patches[patch_upload:]:
    raise SystemExit("BLOCKED: HUD glyph patch upload errors are not checked")
if "frame.patch_count == 0" not in draw:
    raise SystemExit("BLOCKED: empty HUD frames must not perform unnecessary atlas writes")

invalid_blend = draw.find("default:")
if invalid_blend < 0:
    raise SystemExit("BLOCKED: HUD blend switch has no defensive invalid-mode branch")
invalid_blend_cleanup = draw[invalid_blend:]
for marker in (
    "glDisable(GL_SCISSOR_TEST)",
    "glDisable(GL_DEPTH_TEST)",
    "glDepthMask(GL_TRUE)",
    "glDisable(GL_BLEND)",
    "glBindTexture(GL_TEXTURE_2D, 0)",
    "glUseProgram(0)",
    "glDisableVertexAttribArray",
    'error_ = "Unknown Horizon HUD blend mode";',
):
    if marker not in invalid_blend_cleanup:
        raise SystemExit("BLOCKED: invalid HUD blend path leaks GL state; missing " + marker)

hud_source = (Path(sys.argv[1]).resolve() / "gles2_hud_renderer.cpp").read_text(encoding="utf-8")
upload_texture_start = hud_source.find("bool Gles2HudRenderer::upload_texture(")
upload_texture_end = hud_source.find("\nbool Gles2HudRenderer::initialize", upload_texture_start)
upload_texture = hud_source[upload_texture_start:upload_texture_end]
if "HudTextureUploadState upload_state(GL_TEXTURE0);" not in upload_texture:
    raise SystemExit("BLOCKED: HUD texture creation must preserve the shared GLES2 texture state")
if "class HudTextureUploadState" not in hud_source or "GL_TEXTURE_BINDING_2D" not in hud_source:
    raise SystemExit("BLOCKED: HUD texture upload state guard is missing its binding restoration")
guard_start = hud_source.find("class HudTextureUploadState")
guard_end = hud_source.find("};", guard_start)
guard = hud_source[guard_start:guard_end]
for restoration in ("glBindTexture(GL_TEXTURE_2D", "glPixelStorei(GL_UNPACK_ALIGNMENT", "glActiveTexture(static_cast<GLenum>(active_texture_))"):
    if restoration not in guard:
        raise SystemExit("BLOCKED: HUD upload guard does not restore " + restoration)
if "HudTextureUploadState upload_state(GL_TEXTURE0);" not in patches:
    raise SystemExit("BLOCKED: HUD glyph patch uploads must preserve the shared GLES2 texture state")

for shader_name in ("kFragmentShader", "kPortalShader"):
    shader_start = hud_source.find("const char* " + shader_name)
    if shader_start < 0:
        raise SystemExit("BLOCKED: missing HUD fragment shader " + shader_name)
    next_shader = hud_source.find("\nconst char* ", shader_start + 1)
    next_function = hud_source.find("\nGLuint compile_shader(", shader_start + 1)
    ends = [value for value in (next_shader, next_function) if value >= 0]
    shader_end = min(ends) if ends else len(hud_source)
    shader = hud_source[shader_start:shader_end]
    if "GL_FRAGMENT_PRECISION_HIGH" not in shader or "precision mediump float;" not in shader:
        raise SystemExit("BLOCKED: " + shader_name + " must compile on GLES2 devices without fragment highp")

if r'\n    "uniform' in hud_source:
    raise SystemExit("BLOCKED: malformed escaped newline between adjacent C++ HUD shader literals")

header = (Path(sys.argv[1]).resolve() / "gles2_hud_renderer.h").read_text(encoding="utf-8")
for marker in ("std::thread::id owner_thread_", "bool owner_thread_set_", "bind_or_check_owner_thread", "check_owner_thread"):
    if marker not in header:
        raise SystemExit("BLOCKED: HUD renderer is missing owner-thread state: " + marker)
initialize_start = hud_source.find("bool Gles2HudRenderer::initialize(")
draw_start = hud_source.find("bool Gles2HudRenderer::draw(")
release_start = hud_source.find("void Gles2HudRenderer::release()")
abandon_start = hud_source.find("void Gles2HudRenderer::abandon_context() noexcept")
if min(initialize_start, draw_start, release_start, abandon_start) < 0:
    raise SystemExit("BLOCKED: HUD renderer owner-thread lifecycle methods are incomplete")
if "bind_or_check_owner_thread(\"initialize\")" not in hud_source[initialize_start:draw_start]:
    raise SystemExit("BLOCKED: HUD initialize must bind the EGL owner thread")
if 'check_owner_thread("draw")' not in hud_source[draw_start:release_start]:
    raise SystemExit("BLOCKED: HUD draw must enforce EGL owner-thread affinity")
if 'check_owner_thread("release")' not in hud_source[release_start:abandon_start]:
    raise SystemExit("BLOCKED: HUD release must enforce EGL owner-thread affinity")
if "owner_thread_set_ = false;" not in hud_source[abandon_start:]:
    raise SystemExit("BLOCKED: HUD context abandonment must clear stale owner identity")
release_body = hud_source[release_start:abandon_start]
if "error_.clear();" not in release_body:
    raise SystemExit("BLOCKED: successful HUD release must clear stale diagnostics")

initialize_body_start = hud_source.find("bool Gles2HudRenderer::initialize(")
initialize_body_end = hud_source.find("\nbool Gles2HudRenderer::draw(", initialize_body_start)
initialize_body = hud_source[initialize_body_start:initialize_body_end]
for marker in ("fail_after_cleanup", "const std::string failure = error_;", "error_ = failure;"):
    if marker not in initialize_body:
        raise SystemExit("BLOCKED: HUD initialization rollback loses its original diagnostic: " + marker)

hud_header = (Path(sys.argv[1]).resolve() / "gles2_hud_renderer.h").read_text(encoding="utf-8")
for marker in ("Gles2HudRenderer(const Gles2HudRenderer&) = delete;",
               "Gles2HudRenderer& operator=(const Gles2HudRenderer&) = delete;",
               "Gles2HudRenderer(Gles2HudRenderer&&) = delete;",
               "Gles2HudRenderer& operator=(Gles2HudRenderer&&) = delete;"):
    if marker not in hud_header:
        raise SystemExit("BLOCKED: GL-owning HUD renderer must not be copied or moved: " + marker)

if "class HudArrayBufferState" not in hud_source:
    raise SystemExit("BLOCKED: HUD draw must restore the shared GL_ARRAY_BUFFER binding")
draw_state_at = hud_source.find("HudArrayBufferState array_buffer_state;")
draw_patch_at = hud_source.find("if (!upload_patches(frame.patches, frame.patch_count))", draw_state_at)
if not (0 <= draw_state_at < draw_patch_at):
    raise SystemExit("BLOCKED: HUD array-buffer state guard must cover atlas patch uploads and draw exits")

if "class HudDrawTextureState" not in hud_source:
    raise SystemExit("BLOCKED: HUD draw must preserve texture-unit bindings shared with terrain")
for marker in ("GL_TEXTURE0", "GL_TEXTURE1", "GL_ACTIVE_TEXTURE", "texture0_", "texture1_"):
    if marker not in hud_source:
        raise SystemExit("BLOCKED: HUD draw texture-state guard is incomplete: " + marker)
draw_texture_state_at = hud_source.find("HudDrawTextureState draw_texture_state;")
if not (0 <= draw_texture_state_at < draw_patch_at):
    raise SystemExit("BLOCKED: HUD texture-state guard must cover all HUD texture binds")

texture_state_start = hud_source.find("class HudDrawTextureState")
texture_state_end = hud_source.find("class HudArrayBufferState", texture_state_start)
texture_state_body = hud_source[texture_state_start:texture_state_end]
if not all(marker in texture_state_body for marker in ("~HudDrawTextureState()", "glBindTexture(GL_TEXTURE_2D", "glActiveTexture(static_cast<GLenum>(active_texture_))")):
    raise SystemExit("BLOCKED: HUD texture-state guard must restore both bindings and the active unit")
array_state_start = hud_source.find("class HudArrayBufferState")
array_state_end = hud_source.find("class HudTextureUploadState", array_state_start)
array_state_body = hud_source[array_state_start:array_state_end]
if "~HudArrayBufferState()" not in array_state_body or "glBindBuffer(GL_ARRAY_BUFFER" not in array_state_body:
    raise SystemExit("BLOCKED: HUD must restore the previous array-buffer binding")

if hud_source.find("clear_gl_errors();", draw_state_at) < draw_state_at:
    raise SystemExit("BLOCKED: HUD must isolate its buffer state query from prior GL errors")

if "void clear_gl_errors()" not in hud_source or "i < 16" not in hud_source:
    raise SystemExit("BLOCKED: HUD must bound stale shared-context GL error draining")
if hud_source.count("clear_gl_errors();") < 2:
    raise SystemExit("BLOCKED: HUD texture and glyph uploads must isolate prior GL errors")

for create_marker in ("program_ = glCreateProgram();", "portal_program_ = glCreateProgram();"):
    create_at = hud_source.find(create_marker)
    clear_at = hud_source.rfind("clear_gl_errors();", 0, create_at)
    if create_at < 0 or clear_at < 0:
        raise SystemExit("BLOCKED: HUD program allocation must isolate stale GL errors: " + create_marker)

for marker in (
    'if (!program_)',
    'Could not allocate GLES2 HUD program',
    'if (!portal_program_)',
    'Could not allocate GLES2 end portal program',
):
    if marker not in hud_source:
        raise SystemExit("BLOCKED: HUD shader program allocation failure is not handled: " + marker)

# The portal program has its own link log. Keep its fill byte a single NUL
# character (a doubled backslash becomes a multi-character C++ literal).
if "std::string log(static_cast<std::size_t>(std::max(1, length)), '\\\\0');" in hud_source:
    raise SystemExit("BLOCKED: portal shader log uses a malformed multi-character fill literal")
if "std::string log(static_cast<std::size_t>(std::max(1, length)), '\\0');" not in hud_source:
    raise SystemExit("BLOCKED: portal shader log buffer must be NUL initialized")

terrain_source = (Path(sys.argv[1]).resolve() / "gles2_terrain_renderer.cpp").read_text(encoding="utf-8")
if "while (glGetError() != GL_NO_ERROR)" in terrain_source:
    raise SystemExit("BLOCKED: terrain renderer contains an unbounded GL error drain")
if "stale" not in terrain_source or "i < 16" not in terrain_source:
    raise SystemExit("BLOCKED: terrain GL error draining must be bounded")
link_start = terrain_source.find("GLuint link_program(")
link_end = terrain_source.find("\n}", link_start)
link_body = terrain_source[link_start:link_end]
if not (0 <= link_start < link_end):
    raise SystemExit("BLOCKED: cannot isolate terrain link_program()")
terrain_draw_bindings = terrain_source.find("class TerrainDrawBindings")
if terrain_draw_bindings < 0:
    raise SystemExit("BLOCKED: terrain draw must preserve shared texture and array-buffer bindings")
terrain_bindings_body = terrain_source[terrain_draw_bindings:terrain_source.find("class TextureUploadState", terrain_draw_bindings)]
for marker in ("GL_ACTIVE_TEXTURE", "GL_TEXTURE0", "GL_TEXTURE1", "GL_ARRAY_BUFFER_BINDING",
               "glBindBuffer(GL_ARRAY_BUFFER", "glBindTexture(GL_TEXTURE_2D"):
    if marker not in terrain_bindings_body:
        raise SystemExit("BLOCKED: terrain draw binding restoration is incomplete: " + marker)
for marker in ("TerrainDrawBindings draw_bindings;",):
    if terrain_source.count(marker) < 2:
        raise SystemExit("BLOCKED: both terrain draw entry points must restore shared GL bindings")
program_create = link_body.find("GLuint program = glCreateProgram();")
clear_before_create = link_body.rfind("clear_gl_errors();", 0, program_create)
if not (0 <= clear_before_create < program_create):
    raise SystemExit("BLOCKED: terrain program allocation must clear stale GL errors first")
allocation_guard = link_body.find("if (create_error != GL_NO_ERROR || !program)")
first_attach = link_body.find("glAttachShader(program, vertex_shader)")
cleanup_vertex = link_body.find("glDeleteShader(vertex_shader);", allocation_guard)
cleanup_fragment = link_body.find("glDeleteShader(fragment_shader);", allocation_guard)
allocation_return = link_body.find("return 0;", allocation_guard)
if not (0 <= allocation_guard < cleanup_vertex < cleanup_fragment < allocation_return < first_attach):
    raise SystemExit("BLOCKED: terrain program allocation must fail before attach and delete both shaders")
print("PASS: terrain renderer bounds shared-context GL error draining and handles program allocation failure")

print("PASS: HUD buffer bounds, draw-list preflight and optional fragment-highp fallback are checked.")
