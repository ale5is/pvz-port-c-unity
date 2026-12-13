#!/usr/bin/env python3
"""Static integrity check for the Android 5 / GLES2 audit inventory; not a migration-ready declaration.

This is documentation/inventory validation only. It never builds Rust, C++,
Gradle, an APK, or a diagnostic probe.
"""
from pathlib import Path
import json
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
AUDIT = ROOT / "patches/horizon-078/ANDROID5-GLES2-MASTER-REPLACEMENT-AUDIT.md"
FRAME_SCHEMA = ROOT / "patches/horizon-078/android5-frame-v1-source-schema.json"
WGSL_SCHEMA = ROOT / "patches/horizon-078/android5-wgsl-source-inventory.json"
WGSL_CORE_SCHEMA = ROOT / "patches/horizon-078/android5-wgsl-core-interface.json"
WIRE_SCHEMA = ROOT / "patches/horizon-078/android5-frame-v1-wire-schema.json"
PIN = "68a2c4dd1b9a9e511ad3758a79ab772b6f9e5b29"
WORKFLOW = ROOT / ".github/workflows/pavohorizon-078-android22-diagnostic.yml"

REQUIRED_SECTIONS = [
    "## 15. Concrete Game and Android Launcher WGPU escape-hatch inventory",
    "## 16. Pinned upstream shader inventory and GLES2 conversion policy",
    "## 17. Current native shader and bridge coverage versus upstream",
    "## 18. One-GiB memory audit: measured constants, caps and missing budget owner",
    "## 19. Terrain streaming and mesh conversion: exact data contract and losses",
    "## 20. Exact upstream frame preparation and render-pass dependency graph",
    "## 21. Entity, item, particle and material conversion ledger",
    "## 22. HUD, atlas, animation and resource-pack lifecycle",
    "## 23. EGL ownership, API-22 lifecycle and device acceptance",
    "## 24. Final audit-to-implementation handoff checklist",
    "## 25. Proposed interface decisions: ABI, Frame dispatch and shader ownership",
    "## 26. External acceptance evidence after source readiness",
    "## 27. Audit closure declaration — source specification closed; implementation readiness remains open",
    "## 28. Implementation readiness and external acceptance checklist",
    "## 29. Exact one-shot source replacement map",
    "## 30. Exact pinned runtime WGSL entry-point and binding inventory",
    "## 31. Core WGSL uniform and vertex interface schema",
    "## 32. Exact depth, blend, cull and target state contract",
    "## 33. Texture, framebuffer and sampler format contract",
    "## 34. Render-target lifetime and aliasing map",
    "## 35. Proposed Frame ABI v1 wire schema",
    "## 36. First-playable vanilla feature acceptance matrix",
    "## 31. Core WGSL uniform and vertex interface schema",
]

REQUIRED_EVIDENCE = [
    "PavoGles2FrameV1",
    "visibility: u64",
    "chunk_fade",
    "EGL_CONTEXT_LOST",
    "Mali-450",
    "Philips QM152E",
    "resource-pack",
    "OIT",
    "peak PSS/RSS",
    "every Frame field",
    "positive and negative",
    "No APK build or device test",
    "PavoSliceV1",
    "android5-frame-v1-source-schema.json",
    "check_android5_frame_source_schema.py",
    "android5-wgsl-source-inventory.json",
    "check_android5_wgsl_source_inventory.py",
    "camera | DVec3",
    "eye_rotation | [f32; 2]",
    "size 48, alignment 8",
    "Exact 44-byte",
    "PavoFrameFieldV1",
    "PavoGles2FrameV1",
    "ARMv7 offsets",
    "gfx/frame_gen/optical_flow.wgsl",
    "world_post.wgsl",
    "transactional",
    "Philips QM152E installation",
    "The source audit and one-pass migration specification are closed",
    "the audit specification is closed;",
    "shader migration ledger",
    "shader source inventory",
    "Call-site map",
    "Patch sequence",
    "nested payload manifest",
    "wire schema",
    "128 declared entry points",
    "139 group/binding",
    "terrain.wgsl",
    "entity.wgsl",
    "exact parameter/return signatures",
    "android5-wgsl-core-interface.json",
    "WeatherTime",
    "Uniform record layouts",
    "Varying limits and flat interpolation",
    "Resource binding conversion",
    "GL_GEQUAL",
    "GL_LEQUAL",
    "glBlendFuncSeparate",
    "CRUMBLING_BLEND",
    "Translucent terrain writes depth",
    "Gles2EntityVertex",
    "360 bytes per quad",
    "44 bytes",
    "60-byte",
    "GL_OES_rgb8_rgba8",
    "GL_OES_depth_texture",
    "glCheckFramebufferStatus",
    "transactional replacement",
    "World depth",
    "OIT bounds/transmittance/accumulation",
    "TAA history previous/next",
    "On allocation failure",
    "android5-frame-v1-wire-schema.json",
    "36 numeric value tags",
    "25 nested records",
    "field-local arena",
    "paired ARMv7 size/offset assertions",
    "First-playable vanilla feature acceptance matrix",
    "Required rows marked incomplete are",
    "pre-enabled server-pack texture regression",
    "offsets/sizes of 11 uniform",
    "source vertex stride inventory",
    "paired Rust/C++ assertions",
]

