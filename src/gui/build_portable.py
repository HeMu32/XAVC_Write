"""Build read-only, writer, or compact onedir engineering packages.

The default remains the r36-style onedir layout. `--compact` is the older
onefile runtime profile, while `--compact-onedir` preserves the original
layout and applies only reviewed exclusions plus a pinned native UPX profile.
Both compact profiles keep corresponding source in a separate ZIP.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import stat
import struct
import subprocess
import sys
import tempfile
import zipfile
from importlib import metadata
from pathlib import Path, PurePosixPath

from bundle_notices import (PYQT5_SOURCE, PYQT5_SOURCE_SHA256, application_sources,
                            archive_native_input_evidence, collect, frozen_inventory,
                            native_input_evidence, reject_lab_modules)
from seal_media_kit import X264_COMMIT, check_tool_profile, read_source_lock, recipe_stamp

PROJECT = Path(__file__).resolve().parent
TOOLS = ("ffmpeg.exe", "ffprobe.exe")
APP = "XAVCWriter"
DEFAULT_SIZE_LIMIT = 50 * 1024 * 1024
DEFAULT_ONEDIR_BUDGET = 50_000_000
UPX_VERSION = "5.3.1"
UPX_SHA256 = "ec61b675940c2dae13d1fbff06dfce064f189ec046eb80a2319812f0a13956cb"
UPX_PROFILE_REVISION = 2
# These DLLs are imported only by Python's optional OpenSSL modules. The app
# needs SHA-256, but CPython 3.11 provides that through its built-in hashlib
# backend; removing the network stack keeps offline card and media behavior intact.
UNUSED_OPENSSL_FILES = frozenset({
    "_hashlib.pyd", "_ssl.pyd", "libcrypto-3-x64.dll", "libssl-3-x64.dll",
})
UNUSED_QT_FILES = frozenset({
    "PyQt5/Qt5/plugins/generic/qtuiotouchplugin.dll",
    "PyQt5/Qt5/plugins/iconengines/qsvgicon.dll",
    "PyQt5/Qt5/plugins/imageformats/qgif.dll",
    "PyQt5/Qt5/plugins/imageformats/qicns.dll",
    "PyQt5/Qt5/plugins/imageformats/qico.dll",
    "PyQt5/Qt5/plugins/imageformats/qsvg.dll",
    "PyQt5/Qt5/plugins/imageformats/qtga.dll",
    "PyQt5/Qt5/plugins/imageformats/qtiff.dll",
    "PyQt5/Qt5/plugins/imageformats/qwebp.dll",
    "PyQt5/Qt5/plugins/platformthemes/qxdgdesktopportal.dll",
    "PIL/_webp.cp311-win_amd64.pyd",
})
CHINESE_QT_TRANSLATIONS = frozenset({
    "qt_zh_cn.qm", "qt_zh_tw.qm", "qt_help_zh_cn.qm",
    "qt_help_zh_tw.qm", "qtbase_zh_tw.qm",
})
# PyInstaller deliberately skips Qt plugins for UPX, and our own repeated trials
# showed hangs when qwindows/qoffscreen were compressed. Keep those platform
# plugins untouched. qjpeg is the sole reviewed plugin in this profile; all selected
# native bindings and runtime files have passed the media, error and offscreen tests.
ONEDIR_UPX_FILES = frozenset({
    "PyQt5/QtCore.pyd", "PyQt5/QtGui.pyd", "PyQt5/QtWidgets.pyd",
    "PyQt5/sip.cp311-win_amd64.pyd",
    "PyQt5/Qt5/bin/Qt5Core.dll", "PyQt5/Qt5/bin/Qt5Gui.dll",
    "PyQt5/Qt5/bin/Qt5Widgets.dll", "PyQt5/Qt5/bin/opengl32sw.dll",
    "PyQt5/Qt5/bin/libEGL.dll", "PyQt5/Qt5/bin/libGLESv2.dll",
    "PyQt5/Qt5/bin/d3dcompiler_47.dll",
    "PIL/_imaging.cp311-win_amd64.pyd",
    "PIL/_imagingcms.cp311-win_amd64.pyd",
    "PIL/_imagingmath.cp311-win_amd64.pyd",
    "PIL/_imagingtk.cp311-win_amd64.pyd",
    "pywin32_system32/pywintypes311.dll",
    "pywin32_system32/pythoncom311.dll",
    "win32/win32api.pyd", "win32/win32file.pyd",
    "win32/_win32sysloader.pyd", "win32com/shell/shell.pyd",
    "python311.dll", "unicodedata.pyd", "_bz2.pyd", "_ctypes.pyd",
    "_decimal.pyd", "_elementtree.pyd", "_lzma.pyd", "_socket.pyd",
    "_uuid.pyd", "pyexpat.pyd", "select.pyd", "libffi-8.dll",
    "PyQt5/Qt5/plugins/imageformats/qjpeg.dll",
})
PROJECT_FILES = (".gitattributes", "COPYING", "README.md", "THIRD-PARTY.md",
                 "build_portable.py", "bundle_notices.py", "build_media_tools.sh",
                 "x264-pkg-config.sh", "seal_media_kit.py", "media-sources.lock", "requirements-windows.in",
                 "requirements-windows.lock")
PROJECT_DIRS = ("xavcui", "tests", "format", "packaging_hooks")
MEDIA_FILES = (*TOOLS, "media-build.json", "MEDIA-LICENSES.txt")
PINNED = {
    "PyQt5": "5.15.11", "PyQt5-Qt5": "5.15.2", "PyQt5-sip": "12.17.2",
    "Pillow": "10.4.0", "defusedxml": "0.7.1", "pywin32": "312",
    "PyInstaller": "6.21.0",
}


def digest(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def require(ok, message):
    if not ok:
        raise ValueError(message)


def plain_stat(path):
    info = path.lstat()
    require(not stat.S_ISLNK(info.st_mode) and not getattr(info, "st_file_attributes", 0) & 0x400,
            f"Build input cannot be a symlink or reparse point: {path}")
    return info


def snapshot_file(source, target):
    def signature(info):
        return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns)

    original = plain_stat(source)
    require(stat.S_ISREG(original.st_mode), f"Expected a regular build input: {source}")
    target.parent.mkdir(parents=True, exist_ok=True)
    with source.open("rb") as stream, target.open("xb") as output:
        before = os.fstat(stream.fileno())
        require(signature(original) == signature(before), f"Build input changed before copy: {source}")
        shutil.copyfileobj(stream, output)
        after = os.fstat(stream.fileno())
        require(signature(before) == signature(after) == signature(plain_stat(source))
                and output.tell() == before.st_size, f"Build input changed during copy: {source}")


def snapshot_project(root, target):
    require(not target.is_relative_to(root), "Build snapshot must be outside the project source")

    def sources(directory):
        require(stat.S_ISDIR(plain_stat(directory).st_mode), f"Expected a source directory: {directory}")
        for path in sorted(directory.iterdir()):
            if path.name == "__pycache__":
                continue
            if stat.S_ISDIR(plain_stat(path).st_mode):
                yield from sources(path)
            elif path.suffix in {".py", ".md", ".lock", ".in"}:
                yield path

    inputs = [root/name for name in PROJECT_FILES]
    for name in PROJECT_DIRS:
        inputs.extend(sources(root/name))
    files = {}
    for path in inputs:
        relative = path.relative_to(root)
        frozen_source = target/relative
        snapshot_file(path, frozen_source)
        files[f"source/gui/{relative.as_posix()}"] = frozen_source
    return files


def retain_onedir_candidate(frozen, target):
    """Copy the accepted runtime candidate without overwriting evidence."""
    require(not target.exists(), "Use a new retained-candidate path")
    shutil.copytree(frozen, target)


def compact_source_archive(target, files):
    """Keep exact corresponding source in a separate compressed ZIP."""
    with zipfile.ZipFile(target, "x", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for name, path in sorted(files.items()):
            archive.write(path, name)
    with zipfile.ZipFile(target) as archive:
        require(archive.testzip() is None, "Source archive readback failed")
        require(set(archive.namelist()) == set(files), "Source archive inventory differs")
        for name, path in files.items():
            require(hashlib.sha256(archive.read(name)).hexdigest() == digest(path),
                    f"Source archive member differs: {name}")
    return target


def windows_runtime_name(name):
    """Return the leaf name used by the Windows runtime filter."""
    return PurePosixPath(str(name).replace("\\", "/")).name.casefold()


def windows_runtime_entry(name):
    """Identify files PyInstaller may collect from the build Python runtime."""
    leaf = windows_runtime_name(name)
    return leaf == "ucrtbase.dll" or leaf.startswith("api-ms-win-")


def filter_windows_runtime_entries(entries):
    """Drop UCRT/API-set entries before PyInstaller creates the onefile."""
    kept = []
    removed = []
    for entry in entries:
        name = str(entry[0]).replace("\\", "/")
        if windows_runtime_entry(name):
            removed.append(name)
        else:
            kept.append(entry)
    return kept, removed


def onefile_spec(project, media_bundle, excludes):
    """Generate the onefile spec so runtime filtering happens before packing.

    The filter has to run inside PyInstaller's Analysis phase. Removing DLLs from
    the resulting EXE after linking is not viable because the bootloader archive
    is already sealed.
    """
    datas = [(str(media_bundle), "media-tools")] if media_bundle else []
    return f"""# -*- mode: python ; coding: utf-8 -*-
