#!/usr/bin/env python3
"""Check native GLES2 frame ownership, supported pass coverage, fail-closed gaps and GL state contracts."""
import re
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from android5_frame_gate_contract import required_frame_gate_blockers

if len(sys.argv) != 2:
    raise SystemExit("usage: check_android5_live_renderer_integration.py <horizon-source-root>")
root = Path(sys.argv[1]).resolve()
repo_root = Path(__file__).resolve().parents[1]

def read(relative: str) -> str:
    path = root / relative
    if not path.is_file():
        raise SystemExit(f"BLOCKED: required upstream source is missing: {relative}")
    return path.read_text(encoding="utf-8")

def read_repo(relative: str) -> str:
    path = repo_root / relative
    if not path.is_file():
        raise SystemExit(f"BLOCKED: required repository source is missing: {relative}")
    return path.read_text(encoding="utf-8")

blockers = []
game = read("crates/horizon-client/src/game.rs")
remote_game = read("crates/horizon-client/src/game/remote.rs")
render_api = read("crates/horizon-render-api/src/lib.rs")
native_game_backend_source = read("crates/horizon-client/src/android/gles2_game_backend.rs")
android5_post_effects = (
    '#[cfg(all(target_os = "android", feature = "android5-low-memory"))]\n'
    '    fn requested_post_effects(&self) -> Vec<String> {\n'
    '        Vec::new()\n'
)
desktop_post_effects = (
    '#[cfg(not(all(target_os = "android", feature = "android5-low-memory")))]\n'
    '    fn requested_post_effects(&self) -> Vec<String> {'
)
android5_menu_blur = (
    '#[cfg(all(target_os = "android", feature = "android5-low-memory"))]\n'
    '    fn menu_blur(&self) -> Option<f32> {\n'
    '        None\n'
)
desktop_menu_blur = (
    '#[cfg(not(all(target_os = "android", feature = "android5-low-memory")))]\n'
    '    fn menu_blur(&self) -> Option<f32> {'
)
for marker, description in (
    (android5_post_effects, "Android5 must omit WGPU end_of_frame/server post-effect requests"),
    (desktop_post_effects, "desktop WGPU post-effect request behavior must remain compiled"),
    (android5_menu_blur, "Android5 must not request WGPU menu-blur targets"),
    (desktop_menu_blur, "desktop WGPU menu-blur behavior must remain compiled"),
):
    if marker not in game:
        blockers.append(description)
streaming_contract = read_repo("patches/horizon-078/ANDROID5-GAME-STREAMING-MIGRATION.md")
backend_adapter_audit = read_repo("patches/horizon-078/ANDROID5-GAME-BACKEND-ADAPTER-AUDIT.md")

diagnostic_workflow = read_repo(".github/workflows/pavohorizon-078-android22-diagnostic.yml")
from android5_workflow_contract import workflow_contract_blockers
blockers.extend(workflow_contract_blockers(diagnostic_workflow))

native_build_lifecycle = read_repo("patches/horizon-078/gles2-native-build.py")
egl_owner_cpp = read_repo("tools/gles2-hud-prototype/app/src/main/cpp/horizon_egl_owner.cpp")
native_bridge_cpp = read_repo("tools/gles2-hud-prototype/app/src/main/cpp/horizon_gles2_bridge.cpp")
native_bridge_header = read_repo("tools/gles2-hud-prototype/app/src/main/cpp/horizon_gles2_bridge.h")
native_frame_header = read_repo("tools/gles2-hud-prototype/app/src/main/cpp/horizon_gles2_frame_v1.h")
native_line_cpp = read_repo("tools/gles2-hud-prototype/app/src/main/cpp/gles2-line-renderer.cpp")
native_terrain_cpp = read_repo("tools/gles2-hud-prototype/app/src/main/cpp/gles2_terrain_renderer.cpp")
resume_start = native_build_lifecycle.find("pub(crate) fn resume(")
resume_end = native_build_lifecycle.find("pub(crate) fn is_initialized(", resume_start)
if resume_start < 0 or resume_end < 0:
    blockers.append("GLES2 Runtime resume lifecycle is missing")
else:
    resume_code = native_build_lifecycle[resume_start:resume_end]
    context_changed_at = resume_code.find("if context_changed {")
    cloud_vbo_reset_at = resume_code.find("self.cloud_vbo.abandon_context();", context_changed_at)
    if context_changed_at < 0 or cloud_vbo_reset_at < 0:
        blockers.append("EGL context recreation must invalidate cloud VBO residency so the retained CPU mesh is uploaded again")
    elif "self.cloud_mesh = horizon_client_render::clouds::Gles2Mesh::default();" in resume_code[context_changed_at:cloud_vbo_reset_at]:
        blockers.append("EGL resume must retain the CPU cloud mesh and invalidate only context-owned VBO residency")
    elif "self.cloud_texture = (0, 0, Vec::new());" in resume_code[context_changed_at:cloud_vbo_reset_at]:
        blockers.append("EGL resume must retain the CPU cloud texture while invalidating context-owned VBO residency")
frame_consumer_name = "pavo_gles2_frame_v1_read_fields"
frame_consumer_start = native_bridge_cpp.find('extern "C" int ' + frame_consumer_name + "(")
frame_consumer_end = native_bridge_cpp.find('extern "C" PavoGles2Handle* pavo_gles2_create()', frame_consumer_start)
if frame_consumer_start < 0 or frame_consumer_end < 0 or frame_consumer_end <= frame_consumer_start:
    blockers.append("Native Frame v1 batch field consumer is missing or cannot be isolated")
else:
    frame_consumer = native_bridge_cpp[frame_consumer_start:frame_consumer_end]
    bind_at = frame_consumer.find("view.bind(frame, expected_window_generation)")
    light_preflight_at = frame_consumer.find("prepare_frame_entity_decode_context_v1(view, &entity_context)")
    entity_preflight_at = frame_consumer.find("validate_frame_entity_dispatch_v1(")
    read_all_at = frame_consumer.find("view.read_all_fields(fields.data(), kFieldCount, &failed_field)")
    output_loop_at = frame_consumer.find("for (std::uint32_t index = 0; index < kFieldCount; ++index)")
    if (bind_at < 0 or light_preflight_at < 0 or entity_preflight_at < 0 or read_all_at < 0 or
            output_loop_at < 0 or not bind_at < light_preflight_at < entity_preflight_at < read_all_at < output_loop_at):
        blockers.append("Native Frame v1 consumer must bind once, preflight entity/material resources, then read and expose its 71 fields")
    if frame_consumer.count("view.bind(") != 1 or frame_consumer.count("view.read_all_fields(") != 1:
        blockers.append("Native Frame v1 consumer must use one validated FrameViewV1 and its non-aliasing field reader")
    read_all_start = native_frame_header.find("bool read_all_fields(")
    read_all_end = native_frame_header.find("std::uint64_t frame_id()", read_all_start)
    read_all_method = native_frame_header[read_all_start:read_all_end] if read_all_start >= 0 and read_all_end > read_all_start else ""
    if ("for (std::uint32_t id = 1u; id <= kFieldCount; ++id)" not in read_all_method
            or "read_field_bytes(static_cast<FrameFieldId>(id), &field_bytes)" not in read_all_method):
        blockers.append("FrameViewV1 must enumerate all 71 fields through its non-aliasing byte reader")
    for member in ("field_id", "value_type", "element_count", "element_stride", "element_type", "payload_bytes", "data"):
        if f"destination.{member} = field.{member};" not in frame_consumer:
            blockers.append("Native Frame v1 consumer drops field metadata: " + member)
if "PavoGles2FrameFieldViewV1" not in native_bridge_header or frame_consumer_name not in native_bridge_header:
    blockers.append("C ABI header does not expose the native Frame v1 field-view table")
for marker in (
    "prepare_frame_entity_decode_context_v1(view, &entity_context)",
    "handle->renderer.supports_energy_swirl(atlas_width, atlas_height)",
    "validate_frame_entity_dispatch_v1(",
):
    if marker not in frame_consumer:
        blockers.append("Native Frame v1 read path omits pre-clear entity/material validation " + marker)
for marker in (
    "validate_frame_entity_resources_v1(",
    "FrameFieldId::EndPortalSprites",
    "FrameFieldId::CrumblingSprite",
    "context->has_end_portal",
    "context->has_crumbling",
    "context->has_energy_swirl",
    "context->failed_field_id = 40u",
    "frame_entity_normalized_rect",
):
    if marker not in native_frame_header:
        blockers.append("Native Frame v1 preflight is missing " + marker)
native_module = read("crates/horizon-android/gles2_native.rs")
native_runtime = read("crates/horizon-client/src/android/gles2_egl.rs")
for marker in (
    "fn pavo_gles2_frame_v1_read_fields(",
    "pub(crate) fn validate_frame_v1(",
    "pavo_gles2_frame_v1_read_fields(",
):
    if marker not in native_module:
        blockers.append("Rust native Frame v1 adapter is missing " + marker)
if "pavo_gles2_frame_v1_read_fields(" not in native_build_lifecycle or "_handle," not in native_build_lifecycle:
    blockers.append("Clean-source GLES2 patcher must pass the owned renderer handle into the single-bind Frame v1 preflight/read call")
lifecycle_audit = "EGL suspend, context-loss and native-handle lifetime audit"
if lifecycle_audit not in backend_adapter_audit:
    blockers.append("Android 5 backend audit omits the EGL suspend/context-loss lifecycle")
runtime_suspend_start = native_build_lifecycle.find("pub(crate) fn suspend(&mut self, generation: WindowGeneration)")
runtime_resume_start = native_build_lifecycle.find("pub(crate) fn resume(&mut self, generation: WindowGeneration", runtime_suspend_start)
runtime_resume_end = native_build_lifecycle.find("pub(crate) fn ", runtime_resume_start + 1)
if runtime_suspend_start < 0 or runtime_resume_start < 0 or runtime_resume_end < 0:
    blockers.append("Cannot isolate GLES2 Runtime suspend/resume lifecycle")
else:
    suspend_code = native_build_lifecycle[runtime_suspend_start:runtime_resume_start]
    resume_code = native_build_lifecycle[runtime_resume_start:runtime_resume_end]
    if "self.egl.suspend()?" not in suspend_code or "self.surface_attached = false;" not in suspend_code:
        blockers.append("Normal GLES2 suspend must detach the EGL surface before marking it detached")
    if "self.renderer.abandon()" in suspend_code:
        blockers.append("Normal surface suspension must retain GL resources when the EGL context survives")
    if "let context_changed = generation != self.context_generation;" not in resume_code:
        blockers.append("GLES2 resume does not compare the new EGL context generation")
    if "if context_changed {" not in resume_code or "self.renderer.abandon();" not in resume_code:
        blockers.append("Changed EGL context must abandon old GL names before replacing the native renderer")
    if resume_code.find("self.renderer.abandon();") > resume_code.find("self.renderer = super::gles2_native::Backend::new()?;"):
        blockers.append("GLES2 backend replacement occurs before old-context GL names are abandoned")
if "if (error == EGL_CONTEXT_LOST)" not in egl_owner_cpp or "invalidate_lost_context(owner)" not in egl_owner_cpp:
    blockers.append("EGL owner does not explicitly invalidate a context reported lost during suspend")
if "glClearDepthf(0.0f);" not in egl_owner_cpp:
    blockers.append("EGL world frame must clear the reversed-Z depth buffer to 0.0")
abandon_start = native_bridge_cpp.find('extern "C" void pavo_gles2_abandon(')
abandon_end = native_bridge_cpp.find('extern "C" int pavo_gles2_initialize(', abandon_start)
if abandon_start < 0 or abandon_end < 0:
    blockers.append("Cannot isolate native GLES2 context-abandon bridge")
else:
    abandon_code = native_bridge_cpp[abandon_start:abandon_end]
    if ("handle->renderer.abandon_context();" not in abandon_code or
        "handle->hud_renderer.abandon_context();" not in abandon_code or
        "handle->line_renderer.abandon_context();" not in abandon_code):
        blockers.append("Context loss must invalidate terrain, HUD and outline/debug line GL names")
if "handle->line_renderer.release();" not in native_bridge_cpp:
    blockers.append("Native bridge destruction must release outline/debug line GL names")
if ("glDepthFunc(GL_GEQUAL);" not in native_line_cpp or
    "2.0 * line_start.z - line_start.w" not in native_line_cpp):
    blockers.append("Outline/debug renderer must share reversed-Z and WGPU-to-GLES clip-depth remapping")
if "kMaxLineRecords = 16'384" not in native_line_cpp:
    blockers.append("Outline/debug renderer is missing its per-pass memory bound")
if ("const MAX_DEBUG_LINE_RECORDS: usize = 16_384;" not in native_build_lifecycle or
    "count > MAX_DEBUG_LINE_RECORDS" not in native_build_lifecycle):
    blockers.append("Frame debug-line records must be bounded before framebuffer clear")
if ("clip.z = 2.0 * clip.z - clip.w;" not in native_terrain_cpp or
    "glDepthFunc(GL_GEQUAL);" not in native_terrain_cpp or
    "glPolygonOffset(1.0f, 10.0f);" not in native_terrain_cpp or
    "glPolygonOffset(0.015f, 128.0f);" not in native_terrain_cpp):
    blockers.append("Terrain/entity renderer must share reversed-Z clip remap, GEQUAL and positive polygon bias")
    if "release()" in abandon_code or "delete handle" in abandon_code:
        blockers.append("Context-abandon bridge must retain the opaque handle without GL deletion")
if "impl Drop for Backend" not in native_build_lifecycle or "pavo_gles2_destroy(self.handle.as_ptr())" not in native_build_lifecycle:
    blockers.append("Rust native backend Drop must free the retained opaque handle after abandon")
runtime_struct_start = native_build_lifecycle.find("pub(crate) struct Runtime {")
runtime_struct_end = native_build_lifecycle.find("\n}\n\nimpl Runtime", runtime_struct_start)
if runtime_struct_start < 0 or runtime_struct_end < 0:
    blockers.append("Cannot isolate GLES2 Runtime field declaration/drop order")
else:
    runtime_fields = native_build_lifecycle[runtime_struct_start:runtime_struct_end]
    renderer_field = runtime_fields.find("renderer: super::gles2_native::Backend")
    egl_field = runtime_fields.find("egl: EglOwner")
    if renderer_field < 0 or egl_field < 0 or renderer_field > egl_field:
        blockers.append("GLES2 Runtime must declare the native renderer before EglOwner so GL resources drop while EGL is alive")
egl_drop_start = native_build_lifecycle.find("impl Drop for EglOwner")
egl_drop_end = native_build_lifecycle.find("struct CachedSection", egl_drop_start)
if egl_drop_start < 0 or egl_drop_end < 0 or "pavo_egl_destroy(self.handle.as_ptr())" not in native_build_lifecycle[egl_drop_start:egl_drop_end]:
    blockers.append("EglOwner Drop must destroy EGL only after the Runtime's native renderer field has dropped")
for marker in (
    "Exact incompatibilities",
    "Terrain upload omits data and errors required by GLES2",
    "LOD contract does not express Runtime's upload queue",
    "Thread and window generation are part of the contract",
    "Required implementation sequence",
    "Explicitly not done",
):
    if marker not in backend_adapter_audit:
        blockers.append("Android 5 Game backend adapter audit is missing " + marker)
for marker in (
    "Required event-thread ownership",
    "Backend-neutral streaming adapter",
    "Mesh lifetime and memory constraints",
    "nearest-first order",
    "2 ms per-frame upload slice",
    "Explicit blockers at this revision",
    "GitHub #1991 and #1995 completed ARMv7/API-22 native-library builds; #1995 also uploaded artifact `17616447350`.",
):
    if marker not in streaming_contract:
        blockers.append("Android 5 Game streaming migration contract is missing " + marker)

# The backend patchers must still anchor to Horizon's real streaming calls.
# Check the patchers rather than the post-migration Game file: these call sites
# are intentionally rewritten to backend-neutral trait methods below.
terrain_stream_patcher = read_repo("patches/horizon-078/renderer-terrain-api.py")
lod_stream_patcher = read_repo("patches/horizon-078/renderer-lod-api.py")
metrics_patcher = read_repo("patches/horizon-078/renderer-metrics-api.py")
capabilities_patcher = read_repo("patches/horizon-078/renderer-capabilities-api.py")
remote_clear_patcher = read_repo("patches/horizon-078/renderer-game-object.py")
for source, markers, label in (
    (terrain_stream_patcher, ("renderer.upload(*key, mesh);", "renderer.upload(key, &mesh);", "renderer.remove_columns(unloaded.iter().map(|c| (c.x, c.z)));", "self.pending_column_evictions.extend(unloaded.iter().map(|c| (c.x, c.z)))", "self.pending_column_evictions.clear()"), "terrain streaming"),
    (lod_stream_patcher, ("GameRendererBackend::queue_lods(renderer, meshes, removed, cutout)", "GameRendererBackend::clear_lods(renderer)", "GameRendererBackend::upload_lods(renderer, std::time::Duration::from_millis(2))", "GameRendererBackend::lod_detail_columns(renderer)", "pending_lod_queue: Option<GameLodQueueFailure>", "pending_lod_queue: None,", "pending_lod_clear: bool", "pending_lod_clear: false,", "if self.pending_lod_clear", "if !self.pending_lod_clear", "self.pending_lod_clear = true;", "pending_column_evictions: horizon_client::fast_hash::FxHashSet<(i32, i32)>", "pending_column_evictions: Default::default(),", "if let Some(pending) = self.pending_lod_queue.take()", "pending.meshes", "pending.removed", "self.pending_lod_queue = Some(failure)", "self.pending_lod_queue = None;\n        self.pending_lod_clear = true;\n        if let Some(renderer) = &mut self.renderer"), "LOD streaming"),
    (metrics_patcher, ("renderer.last_wait,",), "renderer wait metrics"),
    (capabilities_patcher, ("for owner, method in ((\"renderer\", \"take_latest_gpu_time\"), (\"r\", \"take_gpu_times\")):", "horizon_render_api::RenderBackend::{method}({owner})", "horizon_render_api::RenderBackend::take_gpu_times(r)", "horizon_render_api::RenderBackend::request_screenshot(", "RenderBackend::metrics(r).last_wait_ns", "RenderBackend::metrics(r).last_encode_ns"), "backend-neutral GPU timing, screenshot and sample capabilities"),
    (remote_clear_patcher, ("super::GameRendererBackend::clear_sections(r, self.world.layout())?;", "super::GameRendererBackend::clear_sections(renderer, self.world.layout())?;", "self.pending_column_evictions.clear();", "fn enter_remote_dimension(", ") -> Result<()> {", "self.enter_remote_dimension(&p.spawn, true, reason)?;", "GameRendererBackend::screen_size(renderer)", "horizon_render_api::RenderBackend::lod_distance_capped(renderer, distance)", "GameRendererBackend::update_occlusion(", "horizon_render_api::RenderBackend::take_gpu_times(r)", "request_screenshot(renderer, path.clone(), None, true)", "renderer does not support screenshots"), "remote and Game view-state backend dispatch"),
):
    for marker in markers:
        if marker not in source:
            blockers.append("Game streaming migration no longer anchors to the pinned Horizon policy (" + label + "): " + marker)
if (remote_game.count("super::GameRendererBackend::clear_sections(") != 3
        or "renderer.clear_sections(self.world.layout())" in remote_game
        or "r.clear_sections(self.world.layout())" in remote_game
        or remote_game.count("self.pending_column_evictions.clear();") != 3
        or "self.enter_remote_dimension(&p.spawn, true, reason)?;" not in remote_game):
    blockers.append("Remote login/disconnect/dimension transitions still bypass the fallible Game backend section-clear contract")
# Deferred terrain-column evictions must be retried before any new section
# uploads. The retry is deliberately factored into a Game helper so remote
# chunk handlers and the streaming loop share one fallible implementation.
eviction_helper_start = terrain_stream_patcher.find('eviction_helper = """')
eviction_helper_end = terrain_stream_patcher.find('"""', eviction_helper_start + len('eviction_helper = """'))
if eviction_helper_start < 0 or eviction_helper_end < 0:
    blockers.append("Cannot isolate the shared Game terrain-eviction retry helper")
else:
    eviction_helper = terrain_stream_patcher[eviction_helper_start:eviction_helper_end]
    retry_steps = (
        "fn flush_pending_column_evictions(&mut self) -> bool",
        "if self.pending_column_evictions.is_empty()",
        "self.pending_column_evictions.iter().copied().collect()",
        "Some(renderer) => GameRendererBackend::evict_columns(renderer, &pending_columns)",
        "None => return false,",
        "if let Err(error) = result",
        "log::warn!(\"Horizon: terrain column eviction retry deferred: {error}\")",
    )
    retry_offsets = [eviction_helper.find(step) for step in retry_steps]
    error_log_at = eviction_helper.find("log::warn!(\"Horizon: terrain column eviction retry deferred: {error}\")")
    error_return_at = eviction_helper.find("return false;", error_log_at + 1) if error_log_at >= 0 else -1
    successful_clear_at = eviction_helper.find("self.pending_column_evictions.clear()")
    success_at = eviction_helper.find("true", successful_clear_at + 1) if successful_clear_at >= 0 else -1
    if (any(offset < 0 for offset in retry_offsets)
            or retry_offsets != sorted(retry_offsets)
            or error_return_at < 0
            or successful_clear_at <= error_return_at
            or success_at <= successful_clear_at):
        blockers.append("Terrain eviction helper must retain failures and clear queued columns only after backend success")
camera_decl_start = terrain_stream_patcher.find('camera_with_declaration = """')
camera_decl_end = terrain_stream_patcher.find("if camera_with_declaration not in game_text", camera_decl_start)
if camera_decl_start < 0 or camera_decl_end < 0:
    blockers.append("Cannot isolate the Game renderer streaming entry block")
else:
    retry_block = terrain_stream_patcher[camera_decl_start:camera_decl_end]
    retry_call = retry_block.find("if !self.flush_pending_column_evictions()")
    far_choice = retry_block.find("let (far_distance, far_reduced) = self.far_terrain_choice();")
    renderer_borrow = retry_block.find("if let Some(renderer) = self.renderer.as_mut()")
    if min(retry_call, far_choice, renderer_borrow) < 0 or not retry_call < far_choice < renderer_borrow:
        blockers.append("Game must retry pending column evictions before selecting or borrowing the renderer for new terrain uploads")
unload_start = terrain_stream_patcher.find('spent_new = """')
unload_end = terrain_stream_patcher.find('"""', unload_start + len('spent_new = """'))
if unload_start < 0 or unload_end < 0:
    blockers.append("Cannot isolate deferred terrain-column unload handling")
else:
    unload_block = terrain_stream_patcher[unload_start:unload_end]
    unload_steps = (
        "self.pending_column_evictions.extend(unloaded.iter().map(|c| (c.x, c.z)))",
        "GameRendererBackend::evict_columns(renderer, &pending_columns)",
        "log::warn!(\"Horizon: terrain column eviction deferred after backend error: {error}\")",
        "} else {",
        "self.pending_column_evictions.clear()",
    )
    unload_offsets = [unload_block.find(step) for step in unload_steps]
    if any(offset < 0 for offset in unload_offsets) or unload_offsets != sorted(unload_offsets):
        blockers.append("Unloaded terrain columns must remain queued after backend eviction failure")
clear_retry = lod_stream_patcher.find("if self.pending_lod_clear {")
queue_gate = lod_stream_patcher.find("if self.pending_lod_clear {\n                    // Do not enqueue new far tiles")
upload_gate = lod_stream_patcher.find('lod_upload_new = """if !self.pending_lod_clear')
upload_call = lod_stream_patcher.find("GameRendererBackend::upload_lods(renderer")
if min(clear_retry, queue_gate, upload_gate, upload_call) < 0 or not (clear_retry < queue_gate < upload_gate < upload_call):
    blockers.append("LOD clear recovery must run before new queue work and pause uploads until the clear succeeds")
launcher = read("crates/horizon-client/src/android/launcher.rs")
launcher_pages = read("crates/horizon-client/src/android/launcher_pages.rs")
android_main = read("crates/horizon-client/src/android_main.rs")
frame = read("crates/horizon-client-render/src/frame.rs")
render_api = read("crates/horizon-render-api/src/lib.rs")
render_api_manifest = read("crates/horizon-render-api/Cargo.toml")
if 'horizon-render-types = { path = "../horizon-render-types" }' not in render_api_manifest:
    blockers.append("Backend-neutral renderer API must link the shared horizon-render-types crate used by LOD keys")
for marker in (
    "pub struct HorizonFrameFamily;",
    "impl horizon_render_api::FrameFamily for HorizonFrameFamily",
):
    if marker not in frame:
        blockers.append("Shared CPU FrameFamily identity is missing " + marker)
for marker in (
    "pub glint_alpha: f32,",
    "pub glint_ticks: f32,",
    "pub colored_lights: &'a [crate::dynamic_light::Colored],",
    "pub emissive_layers: &'a [[u32; 4]],",
    "pub entities: &'a [Vertex],",
    "pub entity_spans: &'a [EntitySpan],",
    "pub dynamic_lights: &'a [[f32; 4]],",
    "pub additive: &'a [Vertex],",
    "pub see_through: &'a [Vertex],",
    "pub shadow_only: &'a [Vertex],",
    "pub struct EntitySpan {",
    "pub start: u32,",
    "pub stage: u32,",
    "pub id: i32,",
    "pub translucent: bool,",
    "pub hidden: bool,",
    "pub player: bool,",
    "pub emissive: bool,",
):
    if marker not in frame:
        blockers.append("CPU Frame or EntitySpan contract changed; re-audit GLES2 frame adapter: " + marker)
native_game_contract = (
    "pub trait NativeGameRenderBackend<Frames: FrameFamily, Mesh>",
    "pub type NativeGameBackendHandle<'a, Frames, Mesh>",
)
for marker in native_game_contract:
    if marker not in render_api:
        blockers.append("Native Game backend composition is missing " + marker)
frame_contract = read_repo("patches/horizon-078/ANDROID5-GAME-FRAME-MIGRATION.md")
for marker in (
    "Frame data that must survive the backend switch",
    "Frame ordering and state isolation",
    "CPU/GPU asset handoff",
    "Runtime ownership and failure behavior",
    "Required integration gate",
    "Current blockers",
    "Entity adapter gaps that must not be mistaken for parity",
    "the generic entity framebuffer-alpha HDR mark and HDR resolve are still missing.",
    "overlay 36 transforms model UVs with the `globals.time.w` scroll clock",
    "scales model UVs by `0.16`",
    "rotates them by `0.17453292` radians (10 degrees)",
    "`(ticks % 110000) / 110000`",
    "`(ticks % 30000) / 30000`",
    "whose common period is 330000",
    "`base.rgb + g.rgb * g.rgb`",
    "overlays 7, 8 and 33 sample the repeating item-glint texture at `Vertex::glint_uv`",
    "Both pass through `glint_over`",
    "squares the alpha-scaled sample's RGB contribution",
    "separate armour-glint texture",
    "`Gles2HudRenderer` owns separate repeating item and armour glint textures",
    "`gles2_hud::prepare` exports both `atlas.glint` and `atlas.glint_armor` through the HUD C ABI",
    "glint_armor_texture_",
    "TerrainDrawBindings saves/restores units 2 and 3",
    "framebuffer alpha marker",
    "`hdr_mark_pipeline` replays the same entity indices after the colour draw",
    "`BlendState::REPLACE`, `ColorWrites::ALPHA`, and the entity depth comparison `GreaterEqual`",
    "lightning has a separate mark pipeline with the same alpha-only replacement mask",
    "distinct from `gfx/hdr.rs`'s UI alpha-clear and hand-alpha-scale pipelines",
    "fs_hdr_mark",
    "ColorWrites::ALPHA",
    "0.7 * f32(4u - min(in.tier, 4u)) / 4.0",
    "overlay 36 transforms model UVs with the `globals.time.w` scroll clock",
    "`Vertex::glint_uv`",
    "opaque solid quads",
    "alpha-tested cutout solid quads",
    "translucent quads",
    "additive geometry",
):
    if marker not in frame_contract:
        blockers.append("Android 5 Game frame migration contract is missing " + marker)
entity_batch = read("crates/horizon-client-render/src/gfx/entity_batch.rs")
pack_draw = read("crates/horizon-client-render/src/gfx/pack_draw.rs")
pack_post = read("crates/horizon-client-render/src/gfx/pack_post.rs")
for marker in (
    "pub use crate::frame::EntitySpan;",
):
    if marker not in pack_draw:
        blockers.append("Pinned shader-pack EntitySpan re-export changed; re-audit native entity routing: " + marker)
for marker in (
    "pub fn prepare_entities(",
    "spans: &[super::pack_draw::EntitySpan]",
    "Splits `entities` (`Frame::entities`) between the pack and Horizon",
    "geometry.prepare(",
    "each run `prepare_entities` kept",
):
    if marker not in pack_post:
        blockers.append("Pinned shader-pack entity split/draw contract changed; re-audit native routing: " + marker)
for marker in (
    "const MATERIALS: usize = 10;",
    "pub const OIT_ENTITY: u32 = 1 << 24;",
    "TEXT_POLYGON_OFFSET_OVERLAY => 1,",
    "11 => 2,",
    "12 => 3,",
    "WATER_MASK_OVERLAY => 4,",
    "ENERGY_SWIRL_OVERLAY => 5,",
    "SHADOW_OVERLAY => 6,",
    "TRANSLUCENT_PARTICLE_OVERLAY => 7,",
    "TRANSLUCENT_ITEM_OVERLAY | TRANSLUCENT_GLINT_ITEM_OVERLAY => 8,",
    "if oit && layer & OIT_ENTITY != 0",
    "layer: v.layer & !0xffff,",
    "normal: [0; 4],",
):
    if marker not in entity_batch:
        blockers.append("Pinned Horizon entity material/OIT grouping changed; re-audit GLES2 dispatch: " + marker)
egl = read("crates/horizon-client/src/android/gles2_egl.rs")
lightmap = read("crates/horizon-client-render/src/gles2_lightmap.rs")
gfx = read("crates/horizon-client-render/src/gfx.rs")
oit = read("crates/horizon-client-render/src/gfx/oit.rs")
for marker in (
    "const BOUNDS_FORMAT: wgpu::TextureFormat = wgpu::TextureFormat::Rgba32Float;",
    "const COEFFICIENT_FORMAT: wgpu::TextureFormat = wgpu::TextureFormat::Rgba16Float;",
    "pub enum Stage {",
    "DepthBounds,",
    "Transmittance,",
    "Accumulate,",
    "wgpu::Features::FLOAT32_BLENDABLE",
    "pub fn supported(device: &wgpu::Device) -> bool",
    "target(BOUNDS_FORMAT, wgpu::BlendOperation::Max)",
    "target(COEFFICIENT_FORMAT, add)",
    "pub fn run(",
    "for (stage, label, group, first, then) in [",
    "self.execute_depth_bounds_cull(encoder, t, depth);",
):
    if marker not in oit:
        blockers.append("Pinned Horizon OIT capability/pass graph changed; re-audit Android 5 fallback: " + marker)
