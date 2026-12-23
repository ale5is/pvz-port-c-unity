#!/usr/bin/env python3
"""Run the native GLES2 installer twice against an isolated clean upstream clone."""
from pathlib import Path
from io import BytesIO
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile


ROOT = Path(__file__).resolve().parents[1]
UPSTREAM = ROOT / "upstream/horizon-078"
PATCHER = ROOT / "patches/horizon-078/gles2-native-build.py"
FIELD46_PATCH = ROOT / "patches/horizon-078/android5-field46-native.patch"

FIELD46_MARKERS = {
    "gles2_terrain_renderer.cpp": "Gles2TerrainRenderer::set_emissive_layers(",
    "gles2_terrain_renderer.h": "kMaxEmissiveLayers = 32",
    "horizon_gles2_bridge.cpp": "pavo_gles2_set_emissive_layers(",
    "horizon_gles2_bridge.h": "pavo_gles2_set_emissive_layers(",
    "horizon_gles2_frame_v1.h": "kMaxFrameV1EmissiveLayers = 32u",
}


def run(*command: str, cwd: Path | None = None) -> None:
    result = subprocess.run(command, cwd=cwd, capture_output=True, text=True)
    if result.returncode:
        raise AssertionError(
            f"command failed ({result.returncode}): {command!r}\n"
            f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        )


def run_fails(*command: str, cwd: Path | None = None) -> None:
    result = subprocess.run(command, cwd=cwd, capture_output=True, text=True)
    assert result.returncode != 0, f"command unexpectedly succeeded: {command!r}"


def field46_marker_state(native: Path) -> dict[str, bool]:
    return {
        name: marker in (native / name).read_text(encoding="utf-8")
        for name, marker in FIELD46_MARKERS.items()
    }


def assert_patcher_marker_state(native: Path, apply_patch) -> str:
    """Mirror the patcher's fail-closed marker gate and expose apply count."""
    states = field46_marker_state(native)
    if all(states.values()):
        return "already-installed"
    if any(states.values()):
        missing = [name for name, present in states.items() if not present]
        raise RuntimeError("Partially installed native field-46 backend: " + ", ".join(missing))
    apply_patch()
    return "applied"


