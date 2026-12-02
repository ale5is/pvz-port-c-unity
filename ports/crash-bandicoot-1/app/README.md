# Crash Bandicoot Android 5.1 frontend

A minimal API-22 / armeabi-v7a / OpenGL ES 2 libretro host. The commercial game image and any BIOS/firmware remain user supplied; none are bundled.

## Build prerequisites
- JDK 17
- Android SDK platform 35
- Android NDK 27.2.12479018
- CMake 3.22.1
- Gradle 8.7

Build the core first, then copy:
`artifacts/android/armeabi-v7a/pcsx_rearmed_libretro.so` to
`app/app/src/main/jniLibs/armeabi-v7a/libpcsx_rearmed_libretro.so`.
Then run `gradle :app:assembleDebug` from this directory.

The app currently accepts a single-file PS1 image selected through Android's document picker (BIN/ISO/CHD/PBP). Multi-track CUE/CCD and disc swapping are not implemented yet. Save states are stored in the app-private files directory. Save RAM is directed to the app-private saves directory.

## Runtime notes
- Requests an EGL/OpenGL ES 2 context through GLSurfaceView.
- Runs PCSX-ReARMed through the libretro ABI and renders software frames with a GLES2 texture.
- Physical gamepad hotplug is counted independently of TV remote/keyboard/mouse; touchscreen overlay is hidden and cleared while one or more gamepads are present.
- Touch overlay is only enabled when Android reports a touchscreen.
- The TV target has no assumed touch hardware; a remote can still navigate controls.
- A successful build does not prove runtime compatibility or playable performance on the Philips TV.
