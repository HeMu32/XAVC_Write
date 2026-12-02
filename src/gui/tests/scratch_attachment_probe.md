# Scratch Disk Attachment Evidence

The test tools here do not attach, initialize, format, or write to a volume.
The separately created 1021 MiB `scratch.vmdk` is an unattached backing
file, not an exFAT volume. Keep the application ZIP and release writer
separate from this laboratory.

## Retain the host witnesses

Use a newly created single-extent `monolithicSparse` VMDK with no parent
and no raw backing, in a unique directory on the host. Before attaching
anything, `scratch_attachment_evidence.py prepare` checks the bounded
descriptor, opens the backing as a regular file, and reads its entire
logical image as a file through the local 7-Zip executable. It refuses
nonzero content and never mounts the image. Retain the JSON receipt hash
and nonce independently; the receipt does not authorize a write.

Only after the separately authorized Windows guest is installed, prepare
and independently verify its complete powered-off topology. It must
exclude physical/removable passthrough, networking, host shares, and all
camera cards. Enable virtual-disk identity exposure in the approved
baseline before collecting guest observations; do not change that feature
between baseline and attachment. `compare-vmx` accepts only the two
additional `sata0:2` settings for the exact recorded backing. It requires
the previously held baseline VMX and preparation receipt SHA-256 values.
It checks a static change, not the effective running VM. Confirm the
effective device topology separately and stop upon any uncertainty.

## Observe the guest without provisioning

Run `collect_scratch_guest_identity.ps1` only in that guest, first with
`-Phase baseline` and then with `-Phase attachment`, supplying the retained
nonce to each run. It reads provider metadata and does not open a raw disk
handle or select a write target. Retain the exact JSON bytes outside the
synthetic volume. Compare the observations using the analyst command:

```powershell
python tests/scratch_attachment_evidence.py compare scratch-plan.json baseline.json attachment.json --receipt-sha256 '<retained lowercase digest>' --witnessed-location '<independently witnessed controller location>'
```

A unique added RAW disk must match VPD, witnessed controller location and
byte capacity. The location is independent evidence from the topology
observation, not a value to copy from an unknown candidate row. If
Workstation does not report an exact comparable VPD, the comparison
refuses it. A disk index or a match on capacity alone is not evidence.

The separate future formatting action is neither implemented nor permitted
by these tools. After independently approved provisioning, `-Phase
formatted` records the disk-to-partition-to-volume association. Pass that
report as `--formatted` to the same analyst command. The scratch disk
must still match the already-observed hardware identity and expose one
volume with a partition-linked GUID, serial, `XAVCLAB` label and 128 KiB
exFAT clusters. Before taking reopened file observations, externally
witness detach and reattach and revalidate that association. The command
cannot attest remount, prove that WMI reflects the backing, or authorize
disk or card writes. The [native probe](native_storage_probe.md) starts
after these independent conditions, not in place of them.
