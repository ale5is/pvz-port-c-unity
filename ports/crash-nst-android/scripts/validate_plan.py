#!/usr/bin/env python3
"""Repository hygiene checks for the Crash Android workstream."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
REQUIRED = [
    ROOT / "README.md",
    ROOT / "docs" / "PORTING_PLAN.md",
    ROOT / "docs" / "MOTO_G20_COMPATIBILITY.md",
    ROOT / "docs" / "GITHUB_ACTIONS.md",
]
FORBIDDEN_SUFFIXES = {
    ".nsp", ".xci", ".nsz", ".xcz", ".nca", ".tik", ".keys",
    ".nup", ".rom", ".pak", ".igz", ".bk2", ".firmware",
}

def main() -> int:
    errors = []
    for path in REQUIRED:
        if not path.is_file():
            errors.append(f"Missing required planning document: {path.relative_to(ROOT)}")

    for path in ROOT.rglob("*"):
        if not path.is_file():
            continue
        if path.suffix.lower() in FORBIDDEN_SUFFIXES:
            errors.append(
                "Proprietary game dump/key/asset file must not be committed: "
                + str(path.relative_to(ROOT))
            )

    if errors:
        for error in errors:
            print(f"ERROR: {error}")
        return 1

    print("Crash Android planning structure: OK")
    print("No prohibited game dumps, keys, archives or extracted assets found.")
    return 0

if __name__ == "__main__":
    sys.exit(main())
