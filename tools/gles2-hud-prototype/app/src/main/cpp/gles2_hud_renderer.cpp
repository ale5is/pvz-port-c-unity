#include "gles2_hud_renderer.h"
#include "gles2_hud_runs.h"

#include <algorithm>
#include <cmath>
#include <cstddef>
#include <limits>

namespace pavo {
namespace {

// Keep HUD texture uploads isolated from the terrain renderer and other
// passes sharing this GLES2 context. Restore the previously active unit,
// that unit's 2D binding, and unpack alignment on every exit path.
// GL errors are sticky across every renderer sharing this context. Drain a
// bounded number at subsystem boundaries so an unrelated prior pass cannot
// make a successful HUD allocation/upload look like a HUD failure.
void clear_gl_errors() {
    for (int i = 0; i < 16; ++i) {
        if (glGetError() == GL_NO_ERROR) break;
    }
}

class HudDrawTextureState {
public:
    HudDrawTextureState() {
        glGetIntegerv(GL_ACTIVE_TEXTURE, &active_texture_);
        glActiveTexture(GL_TEXTURE0);
        glGetIntegerv(GL_TEXTURE_BINDING_2D, &texture0_);
        glActiveTexture(GL_TEXTURE1);
        glGetIntegerv(GL_TEXTURE_BINDING_2D, &texture1_);
        glActiveTexture(static_cast<GLenum>(active_texture_));
    }
    ~HudDrawTextureState() {
        glActiveTexture(GL_TEXTURE0);
        glBindTexture(GL_TEXTURE_2D, static_cast<GLuint>(texture0_));
        glActiveTexture(GL_TEXTURE1);
        glBindTexture(GL_TEXTURE_2D, static_cast<GLuint>(texture1_));
        glActiveTexture(static_cast<GLenum>(active_texture_));
    }
    HudDrawTextureState(const HudDrawTextureState&) = delete;
    HudDrawTextureState& operator=(const HudDrawTextureState&) = delete;
private:
    GLint active_texture_ = GL_TEXTURE0;
    GLint texture0_ = 0;
    GLint texture1_ = 0;
};

// The screen pass shares HudAtlas with HUD, entities, weather and clouds.
// Sampling parameters belong to the texture object in GLES2, so restore them
// before another renderer can observe this temporary screen-pass state.
class HudTextureParametersState {
public:
    HudTextureParametersState() {
        glGetTexParameteriv(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, &min_filter_);
        glGetTexParameteriv(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, &mag_filter_);
        glGetTexParameteriv(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, &wrap_s_);
        glGetTexParameteriv(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, &wrap_t_);
    }
    ~HudTextureParametersState() {
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, min_filter_);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, mag_filter_);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, wrap_s_);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, wrap_t_);
    }
    HudTextureParametersState(const HudTextureParametersState&) = delete;
    HudTextureParametersState& operator=(const HudTextureParametersState&) = delete;
private:
    GLint min_filter_ = GL_NEAREST;
    GLint mag_filter_ = GL_NEAREST;
    GLint wrap_s_ = GL_CLAMP_TO_EDGE;
    GLint wrap_t_ = GL_CLAMP_TO_EDGE;
};

// HUD is a pass inside Horizon's shared EGL context. Preserve every piece
// of fixed-function state it changes, including the descriptors for attributes
// 0..4 and the viewport/scissor rectangle, on both success and failure exits.
class HudDrawState {
public:
    static constexpr GLuint kAttributeCount = 5;

    HudDrawState() {
        glGetIntegerv(GL_CURRENT_PROGRAM, &program_);
        glGetIntegerv(GL_VIEWPORT, viewport_);
        glGetIntegerv(GL_SCISSOR_BOX, scissor_box_);
        glGetBooleanv(GL_COLOR_WRITEMASK, color_mask_);
        glGetFloatv(GL_DEPTH_RANGE, depth_range_);
        glGetFloatv(GL_DEPTH_CLEAR_VALUE, &depth_clear_value_);
        glGetIntegerv(GL_DEPTH_FUNC, &depth_func_);
        glGetBooleanv(GL_DEPTH_WRITEMASK, &depth_mask_);
        glGetIntegerv(GL_BLEND_EQUATION_RGB, &blend_equation_rgb_);
        glGetIntegerv(GL_BLEND_EQUATION_ALPHA, &blend_equation_alpha_);
        glGetIntegerv(GL_BLEND_SRC_RGB, &blend_src_rgb_);
        glGetIntegerv(GL_BLEND_DST_RGB, &blend_dst_rgb_);
        glGetIntegerv(GL_BLEND_SRC_ALPHA, &blend_src_alpha_);
        glGetIntegerv(GL_BLEND_DST_ALPHA, &blend_dst_alpha_);
        scissor_enabled_ = glIsEnabled(GL_SCISSOR_TEST);
        stencil_enabled_ = glIsEnabled(GL_STENCIL_TEST);
        cull_enabled_ = glIsEnabled(GL_CULL_FACE);
        polygon_offset_enabled_ = glIsEnabled(GL_POLYGON_OFFSET_FILL);
        depth_enabled_ = glIsEnabled(GL_DEPTH_TEST);
        blend_enabled_ = glIsEnabled(GL_BLEND);
        for (GLuint index = 0; index < kAttributeCount; ++index) {
            Attribute& a = attributes_[index];
            glGetVertexAttribiv(index, GL_VERTEX_ATTRIB_ARRAY_ENABLED, &a.enabled);
            glGetVertexAttribiv(index, GL_VERTEX_ATTRIB_ARRAY_SIZE, &a.size);
            glGetVertexAttribiv(index, GL_VERTEX_ATTRIB_ARRAY_TYPE, &a.type);
            glGetVertexAttribiv(index, GL_VERTEX_ATTRIB_ARRAY_NORMALIZED, &a.normalized);
            glGetVertexAttribiv(index, GL_VERTEX_ATTRIB_ARRAY_STRIDE, &a.stride);
            glGetVertexAttribiv(index, GL_VERTEX_ATTRIB_ARRAY_BUFFER_BINDING, &a.buffer);
            glGetVertexAttribPointerv(index, GL_VERTEX_ATTRIB_ARRAY_POINTER, &a.pointer);
        }
    }

    ~HudDrawState() {
        glViewport(viewport_[0], viewport_[1], viewport_[2], viewport_[3]);
        glScissor(scissor_box_[0], scissor_box_[1], scissor_box_[2], scissor_box_[3]);
        glColorMask(color_mask_[0], color_mask_[1], color_mask_[2], color_mask_[3]);
        glDepthRangef(depth_range_[0], depth_range_[1]);
        glClearDepthf(depth_clear_value_);
        glDepthFunc(static_cast<GLenum>(depth_func_));
        glDepthMask(depth_mask_);
        glBlendEquationSeparate(static_cast<GLenum>(blend_equation_rgb_),
                                static_cast<GLenum>(blend_equation_alpha_));
        glBlendFuncSeparate(static_cast<GLenum>(blend_src_rgb_),
                            static_cast<GLenum>(blend_dst_rgb_),
                            static_cast<GLenum>(blend_src_alpha_),
                            static_cast<GLenum>(blend_dst_alpha_));
        restore_capability(GL_SCISSOR_TEST, scissor_enabled_);
        restore_capability(GL_STENCIL_TEST, stencil_enabled_);
        restore_capability(GL_CULL_FACE, cull_enabled_);
        restore_capability(GL_POLYGON_OFFSET_FILL, polygon_offset_enabled_);
        restore_capability(GL_DEPTH_TEST, depth_enabled_);
        restore_capability(GL_BLEND, blend_enabled_);
        GLint array_buffer = 0;
        glGetIntegerv(GL_ARRAY_BUFFER_BINDING, &array_buffer);
        for (GLuint index = 0; index < kAttributeCount; ++index) {
            const Attribute& a = attributes_[index];
            glBindBuffer(GL_ARRAY_BUFFER, static_cast<GLuint>(a.buffer));
            glVertexAttribPointer(index, a.size, static_cast<GLenum>(a.type),
                                  static_cast<GLboolean>(a.normalized), a.stride, a.pointer);
            if (a.enabled) glEnableVertexAttribArray(index);
            else glDisableVertexAttribArray(index);
        }
        glBindBuffer(GL_ARRAY_BUFFER, static_cast<GLuint>(array_buffer));
        glUseProgram(static_cast<GLuint>(program_));
    }

