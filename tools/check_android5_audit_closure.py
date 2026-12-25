#!/usr/bin/env python3
"""Static integrity check for the Android 5 / GLES2 audit inventory; not a migration-ready declaration.

This is documentation/inventory validation only. It never builds Rust, C++,
Gradle, an APK, or a diagnostic probe.
"""
from pathlib import Path
import argparse
import json
import re
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
from android5_vendor import load_vendor_pin, verify_upstream_source

ROOT = Path(__file__).resolve().parents[1]
AUDIT = ROOT / "patches/horizon-078/ANDROID5-GLES2-MASTER-REPLACEMENT-AUDIT.md"
PLATFORM_AUDIT = ROOT / "patches/horizon-078/ANDROID5-PLATFORM-AUDIO-INPUT-AUDIT.md"
FRAME_SCHEMA = ROOT / "patches/horizon-078/android5-frame-v1-source-schema.json"
WGSL_SCHEMA = ROOT / "patches/horizon-078/android5-wgsl-source-inventory.json"
WGSL_CORE_SCHEMA = ROOT / "patches/horizon-078/android5-wgsl-core-interface.json"
WIRE_SCHEMA = ROOT / "patches/horizon-078/android5-frame-v1-wire-schema.json"
VENDOR_PIN = ROOT / "patches/horizon-078/android5-upstream-vendor.json"
SOURCE_MAP = ROOT / "patches/horizon-078/android5-migration-source-map.json"
PATCHER_MAP = ROOT / "patches/horizon-078/android5-patcher-map.json"
MIGRATION_SEQUENCE = ROOT / "patches/horizon-078/android5-migration-sequence.json"
VENDOR_MANIFEST = load_vendor_pin()
PIN = VENDOR_MANIFEST["commit"]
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
    "## 27. Audit coverage checkpoint — source inventory mapped; closure not yet established",
    "## 28. Implementation readiness and external acceptance checklist",
    "## 29. Exact one-shot source replacement map",
    "## 30. Exact pinned runtime WGSL entry-point and binding inventory",
    "## 31. Core WGSL uniform and vertex interface schema",
    "## 32. Exact depth, blend, cull and target state contract",
    "## 33. Texture, framebuffer and sampler format contract",
    "## 34. Render-target lifetime and aliasing map",
    "## 35. Proposed Frame ABI v1 wire schema",
    "## 36. First-playable vanilla feature acceptance matrix",
    "## 86. Android platform, audio and input source closure (2026-12-13)",
    "## 87. Source map, patcher graph and unresolved migration dependencies (2026-12-13)",
    "## 88. Pinned Cargo path dependency graph and Android feature activation (2026-12-13)",
    "## 89. API-22 source integration, audio retry and optional narrator policy (2026-12-13)",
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
    "Do not treat this audit as closed",
    "android5-migration-source-map.json",
    "android5-patcher-map.json",
    "android5-migration-sequence.json",
    "vendored_git_tree",
    VENDOR_MANIFEST["vendored_git_tree"],
    "upstream_git_tree",
    VENDOR_MANIFEST["upstream_git_tree"],
    "ordinary tracked working snapshot with port overlays, not a gitlink",
    "GameRendererDiagnostics",
    "leaves unavailable GLES2 values null",
    "Shader-pack support is explicit (WGPU true, GLES2 false)",
    "unsupported packs reject before WGPU pack work",
    "closure is not declared",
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
    "terrain-vertex-conversion-owner",
    "TerrainVertexV1",
    "HorizonTerrainVertex",
    "Gles2TerrainVertex",
    "24-byte FFI",
    "48-byte Rust",
    "60-byte VBO",
    "not referenced by either native stream/build patcher",
    "cfg(test)-only",
    "24-byte FFI record expanded by C++",
    "android5-cargo-path-graph.json",
    "28 crates",
    "87 path edges",
    "horizon-dualsense",
    "horizon-shader-api",
    "horizon-narrator",
    "no ARMv7 cross-compilation",
    "move_cpal_to_non_android",
    "output_requested",
    "Narrator unavailable on Android",
    "native_frame_fog",
]

REQUIRED_FILES = [
    "patches/horizon-078/android5-audit/README.md",
    "patches/horizon-078/android5-prepare-pinned-manifest.py",
    "tools/test_android5_prepare_pinned_manifest_patcher.py",
    "tools/test_gles2_terrain_adapter_patcher.py",
    "patches/horizon-078/renderer-game-dispatch.py",
    "patches/horizon-078/renderer-game-lifecycle.py",
    "patches/horizon-078/gles2-screen-pass.py",
    "tools/check_android5_frame_field_inventory.py",
    "tools/check_android5_frame_source_schema.py",
    "patches/horizon-078/android5-frame-v1-source-schema.json",
    "patches/horizon-078/android5-frame-v1-wire-schema.json",
    "patches/horizon-078/android5-wgsl-source-inventory.json",
    "tools/check_android5_wgsl_source_inventory.py",
    "patches/horizon-078/android5-wgsl-core-interface.json",
    "tools/check_android5_wgsl_core_interface.py",
    "tools/check_android5_frame_contract.py",
    "tools/check_android5_live_renderer_integration.py",
    "tools/run_android5_native_runtime_tests.py",
    "tools/check_android5_loading_guard.py",
    "tools/check_android5_loading_game_handoff.py",
    "tools/test_android5_loading_game_handoff_patcher.py",
    "tools/check_android5_event_thread_ownership.py",
    "tools/check_android5_launcher_gles2_handoff.py",
    "tools/check_android5_vendor_source_integrity.py",
    "tools/check_android5_screen_pass.py",
    "tools/check_android5_renderer_frustum.py",
    "tools/test_android5_screen_pass_patcher.py",
    "patches/horizon-078/ANDROID5-GLES2-BACKEND-CONTRACT.md",
    "patches/horizon-078/ANDROID5-EGL-LIFECYCLE-CONTRACT.md",
    "patches/horizon-078/ANDROID5-GAME-FRAME-MIGRATION.md",
    "patches/horizon-078/ANDROID5-GAME-STREAMING-MIGRATION.md",
    "patches/horizon-078/ANDROID5-GAME-BACKEND-ADAPTER-AUDIT.md",
    "patches/horizon-078/ANDROID5-RENDERER-CALLSITE-INVENTORY.md",
    "patches/horizon-078/ANDROID5-PLATFORM-AUDIO-INPUT-AUDIT.md",
    "patches/horizon-078/android5-upstream-vendor.json",
    "patches/horizon-078/android5-migration-source-map.json",
    "patches/horizon-078/android5-patcher-map.json",
    "patches/horizon-078/android5-migration-sequence.json",
    "patches/horizon-078/android5-cargo-path-graph.json",
    "tools/android5_vendor.py",
    "tools/check_android5_audit_closure.py",
    "tools/check_android5_renderer_callsite_inventory.py",
    "tools/check_android5_game_loop.py",
    "tools/check_android5_platform_dependencies.py",
    "tools/test_android5_streaming_mailbox_budget_patcher.py",
    "tools/check_android5_streaming_mailbox_budget.py",
    "tools/check_gles2_terrain_shaders.py",
    "tools/check_gles2_terrain_renderer.py",
    "tools/check_gles2_embedded_shaders.py",
    "tools/check_gles2_entity_outline_shaders.py",
    "tools/test_android5_entity_outline_contract.py",
    "tools/test_android5_game_trait_object_patcher.py",
    "tools/check_android5_game_renderer_object.py",
    "tools/check_android5_game_backend_dispatch.py",
    "tools/check_android5_gles2_game_backend.py",
    "tools/check_android5_game_display_changed.py",
    "tools/test_android5_game_display_changed_patcher.py",
    "tools/check_android5_terrain_backend.py",
    "tools/test_android5_game_active_stream_patcher.py",
    "tools/check_android5_frame_v1_abi.py",
    "tools/check_android5_frame_v1_abi_patch.py",
    "tools/test_android5_frame_v1_abi_patcher.py",
    "tools/android5_glsl_contract.py",
    "tools/check_android5_colored_light_pass.py",
    "tools/check_android5_emissive_pass.py",
    "tools/check_android5_terrain_fog_metrics.py",
    "tools/test_android5_colored_light_shader_contract.py",
    "tools/test_android5_renderer_game_trait_object_patcher.py",
    "tools/test_android5_unified_lod_backend_patcher.py",
    "tools/test_android5_game_android_split_patcher.py",
    "patches/horizon-078/game/gles2_game_backend.rs",
    "patches/horizon-078/game/split_android.rs",
    "upstream/horizon-078/crates/horizon-client/src/game/shader_packs.rs",
    "upstream/horizon-078/crates/horizon-client/src/game/native_shaders.rs",
    "patches/horizon-078/renderer-frame-v1-abi.py",
    "patches/horizon-078/renderer-game-trait-object.py",
    "patches/horizon-078/renderer-game-android-split.py",
    "patches/horizon-078/android5-streaming-mailbox-budget.py",
    "patches/horizon-078/gles2-native-build.py",
    "tools/gles2-hud-prototype/app/src/main/cpp/gles2_entity_outline_contract.h",
    "tools/gles2-hud-prototype/app/src/main/cpp/gles2_entity_outline_renderer.h",
    "tools/gles2-hud-prototype/app/src/main/cpp/gles2_entity_outline_renderer.cpp",
    "tools/gles2-hud-prototype/app/src/main/cpp/CMakeLists.txt",
    "tools/gles2-hud-prototype/app/src/test/cpp/gles2_entity_outline_contract_test.cpp",
    "tools/android5_patch.py",
    ".github/workflows/pavohorizon-078-android22-diagnostic.yml",
    ".github/workflows/svc-client-check.yml",
    "UPSTREAM.md",
    ".gitmodules",
    "docs/ANDROID5_GLES2_RENDERER_PLAN.md",
    "ANDROID5_CONTINUATION_RULES.md",
    "upstream/horizon-078/AGENTS.md",
]

