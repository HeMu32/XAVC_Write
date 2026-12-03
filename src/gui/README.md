# XAVC-S Writer engineering workbench

Windows x64 / PyQt5. Browse cards, prepare XAVC-S MP4 jobs, and explicitly
append verified jobs to initialized SD and CFexpress Type A cards in the
source app or a writer edition. The default portable preview and the old
r17 ZIP do not write to cards. MXF is inventory-only; no existing clip is
deleted or edited, and the tool does not initialize or repair a card.

Camera compatibility targets are ILCE-7M4 and ILCE-7RM5. The user
reported normal playback and audio on ILCE-7M4 for the two-card batch
written by the refactored source backend, in addition to earlier
workflow results. The frozen r28 ZIP did not write that physical batch.
ILCE-7RM5 playback, older BIONZ X and newer BIONZ XR2 bodies have not
been verified. Portable Windows checks do not establish camera playback.

From the repository root:

```powershell
Set-Location src/gui
& 'E:\anaconda3\envs\test311\python.exe' -B -m xavcui
```

The workbench makes no card reads at startup. Choose a card directory or a
saved snapshot to inspect. On saved snapshots, files not included in the
capture cannot be probed or located in Explorer. Jobs and settings go to
`%LOCALAPPDATA%\XAVCWriter`. Encode into a selected local temporary directory
or, after confirmation, directly into a private staging directory on the
selected card. Neither choice reads the catalog during encoding. Confirm the
second step to read the current catalog and allocate the clip number, move or
copy and verify the media under its final name, then back up and replace the
two catalog files. The replacements are separate operations; interruption
has no automatic rollback and may leave an uncatalogued clip. For an error
handled by the writer, the local journal can record the last durable phase
and its error chain, including Windows I/O codes when available. A `complete`
record followed by `failure` means the files passed final readback but final
cleanup was not confirmed. Direct card preparation checks that the required
layout paths exist before encoding, but reads the catalogs only at commit.
An optional local JSON report, saved beside the journal after a verified
commit, lists before/after catalog hashes, backup paths and preserved
catalog gaps. It does not probe existing media or replace mandatory checks.
An export error does not change a verified write into a failed write.
The development
executable directory defaults to `D:\MultiMediaTools\Bin`.
`XAVC_DEV_MEDIA_TOOLS` can point to an explicit absolute local directory.
Frozen builds never use that variable or the user's PATH for media tools.

The source color selector defaults to no assumption. Its Rec.709, BT.601
525/625 and sRGB profiles only fill missing source tags and are reset when
the source path changes. The report separates the requested profile from
the resolved input tags and from the fields that actually used the profile.
Output remains limited-range SDR Rec.709 regardless of the input profile.

Input scan and color are checked against stream headers and the first
32 demuxed packets, not a pre-encode full-file decode. Contradictory or
changing flags in this sample and interlaced display matrices are rejected.
Late scan or color changes can go undetected; the final output is still
decoded and verified in full. The x264 speed preset is independent of
bitrate. The supported writer profiles are CBR: average, minimum and
maximum bitrate are linked and unequal values are rejected rather than
silently mapped to CBR.

Audio is aligned to the first decoded video timestamp. A single audio
track is converted to stereo, and two compatible mono tracks are kept
as left/right in source stream order. Different declared languages,
alternate roles or other ambiguous multi-track inputs are rejected.
An input with no audio receives silence; every output has exactly the
PCM sample count derived from its encoded video frames.

## Verification commands

```powershell
& 'E:\anaconda3\envs\test311\python.exe' -B -m unittest discover -s tests -v
```

