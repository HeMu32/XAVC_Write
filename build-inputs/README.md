# GUI build inputs

This directory holds the large, reproducible inputs used by
`tools/build_gui_portable.py`. The binaries and virtual environment are local
artifacts and are ignored by Git; only this guide and `input-manifest.json`
are intended for version control.

## Restore

From the repository root:

```powershell
& 'E:\anaconda3\envs\test311\python.exe' -B tools\prepare_gui_build_inputs.py --prepare-env
```

This downloads and hash-checks PyQt5, FFmpeg and UPX, recreates the locked x264
archive, creates a Python 3.11.13 environment with `uv`, installs only hashed
wheels from `src/gui/requirements-windows.lock`, verifies the existing media
kit, and checks the current ZIP hashes and 50,000,000 B unpacked runtime budget
in `input-manifest.json`. The script refuses to overwrite an existing input.

The media kit is a separate compile step because it requires Git Bash and the
fixed MinGW-w64 GCC 11.2.0:

```powershell
& tools\run_media_build.ps1 `
  -Work 'build-inputs\media-build-final' `
  -Bundle 'output\media-build-final\media-kit-bundle'
```

It stages the two locked archives, compiles FFmpeg 8.0.3 and x264 `b35605ac`,
and seals the result with `src/gui/seal_media_kit.py`. Use a new work and bundle
path; the command refuses to overwrite either one. Both commands operate only
on local workspace files and never access a camera card.

After independently validating the new bundle, an explicit publish can replace
the persistent kit:

```powershell
& tools\run_media_build.ps1 -ReplacePersistent -Confirm `
  -Work 'build-inputs\media-build-final' `
  -Bundle 'build-inputs\media-kit-bundle'
```

This path requires both switches, checks the sealed tool hashes, reuses the
validated work tree instead of recompiling it, stages the replacement, and
restores the old bundle if the directory swap fails. `-ValidateOnly` checks the
local sources, paths, and existing sealed manifest without changing files.

The pinned PyQt5 source archive is not an optional provenance record. The
package builder verifies it against `bundle_notices.py` before freezing. Missing
it means the local input tree is incomplete, even if the Python environment
already has a binary PyQt5 wheel installed.

The source archive is pinned, but the compiler and archive timestamps can make
two valid FFmpeg executables byte-different. Validate a fresh kit against its
`media-build.json`, locked source hashes, component profile and self-tests; do not
claim universal byte-for-byte reproducibility. To retry a failed compile, remove
only the explicitly named new work and bundle paths; do not remove `sources/` or
the current sealed bundle.

## Persistent layout

| Path | Purpose |
| --- | --- |
| `sources/` | Pinned PyQt5, FFmpeg and x264 archives |
| `cache/` | Download/recompression intermediates; not a release input |
| `tools/upx-5.3.1-win64/` | Hash-pinned UPX executable |
| `env/` | Lock-validated Python 3.11.13 build environment |
| `media-build/` | Reproducible media compile tree |
| `media-kit-bundle/` | Sealed media tools plus corresponding source archives |
| `media-build-final/` | Current independently compiled and sealed validation tree |

Do not clean `output/` by deleting these inputs. Historical `output/` ZIPs
remain delivery evidence, but `build-inputs/` is the source for future rebuilds.
The current end-to-end build and its hashes are recorded in
`docs/gui-r53-compact-onedir-handoff.md`; the r57 runtime ZIP contains no
`source/` tree and must be delivered with its separate source ZIP.
