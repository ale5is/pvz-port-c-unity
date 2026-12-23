$ErrorActionPreference = 'Stop'

$root = Split-Path -Parent $PSScriptRoot
$native = Join-Path $root 'upstream/horizon-078/crates/horizon-android/gles2-native'
$rendererHeader = Get-Content (Join-Path $native 'gles2_terrain_renderer.h') -Raw
$rendererCpp = Get-Content (Join-Path $native 'gles2_terrain_renderer.cpp') -Raw
$bridgeHeader = Get-Content (Join-Path $native 'horizon_gles2_bridge.h') -Raw
$bridgeCpp = Get-Content (Join-Path $native 'horizon_gles2_bridge.cpp') -Raw
$rustNative = Get-Content (Join-Path $root 'upstream/horizon-078/crates/horizon-android/gles2_native.rs') -Raw
$rustFrame = Get-Content (Join-Path $root 'upstream/horizon-078/crates/horizon-client/src/android/gles2_egl.rs') -Raw

function Assert-Contains([string] $text, [string] $pattern, [string] $description) {
    if ($text -notmatch $pattern) { throw "Missing contract: $description" }
}

Assert-Contains $rendererHeader 'set_frame_shader_state\s*\(' 'renderer frame shader-state setter'
Assert-Contains $bridgeHeader 'pavo_gles2_set_frame_shader_state\s*\(' 'additive C setter declaration'
Assert-Contains $bridgeCpp 'pavo_gles2_set_frame_shader_state\s*\(' 'additive C setter implementation'
Assert-Contains $bridgeHeader 'pavo_gles2_supports_energy_swirl\s*\(' 'additive atlas precision capability declaration'
Assert-Contains $bridgeCpp 'pavo_gles2_supports_energy_swirl\s*\(' 'additive atlas precision capability implementation'
Assert-Contains $bridgeHeader 'int pavo_gles2_draw_entity_batch\s*\([\s\S]*?int nether_lighting\s*\);' 'unchanged draw_entity_batch C ABI signature'
Assert-Contains $rustNative 'fn pavo_gles2_set_frame_shader_state\s*\(' 'Rust FFI declaration'
Assert-Contains $rustNative 'fn pavo_gles2_draw_entity_batch\s*\(' 'unchanged Rust draw_entity_batch FFI declaration'
Assert-Contains $rustNative 'pub\(crate\) fn set_frame_shader_state\s*\(' 'Rust renderer wrapper'
Assert-Contains $rustNative 'pub\(crate\) fn supports_energy_swirl\s*\(' 'Rust backend precision capability query'
Assert-Contains $rustFrame 'has_energy_swirl\s*=\s*frame_entities\.iter\(\)\.any' 'pre-clear EnergySwirl overlay detection'
Assert-Contains $rustFrame 'supports_energy_swirl\(frame_hud\.atlas_width,\s*frame_hud\.atlas_height\)' 'EnergySwirl/EndPortal atlas dimension precision gate'
Assert-Contains $rendererHeader 'supports_energy_swirl\s*\(int atlas_width, int atlas_height\) const' 'renderer atlas precision capability query'
Assert-Contains $rendererCpp 'fragment_highp_available_ \|\| \(atlas_width <= 512 && atlas_height <= 512\)' 'highp or bounded 512x512 atlas capability'
Assert-Contains $rustFrame 'has_energy_swirl \|\| has_end_portal' 'EnergySwirl and EndPortal shared precision gate'
Assert-Contains $rustFrame 'frame_hud\.atlas_width, frame_hud\.atlas_height' 'actual frame atlas dimensions passed to capability query'
Assert-Contains $rendererCpp 'frame_shader_state_valid_\s*=\s*false' 'fail-closed state invalidation'
Assert-Contains $rendererCpp 'kEnergySwirlFragmentShader' 'dedicated EnergySwirl fragment shader'
Assert-Contains $rendererCpp 'energy_swirl_program_\s*=\s*link_program' 'EnergySwirl program compilation'
Assert-Contains $rendererCpp 'glBlendFunc\(GL_ONE, GL_ONE\)' 'EnergySwirl ONE/ONE blending'
Assert-Contains $rendererCpp 'u_end_portal_sprites\[2\]' 'EndPortal atlas rectangle uniforms'
Assert-Contains $rendererCpp 'u_shader_game_time' 'EndPortal shader game time uniform'
Assert-Contains $rendererCpp 'end_portal_layer_count\(vertices\[quad\]\.opaque_layer\)' 'EndPortal quad validation'
Assert-Contains $rustFrame 'field\(59\).*?,\s*59' 'Frame field 59 decode'
Assert-Contains $rustFrame 'field\(60\).*?,\s*60' 'Frame field 60 decode'
Assert-Contains $rustFrame 'field\(61\).*?,\s*61' 'Frame field 61 decode'
Assert-Contains $rustNative 'end_portal_sprites_supported\s*\(' 'pre-clear EndPortal atlas validation'
Assert-Contains $rustNative 'packed_sprite_origin\s*=\s*crumbling\s*\|\|\s*energy_swirl' 'EnergySwirl packed light-origin remapping'
Assert-Contains $rendererCpp 'clip\.xy \* 0\.5 \+ vec2\(clip\.w \* 0\.5\)' 'EndPortal direct-UV clip-space projection'
Assert-Contains $rendererCpp 'max_varying_vectors < 12' 'Mali GLES2 varying-vector preflight'
Assert-Contains $rustNative 'pub\(crate\) fn entity_vertices_are_finite\s*\(' 'vendored entity-vertex finite preflight helper'
Assert-Contains $rustNative 'vertex\.pos\.iter\(\)\.chain\(vertex\.uv\.iter\(\)\)\.chain\(vertex\.glint_uv\.iter\(\)' 'entity position, UV and glint finite checks'
Assert-Contains $rustNative 'pub\(crate\) fn dynamic_lights_are_valid\s*\(' 'vendored dynamic-light range/finite preflight helper'
Assert-Contains $rustNative 'source\.len\(\) <= horizon_client_render::dynamic_light::MAX' 'dynamic-light count bound'
Assert-Contains $rustNative 'light\[3\] >= 1\.0 && light\[3\] <= 15\.0 && light\[3\]\.fract\(\) == 0\.0' 'dynamic-light integer level range 1..=15'
foreach ($pass in @(
    'entities.*including translucent items and water mask',
    'additive entities',
    'see-through entities',
    'celestial entities',
    'first-person hand'
)) {
    Assert-Contains $rustFrame $pass "pre-clear finite vertex validation for $pass"
}
Assert-Contains $rustFrame 'if !super::gles2_native::dynamic_lights_are_valid\(frame_dynamic_lights\)' 'pre-clear dynamic-light validation'