def fail(message: str) -> None:
    raise SystemExit(f"Android 5 GLES2 audit inventory integrity: FAIL: {message}")


def read_json(path: Path, label: str) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        fail(f"invalid {label}: {exc}")


def resolve_repo_reference(value: str, *, base: Path) -> Path:
    return (base / value).resolve()


def check_cargo_path_graph(source_map: dict) -> tuple[int, int]:
    """Rebuild the reachable Cargo path graph from pinned manifests and compare it."""
    graph_ref = source_map.get("cargo_graph", {})
    if graph_ref.get("path") != "patches/horizon-078/android5-cargo-path-graph.json":
        fail("source map has no canonical Cargo path-graph reference")
    graph_path = ROOT / graph_ref["path"]
    graph_data = read_json(graph_path, "Cargo path graph")
    if graph_data.get("schema_version") != 1 or graph_data.get("upstream_commit") != PIN:
        fail("Cargo path graph schema/upstream pin mismatch")
    root_crate = graph_data.get("root_crate")
    if root_crate != "horizon-android" or graph_ref.get("root_crate") != root_crate:
        fail("Cargo path graph root must be horizon-android")

    vendor_root = ROOT / "upstream/horizon-078"
    manifests: dict[str, Path] = {}
    for manifest in (vendor_root / "crates").glob("**/Cargo.toml"):
        source = manifest.read_text(encoding="utf-8")
        section = ""
        package_name = None
        for line in source.splitlines():
            header = re.match(r"^\s*\[([^]]+)\]\s*$", line)
            if header:
                section = header.group(1)
            elif section == "package":
                match = re.match(r'^\s*name\s*=\s*"([^\"]+)"', line)
                if match:
                    package_name = match.group(1)
                    break
        if package_name:
            if package_name in manifests:
                fail(f"duplicate Cargo package name in crate manifests: {package_name}")
            manifests[package_name] = manifest

    actual_edges: dict[tuple, dict] = {}
    adjacency: dict[str, list[str]] = {name: [] for name in manifests}
    for package_name, manifest in manifests.items():
        section = ""
        for line in manifest.read_text(encoding="utf-8").splitlines():
            header = re.match(r"^\s*\[([^]]+)\]\s*$", line)
            if header:
                section = header.group(1)
                continue
            if section == "dev-dependencies":
                continue
            if not (section in {"dependencies", "build-dependencies"} or
                    (section.startswith("target.") and section.endswith(".dependencies"))):
                continue
            match = re.match(r"^\s*([A-Za-z0-9_-]+)\s*=\s*\{(.*)\}\s*$", line)
            if not match:
                continue
            alias, body = match.groups()
            path_match = re.search(r'\bpath\s*=\s*"([^\"]+)"', body)
            if not path_match:
                continue
            target = (manifest.parent / path_match.group(1)).resolve()
            target_manifest = target if target.name == "Cargo.toml" else target / "Cargo.toml"
            if not target_manifest.is_file():
                fail(f"Cargo path dependency has no manifest: {manifest.relative_to(vendor_root)} -> {path_match.group(1)}")
            target_source = target_manifest.read_text(encoding="utf-8")
            target_match = re.search(r'(?ms)^\[package\]\s*.*?^name\s*=\s*"([^\"]+)"', target_source)
            if not target_match:
                fail(f"Cargo path dependency target has no package name: {target_manifest}")
            target_name = target_match.group(1)
            if target_name not in manifests or manifests[target_name].resolve() != target_manifest.resolve():
                fail(f"Cargo path dependency target is outside the inventoried crate set: {target_name}")
            feature_match = re.search(r"\bfeatures\s*=\s*\[([^]]*)\]", body)
            features = tuple(re.findall(r'"([^\"]+)"', feature_match.group(1))) if feature_match else ()
            default_match = re.search(r"\bdefault-features\s*=\s*(true|false)", body)
            edge = {
                "from": package_name,
                "to": target_name,
                "manifest": manifest.relative_to(vendor_root).as_posix(),
                "alias": alias,
                "section": section,
                "optional": bool(re.search(r"\boptional\s*=\s*true", body)),
                "features": list(features),
                "default_features": None if default_match is None else default_match.group(1) == "true",
            }
            key = (package_name, target_name, section, alias)
            if key in actual_edges:
                fail(f"duplicate Cargo path edge: {key}")
            actual_edges[key] = edge
            adjacency[package_name].append(target_name)

    if root_crate not in manifests:
        fail("Cargo graph root manifest is missing")
    reachable: set[str] = set()
    pending = [root_crate]
    while pending:
        current = pending.pop()
        if current in reachable:
            continue
        reachable.add(current)
        pending.extend(adjacency[current])
    dev_path_edges = 0
    for package_name in reachable:
        manifest = manifests[package_name]
        section = ""
        for line in manifest.read_text(encoding="utf-8").splitlines():
            header = re.match(r"^\s*\[([^]]+)\]\s*$", line)
            if header:
                section = header.group(1)
            elif section == "dev-dependencies" and re.match(r"^\s*[A-Za-z0-9_-]+\s*=\s*\{.*\bpath\s*=", line):
                dev_path_edges += 1
    expected_edges = {key: edge for key, edge in actual_edges.items() if edge["from"] in reachable}

    nodes = graph_data.get("nodes", [])
    node_names = [node.get("name") for node in nodes]
    if len(node_names) != len(set(node_names)) or set(node_names) != reachable:
        fail(f"Cargo graph node set differs from pinned manifests: missing={sorted(reachable - set(node_names))}, extra={sorted(set(node_names) - reachable)}")
    for node in nodes:
        expected_manifest = manifests[node["name"]].relative_to(vendor_root).as_posix()
        if node.get("manifest") != expected_manifest:
            fail(f"Cargo graph manifest path mismatch for {node['name']}")

    recorded_edges = graph_data.get("edges", [])
    recorded_by_key = {}
    for edge in recorded_edges:
        key = (edge.get("from"), edge.get("to"), edge.get("section"), edge.get("alias"))
        if key in recorded_by_key:
            fail(f"duplicate recorded Cargo path edge: {key}")
        recorded_by_key[key] = edge
    if recorded_by_key != expected_edges:
        missing = sorted(set(expected_edges) - set(recorded_by_key))
        extra = sorted(set(recorded_by_key) - set(expected_edges))
        changed = sorted(key for key in set(expected_edges) & set(recorded_by_key)
                         if recorded_by_key[key] != expected_edges[key])
        fail(f"Cargo path graph drift: missing={missing}, extra={extra}, changed={changed}")

    counts = graph_data.get("counts", {})
    expected_counts = {"crates": len(reachable), "path_edges": len(expected_edges), "dev_path_edges_excluded": dev_path_edges}
    if counts != expected_counts:
        fail(f"Cargo path graph counts mismatch: expected {expected_counts}, got {counts}")
    for key, value in expected_counts.items():
        if graph_ref.get(key) != value:
            fail(f"source map Cargo graph summary mismatch for {key}")

    android_manifest = (vendor_root / "crates/horizon-android/Cargo.toml").read_text(encoding="utf-8")
    client_manifest = (vendor_root / "crates/horizon-client/Cargo.toml").read_text(encoding="utf-8")
    mods_manifest = (vendor_root / "crates/horizon-mods/Cargo.toml").read_text(encoding="utf-8")
    narrator_source = (vendor_root / "crates/horizon-narrator/src/speech.rs").read_text(encoding="utf-8")
    required_markers = (
        (android_manifest, 'default = ["mods", "audio"]', "Android default features"),
        (android_manifest, 'controllers = []', "Android controller feature boundary"),
        (client_manifest, 'horizon-dualsense = { path = "../horizon-dualsense", optional = true }', "optional DualSense dependency"),
        (client_manifest, 'controllers = ["dep:gilrs", "dep:horizon-dualsense", "horizon-client-input/controllers"]', "client controllers feature"),
        (android_manifest, 'horizon-shader-api = { path = "../horizon-shader-api" }', "direct Android shader API dependency"),
        (android_manifest, 'horizon-narrator = { path = "../horizon-narrator" }', "direct Android narrator dependency"),
        (mods_manifest, 'index = ["dep:sha2", "dep:minisign-verify", "dep:horizon-shader-api", "dep:wasmparser"]', "mods index feature activation"),
        (narrator_source, 'Err(format!("Unsupported platform {}", std::env::consts::OS))', "Android narrator backend absence"),
    )
    for source, marker, label in required_markers:
        if marker not in source:
            fail(f"Cargo graph feature evidence changed: {label}")

    feature_notes = {item.get("crate"): item for item in graph_data.get("feature_resolution", [])}
    expected_feature_notes = {"horizon-android", "horizon-client", "horizon-client-render", "horizon-dualsense", "horizon-shader-api", "horizon-narrator", "simple-voice-chat"}
    if set(feature_notes) != expected_feature_notes:
        fail("Cargo graph feature-resolution notes are incomplete or duplicated")
    if feature_notes["horizon-dualsense"].get("status") != "optional-only; inactive under Android default features":
        fail("DualSense activation classification is incorrect")
    if feature_notes["horizon-android"].get("default_features") != ["mods", "audio"]:
        fail("Android default feature summary is incorrect")
    if feature_notes["horizon-client"].get("enabled_from_android") != ["audio", "mods"] or feature_notes["horizon-client"].get("disabled_from_android") != ["controllers"]:
        fail("Android-to-client feature forwarding summary is incorrect")
    if feature_notes["horizon-shader-api"].get("status") != "active path dependency":
        fail("shader-api activation classification is incorrect")
    if feature_notes["horizon-client-render"].get("status") != "Android audio feature uses generated OpenSL ES; CPAL is target-gated to non-Android; ARMv7 build unverified":
        fail("Android renderer audio feature classification is incorrect")
    if feature_notes["horizon-narrator"].get("status") != "unconditional path dependency; Android narrator explicitly unavailable by API-22 policy":
        fail("narrator dependency classification is incorrect")
    if feature_notes["simple-voice-chat"].get("status") != "outside vanilla Cargo graph; separate optional workflow":
        fail("Simple Voice Chat graph classification is incorrect")
    return len(reachable), len(expected_edges)