for marker in (
    "// RenderPipelines.WATER_MASK: the boat's water patch writes depth only.",
    "wgpu::ColorWrites::empty(),",
    "// RenderPipelines.ENTITY_SHADOW: translucent, back-face culled, depth",
    "// RenderPipelines.ITEM_TRANSLUCENT: blended, depth tested.",
    "// RenderPipelines.TEXT_SEE_THROUGH: translucent, no depth test or",
    "// RenderPipelines.TEXT_POLYGON_OFFSET: a text display's text and",
    "// RenderPipelines.ENERGY_SWIRL: BlendFunction.ADDITIVE (one, one)",
    "let entity_pipeline = entity_pipeline(",
    "pass.set_pipeline(&self.water_mask_pipeline);",
    "pass.set_pipeline(&self.shadow_blob_pipeline);",
    "pass.set_pipeline(&self.translucent_item_pipeline);",
    "pass.set_pipeline(&self.text_polygon_offset_pipeline);",
    "pass.set_pipeline(&self.energy_swirl_pipeline);",
    "if translucent_particle_quads > 0 && !oit_on",
    "pass.set_pipeline(&self.entity_pipeline);",
):
    if marker not in gfx:
        blockers.append("Pinned Horizon entity draw pipeline/order changed; re-audit GLES2 pass mapping: " + marker)
fog_cpp = read_repo("tools/gles2-hud-prototype/app/src/main/cpp/gles2_terrain_renderer.cpp")
fog_header = read_repo("tools/gles2-hud-prototype/app/src/main/cpp/gles2_terrain_renderer.h")
fog_bridge = read_repo("tools/gles2-hud-prototype/app/src/main/cpp/horizon_gles2_bridge.cpp")
fog_bridge_header = read_repo("tools/gles2-hud-prototype/app/src/main/cpp/horizon_gles2_bridge.h")
for marker in (
    "pavo_gles2_draw_frame_entity_pass_v1(",
    "pavo_gles2_prepare_frame_crumbling_atlas_v1(",
    "kFrameEntityScratchVertices = 16380u",
    "frame_entity_scratch{}",
    "kDefaultOverlays[]",
    "0u, 1u, 5u, 6u, 7u, 8u, 9u, 10u,",
    "const auto& quad_context = (pass_id == PAVO_FRAME_ENTITY_PASS_DEFAULT &&\n                                    (overlay == 9u || overlay == 10u))\n            ? no_dynamic_lights : context;",
    "case PAVO_FRAME_ENTITY_PASS_HAND:\n            entity_field_id = 54u;\n            use_dynamic_lights = true;",
    "case PAVO_FRAME_ENTITY_PASS_ENERGY_SWIRL:\n            overlay_filter = kEnergySwirlOverlay;\n            overlay_filter_count = std::size(kEnergySwirlOverlay);\n            use_dynamic_lights = false;",
    "decode_frame_entity_quad_v1(",
    "handle->renderer.draw_entity_batch(",
    "handle->renderer.prepare_crumbling_atlas(",
    "unique_stage_count >= unique_origins.size()",
):
    if marker not in fog_bridge:
        blockers.append("Native C++ Frame v1 pass consumer is missing " + marker)
for marker in (
    "frame_entity_energy_axis_fits",
    "std::lround(origin_px)",
    "const bool end_portal = overlay == 9u || overlay == 10u;",
    "const bool packed_uv_metadata = beacon || end_portal || crumbling || energy_swirl;",
    "test_end_portal_default_batch_suppresses_dynamic_and_packed_light",
    "test_energy_swirl_axis_matches_float_renderer_rounding",
):
    if marker not in native_frame_header and marker not in read_repo("tools/gles2-hud-prototype/app/src/test/cpp/gles2_frame_v1_entity_decode_test.cpp"):
        blockers.append("Native Frame v1 entity decoder contract is missing " + marker)
for marker in (
    "PAVO_FRAME_ENTITY_PASS_DEFAULT",
    "PAVO_FRAME_ENTITY_PASS_HAND",
    "pavo_gles2_draw_frame_entity_pass_v1",
    "pavo_gles2_prepare_frame_crumbling_atlas_v1",
):
    if marker not in fog_bridge_header:
        blockers.append("Native C++ Frame v1 pass ABI is missing " + marker)
for source_name, source in (
    ("terrain renderer", fog_cpp),
    ("terrain header", fog_header),
    ("native bridge", fog_bridge),
    ("bridge header", fog_bridge_header),
):
    if "fog_range[4]" not in source:
        blockers.append("GLES2 dual-fog ABI must carry four range values through " + source_name)
if fog_cpp.count("uniform vec4 u_fog_range;") != 4:
    blockers.append("All terrain/entity/shadow/EnergySwirl GLES2 fragment shaders must declare the dual-fog vec4 uniform")
if fog_cpp.count("float environmental_fog =") != 5 or fog_cpp.count("float distance_fog =") != 5:
    blockers.append("All terrain/entity/shadow/EnergySwirl fragment shaders must combine environmental and render-distance fog")
if "glUniform4fv(uniforms.fog_range, 1, fog_range)" not in fog_cpp:
    blockers.append("Native GLES2 renderer must upload both fog intervals")
native_build = read_repo("patches/horizon-078/gles2-native-build.py")
rust_frame_view_start = native_build.find("struct NativeFrameFieldViewV1 {")
rust_frame_view_end = native_build.find("\nunsafe extern \"C\" {", rust_frame_view_start)
if rust_frame_view_start < 0 or rust_frame_view_end < 0:
    blockers.append("Rust FFI Frame v1 field-view type is missing or cannot be isolated")
else:
    rust_frame_view = native_build[rust_frame_view_start:rust_frame_view_end]
    for marker in (
        "field_id: u32", "value_type: u32", "element_count: u32",
        "element_stride: u32", "element_type: u32", "payload_bytes: u32",
        "data: *const u8", "offset_of!(NativeFrameFieldViewV1, data) == 24",
    ):
        if marker not in rust_frame_view:
            blockers.append("Rust Frame v1 field-view ABI is missing: " + marker)
    for marker in (
        "pub(crate) struct NativeFrameFieldViews<'frame>",
        "std::marker::PhantomData<&'frame horizon_client_render::gles2_frame_v1::PavoGles2FrameV1>",
        "pub(crate) fn field(&self, field_id: u32)",
        "pub(crate) enum NativeFrameEntityPassV1",
        "pub(crate) fn draw_frame_entity_pass_v1(",
        "pub(crate) fn prepare_frame_crumbling_atlas_v1(",
    ):
        if marker not in rust_frame_view:
            blockers.append("Rust Frame v1 field-view lifetime guard is missing: " + marker)
render_consumer_start = native_build.find("let native_frame_fields = self.renderer.validate_frame_v1")
render_consumer_end = native_build.find("pub(crate) fn update_lightmap(", render_consumer_start)
if render_consumer_start < 0 or render_consumer_end < 0 or render_consumer_end <= render_consumer_start:
    blockers.append("Cannot isolate the post-validation native Frame v1 render transaction")
else:
    render_consumer = native_build[render_consumer_start:render_consumer_end]
    if re.search(r"\bframe\.[A-Za-z_][A-Za-z0-9_]*", render_consumer):
        blockers.append("Native render transaction still reads fields directly from the original Frame instead of Frame v1 views")
    for stale in ("frame_entities", "frame_additive", "frame_see_through", "frame_celestial", "frame_hand", "entity_scratch"):
        if stale in render_consumer:
            blockers.append("Native Frame v1 entity passes must not materialize Rust vertex Vecs: " + stale)
    cave_decode = "let frame_cave_culling = super::gles2_native::decode_frame_v1_bool32(native_frame_fields.field(19)?, 19)?;"
    cave_prepare = "self.prepare_visible_sections(frame_cave_culling)?;"
    if (render_consumer.count(cave_decode) != 1 or render_consumer.count(cave_prepare) != 1
            or render_consumer.find(cave_decode) > render_consumer.find(cave_prepare)):
        blockers.append("Native cave visibility must consume validated Frame v1 bool field 19 before section preparation")
validate_start = native_build.find("pub(crate) fn validate_frame_v1")
validate_end = native_build.find("\n    pub(crate) fn initialize(", validate_start)
if validate_start < 0 or validate_end < 0:
    blockers.append("Rust Backend Frame v1 consumer integration is missing")
else:
    validate_code = native_build[validate_start:validate_end]
    for marker in ("pavo_gles2_frame_v1_read_fields(", "native_fields.as_mut_ptr()", "frame.fields.add(index)", "native.field_id != expected.field_id", "native.payload_bytes != expected.payload.payload_bytes", "native.data != expected.payload.data.cast::<u8>()"):
        if marker not in validate_code:
            blockers.append("Rust Backend does not consume/compare native Frame v1 field views: " + marker)
    if "pavo_gles2_validate_frame_v1(" in validate_code:
        blockers.append("Rust Backend still bypasses the native Frame v1 field consumer")
supported_frame_start = native_build.find("pub(crate) fn render_terrain_and_hud(")
supported_frame_end = native_build.find("pub(crate) fn update_lightmap(", supported_frame_start)
if supported_frame_start < 0 or supported_frame_end < 0:
    blockers.append("Native GLES2 ordered terrain/HUD frame transaction is missing")
