"""Build-time inventory and notices for the portable engineering preview."""
from __future__ import annotations

import base64
from collections import defaultdict
import hashlib
import marshal
import stat
import re
import tarfile
import zipfile
from importlib import metadata
from pathlib import PurePosixPath
from types import CodeType

PYQT5_SOURCE = "PyQt5-5.15.11.tar.gz"
PYQT5_SOURCE_SHA256 = "fda45743ebb4a27b4b1a51c6d8ef455c4c1b5d610c90d2934c7802b5c1557c52"
AGPL_SHA256 = "0d96a4ff68ad6d4b6f1f30f713b18d5184912ba8dd389f86aa7710db079abcb0"
NOTICE_LIMIT = 1024 * 1024
NATIVE_SUFFIXES = {".exe", ".dll", ".pyd"}


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _checked_text(path):
    if not path.is_file() or not 0 < path.stat().st_size <= NOTICE_LIMIT:
        raise ValueError(f"Missing or oversized licensing text: {path.name}")
    content = path.read_bytes()
    if not content.strip():
        raise ValueError(f"Empty licensing text: {path.name}")
    return content


def pyqt5_source_license(path):
    if path.name != PYQT5_SOURCE or not path.is_file() or sha256(path) != PYQT5_SOURCE_SHA256:
        raise ValueError("Use the hash-pinned PyQt5 5.15.11 upstream source archive")
    with tarfile.open(path, "r:gz") as archive:
        item = archive.getmember("PyQt5-5.15.11/LICENSE")
        if not item.isfile() or not 0 < item.size <= NOTICE_LIMIT:
            raise ValueError("Unexpected license in PyQt5 source archive")
        with archive.extractfile(item) as stream:
            return stream.read()


def _wheel_notices(dist):
    notices = {}
    for item in dist.files or ():
        parts = item.parts
        if (len(parts) < 2 or not parts[0].endswith(".dist-info")
                or any(part in ("", ".", "..") or ":" in part or "\\" in part for part in parts)):
            continue
        rel = PurePosixPath(*parts[1:])
        if rel.parts[0] != "licenses" and not re.match(r"(?:license|copying|notice)(?:[._-]|$)",
                                                      rel.name, re.I):
            continue
        payload = _checked_text(dist.locate_file(item))
        entry = item.hash
        locked = base64.urlsafe_b64encode(hashlib.sha256(payload).digest()).decode("ascii").rstrip("=")
        if entry is None or entry.mode != "sha256" or entry.value != locked:
            raise ValueError(f"Installed license does not match RECORD: {item}")
        notices[rel.as_posix()] = payload
    return notices


def collect(project, python_root, locked, pyqt5_source):
    app_license = _checked_text(project/"COPYING")
    if hashlib.sha256(app_license).hexdigest() != AGPL_SHA256:
        raise ValueError("Application COPYING text does not match the GNU AGPL v3")
    notices = {
        "licenses/AGPL-3.0-only.txt": app_license,
        "licenses/THIRD-PARTY.md": _checked_text(project/"THIRD-PARTY.md"),
        "licenses/python/LICENSE.txt": _checked_text(python_root/"LICENSE.txt"),
    }
    wheels = {}
    for name, version in sorted(locked.items()):
        dist = metadata.distribution(name)
        if dist.version != version:
            raise ValueError(f"Unexpected notice source version for {name}")
        texts = _wheel_notices(dist)
        if name == "pyqt5":
            texts["UPSTREAM-SDIST-LICENSE"] = pyqt5_source_license(pyqt5_source)
        if not texts:
            raise ValueError(f"No upstream notice present for locked package {name}")
        files = []
        for rel, payload in sorted(texts.items()):
            target = f"licenses/wheels/{name}-{version}/{rel}"
            if target in notices:
                raise ValueError(f"Duplicate license path: {target}")
            notices[target] = payload
            files.append(target)
        claim = dist.metadata.get("License-Expression") or dist.metadata.get("License")
        wheels[name] = {"version": version, "declared_license": claim or None, "notices": files}
    return notices, wheels