REQUIRED_FILES = [
    "patches/horizon-078/renderer-game-dispatch.py",
    "patches/horizon-078/renderer-game-lifecycle.py",
    "tools/check_android5_frame_field_inventory.py",
    "tools/check_android5_frame_source_schema.py",
    "patches/horizon-078/android5-frame-v1-source-schema.json",
    "patches/horizon-078/android5-frame-v1-wire-schema.json",
    "patches/horizon-078/android5-wgsl-source-inventory.json",
    "tools/check_android5_wgsl_source_inventory.py",
    "patches/horizon-078/android5-wgsl-core-interface.json",
    "tools/check_android5_wgsl_core_interface.py",
    "tools/check_android5_frame_contract.py",
    "patches/horizon-078/ANDROID5-GLES2-BACKEND-CONTRACT.md",
    "patches/horizon-078/ANDROID5-EGL-LIFECYCLE-CONTRACT.md",
    "patches/horizon-078/ANDROID5-GAME-FRAME-MIGRATION.md",
    "patches/horizon-078/ANDROID5-GAME-STREAMING-MIGRATION.md",
    "patches/horizon-078/ANDROID5-GAME-BACKEND-ADAPTER-AUDIT.md",
    "patches/horizon-078/ANDROID5-RENDERER-CALLSITE-INVENTORY.md",
    ".github/workflows/pavohorizon-078-android22-diagnostic.yml",
    "ANDROID5_CONTINUATION_RULES.md",
]

def fail(message: str) -> None:
    raise SystemExit(f"Android 5 GLES2 audit inventory integrity: FAIL: {message}")

