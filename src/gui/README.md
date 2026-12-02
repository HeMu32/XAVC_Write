# XAVC-S Writer engineering workbench

Windows x64 / PyQt5. Browse cards, prepare XAVC-S MP4 jobs, and explicitly
append verified jobs to initialized SD and CFexpress Type A cards in the
source app or a writer edition. The default portable preview and the old
r17 ZIP do not write to cards. MXF is inventory-only; no existing clip is
deleted or edited, and the tool does not initialize or repair a card.

From the repository root:

```powershell
Set-Location src/gui
& 'E:\anaconda3\envs\test311\python.exe' -B -m xavcui
```

The workbench makes no card reads at startup. Choose a card directory or a
saved snapshot to inspect. On saved snapshots, files not included in the
capture cannot be probed or located in Explorer. Jobs and settings go to
`%LOCALAPPDATA%\XAVCWriter`. Choose the live target card during preparation
and confirm a verified job before writing. The two catalog replacements are
separate operations; interruption has no automatic rollback. The development
executable directory defaults to `D:\MultiMediaTools\Bin`.
`XAVC_DEV_MEDIA_TOOLS` can point to an explicit absolute local directory.
Frozen builds never use that variable or the user's PATH for media tools.

The source color selector defaults to no assumption. Its Rec.709, BT.601
525/625 and sRGB profiles only fill missing source tags and are reset when
the source path changes. The report separates the requested profile from
the resolved input tags and from the fields that actually used the profile.
Output remains limited-range SDR Rec.709 regardless of the input profile.

Interlaced inputs are accepted only when decoded frames have a consistent
field order and a stable native BWDIF format. Contradictory declarations,
mixed scan modes and interlaced display matrices are rejected rather than
silently retagging the material. Progressive flags alone cannot detect
comb artifacts in mislabeled inputs.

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
Qt checks are offline; `QT_QPA_PLATFORM=windows` enables native rendering
and `QT_SCALE_FACTOR` sets a process-specific test scale. Setting
`XAVC_UI_CAPTURE_DIR` saves two screenshots after the snapshot switch.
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

`build_portable.py` creates portable engineering ZIPs, not public releases.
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

The builder copies the selected project files to a private snapshot before
freezing and includes those same files under `source/gui`. It packages
the source archives from the validated snapshot and reopens the ZIP to
compare the exact source inventory, lengths and SHA-256 hashes. The
builder also compares the frozen application code objects to the staged
source. The transaction laboratory is included as source only, not in
the executable.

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
new application sources, not all dependencies. See the [verification
record](../../docs/gui-writer-verification.md#2026-12-02-gui-append-and-physical-media-trial)
for the ILCE-7M4 SD and CFexpress playback evidence and outstanding tests.