def _component(path):
    parts = path.casefold().split("/")
    name = parts[-1]
    if parts == ["xavcwriter.exe"]:
        return "application + PyInstaller bootloader"
    if parts[0] != "_internal":
        raise ValueError(f"Unclassified native file: {path}")
    if name == "ucrtbase.dll" or (name.startswith("api-ms-win-") and name.endswith(".dll")):
        raise ValueError(f"Do not bundle Windows UCRT or API-set DLLs: {path}")
    if name in {
        "vcruntime140.dll", "vcruntime140_1.dll",
        "msvcp140.dll", "msvcp140_1.dll", "d3dcompiler_47.dll",
    }:
        return "Microsoft runtime (redistribution review pending)"
    if parts[1] == "media-tools" and name in {"ffmpeg.exe", "ffprobe.exe"}:
        return "FFmpeg / x264"
    if parts[1] == "pyqt5":
        if parts[2] == "qt5":
            return "PyQt5-Qt5 wheel payload (module and vendor review pending)"
        return "PyQt5-sip" if name.startswith("sip.") else "PyQt5 bindings"
    if parts[1] == "pil":
        return "Pillow wheel payload"
    if parts[1] in {"win32", "win32com", "pythonwin", "pywin32_system32"}:
        return "pywin32"
    if len(parts) == 2:
        if name in {
            "python3.dll", "python311.dll", "_bz2.pyd", "_ctypes.pyd", "_decimal.pyd",
            "_elementtree.pyd", "_hashlib.pyd", "_lzma.pyd", "_socket.pyd", "_ssl.pyd",
            "_uuid.pyd", "pyexpat.pyd", "select.pyd", "unicodedata.pyd",
        }:
            return "CPython runtime"
        if name in {"libcrypto-3-x64.dll", "libssl-3-x64.dll", "libffi-8.dll"}:
            return "CPython distribution dependency (provenance review pending)"
    raise ValueError(f"Unclassified native file: {path}")


def _pe_imports(path):
    import pefile

    table = {"direct": "IMPORT", "delay": "DELAY_IMPORT"}
    with pefile.PE(str(path), fast_load=True) as image:
        image.parse_data_directories([pefile.DIRECTORY_ENTRY[f"IMAGE_DIRECTORY_ENTRY_{suffix}"]
                                      for suffix in table.values()])
        return {mode: sorted({entry.dll.decode("ascii").lower() for entry in
                              getattr(image, f"DIRECTORY_ENTRY_{suffix}", ())})
                for mode, suffix in table.items()}


def _pe_text_sha256(path):
    import pefile

    with pefile.PE(str(path), fast_load=True) as image:
        sections = [section for section in image.sections if section.Name.rstrip(b"\x00") == b".text"]
        if len(sections) != 1:
            raise ValueError(f"Expected one PE text section: {path.name}")
        return hashlib.sha256(sections[0].get_data()).hexdigest()


