"""Build and verify the pinned compact-onedir writer package.

Run ``tools/prepare_gui_build_inputs.py`` and, when the media kit is absent,
``tools/run_media_build.ps1`` first. This wrapper keeps all build inputs under
the persistent ``build-inputs/`` tree and generated output under ``output/``.
It never accesses or modifies a camera card.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PYTHON = ROOT/"build-inputs"/"env"/"Scripts"/"python.exe"
BUILDER = ROOT/"src"/"gui"/"build_portable.py"
MEDIA_BUNDLE = ROOT/"build-inputs"/"media-kit-bundle"
MEDIA_KIT = MEDIA_BUNDLE/"kit"
PYQT5 = ROOT/"build-inputs"/"sources"/"PyQt5-5.15.11.tar.gz"
UPX = ROOT/"build-inputs"/"tools"/"upx-5.3.1-win64"/"upx.exe"


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def verify_input_hashes():
    """Check the exact inputs that the downstream builder will re-validate."""
    expected = {
        PYQT5: "fda45743ebb4a27b4b1a51c6d8ef455c4c1b5d610c90d2934c7802b5c1557c52",
        UPX: "ec61b675940c2dae13d1fbff06dfce064f189ec046eb80a2319812f0a13956cb",
    }
    for path, digest in expected.items():
        require(path.is_file(), f"Missing build input: {path}")
        require(sha256(path) == digest, f"Build input hash differs: {path}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--revision", default="r57")
    parser.add_argument("--output-root", type=Path, default=ROOT/"output",
                        help="parent directory for the new revision output")
    parser.add_argument("--max-unpacked-bytes", type=int, default=50_000_000,
                        help="maximum uncompressed size of the complete runtime ZIP")
    parser.add_argument("--no-card-writing", action="store_true",
                        help="build the preview edition instead of the writer")
    args = parser.parse_args()
    require(args.max_unpacked_bytes > 0, "--max-unpacked-bytes must be positive")
    require(PYTHON.is_file(), f"Missing build Python: {PYTHON}")
    require(BUILDER.is_file(), f"Missing builder: {BUILDER}")
    require((MEDIA_KIT/"media-build.json").is_file(), f"Missing media kit: {MEDIA_KIT}")
    verify_input_hashes()

    name = f"XAVC-S-Writer-win64-{args.revision}"
    output_root = args.output_root.resolve()
    require(output_root.is_dir() or not output_root.exists(),
            f"Invalid output root: {output_root}")
    out = output_root/f"{args.revision}-compact-onedir"
    require(not out.exists(), f"Use a new output directory: {out}")
    out.mkdir(parents=True)
    runtime = out/f"{name}-compact-onedir.zip"
    source = out/f"{name}-source.zip"
    candidate = out/"candidate"/"XAVCWriter"
    environment = {
        **os.environ,
        "PYTHONPATH": str(ROOT/"src"/"gui"),
    }
    # Keep the media-kit check above strict even for a preview build. A preview
    # may be useful for UI diagnosis, but it must never claim card-writing support.
    edition = (["--preview-no-media-tools"] if args.no_card_writing else
               ["--media-kit", str(MEDIA_KIT), "--enable-card-writing"])
    command = [
        str(PYTHON), "-B", str(BUILDER),
        "--output", str(runtime),
        "--source-output", str(source),
        "--compact-onedir",
        *edition,
        "--pyqt5-source", str(PYQT5),
        "--upx", str(UPX),
        "--max-onedir-bytes", str(args.max_unpacked_bytes),
        "--retain-onedir-candidate", str(candidate),
    ]
    print("Running:", " ".join(command))
    subprocess.run(command, cwd=ROOT, env=environment, check=True)
    require(runtime.is_file() and source.is_file(), "Builder did not publish both ZIPs")
    require((candidate/"_internal").is_dir(), "Builder did not retain the candidate")
    import json
    import zipfile

    internal_files = [path for path in (candidate/"_internal").rglob("*") if path.is_file()]
    internal = sum(path.stat().st_size for path in internal_files)
    candidate_files = [path for path in candidate.rglob("*") if path.is_file()]
    with zipfile.ZipFile(runtime) as archive:
        require(archive.testzip() is None, "Runtime ZIP readback failed")
        runtime_members = archive.infolist()
        unpacked = sum(item.file_size for item in runtime_members)
        require(len(runtime_members) == len(candidate_files),
                "Runtime ZIP member count differs from the candidate")
        require(unpacked == sum(path.stat().st_size for path in candidate_files),
                "Runtime ZIP uncompressed size differs from the candidate")
        manifest = json.loads(archive.read(f"{name}/BUILD-MANIFEST.json"))
        require(manifest["runtime_uncompressed_bytes"] == unpacked,
                "Runtime manifest does not record the whole unpacked ZIP")
        require(manifest["compact_onedir"]["runtime_zip_uncompressed_bytes"] == unpacked,
                "Compact manifest does not record the whole unpacked ZIP")
        names = {item.filename.casefold() for item in runtime_members}
        for required in ("qwindows.dll", "qoffscreen.dll", "qjpeg.dll",
                         "opengl32sw.dll", "ffmpeg.exe", "ffprobe.exe"):
            require(any(path.casefold().endswith(required) for path in names),
                    f"Runtime ZIP is missing {required}")
        require(not any(path.endswith("/source/") or "/source/" in path for path in names),
                "Runtime ZIP contains corresponding source")
    require(unpacked <= args.max_unpacked_bytes,
            f"Runtime ZIP unpacked size {unpacked} exceeds {args.max_unpacked_bytes}")
    with zipfile.ZipFile(source) as archive:
        require(archive.testzip() is None, "Source ZIP readback failed")
        source_members = archive.infolist()
        require(all(item.filename.startswith("source/") for item in source_members),
                "Source ZIP contains a non-source member")
    print(f"runtime={runtime} {runtime.stat().st_size} {sha256(runtime)}")
    print(f"source={source} {source.stat().st_size} {sha256(source)}")
    print(f"_internal={internal} bytes")
    print(f"candidate={len(candidate_files)} files {sum(path.stat().st_size for path in candidate_files)} bytes")
    print(f"runtime_unpacked={unpacked} bytes ({len(runtime_members)} members)")
    print(f"source_members={len(source_members)} files "
          f"{sum(item.file_size for item in source_members)} unpacked bytes")
    print("runtime_contains_source=False; source ZIP kept separate")


if __name__ == "__main__":
    main()