from pathlib import PurePosixPath

a = Analysis(
    [{str(project/'xavcui'/'__main__.py')!r}],
    pathex=[{str(project)!r}],
    binaries=[],
    datas={datas!r},
    hiddenimports=[],
    hookspath=[{str(project/'packaging_hooks')!r}],
    hooksconfig={{}},
    runtime_hooks=[],
    excludes={list(excludes)!r},
    noarchive=False,
    optimize=0,
)

def _without_windows_runtime(entries):
    kept = []
    removed = []
    for entry in entries:
        name = str(entry[0]).replace("\\\\", "/")
        leaf = PurePosixPath(name).name.casefold()
        if leaf == "ucrtbase.dll" or leaf.startswith("api-ms-win-"):
            removed.append(name)
        else:
            kept.append(entry)
    return kept, removed

a.binaries, _removed_binaries = _without_windows_runtime(a.binaries)
a.datas, _removed_datas = _without_windows_runtime(a.datas)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name={APP!r},
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
"""


def stable_manifest(versions, fixed_bytes):
    """Serialize the manifest until its own size is part of the recorded size."""
    versions["runtime_uncompressed_bytes"] = fixed_bytes
    previous = None
    for _ in range(8):
        if "compact" in versions:
            versions["compact"]["runtime_bytes"] = versions["runtime_uncompressed_bytes"]
        payload = json.dumps(versions, indent=2).encode("utf-8")
        size = fixed_bytes + len(payload)
        if size == versions["runtime_uncompressed_bytes"] and payload == previous:
            return payload, size
        versions["runtime_uncompressed_bytes"] = size
        previous = payload
    raise ValueError("Build manifest size did not converge")


def stable_compact_manifest(versions, fixed_bytes):
    """Record the whole compact ZIP total, including the manifest itself."""
    for _ in range(8):
        payload = json.dumps(versions, indent=2).encode("utf-8")
        total = fixed_bytes + len(payload)
        versions["runtime_uncompressed_bytes"] = total
        versions["compact_onedir"]["runtime_zip_uncompressed_bytes"] = total
        updated = json.dumps(versions, indent=2).encode("utf-8")
        if updated == payload:
            return updated, total
    raise ValueError("Compact build manifest size did not converge")


def compact_manifest_bytes(versions, runtime_files, notices):
    """Size the manifest against the exact member list written to the ZIP."""
    fixed_bytes = sum(path.stat().st_size for path in runtime_files.values()) + sum(
        len(payload) for payload in notices.values())
    return stable_compact_manifest(versions, fixed_bytes)


def upx_environment(upx, cache_dir):
    """Run the pinned packer without discovering an ambient copy or config."""
    require(upx.is_absolute() and upx.is_file(), "Use an absolute UPX executable")
    require(digest(upx) == UPX_SHA256, "UPX executable hash differs from the reviewed release")
    environment = {key: value for key, value in os.environ.items()
                   if not key.upper().startswith(("UPX_", "PATH"))}
    environment["PATH"] = str(upx.parent)
    environment["UPX_TMPDIR"] = str(cache_dir)
    return environment


def prune_unused_openssl(frozen):
    """Remove the unused OpenSSL network stack before inventory and self-tests."""
    removed = []
    for path in sorted(frozen.rglob("*")):
        if path.is_file() and path.name.casefold() in UNUSED_OPENSSL_FILES:
            removed.append(path.relative_to(frozen).as_posix())
            path.unlink()
    return removed


def prune_unused_qt(frozen):
    """Drop Qt payloads that have no application route; keep Chinese UI text."""
    removed = []
    internal = frozen/"_internal"
    # qwbmp is not used by the JPEG-only thumbnail route. qminimal is not
    # selected by either the native or offscreen application platform.
    # PyInstaller's QtGui hook retains the optional QtGui network and SVG
    # fallbacks even though the application never imports those modules.
    for name in ("Qt5DBus.dll", "Qt5Network.dll", "Qt5Svg.dll"):
        path = internal/"PyQt5"/"Qt5"/"bin"/name
        if path.is_file():
            removed.append(path.relative_to(frozen).as_posix())
            path.unlink()
    for name in ("qwbmp.dll", "qminimal.dll"):
        matches = sorted(internal.rglob(name))
        if not matches:
            continue
        require(len(matches) == 1, f"Ambiguous Qt plugin: {name}")
        path = matches[0]
        removed.append(path.relative_to(frozen).as_posix())
        path.unlink()
    for name in sorted(UNUSED_QT_FILES):
        path = internal/name
        if path.is_file():
            removed.append(path.relative_to(frozen).as_posix())
            path.unlink()
    translations = internal/"PyQt5"/"Qt5"/"translations"
    for path in sorted(translations.glob("*.qm")):
        if path.name.casefold() not in CHINESE_QT_TRANSLATIONS:
            removed.append(path.relative_to(frozen).as_posix())
            path.unlink()
    return removed


def upx_onedir(frozen, upx, cache_dir):
    """Compress only the reviewed native allowlist and record both hashes.

    Qt platform/image plugins stay uncompressed: repeated media self-tests hung
    after packing qwindows, qoffscreen or qjpeg. The selected files are restored
    by the build after verification if any command fails, so a rejected profile
    cannot leave a partially compressed staging tree.
    """
    root = frozen/"_internal"
    files = {}
    for name in sorted(ONEDIR_UPX_FILES):
        path = root/name
        info = plain_stat(path)
        require(stat.S_ISREG(info.st_mode), f"Missing UPX allowlist file: {name}")
        before = path.read_bytes()
        files[name] = (path, hashlib.sha256(before).hexdigest(), before)
    command = [str(upx), "--best", "--lzma", "--no-progress", "--quiet",
               *(str(path) for path, _, _ in files.values())]
    environment = upx_environment(upx, cache_dir)
    result = subprocess.run(command, capture_output=True, env=environment,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if result.returncode:
        for name, (path, _, before) in files.items():
            path.write_bytes(before)
        raise ValueError(f"UPX rejected the compact profile: {result.stderr.decode(errors='replace')}")
    records = {}
    for name, (path, before_hash, before) in files.items():
        after = path.read_bytes()
        require(after != before and b"UPX!" in after,
                f"UPX did not produce a reviewed packed file: {name}")
        records[name] = {
            "original_bytes": len(before), "original_sha256": before_hash,
            "packed_bytes": len(after), "packed_sha256": hashlib.sha256(after).hexdigest(),
        }
    return records


def onedir_self_tests(executable, environment, temporary_root):
    """Gate the compact package on writer, media, error and offscreen routes."""
    tests = (
        ("--self-test-writer-edition", {}),
        ("--self-test-media", {}),
        ("--self-test-media-errors", {}),
        ("--self-test-media", {"QT_QPA_PLATFORM": "offscreen"}),
    )
    results = {}
    for flag, extra in tests:
        env = {**environment, **extra}
        run = subprocess.run([str(executable), flag], cwd=temporary_root, env=env,
                             capture_output=True, timeout=180,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        key = flag.removeprefix("--self-test-") + ("-offscreen" if extra else "")
        results[key] = {"exit": run.returncode,
                        "stdout": run.stdout.decode(errors="replace")[-4096:],
                        "stderr": run.stderr.decode(errors="replace")[-4096:]}
        require(run.returncode == 0, f"Compact self-test failed: {key}")
    return results


def configure_edition(project, enable_card_writing):
    path = project/"xavcui"/"edition.py"
    original = path.read_bytes()
    pattern = rb"(?m)^_FROZEN_CARD_WRITE = (?:True|False)(?=\r?$)"
    setting = b"_FROZEN_CARD_WRITE = True" if enable_card_writing else b"_FROZEN_CARD_WRITE = False"
    configured, count = re.subn(pattern, setting, original)
    require(count == 1, "Expected exactly one frozen build edition setting")
    if configured != original:
        path.write_bytes(configured)


def media_sources(manifest):
    from xavcui.paths import checked_rel

    require(isinstance(manifest, dict), "Invalid media provenance")
    sources = {}
    for key in ("ffmpeg_source", "libx264_source"):
        value = manifest.get(key)
        match = (re.fullmatch(r"([a-zA-Z0-9_.-]+\.tar\.xz)(?: [^/\r\n\\]+)? sha256:([0-9a-f]{64})",
                              value) if isinstance(value, str) else None)
        require(match is not None, f"{key}: invalid corresponding source specification")
        name, fingerprint = match.groups()
        require(checked_rel(name) == name, f"{key}: unsafe source archive name")
        require(name.casefold() not in {item.casefold() for item in sources},
                "FFmpeg/x264 source archives must have distinct names")
        sources[name] = fingerprint
    return sources


def snapshot_media(kit, target):
    require({p.name for p in kit.iterdir()} == set(MEDIA_FILES), "Unexpected files in media kit")
    for name in MEDIA_FILES:
        snapshot_file(kit/name, target/name)
    manifest = json.loads((target/"media-build.json").read_text(encoding="utf-8"))
    files = {}
    for name in media_sources(manifest):
        path = target.parent/name
        snapshot_file(kit.parent/name, path)
        files[f"source/media/{name}"] = path
    return files


def source_inventory(files):
    return {name: {"size": path.stat().st_size, "sha256": digest(path)}
            for name, path in sorted(files.items())}


def compact_analysis(archive):
    """Read onefile contents using PyInstaller's own archive reader."""
    from PyInstaller.archive.readers import CArchiveReader

    image = CArchiveReader(str(archive))
    analysis = {
        name: {
            "position": entry[0],
            "length": entry[1],
            "uncompressed": entry[2],
            "compression": entry[3],
            "type": entry[4],
        }
        for name, entry in image.toc.items()
    }
    return analysis


