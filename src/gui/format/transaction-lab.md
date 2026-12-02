# Phase B: file-only transaction laboratory

**Scope: this historical lab only.** It has no card deployment entry point.
Its NTFS and `ReplaceFileW` observations are not requirements for the
separate writer; see the dual-card write and playback record in
`docs/gui-writer-verification.md`.
This experiment tests ordering, failure detection and read-only classification,
not media generation, Sony catalog semantics or camera behavior. It does not
read live cards or historical snapshots. Both catalogs and all three assets
contain short, distinct synthetic byte strings, not usable camera files.

## Reproduce

From the checkout on the Windows host:

```powershell
& 'E:\anaconda3\envs\test311\python.exe' -I -B src/gui/tests/test_txn_lab.py -v
```

`run_lab()` returns the reopened journal, file evidence and disposition before
disposing of its fixture. For example, inside the test module:

```python
report = lab.run_lab(fault=lab.Fault("DATABASE", "backed-up", "1177"))
assert report["locked"] and report["targets"]["DATABASE"] == "unknown/conflict"
assert report["residues"]["DATABASE.backup"] == "expected"
```

`run_ntfs_lab()` follows the same five-file sequence, using the real Win32
replacement call only in a newly created laboratory on the host OS NTFS
volume. It has neither a path argument nor a fallback replacement method.

`inspect_recovery(ticket)` is an observation-only entry point for an existing
test fixture when the test owner has retained its ticket separately.
There is no path parameter, fixture picker, persistent export meant for an
external tool, command-line writer, drive enumeration or mount code.
Invalid fault fields are rejected
before fixture creation. Windows uses the OS installation's `Temp` directory
from `GetSystemWindowsDirectoryW`, never environment temp overrides, drive type,
current directory or a supplied letter. If it cannot create the fixture there,
the run fails rather than choosing another location. The POSIX test path is
`/tmp` on its parent's filesystem; the reported execution is Windows only.

## Protocol and observations

Each call exclusively creates a random root. `host/` holds the flushed JSONL
journal and two synthetic old catalog copies. `fixture/` is the simulated
volume with a random session marker, and `alternate/` is a second fake volume.
The marker's identity and digest bind the trial; changing the selected marker
or disconnecting it stops the transaction before another target write.
The five intents are issued in MP4, NRT, JPG, MEDIAPRO, DATABASE order.
Each contains the original signature or absence, intended digest, bound
session and the affected names. New files are created exclusively. Bytes are
flushed and reopened for hashing; the journal records ownership before marking
a verified target done. `fsync` of these files is not a directory persistence
or power-loss guarantee.

The default catalog model uses two separate renames with an observable gap,
**not** `ReplaceFileW` and not a fallback implementation. Synthetic errors 1175, 1176
and 1177 are each crossed with all three placements below on both catalogs.
This intentionally includes hypothetical outcomes; it tests that the reader
ignores the error label, not that Windows produces every combination.

| Interruption | Target | Stage | Backup | Target classification |
| --- | --- | --- | --- | --- |
| Before either modeled rename | Old | New | Absent | Original |
| Old name moved aside | Missing | New | Old | Unknown/conflict |
| New name installed, no completion record | New | Absent | Old | Committed |

Classification compares freshly opened file identity `(st_dev, st_ino)` and
SHA-256 against the original plan or the journaled new-file signature.
Missing is original only for a previously absent media target. Matching bytes
alone are insufficient. An unidentified or partially written stage is reported
separately even when its target is still original. An unavailable or different
session yields unknown targets and no target evidence. Inspection does not
write, clean up, roll back or resume.

