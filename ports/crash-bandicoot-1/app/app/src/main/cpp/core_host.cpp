#include <jni.h>
#include <android/log.h>
#include <GLES2/gl2.h>
#include <dlfcn.h>
#include <vector>
#include <string>
#include <cstring>
#include <algorithm>
#include <atomic>
#include <cstdio>
#include <time.h>
#include <cstdarg>
#include "libretro_min.h"

#define LOGE(...) __android_log_print(ANDROID_LOG_ERROR,"Crash1Host",__VA_ARGS__)
#define LOGI(...) __android_log_print(ANDROID_LOG_INFO,"Crash1Host",__VA_ARGS__)

static JavaVM* g_vm=nullptr;
static jobject g_activity=nullptr;
static jmethodID g_audio_method=nullptr;
static void* g_core=nullptr;
static std::string g_error, g_system, g_save, g_content;
static retro_video_refresh_t cb_video=nullptr;
static retro_audio_sample_batch_t cb_audio=nullptr;
static retro_input_state_t cb_input=nullptr;
static unsigned g_w=0,g_h=0,g_tex_w=0,g_tex_h=0,g_pixel_format=RETRO_PIXEL_FORMAT_XRGB8888;
static float g_aspect=4.0f/3.0f;
static uint64_t g_frame_interval_ns=16683333ULL, g_next_frame_ns=0;
static GLenum g_format=GL_RGBA;
static std::vector<uint8_t> g_pixels;
static GLuint g_texture=0,g_program=0;
static GLint g_pos=-1,g_uv=-1,g_sampler=-1;
static std::atomic<int16_t> g_buttons[16], g_touch_buttons[16];
static bool g_initialized=false,g_core_initialized=false,g_game=false;
static void* (*p_retro_get_memory_data)(unsigned)=nullptr;
static size_t (*p_retro_get_memory_size)(unsigned)=nullptr;
static std::string g_sram_path;

#define FN(ret,name,args) static ret (*p_##name) args=nullptr
FN(void,retro_set_environment,(retro_environment_t));
FN(void,retro_set_video_refresh,(retro_video_refresh_t));
FN(void,retro_set_audio_sample,(retro_audio_sample_t));
FN(void,retro_set_audio_sample_batch,(retro_audio_sample_batch_t));
FN(void,retro_set_input_poll,(retro_input_poll_t));
FN(void,retro_set_input_state,(retro_input_state_t));
FN(void,retro_set_controller_port_device,(unsigned,unsigned));
FN(void,retro_init,(void));
FN(void,retro_deinit,(void));
FN(void,retro_get_system_info,(struct retro_system_info*));
FN(void,retro_get_system_av_info,(struct retro_system_av_info*));
FN(bool,retro_load_game,(const struct retro_game_info*));
FN(void,retro_unload_game,(void));
FN(void,retro_run,(void));
FN(size_t,retro_serialize_size,(void));
FN(bool,retro_serialize,(void*,size_t));
FN(bool,retro_unserialize,(const void*,size_t));