def check_source_map(pinned_source_root: Path | None = None) -> tuple[int, int, int, int, int, int, int]:
    data = read_json(SOURCE_MAP, "migration source map")
    if data.get("schema_version") != 1:
        fail("unsupported migration source-map schema version")
    target = data.get("target", {})
    expected_target = {
        "horizon": "0.7.8", "android_api": 22, "abi": "armeabi-v7a",
        "graphics": "OpenGL ES 2.0 / GLSL ES 1.00", "gpu": "Mali-450",
    }
    for key, value in expected_target.items():
        if target.get(key) != value:
            fail(f"source map target mismatch for {key}: {target.get(key)!r}")
    if target.get("hotbar_scope") != "excluded; do not modify":
        fail("source map must explicitly keep hotbar changes out of scope")
    upstream = data.get("upstream", {})
    if upstream.get("commit") != PIN or upstream.get("path") != "upstream/horizon-078":
        fail("source map upstream identity/path does not match the pinned vendor manifest")
    cargo_crate_count, cargo_edge_count = check_cargo_path_graph(data)

    subsystem_items = data.get("subsystems", [])
    subsystem_ids = [item.get("id") for item in subsystem_items]
    if len(subsystem_ids) != len(set(subsystem_ids)):
        fail("duplicate subsystem IDs in source map")
    required_subsystems = {
        "game-loop", "game-simulation", "network-runtime", "world-simulation", "entity-simulation", "world-streaming",
        "resources", "frame-v1", "renderer", "egl-lifecycle", "platform-input",
        "audio", "android-platform-packaging", "narrator", "simple-voice-chat",
    }
    if not required_subsystems.issubset(set(subsystem_ids)):
        fail(f"unclassified required subsystems: {sorted(required_subsystems - set(subsystem_ids))}")
    allowed_classifications = {"reuse", "adapt", "reimplement", "missing"}
    allowed_scopes = {"baseline", "feature-parity", "optional"}
    referenced_dependencies: set[str] = set()
    for subsystem in subsystem_items:
        sid = subsystem["id"]
        if subsystem.get("classification") not in allowed_classifications:
            fail(f"subsystem {sid} has no valid reuse/adapt/reimplement/missing classification")
        if subsystem.get("scope") not in allowed_scopes:
            fail(f"subsystem {sid} has no valid baseline/feature-parity/optional scope")
        if not subsystem.get("migration_state"):
            fail(f"subsystem {sid} has no explicit migration state")

    subsystem_by_id = {item["id"]: item for item in subsystem_items}
    audio_subsystem = subsystem_by_id.get("audio", {})
    if audio_subsystem.get("migration_state") != "opensl-es-source-adapter-integrated-target-validation-pending" or not {
        "patches/horizon-078/android-opensl-audio.py", "tools/check_android5_opensl_audio.py"
    }.issubset(set(audio_subsystem.get("local_targets", []))):
        fail("audio source-map state must describe the integrated OpenSL adapter and pending target validation")
    narrator_subsystem = subsystem_by_id.get("narrator", {})
    if narrator_subsystem.get("migration_state") != "explicitly-unavailable-optional-api22-policy" or not {
        "tools/android5_patch.py", "tools/check_android5_platform_dependencies.py"
    }.issubset(set(narrator_subsystem.get("local_targets", []))):
        fail("narrator source-map state must describe the verified API-22 unavailable policy")
    scopes = data.get("coverage_scopes", [])
    scope_ids = [item.get("id") for item in scopes]
    if len(scope_ids) != len(set(scope_ids)):
        fail("duplicate source coverage-scope IDs")
    scope_by_id = {item["id"]: item for item in scopes}
    referenced_scopes: set[str] = set()
    vendor_root = ROOT / "upstream/horizon-078"
    pinned_source_root = (pinned_source_root or vendor_root).resolve()
    for scope in scopes:
        matches = sorted(pinned_source_root.glob(scope["glob"]))
        if len(matches) != scope.get("expected_count"):
            fail(f"coverage scope {scope['id']} has {len(matches)} files, expected {scope.get('expected_count')}: {scope['glob']}")
        if not scope.get("subsystems"):
            fail(f"coverage scope {scope['id']} has no owning subsystem classification")
        for sid in scope["subsystems"]:
            if sid not in subsystem_ids:
                fail(f"coverage scope {scope['id']} refers to unknown subsystem {sid}")

    generated_paths: dict[str, dict] = {}
    for generated in data.get("generated_targets", []):
        relative = generated["path"]
        if relative in generated_paths:
            fail(f"duplicate generated target declaration: {relative}")
        if (pinned_source_root / relative).exists():
            fail(f"generated target already exists in the pinned upstream source; update its state: {relative}")
        generator = ROOT / generated["generator"]
        if not generator.is_file() or not generated.get("reason"):
            fail(f"generated target {relative} has no valid generator or rationale")
        generated_paths[relative] = generated

    vertex_abis = data.get("vertex_abis", [])
    vertex_abi_ids = [item.get("id") for item in vertex_abis]
    if len(vertex_abi_ids) != len(set(vertex_abi_ids)):
        fail("duplicate terrain/entity vertex ABI IDs")
    for abi in vertex_abis:
        raw = abi["path"]
        base = ROOT if raw.startswith(("patches/", "tools/")) else pinned_source_root
        path = resolve_repo_reference(raw, base=base)
        if not path.is_file():
            fail(f"vertex ABI {abi['id']} references missing file: {raw}")
        if abi.get("size_bytes") not in (16, 24, 36, 48, 56, 60, 80):
            fail(f"vertex ABI {abi['id']} has an unrecognized size")
        if not abi.get("boundary"):
            fail(f"vertex ABI {abi['id']} has no boundary/ownership explanation")
        content = path.read_text(encoding="utf-8")
        for marker in abi.get("symbols", []):
            if marker not in content:
                fail(f"vertex ABI {abi['id']} missing marker {marker!r} in {raw}")
        for unused_path in abi.get("unreferenced_by", []):
            unused_file = resolve_repo_reference(unused_path, base=ROOT)
            if not unused_file.is_file():
                fail(f"vertex ABI {abi['id']} unreferenced_by path missing: {unused_path}")
            if abi["type"] in unused_file.read_text(encoding="utf-8"):
                fail(f"vertex ABI {abi['id']} is now referenced by {unused_path}; update the ownership map")
    vertex_abi_ids = set(vertex_abi_ids)
    conversions = data.get("vertex_conversions", [])
    conversion_ids = [item.get("id") for item in conversions]
    if len(conversion_ids) != len(set(conversion_ids)):
        fail("duplicate terrain/entity vertex conversion IDs")
    for conversion in conversions:
        if conversion.get("input_abi") not in vertex_abi_ids or conversion.get("output_abi") not in vertex_abi_ids:
            fail(f"vertex conversion {conversion['id']} has an unresolved input/output ABI")
        raw = conversion["path"]
        path = resolve_repo_reference(raw, base=ROOT if raw.startswith(("patches/", "tools/")) else pinned_source_root)
        if not path.is_file():
            fail(f"vertex conversion {conversion['id']} references missing file: {raw}")
        content = path.read_text(encoding="utf-8")
        for marker in conversion.get("symbols", []):
            if marker not in content:
                fail(f"vertex conversion {conversion['id']} missing marker {marker!r} in {raw}")
        if not conversion.get("semantics"):
            fail(f"vertex conversion {conversion['id']} lacks an explicit conversion contract")

    dependency_items = data.get("dependencies", [])
    dependency_ids = [item.get("id") for item in dependency_items]
    if len(dependency_ids) != len(set(dependency_ids)):
        fail("duplicate dependency IDs in source map")
    dependency_set = set(dependency_ids)
    dependency_by_id = {item["id"]: item for item in dependency_items}
    handoff = dependency_by_id.get("egl-single-owner-game-handoff", {}).get("blocker", "")
    frame = dependency_by_id.get("frame-v1-full-consumer", {}).get("blocker", "")
    streaming = dependency_by_id.get("streaming-and-lod-policy", {}).get("blocker", "")
    if not all(("transfers that same Runtime" in handoff,
                "Game.native_backend" in handoff,
                "transferred exactly once" in frame,
                "not a blanket Loading::finish handoff guard" in streaming)):
        fail("source-map handoff state must distinguish the integrated Loading->Game Runtime transfer from incomplete Frame/pass parity")
    stale_handoff_claims = (
        "Game still does not own this Runtime",
        "target-specific Game owner and Loading-to-Game handoff are not yet complete",
        "native initializer is not reached from Loading::finish",
        "Loading::finish must remain fail-closed",
        "Loading::finish still blocks live world entry",
    )
    for did in ("frame-v1-full-consumer", "egl-single-owner-game-handoff", "streaming-and-lod-policy"):
        blocker = dependency_by_id[did].get("blocker", "")
        for stale in stale_handoff_claims:
            if stale in blocker:
                fail(f"source-map dependency {did} contains stale handoff claim: {stale}")
    lifecycle = subsystem_by_id.get("egl-lifecycle", {})
    lifecycle_targets = set(lifecycle.get("local_targets", []))
    required_handoff_targets = {
        "patches/horizon-078/renderer-game-native-slot.py",
        "patches/horizon-078/renderer-game-active-frame.py",
        "patches/horizon-078/renderer-game-active-stream.py",
        "patches/horizon-078/renderer-game-active-entities.py",
        "patches/horizon-078/renderer-game-android-split.py",
        "patches/horizon-078/renderer-loading-game-handoff.py",
    }
    if not required_handoff_targets.issubset(lifecycle_targets):
        fail("EGL lifecycle source map omits active Game backend or Loading handoff patchers")
    entity_targets = set(subsystem_by_id.get("entity-simulation", {}).get("local_targets", []))
    if "patches/horizon-078/renderer-game-active-entities.py" not in entity_targets:
        fail("entity simulation source map omits active-backend vanilla/mod block-entity dispatch")
    if dependency_by_id.get("android-audio-output", {}).get("state") != "partial":
        fail("Android audio output dependency must remain partial until ARMv7 build and device acceptance")
    if dependency_by_id.get("android-narrator-tts", {}).get("state") != "unsupported-explicitly":
        fail("Android narrator dependency must be explicitly unsupported for the API-22 vanilla profile")
    unresolved = []
    allowed_dependency_states = {"resolved", "partial", "missing", "candidate", "blocked", "unsupported-explicitly"}
    for dependency in dependency_items:
        did = dependency["id"]
        state = dependency.get("state")
        if state not in allowed_dependency_states:
            fail(f"dependency {did} has an unknown/unclassified state {state!r}")
        if state != "resolved":
            unresolved.append(did)
            for key in ("blocker", "acceptance", "evidence"):
                if not dependency.get(key):
                    fail(f"unresolved dependency {did} lacks {key} evidence")
    for subsystem in subsystem_items:
        sid = subsystem["id"]
        for scope_id in subsystem.get("coverage_scopes", []):
            if scope_id not in scope_by_id:
                fail(f"subsystem {sid} references missing coverage scope {scope_id}")
            if sid not in scope_by_id[scope_id].get("subsystems", []):
                fail(f"coverage scope {scope_id} does not classify owner subsystem {sid}")
            referenced_scopes.add(scope_id)
        for did in subsystem.get("dependencies", []):
            if did not in dependency_set:
                fail(f"subsystem {sid} references unresolved/unknown dependency ID {did}")
            referenced_dependencies.add(did)
        for item in subsystem.get("sources", []) + subsystem.get("callers", []):
            raw = item["path"]
            if raw.startswith("../../"):
                path = resolve_repo_reference(raw, base=SOURCE_MAP.parent)
            else:
                path = resolve_repo_reference(raw, base=pinned_source_root)
            if not path.is_file():
                fail(f"subsystem {sid} references nonexistent source/caller file: {raw}")
            source = path.read_text(encoding="utf-8")
            for marker in item.get("symbols", []):
                if marker not in source:
                    fail(f"subsystem {sid} unresolved source/caller symbol {marker!r} in {raw}")
        for raw in subsystem.get("local_targets", []):
            if not resolve_repo_reference(raw, base=ROOT).is_file():
                fail(f"subsystem {sid} references nonexistent local target/patcher: {raw}")
        for missing in subsystem.get("missing_targets", []):
            if resolve_repo_reference(missing["path"], base=ROOT).exists():
                fail(f"subsystem {sid} target is no longer missing; update the map: {missing['path']}")
            if not missing.get("reason"):
                fail(f"subsystem {sid} missing target has no reason: {missing['path']}")
        for missing in subsystem.get("missing_symbols", []):
            path = resolve_repo_reference(missing["path"], base=ROOT)
            if not path.is_file():
                fail(f"subsystem {sid} missing-symbol check references nonexistent file: {missing['path']}")
            if missing["symbol"] in path.read_text(encoding="utf-8"):
                fail(f"subsystem {sid} symbol marked missing now exists; update the map: {missing['symbol']}")
        for missing in subsystem.get("missing_files", []):
            path = resolve_repo_reference(missing["path"], base=SOURCE_MAP.parent)
            if path.exists():
                fail(f"subsystem {sid} file marked missing now exists; update the map: {missing['path']}")
            if not missing.get("reason"):
                fail(f"subsystem {sid} missing file has no blocker reason: {missing['path']}")
    if referenced_scopes != set(scope_ids):
        fail(f"unreferenced source coverage scopes: {sorted(set(scope_ids) - referenced_scopes)}")
    if referenced_dependencies != dependency_set:
        fail(f"unreferenced migration dependencies: {sorted(dependency_set - referenced_dependencies)}")
    document_path_count = check_document_path_references(generated_paths, pinned_source_root)
    return len(scopes), len(subsystem_items), len(unresolved), len(vertex_abis), document_path_count, cargo_crate_count, cargo_edge_count


