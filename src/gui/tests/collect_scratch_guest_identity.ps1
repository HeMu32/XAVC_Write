# Read-only inventory for the isolated VMware guest, not disk provisioning.
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][ValidateSet('baseline','attachment','formatted')][string]$Phase,
    [Parameter(Mandatory = $true)][ValidatePattern('\A[0-9a-f]{32}\z')][string]$Nonce
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$computer = Get-CimInstance -ClassName Win32_ComputerSystem
if ($computer.Manufacturer -cne 'VMware, Inc.' -or $computer.Model -cne 'VMware Virtual Platform') {
    throw 'The inventory can only run in the prepared isolated VMware guest.'
}
$product = Get-CimInstance -ClassName Win32_ComputerSystemProduct
if ($product.UUID -notmatch '\A[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\z' -or
    $product.UUID -eq '00000000-0000-0000-0000-000000000000' -or
    $product.UUID -eq 'ffffffff-ffff-ffff-ffff-ffffffffffff') {
    throw 'Expected a stable VMware guest UUID.'
}
$live = @([Net.NetworkInformation.NetworkInterface]::GetAllNetworkInterfaces() | Where-Object {
    $_.OperationalStatus -eq 'Up' -and $_.NetworkInterfaceType -ne 'Loopback'
})
if ($live.Count) { throw 'An operational non-loopback network interface was detected.' }

$ordinary = @(Get-CimInstance -ClassName Win32_DiskDrive)
$storage = @(Get-Disk)
if ($storage.Count -lt 1 -or $storage.Count -gt 2 -or $ordinary.Count -ne $storage.Count) {
    throw 'Unexpected disk inventory size; no candidate is selected.'
}
$observed = @($storage | ForEach-Object {
    $disk = $_
    $matches = @($ordinary | Where-Object { $_.Index -eq $disk.Number })
    if ($matches.Count -ne 1 -or $matches[0].DeviceID -ne ('\\.\PHYSICALDRIVE' + $disk.Number)) {
        throw 'The read-only disk providers did not agree on the inventory index.'
    }
    $pnp = $matches[0]
    [ordered]@{
        number = [int]$disk.Number
        size = [long]$disk.Size
        bus = [string]$disk.BusType
        location = [string]$disk.Location
        unique_id = [string]$disk.UniqueId
        unique_id_format = [string]$disk.UniqueIdFormat
        serial = [string]$disk.SerialNumber
        pnp_id = [string]$pnp.PNPDeviceID
        pnp_serial = [string]$pnp.SerialNumber
        scsi_port = $pnp.SCSIPort
        scsi_target = $pnp.SCSITargetId
        partition_style = [string]$disk.PartitionStyle
        partitions = [int]$disk.NumberOfPartitions
        boot = [bool]$disk.IsBoot
        system = [bool]$disk.IsSystem
        offline = [bool]$disk.IsOffline
        read_only = [bool]$disk.IsReadOnly
        logical_sector = [int]$disk.LogicalSectorSize
    }
})
$volumeWitnesses = @()
if ($Phase -eq 'formatted') {
    $nonSystem = @($storage | Where-Object { -not ($_.IsBoot -or $_.IsSystem) })
    if ($storage.Count -ne 2 -or $nonSystem.Count -ne 1) {
        throw 'Expected one system disk and one non-system scratch witness.'
    }
    $win32Volumes = @(Get-CimInstance -ClassName Win32_Volume)
    $volumeWitnesses = @($nonSystem | ForEach-Object {
        $disk = $_
        foreach ($partition in @(Get-Partition -DiskNumber $disk.Number)) {
            $paths = @($partition.AccessPaths | Where-Object { $_ })
            $guids = @($paths | Where-Object {
                $_ -match '\A\\\\\?\\Volume\{[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\}\\\z'
            })
            if (-not $guids.Count) { continue }
            if ($guids.Count -ne 1) { throw 'Unexpected ambiguous partition volume GUID.' }
            $guid = $guids[0]
            $linked = @(Get-Volume -Partition $partition)
            $win32 = @($win32Volumes | Where-Object { $_.DeviceID -eq $guid })
            if ($linked.Count -ne 1 -or $linked[0].UniqueId -ne $guid -or
                $win32.Count -ne 1 -or $null -eq $win32[0].SerialNumber) {
                throw 'Volume providers did not agree on the partition association.'
            }
            [ordered]@{
                disk_number = [int]$disk.Number
                partition_number = [int]$partition.PartitionNumber
                partition_access_paths = @($paths)
                guid = $guid
                serial = ('{0:x8}' -f [uint32]$win32[0].SerialNumber)
                filesystem = [string]$linked[0].FileSystem
                label = [string]$linked[0].FileSystemLabel
                cluster_bytes = [int]$linked[0].AllocationUnitSize
            }
        }
    })
}
[ordered]@{
    format = 'xavc-scratch-guest-v1'
    phase = $Phase
    nonce = $Nonce.ToLowerInvariant()
    guest_uuid = $product.UUID.ToLowerInvariant()
    network_operational = $false
    disks = $observed
    volumes = $volumeWitnesses
    write_authorized = $false
} | ConvertTo-Json -Depth 4
