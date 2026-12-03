# XAVC-S Writer verification record

Date: 2026-12-02 (UTC+08:00). For current results, see the
[physical dual-card trial](#2026-12-02-gui-append-and-physical-media-trial).
The early sections below record historical read-only prototypes and
synthetic lab tests, not limitations of the current writer.

## Initial offline checkpoint

- New PyQt5 application under [`src/gui/`](../src/gui/README.md), with card
  browsing and local preparation. The write control is disabled, and there
  is no deployment entry point. No legacy Python modules, Sony executables,
  firmware libraries or camera footage are required at runtime.
- Output is XAVC-S MP4 only. MXF is inventoried, not passed to FFmpeg for
  browsing or conversion. The encoder rejects actual MXF content even if
  the extension is changed. No card resource was created, replaced, deleted
  or renamed.
- Windows x64 offline preview is built as one ZIP with no installer.
  It includes the Python/Qt runtime, pinned static FFmpeg/ffprobe with
  libx264, application source and matching media source archives. The main
  executable uses the Windows GUI subsystem; child tools use hidden creation
  flags and resolution from the extracted package.

## Evidence gathered

| Area | Observed result |
| --- | --- |
| Attached cards | Read-only snapshots `snap_20261202T001412_cd03400494` (F: CFexpress) and `snap_20261202T001412_e402ccb62d` (G: SD) recorded metadata and skipped media without capture errors. `DATABASE.BIN` and `MEDIAPRO.XML` on both live cards matched the snapshot hashes after testing. |
| Browser | SD had 52 consistent rows. CFexpress had 29 candidates (26 physical MP4s), remained inconsistent and retained the same-stem MXF and XML-only MP4 separately. On the live cards, the packaged media build successfully probed and loaded referenced thumbnails for all 78 physical MP4s. `C6518` DB nominal 60 Mbit/s and `C0010` DB nominal 16 Mbit/s were not treated as measured bitrates. |
| UI | Gemini 4 Neon (High) designed and implemented both tabs. The Windows Qt integration test switched real saved snapshots with `QT_SCALE_FACTOR` multipliers 1, 1.25, 1.5 and 2, not at four independently verified Windows display scales. Native screenshots in `output/gui-native-final/` distinguish snapshot-only from missing media. A physical cross-monitor transition was not exercised. Explorer tests exercise native PIDL creation and substitute the final window-opening call. |
| Independent media generation | All five presets passed full local prepare using the static packaged FFmpeg. AVC checks include NAL type/order and length, dual HRD/SEI timing, slices, GOP and CPB. Independent MP4, PCM, RTMD, NRT and JPEG checks read the generated artifacts. App-level FFmpeg also compares decoded frames and PCM SHA-256. |
| Longer input | Local `mux_playfull_ytb_1080.mp4` produced an HD 29.97p 16M candidate with 5,276 decoded frames, 176 GOP groups and 8,450,041 PCM sample frames. The result records `camera_playback=untested` and `card_write_authorized=false`. |
| Catalogs | Synthetic, pristine SD and CFexpress folders went from input video through independent media and catalog validation without modifying either input catalog. Synthetic first/second appends passed. A single 4K 29.97p 60M MP4 (`e5686911b5265fea1b699972f97a947164bca80f5905312e00c088d732e32fec`) staged with both root layouts without changing the MP4 or source catalogs. Saved SD post-repair and post-delete catalogs passed byte-diff verification. Saved CFexpress volume stayed read-only because its real files/DB/XML disagree. |
| I/O failure | Local file lab covers synthetic eject/swap, short write, full disk, crash checkpoints, catalog error states, cleanup and hash/identity reinspection. Separate native NTFS `ReplaceFileW` controls verified backup/readback on success and refusal with a held handle that denies delete sharing. Neither result qualifies native exFAT. |
| ZIP | `output/XAVC-S-Writer-offline-preview-win64-r2.zip`, SHA-256 `7d39f47d0a09b9ad9d45738dca4c0f490b5b64b6cd300778505a5b419449fecc`. Built in a fresh CPython 3.11.13 environment installed from the hash-locked wheels. Unicode/spaces extraction and standalone media self-test succeeded on the current standard-user Windows account, with Python/Conda/development FFmpeg removed from PATH. A test fixture with a modified media executable was rejected by the frozen-mode hash check. This is not a test in a separate clean or disconnected Windows VM. |

The preview's test311 baseline ran 74 tests. Running the mux test's fixture generator
unchanged against the **minimal** packaged FFmpeg fails because its
test-only `aevalsrc` filter is not included. The separate five-preset
app-service matrix uses supported synthetic source generation and passed.
This does not imply the minimal FFmpeg supports every input codec or filter.

## Reconnection and transaction lab follow-up

- Windows identified both readers as Exascend USB disks. Fresh read-only
  captures `snap_20261202T014415_c12eeeebb8` (F:) and
  `snap_20261202T014416_29edbb5517` (G:) had no capture errors. All four
  catalog hashes still matched the earlier captures. SD stayed healthy
  (52 MP4s); CFexpress stayed inconsistent (26 physical MP4s and one MXF,
  with 29 union entries). One CFexpress and two SD MP4s were reprobed with
  their thumbnails; the MXF was not opened. No USB Sony camera was detected
  during this check; Windows Bluetooth entries are not playback evidence.
- The independent lab audit (`agy-261201173457-b0afb0`) prompted strict
  journal sequencing, fail-closed handling of malformed or missing entries,
  no retry of a failed append, and host-backup identity/hash checks. A
  follow-up (`agy-261201174318-600191`) timed out with partial findings. Local
  tests reproduced those findings: a complete-looking row after a known flush
  failure is ignored by the live writer, missing work files halt before the
  next catalog write, and fixture setup verifies its original files before
  recording a plan. The focused suite passed 25 tests, and the full app
  suite passed 86 tests. Eight checkpoints actually terminated a Windows
  NTFS writer process. The parent retained its original trusted plan, and
  Windows remained up; this does not demonstrate cold-start discovery, exFAT,
  or power-loss durability. The preview ZIP was not rebuilt for lab-only changes.

## Input coverage and preview r3

- The same generated 720x480 source combines top-field-first interlace, a
  4:3 display aspect ratio (8:9 pixel aspect ratio), a declared limited-range
  BT.601 matrix, and no audio stream. The app produced a 1080p59.94 MP4
  with 10 progressive frames from five interlaced frames, visually distinct
  field-derived frames, correct pillarbox luma, a red patch whose luma matched
  the Rec.709 transform, and exactly 8,008 silent stereo PCM sample frames.
  The full MP4 test passed using both development tools and the approved
  static media kit. No camera or card was used.
- The input audit `agy-261201175212-dd50a7` reproduced a ProRes case in which
  the stream lacked a matrix tag but every decoded frame reported BT.601.
  The encoder now reconciles frame and stream tags before choosing a
  transform, preserves known values from either source, and refuses explicit
  conflicts and mid-stream changes. Confirmation is still required for
  genuinely unknown fields. At r3 the GUI still offered only the limited-range
  Rec.709 assumption. Ambiguous interlace and multi-track audio policy were
  still open at r3. The 16 focused encoder tests and the 89-test full suite passed.
- `output/XAVC-S-Writer-offline-preview-win64-r3.zip`, SHA-256
  `eb170d4a8aea2640e0addede7d37ca052cd1d8c7d2f253580f654e28248a51b1`,
  was rebuilt using the previously locked CPython environment and static media
  kit. The same non-elevated Windows account extracted it to a Unicode path
  with spaces, denied file creation and executable write opens via NTFS
  permissions, and ran `--self-test-media` with exit 0. The child environment
  had a Windows-only PATH and an invalid developer media override; the
  working directory was outside the extraction. All 246 files matched their
  pre-run hashes; the test folder's inherited permissions were restored.
  No clean guest, network isolation, or console-window observation is
  implied. The r2 archive remains unchanged.

## Explicit input color profiles

- The color selector defaults to no assumption and resets on source changes.
  It offers Rec.709 limited/full, BT.601 525/625 limited, and sRGB full.
  Gemini implemented only the Qt control (`agy-261201180710-58f599`); the
  parallel read-only review (`agy-261201181027-6cbc4f`) checked fallback
  behavior and identified the need to distinguish requested from applied
  assumptions and reject incompatible RGB/YUV selections.
- Known input tags are preserved, conflicting tags and RGB/YUV selections
  are rejected, and output stays limited-range Rec.709. Successful reports
  record the effective input tags and exactly which fields used the profile;
  the requested profile is separate even when unused. Tested genuinely
  untagged, partially tagged and fully tagged sources. Both development and
  pinned FFmpeg passed the five offline integration tests. The two BT.601
  profiles matched the corresponding explicitly tagged source within the
  measured pixel tolerance, and the resulting red patch differed from the
  Rec.709-only interpretation.
- Three native Qt workbench tests passed at each `QT_SCALE_FACTOR`
  multiplier (1, 1.25, 1.5 and 2), including keyboard selection, resetting
  on source change, busy-state disabling and passing the exact selection
  to the backend. The effective DPR was not recorded for these runs.
- The full source suite passed 94 tests.
  `output/XAVC-S-Writer-offline-preview-win64-r4.zip`, SHA-256
  `cf6ac080be7813f53bd1519717e71059a4786e4bb5e23506358a32e57009190d`,
  passed the same non-elevated, read-only Unicode extraction smoke test as
  r3. All 246 file hashes stayed unchanged. The frozen self-test created a
  local media candidate and recorded the Rec.709 profile plus its four
  applied fields. No card was accessed for this milestone.

## Packaging evidence and preview r6

- The independent read-only audit `agy-261201182424-8addbf` confirmed
  that r4 had the media license but lacked the application and installed
  dependency notices. It also identified that the unused `win32ui.pyd`
  imported the unbundled `mfc140u.dll`. The builder now excludes the
  optional Win32 GUI/tracing imports and rejects that known MFC dependency.
  This is an import-table check, not a clean-guest result.
- r6 includes the GNU AGPL v3 text for the new application, the installed
  dependency notices (verified against wheel `RECORD` where applicable),
  the build Python's license, and the hash-pinned PyQt5 upstream source
  archive with its license. FFmpeg/x264 materials are retained. The ZIP
  contains 25 new licensing/attribution files and lists 13 locked wheels
  separately from the contents actually frozen. An independent readback
  verified the 114 native binaries, their direct and delayed PE imports
  as recorded by the builder, the base library hash and the notice hashes.
- `output/XAVC-S-Writer-offline-preview-win64-r6.zip`, SHA-256
  `c46a409d2de8f43c61c5e22a43a2547b160f7a73cbb59b7d1a176a6922d06af8`,
  passed the non-elevated read-only Unicode extraction smoke test with
  a Windows-only PATH; all 274 extracted files stayed unchanged. The app
  suite passed 97 tests, including three new packaging checks. No card
  was accessed in this milestone.
- [The distribution checklist](../src/gui/THIRD-PARTY.md) records remaining
  gaps: exact Qt/Python build and transitive-library provenance, Microsoft
  redistribution terms, and static MinGW runtime materials. The ZIP is
  flagged `public_release_ready: false`. Runtime import inventories do not
  prove that dynamically loaded libraries are available on clean Windows.

## Interlaced source preflight

- The encoder checks decoded frame scan flags, temporal field parity
  and format before choosing a filter. Consistent TFF/BFF uses BWDIF with
  the observed parity and one output per field before final frame-rate
  conversion. Progressive video bypasses BWDIF. Reports record the
  decoded frame count, field mode and deinterlace pixel format.
- Mixed scan modes, changing parity/format, a conflicting stream
  declaration, or an interlaced display matrix are rejected. A tested
  MPEG-2 MOV actually exposed `tb` but decoded TFF with the development
  tools; this case is refused. The matching MPEG-TS exposed `tt` and
  produced the expected ten progressive frames. A real BFF H.264 fixture
  verified temporal order with unequal field luma, 59.94p and 29.97p
  output, and rejection of a remux carrying a 90-degree display matrix.
- Read-only job `agy-261201184008-08039c` timed out without a final
  verdict. Its partial probes showed that autorotation can run before
  BWDIF and some packed/semi-planar inputs negotiate a conversion before
  BWDIF. The implementation restricts interlaced formats to the pinned
  FFmpeg's native BWDIF formats and fixes the observed pixel format
  before that filter. This does not detect combing in material tagged
  progressive in both scopes.
- Full source regression passed 100 tests. The pinned FFmpeg/ffprobe
  passed six targeted tests, including the BFF and full MP4 cases.
  `output/XAVC-S-Writer-offline-preview-win64-r7.zip`, SHA-256
  `31e0b817c1a6859fe484ecf92513d77e1594a6cd4eebd95e1a73990ca7e4254f`,
  passed the non-elevated read-only Unicode extraction smoke test.
  All 274 files stayed unchanged, and the frozen job reported ten
  progressive source frames without a deinterlace format.
- VMware Workstation was confirmed installed, with no running guests.
  The Microsoft Evaluation Center route checked for a fresh guest led
  to a registration page; no information was submitted, no ISO was
  downloaded and no VM or host disk was mounted or provisioned.

## Audio alignment and preview r8

- Source audio uses the first decoded video presentation timestamp on the
  input video time base, not the stream's declared start. Both video and
  audio reads preserve source timestamps. The audio filter bounds its
  input window before resampling and pads or trims to the exact sample
  count from the encoded frames.
- Two compatible mono tracks independently align and resample to 48 kHz,
  then become left and right in stream order. Other multi-track inputs
  fail rather than silently dropping a track. The full MP4 fixture used
  48 kHz and 44.1 kHz tracks with different offsets; the 24,024 stereo
  sample frames had the expected active sides and silent ranges and
  matched FFmpeg's decoded PCM hash. A track completely outside the
  window, including one placed four hours late, yielded exact silence.
- Read-only audio audit `agy-261201185826-f3dfe8` timed out before a final
  verdict. Partial probes confirmed that first decoded video time may differ
  from stream start in a mid-GOP TS example and showed successful independent
  resampling/join probes; they are not a complete compatibility review.
  No card was used.
- Full source regression passed 105 tests; all seven MP4 integration
  tests passed with the newly rebuilt static FFmpeg 8.0.3/x264 kit.
  `output/XAVC-S-Writer-offline-preview-win64-r8.zip`, SHA-256
  `761426fe5de0b7e810e9535c0d80e4900ffb7a4ab5fcbe7f22c66a2599cb72e3`,
  passed the non-elevated, read-only Unicode extraction smoke test.
  The frozen app generated and processed two mono tracks and reported
  16,016 stereo sample frames. All 274 program files were unchanged.

## Full native NTFS control

- The five-file laboratory now also runs both catalog updates with
  `ReplaceFileW(flags=0)` on disposable files under the OS NTFS Temp
  directory. The report binds the private directory to its volume GUID
  and serial and distinguishes the raw API result from identity/hash
  readback. There is no supplied volume, production entry point, or
  fallback move in this mode. The existing two-rename model remains
  separate.
- Non-elevated Windows trials observed normal replacement of both
  catalogs, exact Win32 error 32 at each catalog when a handle denied
  delete sharing, pre-call refusal for an occupied backup and a
  simulated volume mismatch, and five actual process terminations:
  before and after each API call (before journaling its return), and
  after the terminal success record. Classification distinguished
  file commitment from job completion. A substituted `1177` return is
  fault injection, not a native error observation.
- Independent Neon review `agy-261201191539-1f7649` informed identity,
  backup and checkpoint checks and limits. The laboratory ran 31 tests;
  the full source suite ran 111 tests, both passing. This is not an
  interruption inside the API, exFAT behavior, power-loss durability,
  or cold-start journal discovery; the observer retained the original
  trusted plan. No card was accessed and the r8 ZIP was not rebuilt
  for the lab-only change.

## Independent-process reinspection

- A separate, bounded receipt is sealed before target I/O. The observer
  receives only the fixture ID and an externally retained digest;
  it validates the receipt, original journal plan, fixed directory
  identities and, for native trials, volume identity. It cannot discover
  arbitrary paths, resume, clean up, repair or unlock the job.
- After each of the five native Windows writer terminations, a separate
  `python -I -B` process read the fixture from the ticket alone. It used
  a different working directory and poisoned temp overrides. The child
  audit hook rejected write-capable opens and mutations. An extra
  case replaced the real on-disk session marker and obtained only
  unknown targets. Receipt, plan, journal and size checks also passed.
- Neon review `agy-261201193345-5aae6a` informed the trust and lock
  checks. A simulated `fsync` error demonstrated that a fresh reader
  can see complete-looking cache entries that a live writer knew had
  failed to flush, but it always stayed locked. No machine reboot,
  power loss, arbitrary discovery, exFAT or camera test is claimed.
  The transaction suite passed 38 tests and the full source suite
  passed 118. No card was accessed. The r8 ZIP hash was unchanged.

## Cross-process admission on synthetic NTFS

- The test writer now uses a nonblocking lock on a dedicated host file
  with a pinned identity. While it holds the lock it verifies the unused
  plan and sealed receipt, then exclusively creates and flushes a
  one-attempt marker before target I/O. A refused writer never adds a
  failure row. The lock is held through terminal logging.
- Actual cross-process contention was tested both before the first
  target operation and immediately before the failure-log append. The
  competing attempt left targets and journal unchanged. A fresh
  observer could read while the owner held the lock. After termination
  the lock was available but the prior marker blocked replay; another
  synthetic fixture on the same volume was not blocked.
- Neon review `agy-261201194839-f8a82d` informed the lock scope and
  append ownership checks. Injected marker-flush and lock-release
  failures stayed locked. The transaction suite passed 46 tests; all
  126 source tests passed. This is per-fixture cooperation, not
  removable-volume exclusion or power-loss evidence. No card was
  accessed and the r8 ZIP was not rebuilt.

## Cluster-rounded capacity admission

- The native NTFS laboratory now prices three new media resources, two
  staged catalogs, both prior-catalog backup allowances and directory
  slack per allocation unit. The host separately prices its backup
  copies and bounded receipts, journal, lock and attempt marker.
  On the synthetic shared volume the headroom is combined, not offered
  twice. No future cleanup is credited.
- Pinned Windows capacity queries reported 4,096-byte clusters and
  captured 21 checks in a complete trial. The initial shared-volume
  target/control threshold was 163,840 bytes. Injected caller shortages
  blocked before the attempt marker, before a target intent, before
  media creation and immediately before native replacement. Exact
  equality at admission passed; a geometry change was refused.
- Independent review `agy-261201200227-56f5bb` informed boundary and
  shared-volume checks. The Windows 11 public download page exposed a
  disk-image and checksum route distinct from the evaluation registration
  form; no ISO download, installation or VM provisioning was attempted.
  No card was accessed. These are admission checks, not actual disk
  exhaustion, exFAT validation or a reservation of free bytes. The
  allocation math suite passed 3 tests, the transaction laboratory
  passed 52, and the full suite passed 135. The r8 ZIP was not rebuilt.

## Read-only reconnected card check (04:21 UTC+08:00)

- F: CFexpress (`M4ROOT`) and G: SD (`PRIVATE/M4ROOT`) were both mounted
  as exFAT. The application captured `snap_20261202T042131_8cf42e5b86`
  and `snap_20261202T042132_936bb792a8` in the workspace's `backup/`
  directory. F: copied 94 metadata files and recorded 1108 skipped items;
  G: copied 69 and recorded 142 skipped items. Neither capture reported
  errors. The previous 01:44 capture of each card matched the volume
  GUID and serial, copied file paths, sizes, modification times and
  hashes, skipped item paths, sizes and modification times, and recorded
  directories and modification times. Skipped media was not hashed.
- The live browser scan matched both principal catalog files on each
  card byte-for-byte against the fresh captures. G: had 52 consistent
  MP4s. F: still had 29 union entries: 26 physical MP4s and one physical
  MXF, plus two XML-only MP4s. `C6365.MP4` has a database record but no
  XML entry; the `C0001.MXF` file was not merged with the `C0001.MP4`
  XML entry. This is the same discrepancy, not a new native append.
- A source-build recheck obtained the ffprobe video stream bitrate,
  frame dimensions, frame rate, audio fields and referenced thumbnail
  for all 78 physical MP4s. Database nominal bitrate was available
  for all 52 SD MP4s and 12 of the 26 CFexpress MP4s. No MXF was
  probed. The four live catalog hashes still matched after the probes.
- Neon audit `agy-261201202131-93b4a1` found a live `SUB` proxy scan
  crash and gaps in live snapshot binding. The source now reports
  unassigned proxies without crashing, records source identity drift
  at the end of capture, requires the volume identity for a live-bound
  snapshot, and detects a missing layout or a saved catalog that does
  not match the verified live bytes. Identical volume GUID and serial
  still do not prove continuity of the same mount session. Follow-up
  audit `agy-261201202841-0461d4` reported no blockers in the reviewed
  read-only paths.
- The patched source rescanned both cards against the new snapshots
  with unchanged row counts and `writable=False`. A Qt test also
  confirmed that even a successful catalog candidate cannot arm the
  write button. All 140 source tests passed. No write, repair,
  initialization or camera playback was performed. Preview r8 was
  not rebuilt and does not contain these fixes.

## Preview r9 and isolated Windows lab inputs

- `output/XAVC-S-Writer-offline-preview-win64-r9.zip` incorporates the
  reconnect fixes; SHA-256
  `b30ee7b6737b16d5337fd82280084f1dc182f267c773f3a52560fc83d99e08a3`.
  The hash-locked CPython 3.11.13 build used the already verified
  static FFmpeg/x264 kit. `pyi-archive_viewer` confirmed that neither
  `txn_lab` nor `write_budget` is importable from the frozen archive;
  both remain inspectable as corresponding source files only.
- On the development host at medium integrity, an explicit write
  attempt in the Unicode extraction was denied by the program-folder
  ACL. With only the Windows directories on `PATH`, the frozen
  `--self-test-media` returned 0, produced a fresh dual-mono report
  (16,016 PCM frames, `writable=False`), and left all 276 program files
  unchanged. Neon audit `agy-261201204147-078f12` reviewed the boundary:
  this is not a clean or disconnected guest, a test for sub-process
  console flashes under success and error, or redistribution clearance.
- The Microsoft public download selector provided the multi-edition
  Windows 11 26H2 x64 English (United States) ISO, image filename
  `Windows11_Client_x64_en-us_26300_9457.iso`. The 9,047,330,816-byte
  download matched the published SHA-256
  `bd4307df32bc8af33b39ccecb1174aeb345386630f89a2b86c7a4e36b55ea650`.
  The local file is `Win11_26H2_English_x64.iso` in the fresh
  `E:\XAVC-Offline-Windows-Lab-20261202` lab. It is marked read-only,
  and archive inspection found the x64 EFI loader and setup WIMs
  without a host mount. No account or registration form was submitted.
- `preview-r9-transfer.iso` in the same lab is a read-only optical
  image containing exactly the 65,795,291-byte r9 ZIP. An independent
  archive reader recovered the exact ZIP SHA-256. Optical image SHA-256:
  `3aa8535acc58123b6639eeae4bb307901e5b9327fa95c4262f8c283ee76db5ad`.
- VMware created an empty 72 GiB virtual system disk in
  `guest-system-only/system.vmdk`. Its embedded descriptor reported
  `monolithicSparse`, `parentCID=ffffffff`, one local `SPARSE`
  extent, and no external parent or raw extent. No VM was configured
  or started (`vmrun` listed zero running VMs); no scratch disk,
  partition, filesystem, or host mount was created. Neither camera
  card was accessed during this checkpoint.
- Isolation audit `agy-261201203351-14e0cf` set the following order:
  use only the fresh system disk and verified optical image for
  supported setup; disable USB, host bridges and physical device
  mappings; stop at any unmet hardware or legitimate onboarding
  requirement. Remove the NIC before the clean offline preview run.
  For the separate exFAT lab, correlate a newly attached RAW scratch
  disk with guest controller location and exact byte capacity against
  the baseline before any guest-only formatting. First measure
  same- and cross-directory `ReplaceFileW` plus file/backup identities
  before and after remount, under a standard user. Do not extend the
  NTFS transaction model or use a fallback if those identities or the
  API result do not meet its invariants.

## Powered-off Windows 11 VM preflight

- Workstation 17.5.2 lab configuration
  `E:\XAVC-Offline-Windows-Lab-20261202\guest-system-only\xavc-win11-lab.vmx`
  selects UEFI/Secure Boot, one 72 GiB file-backed NVMe disk and one
  read-only optical image. The exact 42-key allowlist passed after
  hardening, both backing paths resolved to the owned lab, the ISO
  hash matched again, and VMware's disk chain check passed.
  Pre-vTPM VMX SHA-256:
  `f9025e52b7ee0e6f0175672dd4b746536123aaeea3adef433cf5a2ce359bfcb8`.
- Neon audit `agy-261201204906-11e3d7` verified the initial device
  allowlist and prompted explicit Tools/manual upgrade and device
  isolation settings. It identified the remaining pre-boot gate:
  configure a supported virtual TPM via Workstation encryption,
  then recheck attachments and disabled integration against the final
  powered-off configuration. Workstation can rewrite defaults. An
  opaque configuration is not evidence of passing that check.
- Native setup inspection reached the Workstation file-open dialog;
  native window capture timed out twice. The Workstation CLI listed
  zero running VMs, and the lab guest directory still had only the
  VMX and empty system VMDK. No vTPM or encryption was configured.
  Windows Setup, onboarding and both guest experiments remain
  unrun. Stop at any unsupported Windows onboarding requirement;
  do not add network or use an account, activation or hardware
  bypass as part of this preflight. A successful single-display
  guest smoke test would still not prove physical cross-monitor DPI.

## Preview r11 corresponding-source verification

- The builder snapshots the selected first-party source, recipes,
  notices and lockfile before PyInstaller runs. The reviewed media kit
  and upstream archives are separately staged and validated before use.
  The reopened ZIP must match the expected membership, raw path
  spellings, source sizes and SHA-256 hashes. Runtime media metadata
  and all native binaries are also checked after reopening.
- The builder compares the frozen entry point and application module
  code objects against the staged source without executing them.
  The boot archive, embedded Python archive, CPython base library and
  loose runtime files reject transaction-lab modules. The engineering
  preview continues to carry those lab files as source only. This
  checkpoint was reviewed in parallel by Neon
  (`agy-261201205933-a09458`). The implemented-code follow-up
  (`agy-261201210836-e5e185`) timed out without a verdict.
- `output/XAVC-S-Writer-offline-preview-win64-r11.zip`, SHA-256
  `8a0f1037e142729bc1387b7069da51810d6cb2a5edefef6bc96fc7f60701f653`,
  contains 277 members, 58 verified source entries and 24 verified
  application code objects. The non-elevated development-host
  `--self-test-media` exited 0 with a Windows-only `PATH`, produced
  16,016 PCM frames and left all 277 extracted files unchanged in a
  Unicode path with a tested read-only ACL. The separate media-free
  build contained no media tool or media-source members and its
  `--self-test` exited 0. All 146 source tests passed.
- `E:\XAVC-Offline-Windows-Lab-20261202\preview-r11-transfer.iso`
  independently reproduced the r11 ZIP digest, contains only that
  ZIP, and was marked read-only. Optical SHA-256:
  `e9f0edab6c31b91efd2ef4c2b80514eb550ca3688aa1252c097ab693a8197d6e`.
  No guest ran, neither camera card was accessed, and write capability
  remains disabled. These checks are not a signature, a reproducible
  build, clean guest acceptance or third-party redistribution clearance.

## Preview r13 observed console behavior

- The media-enabled preview adds a separate `--self-test-media-errors`.
  It requires a real `ffprobe` error from the normal preparation service
  when reading a malformed local MOV, and a real `ffmpeg` error from
  the verification decode when a valid video-only MOV cannot provide
  the required audio stream. Both fixtures are synthetic and local;
  neither path selects a card. The normal two-track media test is
  unchanged and runs in its own process.
- Neon design audit `agy-261201211739-ee020e` prompted fast and slow
  positive controls before and after the observations, rejection of
  unidentified window-show events, and a console-less parent. The
  observer records WinEvent show notifications alongside an independent
  top-level window poll. The private desktop was never activated.
  The fast control used the bundled ffprobe with no console-suppression
  flag and exposed `ConsoleWindowClass` in both runs (109-110 ms per
  whole job); both slower controls were observed too. Neon follow-up
  `agy-261201213357-7fec4b` found no blocker to the limited host observation
  and distinguished direct self-tests from interactive UI runs.
- `output/XAVC-S-Writer-offline-preview-win64-r13.zip`, SHA-256
  `263322ca7d4ef0a62d4c4ff437bbadb1b558cb6103c1b0277510f1e1a5561e29`,
  passed on the non-elevated development host from a tested read-only
  Unicode path with a Windows-only application `PATH`. Startup alone,
  media success and media rejection observed the same window types:
  the expected Qt main window and two same-process input indicators.
  Those runs accounted for 1, 25 and 7 processes respectively, all
  exited successfully, and had zero additional or unidentified
  top-level windows. See `output/r13-console-fb0bf980.json`. All 278
  extracted files remained unchanged. The source suite passed 146 tests.
- The read-only `E:\XAVC-Offline-Windows-Lab-20261202\preview-r13-transfer.iso`
  independently reproduced the exact r13 ZIP digest and contains only
  that ZIP. Optical SHA-256:
  `90f12a595a5de940586c1711e61c5b0044774e4d808dd8a338c89a029c560cfb`.
  No guest ran, and neither card was accessed. This is observed behavior
  for the specific development-host console provider and local test
  paths, not a clean-guest, physical-display or general no-flash claim.

## Native identity measurement on synthetic NTFS

- A new read-only test observer compares the Python pathname and handle
  views, both Win32 file identifier APIs and the bytes read by the same
  handle. Native API unavailability remains explicit, not a fallback.
  Same- and cross-directory replacements transferred the incoming
  identity to the target and the original identity to the backup; the
  cross-directory result was confirmed in a separate process. Identical
  bytes in distinct regular files did not give identical file IDs.
- An original handle opened with delete sharing permitted replacement.
  Holding the stage handle caused actual Win32 error 32 even when it
  allowed delete sharing. The three names stayed in their initial state.
  The resulting experimental rule is to close observer handles before
  replacement, then reopen for the independent measurements.
- Nine focused controls passed. Neon design audit
  `agy-261201214147-a5f660` informed the directory binding and
  no-fallback requirements. Implementation review
  `agy-261201215009-1e35f3` found no blocker for the scoped measurements
  and led to changing only `FILE_SHARE_DELETE` in the original-handle
  contrast; both outcomes were verified again. All 153 source tests
  passed. Only newly created OS-NTFS fixtures were used. No camera card
  or guest was accessed, and the r13 ZIP was not changed.
  Native exFAT, the effect of remounting, and real-card writes remain open.

## Read-only native exFAT capability observations

- The attached volumes matched their previous volume GUID and serial.
  Fresh captures `snap_20261202T060003_c1bf658fb0` (F: CFexpress) and
  `snap_20261202T060004_1e0bcd9f64` (G: SD) were host-only and had no
  capture errors. The copied metadata, skipped-media inventory (no
  media hashes), and directory inventories matched the prior snapshots
  at the compared fields. All four catalog SHA-256 hashes matched the
  prior capture, the fresh capture and a separate post-probe read.
- Win32 geometry returned 256 sectors of 512 bytes, or 128 KiB per
  allocation unit, on both volumes. The identity probe requested
  `FILE_READ_ATTRIBUTES`, `OPEN_EXISTING`, and no write rights; its
  handle did not read bytes. On all four files Python path identity and
  the Win32 legacy index matched numerically and repeated across
  reopened and overlapping handles and in a separate process.
  `FileIdInfo` returned Win32 87 each time, while the same API succeeded
  on the local NTFS control.
  An additional `GENERIC_READ` comparison on the two small
  `MEDIAPRO.XML` files also returned 87; its Python and legacy readings
  matched the attribute-only run.
- The four sampled catalogs had no observed changes in their access or
  creation timestamps. Separate snapshot and SHA-256 reads requested
  read-only access. No application writes, replacements, raw device
  opens, remount, MP4/MXF payload reads, or physical write monitoring
  were performed. The snapshot's previous suffix list classified one
  `.ico` as metadata; the preserved capture includes it. Recognized
  icons and additional image/video types are now skipped by the snapshot
  code, as verified on a local fixture. This is not a claim that Windows
  could not have written filesystem bookkeeping.
- Evidence is in `analysis/gui-live-exfat-identity-20261202T060427.json`,
  `analysis/gui-live-exfat-access-control-20261202T060536.json` and
  `analysis/gui-live-exfat-overlap-20261202T060644.json`. Neon design
  audit `agy-261201220003-22ff69` informed the evidence separation.
  Follow-up `agy-261201220732-7c375e` confirmed the direct handle's
  metadata-only access and the limits of the interpretation; the plan
  paragraph was applied separately after its document read.
  The plan now forbids assuming a 128-bit response or falling back to
  a content hash alone. Later virtual exFAT testing will cover the
  measured cluster size and test identity through actual replacement,
  remount and name reuse. Card writing remains disabled.
- `output/XAVC-S-Writer-offline-preview-win64-r14.zip`, SHA-256
  `440f46c68b8acbdc9c1092aaedead1b37db2eba398cf4aa37b09b9355bd25cb8`,
  carries the snapshot suffix fix. All 155 source tests passed. The
  packaged observer's baseline, success and error cases passed from a
  read-only Unicode extraction on the development host, with all 279
  program files unchanged (`output/r14-console-9d9a5047.json`). No
  clean guest or virtual exFAT replacement was tested by this preview.

## Reconnected cards and offline receipt

- Host-only metadata captures on December 2 at 06:31 China time:
  `backup/snap_20261202T063131_10cd17c0df` (F:, CFexpress) and
  `backup/snap_20261202T063131_bfcc15081f` (G:, SD). Both volume
  identities matched the previous captures and both completed without
  errors. The four catalog SHA-256 hashes matched the 06:00 snapshots.
  The SD `.ico` now appears in the skipped list instead of being copied;
  its size and recorded creation/write times match. No card writes,
  camera I/O, or MP4/MXF payload reads were performed.
- A local synthetic 1080p input was tried against both saved snapshots.
  The CFexpress snapshot has 26 MP4 files and one inventory-only MXF.
  It has XML references to two missing MP4s, and existing files
  without matching catalog entries, so it refused to stage. The SD
  snapshot has 52 MP4 files and passed the browser consistency check.
  Its database contains five local timestamps on December 14, 2026;
  the latest is `2026-12-14T11:59:55+03:00` (slot 53). The December 2
  job refused offline staging because its creation date does not follow
  the existing local dates. There is no inference about the camera
  clock, and the preflight rule and timestamps were not bypassed.
- Synthetic SD and CFexpress jobs produced a local receipt listing
  three creates and two catalog replacements at canonical paths. It
  records the source snapshot kind and manifest digests, before and
  after catalog fingerprints, and a fingerprint for each media asset.
  The MP4 and XML are bound to structural readback bytes; the stored
  JPEG and its embedded preview are separately decoded before the
  whole JPEG is hashed. All three local assets are compared again
  after FFmpeg verification. The receipt can be read and checked using
  an independently kept digest without opening a snapshot or card.
- Corruption controls cover same-size substitution, invalid EXIF/JPEG,
  hardlinked local files, altered manifests and excluded catalog paths.
  This detects ordinary corruption, not a hostile process swapping
  path ancestors or transiently changing bytes observed by an external
  process. The historical catalog fingerprints do not check a live
  destination. The receipt is not a signature, a write permit, or a
  claim of camera playback.
- Neon XHigh read-only audit `agy-261201223210-947f4c` timed out without
  a verdict. The Windows guest was not started.
- All 168 source tests passed. Engineering preview
  `output/XAVC-S-Writer-offline-preview-win64-r15.zip` has SHA-256
  `df428544d3cd6cfe459b2748f0957b969479820eb6208dfbf10f5579f3f7f578`.
  On the non-elevated development host, from a Unicode extraction with
  a tested write-deny ACL and Windows-only `PATH`, the calibrated
  observer recorded no additional windows in the media success and
  error cases; all 281 extracted files remained unchanged. See
  `output/r15-console-ee274093.json`. This is not clean-Windows or
  camera acceptance.

## Replacement identity evidence reader

- Added a test-only comparator for the exact target/stage/backup
  placements and native probe outputs. It reports payload layout
  separately from identity relations; it never uses an API return code
  or matching hashes to infer identity. FileIdInfo unavailability is
  explicit, and the three legacy-family readings are correlated.
- Same-directory and cross-directory NTFS replacement and independent
  cross-process reopening produced the expected mappings in all four
  measured views. A same-byte file recreated at the original name,
  while the old file remained under a different name, was distinct in
  all views. In a separate closed-handle NTFS control, twelve
  consecutive delete/recreate pairs with the same name and bytes also
  had distinct IDs in all four views; this does not establish that
  reuse is impossible. Synthetic controls cover legacy collision,
  scope changes, malformed evidence and FileIdInfo error 87. All 178
  source tests passed. No physical card, VM, mount or remount was
  involved; r15 was not changed.
- Neon scoped design review `agy-261201224422-fee253` reinforced that
  same-session agreement cannot establish stability after remount or
  exclude identity reuse. Implementation review `agy-261201224738-e3a92d`
  identified gaps in malformed probe validation and unknown-layout
  diagnostics. Follow-up `agy-261201225135-3ba0c8` confirmed that the
  fixes address all three findings. This reader has no volume or write
  APIs and does not satisfy the native exFAT write gate.

## Separate Windows 10 installation-media control

- A separate test guest lives at
  `E:\XAVC-Offline-Windows-Lab-20261202\win10-ltsc-control-77bd7df7df`.
  The Microsoft Windows 10 Enterprise LTSC 2021 Evaluation x64
  optical image was received over HTTPS from Microsoft's download
  endpoint. It is 4,898,582,528 bytes, archived read-only, and was
  never mounted on the host. Recorded SHA-256:
  `e4ab2e3535be5748252a8d5d57539a6e59be8d6726345ee10e7afd2cb89fefb5`.
  No independent published whole-image digest was obtained. Offline
  archive inspection found both WIMs; the two setup executables and
  the x64 EFI loader had valid timestamped Microsoft signatures.
- The only guest hard disk is a fresh 64 GiB sparse VMDK with a
  single local extent and no parent or raw extent. Exact powered-off
  topology and single-name backing paths were checked before launch.
  NIC, USB, shared folders and guest-integration features remain
  disabled. Neon audit `agy-261201225609-103ef7` required a second
  check after Workstation serialized its defaults and recommissioning
  the later exFAT disk separately.
- The first headless start stopped during NVMe device initialization
  because no PCIe slot was available (`vmware-0.log`). The
  [isolated SATA template](fixtures/xavc-win10-control.vmx) then
  started successfully. `vmware.log` records only the intended SATA
  optical and system devices, Secure Boot approving the optical EFI
  image, and a subsequent boot timeout before Setup was reached.
  `vmrun captureScreen` required guest authentication; no credentials
  or Tools were supplied. The test guest was powered off at that
  firmware state. Both original Windows 11 guest backing hashes
  remained unchanged, and neither physical card was accessed.
- No installation, licensing or onboarding was completed; no VM was
  left running. No scratch disk was attached, and there is still
  no guest application run or exFAT replacement evidence. Before
  restarting, audit any rewritten VMX defaults again. A later LTSC
  result cannot stand in for Windows 11 or a camera.

## Guest-ready window-observation kit

- Added a separate Windows x64 native observer and PowerShell 5.1
  runner. The observer imports only three Windows DLLs (KERNEL32,
  USER32, msvcrt) and does not use Python or Qt. It checks the PE
  subsystems and observes startup, normal media and expected media
  failure on a never-activated desktop. Fast and slow real bundled
  console programs, started from a console-less parent with NUL
  streams, positively calibrate before and after.
- With the original r15 ZIP, the final medium-integrity development
  host control observed both quick console calibration cases (63 and
  110 ms for their entire jobs). Normal and error paths had no
  additional or unidentified windows on the private desktop. The
  read-only Unicode extraction retained all 281 program files
  unchanged. Separate fresh application reports verified ten video
  frames, 16,016 audio sample frames, all three output hashes and
  expected failure without candidate output. The two report digests
  appear in the host control `acceptance.json` at
  `%LOCALAPPDATA%\XavcPreviewLab-192a61265a5a4756b521260f1c0d87f3`.
- Negative controls rejected the wrong archive digest, a parent
  traversal entry before extraction, and the development user in
  candidate-guest mode. All 178 Python tests passed; the application
  ZIP remains unchanged. Neon design/implementation reviews
  `agy-261201230831-a9d444`, `agy-261201231542-a65822` and
  `agy-261201232640-66a513` reviewed the checks and evidence limits.
- Read-only `E:\XAVC-Offline-Windows-Lab-20261202\preview-r15-guest-control-r2.iso`
  SHA-256 `5e52a258a2fd34e9fac3b2f39e4cd9dbfe2c749433c0e29360b71898ebef1397`.
  All five transferred files were independently extracted without
  mounting and matched their expected hashes. The observer SHA-256
  is `6bdf6d60497d716eadfbd1c38a10b38a0cdd266b98616cb4629926d880c0689a`.
  Neither guest was started or given the ISO. A private-desktop pass
  cannot observe Windows Terminal brokering outside that desktop;
  this is neither a clean-guest result nor an interactive UI, exFAT,
  or camera qualification.

## Standalone native storage probe

- The [test-only probe](../src/gui/tests/native_storage_probe.md) has no
  device discovery, mounting, formatting, cleanup or release-writing
  entry point. Host mode uses a new OS NTFS Temp child. Guest mode
  requires a separately verified virtual backing, explicit vol GUID
  and serial, standard VMware guest token, exFAT/128 KiB, and an
  independently retained nonce matching a readonly scratch marker.
  It refused guest mode on the development host before inspecting the
  proposed volume. These checks do not attest backing or passthrough.
- The final NTFS matrix measured actual `ReplaceFileW` success in
  same-directory, cross-directory (262,147/262,151 bytes) and
  delete-sharing original-handle cases. Denied original delete sharing
  and an open shared stage both returned Win32 32; files, identities
  and directory listings remained unchanged. Occupied backup was a
  preflight refusal with no API call. Same-byte name recreation with
  the original preserved gave distinct native IDs at the new name.
- The offline parser independently confirmed payload hashes, native ID
  relations and directory placements from
  `output/gui-native-storage-control-20261202/final/ntfs-control.tsv`.
  The test-only executable SHA-256 is
  `f74d580407331b276098c4fae1c78d598788ff69979cb5eec8b6142ced5cf678`.
  Parser controls preserve error 87, separate API failure from the
  measured disposition, reject incomplete reports, and preserve
  reopened rows, volume flags and immediate-after comparisons without
  attesting remount. All 182 source tests passed.
- Neon design/implementation/follow-up jobs
  `agy-261201233238-c2ea1f`, `agy-261201233814-84c857`,
  `agy-261201234355-4ef1c6`, `agy-261201234723-0ecfa2`
  reviewed the confinement and evidence representation. No guest was
  started, no scratch disk provisioned and no physical card accessed.
  Native exFAT, remount, fault injection, and camera evidence remain
  open; the engineering application ZIP was not changed.

## Unattached scratch disk and identity witnesses

- Created a separate 1021 MiB VMware `scratch.vmdk` in
  `E:\XAVC-Offline-Windows-Lab-20261202\scratch-exfat-34786642c546`.
  The 196,608-byte sparse backing passed VMware's chain check and has
  one local `SPARSE` extent, no external parent or raw extent. Its
  SHA-256 is `c4b24dde53f72e6854c42427aad2afd096194e6f789ca09ca8036b6cc2dd8c74`.
  7-Zip streamed exactly 1,070,596,096 logical bytes as a regular
  file without mounting it; each byte was zero. Independently
  generated zero-stream SHA-256 matched the retained receipt.
- `scratch-plan.json` in that directory was retained read-only with
  SHA-256 `7d9840f168041562ce5bb8ba48c8a89ff72a4720df815bf83e48be0b09af7354`.
  The backing is also marked read-only and still matched the receipt.
  A VMX comparison against a hypothetical in-memory proposal accepted
  only the two additional `sata0:2` settings for that exact backing.
  The actual Windows 10 and Windows 11 VMX hashes did not change;
  no VM ran and the scratch file was not attached or mounted.
- The [attachment evidence protocol](../src/gui/tests/scratch_attachment_probe.md)
  separates host backing witnesses, powered-off VMX delta, guest RAW
  observations, and post-format disk/partition/volume association.
  Negative controls reject equal capacity with different VPD,
  controller mismatch, extra devices, baseline drift and an
  uncorrelated volume GUID. The collector refused the development
  machine before calling the disk inventory providers. There is no
  positive guest observation of VPD, controller or filesystem.
- All 188 source tests passed. Neon audits
  `agy-261201235236-3d54ba`, `agy-261202000216-4a9e7d` and
  `agy-261202000726-5d9c87` reviewed the gates and fixes. The tools offer
  no attach, format or write permission, and cannot attest runtime
  backing or remount. No real card was accessed.

## Independent replay of the r15 source archive

- Verified the pinned r15 ZIP, all 62 declared source members
  (59 application/test files, two media source archives and one
  third-party source archive), and both packaged media binary hashes.
  Tests ran under locked CPython 3.11.13 with `-I -B` from an empty
  directory outside the repo, using the newly extracted source tree.
  The extraction had no original research tools or private card
  snapshots.
- The first replay using only bundled FFmpeg/ffprobe and Windows on
  `PATH` reported 163 tests, 16 error records and 15 skips. Ten AVC
  integration tests still selected by `PATH`. Errors included the
  raw PCM output used by test assertions, `aevalsrc`, and unavailable
  fixture encoders/demuxers. This is not a full pass for the bundled
  media profile. The preview does not accept standalone MJPEG input;
  a test using an external decoder does not add input support to r15.
- With the broader development FFmpeg explicitly supplied for
  fixtures and assertions, and bundled FFmpeg/ffprobe still selected
  for the app backend, the unmodified extracted source replay passed
  (168 tests, 5 private-snapshot skips). Do not infer that every case
  exercised the bundled binaries. Separately the worktree AVC test
  now respects `XAVC_TEST_FFMPEG` and `XAVC_TEST_FFPROBE`; all 11 AVC
  tests passed using only the r15 pair and Windows-only `PATH`.
  All 188 worktree tests passed with the normal development tools.
  This test-entry change is not in the existing r15 ZIP.
- Logs: `%LOCALAPPDATA%\XavcSourceReplay-e843d9fff6a748c192fb079ac6842b5d`.
  Neon design/follow-up audits `agy-261202001612-398d13` and
  `agy-261202002542-17b23c` reviewed the evidence boundaries.
  The archive and application runtime were not changed, and no live
  card or VM was accessed. This is not a bit-for-bit independent build,
  clean Windows result, legal release clearance, or write qualification.

## r16 extracted-ZIP and archived-source controls

- `output/XAVC-S-Writer-offline-preview-win64-r16.zip`, SHA-256
  `e58f2f9c6d82d42923545f01604c3144f72c7455d0d626ef2628ce2867332e83`.
  Media tools were rebuilt offline from the two pinned source archives,
  sealed against the exact component profile, and passed five local
  prepare/decode presets. The archive build is not claimed to reproduce
  the earlier Git checkout build byte for byte. An altered x264 archive
  and reuse of the stale r15 kit manifest were separately refused.
- The actual extracted r16 build passed the medium-integrity development
  host control (Windows 10 build 19045). Program writes were denied,
  all 291 Unicode-path program files stayed unchanged, and the private
  desktop showed no extra window in startup, media success and media
  failure. Both fast positive console controls were observed; the
  successful report proved 10 decoded frames, 16,016 PCM frames, and
  three matching asset hashes; the failed report left no asset.
  Evidence: `%LOCALAPPDATA%\XavcPreviewLab-02a8b54adc1c4a7dbc055e9ca5eb738d\acceptance.json`.
- Independently matched all 72 extracted source members and both media
  tools to their manifest. The extracted source suite ran 190 tests
  with five private-fixture skips under the locked CPython environment
  and Windows-only `PATH`, using bundled tools for the backend and
  explicit broader development tools as test fixtures. Eleven extracted
  AVC tests passed separately with only the bundled media pair.
  Evidence: `%LOCALAPPDATA%\XavcR16SourceReplay-28ab4e43287f429d838dceb9ff9b3602`.
  This host had operational network interfaces and installed tools;
  it was not a clean guest. Private-desktop observation has the same
  outside-desktop console limitation as the r15 control.

## Adversarial append-date tests

- The 10:35 UTC+8 saved captures `snap_20261202T103533_713a224dc6`
  (CFexpress) and `snap_20261202T103534_a8eb56b250` (SD) retain all
  four primary catalog hashes from the 06:31 captures. CFexpress read
  as inconsistent; SD read as structurally healthy. The [rejection
  audit](gui-writer-rejection-audit.md) details the provenance of each
  gate and the historical C0010 physical counterexample to a strict
  date ordering rule.
- The worktree removed the local date-order rejection after r16.
  Synthetic SD and CFexpress fixtures cover equal local milliseconds,
  wall-clock reversal with opposite UTC ordering, and malformed dates.
  The read end sees the same movies for three distinct creation-header
  variants, while the candidate verifier enforces the selected encoding.
  Against the saved SD inventory, all five presets produced complete
  `catalog_candidate` jobs dated earlier than the latest old item;
  against the saved CFexpress inventory, 4K29.97/60M generated verified
  media but returned `catalog_rejected` for the old catalog conflicts.
  All jobs remained non-writable and snapshot catalogs were unchanged.
  Evidence: `%LOCALAPPDATA%\XavcAppendChallenge-5f55p5wy\report.json`.
  The worktree suite passed 192 tests, and the focused 12 catalog tests
  also passed after strengthening the three-header differential.
- Read-only parallel Neon audit jobs `agy-261202023733-f5a999` (r16
  host control) and `agy-261202024112-381ec6` (date evidence) timed
  out without a final result. Neither is counted as a passed audit.
  Neither card was written to, and no new camera evidence was obtained.

## File-only MXF coexistence and r17 preview

- A stable `CLIP/C0001.MXF` through `C9999.MXF` with no catalog
  reference is no longer, by itself, a reason to reject an offline
  XAVC-S append. The browser retains the MXF row and missing XML/DB
  diagnostics; the candidate report carries a count even with detailed
  validation off. Same-stem files remain distinct. The allocator
  reserves the number, and no MXF payload is opened, copied, generated,
  added to a receipt, or touched. Cataloged MXF, unexplained references
  and separate MP4 mismatches still block preparation of new catalogs.
- Against both synthetic layouts, the normal prepare/receipt pipeline
  selected `C0004` with a file-only mixed-case `C0001.MXF`,
  `TAKE/c0002_staged.bin`, and `DCIM/C0003.TXT`. Source catalogs
  and all three files stayed byte-identical. A same-stem MXF alongside
  an independently complete MP4 does not take ownership of that MP4
  or its assets and cannot cause the accepted job to reuse the number.
  Negative tests include a same-stem missing MP4, XML/SIDB MXF
  references, noncanonical MXF names and a changed live MXF versus
  the capture. Both layers now use one number-reservation policy.
  Worktree source suite: **195 passed**.
- Replaying the saved CFexpress capture classified only `C0001.MXF`
  as inventory-only. The three independent MP4 conflicts (`C0001`,
  `C6364`, `C6365`) and the 29 browse rows remain; the SD capture
  still has 52 rows and no catalog conflicts. Neither live card was
  accessed in this replay or changed in this milestone.
- Neon design audit `agy-261202025656-432d14` called out the number
  reservation mismatch between browser and stage, warning preservation,
  same-stem non-substitution, related XML references, capture drift
  and unresolved SIDB records. Global scan issues remain blocking,
  and the independent catalog stage still checks support shapes that the
  browser does not attest. Follow-up `agy-261202030445-ef9de4` confirmed
  the shared allocator and offline containment; some cataloged or
  dangling MXF references are rejected only at staging, not by browsing.
  The follow-up also distinguished the same-stem unit test from the
  end-to-end tests on synthetic empty catalogs.
- `output/XAVC-S-Writer-offline-preview-win64-r17.zip`, SHA-256
  `d3e40c30e7c164d881bd6ba6a8771db532cbab0cdc4e80c06c0f09b64e6b05bb`.
  The engineering preview includes the date correction and file-only
  MXF handling. It remains write-disabled. The extracted GUI startup,
  transcode success and deliberately failing media paths passed the
  same Windows 10 development-host control as r16: all 291 files
  in the protected Unicode program directory were unchanged and
  no additional window was observed on the calibrated private desktop.
  Evidence: `%LOCALAPPDATA%\XavcPreviewLab-5728fc62884d4c5486e2aba2b2085690\acceptance.json`.
  The standalone GUI controls do not perform an append; the dual-layout
  append proof comes from source-level tests on synthetic fixtures. The
  extracted-source replay ran 195 tests, 189 passed and six private
  snapshot cases skipped. Evidence:
  `%LOCALAPPDATA%\XavcR17SourceReplay-3dd22aa116984688896efdcef5b7fbb3`.

## User report on the two existing cards

On 2026-12-02 the user confirmed both connected cards work normally on
the camera. The existing SD clips mostly play (the workspace already
has separate SD observations). The existing CFexpress non-MXF clips
also almost all play; the user did not previously record per-clip
results because only minor layout differences were expected. There is
no clip list, exact firmware, or newly generated clip in this report.
This evidence directly contradicts interpreting the current CFexpress
scan's `inconsistent` label as a camera malfunction. It does not
authenticate the missing same-stem MP4 or establish new-write
compatibility. Keep one media generator and limit CFexpress-specific
verification to the layout and append differences unless a controlled
same-media comparison demonstrates otherwise. Do not ask the user to
repair or format a normally functioning card on the basis of this scan.

## CFexpress gap-preserving append and native batch control

- From the new read-only snapshots, both catalogs could be parsed on
  CFexpress. Offline append now leaves its XML-only `C0001` and `C6364`,
  database-only `C6365`, and their missing assets unchanged. Old canonical
  names reserve their clip numbers whether or not media are present.
  Cross-clip references, disagreements for jointly cataloged movies,
  and changes since a live capture still reject. The browser continues
  to display the differences. The scoped Neon review
  `agy-261202032543-32ee28` identified the need to reserve catalog-only
  numbers and measure asset drift since capture.
- New `xavcui.batch_commit` exercises `ReplaceFileW` with full batches on
  disposable OS NTFS replicas only. It claims the target once, flushes
  local intent records before artifact and replacement operations, keeps
  before-catalog copies, stages and verifies new media before no-overwrite
  placement, and rechecks destination and backup identities and bytes.
  A handle deliberately
  denied replacement of the second catalog: it returned stopped, retained
  the partially applied state and journal, and did not auto-repair.
  Audit `agy-261202033511-d6532e` prompted source-identity pinning,
  recorded backup readback, differential journal status and the
  additional test that changed inputs never appear as final media.
- The five December 2 media sets were verified again and committed with
  identical MP4 hashes on both NTFS replicas built from the card catalogs.
  CFexpress grew from 26 to 31 DB movies, SD from 52 to 57; existing DB
  records were byte-identical. The replicas did not copy existing user
  media. Hardened transaction replay:
  `output/camera-native-batch-replay-o89muq13/report.json`. The normal
  backend also returned `catalog_candidate` for the saved CFexpress
  inventory without hiding its catalog differences.
- The standard session could create a disposable blank VHD, but Windows
  refused even read-only attachment of that exact file (HRESULT
  `0x80070522`, required privilege not held). There was no isolated
  native exFAT write test, and no card was written. The four live primary
  catalogs matched their 11:25 local-time snapshots after the controls.
  The published GUI remains write-disabled.

## Audits and remaining gates

Read-only Gemini checkpoints ran in parallel with local verification:
browser (`agy-261201161754-3f1796`), UI (`agy-261201162903-beddcd`), catalog
integration (`agy-261201164022-c6eb49`), media checks
(`agy-261201165135-82f1b5`), and preview packaging
(`agy-261201171124-3d5fb0`, `agy-261201172220-592e2a`). Separate user-authorized
UI coding jobs did not change the backend.

**Historical preview checkpoint.** The already-built r17 ZIP was read-only.
The lack of an isolated scratch-volume run applied to the earlier experiment;
it did not block the later source app or constitute a camera requirement.
See the next section for the physical write and playback results. Clean
distribution-machine and cross-monitor testing and formal dependency/license
review have not been completed.

## 2026-12-02: GUI append and physical media trial

- The source GUI enables explicit append after verified local preparation
  against the same initialized card. Both catalogs are replaced with
  `os.replace()` after verified local NTFS backups and media readback:
  `DATABASE.BIN`, then `MEDIAPRO.XML`. The two replacements are separate
  operations; there is no automatic rollback or power-loss guarantee.
- SD G: committed `C0002`, `C0003`, `C0006`, `C0011`, and `C0012` and read
  back all 15 resources plus both catalogs. Before/after captures
  `snap_20261202T120831_9721a6e7af` and
  `snap_20261202T120903_5851cc2bb1` showed 52 -> 57 rows, no deleted
  inventory entries, and only the two expected existing metadata files
  changed by hash. Journal: `batch-765e90e10c8d472aa2c0145ac3cf1dcc.jsonl`
  in `%LOCALAPPDATA%\XAVCWriter\card-writes`.
- CFexpress F: failed staging the first video before creating any final
  clip path or reaching either catalog replacement. Both live catalog
  hashes remained unchanged. Windows logged Disk 153 for that device
  and temporarily reported `Full Repair Needed`, then `Healthy/OK`.
  No repair was run. The first attempt's staging directory and journal
  `batch-c20fe292e55c43de826a20c0e2991f63.jsonl` were preserved.
- The physical batch used the same backend as the GUI, driven by a
  pinned local replay. The filesystem readback does not establish
  unplug/power-loss recovery.
- SD camera feedback on 2026-12-02: the user reported that all six
  clips they tested played correctly. The deployment journal records
  five new clips; the feedback did not specify six file IDs, so no
  sixth deployed clip or per-file mapping is inferred. Audio, seeking
  and playback after database repair were not reported separately.

- CFexpress was retried with the same volume GUID and unchanged catalog
  hashes. Windows health labels were not used as an admission condition.
  One retry stalled on the first staged video while Windows logged
  UASPStor 129 resets and Disk 153 I/O retries. The writer was stopped
  before publishing media or replacing catalogs. Its journal
  `batch-5fa140b8171e4ab9baaf0865623a7bf6.jsonl`, local backups and pending
  claim were retained. Catalog hashes were checked before the retry;
  no post-interruption readback is claimed.
- A further CFexpress retry journaled UTC and monotonic timestamps.
  `C0002.MP4` staging began at `2026-12-02T04:44:39.339Z`; UASPStor 129
  and Disk 153 occurred at 04:44:55Z, with no 1 MiB progress checkpoint.
  The copy then returned Python `Errno 22` (`Invalid argument`); the
  underlying Windows error was not recorded. The drive disappeared after the error,
  so post-interruption catalog readback could not be performed. The journal
  is `batch-f4d054432070479286ebb9dc2fcd13aa.jsonl`.
- After switching the CFexpress reader interface, the failed staging directory
  was verified to contain no published media and was removed. Five clips
  (`C0002`, `C0003`, `C0006`, `C0011`, `C0012`) were rebuilt from the
  surviving media and the verified catalog candidates. The card commit completed
  with readback of all 15 media resources and both catalogs. Journal:
  `batch-94d5d21f91194b08874738994f667367.jsonl`. Pre/post snapshots:
  `snap_20261202T130852_c1e2d488c1` and
  `snap_20261202T130912_38de277305`; the post-snapshot reports
  `inconsistent` with 36 rows and no global scan issues because of
  pre-existing catalog gaps. It is not a failure of the new clips. The
  manifest diff has five XML additions, ten media additions, no removals,
  no changed media, and only the two expected catalog metadata changes.
  Final SHA-256: `PRIVATE/DATABASE/DATABASE.BIN`
  `f623feeecf4f75ecfc0c1a9cb04a53f98b944f1a737915eaa6761c53f14e1f96`;
  `M4ROOT/MEDIAPRO.XML`
  `3538419bc421fd0c2f9edf2cffdffab7f13c246eea0cd3c43e57b0d03ab3d69d`.
- ILCE-7M4 camera feedback: all five CFexpress color-bar clips dated
  2026-12-02 were listed and played correctly. The rates below are approximate.

| CFexpress clip | Video | Mbps |
| --- | --- | ---: |
| `C0002` | 2160p29.97 | 60 |
| `C0003` | 1080p29.97 | 16 |
| `C0006` | 1080p29.97 | 50 |
| `C0011` | 1080p59.94 | 25 |
| `C0012` | 1080p59.94 | 50 |

The Windows I/O failures above are observations from this host and reader
connection. They do not establish a CFexpress, exFAT, or `os.replace()`
restriction, nor identify the failed component or prove a reboot would
have resolved it. Per-block tracing was diagnostic; the block size is
not a compatibility requirement. No repair or format was run.

ILCE-7RM5 remains unverified; BIONZ X and BIONZ XR2 were not tested.
No result is asserted for unplug/power loss, automatic recovery after
only one catalog changed, long clips, seeking, silence, interlaced input,
non-16:9, BT.601, or independent full-duration/audio checks.

## Portable r21 engineering builds

| Archive under `output/` | Physical write | SHA-256 |
| --- | --- | --- |
| `XAVC-S-Writer-offline-preview-win64-r21.zip` | Disabled | `c917712697c427918451b00e2ce68c11dc48947433220cf84060df081f2b10f9` |
| `XAVC-S-Writer-engineering-writer-win64-r21.zip` | Enabled for explicitly confirmed, verified jobs | `60369e87990a29aab3f8b6ca064bff000fa87e18189cfe2c9f91e55eb9aab0f0` |

Both are windowed, installer-free ZIPs with a bundled Python/Qt runtime
and a media kit rebuilt from the locked FFmpeg/x264 archives. The frozen
capability is compiled from the exact edition source shipped in each ZIP.
For both packages, extraction to a path with spaces and non-ASCII characters,
edition self-tests in both directions, GUI startup, successful transcoding,
and expected media errors passed on the development host with Python and
FFmpeg absent from PATH. Calibrated private-desktop tests on that host
observed no additional console window in either application run. There was
no packaged physical write or separate clean-Windows run in this checkpoint.
Workspace regression: 210 passed. Writer ZIP corresponding-source replay:
204 passed and 6 skipped because the private card snapshots are not shipped.

Neon focused read-only audit `agy-261202060214-c4cc2d` reviewed the
edition and package alignment. Local verification confirmed independent
source copies, rejection of a writer build without a media kit, exact
edition source in each ZIP, and case-insensitive collision rejection by
the archive verifier. Both opposite-edition runtime checks were exercised
after extraction. The earlier broad audit and repository-reading
follow-up timed out and are not counted as approvals.

## r21 isolated Windows acceptance kit

- The independent [Windows runner](../src/gui/tests/clean_windows_preview.md)
  now supports both r21 editions. It verifies SHA-256 before extraction,
  checks the declared and actual edition in both directions, confirms the
  extracted program tree denies writes, and compares the full tree after
  running the native console observer and checking the local media reports.
  Both cases run without selecting a card. The runner and observer do not
  grant permission to write camera or scratch media.
- Both development-host controls passed: the expected edition self-test
  exited 0, the opposite test exited 1, media reports verified, and all
  295 extracted program files remained unchanged in each run. Acceptance
  reports are under `%LOCALAPPDATA%` in
  `XavcPreviewLab-55d9f86f995e43da9e5b36805cb1bd25` (preview) and
  `XavcPreviewLab-b96ec46824d841469647187849bce8bc` (writer).
  Separately, selecting the writer edition for the pinned preview ZIP and
  supplying an incorrect ZIP digest both failed as expected.
- Read-only UDF transfer ISO:
  `E:\XAVC-Offline-Windows-Lab-20261202\r21-dual-edition-control.iso`,
  SHA-256 `236ed98ae9fcc3cd626c878c21777c0709365b275954e9f8a49c63d6c6b2bf4e`.
  All six files were independently extracted and hash-compared against
  their sources. The observer SHA-256 is
  `c4f8ab7dec73c82047af50d7b088d80eea3083fc8ed6c05b50f6a3ecac0329cc`;
  the runner SHA-256 is
  `3419c8be51e249a38f987ec4890d08347b3e031de8f7722812693e06ca95ed04`.
- Neon audit `agy-261202060939-8564f1` reviewed edition, optical transfer,
  isolation, and what the result can support. The host results are
  explicitly `development-host-control`. The VM was not booted and
  no clean-guest, physical-card, or camera evidence was collected here.

## 2026-12-02: long-clip and seek trial

- One 138.138-second 1920x1080p29.97, 16 Mbps XAVC-S clip was appended
  per card. The synthetic source contains moving test graphics, a
  running elapsed-time display (not camera timecode), and 48 kHz PCM
  tones: 440 Hz left at the start of each four-second cycle and 880 Hz
  right two seconds later. Each candidate has 4,140 frames and exactly
  6,630,624 stereo sample frames. The decoded PCM matched between cards;
  five spread-out test windows verified the inactive channel stayed
  silent. The two jobs independently encoded the same input and have
  different video payloads and MP4 hashes. This is not a same-bytes
  media comparison or a stress test of other presets.
- Candidates were prepared with the r21 corresponding source and
  sealed media kit. Before physical submission the workspace writer
  fixed a string-vs-integer reservation check in the fresh scan:
  a newly occupied clip number now blocks both the GUI commit and the
  pinned replay even when the exact target MP4 does not exist. The
  regression creates a same-number MXF in a disposable directory
  between preparation and submission and proves no commit is called.
  A separate replay preflight control refused catalog-reserved `C0002`
  before journal access. Neon review: `agy-261202062633-04ecf2`;
  the long-clip protocol was reviewed in `agy-261202061708-b5186d`.
- SD was written and checked before CFexpress. The workspace backend
  was used for submission, not the frozen executable. Both final
  clips and all four updated catalog files were independently hashed
  from their live paths; this was same-mount readback, not a remount.
  New resources were limited to one MP4, sidecar and thumbnail per
  card. All existing database records were byte-identical at their
  original slots. The non-catalog metadata hashes and media
  size/mtime inventories showed no changes or removals, and all
  pre-existing CFexpress scan diagnostics stayed the same; no MXF
  payload was opened, and no repair, deletion, or formatting ran.

| Card | Clip | DB movies | Pre-write snapshot | Post-write snapshot | Journal |
| --- | --- | --- | --- | --- | --- |
| SD `G:` | `C0013` | 57 to 58 | `snap_20261202T143011_eb6c447e71` | `snap_20261202T143025_e375b70560` | `batch-70e9471f52134644b592b504fd760def.jsonl` |
| CFexpress `F:` | `C0007` | 31 to 32 | `snap_20261202T143012_945e743d4b` | `snap_20261202T143039_55448f1880` | `batch-4e25d97c08774f3e98d5cb626e27ca04.jsonl` |

Local artifacts under `output/xavc-long-seek-20261202-hmzvsi39/`
include the source recipe, offline A/V measurements, and the per-card
readback reports. The before snapshot for CFexpress differs from the
short-trial after snapshot only in `DATABASE.BIN`: records for `C0004`
and `C0005` disappeared, and records for `C0011` and `C0012` appeared
in two different slots before this trial. There were still 31 movies
and no change in files, and the cause of the catalog-only change was
not observed. The new append was based on the newly read catalog,
not the previous snapshot.

Camera result: the user reported both clips normal (SD `C0013` and
CFexpress `C0007`). This confirms playback of both trial clips. The report
did not separately confirm thumbnails, forward/backward seeking, playback
through the end, stereo channel separation, a repair prompt, or the firmware
version.

The updated engineering-writer package
`output/XAVC-S-Writer-engineering-writer-win64-r22.zip`
contains the fresh-scan reservation fix; SHA-256
`5fe6175f996aacc888f12778348c6152a89138db24716bf1e661c46efeeae271`.
All 211 source tests passed. The r22 development-host control passed
both edition checks, the read-only program-directory check, and the
media/console tests, preserving all 295 program files. Evidence:
`%LOCALAPPDATA%\XavcPreviewLab-debed0ccecba422497503bb49000e8ac\acceptance.json`.
It was not used to write the two trial clips, and it has not yet run
in the clean Windows guest.

## 2026-12-02: local writer process termination

The production commit path was exercised in spawned Windows processes
with a disposable NTFS directory standing in for the mounted card.
Only volume binding was substituted; media publication and catalog
replacement used real filesystem calls. The parent waited for a
checkpoint signal, killed the writer without unwinding it, and read
the results independently. Neon reviewed the protocol in
`agy-261202064024-53e41f`.

| Kill checkpoint | `DATABASE.BIN` | `MEDIAPRO.XML` | Last journal event |
| --- | --- | --- | --- |
| Before database replacement | Original | Original | Database replace intent |
| After database readback, before XML replacement | New | Original | XML replace intent |
| After XML replacement returned, before its readback | New | New | XML replace intent |

In all three cases the newly published media stayed in place, both
verified host backups and the pending claim survived, and the journal
did not mark the batch complete. A second commit with spare clip names
and the correct current hashes was refused by the retained claim.
This is local host-process termination evidence, not an exFAT fault,
card ejection, power loss, or camera recovery test. No physical card
was accessed.

## r22 read-only transfer image

Created the 70,189,056-byte UDF image
`E:\XAVC-Offline-Windows-Lab-20261202\r22-engineering-writer-control.iso`.
The host file is read-only, and an independent archive reader reported
a read-only UDF partition and exactly three files. All three SHA-256
digests matched their previously recorded host pins: the r22 writer
ZIP, native observer, and PowerShell runner. The ISO SHA-256 is
`95fbc65e862f97a690e0edd4a3ac5afa895413cc6803cb55323ab05001bac98e`.
The [pinned guest instructions](../src/gui/tests/clean_windows_preview.md#pinned-r22-writer-control)
verify the runner itself before executing it.

At transfer-image preparation the dedicated Windows 10 LTSC VM was powered off. Its existing
installation ISO matched its recorded hash; its VMX still specifies
only the installation ISO and a file-backed system VMDK, with NIC,
USB and host sharing disabled. The VMDK descriptor has one local sparse
extent and no parent or raw extent. Setup and the standard-user baseline
are still pending. The transfer image was not attached, no guest test
was run, and no physical card was accessed.

Neon `agy-261202064645-9c0a41` timed out during its response; its
partial observations are not a completed review. The guest instructions
require independent installed-software and VM configuration baselines:
the runner's original-PATH checks do not inventory installed runtimes,
and its interface checks do not establish that NIC or integration
devices are absent. The candidate runner result remains distinct from
interactive display scaling, physical writes, and release acceptance.

## r22 VMware Tools guest control

The existing SATA guest ran Windows 10 Enterprise LTSC 2021 Evaluation
x64, build `19044.1288`, with VMware Tools `12.4.0.23259341` and
Visual C++ x86 and x64 redistributables `14.36.32532`. No external
Python, Qt or FFmpeg commands were located on its PATH. The interactive
test used a medium-integrity filtered administrator token, not a
standard account. No network, USB or host share was added; the package
and observer came from the pinned read-only optical image. No physical
card was accessed or attached, and no new VM was used.

The guest's PowerShell execution policy remained `Restricted`; this
was not a run of `run_clean_windows_preview.ps1`. VMware Tools ran
short independent control commands. A single oversized VMware CLI
command failed in the host with `Buffer too small`; no application
result was inferred from it. The shorter calls verified the same
ZIP and observer pins before extracting to a read-only Unicode program
tree, then:

- The writer edition check exited 0 and the preview edition check 1.
  Both modification and new-file attempts were denied. The before
  and after program inventories matched for all 295 files.
- The native observer's four positive controls found their console
  windows. Its startup, successful transcode and expected media error
  cases each showed only the Qt window on its private desktop and
  no console. The observation ended with `verified` set to 1.
- Both media job reports were non-writing. The successful job reported
  10 decoded video frames and 16,016 audio sample frames; the MP4, XML,
  and JPEG were copied back and matched their recorded SHA-256 and size.
  The negative job recorded the expected ffprobe failure.

Raw evidence is in
`output/e-lab-cleanup-20261203/r22-win10-tools-run-09d9c9622dd1`
(copied and hash-checked before the E: lab cleanup);
the observation SHA-256 is
`41286f5580945754655d27852d1b94d34c0024095a7c0863fcfe857e36f3ddc1`.
Neon audit `agy-261202070957-96bbd7` reviewed the limits of this
guest setup. The result is a VMware Tools guest control only, not a
pristine or standard-user guest, interactive cross-screen scaling,
physical write, or release qualification.

## r22 standard-user checkpoint

On 2026-12-02 the same Windows 10 LTSC `19044.1288` guest ran the
unmodified pinned `r22` optical runner as a temporary local standard
user. Windows secondary logon placed the process in interactive
session 1 with medium integrity and no Administrators group SID. The
launch read and hashed the original runner bytes and invoked the
verified text as a PowerShell script block; no execution policy was
changed. The temporary account was disabled after the evidence was
collected. No new VM, physical card or virtual scratch disk was used.

The runner reported `checks_passed: true` in `candidate-clean-guest`
mode. No active non-loopback interface or external Python, Qt or FFmpeg
command was found. The read-only Unicode program tree retained all 295
files. The expected and opposite edition checks exited 0 and 1.
The observer detected the four calibration console windows, but no
console window on its private desktop during the app baseline,
successful transcode or expected media failure. The runner also
verified both non-writing jobs and all three success output hashes.

Evidence:
`output/e-lab-cleanup-20261203/r22-win10-standard-d80ab0c418`
(copied and hash-checked before the E: lab cleanup).
The `acceptance.json` SHA-256 is
`998563467bb0c2a7d7f7f395bb856fbd37a73b30cf1626c9ae01b00d32317e91`;
the copied observation and both job-report hashes match that report.
At the checkpoint, all 212 source tests passed with `test311`.

This closes the standard-user engineering check on the available VM.
`clean_guest_qualified` remains false: VMware Tools and the x86/x64
VC++ redistributables are installed. The result does not cover a
pristine Windows install, physical cross-monitor scaling, a write
from the frozen app, or public release qualification.

## Late-allocation write-flow refactor

The rewritten GUI route encodes before reading the catalogs. On new
disposable local fixtures, the selected-temp path verified a copy
before publishing, while the direct path encoded via a Windows volume
GUID, then published the original MP4 by a no-clobber rename. Both
paths read the catalogs to allocate a name, published and read back
all three assets before taking the original catalog backups, then
replaced and verified the two catalogs. No production card was touched;
the Windows filesystem controls used local NTFS.

A new same-number MXF blocked publication without changes to the
catalogs. Altering published media before catalog replacement blocked
both replacements. An injected failure of the second replacement
retained the three assets, both backups and the pending claim. A
39-frame encode used the bounded opening probe and still verified
all 39 decoded output frames. The full source suite passed 224 tests,
and the workbench tests passed with Qt process multipliers 1, 1.5 and 2.
Separate synthetic encodes covered ten x264 speed settings on the
1080p29.97/16M profile and all nine non-built-in bitrate/resolution/
cadence combinations at `fast`. These are software results, not
new camera playback results.

In an isolated two-second black-clip control, libx264 with VBR HRD,
16 Mbps average target, 10 Mbps `-minrate` and 25 Mbps `-maxrate`
produced a stream measured at about 24 kbps. Passing unequal FFmpeg
options does not establish a working minimum. The engineering UI
therefore displays actual linked CBR settings, and the backend
rejects unequal rates.

Neon reviewed the phase ordering and probe tradeoffs in
`agy-261202081657-c99d0a` and implemented the two UI milestones.
The later implementation audit `agy-261202083116-6bab8a` did not
return a completed finding report. The focused follow-up
`agy-261202084034-cbcd4d` identified the inherent orphaning tradeoff
of the requested publish-before-backup order and the need to report
retained private objects on failure. A stop now reports possible
stage residue and any retained claim separately from whether final
media publication started.

## Late-allocation physical SD trial

On 2026-12-02 only the SD card `G:` was mounted. Its volume matched the
prior SD witness; the read-only baseline `snap_20261202T164722_8ce4a1b091`
had 58 clips, no scan or capture issues, and no pending write. The first
direct preparation stopped on missing source color tags. Its catalogs
were unchanged and only the run's empty private directory was removed.
The retry explicitly filled the missing tags with the synthetic source's
known Rec.709 interpretation.

| Clip | Workflow | Profile / x264 speed | Video stream measured by ffprobe | After snapshot |
| --- | --- | --- | --- | --- |
| `C0014` | Direct encode to SD, then same-volume rename | 1080p29.97, 16 Mbps CBR / `slow` | 16.29 Mbps, High 4.0 | `snap_20261202T165123_6888780f28` |
| `C0015` | Selected local temp, then copy to SD | 1080p59.94, 35 Mbps custom CBR / `fast` | 35.57 Mbps, High 4.2 | `snap_20261202T165132_409a77e7c3` |

Both five-second clips use the same generated moving picture, with a
low 440 Hz tone in the left channel for one second, then a high 880 Hz
tone in the right channel for one second, repeating. The written PCM
decoded to 240,240 stereo sample frames per clip, with a zero peak on
the inactive channel in the checked windows. Frame and HRD checks ran on
the candidates; the final MP4, sidecar and thumbnail hashes match them.
The sidecar and MEDIAPRO video types agree (`HP@L4` and `HP@L42`).

The production GUI backend ran both jobs from source, not from a frozen
ZIP or GUI click-through. For each, the catalogs were unchanged through
encoding. The commit journal then recorded allocation, all three asset
placements and verified readbacks, both exact original backups, and
DATABASE then MEDIAPRO replacement and readback. Both commits cleared
the pending claim and left no private card stages. All existing
database slots and prior MEDIAPRO materials were preserved. Snapshot
diffs showed no removed files, no prior media size/mtime changes, and no
other non-catalog metadata changes. No existing media content was read
for that comparison. No card repair, formatting or MXF operation ran.

Evidence: `output/sd-late-allocation-20261202-y8pyc2i8` contains both
journals, reports and the synthetic source recipe. Neon audited the
physical-trial evidence plan in `agy-261202084631-7a256c`.
Readback was same-mount, not a power-cycle or remount result. CFexpress
was not connected during this SD trial; see the subsequent physical
trial and combined camera feedback below.

## Late-allocation physical CFexpress trial

On 2026-12-02, the reconnected CFexpress Type A card `F:` matched the
previous volume GUID and serial. The read-only baseline was
`snap_20261202T172920_054acf86e8`, with 101 metadata files captured,
1,123 media/oversize files inventoried without payload reads, and no
capture errors. The synthetic source was the same five-second picture
and alternating stereo tones as the SD trial.

| Clip | Workflow | Profile / x264 speed | Video stream measured by ffprobe | After snapshot |
| --- | --- | --- | --- | --- |
| `C0009` | Direct encode to CFexpress, then same-volume rename | 1080p29.97, 16 Mbps CBR / `slow` | 16.24 Mbps, High 4.0 | `snap_20261202T173226_5a9b10f7a0` |
| `C0010` | Selected local temp, then copy to CFexpress | 1080p59.94, 35 Mbps custom CBR / `fast` | 35.58 Mbps, High 4.2 | `snap_20261202T173235_fc8592cb42` |

Both jobs ran the source GUI backend, not a frozen ZIP. The harness
forbade commit-side catalog reads during preparation and confirmed the
live catalog bytes were unchanged through encoding. Both journals record
live allocation, three media placements and readbacks, two exact local
backups, then DATABASE and MEDIAPRO replacement and readback. Both
commit stages and pending claims cleared. The second job took its
baseline from the first job's verified result.

The two diffs preserved 621 and 622 existing active database slots
respectively, and 34 and 35 existing MEDIAPRO materials. Each added only
its MP4, sidecar and thumbnail and updated the two catalogs. Old
non-catalog metadata hashes and old media size/creation/mtime inventories were
unchanged. Preexisting catalog gaps remained; the MXF payload was never
opened or changed, and no repair or format was run. Each new clip had
240,240 decoded stereo sample frames, with the inactive channel silent
in the checked windows. MEDIAPRO and the sidecar agreed on `HP@L4` and
`HP@L42`, respectively.

Neon completed the parallel read-only review in `agy-261202092856-6ac85f`.
Follow-up scans of the saved snapshots found that `C0008` was already
present at baseline relative to `snap_20261202T143039_55448f1880`;
this trial did not create it. Both new numbers matched the full saved
inventory's first free number, and both new rows had no diagnostics.
Prior row diagnostics stayed unchanged, and file-only `C0001.MXF`
remained separate from XML-only `C0001.MP4`. Each commit increased
the total and movie counts by one, without changing the photo count.
Windows System log returned no events with IDs 129, 153, 51 or 157
in the 17:32:15 to 17:32:45 local trial window.

Evidence: `output/cf-late-allocation-20261202/` contains the trial
script, preflight, journal and readback reports for both jobs. Same-mount
readback is not a remount or power-loss result.

## Late-allocation ILCE-7M4 playback feedback

In response to the four-clip handoff (SD `C0014`/`C0015` and CFexpress
`C0009`/`C0010`), the user reported normal playback and audio, apparent low
image detail, and no other issues. All four outputs are 1920×1080, but
share a 320×180 synthetic source; the apparent softness is expected and
this is not a picture-quality evaluation. The feedback is batch-level.
Firmware, per-clip listing and full playback, thumbnail appearance, seek,
channel separation and playback after database repair were not separately
reported.

These were source-backend writes with development FFmpeg, predating the
`r25`–`r28` builds. The test does not qualify the frozen ZIP on physical
cards or extend playback coverage to other camera models. See the
[sample list and original feedback](gui-camera-playback-handoff.md) and
[structured evidence](../analysis/gui-late-allocation-camera-handoff-20261202.json).

## Late-allocation exFAT fixture trial

The existing Win10 lab VM ran the source backend on a disposable,
file-backed 1 GiB VHDX formatted as exFAT with 128 KiB clusters. It
used a synthetic CFexpress-style `M4ROOT` layout, not a physical card.
The test pinned the image, disk and volume before use. The synthetic
MXF filename reserved its clip number; the fixture also included a
cataloged missing clip and a file-only MP4.

Direct encode and same-volume rename allocated `C0004`; encode to
local temp and verified copy allocated `C0005`. For both jobs the
catalogs were not read during encoding. Publication and readback
preceded exact backups and catalog replacement. Previously present
catalog slots and file size/mtime inventory were preserved; neither
successful job left a private stage or pending claim. An orderly
detach and remount verified the final media and catalog hashes.

For `C0006`, the harness killed only the writer process after DATABASE
replacement and readback, before MEDIAPRO replacement. The three new
assets, new DATABASE, original MEDIAPRO, both exact backups and the
pending claim remained. The journal had no completion event, and a
repeat commit using the same local journal location was rejected.
An orderly detach and read-only remount verified the recorded hashes.
This is not a test of sudden power loss, physical removal, automatic
recovery, or mixed-state detection on another computer.

Evidence: `output/late-transfer-exfat-20261202/` contains
`volume-proof.json`, `normal-results.json`, `interruption-result.json`,
`remount-result.json` and the per-job journals. The trial qualifies
neither real CFexpress hardware nor a frozen ZIP. Neon follow-up
`agy-261202091128-518075` timed out; no completed audit is claimed.

## Transfer self-tests for the next ZIP

The media success and failure self-test switches now call
`prepare_transfer` in local mode without a selected card. The success
test verifies an unnamed `C0000` candidate and its bounded input
sample. The failure test must leave only its error report. An early
preparation failure removes only the owned empty staging directory;
partial media and anything outside that directory are not removed.
Regression subprocesses fail if either self-test calls the legacy
preparer or accesses a card. All 227 source regression tests passed
after these changes.

New media-enabled build manifests declare `prepare-transfer`. The
PowerShell runner checks that declaration against the observations,
including the 32-packet limit, `media/C0000` asset fingerprints, and
the absence of failed outputs. It successfully ran against the old
checkpoint ZIP as a negative route control: `legacy-local`, 295
program files unchanged. That is not a frozen new-route result.
Neon audited the distinction in `agy-261202085704-f681f8`.

The existing ZIP preserved the sealed static media kit, its source
archives and the pinned PyQt5 source. All 13 pinned wheel versions
could be staged offline from cached expanded wheels and checked
against their RECORD entries; this is not rechecking the original
wheel archive hashes. No standalone CPython 3.11.13 build runtime
used by the previous ZIP was located during the initial offline search.
The available Conda build imports a different native library set and
was not substituted into a distributed ZIP. The frozen result below
uses a recovered standalone runtime.

## r24 late-allocation engineering ZIP

The writer ZIP `output/XAVC-S-Writer-win64-r24.zip` (66,037,724 bytes)
has SHA-256
`ffc7c4bf412a929c172342730ee6c51b078a99efadd51a9a272bb53286592ce9`.
The build used standalone CPython 3.11.13 (build `20251007`), a fresh
venv populated by `uv pip install --require-hashes --only-binary :all:`
from `requirements-windows.lock`, and the revalidated static media kit
with the pinned source archives. The frozen `python311.dll` SHA-256
matches the previous checkpoint. Compared with that checkpoint, the
native inventory adds `win32file.pyd`; the application EXE changed and
all common dependency binaries matched. The archive passed ZIP
integrity and packaged-source validation.

Neon independently audited the packaging and acceptance plan
(`agy-261202093816-ad7345`). The writer notice now points to the manifest
for edition capabilities, correcting the earlier preview-only text.
The package is an engineering build (`card_write: true`,
`public_release_ready: false`), not a public release.

All 227 source tests passed in the locked environment. Running the
archived source from the Unicode extraction gave 221 passes and six
skips for private fixtures. On the development host, the updated media
runner detected `prepare-transfer`,
verified both positive and negative jobs, and found no console windows
attributable to the app in those cases after calibration. The runner
denied writes to the Unicode extraction and found all 300 program-tree
files unchanged. The preserved host acceptance receipt under
`output/r24-host-evidence/` has SHA-256
`3da11206479b554d7bb6c7e4bcef15dead676378d308649d639af2017edaf3e2`.

The read-only Win10 transfer ISO was independently verified against
the ZIP, runner and observer hashes. The existing guest booted but
remained at Windows sign-in; VMware Tools refused the interactive
standard-user launch, and no r24 guest acceptance is claimed. The host
self-tests exercised the frozen local-media path, not a frozen write
to a card. The dual-card writes above used the source backend; see the
[subsequent batch feedback](#late-allocation-ilce-7m4-playback-feedback).

## r25 volume-wide number reservations

The late allocator now reserves canonical clip numbers found by name
outside the XAVC tree, including the card root and ordinary folders
such as DCIM and PRIVATE. Those entries are not passed to XAVC
structural validation. It skips root system folders, does not descend
into reparse points, and reads no external media payloads. The
bounded scan leaves the separate XAVC layout and catalog checks intact.

The initial reservation set is retained through catalog generation.
The live conflict checks still run before each publication and
catalog replacement. On disposable Windows fixtures, root, DCIM
and other directory names reserved numbers; a late external collision
stopped before publication; removal of a lower-number reservation did
not change the selected number. The pure allocator, generator and
verifier agreed for both layouts. The Windows GUID root path was
checked separately. Neon reviewed the changes in
`agy-261202095303-e734c4`. All 232 source tests passed.

`output/XAVC-S-Writer-win64-r25.zip` has SHA-256
`319cdb85bdd0d92a12765d2ed808e81f16265bc8c864f660954c9f95668855ee`.
The development-host runner verified `prepare-transfer`, no app
console windows in the controlled cases, and 300 unchanged program
files. See `output/r25-host-evidence/acceptance.json` (SHA-256
`28150dc0e8e2d3df8eb9968064145190114cc7ce27726eb65d40344367942ec9`).
No physical card was written and no new guest qualification was
performed for this checkpoint.

## r25 offline Win10 smoke test

The existing Windows 10 LTSC guest (`19044.1288`) ran the same r25
ZIP from a hash-verified read-only optical image. Its host configuration
disabled the NIC, USB passthrough and shared folders. The guest was at
Windows sign-in; this run did not log into the desktop or change the
login policy. VMware Tools launched the checker directly under a
temporary local standard account in session 0, with that account's
profile loaded, medium integrity and no Administrators group. The
checker found no active non-loopback interface and no Python, Qt or
FFmpeg command on the original PATH. VMware Tools `12.4.0.23259341`
and VC++ x86/x64 `14.36.32532` were already installed.

With a Windows-only PATH and Qt's `offscreen` platform, the frozen
application passed its startup, writer-edition and both media tests;
the opposite edition correctly exited 1. The new route produced one
unallocated `C0000` candidate (all three asset hashes verified, 10
decoded video frames and 16,016 dual-mono PCM sample frames) and one
expected rejection with only its report left behind. The Unicode
program extraction was write-denied; all 300 program file hashes were
unchanged. The temporary account was disabled after pulling both reports.

Evidence: `output/r25-guest-smoke/direct-59080a572c/`. The receipt
`acceptance.json` has SHA-256
`7523781229cfc418bf11a39715c1dd61f113f4550fea308491cbde5082dc10c2`.
The optical image SHA-256 was
`6f1b9636277fd027b57c49e5eacde0666be7028b3ac3595cdcb5103a847e0f64`;
the host independently checked the three optical members before boot.
Neon reviewed the evidence boundaries in `agy-261202100357-88b0b0`.
This is noninteractive runtime evidence, not the private-desktop
console-window observer, pristine Windows qualification, interactive
scaling validation or frozen card-write acceptance. It does not
establish the absence of non-PATH files from prior lab runs. No physical cards
were connected to the guest. The four new-flow clips still await
camera feedback.

## Late-transfer failure journal

A caught commit error now records a durable `failure` event, when the
local journal is still writable, with the last durable event/target and
the exception chain (`errno` and `winerror` where present). A failed
journal write/flush does not trigger an append to a potentially torn
record or replace the original operation error. `complete` followed by
`failure` distinguishes successful final file readback from failed
claim cleanup; that job returns `unconfirmed`, not `verified`.
Process termination may leave only the last durable phase. The change
adds diagnostics, not a disk-health check or automatic rollback.

Disposable fixtures injected wrapped media I/O failure, second
catalog-replacement failure, claim cleanup failure, local journal
sync/close failures and a native Win32 exception. The mixed catalog
result still retained both exact backups and the pending claim. Neon
audited the journal and cleanup ordering in `agy-261202101308-f4a076`.
All 238 source tests passed in the locked environment. These diagnostics
are not in r25; they are included in r26 below and were not exercised
on physical media.

## r26 native workbench transfer control

Two tests drove the source workbench through its actual Qt buttons,
native QMessageBox confirmations and queued worker callbacks with
`QT_SCALE_FACTOR` multipliers 1.5 and 2 on the Windows development host.
These are not Windows display scale settings. The targets
were fresh local NTFS directories with synthetic CFexpress and SD
layouts. The harness substituted the card-volume identification and
app-data paths, not the encoding, placement or catalog commit. It used
the development FFmpeg suite. No physical cards were enumerated or written.

The CFexpress fixture ran direct preparation and placement with
1080p29.97/16 Mbps and `slow`; the SD fixture ran selected-temp copy
with custom 1080p59.94/35 Mbps and `fast`. A declined direct-preparation
confirmation created no job. Declining final confirmation created no
transfer log or backups. Both preparations left the catalogs intact
and allocated no clip number. A late external `C0002.JPG` in each
fixture made the confirmed write choose `C0003`. All three asset
fingerprints, both exact backups, phase order, claim removal and the
final verified UI status matched the expected results.

The default offscreen suite substitutes only the confirmation response
in these tests: a standalone modal QMessageBox reproduced an access
violation under this version of the Windows offscreen Qt plugin, but
worked under native Windows Qt. The locked source suite passed all 240
tests. Neon reviewed the evidence in `agy-261202102420-be2997` and
noted separate display gaps: the post-commit file list may still show
moved staging paths, and the backup paths are recorded in the journal
rather than shown by the workbench.

`output/XAVC-S-Writer-win64-r26.zip` (66,046,022 bytes) has SHA-256
`9b3937d8051b5fcfb0e874ada81f8c6cc0e744235f910f316d22c675b9eb5e00`.
The development-host release control passed with 300 unchanged program
files, the `prepare-transfer` route and no app console windows in the
observed cases. Its receipt is `output/r26-host-evidence/acceptance.json`
(SHA-256 `867f5d8c5deb7317ad9727073abd7b0681e0daf49de7e29a817a835763551e82`).
This frozen media self-test did not write a card. Native source GUI
validation here does not establish clean-guest interactive behavior,
physical display switching or camera playback.

## Windows DPI test correction

After the user observed oversized text in a test window, a hidden probe
ran the source application's normal DPI initialization on the native Qt
Windows platform. It did not open a modal dialog or access either card.

| `QT_SCALE_FACTOR` | Effective window DPR | Available desktop (logical px) |
| --- | ---: | --- |
| Unset | 1.5 | 2560 x 1400 |
| 1.5 | 2.25 | 1707 x 933 |
| 2 | 3.0 | 1280 x 700 |

The window, encoding preset combo, write button and status label all
reported 9 pt / 12 logical px in every run. The forced multiplier stacked
on the system scale; the probe did not find a separate font enlargement.
Do not use these runs to claim native Windows qualification at exactly
150% and 200%, or cross-monitor validation. Keep the application font
unchanged and measure the effective DPR in further scale checks.

With no forced multiplier, four hidden native workbench tests passed:
startup, encoding-settings layout, snapshot switching and unconfirmed
write-result display. Neither native probe displayed a test window.
The full 241-test source regression also passed on the offscreen
platform. A separate offscreen capture confirmed the two screenshot
filenames use the rendered pixmap DPR, not the environment multiplier.

## r27 verified transfer results

Successful commits now return the three final asset paths and both local
catalog backup paths. The workbench clears moved staging paths and never
shows final paths for a stopped or unconfirmed result. Routine bounded
input sampling is not a warning; the full output decode still runs.

The committer verifies the receipt's detailed-report flag before opening
the card and independently checks that the journal directory is absolute,
does not overlap the card and is on separate local NTFS in Windows. After
the final hashes match, it rechecks the mount and directory identities
before removing the stage or reporting success. A simulated drive-letter
remap at the end of readback kept the pending claim and returned
`unconfirmed`, without publishing success paths. The fault injection did
not remap an actual drive letter or modify a physical card.

All 244 source tests passed. `output/XAVC-S-Writer-win64-r27.zip`
(66,051,352 bytes) has SHA-256
`16c4c33db8119f744d9c5fc823cb9307af16c5e686d2fe5229d14970fec250b6`.
The builder verified the archived source and native inventory. The
dependency lock and media source recipe match r26; the packaged FFmpeg
and ffprobe are from another validated build of those same sources and
are not byte-identical to the r26 executables.

Frozen host acceptance used a write-denied Unicode extraction, verified
the bounded `prepare-transfer` self-test and expected media rejection,
and found all 300 program files unchanged. The calibrated observer on a
private desktop found no application console in the measured cases.
Evidence: `output/r27-host-evidence/acceptance.json` (SHA-256
`d402ac8f37ed6f9179b03a9d8ecf33485d3bb0f689864c7460e491d7e758c32c`).
This is an engineering ZIP, not a clean-guest interactive qualification
or a frozen card-write test. The earlier physical trials used the source
backend; r27 did not touch either card.

Test replay from the read-only extracted source with the bundled media
tools passed 33 transfer/workbench tests, with one private-snapshot
test skipped. Substituting the bundled tools in the entire suite is
not equivalent: six cases failed at commands that need fixture-only
features such as FFV1/ProRes/MPEG-2 encoders, `aevalsrc` or the standalone
MJPEG demuxer. Those features are not present in the minimal shipped kit.
With the development fixture tools, the same read-only extracted source
passed 238 tests with six private-fixture tests skipped.

Neon's parallel acceptance audit (`agy-261202104658-c8eb14`) confirmed
the five-step order and noted two open source issues: the detailed
catalog checkbox does not deliver its promised diagnostics to the GUI,
and direct preparation checks fewer directory names than final commit.
The audit started during the r27 build, so its archive comparison was
against r26. The remaining runtime qualification is a frozen GUI commit
on a disposable exFAT volume, plus camera feedback on the four already
written clips listed in the physical trials above.

## Catalog verification export and direct preparation preflight

Direct preparation and commit now share the same required catalog file
and layout directory names. The preliminary check inspects names and types
only; it neither reads the catalogs nor allocates a clip before encoding.
Tests for both layouts removed required fixture directories one at a time
and confirmed no encode call or staging directory. A second layout name
and an unresolved `.pending` claim each blocked direct preparation too.
These are existing commit requirements checked earlier, not new camera
compatibility rules.

The optional catalog report is now a local JSON file beside the journal.
Only a verified commit can publish it. It includes the new clip and target
paths, both before/after catalog hashes, backup paths and preserved
pre-append XAVC catalog gaps. It explicitly scopes verification to same-mount
host readback and marks camera playback untested. It does not scan the
existing media payloads. An injected export failure returned the original
verified write result, final paths and backups, plus a distinct report
error. Stopped and unconfirmed cases published no report.

Neon implemented the GUI in `agy-261202105931-bf43ea` and
`agy-261202110850-f9bb76`. The result action explicitly reveals the paired
JSON in Explorer after checking the local path and file. It does not open
anything automatically. Missing or malformed companion journals and
unconfirmed writes do not expose the action. An optional report failure
does not disturb the write-success indicator. The read-only parallel audit
(`agy-261202110047-db46ed`) confirmed the commit ordering and identified
the report-scope and pending-claim checks incorporated above.

Both fixture write routes and the explicit report action test passed on a
native private Windows Qt desktop without a forced scale factor. The
private desktop was never activated. The source tests used disposable NTFS
fixtures and substituted the last Explorer-open call. A separate r27
frozen private-desktop probe found the native window but returned no UI
Automation tab items, so it did not exercise a frozen write. The next
packaged write qualification should use the existing isolated Windows
guest and a pinned virtual exFAT volume, not an attached physical card.

## r28 engineering ZIP

All 249 source tests passed with the locked Python environment.
`output/XAVC-S-Writer-win64-r28.zip` (66,064,071 bytes) has SHA-256
`3be3d12c47bcbc7fe63280c6ac7aff486cc2b7169dba08a6c818d23c2688a7ab`.
ZIP integrity, archived source and native inventory passed; compared
with r27, the app executable changed while all other native binaries,
the media kit and the dependency lock matched.

The development host's frozen acceptance used a write-denied Unicode
extraction. It verified the writer capability, the `prepare-transfer`
media candidate and the expected malformed-input rejection. All 300
program files remained unchanged, and the calibrated private desktop
observer attributed no console windows to the app in those cases.
Evidence: `output/r28-host-evidence/acceptance.json` (SHA-256
`349e993ee170e70d459a1bcb4816903a7334948beea4fb6beef8b8aa39433826`).
This run did not execute a frozen write, run in a guest, or touch
the physical cards. The build remains an engineering ZIP.

## r28 frozen writes in the existing Win10 guest

The exact r28 engineering archive was hash-verified and extracted to
Unicode paths in the existing isolated Windows 10 LTSC guest. Its
`XAVCWriter.exe` SHA-256 was
`15755c41390135c55692902dc7cede2932580e2b7d5cc67591126dd6266a527e`
in both trials, matching the archive. The NIC, USB passthrough and shared
folders stayed disabled. The guest console remained at Windows sign-in;
VMware Tools rejected its interactive launch mode. A native Qt process
run in the guest's Session 0 was nevertheless accessible through MSAA
and targeted Win32 window messages: the driver set real edit controls
and operated the actual GUI buttons and confirmation dialogs. It did
not use an offscreen Qt plugin, a mock backend, or a CLI write switch.

Two separate pinned 1 GiB test VHDX files used exFAT with 128 KiB clusters
and were assigned `Z:` one at a time. The direct path used the CFexpress
`M4ROOT` layout; the selected local-temp path used the SD
`PRIVATE/M4ROOT` layout. Both used synthetic fixtures and produced
1080p59.94 / 25 Mbps candidates with 78 decoded output frames.

- Declining direct preparation made no card staging directory. Declining
  final confirmation made no transfer journal on either route.
- Catalog bytes were unchanged through `transfer_ready`. Both runs
  reserved the seeded `C0001.MXF` and skipped `C0002` after a new
  `C0002.JPG` was introduced after preparation. Both allocated `C0003`.
- Both journals held the exact 18-event sequence from intent through
  completion: read live catalogs, place and verify three assets, back
  up both old catalogs, replace DATABASE then MEDIAPRO. The direct
  route reused its original on-volume stage; the temp route copied
  from the selected local directory to a different card staging folder.
- Both sets of backup hashes matched the before-catalog hashes. The SD
  temp run also saved its selected detailed catalog report, with
  matching before/after hashes. The report marks camera playback untested.
- Both VHDX files were detached, remounted read-only and independently
  hashed. Their final MP4, sidecar and thumbnail matched the preparation
  report and journal; both final catalog hashes and the untouched MXF
  matched independently observed values. Both images were detached
  again and the guest was shut down normally.

Evidence under `output/r28-guest-accessibility/`: `direct-2.json`,
`temp.json`, `volume-cf-proof.json`, `volume-sd-proof.json`,
`volume-cf-remount.json`, and `volume-sd-remount.json`. The external
drivers are `src/gui/tests/probe_frozen_workbench_accessibility.ps1`
and `src/gui/tests/verify_frozen_workbench_remount.ps1`; they were not
included in or used to change the pinned r28 archive.
Neon independently cross-checked both results in
`agy-261202113931-df1524`. The temp receipt explicitly records elevation,
normal GUI exit and report export; those receipt fields were added after
the direct trial. Read-only remount covered the six named files per disk,
not a fresh full-directory inventory.
This proves frozen native GUI writes on two virtual layouts in the
existing lab guest. It does not prove a fresh Windows installation,
signed-in standard-user desktop behavior, Explorer reveal, physical
card reliability, camera playback, or power-loss recovery. No physical
card was attached or changed.

## r28 standard-user frozen write

The original r28 archive and executable hashes matched the earlier
checkpoint. In the existing Win10 LTSC guest, a temporary local Users
account ran the frozen native Qt GUI under a medium-integrity token
without the Administrators group. The driver recorded the loaded local
NTFS profile and matched its SID to the GUI process owner. The extracted
Unicode program directory denied writes to the runner, and all 300
program file hashes remained unchanged. There were no external tool
commands on the original PATH; the guest remained disconnected.

The direct VMware Tools launch of the standard user did not expose a
native window. Windows secondary logon with profile loading gave that
account an operable native GUI in Session 0 without changing console
sign-in policy. The initially chosen admin-mounted VHDX still denied
both ordinary directory listing and `GetVolumeNameForVolumeMountPointW`
on `Z:` with Win32 error 5 under that account, before the app was given
any input or target. No encode or commit ran in the VHDX control.

The successful run used a fresh 1021 MiB sparse VMDK at `sata0:2`,
not the admin-mounted VHDX. The backing UUID was independently matched
to VMware's runtime log. The same log associated the backing and its
capacity with the SATA slot; the guest exposed only one additional
non-system RAW disk at the corresponding port, with the recorded
SATA identifier. Only that disk was formatted (exFAT, 128 KiB clusters).
No physical or USB device was attached. The standard user could list
and use that volume without changing the application or volume checks.

The SD-layout **selected local-temp** workflow used 1080p59.94 / 25 Mbps.
It left catalogs unchanged before confirmation, skipped a late
`C0002.JPG`, allocated `C0003`, and produced the 18 ordered journal
events and optional local catalog report. It closed normally. A
separate same-mount readback matched all three new assets and both
catalogs, retained the old MXF byte-for-byte, and found no private
card stage. Both original local backup files were copied out and
independently hashed against the pre-commit values and the raw journal.
The temporary account was disabled; the VM was shut down normally and
the test attachment and its temporary UUID setting were removed.

Evidence is in `output/r28-standard-guest/`: `standard-sata-2.json`,
`sata-volume-proof.json`, `runtime-sata-binding.txt`, `sata-readback.json`,
the raw `transfer-*.jsonl`, its optional catalog report and both `.old`
backups. The negative VHDX control is `standard-diagnostic.json`.
Neon independently reviewed the standard-user receipt and storage
binding in `agy-261202120557-6376a2`. The VHDX evidence isolates the
denial to the fixture access path, not the exact device ACL or driver
cause.
This standard-user run did not repeat the direct route or do a
read-only remount. Those are separate from the earlier elevated guest
proof. There is still no pristine guest, signed-in desktop, physical
card write, or camera playback evidence from this run.

## r28 standard-user Direct and refusal controls

The same unmodified r28 ZIP was exercised in the existing offline Win10
LTSC guest. A new temporary local standard account had a loaded NTFS
profile, medium integrity and no Administrators group. Windows secondary
logon let the account drive the native Qt GUI in Session 0, and the GUI
process owner SID matched the standard runner's SID. The write-denied
Unicode extraction retained all 300 program files byte-for-byte.

A fresh 1021 MiB sparse VMDK was pinned to the same isolated VM's
`sata0:2`; the VMware runtime log bound the source file, its UUID and
capacity to that slot. The guest exposed the corresponding new
non-system RAW disk at SATA port 2. Only this scratch disk was formatted
as exFAT with 128 KiB clusters. The experiment did not use a physical
card, and the temporary hardware attachment was removed after shutdown.

- **Uninitialized control:** Confirming direct preparation on the
  otherwise empty formatted volume displayed `Initialize the card in
  the camera first`. It created no job, card file, staging directory or
  transfer-log file. The harness, not the application, then populated
  the synthetic CFexpress `M4ROOT` catalog.
- **MXF control:** Selecting the synthetic pre-existing `.MXF` as the
  input disabled preparation. The completed append and independent
  readback left the MXF bytes unchanged.
- **Direct write:** The standard account used 1080p59.94 / 25 Mbps
  (`hd25_5994`, `slow`). Declining preparation made no stage; declining
  commit made no journal. After preparation, the catalogs were still
  unchanged, and a late `C0002.JPG` moved allocation to `C0003`. The
  receipt names the same on-volume staging directory for preparation
  and commit. Both raw catalog backup hashes, all 18 journal events
  and the separately exported report matched the before/after evidence.
  The GUI displayed the companion report path and exited normally.
- **Independent read-only remount:** After the standard user had
  exited, the administrator reidentified the same SATA disk, took it
  offline, observed `Z:` disappear, and brought it online read-only.
  This was a volume remount, not a cold boot. The GUID and geometry
  matched, no private stage remained, and seven named file hashes
  matched: the three new assets, both new catalogs, the old MXF and
  the empty late reservation. The temporary account was disabled and
  the existing VM was shut down normally with its original device
  configuration restored.

Evidence is in `output/r28-standard-direct-guest/`: `standard-direct-2.json`,
`sata-volume-proof.json`, `runtime-sata-binding.txt`, `sata-remount.json`,
the raw `transfer-*.jsonl`, the exported catalog report and both `.old`
backups. The earlier `standard-direct.json` stopped in the external
driver before seeding the volume, while attempting an additional
keyboard-driven custom-configuration variant; it is not evidence for or
against custom encoding. The successful run used the built-in preset.
Neon independently cross-checked the raw evidence and the earlier
standard-user temp result in `agy-261202123244-3e9d2a`.
This closes the two standard-user virtual write routes together with the
separate SD temp run. It does not qualify a pristine or signed-in desktop
environment, Explorer reveal, physical removal, or in-camera playback.

## r30 engineering ZIP and playback evidence audit

The parallel Neon read-only audit `agy-261202130408-2d0760` confirmed the
five-step implementation, the Neon High UI handoff, and the separation
of physical playback feedback from frozen virtual-volume tests. It found
that the preview's direct preparation checked the edition after resolving
local paths and media tools. The guard now runs first; the new unit test
checks both direct preparation and commit refusals before those lookups.
Neon confirmed the change in `agy-261202131314-3310db`. The local temporary
route has not changed.

All 250 source tests passed. The encoding settings layout check also
passed with offscreen Qt multipliers of 1, 1.25, 1.5 and 2. These were
layout checks, not native Windows display-scale or cross-monitor tests.

`output/XAVC-S-Writer-win64-r30.zip` has SHA-256
`32a920389863aeb0c0fc862b416b0adc5dc80b6c23d292352319141ddbcf2cab`.
It uses the exact media bundle from r28 and the same dependency lock.
An intermediate r29 control used a different binary pair and is not the
recommended package. The r30 native host control verified the writer
edition, successful local preparation and expected malformed-input
failure, with no app console observed and all 300 files unchanged in
the write-denied extraction. Receipt: `output/r30-host-evidence/acceptance.json`
(SHA-256 `4c7f820c78f88840683202538f6d3f11872e15ae23efea30868f3633324f3847`).
This was a development-host run; it did not run in the VM or write a
physical card. The r28 virtual results and pre-r25 physical results
remain evidence for their respective builds.

## r30 physical card writes through the frozen GUI

The exact r30 writer from the ZIP (EXE SHA-256
`2bc33971748dc7b0b64bc22c2fd589a0153f0c57466073d24f867ba1986dac79`)
ran in the development host's signed-in Session 1. Its process PATH
contained only Windows system directories. The independent MSAA driver
used the ordinary form and the two confirmations for Direct, and made
no card writes itself. Three initial SD driver attempts stopped at the
UI before preparation; the driver then used physical MSAA coordinates
without changing application or Windows scaling.

| Card | New clip | Route | Preset / measured video bit rate | Before / after snapshot |
| --- | --- | --- | --- | --- |
| SD (`G:`) | `C0016` | Selected local temp | 1080p59.94, 50 Mbps / 49.77 Mbps | `snap_20261202T212349_2c32499188` / `snap_20261202T213402_57d1361340` |
| CFexpress Type A (`F:`) | `C0013` | Direct on card | 2160p29.97, 60 Mbps / 64.22 Mbps | `snap_20261202T212350_c0ab9c3b2c` / `snap_20261202T213600_2d2c4ca464` |

Both five-second inputs were synthetic at native output resolution, with
Rec.709 limited-range H.264 VUI tags, 48 kHz stereo, and alternating 440 Hz left /
880 Hz right tones. Both used x264 `fast`. Each preparation completed at
`C0000` with unchanged catalogs and no commit journal. Each commit then
logged all 18 expected events: live allocation, three media placements
and readbacks, two original backups, and DATABASE then MEDIAPRO
replacement and readback. Both reports appeared in the GUI, both
programs closed normally, and neither the 300-file extraction nor the
existing user UI settings were used as a destination for media.
The extraction's file hashes were unchanged. No stage or pending claim
remained.

The harness review (`agy-261202132809-e29900`) found that its path check
was lexical and that reuse compared only the EXE and two tools against
the ZIP at launch. For the actual run, all local evidence-path ancestors
were independently confirmed to be plain directories on fixed NTFS,
and all 300 extracted files were compared byte-for-byte by SHA-256 to
the pinned ZIP after both runs. Both full journals end at `complete`;
both input reports used the source color tags without an assumption.
The preserved run harness is evidence for these runs, not a general
physical-card automation tool.

The read-only post-check found only the three new assets and two expected
catalog changes per card, with no removed files. Original catalog slots
and materials passed the separate verifier; it recomputed the assigned
numbers from the saved inventory. It compared 74 SD and 101 CFexpress
prior non-catalog metadata hashes, plus the size/creation/mtime of 159
SD and 1,127 CFexpress prior unread media entries. This includes the
existing CFexpress MXF by inventory only; its payload was not read.
New-file hashes, local backup hashes, both JPEG structures, and full
software decode of both new MP4s passed. Each MP4 decoded to 240,240
stereo PCM sample frames with the intended tones and silent inactive
channels in the checked windows. Windows System log query found no
events with IDs 51, 129, 153, or 157 in the write window.

Evidence: `output/r30-physical-20261202/SD-4/` and `CF-1/` retain raw
journals, original backups, prepare and catalog reports, `ui-receipt.json`
and `independent-readback.json`. Neon independently reviewed the saved
evidence in `agy-261202133732-4b13bf` and found no integrity, route, backup
or unexpected-modification defects. Its offline CFexpress check did not
reopen the on-card MP4 and JPEG; those payload checks are host readback
evidence. This proves same-mount host readback
on the two physical cards. It is not a remount, power-loss, clean-Windows
or camera-playback claim on its own.

Separately, the user reported ILCE-7M4 recognition and playback were
normal for SD `C0016` and CFexpress Type A `C0013` (verbatim:
“0016和0013是正常识别和回放的”). See the
[per-clip camera results](gui-r30-camera-playback-handoff.md).
Playback through the end, in-camera audio, thumbnail display, seeking,
firmware version, and playback after database repair were not separately
reported. This result applies to these two r30 clips, not r32 or another
camera body. Neon independently checked the clip identities and evidence
boundaries against the saved receipts in `agy-261202154905-160710`.

## r30 signed-in browser and Explorer control

The pinned r30 EXE ran on the development Windows desktop in Session 1
at a native window DPI of 144 (150%), with Qt scale overrides unset.
It browsed a disposable Unicode-path NTFS fixture made from saved SD
metadata and the retained local temporary media, not an attached card.
Only one of its 61 cataloged clips was present.

- The present row showed `h264 High yuv420p`, 1920 × 1080, 59.94 fps,
  30.91 MB, no DB bitrate, 50.00 Mbps file-header bitrate, 49.77 Mbps
  measured stream bitrate, stereo `pcm_s16be` at 48 kHz, and the catalog
  thumbnail reference.
- A native right-button event opened the row context menu. For missing
  `C0001.MP4`, `打开文件位置` was disabled. For present `C0016.MP4`, the
  action was enabled. Clicking it opened real Explorer to the fixture's
  `PRIVATE\M4ROOT\CLIP`; an independent Shell COM query reported exactly
  `C0016.MP4` selected. The shell call was not mocked.
- After closing that test Explorer window, the harness changed only
  the fixture MP4's mtime and invoked the still-visible stale row action.
  The GUI reported `Media changed after scan` and no Explorer window
  opened for that path. The test then restored the original timestamp
  and verified the entire fixture's file hashes.

The GUI closed normally. All 300 program files still matched the ZIP.
The development-host control did not enforce a write-denied extraction
or use a clean standard-user Windows environment. It did not exercise
cross-monitor transitions, other system scales, a physical card, or
camera playback. Neon reviewed the test design in
`agy-261202135254-e3754d` and independently checked the separate
right-click and staleness receipt from attempt 5 in
`agy-261202140343-702340`. Attempt 6 repeated those controls and added
the on-screen stream values. Receipt:
`output/r30-explorer-20261202-6/acceptance.json` (SHA-256
`9d5b6d8fe786dcd80a0a6ddf69a7caf8a00b3f5f5a9655c8d5217e8758fea518`).

## r31 isolated packaging control

An offline byte comparison of the r30 ZIP mapped 50 native files to
local wheel `RECORD`s, 19 to the local CPython build tree, two to the
pinned media kit, and 43 UCRT/API-set DLLs to unrelated tool directories
on the inherited `PATH`. The generated EXE's `.text` matched the local
PyInstaller bootloader. The 43 DLLs did not match the locally available
Windows SDK/system copies. These are local origin matches, not proof
of original publisher provenance or redistribution rights.

`build_portable.py` now freezes with a private cache and a child search
path limited to the Python build root, its DLL directory and Windows
system directories. It also clears inherited Python, Qt and PyInstaller
overrides. The control rebuilt the same application and media kit:
the ZIP lost exactly the 43 ambient DLLs, added none and retained the
other 71 native payloads unchanged. The EXE differs only in timestamp
and checksum bytes; the CPython base ZIP has the same 155 member
payloads in a different order. The new packager and its test are the
only changed archived GUI source files. All 251 source tests passed.

`output/XAVC-S-Writer-win64-r31.zip` SHA-256:
`c73d41090f84c3ebc85e4a1cc068b8326825bd5ac86ce2eece9ce01fdf089419`.
Host acceptance passed writer edition, local preparation and expected
malformed-input failure, with no observed app console and all 257
extracted files unchanged. The signed-in 150% native browser and
Explorer fixture passed again. The running GUI loaded UCRT only from
`C:\Windows\System32\ucrtbase.dll`. Receipts: `output/r31-host-evidence/`
and `output/r31-explorer-20261202-1/acceptance.json`; mapping and diff:
`output/r30-native-origin-audit-path.json` and
`output/r31-native-package-diff.json`.

Neon independently reviewed origins and the archive delta in
`agy-261202140927-9d0c16` and `agy-261202141925-75792e`. The retained
Qt-bundled Microsoft binaries, two CPython-tree VC++ DLLs, CPython and
graphics dependency provenance remain unresolved for redistribution.
The r31 package builder did not yet hard-reject unexpected UCRT copies
from otherwise allowed build inputs. This control is not qualification on
clean Windows or a new physical-card trial; the existing r30 camera
handoff is unchanged. Only one display was available in this host
session, so no cross-monitor test ran.

## r31 configured guest signed-in standard-user control

The existing isolated Windows 10 LTSC guest ran the exact r31
engineering ZIP. VMware Tools transferred the data; inside the guest the
ZIP and observer were read from a hash-pinned ISO mounted read-only.
The unmodified acceptance runner enforced its optical-input gate. A
transfer-only attempt before mounting the ISO stopped at that gate and
did not count as an application test.

The temporary local Users account was actually signed into console
Session 1 with its Explorer shell. It had medium integrity, no
Administrators group, no active non-loopback interfaces, and none of
the checked Python, Qt or FFmpeg tools on its original PATH. The Unicode
extraction denied program writes and preserved all 257 file hashes.
The native observer's four console positive controls passed; startup,
the successful local encode and the malformed-input failure produced
no app console in the observed cases. Both generated job reports were
verified, including the successful MP4/XML/JPG candidate.

A separate normal GUI launch on the signed-in desktop exited cleanly.
Its only loaded UCRT module was `C:\Windows\System32\ucrtbase.dll`
(`10.0.19041.789`), and its native window DPI was 96 (100%), with Qt
scale overrides unset. This is a native startup measurement, not a
full layout review or cross-monitor run.

Evidence is under `output/r31-configured-guest/`: `acceptance.json`
(SHA-256 `67465f5a744f438f333cc7fb9baaad8da118de07c248c86fadca8f489b32de77`),
`signed-in.json`, `windows-observation.tsv`, the two job reports and
`restored.json`. The temporary one-time sign-in settings were restored,
the task removed, the account disabled, and the test ISO detached.
The VM was shut down with its original device configuration. Neon
independently checked the receipts in `agy-261202144117-d7f5c6`.

The guest already had VMware Tools 12.4 and VC++ x86/x64 14.36. This
is not clean Windows qualification. The run did not perform Explorer
file selection in the guest, append to virtual or physical cards, or
exercise 125%/200% scaling or physical display switching.

## Cataloged MXF refusal in the refactored write flow

The saved r30 post-write records show one CFexpress file-only MXF
(`M4ROOT/CLIP/C0001.MXF`) and no MXF movie path in either of its saved
catalogs. Neither the saved SD file inventory nor its movie catalogs
contain an MXF. The physical runs therefore did not exercise a cataloged
MXF.

New transfer tests use disposable local fixtures for SD selected-temp
and CFexpress direct. After successful encoding, the test changes the
fixture's live DATABASE and MEDIAPRO to reference an existing dummy MXF.
A separate CFexpress direct control leaves DATABASE intact and adds
the reference only to MEDIAPRO. The browser reports the available
file/DB/XML sources and does not probe the payload. The commit creates
only the local intent/failure journal: no
official number is assigned, no media is published, no catalog is
copied or replaced, and no pending claim persists. The fixture files
and the encoded assets retain their hashes. The direct path reports
and retains its already encoded private stage; the local path leaves
its candidate in local temp and does not create a card stage.

These are synthetic read-only/refusal checks for the source flow, not
an assertion that a camera rejects cataloged MXF, recognizes this
synthetic catalog, or supports a generic MXF append. No runtime
behavior or published ZIP was changed in this check.
Neon independently reviewed the paths and saved physical evidence in
`agy-261202144703-7ae0ae`; the XML-only transfer control addresses the
coverage gap it found.

## r32 commit status and packaging guard

Gemini 4 Neon High implemented the write-result UI change in
`agy-261202150021-800ae1` and refined the copy in
`agy-261202150758-8d5044`. Only `stopped` with an explicit boolean
`publication_started=False` displays `提交已停止` and states that the
job neither published formal media nor updated the catalogs. Possible
private card staging and the reported pending-claim path are shown
separately; neither is treated as evidence that the path still exists.
Ambiguous or post-publication results still read `写入未确认`. The
verified result and report action are unchanged. No cleanup, recovery
or card operation was added to the UI. The parallel read-only audit
`agy-261202151138-67777a` found no substantive status-contract issues.

The packager rejects bundled `ucrtbase.dll` and `api-ms-win-*.dll`
before running the frozen edition self-test. Normal PE imports of those
Windows system libraries remain allowed. The admission check rejected
the old r30 runtime and accepted the r31 runtime; Neon audited the
guard in `agy-261202150352-54a009`.

The `r32` engineering ZIP, `output/XAVC-S-Writer-win64-r32.zip`, has
SHA-256 `11c52af636d48aa133ccd31e26e53ea04063fa517675fc7fd1c3e32b6445e35d`.
Its backend modules and media kit match r31; of 72 native members,
only the application executable changed. All 257 source tests passed,
including known and uncertain commit result controls. The frozen
development-host startup, local media success and error checks passed,
with no app console observed and all 257 extraction files unchanged.
Receipt `output/r32-host-evidence/acceptance.json` has SHA-256
`9a875a3e05f5ec979b3c94fa162914fc5799ea822643101089b6a924874dc49e`.
The development-host batch did not write to cards; see the subsequent
configured-guest write control below.

## r32 signed-in configured guest dual-route writes

The exact r32 ZIP ran through the normal native GUI in the existing
offline Win10 LTSC guest, in a signed-in standard user's Session 1.
Both extracts used Unicode paths, denied writes to program files and
retained all 257 file hashes; neither found outside tools on the
original PATH. No physical media was attached to or accessed by the
runner.

A new single-extent sparse 1021 MiB VMDK, pinned by its host path,
VMware SATA slot, runtime UUID/capacity and guest hardware ID, was the
only extra disk. The two exFAT 128 KiB-cluster partitions on that one
backing had distinct volume GUIDs; only the intended partition had
`Z:` during its trial. Two preliminary setup attempts stopped before
formatting. The second recorded a RAW scratch disk exposed read-only.
For the passing run the administrator cleared that attribute on the
identified disposable RAW disk; there was no application failure or
physical-card inference from this setup condition.

| Layout | Route | Partition | Outcome |
| --- | --- | --- | --- |
| CFexpress-like `M4ROOT` | Direct on the target | 2 | `C0003`, verified; reused the direct stage |
| SD-like `PRIVATE/M4ROOT` | Selected local temp | 3 | `C0003`, verified; copied via a separate card stage |

Both used the same silent synthetic input and produced 78 decoded
1080p59.94 video frames at the 25 Mbps setting. Each preserved the old synthetic MXF, left
catalogs unchanged through preparation, and skipped the late
`C0002.JPG` reservation. Both recorded the 18 expected events, matching
local backups and the companion report displayed in the GUI. Declining
final confirmation produced no transfer journal. The Direct trial also
exercised uninitialized-card refusal, MXF input refusal and declining
direct preparation before its successful write.

After each run, the admin took the scratch disk offline, observed `Z:`
disappear, and brought it online read-only. The same partition GUID and
geometry were observed again. Hashes of the three new assets, both
catalogs, the synthetic MXF and the empty late reservation matched.
This is a same-boot volume remount, not a power loss or independent
physical storage test.

Evidence is in `output/r32-guest-dual-route-3/`: both `trial-*.json`,
`journal-*.jsonl`, catalog reports/backups, partition proofs and
`remount-*.json`, plus `runtime-sata-binding.txt` and both restoration
receipts. The temporary account was disabled, the task removed, and
the original login values and byte-exact VMX restored after normal
shutdown. The backing and test evidence were retained. Neon reviewed
the protocol in `agy-261202151918-c8cb76` and independently checked the
passing receipts in `agy-261202153856-795bad`.

The guest is configured, not pristine, and this is not a physical
camera test or cross-monitor/DPI qualification. The
[confirmed physical playback results](gui-r30-camera-playback-handoff.md)
belong to the separate r30 batch.

## r33 desktop Qt packaging trim

On 2026-12-03, the archive size fell from 65,021,740 to 60,987,999 bytes.
On the untrimmed r32 archive, recompressing the same member payloads at
Deflate level 9 saved only 590,042 bytes. The r33 build uses that level
and excludes `qwebgl.dll`, the remote WebGL platform, before PyInstaller
resolves its DLL dependencies. The archive omits that plugin and four
dependencies: `Qt5Quick`, `Qt5Qml`, `Qt5QmlModels`, and `Qt5WebSockets`.
No retained PE has a normal or delay import of any of these files.
The native Windows, minimal and offscreen platforms, Vista style, JPEG
plugin, and software OpenGL/ANGLE fallback binaries are byte-identical.
There are no UI or writer source changes; both media tools, their source
archives, and the PyQt5 source archive are byte-identical to r32.

`output/XAVC-S-Writer-win64-r33.zip` SHA-256:
`b90b7bd105c7bed8e1c0ae227b0815bb9124d7f695392c9c6d245d161450adf7`.
All 257 source tests passed. The development-host frozen acceptance
verified the writer edition, successful local preparation, failure
handling, and no observed console; all 253 protected program files
were unchanged. Evidence: `output/r33-host-evidence/acceptance.json`
(SHA-256 `d981bd2125f00fd81748872efbf7a07ad50dd10949c297607ec297700119741c`).
This is above the optional 50 MB target. The development-host control
did not exercise guest writes, clean Windows, cross-monitor scaling,
or physical cards.

## r33 signed-in configured guest dual-route writes

The pinned r33 ZIP was replayed through the normal GUI in the existing
configured, disconnected Win10 LTSC guest. A standard user's signed-in
Session 1 ran both routes from protected Unicode-path program trees.
All 253 extracted files were unchanged in each run. Only a fresh
VMware SATA backing with two independently identified exFAT partitions
was used; no physical media was connected to or accessed by the guest.

| Layout | Route | Partition | Outcome |
| --- | --- | --- | --- |
| CFexpress-like `M4ROOT` | Encode on target, then rename | 2 | `C0003`, verified |
| SD-like `PRIVATE/M4ROOT` | Encode in selected local temp, then copy | 3 | `C0003`, verified |

Both synthetic trials decoded 78 output frames. They observed unchanged
catalogs through preparation, no transfer journal after declined final
confirmation, late allocation around `C0002.JPG`, and the complete
18-event sequence (catalog read, three assets placed, two backups, then
two catalog replacements). Both original catalog backups matched their
pre-write hashes. After each volume went offline and was brought back
read-only, seven hashes matched: both catalogs, the three new assets,
the untouched synthetic MXF, and the late reservation.

Receipts and raw journals are in `output/r33-guest-dual-route-2/`.
The `trial-Direct.json` and `trial-Temp.json` SHA-256 values are
`b32d039b7ab9a16cd17b692e92c2b814ea10bc4e7e99daf3d2a1811123eac530` and
`5b66ea27db3b6d952767322f96ee9dd70835daf6960edc578bd80e689ec4716e`.
The first attempt had stopped before provisioning or app launch:
`checkToolsState` returned `installed` despite guest Tools startup.
The passing replay used a real guest operation as its readiness check.
The VM shut down normally, the original VMX hash matched, and the test
account was disabled and its scheduled task removed.

This is a virtual-volume regression on an already configured guest,
not clean-Windows, multi-monitor DPI, power-loss, or camera acceptance.

## r33 native DPI bounds on a small guest display

The same r33 ZIP ran in two fresh standard-user profiles in the existing
offline Win10 LTSC VM, with no extra disk. Each test set only that
profile's Windows scale before login and cleared Qt environment overrides.
`GetDpiForWindow` verified the native DPI, and DWM extended frame bounds
were compared with the monitor work area in physical pixels. The
guest desktop was 1024 x 768 in both runs.

| Scale | Window DPI | Work area | Initial visible frame size | Result |
| --- | ---: | ---: | ---: | --- |
| 125% | 120 | 1024 x 718 | 1177 x 814 | Outside work area; MSAA changed tabs and round-tripped the input field |
| 200% | 192 | 1024 x 688 | 1884 x 1300 | Outside work area; the MSAA probe did not switch to the writer tab |

The 200% receipt shows the browser tab still selected after the
automated action. It does not establish that a user cannot switch
tabs. First-logon animation covered the captured desktop in both runs,
so the screenshots do not qualify text rendering or interactive layout.
The reproducible finding is that native scaling does take effect, but
the initial window does not fit this work area at either scale. This is
consistent with the current fixed logical minimum of 940 x 620 before
window decoration. No maximized or larger-resolution layout, live
scale change, or cross-monitor transition was tested.

The receipts, including the 200% unsuccessful probe and raw geometry,
are in `output/r33-guest-dpi-120/` and `output/r33-guest-dpi-192/`.
Both test accounts were disabled, both scheduled tasks removed, and
the original VMX was restored after shutdown. There were no application
UI changes, card accesses, or new Gemini jobs.

## Late-allocation short write and native exFAT disk full

Two new source tests exercise the production late-allocation transfer,
not the earlier transaction lab. An injected 64-byte media write
returns a short count to the real copy loop. It leaves only a partial
private stage, with no final media or backups and no retained claim.
An injected `ENOSPC` on the second catalog staging write leaves all
three new media files, both exact backups, and the pending claim; the
two formal catalogs remain original and a repeat commit is refused.
All 259 source tests passed. These tests do not change the r33 ZIP.

A separate headless run used the exact application source and media
tools extracted from r33, in the configured Win10 guest. The only
target was a fresh 1 GiB file-backed exFAT VHDX with a synthetic
CFexpress layout. A lab-only reservation reduced the free space to one
128 KiB cluster **after** the normal capacity preflight, first before
local-temp media copy and then before staging `DATABASE.BIN` after
media publication and backups. Actual filesystem writes, not a mock
exception, returned `ENOSPC` (errno 28) in both cases.

Both native failures reported `stopped` and recorded no catalog
replacement or completion. The first published no media and retained
no claim; the second left the three new media files and two byte-exact
backups, retained the claim, and blocked a repeat commit. Both catalog
hashes and the existing synthetic MXF hash stayed unchanged. The
virtual image was detached, the guest shut down and the VMX restored.
See `output/r33-exfat-disk-full-evidence/` for the volume proof, results
and raw journals. The test did not cover a frozen GUI fault display,
direct-encode disk exhaustion, surprise removal, or physical cards.

## r33 identical media across both exFAT layouts

The app source and media tools from the exact r33 ZIP ran headlessly in
the existing offline Win10 guest. Each preset was encoded once from a
native-resolution, tagged synthetic motion/stereo source. The same
three prepared files per preset were passed to the current
late-allocation writer in local-temp mode on two distinct, newly
formatted virtual exFAT disks. This exercised the live catalog read,
asset placement, backups and replacement on both layouts, not the old
NTFS batch writer or the frozen GUI.

| Preset | Clip on each virtual layout | Decoded frames | MP4 bytes |
| --- | --- | ---: | ---: |
| 1080p29.97 / 16 Mbps | `C0002` | 150 | 11,234,596 |
| 1080p29.97 / 50 Mbps | `C0003` | 150 | 31,777,558 |
| 1080p59.94 / 25 Mbps | `C0004` | 300 | 17,615,893 |
| 1080p59.94 / 50 Mbps | `C0005` | 300 | 32,412,687 |
| 2160p29.97 / 60 Mbps | `C0006` | 150 | 41,263,031 |

All ten appends verified. Across the two layouts the corresponding
MP4, sidecar XML and JPEG SHA-256 values matched, including the 4K MP4
`d8bbcf1ab1bea034e9c3d2c28cd4a6c51927c9267f897d0bb2e2c9c6396d1957`.
The two catalogs on each layout referenced its own path structure.
The first append used a synthetic initialized zero-movie catalog; each
subsequent append preserved earlier active database records and media
hashes. Each run preserved its synthetic unreferenced `C0001.MXF` and
verified both original catalog backups.

Media hashes, both volume proofs and per-append receipts/journals
are in `output/r33-dual-layout-matrix-evidence/`. Summary
`identical-media.json` SHA-256:
`73b533e89e4f037a6d56fb35baec8b4703b60b6729d2295393f3e4a0f3c13ba5`.
The guest shut down and the original VMX was restored. This is a
same-media, different-catalog virtual control. It is not the
same-media physical-camera trial in stage C, an independent remount
check, or a claim of ILCE-7RM5 playback.

## r33 live drive-letter reassignment on virtual exFAT

The current writer from the r33 source snapshot was exercised headlessly
in the existing offline Win10 guest. A pinned blank VHDX supplied two
distinct disposable exFAT partitions. The test used Windows mount-point
operations to move `Z:` from the original partition to the other
partition, and confirmed the new volume GUID before continuing the
actual writer operation. It did not mock the volume-identity check.

- **During media copy:** after the first chunk's identity check, `Z:`
  was reassigned. The already-open handle wrote 64 KiB to the original
  private stage. The next check stopped the transaction with
  `Selected card volume changed`. Neither original catalog changed,
  no final media was published, and no pending claim remained.
- **Immediately before the first catalog replacement:** after media
  placement and both backups, `Z:` was reassigned. The already-admitted
  `DATABASE.BIN` operation was still bound to the original volume
  GUID and changed only that volume. The writer then stopped before
  replacing `MEDIAPRO.XML`. The original XML, both local backups, new
  media and pending claim were retained in their respective locations.

Neither run reported success or wrote a completion event. On the
replacement volume, the file inventory and all three baseline hashes
were unchanged in both runs. The original mapping was restored, the
image detached, and the VM shut down with its original configuration.
The result and volume proof are in `output/r33-live-letter-remap-evidence-5/`.
`remap-results.json` SHA-256:
`83f9ea4715d0073a19e62249ee11f9d6823430998bba1bf618d565f5aa683947`.
This tests native reassignment while the original device remains online,
not surprise removal, power loss, auto-repair, or physical cards.

## r33 virtual exFAT detach during transfer

The r33 source writer ran in the existing offline Win10 guest against
two fresh, separately identified VHDX copies with a synthetic
CFexpress catalog layout. At each test checkpoint, Windows
`Dismount-DiskImage` removed the exact VHDX, and the harness confirmed
that the backing and `Z:` were absent. The writer was left running
and did not receive an injected exception. In each case a second
process verified the image after mounting it read-only with the same
volume GUID and partition geometry.

| Detach checkpoint | Outcome | State confirmed after read-only remount |
| --- | --- | --- |
| All three private assets copied and checked, before final publication | Stopped, no retained claim | All three private assets intact; no final media; both catalogs and synthetic MXF unchanged |
| `DATABASE.BIN` replacement returned, before its readback | Stopped, claim retained | New `DATABASE.BIN` and all three final assets intact; original `MEDIAPRO.XML` and synthetic MXF unchanged; both original backups matched |

The second journal ended with failure after `replace`, not `replaced`:
the readback got WinError 3 while the volume was absent. The later
read-only check established that the first catalog had in fact changed.
Neither run wrote a completion event or reported success.
Receipts, journals and mount proofs are in
`output/r33-detach-exfat-evidence-2/`. The VM shut down and its original
configuration was restored. Windows performed an administrative
detach, which can flush pending writes; this does not exercise device
surprise removal, power loss, or physical cards.

## r34 local native input provenance guard

An offline r33 audit matched the names and recorded SHA-256 values of
13 cached wheels to the exact archived lock. It cross-checked unpacked
wheel member hashes against both cached and installed `RECORD`s and
the ZIP. These are cached download records and local byte matches,
not fresh verification of original wheel archives. The per-file
report is `output/r33-offline-origin-audit.json` (SHA-256
`cd99d79a671119b1bc3b923018926eca4eeaa6adfa2f233cacc2c6874acea28d`).
For example, the Qt wheel contains its own VC++ 14.26 and D3D compiler
files, while the local CPython tree supplies the separate VC++ 14.44
files and OpenSSL 3.5.4 DLLs. Matching a local input does not establish
its upstream build provenance or redistribution terms.

The builder now refuses native output with no matching build input
and writes `runtime_inventory.native_input_evidence` into the ZIP
manifest. The r34 manifest accounts for all 67 native files: 45
installed-wheel member matches, 19 CPython-tree matches, two media-kit
matches, and one generated executable whose PE `.text` matches the
recorded PyInstaller bootloader. The 66 native dependency files and
all `xavcui` source files are byte-identical to r33.

`output/XAVC-S-Writer-win64-r34.zip` is 60,994,310 bytes; SHA-256:
`08a2f520018cd40def8c4534442272044ff7f27f1327a8df77e97aafd6725f14`.
All 261 source tests passed. The development-host frozen control
checked the writer edition, local media success and error cases, no
observed console, and all 253 protected program files unchanged.
See `output/r34-host-evidence/acceptance.json` (SHA-256
`4e7720cb69e474bfc1ff4367729c260581e4397c003d2765895d7a1cdf4c90fe`).
No guest or physical write test was rerun for r34. Exact upstream Qt,
CPython and transitive build/source evidence, Windows redistribution
review, and clean-Windows acceptance remain separate release gates.

## r34 offline rebuild from the archived source

The pinned r34 archive supplied the application source, hash lock,
PyQt5 source archive, and sealed media kit. No working-tree app
sources or previous build venv were used as inputs. On the same
development host, a fresh CPython 3.11.13 venv installed all 13 locked
packages with `uv --offline pip sync --require-hashes --only-binary :all:`,
using the existing offline wheel cache. The archived builder froze the
app with a fresh PyInstaller cache and verified its source and native
input inventory. The media tools were reused from the archive, not
rebuilt from C sources.

The two archives have the same 253 members. Only the generated EXE,
the standard-library ZIP and their manifest entries differ as member
payloads; the outer ZIPs are not byte-identical. The 155 standard-library
member payloads matched despite a different ZIP order. The 307 embedded
Python entries matched after normalizing code filenames, boot archive
options and payloads matched at the same scope, and all 66 native
dependency files matched byte-for-byte. The bootloader text and
native-input evidence matched as well.

Rebuilt ZIP:
`output/r34-offline-rebuild/XAVC-S-Writer-win64-r34-offline-rebuild.zip`
(SHA-256 `6d466cf5c48cb8ded5daf052307efbe610631e77698833cc8e1b3b88da32b7bb`).
Build logs and `comparison.json` are in the same directory;
the rebuild driver is `output/r34-offline-rebuild.py`. The rebuilt
ZIP separately passed the development-host frozen writer, local media
success/error and console observer checks with 253 protected files
unchanged. See `host-evidence/acceptance.json` there (SHA-256
`4d4bcdf3c232189d1d0b1a7979f0e4e11f5c796cf1cf190582c590c4e393a38c`).
This is a reconstruction from archived inputs on the same host.
It does not establish bit-identical builds, raw third-party wheel
availability outside that cache, clean-Windows compatibility, or rights
to distribute the third-party binaries.

## r34 media source rebuild and encode repeatability control

Using only the two archives and the scripts taken from r34, the
development host rebuilt FFmpeg 8.0.3 and the pinned x264 commit offline
with Git Bash and MinGW-w64 GCC 11.2.0. The archived sealer accepted
the GPL/static component profile and the exact source/recipe hashes.
The new tools report the same component configuration (after
normalizing the recipe helper path) and direct/delayed PE imports.
Their sizes match the packaged tools, but the binaries and multiple
PE sections differ; this is not an exact binary reproduction.

Both pairs passed the application media preparation and validation on
all five synthetic presets. Frames, stream properties, decoded PCM
and thumbnails agreed. The encoded H.264 and decoded video hashes
differed in four of the five preset comparisons. The two decoders
agreed when given the same file, so this was not a decoder disagreement.

With the existing four encoder threads, two runs of the same
1080p59.94/25 Mbps job did not reproduce the same decoded-video hash
even within either tool pair. The pre-encode filtered YUV hash agreed
across the two pairs. With only the encoder thread count changed to
one, two runs with each pair yielded the same Annex B SHA-256
`bfec28f667ae790fd4a355d4ef737839861d1be86b42d45d0b6e2867705fd639`.
This is a bounded result for one input/preset, not a general
determinism guarantee or proof of the underlying cause.

See `output/r34-media-source-rebuild.log`,
`output/r34-media-source-rebuild/kit/media-build.json`,
`output/r34-media-source-verification-2/comparison.json`, and
`output/r34-media-repeat-control/repeat-control.json`. The engineering
ZIP still contains its original media tools; no default encoder
settings or UI changed. The rebuilt pair was not used on physical
cards or qualified as a replacement release dependency.

## r34 three-minute software seek control

An offline test used the exact r34 archived application source and
original media executables. A synthetic 1080p59.94 motion/stereo
source was repeated 36 times without re-encoding the input, yielding
180.18 seconds of video and 180.00 seconds of source audio. The
production local-temp preparer used the 1080p29.97 / 16 Mbps preset
with `fast`, without selecting a card.

The finished MP4 contains 5,400 decoded video frames and 8,648,640
stereo PCM sample frames, both 180.18 seconds. The initial input
inspection recorded a 32-packet limit; the finished-asset check still
decoded the complete video and compared it and the PCM with the
intermediate. Output MP4 SHA-256:
`417787a9d8de7ee105a48a39222fc4eb18d1665fa9a7436705a3fd429dea91a0`.

An additional FFmpeg test sought to video frame indices
0, 149, 1801, 3601, 5371 and 5399. Each hash matched the frame obtained
by sequential decode, including the last frame. Four 100 ms PCM
windows reached by seeking to 0, 61, 121 and 179 seconds matched the
corresponding slices of sequentially decoded audio byte-for-byte.
Results: `output/r34-long-media-control/long-media-result.json`,
SHA-256 `03f972a4f3ce85c7d278e5d0a016f10c5eff19c0107f9574662274e776c8e598`.

This exercises software seeking and long local preparation, not a
physical write, camera seeking or audible camera playback. It is
independent of the earlier physical long-clip feedback.

## r34 native DPI bounds at 1920 by 1080

The pinned r34 frozen executable ran in the existing Win10 guest, in
separate signed-in standard-user profiles at native Windows 125% and
200% scaling, with no Qt scale overrides. The temporary guest mode
was 1920 x 1080 in both cases. `GetDpiForWindow` confirmed the
application DPI and DWM returned the initial physical frame bounds.

| Scale | Window DPI | Work area | Initial frame `(L,T,R,B)` | Result |
| --- | ---: | ---: | --- | --- |
| 125% | 120 | 1920 x 1030 | `(8, 0, 1535, 989)` | Fits the work area |
| 200% | 192 | 1920 x 1000 | `(11, 0, 1939, 1300)` | Extends 19 pixels right and 300 pixels below the work area |

The native accessibility probe switched to the writer tab, wrote and
read the input field, and closed normally at both scales. A direct
desktop capture was obstructed by the guest sign-in/lock display;
the recorded images are application-only `PrintWindow` renders.
The `*-window.png` files show the whole window and the corresponding
`writer.png` files render it at its measured position clipped to the
physical screen, without a taskbar. The 125% writer layout fits.
At 200% the default screen crop omits the lower writer actions,
despite the accessibility smoke test passing. Maximization, physical
interaction and transitions between monitors were not tested.

Evidence: `output/r34-dpi-bounds-120/` and
`output/r34-dpi-bounds-192/`. The original guest mode, login state and
VMX were restored; the temporary accounts were disabled and the
guest was shut down. No physical card was used, no UI work was
delegated, and this is not clean-Windows or cross-monitor coverage.

## r34 edge inputs with the bundled media tools

Five synthetic inputs exercised the exact r34 archived source and
original packaged FFmpeg/ffprobe through the current local-temp
preparation path. The four isolated controls were no source audio,
the BT.601 SMPTE 170M matrix (with Rec.709 primaries and transfer to
isolate the matrix), 4:3 anamorphic video, and top-field-first
interlaced video. A fifth control combined all four.

All outputs passed structural and full decode checks at 1080p59.94,
Rec.709 limited, square pixels and progressive scan. The no-audio
input produced exactly 43,243 all-zero stereo PCM sample frames for
54 output video frames; its opening input probe sampled 32 frames.
The other short samples aligned audio to video, with nonzero PCM for
the three tone-bearing inputs. Both interlaced controls produced
12 distinct progressive decoded frames from six input frames. The
4:3 controls kept neutral black sidebars (luma 16), and the matrix
control and combined control produced Rec.709 red-patch luma 62
instead of just relabeling the input.

Results: `output/r34-edge-media-controls/comparison.json` (SHA-256
`c7092f3c09394e7b1d952b795dff3c48e9c4243e41907b228daae0a3fc6b5185`).
These are bundled-tool software controls, not a firmware acceptance
of those input classes; no cards or UI were involved.

## r34 standard ZIP recompression control

7-Zip 25.01 recompressed the pinned r34 engineering package using
standard ZIP Deflate. The 253 file paths, sizes and SHA-256 values are
unchanged, including the executable, graphics fallback, media tools,
source archives and notices. Only ZIP methods 0 and 8 (Store and
Deflate) are present. The original archive was retained; this is an
alternate ZIP of the same build, not a new executable revision.

`output/XAVC-S-Writer-win64-r34-compact.zip` is 59,348,035 bytes,
down from 60,994,310 bytes (1,646,275 bytes, 2.70%, smaller).
SHA-256: `113706c3a7ebf6b75083b02285f5488f109bd7d31cbe2563fb6206364a269bae`.
Qt still accounts for 25,441,911 bytes of compressed payload;
source and notices account for another 15,773,814 bytes. The archive
is above the optional 50 MB target. No graphics component or source
archive was dropped to reduce the size.

The Windows ZIP reader extracted it and the development-host frozen
writer, local media success/error and console checks passed with all
253 protected files unchanged. Evidence is under
`output/r34-compact-control/`, including `comparison.json` and
`host-evidence/acceptance.json` (SHA-256
`d10dbaead4a97a669445a09d63ebe121f55d4b19d92234145cacef8cf6009d6e`).
This is not a new guest, physical card or clean-Windows test.

## r35 local claim staging

The previous writer wrote its official local `.pending` claim before
entering the transaction error handler. A local disk-full error during
flush left a claim but no journal, requiring intervention even though
the card catalog had not been read. The new writer first creates
and checks a unique `.claim.new` file on local NTFS. Only then does
it reserve the `.pending` name with a no-overwrite hard link, discard
the draft name, and check the claim before reading any live catalog.
The five card operations and the catalog replacement primitive did
not change.

Failure during the draft write/flush stops without a published claim
and reports the diagnostic draft path. The same prepared clip can
retry after local storage is available. If another job wins the
claim, its marker remains unchanged and nothing is published to
the card. Result handling after acquisition or media publication
retains the existing unresolved-claim policy. The added tests
reproduced the old failure and verified both new cases. All 263
source tests passed.

The r35 frozen writer completed the direct and selected-local-temp
routes in the existing Win10 guest, using only virtual exFAT.
Each signed-in standard-user run retained all 253 program files,
recorded the expected 18 events, and matched seven file hashes
after a read-only remount. See `output/r35-guest-dual-route/`.
The original VM configuration and login settings were restored.

`output/XAVC-S-Writer-win64-r35-compact.zip` is 59,348,988 bytes
(SHA-256 `275306a2dd5496a0f98bc61f07d2d210415435d6806fc07bb98dbe1b54b7b6ad`).
All 253 payloads match the guest-tested
`output/XAVC-S-Writer-win64-r35.zip` (SHA-256
`3c2785f7f2def6c0ec90eaaf13e284cc377f02cadeb2c43a4a4d8c2d6256491d`).
Both ZIPs passed the development-host frozen acceptance.
See `output/r35-host-evidence/` and `output/r35-compact-control/`.
The UI and media binaries are unchanged from r34. No physical card
or clean Windows system was used.

## r35 loaded runtime origins in the configured guest

The same pinned r35 ZIP repeated both GUI routes in the existing
disconnected Win10 guest. Each signed-in standard-user process was
sampled after native window creation and again after media
preparation. Each write and read-only remount passed. Every sampled
bundle module was checked by SHA-256 against the exact archive and
its build manifest. Other sampled module paths were under the
Windows directory; those paths alone do not prove inbox provenance.

| Route | At native startup: bundled / Windows tree | After prepare: bundled / Windows tree |
| --- | ---: | ---: |
| Direct | 36 / 60 | 42 / 69 |
| Local temp | 36 / 58 | 43 / 70 |

At all four checkpoints `ucrtbase.dll` was from `System32`.
Observed VC++ 14.x `VCRUNTIME140.dll` came from `_internal`,
and `VCRUNTIME140_1.dll`, `MSVCP140.dll` and `MSVCP140_1.dll`
came from the packaged Qt directory. No VC++ 14.x module in a
Windows or other directory was observed. The packaged FFmpeg and
ffprobe direct PE imports still list only the four recorded system
DLLs, with no delay imports; this is static evidence, not a full
child-process load trace.

See `output/r35-loaded-module-routes/` for both per-phase inventories,
the remount receipts and `module-summary.json` (SHA-256
`ce265bcd1cdc75f9f2dd9082ee28ecb61f3e74b31a92374eab525ae687bd7ee8`).
The VM shut down and the original configuration and login settings
were restored. This measures selected points in a configured guest.
It does not prove that every code path works without an installed
redistributable, that the Windows-provided modules were present on
an untouched system, or that the bundled binaries may be redistributed.

## r35 signed-in guest browser and Explorer acceptance

The exact standard r35 ZIP ran at native 96 DPI (100%) under a signed-in
medium-integrity standard user in the existing offline Win10 guest. The
fixture was a disposable guest-local NTFS folder with a non-ASCII name
and two synthetic SD catalog entries: `C0001.MP4` present with its
referenced JPEG, and `C0002.MP4` missing.

- The browser showed 1920 × 1080, 59.94 fps, 2.88 MB, H.264 High
  `yuv420p`, and stereo 48 kHz `pcm_s16be`. It reported no database
  bitrate, displayed the file-header declaration of 25.00 Mbps
  separately, and rounded the independently probed 24,782,968 bps to
  24.78 Mbps for the actual video stream.
- Application-window renders showed the referenced JPEG in the table
  and detail pane, and missing-file placeholders for the absent clip.
  Crops of the present detail and table thumbnails correlated with
  the resized fixture JPEG at 0.997 and 0.914 respectively; the
  equivalent crops of the missing row did not match. The capture is
  an application-window render, not a desktop layout or scaling pass.
- The missing clip's context action was disabled. Invoking the
  present clip's context action opened actual Windows Explorer. Shell
  COM confirmed exactly one item selected, the intended `C0001.MP4`
  in the fixture's `CLIP` directory. No shell call was mocked.
- After closing that window, changing only the target's last-write
  time made the original scan row refuse the action with `Media
  changed after scan`; no Explorer window for that folder opened.
  The time was restored, all five fixture content hashes and
  last-write times matched the baseline, all 253 package files
  remained unchanged, and the GUI exited normally.

Evidence: `output/r35-guest-browser-2/`, including `browser.json`
(SHA-256 `884cdde84706542cc9785c311f5af4195a2bb37486a2c5747a7d09031fd3be77`),
`present.png`, `missing.png` and `fixture.zip`. The temporary account
was disabled, login settings restored, and the existing VM shut down.
No new VM, physical card, or application change was involved. This
acceptance covers the SD browser fixture only and is not a substitute
for clean Windows, cross-monitor DPI, or physical playback testing.

## r35 direct encoding on a full native exFAT volume

The r35 archived source and bundled FFmpeg/ffprobe ran headlessly in the
existing offline Win10 guest. The target was a fresh copy of the disposable
1 GiB exFAT VHDX (128 KiB clusters), populated with a synthetic CFexpress
layout and a sentinel `C0001.MXF`. A test-owned reservation consumed real
filesystem space; no application write was replaced by a fake error.

| Checkpoint | Free bytes after reservation | Observed result |
| --- | ---: | --- |
| Before creating the encode work directory | 131,072 | The directory creation failed with WinError 112; libx264 was not launched. |
| Before the normal encode workspace check | 1,048,576 | The capacity check stopped preparation before libx264. |
| After preflight and the opening video probe, immediately before launching libx264 | 131,072 | FFmpeg reported `No space left on device` (`-28`) while muxing and closing `picture.mov`; the partial file measured 36 bytes at process exit. |

For the third case, only the test driver waited for FFmpeg to exit before
returning the `Popen` object, making the native muxer error observable.
The production polling guard then reported `Insufficient local workspace
for encode, packaging and verification`. In this direct route, that
message refers to the **target volume**, not the local catalog-backup disk.
The control does not assert which diagnostic wins without the test barrier.

All three preparations returned `failed` and left their diagnostic report
but no transfer receipt, journal, pending claim, private stage, or published
clip. The catalog payload-read function was not called. Both catalog hashes
and last-write times, and those of the existing MXF, remained unchanged.
After space was released, another direct preparation and explicit commit
verified `C0002`, including all three new media files, the two replacement
catalogs and both original catalog backup hashes. The sentinel MXF remained
unchanged. The lab image was detached and the VM shut down; the VMX matched
its original hash.

See `output/r35-direct-disk-full-2/`: `direct-disk-full.json` (SHA-256
`32e72fe9824d368605a337dc9f6a0479f34ee7143f0d9416165e0dc9442e74bd`),
the per-checkpoint receipts, volume proof and `retry.jsonl`. The current
worktree separately passed all 263 GUI source tests. This control does not
cover a frozen GUI error dialog, a physical card, an abrupt disconnect,
or free-space exhaustion on a different filesystem. No application file
or ZIP was changed.

## r36 encode workspace diagnostics

The r35 direct-encode control showed that the capacity error said
`local workspace` even when encoding on the target card. It could also
mask an error from a child that had already failed. The r36 backend
identifies either the target card or the local workspace and includes
the actual checked directory. The subprocess runner preserves stderr
for an already-completed failure while retaining output bounds and
storage checks during processing and before accepting success.
This changes diagnostics, not a write gate, catalog order or UI.

All 265 source tests passed, including both destination messages and
the distinction between failed and successful tool exits. The archived
r36 source and bundled tools repeated the three native exFAT failure
checkpoints in the existing guest. The preflight named the target card.
With the same test barrier, the finished FFmpeg failure now reached
the preparation report as `No space left on device`; `picture.mov`
was 36 bytes at tool exit. There were no catalog payload reads,
replacements, published clips, or pending claims in the failed runs.
After releasing space, the same volume accepted and verified `C0002`.
See `output/r36-direct-disk-full-1/direct-disk-full.json` (SHA-256
`162331372becba39a7cffa599a2e5d1481e379bccd32cd686c21ccab6ea497c9`).
This is a backend fault test, not a frozen GUI fault or removal test.

`output/XAVC-S-Writer-win64-r36-compact.zip` is 59,349,940 bytes
(SHA-256 `e6d7d4d08fe2eb509aa0fff7e2ec7161084aa05a2ba5ed0518b6ba6181639d59`).
All 253 member payloads match the standard r36 ZIP (SHA-256
`b1f93a75b3c83b25a615d52b37cc1b2747e76fde83ea77bbd294b3244748199b`).
Compared with r35, only the executable, manifest, base-library container
and the two changed source and two changed test files differ. All 155
base-library member payloads and native runtime files still match.
The compact ZIP passed frozen development-host acceptance, including
success and failure media self-tests and the no-console check across
the observed stages. See `output/r36-compact-control/`. No clean Windows
or physical camera acceptance is implied.

The exact compact ZIP also completed the direct CFexpress-layout and
selected-local-temp SD-layout writes on separate virtual exFAT partitions
in the existing offline Win10 guest. Both ran on a signed-in standard-user
desktop and retained all 253 program files. Each read-only remount
matched seven files, including both catalogs, the three new media
resources, and two pre-existing fixture entries. See
`output/r36-guest-dual-route/`, including `remount-Direct.json` (SHA-256
`d9760f72b2e76ec9234e369879c94324b27fe2b7dd2b73d2c6a960bce7e4d9e8`)
and `remount-Temp.json` (SHA-256
`e017090f274267f87f9446447db78a464ac312eeeaa34fad97f350d1f7bb171e`).
The temporary account was disabled, the login configuration restored,
and the original VMX hash verified after shutdown.

## r36 frozen GUI capacity refusal and retry

The same r36 compact ZIP ran on the existing offline Win10 guest's
signed-in standard-user desktop. The only target was the pinned
disposable virtual SATA exFAT partition with a synthetic CFexpress
layout. The desktop test reserved 490,340,352 bytes on that partition,
leaving 1 MiB, then invoked direct preparation and accepted its
normal confirmation.

The actual window's issue field displayed `Insufficient space on the
target card` with the checked staging path. Final commit was disabled
and direct preparation was enabled again. The job retained a failed
report but no transfer receipt; both catalog hashes and the existing
MXF hash were unchanged. No formal MP4, XML sidecar, or thumbnail,
private stage, or transaction file was left by the failure.

The test removed only its reservation, restoring 491,388,928 bytes
of free space. It retried and confirmed final commit in the same GUI
process. The successful run verified `C0003` and both original
catalog backups. The seven fixture files matched the expected hashes
after an independently checked read-only remount. The temporary
account was disabled, logon settings restored and the VM shut down
with its original VMX hash.

Receipts are in `output/r36-frozen-full/`: `fault.json` (SHA-256
`cc429efa358fc715c314ba0c7fa5a4a8f48519850a0fda9adff3c7e5ec482b6e`),
`failed-prepare-report.json`, `trial-Direct.json` and
`remount-Direct.json`. This is the frozen GUI **capacity preflight**
case, not a GUI test of an FFmpeg process hitting disk-full during
muxing. No application file, release ZIP, or physical card was changed.

## r36 fresh offline Windows 10 runtime control

The existing Win10 VM was temporarily booted on a separate, newly
created 64 GiB sparse SATA system disk and separate EFI NVRAM.
Its configured system disk was not attached for this run. The original
Microsoft LTSC 2021 Evaluation ISO was rechecked against its saved hash
and repacked with only the setup answer and test material; the derived
read-only ISO SHA-256 was
`350aaa63528dbc608d1b18291c3035c2cbcfd881afebfb86b981d32cec4ec19c`.
Setup selected WIM index 1 and installed Windows 10 Enterprise LTSC
Evaluation 19044.1288. No network device, physical disk, USB device,
shared folder or Tools installation was used. A virtual serial output
file carried the first-logon marker without guest integration.

The exact r36 compact ZIP passed the startup and success/error media
self-tests on the fresh installation, under a medium-integrity local
standard user. The guest read the pinned ZIP from the virtual optical
drive, extracted it into a Unicode path protected against writes,
and verified all 253 program files remained unchanged. The private
desktop observer saw the four expected positive-control console windows
and no console windows in the application startup, media success or
media error cases. The app reports show a verified local candidate
and a malformed-input rejection, neither of which wrote a card.

The outer harness received the boot marker but not its final serial
receipt. It timed out, stopped the isolated VM and restored the original
VMX. The application acceptance report, raw window observation and
two job reports were recovered without mounting or modifying the
powered-off virtual disk. Their hashes were checked against each other
and the pinned ZIP. Queries against copied SOFTWARE and SYSTEM hives
found no matched redistributable, external-tool or VMware Tools
installation entries or Tools services. System32 on the disk contained
the inbox UCRT and .NET-suffixed VC DLLs, but no `concrt140.dll`.
The original VMX hash was restored and the detached original system
disk and NVRAM retained their prior sizes and modification times.

Evidence: `output/r36-clean-system-1/verified-readback.json` and the
raw files under `guest-readback/`. The raw runner retains its separate
`clean_guest_qualified: false` field; the installation baseline and
test scope are established here using separate evidence. This is a
fresh Windows 10 runtime control, not clean-system acceptance of the
interactive write routes, forced software graphics fallback,
cross-monitor DPI, Windows 11, or physical media.

## r36 fresh Windows 10 interactive dual-route writes

A separate fresh LTSC Evaluation installation on the same existing VM
ran the exact r36 compact ZIP from signed-in standard-user Session 2.
The host attached only a new system VMDK, a pinned 1021 MiB virtual SATA
scratch VMDK, and the read-only setup/test ISO. Before formatting, the
guest bound that scratch disk to SATA port 2 and its expected VMware
identifier suffix. No original system backing, physical card, host
share, network adapter or VMware Tools was attached or installed.
Offline registry readback identified build 19044.1288 and no matching
Tools or redistributable installation entries; the system disk had
inbox UCRT but no `concrt140.dll` in System32.

Both normal GUI routes confirmed and completed `C0003`:
direct preparation and commit on a synthetic CFexpress-layout `Z:`,
and local temporary preparation then commit on a separate synthetic
SD-layout `Y:`. Each run preserved all 253 write-protected program
files, produced the expected commit journal and matching original
catalog backups, and closed normally. An independent SYSTEM test task
verified both filesets before taking the virtual disk offline and
again after bringing it back read-only. The host cross-checked all
seven hashes on each partition against the GUI trials and journals.

An earlier attempt refused the untouched fixture because Windows
had automatically created `$RECYCLE.BIN` in addition to `System
Volume Information`. Inspection of the stopped scratch image
confirmed both entries. Only the test driver was adjusted to ignore
those two directory names; the app and ZIP were not modified.
The outer serial wrapper again emitted the first-logon marker but no
completion summary. After it timed out, the VM was stopped and its
configuration restored. The individual trials, raw journals,
backup files and remount receipts were recovered from the stopped
temporary system disk and independently matched; the aggregate
serial/host harness itself did not pass.

Evidence: `output/r36-clean-system-3/verified-writes.json` (SHA-256
`88965c3e09515ec5482919d6e51955f441c6a6b04e4c9c504323205fb2b1c921`),
with raw data under `guest-readback/`. This covers the two specified
interactive routes on fresh Win10 with virtual exFAT only. Forced
graphics fallback, cross-monitor DPI, Windows 11, flash-media faults,
and in-camera playback remain separate acceptance items.

## r36 packaged software OpenGL on fresh Windows 10

The existing VM booted a separate fresh Windows 10 LTSC Evaluation
installation with no scratch card volume, network, host sharing or
VMware Tools. The signed-in standard-user test found no separately
installed VC++ redistributable or `concrt140.dll` in System32.
The optical test carrier and the r36 compact ZIP were hash-pinned.

- The exact frozen GUI ran with `QT_OPENGL=software`, opened its
  native window, switched to the writer tab, accepted an input-field
  value and closed normally. The module sample did **not** show
  `opengl32sw.dll` in the application process. This is a basic widget
  interaction check, not a claim that the GUI rendered through OpenGL.
- A separate native test executable used the Qt 5.15.2 DLLs and
  platform plugin from the same extracted ZIP, with only that Qt
  directory and Windows system directories on its PATH. It created an
  offscreen desktop OpenGL framebuffer and loaded the hash-matched
  packaged `opengl32sw.dll`: Gallium llvmpipe, OpenGL 3.0 Mesa
  12.0.0-rc2. Two samples read back `(255,0,0,255)` and
  `(0,255,0,255)`, with `GL_NO_ERROR`. The probe is not shipped.

See `output/r36-clean-system-4/verified-graphics.json` (SHA-256
`22c64a63f6f2094a14d01c645143ec0eb76a3762198f9b4f2dc554b8e61c6212`)
and the original guest receipts under `guest-readback/`. The serial
completion marker also confirmed success and the original VMX was
restored after shutdown. This closes the explicit software-OpenGL
control for this environment, not automatic backend selection on
arbitrary GPUs, Direct3D/ANGLE, or cross-monitor DPI. No app, ZIP or
physical card was changed.

## r36 native Windows DPI matrix and writer reachability

The exact r36 compact ZIP ran in fresh signed-in standard-user
profiles on the existing configured Win10 LTSC guest. The guest
display was set to 1920 × 1080 for each trial, with native Windows
`LogPixels` and no Qt environment overrides. `GetDpiForWindow` returned
96, 120, 144 and 192 DPI respectively. The native driver switched
to the writer tab and round-tripped a deliberately nonexistent input
path at each scale; it did not start a transcode or select a card.

| Windows scale | Work area | Initial DWM frame `(L,T,R,B)` | Writer action visibility |
| --- | --- | --- | --- |
| 100% | 1920 × 1040 | `(349,109,1571,901)` | Both actions visible initially |
| 125% | 1920 × 1030 | `(8,0,1535,989)` | Both actions visible initially |
| 150% | 1920 × 1020 | `(10,0,1842,1096)` | Both actions below the work area initially; maximize and scroll to reveal them |
| 200% | 1920 × 1000 | `(11,0,1939,1300)` | Initial frame extends 19 px right and 300 px below the work area; maximize and use the page scrollbar to reveal both actions |

Native maximize brought the DWM frame within the work area at all four
scales but did not by itself reveal the action row at 150% or 200%.
At 200%, the first wheel gesture moved the page only part of the way.
A second run clicked the page scrollbar trough and brought both
actions into the scroll viewport; the input field was then above it.
Window renders corroborate the control bounds. MSAA did not mark the
clipped controls offscreen, so its visibility flags alone are not proof.
No action button was invoked; reachability here means it was brought into
view, not that writing was retested at each scale.

Evidence: `output/r36-dpi-matrix-{96,120,144,192}/probe.json` and
`output/r36-dpi-scroll-192/scrollbar.png` with its probe receipt. The
images are `PrintWindow` renders, some clipped to the measured display
bounds, not desktop captures. Each run restored the original guest
display mode, login settings and VMX; temporary accounts were disabled.
The unchanged UI still has an initial-layout defect at 150% and 200%
in this configuration. This is not cross-monitor or physical-display
acceptance.
