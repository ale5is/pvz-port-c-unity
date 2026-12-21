#!/usr/bin/env python3
"""Syntax-check Android patch tooling without executing patchers or building Rust."""
import ast
from pathlib import Path

root = Path(__file__).resolve().parents[1]
groups = (
    root / "patches/horizon-078",
    root / "tools",
)
files = sorted({
    path
    for folder in groups
    for path in folder.glob("*.py")
    if path.name.startswith(("renderer-", "gles2-", "check_android5_", "check_gles2_"))
})
if not files:
    raise SystemExit("No Android renderer patchers or static checkers were discovered")

for path in files:
    try:
        # Python source files may carry a UTF-8 BOM; treat it as an encoding
        # signature rather than passing U+FEFF into the Python parser.
        ast.parse(path.read_text(encoding="utf-8-sig"), filename=str(path))
    except SyntaxError as error:
        raise SystemExit(
            f"Python tooling syntax error in {path.relative_to(root)}:"
            f"{error.lineno}:{error.offset}: {error.msg}"
        ) from error

audit = root / "tools/check_android5_live_renderer_integration.py"
tree = ast.parse(audit.read_text(encoding="utf-8"), filename=str(audit))
assignments = [
    node.lineno
    for node in ast.walk(tree)
    if isinstance(node, ast.Assign)
    and any(isinstance(target, ast.Name) and target.id == "render_api" for target in node.targets)
]
loads = [
    node.lineno
    for node in ast.walk(tree)
    if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load) and node.id == "render_api"
]
if not assignments or not loads or min(loads) <= min(assignments):
    raise SystemExit(
        "Live renderer audit must initialize render_api before its first read"
    )

audit_source = audit.read_text(encoding="utf-8")
if (
    "The separately authorized ARMv7/API-22 native-library-only cross-compile may still run" not in audit_source
    or "No Android-target compilation, APK packaging, or device validation is permitted" in audit_source
):
    raise SystemExit(
        "Live-renderer blocker diagnostics must distinguish the authorized library-only cross-compile "
        "from APK packaging and device validation"
    )

workflow = root / ".github/workflows/pavohorizon-078-android22-diagnostic.yml"
workflow_lines = workflow.read_text(encoding="utf-8").splitlines()
step_name = None
run_keys = 0
for line_number, line in enumerate(workflow_lines, 1):
    if line.startswith("      - name: "):
        if step_name is not None and run_keys > 1:
            raise SystemExit(
                f"Workflow step {step_name!r} has {run_keys} run keys; "
                "combine commands into one run block"
            )
        step_name = line.removeprefix("      - name: ").strip()
        run_keys = 0
    elif line.startswith("        run:"):
        run_keys += 1
if step_name is not None and run_keys > 1:
    raise SystemExit(
        f"Workflow step {step_name!r} has {run_keys} run keys; "
        "combine commands into one run block"
    )

print(
    f"PASS: parsed {len(files)} Android renderer patchers/checkers; "
    "live-renderer audit source ordering is valid."
)