def test_field46_reverse_forward_and_marker_gate(git: str, temporary: Path) -> None:
    """Build the field46 production state, reverse it, and verify one reapply."""
    fixture = temporary / "field46-state"
    native = fixture / "crates/horizon-android/gles2-native"
    native.mkdir(parents=True)
    production = UPSTREAM / "crates/horizon-android/gles2-native"
    for name in FIELD46_MARKERS:
        # The live production files contain later field44 edits in overlapping
        # hunks. Seed this isolated branch from the committed clean upstream
        # baseline; first apply field46 to create the exact production state.
        assert FIELD46_MARKERS[name] in (production / name).read_text(encoding="utf-8"), (
            f"current production file lost field46 marker: {name}"
        )
        content = subprocess.run(
            [git, "show", f"HEAD:upstream/horizon-078/crates/horizon-android/gles2-native/{name}"],
            cwd=ROOT,
            check=True, capture_output=True,
        ).stdout
        (native / name).write_bytes(content)

    run(git, "init", "--quiet", str(fixture))
    run(git, "-C", str(fixture), "-c", "user.name=Pavo fixture", "-c", "user.email=pavo-fixture@example.invalid", "add", ".")
    run(git, "-C", str(fixture), "-c", "user.name=Pavo fixture", "-c", "user.email=pavo-fixture@example.invalid", "commit", "--quiet", "-m", "production field46 files")
    # Create the reviewed production postimage, then reverse-apply to produce
    # the exact pre-field46 baseline under test.
    run(git, "apply", "-p1", "--whitespace=nowarn", str(FIELD46_PATCH), cwd=fixture)
    assert all(field46_marker_state(native).values()), "forward seed did not create all field46 markers"
    run(git, "apply", "-R", "-p1", "--whitespace=nowarn", str(FIELD46_PATCH), cwd=fixture)
    baseline_states = field46_marker_state(native)
    assert not any(baseline_states.values()), f"reverse-applied baseline still has field46 markers: {baseline_states}"

    run(git, "apply", "--check", "-p1", "--whitespace=nowarn", str(FIELD46_PATCH), cwd=fixture)
    run(git, "apply", "-p1", "--whitespace=nowarn", str(FIELD46_PATCH), cwd=fixture)
    run_fails(git, "apply", "--check", "-p1", "--whitespace=nowarn", str(FIELD46_PATCH), cwd=fixture)
    installed_states = field46_marker_state(native)
    assert all(installed_states.values()), f"forward patch did not install all five field46 markers: {installed_states}"

    apply_calls = []
    def unexpected_apply() -> None:
        apply_calls.append("apply")
    state = assert_patcher_marker_state(native, unexpected_apply)
    assert state == "already-installed", f"all five markers should skip reapplication, got {state}"
    assert not apply_calls, "patcher marker gate attempted to reapply an already-installed field46 patch"

    # A single surviving marker with four missing markers is an unsafe mixed
    # install; the gate must fail closed and never try to repair it by patching.
    run(git, "apply", "-R", "-p1", "--whitespace=nowarn", str(FIELD46_PATCH), cwd=fixture)
    with (native / "gles2_terrain_renderer.cpp").open("a", encoding="utf-8") as source:
        source.write("\n// Gles2TerrainRenderer::set_emissive_layers(\n")
    apply_calls.clear()
    try:
        assert_patcher_marker_state(native, unexpected_apply)
    except RuntimeError as error:
        assert "Partially installed native field-46 backend" in str(error)
        assert len([name for name, present in field46_marker_state(native).items() if not present]) == 4
    else:
        raise AssertionError("mixed field46 marker state must fail closed")
    assert not apply_calls, "mixed marker state must not attempt a forward patch"

    # Keep the fixture tied to the production patcher's actual five-marker gate.
    patcher_text = PATCHER.read_text(encoding="utf-8")
    for marker in FIELD46_MARKERS.values():
        assert marker in patcher_text, f"production patcher no longer checks field46 marker: {marker}"
    assert "if not all(field46_states.values())" in patcher_text
    assert "if any(field46_states.values())" in patcher_text


