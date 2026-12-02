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
| UI | Gemini 4 Neon (High) designed and implemented both tabs. The Windows Qt integration test switched real saved snapshots at 100%, 125%, 150%, and 200% test scales. Native screenshots in `output/gui-native-final/` distinguish snapshot-only from missing media. A physical cross-monitor transition was not exercised. Explorer tests exercise native PIDL creation and substitute the final window-opening call. |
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
- Three native Qt workbench tests passed at each of 100%, 125%, 150%, and
  200%, including keyboard selection, resetting on source change, busy-state
  disabling and passing the exact selection to the backend. This is
  per-process scaling evidence, not a physical cross-monitor transition.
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
`E:\XAVC-Offline-Windows-Lab-20261202\r22-win10-tools-run-09d9c9622dd1`;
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
`E:\XAVC-Offline-Windows-Lab-20261202\r22-win10-standard-d80ab0c418`.
The `acceptance.json` SHA-256 is
`998563467bb0c2a7d7f7f395bb856fbd37a73b30cf1626c9ae01b00d32317e91`;
the copied observation and both job-report hashes match that report.
At the checkpoint, all 212 source tests passed with `test311`.

This closes the standard-user engineering check on the available VM.
`clean_guest_qualified` remains false: VMware Tools and the x86/x64
VC++ redistributables are installed. The result does not cover a
pristine Windows install, physical cross-monitor scaling, a write
from the frozen app, or public release qualification.