else:
    supported_frame = native_build[supported_frame_start:supported_frame_end]
    runtime_frame_start = egl.find("pub(crate) fn render_terrain_and_hud(")
    runtime_frame_end = egl.find("pub(crate) fn update_lightmap(", runtime_frame_start)
    runtime_frame = egl[runtime_frame_start:runtime_frame_end] if runtime_frame_start >= 0 and runtime_frame_end > runtime_frame_start else ""
    ordered_calls = (
        "let packet = horizon_client_render::gles2_frame_v1::encode_frame(",
        "self.renderer.validate_frame_v1(packet.descriptor(), generation)?;",
        "decode_frame_v1_atlas_rects::<8>(native_frame_fields.field(61)?, 61)",
        "decode_frame_v1_atlas_rects::<4>(native_frame_fields.field(62)?, 62)",
        "native_frame_fields.field(54)?.element_count > 0",
        "NativeFrameEntityPassV1::Hand",
        "if !super::gles2_native::entity_vertices_are_finite(vertices)",
        "Frame v1 {pass} contain non-finite position, UV, or glint data before GLES2 frame clear",
        "decode_frame_v1_dynamic_lights(native_frame_fields.field(44)?)",
        "if !super::gles2_native::dynamic_lights_are_valid(&frame_dynamic_lights)",
        "Frame v1 dynamic lights must contain at most 16 finite positions with integer levels 1..=15 before GLES2 frame work",
        "let frame_lightmap = horizon_client_render::gles2_lightmap::build(",
        "decode_frame_v1_weather_vertices_into(",
        "self.renderer.ensure_hud_initialized(&frame_hud)?",
        "self.cloud_vbo.prepare_if_needed(self.context_generation, rebuilt, || {",
        "self.renderer.prepare_clouds(&self.cloud_mesh.vertices)",
        "Some((uniform, clouds.uv))",
        "self.renderer.prepare_frame_crumbling_atlas_v1(&native_frame_fields)?;",
        "self.renderer.prepare_weather(&self.weather_scratch)?",
        "self.update_lightmap(generation, &frame_lightmap)?;",
        "let frame_clear = if frame_end_sky && !frame_underwater && !frame_sky_blocked { [0.0, 0.0, 0.0, 1.0] } else { clear };",
        "self.begin_frame(generation, frame_clear)?",
        "self.draw_end_sky(uv, &native_mvp)?;",
        "NativeFrameEntityPassV1::Celestial",
        "self.draw_sections(generation, &native_mvp, &frame_camera, &native_fog_color, &native_fog_range, frame_section_distance, chunk_fade_ms, true, false)?",
        "NativeFrameEntityPassV1::Default",
        "NativeFrameEntityPassV1::Text",
        "NativeFrameEntityPassV1::TranslucentItem",
        "NativeFrameEntityPassV1::CrumblingOpaque",
        "NativeFrameEntityPassV1::Shadow",
        "NativeFrameEntityPassV1::WaterMask",
        "NativeFrameEntityPassV1::EnergySwirl",
        "NativeFrameEntityPassV1::Additive",
        "self.draw_sections(generation, &native_mvp, &frame_camera, &native_fog_color, &native_fog_range, frame_section_distance, chunk_fade_ms, false, true)?",
        "NativeFrameEntityPassV1::TranslucentParticle",
        "NativeFrameEntityPassV1::CrumblingTranslucent",
        "self.renderer.draw_clouds(",
        "self.renderer.draw_weather(&native_mvp, &native_fog_color, &native_fog_range)?;",
        "NativeFrameEntityPassV1::SeeThrough",
        "NativeFrameEntityPassV1::Hand",
        "self.draw_hud(generation, &frame_hud, framebuffer_size)?",
        "self.present(generation)",
    )
    positions = [runtime_frame.find(marker) for marker in ordered_calls]
    counts = [runtime_frame.count(marker) for marker in ordered_calls]
    missing_transaction_calls = [marker for marker, count in zip(ordered_calls, counts) if count == 0]
    duplicated_transaction_calls = [marker for marker, count in zip(ordered_calls, counts) if count > 1]
    if missing_transaction_calls:
        blockers.append("Native GLES2 frame transaction is missing stage(s): " + "; ".join(missing_transaction_calls))
    if duplicated_transaction_calls:
        blockers.append("Native GLES2 frame transaction repeats stage(s): " + "; ".join(duplicated_transaction_calls))
    if not missing_transaction_calls and not duplicated_transaction_calls and positions != sorted(positions):
        blockers.append("Native GLES2 frame transaction stages are not in the required render/present order")

    # The base Runtime source is rewritten by the HUD Frame v1 patcher. Verify
    # the final draw source is the decoded batch, not the separately prepared
    # template stream; the template is retained only for atlas/animation data.
    hud_patcher = read_repo("patches/horizon-078/gles2-frame-v1-hud-check.py")
    hud_adapter = read_repo("patches/horizon-078/gles2-hud-adapter.py")
    hud_test = read_repo("tools/test_android5_hud_frame_consumer.py")
    hud_patcher_markers = (
        "pub(crate) fn decode_frame_v1_hud_batch(",
        "decode_frame_v1_hud_batch(hud_field)?;",
        "frame_hud_batch.blur_at != 0",
        "rebind_frame_v1(frame_hud_batch, frame_hud)?;",
        "validate_frame_v1_hud_payload(hud_field, &frame_hud)?;",
        "self.renderer.ensure_hud_initialized(&frame_hud)?;",
        "self.renderer.upload_hud_patches(&frame_hud)?;",
        "frame_hud.patches.clear();",
        "self.draw_hud(generation, &frame_hud, framebuffer_size)?;",
        "runtime_source.replace(blur_gate, \"\", 1)",
    )
    missing_hud_patcher = [marker for marker in hud_patcher_markers if marker not in hud_patcher]
    if missing_hud_patcher:
        blockers.append("Frame v1 HUD draw-source patcher is incomplete: " + ", ".join(missing_hud_patcher))
    hud_adapter_markers = (
        "pub fn rebind_frame_v1<",
        "wire_blends",
        "base_patch_count",
        "frame_v1_patches.len() != template.base_patch_count",
        "_frame_v1_patches",
        "_animation_source",
        "animation_state_count: template.animation_state_count",
    )
    missing_hud_adapter = [marker for marker in hud_adapter_markers if marker not in hud_adapter]
    if missing_hud_adapter:
        blockers.append("GLES2 HUD adapter does not own/rebind Frame v1 draw data safely: " + ", ".join(missing_hud_adapter))
    hud_runtime_order = (
        "decode_frame_v1_hud_batch(hud_field)?;",
        "rebind_frame_v1(frame_hud_batch, frame_hud)?;",
        "validate_frame_v1_hud_payload(hud_field, &frame_hud)?;",
        "self.renderer.ensure_hud_initialized(&frame_hud)?;",
        "self.renderer.upload_hud_patches(&frame_hud)?;",
        "frame_hud.patches.clear();",
        "self.draw_hud(generation, &frame_hud, framebuffer_size)?;",
    )
    hud_runtime_positions = [hud_patcher.find(marker) for marker in hud_runtime_order]
    if any(position < 0 for position in hud_runtime_positions) or hud_runtime_positions != sorted(hud_runtime_positions):
        blockers.append("Frame v1 HUD decode, rebind, validation, initialization and draw order is invalid")
    for marker in (
        "decode_frame_v1_hud_batch(hud_field)?;",
        "rebind_frame_v1(frame_hud_batch, frame_hud)?;",
        "validate_frame_v1_hud_payload(hud_field, &frame_hud)?;",
        "self.renderer.upload_hud_patches(&frame_hud)?;",
        "frame_hud.patches.clear();",
        'assert "frame.hud.blur_at" not in first_runtime',
        'assert "frame_hud_batch.blur_at != 0" in first_runtime',
    ):
        if marker not in hud_test:
            blockers.append("Frame v1 HUD regression test is missing " + marker)
    game_frame_start = egl.find("pub(crate) fn render_terrain_and_hud(")
    game_frame_end = egl.find("pub(crate) fn update_lightmap(", game_frame_start)
    game_frame = egl[game_frame_start:game_frame_end] if game_frame_start >= 0 and game_frame_end > game_frame_start else ""
    atlas_world_order = (
        "self.renderer.ensure_hud_initialized(&frame_hud)?;",
        "self.renderer.upload_hud_patches(&frame_hud)?;",
        "frame_hud.patches.clear();",
        "self.renderer.prepare_weather(&self.weather_scratch)?;",
        "self.update_lightmap(generation, &frame_lightmap)?;",
        "let framebuffer_size = self.begin_frame",
        "self.renderer.draw_weather(&native_mvp, &native_fog_color, &native_fog_range)?;",
        "self.draw_hud(generation, &frame_hud, framebuffer_size)?;",
    )
    atlas_world_positions = [game_frame.find(marker) for marker in atlas_world_order]
    if any(position < 0 for position in atlas_world_positions) or atlas_world_positions != sorted(atlas_world_positions):
        blockers.append("Shared HudAtlas glyph/animation patches must upload before weather/entity sampling and before framebuffer clear")
    end_sky_start = native_build.find("fn prepare_end_sky(")
    end_sky_end = native_build.find("pub(crate) fn render_terrain_and_hud(", end_sky_start)
    end_sky_body = native_build[end_sky_start:end_sky_end] if end_sky_start >= 0 and end_sky_end > end_sky_start else ""
    for marker in (
        "horizon_client_render::gles2_frame_v1::build_end_sky_vertices(uv)",
        "self.end_sky_cache",
        "copy_entity_vertices_filtered_into(",
        "self.renderer.draw_celestial_batch(vertices, mvp, &[0.0; 3], false)",
        "self.end_sky_cache = Some((uv, native));",
        "vertex.layer != 2 || vertex.light != 0 || vertex.normal != [0; 4]",
    ):
        if marker not in end_sky_body:
            blockers.append(f"Native End sky pass is missing: {marker}")
    for marker in (
        "decode_frame_v1_entity_vertices(native_frame_fields.field(39)?, 39)",
        "decode_frame_v1_entity_vertices(native_frame_fields.field(49)?, 49)",
        "decode_frame_v1_entity_vertices(native_frame_fields.field(50)?, 50)",
        "decode_frame_v1_dynamic_lights(native_frame_fields.field(44)?)",
        "decode_frame_v1_f32(native_frame_fields.field(36)?, 36)",
        "decode_frame_v1_f32(native_frame_fields.field(37)?, 37)",
        "decode_frame_v1_bool32(native_frame_fields.field(38)?, 38)",
        "decode_frame_v1_bool32(native_frame_fields.field(23)?, 23)",
        "decode_frame_v1_optional_f32x4(native_frame_fields.field(24)?, 24)",
        "decode_frame_v1_f32(native_frame_fields.field(13)?, 13)",
        "decode_frame_v1_bool32(native_frame_fields.field(17)?, 17)",
        "decode_frame_v1_optional_f32x2(native_frame_fields.field(25)?, 25)",
        "decode_frame_v1_f32x3(native_frame_fields.field(26)?, 26)",
        "decode_frame_v1_optional_fogdata(native_frame_fields.field(27)?, 27)",
        "decode_frame_v1_sky(native_frame_fields.field(10)?, 10)",
        "decode_frame_v1_f32x2(native_frame_fields.field(64)?, 64)",
        "decode_frame_v1_f32(native_frame_fields.field(65)?, 65)",
        "decode_frame_v1_f32(native_frame_fields.field(66)?, 66)",
        "decode_frame_v1_f32(native_frame_fields.field(67)?, 67)",
        "decode_frame_v1_atlas_rects::<8>(native_frame_fields.field(61)?, 61)",
        "decode_frame_v1_atlas_rects::<4>(native_frame_fields.field(62)?, 62)",
        "let frame_lightmap = horizon_client_render::gles2_lightmap::build(",
        "&frame_sky, frame_darkness[1], (gamma - frame_darkness[0]).max(0.0), frame_night_vision,",
        "self.update_lightmap(generation, &frame_lightmap)?;",
        "let resolved_frame_fog = native_frame_fog(",
        "let native_fog_range = resolved_frame_fog.range;",
        "let native_fog_color = resolved_frame_fog.color;",
        "frame_glint_alpha, frame_glint_ticks",
        "frame_nether_lighting",
        "if frame_end_sky && !frame_underwater && !frame_sky_blocked",
        "decode_frame_v1_f32(native_frame_fields.field(36)?, 36)",
        "decode_frame_v1_f32(native_frame_fields.field(37)?, 37)",
        "decode_frame_v1_bool32(native_frame_fields.field(38)?, 38)",
        "decode_frame_v1_bool32(native_frame_fields.field(23)?, 23)",
        "decode_frame_v1_optional_f32x4(native_frame_fields.field(24)?, 24)",
        "frame_glint_alpha, frame_glint_ticks",
        "frame_nether_lighting",
        "if frame_end_sky && !frame_underwater && !frame_sky_blocked",
        "fn frame_v1_field_bytes<'a>(",
        "horizon_client_render::gles2_frame_v1::decode_entity_vertices(bytes, field.element_count)",
        "horizon_client_render::gles2_frame_v1::decode_dynamic_lights(bytes, field.element_count)",
    ):
        if marker not in native_build:
            blockers.append("Native Frame v1 entity decoding is missing: " + marker)
    frame_encoder_source = read_repo("patches/horizon-078/renderer-frame-v1-abi.py")
    for marker in (
        "pub fn decode_entity_vertices(",
        "const STRIDE: usize = 44;",
        "pub fn decode_dynamic_lights(",
        "const STRIDE: usize = 16;",
        "entity_vertex_decoder_round_trips_the_complete_wire_record",
        "dynamic_light_decoder_rejects_more_than_the_native_sixteen_light_limit",
        "pub fn decode_f32_array<const N: usize>(",
        "pub fn decode_atlas_rects<const N: usize>(",
        "atlas_rect_decoder_accepts_missing_and_normalized_sprites_only",
        "pub fn decode_f32_scalar(",
        "pub fn decode_bool32(",
        "pub fn decode_optional_f32x4(",
        "frame_v1_scalar_decoders_validate_finite_values_and_canonical_bool32",
        "frame_v1_optional_f32x4_decoder_preserves_absent_and_present_values",
        "pub fn decode_optional_f32x2(",
        "pub fn decode_f32x3(",
        "pub fn decode_optional_fogdata(",
        "fog_wire_decoders_preserve_optional_and_fixed_values",
        "fog_wire_decoders_reject_bad_lengths_and_non_finite_values",
        "pub fn decode_f32x2(",
        "pub fn decode_sky_v1(",
        "sky_v1_decoder_maps_all_32_values_to_the_upstream_sky_record",
        "sky_v1_and_f32x2_decoders_reject_bad_lengths_and_non_finite_values",
        "pub fn decode_f32_scalar(",
        "pub fn decode_bool32(",
        "pub fn decode_optional_f32x4(",
        "frame_v1_scalar_decoders_validate_finite_values_and_canonical_bool32",
        "frame_v1_optional_f32x4_decoder_preserves_absent_and_present_values",
    ):
        if marker not in frame_encoder_source:
            blockers.append("Safe tested Frame v1 wire decoder is missing: " + marker)
    for marker in (
        "pub fn build_end_sky_vertices(uv: [f32; 4])",
        "6 * 16 * 16 * 4",
        "layer: 2,",
        "light: 0,",
        "end_sky_mesh_matches_six_faces_of_sixteen_by_sixteen_quads",
        "end_sky_mesh_matches_upstream_full_vertex_snapshots",
    ):
        if marker not in frame_encoder_source:
            blockers.append(f"Frame module End sky geometry is missing: {marker}")
    if "NOT a complete Horizon Frame renderer" not in supported_frame:
        blockers.append("Partial native frame transaction must explicitly disclaim missing Horizon passes")
    if "pub(crate) fn beacon_layers_supported(" not in native_build or "if !beacon_layers_supported(source)" not in native_build:
        blockers.append("Beacon overlay 6 packed V-range must be validated in the native converter and before frame clear")
    if '"gles2_hud_runs.h"' not in native_build or "Could not uniquely add the HUD run header to the Cargo rerun list" not in native_build:
        blockers.append("Android native build must copy and rerun-track the HUD draw-run coverage header")
    if ("NativeFrameEntityPassV1::Default" not in supported_frame
            or "kDefaultOverlays[]" not in native_bridge_cpp
            or "0u, 1u, 5u, 6u, 7u, 8u, 9u, 10u," not in native_bridge_cpp
            or "no_dynamic_lights : context" not in native_bridge_cpp):
        blockers.append("Native default batch must preserve End Portal ordering while suppressing dynamic light per portal quad")
    if "copy_entity_vertices_filtered_into(&source, &[], &mut output, &[0, 7, 8, 9, 10, 36, 6]).unwrap();" not in native_build:
        blockers.append("Entity converter regression fixture must cover default armour-glint and Beacon overlays 36/6")
    unsupported_guard = supported_frame.find("let unsupported = if")
    begin_frame_call = supported_frame.find("self.begin_frame(generation, frame_clear)?")
    if unsupported_guard < 0 or begin_frame_call < 0 or unsupported_guard > begin_frame_call:
        blockers.append("Unsupported GLES2 frame content must be rejected before begin_frame clears the surface")
    crumbling_prepare = runtime_frame.find("self.renderer.prepare_frame_crumbling_atlas_v1(&native_frame_fields)?;")
    hud_initialize = runtime_frame.find("self.renderer.ensure_hud_initialized(&frame_hud)?")
    runtime_begin_frame_call = runtime_frame.find("self.begin_frame(generation, frame_clear)?")
    if crumbling_prepare < 0 or hud_initialize < 0 or runtime_begin_frame_call < 0 or not hud_initialize < crumbling_prepare < runtime_begin_frame_call:
        blockers.append("Native crumbling atlas staging must finish after HUD initialization and before framebuffer clear")
    dynamic_light_upload = runtime_frame.find("self.renderer.set_dynamic_lights(&frame_dynamic_lights)?;")
    if dynamic_light_upload < 0 or runtime_begin_frame_call < 0 or dynamic_light_upload > runtime_begin_frame_call:
        blockers.append("Frame v1 field 44 dynamic block lights must reach the native terrain shader before framebuffer clear")
    for metadata_guard in (
        "!super::gles2_native::entity_quad_metadata_is_valid(frame.entities)",
        "!super::gles2_native::entity_quad_metadata_is_valid(frame.additive)",
        "!super::gles2_native::entity_quad_metadata_is_valid(frame.see_through)",
        "!super::gles2_native::entity_quad_metadata_is_valid(frame.celestial)",
    ):
        position = supported_frame.find(metadata_guard)
        if position < 0 or begin_frame_call < 0 or position > begin_frame_call:
            blockers.append("Entity quad metadata must be validated before begin_frame: " + metadata_guard)
    ensure_hud_call = runtime_frame.find("self.renderer.ensure_hud_initialized(&frame_hud)?")
    if ensure_hud_call < 0 or runtime_begin_frame_call < 0 or ensure_hud_call >= runtime_begin_frame_call:
        blockers.append("HUD-owned item-glint texture must be initialized before the world/entity frame begins")
    if "frame_glint_alpha" not in runtime_frame:
        blockers.append("Entity draws must use the current frame's glint alpha")
    if runtime_frame.count("self.renderer.draw_frame_entity_pass_v1(") != runtime_frame.count("frame_glint_alpha, frame_glint_ticks"):
        blockers.append("Every native entity material pass must receive the current frame's glint strength and armour scroll clock")
    if "self.renderer.ensure_hud_initialized(&frame_hud)?" not in runtime_frame:
        blockers.append("Entity glint must use the already initialized HUD-owned item-glint texture")
    for marker in (
        "fn shader_pack_inputs_unsupported(pack: &horizon_client_render::frame::PackInputs) -> bool",
        "fn shader_pack_inputs_fail_closed_before_frame_clear()",
    ):
        if marker not in egl:
            blockers.append("GLES2 PackInputs fail-closed helper/test is missing from the EGL runtime: " + marker)
    # This tuple is checked against the render-transaction slice only; regression-test
    # function names are validated against native_build in the dedicated test-marker loop below.
    for marker in (
        "let unsupported = if frame.title",
        "else if frame.hud.blur_at != 0",
        'Some("HUD background blur boundary")',
        "else if frame_hud.has_custom_text_shader",
        'Some("resource-pack core/text shader")',
        "else if shader_pack_inputs_unsupported(&frame.pack)",
        'Some("active shader-pack uniforms and custom render stages")',
        "let frame_chunk_fade = super::gles2_native::decode_frame_v1_f32(native_frame_fields.field(70)?, 70)?;",
        "let frame_title = super::gles2_native::decode_frame_v1_bool32(native_frame_fields.field(20)?, 20)?;",
        "frame_title, frame_camera[1], max_vertical_section_distance,",
        "let chunk_fade_ms = (f64::from(frame_chunk_fade) * 1000.0).floor().max(0.0) as u64;",
        "frame_section_distance, chunk_fade_ms, true, false",
        "frame_section_distance, chunk_fade_ms, false, true",
        "Some(\"title panorama frames\")",
        "Some(\"an End sky sprite without the End sky flag\")",
        "let frame_end_portal_sprites = super::gles2_native::decode_frame_v1_atlas_rects::<8>(native_frame_fields.field(61)?, 61)?;",
        "let frame_shader_game_time = super::gles2_native::decode_frame_v1_f32(native_frame_fields.field(60)?, 60)?;",
        "shader_game_time_supported(frame_shader_game_time)",
        "NativeFrameEntityPassV1::Default",
        "&frame_end_portal_sprites, frame_shader_game_time",
        "!super::gles2_native::crumbling_layers_supported(frame.entities)",
        "let frame_crumbling_sprite = super::gles2_native::decode_frame_v1_atlas_rects::<4>(native_frame_fields.field(62)?, 62)?;",
        "self.renderer.prepare_frame_crumbling_atlas_v1(&native_frame_fields)?;",
        "entity_passes_unsupported(frame.entity_spans.len(), frame.shadow_only.len())",
        "entity_quad_metadata_is_valid",
        "beacon_layers_supported(frame.entities)",
        "|| !super::gles2_native::see_through_layers_supported(frame.see_through)",
        "NativeFrameEntityPassV1::SeeThrough",
        "partial entity/celestial/glowing quads, mixed per-quad material metadata, or reserved entity layer bits",
        "frame.entities.iter().any(|vertex| !entity_overlay_supported(vertex.layer))",
        "frame.additive.iter().any(|vertex| !additive_entity_overlay_supported(vertex.layer))",
        "entity_quad_metadata_is_valid",
        "Some(\"entity overlays outside supported vanilla materials, additive geometry outside the vanilla dragon-eye overlay, or see-through geometry outside the vanilla name-tag overlay\")",
        "energy_swirl_layers_supported(",
        "NativeFrameEntityPassV1::EnergySwirl",
        "NativeFrameEntityPassV1::CrumblingOpaque",
        "NativeFrameEntityPassV1::CrumblingTranslucent",
        "NativeFrameEntityPassV1::Hand",
        "EnergySwirlLayer is a separate unlit ONE/ONE pass",
        "Some(\"first-person hand materials outside vanilla hurt/white-flash/ordinary/glint overlays or using HDR/OIT tiers\")",
        "Some(\"screen effects, post-processing, or menu blur\")",
        "Some(\"shader-pack water-plane reflection pass\")",
        "if let Some(pass) = unsupported",
        "GLES2 partial frame cannot render {pass} yet",
    ):
        if marker not in supported_frame:
            blockers.append("GLES2 partial frame must fail closed on unsupported frame content: " + marker)
    for marker in (
        "fn entity_overlay_supported(layer: u32) -> bool",
        "fn additive_entity_overlay_supported(layer: u32) -> bool",
    ):
        if marker not in native_build:
            blockers.append("GLES2 entity overlay policy helper is missing: " + marker)
    for marker in (
        "fn entity_passes_unsupported(entity_span_count: usize, _shadow_only_count: usize) -> bool",
        "entity_span_count != 0",
        "!super::entity_passes_unsupported(0, 1)",
        "the optional native shader-pack shadow map",
        "ordinary first-person local-player shadow geometry is intentionally inert",
        "entity_spans_fail_closed_but_vanilla_shadow_only_geometry_is_inert",
    ):
        if marker not in native_build:
            blockers.append("GLES2 must ignore vanilla shadow-only geometry without a native shadow map: " + marker)
    metadata_validation = supported_frame.find("if !super::gles2_native::entity_quad_metadata_is_valid(frame.entities)")
    inert_metadata_gate = supported_frame.find("frame.entities.iter().any(|vertex| !entity_overlay_supported(vertex.layer))")
    if metadata_validation < 0 or inert_metadata_gate < 0 or metadata_validation > inert_metadata_gate:
        blockers.append("GLES2 Runtime must reject reserved/mixed entity metadata before ignoring inert SDR HDR/OIT tier bits")
    blockers.extend(required_frame_gate_blockers(runtime_frame))
    for marker in (
        "let frame_cave_culling = super::gles2_native::decode_frame_v1_bool32(native_frame_fields.field(19)?, 19)?;",
        "self.prepare_visible_sections(frame_cave_culling)?;",
        "fn prepare_visible_sections(&mut self, cave_culling: bool) -> Result<(), String>",
        "self.apply_occlusion = cave_culling && self.occlusion_update_valid && self.occlusion.is_some();",
        "if occlusion.contains((key[0], key[1], key[2]))",
        "self.visible_section_keys.sort_unstable();",
    ):
        if marker not in egl:
            blockers.append("Frame v1 cave-occlusion migration is incomplete: " + marker)
    for marker in (
        "entity_quad_metadata_requires_complete_uniform_quads_and_known_bits",
        "see_through_accepts_only_the_name_tag_overlay_without_hdr_or_oit",
        "end_portal_sprites_supported",
        "end_portal_layers_supported",
        "shader_game_time_supported",
        "end_portal_sprites: &[f32; 8]",
        "end_portal_sprites.as_ptr(),",
        "end_portal_sprites: *const f32",
        "pavo_gles2_draw_frame_entity_pass_v1(",
        "pavo_gles2_prepare_frame_crumbling_atlas_v1(",
        "let origin_px = (f32::from(origin) * scale * dimension as f32).round();",
    ):
        if marker not in native_build:
            blockers.append("GLES2 entity preflight regression coverage is missing: " + marker)
    end_sky_stage = runtime_frame.find("self.draw_end_sky(uv, &native_mvp)?;")
    celestial_stage = runtime_frame.find("NativeFrameEntityPassV1::Celestial", end_sky_stage)
    opaque_terrain_stage = runtime_frame.find("self.draw_sections(generation, &native_mvp, &frame_camera, &native_fog_color, &native_fog_range, frame_section_distance, chunk_fade_ms, true, false)?;", celestial_stage)
    entity_stage = runtime_frame.find("NativeFrameEntityPassV1::Default", opaque_terrain_stage)
    text_stage = runtime_frame.find("NativeFrameEntityPassV1::Text", entity_stage)
    translucent_item_stage = runtime_frame.find("NativeFrameEntityPassV1::TranslucentItem", text_stage)
    opaque_crumbling_stage = runtime_frame.find("NativeFrameEntityPassV1::CrumblingOpaque", translucent_item_stage)
    shadow_stage = runtime_frame.find("NativeFrameEntityPassV1::Shadow", opaque_crumbling_stage)
    water_stage = runtime_frame.find("NativeFrameEntityPassV1::WaterMask", shadow_stage)
    energy_swirl_stage = runtime_frame.find("NativeFrameEntityPassV1::EnergySwirl", water_stage)
    additive_stage = runtime_frame.find("NativeFrameEntityPassV1::Additive", energy_swirl_stage)
    translucent_terrain_stage = runtime_frame.find("self.draw_sections(generation, &native_mvp, &frame_camera, &native_fog_color, &native_fog_range, frame_section_distance, chunk_fade_ms, false, true)?;", additive_stage)
    particle_stage = runtime_frame.find("NativeFrameEntityPassV1::TranslucentParticle", translucent_terrain_stage)
    deferred_outline_stage = runtime_frame.find("if frame_outline_after_terrain && !outline_primary.is_empty()", particle_stage)
    translucent_crumbling_stage = runtime_frame.find("NativeFrameEntityPassV1::CrumblingTranslucent", deferred_outline_stage)
    weather_stage = runtime_frame.find("self.renderer.draw_weather(&native_mvp, &native_fog_color, &native_fog_range)?;", translucent_crumbling_stage)
    see_through_stage = runtime_frame.find("NativeFrameEntityPassV1::SeeThrough", weather_stage)
    hand_clear_stage = runtime_frame.find("self.renderer.clear_depth_for_hand()?;", see_through_stage)
    hand_stage = runtime_frame.find("NativeFrameEntityPassV1::Hand", hand_clear_stage)
    hud_stage = runtime_frame.find("self.draw_hud(generation, &frame_hud, framebuffer_size)?", hand_stage)
    pass_positions = [end_sky_stage, celestial_stage, opaque_terrain_stage, entity_stage, text_stage,
                      translucent_item_stage, opaque_crumbling_stage, shadow_stage, water_stage,
                      energy_swirl_stage, additive_stage, translucent_terrain_stage, particle_stage,
                      deferred_outline_stage, translucent_crumbling_stage, weather_stage,
                      see_through_stage, hand_clear_stage, hand_stage, hud_stage]
    if min(pass_positions) < 0 or pass_positions != sorted(pass_positions):
        blockers.append("GLES2 native Frame v1 entity passes must retain Horizon opaque, additive, translucent, see-through, hand and HUD order")
    entity_draw_calls = re.findall(
        r"self\.renderer\.draw_frame_entity_pass_v1\((.*?)\)\?;",
        runtime_frame,
        flags=re.S,
    )
    if ("let relative_origin = [0.0f32; 3]" not in runtime_frame or len(entity_draw_calls) != 13
            or any("&relative_origin" not in call for call in entity_draw_calls)):
        blockers.append("All 13 native Frame v1 entity material passes must use bounded C++ conversion and the shared camera-relative origin")
    for marker in (
        "NativeFrameEntityPassV1::Default",
        "NativeFrameEntityPassV1::CrumblingOpaque",
        "NativeFrameEntityPassV1::EnergySwirl",
        "NativeFrameEntityPassV1::Additive",
        "NativeFrameEntityPassV1::SeeThrough",
        "NativeFrameEntityPassV1::Celestial",
        "NativeFrameEntityPassV1::Hand",
        "self.renderer.prepare_frame_crumbling_atlas_v1(&native_frame_fields)?;",
        "native_frame_fields.field(52)?.element_count > 0",
        "native_frame_fields.field(54)?.element_count > 0",
    ):
        if marker not in runtime_frame:
            blockers.append("Native Frame v1 direct entity dispatch is missing " + marker)
    for marker in (
        "pub(crate) fn copy_entity_vertices_into(",
        "pub(crate) fn copy_entity_vertices_filtered_into(",
        "fn entity_converter_filters_supported_material_runs_without_reordering_quads()",
        "overlay_filter: &[u16]",
        "&[13]",
        "&[14]",
        "&[15]",
        "&[32, 33]",
        "!overlay_filter.is_empty() && !overlay_filter.contains(&((quad[0].layer & 0xffff) as u16))",
        "output.clear();",
        "output.try_reserve_exact(capacity)",
        "fn entity_converter_reuses_existing_output_allocation()",
        "pub(crate) enum NativeFrameEntityPassV1",
        "pub(crate) fn draw_frame_entity_pass_v1(",
        "pub(crate) fn prepare_frame_crumbling_atlas_v1(",
        "see_through: bool,",
        "polygon_offset: bool,",
        "water_mask: bool,",
        "entity_shadow: bool,",
        "translucent_item: bool,",
        "i32::from(see_through)",
        "i32::from(polygon_offset)",
        "i32::from(water_mask)",
        "i32::from(entity_shadow)",
        "i32::from(translucent_item)",
        "glint_alpha: f32,",
        "frame_glint_alpha",
        "frame_glint_ticks",
        "fn entity_converter_preserves_armor_glint_uv_when_filtered()",
        "frame.glint_armor_rgba",
        "glint_ticks: f32",
        "pub(crate) struct Gles2EntityVertex",
        "size_of::<Gles2EntityVertex>() == 60",
        "offset_of!(Gles2EntityVertex, entity_tier) == 48",
        "offset_of!(Gles2EntityVertex, glint_uv) == 52",
        "glint_uv: if packed_uv_metadata {",
        "(vertex.light & 0xffff) as f32 / 65535.0",
        "(vertex.light >> 16) as f32 / 65535.0",
        "crumbling_converter_preserves_stage_light_origin_and_drops_block_light_semantics",
        "normal: [1, -1, 64, -64]",
        "source[2].normal[0] = 1;",
        "assert_eq!(vertex.atlas_origin, [0.0; 2]);",
        "crumbling_metadata_rejects_mixed_stage_origins_and_non_vanilla_payloads",
        "opaque_layer: (vertex.layer & 0xffff) as f32",
        "entity_tier: ((vertex.layer >> 16) & 0xff) as f32",
        "entity_converter_preserves_glint_uv_overlay_and_hdr_tier",
        "entity_converter_rejects_non_finite_glint_uv",
        "entity_quads_keep_camera_relative_positions_and_expand_to_triangles",
        "entity_converter_rejects_partial_quads_and_non_finite_vertices",
        "entity_converter_preserves_vertex_alpha_byte",

        "position: vertex.pos",
        "fn snorm8(value: i8) -> f32",
        "f32::from(value.max(-127)) / 127.0",
        "snorm8(vertex.normal[0])",
        "snorm8(vertex.normal[1])",
        "snorm8(vertex.normal[2])",
        "snorm8(vertex.normal[3])",
        "dynamic_lights: &[[f32; 4]]",
        "light[3] - distance",
        "}).clamp(0.0, 15.0) * 16.0 }",
        "entity_converter_applies_horizon_dynamic_block_lighting",
        "entity_converter_rejects_non_finite_dynamic_light_sources",
        "entity_converter_uses_only_the_sixteen_selected_dynamic_sources",
        "entity_converter_caps_dynamic_block_light_at_fifteen",
        "entity_converter_preserves_packed_normal_for_directional_lighting",
        "material_flags: (vertex.layer & 0xff) as u8",
    ):
        if marker not in native_build:
            blockers.append("GLES2 entity frame adapter is missing " + marker)
    terrain_renderer_cpp = read_repo("tools/gles2-hud-prototype/app/src/main/cpp/gles2_terrain_renderer.cpp")
    terrain_renderer_h = read_repo("tools/gles2-hud-prototype/app/src/main/cpp/gles2_terrain_renderer.h")
    if terrain_renderer_cpp.count("uniform float u_nether_lighting;") < 2:
        blockers.append("Both GLES2 fragment programs must declare the Nether lighting uniform")
    if terrain_renderer_cpp.count("float emission = clamp(v_material.x * 119.0, 0.0, 1.0) *") < 2:
        blockers.append("Both GLES2 fragment programs must keep terrain emission separate from entity flags")
    if "glVertexAttribPointer(7, 2, GL_UNSIGNED_BYTE, GL_TRUE" not in terrain_renderer_cpp or "offsetof(Gles2TerrainVertex, emission)" not in terrain_renderer_cpp:
        blockers.append("GLES2 normalized material attribute no longer reads the terrain emission byte")
    if "glVertexAttribPointer(7, 2, GL_FLOAT, GL_FALSE" not in terrain_renderer_cpp or "offsetof(Gles2TerrainVertex, glint_uv)" not in terrain_renderer_cpp:
        blockers.append("Direct-UV GLES2 entity draws do not bind Horizon glint UVs")
    if "for (float value : vertex.glint_uv)" not in terrain_renderer_cpp or "std::isfinite(vertex.entity_tier)" not in terrain_renderer_cpp:
        blockers.append("GLES2 vertex validation does not reject non-finite glint coordinates or HDR tiers")
    if terrain_renderer_cpp.count("varying mediump vec2 v_opaque;") < 3:
        blockers.append("Vertex and both fragment shaders must agree on the packed overlay/HDR-tier vec2 varying")
    if terrain_renderer_cpp.count("varying mediump vec4 v_color;") < 3:
        blockers.append("Entity vertex colour flags must retain sufficient varying precision")
    if "float flags = floor(v_color.a * 255.0 + 0.5);" in terrain_renderer_cpp:
        blockers.append("Entity material pass incorrectly treats vertex-colour alpha flags as emission")
    if ("float tint_alpha = v_color.a;" not in terrain_renderer_cpp
            or "if (u_direct_uv > 0.5 && overlay != 6.0) tint_alpha = 1.0;" not in terrain_renderer_cpp
            or "texel.a * tint_alpha" not in terrain_renderer_cpp):
        blockers.append("GLES2 shader must preserve terrain tint alpha while ignoring packed entity flags (except Beacon overlay 6)")
    if ("offsetof(Gles2TerrainVertex, entity_tier) == 48" not in terrain_renderer_h or
        "offsetof(Gles2TerrainVertex, glint_uv) == 52" not in terrain_renderer_h or
        "sizeof(Gles2TerrainVertex) == 60" not in terrain_renderer_h):
        blockers.append("GLES2 entity vertex ABI does not preserve overlay, HDR tier and glint UV")
    if terrain_renderer_cpp.count("floor(v_opaque.x + 0.5)") < 2 or "v_opaque.x < 0.5" not in terrain_renderer_cpp:
        blockers.append("GLES2 shaders do not consistently consume the packed overlay/HDR-tier varying")
    if "glVertexAttribPointer(6, 2, GL_FLOAT, GL_FALSE" not in terrain_renderer_cpp:
        blockers.append("GLES2 attribute 6 must transport both overlay id and HDR tier")
    # Nether cardinal lighting is a per-frame input; it must cross Rust FFI and
    # reach the GLES2 entity shader instead of silently using overworld vectors.
    bridge_header = read_repo("tools/gles2-hud-prototype/app/src/main/cpp/horizon_gles2_bridge.h")
    bridge_cpp = read_repo("tools/gles2-hud-prototype/app/src/main/cpp/horizon_gles2_bridge.cpp")
    for source, markers, label in (
        (native_build, ("frame_nether_lighting", "nether_lighting: i32", "i32::from(nether_lighting)"), "Rust GLES2 adapter"),
        (bridge_header, ("int nether_lighting",), "GLES2 bridge ABI"),
        (bridge_cpp, ("nether_lighting != 0", "handle->hud_renderer.glint_texture()", "handle->hud_renderer.glint_armor_texture()", "float glint_alpha", "float glint_ticks", "translucent_item != 0", "draw_solid != 0, draw_translucent != 0"), "GLES2 bridge dispatch"),
        (terrain_renderer_cpp, ("u_nether_lighting", "normalize(vec3(0.2, 1.0, -0.7))", "normalize(vec3(-0.2, u_nether_lighting > 0.5 ? -1.0 : 1.0, 0.7))"), "GLES2 entity shader"),
    ):
        for marker in markers:
            if marker not in source:
                blockers.append(label + " does not propagate Nether cardinal lighting: " + marker)
    # This renderer shares one EGL context with the HUD and other passes.
    # Restore every vertex attribute descriptor touched by draw_buffer_range.
    vertex_state_start = terrain_renderer_cpp.find("class VertexAttribState")
    vertex_state_end = terrain_renderer_cpp.find("class TextureUploadState", vertex_state_start)
    draw_range_start = terrain_renderer_cpp.find("void Gles2TerrainRenderer::draw_buffer_range(")
    draw_range_end = terrain_renderer_cpp.find("bool Gles2TerrainRenderer::draw_entity_batch(", draw_range_start)
    if vertex_state_start < 0 or vertex_state_end < 0:
        blockers.append("GLES2 renderer does not preserve shared vertex attribute state")
    else:
        vertex_state = terrain_renderer_cpp[vertex_state_start:vertex_state_end]
        for marker in ("GL_VERTEX_ATTRIB_ARRAY_ENABLED", "GL_VERTEX_ATTRIB_ARRAY_SIZE",
                       "GL_VERTEX_ATTRIB_ARRAY_TYPE", "GL_VERTEX_ATTRIB_ARRAY_NORMALIZED",
                       "GL_VERTEX_ATTRIB_ARRAY_STRIDE", "GL_VERTEX_ATTRIB_ARRAY_BUFFER_BINDING",
                       "glGetVertexAttribPointerv", "glVertexAttribPointer",
                       "glEnableVertexAttribArray", "glDisableVertexAttribArray"):
            if marker not in vertex_state:
                blockers.append("GLES2 vertex attribute state restore is missing " + marker)
    if draw_range_start < 0 or draw_range_end < 0:
        blockers.append("Cannot isolate GLES2 draw range")
    # Terrain and entity draws share the EGL context with HUD/launcher code.
    # Their baseline setup must restore the program and fixed-function state.
    draw_bindings_start = terrain_renderer_cpp.find("class TerrainDrawBindings")
    draw_bindings_end = terrain_renderer_cpp.find("class VertexAttribState", draw_bindings_start)
    if draw_bindings_start < 0 or draw_bindings_end < 0:
        blockers.append("GLES2 renderer does not preserve shared draw bindings")
    else:
        draw_bindings = terrain_renderer_cpp[draw_bindings_start:draw_bindings_end]
        for marker in ("GL_CURRENT_PROGRAM", "GL_COLOR_WRITEMASK", "GL_DEPTH_RANGE",
                       "GL_DEPTH_FUNC", "GL_DEPTH_WRITEMASK", "GL_BLEND_EQUATION_RGB",
                       "GL_BLEND_EQUATION_ALPHA", "GL_BLEND_SRC_RGB", "GL_BLEND_DST_RGB",
                       "GL_BLEND_SRC_ALPHA", "GL_BLEND_DST_ALPHA", "GL_SCISSOR_TEST",
                       "GL_STENCIL_TEST", "GL_CULL_FACE", "GL_POLYGON_OFFSET_FILL",
                       "GL_DEPTH_TEST", "GL_BLEND", "glUseProgram",
                       "glBlendEquationSeparate", "glBlendFuncSeparate"):
            if marker not in draw_bindings:
                blockers.append("GLES2 shared draw-state restoration is missing " + marker)

    for function_start, function_end, function_name in (
        (terrain_renderer_cpp.find("void Gles2TerrainRenderer::draw_sections("),
         terrain_renderer_cpp.find("bool Gles2TerrainRenderer::update_lightmap("),
         "terrain sections"),
        (terrain_renderer_cpp.find("bool Gles2TerrainRenderer::draw_entity_batch("),
         terrain_renderer_cpp.find("void Gles2TerrainRenderer::draw(", terrain_renderer_cpp.find("bool Gles2TerrainRenderer::draw_entity_batch(")),
         "reusable entity batches"),
        (terrain_renderer_cpp.find("void Gles2TerrainRenderer::draw("),
         terrain_renderer_cpp.find("void Gles2TerrainRenderer::abandon_context("),
         "single-section draw"),
    ):
        if function_start < 0 or function_end < 0 or "VertexAttribState vertex_attrib_state;" not in terrain_renderer_cpp[function_start:function_end]:
            blockers.append("GLES2 " + function_name + " pass does not scope vertex attribute state preservation")

    entity_draw_start = terrain_renderer_cpp.find("bool Gles2TerrainRenderer::draw_entity_batch(")
    entity_draw_end = terrain_renderer_cpp.find("void Gles2TerrainRenderer::draw(", entity_draw_start)
    if entity_draw_start < 0 or entity_draw_end < 0:
        blockers.append("Cannot isolate GLES2 entity draw cleanup")
    else:
        entity_draw = terrain_renderer_cpp[entity_draw_start:entity_draw_end]
        draw_state_start = entity_draw.find("VertexAttribState vertex_attrib_state;")
        if draw_state_start < 0 or "glDeleteBuffers(1, &entity_vbo_);" in entity_draw[draw_state_start:]:
            blockers.append("Reusable entity VBO must outlive its vertex attribute pointers and scoped draw-state restoration")

    hud_renderer_cpp = read_repo("tools/gles2-hud-prototype/app/src/main/cpp/gles2_hud_renderer.cpp")
    hud_state_start = hud_renderer_cpp.find("class HudDrawState")
    hud_state_end = hud_renderer_cpp.find("class HudArrayBufferState", hud_state_start)
    hud_draw_start = hud_renderer_cpp.find("bool Gles2HudRenderer::draw(")
    hud_draw_end = hud_renderer_cpp.find("void Gles2HudRenderer::release(", hud_draw_start)
    if hud_state_start < 0 or hud_state_end < 0 or hud_draw_start < 0 or hud_draw_end < 0:
        blockers.append("GLES2 HUD does not provide a scoped shared draw-state guard")
    else:
        hud_state = hud_renderer_cpp[hud_state_start:hud_state_end]
        for marker in ("GL_CURRENT_PROGRAM", "GL_VIEWPORT", "GL_SCISSOR_BOX",
                       "GL_COLOR_WRITEMASK", "GL_DEPTH_RANGE", "GL_DEPTH_CLEAR_VALUE", "GL_DEPTH_FUNC",
                       "GL_DEPTH_WRITEMASK", "GL_BLEND_EQUATION_RGB",
                       "GL_BLEND_EQUATION_ALPHA", "GL_BLEND_SRC_RGB", "GL_BLEND_DST_RGB",
                       "GL_BLEND_SRC_ALPHA", "GL_BLEND_DST_ALPHA",
                       "GL_VERTEX_ATTRIB_ARRAY_ENABLED", "GL_VERTEX_ATTRIB_ARRAY_SIZE",
                       "GL_VERTEX_ATTRIB_ARRAY_TYPE", "GL_VERTEX_ATTRIB_ARRAY_NORMALIZED",
                       "GL_VERTEX_ATTRIB_ARRAY_STRIDE", "GL_VERTEX_ATTRIB_ARRAY_BUFFER_BINDING",
                       "glGetVertexAttribPointerv", "glVertexAttribPointer",
                       "glBlendEquationSeparate", "glBlendFuncSeparate", "glClearDepthf", "glUseProgram"):
            if marker not in hud_state:
                blockers.append("GLES2 HUD state restoration is missing " + marker)
        hud_draw = hud_renderer_cpp[hud_draw_start:hud_draw_end]
        if "HudDrawState draw_state;" not in hud_draw:
            blockers.append("GLES2 HUD draw does not scope caller-state restoration")
        else:
            guard_position = hud_draw.find("HudDrawState draw_state;")
            first_gl_mutation = min((position for position in (
                hud_draw.find("glBindBuffer(GL_ARRAY_BUFFER, vertex_buffer_)"),
                hud_draw.find("glUseProgram(program_)"),
                hud_draw.find("glViewport(0, 0, framebuffer_width, framebuffer_height)"),
                hud_draw.find("glVertexAttribPointer(position_"),
            ) if position >= 0), default=-1)
            validated_patches = hud_draw.find("if (frame.vertex_count == 0 && frame.patch_count == 0)")
            if first_gl_mutation < 0 or guard_position > first_gl_mutation or validated_patches < 0 or validated_patches > guard_position:
                blockers.append("GLES2 HUD must validate CPU inputs before creating its state guard and mutating GL")
    # Reject NaN/Inf before bounds calculation or GLES2 vertex upload; a
    # malformed streamed vertex must not poison culling or shader coordinates.
    if "bool terrain_vertices_are_finite(const Gles2TerrainVertex* vertices, std::size_t count)" not in terrain_renderer_cpp:
        blockers.append("GLES2 VBO uploads do not reject non-finite vertex attributes")
    if "if (!terrain_vertices_are_finite(vertices, count))" not in terrain_renderer_cpp:
        blockers.append("GLES2 VBO upload path bypasses finite vertex validation")
    for field in ("vertex.position", "vertex.uv", "vertex.atlas_origin", "vertex.atlas_scale", "vertex.opaque_layer"):
        if field not in terrain_renderer_cpp:
            blockers.append("GLES2 finite vertex validation omits " + field)

    entity_batch_start = terrain_renderer_cpp.find("bool Gles2TerrainRenderer::draw_entity_batch(")
    entity_batch_end = terrain_renderer_cpp.find("void Gles2TerrainRenderer::draw(", entity_batch_start)
    if entity_batch_start < 0 or entity_batch_end < 0:
        blockers.append("Cannot isolate reusable GLES2 entity batch validation")
    else:
        entity_batch = terrain_renderer_cpp[entity_batch_start:entity_batch_end]
        if "if (!terrain_vertices_are_finite(vertices, count))" not in entity_batch:
            blockers.append("Reusable GLES2 entity uploads do not reject non-finite vertex attributes")
        for marker in (
            "gles2_end_portal::valid_sprites(end_portal_sprites)",
            "gles2_end_portal::valid_time(shader_game_time)",
            "vertex.opaque_layer - expected_overlay",
            "vertex.color[0] != 0",
            "has_end_portal ? end_portal_sprites : nullptr",
        ):
            if marker not in entity_batch:
                blockers.append("Reusable GLES2 entity batch is missing End portal validation/routing: " + marker)
    if "translucent_uniforms_.end_portal_sprites < 0 || translucent_uniforms_.shader_game_time < 0" not in terrain_renderer_cpp:
        blockers.append("GLES2 translucent program does not require both End portal uniforms to link")

    for function_name, end_marker, description in (
        ("bool Gles2TerrainRenderer::upload_section(", "bool Gles2TerrainRenderer::set_section_solid_ranges(", "section"),
        ("Gles2TerrainRenderer::upload_lod(", "void Gles2TerrainRenderer::remove_lod(", "LOD"),
    ):
        function_start = terrain_renderer_cpp.find(function_name)
        function_end = terrain_renderer_cpp.find(end_marker, function_start)
        if function_start < 0 or function_end < 0:
            blockers.append("Cannot isolate GLES2 " + description + " upload validation")
        else:
            upload_function = terrain_renderer_cpp[function_start:function_end]
            finite_checks = [
                upload_function.find("terrain_vertices_are_finite(opaque, opaque_count)"),
                upload_function.find("terrain_vertices_are_finite(cutout, cutout_count)"),
                upload_function.find("terrain_vertices_are_finite(translucent, translucent_count)"),
            ]
            bounds_calculation = upload_function.find("gles2_terrain_mesh_bounds(")
            if any(position < 0 for position in finite_checks) or bounds_calculation < 0 or max(finite_checks) > bounds_calculation:
                blockers.append("GLES2 " + description + " upload computes mesh bounds before rejecting non-finite vertices")

    shader_create_start = terrain_renderer_cpp.find("GLuint compile_shader(")
    shader_create_end = terrain_renderer_cpp.find("GLuint link_program(", shader_create_start)
    if shader_create_start < 0 or shader_create_end < 0:
        blockers.append("Cannot isolate GLES2 shader allocation")
    else:
        shader_create = terrain_renderer_cpp[shader_create_start:shader_create_end]
        shader_create_steps = (
            "clear_gl_errors();",
            "GLuint shader = glCreateShader(type);",
            "const GLenum create_error = glGetError();",
            "if (create_error != GL_NO_ERROR || !shader)",
            "if (shader) glDeleteShader(shader);",
            "glShaderSource(shader, 1, &prepared_source_ptr, nullptr);",
            "const GLenum source_error = glGetError();",
            "glCompileShader(shader);",
            "const GLenum compile_error = glGetError();",
            "glGetShaderiv(shader, GL_COMPILE_STATUS, &ok);",
            "const GLenum status_error = glGetError();",
        )
        offsets = [shader_create.find(step) for step in shader_create_steps]
        if any(offset < 0 for offset in offsets) or offsets != sorted(offsets):
            blockers.append("GLES2 shader allocation does not clear stale errors, capture creation immediately, and clean up partial objects")
        link_start = terrain_renderer_cpp.find("GLuint link_program(")
        link_end = terrain_renderer_cpp.find("}  // namespace", link_start)
        if link_start < 0 or link_end < 0:
            blockers.append("Cannot isolate GLES2 program creation and link")
        else:
            link_code = terrain_renderer_cpp[link_start:link_end]
            link_steps = (
                "const GLenum create_error = glGetError();",
                "if (create_error != GL_NO_ERROR || !program)",
                "const GLenum setup_error = glGetError();",
                "if (setup_error != GL_NO_ERROR)",
                "glLinkProgram(program);",
                "const GLenum link_error = glGetError();",
                "if (link_error != GL_NO_ERROR)",
                "glGetProgramiv(program, GL_LINK_STATUS, &linked);",
                "const GLenum status_error = glGetError();",
                "if (status_error != GL_NO_ERROR)",
            )
            offsets = [link_code.find(step) for step in link_steps]
            if any(offset < 0 for offset in offsets) or offsets != sorted(offsets):
                blockers.append("GLES2 program creation, setup, and link status are not checked in order")
    create_programs_start = terrain_renderer_cpp.find("bool Gles2TerrainRenderer::create_programs()")
    create_programs_end = terrain_renderer_cpp.find("bool Gles2TerrainRenderer::cache_uniforms(", create_programs_start)
    if create_programs_start < 0 or create_programs_end < 0:
        blockers.append("Cannot isolate GLES2 extension capability detection")
    else:
        create_programs = terrain_renderer_cpp[create_programs_start:create_programs_end]
        extension_steps = (
            "clear_gl_errors();",
            "glGetString(GL_EXTENSIONS)",
            "const GLenum extensions_error = glGetError();",
            "if (extensions_error != GL_NO_ERROR)",
        )
        offsets = [create_programs.find(step) for step in extension_steps]
        if any(offset < 0 for offset in offsets) or offsets != sorted(offsets):
            blockers.append("GLES2 extension detection does not validate the GL capability query")
    # Replacing a resident mesh must budget against memory retained after
    # removing the old mesh, not against the old mesh plus its replacement.
    for marker in (
        "const std::size_t retained_bytes = resident_bytes_ - previous_bytes;",
        "replacement_bytes > kMaximumResidentBytes - retained_bytes",
        "GLES2 temporary plus resident VBO budget exceeded for LOD",
    ):
        if marker not in terrain_renderer_cpp:
            blockers.append("GLES2 replacement VBO budget accounting is missing " + marker)
    # Driver diagnostic retrieval is itself a GLES2 operation and must not
    # silently replace the useful compile/link failure with an unchecked log call.
    for marker in (
        "glGetShaderInfoLog(shader",
        "const GLenum log_error = glGetError();",
        "Shader compilation failed and glGetShaderInfoLog failed",
        "glGetProgramInfoLog(program",
        "Program link failed and glGetProgramInfoLog failed",
        "bool Gles2TerrainRenderer::cache_uniforms(",
        "GLES2 uniform-location queries failed",
        "if (!cache_uniforms(solid_program_, &solid_uniforms_)) return false;",
        "if (!cache_uniforms(translucent_program_, &translucent_uniforms_)) return false;",
    ):
        if marker not in terrain_renderer_cpp:
            blockers.append("GLES2 shader diagnostics/uniform validation is missing " + marker)
    terrain_upload_start = terrain_renderer_cpp.find("bool Gles2TerrainRenderer::upload_buffer(")
    terrain_upload_end = terrain_renderer_cpp.find("bool Gles2TerrainRenderer::upload_solid(", terrain_upload_start)
    if terrain_upload_start < 0 or terrain_upload_end < 0:
        blockers.append("Cannot isolate GLES2 terrain VBO allocation/upload")
    else:
        terrain_upload = terrain_renderer_cpp[terrain_upload_start:terrain_upload_end]
        for marker in (
            "const GLenum generate_error = glGetError();",
            "if (generate_error != GL_NO_ERROR || !replacement_buffer)",
            "glDeleteBuffers(1, &replacement_buffer);",
            "Terrain glGenBuffers failed: 0x%x (buffer %u)",
            "glBufferData(GL_ARRAY_BUFFER",
        ):
            if marker not in terrain_upload:
                blockers.append("GLES2 terrain VBO allocation guard is missing " + marker)
    entity_draw_start = terrain_renderer_cpp.find("bool Gles2TerrainRenderer::draw_entity_batch(")
    entity_draw_end = terrain_renderer_cpp.find("void Gles2TerrainRenderer::draw(", entity_draw_start)
    if entity_draw_start < 0 or entity_draw_end < 0:
        blockers.append("Cannot isolate the provisional GLES2 entity material-stage policy")
    else:
        entity_draw = terrain_renderer_cpp[entity_draw_start:entity_draw_end]
        for marker in (
            "glDepthMask(!additive && !see_through && !entity_shadow && !translucent_item && !celestial && !crumbling && !has_energy_swirl);",
            "draw_buffer_range(entity_program, entity_uniforms, entity_vbo_, 0,",
            "glBlendFuncSeparate(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA,\n                                    GL_ONE, GL_ONE_MINUS_SRC_ALPHA);",
            "bool additive, bool see_through, bool polygon_offset, bool water_mask,\n    bool entity_shadow, bool translucent_item, bool nether_lighting, bool celestial,\n    bool crumbling, bool translucent_crumbling, const float crumbling_sprite_size[2]",
            "GLuint item_glint_texture, GLuint armor_glint_texture,\n    float glint_alpha, float glint_ticks",
            "!item_glint_texture || !armor_glint_texture || !std::isfinite(glint_alpha) || !std::isfinite(glint_ticks)",
            "item_glint_texture, armor_glint_texture,",
            "std::clamp(glint_alpha, 0.0f, 1.0f), glint_ticks",
            "(water_mask && !water_mask_program_)",
            "(entity_shadow && !entity_shadow_program_)",
            "(additive && (see_through || polygon_offset || water_mask || entity_shadow || translucent_item))",
            "(see_through && (polygon_offset || water_mask || entity_shadow || translucent_item))",
            "(polygon_offset && (water_mask || entity_shadow || translucent_item))",
            "(water_mask && (entity_shadow || translucent_item))",
            "(entity_shadow && translucent_item)",
            "glColorMask(!water_mask, !water_mask, !water_mask, !water_mask);",
            "if (water_mask)",
            "glDisable(GL_BLEND);",
            "const GLuint entity_program = water_mask ? water_mask_program_ :",
            "(entity_shadow ? entity_shadow_program_ :\n             (has_energy_swirl ? energy_swirl_program_ : translucent_program_));",
            "if (see_through || polygon_offset || entity_shadow || crumbling)",
            "if (polygon_offset || entity_shadow || crumbling)",
            "if (entity_shadow) glPolygonOffset(0.015f, 128.0f);",
            "glDepthMask(!additive && !see_through && !entity_shadow && !translucent_item && !celestial && !crumbling && !has_energy_swirl);",
            "glDepthFunc((see_through || celestial) ? GL_ALWAYS : GL_GEQUAL);",
            "glEnable(GL_CULL_FACE);",
            "glCullFace(GL_BACK);",
            "glEnable(GL_POLYGON_OFFSET_FILL);",
            "glPolygonOffset(1.0f, 10.0f);",
        ):
            if marker not in entity_draw:
                blockers.append("GLES2 entity-stage limitation audit changed; reclassify before enabling Game handoff: " + marker)
    for marker in (
        "void Gles2TerrainRenderer::draw_sections(",
        "float max_section_distance, std::uint64_t chunk_fade_ms,",
        "if (draw_solid)",
        "if (draw_translucent)",
        "const char* kWaterMaskFragmentShader =",
        "const char* kEntityShadowFragmentShader =",
        "entity_shadow_program_ = link_program(entity_shadow_fragment.c_str(), fragment_highp_available_, error_, sizeof(error_));",
        "if (entity_shadow_program_) glDeleteProgram(entity_shadow_program_);",
        "entity_shadow_program_ = 0;",
        "gl_FragColor = vec4(0.0);",
        "water_mask_program_ = link_program(water_mask_fragment.c_str(), fragment_highp_available_, error_, sizeof(error_));",
        "if (water_mask_program_) glDeleteProgram(water_mask_program_);",
        "water_mask_program_ = 0;",
        "glGetIntegerv(GL_CULL_FACE_MODE, &cull_mode_)",
        "glCullFace(static_cast<GLenum>(cull_mode_))",
        "glGetFloatv(GL_POLYGON_OFFSET_FACTOR, &polygon_offset_factor_)",
        "glGetFloatv(GL_POLYGON_OFFSET_UNITS, &polygon_offset_units_)",
        "glPolygonOffset(polygon_offset_factor_, polygon_offset_units_)",
        "glActiveTexture(GL_TEXTURE2)",
        "glActiveTexture(GL_TEXTURE3)",
        "glGetIntegerv(GL_TEXTURE_BINDING_2D, &texture3_)",
        "glBindTexture(GL_TEXTURE_2D, static_cast<GLuint>(texture3_))",
        "uniform sampler2D u_glint_armor;",
        "uniform float u_glint_offset_u;",
        "uniform float u_glint_offset_v;",
        "normalized_glint_phase(glint_ticks, 110000.0f)",
        "normalized_glint_phase(glint_ticks, 30000.0f)",
        '#include "gles2_glint_phase.h"',
        "normalized_glint_phase(glint_ticks, 110000.0f)",
        "normalized_glint_phase(glint_ticks, 30000.0f)",
        "glGetIntegerv(GL_TEXTURE_BINDING_2D, &texture2_)",
        "glBindTexture(GL_TEXTURE_2D, static_cast<GLuint>(texture2_))",
        "uniform sampler2D u_glint_item;",
        "uniform sampler2D u_glint_armor;",
        "uniform float u_glint_offset_u;",
        "uniform float u_glint_offset_v;",
        "glActiveTexture(GL_TEXTURE3)",
        "glGetIntegerv(GL_TEXTURE_BINDING_2D, &texture3_)",
        "glBindTexture(GL_TEXTURE_2D, static_cast<GLuint>(texture3_))",
        "scaled.x * c - scaled.y * sn - u_glint_offset_u",
        "scaled.x * sn + scaled.y * c + u_glint_offset_v",
        "u_glint_offset_v",
        "uniform float u_glint_alpha;",
        "varying mediump vec2 v_glint_uv;",
        "uniform float u_crumbling;",
        "uniform vec2 u_crumbling_sprite;",
        "CRUMBLING_UV_BEGIN",
        "vec2 slot = vec2(mod(stage, 4.0), floor(stage / 4.0));",
        "vec2 origin = slot * 64.0;",
        "glCopyTexSubImage2D(GL_TEXTURE_2D, 0, destination_x, destination_y,",
        "local.glint_uv[0] = static_cast<float>(stage_index);",
        "crumbling_stage_texture_",
        "glBlendFuncSeparate(GL_DST_COLOR, GL_SRC_COLOR, GL_ONE, GL_ZERO)",
        "texture2D(u_glint_item, v_glint_uv)",
        "color.rgb += glint.rgb * glint.rgb;",
        "uniforms->item_glint = glGetUniformLocation(program, \"u_glint_item\");",
        "uniforms->armor_glint = glGetUniformLocation(program, \"u_glint_armor\");",
        "uniforms->glint_offset_u = glGetUniformLocation(program, \"u_glint_offset_u\");",
        "uniforms->glint_offset_v = glGetUniformLocation(program, \"u_glint_offset_v\");",
        "glUniform1f(uniforms.glint_offset_u, glint_offset_u)",
        "glUniform1f(uniforms.glint_offset_v, glint_offset_v)",
        "glUniform1i(uniforms.armor_glint, 3)",
        "!item_glint_texture || !armor_glint_texture || !std::isfinite(glint_alpha)",
        "uniforms->glint_alpha = glGetUniformLocation(program, \"u_glint_alpha\");",
    ):
        if marker not in terrain_renderer_cpp:
            blockers.append("GLES2 draw-state guard does not restore cull/polygon-offset state: " + marker)
    for marker in (
        "u_direct_uv",
        "glBlendFuncSeparate(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA,\n                                    GL_ONE, GL_ONE_MINUS_SRC_ALPHA);",
        "overlay == 2.0 || overlay == 4.0 || overlay == 6.0",
        "float tint_alpha = v_color.a;",
        "if (u_direct_uv > 0.5 && overlay != 6.0) tint_alpha = 1.0;",
        "texel.a * tint_alpha",
        "const GLsizeiptr required_bytes =\n        static_cast<GLsizeiptr>(count * sizeof(Gles2TerrainVertex));\n    clear_gl_errors();",
        "const GLenum allocation_error = glGetError();",
        "if (!replacement_buffer || allocation_error != GL_NO_ERROR)",
        "Could not allocate reusable GLES2 entity buffer (GL 0x%x)",
        "std::numeric_limits<GLsizeiptr>::max()) /",
        "sizeof(Gles2TerrainVertex)",
        "if (!entity_vbo_ || static_cast<std::size_t>(required_bytes) > entity_vbo_capacity_bytes_)",
        "glBufferData(GL_ARRAY_BUFFER, required_bytes, upload_vertices, GL_STREAM_DRAW)",
        "glBufferSubData(GL_ARRAY_BUFFER, 0, required_bytes, upload_vertices)",
        "glBufferData(GL_ARRAY_BUFFER,\n                         static_cast<GLsizeiptr>(entity_vbo_capacity_bytes_),\n                         nullptr, GL_STREAM_DRAW)",
        "entity_vbo_capacity_bytes_ = static_cast<std::size_t>(required_bytes)",
        "if (entity_vbo_) glDeleteBuffers(1, &entity_vbo_)",
        "entity_vbo_ = replacement_buffer",
        "draw_buffer_range(entity_program, entity_uniforms, entity_vbo_, 0",
        "GLES2 entity buffer sub-update failed: 0x%x",
        "GLES2 entity buffer growth upload failed: 0x%x",
        "const GLenum generate_error = glGetError();",
        "if (generate_error != GL_NO_ERROR || !*texture)",
        "glDeleteTextures(1, texture);",
        "Texture upload/configuration failed: 0x%x",

    ):
        if marker not in terrain_renderer_cpp:
            blockers.append("GLES2 entity shader/pass is missing " + marker)
