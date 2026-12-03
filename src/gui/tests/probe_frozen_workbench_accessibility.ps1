# Test-only. Probes the frozen GUI or drives a write to a pinned VM scratch VHDX.
param(
    [Parameter(Mandatory = $true)][string]$Archive,
    [Parameter(Mandatory = $true)][ValidatePattern('^[a-f0-9]{64}$')][string]$ArchiveSha256,
    [Parameter(Mandatory = $true)][string]$Receipt,
    [ValidateSet('Probe', 'Temp', 'Direct')][string]$Mode = 'Probe',
    [string]$VolumeGuid,
    [string]$FixtureSha256,
    [string]$SourceSha256,
    [switch]$Detailed,
    [string]$StandardProof,
    [string]$StandardProofSha256,
    [switch]$CheckRefusals
)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

$root = Split-Path -Parent $Receipt
$program = Join-Path $root ('Program ' + [char]0x6D4B + [char]0x8BD5 + '-' +
    [IO.Path]::GetFileNameWithoutExtension($Receipt))
$result = [ordered]@{format = 'xavc-frozen-workbench-accessibility-v1'; checks_passed = $false; phase = 'package'}
$app = $null
function Ui([string]$Name) {
    [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($Name))
}
function Fingerprint([string]$File) {
    (Get-FileHash -LiteralPath $File -Algorithm SHA256).Hash.ToLowerInvariant()
}
function Program-Inventory {
    @(Get-ChildItem -LiteralPath $program -File -Recurse -Force | Sort-Object FullName |
        ForEach-Object { $_.FullName.Substring($program.Length) + ':' + (Fingerprint $_.FullName) })
}
function Assert-VirtualVolume {
    if ($StandardProof) {
        $prior = Get-Content -LiteralPath $StandardProof -Raw -Encoding UTF8 | ConvertFrom-Json
        $result.scratch_root_listable = $false
        try {
            $null = @(Get-ChildItem -LiteralPath 'Z:\' -Force)
            $result.scratch_root_listable = $true
        } catch { $result.scratch_root_error = $_.Exception.Message }
        $live = [XavcAccessibility]::Volume('Z:\')
        $disk = $prior.attached_before_format
        $vhd = $disk.BusType -eq 'File Backed Virtual' -and $disk.Size -eq 1GB
        $sata = $prior.PSObject.Properties['format'] -and $prior.format -ceq 'xavc-vmware-sata-proof-v1' -and
            $disk.BusType -eq 'SATA' -and $disk.Size -eq 1021MB -and $prior.slot -ceq 'sata0:2'
        if ((Fingerprint $StandardProof) -cne $StandardProofSha256 -or
            (-not $vhd -and -not $sata) -or $disk.IsBoot -or $disk.IsSystem -or
            $prior.volume.DriveLetter -ne 'Z' -or
            $prior.volume.Path -ne ('\\?\Volume{' + $VolumeGuid + '}\') -or
            $live.Path -ne $prior.volume.Path -or $live.FileSystem -ne 'exFAT' -or
            $live.Label -ne 'XAVCLAB128' -or $live.Cluster -ne 131072 -or
            @(Get-CimInstance Win32_LogicalDisk | Where-Object DeviceID -in 'F:','G:').Count) {
            throw 'The scratch target differs from the pinned administrator proof.'
        }
        if ($result.Contains('volume_serial') -and $result.volume_serial -ne $live.Serial) {
            throw 'The scratch volume serial changed.'
        }
        $result.volume_serial = $live.Serial
        return
    }
    $image = @(Get-DiskImage -ImagePath $fixtureImage | Get-Disk)
    $part = Get-Partition -DriveLetter Z
    $vol = Get-Volume -Partition $part
    if ($image.Count -ne 1 -or $image[0].BusType -ne 'File Backed Virtual' -or
        $image[0].IsBoot -or $image[0].IsSystem -or $image[0].IsReadOnly -or
        $image[0].Size -ne 1GB -or $image[0].Number -ne $part.DiskNumber -or
        $vol.Path -ne ('\\?\Volume{' + $VolumeGuid + '}\') -or $vol.FileSystem -ne 'exFAT' -or
        $vol.FileSystemLabel -ne 'XAVCLAB128' -or $vol.AllocationUnitSize -ne 131072 -or
        @(Get-Partition | Where-Object DriveLetter -in 'F','G').Count) {
        throw 'The target does not match the pinned VM-only scratch disk.'
    }
}
function Find-Control([IntPtr]$Window, [string]$Name, [int]$Role) {
    $controls = @([XavcAccessibility]::Read($Window).Nodes | Where-Object {
        $_.Name -ceq $Name -and $_.Role -eq $Role -and ($_.State -band 0x8000) -eq 0
    })
    if ($controls.Count -ne 1) { throw "Control not unique: $Name ($($controls.Count))" }
    $controls[0]
}
function Fill-Control([string]$Name, [string]$Value) {
    $field = Find-Control $hwnd (Ui $Name) 42
    $field.SetValue($Value)
    if ($field.Value() -cne $Value) { throw 'A form value failed to round trip.' }
}
function Choose-Combo([string]$Name, [int[]]$Keys) {
    if (-not (Find-Control $hwnd (Ui $Name) 46).Click($hwnd)) { throw 'Could not open combo.' }
    foreach ($k in @($Keys) + @(13)) {
        if (-not [XavcAccessibility]::Key($hwnd, $k)) { throw 'Could not select combo item.' }
    }
    Start-Sleep -Milliseconds 250
}
function Wait-Condition([scriptblock]$Check, [string]$Description, [int]$Seconds) {
    $deadline = [DateTime]::UtcNow.AddSeconds($Seconds)
    do {
        if ($app.HasExited) { throw "GUI exited while waiting: $Description" }
        if (& $Check) { return }
        Start-Sleep -Milliseconds 100
    } while ([DateTime]::UtcNow -lt $deadline)
    throw "Timed out: $Description"
}
function Answer-Dialog([string]$Title, [bool]$Yes) {
    $expectedTitle = Ui $Title
    Wait-Condition { [XavcAccessibility]::Window($app.Id, $expectedTitle) -ne [IntPtr]::Zero } 'expected Qt confirmation' 8
    $dialog = [XavcAccessibility]::Window($app.Id, $expectedTitle)
    $names = if ($Yes) { @('Yes', (Ui '5piv')) } else { @('No', (Ui '5ZCm')) }
    $buttons = @([XavcAccessibility]::Read($dialog).Nodes | Where-Object {
        $_.Role -eq 43 -and (($_.Name -replace '&','') -in $names)
    })
    if ($buttons.Count -ne 1) {
        $result.dialog = [XavcAccessibility]::Read($dialog).Nodes
        throw 'Cannot uniquely identify the expected confirmation button.'
    }
    if (-not $buttons[0].Click($dialog)) { throw 'Could not send input to the bound Qt dialog.' }
    Wait-Condition { [XavcAccessibility]::Window($app.Id, $expectedTitle) -eq [IntPtr]::Zero } 'confirmation to close' 8
}
try {
    if (-not [IO.Path]::IsPathRooted($Archive) -or -not [IO.Path]::IsPathRooted($Receipt) -or
        (Test-Path -LiteralPath $program) -or (Test-Path -LiteralPath $Receipt) -or
        (Get-FileHash -LiteralPath $Archive -Algorithm SHA256).Hash -ne $ArchiveSha256) {
        throw 'Use an independently pinned archive and a new local test directory.'
    }
    $result.archive_sha256 = $ArchiveSha256
    Add-Type -AssemblyName System.IO.Compression.FileSystem,Accessibility,UIAutomationClient,UIAutomationTypes
    [IO.Compression.ZipFile]::ExtractToDirectory($Archive, $program)
    $exe = Join-Path $program 'XAVCWriter\XAVCWriter.exe'
    $result.exe_sha256 = (Get-FileHash -LiteralPath $exe -Algorithm SHA256).Hash.ToLowerInvariant()
    $result.session = [Diagnostics.Process]::GetCurrentProcess().SessionId
    $result.interactive = [Environment]::UserInteractive
    $result.elevated = [Security.Principal.WindowsPrincipal]::new(
        [Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
            [Security.Principal.WindowsBuiltInRole]::Administrator)
    if ($StandardProof) {
        $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
        $groups = @(& "$env:WINDIR\System32\whoami.exe" /groups /fo csv /nh)
        $result.identity_sid = $identity.User.Value
        $result.medium_integrity = [bool]($groups -match '"S-1-16-8192"')
        $result.administrators_group = [bool]($groups -match '"S-1-5-32-544"')
        $result.profile = [Environment]::GetFolderPath('LocalApplicationData')
        $result.environment_local_app_data = $env:LOCALAPPDATA
        $result.temp = $env:TEMP
        $result.external_tools = @(Get-Command python.exe,pythonw.exe,ffmpeg.exe,ffprobe.exe,qmake.exe `
            -CommandType Application -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Name -Unique)
        if ($result.elevated -or -not $result.medium_integrity -or $result.administrators_group -or
            $result.profile -notlike "$env:USERPROFILE\*" -or $result.profile -like '*systemprofile*' -or
            $result.profile -ne $env:LOCALAPPDATA) {
            throw 'Expected a loaded profile and a medium-integrity token without Administrators membership.'
        }
        $initialInventory = Program-Inventory
        & "$env:WINDIR\System32\icacls.exe" $program '/deny' ('*' + $identity.User.Value + ':(OI)(CI)(WD,AD,WEA,WA,DE,DC)') | Out-Null
        if ($LASTEXITCODE -ne 0) { throw 'Unable to protect the program extraction.' }
        try {
            $stream = [IO.File]::Open($exe, 'Open', 'Write', 'ReadWrite')
            $stream.Dispose()
            throw 'Program executable was not write-denied.'
        } catch [UnauthorizedAccessException] {}
        try {
            $stream = [IO.File]::Open((Join-Path $program 'must-not-create'), 'CreateNew', 'Write', 'ReadWrite')
            $stream.Dispose()
            throw 'Program directory was not write-denied.'
        } catch [UnauthorizedAccessException] {}
        $result.program_write_denied = $true
    }
    $result.other_interfaces_up = @([Net.NetworkInformation.NetworkInterface]::GetAllNetworkInterfaces() |
        Where-Object { $_.OperationalStatus -eq 'Up' -and $_.NetworkInterfaceType -ne 'Loopback' }).Count
    $result.scale_override = $false
    Remove-Item Env:\QT_QPA_PLATFORM,Env:\QT_SCALE_FACTOR,Env:\QT_PLUGIN_PATH,Env:\QT_QPA_PLATFORM_PLUGIN_PATH `
        -ErrorAction SilentlyContinue
    $env:PATH = "$([Environment]::SystemDirectory);$env:WINDIR"
    Add-Type -ReferencedAssemblies 'Accessibility' -TypeDefinition @'
using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;
using System.Text;
using Accessibility;

public static class XavcAccessibility {
    [DllImport("oleacc.dll")]
    static extern int AccessibleObjectFromWindow(IntPtr w, uint id, ref Guid iid,
        [MarshalAs(UnmanagedType.Interface)] out IAccessible accessible);
    [DllImport("oleacc.dll")]
    static extern int AccessibleChildren(IAccessible parent, int start, int count,
        [Out, MarshalAs(UnmanagedType.LPArray, SizeParamIndex=2)] object[] children, out int obtained);
    [StructLayout(LayoutKind.Sequential)]
    struct Point { public int X, Y; }
    [DllImport("user32.dll")]
    static extern bool ScreenToClient(IntPtr w, ref Point p);
    [DllImport("user32.dll", SetLastError=true)]
    static extern bool PostMessage(IntPtr w, uint message, IntPtr wparam, IntPtr lparam);
    delegate bool WindowCallback(IntPtr hwnd, IntPtr arg);
    [DllImport("user32.dll")]
    static extern bool EnumWindows(WindowCallback visit, IntPtr arg);
    [DllImport("user32.dll")]
    static extern uint GetWindowThreadProcessId(IntPtr hwnd, out int pid);
    [DllImport("user32.dll", CharSet=CharSet.Unicode)]
    static extern int GetWindowText(IntPtr hwnd, StringBuilder text, int count);
    [DllImport("kernel32.dll", CharSet=CharSet.Unicode, SetLastError=true)]
    static extern bool GetVolumeNameForVolumeMountPoint(string root, StringBuilder path, uint cap);
    [DllImport("kernel32.dll", CharSet=CharSet.Unicode, SetLastError=true)]
    static extern bool GetVolumeInformation(string root, StringBuilder label, uint labelSize,
        out uint serial, out uint maximumComponent, out uint flags, StringBuilder fs, uint fsSize);
    [DllImport("kernel32.dll", CharSet=CharSet.Unicode, SetLastError=true)]
    static extern bool GetDiskFreeSpace(string root, out uint sectors, out uint bytes, out uint free, out uint total);
    [DllImport("kernel32.dll", CharSet=CharSet.Unicode, SetLastError=true)]
    static extern uint GetLongPathName(string path, StringBuilder name, uint cap);
    public static string LongPath(string path) {
        var name = new StringBuilder(32768);
        uint n = GetLongPathName(path, name, (uint)name.Capacity);
        if (n == 0 || n >= name.Capacity) throw new InvalidOperationException("Cannot resolve temp directory");
        return name.ToString();
    }
    public sealed class VolumeInfo {
        public string Path, FileSystem, Label;
        public uint Cluster, Serial;
    }
    public static VolumeInfo Volume(string root) {
        var name = new StringBuilder(64);
        var label = new StringBuilder(256);
        var fs = new StringBuilder(64);
        uint serial, max, flags, sectors, bytes, free, total;
        if (!GetVolumeNameForVolumeMountPoint(root, name, (uint)name.Capacity))
            throw new InvalidOperationException("GetVolumeNameForVolumeMountPoint " + root + ": Win32 " + Marshal.GetLastWin32Error());
        if (!GetVolumeInformation(root, label, (uint)label.Capacity, out serial, out max, out flags, fs, (uint)fs.Capacity))
            throw new InvalidOperationException("GetVolumeInformation " + root + ": Win32 " + Marshal.GetLastWin32Error());
        if (!GetDiskFreeSpace(root, out sectors, out bytes, out free, out total))
            throw new InvalidOperationException("GetDiskFreeSpace " + root + ": Win32 " + Marshal.GetLastWin32Error());
        return new VolumeInfo {Path=name.ToString(), FileSystem=fs.ToString(), Label=label.ToString(),
            Cluster=sectors*bytes, Serial=serial};
    }
    public static IntPtr Window(int pid, string title) {
        IntPtr found = IntPtr.Zero;
        EnumWindows((w, unused) => {
            int owner;
            GetWindowThreadProcessId(w, out owner);
            if (pid != owner) return true;
            var text = new StringBuilder(512);
            GetWindowText(w, text, text.Capacity);
            if (text.ToString() != title) return true;
            found = w;
            return false;
        }, IntPtr.Zero);
        return found;
    }
    public static bool Key(IntPtr hwnd, int key) {
        return PostMessage(hwnd, 0x100, new IntPtr(key), new IntPtr(1)) &&
            PostMessage(hwnd, 0x101, new IntPtr(key), new IntPtr(unchecked((int)0xc0000001)));
    }
    public static bool Close(IntPtr hwnd) {
        return PostMessage(hwnd, 0x10, IntPtr.Zero, IntPtr.Zero);
    }
    static bool Click(IntPtr hwnd, IAccessible node, int id) {
        int left, top, width, height;
        node.accLocation(out left, out top, out width, out height, id);
        if (width < 1 || height < 1) return false;
        var p = new Point { X=left+width/2, Y=top+height/2 };
        if (!ScreenToClient(hwnd, ref p) || p.X < 0 || p.Y < 0) return false;
        var position = new IntPtr((p.Y << 16) | (p.X & 0xffff));
        return PostMessage(hwnd, 0x0201, new IntPtr(1), position) &&
            PostMessage(hwnd, 0x0202, IntPtr.Zero, position);
    }
    public class Entry {
        public string Name;
        public int Role;
        public int State;
        internal IAccessible Node;
        internal int Id;
        public string Value() {
            return Node.get_accValue(Id);
        }
        public void SetValue(string value) {
            Node.set_accValue(Id, value);
        }
        public void Invoke() {
            Node.accDoDefaultAction(Id);
        }
        public bool Click(IntPtr hwnd) {
            return XavcAccessibility.Click(hwnd, Node, Id);
        }
    }
    static int ReadInt(Func<object> f) {
        try { return Convert.ToInt32(f()); } catch (Exception) { return -1; }
    }
    static string Name(IAccessible node, int id) {
        try { return node.get_accName(id); } catch (Exception) { return null; }
    }
    public sealed class Tree {
        public List<Entry> Nodes = new List<Entry>();
        private IAccessible lastTab;
        private int lastTabId;
        internal void Walk(IAccessible parent, int id, int depth) {
            if (depth > 24 || Nodes.Count >= 400) return;
            int role = ReadInt(() => parent.get_accRole(id));
            Nodes.Add(new Entry { Name=Name(parent,id), Role=role,
                State=ReadInt(() => parent.get_accState(id)), Node=parent, Id=id });
            if (role == 0x25) { lastTab = parent; lastTabId = id; }
            if (id != 0 || parent.accChildCount == 0) return;
            var children = new object[Math.Min(parent.accChildCount, 200)];
            int count;
            if (AccessibleChildren(parent, 0, children.Length, children, out count) < 0) return;
            for (int i = 0; i < count; ++i) {
                if (children[i] is IAccessible) Walk((IAccessible)children[i], 0, depth+1);
                else if (children[i] is int) Walk(parent, (int)children[i], depth+1);
            }
        }
        public bool ClickLastTab(IntPtr hwnd) {
            if (lastTab == null) return false;
            return Click(hwnd, lastTab, lastTabId);
        }
    }
    public static Tree Read(IntPtr hwnd) {
        Guid iid = new Guid("618736e0-3c3d-11cf-810c-00aa00389b71");
        IAccessible node;
        int hr = AccessibleObjectFromWindow(hwnd, unchecked((uint)-4), ref iid, out node);
        if (hr < 0) Marshal.ThrowExceptionForHR(hr);
        var tree = new Tree();
        if (node != null) tree.Walk(node, 0, 0);
        return tree;
    }
}
'@
    if ($StandardProof) {
        $result.resolved_temp = [XavcAccessibility]::LongPath($env:TEMP)
        $profileDisk = [IO.DriveInfo]::new([IO.Path]::GetPathRoot($result.profile))
        if ($result.resolved_temp -notlike "$env:USERPROFILE\*" -or
            $profileDisk.DriveType -ne 'Fixed' -or $profileDisk.DriveFormat -ne 'NTFS') {
            throw 'Expected local NTFS scratch paths in the loaded standard profile.'
        }
    }
    $si = [Diagnostics.ProcessStartInfo]::new($exe)
    $si.WorkingDirectory = $root
    $si.UseShellExecute = $false
    $si.CreateNoWindow = $true
    $result.phase = 'native_window'
    $app = [Diagnostics.Process]::Start($si)
    $deadline = [DateTime]::UtcNow.AddSeconds(15)
    do {
        Start-Sleep -Milliseconds 100
        $app.Refresh()
        $hwnd = $app.MainWindowHandle
        if ($app.HasExited) { throw 'Frozen GUI exited before a native window was available.' }
    } while ($hwnd -eq [IntPtr]::Zero -and [DateTime]::UtcNow -lt $deadline)
    if ($hwnd -eq [IntPtr]::Zero) { throw 'No native GUI window was located.' }
    $result.native_window = $true
    if ($StandardProof) {
        $process = Get-CimInstance Win32_Process -Filter "ProcessId = $($app.Id)"
        $owner = Invoke-CimMethod -InputObject $process -MethodName GetOwnerSid
        $result.exe_owner_sid = $owner.Sid
        if ($owner.ReturnValue -ne 0 -or $owner.Sid -ne $identity.User.Value -or
            $process.SessionId -ne $result.session) { throw 'GUI owner or session differs from the standard runner.' }
    }
    $ui = [Windows.Automation.AutomationElement]::FromHandle($hwnd)
    $result.uia_descendants = $ui.FindAll([Windows.Automation.TreeScope]::Descendants,
        [Windows.Automation.Condition]::TrueCondition).Count
    $tree = [XavcAccessibility]::Read($hwnd)
    $result.before = $tree.Nodes
    $result.selected_last_tab = $tree.ClickLastTab($hwnd)
    if (-not $result.selected_last_tab) { throw 'MSAA did not expose an actionable tab.' }
    Start-Sleep -Milliseconds 150
    $after = [XavcAccessibility]::Read($hwnd)
    $result.after = $after.Nodes
    # Three named edit controls form the minimum entry point for a future driver.
    $result.named_text_fields = @($after.Nodes | Where-Object { $_.Role -eq 0x2a -and $_.Name }).Count
    if ($result.named_text_fields -lt 3) { throw 'The writer form is not available through MSAA.' }
    $inputName = -join ([char[]]@(0x8F93, 0x5165, 0x89C6, 0x9891))
    $inputField = @($after.Nodes | Where-Object { $_.Role -eq 0x2a -and $_.Name -ceq $inputName })
    if ($inputField.Count -ne 1) { throw 'The input field cannot be uniquely resolved.' }
    $probeValue = Join-Path $root 'missing-probe-input.mov'
    $inputField[0].SetValue($probeValue)
    $result.input_value_roundtrip = $inputField[0].Value() -ceq $probeValue
    if (-not $result.input_value_roundtrip) { throw 'The input value did not round trip.' }
    if ($Mode -ne 'Probe') {
        $result.phase = 'fixture_preflight'
        $result.mode = $Mode
        $fixtureImage = Join-Path $root 'transfer-fixture.vhdx'
        $source = Join-Path $root 'input.mov'
        $layout = if ($Mode -eq 'Direct') { 'M4ROOT' } else { 'PRIVATE\M4ROOT' }
        $seed = Join-Path $root $(if ($Mode -eq 'Direct') { 'seed-cf.zip' } else { 'seed-sd.zip' })
        if ($result.other_interfaces_up -ne 0 -or $VolumeGuid -notmatch '^[0-9a-f-]{36}$' -or
            $FixtureSha256 -notmatch '^[a-f0-9]{64}$' -or $SourceSha256 -notmatch '^[a-f0-9]{64}$') {
            throw 'Invalid scratch fixture identity or environment.'
        }
        if ((Fingerprint $seed) -cne $FixtureSha256) { throw 'The seed archive hash did not match.' }
        if ((Fingerprint $source) -cne $SourceSha256) { throw 'The video fixture hash did not match.' }
        Assert-VirtualVolume
        if (@(Get-ChildItem -LiteralPath 'Z:\' -Force | Where-Object Name -ne 'System Volume Information').Count) {
            throw 'Scratch volume is not empty.'
        }
        $db = 'Z:\PRIVATE\DATABASE\DATABASE.BIN'
        $xml = "Z:\$layout\MEDIAPRO.XML"
        $mxf = "Z:\$layout\CLIP\C0001.MXF"
        $local = [Environment]::GetFolderPath('LocalApplicationData')
        $jobs = Join-Path $local 'XAVCWriter\jobs'
        $journalHome = Join-Path $local 'XAVCWriter\card-writes'
        $priorJobs = @(Get-ChildItem -LiteralPath $jobs -Directory -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Name)
        $priorLogs = @(Get-ChildItem -LiteralPath $journalHome -Filter 'transfer-*.jsonl' -File -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Name)
        Fill-Control '55uu5qCH5Y2h55uu5b2V' 'Z:\'
        $inputField[0].SetValue($source)
        if ($inputField[0].Value() -cne $source) { throw 'Source path could not be set.' }
        if ($Detailed) {
            $checkbox = Ui '5L+d5a2Y5pys5Zyw57yW5b2V6aqM6K+B5oql5ZGK77yI5YaZ5YWl5qC45a+56YCa6L+H5ZCO55Sf5oiQIEpTT07vvIk='
            $control = Find-Control $hwnd $checkbox 44
            if (($control.State -band 0x10) -eq 0) { $control.Invoke() }
            Wait-Condition { ((Find-Control $hwnd $checkbox 44).State -band 0x10) -ne 0 } 'detail checkbox' 5
        }
        if ($Mode -eq 'Temp') {
            $selected = Join-Path $root 'selected-temp'
            New-Item -Path $selected -ItemType Directory | Out-Null
            Fill-Control '6Ieq5a6a5LmJ5Li05pe255uu5b2V' $selected
            $prepare = Find-Control $hwnd (Ui '5byA5aeL6L2s56CB5LiO5qCh6aqM') 43
        } else {
            Choose-Combo '5pqC5a2Y5L2N572u' @(40)
            $label = Ui '5Zyo5Y2h5LiK6L2s56CB5pqC5a2Y5bm25qCh6aqM4oCm'
            $prepare = Find-Control $hwnd $label 43
        }
        if ($CheckRefusals) {
            if ($Mode -ne 'Direct') { throw 'The uninitialized control requires direct preparation.' }
            $result.phase = 'uninitialized_control'
            $prepare.Invoke()
            Answer-Dialog '56Gu6K6k5ZCR5a2Y5YKo5Y2h5YaZ5YWl5pqC5a2Y5YCZ6YCJ' $true
            $issues = Ui '5qCh6aqM5LiO5o+Q56S66K6w5b2V'
            Wait-Condition { (Find-Control $hwnd $issues 42).Value() -match 'Initialize the card in the camera first' } 'camera initialization refusal' 12
            if (@(Get-ChildItem -LiteralPath 'Z:\' -Force | Where-Object Name -ne 'System Volume Information').Count -or
                @(Get-ChildItem -LiteralPath $jobs -Directory -ErrorAction SilentlyContinue | Where-Object Name -notin $priorJobs).Count -or
                @(Get-ChildItem -LiteralPath $journalHome -File -ErrorAction SilentlyContinue).Count) {
                throw 'Uninitialized control unexpectedly created files or a job.'
            }
            $result.uninitialized_refusal = (Find-Control $hwnd $issues 42).Value()
        }
        Assert-VirtualVolume
        [IO.Compression.ZipFile]::ExtractToDirectory($seed, 'Z:\')
        $result.before_hashes = @((Fingerprint $db), (Fingerprint $xml))
        $result.mxf = Fingerprint $mxf
        if ($CheckRefusals) {
            $inputField[0].SetValue($mxf)
            $mxfButton = Find-Control $hwnd $label 43
            if (($mxfButton.State -band 1) -eq 0) { throw 'MXF input did not disable preparation.' }
            $result.mxf_input_blocked = $true
            $inputField[0].SetValue($source)
        }
        if ($Mode -eq 'Direct') {
            $prepare = Find-Control $hwnd $label 43
            $prepare.Invoke()
            Answer-Dialog '56Gu6K6k5ZCR5a2Y5YKo5Y2h5YaZ5YWl5pqC5a2Y5YCZ6YCJ' $false
            if (@(Get-ChildItem -LiteralPath 'Z:\' -Force -Filter '.xavc-ingest-*').Count) {
                throw 'Declining preparation created a stage.'
            }
        }
        Assert-VirtualVolume
        $result.phase = 'prepare'
        $prepare.Invoke()
        if ($Mode -eq 'Direct') { Answer-Dialog '56Gu6K6k5ZCR5a2Y5YKo5Y2h5YaZ5YWl5pqC5a2Y5YCZ6YCJ' $true }
        $commitName = Ui '5YaZ5YWl5a2Y5YKo5Y2h4oCm'
        Wait-Condition { ((Find-Control $hwnd $commitName 43).State -band 1) -eq 0 } 'verified preparation' 90
        $newJobs = @(Get-ChildItem -LiteralPath $jobs -Directory | Where-Object Name -notin $priorJobs)
        if ($newJobs.Count -ne 1 -or (Fingerprint $db) -cne $result.before_hashes[0] -or
            (Fingerprint $xml) -cne $result.before_hashes[1]) { throw 'Unexpected changes before final confirmation.' }
        $prep = Get-Content -LiteralPath (Join-Path $newJobs[0].FullName 'report.json') -Raw -Encoding UTF8 | ConvertFrom-Json
        $result.preparation = $prep
        $destination = if ($Mode -eq 'Direct') { 'card' } else { 'temp' }
        if ($prep.status -cne 'transfer_ready' -or $prep.destination -cne $destination) {
            throw 'The GUI did not use the selected preparation route.'
        }
        if ($Mode -eq 'Temp' -and (Split-Path -Parent $prep.asset_dir) -ne $selected) {
            throw 'The selected local temporary directory was not used.'
        }
        (Find-Control $hwnd $commitName 43).Invoke()
        Answer-Dialog '56Gu6K6k5YaZ5YWl5a2Y5YKo5Y2h' $false
        if (@(Get-ChildItem -LiteralPath $journalHome -Filter 'transfer-*.jsonl' -ErrorAction SilentlyContinue |
            Where-Object Name -notin $priorLogs).Count) { throw 'Declining commit created a journal.' }
        New-Item -Path 'Z:\C0002.JPG' -ItemType File | Out-Null
        Assert-VirtualVolume
        $result.phase = 'commit'
        (Find-Control $hwnd $commitName 43).Invoke()
        Answer-Dialog '56Gu6K6k5YaZ5YWl5a2Y5YKo5Y2h' $true
        $journal = $null
        Wait-Condition {
            $candidate = @(Get-ChildItem -LiteralPath $journalHome -Filter 'transfer-*.jsonl' -File -ErrorAction SilentlyContinue |
                           Where-Object Name -notin $priorLogs)
            $candidate.Count -eq 1 -and [bool](Select-String -LiteralPath $candidate[0].FullName -Quiet -Pattern '"event": "complete"')
        } 'committed journal' 90
        $journal = @(Get-ChildItem -LiteralPath $journalHome -Filter 'transfer-*.jsonl' -File | Where-Object Name -notin $priorLogs)[0]
        $records = @(Get-Content -LiteralPath $journal.FullName -Encoding UTF8 | ForEach-Object { $_ | ConvertFrom-Json })
        $expectedEvents = 'intent,catalog-read,stage-owned,place,placed,place,placed,place,placed,backup,backed-up,backup,backed-up,replace,replaced,replace,replaced,complete'
        if (($records.event -join ',') -cne $expectedEvents -or $records[-1].clip -cne 'C0003') {
            throw 'Transfer event sequence or late allocation disagrees.'
        }
        $result.journal = $records
        if ([bool]$records[0].direct -ne ($Mode -eq 'Direct') -or
            ($records[2].path -ceq $records[0].asset_stage) -ne ($Mode -eq 'Direct')) {
            throw 'Journal stage does not match the requested route.'
        }
        $result.after_hashes = @((Fingerprint $db), (Fingerprint $xml))
        if ($result.after_hashes[0] -ceq $result.before_hashes[0] -or $result.after_hashes[1] -ceq $result.before_hashes[1] -or
            (Fingerprint $mxf) -cne $result.mxf) { throw 'Catalog or MXF verification failed.' }
        $backups = @($records | Where-Object event -eq 'backup')
        if ((Fingerprint $backups[0].path) -cne $result.before_hashes[0] -or
            (Fingerprint $backups[1].path) -cne $result.before_hashes[1]) { throw 'Backup hashes do not match the original catalogs.' }
        $placements = @($records | Where-Object event -eq 'place')
        for ($i = 0; $i -lt $placements.Count; $i++) {
            $name = Join-Path 'Z:\' $placements[$i].target
            if ((Fingerprint $name) -cne $placements[$i].fingerprint[1]) { throw 'Placement hash mismatch.' }
        }
        Wait-Condition { (-not @(Get-ChildItem -LiteralPath 'Z:\' -Force -Filter '.xavc-ingest-*').Count) -and
                         (-not @(Get-ChildItem -LiteralPath $journalHome -Filter '*.pending').Count) } 'stage and claim cleanup' 10
        $catalogReport = Join-Path $journal.DirectoryName ($journal.BaseName + '-catalog.json')
        if ($Detailed) {
            Wait-Condition { Test-Path -LiteralPath $catalogReport -PathType Leaf } 'catalog report export' 10
            $detail = Get-Content -LiteralPath $catalogReport -Raw -Encoding UTF8 | ConvertFrom-Json
            if ($detail.status -cne 'verified' -or $detail.clip -cne 'C0003' -or
                $detail.verification_scope -cne 'same_mount_host_readback' -or $detail.camera_playback -cne 'untested' -or
                (($detail.catalog.before_sha256 -join ',') -cne ($result.before_hashes -join ',')) -or
                (($detail.catalog.after_sha256 -join ',') -cne ($result.after_hashes -join ','))) {
                throw 'The local catalog report does not match independently observed state.'
            }
            $result.catalog_report = $detail
            $reportLabel = Ui '57yW5b2V6aqM6K+B5oql5ZGK6Lev5b6E'
            Wait-Condition {
                try { (Find-Control $hwnd $reportLabel 42).Value() -ieq $catalogReport } catch { $false }
            } 'catalog report path in the GUI' 10
            $result.gui_catalog_report = $catalogReport
        } elseif (Test-Path -LiteralPath $catalogReport) {
            throw 'Optional report was generated without being requested.'
        }
        $result.closed_normally = [XavcAccessibility]::Close($hwnd) -and $app.WaitForExit(5000)
        if (-not $result.closed_normally) { throw 'Workbench did not close normally after commit.' }
    }
    if ($StandardProof) {
        $finalInventory = Program-Inventory
        if (@(Compare-Object $initialInventory $finalInventory -CaseSensitive).Count) {
            throw 'The protected program tree changed.'
        }
        $result.unchanged_program_files = $finalInventory.Count
    }
    $result.phase = 'complete'
    $result.checks_passed = $true
} catch {
    $result.error = $_.Exception.Message
} finally {
    if ($null -ne $app) {
        if (-not $app.HasExited) { $app.Kill(); $null = $app.WaitForExit(5000) }
        $app.Dispose()
    }
    $result | ConvertTo-Json -Depth 5 | Out-File -LiteralPath $Receipt -Encoding UTF8 -NoClobber
}
if (-not $result.checks_passed) { exit 1 }
