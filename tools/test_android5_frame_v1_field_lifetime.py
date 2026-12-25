#!/usr/bin/env python3
"""Compile-check that native Frame v1 field pointers cannot be copied out of their owner."""
import shutil
import subprocess
import tempfile
from pathlib import Path

repo = Path(__file__).resolve().parents[1]
source = (repo / "patches/horizon-078/gles2-native-build.py").read_text(encoding="utf-8")

view_start = source.find("#[repr(C)]\npub(crate) struct NativeFrameFieldViewV1 {")
view_end = source.find("\n}", view_start)
if view_start < 0 or view_end < 0:
    raise SystemExit("NativeFrameFieldViewV1 declaration is missing")
view_prefix = source[max(0, view_start - 96):view_start]
view_decl = source[view_start:view_end + 2]
view_impl_start = source.find("impl NativeFrameFieldViewV1 {", view_end)
view_impl_end = source.find("\n}", view_impl_start)
if view_impl_start < 0 or view_impl_end < 0:
    raise SystemExit("NativeFrameFieldViewV1 accessor implementation is missing")
view_impl = source[view_impl_start:view_impl_end + 2]
if "#[derive(Clone, Copy)]" in view_prefix:
    raise SystemExit("NativeFrameFieldViewV1 must not implement Copy")
if "pub(crate) fn element_count(&self) -> u32" not in view_impl:
    raise SystemExit("NativeFrameFieldViewV1 must expose its validated element count through an accessor")

owner_start = source.find("pub(crate) struct NativeFrameFieldViews<'frame> {")
owner_end = source.find("\n}", owner_start)
impl_start = source.find("impl NativeFrameFieldViews<'_> {")
impl_end = source.find("\n}", impl_start)
if min(owner_start, owner_end, impl_start, impl_end) < 0:
    raise SystemExit("NativeFrameFieldViews owner/field accessor is missing")
owner_decl = source[owner_start:owner_end + 2].replace(
    "horizon_client_render::gles2_frame_v1::PavoGles2FrameV1",
    "PavoGles2FrameV1",
)
owner_impl = source[impl_start:impl_end + 2]
if "fields: [NativeFrameFieldViewV1; 71]" not in owner_decl:
    raise SystemExit("Native field view owner no longer stores the fixed 71-entry table")
if "pub(crate) data:" in view_decl:
    raise SystemExit("Raw Frame v1 pointers must remain private to the native module")

rustc = shutil.which("rustc")
if not rustc:
    raise SystemExit("rustc is required for the Frame v1 field lifetime regression test")

prefix = """struct PavoGles2FrameV1;
"""
initializer = """
fn make_views<'frame>(frame: &'frame PavoGles2FrameV1) -> NativeFrameFieldViews<'frame> {
    let fields = std::array::from_fn(|_| NativeFrameFieldViewV1 {
        field_id: 35,
        value_type: 0,
        element_count: 1,
        element_stride: 84,
        element_type: 0,
        payload_bytes: 84,
        data: std::ptr::null(),
    });
    NativeFrameFieldViews {
        fields,
        descriptor_address: frame as *const _ as usize,
        frame_id: 1,
        window_generation: 1,
        _frame: std::marker::PhantomData,
    }
}
"""
valid = """
fn borrow_while_owner_is_alive() {
    let frame = PavoGles2FrameV1;
    let views = make_views(&frame);
    let field = views.field(35).unwrap();
    let _count = field.element_count();
    let _pointer = field.data;
}
"""
copy_escape = """
fn copy_pointer_out_of_owner() {
    let frame = PavoGles2FrameV1;
    let copied = {
        let views = make_views(&frame);
        *views.field(35).unwrap()
    };
    let _escaped_pointer = copied.data;
}
"""

with tempfile.TemporaryDirectory(prefix="pavo-frame-v1-lifetime-") as temporary:
    root = Path(temporary)
    valid_rs = root / "valid.rs"
    valid_rs.write_text(
        prefix + view_decl + "\n" + view_impl + "\n" + owner_decl + "\n" + owner_impl + "\n" + initializer + valid,
        encoding="utf-8",
    )
    result = subprocess.run(
        [rustc, "--edition=2021", "--crate-type=lib", str(valid_rs), "-o", str(root / "valid.rlib")],
        capture_output=True,
        text=True,
    )
    if result.returncode:
        raise SystemExit("Valid borrowed field access failed to compile:\n" + result.stderr)

    invalid_rs = root / "copy_escape.rs"
    invalid_rs.write_text(
        prefix + view_decl + "\n" + view_impl + "\n" + owner_decl + "\n" + owner_impl + "\n" + initializer + copy_escape,
        encoding="utf-8",
    )
    result = subprocess.run(
        [rustc, "--edition=2021", "--crate-type=lib", str(invalid_rs), "-o", str(root / "invalid.rlib")],
        capture_output=True,
        text=True,
    )
    if result.returncode == 0:
        raise SystemExit("Rust allowed a Frame v1 raw-pointer view to be copied out of its owner")
    if "cannot move out of a shared reference" not in result.stderr and "does not implement the Copy trait" not in result.stderr:
        raise SystemExit("Copy-escape fixture failed for an unexpected reason:\n" + result.stderr)

print("Frame v1 field-view borrow compiles; copying its raw pointer out of the owner is rejected.")