def check_document_path_references(generated_paths: dict[str, dict], pinned_source_root: Path) -> int:
    """Resolve literal file paths in audit Markdown, including declared outputs.

    Pair shorthand such as `foo.h/.cpp` is expanded to both files. Generated
    paths are accepted only when their exact generator is declared above and
    the output is still absent from the pinned upstream tree.
    """
    upstream = pinned_source_root.resolve()
    cpp_root = ROOT / "tools/gles2-hud-prototype/app/src/main/cpp"
    suffixes = (
        ".rs", ".wgsl", ".cpp", ".h", ".py", ".toml", ".json", ".xml",
        ".gradle", ".java", ".patch", ".yml", ".yaml", ".md", ".sh",
        ".kt", ".cmake",
    )
    documents = sorted((ROOT / "patches/horizon-078").glob("*.md"))
    documents += sorted((ROOT / "docs").glob("ANDROID5*.md"))
    documents.append(ROOT / "UPSTREAM.md")
    checked: set[tuple[str, str]] = set()
    for document_path in documents:
        content = document_path.read_text(encoding="utf-8")
        for raw in re.findall(r"`([^`]+)`", content):
            token = raw.strip().replace("\\", "/")
            if not token.lower().endswith(suffixes) or "/" not in token:
                continue
            if any(part in token for part in ("...", "*", "{", "}", "<", ">", "$", "://")):
                continue
            token = re.sub(r":\d+(?:[-–]\d+)?$", "", token)
            key = (str(document_path.relative_to(ROOT)), token)
            if key in checked:
                continue
            checked.add(key)

            variants = [token]
            if token.endswith(".h/.cpp"):
                base = token[:-len(".h/.cpp")]
                variants = [base + ".h", base + ".cpp"]
            elif token.endswith(".cpp/.h"):
                base = token[:-len(".cpp/.h")]
                variants = [base + ".h", base + ".cpp"]

            resolved = True
            for variant in variants:
                normalized = variant
                if normalized.startswith("horizon-client-render/"):
                    normalized = "crates/" + normalized
                if normalized.startswith("horizon-client/"):
                    normalized = "crates/" + normalized
                if normalized in generated_paths:
                    if (upstream / normalized).exists():
                        fail(f"generated path unexpectedly exists in pinned upstream source: {normalized}")
                    continue
                candidates = [ROOT / normalized, upstream / normalized]
                if normalized.startswith("src/"):
                    candidates.extend((
                        upstream / "crates/horizon-client-render" / normalized,
                        upstream / "crates/horizon-client" / normalized,
                    ))
                if normalized.startswith("gfx/"):
                    candidates.append(upstream / "crates/horizon-client-render/src" / normalized)
                if normalized.startswith("game/"):
                    candidates.append(upstream / "crates/horizon-client/src" / normalized)
                if normalized.startswith("android/"):
                    candidates.append(upstream / "crates/horizon-client/src" / normalized)
                if normalized.startswith("crates/"):
                    candidates.append(upstream / normalized)
                if normalized.startswith("packaging/"):
                    candidates.append(upstream / normalized)
                if normalized.startswith("tools/"):
                    candidates.append(ROOT / normalized)
                if "/" not in normalized:
                    candidates.extend((cpp_root / normalized, ROOT / "patches/horizon-078" / normalized))
                if normalized.startswith("horizon-client-render/"):
                    candidates.append(upstream / "crates" / normalized)
                if not any(candidate.is_file() for candidate in candidates):
                    resolved = False
                    break
            if not resolved:
                fail(f"unresolved literal path reference in {key[0]}: {raw}")
    return len(checked)