Crash checkpoints interrupt the writer without logging a failure. Short writes
leave a real partial file; ENOSPC is injected without filling the host.
Only after all five targets pass final readback can cleanup remove identified
old backups, and only while the host copy for that catalog retains its original
identity and hash. The reader accepts only a bounded, ordered journal prefix;
a malformed record cannot grant ownership or advance the protocol. A failed
journal append does not trigger a second attempt to append a failure record.
If the live writer saw a journal flush error, its in-memory count of
successfully flushed rows further limits inspection, even if a complete extra
row can still be read. An observer that never saw the flush error cannot infer
it from readable bytes alone. A catalog is not marked done without matching
readback of its target, stage and backup.
Missing success, an invalid journal, unexpected residue, cleanup failure or a
missing or changed host backup locks the result, even with five committed
targets. No failed trial can run again. Destruction of the entire disposable
test fixture after inspection is separate from this simulated cleanup.

## Native NTFS replacement control

The native mode binds the new private directory to the OS NTFS volume GUID
and serial. Before calling `ReplaceFileW` it rechecks the bound session,
the catalog paths and file identities, and requires the per-fixture backup
name to be absent. The call uses flags 0. Its raw return status and Win32
error receive a separate journal row; a successful row cannot replace
readback. A failed row cannot be followed by `done`.

| Actual native control | Reopened state |
| --- | --- |
| Both catalog calls return success | New target inherits the stage identity/hash, backup retains the old target identity/hash, stage is absent. Cleanup precedes the terminal marker. |
| Hold either old catalog open without delete sharing | Actual Win32 error 32; the current target remains original, stage is retained, and no new backup is observed for that step. The job stops before any later step or cleanup. |
| Terminate the writer after preflight, before either call | Original current target and expected stage. No native API return row and job locked. |
| Terminate immediately after either call, before its return row | New current target and expected backup. File evidence classifies the target as committed, but the job remains locked. |
| Terminate after the terminal success record | All five targets match the job's verified identities and both catalog backups are gone. The independent reader reports a completed job. |

The occupied-backup and volume-identity mismatch controls stop before
the call. A separate fault injects `1177` **after a successful native
call** to prove the classification does not equate errors with rollback.
It is not a measured `1177` return from Windows. Native API inputs are
also witnessed through a custom audit event because Python `os.rename`
events do not cover calls through `ctypes`.

### Independent Windows identity observations

`tests/test_win32_local_replace.py` uses a separate disposable OS-NTFS
fixture. It compares Python path `stat`, Python handle `fstat`, Win32
legacy file index and volume serial, `FILE_ID_INFO` and a same-handle
SHA-256. Each native API can report its own error without substituting
another method. The fixture records and rechecks its volume and directory
identities, requires that the backup name be absent, and refuses a replaced
staging directory before the API is invoked.

| Cases on the current Windows NTFS host | Raw result and readback |
| --- | --- |
| No observer handles open, both same- and cross-directory layouts | Success. All measured identity channels agreed on the mappings: target retained the incoming identity, backup retained the original identity, stage was absent. A separate process reopened and confirmed the cross-directory result. |
| Original opened read-only with delete sharing; stage handles closed | Success. The pre-existing original read handle retained the same native identity and bytes now visible under the backup name. |
| Stage held open read-only with read, write and delete sharing | Error 32. Original and stage kept their identities and bytes; backup was absent. The three directories had no added or missing entries. Holding both original and stage caused the same failure in a separate control. |
| Original held with read and write sharing but not delete sharing | Error 32 with the same unchanged layout, including all three directory listings; not retried. |
| Separate equal-byte files | SHA-256 matched, but both Python identity views and both Win32 identities were distinct. Hard-linked and oversized samples were refused. |

The production-free observer should not hold a stage handle across the
replacement even when sharing looks permissive. For the native exFAT
comparison, first close all observers, then reopen the exact names; use
held-handle tests only as separate negative controls. Record each API's
availability independently, compare same- and cross-directory placements
and remeasure after remount. This experiment used neither exFAT nor a
remount and supplies no mount-session or power-loss evidence.

