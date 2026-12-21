#!/usr/bin/env python3
"""Verify native GLES2 LOD queue patcher idempotence and partial-state recovery."""

from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]
PATCHER = ROOT / "patches/horizon-078/gles2-native-lod-queue.py"
API_REL = Path("crates/horizon-render-api/src/lib.rs")
EGL_REL = Path("crates/horizon-client/src/android/gles2_egl.rs")


def require(condition: bool, message: str) -> None:
    if not condition:
        raise SystemExit("FAIL: " + message)


def copy_fixture(source: Path, destination: Path) -> None:
    for relative in (API_REL, EGL_REL):
        src = source / relative
        dst = destination / relative
        require(src.is_file(), f"generated source is missing {relative}")
        dst.parent.mkdir(parents=True, exist_ok=True)
        # The patcher reads and rewrites text files. Normalize fixture copies
        # to LF so byte-idempotence is tested identically on Windows and CI.
        dst.write_text(src.read_text(encoding="utf-8"), encoding="utf-8", newline="\n")


def run_patcher(root: Path) -> None:
    subprocess.run([sys.executable, str(PATCHER), str(root)], check=True)


def remove_rust_function(source: str, name: str) -> str:
    marker = f"fn {name}("
    start = source.find(marker)
    require(start >= 0, f"cannot find {name} definition to simulate partial state")
    brace = source.find("{", start)
    require(brace >= 0, f"cannot find body for {name}")
    depth = 0
    end = -1
    for index in range(brace, len(source)):
        if source[index] == "{":
            depth += 1
        elif source[index] == "}":
            depth -= 1
            if depth == 0:
                end = index + 1
                break
    require(end > start, f"cannot find closing brace for {name}")
    while end < len(source) and source[end] == "\n":
        end += 1
    return source[:start] + source[end:]


def snapshot(root: Path) -> tuple[bytes, bytes]:
    # Patcher writes use the host's native newline convention. Compare source
    # content, not CRLF-vs-LF transport differences, on Windows and Linux.
    return tuple(
        path.read_text(encoding="utf-8").replace("\r\n", "\n").encode("utf-8")
        for path in (root / API_REL, root / EGL_REL)
    )