native_stream_adapter = read_repo("patches/horizon-078/gles2-native-stream-adapter.py")
native_lod_queue = read_repo("patches/horizon-078/gles2-native-lod-queue.py")
native_game_backend = read_repo("patches/horizon-078/renderer-native-game-backend.py")
loading_game_backend = read_repo("patches/horizon-078/renderer-loading-gles2.py")
lod_backend_checker = read_repo("tools/check_android5_lod_backend.py")
cutout_patcher = read_repo("patches/horizon-078/gles2-native-lod-cutout.py")
cutout_checker = read_repo("tools/check_android5_gles2_lod_cutout.py")
game_backend_template = read_repo("patches/horizon-078/game/gles2_game_backend.rs")
game_runtime_adapter_template = read_repo("patches/horizon-078/game/gles2_game_runtime_adapter.rs")
terrain_animation_adapter = read_repo("patches/horizon-078/gles2-terrain-adapter.py")
game_backend_patcher = read_repo("patches/horizon-078/renderer-gles2-game-backend.py")
# Terrain animation state belongs to the EGL-owned Runtime, not Gles2GameBackend.
# The Game backend supplies pack definitions and the user setting; Runtime reads
# the validated Frame v1 U64 tick, collects active atlas-layer blends, and commits
# only after every GLES2 upload succeeds.
for marker in (
    "sprite_animations: Vec<horizon_client_render::sprites::SpriteAnimation>,",
    "sprite_animation_tracker: horizon_client_render::gles2_terrain::Gles2SpriteAnimationTracker,",
    "sprite_animation_updates: Vec<horizon_client_render::gles2_terrain::AnimatedSpriteUpdate>,",
    "decode_frame_v1_u64(native_frame_fields.field(63)?, 63)?",
    "self.update_sprite_animations(frame_ticks)?;",
    "fn update_sprite_animations(&mut self, tick: u64)",
    "self.sprite_animation_tracker.collect_updates(",
    "self.update_atlas_layer(generation, update.layer, &update.pixels)",
    "self.sprite_animation_tracker.commit_updates();",
    "self.sprite_animation_tracker.abort_updates();",
    "self.active_animated_layers()",
    "assets.animated_layers.insert(layer, replacement)",
):
    if marker not in native_build_lifecycle:
        blockers.append("GLES2 Runtime is missing Frame v1-driven block-sprite animation support: " + marker)
for marker in (
    "let blend = animation.blend(tick);",
    "let current = animation.pixels(blend.frame);",
    "let next = animation.pixels(blend.next);",
    "active_layers.binary_search(&animation.layer).is_err()",
    "u32::from(a) * (1000 - interpolation_millis)",
    "u32::from(b) * interpolation_millis + 500) / 1000",
):
    if marker not in terrain_animation_adapter:
        blockers.append("GLES2 terrain animation adapter is missing vanilla SpriteAnimation behavior: " + marker)
for marker in (
    "&pack.render.animations,",
    "self.animated_textures,",
):
    if marker not in game_backend_template:
        blockers.append("GLES2 Game backend does not hand pack animation definitions/settings to Runtime: " + marker)
for forbidden in ("sprite_animation_states", "animate_block_textures", "frame.ticks"):
    if forbidden in game_backend_template:
        blockers.append("GLES2 Game backend must not duplicate Runtime-owned terrain animation state: " + forbidden)
for marker in (
    "let animated_hud_ticks = if animated_textures { frame.ticks } else { 0 };",
    "animated_textures,",
):
    if marker not in game_runtime_adapter_template:
        blockers.append("GLES2 Runtime adapter does not preserve the animation setting/tick handoff: " + marker)
for marker in (
    "Terrain sprite-animation ownership must live in Runtime and consume validated Frame v1 field 63",
    "sprite_animation_states",
    "animate_block_textures",
):
    if marker not in game_backend_patcher:
        blockers.append("GLES2 Game backend patcher must enforce single-owner Runtime sprite animation: " + marker)
for marker in (
    "fn queue_native_lods(",
    "Native LOD backend must preserve cutout-column residency",
    "remaining.extend(pending_meshes);",
    "std::iter::once(tile).chain(pending_removals).collect()",
    "NativeLodStreamBackend::set_native_cutout_columns(",
):
    if marker not in cutout_patcher:
        blockers.append("GLES2 Game native LOD adapter does not preserve rejected work: " + marker)
if "fn queue_lods(" not in cutout_checker or "set_native_cutout_columns(" not in cutout_checker:
    blockers.append("Native LOD cutout checker does not verify Game cutout publication ordering")

for marker in (
    "fn supports_cutout_columns(&self) -> bool { true }",
    "self.pending_lod_cutout = Some(Some(columns.into_iter().collect()));",
    "self.renderer.set_lod_cutout(&cutout)?;",
    "self.renderer.set_section_lod_retiring(key, true)?;",
    "Duration::from_millis(600)",
    "self.lod_cutout.contains(&(x, z))",
    "self.lod_retiring_sections.extend(keys);",
    "fn expire_fading_sections(&mut self) -> Result<(), String>",
):
    if marker not in cutout_patcher:
        blockers.append("Native GLES2 LOD cutout patcher is missing " + marker)
for marker in (
    "fn supports_cutout_columns(&self) -> bool { true }",
    "self.pending_lod_cutout = Some(Some(columns.into_iter().collect()));",
    "fn apply_pending_lod_cutout(&mut self, generation: WindowGeneration)",
    "fn expire_fading_sections(&mut self) -> Result<(), String>",
):
    if marker not in egl:
        blockers.append("Generated GLES2 Runtime has incomplete LOD cutout residency: " + marker)
for marker in (
    "self.renderer.set_section_lod_retiring(key, true)?;",
    "Gles2LodFade::fade_out(entry.second.lod_dying_at, 0u, lod_now)",
    "if (lod_cutout_.find({entry.first[0], entry.first[2]}) != lod_cutout_.end()) continue;",
):
    if marker not in cutout_patcher and marker not in read_repo("patches/horizon-078/gles2-native-lod-cutout.py"):
        blockers.append("Native GLES2 LOD cutout/fade contract is missing " + marker)
if "fn queue_lods(" not in cutout_checker or "set_native_cutout_columns(" not in cutout_checker:
    blockers.append("Native LOD cutout checker does not verify Game cutout publication ordering")
cutout_test = read_repo("tools/test_android5_gles2_lod_cutout.py")
cutout_workflow_steps = (
    "python3 tools/test_android5_gles2_lod_cutout.py \"$RUNNER_TEMP/horizon-078\"",
    "python3 patches/horizon-078/gles2-native-lod-cutout.py \"$RUNNER_TEMP/horizon-078\"",
    "python3 tools/check_android5_gles2_lod_cutout.py \"$RUNNER_TEMP/horizon-078\"",
)
cutout_workflow_positions = [diagnostic_workflow.find(step) for step in cutout_workflow_steps]
if any(position < 0 for position in cutout_workflow_positions) or cutout_workflow_positions != sorted(cutout_workflow_positions):
    blockers.append("Diagnostic workflow must fixture-test, apply and check the native LOD cutout migration in order")
if "byte-identical" not in cutout_test.lower():
    blockers.append("Native LOD cutout fixture must verify byte-for-byte patcher idempotence")

game_backend_patcher = read_repo("patches/horizon-078/renderer-gles2-game-backend.py")
game_backend_checker = read_repo("tools/check_android5_gles2_game_backend.py")
game_backend_test = read_repo("tools/test_android5_gles2_game_backend_patcher.py")
for marker in (
    "impl<'frame> horizon_render_api::RenderBackend<horizon_client_render::frame::Frame<'frame>>",
    "drawn_sections: None,",
    "fn screen_size(&self) -> [u32; 2]",
    "fn display_changed(&mut self) -> bool",
    "fn wants_water_plane(&self) -> bool",
    "fn set_pass_timing(&mut self, _on: bool)",
    "fn visible_block_entities(",
    "self.runtime.visible_block_entities(fade_seconds)",
    "gamma: f32,",
    "fullbright: bool,",
):
    if marker not in game_backend_patcher and marker not in read_repo("patches/horizon-078/game/gles2_game_backend.rs"):
        blockers.append("GLES2 Game backend adapter template is missing " + marker)
for marker in (
    "fn screen_size(&self) -> [u32; 2];",
    "fn camera_frustum(",
    "fn display_changed(&mut self) -> bool;",
    "fn wants_water_plane(&self) -> bool;",
    "fn set_pass_timing(&mut self, on: bool);",
    "fn native_shadow(&self) -> bool;",
    "fn invalidate_menu_blur(&mut self);",
    "fn has_cached_menu_blur(&self, radius: f32) -> bool;",
    "fn set_detailed_gpu_timing(&mut self, enabled: bool);",
    "fn visible_block_entities(",
    "fn apply_ui_settings(",
    "_gamma: f32,",
    "_fullbright: bool,",
):
    if marker not in read_repo("patches/horizon-078/renderer-loading-gles2.py"):
        blockers.append("GameRendererBackend common surface is missing " + marker)
for marker in (
    "pub drawn_sections: Option<usize>,",
    "pub last_encode_ns: u64,",
    "drawn_sections: Some(self.drawn_sections),",
    "last_encode_ns: self.last_encode.as_nanos()",
    "RendererMetrics must represent unsupported native visibility counts explicitly",
):
    if marker not in metrics_patcher:
        blockers.append("Backend-neutral renderer metrics do not preserve unsupported values: " + marker)
if "renderer-metrics-api.py" not in diagnostic_workflow or "renderer-gles2-game-backend.py" not in diagnostic_workflow:
    blockers.append("Diagnostic workflow must install metrics and the GLES2 Game backend adapter")
metrics_at = diagnostic_workflow.find("python3 patches/horizon-078/renderer-metrics-api.py")
dispatch_at = diagnostic_workflow.find("python3 patches/horizon-078/renderer-game-dispatch.py")
object_at = diagnostic_workflow.find("python3 patches/horizon-078/renderer-game-object.py")
cutout_at = diagnostic_workflow.find("python3 patches/horizon-078/gles2-native-lod-cutout.py")
stars_at = diagnostic_workflow.find("python3 patches/horizon-078/gles2-stars.py")
game_backend_at = diagnostic_workflow.find("python3 patches/horizon-078/renderer-gles2-game-backend.py")
if min(metrics_at, dispatch_at, object_at, cutout_at, stars_at, game_backend_at) < 0 or not (metrics_at < dispatch_at < object_at < stars_at < game_backend_at < cutout_at):
    blockers.append("GLES2 Game adapter must be installed after frame, metrics, Loading and sky passes; native LOD cutout must extend that generated adapter afterward")
display_backend_at = diagnostic_workflow.find("python3 patches/horizon-078/renderer-display-backend.py")
android_split_at = diagnostic_workflow.find("python3 patches/horizon-078/renderer-game-android-split.py")
live_gate_at = diagnostic_workflow.find("python3 tools/check_android5_live_renderer_integration.py")
if min(display_backend_at, android_split_at, live_gate_at) < 0 or not (display_backend_at < android_split_at < live_gate_at):
    blockers.append("Android single-window split adapter must be installed after display capabilities and before live Game readiness is evaluated")
for marker in (
    "byte-idempotent",
    "impl<'frame> horizon_render_api::RenderBackend<horizon_client_render::frame::Frame<'frame>>",
    "self.settings.extras.fullbright",
):
    if marker not in game_backend_checker and marker not in game_backend_test:
        blockers.append("GLES2 Game adapter checker/fixture is missing " + marker)

workflow = read_repo(".github/workflows/pavohorizon-078-android22-diagnostic.yml")
runtime_test_command = 'python3 "$GITHUB_WORKSPACE/tools/run_android5_native_runtime_tests.py" "$RUNNER_TEMP/horizon-078" --release'
if runtime_test_command not in workflow:
    blockers.append("Android5 player-camera/fog runtime regressions must invoke the repository test runner by absolute workspace path from the temporary Horizon working directory")
if "check_gles2_border_shaders.py" not in workflow or "glslang-tools" not in workflow:
    blockers.append("Android5 diagnostic workflow must compile both world-border GLSL ES 1.00 shaders")
if "prepared_texture_uploads_preserve_layer_order_and_settings" not in workflow:
    blockers.append("Android5 diagnostic workflow must run the vanilla PreparedTextures mip-chain regression")
for marker in (
    "pub trait NativeTerrainStreamBackend<Mesh>",
    "pub trait NativeLodStreamBackend<Mesh>",
    "fn supports_cutout_columns(&self) -> bool { false }",
    "fn window_generation(&self) -> WindowGeneration",
    "generation: WindowGeneration",
    "eye_in_section: [f32; 3]",
    "Result<(), RenderBackendError>",
):
    if marker not in render_api:
        blockers.append("Native GLES2 streaming API is missing " + marker)
if "Send" in render_api[render_api.find("pub trait NativeTerrainStreamBackend<Mesh>"):render_api.find("pub trait NativeLodStreamBackend<Mesh>")]:
    blockers.append("Native terrain API must not require Send or move EGL state to workers")
for marker in (
    "fn supports_cutout_columns(&self) -> bool { true }",
    "self.upload_horizon_section(generation, [key.0, key.1, key.2], mesh, eye_in_section)",
    "expected_detail_revision: u64",
    "self.upload_lod_mesh(generation, expected_detail_revision, [key.0, key.1, key.2], mesh)",
    "pub(crate) fn detail_revision(&self) -> u64",
    "self.ensure_window_generation(generation)",
    "self.ensure_surface_attached()",
    "self.remove_column(generation, x, z)?",
    "self.remove_lod(generation, [key.0, key.1, key.2])",
    "self.clear_lods(generation)",
    "fn set_world_layout(",
    "sections > 1024",
    "fn set_detail_section(",
    "fn validate_detail_section_upload(",
    "self.validate_detail_section_upload(key)?",
    "let empty = {",
    "old_len.checked_add(1)",
    "old_len.checked_sub(1)",
    "fn complete_detail_columns(",
    "fn complete_detail_columns_for(",
    "self.detail_revision.checked_add(1)",
    "GLES2 LOD detail revision exhausted",
    "GLES2 detail section count overflow",
    "GLES2 detail section count underflow",
    "mod detail_coverage_tests",
    "only_columns_with_every_dimension_section_are_complete",
    "complete_column_order_is_deterministic",
    "detail_min_y: i32",
    "detail_sections: u32",
    "detail_columns: std::collections::HashMap<(i32, i32), std::collections::HashSet<i32>>",
    "detail_revision: u64",
    "sprite_layers: Vec<u16>",
    "fn active_animated_layers(&self) -> Vec<u32>",
    "section.sprite_layers.iter().map(|&layer| u32::from(layer))",
    "tile.sprite_layers.iter().map(|&layer| u32::from(layer))",
    "retiring_lods.values()",
    "fn section_recovery_size(\n    solid: usize, translucent: usize, ranges: usize, sprite_layers: usize, block_entities: usize,\n)",
    "fn lod_recovery_size(solid: usize, translucent: usize, sprite_layers: usize)",
    "mesh.sprite_layers.len()",
    "sprite_layers.try_reserve_exact(mesh.sprite_layers.len())",
    "fn window_generation(&self) -> WindowGeneration",
    "pub(crate) fn visible_block_entities(",
    "section.block_entities.iter()",
    "uploaded_at: std::time::Instant",
    "mesh.block_entities.len()",
    "block_entities.try_reserve_exact(mesh.block_entities.len())",
    "block_entities: Vec<([i32; 3], u32)>",
):
    if marker not in egl:
        blockers.append("Runtime native streaming adapter is missing " + marker)
if not any(marker in egl for marker in (
    "impl horizon_render_api::NativeTerrainStreamBackend<horizon_client::mesher::SectionMesh> for Runtime",
    "impl horizon_render_api::NativeTerrainStreamBackend<horizon_client::mesher::SectionMesh> for Runtime",
)):
    blockers.append("Runtime native terrain streaming adapter is missing its SectionMesh implementation")
if not any(marker in egl for marker in (
    "impl horizon_render_api::NativeLodStreamBackend<horizon_client::mesher::SectionMesh> for Runtime",
    "impl horizon_render_api::NativeLodStreamBackend<horizon_client::mesher::SectionMesh> for Runtime",
)):
    blockers.append("Runtime native LOD streaming adapter is missing its SectionMesh implementation")
for marker in (
    "pub trait NativeTerrainStreamBackend<Mesh>",
    "pub trait NativeLodStreamBackend<Mesh>",
    "expected_detail_revision: u64",
    "eye_in_section: [f32; 3]",
    "fn set_native_world_layout(",
    "fn native_lod_detail_revision(&self) -> u64",
    "fn native_lod_detail_columns(&self) -> Vec<(i32, i32)>",
):
    if marker not in native_stream_adapter:
        blockers.append("Native stream adapter patcher is missing " + marker)
if not any(marker in native_stream_adapter for marker in (
    "impl horizon_render_api::NativeTerrainStreamBackend<horizon_client::mesher::SectionMesh> for Runtime",
    "impl horizon_render_api::NativeTerrainStreamBackend<horizon_client::mesher::SectionMesh> for Runtime",
)):
    blockers.append("Native stream adapter patcher lacks its SectionMesh terrain impl")
if not any(marker in native_stream_adapter for marker in (
    "impl horizon_render_api::NativeLodStreamBackend<horizon_client::mesher::SectionMesh> for Runtime",
    "impl horizon_render_api::NativeLodStreamBackend<horizon_client::mesher::SectionMesh> for Runtime",
)):
    blockers.append("Native stream adapter patcher lacks its SectionMesh LOD impl")
