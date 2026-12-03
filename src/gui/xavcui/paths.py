"""Bound filesystem and tool access; no working-directory or PATH tool lookup."""
from __future__ import annotations

import ctypes
import hashlib
import json
import os
import re
import stat
import sys
from pathlib import Path, PureWindowsPath
from functools import lru_cache
from urllib.parse import unquote


def checked_rel(value: str) -> str:
    if not isinstance(value, str) or len(value) > 1024:
        raise ValueError("Invalid relative path")
    if value.startswith("./"):
        value = value[2:]
    parts = value.split("/")
    for part in parts:
        if (not part or part in {".", ".."} or part[-1] in ". "
                or re.search(r'[\x00-\x1f<>:"\\|?*%#]', part)
                or PureWindowsPath(part).is_reserved()):
            raise ValueError("Unsafe path component")
    return "/".join(parts)


def uri(value: str) -> str:
    return checked_rel(unquote(value, errors="strict"))


def is_mxf_main(relative: str, root: str) -> bool:
    parent, _, name = relative.rpartition("/")
    return (parent.casefold() == root.casefold() + "/clip"
            and re.fullmatch(r"c[0-9]{4}\.mxf", name.casefold()) is not None
            and name[1:5] != "0000")


def occupied_clip_numbers(paths, roots):
    prefixes = tuple(root.casefold() + "/" for root in roots)
    used = set()
    for relative in paths:
        path = relative.casefold()
        if match := re.fullmatch(r"c([0-9]{4})(?:[a-z][0-9]{2})?(?:\..+)?", path.rsplit("/", 1)[-1]):
            used.add(int(match[1]))
        for prefix in prefixes:
            if path.startswith(prefix):
                for name in path[len(prefix):].split("/"):
                    if match := re.match(r"c([0-9]{4})(?![0-9])", name):
                        used.add(int(match[1]))
                break
    return used


def is_link(path: Path) -> bool:
    s = path.lstat()
    return stat.S_ISLNK(s.st_mode) or bool(getattr(s, "st_file_attributes", 0) & 0x400)


def volume_path_anchor(path: Path) -> str | None:
    match = (re.match(r"(\\\\\?\\Volume\{[0-9A-Fa-f-]{36}\})(?=\\|$)", str(path))
             if os.name == "nt" else None)
    return match[1] + "\\" if match else None


def ancestors_on_volume(path: Path):
    # Python 3.11 treats \\?\Volume{...} as drive-relative and drops its
    # trailing separator. The bound volume root is checked separately.
    anchor = volume_path_anchor(path)
    return (p for p in (*reversed(path.parents), path)
            if anchor is None or str(p).casefold().startswith(anchor.casefold()))


def real_root(value: str | Path, *, bound_volume=False) -> Path:
    path = Path(value)
    guid = bound_volume and volume_path_anchor(path)
    if (not path.is_absolute() and not guid) or (str(path).startswith("\\\\") and not guid):
        raise ValueError("Choose an absolute local directory")
    if ".." in path.parts:
        raise ValueError("Parent traversal is not permitted")
    for ancestor in ancestors_on_volume(path):
        if is_link(ancestor):
            raise ValueError("Reparse points are not supported")
    if not path.is_dir():
        raise ValueError("Not a directory")
    return path


def under(root: Path, relative: str) -> Path:
    path = root
    for part in checked_rel(relative).split("/"):
        path = path / part
        try:
            if is_link(path):
                raise ValueError("Reparse point in selected path")
        except FileNotFoundError:
            pass
    return path


def limited(path: Path, limit: int) -> bytes:
    with path.open("rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size > limit:
            raise ValueError(f"{path.name}: not a bounded regular file")
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise ValueError("Read size limit exceeded")
    return data


def artifact_version(path: Path, stream=None) -> tuple:
    info = path.lstat() if stream is None else os.fstat(stream.fileno())
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
            or getattr(info, "st_file_attributes", 0) & 0x400):
        raise ValueError("Expected a single-name local artifact")
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def read_local_artifact(path: Path, limit: int) -> bytes:
    before = artifact_version(path)
    size = before[2]
    if not 0 < size <= limit:
        raise ValueError(f"Unexpected artifact size: {path.name}")
    with path.open("rb") as stream:
        if artifact_version(path, stream) != before:
            raise ValueError(f"Artifact changed before open: {path.name}")
        data = stream.read(size + 1)
        if (len(data) != size or artifact_version(path, stream) != before
                or artifact_version(path) != before):
            raise ValueError(f"Artifact changed during inspection: {path.name}")
    return data


def app_data() -> Path:
    # On Windows use the shell's local app-data location, not the launch directory.
    if sys.platform == "win32":
        from win32com.shell import shell, shellcon
        base = Path(shell.SHGetFolderPath(0, shellcon.CSIDL_LOCAL_APPDATA, 0, 0))
    else:
        base = Path.home() / ".local" / "share"
    return under(real_root(base), "XAVCWriter")


def tools() -> tuple[Path, Path]:
    if getattr(sys, "frozen", False):
        directory = Path(sys._MEIPASS) / "media-tools"
    else:
        directory = Path(os.environ.get("XAVC_DEV_MEDIA_TOOLS", r"D:\MultiMediaTools\Bin"))
    if not directory.is_absolute():
        raise ValueError("Media tools directory must be absolute")
    directory = real_root(directory)
    ff, probe = (under(directory, name) for name in ("ffmpeg.exe", "ffprobe.exe"))
    if not (ff.is_file() and probe.is_file()):
        raise FileNotFoundError("FFmpeg and ffprobe are not available in the configured directory")
    if getattr(sys,"frozen",False):
        metadata=json.loads(limited(under(directory,"media-build.json"),16384))
        for executable in (ff,probe):
            expected=metadata["sha256"].get(executable.name)
            info=executable.stat()
            key=(info.st_dev,info.st_ino,info.st_size,info.st_mtime_ns,info.st_ctime_ns)
            if not isinstance(expected,str) or not _matches_binary(executable,key,expected):
                raise ValueError(f"Bundled {executable.name} hash mismatch")
    return ff, probe


@lru_cache(maxsize=8)
def _matches_binary(executable,key,expected):
    with executable.open("rb") as stream:
        i=os.fstat(stream.fileno())
        if key!=(i.st_dev,i.st_ino,i.st_size,i.st_mtime_ns,i.st_ctime_ns):
            return False
        return hashlib.file_digest(stream,"sha256").hexdigest()==expected


def volume_id(path: Path) -> tuple:
    if os.name != "nt":
        return (path.stat().st_dev,)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    mount, name, serial = ctypes.create_unicode_buffer(32768), ctypes.create_unicode_buffer(64), ctypes.c_uint32()
    if not kernel.GetVolumePathNameW(str(path), mount, len(mount)):
        raise ctypes.WinError(ctypes.get_last_error())
    if not kernel.GetVolumeNameForVolumeMountPointW(mount.value, name, len(name)):
        raise ctypes.WinError(ctypes.get_last_error())
    if not kernel.GetVolumeInformationW(mount.value, None, 0, ctypes.byref(serial), None, None, None, 0):
        raise ctypes.WinError(ctypes.get_last_error())
    return name.value, serial.value