static void log_cb(int level,const char* fmt,...) {
    if(!fmt) return;
    int priority=ANDROID_LOG_INFO;
    if(level>=3) priority=ANDROID_LOG_ERROR;
    else if(level==2) priority=ANDROID_LOG_WARN;
    else if(level==0) priority=ANDROID_LOG_DEBUG;
    va_list args; va_start(args,fmt);
    __android_log_vprint(priority,"PCSX-ReARMed",fmt,args);
    va_end(args);
}
static bool environment(unsigned cmd,void* data) {
    switch(cmd) {
        case RETRO_ENVIRONMENT_GET_CAN_DUPE: *static_cast<bool*>(data)=true; return true;
        case RETRO_ENVIRONMENT_SET_PIXEL_FORMAT: {
            unsigned f=*static_cast<unsigned*>(data);
            if(f!=RETRO_PIXEL_FORMAT_XRGB8888 && f!=RETRO_PIXEL_FORMAT_RGB565 && f!=RETRO_PIXEL_FORMAT_0RGB1555) return false;
            g_pixel_format=f; return true;
        }
        case RETRO_ENVIRONMENT_GET_SYSTEM_DIRECTORY: *static_cast<const char**>(data)=g_system.c_str(); return true;
        case RETRO_ENVIRONMENT_GET_CONTENT_DIRECTORY: *static_cast<const char**>(data)=g_content.c_str(); return true;
        case RETRO_ENVIRONMENT_GET_SAVE_DIRECTORY: *static_cast<const char**>(data)=g_save.c_str(); return true;
        case RETRO_ENVIRONMENT_GET_VARIABLE_UPDATE: *static_cast<bool*>(data)=false; return true;
        case RETRO_ENVIRONMENT_GET_INPUT_BITMASKS: return true;
        case RETRO_ENVIRONMENT_GET_LANGUAGE: *static_cast<unsigned*>(data)=0; return true;
        case RETRO_ENVIRONMENT_GET_LOG_INTERFACE:
            static_cast<retro_log_callback*>(data)->log=log_cb; return true;
        case RETRO_ENVIRONMENT_SET_MESSAGE: return true;
        case RETRO_ENVIRONMENT_SET_PERFORMANCE_LEVEL: return true;
        case RETRO_ENVIRONMENT_SET_INPUT_DESCRIPTORS: return true;
        case RETRO_ENVIRONMENT_SET_CONTROLLER_INFO: return true;
        case RETRO_ENVIRONMENT_SET_GEOMETRY: {
            const retro_game_geometry* geo=static_cast<const retro_game_geometry*>(data);
            if(geo && geo->aspect_ratio>0.01f) g_aspect=geo->aspect_ratio;
            return true;
        }
        case RETRO_ENVIRONMENT_SET_SYSTEM_AV_INFO: {
            const retro_system_av_info* av=static_cast<const retro_system_av_info*>(data);
            if(av && av->geometry.aspect_ratio>0.01f) g_aspect=av->geometry.aspect_ratio;
            if(av && av->timing.fps>1.0) g_frame_interval_ns=(uint64_t)(1000000000.0/av->timing.fps);
            return true;
        }
        case RETRO_ENVIRONMENT_SET_SUPPORT_NO_GAME: return true;
        default: return false;
    }
}
static void video(const void* data,unsigned w,unsigned h,size_t pitch) {
    if(!data || !w || !h) return;
    g_w=w; g_h=h; g_pixels.resize((size_t)w*h*4);
    const uint8_t* src=(const uint8_t*)data;
    for(unsigned y=0;y<h;y++) {
        uint8_t* dst=&g_pixels[(size_t)y*w*4];
        for(unsigned x=0;x<w;x++) {
            unsigned r=0,g=0,b=0;
            if(g_pixel_format==RETRO_PIXEL_FORMAT_XRGB8888) {
                uint32_t p=((const uint32_t*)(src+y*pitch))[x]; r=(p>>16)&255; g=(p>>8)&255; b=p&255;
            } else {
                uint16_t p=((const uint16_t*)(src+y*pitch))[x];
                if(g_pixel_format==RETRO_PIXEL_FORMAT_RGB565) { r=((p>>11)&31)*255/31; g=((p>>5)&63)*255/63; b=(p&31)*255/31; }
                else { r=((p>>10)&31)*255/31; g=((p>>5)&31)*255/31; b=(p&31)*255/31; }
            }
            dst[x*4]=(uint8_t)r; dst[x*4+1]=(uint8_t)g; dst[x*4+2]=(uint8_t)b; dst[x*4+3]=255;
        }
    }
}
static size_t audio_batch(const int16_t* data,size_t frames) {
    if(!g_vm || !g_activity || !g_audio_method || !data || !frames) return frames;
    JNIEnv* env=nullptr; bool attached=false;
    if(g_vm->GetEnv((void**)&env,JNI_VERSION_1_6)!=JNI_OK) {
        if(g_vm->AttachCurrentThread(&env,nullptr)!=JNI_OK) return 0;
        attached=true;
    }
    jsize n=(jsize)std::min((size_t)32768,frames*2);
    jshortArray arr=env->NewShortArray(n);
    if(arr) {
        env->SetShortArrayRegion(arr,0,n,(const jshort*)data);
        env->CallVoidMethod(g_activity,g_audio_method,arr);
        env->DeleteLocalRef(arr);
    }
    if(env->ExceptionCheck()) env->ExceptionClear();
    if(attached) g_vm->DetachCurrentThread();
    return frames;
}
static void audio_sample(int16_t l,int16_t r) { int16_t s[2]={l,r}; audio_batch(s,1); }
static void input_poll() {}
static int16_t input_state(unsigned port,unsigned device,unsigned index,unsigned id) {
    if(port || device!=RETRO_DEVICE_JOYPAD) return 0;
    if(id==RETRO_DEVICE_ID_JOYPAD_MASK) {
        uint16_t m=0; for(int i=0;i<16;i++) if(g_buttons[i].load(std::memory_order_relaxed) || g_touch_buttons[i].load(std::memory_order_relaxed)) m|=(1u<<i); return (int16_t)m;
    }
    return id<16?((g_buttons[id].load(std::memory_order_relaxed) || g_touch_buttons[id].load(std::memory_order_relaxed))?1:0):0;
}
static void save_sram() {
    if(!g_game || !p_retro_get_memory_data || !p_retro_get_memory_size) return;
    void* data=p_retro_get_memory_data(0); size_t size=p_retro_get_memory_size(0);
    if(!data || !size || g_sram_path.empty()) return;
    FILE* f=fopen(g_sram_path.c_str(),"wb");
    if(f) { fwrite(data,1,size,f); fclose(f); }
}
static bool bind(const char* name,void** out) {
    *out=dlsym(g_core,name);
    if(!*out) { g_error=std::string("Falta símbolo: ")+name; return false; }
    return true;
}
static GLuint shader(GLenum type,const char* src) {
    GLuint s=glCreateShader(type); glShaderSource(s,1,&src,nullptr); glCompileShader(s);
    GLint ok=0; glGetShaderiv(s,GL_COMPILE_STATUS,&ok);
    if(!ok) { char log[1024]; glGetShaderInfoLog(s,sizeof(log),nullptr,log); LOGE("shader: %s",log); glDeleteShader(s); return 0; }
    return s;
}
static void draw(unsigned vw,unsigned vh) {
    if(!g_texture || !g_w || !g_h || !vw || !vh) return;
    glViewport(0,0,vw,vh); glClearColor(0,0,0,1); glClear(GL_COLOR_BUFFER_BIT);
    float aspect=g_aspect>0.01f?g_aspect:(float)g_w/(float)g_h, screen=(float)vw/(float)vh;
    float sx=1,sy=1;
    if(screen>aspect) sx=aspect/screen; else sy=screen/aspect;
    GLfloat vertices[]={-sx,-sy,0,1, sx,-sy,1,1, -sx,sy,0,0, sx,sy,1,0};
    glUseProgram(g_program);
    glActiveTexture(GL_TEXTURE0); glBindTexture(GL_TEXTURE_2D,g_texture);
    glUniform1i(g_sampler,0);
    glEnableVertexAttribArray(g_pos); glEnableVertexAttribArray(g_uv);
    glVertexAttribPointer(g_pos,2,GL_FLOAT,GL_FALSE,4*sizeof(float),vertices);
    glVertexAttribPointer(g_uv,2,GL_FLOAT,GL_FALSE,4*sizeof(float),vertices+2);
    glDrawArrays(GL_TRIANGLE_STRIP,0,4);
    glDisableVertexAttribArray(g_pos); glDisableVertexAttribArray(g_uv);
}
extern "C" JNIEXPORT jint JNICALL JNI_OnLoad(JavaVM* vm,void*) {
    g_vm=vm;
    for(int i=0;i<16;i++) { g_buttons[i].store(0,std::memory_order_relaxed); g_touch_buttons[i].store(0,std::memory_order_relaxed); }
    return JNI_VERSION_1_6;
}