# Runtime is intentionally event-thread-only: Backend's raw-pointer marker
# makes it !Send + !Sync, while the owner check rejects accidental calls from
# a different thread. Guard this before any future Game trait-object wiring.
for marker in (
    "use std::marker::PhantomData;",
    "use std::thread::{self, ThreadId};",
    "owner: ThreadId,",
    "_not_send_or_sync: PhantomData<*mut ()>,",
    "owner: thread::current().id(),",
    "fn check_owner(&self) -> Result<*mut c_void, String>",
    "GLES2 backend called outside its EGL owner thread",
):
    if marker not in native_build:
        blockers.append("GLES2 thread-affinity guarantee is missing " + marker)
runtime_start = native_build.find("pub(crate) struct Runtime {")
runtime_end = native_build.find("\nimpl Runtime {", runtime_start)
if runtime_start < 0 or runtime_end < 0:
    blockers.append("Cannot isolate the event-thread GLES2 Runtime owner")
else:
    runtime_decl = native_build[runtime_start:runtime_end]
    for marker in ("renderer: super::gles2_native::Backend", "egl: EglOwner", "window_generation: WindowGenerationClock"):
        if marker not in runtime_decl:
            blockers.append("GLES2 Runtime ownership is missing " + marker)
if "pub(crate) fn window_generation(&self) -> WindowGeneration" not in native_build:
    blockers.append("GLES2 Runtime does not expose its active window generation to a future adapter")
# Native streaming is deliberately a separate event-thread contract;
# do not force the !Send Runtime into the legacy WGPU convenience traits.
for marker in (
    "fn set_native_cutout_columns(",
    "fn queue_native_lod(",
    "Result<(), (RenderBackendError, Mesh)>",
    "fn queue_native_lod_removal(",
    "fn upload_queued_native_lods(",
):
    if marker not in native_lod_queue:
        blockers.append("Bounded GLES2 LOD queue patcher is missing " + marker)
native_lod_impl_start = native_lod_queue.find("native_lod_impl = r'''")
queue_upload_start = native_lod_queue.find("    fn queue_native_lod(", native_lod_impl_start)
queue_upload_end = native_lod_queue.find("    fn queue_native_lod_removal(", queue_upload_start)
queue_upload_impl = native_lod_queue[queue_upload_start:queue_upload_end]
if queue_upload_start < 0 or queue_upload_end < 0:
    blockers.append("Cannot isolate native queued LOD upload adapter")
else:
    for marker in (
        "expected_detail_revision: u64",
        "self.queue_lod_mesh(generation, expected_detail_revision, [key.0, key.1, key.2], mesh)",
    ):
        if marker not in queue_upload_impl:
            blockers.append("Native queued LOD adapter does not forward revision: " + marker)
queued_upload_start = native_lod_queue.find("    fn upload_queued_native_lods(", native_lod_impl_start)
queued_upload_end = native_lod_queue.find("    }", queued_upload_start)
queued_upload_impl = native_lod_queue[queued_upload_start:queued_upload_end]
if queued_upload_start < 0 or "self.upload_queued_lods(generation, budget)" not in queued_upload_impl:
    blockers.append("Native queued LOD adapter does not forward the frame upload budget")
for marker in (
    "self.queue_lod_mesh(generation, expected_detail_revision, [key.0, key.1, key.2], mesh)",
    "self.upload_queued_lods(generation, budget)",
):
    if marker not in lod_backend_checker:
        blockers.append("LOD backend checker does not guard adapter forwarding: " + marker)
for marker in (
    "python3 patches/horizon-078/gles2-native-stream-adapter.py",
    "python3 patches/horizon-078/gles2-native-lod-queue.py",
    "python3 patches/horizon-078/renderer-native-game-backend.py",
    "python3 tools/check_android5_lod_backend.py",
):
    if marker not in workflow:
        blockers.append("Android diagnostic workflow omits native adapter stage: " + marker)
for marker in (
    "const MAX_PENDING_LOD_OPERATIONS: usize = 24;",
    "const MAX_PENDING_LOD_BYTES: usize = 8 * 1024 * 1024;",
    "mesh.solid.capacity().checked_add(mesh.translucent.capacity())",
    "Queued operations belong to the previous window generation.",
    "std::mem::size_of::<horizon_client::mesher::TerrainVertex>()",
    "pub(crate) fn queue_lod_mesh(",
    "Result<(), (String, horizon_client::mesher::SectionMesh)>",
    "Err(error) => return Err((error, mesh)),",
    "Result<(), (horizon_render_api::RenderBackendError, horizon_client::mesher::SectionMesh)>",
    "pub(crate) fn queue_lod_removal(",
    "pub(crate) fn upload_queued_lods(",
    "self.pending_lods.push_front(operation);",
    "let next_count = self.pending_lods.len().checked_sub(replaced_count)",
    "Pending GLES2 LOD operation count overflow/underflow",
    "VecDeque::with_capacity(next_count)",
    "queued_bytes.checked_sub(replaced_bytes)",
    "self.pending_lod_bytes = 0;",
    "fn pending_lod_queue_accounting(&self) -> Result<usize, String>",
    "PendingLodOperation::Upload { mesh, bytes, .. }",
    "Self::pending_lod_mesh_bytes(mesh)?",
    "Pending GLES2 LOD mesh capacity changed while queued",
    "measured != self.pending_lod_bytes",
    "lod_queue_peak_with_largest_pending(measured, largest_pending, self.in_flight_lod_bytes)",
    "self.pending_lod_queue_accounting()?",
    "PendingLodOperation::Upload { mesh, bytes, .. }",
    "Self::pending_lod_mesh_bytes(mesh)?",
    "Pending GLES2 LOD mesh capacity changed while queued",
    "queued_bytes.checked_sub(replaced_bytes)",
    "self.pending_lod_bytes.checked_sub(operation_bytes)",
    "Pending GLES2 LOD queue byte accounting underflow before upload",
):
    if marker not in native_lod_queue:
        blockers.append("Bounded GLES2 LOD queue is missing " + marker)
for marker in (
    "enum PendingLodOperation",
    "pending_lods: std::collections::VecDeque<PendingLodOperation>",
    "pending_lod_bytes: usize",
    "pub(crate) fn queue_lod_mesh(",
    "pub(crate) fn queue_lod_removal(",
    "pub(crate) fn upload_queued_lods(",
    "fn pending_lod_queue_accounting(&self) -> Result<usize, String>",
    "measured != self.pending_lod_bytes",
    "self.pending_lod_queue_accounting()?",
):
    if marker not in egl:
        blockers.append("Generated GLES2 Runtime lacks bounded LOD queue state/operation " + marker)
native_stream_adapter = read_repo("patches/horizon-078/gles2-native-stream-adapter.py")
for marker in (
    "pub trait NativeTerrainStreamBackend<Mesh>",
    "generation: WindowGeneration",
    "eye_in_section: [f32; 3]",
    "Result<(), RenderBackendError>",
    "fn evict_native_columns(",
    "fn update_native_occlusion(",
    "fn set_native_world_layout(",
    "fn native_lod_detail_revision(&self) -> u64",
    "pub trait NativeLodStreamBackend<Mesh>",
    "expected_detail_revision: u64",
):
    if marker not in native_stream_adapter:
        blockers.append("Native GLES2 stream adapter contract is missing " + marker)
terrain_adapter = read_repo("tools/gles2-hud-prototype/app/src/main/cpp/horizon_terrain_adapter.cpp")
terrain_adapter_h = read_repo("tools/gles2-hud-prototype/app/src/main/cpp/horizon_terrain_adapter.h")
terrain_renderer_h = read_repo("tools/gles2-hud-prototype/app/src/main/cpp/gles2_terrain_renderer.h")
terrain_renderer_cpp = read_repo("tools/gles2-hud-prototype/app/src/main/cpp/gles2_terrain_renderer.cpp")
terrain_bridge_h = read_repo("tools/gles2-hud-prototype/app/src/main/cpp/horizon_gles2_bridge.h")
terrain_bridge_cpp = read_repo("tools/gles2-hud-prototype/app/src/main/cpp/horizon_gles2_bridge.cpp")
hud_renderer_h = read_repo("tools/gles2-hud-prototype/app/src/main/cpp/gles2_hud_renderer.h")
hud_renderer_cpp = read_repo("tools/gles2-hud-prototype/app/src/main/cpp/gles2_hud_renderer.cpp")
hud_adapter = read_repo("patches/horizon-078/gles2-hud-adapter.py")
entity_upload_start = terrain_renderer_cpp.find("bool Gles2TerrainRenderer::draw_entity_batch(")
entity_upload_end = terrain_renderer_cpp.find("void Gles2TerrainRenderer::draw(", entity_upload_start)
if entity_upload_start < 0 or entity_upload_end < 0:
    blockers.append("Cannot isolate reusable GLES2 entity VBO upload policy")
else:
    entity_upload = terrain_renderer_cpp[entity_upload_start:entity_upload_end]
    growth_error = entity_upload.find("if (upload_error != GL_NO_ERROR)")
    replacement_cleanup = entity_upload.find("glDeleteBuffers(1, &replacement_buffer);", growth_error)
    old_buffer_delete = entity_upload.find("if (entity_vbo_) glDeleteBuffers(1, &entity_vbo_);")
    new_buffer_commit = entity_upload.find("entity_vbo_ = replacement_buffer;")
    if min(growth_error, replacement_cleanup, old_buffer_delete, new_buffer_commit) < 0 or not (
        growth_error < replacement_cleanup < old_buffer_delete < new_buffer_commit
    ):
        blockers.append("Entity VBO growth must upload successfully before replacing/deleting the previous buffer")
    orphan = entity_upload.find("glBufferData(GL_ARRAY_BUFFER,\n                         static_cast<GLsizeiptr>(entity_vbo_capacity_bytes_),\n                         nullptr, GL_STREAM_DRAW)")
    sub_update = entity_upload.find("glBufferSubData(GL_ARRAY_BUFFER, 0, required_bytes, upload_vertices);")
    sub_update_error = entity_upload.find("GLES2 entity buffer sub-update failed: 0x%x")
    if orphan < 0 or sub_update < 0 or not orphan < sub_update or sub_update_error < sub_update:
        blockers.append("Reusable entity VBO must orphan in-flight storage before sub-update and propagate GL errors")
if "bool additive = false, bool see_through = false,\n                           bool polygon_offset = false, bool water_mask = false,\n                           bool entity_shadow = false, bool translucent_item = false,\n                           bool nether_lighting = false, bool celestial = false,\n                           bool crumbling = false, bool translucent_crumbling = false,\n                           const float crumbling_sprite_size[2] = nullptr,\n                           const float end_portal_sprites[8] = nullptr,\n                           float shader_game_time = 0.0f);" not in terrain_renderer_h:
    blockers.append("GLES2 renderer header does not expose the text and water-mask passes")
if "GLuint water_mask_program_ = 0;" not in terrain_renderer_h or "UniformLocations water_mask_uniforms_;" not in terrain_renderer_h:
    blockers.append("GLES2 renderer header does not own the dedicated water-mask program")
if "GLuint entity_shadow_program_ = 0;" not in terrain_renderer_h or "UniformLocations entity_shadow_uniforms_;" not in terrain_renderer_h:
    blockers.append("GLES2 renderer header does not own the dedicated entity-shadow program")
if "GLuint item_glint_texture, GLuint armor_glint_texture,\n                           float glint_alpha, float glint_ticks," not in terrain_renderer_h:
    blockers.append("GLES2 renderer API does not accept both shared HUD item- and armor-glint textures or their animation clock")
if "GLuint glint_texture() const { return glint_texture_; }" not in hud_renderer_h or "GLuint glint_armor_texture() const { return glint_armor_texture_; }" not in hud_renderer_h:
    blockers.append("HUD renderer does not expose its owned repeating item-glint texture")
if "const std::uint8_t* glint_armor_rgba, int glint_armor_width, int glint_armor_height" not in hud_renderer_h:
    blockers.append("HUD renderer initialization does not accept the separate armor-glint texture")
if "upload_texture(&glint_armor_texture_, glint_armor_rgba" not in hud_renderer_cpp or "if (glint_armor_texture_) glDeleteTextures(1, &glint_armor_texture_);" not in hud_renderer_cpp or "vertex_buffer_ = screen_vertex_buffer_ = atlas_texture_ = glint_texture_ = glint_armor_texture_ = program_ = crosshair_program_ = portal_program_ = screen_program_ = 0;" not in hud_renderer_cpp:
    blockers.append("HUD renderer does not own/release the armor-glint texture")
if "handle->hud_renderer.abandon_context();" not in terrain_bridge_cpp:
    blockers.append("EGL context-loss bridge does not invalidate HUD-owned item/armor glint texture names")
if "handle->hud_renderer.release();" not in terrain_bridge_cpp:
    blockers.append("Native bridge destruction does not release the HUD renderer's GL resources")
if "const float end_portal_sprites[8], float shader_game_time" not in terrain_bridge_h or "false, false, nullptr, end_portal_sprites, shader_game_time" not in terrain_bridge_cpp:
    blockers.append("Native entity bridge does not forward Frame v1 End portal atlas/time data into the renderer")
if "glint_armor_rgba: &'a [u8]" not in hud_adapter or "atlas.glint_armor.0" not in hud_adapter:
    blockers.append("Rust HUD adapter does not export the armor-glint atlas image")
for marker in (
    "uniform sampler2D u_glint_armor;",
    "uniform float u_glint_offset_u;",
        "uniform float u_glint_offset_v;",
    "overlay == 36.0",
    "u_glint_offset_u",
    "u_glint_offset_v",
    "float angle = 0.17453292;",
    "vec2 scaled = v_glint_uv * 0.16;",
    "texture2D(u_glint_armor, armor_uv)",
):
    if marker not in terrain_renderer_cpp:
        blockers.append("GLES2 entity shader is missing armor-glint transform marker: " + marker)
if "int see_through, int polygon_offset, int water_mask, int entity_shadow, int translucent_item, int nether_lighting," not in terrain_bridge_h:
    blockers.append("GLES2 C ABI header does not expose all entity pass flags")
if "float glint_alpha, float glint_ticks, int additive," not in terrain_bridge_h:
    blockers.append("GLES2 C ABI header does not carry frame glint alpha and armor animation clock")
for marker in (
    "GLuint entity_vbo_ = 0;",
    "std::size_t entity_vbo_capacity_bytes_ = 0;",
):
    if marker not in terrain_renderer_h:
        blockers.append("Reusable GLES2 entity VBO state is missing " + marker)
entity_abandon_start = terrain_renderer_cpp.find("void Gles2TerrainRenderer::abandon_context() noexcept")
entity_abandon_end = terrain_renderer_cpp.find("void Gles2TerrainRenderer::release()", entity_abandon_start)
entity_release_start = entity_abandon_end
entity_release_end = terrain_renderer_cpp.find("}  // namespace pavo", entity_release_start)
if entity_abandon_start < 0 or entity_abandon_end < 0 or entity_release_end < 0:
    blockers.append("Cannot isolate reusable GLES2 entity VBO context lifecycle")
else:
    abandon_code = terrain_renderer_cpp[entity_abandon_start:entity_abandon_end]
    release_code = terrain_renderer_cpp[entity_release_start:entity_release_end]
    for marker in ("entity_vbo_ = 0;", "entity_vbo_capacity_bytes_ = 0;"):
        if marker not in abandon_code:
            blockers.append("EGL context abandonment does not clear reusable entity VBO state: " + marker)
        if marker not in release_code:
            blockers.append("GLES2 renderer release does not clear reusable entity VBO state: " + marker)
    if "if (entity_vbo_) glDeleteBuffers(1, &entity_vbo_);" not in release_code:
        blockers.append("GLES2 renderer release does not delete the reusable entity VBO")
hud_renderer_cpp = read_repo("tools/gles2-hud-prototype/app/src/main/cpp/gles2_hud_renderer.cpp")
hud_draw_start = hud_renderer_cpp.find("bool Gles2HudRenderer::draw(")
hud_draw_end = hud_renderer_cpp.find("\nbool Gles2HudRenderer::draw_screen_quads(", hud_draw_start)
if hud_draw_start < 0 or hud_draw_end < 0:
    blockers.append("Cannot isolate native GLES2 HUD frame pass")
else:
    hud_draw = hud_renderer_cpp[hud_draw_start:hud_draw_end]
    for marker in (
        "glDisable(GL_SCISSOR_TEST)",
        "glDisable(GL_STENCIL_TEST)",
        "glDisable(GL_CULL_FACE)",
        "glDisable(GL_POLYGON_OFFSET_FILL)",
        "glColorMask(GL_TRUE, GL_TRUE, GL_TRUE, GL_TRUE)",
        "glDisable(GL_DEPTH_TEST)",
        "glDepthMask(GL_FALSE)",
        "glBlendEquation(GL_FUNC_ADD)",
        "glActiveTexture(GL_TEXTURE1)",
        "glBindTexture(GL_TEXTURE_2D, 0)",
        "glActiveTexture(GL_TEXTURE0)",
        "glUseProgram(0)",
        "glDisableVertexAttribArray",
    ):
        if marker not in hud_draw:
            blockers.append("GLES2 HUD pass does not establish/clean its GL state: " + marker)
    cleanup_order = (
        "glDisable(GL_SCISSOR_TEST)",
        "glDisable(GL_DEPTH_TEST)",
        "glDepthMask(GL_TRUE)",
        "glDisable(GL_BLEND)",
        "glActiveTexture(GL_TEXTURE1)",
        "glActiveTexture(GL_TEXTURE0)",
        "glUseProgram(0)",
    )
    cleanup_positions = [hud_draw.rfind(marker) for marker in cleanup_order]
    if any(position < 0 for position in cleanup_positions) or cleanup_positions != sorted(cleanup_positions):
        blockers.append("GLES2 HUD pass does not restore its texture/program/depth state in order")
terrain_renderer_cpp = read_repo("tools/gles2-hud-prototype/app/src/main/cpp/gles2_terrain_renderer.cpp")
terrain_adapter_bridge = read_repo("tools/gles2-hud-prototype/app/src/main/cpp/horizon_gles2_bridge.cpp")
terrain_draw_start = terrain_renderer_cpp.find("void Gles2TerrainRenderer::draw_sections(")
terrain_draw_end = terrain_renderer_cpp.find("bool Gles2TerrainRenderer::update_lightmap(", terrain_draw_start)
if terrain_draw_start < 0 or terrain_draw_end < 0:
    blockers.append("Cannot isolate native GLES2 terrain frame pass")
else:
    terrain_draw = terrain_renderer_cpp[terrain_draw_start:terrain_draw_end]
    for marker in (
        "glDisable(GL_SCISSOR_TEST)",
        "glDisable(GL_STENCIL_TEST)",
        "glEnable(GL_CULL_FACE)",
        "glCullFace(GL_BACK)",
        "glFrontFace(GL_CCW)",
        "glDisable(GL_POLYGON_OFFSET_FILL)",
        "glColorMask(GL_TRUE, GL_TRUE, GL_TRUE, GL_TRUE)",
        "glDepthRangef(0.0f, 1.0f)",
        "glEnable(GL_DEPTH_TEST)",
        "glDepthMask(GL_TRUE)",
        "glBlendEquation(GL_FUNC_ADD)",
    ):
        if marker not in terrain_draw:
            blockers.append("GLES2 terrain pass does not reset inherited GL state: " + marker)
mesher = read("crates/horizon-client-render/src/mesher.rs")
render_types = read("crates/horizon-render-types/src/lib.rs")

# Rust's 24-byte source ABI is intentionally not the 60-byte GLES2 entity vertex.
# The C++ adapter expands quads, remaps atlas layers, and decodes Horizon's
# packed color/material/light bits. Guard both sides of this boundary.
rust_vertex = native_build.find("pub(crate) struct HorizonTerrainVertex")
rust_vertex_end = native_build.find("/// Copy Horizon's native SectionMesh", rust_vertex)
if rust_vertex < 0 or rust_vertex_end < 0:
    blockers.append("Cannot isolate the Rust Horizon terrain vertex ABI")
else:
    rust_abi = native_build[rust_vertex:rust_vertex_end]
    for marker in (
        "size_of::<HorizonTerrainVertex>() == 24",
        "offset_of!(HorizonTerrainVertex, position) == 0",
        "offset_of!(HorizonTerrainVertex, uv) == 12",
        "offset_of!(HorizonTerrainVertex, layer) == 16",
        "offset_of!(HorizonTerrainVertex, light) == 18",
        "offset_of!(HorizonTerrainVertex, color) == 20",
    ):
        if marker not in rust_abi:
            blockers.append("Rust terrain vertex ABI is missing " + marker)
for marker in (
    "offsetof(HorizonTerrainVertex, position) == 0",
    "offsetof(HorizonTerrainVertex, uv) == 12",
    "offsetof(HorizonTerrainVertex, layer) == 16",
    "offsetof(HorizonTerrainVertex, light) == 18",
    "offsetof(HorizonTerrainVertex, color) == 20",
    "sizeof(HorizonTerrainVertex) == 24",
):
    if marker not in terrain_adapter_h:
        blockers.append("C++ Horizon terrain ABI is missing " + marker)
for marker in (
    "vertex.position",
    "input.uv[0]",
    "input.uv[1]",
    "input.layer & 0x7fffu",
    "input.layer & 0x8000u",
    "input.light",
    "input.color",
    "quad[0]", "quad[1]", "quad[2]", "quad[3]",
):
    if marker not in terrain_adapter:
        blockers.append("Horizon-to-GLES2 terrain conversion is missing " + marker)
if "(vertex_count % 4) != 0" not in terrain_adapter or "converted.push_back(quad[2])" not in terrain_adapter:
    blockers.append("GLES2 adapter no longer validates and expands Horizon quad meshes")
# Horizon packs section UVs at 1/32768 but far-tile UVs at 1/32
# block. Feeding both through the section divisor silently shrinks LOD
# textures by 1024x and makes the distant terrain look incorrectly sampled.
if "pub const TILED_UV_STEPS: f32 = 32.0;" not in mesher and "pub const TILED_UV_STEPS: f32 = 32.0;" not in render_types:
    blockers.append("Pinned Horizon tiled-terrain UV scale changed; review GLES2 LOD conversion")
lod_adapter_start = terrain_adapter.find("bool upload_horizon_lod(")
lod_adapter_end = terrain_adapter.find("bool upload_horizon_section_with_ranges(", lod_adapter_start)
if lod_adapter_start < 0 or lod_adapter_end < 0:
    blockers.append("Cannot isolate the GLES2 far-terrain UV conversion")
else:
    lod_adapter = terrain_adapter[lod_adapter_start:lod_adapter_end]
    if "HORIZON_TILED_UV_STEPS = 32.0f" not in lod_adapter:
        blockers.append("GLES2 LOD conversion does not use Horizon's 1/32-block UV scale")
    if lod_adapter.count("HORIZON_TILED_UV_STEPS") != 3:
        blockers.append("Both solid and translucent LOD vertices must use tiled UV scale")
    if "float uv_steps" in lod_adapter:
        blockers.append("GLES2 LOD adapter still accepts the section-only UV scale")
section_adapter_start = terrain_adapter.find("bool upload_horizon_section(")
section_adapter_end = terrain_adapter.find("bool upload_horizon_lod(", section_adapter_start)
if section_adapter_start < 0 or section_adapter_end < 0 or "atlas, uv_steps" not in terrain_adapter[section_adapter_start:section_adapter_end]:
    blockers.append("Near-section UV conversion no longer uses Horizon's 1/32768 scale")
if "handle->atlas, &handle->error);" not in terrain_adapter_bridge:
    blockers.append("Native bridge still passes the section UV scale into the LOD converter")
for marker in (
    "offsetof(Gles2TerrainVertex, position) == 0",
    "offsetof(Gles2TerrainVertex, uv) == 12",
    "offsetof(Gles2TerrainVertex, atlas_origin) == 20",
    "offsetof(Gles2TerrainVertex, atlas_scale) == 28",
    "offsetof(Gles2TerrainVertex, color) == 36",
    "offsetof(Gles2TerrainVertex, emission) == 40",
    "offsetof(Gles2TerrainVertex, material_flags) == 41",
    "offsetof(Gles2TerrainVertex, light) == 42",
    "offsetof(Gles2TerrainVertex, opaque_layer) == 44",
    "sizeof(Gles2TerrainVertex) == 60",
):
    if marker not in terrain_renderer_h:
        blockers.append("GL terrain vertex ABI is missing " + marker)

if "hud_ready: bool" not in native_build or "if !self.hud_ready" not in native_build:
    blockers.append("Native GLES2 runtime must require a successfully drawn HUD for every presentation")
present_start = native_build.find("    pub(crate) fn present(&mut self, generation: WindowGeneration) -> Result<(), String> {")
present_end = native_build.find("    fn prepare_end_sky(", present_start)
if present_start < 0 or present_end < 0:
    blockers.append("Cannot isolate native GLES2 presentation state machine")
else:
    present_code = native_build[present_start:present_end]
    ready_check = present_code.find("if !self.hud_ready")
    consume_ready = present_code.find("self.hud_ready = false;")
    egl_swap = present_code.find("self.egl.present()")
    if ready_check < 0 or consume_ready < ready_check or egl_swap < consume_ready:
        blockers.append("GLES2 present must consume the current frame-ready token before the fallible EGL swap")
begin_start = native_build.find("pub(crate) fn begin_frame(")
begin_end = native_build.find("pub(crate) fn upload_horizon_section(", begin_start)
if begin_start < 0 or begin_end < 0 or "self.hud_ready = false;" not in native_build[begin_start:begin_end]:
    blockers.append("Starting a new GLES2 world frame must invalidate the previous HUD-ready token")
if "self.hud_ready = true" not in native_build:
    blockers.append("Native GLES2 HUD submission does not unlock EGL presentation")
draw_hud_start = native_build.find("pub(crate) fn draw_hud(\n        &mut self,\n        generation")
draw_hud_end = native_build.find("/// Render one launcher's", draw_hud_start)
if draw_hud_start < 0 or draw_hud_end < 0:
    blockers.append("Cannot isolate GLES2 HUD draw readiness transaction")
else:
    draw_hud_code = native_build[draw_hud_start:draw_hud_end]
    invalidate = draw_hud_code.find("self.hud_ready = false;")
    restore = draw_hud_code.find("self.ensure_context_current()?;")
    native_draw = draw_hud_code.find("self.renderer.draw_hud(frame, framebuffer_size)?;")
    ready = draw_hud_code.find("self.hud_ready = true;")
    if min(invalidate, restore, native_draw, ready) < 0 or not invalidate < restore < native_draw < ready:
        blockers.append("GLES2 HUD draw must invalidate readiness before context restore/native draw and set it only after success")
if "self.hud_ready = false;\n        self.ensure_context_current()?;" not in native_build:
    blockers.append("HUD-only page draw must invalidate the previous frame before fallible context restoration")
if "self.egl.begin_frame([0.0, 0.0, 0.0, 1.0])" not in native_build:
    blockers.append("HUD-only EGL presentation does not clear undefined swapchain contents before drawing")
if "GLES2 context changed before presentation; redraw the complete frame on the restored context" not in native_build:
    blockers.append("HUD-only EGL presentation can swap a frame invalidated by context recovery")
if ("let frame_lightmap = horizon_client_render::gles2_lightmap::build(" not in native_build
        or "self.update_lightmap(generation, &frame_lightmap)?;" not in native_build):
    blockers.append("GLES2 runtime cannot derive its lightmap from decoded Frame v1 sky/light fields")
for marker in ("decode_frame_v1_f32x2(native_frame_fields.field(64)?, 64)", "frame_darkness[1]",
               "(gamma - frame_darkness[0]).max(0.0)", "frame_night_vision", "frame_block_flicker",
               "frame_boss_darken", "fullbright"):
    if marker not in native_build:
        blockers.append("Frame-driven GLES2 lightmap omits " + marker)
for marker in ("sky.sky_light_factor", "sky.sky_light_color", "sky.block_light_tint", "sky.ambient_light_color", "pixels.fill(255)"):
    if marker not in lightmap:
        blockers.append("GLES2 lightmap parity implementation is missing " + marker)
wgpu_lightmap_start = gfx.find("fn update_lightmap(")
wgpu_lightmap_end = gfx.find("fn animate(", wgpu_lightmap_start)
if wgpu_lightmap_start < 0 or wgpu_lightmap_end < 0:
    blockers.append("Cannot isolate the pinned WGPU lightmap reference implementation")
else:
    wgpu_lightmap = gfx[wgpu_lightmap_start:wgpu_lightmap_end]
    for marker in ("brightness(block_level)", "brightness(sky_level)", "sky.sky_light_factor", "sky.ambient_light_color", "sky.block_light_tint", "boss_darken", "inverted.powi(4)", "pixels[i + 3]"):
        if marker not in wgpu_lightmap:
            blockers.append("Pinned WGPU lightmap reference is missing " + marker)
    # Compare the GLES2 implementation with the pinned WGPU equations in
    # execution order. Presence-only checks miss regressions such as applying
    # darkness before the boss tint, swapping the lightmap axes, or omitting
    # the gamma interpolation while retaining all field names.
    gles2_steps = (
        "let block_brightness = brightness(block_level) * (1.4 + flicker);",
        "let sky_brightness = brightness(sky_level) * sky.sky_light_factor;",
        "sky.ambient_light_color[0].max(0.6 * night_vision)",
        "color[c] += sky.sky_light_color[c] * sky_brightness;",
        "let parabolic = (2.0 * block_level - 1.0).powi(2);",
        "let block_color = sky.block_light_tint[c]",
        "color[c] += block_color * block_brightness;",
        "let darkened = color[c] * [0.7, 0.6, 0.6][c];",
        "color[c] += (darkened - color[c]) * boss_darken;",
        "color[c] = (color[c] - darkness).clamp(0.0, 1.0);",
        "let max = color[0].max(color[1]).max(color[2]).max(1e-6);",
        "let scaled = 1.0 - inverted.powi(4);",
        "let factor = scaled / max;",
        "*channel += (not_gamma - *channel) * gamma;",
        "let i = (s * 16 + b) * 4;",
        "pixels[i + 3] = 255;",
    )
    offsets = [lightmap.find(step) for step in gles2_steps]
    if any(offset < 0 for offset in offsets):
        blockers.append("GLES2 lightmap no longer matches the pinned WGPU equation sequence")
    elif offsets != sorted(offsets):
        blockers.append("GLES2 lightmap applies the pinned WGPU equations in a different order")
    if "for s in 0..16" not in lightmap or "for b in 0..16" not in lightmap:
        blockers.append("GLES2 lightmap axes no longer match the WGPU (sky, block) pixel layout")
    if "if fullbright { pixels.fill(255); }" not in lightmap:
        blockers.append("GLES2 fullbright override no longer matches WGPU")
