# Test-only: detach and re-read the exact scratch VHDX that the frozen GUI wrote.
param(
    [Parameter(Mandatory = $true)][string]$TrialReceipt,
    [Parameter(Mandatory = $true)][string]$VolumeProof,
    [Parameter(Mandatory = $true)][string]$Receipt
)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
$proof = Get-Content -LiteralPath $VolumeProof -Raw -Encoding UTF8 | ConvertFrom-Json
$trial = Get-Content -LiteralPath $TrialReceipt -Raw -Encoding UTF8 | ConvertFrom-Json
$image = Join-Path (Split-Path -Parent $TrialReceipt) 'transfer-fixture.vhdx'
if (-not $trial.checks_passed -or $trial.mode -notin 'Direct','Temp' -or
    $proof.image -cne $image -or $proof.volume.DriveLetter -cne 'Z' -or
    (Test-Path -LiteralPath $Receipt)) { throw 'Expected the passed trial and its pinned VHDX.' }
function Identify([bool]$ReadOnly) {
    $disk = @(Get-DiskImage -ImagePath $image | Get-Disk)
    if ($disk.Count -ne 1 -or $disk[0].IsBoot -or $disk[0].IsSystem -or
        $disk[0].PartitionStyle -ne 'GPT' -or $disk[0].Size -ne 1GB -or
        $disk[0].IsReadOnly -ne $ReadOnly -or $disk[0].BusType -ne 'File Backed Virtual') {
        throw 'Scratch disk identity or access mode differs.'
    }
    $part = Get-Partition -DiskNumber $disk[0].Number -PartitionNumber $proof.partition.PartitionNumber
    if ($part.Offset -ne $proof.partition.Offset -or $part.Size -ne $proof.partition.Size) {
        throw 'Scratch partition geometry differs.'
    }
    if ($part.DriveLetter -ne 'Z') {
        if (-not $ReadOnly -or (Test-Path -LiteralPath 'Z:\')) { throw 'Scratch letter Z is not available.' }
        Add-PartitionAccessPath -InputObject $part -AccessPath 'Z:\'
    }
    $volume = Get-Volume -Partition $part
    if ($volume.Path -ne $proof.volume.Path -or $volume.DriveLetter -ne 'Z' -or
        $volume.FileSystem -ne 'exFAT' -or $volume.AllocationUnitSize -ne 131072 -or
        $volume.FileSystemLabel -ne 'XAVCLAB128') { throw 'Unexpected mounted scratch volume.' }
    $volume.Path
}
$mounted = Identify $false
Dismount-DiskImage -ImagePath $image
Mount-DiskImage -ImagePath $image -StorageType VHDX -NoDriveLetter -Access ReadOnly | Out-Null
try {
    $remounted = Identify $true
    if ($remounted -ne $mounted) { throw 'Scratch volume changed across remount.' }
    $layout = if ($trial.mode -eq 'Direct') { 'M4ROOT' } else { 'PRIVATE/M4ROOT' }
    $expected = [ordered]@{}
    $expected['PRIVATE/DATABASE/DATABASE.BIN'] = $trial.after_hashes[0]
    $expected["$layout/MEDIAPRO.XML"] = $trial.after_hashes[1]
    $expected["$layout/CLIP/C0001.MXF"] = $trial.mxf
    foreach ($stat in @($trial.journal | Where-Object event -eq 'place')) {
        if ($stat.target -notin "$layout/CLIP/C0003.MP4","$layout/CLIP/C0003M01.XML","$layout/THMBNL/C0003T01.JPG") {
            throw 'Out-of-scope placement in the trial receipt.'
        }
        $expected[$stat.target] = $stat.fingerprint[1]
    }
    if ($expected.Count -ne 6) { throw 'Trial receipt lacks the required hashes.' }
    foreach ($name in $expected.Keys) {
        if ((Get-FileHash -LiteralPath (Join-Path 'Z:\' $name)).Hash -ne $expected[$name]) {
            throw "Remount hash mismatch: $name"
        }
    }
    [ordered]@{ checks_passed = $true; volume = $remounted; read_only = $true; sha256 = $expected } |
        ConvertTo-Json -Depth 4 | Out-File -LiteralPath $Receipt -Encoding UTF8 -NoClobber
} finally {
    Dismount-DiskImage -ImagePath $image
}
