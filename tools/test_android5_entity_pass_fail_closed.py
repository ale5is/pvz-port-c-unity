#!/usr/bin/env python3
"""Compile and run the Frame v1 entity-span/shadow-only fail-closed regression."""
import shutil
import subprocess
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SOURCE = (ROOT / "patches/horizon-078/gles2-native-build.py").read_text(encoding="utf-8")


def rust_function(marker: str) -> str:
    start = SOURCE.index(marker)
    opening = SOURCE.index("{", start)
    depth = 0
    for index in range(opening, len(SOURCE)):
        if SOURCE[index] == "{":
            depth += 1
        elif SOURCE[index] == "}":
            depth -= 1
            if depth == 0:
                return SOURCE[start:index + 1]
    raise SystemExit(f"Unterminated Rust function: {marker}")

predicate = "fn entity_passes_unsupported(entity_span_count: usize, shadow_only_count: usize) -> bool"
if predicate not in SOURCE:
    raise SystemExit("Frame v1 entity-pass fail-closed predicate is missing")

predicate_start = SOURCE.index(predicate)
predicate_end = SOURCE.index("\n}", predicate_start) + 2
predicate_body = SOURCE[predicate_start:predicate_end]
if "entity_span_count != 0 || shadow_only_count != 0" not in predicate_body:
    raise SystemExit("Entity spans and shadow-only geometry must each independently reject the frame")

runtime_start = SOURCE.index("pub(crate) fn render_terrain_and_hud(")
runtime_end = SOURCE.index("self.begin_frame(generation, frame_clear)?;", runtime_start)
runtime = SOURCE[runtime_start:runtime_end]
guard = "entity_passes_unsupported(frame.entity_spans.len(), frame.shadow_only.len())"
if guard not in runtime:
    raise SystemExit("Runtime does not route field 41/51 through the fail-closed predicate")
if "!frame.entity_spans.is_empty() || !frame.shadow_only.is_empty()" in runtime:
    raise SystemExit("Runtime retained the duplicated inline entity-pass guard")
preflight_error = "if let Some(pass) = unsupported"
error_return = "return Err(format!(\"GLES2 partial frame cannot render {pass} yet\"));"
if not runtime.index(guard) < runtime.index(preflight_error) < runtime.index(error_return):
    raise SystemExit("Unsupported entity passes must be classified before the preflight error return")

tests = SOURCE[SOURCE.index("mod detail_coverage_tests {"):]
for marker in (
    "fn entity_passes_fail_closed_before_frame_clear()",
    "!super::entity_passes_unsupported(0, 0)",
    "super::entity_passes_unsupported(1, 0)",
    "super::entity_passes_unsupported(0, 1)",
    "super::entity_passes_unsupported(1, 1)",
):
    if marker not in tests:
        raise SystemExit(f"Rust entity-pass regression test is missing {marker}")

rustc = shutil.which("rustc")
if not rustc:
    raise SystemExit("rustc is required to execute the Frame v1 entity-pass truth-table regression")
predicate_source = rust_function(predicate)
test_source = rust_function("fn entity_passes_fail_closed_before_frame_clear()")
fixture = predicate_source + "\n#[cfg(test)] mod regression {\n#[test]\n" + test_source + "\n}\n"
with tempfile.TemporaryDirectory(prefix="pavo-frame-v1-entity-pass-") as temporary:
    binary = Path(temporary) / "entity-pass-regression.exe"
    compiled = subprocess.run(
        [rustc, "--edition=2021", "--test", "-o", str(binary), "-"],
        input=fixture,
        capture_output=True,
        text=True,
        check=False,
    )
    if compiled.returncode:
        raise SystemExit("Frame v1 entity-pass regression did not compile:\n" + compiled.stderr)
    executed = subprocess.run([str(binary)], capture_output=True, text=True, check=False)
    if executed.returncode:
        raise SystemExit("Frame v1 entity-pass truth table failed:\n" + executed.stdout + executed.stderr)

print("Frame v1 field 41/51 Rust truth table passed; Runtime rejects unsupported passes before begin_frame/frame clear.")