Browser tests include synthetic checks and optional private snapshots. The
Qt checks use the offscreen platform by default. For native Windows checks,
use `QT_QPA_PLATFORM=windows` and leave `QT_SCALE_FACTOR` unset to test the
system's actual display scale. `QT_SCALE_FACTOR` is a multiplier, not a
target percentage: `1.5` on a 150% display yields an effective 225%.
Avoid showing native test windows with forced multipliers. Setting
`XAVC_UI_CAPTURE_DIR` saves two screenshots after the snapshot switch, named
by their measured device pixel ratio (DPR).
The transaction lab uses new disposable fixtures and cannot point at a card.
It is not a native exFAT or camera qualification.

The separate `tests/observe_console_windows.py` host experiment uses
`pythonw.exe -I -B`, an absolute path to an extracted media-ready
`XAVCWriter.exe` and a new JSON report path. Pass `--writer-edition` when
testing a writer ZIP. It starts the application on a
private Win32 desktop that is never made active. Calibration deliberately
spawns console children there before and after a no-media startup baseline
and separate passing and failing media self-tests. The result is specific to
the development host and its console provider, not clean-Windows evidence.

## Packaging boundary

`build_portable.py --compact` creates a onefile runtime ZIP plus a separate
corresponding-source ZIP. The runtime ZIP contains `XAVCWriter.exe`,
`BUILD-MANIFEST.json`, the edition notice and license texts. The EXE embeds
the full Qt runtime, including the Windows software OpenGL fallback, and the
validated FFmpeg/ffprobe kit when supplied. Keeping source and runtime as
separate archives reduces the extracted runtime below the 50 MiB engineering
budget; the source archive is still required for the exact build.

`build_portable.py --compact-onedir` is the r36-style alternative. It keeps
the onedir layout and runs directly after a one-time extraction, so it does not
recreate the whole runtime in a temporary directory at launch. The builder
removes only reviewed unused OpenSSL/Qt payloads and applies a pinned UPX 5.3.1
allowlist; Qt platform plugins, software OpenGL, JPEG, FFmpeg and ffprobe stay
unpacked. It writes corresponding source to a separate ZIP, so the runtime ZIP
contains only the executable, manifest and notices. The r57 handoff records
43,785,947 B for `_internal` and 47,972,198 B for the complete runtime ZIP's
unpacked members. That total, rather than `_internal` alone, is the 50,000,000 B
gate. Size is disk usage, not working-set or private-commit memory.

The pinned build inputs are kept under the repository's `build-inputs/` tree,
outside the disposable `output/` tree. `tools/prepare_gui_build_inputs.py`
downloads and verifies the PyQt5 source archive, FFmpeg/x264 source archives,
UPX executable and existing media kit; with `--prepare-env` it also creates a
hash-locked Python 3.11.13 environment and verifies the current ZIP hashes.
`tools/run_media_build.ps1` compiles and seals the media kit into a new output
path; `-ReplacePersistent -Confirm` is the explicit publication step for the
persistent kit. Do not treat a cached wheel, an arbitrary FFmpeg install, or the
developer `test311` environment as equivalent inputs. See
`docs/gui-r53-compact-onedir-handoff.md` and `build-inputs/README.md` for exact
paths and hashes.

Both ZIPs are portable engineering artifacts, not public releases.
Physical card writes are disabled by default. Use `--media-kit ... --enable-card-writing`
for a writer edition; a media-free `--preview-no-media-tools` build cannot
enable writing. The builder compiles the selected capability into the
program and ships the exact source it froze, then checks the executable's
edition and the archive's capability declaration. All builds require `--pyqt5-source`
with the absolute path to the upstream PyPI `PyQt5-5.15.11.tar.gz` whose
SHA-256 is pinned in `bundle_notices.py` and the wheel lock. A
`--media-kit` build accepts only
explicitly pinned `ffmpeg.exe` / `ffprobe.exe` with GPL+x264, with no
nonfree components and `--disable-shared`. The kit also requires
`MEDIA-LICENSES.txt` and `media-build.json` with `target`
(`windows-amd64-static`), `sha256` keyed by executable name,
`ffmpeg_source`, `libx264_source`, `build_recipe`, `compiler`, and `review`.
The developer's shared FFmpeg directory is not a release kit.

