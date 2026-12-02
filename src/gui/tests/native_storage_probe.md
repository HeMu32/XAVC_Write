# Native Storage Probe

This is a separate test program, not a card writer or a release dependency.
It uses synthetic `.bin` fixtures and contains no formatting, partition,
mount, disk-discovery, or raw-device code. It never deletes fixtures. Its
exit status means measurement completed, not that replacement succeeded.
Every report ends with `write_authorized` set to zero.

## Build and host control

From `src/gui`, with Windows x64 MinGW-w64:

```powershell
g++.exe -std=c++17 -O2 -Wall -Wextra -Werror -municode -static '-Wl,--nxcompat,--dynamicbase' -o ObserveXavcStorage.exe tests/observe_storage_replacement.cpp -lbcrypt -ladvapi32
.\ObserveXavcStorage.exe --host-ntfs-control > ntfs-control.tsv
```

Use a non-elevated token. The host mode has no path arguments. It selects the
OS NTFS volume, then creates a uniquely named child of Windows' `Temp`,
ignoring `TEMP` and `TMP`. It leaves the synthetic fixture for inspection.
The six replacement cases record same-directory, cross-directory with
multi-cluster payloads, denied delete-sharing, held target, held stage,
and a skipped call when the backup name is already taken. Directory and
file observations are captured before and after. The name-reuse case
recreates a name with identical bytes while preserving the old object at a
different name. It does not test reuse following deletion.

On the analyst machine (not required in the guest):

```powershell
python tests/native_storage_evidence.py .\ntfs-control.tsv
```

## Prerequisites for a guest observation

These commands are only for the separately authorized disposable VMware
guest. Before creating a marker or running the probe, independently prove
that the exact selected volume belongs to a newly created file-backed
scratch disk. Retain the host disk creation identity, VM backing-path and
controller evidence, and guest correlation against its pre-attachment disk
list. Exclude passthrough, physical media, host shares, and all real cards.
The tool checks BIOS identity, non-elevation and standard-account token
membership, volume GUID and serial, filesystem label `XAVCLAB`, and 128 KiB
clusters. These checks cannot prove virtual backing or absence of
passthrough. A fixed-drive flag is not provenance. See the separate
[attachment evidence protocol](scratch_attachment_probe.md) before
collecting any guest volume data.

A provisioner operating on that verified scratch volume, not this probe,
places a read-only `XAVC-SYNTHETIC-LAB.tag` at the root, with exactly the
following ASCII lines (LF terminators, no BOM). Retain the generated nonce
independently; do not use the marker as the source of the expected nonce.

```text
XAVC-SYNTHETIC-EXFAT-LAB/1
nonce=<32 lowercase hex digits>
serial=<8 lowercase hex digits>
```

Run `--guest-run <volume-guid-root> <serial> <nonce>` once as a standard
user. A GUID root includes a trailing backslash and is not a drive letter.
Send stdout to the guest's local NTFS filesystem. Reopen mode does not
create files, call replacement or write probe logs at the target. After an
independently witnessed dismount or detach and reattach, revalidate backing
and volume binding before invoking `--guest-reopen <volume-guid-root>
<serial> <nonce>`. Use the independently recorded values, not a scan for
markers. The reopened report includes the raw volume flags whether the
volume itself was mounted read-only or writable.

Compare on the analyst machine using `native_storage_evidence.py RUN.tsv
--reopened REOPEN.tsv`. The parser does not open any reported target path,
preserves Win32 errors, and does not substitute SHA-256 or Python metadata
for a native ID. It cannot attest a remount. A native return code does not
determine which file objects or bytes remain.

The host control and synthetic input tests do not qualify any native exFAT
behavior, storage fault or power-loss durability, camera acceptance, or real
card writing. There is no fallback primitive or real-card write permission
in this program.