    HudDrawState(const HudDrawState&) = delete;
    HudDrawState& operator=(const HudDrawState&) = delete;

private:
    struct Attribute {
        GLint enabled = GL_FALSE;
        GLint size = 4;
        GLint type = GL_FLOAT;
        GLint normalized = GL_FALSE;
        GLint stride = 0;
        GLint buffer = 0;
        void* pointer = nullptr;
    };
    static void restore_capability(GLenum capability, GLboolean enabled) {
        if (enabled) glEnable(capability);
        else glDisable(capability);
    }
    Attribute attributes_[kAttributeCount];
    GLint program_ = 0;
    GLint viewport_[4] = {0, 0, 0, 0};
    GLint scissor_box_[4] = {0, 0, 0, 0};
    GLint depth_func_ = GL_LEQUAL;
    GLint blend_equation_rgb_ = GL_FUNC_ADD;
    GLint blend_equation_alpha_ = GL_FUNC_ADD;
    GLint blend_src_rgb_ = GL_ONE;
    GLint blend_dst_rgb_ = GL_ZERO;
    GLint blend_src_alpha_ = GL_ONE;
    GLint blend_dst_alpha_ = GL_ZERO;
    GLboolean color_mask_[4] = {GL_TRUE, GL_TRUE, GL_TRUE, GL_TRUE};
    GLboolean depth_mask_ = GL_TRUE;
    GLfloat depth_range_[2] = {0.0f, 1.0f};
    GLfloat depth_clear_value_ = 1.0f;
    GLboolean scissor_enabled_ = GL_FALSE;
    GLboolean stencil_enabled_ = GL_FALSE;
    GLboolean cull_enabled_ = GL_FALSE;
    GLboolean polygon_offset_enabled_ = GL_FALSE;
    GLboolean depth_enabled_ = GL_FALSE;
    GLboolean blend_enabled_ = GL_FALSE;
};

class HudArrayBufferState {
public:
    HudArrayBufferState() { glGetIntegerv(GL_ARRAY_BUFFER_BINDING, &binding_); }
    ~HudArrayBufferState() { glBindBuffer(GL_ARRAY_BUFFER, static_cast<GLuint>(binding_)); }
    HudArrayBufferState(const HudArrayBufferState&) = delete;
    HudArrayBufferState& operator=(const HudArrayBufferState&) = delete;
private:
    GLint binding_ = 0;
};

class HudTextureUploadState {
public:
    explicit HudTextureUploadState(GLenum unit) {
        glGetIntegerv(GL_ACTIVE_TEXTURE, &active_texture_);
        glGetIntegerv(GL_UNPACK_ALIGNMENT, &unpack_alignment_);
        glActiveTexture(unit);
        glGetIntegerv(GL_TEXTURE_BINDING_2D, &texture_binding_);
    }
    ~HudTextureUploadState() {
        glBindTexture(GL_TEXTURE_2D, static_cast<GLuint>(texture_binding_));
        glPixelStorei(GL_UNPACK_ALIGNMENT, unpack_alignment_);
        glActiveTexture(static_cast<GLenum>(active_texture_));
    }
    HudTextureUploadState(const HudTextureUploadState&) = delete;
    HudTextureUploadState& operator=(const HudTextureUploadState&) = delete;
private:
    GLint active_texture_ = GL_TEXTURE0;
    GLint texture_binding_ = 0;
    GLint unpack_alignment_ = 4;
};

const char* kVertexShader =
    "attribute vec2 a_position; attribute vec2 a_uv; attribute vec4 a_color;"
    "attribute float a_depth; attribute vec2 a_glint_uv;"
    "uniform vec4 u_screen; varying vec2 v_uv; varying vec4 v_color;"
    "varying vec4 v_proj; varying vec2 v_glint_uv;"
    "void main(){ vec2 p=a_position*u_screen.z;"
    "vec4 clip=vec4(p.x/u_screen.x*2.0-1.0,1.0-p.y/u_screen.y*2.0,a_depth*2.0-1.0,1.0);"
    "gl_Position=clip; v_uv=a_uv; v_color=a_color;"
    "v_proj=vec4(clip.xy*0.5+0.5,clip.zw); v_glint_uv=a_glint_uv; }";

const char* kFragmentShader =
    "#ifdef GL_FRAGMENT_PRECISION_HIGH\nprecision highp float;\n#else\nprecision mediump float;\n#endif\n"
    "uniform sampler2D u_atlas; uniform sampler2D u_glint;"
    "uniform vec4 u_portal[3]; uniform vec4 u_screen;"
    "varying vec2 v_uv; varying vec4 v_color; varying vec4 v_proj; varying vec2 v_glint_uv;"
    "vec3 portal_sample(vec4 r,vec4 p){ vec2 st=fract(p.xy/p.w);"
    "return texture2D(u_atlas,r.xy+st*r.zw).rgb;}"
    "vec4 portal_layer(vec4 p,float layer){"
    "float a=radians((layer*layer*4321.0+layer*9.0)*2.0); float c=cos(a); float s=sin(a);"
    "float k=(4.5-layer/4.0)*2.0;"
    "vec4 v=vec4(k*(c*p.x-s*p.y),k*(s*p.x+c*p.y),p.z,p.w);"
    "v=vec4(v.x+17.0/layer*v.w,v.y+(2.0+layer/1.5)*(u_portal[2].x*1.5)*v.w,v.z,v.w);"
    "return vec4(0.5*v.x+0.25*v.w,0.5*v.y+0.25*v.w,v.z,v.w);}"
    "void main(){"
    "if(v_uv.x>=2.0){ float mask=texture2D(u_atlas,v_uv-vec2(2.0,0.0)).a;"
    "if(mask<0.1) discard; vec4 g=u_screen.w*texture2D(u_glint,v_glint_uv);"
    "gl_FragColor=vec4(g.rgb*g.rgb,mask); return;}"
    "vec4 c=texture2D(u_atlas,v_uv)*v_color; if(c.a<0.004) discard; gl_FragColor=c; }";

const char* kCrosshairShader =
    "precision mediump float; uniform sampler2D u_atlas; varying vec2 v_uv;"
    "varying vec4 v_color; void main(){ vec4 c=texture2D(u_atlas,v_uv)*v_color;"
    "if(c.a==0.0) discard; gl_FragColor=c; }";