def check_patcher_map() -> tuple[int, int]:
    data = read_json(PATCHER_MAP, "patcher map")
    workflow_path = ROOT / data["diagnostic_workflow"]
    svc_path = ROOT / data["separate_feature_workflow"]
    workflow = workflow_path.read_text(encoding="utf-8")
    svc_workflow = svc_path.read_text(encoding="utf-8")
    for watched_path in (
        "tools/android5_vendor.py", "upstream/horizon-078/**", "UPSTREAM.md",
        ".gitmodules", ".github/workflows/svc-client-check.yml",
    ):
        if f'"{watched_path}"' not in workflow:
            fail(f"diagnostic workflow path filter does not watch {watched_path}")
    expected_order = data.get("diagnostic_workflow_order", [])
    invoked = re.findall(r"python3 patches/horizon-078/([A-Za-z0-9_-]+\.py)", workflow)
    actual_order = list(dict.fromkeys(invoked))
    if actual_order != expected_order:
        fail(f"diagnostic patcher order drift: actual={actual_order!r}, map={expected_order!r}")
    patchers = data.get("patchers", [])
    files = [item.get("file") for item in patchers]
    if len(files) != len(set(files)):
        fail("duplicate patcher inventory entries")
    actual_files = {path.name for path in (ROOT / "patches/horizon-078").glob("*.py")}
    if set(files) != actual_files:
        fail(f"unclassified/missing patchers: unclassified={sorted(actual_files - set(files))}, stale={sorted(set(files) - actual_files)}")
    status_values = {"active-diagnostic-workflow", "deferred-required", "deferred-optional", "separate-feature-workflow"}
    file_set = set(files)
    statuses = {item["file"]: item.get("status") for item in patchers}
    for item in patchers:
        filename = item["file"]
        status = item.get("status")
        if status not in status_values:
            fail(f"patcher {filename} is not classified")
        if not item.get("reason"):
            fail(f"patcher {filename} has no status rationale")
        for dependency in item.get("depends_on", []):
            if dependency not in file_set:
                fail(f"patcher {filename} has unresolved dependency {dependency}")
        if status == "active-diagnostic-workflow" and filename not in actual_order:
            fail(f"active patcher {filename} is not invoked by the diagnostic workflow")
        if status == "separate-feature-workflow" and f"patches/horizon-078/{filename}" not in svc_workflow:
            fail(f"separate-feature patcher {filename} is not invoked by its declared workflow")
        if status in {"deferred-required", "deferred-optional"} and (filename in actual_order or f"patches/horizon-078/{filename}" in svc_workflow):
            fail(f"deferred patcher {filename} is already invoked; update its workflow status")

    validation_tools = data.get("validation_tools", [])
    validation_files = [item.get("file") for item in validation_tools]
    if len(validation_files) != len(set(validation_files)):
        fail("duplicate validation tool inventory entries")
    for item in validation_tools:
        filename = item.get("file")
        dependency = item.get("runs_after")
        if not filename or not (ROOT / "tools" / filename).is_file():
            fail(f"validation tool is missing: {filename}")
        if not item.get("purpose"):
            fail(f"validation tool {filename} has no purpose")
        if dependency not in file_set or dependency not in actual_order:
            fail(f"validation tool {filename} has an unresolved patcher prerequisite: {dependency}")
        patcher_call = f"python3 patches/horizon-078/{dependency}"
        validator_call = f"python3 tools/{filename}"
        if patcher_call not in workflow or validator_call not in workflow:
            fail(f"validation tool {filename} is not invoked with its prerequisite in the diagnostic workflow")
        if workflow.find(validator_call) < workflow.find(patcher_call):
            fail(f"validation tool {filename} runs before its patcher prerequisite {dependency}")

    # Check dependency cycles for the complete patcher graph.
    graph = {item["file"]: item.get("depends_on", []) for item in patchers}
    visiting: set[str] = set()
    visited: set[str] = set()

    def visit(node: str) -> None:
        if node in visiting:
            fail(f"patcher dependency cycle includes {node}")
        if node in visited:
            return
        visiting.add(node)
        for dependency in graph[node]:
            visit(dependency)
        visiting.remove(node)
        visited.add(node)

    for filename in files:
        visit(filename)

    order_index = {filename: index for index, filename in enumerate(actual_order)}
    for filename in actual_order:
        for dependency in graph[filename]:
            if dependency in order_index and order_index[dependency] > order_index[filename]:
                fail(f"workflow invokes {filename} before its dependency {dependency}")
    for item in data.get("preparatory_tools", []):
        if not resolve_repo_reference(item["file"], base=ROOT).is_file():
            fail(f"patcher map references missing preparatory tool {item['file']}")
        if not item.get("purpose"):
            fail(f"preparatory tool {item['file']} has no purpose")
    if "git submodule update --init --depth 1 upstream/horizon-078" in svc_workflow:
        fail("SVC workflow still treats the vendored Horizon tree as a submodule")
    if "git -C upstream/horizon-078 apply" in svc_workflow:
        fail("SVC workflow applies patches through a nonexistent nested Git checkout")
    return len(files), len(actual_order)