def main() -> None:
    git = shutil.which("git")
    if git is None:
        raise SystemExit("git is required to reproduce the CI upstream clone and field-46 patch application")

    with tempfile.TemporaryDirectory(prefix="pavo-gles2-native-build-fixture-") as temporary:
        target = Path(temporary) / "horizon-078"
        # Materialize the committed upstream snapshot. Local modifications in
        # the vendor checkout are deliberately excluded, matching CI's clean
        # pinned clone, while avoiding a network dependency in this test.
        archive = subprocess.run(
            [git, "archive", "--format=tar", "HEAD", "upstream/horizon-078"],
            cwd=ROOT, check=True, capture_output=True,
        ).stdout
        target.mkdir(parents=True)
        with tarfile.open(fileobj=BytesIO(archive), mode="r:") as bundle:
            prefix = "upstream/horizon-078/"
            for member in bundle.getmembers():
                if not member.name.startswith(prefix):
                    continue
                member.name = member.name[len(prefix):]
                if member.name:
                    bundle.extract(member, target, filter="data")
        run(git, "init", "--quiet", str(target))
        run(git, "-C", str(target), "-c", "user.name=Pavo fixture", "-c", "user.email=pavo-fixture@example.invalid", "add", ".")
        run(git, "-C", str(target), "-c", "user.name=Pavo fixture", "-c", "user.email=pavo-fixture@example.invalid", "commit", "--quiet", "-m", "clean upstream fixture")

        native = target / "crates/horizon-android/gles2-native"
        original_native_files = {
            path.name: path.read_bytes()
            for path in native.glob("*") if path.is_file()
        }
        run(sys.executable, str(PATCHER), str(target))

        build_rs = target / "crates/horizon-android/build.rs"
        build_first = build_rs.read_bytes()
        native_first = {
            path.name: path.read_bytes()
            for path in native.glob("*") if path.is_file()
        }
        assert build_first.count(b"fn main()") == 1, "build.rs must contain exactly one main entry point"
        assert b"cargo:rerun-if-changed={}" in build_first, "build.rs must track every installed native file"
        for library in (b"EGL", b"GLESv2", b"android", b"log"):
            marker = b"cargo:rustc-link-lib=" + library
            assert build_first.count(marker) == 1, f"build.rs must link {library.decode()} exactly once"
        assert len(native_first) >= len(original_native_files), "native source installation removed upstream files"

        # Every source/header named in the C++ build must exist. The rerun list
        # must be unique so Cargo rebuilds on all relevant native edits.
        build_text = build_first.decode("utf-8")
        list_start = build_text.index("for file in [")
        list_end = build_text.index("] {", list_start)
        tracked = re.findall(r'"([^"]+\.(?:h|cpp))"', build_text[list_start:list_end])
        assert tracked, "build.rs has no native rerun-if-changed inventory"
        assert len(tracked) == len(set(tracked)), "build.rs contains duplicate native rerun entries"
        compiled = re.findall(r'\.file\(native\.join\("([^"]+\.cpp)"\)\)', build_text)
        assert compiled, "build.rs does not compile any native translation units"
        assert len(compiled) == len(set(compiled)), "build.rs compiles a native translation unit more than once"
        for name in set(tracked + compiled):
            assert (native / name).is_file(), f"build.rs references missing native source/header: {name}"
        quoted_includes = set()
        for source_name in compiled:
            source_text = (native / source_name).read_text(encoding="utf-8")
            quoted_includes.update(re.findall(r'^\s*#include\s+"([^"]+)"', source_text, re.MULTILINE))
        for name in quoted_includes:
            assert (native / name).is_file(), f"native translation unit includes missing header: {name}"

        # The fixture must carry the native field-44/46 contract and the exact
        # GLES2 guaranteed vertex-uniform budget (93 of the guaranteed 128).
        terrain_h = (native / "gles2_terrain_renderer.h").read_text(encoding="utf-8")
        terrain_cpp = (native / "gles2_terrain_renderer.cpp").read_text(encoding="utf-8")
        bridge_cpp = (native / "horizon_gles2_bridge.cpp").read_text(encoding="utf-8")
        bridge_h = (native / "horizon_gles2_bridge.h").read_text(encoding="utf-8")
        frame_h = (native / "horizon_gles2_frame_v1.h").read_text(encoding="utf-8")
        for marker, source in (
            ("kMaxDynamicLights = 16", terrain_h),
            ("kGles2TerrainVertexUniformVectors == 93u", terrain_h),
            ("kGles2MinimumVertexUniformVectors = 128u", terrain_h),
            ("uniform vec4 u_dynamic_lights[16]", terrain_cpp),
            ("pavo_gles2_set_dynamic_lights", bridge_cpp),
            ("pavo_gles2_set_dynamic_lights", bridge_h),
            ("case 44u: // dynamic_lights", frame_h),
            ("kMaxFrameV1ColoredLights = 16u", frame_h),
            ("Gles2TerrainRenderer::set_emissive_layers(", terrain_cpp),
        ):
            assert marker in source, f"installed native backend is missing contract marker: {marker}"
        assert 10 + 2 * 16 + 16 + 32 + 3 == 93
        assert 93 <= 128

        run(sys.executable, str(PATCHER), str(target))
        assert build_rs.read_bytes() == build_first, "second patcher run changed generated build.rs"
        native_second = {
            path.name: path.read_bytes()
            for path in native.glob("*") if path.is_file()
        }
        assert native_second == native_first, "second patcher run changed installed native sources"

        test_field46_reverse_forward_and_marker_gate(git, Path(temporary))

    print("PASS: clean upstream install is idempotent; field46 reverse/forward apply and marker gate pass")


if __name__ == "__main__":
    main()
