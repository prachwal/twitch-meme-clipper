param(
    [string]$Version = ""
)

$ErrorActionPreference = "Stop"

$Root = Resolve-Path (Join-Path $PSScriptRoot "..")
Set-Location $Root

if ([string]::IsNullOrWhiteSpace($Version)) {
    $initFile = Get-Content (Join-Path $Root "src\twitch_meme_clipper\__init__.py") -Raw
    if ($initFile -match '__version__\s*=\s*"([^"]+)"') {
        $Version = $Matches[1]
    } else {
        throw "Could not determine __version__ from __init__.py"
    }
}

$VersionTag = "v$Version"
$ExeBaseName = "TwitchMemeClipper-$VersionTag-win64.exe"
$ZipBaseName = "TwitchMemeClipper-$VersionTag-win64.zip"

Write-Host "Building Twitch Meme Clipper $VersionTag..."

if (Test-Path "build") { Remove-Item -Recurse -Force "build" }
if (Test-Path "dist") { Remove-Item -Recurse -Force "dist" }

uv run --group build pyinstaller packaging/twitch_meme_clipper.spec --noconfirm
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed with exit code $LASTEXITCODE" }

$RawExe = Join-Path $Root "dist\TwitchMemeClipper.exe"
$FinalExe = Join-Path $Root "dist\$ExeBaseName"
if (-not (Test-Path $RawExe)) { throw "Expected $RawExe not found" }

Move-Item -Force $RawExe $FinalExe

$StageDir = Join-Path $Root "dist\stage_zip"
New-Item -ItemType Directory -Force -Path $StageDir | Out-Null
Copy-Item $FinalExe (Join-Path $StageDir $ExeBaseName)
foreach ($doc in @("README.md", "USER_GUIDE.md", "CHANGELOG.md")) {
    if (Test-Path $doc) {
        Copy-Item $doc (Join-Path $StageDir $doc)
    }
}

$FinalZip = Join-Path $Root "dist\$ZipBaseName"
Compress-Archive -Path (Join-Path $StageDir "*") -DestinationPath $FinalZip -Force
Remove-Item -Recurse -Force $StageDir

$SumFile = Join-Path $Root "dist\SHA256SUMS.txt"
$Hashes = @()
foreach ($artifact in @($FinalExe, $FinalZip)) {
    $h = (Get-FileHash -Algorithm SHA256 $artifact).Hash.ToLowerInvariant()
    $name = Split-Path $artifact -Leaf
    $Hashes += "$h  $name"
}
$Hashes | Set-Content -Path $SumFile -Encoding UTF8

Write-Host "Release artifacts ready:"
Write-Host "  $FinalExe"
Write-Host "  $FinalZip"
Write-Host "  $SumFile"