def check_migration_sequence() -> int:
    data = read_json(MIGRATION_SEQUENCE, "migration sequence")
    steps = data.get("steps", [])
    ids = [item.get("id") for item in steps]
    if len(ids) != len(set(ids)):
        fail("duplicate migration sequence step IDs")
    if [item.get("order") for item in steps] != list(range(1, len(steps) + 1)):
        fail("migration sequence order must be contiguous and explicit")
    order = {item["id"]: item["order"] for item in steps}
    states = {"completed-static", "pending", "authorization-required", "authorized"}
    for step in steps:
        sid = step["id"]
        if step.get("state") not in states:
            fail(f"migration step {sid} has no valid state")
        if not step.get("deliverables") or not step.get("acceptance"):
            fail(f"migration step {sid} lacks deliverables or objective acceptance")
        for dependency in step.get("depends_on", []):
            if dependency not in order:
                fail(f"migration step {sid} has unresolved dependency {dependency}")
            if order[dependency] >= order[sid]:
                fail(f"migration sequence is not topological: {sid} precedes dependency {dependency}")
    handoff_progress = " ".join(
        item for sid in ("hud-loading", "game-launcher-handoff")
        for item in next((step.get("progress", []) for step in steps if step.get("id") == sid), [])
    )
    if "transfers that same EGL Runtime exactly once" not in handoff_progress:
        fail("migration sequence must record the completed Loading-owned EGL Runtime transfer")
    for stale in ("Loading::finish remains fail-closed", "world handoff stays fail-closed", "blocks live GLES2 handoff"):
        if stale in handoff_progress:
            fail("migration sequence contains stale Loading handoff blocker: " + stale)
    if not any("hotbar" in item.lower() for item in data.get("invariants", [])):
        fail("migration sequence lost the explicit hotbar exclusion")
    if steps[-2].get("state") not in {"authorization-required", "authorized"} or steps[-1].get("state") != "authorization-required":
        fail("ARMv7 build must remain authorization-gated or explicitly authorized; physical device acceptance must remain authorization-gated")
    if steps[-2].get("state") == "authorized" and not steps[-2].get("authorization"):
        fail("ARMv7 build is marked authorized without a recorded user authorization")
    return len(steps)