$baseEntities = $rustFrame.IndexOf('&[0, 7, 8, 9, 10, 36]')
$text = $rustFrame.IndexOf('Text displays use overlay 35')
$waterMask = $rustFrame.IndexOf("BoatRenderer's WATER_MASK writes depth")
$energy = $rustFrame.IndexOf('WGPU draws EnergySwirl after the water mask and before additive')
$additive = $rustFrame.IndexOf("Horizon's additive entity slice is drawn before translucent terrain")
$setter = $rustFrame.IndexOf('self.renderer.set_frame_shader_state(')
$precisionGate = $rustFrame.IndexOf('self.renderer.supports_energy_swirl(frame_hud.atlas_width, frame_hud.atlas_height)')
$entityFinite = $rustFrame.IndexOf('if !super::gles2_native::entity_vertices_are_finite(vertices)')
$dynamicFinite = $rustFrame.IndexOf('if !super::gles2_native::dynamic_lights_are_valid(frame_dynamic_lights)')
$clear = $rustFrame.IndexOf('let framebuffer_size = self.begin_frame(')
if ($baseEntities -lt 0 -or $text -lt 0 -or $waterMask -lt 0 -or $energy -lt 0 -or $additive -lt 0 -or
    -not ($baseEntities -lt $text -and $text -lt $waterMask -and $waterMask -lt $energy -and $energy -lt $additive)) {
    throw 'Frame pass order must route EndPortal through base entities before text/items/shadows, water mask, EnergySwirl and additive.'
}
if ($setter -lt 0 -or $clear -lt 0 -or $setter -gt $clear) {
    throw 'Frame shader state must be validated and copied before begin_frame clears the surface.'
}
if ($precisionGate -lt 0 -or $clear -lt 0 -or $precisionGate -gt $clear) {
    throw 'EnergySwirl/EndPortal highp and atlas-dimension capability must be queried before begin_frame clears the surface.'
}
if ($entityFinite -lt 0 -or $dynamicFinite -lt 0 -or $clear -lt 0 -or
    -not ($entityFinite -lt $dynamicFinite -and $dynamicFinite -lt $clear)) {
    throw 'Every decoded entity vertex collection and field-44 dynamic lights must pass finite/range validation before begin_frame clears the surface.'
}

Write-Output 'PASS: Frame 59/60/61 C/Rust setter contract'
Write-Output 'PASS: EnergySwirl dedicated program, metadata gate and ONE/ONE blend'
Write-Output 'PASS: EndPortal shader uniforms and quad/atlas validation'
Write-Output 'PASS: base entity batch includes EndPortal before text/items/shadows, water mask, EnergySwirl and additive'
Write-Output 'PASS: frame shader state validation precedes EGL clear'
Write-Output 'PASS: EnergySwirl/EndPortal fragment-precision and atlas-size gate precedes EGL clear'
Write-Output 'PASS: all decoded entity vertex collections and dynamic lights fail closed before EGL clear'