extern "C" JNIEXPORT void JNICALL
Java_com_ale5is_crash1_NativeCore_setActivity(JNIEnv* env,jclass,jobject activity) {
    if(g_activity) env->DeleteGlobalRef(g_activity);
    g_activity=activity?env->NewGlobalRef(activity):nullptr;
    g_audio_method=nullptr;
    if(g_activity) { jclass cls=env->GetObjectClass(g_activity); g_audio_method=env->GetMethodID(cls,"writeAudio","([S)V"); env->DeleteLocalRef(cls); }
}
extern "C" JNIEXPORT jboolean JNICALL
Java_com_ale5is_crash1_NativeCore_load(JNIEnv* env,jclass,jstring corePath,jstring gamePath,jstring systemDir,jstring saveDir) {
    if(g_core) return JNI_TRUE;
    const char* cp=env->GetStringUTFChars(corePath,nullptr);
    const char* gp=env->GetStringUTFChars(gamePath,nullptr);
    const char* sp=env->GetStringUTFChars(systemDir,nullptr);
    const char* sv=env->GetStringUTFChars(saveDir,nullptr);
    g_error.clear(); g_system=sp; g_save=sv;
    g_core=dlopen(cp,RTLD_NOW|RTLD_LOCAL);
    if(!g_core) { const char* err=dlerror(); g_error=err?err:"No se pudo abrir el core"; }
    bool ok=g_core &&
      bind("retro_set_environment",(void**)&p_retro_set_environment) &&
      bind("retro_set_video_refresh",(void**)&p_retro_set_video_refresh) &&
      bind("retro_set_audio_sample",(void**)&p_retro_set_audio_sample) &&
      bind("retro_set_audio_sample_batch",(void**)&p_retro_set_audio_sample_batch) &&
      bind("retro_set_input_poll",(void**)&p_retro_set_input_poll) &&
      bind("retro_set_input_state",(void**)&p_retro_set_input_state) &&
      bind("retro_set_controller_port_device",(void**)&p_retro_set_controller_port_device) &&
      bind("retro_init",(void**)&p_retro_init) && bind("retro_deinit",(void**)&p_retro_deinit) &&
      bind("retro_get_system_av_info",(void**)&p_retro_get_system_av_info) &&
      bind("retro_load_game",(void**)&p_retro_load_game) && bind("retro_unload_game",(void**)&p_retro_unload_game) &&
      bind("retro_run",(void**)&p_retro_run) && bind("retro_serialize_size",(void**)&p_retro_serialize_size) &&
      bind("retro_serialize",(void**)&p_retro_serialize) && bind("retro_unserialize",(void**)&p_retro_unserialize);
    if(ok) {
        p_retro_get_memory_data=(decltype(p_retro_get_memory_data))dlsym(g_core,"retro_get_memory_data");
        p_retro_get_memory_size=(decltype(p_retro_get_memory_size))dlsym(g_core,"retro_get_memory_size");
        std::string base=gp; size_t slash=base.find_last_of('/'); g_content=(slash==std::string::npos?".":base.substr(0,slash)); if(slash!=std::string::npos) base=base.substr(slash+1);
        size_t dot=base.find_last_of('.'); if(dot!=std::string::npos) base=base.substr(0,dot);
        g_sram_path=g_save+"/"+base+".srm";
        p_retro_set_environment(environment); p_retro_set_video_refresh(video);
        p_retro_set_audio_sample(audio_sample); p_retro_set_audio_sample_batch(audio_batch);
        p_retro_set_input_poll(input_poll); p_retro_set_input_state(input_state);
        p_retro_init();
        p_retro_set_controller_port_device(0,RETRO_DEVICE_JOYPAD); g_core_initialized=true;
        struct retro_game_info game={gp,nullptr,0,nullptr};
        g_game=p_retro_load_game(&game);
        if(g_game) { retro_system_av_info av={}; p_retro_get_system_av_info(&av); if(av.geometry.aspect_ratio>0.01f) g_aspect=av.geometry.aspect_ratio; if(av.timing.fps>1.0) g_frame_interval_ns=(uint64_t)(1000000000.0/av.timing.fps); g_next_frame_ns=0; }
        if(!g_game) g_error="El core rechazó la imagen. Probá una imagen PS1 válida.";
        else if(p_retro_get_memory_data && p_retro_get_memory_size) {
            void* data=p_retro_get_memory_data(0); size_t size=p_retro_get_memory_size(0);
            FILE* f=fopen(g_sram_path.c_str(),"rb");
            if(f && data && size) { fread(data,1,size,f); fclose(f); }
        }
    }
    if(!g_game && g_core) { if(g_core_initialized && p_retro_deinit) p_retro_deinit(); g_core_initialized=false; dlclose(g_core); g_core=nullptr; }
    env->ReleaseStringUTFChars(corePath,cp); env->ReleaseStringUTFChars(gamePath,gp);
    env->ReleaseStringUTFChars(systemDir,sp); env->ReleaseStringUTFChars(saveDir,sv);
    return g_game?JNI_TRUE:JNI_FALSE;
}