def compact_native_inventory(archive, analysis, media_manifest):
    """Bind the files that must survive onefile unpacking to their build inputs."""
    from PyInstaller.archive.readers import CArchiveReader

    image = CArchiveReader(str(archive))
    native = {}
    for name, entry in sorted(analysis.items()):
        normalized = name.replace("\\", "/")
        if Path(name).suffix.lower() not in {".exe", ".dll", ".pyd"}:
            continue
        payload = image.extract(name)
        if len(payload) != entry["uncompressed"]:
            raise ValueError(f"Onefile native payload length differs: {name}")
        expected = (media_manifest["sha256"].get(Path(normalized).name)
                    if normalized.startswith("media-tools/") else None)
        if normalized.startswith("media-tools/"):
            require(expected == hashlib.sha256(payload).hexdigest(),
                    f"Onefile media tool differs from pinned kit: {name}")
        imports = pe_imports_bytes(payload)
        native[normalized] = {
            "size": len(payload),
            "sha256": hashlib.sha256(payload).hexdigest(),
            "pe_imports": imports,
            "compressed": bool(entry["compression"]),
        }
    return native


def compact_inventory(archive, project, media_manifest):
    """Verify onefile contents without materializing the temporary extraction tree."""
    from PyInstaller.archive.readers import CArchiveReader, PKG_ITEM_PYZ

    image = CArchiveReader(str(archive))
    analysis = compact_analysis(archive)
    pyz_name, = (name for name, entry in image.toc.items() if entry[-1] == PKG_ITEM_PYZ)
    pyz = image.open_embedded_archive(pyz_name)
    names = {name.replace("\\", "/") for name in analysis}
    reject_lab_modules(analysis, pyz.toc, names)
    require(not any(windows_runtime_entry(name) for name in names),
            "Onefile runtime contains Windows UCRT/API-set DLLs")
    require(any(name.casefold().endswith("/plugins/platforms/qwindows.dll") for name in names),
            "Expected the native Windows Qt platform in onefile runtime")
    require(any(name.casefold().endswith("/bin/opengl32sw.dll") for name in names),
            "Expected the packaged Windows software OpenGL fallback")
    require(not any(name.casefold().endswith("/plugins/platforms/qwebgl.dll") for name in names),
            "Unexpected remote WebGL plugin in onefile runtime")
    library_name, = (name for name in analysis if name.replace("\\", "/") == "base_library.zip")
    library = image.extract(library_name)
    return {
        "native_binaries": compact_native_inventory(archive, analysis, media_manifest),
        "boot_archive_entries": sorted(analysis),
        "frozen_python_entries": sorted(pyz.toc),
        "verified_application_sources": application_sources(project, image, pyz),
        "base_library": {
            "path": "base_library.zip",
            "size": len(library),
            "sha256": hashlib.sha256(library).hexdigest(),
        },
        "onefile_analysis": analysis,
    }


