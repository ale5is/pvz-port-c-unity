param(
    [Parameter(Mandatory=$true)][string]$UpstreamRoot,
    [Parameter(Mandatory=$true)][string]$ProfileRoot,
    [Parameter(Mandatory=$true)][string]$GameFolder,
    [Parameter(Mandatory=$true)][string]$ProdKeys
)
$ErrorActionPreference = "Stop"

$upstream = (Resolve-Path $UpstreamRoot).Path
$profiles = (Resolve-Path $ProfileRoot).Path
$game = (Resolve-Path $GameFolder).Path
$keys = (Resolve-Path $ProdKeys).Path
$titleId = "0100D1B006744000"

if (-not (Test-Path (Join-Path $profiles "$titleId/game.tsv"))) {
    throw "No existe el perfil provisional. Ejecuta prepare_provisional_profile.py primero."
}

$env:DM_GAMES_DIR = $profiles
$env:DM_GAMES_FIRST = "1"

Push-Location $upstream
try {
    python .\scripts\build_android_from_nsp.py "$game" -k "$keys" --no-push
    if ($LASTEXITCODE -ne 0) { throw "DroidPlay terminó con código $LASTEXITCODE" }
}
finally {
    Pop-Location
}
