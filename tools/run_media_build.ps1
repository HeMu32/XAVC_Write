# SPDX-License-Identifier: AGPL-3.0-only
# Build the pinned FFmpeg/x264 media kit from the persistent source archives.
param(
    [string]$Workspace = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path,
    [string]$Work,
    [string]$Bundle,
    [switch]$ReplacePersistent,
    [switch]$Confirm,
    [switch]$ValidateOnly
)

$ErrorActionPreference = 'Stop'
$workspacePath = (Resolve-Path -LiteralPath $Workspace).Path
$inputs = Join-Path $workspacePath 'build-inputs'
$sources = Join-Path $inputs 'sources'
if (-not $Work) {
    $Work = Join-Path $inputs 'media-build'
}
if (-not $Bundle) {
    $Bundle = Join-Path $inputs 'media-kit-bundle'
}
$work = [IO.Path]::GetFullPath($Work)
$bundle = [IO.Path]::GetFullPath($Bundle)
$recipe = Join-Path $workspacePath 'src\gui\build_media_tools.sh'
$sealer = Join-Path $workspacePath 'src\gui\seal_media_kit.py'
$python = Join-Path $inputs 'env\Scripts\python.exe'
$bash = 'C:\Program Files\Git\bin\bash.exe'
$mingw = 'C:\MinGW'

