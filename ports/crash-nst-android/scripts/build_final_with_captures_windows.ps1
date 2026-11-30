param(
    [Parameter(Mandatory=$true)][string]$UpstreamRoot,
    [Parameter(Mandatory=$true)][string]$GameFolder,
    [Parameter(Mandatory=$true)][string]$ProdKeys,
    [Parameter(Mandatory=$true)][string]$CaptureFolder
)
$ErrorActionPreference = "Stop"

$upstream = (Resolve-Path $UpstreamRoot).Path
$game = (Resolve-Path $GameFolder).Path
$keys = (Resolve-Path $ProdKeys).Path
$captures = (Resolve-Path $CaptureFolder).Path

$required = @("5bd75993ec1facc2.glslc", "88e276f8d34c2fbc.glslc")
foreach ($name in $required) {
    $file = Join-Path $captures $name
    if (-not (Test-Path $file) -or (Get-Item $file).Length -eq 0) {
        throw "Falta la captura GLSLC válida: $file"
    }
}

Remove-Item Env:DM_GAMES_DIR -ErrorAction SilentlyContinue
Remove-Item Env:DM_GAMES_FIRST -ErrorAction SilentlyContinue
$env:DM_GLSLC_CAPTURE = $captures

Push-Location $upstream
try {
    python .\scripts\build_android_from_nsp.py "$game" -k "$keys" --no-push
    if ($LASTEXITCODE -ne 0) { throw "DroidPlay terminó con código $LASTEXITCODE" }
}
finally {
    Pop-Location
}
