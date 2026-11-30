param(
    [Parameter(Mandatory=$true)][string]$UpstreamRoot,
    [Parameter(Mandatory=$true)][string]$AndroidSdkRoot
)
$ErrorActionPreference = "Stop"
$root = (Resolve-Path $UpstreamRoot).Path
$sdk = (Resolve-Path $AndroidSdkRoot).Path
$jar = Join-Path $sdk "platforms/android-35/android.jar"
if (-not (Test-Path $jar)) { throw "Missing Android API 35 android.jar: $jar" }

$patchDir = (Resolve-Path (Join-Path $PSScriptRoot "../patches/droidplay-f9c4792")).Path
python (Join-Path $patchDir "apply_patch.py") $root
if ($LASTEXITCODE -ne 0) { throw "Pinned patch application failed: $LASTEXITCODE" }

$out = Join-Path ([System.IO.Path]::GetTempPath()) ("crash-java-check-" + [guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Path $out | Out-Null
try {
    $sources = Get-ChildItem (Join-Path $root "dm/android/java") -Recurse -Filter *.java | ForEach-Object { $_.FullName }
    if (-not $sources) { throw "No Java sources found" }
    & javac -source 8 -target 8 -Xlint:-options -encoding UTF-8 -bootclasspath $jar -d $out $sources
    if ($LASTEXITCODE -ne 0) { throw "javac failed: $LASTEXITCODE" }
    Write-Host "Java compilation passed for pinned DroidPlay Core + Crash SAF patch."
}
finally {
    Remove-Item -Recurse -Force $out -ErrorAction SilentlyContinue
}