const char* kPortalShader =
    "#ifdef GL_FRAGMENT_PRECISION_HIGH\nprecision highp float;\n#else\nprecision mediump float;\n#endif\n"
    "uniform sampler2D u_atlas; uniform vec4 u_portal[3];"
    "varying vec4 v_proj;"
    "vec3 sample_rect(vec4 r,vec4 p){return texture2D(u_atlas,r.xy+fract(p.xy/p.w)*r.zw).rgb;}"
    "vec4 layer_pos(vec4 p,float n){float a=radians((n*n*4321.0+n*9.0)*2.0);"
    "float c=cos(a),s=sin(a),k=(4.5-n/4.0)*2.0;"
    "vec4 v=vec4(k*(c*p.x-s*p.y),k*(s*p.x+c*p.y),p.z,p.w);"
    "v=vec4(v.x+17.0/n*v.w,v.y+(2.0+n/1.5)*(u_portal[2].x*1.5)*v.w,v.z,v.w);"
    "return vec4(0.5*v.x+0.25*v.w,0.5*v.y+0.25*v.w,v.z,v.w);}"
    "void main(){vec3 c=sample_rect(u_portal[0],v_proj)*vec3(0.022087,0.098399,0.110818);"
    "c+=sample_rect(u_portal[1],layer_pos(v_proj,1.0))*vec3(0.022087,0.098399,0.110818);"
    "c+=sample_rect(u_portal[1],layer_pos(v_proj,2.0))*vec3(0.011892,0.095924,0.089485);"
    "c+=sample_rect(u_portal[1],layer_pos(v_proj,3.0))*vec3(0.027636,0.101689,0.100326);"
    "c+=sample_rect(u_portal[1],layer_pos(v_proj,4.0))*vec3(0.046564,0.109883,0.114838);"
    "c+=sample_rect(u_portal[1],layer_pos(v_proj,5.0))*vec3(0.064901,0.117696,0.097189);"
    "c+=sample_rect(u_portal[1],layer_pos(v_proj,6.0))*vec3(0.063761,0.086895,0.123646);"
    "c+=sample_rect(u_portal[1],layer_pos(v_proj,7.0))*vec3(0.084817,0.111994,0.166380);"
    "c+=sample_rect(u_portal[1],layer_pos(v_proj,8.0))*vec3(0.097489,0.154120,0.091064);"
    "c+=sample_rect(u_portal[1],layer_pos(v_proj,9.0))*vec3(0.106152,0.131144,0.195191);"
    "c+=sample_rect(u_portal[1],layer_pos(v_proj,10.0))*vec3(0.097721,0.110188,0.187229);"
    "c+=sample_rect(u_portal[1],layer_pos(v_proj,11.0))*vec3(0.133516,0.138278,0.148582);"
    "c+=sample_rect(u_portal[1],layer_pos(v_proj,12.0))*vec3(0.070006,0.243332,0.235792);"
    "c+=sample_rect(u_portal[1],layer_pos(v_proj,13.0))*vec3(0.196766,0.142899,0.214696);"
    "c+=sample_rect(u_portal[1],layer_pos(v_proj,14.0))*vec3(0.047281,0.315338,0.321970);"
    "c+=sample_rect(u_portal[1],layer_pos(v_proj,15.0))*vec3(0.204675,0.390010,0.302066);"
    "gl_FragColor=vec4(c,1.0);}";

const char* kScreenVertexShader =
    "#if SCREEN_HIGHP\n#define SCREEN_VARYING_PRECISION highp\n#else\n#define SCREEN_VARYING_PRECISION mediump\n#endif\n"
    "attribute vec2 a_position; attribute vec2 a_uv; attribute vec4 a_rect; attribute vec4 a_color;"
    "uniform vec2 u_atlas_size; varying SCREEN_VARYING_PRECISION vec2 v_uv; varying SCREEN_VARYING_PRECISION vec4 v_rect;"
    "varying SCREEN_VARYING_PRECISION vec4 v_color; varying SCREEN_VARYING_PRECISION vec4 v_edges;"
    "void main(){ gl_Position=vec4(a_position,0.0,1.0); v_uv=a_uv; v_rect=a_rect;"
    "v_color=a_color; vec2 half_texel=0.5/u_atlas_size;"
    "v_edges=vec4(a_rect.xy+half_texel,a_rect.zw-half_texel); }";

const char* kScreenFragmentShader =
    "#if SCREEN_HIGHP\nprecision highp float;\n#define SCREEN_VARYING_PRECISION highp\n#else\nprecision mediump float;\n#define SCREEN_VARYING_PRECISION mediump\n#endif\n"
    "uniform sampler2D u_atlas; uniform float u_clamp; uniform float u_vignette;"
    "varying SCREEN_VARYING_PRECISION vec2 v_uv; varying SCREEN_VARYING_PRECISION vec4 v_rect;"
    "varying SCREEN_VARYING_PRECISION vec4 v_color; varying SCREEN_VARYING_PRECISION vec4 v_edges;"
    "void main(){ vec2 f=v_uv; if(u_clamp>0.5) f=clamp(f,0.0,1.0); else f=fract(f);"
    "vec2 uv=v_rect.xy+f*(v_rect.zw-v_rect.xy);"
    "if(u_clamp>0.5) uv=clamp(uv,v_edges.xy,v_edges.zw);"
    "vec4 c=texture2D(u_atlas,uv)*v_color;"
    "if(u_vignette>0.5){ gl_FragColor=vec4(c.rgb,1.0); return; }"
    "if(c.a<=0.0) discard; gl_FragColor=c; }";

GLuint compile_shader(GLenum type, const char* source, std::string* error) {
    GLuint shader = glCreateShader(type);
    if (!shader) { *error = "glCreateShader failed"; return 0; }
    glShaderSource(shader, 1, &source, nullptr);
    glCompileShader(shader);
    GLint ok = GL_FALSE;
    glGetShaderiv(shader, GL_COMPILE_STATUS, &ok);
    if (ok != GL_TRUE) {
        GLint length = 0; glGetShaderiv(shader, GL_INFO_LOG_LENGTH, &length);
        std::string log(static_cast<std::size_t>(std::max(1, length)), '\0');
        glGetShaderInfoLog(shader, length, nullptr, &log[0]);
        *error = "HUD shader compile failed: " + log;
        glDeleteShader(shader); return 0;
    }
    return shader;
}

} // namespace

Gles2HudRenderer::~Gles2HudRenderer() { release(); }

bool Gles2HudRenderer::upload_patches(const Gles2HudPatch* patches, std::size_t patch_count) {
    if (!bind_or_check_owner_thread("upload_patches")) return false;
    if (!atlas_texture_ || atlas_width_ <= 0 || atlas_height_ <= 0 || (patch_count && !patches)) {
        error_ = "HUD atlas patch upload requires an initialized atlas and valid patch array";
        return false;
    }
    // Validate the complete patch list before the first texture write. A bad
    // final patch must not leave earlier glyph/animation rectangles committed.
    for (std::size_t i = 0; i < patch_count; ++i) {
        const Gles2HudPatch& patch = patches[i];
        if (!patch.rgba || patch.width == 0 || patch.height == 0 ||
            patch.x > static_cast<std::uint32_t>(atlas_width_) ||
            patch.y > static_cast<std::uint32_t>(atlas_height_) ||
            patch.width > static_cast<std::uint32_t>(atlas_width_) - patch.x ||
            patch.height > static_cast<std::uint32_t>(atlas_height_) - patch.y) {
            error_ = "HUD glyph/animation patch is outside the shared atlas";
            return false;
        }
    }
    if (patch_count == 0) { error_.clear(); return true; }
    HudTextureUploadState upload_state(GL_TEXTURE0);
    clear_gl_errors();
    glBindTexture(GL_TEXTURE_2D, atlas_texture_);
    glPixelStorei(GL_UNPACK_ALIGNMENT, 1);
    for (std::size_t i = 0; i < patch_count; ++i) {
        const Gles2HudPatch& patch = patches[i];
        glTexSubImage2D(GL_TEXTURE_2D, 0, static_cast<GLint>(patch.x), static_cast<GLint>(patch.y),
                        static_cast<GLsizei>(patch.width), static_cast<GLsizei>(patch.height),
                        GL_RGBA, GL_UNSIGNED_BYTE, patch.rgba);
    }
    if (glGetError() != GL_NO_ERROR) {
        error_ = "HUD glyph/animation atlas patch upload failed";
        return false;
    }
    error_.clear();
    return true;
}