if "pub mod gles2_lightmap;" not in read("crates/horizon-client-render/src/lib.rs"):
    blockers.append("GLES2 lightmap module is not exposed by horizon-client-render")
if "fullbright_is_opaque_white" not in lightmap or "normal_lightmap_has_rgba_alpha" not in lightmap:
    blockers.append("GLES2 lightmap invariants have no regression tests")
game_struct_start = game.find("struct Game<'a> {")
game_struct_end = game.find("\n}\n", game_struct_start)
if game_struct_start < 0 or game_struct_end < 0:
    blockers.append("Cannot isolate Game's renderer ownership boundary")
else:
    game_struct = game[game_struct_start:game_struct_end]
    if "renderer: Option<Renderer>" not in game_struct:
        blockers.append("Game still needs a concrete WGPU owner until the remaining direct WGPU consumers are migrated or desktop-gated")
split_android = read("crates/horizon-client/src/game/split_android.rs")
split_hud = read("crates/horizon-client/src/game/split/hud.rs")
split_desktop = read("crates/horizon-client/src/game/split.rs")
if ('#[cfg(not(target_os = "android"))]\nmod split;' not in game or
        '#[cfg(target_os = "android")]\n#[path = "game/split_android.rs"]\nmod split;' not in game):
    blockers.append("Game must keep the WGPU split module on desktop and select the single-window adapter on Android")
if ("pub(super) struct Split<'a>" not in split_android or
        "pub(super) host: Game<'a>" not in split_android or
        "self.host.window_event(" not in split_android or
        "self.host.resumed(" not in split_android or
        "pub(super) use hud::Hud;" not in split_android):
    blockers.append("Android single-window Split adapter must preserve the shared HUD and delegate lifecycle/input events to Game")
if "#[cfg(not(target_os = \"android\"))]\nimpl<'a> Split<'a>" not in split_hud or "impl Game<'_>" not in split_hud:
    blockers.append("Split-only HUD controls must be desktop-only while Game's shared HUD drawing remains available on Android")
if "Compositor" not in split_desktop or "impl ApplicationHandler for Split" not in split_desktop:
    blockers.append("Desktop WGPU split compositor/event handler must remain intact")
if "trait GameRendererBackend:" not in game or "impl GameRendererBackend for Renderer" not in game:
    blockers.append("Game has no object-safe backend interface or WGPU fallback adapter")
game_backend_trait_start = game.find("trait GameRendererBackend:")
game_backend_trait_end = game.find("\n}\n", game_backend_trait_start)
game_backend_trait = game[game_backend_trait_start:game_backend_trait_end] if game_backend_trait_start >= 0 and game_backend_trait_end > game_backend_trait_start else ""
if "fn lod_distance_capped(&self, distance: u32) -> u32;" in game_backend_trait:
    blockers.append("GameRendererBackend must inherit LOD distance policy from RenderBackend instead of redeclaring it")
if "fn lod_distance_capped(&self, distance: u32) -> u32" not in render_api:
    blockers.append("Base RenderBackend contract is missing its LOD distance policy")
if "fn lod_distance_capped(&self, distance: u32)" in native_game_backend_source:
    blockers.append("Native GLES2 Game backend must inherit the base LOD policy rather than implement a duplicate subtrait method")
game_app_impl = game.find("impl ApplicationHandler for Game<'_>")
game_next_impl = game.find("\nstruct Loading {", game_app_impl + 1)
game_app_source = game[game_app_impl:game_next_impl] if game_app_impl >= 0 and game_next_impl > game_app_impl else ""
if game_app_source.count("self.renderer = Some(r);") != 1:
    blockers.append("Game must retain its single desktop WGPU renderer construction path")
if (game.count("game.renderer = renderer;") != 1
        or game.count("game.renderer = None;") != 1
        or '#[cfg(not(target_os = "android"))]\n            {\n                game.renderer = renderer;\n            }' not in game):
    blockers.append("Loading must install GLES2 only on Android and retain the optional WGPU Game renderer only on desktop")
if "renderer: Option<Renderer>" in launcher and "gles2: Option<super::gles2_egl::Runtime>" not in launcher:
    blockers.append("Launcher has no native GLES2 renderer alongside its WGPU fallback")
if "game::loading_renderer(" in launcher:
    if "if self.catalog.config.renderer == crate::catalog::RendererMode::OpenGl" not in launcher or "super::gles2_egl::Runtime::new(&window)" not in launcher:
        blockers.append("Launcher OpenGL selection does not initialize native EGL/GLES2")
if "renderer.resume(generation, window)" not in launcher or "renderer.suspend(generation)" not in launcher:
    blockers.append("Launcher does not preserve native EGL ownership across Android suspend/resume")
if "pub(crate) mod gles2_egl;" not in android_main:
    blockers.append("Android entry does not expose the native EGL runtime")
if "pub(crate) use horizon_client::mesher;" not in android_main:
    blockers.append("Android crate root does not expose Horizon mesher to the native GLES2 module")
if "pub(crate) struct Runtime" not in egl or "pub(crate) fn new(window: &Window)" not in egl:
    blockers.append("Native EGL Runtime is not available to the Android renderer owner")
# The low-memory TV cannot afford a second full copy of every streamed
# section merely to support EGL context recovery. Check the actual staging
# methods, not only the native upload ABI.
section_upload_start = egl.find("pub(crate) fn upload_horizon_section(")
section_upload_end = egl.find("pub(crate) fn upload_section(", section_upload_start)
if section_upload_start < 0 or section_upload_end < 0:
    blockers.append("Runtime cannot stage a native Horizon SectionMesh")
else:
    section_upload = egl[section_upload_start:section_upload_end]
    for marker in (
        "self.ensure_window_generation(generation)?",
        "self.ensure_surface_attached()?",
        "let range_capacity = (mesh.sides.quads() as usize).checked_mul(2)",
        "self.check_section_cache_budget(\n            key, mesh.solid.len(), mesh.translucent.len(), range_capacity,\n            mesh.sprite_layers.len(), mesh.block_entities.len(),\n        )?",
        "visible_solid_ranges(&mesh.sides, eye_in_section)?",
        "copy_section_vertices(&mesh.solid)?",
        "copy_section_vertices(&mesh.translucent)?",
        "self.upload_section(\n            generation, key, solid, translucent, ranges, sprite_layers, block_entities,\n            mesh.visibility,\n        )",
        "sprite_layers.try_reserve_exact(mesh.sprite_layers.len())",
        "mesh.block_entities.len()",
        "block_entities.try_reserve_exact(mesh.block_entities.len())",
        "mesh.block_entities.len()",
        "block_entities.try_reserve_exact(mesh.block_entities.len())",
    ):
        if marker not in section_upload:
            blockers.append("Horizon section staging is missing " + marker)
    preflight = section_upload.find("self.check_section_cache_budget(")
    range_build = section_upload.find("visible_solid_ranges(")
    first_copy = section_upload.find("copy_section_vertices(")
    if preflight < 0 or range_build < 0 or first_copy < 0 or not preflight < range_build < first_copy:
        blockers.append("Horizon section staging allocates duplicate vertices before checking the recovery-cache budget")
lod_upload_start = egl.find("pub(crate) fn upload_lod_mesh(")
lod_upload_end = egl.find("pub(crate) fn upload_lod(", lod_upload_start)
if lod_upload_start < 0 or lod_upload_end < 0:
    blockers.append("Runtime cannot stage a native Horizon far-terrain mesh")
else:
    lod_upload = egl[lod_upload_start:lod_upload_end]
    for marker in (
        "self.check_lod_cache_budget(key, mesh.solid.len(), mesh.translucent.len(), mesh.sprite_layers.len())?",
        "copy_section_vertices(&mesh.solid)?",
        "copy_section_vertices(&mesh.translucent)?",
        "self.upload_lod(generation, key, solid, translucent, sprite_layers)",
        "sprite_layers.try_reserve_exact(mesh.sprite_layers.len())",
    ):
        if marker not in lod_upload:
            blockers.append("Horizon LOD staging is missing " + marker)
    preflight = lod_upload.find("self.check_lod_cache_budget(")
    first_copy = lod_upload.find("copy_section_vertices(")
    if preflight < 0 or first_copy < 0 or preflight > first_copy:
        blockers.append("Horizon LOD staging allocates duplicate vertices before checking the recovery-cache budget")
cache_upload_start = egl.find("pub(crate) fn upload_section(", section_upload_end)
cache_upload_end = egl.find("pub(crate) fn upload_lod_mesh(", cache_upload_start)
if cache_upload_start < 0 or cache_upload_end < 0:
    blockers.append("Cannot isolate GLES2 section upload cache ownership")
else:
    cache_upload = egl[cache_upload_start:cache_upload_end]
    budget_steps = (
        "section_recovery_bytes(&replacement)",
        "self.recovery_cache_bytes.checked_sub(previous_bytes)",
        "used.checked_add(replacement_bytes)",
        "next_bytes > MAX_TERRAIN_RECOVERY_CACHE_BYTES",
        "self.renderer.upload_section(key, &replacement.solid, &replacement.translucent, &replacement.ranges)?;",
        "self.cached_sections.insert(key, replacement);",
        "self.recovery_cache_bytes = next_bytes;",
    )
    offsets = [cache_upload.find(step) for step in budget_steps]
    if any(offset < 0 for offset in offsets) or offsets != sorted(offsets):
        blockers.append("Section recovery-cache budget is missing, reordered, or committed before a successful GPU upload")
if "const MAX_TERRAIN_RECOVERY_CACHE_BYTES: usize = 32 * 1024 * 1024;" not in egl:
    blockers.append("GLES2 terrain recovery cache has no 32 MiB hard budget")
for marker in (
    "fn section_recovery_bytes(section: &CachedSection) -> Option<usize>",
    "section.solid.capacity()",
    "section.translucent.capacity()",
    "section.ranges.capacity()",
    "section.sprite_layers.capacity()",
        "section.block_entities.capacity()",
        "section.uploaded_at",
    "section.block_entities.capacity()",
    "section.uploaded_at",
    "fn lod_recovery_bytes(tile: &CachedLod) -> Option<usize>",
    "tile.solid.capacity()",
    "tile.translucent.capacity()",
    "tile.sprite_layers.capacity()",
    "fn section_budget_counts_reserved_capacity_not_only_length()",
    "fn lod_budget_counts_reserved_capacity_not_only_length()",
    "fn terrain_recovery_size_rejects_integer_overflow()",
    "fn check_section_cache_budget(",
    "fn check_lod_cache_budget(",
    "used.checked_add(replacement)",
    "next > MAX_TERRAIN_RECOVERY_CACHE_BYTES",
    "recovery_cache_bytes: usize",
    "let retained_section_bytes = self.cached_sections.values()",
    "let retained_lod_bytes = self.cached_lods.values()",
    "self.recovery_cache_bytes = retained_section_bytes;",
    "self.recovery_cache_bytes = retained_lod_bytes;",
    "let removed_bytes = retired.iter().try_fold(0usize",
    "let _remaining_after_retired = self.recovery_cache_bytes.checked_sub(removed_bytes)",
    "Horizon section recovery-cache accounting underflow",
    "let expired_bytes = self.retiring_lods.values()",
    "self.recovery_cache_bytes.checked_sub(expired_bytes)",
    "Horizon LOD recovery-cache accounting underflow",
):
    if marker not in egl:
        blockers.append("GLES2 recovery-cache accounting is missing " + marker)
cache_accounting_start = egl.find("pub(crate) fn clear_lods(&mut self, generation: WindowGeneration)")
cache_accounting_end = egl.find("pub(crate) fn draw_hud(", cache_accounting_start)
if cache_accounting_start < 0 or cache_accounting_end < 0:
    blockers.append("Cannot isolate GLES2 terrain recovery-cache eviction accounting")
else:
    cache_accounting = egl[cache_accounting_start:cache_accounting_end]
    if "saturating_sub" in cache_accounting or "unwrap_or(usize::MAX)" in cache_accounting:
        blockers.append("GLES2 recovery-cache eviction still masks accounting underflow or overflow")
    for marker in (
        "try_fold(0usize",
        "checked_add(section_recovery_bytes(section)",
        "checked_add(lod_recovery_bytes(tile)",
        "self.recovery_cache_bytes.checked_sub(removed_bytes)",
        "self.recovery_cache_bytes.checked_sub(expired_bytes)",
    ):
        if marker not in cache_accounting:
            blockers.append("GLES2 checked recovery-cache eviction is missing " + marker)

lod_budget_start = egl.find("pub(crate) fn upload_lod(", lod_upload_end)
lod_budget_end = egl.find("pub(crate) fn remove_lod(", lod_budget_start)
if lod_budget_start < 0 or lod_budget_end < 0:
    blockers.append("Cannot isolate GLES2 LOD recovery-cache budget")
else:
    lod_budget = egl[lod_budget_start:lod_budget_end]
    for marker in (
        "lod_recovery_bytes(&replacement)",
        "next_bytes > MAX_TERRAIN_RECOVERY_CACHE_BYTES",
        "self.renderer.upload_lod(key, &replacement.solid, &replacement.translucent)?;",
        "self.cached_lods.insert(key, replacement);",
        "self.recovery_cache_bytes = next_bytes;",
    ):
        if marker not in lod_budget:
            blockers.append("GLES2 LOD recovery-cache budget is missing " + marker)
for marker in (
    "for (key, section) in &self.cached_sections",
    "for (key, tile) in &self.cached_lods",
    "for (key, (tile, _)) in &self.retiring_lods",
):
    if marker not in egl:
        blockers.append("EGL context recovery omits cached terrain state: " + marker)
remove_column_start = egl.find("pub(crate) fn remove_column(")
remove_column_end = egl.find("pub(crate) fn clear_sections(", remove_column_start)
if remove_column_start < 0 or remove_column_end < 0:
    blockers.append("Cannot isolate GLES2 streamed-column removal")
else:
    remove_column = egl[remove_column_start:remove_column_end]
    for marker in (
        "let retain_for_cutout = self.lod_cutout.contains(&(x, z));",
        "self.lod_retiring_sections.extend(keys);",
        "let fade_for_lod = !retain_for_cutout",
        "self.fading_sections.insert(key, now);",
        "let removed_bytes = keys.iter().try_fold(0usize",
        "self.renderer.remove_column(x, z)?;",
        "for key in keys { self.cached_sections.remove(&key); }",
    ):
        if marker not in remove_column:
            blockers.append("GLES2 column eviction does not preserve cutout/fade ownership: " + marker)
game_owner = re.search(r"(?ms)(^struct Game<'a> \{\n)(.*?)(^\})", game)
if not game_owner:
    blockers.append("Cannot isolate the Game renderer owner")
else:
    owner_fields = game_owner.group(2)
    if "renderer: Option<Renderer>," not in owner_fields:
        blockers.append("Game must preserve its concrete WGPU sidecar for desktop-only renderer services")
    if "native_backend: Option<Box<dyn GameRendererBackend>>," not in owner_fields:
        blockers.append("Game must own a separate event-thread native backend alongside its desktop WGPU sidecar")
    if "fn game_backend(&self) -> Option<&dyn GameRendererBackend>" not in game or "fn game_backend_mut(&mut self) -> Option<&mut (dyn GameRendererBackend + 'static)>" not in game:
        blockers.append("Game dual-owner accessors are missing for active native/WGPU dispatch")
if ('#[cfg(not(target_os = "android"))]\n    fn new_renderer(&self, window: Arc<Window>) -> Result<Renderer> {' not in game
        or '#[cfg(not(target_os = "android"))]\n    fn renderer_for(' not in game
        or "Android Game cannot construct a WGPU renderer" not in game
        or "Android Game resumed without the native GLES2 backend transferred by Loading" not in game):
    blockers.append("Game's concrete WGPU renderer construction must remain desktop-only; Android must fail closed without Loading's native backend handoff")
if ("game.renderer = renderer;" not in game or "game.renderer = None;" not in game
        or '#[cfg(not(target_os = "android"))]\n            {\n                game.renderer = renderer;\n            }' not in game):
    blockers.append("The desktop WGPU Game renderer handoff or Android renderer-free handoff is missing")
if ("game.native_backend = Some(Box::new(Gles2GameBackend::new(runtime, window.clone())))" in game
        and "game.renderer = None;" not in game):
    blockers.append("Android Game must not inherit a WGPU renderer alongside its native GLES2 backend")
if "render_terrain_and_hud(" in game:
    blockers.append("Game must not substitute the partial GLES2 terrain/HUD transaction for the complete Horizon Frame graph")
# A bare substring also matches comments and method definitions. Require
# member-call syntax so a declaration or TODO cannot satisfy the live-path gate.
game_code = re.sub(r"/\*.*?\*/|//[^\n]*", "", game, flags=re.S)
launcher_code = re.sub(r"/\*.*?\*/|//[^\n]*", "", launcher, flags=re.S)
launcher_pages_code = re.sub(r"/\*.*?\*/|//[^\n]*", "", launcher_pages, flags=re.S)
if not (
    re.search(r"\.\s*upload_section\s*\(", game_code)
    or re.search(r"\bGameRendererBackend::upload_section\s*\(\s*renderer\s*,", game_code)
):
    blockers.append("No Game call site submits streamed terrain through the generation-safe backend")
if not re.search(r"\.\s*render_game_frame\s*\(", game_code):
    blockers.append("No Game call site submits the live frame and HUD through GameRendererBackend")
if "horizon_render_api::NativeGameRenderBackend<" not in game or "NativeTerrainStreamBackend::upload_native_section(" not in native_game_backend_source or "NativeLodStreamBackend::upload_queued_native_lods(" not in native_game_backend_source or "fn window_generation(&self) -> horizon_render_api::WindowGeneration" not in native_game_backend_source or "fn render_game_frame(" not in game:
    blockers.append("GameRendererBackend does not forward live world streaming through native generation-aware traits")
if "NativeTerrainStreamBackend::upload_native_section(" not in read_repo("patches/horizon-078/renderer-loading-gles2.py") or "NativeLodStreamBackend::queue_native_lod(" not in read_repo("patches/horizon-078/renderer-loading-gles2.py"):
    blockers.append("GameRendererBackend defaults still call WGPU-only convenience stream traits")
if "fn visible_block_entities(" not in read_repo("patches/horizon-078/renderer-game-object.py") or "Renderer::visible_block_entities(self, fade_seconds)" not in read_repo("patches/horizon-078/renderer-game-object.py"):
    blockers.append("WGPU GameRendererBackend adapter does not expose the object-safe block-entity iterator")
dispatch_source = read_repo("patches/horizon-078/renderer-game-dispatch.py")
if dispatch_source.count("GameRendererBackend::screen_size(renderer)") < 2 or "game_normal_new" not in dispatch_source or "loading_new" not in dispatch_source:
    blockers.append("Game/Loading frame dispatch must pass physical framebuffer size rather than the view origin")
if not re.search(r"\.\s*draw_pages\s*\(", launcher_pages_code):
    blockers.append("Launcher page builder does not submit HUD through the selected backend")
if "r.present(generation)" not in launcher_pages_code:
    blockers.append("Launcher GLES2 HUD submission does not present the EGL frame")
if "fn launcher_framebuffer_size(&self) -> [u32; 2]" not in launcher_pages_code:
    blockers.append("Launcher touch and activation paths lack backend-neutral framebuffer dimensions")
if "let (Some(r), Some(gui)) = (&self.renderer, &self.gui)" in launcher_pages_code:
    blockers.append("Launcher activation still requires a WGPU renderer and blocks GLES2 input")
if "let [rw, rh] = self.launcher_framebuffer_size();" not in launcher_pages_code or "let [width, height] = self.launcher_framebuffer_size();" not in launcher_pages_code:
    blockers.append("Launcher touch editor or activation still reads WGPU-only framebuffer dimensions")
required_passes = ("sky", "fog", "entities", "weather", "dynamic_lights", "clouds", "lightning", "hand", "outline", "post_effects", "hud", "water", "portal", "pack")
missing = [name for name in required_passes if name not in frame]
if missing:
    blockers.append("Pinned Frame contract lacks expected pass inputs: " + ", ".join(missing))
# The currently implemented GLES2 transaction is intentionally only a terrain/entity/HUD
# subset. Every Frame input whose pass is absent must be rejected before the
# framebuffer is cleared; otherwise a future caller could accidentally present
# a plausible-looking but incomplete world and call it a playable frame.
partial_start = native_build.find("pub(crate) fn render_terrain_and_hud(")
partial_end = native_build.find("pub(crate) fn update_lightmap(", partial_start)
if partial_start < 0 or partial_end < 0:
    blockers.append("Cannot isolate the partial GLES2 frame transaction")
