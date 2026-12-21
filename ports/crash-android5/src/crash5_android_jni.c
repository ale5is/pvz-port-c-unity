#include "crash5_gles2.h"

#include <jni.h>
#include <stdint.h>

#define CRASH5_VRAM_BYTES ((jlong)CRASH5_VRAM_WIDTH * (jlong)CRASH5_VRAM_HEIGHT * 2)

JNIEXPORT jboolean JNICALL
Java_org_pavo_crash5_NativeBridge_nativeInit(JNIEnv *env, jclass clazz)
{
  (void)env;
  (void)clazz;
  return crash5_gles2_init() ? JNI_TRUE : JNI_FALSE;
}

JNIEXPORT void JNICALL
Java_org_pavo_crash5_NativeBridge_nativeContextLost(JNIEnv *env, jclass clazz)
{
  (void)env;
  (void)clazz;
  crash5_gles2_context_lost();
}

JNIEXPORT void JNICALL
Java_org_pavo_crash5_NativeBridge_nativeResize(JNIEnv *env, jclass clazz,
  jint width, jint height)
{
  (void)env;
  (void)clazz;
  crash5_gles2_resize((int)width, (int)height);
}

JNIEXPORT void JNICALL
Java_org_pavo_crash5_NativeBridge_nativeClear(JNIEnv *env, jclass clazz,
  jfloat red, jfloat green, jfloat blue, jfloat alpha)
{
  (void)env;
  (void)clazz;
  crash5_gles2_clear((float)red, (float)green, (float)blue, (float)alpha);
}

JNIEXPORT jboolean JNICALL
Java_org_pavo_crash5_NativeBridge_nativePresent(JNIEnv *env, jclass clazz,
  jobject pixels, jint x, jint y, jint width, jint height)
{
  const jlong capacity = (*env)->GetDirectBufferCapacity(env, pixels);
  const uint16_t *vram = (const uint16_t *)(*env)->GetDirectBufferAddress(env, pixels);
  (void)clazz;

  if (vram == NULL || capacity < CRASH5_VRAM_BYTES) {
    return JNI_FALSE;
  }

  return crash5_gles2_present_vram(vram, (int)x, (int)y,
    (int)width, (int)height) ? JNI_TRUE : JNI_FALSE;
}

JNIEXPORT jboolean JNICALL
Java_org_pavo_crash5_NativeBridge_nativePresentArgb8888(JNIEnv *env, jclass clazz,
  jobject pixels, jint width, jint height)
{
  const jlong capacity = (*env)->GetDirectBufferCapacity(env, pixels);
  const uint32_t *argb = (const uint32_t *)(*env)->GetDirectBufferAddress(env, pixels);
  const jlong required = (jlong)width * (jlong)height * 4;
  (void)clazz;

  if (argb == NULL || width <= 0 || height <= 0 || capacity < required) {
    return JNI_FALSE;
  }

  return crash5_gles2_present_argb8888(argb, (int)width, (int)height)
    ? JNI_TRUE : JNI_FALSE;
}

JNIEXPORT void JNICALL
Java_org_pavo_crash5_NativeBridge_nativeShutdown(JNIEnv *env, jclass clazz)
{
  (void)env;
  (void)clazz;
  crash5_gles2_shutdown();
}