bool Gles2HudRenderer::bind_or_check_owner_thread(const char* operation) {
    const std::thread::id current = std::this_thread::get_id();
    if (!owner_thread_set_) {
        owner_thread_ = current;
        owner_thread_set_ = true;
        return true;
    }
    if (owner_thread_ == current) return true;
    error_ = std::string(operation ? operation : "GLES2 HUD operation") +
        " must run on the EGL context owner thread";
    return false;
}

bool Gles2HudRenderer::check_owner_thread(const char* operation) {
    if (!owner_thread_set_) {
        error_ = std::string(operation ? operation : "GLES2 HUD operation") +
            " requires initialize() on the EGL context owner thread";
        return false;
    }
    return bind_or_check_owner_thread(operation);
}

bool Gles2HudRenderer::create_program() {
    GLuint vs = compile_shader(GL_VERTEX_SHADER, kVertexShader, &error_);
    if (!vs) return false;
    GLuint fs = compile_shader(GL_FRAGMENT_SHADER, kFragmentShader, &error_);
    if (!fs) { glDeleteShader(vs); return false; }
    clear_gl_errors();
    program_ = glCreateProgram();
    if (!program_) {
        glDeleteShader(vs); glDeleteShader(fs);
        error_ = "Could not allocate GLES2 HUD program";
        return false;
    }
    glAttachShader(program_, vs); glAttachShader(program_, fs);
    glBindAttribLocation(program_, 0, "a_position");
    glBindAttribLocation(program_, 1, "a_uv");
    glBindAttribLocation(program_, 2, "a_color");
    glBindAttribLocation(program_, 3, "a_depth");
    glBindAttribLocation(program_, 4, "a_glint_uv");
    glLinkProgram(program_);
    glDeleteShader(vs); glDeleteShader(fs);
    GLint linked = GL_FALSE; glGetProgramiv(program_, GL_LINK_STATUS, &linked);
    if (linked != GL_TRUE) {
        GLint length = 0; glGetProgramiv(program_, GL_INFO_LOG_LENGTH, &length);
        std::string log(static_cast<std::size_t>(std::max(1, length)), '\0');
        glGetProgramInfoLog(program_, length, nullptr, &log[0]);
        error_ = "HUD program link failed: " + log; return false;
    }
    position_ = glGetAttribLocation(program_, "a_position");
    uv_ = glGetAttribLocation(program_, "a_uv");
    color_ = glGetAttribLocation(program_, "a_color");
    depth_ = glGetAttribLocation(program_, "a_depth");
    glint_uv_ = glGetAttribLocation(program_, "a_glint_uv");
    screen_ = glGetUniformLocation(program_, "u_screen");
    atlas_sampler_ = glGetUniformLocation(program_, "u_atlas");
    glint_sampler_ = glGetUniformLocation(program_, "u_glint");
    portal_ = glGetUniformLocation(program_, "u_portal");
    if (position_ < 0 || uv_ < 0 || color_ < 0 || depth_ < 0 || glint_uv_ < 0 ||
        screen_ < 0 || atlas_sampler_ < 0 || glint_sampler_ < 0) {
        error_ = "HUD shader attributes or uniforms are unavailable"; return false;
    }
    GLuint cvs = compile_shader(GL_VERTEX_SHADER, kVertexShader, &error_);
    GLuint cfs = compile_shader(GL_FRAGMENT_SHADER, kCrosshairShader, &error_);
    if (!cvs || !cfs) { if (cvs) glDeleteShader(cvs); if (cfs) glDeleteShader(cfs); return false; }
    clear_gl_errors();
    crosshair_program_ = glCreateProgram();
    if (!crosshair_program_) {
        glDeleteShader(cvs); glDeleteShader(cfs);
        error_ = "Could not allocate GLES2 HUD crosshair program";
        return false;
    }
    glAttachShader(crosshair_program_, cvs); glAttachShader(crosshair_program_, cfs);
    glBindAttribLocation(crosshair_program_, 0, "a_position");
    glBindAttribLocation(crosshair_program_, 1, "a_uv");
    glBindAttribLocation(crosshair_program_, 2, "a_color");
    glBindAttribLocation(crosshair_program_, 3, "a_depth");
    glBindAttribLocation(crosshair_program_, 4, "a_glint_uv");
    glLinkProgram(crosshair_program_);
    glDeleteShader(cvs); glDeleteShader(cfs);
    GLint crosshair_linked = GL_FALSE; glGetProgramiv(crosshair_program_, GL_LINK_STATUS, &crosshair_linked);
    if (crosshair_linked != GL_TRUE) {
        GLint length = 0; glGetProgramiv(crosshair_program_, GL_INFO_LOG_LENGTH, &length);
        std::string log(static_cast<std::size_t>(std::max(1, length)), '\0');
        glGetProgramInfoLog(crosshair_program_, length, nullptr, &log[0]);
        error_ = "HUD crosshair program link failed: " + log; return false;
    }
    crosshair_screen_ = glGetUniformLocation(crosshair_program_, "u_screen");
    crosshair_atlas_sampler_ = glGetUniformLocation(crosshair_program_, "u_atlas");
    if (crosshair_screen_ < 0 || crosshair_atlas_sampler_ < 0) {
        error_ = "HUD crosshair shader uniforms are unavailable"; return false;
    }
    GLuint pvs = compile_shader(GL_VERTEX_SHADER, kVertexShader, &error_);
    GLuint pfs = compile_shader(GL_FRAGMENT_SHADER, kPortalShader, &error_);
    if (!pvs || !pfs) { if (pvs) glDeleteShader(pvs); if (pfs) glDeleteShader(pfs); return false; }
    clear_gl_errors();
    portal_program_ = glCreateProgram();
    if (!portal_program_) {
        glDeleteShader(pvs); glDeleteShader(pfs);
        error_ = "Could not allocate GLES2 end portal program";
        return false;
    }
    glAttachShader(portal_program_, pvs); glAttachShader(portal_program_, pfs);
    glBindAttribLocation(portal_program_, 0, "a_position");
    glBindAttribLocation(portal_program_, 1, "a_uv");
    glBindAttribLocation(portal_program_, 2, "a_color");
    glBindAttribLocation(portal_program_, 3, "a_depth");
    glBindAttribLocation(portal_program_, 4, "a_glint_uv");
    glLinkProgram(portal_program_);
    glDeleteShader(pvs); glDeleteShader(pfs);
    GLint portal_linked = GL_FALSE; glGetProgramiv(portal_program_, GL_LINK_STATUS, &portal_linked);
    if (portal_linked != GL_TRUE) {
        GLint length = 0; glGetProgramiv(portal_program_, GL_INFO_LOG_LENGTH, &length);
        std::string log(static_cast<std::size_t>(std::max(1, length)), '\0');
        glGetProgramInfoLog(portal_program_, length, nullptr, &log[0]);
        error_ = "End portal shader link failed: " + log; return false;
    }
    portal_screen_ = glGetUniformLocation(portal_program_, "u_screen");
    portal_atlas_sampler_ = glGetUniformLocation(portal_program_, "u_atlas");
    portal_uniform_ = glGetUniformLocation(portal_program_, "u_portal");
    if (portal_screen_ < 0 || portal_atlas_sampler_ < 0 || portal_uniform_ < 0) {
        error_ = "End portal shader uniforms are unavailable"; return false;
    }
    GLint highp_range[2] = {0, 0};
    GLint highp_precision = 0;
    glGetShaderPrecisionFormat(GL_FRAGMENT_SHADER, GL_HIGH_FLOAT, highp_range, &highp_precision);
    screen_fragment_highp_ = highp_precision > 0;
    const std::string precision_define = screen_fragment_highp_
        ? "#define SCREEN_HIGHP 1\n" : "#define SCREEN_HIGHP 0\n";
    const std::string screen_vertex_source = precision_define + kScreenVertexShader;
    const std::string screen_fragment_source = precision_define + kScreenFragmentShader;
    GLuint svs = compile_shader(GL_VERTEX_SHADER, screen_vertex_source.c_str(), &error_);
    GLuint sfs = compile_shader(GL_FRAGMENT_SHADER, screen_fragment_source.c_str(), &error_);
    if (!svs || !sfs) {
        if (svs) glDeleteShader(svs);
        if (sfs) glDeleteShader(sfs);
        return false;
    }
    clear_gl_errors();
    screen_program_ = glCreateProgram();
    if (!screen_program_) {
        glDeleteShader(svs); glDeleteShader(sfs);
        error_ = "Could not allocate GLES2 screen-effects program";
        return false;
    }
    glAttachShader(screen_program_, svs); glAttachShader(screen_program_, sfs);
    glBindAttribLocation(screen_program_, 0, "a_position");
    glBindAttribLocation(screen_program_, 1, "a_uv");
    glBindAttribLocation(screen_program_, 2, "a_rect");
    glBindAttribLocation(screen_program_, 3, "a_color");
    glLinkProgram(screen_program_);
    glDeleteShader(svs); glDeleteShader(sfs);
    GLint screen_linked = GL_FALSE;
    glGetProgramiv(screen_program_, GL_LINK_STATUS, &screen_linked);
    if (screen_linked != GL_TRUE) {
        GLint length = 0; glGetProgramiv(screen_program_, GL_INFO_LOG_LENGTH, &length);
        std::string log(static_cast<std::size_t>(std::max(1, length)), '\0');
        glGetProgramInfoLog(screen_program_, length, nullptr, &log[0]);
        error_ = "Screen-effects shader link failed: " + log;
        return false;
    }
    screen_atlas_sampler_ = glGetUniformLocation(screen_program_, "u_atlas");
    screen_atlas_size_ = glGetUniformLocation(screen_program_, "u_atlas_size");
    screen_clamp_ = glGetUniformLocation(screen_program_, "u_clamp");
    screen_vignette_ = glGetUniformLocation(screen_program_, "u_vignette");
    if (screen_atlas_sampler_ < 0 || screen_atlas_size_ < 0 ||
        screen_clamp_ < 0 || screen_vignette_ < 0) {
        error_ = "Screen-effects shader uniforms are unavailable";
        return false;
    }
    return true;
}