The compact build uses a generated PyInstaller spec so UCRT/API-set DLLs are
filtered during `Analysis()` rather than patched into an already linked EXE.
Its post-build gate requires `qwindows.dll`, `opengl32sw.dll`, the validated
media kit and the exact corresponding-source inventory. It records the
uncompressed runtime size with the manifest included and fails when the
result exceeds `--max-runtime-bytes` (50 MiB by default). UPX is not used:
the earlier trial produced reproducible crashes in media self-tests.

The compact onedir profile keeps the direct-launch layout and uses UPX only for
the reviewed native allowlist. It requires the pinned `--upx`, a new
`--source-output`, and fails when either `_internal` or the complete runtime ZIP's
unpacked total exceeds `--max-onedir-bytes` (50,000,000 B by default). The
complete source ZIP remains a paired delivery artifact but is not a member of the
runtime ZIP. The four post-UPX self-tests cover writer edition, media success,
media failure and offscreen media. See
`docs/gui-r53-compact-onedir-handoff.md` for the exact r57 build command,
hashes, excluded files and unverified boundaries.

Example from the repository root:

Use `tools/build_gui_portable.py` after preparing `build-inputs/` with
`tools/prepare_gui_build_inputs.py`; the wrapper verifies the final runtime ZIP
member count and unpacked size. The exact current command and input hashes are in
`docs/gui-r53-compact-onedir-handoff.md`.

For the compact onedir profile, add `--compact-onedir`, the pinned
`--upx 'build-inputs/tools/upx-5.3.1-win64/upx.exe'` argument, and a
retained candidate path such as
`--retain-onedir-candidate 'output/r57-compact-onedir/candidate/XAVCWriter'`.
The complete current command is in the handoff above.

The builder copies the selected project files to a private snapshot before
freezing. For compact-onedir it writes those files under `source/gui` in the
separate source ZIP, reopens both archives, and compares the exact source
inventory, lengths and SHA-256 hashes. The runtime manifest still records that
inventory even though the runtime ZIP does not contain it. The builder also
compares the frozen application code objects to the staged source. The transaction
laboratory is included as source only, not in the executable.

The static media recipe builds pinned FFmpeg 8.0.3 and x264
`b35605ace3ddf7c1a5d67a2eb553f034aef41d55` from the two archives in
`source/media`. Put only those archives in a fresh local NTFS directory,
retain `media-sources.lock` alongside the scripts, and run
`bash build_media_tools.sh <source-work-dir>` with Git for Windows Bash
(including its xz program) and MinGW-w64 GCC 11.2.0. No Git checkout
or network is used. The FFmpeg tarball is the pinned upstream release;
the x264 tarball is an archive of the specified Git commit, not an
upstream-signed release tarball. Without `.git`, x264 uses its upstream
archive version fallback, so do not expect identical binary or bitstream
hashes from a previous checkout build.

Run `python seal_media_kit.py <source-work-dir>` on Windows with pywin32.
The sealer records the locked archive and recipe hashes, the binaries'
direct system DLL imports and reviewed component profile. Keep both
source archives next to (not inside) `kit/`. The lock and build receipt
are local integrity records, not a signature or a guarantee of a
byte-for-byte reproducible build. The packager rechecks recipe, source
pins, imports, and component allowlist before including the kit. Test
fixtures or diagnostics that require a full FFmpeg use a separately
specified development pair, not extra codecs silently added to the
preview runtime.

Before distribution, lock every direct and transitive build dependency
with hashes in a clean Windows environment, verify media build provenance,
provide exact corresponding source and build scripts and all third-party
notices, and verify unpacking on clean Windows. AGPL-3.0-only applies to the
new application sources, not all dependencies. The complete historical
evidence is in `docs/gui-writer-verification.md` in the repository, not
in the portable ZIP.
