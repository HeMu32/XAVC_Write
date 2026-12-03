# Test-only; run in Windows PowerShell as a standard user on the isolated guest.
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$Archive,
    [Parameter(Mandatory = $true)][ValidatePattern('^[a-fA-F0-9]{64}$')][string]$ArchiveSha256,
    [Parameter(Mandatory = $true)][string]$Observer,
    [Parameter(Mandatory = $true)][ValidatePattern('^[a-fA-F0-9]{64}$')][string]$ObserverSha256,
    [ValidateSet('Preview', 'Writer')][string]$Edition = 'Preview',
    [switch]$DevelopmentHostControl
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

function Get-PlainPath([string]$Path) {
    if ($Path -notmatch '^[A-Za-z]:\\' -or $Path.Substring(2).Contains(':') -or
        $Path -match '(^|[\\/])\.{1,2}([\\/]|$)') {
        throw 'Use an absolute local path without aliases or alternate streams.'
    }
    $item = Get-Item -LiteralPath $Path -Force
    $ancestor = $item
    while ($null -ne $ancestor) {
        if ($ancestor.Attributes -band [IO.FileAttributes]::ReparsePoint) {
            throw 'Reparse points are not accepted.'
        }
        if ($ancestor -is [IO.FileInfo]) { $ancestor = $ancestor.Directory }
        else { $ancestor = $ancestor.Parent }
    }
    return $item
}

function Confirm-Hash([IO.FileInfo]$Item, [string]$Expected) {
    if ((Get-FileHash -LiteralPath $Item.FullName -Algorithm SHA256).Hash -ne $Expected) {
        throw ('SHA-256 mismatch: ' + $Item.Name)
    }
}

function Confirm-StreamHash([IO.Stream]$Stream, [string]$Expected) {
    if ((Get-FileHash -InputStream $Stream -Algorithm SHA256).Hash -ne $Expected) {
        throw 'Pinned input SHA-256 mismatch.'
    }
    $Stream.Position = 0
}

function Confirm-ZipEntries([IO.Compression.ZipArchive]$Package, [string]$Destination) {
    $names = [Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)
    [long]$total = 0
    if ($Package.Entries.Count -lt 1 -or $Package.Entries.Count -gt 4096) { throw 'Unexpected ZIP entry count.' }
    foreach ($entry in $Package.Entries) {
        $name = $entry.FullName.TrimEnd('/')
        if ($entry.FullName -notmatch '\A[A-Za-z0-9_.+ /-]{1,240}\z' -or
            $entry.FullName -match '^/|//' -or -not $names.Add($name)) {
            throw 'ZIP contains a noncanonical or duplicate path.'
        }
        if ($Destination.Length + 1 + $name.Length -ge 248) { throw 'ZIP path is too long for the test tree.' }
        foreach ($part in $name.Split('/')) {
            if ($part -match '^ |[ .]$|^(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(\.|$)') {
                throw 'ZIP contains a reserved or aliased name.'
            }
        }
        $total += $entry.Length
        if ($entry.Length -gt 268435456 -or $total -gt 1073741824) { throw 'ZIP exceeds test size bounds.' }
    }
}

function Get-Inventory([string]$Directory) {
    $stack = [Collections.Generic.Stack[string]]::new()
    $stack.Push($Directory)
    while ($stack.Count) {
        foreach ($item in Get-ChildItem -LiteralPath $stack.Pop() -Force) {
            if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) {
                throw 'Program tree contains a reparse point.'
            }
            $relative = $item.FullName.Substring($Directory.Length + 1)
            if ($item.PSIsContainer) {
                'D:' + $relative
                $stack.Push($item.FullName)
            } else {
                $digest = (Get-FileHash -LiteralPath $item.FullName -Algorithm SHA256).Hash
                'F:' + $relative + ':' + $digest
            }
        }
    }
}

function Get-JobDirectories([string]$Directory) {
    if (Test-Path -LiteralPath $Directory -PathType Container) {
        $null = Get-PlainPath $Directory
        Get-ChildItem -LiteralPath $Directory -Directory -Filter 'job-*' -ErrorAction Stop
    }
}

function Get-BytesSha256([byte[]]$Bytes) {
    $hasher = [Security.Cryptography.SHA256]::Create()
    try { return [BitConverter]::ToString($hasher.ComputeHash($Bytes)).Replace('-', '').ToLowerInvariant() }
    finally { $hasher.Dispose() }
}