bool Gles2HudRenderer::upload_texture(GLuint* texture, const std::uint8_t* pixels,
                                     int width, int height, GLint wrap, GLint filter) {
    if (!pixels || width <= 0 || height <= 0) { error_ = "Invalid HUD texture data"; return false; }
    GLint maximum = 0; glGetIntegerv(GL_MAX_TEXTURE_SIZE, &maximum);
    if (width > maximum || height > maximum) { error_ = "HUD texture exceeds GL_MAX_TEXTURE_SIZE"; return false; }
    HudTextureUploadState upload_state(GL_TEXTURE0);
    clear_gl_errors();
    glGenTextures(1, texture);
    if (!*texture) { error_ = "Could not allocate HUD texture"; return false; }
    glBindTexture(GL_TEXTURE_2D, *texture);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, filter);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, filter);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, wrap);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, wrap);
    glPixelStorei(GL_UNPACK_ALIGNMENT, 1);
    glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA, width, height, 0, GL_RGBA, GL_UNSIGNED_BYTE, pixels);
    if (glGetError() != GL_NO_ERROR) { error_ = "HUD texture upload failed"; return false; }
    return true;
}

bool Gles2HudRenderer::initialize(const std::uint8_t* atlas_rgba, int atlas_width, int atlas_height,
                                  const std::uint8_t* glint_rgba, int glint_width, int glint_height,
                                   const std::uint8_t* glint_armor_rgba, int glint_armor_width, int glint_armor_height) {
    if (!bind_or_check_owner_thread("initialize")) return false;
    if (program_ || crosshair_program_ || portal_program_ || screen_program_ || vertex_buffer_ || screen_vertex_buffer_ || atlas_texture_ || glint_texture_ || glint_armor_texture_) { error_ = "HUD renderer already initialized"; return false; }
    // release() clears stale diagnostics after a successful teardown. Preserve
    // the initialization failure that caused this rollback for the caller.
    const auto fail_after_cleanup = [this]() {
        const std::string failure = error_;
        release();
        error_ = failure;
        return false;
    };
    if (!create_program()) return fail_after_cleanup();
    if (!upload_texture(&atlas_texture_, atlas_rgba, atlas_width, atlas_height, GL_CLAMP_TO_EDGE, GL_NEAREST) ||
        !upload_texture(&glint_texture_, glint_rgba, glint_width, glint_height, GL_REPEAT, GL_LINEAR) ||
        !upload_texture(&glint_armor_texture_, glint_armor_rgba, glint_armor_width, glint_armor_height, GL_REPEAT, GL_LINEAR)) {
        return fail_after_cleanup();
    }
    clear_gl_errors();
    glGenBuffers(1, &vertex_buffer_);
    glGenBuffers(1, &screen_vertex_buffer_);
    if (!vertex_buffer_ || !screen_vertex_buffer_) { error_ = "Could not allocate HUD/screen vertex buffers"; return fail_after_cleanup(); }
    {
        HudArrayBufferState array_buffer_state;
        glBindBuffer(GL_ARRAY_BUFFER, screen_vertex_buffer_);
        glBufferData(GL_ARRAY_BUFFER, static_cast<GLsizeiptr>(256u * sizeof(Gles2ScreenQuad)), nullptr, GL_STREAM_DRAW);
        if (glGetError() != GL_NO_ERROR) {
            error_ = "Could not allocate the bounded GLES2 screen-effects vertex buffer";
            return fail_after_cleanup();
        }
    }
    atlas_width_ = atlas_width; atlas_height_ = atlas_height;
    error_.clear(); return true;
}

