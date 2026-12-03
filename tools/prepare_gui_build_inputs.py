"""Download and verify the pinned GUI build inputs outside the output tree.

The persistent location is ``build-inputs/``. Downloaded archives are staged
under ``build-inputs/cache/`` and only become release inputs after their pinned
hashes match. The media kit has a separate reproducible build entry point,
``tools/run_media_build.ps1``; this script never invents a replacement FFmpeg
binary.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import tarfile
import tempfile
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GUI = ROOT/"src"/"gui"
INPUTS = ROOT/"build-inputs"
SOURCES = INPUTS/"sources"
CACHE = INPUTS/"cache"
TOOLS = INPUTS/"tools"
ENV = INPUTS/"env"
MEDIA_BUNDLE = INPUTS/"media-kit-bundle"
MEDIA_KIT = MEDIA_BUNDLE/"kit"
LOCK = GUI/"requirements-windows.lock"

PYQT5 = "PyQt5-5.15.11.tar.gz"
PYQT5_SHA256 = "fda45743ebb4a27b4b1a51c6d8ef455c4c1b5d610c90d2934c7802b5c1557c52"
PYQT5_URL = ("https://files.pythonhosted.org/packages/source/P/PyQt5/"
             "PyQt5-5.15.11.tar.gz")
FFMPEG = "ffmpeg-8.0.3.tar.xz"
FFMPEG_SHA256 = "6136812ea6d4e68bdba27e33c2a94382711cdf4f8602ffef056ff792bd6f9818"
FFMPEG_URL = "https://ffmpeg.org/releases/ffmpeg-8.0.3.tar.xz"
X264 = "x264-b35605ac.tar.xz"
X264_COMMIT = "b35605ace3ddf7c1a5d67a2eb553f034aef41d55"
X264_SHA256 = "1d97faaff11402671cc05941417b7ef2ffeb902b7b55f4bb0a83cb1a267125eb"
X264_GITHUB_URL = f"https://codeload.github.com/mirror/x264/tar.gz/{X264_COMMIT}"
UPX_VERSION = "5.3.1"
UPX_SHA256 = "ec61b675940c2dae13d1fbff06dfce064f189ec046eb80a2319812f0a13956cb"
UPX_ZIP_SHA256 = "9ff51d1646153b33e8c595b02a4f042fe76be6e7f0abcb752918373ac1f9af04"
UPX_URL = f"https://github.com/upx/upx/releases/download/v{UPX_VERSION}/upx-{UPX_VERSION}-win64.zip"
UV = Path(r"C:\ProgramData\miniconda3\Scripts\uv.exe")


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def download(url, target):
    """Download atomically into cache; never overwrite an existing file."""
    require(not target.exists(), f"Refusing to overwrite existing input: {target}")
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=target.name + ".", suffix=".part",
                                     dir=target.parent)
    os.close(fd)
    partial = Path(temporary)
    try:
        print(f"Downloading {url}")
        with urllib.request.urlopen(url, timeout=120) as response, partial.open("wb") as output:
            shutil.copyfileobj(response, output)
        os.replace(partial, target)
    finally:
        if partial.exists():
            partial.unlink()
    print(f"Downloaded {target.name}: {target.stat().st_size} bytes")


def ensure_file(target, expected_sha256, url):
    if not target.exists():
        download(url, target)
    require(target.is_file(), f"Missing input file: {target}")
    actual = sha256(target)
    require(actual == expected_sha256,
            f"SHA-256 mismatch for {target}: {actual} != {expected_sha256}")
    print(f"verified {target.relative_to(ROOT)} ({target.stat().st_size} bytes)")
    return target


def make_x264_archive():
    """Recreate the locked xz archive from the pinned GitHub source tar."""
    target = SOURCES/X264
    if target.exists():
        require(sha256(target) == X264_SHA256, f"SHA-256 mismatch for {target}")
        print(f"verified {target.relative_to(ROOT)} ({target.stat().st_size} bytes)")
        return target
    github_tar = CACHE/"x264-github.tar.gz"
    if not github_tar.exists():
        download(X264_GITHUB_URL, github_tar)
    require(github_tar.is_file(), f"Missing x264 GitHub archive: {github_tar}")
    print(f"x264 source staging archive: {github_tar.stat().st_size} bytes")
    with tempfile.TemporaryDirectory(prefix="x264-source-", dir=CACHE) as temp:
        temp_root = Path(temp)
        with tarfile.open(github_tar, "r:gz") as archive:
            members = archive.getmembers()
            require(members, "x264 GitHub archive is empty")
            prefix = members[0].name.split("/", 1)[0]
            require(all(item.name == prefix or item.name.startswith(prefix + "/")
                        for item in members), "Unexpected x264 archive layout")
            archive.extractall(temp_root, members=members)
        tree = temp_root/prefix
        require(tree.is_dir(), "x264 archive top-level directory is missing")
        tar_path = CACHE/"x264-b35605ac.tar"
        with tar_path.open("xb") as output:
            subprocess.run(
                ["tar", "--sort=name", "--format=pax", "--mtime=@1744078808",
                 "--owner=0", "--group=0", "--numeric-owner", "-cf", "-", "."],
                cwd=tree, stdout=output, check=True)
        xz = Path(r"C:\MinGW\git\mingw64\bin\xz.exe")
        require(xz.is_file(), f"Missing fixed xz tool: {xz}")
        with target.open("xb") as output:
            subprocess.run([str(xz), "-6", "-T0", "-c", str(tar_path)],
                           stdout=output, check=True)
        require(sha256(target) == X264_SHA256,
                "Generated x264 archive does not match the source lock")
    tar_path.unlink(missing_ok=True)
    print(f"verified generated {target.relative_to(ROOT)} ({target.stat().st_size} bytes)")
    return target


def extract_upx(zip_path):
    """Extract the pinned UPX zip and normalize its nested directory."""
    upx_dir = TOOLS/f"upx-{UPX_VERSION}-win64"
    executable = upx_dir/"upx.exe"
    if executable.exists():
        require(sha256(executable) == UPX_SHA256, "UPX executable hash mismatch")
        print(f"verified {executable.relative_to(ROOT)} ({executable.stat().st_size} bytes)")
        return executable
    require(not upx_dir.exists(), f"Partial UPX directory exists: {upx_dir}")
    upx_dir.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="upx-", dir=TOOLS) as temp:
        temp_root = Path(temp)
        with zipfile.ZipFile(zip_path) as archive:
            require(archive.testzip() is None, "UPX ZIP readback failed")
            archive.extractall(temp_root)
        nested = temp_root/f"upx-{UPX_VERSION}-win64"
        require((nested/"upx.exe").is_file(), "UPX executable is missing")
        os.replace(nested, upx_dir)
    require(sha256(executable) == UPX_SHA256, "UPX executable hash mismatch")
    print(f"verified {executable.relative_to(ROOT)} ({executable.stat().st_size} bytes)")
    return executable


def verify_environment():
    python = ENV/"Scripts"/"python.exe"
    require(python.is_file(), f"Missing locked build environment: {ENV}")
    script = (
        "import sys, importlib.metadata as m; "
        "assert sys.version_info[:3] == (3, 11, 13); "
        "expected = {'PyQt5':'5.15.11','PyQt5-Qt5':'5.15.2',"
        "'PyQt5-sip':'12.17.2','Pillow':'10.4.0','defusedxml':'0.7.1',"
        "'pywin32':'312','PyInstaller':'6.21.0',"
        "'pyinstaller-hooks-contrib':'2026.6','packaging':'26.4'}; "
        "actual = {k:m.version(k) for k in expected}; "
        "assert actual == expected, (actual, expected); print(sys.version)"
    )
    subprocess.run([str(python), "-I", "-B", "-c", script], check=True)
    return python


def prepare_environment():
    """Create the Windows x64 environment from the hash-pinned lock.

    ``venv`` alone inherits whatever interpreter invoked this script. ``uv``
    can select the exact Python release and install only the hashed wheels, so
    the environment remains reproducible on another machine.
    """
    require(not ENV.exists(), f"Build environment already exists: {ENV}")
    require(UV.is_file(), f"Missing uv executable: {UV}")
    require(LOCK.is_file(), f"Missing dependency lock: {LOCK}")
    subprocess.run([str(UV), "venv", str(ENV), "--python", "3.11.13"], check=True)
    subprocess.run([
        str(UV), "pip", "sync",
        "--python", str(ENV/"Scripts"/"python.exe"),
        "--require-hashes", "--only-binary", ":all:",
        str(LOCK),
    ], check=True)


def verify_media_kit():
    bundle = MEDIA_BUNDLE
    expected = {"ffmpeg.exe", "ffprobe.exe", "media-build.json", "MEDIA-LICENSES.txt"}
    require(MEDIA_KIT.is_dir(), f"Missing media kit: {MEDIA_KIT}")
    require({path.name for path in MEDIA_KIT.iterdir()} == expected,
            f"Media kit inventory differs: {MEDIA_KIT}")
    require(all((MEDIA_KIT/name).is_file() for name in expected),
            f"Missing media kit files: {MEDIA_KIT}")
    import json

    manifest = json.loads((MEDIA_KIT/"media-build.json").read_text(encoding="utf-8"))
    require(manifest.get("target") == "windows-amd64-static",
            "Media kit target is not windows-amd64-static")
    require(set(manifest.get("sha256", {})) == {"ffmpeg.exe", "ffprobe.exe"},
            "Media kit hashes do not cover both tools")
    for name, expected_hash in manifest["sha256"].items():
        require(sha256(MEDIA_KIT/name) == expected_hash,
                f"Media kit hash differs: {name}")
    for archive, key in ((FFMPEG, "ffmpeg_source"), (X264, "libx264_source")):
        source = bundle/archive
        require(source.is_file(), f"Missing corresponding source: {source}")
        value = manifest.get(key)
        require(isinstance(value, str) and " sha256:" in value,
                f"Media kit does not record a source hash: {key}")
        expected_hash = value.split("sha256:", 1)[1]
        require(sha256(source) == expected_hash,
                f"Corresponding source hash differs: {source.name}")
    print(f"media kit verified: {MEDIA_KIT.relative_to(ROOT)}")


def verify_output_manifest():
    """Bind the checked-in input record to the current kit and verified ZIP."""
    import json

    manifest_path = INPUTS/"input-manifest.json"
    record = json.loads(manifest_path.read_text(encoding="utf-8"))
    media = record.get("media_kit", {})
    require(media.get("path") == "build-inputs/media-kit-bundle/kit",
            "Input manifest does not name the persistent media kit")
    kit_manifest = MEDIA_KIT/"media-build.json"
    require(media.get("manifest_sha256") == sha256(kit_manifest),
            "Input manifest does not bind the current media-build.json")
    require(media.get("licenses_sha256") == sha256(MEDIA_KIT/"MEDIA-LICENSES.txt"),
            "Input manifest does not bind the current media licenses")
    require(media.get("tools", {}).get("ffmpeg.exe") == sha256(MEDIA_KIT/"ffmpeg.exe")
            and media.get("tools", {}).get("ffprobe.exe") == sha256(MEDIA_KIT/"ffprobe.exe"),
            "Input manifest does not bind the current media tools")

    output = record.get("verified_output", {})
    runtime = ROOT/output["runtime_zip"]
    source = ROOT/output["source_zip"]
    require(runtime.is_file() and runtime.stat().st_size == output["runtime_bytes"]
            and sha256(runtime) == output["runtime_sha256"],
            "Verified runtime ZIP differs from the input manifest")
    require(source.is_file() and source.stat().st_size == output["source_bytes"]
            and sha256(source) == output["source_sha256"],
            "Verified source ZIP differs from the input manifest")
    require(output["runtime_zip_uncompressed_bytes"] <= output["size_limit"],
            "Verified runtime ZIP exceeds the recorded size limit")
    require(output["size_margin"] ==
            output["size_limit"] - output["runtime_zip_uncompressed_bytes"],
            "Verified runtime size margin is inconsistent")
    require(output["candidate_non_internal_bytes"] ==
            output["candidate_runtime_bytes"] - output["internal_bytes"],
            "Verified non-internal runtime bytes are inconsistent")
    print(f"verified output manifest: {output['revision']}")


def verify_pinned_inputs():
    """Verify the source and tool files that the release build consumes."""
    ensure_file(SOURCES/PYQT5, PYQT5_SHA256, PYQT5_URL)
    ensure_file(SOURCES/FFMPEG, FFMPEG_SHA256, FFMPEG_URL)
    make_x264_archive()
    upx_zip = ensure_file(CACHE/f"upx-{UPX_VERSION}-win64.zip",
                          UPX_ZIP_SHA256, UPX_URL)
    extract_upx(upx_zip)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prepare-env", action="store_true",
                        help="create the hash-locked Python 3.11.13 environment")
    args = parser.parse_args()
    SOURCES.mkdir(parents=True, exist_ok=True)
    CACHE.mkdir(parents=True, exist_ok=True)
    TOOLS.mkdir(parents=True, exist_ok=True)
    verify_pinned_inputs()
    if args.prepare_env:
        prepare_environment()
    verify_environment()
    verify_media_kit()
    verify_output_manifest()


if __name__ == "__main__":
    main()