else:
    partial_frame = native_build[partial_start:partial_end]
    if "inline_profiles" in partial_frame or "HUD inline player-profile resolution" in partial_frame:
        blockers.append("GLES2 must consume Game-resolved inline profile geometry instead of rejecting CPU-only profile metadata")
    rejected_frame_inputs = (
        "let unsupported = if frame.title",
        "else if frame.end_sky_sprite.is_some() && !frame.end_sky",
        "else if frame.end_sky && frame.end_sky_sprite.is_none() && !frame.celestial.is_empty()",
        "else if entity_passes_unsupported(frame.entity_spans.len(), frame.shadow_only.len())",
        "frame.entities.iter().any(|vertex|",
        "frame.glowing.len() > super::gles2_native::MAX_GLOWING_OUTLINE_VERTICES",
        "!super::gles2_native::entity_quad_metadata_is_valid(frame.glowing)",
        "decode_frame_v1_entity_outline_vertices_into(",
        "native_frame_fields.field(40)?, &mut self.glowing_scratch",
        "self.renderer.prepare_entity_outline(&self.glowing_scratch, drawable_size, &native_mvp)?;",
        "self.renderer.draw_entity_outline(&native_mvp)?;",
        "!super::gles2_native::hand_layers_supported(frame.hand)",
        "!frame.screen.is_empty() || !frame.post_effects.effects.is_empty()",
        "frame.water_plane.is_some()",
        "let mut frame_colored_lights = [[[0.0f32; 4]; 2]; horizon_client_render::dynamic_light::MAX];",
        "decode_frame_v1_colored_lights_into(",
        "native_frame_fields.field(45)?, &mut frame_colored_lights",
        "self.renderer.set_colored_lights(&frame_colored_lights[..frame_colored_light_count])?;",
        "let mut frame_emissive_layers = [[0u32; 4]; horizon_client_render::gles2_frame_v1::MAX_EMISSIVE_LAYERS];",
        "decode_frame_v1_emissive_layers_into(",
        "native_frame_fields.field(46)?, &mut frame_emissive_layers",
        "self.renderer.set_emissive_layers(&frame_emissive_layers[..frame_emissive_layer_count])?;",
        "let frame_border = super::gles2_native::decode_frame_v1_border(native_frame_fields.field(58)?)?;",
        "self.renderer.prepare_border(&border.vertices, border.rebuilt)?;",
        "self.renderer.draw_border(",
        "if let Some(pass) = unsupported",
        "return Err(format!(\"GLES2 partial frame cannot render {pass} yet\"))",
    )
    missing_rejections = [marker for marker in rejected_frame_inputs if marker not in partial_frame]
    if missing_rejections:
        blockers.append("Partial GLES2 frame no longer rejects unsupported Frame inputs: " + ", ".join(missing_rejections))
    lightning_consumers = (
        "native_frame_fields.field(48)?, 48",
        "build_lightning_triangles(",
        "if !self.lightning_scratch.is_empty()",
        "self.renderer.draw_entity_batch(\n                &self.lightning_scratch",
    )
    missing_lightning = [marker for marker in lightning_consumers if marker not in partial_frame]
    if missing_lightning:
        blockers.append("Frame v1 lightning field 48 is not connected to the bounded GLES2 additive pass: " + ", ".join(missing_lightning))
    lightning_draw = partial_frame.find("if !self.lightning_scratch.is_empty()")
    energy_swirl_draw = partial_frame.find("NativeFrameEntityPassV1::EnergySwirl", lightning_draw)
    ordinary_additive = partial_frame.find("NativeFrameEntityPassV1::Additive", energy_swirl_draw)
    lightning_outline = partial_frame.find("if !frame_outline_after_terrain && !outline_primary.is_empty()")
    lightning_translucent = partial_frame.find("chunk_fade_ms, false, true)?", ordinary_additive)
    if (
        min(lightning_draw, energy_swirl_draw, ordinary_additive, lightning_outline, lightning_translucent) < 0
        or not lightning_draw < energy_swirl_draw < ordinary_additive < lightning_outline < lightning_translucent
    ):
        blockers.append("GLES2 lightning, EnergySwirlLayer and ordinary additive geometry must retain vanilla order before outline/translucent terrain")
    weather_decode = (
        "native_frame_fields.field(42)?",
        "native_frame_fields.field(43)?",
        "decode_frame_v1_weather_vertices_into(",
        "self.renderer.prepare_weather(&self.weather_scratch)?",
        "self.renderer.draw_weather(&native_mvp, &native_fog_color, &native_fog_range)?;",
    )
    missing_weather = [marker for marker in weather_decode if marker not in partial_frame]
    if missing_weather:
        blockers.append("Frame v1 rain/snow is not consumed through Runtime prepare/draw: " + ", ".join(missing_weather))

    # Frame v1 fields 29–34 are now consumed by a dedicated GLES2 triangle
    # renderer. Keep this gate tied to the generated Runtime, Rust decoders,
    # C ABI bridge, native source set and exact vanilla pass ordering.
    line_cpp = read("crates/horizon-android/gles2-native/gles2-line-renderer.cpp")
    line_header = read("crates/horizon-android/gles2-native/gles2-line-renderer.h")
    line_bridge = read("crates/horizon-android/gles2-native/horizon_gles2_bridge.cpp")
    line_bridge_header = read("crates/horizon-android/gles2-native/horizon_gles2_bridge.h")
    line_native_rs = read("crates/horizon-android/gles2_native.rs")
    line_weather_header = read("crates/horizon-android/gles2-native/gles2_weather_renderer.h")
    weather_native_markers = (
        "pub(crate) struct Gles2WeatherVertex {",
        "pub light_color: [f32; 4],",
        "std::mem::size_of::<Gles2WeatherVertex>() == 56",
        "std::mem::offset_of!(Gles2WeatherVertex, light_color) == 40",
        "fn weather_vertex_light_color(",
        "dynamic_light::level_at(position, dynamic_lights)",
        "lightmap: &[u8; 16 * 16 * 4]",
        "light_color: weather_vertex_light_color(position, sky_light, block_light, dynamic_lights, lightmap)?",
    )
    missing_weather_native = [marker for marker in weather_native_markers if marker not in line_native_rs]
    if missing_weather_native or "Frame v1 dynamic block lights are active" in line_native_rs:
        blockers.append("Rust GLES2 weather ABI/lightmap bridge is incomplete: " + ", ".join(missing_weather_native))
    weather_cpp_markers = (
        "struct Gles2WeatherVertex", "float light_color[4];",
        "offsetof(Gles2WeatherVertex, light_color) == 40",
        "sizeof(Gles2WeatherVertex) == 56",
    )
    missing_weather_cpp = [marker for marker in weather_cpp_markers if marker not in line_weather_header]
    if missing_weather_cpp:
        blockers.append("C++ GLES2 weather vertex ABI is incomplete: " + ", ".join(missing_weather_cpp))
    line_build_rs = read("crates/horizon-android/build.rs")
    line_frame_schema = json.loads(read_repo("patches/horizon-078/android5-frame-v1-wire-schema.json"))
    line_abi_header = read_repo("tools/gles2-hud-prototype/app/src/main/cpp/horizon_gles2_frame_v1.h")
    line_patcher = read_repo("patches/horizon-078/gles2-native-build.py")
    line_runtime_fields = (
        "decode_frame_v1_f64x6_records(native_frame_fields.field(29)?, 29)",
        "decode_frame_v1_bool32(native_frame_fields.field(30)?, 30)",
        "decode_frame_v1_bool32(native_frame_fields.field(31)?, 31)",
        "decode_frame_v1_line_records(native_frame_fields.field(32)?, 32)",
        "decode_frame_v1_line_records(native_frame_fields.field(33)?, 33)",
        "decode_frame_v1_line_records(native_frame_fields.field(34)?, 34)",
        "frame_outline.len().min(256)",
        "&frame_outline[..outline_edges], glam::DVec3::from_array(frame_camera),",
        "outline_width(drawable_size[0])",
        "self.renderer.ensure_lines_initialized(line_capacity)?",
    )
    missing_line_runtime = [marker for marker in line_runtime_fields if marker not in partial_frame]
    if missing_line_runtime:
        blockers.append("Frame v1 outline/debug Runtime consumer is disconnected: " + ", ".join(missing_line_runtime))
    for marker in (
        "decode_frame_v1_f64x6_records(",
        "decode_frame_v1_line_records(",
        "pavo_gles2_initialize_lines(",
        "pavo_gles2_reserve_lines(",
        "pavo_gles2_draw_lines(",
        "pub(crate) fn ensure_lines_initialized(",
        "pub(crate) fn draw_lines(",
    ):
        if marker not in line_native_rs:
            blockers.append("Rust Frame v1 outline/debug decoder or FFI is missing " + marker)
    for symbol in ("pavo_gles2_initialize_lines", "pavo_gles2_reserve_lines", "pavo_gles2_draw_lines"):
        if symbol not in line_bridge_header or f'extern "C" int {symbol}' not in line_bridge:
            blockers.append("Native GLES2 outline/debug C ABI is missing " + symbol)
    line_draw_order = (
        "self.draw_sections(generation, &native_mvp, &frame_camera, &native_fog_color, &native_fog_range, frame_section_distance, chunk_fade_ms, true, false)?;",
        "if !frame_outline_after_terrain && !outline_primary.is_empty()",
        "&frame_debug_lines, &native_mvp",
        "&frame_debug_lines_on_top, &native_mvp",
        "self.draw_sections(generation, &native_mvp, &frame_camera, &native_fog_color, &native_fog_range, frame_section_distance, chunk_fade_ms, false, true)?;",
        "NativeFrameEntityPassV1::TranslucentParticle",
        "if frame_outline_after_terrain && !outline_primary.is_empty()",
        "// Match LevelRenderer.executeSeeThrough",
        "&frame_debug_crosshair, &crosshair_mvp",
        "self.draw_hud(generation, &frame_hud, framebuffer_size)?;",
    )
    line_draw_positions = [runtime_frame.find(marker) for marker in line_draw_order]
    if any(position < 0 for position in line_draw_positions) or line_draw_positions != sorted(line_draw_positions):
        blockers.append("Frame v1 outline/debug draws must follow gfx.rs opaque/debug/translucent/deferred-outline/crosshair/HUD order")
    glowing_prepare = partial_frame.find("self.renderer.prepare_entity_outline(&self.glowing_scratch, drawable_size, &native_mvp)?;")
    glowing_clear = partial_frame.find("let framebuffer_size = self.begin_frame(generation, frame_clear)?;")
    hand_draw = partial_frame.find("NativeFrameEntityPassV1::Hand")
    glowing_draw = partial_frame.find("self.renderer.draw_entity_outline(&native_mvp)?;")
    crosshair_draw = partial_frame.find("&frame_debug_crosshair, &crosshair_mvp")
    if min(glowing_prepare, glowing_clear, hand_draw, glowing_draw, crosshair_draw) < 0 or not (
        glowing_prepare < glowing_clear < hand_draw < glowing_draw < crosshair_draw
    ):
        blockers.append("Frame v1 field 40 outline resources must be prepared before clear and composited after the hand but before the crosshair")

    outline_cpp = read("crates/horizon-android/gles2-native/gles2_entity_outline_renderer.cpp")
    outline_header = read("crates/horizon-android/gles2-native/gles2_entity_outline_renderer.h")
    outline_contract = read("crates/horizon-android/gles2-native/gles2_entity_outline_contract.h")
    outline_contract_test = read_repo("tools/gles2-hud-prototype/app/src/test/cpp/gles2_entity_outline_contract_test.cpp")
    outline_host_test = read_repo("tools/test_android5_entity_outline_contract.py")
    outline_runtime_markers = (
        "pub(crate) const MAX_GLOWING_OUTLINE_VERTICES: usize = 65_536;",
        "pub(crate) fn decode_frame_v1_entity_outline_vertices_into(",
        "native.color = color.to_le_bytes();",
        "pub(crate) fn prepare_entity_outline(",
        "pub(crate) fn draw_entity_outline(",
        "fn pavo_gles2_prepare_entity_outline(",
        "fn pavo_gles2_draw_entity_outline(",
    )
    missing_outline_runtime = [marker for marker in outline_runtime_markers if marker not in line_native_rs]
    if missing_outline_runtime:
        blockers.append("Frame v1 field 40 Rust decoder/FFI is incomplete: " + ", ".join(missing_outline_runtime))
    outline_egl_markers = (
        "frame.glowing.len() > super::gles2_native::MAX_GLOWING_OUTLINE_VERTICES",
        "!super::gles2_native::entity_quad_metadata_is_valid(frame.glowing)",
        "native_frame_fields.field(40)?, &mut self.glowing_scratch",
        "self.renderer.prepare_entity_outline(&self.glowing_scratch, drawable_size, &native_mvp)?;",
        "self.renderer.draw_entity_outline(&native_mvp)?;",
    )
    missing_outline_egl = [marker for marker in outline_egl_markers if marker not in egl]
    if missing_outline_egl:
        blockers.append("Frame v1 field 40 runtime consumption/preflight is incomplete: " + ", ".join(missing_outline_egl))
    for symbol in ("pavo_gles2_prepare_entity_outline", "pavo_gles2_draw_entity_outline"):
        if symbol not in line_bridge_header or f'extern "C" int {symbol}' not in line_bridge:
            blockers.append("Native GLES2 entity-outline C ABI is missing " + symbol)
    outline_bridge_lifecycle = (
        "pavo::Gles2EntityOutlineRenderer entity_outline_renderer;",
        "handle->entity_outline_renderer.initialize()",
        "handle->entity_outline_renderer.prepare(",
        "handle->entity_outline_renderer.draw(mvp)",
        "handle->entity_outline_renderer.release()",
        "handle->entity_outline_renderer.abandon_context()",
        "shared_entity_atlas_texture()",
        "shared_entity_atlas_width()",
        "shared_entity_atlas_height()",
        "const float* entity_mvp",
        "drawable_width, drawable_height, entity_mvp",
    )
    missing_outline_bridge = [marker for marker in outline_bridge_lifecycle if marker not in line_bridge]
    if missing_outline_bridge:
        blockers.append("Native GLES2 entity-outline bridge lifecycle is incomplete: " + ", ".join(missing_outline_bridge))
    outline_contract_markers = (
        "kEntityOutlineMaxVertices =",
        "kEntityOutlineMaxTargetPixels = 4ull * 1024ull * 1024ull",
        "gles2_entity_outline_vertices_valid",
        "gles2_entity_outline_size",
        "gles2_entity_outline_matrix_valid",
    )
    missing_outline_contract = [marker for marker in outline_contract_markers if marker not in outline_contract]
    if missing_outline_contract:
        blockers.append("GLES2 entity-outline CPU contract is incomplete: " + ", ".join(missing_outline_contract))
    rust_outline_limit = re.search(r"MAX_GLOWING_OUTLINE_VERTICES:\s*usize\s*=\s*([0-9_]+)", line_native_rs)
    cpp_outline_limit = re.search(r"kEntityOutlineMaxVertices\s*=\s*([0-9'_,]+)", outline_contract)
    if not rust_outline_limit or not cpp_outline_limit:
        blockers.append("Rust/C++ field-40 outline vertex limits are not both declared")
    else:
        rust_limit = int(rust_outline_limit.group(1).replace("_", ""))
        cpp_limit = int(re.sub(r"[^0-9]", "", cpp_outline_limit.group(1)))
        if rust_limit != cpp_limit:
            blockers.append(f"Rust/C++ field-40 outline vertex limits differ ({rust_limit} vs {cpp_limit})")
    outline_renderer_markers = (
        "bool Gles2EntityOutlineRenderer::initialize()",
        "bool Gles2EntityOutlineRenderer::prepare(",
        "gles2_entity_outline_matrix_valid(entity_mvp)",
        "bool Gles2EntityOutlineRenderer::draw(",
        "bool Gles2EntityOutlineRenderer::create_targets(",
        "glCheckFramebufferStatus(GL_FRAMEBUFFER)",
        "GL_FRAMEBUFFER_COMPLETE",
        "glDrawElements(GL_TRIANGLES",
        "glBlendFuncSeparate(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA, GL_ZERO, GL_ONE)",
        "void Gles2EntityOutlineRenderer::release()",
        "void Gles2EntityOutlineRenderer::abandon_context() noexcept",
    )
    missing_outline_renderer = [marker for marker in outline_renderer_markers if marker not in outline_cpp]
    if missing_outline_renderer:
        blockers.append("GLES2 entity-outline renderer is missing bounded GL pipeline/lifecycle behavior: " + ", ".join(missing_outline_renderer))
    if "Gles2EntityOutlineRenderer" not in outline_header or "gles2_entity_outline_vertices_valid" not in outline_contract_test:
        blockers.append("GLES2 entity-outline native type or host contract test is missing")
    if "--require-compiler" not in outline_host_test or "subprocess.run(command, check=True)" not in outline_host_test:
        blockers.append("GLES2 entity-outline host contract test does not compile and execute on CI")
    outline_build_markers = (
        '"gles2_entity_outline_contract.h"',
        '"gles2_entity_outline_renderer.h"',
        '"gles2_entity_outline_renderer.cpp"',
        '.file(native.join("gles2_entity_outline_renderer.cpp"))',
    )
    missing_outline_build = [marker for marker in outline_build_markers if marker not in line_build_rs]
    if missing_outline_build:
        blockers.append("Android native build.rs does not copy/compile the GLES2 entity-outline sources: " + ", ".join(missing_outline_build))
    hand_helpers = (
        "pub(crate) fn hand_layers_supported(",
        "matches!(layer & 0xffff, 0 | 1 | 7 | 8 | 16..=31 | 32 | 33 | 36)",
        "hand_materials_accept_vanilla_hurt_white_flash_and_glint_overlays",
        "pub(crate) fn celestial_layers_supported(",
        "celestial_materials_accept_only_sky_body_overlay_and_known_tiers",
        "&& vertex.light == 0",
        "pub(crate) fn end_sky_uv_supported(",
        "end_sky_atlas_uv_must_be_a_finite_normalized_rectangle",
        "pub(crate) fn crumbling_sprite_supported(",
        "pub(crate) fn crumbling_layers_supported(",
        "crumbling_converter_preserves_stage_light_origin_and_drops_block_light_semantics",
        "crumbling_metadata_rejects_mixed_stage_origins_and_non_vanilla_payloads",
        "let frame_crumbling_sprite = super::gles2_native::decode_frame_v1_atlas_rects::<4>(native_frame_fields.field(62)?, 62)?;",
        "let frame_crumbling_sprite_size = [frame_crumbling_sprite[2], frame_crumbling_sprite[3]];",
        "pavo_gles2_draw_crumbling_batch",
        "pavo_gles2_prepare_crumbling_atlas",
        "self.renderer.prepare_frame_crumbling_atlas_v1(&native_frame_fields)?;",
        "NativeFrameEntityPassV1::CrumblingOpaque",
        "NativeFrameEntityPassV1::CrumblingTranslucent",
        "counts: [usize; 6]",
    )
    missing_hand_helpers = [marker for marker in hand_helpers if marker not in native_build]
    if missing_hand_helpers:
        blockers.append("First-person hand material/capacity helpers are incomplete: " + ", ".join(missing_hand_helpers))
    hand_contract = (
        "!super::gles2_native::entity_quad_metadata_is_valid(frame.hand)",
        "!super::gles2_native::hand_layers_supported(frame.hand)",
        "!super::gles2_native::entity_quad_metadata_is_valid(frame.celestial)",
        "frame.end_sky && frame.end_sky_sprite.is_none() && !frame.celestial.is_empty()",
        "if !frame_underwater && !frame_sky_blocked\n            && native_frame_fields.field(52)?.element_count > 0",
        "!super::gles2_native::celestial_layers_supported(frame.celestial)",
        "native_frame_fields.field(54)?.element_count > 0",
        "native_frame_fields.field(52)?.element_count > 0",
        "let hand_mvp = (hand_projection * frame_bob * frame_view.view).to_cols_array();",
        "self.prepare_end_sky(uv)?;",
        "self.end_sky_cache = None;",
        "NativeFrameEntityPassV1::Celestial",
        "self.renderer.clear_depth_for_hand()?;",
        "NativeFrameEntityPassV1::Hand",
        "&hand_mvp, &relative_origin, &native_fog_color, &native_fog_range,",
    )
    missing_hand = [marker for marker in hand_contract if marker not in partial_frame]
    if missing_hand:
        blockers.append("First-person hand Frame v1 consumer is incomplete: " + ", ".join(missing_hand))
    if "!frame.screen.is_empty() || !frame.post_effects.effects.is_empty()" not in partial_frame:
        blockers.append("The base generated Runtime must fail closed until the field-56 pass patcher is applied")
    screen_patcher = read_repo("patches/horizon-078/gles2-screen-pass.py")
    for marker in (
        "frame_v1_field_bytes(field, 56, 200)",
        "decode_frame_v1_screen_quads(native_frame_fields.field(56)?)?;",
        "self.renderer.draw_screen_quads(&frame_screen_quads, framebuffer_size)?;",
        "frame.menu_blur.is_some_and(|radius| radius > 0.0)",
        "Some(\"post-processing or menu blur\")",
    ):
        if marker not in screen_patcher:
            blockers.append("Frame v1 field-56 screen pass patcher is incomplete: " + marker)
    for marker in (
        "decode_frame_v1_screen_quads(native_frame_fields.field(56)?)?;",
        "self.renderer.draw_screen_quads(&frame_screen_quads, framebuffer_size)?;",
        "frame.menu_blur.is_some_and(|radius| radius > 0.0)",
        "Some(\"post-processing or menu blur\")",
    ):
        if marker not in runtime_frame:
            blockers.append("Generated Game Runtime lacks the field-56 screen pass: " + marker)
    hand_order = (
        "// Match LevelRenderer.executeSeeThrough",
        "if native_frame_fields.field(54)?.element_count > 0",
        "self.renderer.clear_depth_for_hand()?;",
        "NativeFrameEntityPassV1::Hand",
        "self.renderer.draw_screen_quads(&frame_screen_quads, framebuffer_size)?;",
        "&frame_debug_crosshair, &crosshair_mvp",
    )
    hand_positions = [runtime_frame.find(marker) for marker in hand_order]
    if any(position < 0 for position in hand_positions) or hand_positions != sorted(hand_positions):
        blockers.append("First-person hand must draw after see-through text and before the crosshair")
    end_sky_prepare_at = runtime_frame.find("self.prepare_end_sky(uv)?")
    end_sky_clear_at = runtime_frame.find("self.begin_frame(generation, frame_clear)?")
    end_sky_draw_at = runtime_frame.find("self.draw_end_sky(uv, &native_mvp)?")
    end_flash_draw_at = runtime_frame.find("NativeFrameEntityPassV1::Celestial", end_sky_draw_at)
    end_sky_terrain_at = runtime_frame.find("self.draw_sections(generation, &native_mvp", end_flash_draw_at)
    if min(end_sky_prepare_at, end_sky_clear_at, end_sky_draw_at, end_flash_draw_at, end_sky_terrain_at) < 0 or not end_sky_prepare_at < end_sky_clear_at < end_sky_draw_at < end_flash_draw_at < end_sky_terrain_at:
        blockers.append("End sky cache must be prepared before clear, then End sky and native celestial pass must draw before terrain")
    if "self.renderer.draw_celestial_batch(vertices, mvp, &[0.0; 3], false)" not in native_build:
        blockers.append("End sky dome must use the exact celestial blend/depth pipeline, not the ordinary entity shader")
    hud_patch_upload_order = (
        "self.renderer.ensure_hud_initialized(&frame_hud)?;",
        "self.renderer.upload_hud_patches(&frame_hud)?;",
        "frame_hud.patches.clear();",
    )
    hud_patch_upload_positions = [hud_patcher.find(marker) for marker in hud_patch_upload_order]
    if any(position < 0 for position in hud_patch_upload_positions) or hud_patch_upload_positions != sorted(hud_patch_upload_positions):
        blockers.append("HUD Frame v1 patcher must upload patches before clearing the CPU patch list")
    crumbling_preclear_order = (
        "self.renderer.ensure_hud_initialized(&frame_hud)?;",
        "self.renderer.prepare_frame_crumbling_atlas_v1(&native_frame_fields)?;",
        "self.renderer.prepare_weather(&self.weather_scratch)?;",
        "let framebuffer_size = self.begin_frame(generation, frame_clear)?;",
    )
    crumbling_preclear_positions = [egl.find(marker) for marker in crumbling_preclear_order]
    if any(position < 0 for position in crumbling_preclear_positions) or crumbling_preclear_positions != sorted(crumbling_preclear_positions):
        blockers.append("Destroy-stage atlas copies must use the fully patched HUD atlas and finish before begin_frame clears")
    opaque_crumbling_order = (
        "NativeFrameEntityPassV1::TranslucentItem",
        "NativeFrameEntityPassV1::CrumblingOpaque",
        "NativeFrameEntityPassV1::Shadow",
        "NativeFrameEntityPassV1::WaterMask",
    )
    opaque_crumbling_positions = [runtime_frame.find(marker) for marker in opaque_crumbling_order]
    if any(position < 0 for position in opaque_crumbling_positions) or opaque_crumbling_positions != sorted(opaque_crumbling_positions):
        blockers.append("Opaque breaking cracks must draw after translucent items and before entity shadows/water mask")
    translucent_crumbling_order = (
        "self.draw_sections(generation, &native_mvp, &frame_camera, &native_fog_color, &native_fog_range, frame_section_distance, chunk_fade_ms, false, true)?;",
        "if frame_outline_after_terrain && !outline_primary.is_empty()",
        "NativeFrameEntityPassV1::CrumblingTranslucent",
        "if !self.weather_scratch.is_empty()",
    )
    translucent_crumbling_positions = [runtime_frame.find(marker) for marker in translucent_crumbling_order]
    if any(position < 0 for position in translucent_crumbling_positions) or translucent_crumbling_positions != sorted(translucent_crumbling_positions):
        blockers.append("Translucent breaking cracks must draw after translucent terrain/deferred outlines and before weather")
    hand_native = read("crates/horizon-android/gles2-native/gles2_terrain_renderer.cpp")
    hand_header = read("crates/horizon-android/gles2-native/gles2_terrain_renderer.h")
    hand_bridge = read("crates/horizon-android/gles2-native/horizon_gles2_bridge.cpp")
    hand_bridge_header = read("crates/horizon-android/gles2-native/horizon_gles2_bridge.h")
    hand_native_rs = read("crates/horizon-android/gles2_native.rs")
    for marker in (
        "bool Gles2TerrainRenderer::clear_depth_for_hand()",
        "glDisable(GL_SCISSOR_TEST)",
        "glDepthMask(GL_TRUE)",
        "glClearDepthf(0.0f)",
        "glClear(GL_DEPTH_BUFFER_BIT)",
        "glClearDepthf(previous_depth_clear)",
        "glDepthMask(previous_depth_mask)",
    ):
        if marker not in hand_native:
            blockers.append("GLES2 first-person depth clear is missing " + marker)
    for marker in (
        "bool clear_depth_for_hand();",
        "pavo_gles2_clear_depth_for_hand",
        "pub(crate) fn clear_depth_for_hand(",
    ):
        if marker not in hand_header + hand_bridge_header + hand_bridge + hand_native_rs:
            blockers.append("First-person depth-clear bridge is missing " + marker)
    line_cpp_normalized = " ".join(line_cpp.split())
    for marker in (
        "constexpr float corners[6] = {0.0f, 1.0f, 2.0f, 2.0f, 1.0f, 3.0f};",
        "glDrawArrays(GL_TRIANGLES",
        "glDepthFunc(GL_GEQUAL);",
        "glDepthMask(depth_write ? GL_TRUE : GL_FALSE);",
        "a_argb.bgra",
        "linear_fog(v_spherical",
        "staging_.reserve(line_count * 54u)",
    ):
        if marker not in line_cpp:
            blockers.append("GLES2 line renderer differs from the vanilla line/depth/fog contract: " + marker)
    if "glBlendFuncSeparate(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA, GL_ONE, GL_ONE_MINUS_SRC_ALPHA);" not in line_cpp_normalized:
        blockers.append("GLES2 line renderer must preserve WGPU alpha-over blend factors for color and alpha")
    if "GL_LINES" in line_cpp or "glLineWidth" in line_cpp or "glLineWidth" in line_header:
        blockers.append("GLES2 outline/debug renderer must use portable triangles, not GL_LINES/wide GL lines")
    for field_id in (32, 33, 34):
        spans = line_frame_schema.get("finite_validation", {}).get("fields", {}).get(str(field_id), {})
        expected_spans = [
            {"offset": 0, "width": 24, "kind": "f32"},
            {"offset": 28, "width": 4, "kind": "f32"},
        ]
        if spans.get("element_stride") != 32 or spans.get("spans") != expected_spans:
            blockers.append(f"Frame v1 field {field_id} finite validation must skip its packed ARGB word")
        if f"{{{field_id}u, 0u, 24u, 4u}}" not in line_abi_header or f"{{{field_id}u, 28u, 4u, 4u}}" not in line_abi_header:
            blockers.append(f"Native Frame v1 validator field {field_id} does not preserve the packed ARGB word")
    if '.file(native.join("gles2-line-renderer.cpp"))' not in line_build_rs:
        blockers.append("Android native build does not compile the GLES2 outline/debug renderer")
    if '"gles2-line-renderer.cpp"' not in line_patcher or '"gles2-line-renderer.h"' not in line_patcher:
        blockers.append("GLES2 native patcher does not copy and track the line renderer source")
    if "gles2-outline-debug-check.py" not in diagnostic_workflow or "test_gles2_outline_debug.py" not in diagnostic_workflow:
        blockers.append("Diagnostic workflow must run the outline/debug checker and regression test")
    fog_contract = (
        "let resolved_frame_fog = native_frame_fog(",
        "frame_underwater, frame_environment_fog, frame_water_fog",
        "let native_fog_range = resolved_frame_fog.range;",
        "let native_fog_color = resolved_frame_fog.color;",
        "&native_fog_color, &native_fog_range",
    )
    missing_fog = [marker for marker in fog_contract if marker not in partial_frame]
    if missing_fog:
        blockers.append("GLES2 terrain/entity path does not preserve Horizon dual fog: " + ", ".join(missing_fog))
    underwater_fog_contract = (
        "fn native_frame_fog(",
        "else if underwater",
        "[water_fog[0], water_fog[1], water_fog[2], 1.0]",
        "underwater_frames_use_water_fog_without_requiring_a_water_plane",
        "explicit_fog_data_takes_precedence_over_underwater_defaults",
        "dry_frames_use_environment_and_render_distance_fog",
    )
    missing_underwater_fog = [marker for marker in underwater_fog_contract if marker not in native_build]
    if missing_underwater_fog:
        blockers.append("GLES2 underwater fog path or its regression tests are incomplete: " + ", ".join(missing_underwater_fog))
    rejection_at = partial_frame.find("if let Some(pass) = unsupported")
    clear_at = partial_frame.find("self.begin_frame(generation, frame_clear)?")
    if rejection_at < 0 or clear_at < 0 or rejection_at > clear_at:
        blockers.append("Unsupported GLES2 frame inputs must fail before clearing or drawing the surface")

    # Daytime Overworld sky/sun/moon, vanilla night stars and the dark disc use ordered GLES2 passes.
    # Sky occlusion remains fail-closed until its exact vanilla depth/visibility behavior is ported.
    sky_cpp = read("crates/horizon-android/gles2-native/gles2-sky-background.cpp")
    sky_bridge = read("crates/horizon-android/gles2-native/horizon_gles2_bridge.cpp")
    sky_native_rs = read("crates/horizon-android/gles2_native.rs")
    build_rs = read("crates/horizon-android/build.rs")
    sky_patcher = read_repo("patches/horizon-078/gles2-sky-background.py")
    sky_runtime_contract = (
        "let frame_sky_blocked = super::gles2_native::decode_frame_v1_bool32(native_frame_fields.field(21)?, 21)?;",
        "let frame_skybox = super::gles2_native::decode_frame_v1_bool32(native_frame_fields.field(22)?, 22)?;",
        "let frame_underwater = super::gles2_native::decode_frame_v1_bool32(native_frame_fields.field(17)?, 17)?;",
        "let frame_dark_disc = super::gles2_native::decode_frame_v1_bool32(native_frame_fields.field(28)?, 28)?;",
        "frame_fog_data.map_or(frame_distance.min(512.0), |fog| fog.sky_end)",
        "frame_fog_data.map_or(2048.0, |fog| fog.cloud_end)",
        "let native_fog_color = resolved_frame_fog.color;",
        "let draw_vanilla_sky = frame_skybox && !frame_underwater && !frame_sky_blocked && !frame_end_sky;",
        "let draw_dark_disc = frame_dark_disc;",
        "let frame_clear = if frame_end_sky && !frame_underwater && !frame_sky_blocked",
        "if frame_end_sky && !frame_underwater && !frame_sky_blocked",
        "if !frame_underwater && !frame_sky_blocked\n            && native_frame_fields.field(52)?.element_count > 0",
        "self.renderer.ensure_sky_initialized()?",
        "self.renderer.draw_sky_background(",
    )
    missing_sky_runtime = [marker for marker in sky_runtime_contract if marker not in egl]
    if missing_sky_runtime:
        blockers.append("Vanilla GLES2 sky Frame/runtime integration is incomplete: " + ", ".join(missing_sky_runtime))
    nether_runtime_contract = (
        "let frame_nether_lighting = super::gles2_native::decode_frame_v1_bool32(native_frame_fields.field(38)?, 38)?;",
        "frame_nether_lighting, frame_underwater, frame_sky_blocked,",
        "frame_nether_lighting, &frame_end_portal_sprites, frame_shader_game_time,",
    )
    missing_nether_runtime = [marker for marker in nether_runtime_contract if marker not in egl]
    if missing_nether_runtime:
        blockers.append("Nether Frame v1 lighting/fog inputs are not connected to the GLES2 runtime: " + ", ".join(missing_nether_runtime))
    nether_adapter = read_repo("patches/horizon-078/game/gles2_game_runtime_adapter.rs")
    if "let fog = native_frame_fog(" not in nether_adapter or "fog.color" not in nether_adapter:
        blockers.append("Nether/no-skybox frames must clear to the resolved upstream fog colour")
    for label, marker in (
        ("sky_blocked field 21", "let frame_sky_blocked = super::gles2_native::decode_frame_v1_bool32(native_frame_fields.field(21)?, 21)?;"),
        ("skybox field 22", "let frame_skybox = super::gles2_native::decode_frame_v1_bool32(native_frame_fields.field(22)?, 22)?;"),
        ("underwater field 17", "let frame_underwater = super::gles2_native::decode_frame_v1_bool32(native_frame_fields.field(17)?, 17)?;"),
    ):
        count = egl.count(marker)
        if count != 1:
            blockers.append(f"GLES2 Runtime must decode {label} exactly once; found {count}")
    sky_init_at = egl.find("self.renderer.ensure_sky_initialized()?")
    sky_clear_at = egl.find("self.begin_frame(generation, frame_clear)?")
    sky_draw_at = egl.find("self.renderer.draw_sky_background(")
    sky_end_at = egl.find("self.draw_end_sky(", sky_draw_at + len("self.renderer.draw_sky_background("))
    sky_celestial_at = egl.find("NativeFrameEntityPassV1::Celestial", sky_end_at)
    sky_terrain_at = egl.find("self.draw_sections(generation, &native_mvp")
    if not (0 <= sky_init_at < sky_clear_at < sky_draw_at < sky_end_at < sky_celestial_at < sky_terrain_at):
        blockers.append("Sky background, End dome and celestial bodies must draw after clear and before opaque terrain")
    sky_cpp_contract = (
        "GL_FRAGMENT_PRECISION_HIGH",
        "GL_MAX_FRAGMENT_UNIFORM_VECTORS",
        "float sunrise_weight(vec3 d)",
        "u_sunrise_fan[",
        "u_sky_fog_end",
        "u_cloud_fog_end",
        "linear_fog(dist.y, u_sky_fog_end, u_cloud_fog_end)",
        "GL_DEPTH_WRITEMASK",
        "GL_COLOR_WRITEMASK",
        "glUniform1f(dark_disc_, dark_disc ? 1.0f : 0.0f)",
        "for (int i = 0; i < 16; ++i)",
    )
    missing_sky_cpp = [marker for marker in sky_cpp_contract if marker not in sky_cpp]
    if missing_sky_cpp:
        blockers.append("GLES2 sky shader/state contract is incomplete: " + ", ".join(missing_sky_cpp))
    if "pavo_gles2_draw_sky_background" not in sky_bridge or "draw_sky_background(" not in sky_native_rs:
        blockers.append("Vanilla sky C++ bridge/Rust FFI is not connected")
    if '.file(native.join("gles2-sky-background.cpp"))' not in build_rs:
        blockers.append("Android native build does not compile the GLES2 sky background source")
    if "cloud_fog_end = frame_fog_data.map_or(2048.0, |fog| fog.cloud_end)" not in sky_patcher:
        blockers.append("Sky patcher must transport the exact upstream cloud_end value, not reuse sky_end")
    if "gles2-sky-background.py" not in diagnostic_workflow or "gles2-sky-background-check.py" not in diagnostic_workflow or "test_gles2_sky_background.py" not in diagnostic_workflow:
        blockers.append("Diagnostic workflow must apply and validate the sky pass before the live-renderer gate")
    if "frame.dark_disc" not in native_build or "dark_disc_gate" not in sky_patcher or 'Some("the dark disc")' in egl:
        blockers.append("Frame dark-disc must be enabled only through the ordered sky patcher pass")
    if "native_frame_fields.field(52)?.element_count > 0" not in native_build or "NativeFrameEntityPassV1::Celestial" not in native_build:
        blockers.append("Frame v1 celestial field 52 must draw supported Overworld sun/moon and End flash geometry through the native pass")
    if "if frame_end_sky && !frame_underwater && !frame_sky_blocked" not in native_build:
        blockers.append("Sky-blocked frames must suppress the End sky dome")
    stars_patcher = read_repo("patches/horizon-078/gles2-stars.py")
    stars_cpp = read("crates/horizon-android/gles2-native/gles2-stars-renderer.cpp")
    stars_bridge = read("crates/horizon-android/gles2-native/horizon_gles2_bridge.cpp")
    stars_native_rs = read("crates/horizon-android/gles2_native.rs")
    stars_runtime_contract = (
        "decode_frame_v1_stars(native_frame_fields.field(53)?)?",
        "glam::Mat4::from_cols_array(&native_mvp) * glam::Mat4::from_cols_array(&rotation)",
        "let frame_sky_blocked = super::gles2_native::decode_frame_v1_bool32(native_frame_fields.field(21)?, 21)?;",
        "let frame_skybox = super::gles2_native::decode_frame_v1_bool32(native_frame_fields.field(22)?, 22)?;",
        "frame_stars.is_some() && frame_skybox && !frame_underwater && !frame_sky_blocked && !frame_end_sky",
        "self.renderer.prepare_stars(&self.star_vertices)?",
        "self.renderer.draw_stars(&matrix, brightness)?",
    )
    missing_stars_runtime = [marker for marker in stars_runtime_contract if marker not in egl]
    if missing_stars_runtime or "|| frame.stars.is_some()" in egl:
        blockers.append("Vanilla night stars are not fully wired through Frame v1: " + ", ".join(missing_stars_runtime or ["stars still rejected in Runtime preflight"]))
    stars_gate_start = egl.find("if frame_stars.is_some() && frame_skybox")
    stars_draw_end = egl.find("self.renderer.draw_stars(&matrix, brightness)?", stars_gate_start)
    if stars_gate_start < 0 or stars_draw_end < 0:
        blockers.append("Cannot isolate the decoded Frame v1 stars visibility gates")
    else:
        stars_visibility_code = egl[stars_gate_start:stars_draw_end + len("self.renderer.draw_stars(&matrix, brightness)?")]
        stale_stars_visibility = ("frame.skybox", "frame.underwater", "frame.sky_blocked", "frame.end_sky")
        reintroduced = [field for field in stale_stars_visibility if field in stars_visibility_code]
        if reintroduced:
            blockers.append("Night-stars post-bind visibility must use decoded Frame v1 locals, not " + ", ".join(reintroduced))
    stars_prepare_at = egl.find("self.renderer.prepare_stars(&self.star_vertices)?")
    stars_clear_at = egl.find("self.begin_frame(generation, frame_clear)?")
    stars_draw_at = egl.find("self.renderer.draw_stars(&matrix, brightness)?")
    stars_celestial_at = egl.find("NativeFrameEntityPassV1::Celestial", stars_clear_at + len("self.begin_frame(generation, frame_clear)?"))
    dark_disc_draw_at = egl.find("if draw_dark_disc {", stars_draw_at + len("self.renderer.draw_stars(&matrix, brightness)?"))
    stars_terrain_at = egl.find("self.draw_sections(generation, &native_mvp")
    if not (0 <= stars_prepare_at < stars_clear_at < stars_celestial_at < stars_draw_at < dark_disc_draw_at < stars_terrain_at):
        blockers.append("Night stars and dark disc must draw after celestial bodies in upstream order before opaque terrain")
    for marker in (
        "frame_v1_field_bytes(field, 53, 68)", "decode_frame_v1_stars",
        "decode_frame_v1_bool32(native_frame_fields.field(21)?, 21)",
        "decode_frame_v1_bool32(native_frame_fields.field(22)?, 22)",
        "frame_skybox && !frame_underwater && !frame_sky_blocked && !frame_end_sky",
        "gles2_star_triangles()", "self.renderer.draw_stars(&matrix, brightness)?",
    ):
        if marker not in stars_patcher:
            blockers.append("Night stars patcher is missing " + marker)
    for stale in ("frame.skybox", "frame.underwater", "frame.sky_blocked", "frame.end_sky"):
        if stale in stars_patcher:
            blockers.append("Night stars patcher must not reintroduce direct Frame visibility access " + stale)
    for marker in (
        "glDepthFunc(GL_ALWAYS)", "glDepthMask(GL_FALSE)",
        "glBlendFuncSeparate(GL_SRC_ALPHA, GL_ONE, GL_ONE, GL_ONE_MINUS_SRC_ALPHA)",
        "glDisable(GL_CULL_FACE)", "glDisable(GL_SCISSOR_TEST)", "glDisable(GL_STENCIL_TEST)",
        "glColorMask(GL_TRUE, GL_TRUE, GL_TRUE, GL_TRUE)", "GL_COLOR_WRITEMASK", "abandon_context()",
    ):
        if marker not in stars_cpp:
            blockers.append("Native night-stars renderer is missing " + marker)
    if "pavo_gles2_prepare_stars" not in stars_bridge or "pavo_gles2_draw_stars" not in stars_bridge:
        blockers.append("Native night-stars C++ bridge is incomplete")
    if "fn pavo_gles2_prepare_stars" not in stars_native_rs or "fn pavo_gles2_draw_stars" not in stars_native_rs:
        blockers.append("Native night-stars Rust FFI is incomplete")
    if '.file(native.join("gles2-stars-renderer.cpp"))' not in build_rs:
        blockers.append("Android native build does not compile the GLES2 night-stars renderer")
    if "gles2-stars.py" not in diagnostic_workflow or "gles2-stars-check.py" not in diagnostic_workflow or "test_gles2_stars.py" not in diagnostic_workflow:
        blockers.append("Diagnostic workflow must apply and validate the Frame v1 night-stars pass")