bool Gles2HudRenderer::draw(const Gles2HudFrame& frame, int framebuffer_width, int framebuffer_height) {
    if (!check_owner_thread("draw")) return false;
    if (!program_ || !crosshair_program_ || !portal_program_ || !vertex_buffer_ || !atlas_texture_ || !glint_texture_ || !glint_armor_texture_) {
        error_ = "HUD renderer is not initialized"; return false;
    }
    if (framebuffer_width <= 0 || framebuffer_height <= 0 || !std::isfinite(frame.scale) ||
        !std::isfinite(frame.gui_width) || !std::isfinite(frame.gui_height) ||
        !std::isfinite(frame.glint_alpha) || frame.gui_width <= 0.0f || frame.gui_height <= 0.0f || frame.scale <= 0.0f || (frame.vertex_count && !frame.vertices) ||
        (frame.run_count && !frame.runs) || (frame.patch_count && !frame.patches)) {
        error_ = "Invalid HUD frame"; return false;
    }
    for (float value : frame.end_portal) {
        if (!std::isfinite(value)) {
            error_ = "HUD portal uniforms must contain only finite values";
            return false;
        }
    }
    for (std::size_t i = 0; i < frame.vertex_count; ++i) {
        const Gles2HudVertex& vertex = frame.vertices[i];
        if (!std::isfinite(vertex.position[0]) || !std::isfinite(vertex.position[1]) ||
            !std::isfinite(vertex.uv[0]) || !std::isfinite(vertex.uv[1]) ||
            !std::isfinite(vertex.depth) || !std::isfinite(vertex.glint_uv[0]) ||
            !std::isfinite(vertex.glint_uv[1]) || !std::isfinite(vertex.text)) {
            error_ = "HUD vertex data must contain only finite values";
            return false;
        }
    }
    if (!gles2_hud_runs_cover_vertices(frame.runs, frame.run_count, frame.vertex_count)) {
        error_ = "HUD draw runs must be ordered, non-overlapping and cover the complete vertex stream";
        return false;
    }
    // Validate the complete draw list before touching GL state. A malformed
    // late run must not leave vertex attributes, depth or blending enabled.
    for (std::size_t i = 0; i < frame.run_count; ++i) {
        const Gles2HudRun& run = frame.runs[i];
        if (run.first_vertex > frame.vertex_count ||
            run.vertex_count > frame.vertex_count - run.first_vertex ||
            run.vertex_count > static_cast<std::uint32_t>(std::numeric_limits<GLsizei>::max())) {
            error_ = "HUD draw run exceeds vertex buffer"; return false;
        }
        if (run.first_vertex % 3 != 0 || run.vertex_count % 3 != 0) {
            error_ = "HUD triangle draw run is not aligned to complete triangles"; return false;
        }
        if (run.blend > 5) {
            error_ = "Unknown Horizon HUD blend mode"; return false;
        }
    }
    const std::size_t gl_sizeiptr_max =
        static_cast<std::size_t>(std::numeric_limits<GLsizeiptr>::max());
    if (frame.vertex_count > static_cast<std::size_t>(std::numeric_limits<GLsizei>::max()) ||
        frame.vertex_count > std::numeric_limits<std::size_t>::max() / sizeof(Gles2HudVertex)) {
        error_ = "HUD vertex count exceeds GLES2 draw limits"; return false;
    }
    const std::size_t bytes = frame.vertex_count * sizeof(Gles2HudVertex);
    if (bytes > gl_sizeiptr_max) {
        error_ = "HUD vertex buffer exceeds the GLES2 addressable buffer size"; return false;
    }
    // This state guard is intentionally created only after all CPU-side
    // validation succeeds; its destructor restores caller state on every GL
    // upload/draw error return as well as the successful epilogue.
    if (frame.vertex_count == 0 && frame.patch_count == 0) { error_.clear(); return true; }
    HudDrawState draw_state;
    HudArrayBufferState array_buffer_state;
    HudDrawTextureState draw_texture_state;
    clear_gl_errors();
    if (!upload_patches(frame.patches, frame.patch_count)) return false;
    if (frame.vertex_count == 0) { error_.clear(); return true; }
    glBindBuffer(GL_ARRAY_BUFFER, vertex_buffer_);
    if (glGetError() != GL_NO_ERROR) {
        error_ = "Could not bind the GLES2 HUD vertex buffer"; return false;
    }
    if (bytes > vertex_capacity_) {
        const std::size_t doubled = vertex_capacity_ > gl_sizeiptr_max / 2
            ? gl_sizeiptr_max : vertex_capacity_ * 2;
        const std::size_t requested = std::max(bytes, std::max<std::size_t>(4096, doubled));
        const std::size_t new_capacity = std::min(requested, gl_sizeiptr_max);
        glBufferData(GL_ARRAY_BUFFER, static_cast<GLsizeiptr>(new_capacity), nullptr, GL_DYNAMIC_DRAW);
        if (glGetError() != GL_NO_ERROR) {
            error_ = "Could not allocate the GLES2 HUD vertex buffer"; return false;
        }
        vertex_capacity_ = new_capacity;
    }
    glBufferSubData(GL_ARRAY_BUFFER, 0, static_cast<GLsizeiptr>(bytes), frame.vertices);
    if (glGetError() != GL_NO_ERROR) {
        error_ = "Could not upload the GLES2 HUD vertex data"; return false;
    }
    glUseProgram(program_);
    glUniform4f(screen_, static_cast<float>(framebuffer_width), static_cast<float>(framebuffer_height),
                frame.scale, frame.glint_alpha);
    glUniform4fv(portal_, 3, frame.end_portal);
    glActiveTexture(GL_TEXTURE0); glBindTexture(GL_TEXTURE_2D, atlas_texture_);
    glUniform1i(atlas_sampler_, 0);
    glActiveTexture(GL_TEXTURE1); glBindTexture(GL_TEXTURE_2D, glint_texture_);
    glUniform1i(glint_sampler_, 1);
    glEnableVertexAttribArray(static_cast<GLuint>(position_));
    glEnableVertexAttribArray(static_cast<GLuint>(uv_));
    glEnableVertexAttribArray(static_cast<GLuint>(color_));
    glEnableVertexAttribArray(static_cast<GLuint>(depth_));
    glEnableVertexAttribArray(static_cast<GLuint>(glint_uv_));
    const GLsizei stride = static_cast<GLsizei>(sizeof(Gles2HudVertex));
    glVertexAttribPointer(position_, 2, GL_FLOAT, GL_FALSE, stride, reinterpret_cast<const void*>(offsetof(Gles2HudVertex, position)));
    glVertexAttribPointer(uv_, 2, GL_FLOAT, GL_FALSE, stride, reinterpret_cast<const void*>(offsetof(Gles2HudVertex, uv)));
    glVertexAttribPointer(color_, 4, GL_UNSIGNED_BYTE, GL_TRUE, stride, reinterpret_cast<const void*>(offsetof(Gles2HudVertex, color)));
    glVertexAttribPointer(depth_, 1, GL_FLOAT, GL_FALSE, stride, reinterpret_cast<const void*>(offsetof(Gles2HudVertex, depth)));
    glVertexAttribPointer(glint_uv_, 2, GL_FLOAT, GL_FALSE, stride, reinterpret_cast<const void*>(offsetof(Gles2HudVertex, glint_uv)));

    glViewport(0, 0, framebuffer_width, framebuffer_height);
    for (std::size_t i = 0; i < frame.run_count; ++i) {
        const Gles2HudRun& run = frame.runs[i];
        if (run.vertex_count == 0) continue;
        // The complete run list was validated before any GL mutation.
        // Do not introduce a late return after binding the HUD program/buffers.
        // The HUD owns a 2D overlay pass; clear inherited state before runs.
        glDisable(GL_SCISSOR_TEST);
        glDisable(GL_STENCIL_TEST);
        glDisable(GL_CULL_FACE);
        glDisable(GL_POLYGON_OFFSET_FILL);
        glColorMask(GL_TRUE, GL_TRUE, GL_TRUE, GL_TRUE);
        glDisable(GL_DEPTH_TEST);
        glDepthMask(GL_FALSE);
        glEnable(GL_BLEND);
        glBlendEquation(GL_FUNC_ADD);
        if (run.blend == 5) {
            glUseProgram(portal_program_);
            glUniform4f(portal_screen_, static_cast<float>(framebuffer_width), static_cast<float>(framebuffer_height),
                        frame.scale, frame.glint_alpha);
            glUniform4fv(portal_uniform_, 3, frame.end_portal);
            glActiveTexture(GL_TEXTURE0); glBindTexture(GL_TEXTURE_2D, atlas_texture_);
            glUniform1i(portal_atlas_sampler_, 0);
        } else if (run.blend == 1) {
            glUseProgram(crosshair_program_);
            glUniform4f(crosshair_screen_, static_cast<float>(framebuffer_width), static_cast<float>(framebuffer_height),
                        frame.scale, frame.glint_alpha);
            glActiveTexture(GL_TEXTURE0); glBindTexture(GL_TEXTURE_2D, atlas_texture_);
            glUniform1i(crosshair_atlas_sampler_, 0);
        } else {
            glUseProgram(program_);
            glUniform4f(screen_, static_cast<float>(framebuffer_width), static_cast<float>(framebuffer_height),
                        frame.scale, frame.glint_alpha);
            glUniform4fv(portal_, 3, frame.end_portal);
            glActiveTexture(GL_TEXTURE0); glBindTexture(GL_TEXTURE_2D, atlas_texture_);
            glUniform1i(atlas_sampler_, 0);
            glActiveTexture(GL_TEXTURE1); glBindTexture(GL_TEXTURE_2D, glint_texture_);
            glUniform1i(glint_sampler_, 1);
        }
        switch (run.blend) {
            case 1: glBlendFuncSeparate(GL_ONE_MINUS_DST_COLOR, GL_ONE_MINUS_SRC_COLOR, GL_ONE, GL_ZERO); break;
            case 2: glBlendFuncSeparate(GL_ONE, GL_ONE, GL_ONE, GL_ONE); break;
            case 3: {
                const std::uint32_t top = std::min(run.scissor[1], static_cast<std::uint32_t>(framebuffer_height));
                const std::uint32_t left = std::min(run.scissor[0], static_cast<std::uint32_t>(framebuffer_width));
                const std::uint32_t width = std::min(run.scissor[2], static_cast<std::uint32_t>(framebuffer_width) - left);
                const std::uint32_t height = std::min(run.scissor[3], static_cast<std::uint32_t>(framebuffer_height) - top);
                if (width == 0 || height == 0) continue;
                const GLint sx = static_cast<GLint>(left);
                const GLint sy = framebuffer_height - static_cast<GLint>(top + height);
                glEnable(GL_SCISSOR_TEST);
                glScissor(sx, sy, static_cast<GLsizei>(width), static_cast<GLsizei>(height));
                glEnable(GL_DEPTH_TEST); glDepthFunc(GL_LEQUAL); glDepthMask(GL_TRUE);
                glClearDepthf(1.0f); glClear(GL_DEPTH_BUFFER_BIT);
                glBlendFuncSeparate(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA, GL_ONE, GL_ONE_MINUS_SRC_ALPHA);
                break;
            }
            case 4: glBlendFuncSeparate(GL_ZERO, GL_ONE_MINUS_SRC_COLOR, GL_ZERO, GL_ONE); break;
            case 5: glDisable(GL_BLEND); break;
            case 0: glBlendFuncSeparate(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA, GL_ONE, GL_ONE_MINUS_SRC_ALPHA); break;
            default:
                // A malformed run must not leak HUD GL state into the next
                // world frame. The normal epilogue is bypassed on this path.
                glDisable(GL_SCISSOR_TEST);
                glDisable(GL_DEPTH_TEST);
                glDepthMask(GL_TRUE);
                glDisable(GL_BLEND);
                glActiveTexture(GL_TEXTURE1);
                glBindTexture(GL_TEXTURE_2D, 0);
                glActiveTexture(GL_TEXTURE0);
                glBindTexture(GL_TEXTURE_2D, 0);
                glUseProgram(0);
                glDisableVertexAttribArray(static_cast<GLuint>(position_));
                glDisableVertexAttribArray(static_cast<GLuint>(uv_));
                glDisableVertexAttribArray(static_cast<GLuint>(color_));
                glDisableVertexAttribArray(static_cast<GLuint>(depth_));
                glDisableVertexAttribArray(static_cast<GLuint>(glint_uv_));
                error_ = "Unknown Horizon HUD blend mode";
                return false;
        }
        glDrawArrays(GL_TRIANGLES, static_cast<GLint>(run.first_vertex), static_cast<GLsizei>(run.vertex_count));
    }
    glDisable(GL_SCISSOR_TEST);
    glDisable(GL_DEPTH_TEST);
    glDepthMask(GL_TRUE);
    glDisable(GL_BLEND);
    glActiveTexture(GL_TEXTURE1);
    glBindTexture(GL_TEXTURE_2D, 0);
    glActiveTexture(GL_TEXTURE0);
    glBindTexture(GL_TEXTURE_2D, 0);
    glUseProgram(0);
    glDisableVertexAttribArray(static_cast<GLuint>(position_));
    glDisableVertexAttribArray(static_cast<GLuint>(uv_));
    glDisableVertexAttribArray(static_cast<GLuint>(color_));
    glDisableVertexAttribArray(static_cast<GLuint>(depth_));
    glDisableVertexAttribArray(static_cast<GLuint>(glint_uv_));
    if (glGetError() != GL_NO_ERROR) { error_ = "GLES2 HUD draw failed"; return false; }
    error_.clear(); return true;
}