function Confirm-WriteDenied([string]$Path, [IO.FileMode]$Mode) {
    try {
        $stream = [IO.File]::Open($Path, $Mode, [IO.FileAccess]::Write, [IO.FileShare]::ReadWrite)
        $stream.Dispose()
        throw 'Write-deny control unexpectedly succeeded.'
    } catch [UnauthorizedAccessException] {}
}

function Confirm-EditionExit([string]$Executable, [string]$WorkingDirectory, [string]$Flag, [int]$Expected) {
    $process = Start-Process -FilePath $Executable -WorkingDirectory $WorkingDirectory `
        -ArgumentList $Flag -WindowStyle Hidden -PassThru
    try {
        if (-not $process.WaitForExit(30000)) {
            $process.Kill()
            throw ('Frozen edition check timed out: ' + $Flag)
        }
        if ($process.ExitCode -ne $Expected) { throw ('Unexpected frozen edition exit: ' + $Flag) }
        return $process.ExitCode
    } finally {
        $process.Dispose()
    }
}

if (-not [Environment]::Is64BitProcess -or -not [Environment]::UserInteractive) {
    throw 'Use interactive x64 Windows PowerShell.'
}
$identity = [Security.Principal.WindowsIdentity]::GetCurrent()
if ([Security.Principal.WindowsPrincipal]::new($identity).IsInRole(
        [Security.Principal.WindowsBuiltInRole]::Administrator)) { throw 'Do not run elevated.' }
$sys = [Environment]::SystemDirectory
$who = @(& (Join-Path $sys 'whoami.exe') /groups /fo csv /nh)
if ($LASTEXITCODE -ne 0 -or -not ($who -match '"S-1-16-8192"')) { throw 'Expected a medium-integrity user.' }
$administratorGroup = [bool]($who -match '"S-1-5-32-544"')
$network = @([Net.NetworkInformation.NetworkInterface]::GetAllNetworkInterfaces() | Where-Object {
    $_.OperationalStatus -eq 'Up' -and $_.NetworkInterfaceType -ne 'Loopback'
} | Select-Object -ExpandProperty NetworkInterfaceType)
$visibleTools = @(Get-Command python.exe,pythonw.exe,ffmpeg.exe,ffprobe.exe,qmake.exe -CommandType Application -ErrorAction SilentlyContinue |
    Select-Object -ExpandProperty Name -Unique)
if (-not $DevelopmentHostControl) {
    if ($administratorGroup) { throw 'Use a local standard account, not a filtered administrator.' }
    if ($network.Count) { throw 'An operational non-loopback interface was detected.' }
    if ($visibleTools.Count) { throw 'External media tools, Qt, or Python are on the original PATH.' }
}
$zip = Get-PlainPath $Archive
$probe = Get-PlainPath $Observer
if ($zip.PSIsContainer -or $zip.Extension -ne '.zip' -or $probe.PSIsContainer -or
    $probe.Name -ne 'ObserveXavcWindows.exe') { throw 'Provide the engineering ZIP and native observer.' }
$appData = Get-PlainPath ([Environment]::GetFolderPath('LocalApplicationData'))
$appDrive = [IO.DriveInfo]::new($appData.Root.FullName)
if ($appDrive.DriveType -ne 'Fixed' -or $appDrive.DriveFormat -ne 'NTFS') {
    throw 'Expected fixed local NTFS app data.'
}
if (-not $DevelopmentHostControl -and
    ([IO.DriveInfo]::new($zip.Directory.Root.FullName).DriveType -ne 'CDRom' -or
    $zip.Directory.FullName -ne $probe.Directory.FullName)) { throw 'Expected matching read-only optical inputs.' }
$root = Join-Path $appData.FullName ('XavcPreviewLab-' + [guid]::NewGuid().ToString('N'))
$null = New-Item -Path $root -ItemType Directory
$program = Join-Path $root ('Program ' + [char]0x6D4B + [char]0x8BD5)
$observation = Join-Path $root 'windows-observation.tsv'
$summary = Join-Path $root 'acceptance.json'
$testMode = if ($DevelopmentHostControl) { 'development-host-control' } else { 'candidate-clean-guest' }
$expectedWrite = $Edition -eq 'Writer'
$expectedMode = if ($expectedWrite) { 'engineering-writer' } else { 'engineering-preview' }
$expectedFlag = if ($expectedWrite) { '--self-test-writer-edition' } else { '--self-test-preview-edition' }
$oppositeFlag = if ($expectedWrite) { '--self-test-preview-edition' } else { '--self-test-writer-edition' }
$result = [ordered]@{
    mode = $testMode
    checks_passed = $false
    clean_guest_qualified = $false
    expected_edition = $expectedMode
    expected_card_write = $expectedWrite
    archive_sha256 = $ArchiveSha256.ToLowerInvariant()
    observer_sha256 = $ObserverSha256.ToLowerInvariant()
    windows_version = [Environment]::OSVersion.Version.ToString()
    medium_integrity = $true
    administrator_group_present = $administratorGroup
    operational_non_loopback_types = @($network)
    external_tools_on_original_path = @($visibleTools)
    observation = $observation
}
$archiveStream = $observerStream = $package = $null
try {
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    Add-Type -AssemblyName System.IO.Compression
    $archiveStream = [IO.File]::Open($zip.FullName, 'Open', 'Read', 'Read')
    $observerStream = [IO.File]::Open($probe.FullName, 'Open', 'Read', 'Read')
    Confirm-StreamHash $archiveStream $ArchiveSha256
    Confirm-StreamHash $observerStream $ObserverSha256
    $package = [IO.Compression.ZipArchive]::new($archiveStream, 'Read', $true)
    Confirm-ZipEntries $package $program
    [IO.Compression.ZipFileExtensions]::ExtractToDirectory($package, $program)
    $before = @(Get-Inventory $program | Sort-Object -CaseSensitive)
    $application = Join-Path $program 'XAVCWriter'
    $app = Join-Path $application 'XAVCWriter.exe'
    $manifest = Get-Content -LiteralPath (Join-Path $application 'BUILD-MANIFEST.json') -Raw -Encoding UTF8 |
        ConvertFrom-Json
    if ($manifest.mode -cne $expectedMode -or $manifest.card_write -isnot [bool] -or
        $manifest.card_write -ne $expectedWrite -or $manifest.public_release_ready -isnot [bool] -or
        $manifest.public_release_ready -or -not $manifest.media -or
        $manifest.edition_self_test -cne $expectedFlag -or
        $manifest.media_failure_self_test -ne '--self-test-media-errors') {
        throw ('The archive does not identify the expected media-ready edition: ' + $expectedMode)
    }
    $entries = @($manifest.runtime_inventory.native_binaries | Where-Object { $_.path -ceq 'XAVCWriter.exe' })
    if ($entries.Count -ne 1) { throw 'Invalid application executable inventory.' }
    Confirm-Hash (Get-PlainPath $app) $entries[0].sha256
    & (Join-Path $sys 'icacls.exe') $program '/deny' ('*' + $identity.User.Value + ':(OI)(CI)(WD,AD,WEA,WA,DE,DC)') | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'Could not protect program files.' }
    Confirm-WriteDenied $app ([IO.FileMode]::Open)
    Confirm-WriteDenied (Join-Path $program 'new-file-must-not-be-created') ([IO.FileMode]::CreateNew)
    $result.program_write_denied = $true
    $result.expected_edition_exit = Confirm-EditionExit $app $root $expectedFlag 0
    $result.opposite_edition_exit = Confirm-EditionExit $app $root $oppositeFlag 1
    $jobs = Join-Path $appData.FullName 'XAVCWriter\jobs'
    $existingJobs = @(Get-JobDirectories $jobs | Select-Object -ExpandProperty Name)
    $start = @{
        FilePath = $probe.FullName
        WorkingDirectory = $root
        ArgumentList = @(('"' + $app + '"'), ('"' + $observation + '"'))
        WindowStyle = 'Hidden'
        Wait = $true
        PassThru = $true
    }
    $process = Start-Process @start
    $result.observer_exit = $process.ExitCode
    $after = @(Get-Inventory $program | Sort-Object -CaseSensitive)
    if (@(Compare-Object $before $after -CaseSensitive).Count -ne 0) { throw 'Program tree changed.' }
    $result.unchanged_program_files = @($after | Where-Object { $_.StartsWith('F:') }).Count
    if ($process.ExitCode -ne 0 -or -not (Test-Path -LiteralPath $observation -PathType Leaf)) {
        throw 'Native observation failed.'
    }
    $rows = @(Get-Content -LiteralPath $observation -Encoding UTF8)
    if (-not $rows.Count -or $rows[0] -cne "format`txavc-native-window-observation-v1" -or
        $rows[-1] -cne "verified`t1") { throw 'Observation did not publish a complete pass.' }
    $result.observation_sha256 = (Get-FileHash -LiteralPath $observation -Algorithm SHA256).Hash.ToLowerInvariant()
    $new = @(Get-JobDirectories $jobs | Where-Object { $_.Name -notin $existingJobs })
    if ($new.Count -ne 2) { throw 'Expected exactly two new application job reports.' }
    $reports = @($new | ForEach-Object {
        $jobFolder = $_
        $reportPath = Get-PlainPath (Join-Path $_.FullName 'report.json')
        if ($reportPath.Length -gt 1048576) { throw 'Unexpected application report size.' }
        $bytes = [IO.File]::ReadAllBytes($reportPath.FullName)
        if ($bytes.Length -gt 1048576) { throw 'Unexpected application report length.' }
        $job = [Text.UTF8Encoding]::new($false, $true).GetString($bytes) | ConvertFrom-Json
        if ($job.writable -cne $false -or $job.job_dir -ne $jobFolder.FullName) { throw 'Unexpected job scope.' }
        [pscustomobject]@{folder=$jobFolder; report_sha256=(Get-BytesSha256 $bytes); job=$job}
    })
    $result.application_jobs = @($reports | ForEach-Object {
        [ordered]@{name=$_.folder.Name; report_sha256=$_.report_sha256; status=$_.job.status}
    })
    $normal = @($reports | Where-Object { $_.job.status -ceq 'media_candidate' })
    $errorCase = @($reports | Where-Object { $_.job.status -ceq 'failed' })
    if ($normal.Count -ne 1 -or $errorCase.Count -ne 1 -or
        $normal[0].job.input_audio.mode -cne 'dual_mono' -or
        $normal[0].job.media.frames -ne 10 -or $normal[0].job.media.decoder_video_frames -ne 10 -or
        $normal[0].job.media.audio_samples -ne 16016 -or
        $normal[0].job.media.decoder_pcm_sha256 -cnotmatch '\A[a-f0-9]{64}\z' -or
        -not ($errorCase[0].job.issues -match '^ffprobe\.exe failed: .+')) {
        throw 'New application job reports did not confirm the expected media success and rejection.'
    }
    $assetDirectory = $normal[0].folder.FullName
    if ($normal[0].job.PSObject.Properties['destination']) {
        $sample = $normal[0].job.input_video_sample
        $stem = 'C0000'
        $assetDirectory = Join-Path $assetDirectory 'media'
        if ($normal[0].job.destination -cne 'temp' -or $errorCase[0].job.destination -cne 'temp' -or
            $normal[0].job.media.clip -cne $stem -or $normal[0].job.asset_dir -cne $assetDirectory -or
            $sample.packet_limit -ne 32 -or $sample.frames_sampled -lt 1 -or
            $sample.frames_sampled -gt $sample.packet_limit) {
            throw 'The transfer self-test did not produce the expected bounded local candidate.'
        }
        $result.media_test_route = 'prepare-transfer'
    } else {
        $stem = 'C0001'
        if ($normal[0].job.clip -cne $stem) { throw 'Unexpected legacy candidate clip.' }
        $result.media_test_route = 'legacy-local'
    }
    if ($manifest.PSObject.Properties['media_self_test_route'] -and
        $manifest.media_self_test_route -cne $result.media_test_route) {
        throw 'The observed media self-test did not use the declared route.'
    }
    $failedNames = @(Get-ChildItem -LiteralPath $errorCase[0].folder.FullName -Force | Select-Object -ExpandProperty Name)
    if ($failedNames.Count -ne 1 -or $failedNames[0] -cne 'report.json') {
        throw 'The failed job left unexpected output.'
    }
    foreach ($pair in @(
            @{name=($stem + '.MP4'); fingerprint=$normal[0].job.media.mp4_fingerprint},
            @{name=($stem + 'M01.XML'); fingerprint=$normal[0].job.media.xml_fingerprint},
            @{name=($stem + 'T01.JPG'); fingerprint=$normal[0].job.media.thumbnail_fingerprint})) {
        $asset = Get-PlainPath (Join-Path $assetDirectory $pair.name)
        if ($asset.Length -ne $pair.fingerprint.size) { throw 'Candidate output size differs from its report.' }
        Confirm-Hash $asset $pair.fingerprint.sha256
    }
    $result.media_reports_confirmed = $true
    $result.checks_passed = $true
} catch {
    $result.failure = $_.Exception.Message
} finally {
    if ($null -ne $package) { $package.Dispose() }
    if ($null -ne $archiveStream) { $archiveStream.Dispose() }
    if ($null -ne $observerStream) { $observerStream.Dispose() }
    $result | ConvertTo-Json -Depth 4 | Out-File -LiteralPath $summary -Encoding utf8 -NoClobber
    Write-Output $summary
}
if (-not $result.checks_passed) { throw $result.failure }
