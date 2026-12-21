cmake_minimum_required(VERSION 3.20)
project(crash_android5_gles2 C)

if(NOT ANDROID)
  message(FATAL_ERROR "Configure with the Android NDK toolchain; this target is Android-only.")
endif()

if(NOT ANDROID_ABI STREQUAL "armeabi-v7a")
  message(FATAL_ERROR "The first target is armeabi-v7a; received: ${ANDROID_ABI}")
endif()

if(CMAKE_SYSTEM_VERSION VERSION_LESS "22")
  message(FATAL_ERROR "Android API 22 or newer is required (CMAKE_SYSTEM_VERSION=${CMAKE_SYSTEM_VERSION}).")
endif()

add_library(crash_android5_gles2 SHARED
  src/crash5_gles2.c
  src/crash5_android_jni.c
)

target_include_directories(crash_android5_gles2
  PUBLIC "${CMAKE_CURRENT_SOURCE_DIR}/include"
)

target_compile_features(crash_android5_gles2 PRIVATE c_std_11)
target_compile_options(crash_android5_gles2 PRIVATE
  -Wall -Wextra -Wpedantic -Werror
  -fvisibility=hidden
)

find_library(GLESV2_LIB GLESv2 REQUIRED)
find_library(ANDROID_LOG_LIB log REQUIRED)

target_link_libraries(crash_android5_gles2 PRIVATE
  ${GLESV2_LIB}
  ${ANDROID_LOG_LIB}
)