bool Gles2HudRenderer::supports_screen_quads(int atlas_width, int atlas_height) const {
    return screen_program_ != 0 && screen_vertex_buffer_ != 0 && atlas_texture_ != 0 &&
        atlas_width > 0 && atlas_height > 0 &&
        atlas_width_ == atlas_width && atlas_height_ == atlas_height &&
        (screen_fragment_highp_ || (atlas_width <= 512 && atlas_height <= 512));
}

bool Gles2HudRenderer::draw_screen_quads(const Gles2ScreenQuad* quads,
                                         std::size_t quad_count,
                                         int framebuffer_width,
                                         int framebuffer_height) {
    if (!check_owner_thread("draw screen effects")) return false;
    if (!screen_program_ || !screen_vertex_buffer_ || !atlas_texture_ ||
        atlas_width_ <= 0 || atlas_height_ <= 0) {
        error_ = "Screen-effects renderer requires the initialized shared HudAtlas";
        return false;
    }
    if (framebuffer_width <= 0 || framebuffer_height <= 0 ||
        (quad_count && !quads) ||
        quad_count > 256u ||
        quad_count > static_cast<std::size_t>(std::numeric_limits<GLsizei>::max()) ||
        quad_count > std::numeric_limits<std::size_t>::max() / sizeof(Gles2ScreenQuad)) {
        error_ = "Invalid GLES2 screen-effects frame";
        return false;
    }
    if (quad_count == 0) { error_.clear(); return true; }
    if (!screen_fragment_highp_ && (atlas_width_ > 512 || atlas_height_ > 512)) {
        error_ = "Screen-effects sampling requires fragment highp for HudAtlas dimensions above 512px";
        return false;
    }
    const std::size_t bytes = quad_count * sizeof(Gles2ScreenQuad);
    if (bytes > static_cast<std::size_t>(std::numeric_limits<GLsizeiptr>::max())) {
        error_ = "GLES2 screen-effects vertex buffer exceeds the addressable size";
        return false;
    }
    for (std::size_t i = 0; i < quad_count; ++i) {
        const Gles2ScreenQuad& quad = quads[i];
        if (quad.blend_tag > 1 || (quad.sampling & ~std::uint32_t{3}) != 0) {
            error_ = "GLES2 screen-effects quad has an unsupported blend or sampling tag";
            return false;
        }
        for (const Gles2ScreenVertex& vertex : quad.vertices) {
            for (float value : vertex.position) {
                if (!std::isfinite(value)) { error_ = "Screen quad position is not finite"; return false; }
            }
            for (float value : vertex.uv) {
                if (!std::isfinite(value)) { error_ = "Screen quad UV is not finite"; return false; }
            }
            for (float value : vertex.rect) {
                if (!std::isfinite(value)) { error_ = "Screen quad atlas rectangle is not finite"; return false; }
            }
            for (float value : vertex.color) {
                if (!std::isfinite(value)) { error_ = "Screen quad color is not finite"; return false; }
            }
        }
        const float* rect = quad.vertices[0].rect;
        if (rect[0] < 0.0f || rect[1] < 0.0f || rect[2] > 1.00001f || rect[3] > 1.00001f ||
            rect[0] >= rect[2] || rect[1] >= rect[3]) {
            error_ = "Screen quad atlas rectangle is outside the normalized HudAtlas";
            return false;
        }
        for (const Gles2ScreenVertex& vertex : quad.vertices) {
            if (vertex.rect[0] != rect[0] || vertex.rect[1] != rect[1] ||
                vertex.rect[2] != rect[2] || vertex.rect[3] != rect[3]) {
                error_ = "Screen quad vertices disagree on their shared atlas rectangle";
                return false;
            }
        }
    }

    HudDrawState draw_state;
    HudArrayBufferState array_buffer_state;
    HudDrawTextureState draw_texture_state;
    glActiveTexture(GL_TEXTURE0);
    glBindTexture(GL_TEXTURE_2D, atlas_texture_);
    HudTextureParametersState texture_parameters_state;
    glBindBuffer(GL_ARRAY_BUFFER, screen_vertex_buffer_);
    clear_gl_errors();
    glBufferSubData(GL_ARRAY_BUFFER, 0, static_cast<GLsizeiptr>(bytes), quads);
    if (glGetError() != GL_NO_ERROR) {
        error_ = "Could not upload GLES2 screen-effects vertices";
        return false;
    }

    glUseProgram(screen_program_);
    glUniform1i(screen_atlas_sampler_, 0);
    glUniform2f(screen_atlas_size_, static_cast<float>(atlas_width_), static_cast<float>(atlas_height_));
    glViewport(0, 0, framebuffer_width, framebuffer_height);
    glDisable(GL_SCISSOR_TEST);
    glDisable(GL_STENCIL_TEST);
    glDisable(GL_CULL_FACE);
    glDisable(GL_POLYGON_OFFSET_FILL);
    glDisable(GL_DEPTH_TEST);
    glDepthMask(GL_FALSE);
    glColorMask(GL_TRUE, GL_TRUE, GL_TRUE, GL_TRUE);
    glEnable(GL_BLEND);
    glBlendEquationSeparate(GL_FUNC_ADD, GL_FUNC_ADD);
    glEnableVertexAttribArray(0);
    glEnableVertexAttribArray(1);
    glEnableVertexAttribArray(2);
    glEnableVertexAttribArray(3);

    for (std::size_t i = 0; i < quad_count; ++i) {
        const Gles2ScreenQuad& quad = quads[i];
        const std::uintptr_t base = i * sizeof(Gles2ScreenQuad);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER,
                        (quad.sampling & 1u) ? GL_LINEAR : GL_NEAREST);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER,
                        (quad.sampling & 1u) ? GL_LINEAR : GL_NEAREST);
        // Repeat is implemented in the shader with fract(), as in screen.wgsl.
        // Keep the resident atlas texture's wrap mode unchanged (NPOT-safe).
        glUniform1f(screen_clamp_, (quad.sampling & 2u) ? 1.0f : 0.0f);
        glUniform1f(screen_vignette_, quad.blend_tag == 1u ? 1.0f : 0.0f);
        if (quad.blend_tag == 1u) {
            glBlendFuncSeparate(GL_ZERO, GL_ONE_MINUS_SRC_COLOR, GL_ZERO, GL_ONE);
        } else {
            glBlendFuncSeparate(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA, GL_ONE, GL_ONE_MINUS_SRC_ALPHA);
        }
        glVertexAttribPointer(0, 2, GL_FLOAT, GL_FALSE, sizeof(Gles2ScreenVertex),
            reinterpret_cast<const void*>(base + offsetof(Gles2ScreenVertex, position)));
        glVertexAttribPointer(1, 2, GL_FLOAT, GL_FALSE, sizeof(Gles2ScreenVertex),
            reinterpret_cast<const void*>(base + offsetof(Gles2ScreenVertex, uv)));
        glVertexAttribPointer(2, 4, GL_FLOAT, GL_FALSE, sizeof(Gles2ScreenVertex),
            reinterpret_cast<const void*>(base + offsetof(Gles2ScreenVertex, rect)));
        glVertexAttribPointer(3, 4, GL_FLOAT, GL_FALSE, sizeof(Gles2ScreenVertex),
            reinterpret_cast<const void*>(base + offsetof(Gles2ScreenVertex, color)));
        glDrawArrays(GL_TRIANGLE_FAN, 0, 4);
    }
    if (glGetError() != GL_NO_ERROR) {
        error_ = "GLES2 screen-effects draw failed";
        return false;
    }
    error_.clear();
    return true;
}