def main() -> None:
    parser_source = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else None
    require(parser_source is not None and parser_source.is_dir(), "pass the generated Android source root")

    with tempfile.TemporaryDirectory(prefix="android5-lod-queue-idempotence-") as temporary:
        temp = Path(temporary)

        full_root = temp / "already-patched"
        copy_fixture(parser_source, full_root)
        run_patcher(full_root)
        after_first = snapshot(full_root)
        run_patcher(full_root)
        after_second = snapshot(full_root)
        require(after_first == after_second, "reapplying the native LOD queue patcher changed an already-patched source")
        full_egl = (full_root / EGL_REL).read_text(encoding="utf-8")
        remove_start = full_egl.find("    pub(crate) fn remove_column(")
        clear_start = full_egl.find("    pub(crate) fn clear_sections(", remove_start)
        remove_method = full_egl[remove_start:clear_start]
        require(remove_start >= 0 and clear_start > remove_start,
                "could not isolate repaired column-removal method")
        require(remove_method.count("self.in_flight_lod_bytes = 0;") == 1
                and remove_method.count("self.in_flight_lod_operations = 0;") == 1,
                "full-source repair did not extend the existing column invalidation with in-flight accounting")
        require(remove_method.count("if next_revision != self.detail_revision {") == 1,
                "full-source repair duplicated the existing column invalidation conditional")

        partial_root = temp / "partial-helper-state"
        copy_fixture(parser_source, partial_root)
        # The test is self-contained: accept both the workflow's already-
        # patched input and the fresh stream-adapter output before queue setup.
        run_patcher(partial_root)
        egl_path = partial_root / EGL_REL
        partial = egl_path.read_text(encoding="utf-8")
        partial = remove_rust_function(partial, "lod_queue_peak_with_largest_pending")
        partial = remove_rust_function(partial, "lod_queue_retry_pending_bytes")
        in_flight_marker = "self.in_flight_lod_bytes = in_flight_bytes;"
        require(partial.count(in_flight_marker) == 1,
                "generated queue should contain exactly one in-flight commit point")
        partial = partial.replace(in_flight_marker, "// simulated old queue missing in-flight commit", 1)
        largest_pending_marker = "lod_queue_peak_with_largest_pending(measured, largest_pending, self.in_flight_lod_bytes)"
        require(partial.count(largest_pending_marker) == 1,
                "generated queue should contain exactly one largest-pending accounting gate")
        partial = partial.replace(largest_pending_marker,
                                  "lod_queue_peak_within_budget(measured, self.in_flight_lod_bytes)", 1)
        # Also simulate a partially migrated adapter: remove the new queue
        # dispatch methods but retain a later-stage cutout policy. In the real
        # clean-source workflow this capability is added by the subsequent
        # gles2-native-lod-cutout patcher, so model that state explicitly here.
        cutout_default = "    fn supports_cutout_columns(&self) -> bool { false }\n"
        cutout_supported = """    fn supports_cutout_columns(&self) -> bool { true }

    fn set_native_cutout_columns(
        &mut self,
        _generation: WindowGeneration,
        _columns: Option<Vec<(i32, i32)>>,
    ) -> Result<(), horizon_render_api::RenderBackendError> {
        Ok(())
    }
"""
        if cutout_default in partial:
            require(partial.count(cutout_default) == 1,
                    "pre-cutout adapter should contain one conservative capability")
            partial = partial.replace(cutout_default, cutout_supported, 1)
        else:
            # Also accept the actual later-stage chain state, where the
            # cutout patcher has already installed the supported method.
            require(partial.count("fn supports_cutout_columns(&self) -> bool { true }") == 1,
                    "adapter should expose exactly one known cutout capability")
            require(partial.count("fn set_native_cutout_columns(") == 1,
                    "later-stage adapter should expose exactly one cutout setter")
        partial = remove_rust_function(partial, "queue_native_lod")
        partial = remove_rust_function(partial, "queue_native_lod_removal")
        partial = remove_rust_function(partial, "upload_queued_native_lods")
        # Queue repair must preserve the supported capability and setter
        # rather than replacing them with the conservative unsupported stub.
        cutout_marker = "    fn supports_cutout_columns(&self) -> bool { true }"
        require(partial.count(cutout_marker) == 1,
                "generated adapter should contain exactly one supported cutout capability method")
        egl_path.write_text(partial, encoding="utf-8")

        run_patcher(partial_root)
        repaired = egl_path.read_text(encoding="utf-8")
        require(repaired.count("fn lod_queue_peak_with_largest_pending(") == 1,
                "partial-state repair did not restore exactly one largest-pending helper")
        require(repaired.count("fn lod_queue_retry_pending_bytes(") == 1,
                "partial-state repair did not restore exactly one retry-byte helper")
        require(repaired.count(in_flight_marker) == 1,
                "partial-state repair did not replace the old queue with in-flight accounting")
        require(repaired.count(largest_pending_marker) == 1,
                "partial-state repair did not restore the largest-pending staging reservation gate")
        require(repaired.count(cutout_marker) == 1,
                "partial-state repair changed the existing cutout capability")
        require(repaired.count("fn set_native_cutout_columns(") == 1,
                "partial-state repair removed the existing cutout-column setter")
        for method in ("fn queue_native_lod(", "fn queue_native_lod_removal(",
                       "fn upload_queued_native_lods("):
            require(repaired.count(method) == 1,
                    f"partial-state repair did not restore exactly one {method} method")
        repaired_snapshot = snapshot(partial_root)
        run_patcher(partial_root)
        require(snapshot(partial_root) == repaired_snapshot,
                "reapplying after partial-state repair was not byte-idempotent")

    print("PASS native LOD queue patcher full idempotence and partial-helper recovery")


if __name__ == "__main__":
    main()