def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--upstream-root",
        type=Path,
        required=True,
        help="clean checkout of the pinned upstream commit; CI supplies this separately from the port snapshot",
    )
    args = parser.parse_args()
    try:
        vendor = load_vendor_pin()
        vendor_identity = verify_upstream_source(ROOT / vendor["vendored_path"], PIN)
        upstream_identity = verify_upstream_source(args.upstream_root, PIN)
    except (OSError, RuntimeError) as exc:
        fail(f"upstream vendor identity is not verified: {exc}")
    workflow = WORKFLOW.read_text(encoding="utf-8")
    validation_job_gate = "if: ${{ github.event_name == 'push' || (github.event_name == 'workflow_dispatch' && inputs.run_validation) }}"
    armv7_push_build_gate = "if: (github.event_name == 'push' && contains(github.event.head_commit.message, '[armv7-validation]')) || (github.event_name == 'workflow_dispatch' && inputs.run_validation && inputs.build_armv7_library)"
    armv7_build_command = 'cargo "+$RUST_TOOLCHAIN" build --release --manifest-path crates/horizon-android/Cargo.toml --target armv7-linux-androideabi --lib --no-default-features --features audio,android5-low-memory'
    x86_push_build_gate = "if: (github.event_name == 'push' && contains(github.event.head_commit.message, '[x86-api22-validation]')) || (github.event_name == 'workflow_dispatch' && inputs.run_validation && inputs.build_x86_library)"
    x86_build_command = 'cargo "+$RUST_TOOLCHAIN" build --release --manifest-path crates/horizon-android/Cargo.toml --target i686-linux-android --lib --no-default-features --features audio,android5-low-memory'
    apk_gate = "if: github.event_name == 'workflow_dispatch' && inputs.run_validation && inputs.build_diagnostic_apk"
    if validation_job_gate not in workflow:
        fail("Android 5 API-22 source integration must run on pushes or explicit validation dispatches")
    if ("build_armv7_library:" not in workflow
            or workflow.count("inputs.run_validation && inputs.build_armv7_library") != 5
            or workflow.count(armv7_push_build_gate) != 4
            or workflow.count(armv7_build_command) != 1):
        fail("ARMv7/API-22 build and artifact steps must all require the manual input or one-shot [armv7-validation] commit marker")
    sdk_setup_name = "- name: Install API-22 NDK and Rust ARMv7 target for the explicitly requested library build"
    sdk_setup_start = workflow.find(sdk_setup_name)
    sdk_setup_end = workflow.find("\n      - ", sdk_setup_start + 1) if sdk_setup_start >= 0 else -1
    sdk_setup = workflow[sdk_setup_start:sdk_setup_end if sdk_setup_end >= 0 else len(workflow)]
    if ("[android5-apk-validation]" not in sdk_setup
            or "uses: android-actions/setup-android@v3" not in sdk_setup):
        fail("public APK validation must provision Android SDK command-line tools before sdkmanager")
    if ("build_x86_library:" not in workflow
            or workflow.count("inputs.run_validation && inputs.build_x86_library") != 5
            or workflow.count(x86_push_build_gate) != 5
            or workflow.count(x86_build_command) != 1):
        fail("x86/API-22 emulator build and artifact steps must all require the manual input or one-shot [x86-api22-validation] commit marker")
    source_job_header = "  armv7-api22:\n"
    if source_job_header not in workflow:
        fail("missing Android 5 API-22 source-integration job")
    source_job = workflow.split(source_job_header, 1)[1]
    if "name: Android 5 API-22 source integration and optional ARMv7/x86 library builds" not in source_job:
        fail("the API-22 job must identify the native-library build as optional, not an APK or gameplay release")
    for target_setup in (
        'rustup toolchain install "$RUST_TOOLCHAIN" --profile minimal --target armv7-linux-androideabi',
        'rustup target add --toolchain "$RUST_TOOLCHAIN" armv7-linux-androideabi',
        'rustup target list --toolchain "$RUST_TOOLCHAIN" --installed | grep -Fx armv7-linux-androideabi',
        'echo "RUST_TOOLCHAIN=$RUST_TOOLCHAIN" >> "$GITHUB_ENV"',
    ):
        if target_setup not in source_job:
            fail(f"ARMv7 build must install and verify the target for Horizon's pinned Rust toolchain: {target_setup}")
    for target_setup in (
        'rustup toolchain install "$RUST_TOOLCHAIN" --profile minimal --target i686-linux-android',
        'rustup target add --toolchain "$RUST_TOOLCHAIN" i686-linux-android',
        'rustup target list --toolchain "$RUST_TOOLCHAIN" --installed | grep -Fx i686-linux-android',
    ):
        if target_setup not in source_job:
            fail(f"x86 emulator build must install and verify the target for Horizon's pinned Rust toolchain: {target_setup}")
    live_gate_at = source_job.find("tools/check_android5_live_renderer_integration.py")
    build_at = source_job.find("Build the ARMv7 API-22 Android native library (no APK)")
    x86_build_at = source_job.find("Build the x86 API-22 Android native library for emulator testing (no APK)")
    if live_gate_at < 0 or build_at < 0 or build_at < live_gate_at or x86_build_at < live_gate_at:
        fail("the optional ARMv7/x86 library builds must run only after the live-renderer source gate")
    live_gate_start = source_job.find("- name: Check live GLES2 integration readiness (non-blocking for compile)")
    live_gate_end = source_job.find("\n      - name:", live_gate_start + 1) if live_gate_start >= 0 else -1
    live_gate_step = source_job[live_gate_start:live_gate_end] if live_gate_start >= 0 and live_gate_end > live_gate_start else ""
    if "id: live_renderer_gate" not in live_gate_step or "continue-on-error: true" not in live_gate_step:
        fail("the live-renderer gate must remain fail-closed but non-blocking for compile validation")
    if "steps.live_renderer_gate.outcome == 'failure'" not in source_job or "Report incomplete live GLES2 integration without blocking compile" not in source_job:
        fail("the compile workflow must report, not hide, an incomplete live GLES2 integration gate")
    if ("VALIDATION_MODE: static-only" not in source_job
            or "VALIDATION_MODE=armv7-api22-library" not in source_job
            or "VALIDATION_MODE=x86-api22-emulator-library" not in source_job):
        fail("pushes must remain static-only while explicitly requested ARMv7/x86 library builds report their own modes")
    apk_build_markers = (
        "assembleDebug", "assembleRelease", "assembleDebugAndroidTest",
        "name: Build diagnostic APK",
        "name: Upload diagnostic APK",
    )
    if any(marker.lower() in workflow.lower() for marker in apk_build_markers):
        if workflow.count(apk_gate) < 3:
            fail("any diagnostic APK preparation, build and artifact upload steps must each remain explicitly manual")
    native_artifact_start = source_job.find("- name: Upload the ARMv7 API-22 native library artifact")
    native_artifact_end = source_job.find("\n      - name:", native_artifact_start + 1) if native_artifact_start >= 0 else -1
    native_artifact_step = source_job[native_artifact_start:native_artifact_end] if native_artifact_start >= 0 and native_artifact_end > native_artifact_start else ""
    if (armv7_push_build_gate not in native_artifact_step
            or "libhorizon_android.so" not in source_job
            or "libc++_shared.so" not in source_job
            or "SHA256SUMS.txt" not in source_job
            or '(cd "$artifact_dir" && sha256sum libhorizon_android.so libc++_shared.so > SHA256SUMS.txt)' not in source_job
            or "if-no-files-found: error" not in native_artifact_step):
        fail("the ARMv7 native library and its required libc++ runtime must be checksummed with portable relative paths and uploaded only under the same explicit validation gate")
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
    platform_document = PLATFORM_AUDIT.read_text(encoding="utf-8")
    for evidence in (
        "CPAL 0.16",
        "API 26",
        "Oboe 0.6",
        "OpenSL ES",
        "sound_cache_budget",
        "android_gamepad.rs",
        "audio-permission.patch",
        "Narrator unavailable on Android",
        "explicitly unavailable optional feature",
        "first-playable vanilla blocker",
    ):
        if evidence.lower() not in platform_document.lower():
            fail(f"platform/audio/input audit is missing evidence: {evidence}")
    for relative in (
        "upstream/horizon-078/crates/horizon-client-render/src/audio.rs",
        "upstream/horizon-078/crates/horizon-client-render/src/sound_engine.rs",
        "upstream/horizon-078/crates/horizon-client-render/src/android_runtime.rs",
        "upstream/horizon-078/crates/horizon-client-render/src/android_gamepad.rs",
        "upstream/horizon-078/crates/horizon-client-render/src/touch.rs",
        "upstream/horizon-078/crates/horizon-client/src/game/android_input.rs",
        "upstream/horizon-078/crates/horizon-client/src/game/pad.rs",
        "upstream/horizon-078/crates/horizon-client/src/android/native_ime.rs",
        "upstream/horizon-078/crates/horizon-client/src/music.rs",
        "upstream/horizon-078/crates/horizon-narrator/src/speech.rs",
        "upstream/horizon-078/packaging/android/java/dev/horizon/android/HorizonActivity.java",
    ):
        if not (ROOT / relative).is_file():
            fail(f"missing platform/audio/input source audited: {relative}")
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
    if wire.get("descriptor_layout", {}).get("PavoGles2FrameV1", {}).get("size_x86") != 40:
        fail("Frame ABI v1 i686 descriptor size must be 40 bytes")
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
    # Cross-check all source/caller symbols, patcher workflow states, dependency
    # IDs and the one-pass migration DAG against the actual repository tree.
    pinned_source_root = args.upstream_root
    scope_count, subsystem_count, unresolved_count, vertex_abi_count, document_path_count, cargo_crate_count, cargo_edge_count = check_source_map(pinned_source_root)
    patcher_count, workflow_patcher_count = check_patcher_map()
    migration_step_count = check_migration_sequence()
    for schema_path in (FRAME_SCHEMA, WGSL_SCHEMA, WGSL_CORE_SCHEMA):
        schema_data = read_json(schema_path, schema_path.name)
        if schema_data.get("upstream_commit") != PIN:
            fail(f"{schema_path.name} is pinned to a different upstream commit")
    if vendor.get("repository") not in (ROOT / "UPSTREAM.md").read_text(encoding="utf-8"):
        fail("UPSTREAM.md does not record the canonical source repository")
    if "https://github.com/horizon-rust/horizon" not in workflow:
        fail("diagnostic workflow does not clone the canonical pinned source repository")
    gitmodules = (ROOT / ".gitmodules").read_text(encoding="utf-8")
    if "upstream/horizon-078" in gitmodules:
        fail("Horizon vendor source must remain a tracked tree, not a submodule")
    # The audit must keep source coverage, unresolved implementation dependencies
    # and external acceptance as distinct states; it must not declare closure.
    normalized_document = re.sub(r"\s+", " ", document)
    if "do not treat this audit as closed" not in normalized_document.lower():
        fail("document must not declare the audit closed while source/dependency blockers remain")
    if not re.search(r"implementation readiness", document, re.I) or not re.search(r"remains open", document, re.I):
        fail("document no longer distinguishes implementation readiness from audit closure")
    if not re.search(r"not a claim that the native\s+renderer already implements", document, re.I | re.S):
        fail("document lost the distinction between source inventory and implementation")
    print(
        "Android 5 GLES2 source-map integrity: PASS "
        f"({len(REQUIRED_SECTIONS)} required sections, {len(REQUIRED_EVIDENCE)} evidence anchors, "
        f"{scope_count} source scopes, {subsystem_count} classified subsystems, "
        f"{vertex_abi_count} verified terrain/entity vertex ABIs, "
        f"{cargo_crate_count} Cargo crates/{cargo_edge_count} reachable path edges, "
        f"{document_path_count} literal documentation path references, "
        f"{unresolved_count} explicitly unresolved dependencies, "
        f"{patcher_count} classified patchers/{workflow_patcher_count} workflow patchers, "
        f"{migration_step_count} ordered migration steps; "
        f"71 Frame fields + {len(schema['nested_types'])} nested types + "
        f"{len(schema['layout_assertions'])} vertex strides + "
        f"{len(modules)} WGSL modules + {sum(len(m['structs']) for m in core_wgsl['modules'])} core WGSL structs + "
        f"{len(core_wgsl['uniform_layouts'])} uniform layouts; "
        f"pinned upstream {PIN}, {vendor_identity}; {upstream_identity}). "
        "Audit closure and migration readiness remain OPEN; no compilation performed."
    )

if __name__ == "__main__":
    main()
