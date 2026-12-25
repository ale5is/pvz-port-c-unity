#!/usr/bin/env python3
"""Install and smoke-test the x86 API-22 APK on an already booted AVD.

This deliberately tests only package installation and launcher startup. It does
not claim world entry, gameplay, Mali-450 behavior, or ARMv7 device coverage.
The script never uninstalls the package or clears application data.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import unittest
import zipfile


CRASH_PATTERNS = (
    re.compile(r"FATAL EXCEPTION", re.IGNORECASE),
    re.compile(r"Fatal signal\s+\d+", re.IGNORECASE),
    re.compile(r"\bSIGSEGV\b", re.IGNORECASE),
)


def crash_lines(logcat: str) -> list[str]:
    return [line for line in logcat.splitlines() if any(p.search(line) for p in CRASH_PATTERNS)]


def validate_badging(badging: str, expected_package: str) -> dict[str, str]:
    fields = {
        "package": re.search(r"package: name='([^']+)'", badging),
        "min_sdk": re.search(r"sdkVersion:'([^']+)'", badging),
        "gles": re.search(r"uses-gl-es: '([^']+)'", badging),
        "native_abi": re.search(r"native-code: '([^']+)'", badging),
    }
    missing = [key for key, match in fields.items() if match is None]
    if missing:
        raise RuntimeError(f"aapt2 badging is missing fields: {', '.join(missing)}")
    values = {key: match.group(1) for key, match in fields.items() if match is not None}
    expected = {"package": expected_package, "min_sdk": "22", "gles": "0x20000", "native_abi": "x86"}
    mismatches = [f"{key}={values[key]!r}, expected {value!r}" for key, value in expected.items() if values[key] != value]
    if mismatches:
        raise RuntimeError("APK metadata mismatch: " + "; ".join(mismatches))
    return values


def run(command: list[str], *, timeout: int = 90, check: bool = True) -> str:
    result = subprocess.run(command, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout)
    if check and result.returncode:
        raise RuntimeError(f"command failed ({result.returncode}): {' '.join(command)}\n{result.stdout[-12000:]}")
    return result.stdout.strip()


def adb_command(adb: str, serial: str, *args: str, timeout: int = 90, check: bool = True) -> str:
    return run([adb, "-s", serial, *args], timeout=timeout, check=check)


def inspect_apk(apk: Path, aapt2: str, package_name: str) -> tuple[dict[str, str], str]:
    if not apk.is_file() or apk.stat().st_size == 0:
        raise RuntimeError(f"APK not found or empty: {apk}")
    with zipfile.ZipFile(apk) as archive:
        native = sorted(name for name in archive.namelist() if name.startswith("lib/"))
    expected_native = ["lib/x86/libc++_shared.so", "lib/x86/libhorizon_android.so"]
    if native != expected_native:
        raise RuntimeError(f"unexpected x86 APK native libraries: {native!r}")
    badging = run([aapt2, "dump", "badging", str(apk)])
    return validate_badging(badging, package_name), hashlib.sha256(apk.read_bytes()).hexdigest()


def wait_for_property(adb: str, serial: str, prop: str, expected: str, timeout: int) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = adb_command(adb, serial, "shell", "getprop", prop, check=False).strip()
        if value == expected:
            return
        time.sleep(1)
    raise RuntimeError(f"device property {prop!r} did not become {expected!r}")


def run_smoke(args: argparse.Namespace) -> dict[str, object]:
    apk = Path(args.apk).resolve()
    output = Path(args.output_dir).resolve()
    output.mkdir(parents=True, exist_ok=True)
    metadata, apk_sha256 = inspect_apk(apk, args.aapt2, args.package)

    run([args.adb, "-s", args.serial, "wait-for-device"], timeout=args.timeout_seconds)
    wait_for_property(args.adb, args.serial, "sys.boot_completed", "1", args.timeout_seconds)
    device = {
        "android_release": adb_command(args.adb, args.serial, "shell", "getprop", "ro.build.version.release"),
        "android_api": adb_command(args.adb, args.serial, "shell", "getprop", "ro.build.version.sdk"),
        "abi": adb_command(args.adb, args.serial, "shell", "getprop", "ro.product.cpu.abi"),
        "gles_version": adb_command(args.adb, args.serial, "shell", "getprop", "ro.opengles.version"),
        "avd": adb_command(args.adb, args.serial, "emu", "avd", "name"),
    }
    expected_device = {"android_api": "22", "abi": "x86", "gles_version": "131072"}
    wrong = [f"{key}={device[key]!r}, expected {value!r}" for key, value in expected_device.items() if device[key] != value]
    if wrong:
        raise RuntimeError("AVD is not the expected Android 5/API-22 x86 GLES2 target: " + "; ".join(wrong))

    install = adb_command(args.adb, args.serial, "install", "-r", str(apk), timeout=args.timeout_seconds)
    adb_command(args.adb, args.serial, "logcat", "-c")
    launch = adb_command(args.adb, args.serial, "shell", "monkey", "-p", args.package, "1")
    deadline = time.monotonic() + args.timeout_seconds
    pid = ""
    while time.monotonic() < deadline:
        pid = adb_command(args.adb, args.serial, "shell", "pidof", args.package, check=False)
        if pid:
            break
        time.sleep(1)
    if not pid:
        logcat = adb_command(args.adb, args.serial, "logcat", "-d", "-v", "threadtime")
        (output / "android5-api22-local-logcat.txt").write_text(logcat, encoding="utf-8")
        raise RuntimeError(f"package process did not start: {args.package}\n{logcat[-12000:]}")

    time.sleep(args.launch_seconds)
    activities = adb_command(args.adb, args.serial, "shell", "dumpsys", "activity", "activities")
    if args.package not in activities:
        raise RuntimeError("the package process exists, but its activity is not present in dumpsys activity")
    device_screenshot = "/sdcard/pavo-android5-local-smoke.png"
    adb_command(args.adb, args.serial, "shell", "screencap", "-p", device_screenshot)
    screenshot = output / "android5-api22-local-screen.png"
    adb_command(args.adb, args.serial, "pull", device_screenshot, str(screenshot))
    if not screenshot.is_file() or screenshot.stat().st_size < 1024:
        raise RuntimeError("emulator screenshot was not captured correctly")

    logcat = adb_command(args.adb, args.serial, "logcat", "-d", "-v", "threadtime")
    log_path = output / "android5-api22-local-logcat.txt"
    log_path.write_text(logcat, encoding="utf-8")
    crashes = crash_lines(logcat)
    if crashes:
        raise RuntimeError("crash signatures found in fresh logcat:\n" + "\n".join(crashes[-30:]))

    report: dict[str, object] = {
        "result": "PASS",
        "scope": "install-and-launch-smoke-only",
        "package": args.package,
        "apk": str(apk),
        "apk_bytes": apk.stat().st_size,
        "apk_sha256": apk_sha256,
        "apk_metadata": metadata,
        "device": device,
        "pid": pid,
        "install_output": install,
        "launch_output": launch,
        "screenshot": str(screenshot),
        "logcat": str(log_path),
        "world_entry_tested": False,
        "mali450_tested": False,
        "armv7_device_tested": False,
    }
    (output / "android5-api22-local-smoke.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


class LocalSmokeContractTests(unittest.TestCase):
    def test_accepts_api22_gles2_x86_badging(self) -> None:
        badging = "package: name='dev.horizon.android.dev' versionCode='1'\nsdkVersion:'22'\nuses-gl-es: '0x20000'\nnative-code: 'x86'\n"
        self.assertEqual(validate_badging(badging, "dev.horizon.android.dev")["min_sdk"], "22")

    def test_rejects_gles3_badging(self) -> None:
        badging = "package: name='dev.horizon.android.dev'\nsdkVersion:'22'\nuses-gl-es: '0x30000'\nnative-code: 'x86'\n"
        with self.assertRaisesRegex(RuntimeError, "gles"):
            validate_badging(badging, "dev.horizon.android.dev")

    def test_rejects_arm64_or_armv7_apk(self) -> None:
        badging = "package: name='dev.horizon.android.dev'\nsdkVersion:'22'\nuses-gl-es: '0x20000'\nnative-code: 'armeabi-v7a'\n"
        with self.assertRaisesRegex(RuntimeError, "native_abi"):
            validate_badging(badging, "dev.horizon.android.dev")

    def test_detects_native_and_java_crashes(self) -> None:
        log = "I/Activity: ok\nFATAL EXCEPTION: main\nFatal signal 11 (SIGSEGV)\n"
        self.assertEqual(len(crash_lines(log)), 2)

    def test_ignores_clean_logcat(self) -> None:
        self.assertEqual(crash_lines("I/ActivityTaskManager: Displayed dev.horizon.android.dev"), [])


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-test", action="store_true", help="run host-only contract tests without a device")
    parser.add_argument("--apk")
    parser.add_argument("--adb", default=os.environ.get("ADB", "adb"))
    parser.add_argument("--aapt2", default=os.environ.get("AAPT2", "aapt2"))
    parser.add_argument("--serial", default="emulator-5554")
    parser.add_argument("--package", default="dev.horizon.android.dev")
    parser.add_argument("--output-dir")
    parser.add_argument("--launch-seconds", type=int, default=25)
    parser.add_argument("--timeout-seconds", type=int, default=120)
    args = parser.parse_args()
    if args.self_test:
        suite = unittest.defaultTestLoader.loadTestsFromTestCase(LocalSmokeContractTests)
        result = unittest.TextTestRunner(verbosity=2).run(suite)
        return 0 if result.wasSuccessful() else 1
    if not args.apk or not args.output_dir:
        parser.error("--apk and --output-dir are required unless --self-test is used")
    try:
        report = run_smoke(args)
    except Exception as exc:  # noqa: BLE001 - turn operational failures into a concise nonzero result.
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
