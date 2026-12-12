#!/usr/bin/env python3
"""Exercise Frame v1 Rust patcher output, idempotence and overwrite protection."""
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
PATCHER = ROOT / "patches/horizon-078/renderer-frame-v1-abi.py"
CHECKER = ROOT / "tools/check_android5_frame_v1_abi_patch.py"


def run(script: Path, root: Path, expected: int = 0) -> subprocess.CompletedProcess:
    result = subprocess.run([sys.executable, str(script), str(root)], text=True, capture_output=True)
    if (result.returncode == 0) != (expected == 0):
        raise AssertionError(
            f"{script.name} returned {result.returncode}, expected {expected}\n"
            f"stdout: {result.stdout}\nstderr: {result.stderr}"
        )
    return result


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="pavo-frame-v1-") as temporary:
        root = Path(temporary)
        source = root / "crates/horizon-client-render/src"
        source.mkdir(parents=True)
        (source / "lib.rs").write_text("pub mod frame;\n", encoding="utf-8")
        (source / "frame.rs").write_text("// fixture Frame module\n", encoding="utf-8")

        run(PATCHER, root)
        run(CHECKER, root)
        lib_before = (source / "lib.rs").read_bytes()
        module = source / "gles2_frame_v1.rs"
        rust_test = root / "frame_v1_abi_tests"
        compiled = subprocess.run(
            ["rustc", "--edition=2021", "--test", str(module), "-o", str(rust_test)],
            text=True, capture_output=True,
        )
        if compiled.returncode != 0:
            raise AssertionError(
                "generated Rust Frame v1 module did not compile\\n"
                f"stdout: {compiled.stdout}\\nstderr: {compiled.stderr}"
            )
        executed = subprocess.run([str(rust_test)], text=True, capture_output=True)
        if executed.returncode != 0:
            raise AssertionError(
                "generated Rust Frame v1 unit tests failed\\n"
                f"stdout: {executed.stdout}\\nstderr: {executed.stderr}"
            )
        module_before = module.read_bytes()

        # A second clean application must not duplicate declarations or rewrite output.
        run(PATCHER, root)
        run(CHECKER, root)
        if (source / "lib.rs").read_bytes() != lib_before:
            raise AssertionError("patcher is not idempotent for lib.rs")
        if module.read_bytes() != module_before:
            raise AssertionError("patcher is not idempotent for generated Rust module")

        # Refuse to overwrite an unrelated source file at the destination.
        module.write_text("// user-owned conflicting file\n", encoding="utf-8")
        run(PATCHER, root, expected=1)
    print("PASS: generated Rust Frame v1 module compiles and its arena/layout tests pass.")
    print("PASS: Rust Frame v1 patcher installs atomically, is idempotent and refuses ambiguous ownership.")


if __name__ == "__main__":
    main()