def pe_imports_bytes(payload):
    """Parse direct PE imports without writing a temporary executable."""
    import io
    import pefile

    with pefile.PE(data=payload, fast_load=True) as image:
        image.parse_data_directories([pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_IMPORT"]])
        return sorted({entry.dll.decode("ascii").lower()
                       for entry in getattr(image, "DIRECTORY_ENTRY_IMPORT", ())})


def reject_windows_runtime(name):
    """Keep Windows CRT/API-set DLLs out of the self-contained artifact."""
    require(name.casefold() != "ucrtbase.dll"
            and not name.casefold().startswith("api-ms-win-"),
            f"Do not bundle Windows UCRT/API-set DLLs: {name}")


def archive_members(archive, *, allowed_roots=(APP,)):
    from xavcui.paths import checked_rel

    members = {}
    seen = set()
    for item in archive.infolist():
        name = item.filename
        require(item.orig_filename == item.filename and checked_rel(name) == name,
                f"Unexpected ZIP member path: {item.filename}")
        require(PurePosixPath(name).parts[0] in allowed_roots,
                f"Unexpected ZIP member root: {name}")
        folded = name.casefold()
        require(folded not in seen, f"Duplicate ZIP member: {name}")
        seen.add(folded)
        members[name] = item
    return members


def verify_sources(archive, members, inventory, prefix=f"{APP}/"):
    source_members = {name for name in members
                      if name.startswith(prefix) and
                      name.removeprefix(prefix).casefold().startswith("source/")}
    require(source_members == set(inventory), "Packaged corresponding source inventory differs")
    for name, entry in inventory.items():
        item = members[prefix+name]
        with archive.open(item) as stream:
            require(item.file_size == entry["size"]
                    and hashlib.file_digest(stream, "sha256").hexdigest() == entry["sha256"],
                    f"Packaged corresponding source mismatch: {name}")


def pe_check(executable, *, windowed):
    import pefile
    with pefile.PE(str(executable),fast_load=True) as image:
        require(image.FILE_HEADER.Machine==0x8664 and image.OPTIONAL_HEADER.Subsystem==(2 if windowed else 3),
                f"Unexpected PE architecture/subsystem: {executable.name}")
        image.parse_data_directories([pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_IMPORT"]])
        return sorted(entry.dll.decode("ascii") for entry in image.DIRECTORY_ENTRY_IMPORT)


def approved_tools(directory, project):
    """Admit exact reviewed files, not random system or Conda binaries."""
    require({p.name for p in directory.iterdir()} == set(MEDIA_FILES),
            "Expected two static tools, media-build.json and MEDIA-LICENSES.txt")
    require(all(stat.S_ISREG(plain_stat(p).st_mode) for p in directory.iterdir()),
            "Media kit must contain regular files")
    manifest = json.loads((directory/"media-build.json").read_text(encoding="utf-8"))
    sources = media_sources(manifest)
    require(manifest.get("target") == "windows-amd64-static" and
            set(manifest.get("sha256", {})) == set(TOOLS), "Invalid media provenance")
    require(all(isinstance(manifest.get(key), str) and manifest[key].strip() for key in
                ("ffmpeg_source", "libx264_source", "build_recipe", "compiler", "review")),
            "Pin FFmpeg/x264 corresponding sources, build recipe, compiler and review")
    require(manifest["build_recipe"]==recipe_stamp(project),"The media build recipe has changed")
    require(sources==read_source_lock(project) and
            manifest["libx264_source"].split()[1]==f"git:{X264_COMMIT}",
            "Media kit archives do not match the archived-source recipe")
    for name in TOOLS:
        path = directory/name
        require(digest(path) == manifest["sha256"][name], f"{name}: unapproved hash")
        import win32api
        system_dir=Path(win32api.GetSystemDirectory())
        dlls=pe_check(path,windowed=False)
        require(dlls==sorted(manifest.get("direct_imports",{}).get(name,[]))
                and all(Path(d).name==d and (system_dir/d).is_file() for d in dlls),
                f"{name}: PE import table is not consistent with a self-contained tools build")
        check_tool_profile(path, project)
    require((directory/"MEDIA-LICENSES.txt").stat().st_size > 0, "Missing media notices")
    for filename, fingerprint in sources.items():
        source = directory.parent/filename
        require(stat.S_ISREG(plain_stat(source).st_mode) and digest(source) == fingerprint,
                f"Corresponding source archive does not match: {filename}")
    return manifest


def freeze_environment(inherited, python_base, system_dir, windows_dir, cache_dir):
    """Keep dependency discovery off the developer's general tool search path."""
    prefixes = ("PYTHON", "PYINSTALLER_", "_PYI_", "QT_", "QML", "CONDA_")
    excluded = {"PATH", "VIRTUAL_ENV", "TCL_LIBRARY", "TK_LIBRARY"}
    isolated = {key: value for key, value in inherited.items()
                if key.upper() not in excluded and not key.upper().startswith(prefixes)}
    directories = (python_base, python_base / "DLLs", system_dir, windows_dir)
    isolated["PATH"] = os.pathsep.join(str(path) for path in directories)
    isolated["PYINSTALLER_CONFIG_DIR"] = str(cache_dir)
    return isolated


def prune_system_runtime(frozen):
    """Remove Windows UCRT/API-set DLLs after freezing, before readback checks.

    PyInstaller collects these from the build Python, while the clean-Windows
    acceptance expects them to come from System32. Keep them out of the portable
    payload and record exactly what was removed in the build manifest.
    """
    removed = []
    for path in sorted(frozen.rglob("*")):
        if path.is_file() and (
                path.name.casefold() == "ucrtbase.dll"
                or path.name.casefold().startswith("api-ms-win-")):
            path.unlink()
            removed.append(path.relative_to(frozen).as_posix())
    return removed


def prune_onedir_payload(frozen):
    """Apply only exclusions that have been exercised by the full self-tests."""
    removed = {
        "openssl": prune_unused_openssl(frozen),
        "optional_qt": prune_unused_qt(frozen),
        "qt_webgl": [],
    }
    webgl = frozen/"_internal"/"PyQt5"/"Qt5"/"plugins"/"platforms"/"qwebgl.dll"
    if webgl.is_file():
        webgl.unlink()
        removed["qt_webgl"].append(webgl.relative_to(frozen).as_posix())
    return removed


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--output", required=True, type=Path)
    cli.add_argument("--pyqt5-source", required=True, type=Path)
    cli.add_argument("--source-output", type=Path,
                     help="Required for compact: matching corresponding-source ZIP.")
    cli.add_argument("--compact", action="store_true",
                     help="Build onefile runtime ZIP plus separate source ZIP.")
    cli.add_argument("--compact-onedir", action="store_true",
                     help="Build the r36-style onedir runtime with reviewed UPX exclusions.")
    cli.add_argument("--upx", type=Path,
                     help="Pinned UPX executable for --compact-onedir.")
    cli.add_argument("--max-onedir-bytes", type=int, default=DEFAULT_ONEDIR_BUDGET,
                     help="Fail if compact onedir _internal files exceed this byte budget.")
    cli.add_argument("--retain-onedir-candidate", type=Path,
                     help="Copy the final compact onedir candidate after the size gate.")
    cli.add_argument("--max-runtime-bytes", type=int, default=DEFAULT_SIZE_LIMIT,
                     help="Fail if compact runtime files exceed this uncompressed budget.")
    options = cli.add_mutually_exclusive_group(required=True)
    options.add_argument("--media-kit", type=Path)
    options.add_argument("--preview-no-media-tools", action="store_true")
    cli.add_argument("--enable-card-writing", action="store_true")
    arg = cli.parse_args()
    if arg.enable_card_writing and not arg.media_kit:
        cli.error("--enable-card-writing requires --media-kit")
    if arg.compact and arg.compact_onedir:
        cli.error("Choose only one compact runtime mode")
    if (arg.compact or arg.compact_onedir) and not arg.source_output:
        cli.error("A compact runtime requires --source-output")
    if arg.source_output and not (arg.compact or arg.compact_onedir):
        cli.error("--source-output is only valid with a compact runtime")
    if arg.compact_onedir and not arg.upx:
        cli.error("--compact-onedir requires the pinned --upx executable")
    if arg.upx and not arg.compact_onedir:
        cli.error("--upx is only valid with --compact-onedir")
    if arg.max_runtime_bytes <= 0:
        cli.error("--max-runtime-bytes must be positive")
    if arg.max_onedir_bytes <= 0:
        cli.error("--max-onedir-bytes must be positive")
    retained = None
    if arg.retain_onedir_candidate is not None:
        if not arg.compact_onedir:
            cli.error("--retain-onedir-candidate requires --compact-onedir")
        require(arg.retain_onedir_candidate.is_absolute()
                and not arg.retain_onedir_candidate.exists(),
                "Use a new absolute retained-candidate directory")
        retained = arg.retain_onedir_candidate
    require(sys.platform == "win32" and struct.calcsize("P") == 8 and sys.version_info[:3] == (3,11,13),
            "Expected Windows x64 CPython 3.11.13")
    for package, version in PINNED.items():
        require(metadata.version(package) == version,f"Unexpected {package} version")
    arch = arg.output
    require(arch.is_absolute() and arch.suffix.lower() == ".zip", "Use an absolute zip path")
    require(arch.parent.is_dir(), "ZIP destination must be an existing local folder")
    from xavcui.paths import real_root, under, volume_id
    import win32api
    host = real_root(arch.parent)
    require(not host.is_relative_to(PROJECT), "ZIP destination must be outside the project source")
    arch = under(host, arch.name)
    require(not arch.exists(), "Use a new zip path")
    source_arch = None
    if arg.compact or arg.compact_onedir:
        require(arg.source_output.is_absolute() and arg.source_output.suffix.lower() == ".zip",
                "Use an absolute source ZIP path")
        require(arg.source_output.parent.is_dir(), "Source ZIP destination must exist")
        source_arch = under(host, arg.source_output.name)
        require(not source_arch.exists(), "Use a new source zip path")
        require(source_arch != arch, "Runtime and source ZIP paths must differ")
    upx = None
    if arg.compact_onedir:
        require(arg.upx.is_absolute() and arg.upx.is_file(), "Use an absolute UPX executable")
        upx = under(real_root(arg.upx.parent), arg.upx.name)
        require(digest(upx) == UPX_SHA256, "UPX executable hash differs from the reviewed release")
    require(win32api.GetVolumeInformation(volume_id(host)[0])[-1].casefold()=="ntfs",
            "ZIP destination must be on NTFS")
    kit = real_root(arg.media_kit) if arg.media_kit else None
    require(kit is None or not host.is_relative_to(kit.parent),
            "ZIP destination must be outside the media kit and its source directory")
    require(arg.pyqt5_source.name == PYQT5_SOURCE, f"Expected {PYQT5_SOURCE}")
    pyqt5_input = under(real_root(arg.pyqt5_source.parent), PYQT5_SOURCE)
    with tempfile.TemporaryDirectory(prefix="xavc-builder-",dir=host) as temp:
        build = Path(temp)
        freeze_env = freeze_environment(os.environ, Path(sys.base_prefix),
                                        Path(win32api.GetSystemDirectory()),
                                        Path(win32api.GetWindowsDirectory()), build/"freeze-cache")
        project = build/"project"
        files = snapshot_project(PROJECT, project)
        configure_edition(project, arg.enable_card_writing)
        pyqt5_source = build/"third-party"/PYQT5_SOURCE
        snapshot_file(pyqt5_input, pyqt5_source)
        files[f"source/third-party/{PYQT5_SOURCE}"] = pyqt5_source
        lock = project/"requirements-windows.lock"
        locked = dict(re.findall(r"^([\w.-]+)==([^\s;]+)",lock.read_text(encoding="utf-8"),re.M))
        require(len(locked)>=len(PINNED)
                and all(metadata.version(name)==version for name,version in locked.items()),
                "Build dependencies do not match the Windows lock")
        notices, wheels = collect(project, Path(sys.base_prefix), locked, pyqt5_source)
        dist = build/"dist"
        frozen = dist/APP
        excluded_modules = ["pythonwin", "pywin", "win32ui", "win32trace",
                            "win32event", "win32timezone", "win32com.client.gen_py"]
        manifest = None
        bundle = None
        if kit:
            bundle = build/"media"/"kit"
            files.update(snapshot_media(kit, bundle))
            manifest = approved_tools(bundle, project)
            manifest["notices_sha256"]=digest(bundle/"MEDIA-LICENSES.txt")
            manifest["bundle_manifest_sha256"]=digest(bundle/"media-build.json")
        # Runtime bytes are measured over the compacted tree. The source ZIP
        # still carries the media archives and the manifest binds all source.
        inventory = source_inventory(files)
        if arg.compact:
            spec = build/"XAVCWriter.spec"
            spec.write_text(onefile_spec(project, bundle, excluded_modules),
                            encoding="utf-8")
            argv = [sys.executable, "-I", "-B", "-m", "PyInstaller", "--clean", "--noconfirm",
                    "--distpath", str(dist), "--workpath", str(build/"work"), str(spec)]
        else:
            argv = [
                sys.executable, "-I", "-B", "-m", "PyInstaller", "--clean", "--noconfirm",
                "--onedir", "--windowed", "--name", APP, "--paths", str(project),
                "--distpath", str(dist), "--workpath", str(build/"work"),
                "--specpath", str(build), "--additional-hooks-dir", str(project/"packaging_hooks"),
            ]
            for module in excluded_modules:
                argv.extend(("--exclude-module", module))
            if kit:
                argv.extend(("--add-data", str(bundle)+os.pathsep+"media-tools"))
            argv.append(str(project/"xavcui/__main__.py"))
        subprocess.run(argv, check=True, cwd=build, env=freeze_env)
        if not arg.compact:
            prune_system_runtime(frozen)
        executable = dist/(APP+".exe") if arg.compact else frozen/(APP+".exe")
        platforms = frozen/"_internal"/"PyQt5"/"Qt5"/"plugins"/"platforms"
        if not arg.compact:
            runtime_system_names = sorted(
                path.relative_to(frozen).as_posix() for path in frozen.rglob("*")
                if path.is_file() and (
                    path.name.casefold() == "ucrtbase.dll"
                    or path.name.casefold().startswith("api-ms-win-")))
            require(not runtime_system_names,
                    "Runtime still contains Windows UCRT/API-set DLLs: "
                    + ", ".join(runtime_system_names))
            require((platforms/"qwindows.dll").is_file() and not (platforms/"qwebgl.dll").exists(),
                    "Expected the native Windows Qt platform without the remote WebGL plugin")
        if kit and not arg.compact:
            for name in MEDIA_FILES:
                require(digest(frozen/"_internal"/"media-tools"/name) == digest(bundle/name),
                        f"Packaged runtime media input differs from staged kit: {name}")
        if arg.compact:
            runtime_inventory = compact_inventory(
                executable, project, {"sha256": manifest["sha256"]} if manifest else {"sha256": {}})
            runtime_inventory["native_input_evidence"] = archive_native_input_evidence(
                runtime_inventory["native_binaries"], Path(sys.base_prefix), locked,
                manifest["sha256"] if manifest else {})
        else:
            removed = prune_onedir_payload(frozen)
            runtime_inventory = frozen_inventory(frozen, project)
            # Bind the unpacked inputs before packing. The native inventory
            # records the packed hashes separately; checking packed bytes
            # against wheel RECORD hashes would reject every packed file.
            runtime_inventory["native_input_evidence"] = native_input_evidence(
                frozen, runtime_inventory["native_binaries"], Path(sys.base_prefix),
                locked, manifest["sha256"] if manifest else {})
            packed = None
            if arg.compact_onedir:
                packed = upx_onedir(frozen, upx, build/"upx-cache")
                runtime_inventory["compact_onedir"] = {
                    "excluded": removed,
                    "upx": packed,
                }
        edition_test = ("--self-test-writer-edition" if arg.enable_card_writing
                        else "--self-test-preview-edition")
        subprocess.run([str(executable), edition_test], cwd=build, env=freeze_env,
                       check=True, timeout=30)
        notice = "CARD-WRITER.txt" if arg.enable_card_writing else "OFFLINE-PREVIEW.txt"
        description = ("Engineering writer. Physical append requires a verified job and explicit confirmation.\n"
                       if arg.enable_card_writing else
                       "Engineering preview. Physical card writes are disabled.\n")
        notice_payload = (description +
                          ("No FFmpeg/ffprobe; limited to catalog and file inventory.\n"
                           if not kit else "")).encode("utf-8")
        if not arg.compact:
            (frozen/notice).write_bytes(notice_payload)
        versions = dict(mode="engineering-writer" if arg.enable_card_writing else "engineering-preview",
                        packages=locked, media=manifest, dependency_lock_sha256=digest(lock),
                        python=sys.version, card_write=arg.enable_card_writing, edition_self_test=edition_test,
                        freeze_search_path="python-base-dlls-and-windows-v1",
                        public_release_ready=False, wheels=wheels,
                        self_test="--self-test-media" if kit else "--self-test",
                        media_failure_self_test="--self-test-media-errors" if kit else None,
                        media_self_test_route="prepare-transfer" if kit else None,
                        licenses={name: hashlib.sha256(payload).hexdigest()
                                  for name, payload in notices.items()},
                        corresponding_source=inventory,
                        pyqt5_source=dict(path=f"source/third-party/{PYQT5_SOURCE}",
                                          sha256=PYQT5_SOURCE_SHA256),
                        runtime_inventory=runtime_inventory)
        if arg.compact:
            versions["compact"] = dict(
                mode="onefile",
                runtime_bytes=0,
                runtime_size_limit=arg.max_runtime_bytes,
                source_delivery="separate corresponding-source ZIP",
                member_count=len(runtime_inventory["onefile_analysis"]),
                native=runtime_inventory["native_binaries"],
                base_library=runtime_inventory["base_library"],
                frozen_python_entries=runtime_inventory["frozen_python_entries"],
                verified_application_sources=runtime_inventory["verified_application_sources"],
            )
        if arg.compact:
            fixed_bytes = executable.stat().st_size + len(notice_payload) + sum(
                len(payload) for payload in notices.values())
        else:
            fixed_bytes = sum(path.stat().st_size for path in frozen.rglob("*") if path.is_file()) + sum(
                len(payload) for payload in notices.values())
        manifest_bytes, runtime_bytes = stable_manifest(versions, fixed_bytes)
        if arg.compact:
            runtime_zip = build/"runtime.zip"
            source_zip = compact_source_archive(build/"source.zip", files)
            with zipfile.ZipFile(runtime_zip, "x", zipfile.ZIP_DEFLATED, compresslevel=9) as output:
                output.write(executable, f"{APP}/{APP}.exe")
                output.writestr(f"{APP}/BUILD-MANIFEST.json", manifest_bytes)
                output.writestr(f"{APP}/{notice}", notice_payload)
                for name, payload in sorted(notices.items()):
                    output.writestr(f"{APP}/{name}", payload)
            require(runtime_bytes <= arg.max_runtime_bytes,
                    f"Compact runtime exceeds {arg.max_runtime_bytes} bytes: {runtime_bytes}")
            with zipfile.ZipFile(runtime_zip) as archive:
                members = archive_members(archive)
                require(archive.testzip() is None, "Runtime ZIP readback failed")
                expected_members = {
                    f"{APP}/{APP}.exe",
                    f"{APP}/BUILD-MANIFEST.json",
                    f"{APP}/{notice}",
                    *(f"{APP}/{name}" for name in notices),
                }
                require(set(members) == expected_members, "Unexpected compact runtime members")
                require(archive.read(f"{APP}/BUILD-MANIFEST.json") == manifest_bytes,
                        "Runtime manifest differs")
                require(archive.read(f"{APP}/{notice}") == notice_payload,
                        "Runtime notice differs")
                require(hashlib.sha256(archive.read(f"{APP}/{APP}.exe")).hexdigest() == digest(executable),
                        "Runtime executable differs")
                for name, payload in notices.items():
                    require(hashlib.sha256(archive.read(f"{APP}/{name}")).hexdigest()
                            == hashlib.sha256(payload).hexdigest(), f"Runtime notice differs: {name}")
            with zipfile.ZipFile(source_zip) as archive:
                require(archive.testzip() is None, "Source ZIP readback failed")
            os.rename(runtime_zip, arch)
            os.rename(source_zip, source_arch)
            print(arch, digest(arch), source_arch, digest(source_arch))
            return
        if arg.compact_onedir:
            # A full onedir self-test follows the filesystem mutation, so every
            # route checks the exact bytes that will be placed in the runtime ZIP.
            runtime_inventory["self_tests"] = onedir_self_tests(
                executable, freeze_env, build)
            internal_bytes = sum(path.stat().st_size for path in
                                 (frozen/"_internal").rglob("*") if path.is_file())
            # Keep packed records in the dedicated compact block. The runtime
            # inventory remains bound to original input bytes, which avoids
            # making provenance depend on the packer's output hash.
            versions["compact_onedir"] = {
                "mode": "onedir", "internal_bytes": internal_bytes,
                "internal_size_limit": arg.max_onedir_bytes,
                "runtime_zip_uncompressed_bytes": 0,
                "upx": {"version": UPX_VERSION, "sha256": UPX_SHA256,
                        "profile_revision": UPX_PROFILE_REVISION},
                "excluded": removed,
                "self_tests": runtime_inventory["self_tests"],
            }
            require(internal_bytes <= arg.max_onedir_bytes,
                    f"Compact onedir _internal exceeds {arg.max_onedir_bytes} bytes: "
                    f"{internal_bytes}")
            source_zip = compact_source_archive(build/"source.zip", files)
            with zipfile.ZipFile(source_zip) as archive:
                verify_sources(archive, archive_members(archive, allowed_roots=("source",)),
                               inventory, prefix="")
            staged = build/"candidate.zip"
            frozen_files = {path.relative_to(frozen).as_posix(): path
                            for path in sorted(frozen.rglob("*")) if path.is_file()}
            expected_members = ({f"{APP}/{name}" for name in (*frozen_files, *notices)}
                                | {f"{APP}/BUILD-MANIFEST.json"})
            require(len(expected_members) == len(frozen_files) + len(notices) + 1,
                    "Build namespaces overlap")
            manifest_bytes, manifest_total = compact_manifest_bytes(
                versions, frozen_files, notices)
            (frozen/"BUILD-MANIFEST.json").write_bytes(manifest_bytes)
            frozen_files = {path.relative_to(frozen).as_posix(): path
                            for path in sorted(frozen.rglob("*")) if path.is_file()}
            with zipfile.ZipFile(staged, "x", zipfile.ZIP_DEFLATED, compresslevel=9) as output:
                for name, file in frozen_files.items():
                    output.write(file, f"{APP}/{name}")
                for name, payload in sorted(notices.items()):
                    output.writestr(f"{APP}/{name}", payload)
                output.writestr(f"{APP}/BUILD-MANIFEST.json", manifest_bytes)
            # Measure every file a consumer must unpack, including the top-level
            # EXE and notices. The manifest entry then records that exact total.
            with zipfile.ZipFile(staged) as archive:
                members = archive_members(archive)
                require(members.keys() == expected_members,
                        "Unexpected compact onedir runtime members")
                require(archive.testzip() is None, "Compact onedir ZIP readback failed")
                zip_uncompressed_bytes = sum(item.file_size for item in members.values())
                require(zip_uncompressed_bytes == manifest_total,
                        "Compact onedir runtime size probe differs from its planned size")
                require(zip_uncompressed_bytes <= arg.max_onedir_bytes,
                        f"Compact onedir runtime ZIP exceeds {arg.max_onedir_bytes} "
                        f"uncompressed bytes: {zip_uncompressed_bytes}")
            (frozen/"BUILD-MANIFEST.json").write_bytes(manifest_bytes)
            # Retain only after both the _internal and whole-ZIP size gates pass,
            # so the inspection directory matches the accepted artifact.
            if retained is not None:
                retain_onedir_candidate(frozen, retained)
            # The manifest itself is part of the runtime ZIP. Rebuild once with the
            # finalized manifest after measuring the complete archive tree.
            staged.unlink()
            with zipfile.ZipFile(staged, "x", zipfile.ZIP_DEFLATED, compresslevel=9) as output:
                for name, file in frozen_files.items():
                    output.write(file, f"{APP}/{name}")
                for name, payload in sorted(notices.items()):
                    output.writestr(f"{APP}/{name}", payload)
                output.writestr(f"{APP}/BUILD-MANIFEST.json", manifest_bytes)
            with zipfile.ZipFile(staged) as archive:
                members = archive_members(archive)
                require(members.keys() == expected_members,
                        "Unexpected compact onedir runtime members")
                require(archive.testzip() is None, "Compact onedir ZIP readback failed")
                require(archive.read(f"{APP}/BUILD-MANIFEST.json") == manifest_bytes,
                        "Compact onedir manifest differs")
                zip_uncompressed_bytes = sum(item.file_size for item in members.values())
                require(zip_uncompressed_bytes <= arg.max_onedir_bytes,
                        f"Compact onedir runtime ZIP exceeds {arg.max_onedir_bytes} "
                        f"uncompressed bytes: {zip_uncompressed_bytes}")
                require(versions["compact_onedir"]["runtime_zip_uncompressed_bytes"]
                        == zip_uncompressed_bytes,
                        "Compact onedir ZIP size differs from its manifest")
                require(len(manifest_bytes) == zip_uncompressed_bytes - manifest_total,
                        "Compact onedir candidate manifest size differs from the ZIP")
                native = {entry["path"]: entry
                          for entry in runtime_inventory["native_binaries"]}
                archived_native = {name.removeprefix(f"{APP}/"): info
                                   for name, info in members.items()
                                   if Path(name).suffix.lower() in {".exe", ".dll", ".pyd"}}
                require(native.keys() == archived_native.keys(),
                        "Compact onedir native inventory differs")
                for name, entry in native.items():
                    info = archived_native[name]
                    packed_name = name.removeprefix("_internal/")
                    packed_entry = packed.get(packed_name) if packed else None
                    with archive.open(info) as stream:
                        expected_size = (packed_entry["packed_bytes"]
                                         if packed_entry
                                         else entry["size"])
                        payload = stream.read()
                        expected_hash = (packed_entry["packed_sha256"]
                                         if packed_entry
                                         else entry["sha256"])
                        require(info.file_size == expected_size
                                and hashlib.sha256(payload).hexdigest()
                                == expected_hash,
                                f"Compact onedir native file differs: {name}")
            os.rename(staged, arch)
            os.rename(source_zip, source_arch)
            print(arch, digest(arch), source_arch, digest(source_arch))
            return
        (frozen/"BUILD-MANIFEST.json").write_bytes(manifest_bytes)
        require((frozen/(APP+".exe")).stat().st_size>0,"Missing workbench")
        pe_check(frozen/(APP+".exe"),windowed=True)
        staged=build/"candidate.zip"
        frozen_files = {path.relative_to(frozen).as_posix(): path
                        for path in sorted(frozen.rglob("*")) if path.is_file()}
        expected_members = {f"{APP}/{name}" for name in (*frozen_files, *files, *notices)}
        require(len(expected_members) == len(frozen_files) + len(files) + len(notices),
                "Build namespaces overlap")
        with zipfile.ZipFile(staged,"x",zipfile.ZIP_DEFLATED,compresslevel=9) as output:
            for name, file in frozen_files.items():
                output.write(file,f"{APP}/{name}")
            for name, file in sorted(files.items()):
                mode = zipfile.ZIP_DEFLATED if name.startswith("source/gui/") else zipfile.ZIP_STORED
                output.write(file,f"{APP}/{name}",compress_type=mode)
            for name, payload in sorted(notices.items()):
                output.writestr(f"{APP}/{name}", payload)
        with zipfile.ZipFile(staged) as archive:
            members = archive_members(archive)
            require(members.keys() == expected_members,"Unexpected build archive members")
            require(archive.testzip() is None,"ZIP readback failed")
            require(f"{APP}/{APP}.exe" in members,"Entry point missing from archive")
            require(archive.read(f"{APP}/BUILD-MANIFEST.json") == manifest_bytes,"Packaged build manifest differs")
            verify_sources(archive, members, inventory)
            media_root = f"{APP}/_internal/media-tools/"
            media_members = {name for name in members if name.casefold().startswith(media_root.casefold())}
            require(media_members == ({media_root+name for name in MEDIA_FILES} if manifest else set()),
                    "Packaged media tool inventory differs")
            if manifest:
                for name, key in (("MEDIA-LICENSES.txt", "notices_sha256"),
                                  ("media-build.json", "bundle_manifest_sha256")):
                    with archive.open(f"{APP}/_internal/media-tools/{name}") as stream:
                        require(hashlib.file_digest(stream, "sha256").hexdigest() == manifest[key],
                                f"Packaged media metadata differs: {name}")
            for name, expected in versions["licenses"].items():
                require(hashlib.sha256(archive.read(f"{APP}/{name}")).hexdigest()==expected,
                        f"Packaged notice mismatch: {name}")
            native = {entry["path"]: entry for entry in versions["runtime_inventory"]["native_binaries"]}
            archived_native = {name.removeprefix(f"{APP}/"): info for name, info in members.items()
                               if Path(name).suffix.lower() in {".exe", ".dll", ".pyd"}}
            require(native.keys() == archived_native.keys(), "Packaged native inventory differs")
            for name, entry in native.items():
                info = archived_native[name]
                with archive.open(info) as stream:
                    require(info.file_size == entry["size"]
                            and hashlib.file_digest(stream, "sha256").hexdigest() == entry["sha256"],
                            f"Packaged native file mismatch: {name}")
            base_library = versions["runtime_inventory"]["base_library"]
            item = members[f"{APP}/{base_library['path']}"]
            with archive.open(item) as stream:
                require(item.file_size == base_library["size"]
                        and hashlib.file_digest(stream, "sha256").hexdigest()==base_library["sha256"],
                        "Packaged CPython base library mismatch")
        os.rename(staged,arch)
        print(arch,digest(arch))


if __name__=="__main__":
    main()