for marker in ("pub(crate) fn draw_sections(", "pub(crate) fn draw_hud(", "pub(crate) fn present("):
    if marker not in egl:
        blockers.append("Native GLES2 runtime is missing " + marker)
if "pub(crate) fn ensure_hud_initialized(" not in native_build:
    blockers.append("Native GLES2 backend generator is missing HUD atlas initialization")
if native_build.count('"gles2_glint_phase.h"') != 2:
    blockers.append("Android native build must copy and track the GLES2 glint phase header")

# Game is not the only owner in the loading-to-world transition. The
# Android Loading state still creates and draws a concrete wgpu renderer, then
# transfers it to Game::renderer in finish(). Keep this explicit boundary in
# the gate so adding a few GLES2 calls to Game cannot accidentally make the
# diagnostic build appear playable while Loading still owns the surface.
loading_start = game_code.find("struct Loading {")
loading_impl = game_code.find("impl Loading", loading_start)
if loading_start < 0 or loading_impl < 0:
    blockers.append("Cannot isolate Android Loading renderer ownership")
else:
    loading_decl = game_code[loading_start:loading_impl]
    if '#[cfg(target_os = "android")]\n    gles2: Option<super::gles2_egl::Runtime>' not in loading_decl:
        blockers.append("Android Loading has no Android-scoped native GLES2 runtime owner")
    # WGPU remains as a fallback for non-Android/non-OpenGL builds. The
    # Android OpenGL selection itself must exclusively construct EGL/GLES2.
    if "renderer: Option<Renderer>" not in loading_decl:
        blockers.append("Loading lost its non-GLES fallback renderer; review desktop startup")

loading_resume_start = game_code.find("fn resumed(&mut self, event_loop: &ActiveEventLoop)", loading_impl)
loading_resume_end = game_code.find("fn window_event(", loading_resume_start)
if loading_resume_start < 0 or loading_resume_end < 0:
    blockers.append("Cannot isolate Loading::resumed")
else:
    loading_resume = game_code[loading_resume_start:loading_resume_end]
    if '#[cfg(target_os = "android")]\n        let use_gles2 = !offscreen && matches!(' not in loading_resume or "super::gles2_egl::Runtime::new(&window)" not in loading_resume:
        blockers.append("Android OpenGL Loading does not create EGL/GLES2 on the event thread")
    early_guard = 'if self.renderer.is_some() || self.renderer_job.is_some() || self.renderer_job_gl'
    if early_guard not in loading_resume or loading_resume.find(early_guard) > loading_resume.find("if let Some(renderer) = &mut self.renderer"):
        blockers.append("Android Loading can still resume a WGPU owner or background renderer job")
    unsupported_guard = 'if !use_gles2 {\n            self.error = Some(std::io::Error::other('
    if unsupported_guard not in loading_resume or loading_resume.find(unsupported_guard) > loading_resume.find("if use_gles2"):
        blockers.append("Android offscreen/non-OpenGL Loading must fail closed before renderer creation")
    desktop_fallback = '#[cfg(not(target_os = "android"))]\n        if !use_gles2 {\n            match loading_renderer('
    if loading_resume.count(desktop_fallback) != 1:
        blockers.append("WGPU Loading fallback must be compiled only for desktop; Android must not retain a fallback callsite")
    else:
        without_desktop_fallback = loading_resume.replace(desktop_fallback, "", 1)
        if "        if !use_gles2 {\n            match loading_renderer(" in without_desktop_fallback:
            blockers.append("An unguarded WGPU Loading fallback remains in Android code")

loading_draw_start = game_code.find("fn draw(&mut self)", loading_impl)
loading_draw_end = game_code.find("fn finish(&mut self, loaded: Loaded)", loading_draw_start)
if loading_draw_start < 0 or loading_draw_end < 0:
    blockers.append("Cannot isolate Loading::draw")
else:
    loading_draw = game_code[loading_draw_start:loading_draw_end]
    loading_draws_pages = (
        "renderer.draw_pages(generation, &batch, atlas, size)" in loading_draw
        or "renderer.draw_pages_at(generation, &batch, atlas, size, animation_tick)" in loading_draw
        or ("renderer.draw_pages_at(" in loading_draw and "animation_tick, panorama_yaw, 10.0" in loading_draw)
    )
    if not loading_draws_pages or "renderer.present(generation)" not in loading_draw:
        blockers.append("Loading HUD does not draw and present through native GLES2")
    if "Horizon GLES2 loading HUD frame failed" not in loading_draw or "self.error = Some(Box::new(std::io::Error::other(" not in loading_draw:
        blockers.append("Loading GLES2 HUD failures are only logged instead of stopping startup")
    if '#[cfg(target_os = "android")]\n        if let Some(renderer) = &mut self.gles2' not in loading_draw:
        blockers.append("Loading GLES2 draw path is not isolated to Android builds")
    if "self.window.as_ref().map(|window|" not in loading_draw:
        blockers.append("Loading GLES2 path cannot obtain framebuffer size without WGPU")

if "renderer.resume(generation, window)" not in game_code or "renderer.suspend(generation)" not in game_code:
    blockers.append("Loading EGL surface is not detached and restored across Android lifecycle")
prepare_start = game_code.find("fn prepare_renderer(&mut self)")
prepare_end = game_code.find("fn resumed(", prepare_start)
if prepare_start < 0 or prepare_end < 0:
    blockers.append("Cannot isolate Loading::prepare_renderer")
else:
    prepare_code = game_code[prepare_start:prepare_end]
    loading_patcher = read_repo("patches/horizon-078/renderer-loading-gles2.py")
    if "if self.gles2.is_some() {" not in loading_patcher or "return Ok(())" not in loading_patcher or "Loading GLES2 prevents WGPU replacement preparation" not in loading_patcher:
        blockers.append("Loading::prepare_renderer patcher lacks the event-thread GLES2 ownership guard")
    guard_at = prepare_code.find("if self.gles2.is_some()")
    wgpu_create_at = prepare_code.find("Renderer::new_with_context(")
    if guard_at < 0 or (wgpu_create_at >= 0 and guard_at > wgpu_create_at):
        blockers.append("Loading::prepare_renderer can start WGPU replacement before checking GLES2 ownership")

finish_start = game_code.find("fn finish(&mut self, loaded: Loaded)")
finish_end = game_code.find("\nenum App {", finish_start)
if finish_start < 0 or finish_end < 0:
    blockers.append("Cannot isolate Loading::finish handoff")
else:
    finish_code = game_code[finish_start:finish_end]
    native_preflight = finish_code.find("Gles2GameBackend::initialize_runtime_world_assets(")
    consume_options = finish_code.find("self.options.take()")
    start_game_at = finish_code.find("start_game(")
    runtime_transfer = finish_code.find("self.gles2.take()")
    native_handoff = finish_code.find("game.native_backend = Some(Box::new(Gles2GameBackend::new(runtime, window.clone())))")
    desktop_handoff = finish_code.find("game.renderer = renderer;")
    if "Android GLES2 world startup is blocked" in finish_code or native_preflight < 0:
        blockers.append("Loading::finish has not preflighted and initialized the Loading-owned GLES2 Runtime")
    if consume_options < 0 or desktop_handoff < 0:
        blockers.append("Loading::finish must retain the desktop WGPU Game renderer handoff")
    if native_handoff < 0:
        blockers.append("Loading::finish must eventually transfer its existing GLES2 Runtime to Android Game")
    if native_preflight >= 0 and consume_options >= 0 and native_preflight > consume_options:
        blockers.append("Loading must initialize GLES2 world assets before consuming Loading state")
    if runtime_transfer < 0 or start_game_at < 0 or runtime_transfer < start_game_at:
        blockers.append("Loading must retain EGL Runtime ownership until start_game returns a Game")
    if native_handoff < 0 or (runtime_transfer >= 0 and native_handoff < runtime_transfer):
        blockers.append("Game must receive the unique event-thread GLES2 backend after Loading transfers Runtime ownership")
    if native_handoff >= 0 and "game.renderer = None;" not in finish_code:
        blockers.append("Android Game must not inherit a WGPU renderer alongside its native GLES2 backend")
    desktop_renderer = '#[cfg(not(target_os = "android"))]\n        let renderer = Some(build_wgpu_renderer!());'
    desktop_owner = '#[cfg(not(target_os = "android"))]\n            {\n                game.renderer = renderer;\n            }'
    desktop_finish_body = '#[cfg(not(target_os = "android"))]\n        {'
    if (desktop_finish_body in finish_code
            or desktop_renderer not in finish_code
            or desktop_owner not in finish_code):
        blockers.append("Loading must share the Game startup path across platforms and cfg-gate only the WGPU owner operations")

terrain_cpp = read_repo("tools/gles2-hud-prototype/app/src/main/cpp/gles2_terrain_renderer.cpp")
terrain_header = read_repo("tools/gles2-hud-prototype/app/src/main/cpp/gles2_terrain_renderer.h")
bridge_cpp = read_repo("tools/gles2-hud-prototype/app/src/main/cpp/horizon_gles2_bridge.cpp")
bridge_header = read_repo("tools/gles2-hud-prototype/app/src/main/cpp/horizon_gles2_bridge.h")
for marker, description in (
    ("uniform float u_section_visibility;", "section visibility shader uniform"),
    ("color.rgb = mix(u_fog_color.rgb, color.rgb, clamp(u_section_visibility, 0.0, 1.0));", "WGPU fog-colour chunk fade"),
    ("replacement.uploaded_at = existing != sections_.end()", "preserved section upload timestamp"),
    ("replacement.lod_shown_at = existing != sections_.end()", "preserved section LOD fade-in origin"),
    ("lods_.empty() ? uploaded_at", "new section upload timestamp only when no LOD is resident"),
    ("lods_.empty() ? Gles2LodFade::TimePoint{} : uploaded_at", "new section fade-in only over resident far terrain"),
    ("Gles2LodFade::fade_in(entry.second.lod_shown_at, 0u, lod_now)", "section fade-in code"),
    ("lod_now - entry.second.uploaded_at", "per-section fade elapsed time"),
    ("draw_section_range(program, uniforms, vbo", "solid/cutout section draw binding"),
    ("draw_section_range(translucent_program_", "translucent section visibility binding"),
):
    if marker not in terrain_cpp:
        blockers.append("GLES2 terrain renderer is missing " + description)
draw_batch_start = terrain_cpp.find("const auto draw_batch =")
draw_batch_end = terrain_cpp.find("};", draw_batch_start)
if draw_batch_start < 0 or draw_batch_end < 0 or "section.visibility" not in terrain_cpp[draw_batch_start:draw_batch_end]:
    blockers.append("GLES2 solid/cutout section batches do not bind per-section visibility")
if "std::uint64_t chunk_fade_ms" not in terrain_header or "std::uint64_t chunk_fade_ms" not in bridge_header or "std::uint64_t chunk_fade_ms" not in bridge_cpp:
    blockers.append("Chunk fade duration is not carried through the GLES2 terrain draw ABI")
if "let frame_chunk_fade = super::gles2_native::decode_frame_v1_f32(native_frame_fields.field(70)?, 70)?;" not in native_build or "let chunk_fade_ms = (f64::from(frame_chunk_fade) * 1000.0).floor().max(0.0) as u64;" not in native_build or "frame_section_distance, chunk_fade_ms, true, false" not in native_build or "frame_section_distance, chunk_fade_ms, false, true" not in native_build:
    blockers.append("Runtime does not pass the current Frame chunk-fade duration to both terrain passes")

clouds_api = read("crates/horizon-client-render/src/clouds.rs")
clouds_cpp = read("crates/horizon-android/gles2-native/gles2_weather_renderer.cpp")
clouds_cpp_header = read("crates/horizon-android/gles2-native/gles2_weather_renderer.h")
clouds_bridge = read("crates/horizon-android/gles2-native/horizon_gles2_bridge.cpp")
clouds_bridge_header = read("crates/horizon-android/gles2-native/horizon_gles2_bridge.h")
clouds_native_rs = read("crates/horizon-android/gles2_native.rs")
clouds_runtime = read("crates/horizon-client/src/android/gles2_egl.rs")
for marker, description in (
    ("pub struct Mesh {", "public upstream cloud mesh"),
    ("pub struct Uniform {", "public upstream cloud uniforms"),
    ("pub offset: [f32; 4]", "cloud camera offset"),
    ("pub colors: [[f32; 4]; 4]", "four cloud face colours"),
):
    if marker not in clouds_api:
        blockers.append("Native cloud adapter lacks " + description)
for marker, description in (
    ("bool Gles2CloudRenderer::prepare", "cloud VBO preparation"),
    ("bool Gles2CloudRenderer::draw", "cloud draw pass"),
    ("u_fog_end", "cloud fog fade"),
    ("GL_GEQUAL", "reversed-Z cloud depth test"),
    ("glFrontFace(static_cast<GLenum>(front_face_))", "cloud front-face state restoration"),
    ("count > kMaxNativeCloudVertices", "low-memory native cloud vertex count cap"),
    ("if (!cloud_buffer_bytes_within_budget(required, required_index_bytes))", "cloud byte-budget rejection before GL allocation"),
    ("kMaxNativeCloudQuadsPerDraw", "GLES2 16-bit cloud index batches"),
    ("indices_.resize(required_indices)", "bounded cloud index staging"),
    ("for (std::size_t first_quad = 0; first_quad < quad_count_; first_quad += kMaxNativeCloudQuadsPerDraw)", "cloud draws split into ushort-safe batches"),
    ("const std::uintptr_t vertex_offset = first_quad * 4u * sizeof(Gles2CloudVertex);", "cloud batch base-vertex offsets"),
    ("batch_quads * 6u), GL_UNSIGNED_SHORT", "cloud batch index count"),
):
    if marker not in clouds_cpp:
        blockers.append("GLES2 cloud renderer is missing " + description)
if "class Gles2CloudRenderer" not in clouds_cpp_header:
    blockers.append("GLES2 cloud renderer is missing its public C++ class declaration")
for marker in (
    "kMaxNativeCloudCells = 30'000u",
    "kMaxNativeCloudVertices = kMaxNativeCloudCells * 6u * 4u + 54u * 4u",
    "kMaxNativeCloudBufferBytes = 12u * 1024u * 1024u",
    "kMaxNativeCloudQuadsPerDraw = 16'384u",
    "cloud_buffer_bytes_within_budget",
    "kMaxNativeCloudBufferBytes - 1u",
    "kMaxNativeCloudBufferBytes, 0u",
    "kMaxNativeCloudBufferBytes + 1u",
):
    if marker not in clouds_cpp_header:
        blockers.append("GLES2 cloud header is missing " + marker)
if "std::vector<GLushort> indices_;" not in clouds_cpp_header or "std::size_t quad_count_ = 0;" not in clouds_cpp_header:
    blockers.append("GLES2 cloud renderer is missing reusable chunked ushort-index state")
for marker in ("pavo_gles2_prepare_clouds", "pavo_gles2_draw_clouds", "cloud_renderer.abandon_context()", "cloud_renderer.release()"):
    if marker not in clouds_bridge:
        blockers.append("GLES2 cloud bridge is missing " + marker)
if "PavoGles2CloudVertex" not in clouds_bridge_header or "pavo_gles2_prepare_clouds" not in clouds_bridge_header or "pavo_gles2_draw_clouds" not in clouds_bridge_header:
    blockers.append("GLES2 cloud bridge header does not expose the cloud ABI")
for marker in (
    "fn pavo_gles2_prepare_clouds", "fn pavo_gles2_draw_clouds",
    "pub(crate) fn prepare_clouds(", "pub(crate) fn draw_clouds(",
    "pub(crate) struct FrameV1Clouds", "pub(crate) fn decode_frame_v1_clouds(",
):
    if marker not in clouds_native_rs:
        blockers.append("Rust cloud FFI is missing " + marker)
for marker in (
    "let frame_clouds = super::gles2_native::decode_frame_v1_clouds(",
    "cloud_mesh: horizon_client_render::clouds::Gles2Mesh",
    "cloud_vbo: horizon_client_render::clouds::CloudVboResidency",
    "cloud_vbo: horizon_client_render::clouds::CloudVboResidency::default(),",
    "cloud_texture: (u32, u32, Vec<bool>)",
    "let (rebuilt, uniform) = self.cloud_mesh.prepare(&input)?;",
    "self.cloud_vbo.prepare_if_needed(self.context_generation, rebuilt, || {",
    "self.renderer.prepare_clouds(&self.cloud_mesh.vertices)",
    "})?;",
    "self.renderer.draw_clouds(",
    "let cloud_fog_end = frame_fog_data.as_ref().map_or(2048.0, |fog| fog.cloud_end);",
):
    if marker not in clouds_runtime:
        blockers.append("Frame v1 cloud integration is missing " + marker)
for marker in (
    "pub time: i64",
    "pub range: i32",
    "let time = read_i64(48)?;",
    "let range = read_i32(64)?;",
    "range < 0 || range > 128 || range.checked_mul(16).is_none()",
    "cloud_decoder_preserves_signed_i64_time_and_i32_range_from_the_wire",
    "cloud_decoder_rejects_negative_overflowing_and_out_of_settings_ranges_before_mesh_work",
):
    if marker not in clouds_native_rs:
        blockers.append("Frame v1 cloud wire decoder is missing signed/checked field handling " + marker)
for marker in (
    "pub const MAX_NATIVE_CLOUD_RANGE_CHUNKS: i32 = 64;",
    "pub const MAX_NATIVE_CLOUD_CELLS: usize = 30_000;",
    "pub const MAX_NATIVE_CLOUD_VERTICES: usize = MAX_NATIVE_CLOUD_CELLS * 6 * 4 + 54 * 4;",
    "pub struct Gles2Mesh",
    "cell_count > MAX_NATIVE_CLOUD_CELLS",
    "!(0..=128).contains(&input.range)",
    "let effective_range = input.range.min(MAX_NATIVE_CLOUD_RANGE_CHUNKS);",
    "key.radius = (effective_range * 16 + 11) / 12;",
    "vertex_count > MAX_NATIVE_CLOUD_VERTICES",
    "self.vertices.try_reserve_exact(vertex_count)",
    "range_128_is_clamped_to_64_chunks_and_stays_within_native_cloud_budgets",
    "compact_gles2_cloud_geometry_matches_upstream_fast_and_fancy_meshes",
    "compact_gles2_cloud_mesh_bounds_range_and_texture_before_allocation",
    "compact_gles2_cloud_mesh_rejects_camera_cells_that_overflow_neighbour_coordinates",
    "cell_x.checked_add(cell_extent).is_none()",
):
    if marker not in clouds_api:
        blockers.append("Compact GLES2 cloud mesh is missing bounded/fallible preparation " + marker)
cloud_prepare_at = clouds_runtime.find("self.cloud_vbo.prepare_if_needed(self.context_generation, rebuilt, || {")
cloud_clear_at = clouds_runtime.find("self.begin_frame(generation, frame_clear)?")
cloud_draw_at = clouds_runtime.find("self.renderer.draw_clouds(")
weather_draw_at = clouds_runtime.find("self.renderer.draw_weather(")
if not (0 <= cloud_prepare_at < cloud_clear_at < cloud_draw_at < weather_draw_at):
    blockers.append("Cloud geometry must be prepared before clear and drawn after translucent terrain before weather")
if '.file(native.join("gles2_weather_renderer.cpp"))' not in build_rs:
    blockers.append("Android native build does not compile the GLES2 cloud/weather renderer")

# Field 58 owns its original PackResources forcefield pixels, GL texture and
# border vertex residency across the same EGL context generations as terrain.
border_cpp = read("crates/horizon-android/gles2-native/gles2_border_renderer.cpp")
border_header = read("crates/horizon-android/gles2-native/gles2_border_renderer.h")
border_shader_checker = read_repo("tools/check_gles2_border_shaders.py")
border_bridge = read("crates/horizon-android/gles2-native/horizon_gles2_bridge.cpp")
border_bridge_header = read("crates/horizon-android/gles2-native/horizon_gles2_bridge.h")
border_native_rs = read("crates/horizon-android/gles2_native.rs")
border_runtime = read("crates/horizon-client/src/android/gles2_egl.rs")
border_game_backend = read("crates/horizon-client/src/android/gles2_game_backend.rs")
for marker in (
    "if self.improved_transparency",
    "Native GLES2 does not support Improved Transparency (OIT)",
    "if self.hdr_enabled",
    "Native GLES2 currently supports SDR only",
):
    if marker not in border_game_backend:
        blockers.append("World-border OIT/HDR pre-clear rejection is missing " + marker)
for marker, description in (
    ("&pack.forcefield.2", "PackResources forcefield RGBA handoff"),
    ("pack.forcefield.0", "PackResources forcefield width handoff"),
    ("pack.forcefield.1", "PackResources forcefield height handoff"),
):
    if marker not in border_game_backend:
        blockers.append("Frame 58 source resource handoff is missing " + description)
for marker, description in (
    ("forcefield_mips: Arc<[u8]>", "retained vanilla mip-chain recovery pixels"),
    ("fn forcefield_mip_chain(", "vanilla forcefield mip generation"),
    ("horizon_client_render::mipmap::generate(", "shared linear-light/alpha mip generator"),
    ("forcefield_mip_chain_tests", "forcefield mip-chain regression tests"),
    ("forcefield_chain_matches_the_vanilla_linear_light_and_alpha_generator", "exact vanilla mip output fixture"),
    ("initialize_border(", "initial and context-restored texture upload"),
    ("&assets.forcefield_mips, assets.forcefield_width, assets.forcefield_height,", "EGL recovery texture source"),
    ("assets.forcefield_levels", "EGL recovery mip-level count"),
    ("assets.forcefield_mips.len()", "bounded mip-chain recovery accounting"),
    ("forcefield_pixels.len()", "raw source forcefield peak accounting"),
    ("forcefield_mips.len().checked_mul(3)?", "CPU-cache and GPU forcefield peak accounting"),
    ("MAX_GLES2_ATLAS_PEAK_BYTES", "bounded complete GLES2 texture peak"),
):
    if marker not in border_runtime and marker not in border_native_rs:
        blockers.append("Frame 58 Runtime resource lifecycle is missing " + description)
for marker, description in (
    ("kBorderVertexShader", "dedicated border vertex shader"),
    ("kBorderFragmentShader", "dedicated border fragment shader"),
    ("varying highp vec2 v_uv;", "full-precision vanilla border UV varying"),
    ("glGetShaderPrecisionFormat(GL_FRAGMENT_SHADER, GL_HIGH_FLOAT", "fragment highp capability preflight"),
    ("highp_precision < 20", "fail-closed border precision capability guard"),
    ("highp_range[1] < 10", "border UV exponent range capability guard"),
    ("GL_REPEAT", "repeating forcefield sampler"),
    ("GL_LINEAR_MIPMAP_LINEAR", "linear mipmapped minification"),
    ("GL_NEAREST", "nearest magnification"),
    ("glTexImage2D(GL_TEXTURE_2D, static_cast<GLint>(level)", "exact precomputed forcefield mip levels"),
    ("glBufferData(GL_ELEMENT_ARRAY_BUFFER, sizeof(indices), indices, GL_STATIC_DRAW)", "static side index buffer"),
    ("glBufferSubData(GL_ARRAY_BUFFER, 0, 16 * 5 * sizeof(float), vertices)", "16-vertex border VBO upload"),
    ("glBlendFuncSeparate(GL_SRC_ALPHA, GL_ONE, GL_ONE, GL_ZERO)", "vanilla additive border blend"),
    ("glDepthFunc(GL_GEQUAL)", "reversed-Z GEQUAL depth"),
    ("glDepthMask(GL_TRUE)", "border depth writes"),
    ("glDisable(GL_CULL_FACE)", "no-cull border rasterization"),
    ("glPolygonOffset(3.0f, 3.0f)", "vanilla border polygon bias"),
    ("glDisable(GL_SCISSOR_TEST)", "full-target border viewport state"),
    ("glDisable(GL_STENCIL_TEST)", "default WGPU stencil state"),
    ("glDisable(GL_SAMPLE_ALPHA_TO_COVERAGE)", "single-sample WGPU multisample state"),
    ("glDisable(GL_SAMPLE_COVERAGE)", "full WGPU sample mask"),
    ("glColorMask(GL_TRUE, GL_TRUE, GL_TRUE, GL_TRUE)", "full border color write mask"),
    ("glDepthRangef(0.0f, 1.0f)", "WGPU 0..1 depth viewport range"),
    ("glDepthRangef(depth_range_[0], depth_range_[1])", "depth-range state restoration"),
    ("glGetIntegerv(GL_UNPACK_ALIGNMENT, &unpack_alignment_)", "pixel unpack state capture"),
    ("glPixelStorei(GL_UNPACK_ALIGNMENT, 4)", "deterministic RGBA mip upload alignment"),
    ("glPixelStorei(GL_UNPACK_ALIGNMENT, unpack_alignment_)", "pixel unpack state restoration"),
    ("restore(GL_SAMPLE_ALPHA_TO_COVERAGE, alpha_to_coverage_enabled_)", "sample-alpha-to-coverage state restoration"),
    ("restore(GL_SAMPLE_COVERAGE, sample_coverage_enabled_)", "sample coverage state restoration"),
    ("BorderDrawState state;", "complete GL state save/restore scope"),
    ("Border reinitialize", "safe forcefield resource-pack reload"),
    ("glGetIntegerv(GL_UNPACK_ALIGNMENT, &unpack_alignment_)", "pixel unpack alignment capture"),
    ("glPixelStorei(GL_UNPACK_ALIGNMENT, unpack_alignment_)", "pixel unpack alignment restoration"),
    ("glPixelStorei(GL_UNPACK_ALIGNMENT, 4)", "RGBA mip upload alignment"),
    ("void Gles2BorderRenderer::abandon_context()", "context-loss name abandonment"),
):
    if marker not in border_cpp:
        blockers.append("GLES2 world-border renderer is missing " + description)
for marker in ("kBorderVertexShader", "kBorderFragmentShader", "glslangValidator", "clip.z = 2.0 * clip.z - clip.w;"):
    if marker not in border_shader_checker:
        blockers.append("GLES2 world-border shader checker is missing " + marker)
if "varying mediump vec2 v_uv;" in border_cpp or "glGenerateMipmap(GL_TEXTURE_2D)" in border_cpp:
    blockers.append("World-border shader must be GLES2 fragment-highp-safe and use the exact vanilla mip chain")
for marker in (
    "pavo_gles2_initialize_border", "pavo_gles2_prepare_border", "pavo_gles2_draw_border",
    "handle->border_renderer.release()", "handle->border_renderer.abandon_context()",
):
    if marker not in border_bridge:
        blockers.append("Native field58 bridge is missing " + marker)
for marker in ("Gles2BorderRenderer", "pavo_gles2_initialize_border", "pavo_gles2_prepare_border", "pavo_gles2_draw_border"):
    if marker not in border_bridge_header and marker not in border_header:
        blockers.append("Native field58 declarations are missing " + marker)
for marker in ("pavo_gles2_initialize_border", "pavo_gles2_prepare_border", "pavo_gles2_draw_border", "pub(crate) fn initialize_border", "pub(crate) fn prepare_border", "pub(crate) fn draw_border"):
    if marker not in border_native_rs:
        blockers.append("Rust field58 FFI adapter is missing " + marker)
border_prepare_at = border_runtime.find("self.renderer.prepare_border(")
border_clear_at = border_runtime.find("self.begin_frame(generation, frame_clear)?")
border_weather_at = border_runtime.find("self.renderer.draw_weather(")
border_draw_at = border_runtime.find("self.renderer.draw_border(")
border_see_through_at = border_runtime.find("NativeFrameEntityPassV1::SeeThrough", border_draw_at)
if not (0 <= border_prepare_at < border_clear_at < border_weather_at < border_draw_at < border_see_through_at):
    blockers.append("World border must upload before clear and draw after weather but before see-through text")
if '.file(native.join("gles2_border_renderer.cpp"))' not in build_rs:
    blockers.append("Android native build does not compile the GLES2 world-border renderer")

if blockers:
    print("BLOCKED: Android 5 GLES2 is not yet a playable Horizon renderer.")
    for item in blockers:
        print(" - " + item)
    print("This result does not validate a playable Android renderer. The separately authorized ARMv7/API-22 native-library-only cross-compile may still run; APK packaging and device validation remain out of scope until every blocker is resolved.")
    raise SystemExit(2)
print("PASS: static live-renderer integration gate.")
print("NOTE: actual Android 5.1/Mali-450 gameplay validation is still required.")