extern "C" JNIEXPORT void JNICALL
Java_com_ale5is_crash1_NativeCore_saveRam(JNIEnv*,jclass) { save_sram(); }

extern "C" JNIEXPORT void JNICALL
Java_com_ale5is_crash1_NativeCore_unload(JNIEnv*,jclass) {
    if(g_game) save_sram();
    if(g_game && p_retro_unload_game) p_retro_unload_game();
    g_game=false;
    if(g_core_initialized && p_retro_deinit) p_retro_deinit();
    g_core_initialized=false;
    if(g_core) dlclose(g_core);
    g_core=nullptr;
    for(int i=0;i<16;i++) { g_buttons[i].store(0,std::memory_order_relaxed); g_touch_buttons[i].store(0,std::memory_order_relaxed); }
    g_w=0; g_h=0; g_pixels.clear(); g_sram_path.clear(); g_next_frame_ns=0;
    g_tex_w=0; g_tex_h=0;
}

extern "C" JNIEXPORT void JNICALL
Java_com_ale5is_crash1_NativeCore_initGraphics(JNIEnv*,jclass,jint w,jint h) {
    const char* vs="attribute vec2 aPos; attribute vec2 aUv; varying vec2 vUv; void main(){gl_Position=vec4(aPos,0.0,1.0);vUv=aUv;}";
    const char* fs="precision mediump float; varying vec2 vUv; uniform sampler2D tex; void main(){gl_FragColor=texture2D(tex,vUv);}";
    GLuint v=shader(GL_VERTEX_SHADER,vs), f=shader(GL_FRAGMENT_SHADER,fs);
    if(!v||!f) return;
    if(g_program) glDeleteProgram(g_program);
    g_program=glCreateProgram(); glAttachShader(g_program,v); glAttachShader(g_program,f);
    glBindAttribLocation(g_program,0,"aPos"); glBindAttribLocation(g_program,1,"aUv");
    glLinkProgram(g_program); glDeleteShader(v); glDeleteShader(f);
    g_pos=glGetAttribLocation(g_program,"aPos"); g_uv=glGetAttribLocation(g_program,"aUv");
    g_sampler=glGetUniformLocation(g_program,"tex");
    g_texture=0; glGenTextures(1,&g_texture); g_tex_w=0; g_tex_h=0;
    glBindTexture(GL_TEXTURE_2D,g_texture);
    glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_MIN_FILTER,GL_LINEAR);
    glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_MAG_FILTER,GL_NEAREST);
    glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_WRAP_S,GL_CLAMP_TO_EDGE);
    glTexParameteri(GL_TEXTURE_2D,GL_TEXTURE_WRAP_T,GL_CLAMP_TO_EDGE);
    g_initialized=true;
}