`tests/identity_evidence.py` compares captured results without opening files.
`observe_placement()` describes the target, stage and backup payload
placement, then reports whether each ID channel agrees with that placement.
`compare_names()` reports the raw relationships for a separately witnessed
reopen, remount or reuse of a name. Run it separately for each observation
phase; it cannot attest that a remount happened, bind a volume, or tell
whether a matching ID was reused. FileIdInfo errors are retained and never
filled from another API. The Python path and handle IDs and Win32 legacy
index have a shared consistency diagnostic, not three independent votes.
Neither the observed placement nor any matching identifier authorizes a
write. The fixture exercises the same and cross-directory replacements,
a fresh process reopening the result, and a same-name, same-byte recreation
with the original still present under a different name. Collision and
cross-scope cases are synthetic controls.

## Fresh-process reinspection

Fixture creation seals a separate small host receipt before any target
operation. The receipt binds the random fixture ID, fixed directory
identities, original plan, journal identity, and NTFS volume identity for
native trials. The different Python observer receives only an opaque hex
ID and the previously retained SHA-256. It cannot choose a path. Nothing
is trusted from that receipt until its fixed location, handle type, size
and digest match. The original plan row must also match in the journal;
the receipt alone cannot classify targets when that row is absent or
invalid. A torn later row can leave usable prefix evidence, never
permission to proceed.

The five native termination cases were rechecked with a new `python -I -B`
process, a different working directory and poisoned temporary-directory
variables. Its audit hook rejects writable opens, filesystem mutation
and the native replacement call. It has no cleanup or resume method.
Negatives include damaged receipts, substituted directories/journals,
disk session replacement and oversized synthetic artifacts. Replacing
the session on disk matters: an in-memory simulated eject flag is not
available to a new process.

The observer reports `observed_complete` independently of its always-true
`locked` flag. An injected flush failure showed that a complete-looking
`owned` or `success` row can be visible in the OS cache even though the
live writer knew that its flush failed. A ticket must come from the prior
operator/test owner, not be recomputed from an untrusted receipt. The
experiment neither discovers unknown jobs nor proves recovery after a
reboot or power loss, and does not authenticate a user-supplied ticket.

## Cross-process writer admission

The laboratory creates a dedicated host lock file and pins its identity
in the sealed plan. On Windows, each writer opens the existing file
without truncating it, verifies the handle, and nonblockingly locks one
byte at offset zero. The lock does not cover the journal or receipt,
so an observer can still read them while the writer is alive. The POSIX
model uses a nonblocking `flock`; the process-death evidence is Windows.

Under the lock, a writer verifies the session, the sealed receipt, and
that the journal is still just the unused plan. It then exclusively
creates, flushes and rereads a one-attempt marker before target I/O.
Preflight refusal cannot append a journal row. The lock stays held
through success or failure logging, and the journal writer checks its
current process/thread ownership. The marker is never rolled back or
removed as recovery; only disposal of the test fixture removes it.

Actual process tests refused a competing writer both before target I/O
and while the owner was stopped immediately before appending its failure
row. No journal or target state changed because of the losing contender.
The owner could finish its failure record, and an independent observer
could read while the lock was held. When a separate owner was terminated,
Windows released the kernel lock but the marker continued to refuse
replay. A separate fixture on the same filesystem could still run.

Other controls rejected a same-byte foreign lock file, an unavailable
receipt or used journal, and a marker whose flush failed. A missing
marker prevents an apparently finished job from being called complete;
an injected lock-release error also forces the writer's result locked.
This excludes cooperating writers for one synthetic fixture, not all
writers targeting a real removable volume or hostile external processes.

## Allocation admission and recheck

The pure budget rounds each of three new media files, two new staged
catalogs and two old catalog allowances independently to a cluster.
Directory slack is expressed in clusters and retained through the
terminal check. Each cost leaves the remaining budget only after its
respective write or replacement is verified; neither cleanup nor an
unverified partial allocation grants credit.

The host side separately prices both backup copies, bounded journal
and receipt, the lock file, the attempt marker and directory slack
before creating the backup copies. The lab has both sides on one OS
volume, so its target admission and later checks combine the target
balance with conservatively uncredited host control headroom. It does not
treat the same caller-available bytes as two independent budgets.

