param(
    [string] $Validator = ''
)
$ErrorActionPreference = 'Stop'

$root = Split-Path -Parent $PSScriptRoot
$renderer = Join-Path $root 'upstream/horizon-078/crates/horizon-android/gles2-native/gles2_terrain_renderer.cpp'
if ([string]::IsNullOrWhiteSpace($Validator)) {
    $command = Get-Command glslangValidator -ErrorAction SilentlyContinue
    if ($command) { $Validator = $command.Source }
    else {
        $sdk = if ($env:ANDROID_SDK_ROOT) { $env:ANDROID_SDK_ROOT } else { Join-Path $env:LOCALAPPDATA 'Android/Sdk' }
        $Validator = Join-Path $sdk 'emulator/lib64/vulkan/glslangValidator.exe'
    }
}
if (-not (Test-Path -LiteralPath $Validator)) { throw "glslangValidator not found: $Validator" }

$source = Get-Content -LiteralPath $renderer -Raw
$temporary = Join-Path $env:TEMP ('pavo-gles2-shaders-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $temporary | Out-Null
try {
    $shaderCases = @{
        kVertexShader = 'vert'
        kSolidFragmentShader = 'frag'
        kEntityShadowFragmentShader = 'frag'
        kWaterMaskFragmentShader = 'frag'
        kEnergySwirlFragmentShader = 'frag'
        kTranslucentFragmentShader = 'frag'
    }
    foreach ($shaderName in $shaderCases.Keys) {
        $stage = $shaderCases[$shaderName]
        $pattern = 'const char\* ' + [regex]::Escape($shaderName) + ' = R"GLSL\((?<shader>[\s\S]*?)\)GLSL";'
        $match = [regex]::Match($source, $pattern)
        if (-not $match.Success) { throw "Shader source not found: $shaderName" }
        foreach ($precision in @('highp', 'mediump')) {
            foreach ($derivatives in @('derivatives', 'fallback')) {
                $prefix = "#version 100`n"
                if ($derivatives -eq 'derivatives' -and $stage -eq 'frag') {
                    $prefix += "#extension GL_OES_standard_derivatives : enable`n"
                } else {
                    $prefix += "#define PAVO_NO_STANDARD_DERIVATIVES 1`n"
                }
                if ($precision -eq 'highp') {
                    $prefix += "#define PAVO_FRAGMENT_HIGHP 1`n"
                } else {
                    $prefix += "#define PAVO_FRAGMENT_HIGHP 0`n"
                }
                $body = [regex]::Replace($match.Groups['shader'].Value, '^#version 100\s*', '', 1)
                if ($precision -eq 'mediump' -and $stage -eq 'frag') {
                    $body = $body.Replace('#ifdef GL_FRAGMENT_PRECISION_HIGH', '#if 0')
                }
                $path = Join-Path $temporary ($shaderName + '-' + $precision + '-' + $derivatives + '.' + $stage)
                [System.IO.File]::WriteAllText($path, $prefix + $body, [System.Text.Encoding]::ASCII)
                & $Validator -S $stage $path
                if ($LASTEXITCODE -ne 0) { throw "GLSL validation failed: $shaderName / $precision / $derivatives" }
                Write-Output "PASS: $shaderName / $precision / $derivatives"
            }
        }
    }
} finally {
    Remove-Item -LiteralPath $temporary -Recurse -Force -ErrorAction SilentlyContinue
}