extern "C" JNIEXPORT void JNICALL
Java_com_ale5is_crash1_NativeCore_renderFrame(JNIEnv*,jclass,jint w,jint h) {
    if(!g_game || !g_initialized) return;
    timespec nowTs{}; clock_gettime(CLOCK_MONOTONIC,&nowTs);
    uint64_t nowNs=(uint64_t)nowTs.tv_sec*1000000000ULL+(uint64_t)nowTs.tv_nsec;
    if(g_next_frame_ns==0 || nowNs>=g_next_frame_ns) {
        p_retro_run();
        if(g_next_frame_ns==0 || nowNs>g_next_frame_ns+g_frame_interval_ns*2) g_next_frame_ns=nowNs+g_frame_interval_ns;
        else g_next_frame_ns+=g_frame_interval_ns;
    }
    if(g_w && g_h) {
        glBindTexture(GL_TEXTURE_2D,g_texture);
        if(g_tex_w!=g_w || g_tex_h!=g_h) { glTexImage2D(GL_TEXTURE_2D,0,GL_RGBA,g_w,g_h,0,GL_RGBA,GL_UNSIGNED_BYTE,nullptr); g_tex_w=g_w; g_tex_h=g_h; }
        glTexSubImage2D(GL_TEXTURE_2D,0,0,0,g_w,g_h,GL_RGBA,GL_UNSIGNED_BYTE,g_pixels.data());
        draw((unsigned)w,(unsigned)h);
    }
}
extern "C" JNIEXPORT void JNICALL
Java_com_ale5is_crash1_NativeCore_setButton(JNIEnv*,jclass,jint id,jboolean down) {
    if(id>=0 && id<16) g_buttons[id].store(down?1:0,std::memory_order_relaxed);
}
extern "C" JNIEXPORT void JNICALL
Java_com_ale5is_crash1_NativeCore_setTouchButton(JNIEnv*,jclass,jint id,jboolean down) {
    if(id>=0 && id<16) g_touch_buttons[id].store(down?1:0,std::memory_order_relaxed);
}
extern "C" JNIEXPORT jbyteArray JNICALL
Java_com_ale5is_crash1_NativeCore_serialize(JNIEnv* env,jclass) {
    if(!g_game||!p_retro_serialize_size) return nullptr;
    size_t n=p_retro_serialize_size(); if(!n || n>64*1024*1024) return nullptr;
    std::vector<uint8_t> b(n); if(!p_retro_serialize(b.data(),n)) return nullptr;
    jbyteArray a=env->NewByteArray((jsize)n); env->SetByteArrayRegion(a,0,(jsize)n,(const jbyte*)b.data()); return a;
}
extern "C" JNIEXPORT jboolean JNICALL
Java_com_ale5is_crash1_NativeCore_unserialize(JNIEnv* env,jclass,jbyteArray state) {
    if(!g_game||!state) return JNI_FALSE;
    jsize n=env->GetArrayLength(state); std::vector<uint8_t> b(n);
    env->GetByteArrayRegion(state,0,n,(jbyte*)b.data()); return p_retro_unserialize(b.data(),b.size())?JNI_TRUE:JNI_FALSE;
}
extern "C" JNIEXPORT jstring JNICALL
Java_com_ale5is_crash1_NativeCore_lastError(JNIEnv* env,jclass) { return env->NewStringUTF(g_error.c_str()); }