The native mode samples `GetDiskFreeSpaceW` for cluster geometry and
`GetDiskFreeSpaceExW` for 64-bit bytes available to the caller, both by
the already-pinned volume GUID. It rechecks before the attempt marker,
before step intents and file creation, immediately before catalog
replacement, and before cleanup and success. A one-byte deficit could
refuse both the initial claim and an in-progress step; exact equality
at admission passed. A failed replacement capacity check left the old
catalog and its verified stage in place without a native API result.

The recorded Windows volume used 4,096-byte clusters. With the synthetic
payload sizes, the initial combined target + host-control threshold was
163,840 bytes. No preallocation, measured quota transition, actual
disk exhaustion, or removable filesystem was involved. The host volume
may change between the check and the write, and the check never replaces
short-write or native failure handling.

## Isolation evidence and limits

- Tests reject absolute, device, traversal, alternate-stream and alias inputs
  before filesystem lookup; temp environment poisoning cannot redirect a run.
  An audit hook checks file opens and mutating operations in a successful run
  against the exact newly created root, including both ends of each modeled rename.
- Only fixed internal names are accepted. Ancestors are checked for symlinks
  and Windows reparse points, fixture directories are pinned by identity, and
  canonical paths must remain inside the root. Hard-linked or non-regular files
  are refused. Link/substitution tests use only lab-owned directories.
- A Windows NTFS test terminated a separate writer process at eight points and
  reopened the persisted names and journal in its parent. The parent retained
  the original trusted plan and identities. This verifies process termination
  with the OS cache still live, not cold-start discovery, directory persistence
  or power-loss durability. The five native cases also did not interrupt
  a call while it was in progress.
- The tests assume an unmodified harness on a trusted OS installation. Path
  checks do not protect against a hostile process racing a rename, Python
  monkeypatching or a hostile mount namespace. Audit hooks are test witnesses,
  not a security sandbox.
- No native exFAT failure codes, physical unplug, real free-space reservation,
  removable volume binding/exclusion, camera-safe staging
  location or recovery after reboot was measured. No rollback or atomicity
  across the five files is claimed.

## Native exFAT gate: deferred

The lab did not attach, mount, format or select a disk. A future separate
native experiment would need a disposable VM with no physical/removable passthrough,
a freshly created virtual-disk file in a per-run owned directory, and positive
binding from its creation handle to the filesystem before any operation. Abort
if ownership cannot be proven; never select an existing disk by number, letter,
size or `Fixed` status. Provisioning and standard-user transaction testing must
be separate. No disk-management recipe, exFAT adapter or deploy path is
shipped here. Stable NTFS file identities through replacement are not
evidence that Windows exFAT behaves the same way.

The reference contract is Microsoft Learn, **ReplaceFileW (winbase.h)**,
especially *Return value* and *Remarks*. A later native test must record the
actual API status, names, identities, bytes and hashes of original, stage and
exclusive backup before and after each fault. The unsupported write-through
flag is not a durability mechanism. Until that gate is evidenced, this lab
qualifies neither exFAT nor any real-card writing combination.

A separate read-only card observation found 128 KiB allocation units and
`FileIdInfo` error 87 on all four catalog paths on this Windows host. The
attribute-only helper did not read payload bytes; host snapshots and catalog
hashes were separate data reads. Python and legacy Win32 identifiers agreed
on repeated observations without changing the mount. Treat those as
same-session observations, not a validated alternative identity mechanism.
The scratch lab must test real replacement and remount behavior before
either identity and hash can be used for deployment decisions.

A separate test-only [native probe](../tests/native_storage_probe.md) can
exercise those observations after an independently verified scratch disk
is available. The program does not provision that disk. It has also been
run on newly created OS NTFS fixtures, including same/cross-directory,
multi-cluster placement and shared-handle controls. That control does not
exercise the guest exFAT branch. A separate reading phase and its volume
flags are not proof of an independently witnessed remount.
