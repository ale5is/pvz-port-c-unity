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
        ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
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
if len(assignments) != 1 or not loads or min(loads) <= assignments[0]:
    raise SystemExit(
        "Live renderer audit must initialize render_api exactly once before every read"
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