def native_input_evidence(frozen, binaries, python_root, locked, media_hashes,
                          packed=None):
    """Bind native output bytes to local inputs, without claiming publisher provenance."""
    recorded = defaultdict(list)
    for name, version in sorted(locked.items()):
        dist = metadata.distribution(name)
        if dist.version != version:
            raise ValueError(f"Native binary input version differs from lock: {name}")
        for item in dist.files or ():
            checksum = item.hash
            if (item.suffix.lower() not in NATIVE_SUFFIXES or item.is_absolute()
                    or any(part in {"", ".", ".."} or ":" in part or "\\" in part for part in item.parts)
                    or checksum is None or checksum.mode != "sha256"):
                continue
            recorded[item.name.casefold(), checksum.value].append((name, version, item, dist))

    def wheel_sources(filename, digest):
        key = base64.urlsafe_b64encode(bytes.fromhex(digest)).decode("ascii").rstrip("=")
        matches = []
        for name, version, item, dist in recorded[filename.casefold(), key]:
            path = dist.locate_file(item)
            if not path.is_file() or path.stat().st_size != item.size or sha256(path) != digest:
                raise ValueError(f"Installed native file differs from its RECORD: {name}/{item}")
            matches.append({"package": name, "version": version, "member": item.as_posix(), "sha256": digest})
        return matches

    known = {}
    packed = packed or {}
    for row in binaries:
        rel, digest = row["path"], row["sha256"]
        packed_record = packed.get(rel)
        if packed_record is not None:
            if packed_record.get("packed_sha256") != digest:
                raise ValueError(f"Packed native hash differs from frozen bytes: {rel}")
            packed_hash = packed_record.get("original_sha256")
            if not isinstance(packed_hash, str) or not packed_hash:
                raise ValueError(f"Packed native original hash is missing: {rel}")
            digest = packed_hash
        path = PurePosixPath(rel)
        if rel == "XAVCWriter.exe":
            dist = metadata.distribution("pyinstaller")
            member = "PyInstaller/bootloader/Windows-64bit-intel/runw.exe"
            boot = dist.locate_file(member)
            origins = [source for source in wheel_sources(boot.name, sha256(boot))
                       if source["package"] == "pyinstaller" and source["member"] == member]
            code = _pe_text_sha256(boot)
            if not origins or _pe_text_sha256(frozen/rel) != code:
                raise ValueError("Frozen executable code does not match the recorded PyInstaller bootloader")
            known[rel] = {"kind": "pyinstaller-bootloader-text", "text_sha256": code, "sources": origins}
        elif path.parent.as_posix() == "_internal/media-tools":
            if media_hashes.get(path.name) != digest:
                raise ValueError(f"Native file does not match the pinned media kit: {rel}")
            known[rel] = {"kind": "media-kit", "sha256": digest}
        else:
            sources = wheel_sources(path.name, digest)
            if sources:
                known[rel] = {"kind": "installed-wheel-record", "sources": sources}
                continue
            sources = [candidate.relative_to(python_root).as_posix()
                       for candidate in (python_root/path.name, python_root/"DLLs"/path.name)
                       if path.parent.as_posix() == "_internal" and candidate.is_file() and sha256(candidate) == digest]
            if not sources:
                raise ValueError(f"No matching native build input: {rel}")
            known[rel] = {"kind": "python-build-tree", "sha256": digest, "members": sources}
    return known


def archive_native_input_evidence(binaries, python_root, locked, media_hashes):
    """Bind onefile-extracted natives to the same local inputs as onedir."""
    recorded = defaultdict(list)
    for name, version in sorted(locked.items()):
        dist = metadata.distribution(name)
        if dist.version != version:
            raise ValueError(f"Native binary input version differs from lock: {name}")
        for item in dist.files or ():
            checksum = item.hash
            if (item.suffix.lower() not in NATIVE_SUFFIXES or item.is_absolute()
                    or any(part in {"", ".", ".."} or ":" in part or "\\" in part for part in item.parts)
                    or checksum is None or checksum.mode != "sha256"):
                continue
            recorded[item.name.casefold(), checksum.value].append((name, version, item, dist))

    def wheel_sources(filename, digest):
        key = base64.urlsafe_b64encode(bytes.fromhex(digest)).decode("ascii").rstrip("=")
        matches = []
        for name, version, item, dist in recorded[filename.casefold(), key]:
            path = dist.locate_file(item)
            if not path.is_file() or path.stat().st_size != item.size or sha256(path) != digest:
                raise ValueError(f"Installed native file differs from its RECORD: {name}/{item}")
            matches.append({"package": name, "version": version,
                            "member": item.as_posix(), "sha256": digest})
        return matches

    known = {}
    for rel, row in sorted(binaries.items()):
        digest = row["sha256"]
        path = PurePosixPath(rel)
        if path.parts and path.parts[0] == "media-tools":
            if media_hashes.get(path.name) != digest:
                raise ValueError(f"Native file does not match the pinned media kit: {rel}")
            known[rel] = {"kind": "media-kit", "sha256": digest}
            continue
        sources = wheel_sources(path.name, digest)
        if sources:
            known[rel] = {"kind": "installed-wheel-record", "sources": sources}
            continue
        candidates = [candidate.relative_to(python_root).as_posix()
                      for candidate in (python_root/path.name, python_root/"DLLs"/path.name)
                      if candidate.is_file() and sha256(candidate) == digest]
        if not candidates:
            raise ValueError(f"No matching native build input: {rel}")
        known[rel] = {"kind": "python-build-tree", "sha256": digest, "members": candidates}
    return known


