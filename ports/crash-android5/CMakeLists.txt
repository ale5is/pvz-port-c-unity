cmake_minimum_required(VERSION 3.20)
project(crash_android5_gles2 C)

if(NOT ANDROID)
  message(FATAL_ERROR "Configure with the Android NDK toolchain; this target is Android-only.")
endif()

if(NOT ANDROID_ABI STREQUAL "armeabi-v7a")
  message(FATAL_ERROR "The first target is armeabi-v7a; received: ${ANDROID_ABI}")
endif()

set(CRASH5_ANDROID_API "")
if(DEFINED ANDROID_PLATFORM AND ANDROID_PLATFORM MATCHES "^android-([0-9]+)$")
  set(CRASH5_ANDROID_API "${CMAKE_MATCH_1}")
elseif(DEFINED ANDROID_PLATFORM AND ANDROID_PLATFORM MATCHES "^[0-9]+$")
  set(CRASH5_ANDROID_API "${ANDROID_PLATFORM}")
elseif(DEFINED CMAKE_ANDROID_API AND NOT CMAKE_ANDROID_API STREQUAL "")
  set(CRASH5_ANDROID_API "${CMAKE_ANDROID_API}")
elseif(DEFINED ANDROID_PLATFORM_LEVEL AND NOT ANDROID_PLATFORM_LEVEL STREQUAL "")
  set(CRASH5_ANDROID_API "${ANDROID_PLATFORM_LEVEL}")
endif()

if(CRASH5_ANDROID_API STREQUAL "")
  message(FATAL_ERROR "Could not determine Android API level; set ANDROID_PLATFORM=android-22 or newer.")
endif()
if(CRASH5_ANDROID_API LESS 22)
  message(FATAL_ERROR "Android API 22 or newer is required (detected API ${CRASH5_ANDROID_API}).")
endif()
message(STATUS "Crash Android target API: ${CRASH5_ANDROID_API}")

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