if (-not (Test-Path -LiteralPath $bash -PathType Leaf)) {
    throw "Git Bash not found: $bash"
}
if (-not (Test-Path -LiteralPath (Join-Path $mingw 'bin\gcc.exe') -PathType Leaf)) {
    throw "MinGW GCC not found under: $mingw"
}
if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    throw "Locked build Python not found: $python"
}
if (-not (Test-Path -LiteralPath $recipe -PathType Leaf)) {
    throw "Media recipe not found: $recipe"
}
if (-not (Test-Path -LiteralPath $sealer -PathType Leaf)) {
    throw "Media sealer not found: $sealer"
}
$workspacePrefix = [IO.Path]::GetFullPath($workspacePath).TrimEnd('\') + '\'
$persistentBundle = [IO.Path]::GetFullPath((Join-Path $inputs 'media-kit-bundle'))
foreach ($path in @($work, $bundle)) {
    if (-not $path.StartsWith($workspacePrefix, [StringComparison]::OrdinalIgnoreCase)) {
        throw "Media build output must stay inside the workspace: $path"
    }
}
if ($work -eq $bundle) {
    throw "Media work and bundle paths must differ"
}
$ffmpeg = Join-Path $sources 'ffmpeg-8.0.3.tar.xz'
$x264 = Join-Path $sources 'x264-b35605ac.tar.xz'
foreach ($source in @($ffmpeg, $x264)) {
    if (-not (Test-Path -LiteralPath $source -PathType Leaf)) {
        throw "Pinned media source not found: $source"
    }
}
if ($ValidateOnly) {
    Write-Host "Media build inputs validated; no files changed."
    exit 0
}
$replacingPersistent = $ReplacePersistent -and
    $bundle.Equals($persistentBundle, [StringComparison]::OrdinalIgnoreCase)
if ($ReplacePersistent -and -not $replacingPersistent) {
    throw "ReplacePersistent requires the exact persistent bundle path."
}
if ($replacingPersistent -and -not $Confirm) {
    throw "Replacing the persistent media kit requires -Confirm."
}
if ($replacingPersistent -and $ValidateOnly) {
    throw "ValidateOnly cannot be combined with ReplacePersistent."
}
if ((Test-Path -LiteralPath $bundle) -and -not $replacingPersistent) {
    throw "Refusing to overwrite existing media bundle: $bundle"
}
if ((Test-Path -LiteralPath $work) -and -not $replacingPersistent) {
    throw "Refusing to overwrite existing media build directory: $work"
}
if ($replacingPersistent -and -not (Test-Path -LiteralPath (Join-Path $work 'kit\media-build.json'))) {
    throw "ReplacePersistent requires a sealed kit in the existing work directory."
}
$sealedManifest = Get-Content -LiteralPath (Join-Path $work 'kit\media-build.json') -Raw |
    ConvertFrom-Json
foreach ($name in @('ffmpeg.exe', 'ffprobe.exe')) {
    $expected = $sealedManifest.sha256.$name
    $actual = (Get-FileHash -LiteralPath (Join-Path $work "kit\$name") -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($actual -ne $expected) {
        throw "Sealed media tool hash differs before publication: $name"
    }
}

function Convert-ToPosixPath([string]$Path) {
    $full = [IO.Path]::GetFullPath($Path).Replace('\', '/')
    if ($full -match '^([A-Za-z]):/(.*)$') {
        return "/$($Matches[1].ToLower())/$($Matches[2])"
    }
    throw "Cannot convert path to Git Bash form: $Path"
}

$recipePosix = Convert-ToPosixPath $recipe
$workPosix = Convert-ToPosixPath $work
if (-not $replacingPersistent) {
    New-Item -ItemType Directory -Path $work -Force | Out-Null
    Copy-Item -LiteralPath $ffmpeg -Destination $work
    Copy-Item -LiteralPath $x264 -Destination $work
}

if (-not $replacingPersistent) {
    # Keep the verified MinGW toolchain ahead of Git's unrelated tool directory.
    # The recipe itself applies --use-temp-file to the selected windres executable.
    $command = "export PATH='/c/MinGW/bin:/c/MinGW/git/mingw64/bin:/usr/bin:/bin'; " +
               "export LC_ALL=C; " +
               "cd '$(Convert-ToPosixPath (Join-Path $workspacePath 'src\gui'))'; " +
               "bash '$recipePosix' '$workPosix'"

    & $bash -lc $command
    if ($LASTEXITCODE -ne 0) {
        throw "Media build failed with exit code $LASTEXITCODE"
    }
}

$config = Join-Path $work 'ffmpeg-8.0.3\ffbuild\config.mak'
if (-not (Test-Path -LiteralPath $config -PathType Leaf)) {
    throw "FFmpeg configure output not found: $config"
}
$configText = Get-Content -LiteralPath $config -Raw
$configWindres = if ($configText -match '(?m)^WINDRES=(.+?)\r?$') {
    $Matches[1]
} else {
    $null
}
if ($configWindres -notin @('windres', '/c/MinGW/bin/windres')) {
    throw "Unexpected FFmpeg windres selection: $configWindres"
}
if (-not $replacingPersistent) {
    & $python -B $sealer $work
    if ($LASTEXITCODE -ne 0) {
        throw "Media sealing failed with exit code $LASTEXITCODE"
    }
}

if ($replacingPersistent) {
    $staging = $bundle + '.publish-' + [Guid]::NewGuid().ToString('N')
    New-Item -ItemType Directory -Path $staging | Out-Null
    Copy-Item -LiteralPath (Join-Path $work 'kit') -Destination $staging -Recurse
    Copy-Item -LiteralPath $ffmpeg -Destination $staging
    Copy-Item -LiteralPath $x264 -Destination $staging
    $retired = $bundle + '.retired-' + [Guid]::NewGuid().ToString('N')
    Move-Item -LiteralPath $bundle -Destination $retired
    try {
        Move-Item -LiteralPath $staging -Destination $bundle
    } catch {
        Move-Item -LiteralPath $retired -Destination $bundle
        throw
    }
    Remove-Item -LiteralPath $retired -Recurse -Force
} else {
    New-Item -ItemType Directory -Path $bundle -Force | Out-Null
    Copy-Item -LiteralPath (Join-Path $work 'kit') -Destination $bundle -Recurse
    Copy-Item -LiteralPath $ffmpeg -Destination $bundle
    Copy-Item -LiteralPath $x264 -Destination $bundle
}
Write-Host "Media kit bundle: $bundle"