def reject_lab_modules(*inventories):
    pattern = re.compile(r"(?:^|[./\\])(?:txn_lab|write_budget)(?:$|[./\\])", re.I)
    for inventory in inventories:
        for name in inventory:
            if pattern.search(name):
                raise ValueError(f"Transaction laboratory found in frozen runtime: {name}")


def matching_frozen_source(source, code):
    if not isinstance(code, CodeType) or code != compile(source, code.co_filename, "exec",
                                                        dont_inherit=True, optimize=0):
        raise ValueError("Frozen Python code does not match the staged source")


def application_sources(project, archive, pyz):
    matches = {}

    def verify(name, source, code):
        try:
            matching_frozen_source(source.read_bytes(), code)
        except ValueError as exc:
            raise ValueError(f"{exc}: {name}") from exc
        matches[name] = f"source/gui/{source.relative_to(project).as_posix()}"

    verify("__main__", project/"xavcui"/"__main__.py", marshal.loads(archive.extract("__main__")))
    if "xavcui" not in pyz.toc:
        raise ValueError("Frozen application package is missing")
    for name in sorted(pyz.toc):
        if not (name == "xavcui" or name.startswith("xavcui.")):
            continue
        parts = name.split(".")
        if not all(part.isidentifier() for part in parts):
            raise ValueError(f"Invalid frozen application module name: {name}")
        base = project.joinpath(*parts)
        candidates = [path for path in (base.with_suffix(".py"), base/"__init__.py") if path.is_file()]
        if len(candidates) != 1:
            raise ValueError(f"Missing or ambiguous staged source for {name}")
        verify(name, candidates[0], pyz.extract(name))
    return matches


def frozen_inventory(frozen, project):
    from PyInstaller.archive.readers import CArchiveReader, PKG_ITEM_PYZ

    binaries = []
    loose = []
    for path in sorted(frozen.rglob("*")):
        info = path.lstat()
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
            raise ValueError(f"Unexpected link in frozen tree: {path}")
        if not stat.S_ISREG(info.st_mode):
            continue
        rel = path.relative_to(frozen).as_posix()
        loose.append(rel)
        if path.suffix.lower() not in NATIVE_SUFFIXES:
            continue
        component = _component(rel)
        imports = _pe_imports(path)
        if path.name.casefold() == "win32ui.pyd" or "mfc140u.dll" in imports["direct"] + imports["delay"]:
            raise ValueError(f"Unwanted optional MFC dependency in the frozen tree: {rel}")
        binaries.append({"path": rel, "component": component, "sha256": sha256(path),
                         "size": path.stat().st_size, "pe_imports": imports})
    exe, = (frozen/row["path"] for row in binaries if "/" not in row["path"])
    pkg = CArchiveReader(str(exe))
    pyz_name, = (name for name, entry in pkg.toc.items() if entry[-1] == PKG_ITEM_PYZ)
    pyz = pkg.open_embedded_archive(pyz_name)
    library = frozen/"_internal"/"base_library.zip"
    with zipfile.ZipFile(library) as archive:
        base_entries = sorted(archive.namelist())
    reject_lab_modules(pkg.toc, pyz.toc, base_entries, loose)
    return {"native_binaries": binaries, "boot_archive_entries": sorted(pkg.toc),
            "frozen_python_entries": sorted(pyz.toc),
            "verified_application_sources": application_sources(project, pkg, pyz),
            "base_library": {"path": library.relative_to(frozen).as_posix(),
                             "size": library.stat().st_size, "sha256": sha256(library),
                             "entries": base_entries}}