void Gles2HudRenderer::release() {
    if (!owner_thread_set_) return;
    if (!check_owner_thread("release")) return;
    if (vertex_buffer_) glDeleteBuffers(1, &vertex_buffer_);
    if (screen_vertex_buffer_) glDeleteBuffers(1, &screen_vertex_buffer_);
    if (atlas_texture_) glDeleteTextures(1, &atlas_texture_);
    if (glint_texture_) glDeleteTextures(1, &glint_texture_);
    if (glint_armor_texture_) glDeleteTextures(1, &glint_armor_texture_);
    if (program_) glDeleteProgram(program_);
    if (crosshair_program_) glDeleteProgram(crosshair_program_);
    if (portal_program_) glDeleteProgram(portal_program_);
    if (screen_program_) glDeleteProgram(screen_program_);
    vertex_buffer_ = screen_vertex_buffer_ = atlas_texture_ = glint_texture_ = glint_armor_texture_ = program_ = crosshair_program_ = portal_program_ = screen_program_ = 0;
    screen_fragment_highp_ = false;
    vertex_capacity_ = 0; atlas_width_ = atlas_height_ = 0;
    error_.clear();
}
void Gles2HudRenderer::abandon_context() noexcept {
    vertex_buffer_ = screen_vertex_buffer_ = atlas_texture_ = glint_texture_ = glint_armor_texture_ = program_ = crosshair_program_ = portal_program_ = screen_program_ = 0;
    screen_fragment_highp_ = false;
    vertex_capacity_ = 0; atlas_width_ = atlas_height_ = 0;
    owner_thread_set_ = false;
    error_.clear();
}

} // namespace pavo