def main() -> None:
    workflow = WORKFLOW.read_text(encoding="utf-8")
    manual_armv7_gate = "if: ${{ github.event_name == 'workflow_dispatch' && inputs.run_validation }}"
    push_armv7_gate = "if: ${{ github.event_name == 'push' || (github.event_name == 'workflow_dispatch' && inputs.run_validation) }}"
    apk_gate = "if: github.event_name == 'workflow_dispatch' && inputs.run_validation && inputs.build_diagnostic_apk"
    if manual_armv7_gate not in workflow or push_armv7_gate in workflow or "[armv7-validation]" in workflow:
        fail("ARMv7/API-22 full-source compilation must remain explicit workflow_dispatch validation until the live GLES2 Game renderer is complete")
    apk_build_markers = (
        "assembleDebug", "assembleRelease", "assembleDebugAndroidTest",
        "actions/upload-artifact", "name: Build diagnostic APK",
        "name: Upload diagnostic APK",
    )
    if any(marker.lower() in workflow.lower() for marker in apk_build_markers):
        if workflow.count(apk_gate) < 3:
            fail("any diagnostic APK preparation, build and artifact upload steps must each remain explicitly manual")
    if not AUDIT.is_file():
        fail(f"missing audit document: {AUDIT.relative_to(ROOT)}")
    document = AUDIT.read_text(encoding="utf-8")
    if PIN not in document:
        fail(f"pinned upstream revision {PIN} is not recorded")
    for section in REQUIRED_SECTIONS:
        if section not in document:
            fail(f"missing section: {section}")
    for evidence in REQUIRED_EVIDENCE:
        if evidence.lower() not in document.lower():
            fail(f"missing evidence/acceptance term: {evidence}")
    for relative in REQUIRED_FILES:
        if not (ROOT / relative).is_file():
            fail(f"missing referenced implementation/verification file: {relative}")
    continuation_rules = (ROOT / "ANDROID5_CONTINUATION_RULES.md").read_text(encoding="utf-8")
    for required_rule in ("ANTES DE CADA CONTINUACIÓN", "No fingir duración ni actividad", "Corregir y continuar", "Loading → Game"):
        if required_rule.lower() not in continuation_rules.lower():
            fail(f"continuation rules are missing required instruction: {required_rule}")
    if not FRAME_SCHEMA.is_file():
        fail("missing exact pinned Frame source schema manifest")
    try:
        schema = json.loads(FRAME_SCHEMA.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        fail(f"invalid Frame source schema manifest: {exc}")
    if schema.get("field_count") != 71 or len(schema.get("fields", [])) != 71:
        fail("Frame source schema must contain exactly 71 fields")
    if len(schema.get("nested_types", [])) != 24:
        fail("Frame source schema must contain all 24 nested payload records/enums")
    if len(schema.get("layout_assertions", [])) != 7:
        fail("Frame source schema must contain all 7 vertex stride assertions")
    if not WGSL_SCHEMA.is_file():
        fail("missing pinned runtime WGSL source inventory")
    try:
        wgsl = json.loads(WGSL_SCHEMA.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        fail(f"invalid WGSL source inventory: {exc}")
    modules = wgsl.get("modules", [])
    if len(modules) != 24:
        fail(f"WGSL source inventory must contain 24 runtime modules, found {len(modules)}")
    if sum(len(module.get("entry_points", [])) for module in modules) != 128:
        fail("WGSL source inventory must contain 128 declared entry points")
    if sum(len(module.get("entrypoint_signatures", [])) for module in modules) != 128:
        fail("WGSL source inventory must contain all 128 exact entrypoint signatures")
    if sum(len(module.get("bindings", [])) for module in modules) != 139:
        fail("WGSL source inventory must contain 139 binding declarations")
    if not WGSL_CORE_SCHEMA.is_file():
        fail("missing core WGSL uniform/vertex interface manifest")
    try:
        core_wgsl = json.loads(WGSL_CORE_SCHEMA.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        fail(f"invalid core WGSL interface manifest: {exc}")
    if len(core_wgsl.get("modules", [])) != 10:
        fail("core WGSL interface manifest must cover 10 core modules")
    if sum(len(module.get("structs", [])) for module in core_wgsl["modules"]) != 22:
        fail("core WGSL interface manifest must contain 22 struct layouts")
    if len(core_wgsl.get("uniform_layouts", [])) != 11:
        fail("core WGSL interface manifest must contain 11 uniform record layouts")
    if not WIRE_SCHEMA.is_file():
        fail("missing Frame ABI v1 wire schema")
    try:
        wire = json.loads(WIRE_SCHEMA.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        fail(f"invalid Frame ABI v1 wire schema: {exc}")
    if len(wire.get("fields", [])) != 71 or [field.get("id") for field in wire["fields"]] != list(range(1, 72)):
        fail("Frame ABI v1 wire schema must contain ordered field IDs 1..71")
    if len(wire.get("value_type_ids", {})) != 36:
        fail("Frame ABI v1 wire schema must contain 36 numeric value tags")
    if len(wire.get("record_layouts", [])) != 25:
        fail("Frame ABI v1 wire schema must contain 25 nested record layouts")
    if wire.get("descriptor_layout", {}).get("PavoGles2FrameV1", {}).get("size_armv7") != 48:
        fail("Frame ABI v1 ARMv7 descriptor size must be 48 bytes")
    tags = wire.get("value_type_ids", {})
    if sorted(tags.values()) != list(range(1, 37)) or len(set(tags.values())) != 36:
        fail("Frame ABI v1 numeric value tags must be unique and contiguous 1..36")
    source_fields = [(field["id"], field["name"], field["rust_type"]) for field in schema["fields"]]
    wire_fields = [(field["id"], field["name"], field["rust_type"]) for field in wire["fields"]]
    if source_fields != wire_fields:
        fail("Frame ABI wire fields do not exactly match pinned source field manifest")
    for field in wire["fields"]:
        if field.get("value_type") not in tags or field.get("value_type_id") != tags[field["value_type"]]:
            fail(f"Frame ABI field has an unknown/mismatched value tag: {field['name']}")
        if field.get("optional") != field.get("empty_count_means_none"):
            fail(f"Frame ABI optional count semantics mismatch: {field['name']}")
    record_names = set()
    for record in wire["record_layouts"]:
        if record["name"] in record_names:
            fail(f"duplicate Frame ABI record layout: {record['name']}")
        record_names.add(record["name"])
        # The authoritative wire schema stores record fields as compact
        # [name, offset, size] tuples; accept object form only for forward
        # compatibility with an expanded schema representation.
        fields = sorted(
            record["fields"],
            key=lambda item: item[1] if isinstance(item, list) else item["offset"],
        )
        cursor = 0
        for item in fields:
            name, offset, size = (item[0], item[1], item[2]) if isinstance(item, list) else (
                item["name"], item["offset"], item["size"]
            )
            if offset < cursor:
                fail(f"overlapping Frame ABI record field: {record['name']}.{name}")
            cursor = offset + size
        if cursor != record["size"]:
            fail(f"Frame ABI record size mismatch: {record['name']} ends at {cursor}, size={record['size']}")
    # The audit must keep the distinction between completed source inventory
    # and incomplete implementation/device acceptance explicit.
    normalized_document = re.sub(r"\s+", " ", document)
    if "the audit specification is closed; the gles2 gameplay migration and target-device acceptance are not" not in normalized_document.lower():
        fail("document lost the explicit audit-closure versus implementation-readiness boundary")
    if not re.search(r"implementation readiness remains open", document, re.I):
        fail("document no longer distinguishes implementation readiness from audit closure")
    if not re.search(r"not a claim that the native\s+renderer already implements", document, re.I | re.S):
        fail("document lost the distinction between source inventory and implementation")
    print(
        "Android 5 GLES2 audit inventory integrity: PASS "
        f"({len(REQUIRED_SECTIONS)} sections, {len(REQUIRED_EVIDENCE)} evidence anchors, "
        f"71 Frame fields + {len(schema['nested_types'])} nested types + "
        f"{len(schema['layout_assertions'])} vertex strides + "
        f"{len(modules)} WGSL modules + {sum(len(m['structs']) for m in core_wgsl['modules'])} core WGSL structs + "
        f"{len(core_wgsl['uniform_layouts'])} uniform layouts; "
        f"pinned upstream {PIN}). "
        "Migration readiness remains OPEN per section 28; no compilation performed."
    )

if __name__ == "__main__":
    main()
