# Clean Windows Engineering Package Control

This test kit is separate from the application ZIP. Do not connect camera
cards to the guest. The native observer and PowerShell runner are test tools;
neither is a runtime dependency of XAVC Writer or a card writer.

## Build the observer

On the development machine, from `src/gui` with a Windows x64 MinGW-w64
toolchain:

```powershell
g++.exe -std=c++17 -O2 -Wall -Wextra -Werror -municode -mwindows -static '-Wl,--nxcompat,--dynamicbase' -o ObserveXavcWindows.exe tests/observe_guest_windows.cpp -luser32
objdump.exe -p ObserveXavcWindows.exe
```

Record the observer and both ZIP SHA-256 values in the host evidence
before transferring either file. Do not obtain the expected digests by
hashing an untrusted copy. The built observer is AMD64 and uses the GUI
subsystem. The recorded build imports only `KERNEL32.dll`, `msvcrt.dll`
and `USER32.dll`.

## Guest run

Use a clean x64 Windows guest with a locally provisioned standard user,
no network device or host sharing, and a read-only optical transfer. Check
the guest's installed-software baseline before testing; not finding a tool
on `PATH` does not prove it is uninstalled. Record the Windows build and the
default terminal provider separately. Run in Windows PowerShell 5.1 when
local policy permits the test script; don't change the policy for the test.

Keep two kinds of baseline evidence before extracting the ZIP:

- On the host, retain the final powered-off VM configuration showing
  no NIC, USB, host shares, integration channels or physical disk
  mappings; reread it after the VM manager has serialized its defaults.
  The runner only checks for active non-loopback interfaces.
- In the guest, record the installation image and Windows edition/build,
  any setup or post-install packages, and the installed-app inventory
  before first use. Note VC++ redistributable versions separately, and
  any non-PATH tools or unpacked runtimes. The install provenance and
  baseline together matter; a package inventory alone cannot rule out
  unpacked copies. Capture this under the test account without installing
  Python, Qt, FFmpeg, VMware Tools, or a runtime to make a failing test pass.

```powershell
$kit = 'D:\'
$observer = Join-Path $kit 'ObserveXavcWindows.exe'
$runner = Join-Path $kit 'run_clean_windows_preview.ps1'
& $runner -Edition Preview -Archive (Join-Path $kit 'XAVC-S-Writer-offline-preview-win64-r21.zip') -ArchiveSha256 '<pinned preview SHA-256>' -Observer $observer -ObserverSha256 '<pinned observer SHA-256>'
& $runner -Edition Writer -Archive (Join-Path $kit 'XAVC-S-Writer-engineering-writer-win64-r21.zip') -ArchiveSha256 '<pinned writer SHA-256>' -Observer $observer -ObserverSha256 '<pinned observer SHA-256>'
```

Use the drive assigned to the transfer ISO, not an actual storage card.
The runner checks both frozen edition self-test exits against the expected
edition after protecting the program files. Both editions are exercised
with no target card and neither test performs a physical write.
The script prints the path of `acceptance.json`. Retain that report and its
associated `windows-observation.tsv`. The script puts program files in a
new Unicode directory under local app data, tests that changes and new
file creation are denied there, and compares the entire extracted tree
after the run. The application can still use its ordinary local jobs
directory. Do not run another copy of XAVC Writer concurrently under
the same user. Retain the two job reports referenced by name and digest
in `acceptance.json`. `-DevelopmentHostControl` is only for calibration
and can never produce a `candidate-clean-guest` result. A successful
guest run still requires review of its independently recorded baseline.

## Pinned r22 writer control

Use `r22-engineering-writer-control.iso` only after the clean guest is
installed. Power off the guest, exchange the installation ISO for the
transfer ISO, and recheck that the VM has no NIC, USB, shared folder,
physical-disk mapping, or additional disk. On the host, the ISO SHA-256
is `95fbc65e862f97a690e0edd4a3ac5afa895413cc6803cb55323ab05001bac98e`.
Set `$kit` to the guest's observed optical drive. From the standard
account, verify the runner against the host pin before running it:

```powershell
$runner = Join-Path $kit 'run_clean_windows_preview.ps1'
$runnerPin = '3419c8be51e249a38f987ec4890d08347b3e031de8f7722812693e06ca95ed04'
if ((Get-FileHash -LiteralPath $runner -Algorithm SHA256).Hash -ne $runnerPin) {
    throw 'Unexpected acceptance runner'
}
$parameters = @{
    Edition = 'Writer'
    Archive = Join-Path $kit 'XAVC-S-Writer-engineering-writer-win64-r22.zip'
    ArchiveSha256 = '5fe6175f996aacc888f12778348c6152a89138db24716bf1e661c46efeeae271'
    Observer = Join-Path $kit 'ObserveXavcWindows.exe'
    ObserverSha256 = 'c4f8ab7dec73c82047af50d7b088d80eea3083fc8ed6c05b50f6a3ecac0329cc'
}
& $runner @parameters
```

## Observation Coverage

The observer loads the GUI self-test baseline, the normal transcode test,
and deliberately failing FFmpeg/ffprobe tests. Fast and slow positive
controls run before and after, and must expose a console on the same
never-activated private desktop. A process receives its job before it
starts running; expired jobs are killed on close. Rows tagged `case` in
the TSV carry label, exit status, process count, duration in milliseconds,
unknown-window count, parent PID, and console observation span.
In `window` rows the channel bits are `1` for show event and `2` for poll.

A pass is for these scripted paths and that Windows/terminal setup only.
It does not qualify an interactive click-through, Windows Terminal brokering
outside the private desktop, physical cross-monitor scaling, exFAT
replacement, an actual write from the packaged app, camera behavior, or
release readiness. It verifies the frozen edition declaration, not the
writer's full interactive transaction.
