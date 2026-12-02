#!/usr/bin/env python3
"""Static source/configuration audit. This script does not compile or execute the app."""
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[3]
PORT = ROOT / "ports" / "crash-bandicoot-1"
APP = PORT / "app" / "app"
WORKFLOW = ROOT / ".github" / "workflows" / "crash1-android5-core.yml"

def read(path):
    return path.read_text(encoding="utf-8")

checks = []
def check(condition, message):
    checks.append((bool(condition), message))

gradle = read(APP / "build.gradle")
manifest = read(APP / "src" / "main" / "AndroidManifest.xml")
native_java = read(APP / "src" / "main" / "java" / "com" / "ale5is" / "crash1" / "NativeCore.java")
activity = read(APP / "src" / "main" / "java" / "com" / "ale5is" / "crash1" / "MainActivity.java")
touch = read(APP / "src" / "main" / "java" / "com" / "ale5is" / "crash1" / "TouchOverlayView.java")
native_cpp = read(APP / "src" / "main" / "cpp" / "core_host.cpp")
cmake = read(APP / "src" / "main" / "cpp" / "CMakeLists.txt")
build_script = read(PORT / "scripts" / "build_pcsx_rearmed_android_armv7.sh")
workflow = read(WORKFLOW)
banner = APP / "src" / "main" / "res" / "drawable" / "tv_banner.xml"

check("minSdk 22" in gradle, "Android minSdk is 22")
check("armeabi-v7a" in gradle, "APK ABI is 32-bit ARMv7 only")
check("0x00020000" in manifest, "Manifest requires OpenGL ES 2.0")
check("@drawable/tv_banner" in manifest and banner.is_file(), "Android TV banner resource exists")
check("workflow_dispatch:" in workflow and not re.search(r"^\s+push:", workflow, re.M),
      "GitHub Actions is manual-only (no push build trigger)")
check("921faa093e588c892d702b96419af2196f3d08dc" in build_script, "PCSX-ReARMed source is pinned")
check("-mfpu=vfpv3-d16" in build_script, "Core build explicitly avoids NEON compiler feature detection")
check("gteRTPS_sf1lm0" in build_script and "llvm-readelf" in build_script,
      "Core ELF audit checks for unresolved NEON GTE symbols")
check("SOURCE_GAMEPAD" in activity and "SOURCE_JOYSTICK" in activity and "isVirtual()" in activity,
      "Only physical gamepad/joystick input sources count")
check("retro_set_controller_port_device" in native_cpp and "RETRO_DEVICE_JOYPAD" in native_cpp,
      "Libretro port 0 is explicitly configured as a PlayStation joypad")
check("ACTION_OPEN_DOCUMENT_TREE" in activity and "buildChildDocumentsUriUsingTree" in activity,
      "CUE folder import is implemented")
check("PICK_BIOS" in activity and "system" in activity, "Optional user BIOS import exists")
check("surface.onPause()" in activity and "surface.onResume()" in activity,
      "GLSurfaceView follows Activity lifecycle")
check("saveRam()" in activity and "retro_get_memory_size" in native_cpp,
      "SRAM is persisted through libretro memory APIs")
check("File f=stateFile()" in activity, "Save-state load path is per game")
permission_parts = activity.split("private void persistReadPermission(Uri uri)", 1)
permission_helper = permission_parts[1].split("}", 1)[0] if len(permission_parts) == 2 else ""
check("takePersistableUriPermission" in permission_helper
      and "persistReadPermission(uri)" not in permission_helper,
      "SAF permission helper calls the resolver and cannot recurse")
check("std::atomic" in native_cpp and "memory_order_relaxed" in native_cpp,
      "Touch and hardware input updates are thread-safe")
check("retro_get_system_av_info" in native_cpp and "g_aspect" in native_cpp,
      "Renderer uses the core display aspect ratio")
check("g_frame_interval_ns" in native_cpp and "CLOCK_MONOTONIC" in native_cpp,
      "Emulation frame cadence follows the core-reported FPS")
check("setTouchButton" in touch and "g_touch_buttons" in native_cpp,
      "Touch and physical controller button state are independent")
check("(1 << 2)" in touch and "(1 << 3)" in touch,
      "Touch overlay exposes PS1 Select and Start")
check("GLESv2" in cmake and "pavo_libretro_host" in cmake,
      "Native frontend links the GLES2 JNI host")

declared = set(re.findall(r"static native (?:void|boolean|byte\[\]|String) (\w+)\(", native_java))
implemented = set(re.findall(r"Java_com_ale5is_crash1_NativeCore_(\w+)", native_cpp))
check(declared == implemented,
      "Every NativeCore JNI declaration has one native implementation (" +
      ", ".join(sorted(declared - implemented)) + " missing; " +
      ", ".join(sorted(implemented - declared)) + " extra)")

failed = [message for passed, message in checks if not passed]
for passed, message in checks:
    print(("PASS " if passed else "FAIL ") + message)
if failed:
    print(f"\n{len(failed)} static source check(s) failed.", file=sys.stderr)
    sys.exit(1)
print(f"\nPASS: {len(checks)} static checks. No compilation was performed.")
