"""Build a read-only preview or an explicit card-writing engineering ZIP."""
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
from pathlib import Path

from bundle_notices import (PYQT5_SOURCE, PYQT5_SOURCE_SHA256, collect, frozen_inventory,
                            native_input_evidence)
from seal_media_kit import X264_COMMIT, check_tool_profile, read_source_lock, recipe_stamp

PROJECT = Path(__file__).resolve().parent
TOOLS = ("ffmpeg.exe", "ffprobe.exe")
APP = "XAVCWriter"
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
            elif path.suffix in {".py", ".md"}:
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


def archive_members(archive):
    from xavcui.paths import checked_rel

    members = {}
    seen = set()
    for item in archive.infolist():
        require(item.orig_filename == item.filename and item.filename.startswith(f"{APP}/")
                and checked_rel(item.filename) == item.filename,
                f"Unexpected ZIP member path: {item.filename}")
        folded = item.filename.casefold()
        require(folded not in seen, f"Duplicate ZIP member: {item.filename}")
        seen.add(folded)
        members[item.filename] = item
    return members


def verify_sources(archive, members, inventory):
    prefix = f"{APP}/"
    source_members = {name.removeprefix(prefix) for name in members
                      if name.casefold().startswith((prefix+"source/").casefold())}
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


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--output", required=True, type=Path)
    cli.add_argument("--pyqt5-source", required=True, type=Path)
    options = cli.add_mutually_exclusive_group(required=True)
    options.add_argument("--media-kit", type=Path)
    options.add_argument("--preview-no-media-tools", action="store_true")
    cli.add_argument("--enable-card-writing", action="store_true")
    arg = cli.parse_args()
    if arg.enable_card_writing and not arg.media_kit:
        cli.error("--enable-card-writing requires --media-kit")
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
        frozen = build/"dist"/APP
        argv = [
            sys.executable, "-I", "-B", "-m", "PyInstaller", "--clean", "--noconfirm",
            "--onedir", "--windowed", "--name", APP, "--paths", str(project),
            "--distpath", str(frozen.parent), "--workpath", str(build/"work"),
            "--specpath", str(build), "--additional-hooks-dir", str(project/"packaging_hooks"),
        ]
        for module in ("pythonwin", "pywin", "win32ui", "win32trace", "win32event", "win32timezone"):
            argv.extend(("--exclude-module", module))
        manifest = None
        if kit:
            bundle = build/"media"/"kit"
            files.update(snapshot_media(kit, bundle))
            manifest = approved_tools(bundle, project)
            manifest["notices_sha256"]=digest(bundle/"MEDIA-LICENSES.txt")
            manifest["bundle_manifest_sha256"]=digest(bundle/"media-build.json")
            argv.extend(("--add-data",str(bundle)+os.pathsep+"media-tools"))
        inventory = source_inventory(files)
        argv.append(str(project/"xavcui/__main__.py"))
        subprocess.run(argv, check=True, cwd=build, env=freeze_env)
        platforms = frozen/"_internal"/"PyQt5"/"Qt5"/"plugins"/"platforms"
        require((platforms/"qwindows.dll").is_file() and not (platforms/"qwebgl.dll").exists(),
                "Expected the native Windows Qt platform without the remote WebGL plugin")
        if kit:
            for name in MEDIA_FILES:
                require(digest(frozen/"_internal"/"media-tools"/name) == digest(bundle/name),
                        f"Packaged runtime media input differs from staged kit: {name}")
        runtime_inventory = frozen_inventory(frozen, project)
        runtime_inventory["native_input_evidence"] = native_input_evidence(
            frozen, runtime_inventory["native_binaries"], Path(sys.base_prefix), locked,
            manifest["sha256"] if manifest else {})
        edition_test = ("--self-test-writer-edition" if arg.enable_card_writing
                        else "--self-test-preview-edition")
        subprocess.run([str(frozen/(APP+".exe")), edition_test], cwd=build, env=freeze_env,
                       check=True, timeout=30)
        notice = "CARD-WRITER.txt" if arg.enable_card_writing else "OFFLINE-PREVIEW.txt"
        description = ("Engineering writer. Physical append requires a verified job and explicit confirmation.\n"
                       if arg.enable_card_writing else
                       "Engineering preview. Physical card writes are disabled.\n")
        (frozen/notice).write_text(description +
            ("No FFmpeg/ffprobe; limited to catalog and file inventory.\n" if not kit else ""),
            encoding="utf-8")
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
        manifest_bytes = json.dumps(versions,indent=2).encode("utf-8")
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
