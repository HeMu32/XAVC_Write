"""Read-only identity measurements for the disposable Windows file fixture."""
from __future__ import annotations

from contextlib import contextmanager
import ctypes
from ctypes import wintypes
import hashlib
import msvcrt
import os
import stat

import ntsecuritycon
import win32con
import win32file

from xavcui.paths import real_root, under


MAX_PAYLOAD = 64 * 1024
FILE_ID_INFO_CLASS = 18


class _LegacyFileInfo(ctypes.Structure):
    _fields_ = [
        ("attributes", wintypes.DWORD),
        ("creation", wintypes.FILETIME),
        ("access", wintypes.FILETIME),
        ("write", wintypes.FILETIME),
        ("volume_serial", wintypes.DWORD),
        ("size_high", wintypes.DWORD),
        ("size_low", wintypes.DWORD),
        ("links", wintypes.DWORD),
        ("index_high", wintypes.DWORD),
        ("index_low", wintypes.DWORD),
    ]


class _ExtendedFileId(ctypes.Structure):
    _fields_ = [("volume_serial", ctypes.c_uint64), ("identifier", ctypes.c_ubyte * 16)]


_KERNEL = ctypes.WinDLL("kernel32", use_last_error=True)
_LEGACY = _KERNEL.GetFileInformationByHandle
_LEGACY.argtypes = (wintypes.HANDLE, ctypes.POINTER(_LegacyFileInfo))
_LEGACY.restype = wintypes.BOOL
_EXTENDED = _KERNEL.GetFileInformationByHandleEx
_EXTENDED.argtypes = (wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD)
_EXTENDED.restype = wintypes.BOOL


def _observe_native_ids(handle, size):
    legacy = _LegacyFileInfo()
    ctypes.set_last_error(0)
    if _LEGACY(handle, ctypes.byref(legacy)):
        if legacy.attributes & (win32con.FILE_ATTRIBUTE_REPARSE_POINT | win32con.FILE_ATTRIBUTE_DIRECTORY):
            raise ValueError("Native handle attributes are not those of an ordinary file")
        if legacy.links > 1 or (legacy.size_high << 32 | legacy.size_low) != size:
            raise ValueError("File has additional names or an inconsistent size")
        index = legacy.index_high << 32 | legacy.index_low
        legacy_result = {"status": "ok" if index and legacy.volume_serial else "unavailable",
                         "volume_serial": legacy.volume_serial, "file_index": f"{index:016x}"}
    else:
        legacy_result = {"status": "unavailable", "winerror": ctypes.get_last_error()}

    extended = _ExtendedFileId()
    ctypes.set_last_error(0)
    if _EXTENDED(handle, FILE_ID_INFO_CLASS, ctypes.byref(extended), ctypes.sizeof(extended)):
        extended_result = {"status": "ok" if extended.volume_serial and any(extended.identifier)
                           else "unavailable",
                           "volume_serial": extended.volume_serial,
                           "file_id": bytes(extended.identifier).hex()}
    else:
        extended_result = {"status": "unavailable", "winerror": ctypes.get_last_error()}
    return {"legacy": legacy_result, "file_id_info": extended_result}


def _attributes(info):
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


def _python_identity(info):
    return {"status": "ok" if info.st_dev and info.st_ino else "unavailable",
            "device": info.st_dev, "inode": info.st_ino}


def _open_read(path, *, attributes_only):
    return win32file.CreateFile(
        str(path), ntsecuritycon.FILE_READ_ATTRIBUTES if attributes_only else win32con.GENERIC_READ,
        win32con.FILE_SHARE_READ | win32con.FILE_SHARE_WRITE | win32con.FILE_SHARE_DELETE,
        None, win32con.OPEN_EXISTING, win32file.FILE_FLAG_OPEN_REPARSE_POINT, None,
    )


def observe_attributes(path):
    """Read identifiers only; never request data access or read file bytes."""
    path = under(real_root(path.parent), path.name)
    first = path.stat(follow_symlinks=False)
    if not stat.S_ISREG(first.st_mode) or first.st_nlink > 1:
        raise ValueError("Expected a single-name regular file")
    handle = _open_read(path, attributes_only=True)
    try:
        if win32file.GetFileType(handle) != win32file.FILE_TYPE_DISK:
            raise ValueError("Expected a disk file")
        native = _observe_native_ids(int(handle), first.st_size)
    finally:
        handle.Close()
    if _attributes(first) != _attributes(path.stat(follow_symlinks=False)):
        raise ValueError("Path changed during observation")
    return {"python_path": _python_identity(first), **native, "bytes": first.st_size}


@contextmanager
def open_sample(path):
    path = under(real_root(path.parent), path.name)
    handle = _open_read(path, attributes_only=False)
    try:
        fd = msvcrt.open_osfhandle(int(handle), os.O_RDONLY | os.O_BINARY)
    except Exception:
        handle.Close()
        raise
    handle.Detach()  # The descriptor owns the only handle from this point.
    try:
        stream = os.fdopen(fd, "rb")
    except Exception:
        os.close(fd)
        raise
    with stream:
        yield stream


def observe_handle(stream):
    """Query all handle-based APIs and hash bytes on the same read handle."""
    fd = stream.fileno()
    handle = msvcrt.get_osfhandle(fd)
    first = os.fstat(fd)
    if (win32file.GetFileType(handle) != win32file.FILE_TYPE_DISK
            or not stat.S_ISREG(first.st_mode) or not 0 <= first.st_size <= MAX_PAYLOAD
            or first.st_file_attributes & win32con.FILE_ATTRIBUTE_REPARSE_POINT):
        raise ValueError("Expected a bounded regular file in the synthetic fixture")
    if first.st_nlink > 1:
        raise ValueError("Fixture has additional names")

    native = _observe_native_ids(handle, first.st_size)

    stream.seek(0)
    data = stream.read(MAX_PAYLOAD + 1)
    if len(data) != first.st_size or _attributes(first) != _attributes(os.fstat(fd)):
        raise ValueError("Fixture contents changed during observation")
    return {"python_handle": _python_identity(first), **native,
            "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def observe_path(path):
    """Capture an independent name lookup as well as the handle-based views."""
    path = under(real_root(path.parent), path.name)
    try:
        first = path.stat(follow_symlinks=False)
    except FileNotFoundError:
        return None
    with open_sample(path) as stream:
        result = observe_handle(stream)
    if _attributes(first) != _attributes(path.stat(follow_symlinks=False)):
        raise ValueError("Fixture path changed during observation")
    result["python_path"] = _python_identity(first)
    return result
