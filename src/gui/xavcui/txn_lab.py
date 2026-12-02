"""Phase B file experiment. Neither writer nor reader accepts a destination."""

import ctypes
import errno
import hashlib
import json
import os
import re
import stat
import sys
import threading
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from .write_budget import host_backup_budget, target_budget


MEDIA = ("MP4", "NRT", "JPG")
CATALOGS = ("MEDIAPRO", "DATABASE")
ORDER = MEDIA + CATALOGS
NAMES = dict(zip(ORDER, ("clip.mp4", "clip.xml", "thumb.jpg", "MEDIAPRO.XML", "DATABASE.BIN")))
OLD = {key: f"synthetic old {key}\n".encode() for key in CATALOGS}
NEW = {key: f"synthetic new {key}\n".encode() for key in ORDER}
ORIGINAL, COMMITTED, UNKNOWN = "original", "committed", "unknown/conflict"
_MODEL, _NTFS = "two-renames", "ntfs-replacefilew"
_PREFIX = "xavc-txn-"
_RECEIPT = "host/recovery.json"
_WRITER_LOCK = "host/writer.lock"
_ATTEMPT = "host/attempt"
_RECEIPT_LIMIT = 4096
_EVIDENCE_LIMIT = 16 * 1024
_JOURNAL_LINE_LIMIT = 4096
_JOURNAL_LIMIT = 24 * _JOURNAL_LINE_LIMIT
_TARGET_DIRECTORY_CLUSTERS = 4
_HOST_DIRECTORY_CLUSTERS = 2


@dataclass(frozen=True)
class Fault:
    step: str
    point: str
    kind: str


@dataclass(frozen=True)
class RecoveryTicket:
    fixture: str
    receipt_sha256: str


def _validate(fault, replacement):
    if replacement not in (_MODEL, _NTFS):
        raise ValueError("unknown laboratory replacement mode")
    if fault is None:
        return
    if type(fault) is not Fault or any(type(v) is not str for v in
                                       (fault.step, fault.point, fault.kind)):
        raise ValueError("expected a laboratory fault")
    points = ({"before", "intent", "created", "written", "done"} if fault.step in ORDER else
              {"before", "intent", "removed", "done"} if fault.step in
              {f"clean:{k}" for k in CATALOGS} else set())
    if fault.step in CATALOGS:
        points |= {"staged"} | ({"backed-up"} if replacement == _MODEL else {"native_ready", "native_returned"})
    if fault.point not in points:
        raise ValueError("unknown checkpoint")
    if fault.kind in {"crash", "swap", "unplug", "full"}:
        return
    if fault.kind == "short" and fault.step in ORDER and fault.point == "intent":
        return
    if (replacement == _NTFS and fault.kind == "deny_delete_sharing"
            and fault.step in CATALOGS and fault.point == "staged"):
        return
    if (replacement == _MODEL and fault.kind in {"1175", "1176", "1177"} and fault.step in CATALOGS
            and fault.point in {"staged", "backed-up", "written"}):
        return
    raise ValueError("unsupported fault at this checkpoint")


class _Stop(Exception):
    pass


class _Crash(Exception):
    pass


class _JournalError(_Stop):
    pass


class _AdmissionError(_Stop):
    pass


def _id(info):
    if not info.st_ino:
        raise _Stop("no stable file identity")
    return [info.st_dev, info.st_ino]


def _plain(path, directory):
    info = path.lstat()
    if (getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            or not (stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode))
            or (not directory and info.st_nlink != 1)):
        raise _Stop("link, special file or wrong object type")
    return info


def _verify_open_file(info):
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise _Stop("readback handle is not a private regular file")


def _base():
    # No gettempdir(): it probes writable directories from the environment.
    if os.name == "nt":
        buf = ctypes.create_unicode_buffer(32768)
        size = ctypes.windll.kernel32.GetSystemWindowsDirectoryW(buf, len(buf))
        if not 0 < size < len(buf):
            raise _Stop("unknown OS installation directory")
        base = Path(buf.value) / "Temp"
        if len(base.drive) != 2 or not base.is_absolute():
            raise _Stop("nonlocal OS installation")
    else:
        base = Path("/tmp")
    for parent in (*reversed(base.parents), base):
        _plain(parent, True)
    if base.resolve(strict=True) != base or base.stat().st_dev != base.parent.stat().st_dev:
        raise _Stop("redirected temporary directory")
    return base


def _ntfs_identity(path):
    if os.name != "nt":
        raise _Stop("native replacement laboratory is Windows-only")
    from ctypes import wintypes
    from .paths import volume_id

    identity = volume_id(path)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    read_volume = kernel.GetVolumeInformationW
    read_volume.argtypes = [wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.DWORD,
                            wintypes.LPDWORD, wintypes.LPDWORD, wintypes.LPDWORD,
                            wintypes.LPWSTR, wintypes.DWORD]
    read_volume.restype = wintypes.BOOL
    system = ctypes.create_unicode_buffer(64)
    serial = wintypes.DWORD()
    if not read_volume(identity[0], None, 0, ctypes.byref(serial), None, None, system, len(system)):
        raise ctypes.WinError(ctypes.get_last_error())
    if system.value.casefold() != "ntfs" or serial.value != identity[1]:
        raise _Stop("native replacement laboratory requires the OS NTFS volume")
    return identity


def _ntfs_capacity(path, expected_identity):
    from ctypes import wintypes

    if _ntfs_identity(path) != expected_identity:
        raise _Stop("cannot measure capacity on an unbound volume")
    volume = expected_identity[0]
    if not volume.startswith("\\\\?\\Volume{") or not volume.endswith("}\\"):
        raise _Stop("capacity measurement requires the pinned volume GUID path")
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    geometry = kernel.GetDiskFreeSpaceW
    geometry.argtypes = [wintypes.LPCWSTR] + [wintypes.LPDWORD]*4
    geometry.restype = wintypes.BOOL
    sectors, sector_size, free_clusters, total_clusters = (wintypes.DWORD() for _ in range(4))
    ctypes.set_last_error(0)
    if not geometry(volume, ctypes.byref(sectors), ctypes.byref(sector_size),
                    ctypes.byref(free_clusters), ctypes.byref(total_clusters)):
        raise ctypes.WinError(ctypes.get_last_error())
    cluster = sectors.value * sector_size.value
    if (sector_size.value < 512 or sector_size.value & (sector_size.value - 1)
            or not 512 <= cluster <= 32 << 20 or cluster & (cluster - 1)):
        raise _Stop("invalid measured allocation geometry")

    free_space = kernel.GetDiskFreeSpaceExW
    count_type = ctypes.c_ulonglong
    free_space.argtypes = [wintypes.LPCWSTR] + [ctypes.POINTER(count_type)]*3
    free_space.restype = wintypes.BOOL
    available = count_type()
    ctypes.set_last_error(0)
    if not free_space(volume, ctypes.byref(available), None, None):
        raise ctypes.WinError(ctypes.get_last_error())
    if _ntfs_identity(path) != expected_identity:
        raise _Stop("volume changed during capacity measurement")
    return cluster, available.value


_DIRS = ("host", "fixture", "alternate", "fixture/work")
_FILES = frozenset(
    ["host/events", _RECEIPT, _WRITER_LOCK, _ATTEMPT, "fixture/session", "alternate/session"]
    + [f"fixture/{name}" for name in NAMES.values()]
    + [f"fixture/work/{key}.{suffix}" for key in CATALOGS for suffix in ("stage", "bak")]
    + [f"host/{key}.old" for key in CATALOGS]
)


class _ReadFiles:
    """Read-only names within a validated fixture; no writer or cleanup methods."""

    def __init__(self, root, dirs):
        self.root, self.dirs = root, dirs

    def path(self, name):
        if type(name) is not str or name not in _FILES:
            raise _Stop("not a fixture object")
        p = self.root / name
        for parent in reversed(p.parents):
            info = _plain(parent, True)
            if parent.is_relative_to(self.root) and _id(info) != self.dirs.get(parent):
                raise _Stop("fixture directory replaced")
        try:
            _plain(p, False)
        except FileNotFoundError:
            pass
        if not p.resolve().is_relative_to(self.root):
            raise _Stop("outside fixture")
        return p

    def signature(self, name):
        p = self.path(name)
        try:
            with p.open("rb") as src:
                info = os.fstat(src.fileno())
                _verify_open_file(info)
                if info.st_size > _EVIDENCE_LIMIT:
                    raise _Stop("oversize synthetic file evidence")
                data = src.read(_EVIDENCE_LIMIT + 1)
                if len(data) != info.st_size:
                    raise _Stop("synthetic file changed during readback")
                return {"id": _id(info), "sha256": _hash(data)}
        except FileNotFoundError:
            return None


class _Files(_ReadFiles):
    """Write only to newly created, fixed names; there is no adoption constructor."""

    def __init__(self, replacement):
        self.base = _base()
        self.ntfs = _ntfs_identity(self.base) if replacement == _NTFS else None
        root = self.base / (_PREFIX + uuid.uuid4().hex)
        root.mkdir()
        identity = _id(_plain(root, True))
        if root.parent != self.base or root.resolve(strict=True) != root:
            raise _Stop("new fixture did not resolve within the OS temporary directory")
        if self.ntfs is not None and _ntfs_identity(root) != self.ntfs:
            root.rmdir()
            raise _Stop("new fixture is not on the bound NTFS volume")
        super().__init__(root, {root: identity})
        for name in _DIRS:
            p = self.root / name
            p.mkdir()
            self.dirs[p] = _id(_plain(p, True))

    def write(self, name, data, *, short=False):
        with self.path(name).open("xb", buffering=0) as out:
            count = out.write(data[:len(data)//2] if short else data)
            os.fsync(out.fileno())
            if count != len(data):
                raise _Stop("short write")

    def capacity(self):
        if self.ntfs is None or _id(_plain(self.root, True)) != self.dirs[self.root]:
            raise _Stop("capacity check requires the pinned NTFS fixture")
        return _ntfs_capacity(self.root, self.ntfs)

    @contextmanager
    def writer_lock(self, lock_id):
        try:
            stream = self.path(_WRITER_LOCK).open("r+b", buffering=0)
        except (OSError, _Stop) as exc:
            raise _AdmissionError(f"cannot open the pinned writer lock: {exc}") from exc
        with stream:
            try:
                info = os.fstat(stream.fileno())
                _verify_open_file(info)
                if _id(info) != lock_id:
                    raise _Stop("foreign writer lock")
            except (OSError, _Stop) as exc:
                raise _AdmissionError(str(exc)) from exc
            try:
                _file_lock(stream, acquire=True)
            except OSError as exc:
                raise _AdmissionError(f"cannot acquire the writer lock: {exc}") from exc
            try:
                yield
            finally:
                _file_lock(stream, acquire=False)

    def move(self, source, destination):
        src, dst = self.path(source), self.path(destination)
        if dst.exists():
            raise _Stop("occupied destination")
        src.rename(dst)  # Two observable moves in a private fixture, NOT ReplaceFileW.

    def native_replace_catalog(self, key, original, owned_stage, *, deny_delete, before_call):
        if self.ntfs is None or key not in CATALOGS:
            raise _Stop("not a native fixture catalog")
        names = _names(key)
        target, stage, backup = (self.path(name) for name in names)
        if any(_ntfs_identity(path) != self.ntfs
               for path in {self.root, target.parent, stage.parent, backup.parent}):
            raise _Stop("catalog paths are not on the bound NTFS volume")
        if ([self.signature(name) for name in names[:2]] != [original, owned_stage]
                or any(sig["id"][0] != self.ntfs[1] for sig in (original, owned_stage))):
            raise _Stop("unexpected target or stage before ReplaceFileW")
        try:
            backup.lstat()
        except FileNotFoundError:
            pass
        else:
            raise _Stop("occupied backup before ReplaceFileW")

        from ctypes import wintypes

        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        api = kernel.ReplaceFileW
        api.argtypes = [wintypes.LPCWSTR]*3 + [wintypes.DWORD, wintypes.LPVOID, wintypes.LPVOID]
        api.restype = wintypes.BOOL
        held = None
        if deny_delete:
            create = kernel.CreateFileW
            create.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                               wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
            create.restype = wintypes.HANDLE
            close = kernel.CloseHandle
            close.argtypes = [wintypes.HANDLE]
            close.restype = wintypes.BOOL
            # GENERIC_READ, FILE_SHARE_READ, OPEN_EXISTING; exercise a sharing violation.
            held = create(str(target), 0x80000000, 1, None, 3, 0, None)
            if held == ctypes.c_void_p(-1).value:
                raise ctypes.WinError(ctypes.get_last_error())
        try:
            before_call()
            sys.audit("xavc.ntfs_lab.replacefile", str(target), str(stage), str(backup))
            ctypes.set_last_error(0)
            ok = bool(api(str(target), str(stage), str(backup), 0, None, None))
            error = 0 if ok else ctypes.get_last_error()
            return ok, error
        finally:
            if held is not None and not close(held):
                raise ctypes.WinError(ctypes.get_last_error())

    def close(self):
        # Fixture disposal, not transaction recovery. Never walk unknown subtrees.
        for name in sorted(_FILES):
            self.path(name).unlink(missing_ok=True)
        for name in reversed(_DIRS):
            (self.root / name).rmdir()
        self.root.rmdir()


def _names(key):
    target = f"fixture/{NAMES[key]}"
    if key in CATALOGS:
        return target, f"fixture/work/{key}.stage", f"fixture/work/{key}.bak"
    return target, None, None


def _file_lock(stream, *, acquire):
    if os.name == "nt":
        import msvcrt
        stream.seek(0)
        msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK if acquire else msvcrt.LK_UNLCK, 1)
    else:
        import fcntl
        mode = fcntl.LOCK_EX | fcntl.LOCK_NB if acquire else fcntl.LOCK_UN
        fcntl.flock(stream.fileno(), mode)


def _hash(data):
    return hashlib.sha256(data).hexdigest()


def _unique_fields(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate journal field")
        result[key] = value
    return result


def _valid_signature(signature, digest):
    return (isinstance(signature, dict) and set(signature) == {"id", "sha256"}
            and signature["sha256"] == digest and _valid_id(signature["id"]))


def _valid_id(value):
    return (isinstance(value, list) and len(value) == 2 and
            all(type(v) is int and 0 <= v < 1 << 128 for v in value) and value[1] != 0)


def _bound(fs, active, binding):
    return active in {"fixture", "alternate"} and fs.signature(f"{active}/session") == binding


def _observe(fs, key, *, inspecting=False):
    evidence = {}
    for role, name in zip(("target", "stage", "backup"), _names(key)):
        if name:
            try:
                evidence[role] = fs.signature(name)
            except (OSError, _Stop) as exc:
                if not inspecting:
                    raise
                evidence[role] = {"error": str(exc)}
    return evidence


def _expected_done(key, signature, before):
    observed = {"target": signature}
    if key in CATALOGS:
        observed.update(stage=None, backup=before[key])
    return observed


class _Trial:
    def __init__(self, files, fault, replacement):
        self.fs, self.fault, self.replacement = files, fault, replacement
        self.job = uuid.uuid4().hex
        self.active = "fixture"
        self.started = False
        self.checkpoint = None
        self.journal_committed = 0
        self.journal_write_error = None
        self._lock_owner = None
        self.capacity_checks = []
        self.host_headroom = 0
        self.host_cluster = None
        if self.fs.ntfs is not None:
            measured = self.fs.capacity()
            self.host_cluster = measured[0]
            copies, self.host_headroom = host_backup_budget(
                tuple(len(OLD[key]) for key in CATALOGS), self.host_cluster,
                directory_clusters=_HOST_DIRECTORY_CLUSTERS,
                control_sizes=(_JOURNAL_LIMIT, _RECEIPT_LIMIT, len(self.job), len(self.job)))
            self._record_capacity("host-preflight", measured, self.host_cluster, sum(copies) + self.host_headroom)
        self.fs.write("fixture/session", self.job.encode())
        self.fs.write("alternate/session", uuid.uuid4().hex.encode())
        self.binding = self.verified_signature("fixture/session", self.job.encode())
        self.before, self.host_backups = {}, {}
        for key in ORDER:
            target, _, _ = _names(key)
            if key in CATALOGS:
                self.fs.write(target, OLD[key])
                if self.fs.ntfs is not None:
                    pending = sum(copies[CATALOGS.index(key):]) + self.host_headroom
                    self._record_capacity(f"host-backup:{key}", self.fs.capacity(), self.host_cluster, pending)
                self.fs.write(f"host/{key}.old", OLD[key])
                self.host_backups[key] = self.verified_signature(f"host/{key}.old", OLD[key])
                self.before[key] = self.verified_signature(target, OLD[key])
            elif self.fs.signature(target) is None:
                self.before[key] = None
            else:
                raise _Stop("unexpected media during fixture setup")
        self.fs.write("host/events", b"")
        self.log_id = self.verified_signature("host/events", b"")["id"]
        self.fs.write(_WRITER_LOCK, self.job.encode())
        self.lock_id = self.verified_signature(_WRITER_LOCK, self.job.encode())["id"]
        with self._hold_writer():
            if self.fs.signature(_ATTEMPT) is not None:
                raise _AdmissionError("attempt marker already exists during fixture setup")
            self.log("plan", **self.plan_fields())
            self.ticket = self._seal_receipt()

    @contextmanager
    def _hold_writer(self):
        with self.fs.writer_lock(self.lock_id):
            self._lock_owner = os.getpid(), threading.get_ident()
            try:
                yield
            finally:
                self._lock_owner = None

    def _seal_receipt(self):
        fixture = self.fs.root.name.removeprefix(_PREFIX)
        record = {"schema": 1, "fixture": fixture, "job": self.job, "journal_id": self.log_id,
                  "directories": {p.relative_to(self.fs.root).as_posix(): v for p, v in self.fs.dirs.items()},
                  "ntfs": self.fs.ntfs, "plan": self.plan_fields()}
        data = json.dumps(record, sort_keys=True, separators=(",", ":")).encode("ascii")
        if len(data) > _RECEIPT_LIMIT:
            raise _Stop("recovery receipt exceeds its read bound")
        self.fs.write(_RECEIPT, data)
        self.verified_signature(_RECEIPT, data)
        return RecoveryTicket(fixture, _hash(data))

    def plan_fields(self):
        return dict(before=self.before, after={k: _hash(NEW[k]) for k in ORDER},
                    binding=self.binding, host_backups=self.host_backups,
                    replacement=self.replacement, writer_lock_id=self.lock_id)

    def verified_signature(self, name, data):
        signature = self.fs.signature(name)
        if not _valid_signature(signature, _hash(data)):
            raise _Stop(f"file readback mismatch: {name}")
        return signature

    def log(self, event, **fields):
        if self.journal_write_error is not None:
            raise _JournalError(self.journal_write_error)
        if self._lock_owner != (os.getpid(), threading.get_ident()):
            raise _AdmissionError("cannot append without the writer lock")
        row = {"job": self.job, "event": event, **fields}
        line = json.dumps(row, sort_keys=True).encode() + b"\n"
        try:
            if len(line) > _JOURNAL_LINE_LIMIT:
                raise _Stop("oversize journal record")
            with self.fs.path("host/events").open("r+b", buffering=0) as out:
                if _id(os.fstat(out.fileno())) != self.log_id:
                    raise _Stop("host journal changed")
                out.seek(0, os.SEEK_END)
                if out.tell() + len(line) > _JOURNAL_LIMIT:
                    raise _Stop("journal would exceed its space allowance")
                if out.write(line) != len(line):
                    raise _Stop("short journal write")
                os.fsync(out.fileno())
        except (OSError, _Stop) as exc:
            self.journal_write_error = str(exc)
            raise _JournalError(self.journal_write_error) from exc
        self.journal_committed += 1

    def bound(self):
        return _bound(self.fs, self.active, self.binding)

    def check(self):
        if not self.bound():
            raise _Stop("fixture unavailable or swapped")

    def point(self, step, point):
        self.checkpoint = (step, point)
        f = self.fault
        if f is not None and (step, point) == (f.step, f.point):
            if f.kind == "crash":
                raise _Crash()
            if f.kind in {"unplug", "swap"}:
                self.active = None if f.kind == "unplug" else "alternate"
            elif f.kind == "full":
                raise OSError(errno.ENOSPC, "injected full disk")
            elif f.kind not in {"short", "deny_delete_sharing"}:
                raise _Stop(f"simulated ReplaceFileW {f.kind}")
        self.check()

    def observe(self, key, *, inspecting=False):
        return _observe(self.fs, key, inspecting=inspecting)

    def _record_capacity(self, phase, sample, expected_cluster, required):
        cluster, available = sample
        self.capacity_checks.append(dict(phase=phase, cluster=cluster,
                                         available=available, required=required))
        if cluster != expected_cluster or type(cluster) is not int:
            raise _Stop("allocation geometry changed")
        if type(available) is not int or available < required:
            raise _Stop(f"insufficient caller-available space at {phase}: need {required}, have {available}")

    def _preflight_budget(self):
        if self.fs.ntfs is None:
            return None
        measured = self.fs.capacity()
        budget = target_budget(tuple(len(NEW[k]) for k in MEDIA), tuple(len(NEW[k]) for k in CATALOGS),
                               tuple(len(OLD[k]) for k in CATALOGS), self.host_cluster,
                               directory_clusters=_TARGET_DIRECTORY_CLUSTERS)
        self._record_capacity("target-preflight", measured, budget.cluster, budget.remaining() + self.host_headroom)
        return budget

    def _claim(self):
        try:
            self.check()
            if self.fs.signature(_ATTEMPT) is not None:
                raise _Stop("fixture was already claimed; no replay")
            receipt = self.fs.signature(_RECEIPT)
            if not _valid_signature(receipt, self.ticket.receipt_sha256):
                raise _Stop("recovery receipt unavailable or changed")
            events, _, error = self.reader()._read_journal()
            if error or len(events) != 1:
                raise _Stop("journal is not an unused plan")
            budget = self._preflight_budget()
            self.fs.write(_ATTEMPT, self.job.encode())
            self.verified_signature(_ATTEMPT, self.job.encode())
            return budget
        except (OSError, ValueError, _Stop) as exc:
            raise _AdmissionError(str(exc)) from exc

    def execute(self, *, report_failure=False):
        if self.started:
            raise _AdmissionError("one attempt per fixture")
        with self._hold_writer():
            budget = self._claim()
            self.started = True
            try:
                self._execute_claimed(budget)
            except _JournalError:
                raise
            except (OSError, _Stop) as exc:
                if report_failure:
                    self.log("stopped", reason=str(exc), checkpoint=self.checkpoint)
                raise

    def _execute_claimed(self, budget):
        completed = {}
        media_done = stages_done = replacements_done = 0

        def check_space(phase):
            if budget is not None:
                pending = budget.remaining(media_done, stages_done, replacements_done)
                # Both sides share the same OS volume in this lab; do not offer
                # the same free bytes to the host control files and target files.
                self._record_capacity(phase, self.fs.capacity(), budget.cluster, pending + self.host_headroom)

        def ready_for_native_call(key):
            self.point(key, "native_ready")
            check_space(f"replace:{key}")

        for key in ORDER:
            self.point(key, "before")
            for k in ORDER:
                if self.fs.signature(_names(k)[0]) != completed.get(k, self.before[k]):
                    raise _Stop("unexpected target before step")
            target, stage, backup = _names(key)
            if stage and (self.fs.signature(stage) or self.fs.signature(backup)):
                raise _Stop("occupied work name")
            check_space(f"intent:{key}")
            self.log("intent", step=key, target=target, stage=stage, backup=backup,
                     before=self.before[key], after=_hash(NEW[key]), binding=self.binding)
            self.point(key, "intent")
            check_space(f"create:{key}")
            short = self.fault == Fault(key, "intent", "short")
            self.fs.write(stage or target, NEW[key], short=short)
            self.point(key, "created")
            sig = self.verified_signature(stage or target, NEW[key])
            if stage:
                stages_done += 1
            else:
                media_done += 1
            self.log("owned", step=key, signature=sig)
            if stage:
                self.point(key, "staged")
                if self.replacement == _NTFS:
                    ok, error = self.fs.native_replace_catalog(
                        key, self.before[key], sig,
                        deny_delete=self.fault == Fault(key, "staged", "deny_delete_sharing"),
                        before_call=lambda: ready_for_native_call(key))
                    self.point(key, "native_returned")
                    self.log("native_replace", step=key, api="ReplaceFileW", flags=0, ok=ok, winerror=error)
                    if not ok:
                        raise _Stop(f"ReplaceFileW failed (Win32 error {error})")
                else:
                    self.fs.move(target, backup)
                    self.point(key, "backed-up")
                    self.fs.move(stage, target)
            self.point(key, "written")
            observed = self.observe(key)
            if observed != _expected_done(key, sig, self.before):
                raise _Stop("target or work-file readback mismatch")
            if stage:
                replacements_done += 1
            completed[key] = sig
            self.log("done", step=key, observed=observed)
            self.point(key, "done")

        for key in ORDER:
            if self.fs.signature(_names(key)[0]) != completed[key]:
                raise _Stop("final readback mismatch")
        for key in CATALOGS:
            step = "clean:" + key
            _, stage, backup = _names(key)
            self.point(step, "before")
            check_space(f"{step}:before-intent")
            self.log("intent", step=step, target=backup, before=self.before[key],
                     after=None, binding=self.binding)
            self.point(step, "intent")
            if (self.fs.signature(backup) != self.before[key] or self.fs.signature(stage)
                    or self.fs.signature(f"host/{key}.old") != self.host_backups[key]):
                raise _Stop("cleanup ownership or backup mismatch")
            check_space(f"{step}:before-removal")
            self.fs.path(backup).unlink()
            self.point(step, "removed")
            if self.fs.signature(backup) is not None:
                raise _Stop("backup still present")
            self.log("done", step=step)
            self.point(step, "done")
        check_space("terminal:before-success")
        self.log("success")

    def reader(self):
        return _Reader(self.fs, self.job, self.plan_fields(), self.log_id, self.active,
                       journal_write_error=self.journal_write_error,
                       journal_committed=self.journal_committed)

    def inspect(self):
        return self.reader().inspect()


class _Reader:
    def __init__(self, files, job, plan, log_id, active, *, journal_write_error=None, journal_committed=0):
        self.fs, self.job, self.plan, self.log_id, self.active = files, job, plan, log_id, active
        self.replacement = plan["replacement"]
        self.journal_write_error, self.journal_committed = journal_write_error, journal_committed

    def _read_journal(self):
        """Accept only the valid prefix of the exact, fixed laboratory protocol."""
        def row(event, **fields):
            return {"job": self.job, "event": event, **fields}

        def expected_rows():
            yield row("plan", **self.plan)
            for key in ORDER:
                target, stage, backup = _names(key)
                digest = self.plan["after"][key]
                yield row("intent", step=key, target=target, stage=stage, backup=backup,
                          before=self.plan["before"][key], after=digest, binding=self.plan["binding"])
                yield row("owned", step=key, signature=None)
                if stage and self.replacement == _NTFS:
                    yield row("native_replace", step=key, api="ReplaceFileW", flags=0, ok=None, winerror=None)
                yield row("done", step=key, observed=_expected_done(key, owned[key], self.plan["before"]))
            for key in CATALOGS:
                step = "clean:" + key
                yield row("intent", step=step, target=_names(key)[2], before=self.plan["before"][key],
                          after=None, binding=self.plan["binding"])
                yield row("done", step=step)
            yield row("success")

        events, owned = [], {}
        expected = expected_rows()
        stopped = False
        must_stop = False
        try:
            with self.fs.path("host/events").open("rb") as src:
                info = os.fstat(src.fileno())
                _verify_open_file(info)
                if _id(info) != self.log_id:
                    raise ValueError("foreign journal")
                while line := src.readline(_JOURNAL_LINE_LIMIT + 1):
                    # The live writer may know a complete-looking line did not flush.
                    if self.journal_write_error is not None and len(events) >= self.journal_committed:
                        break
                    if len(line) > _JOURNAL_LINE_LIMIT or not line.endswith(b"\n"):
                        raise ValueError("incomplete or oversize journal record")
                    actual = json.loads(line, object_pairs_hook=_unique_fields)
                    if not isinstance(actual, dict):
                        raise ValueError("non-object journal record")
                    if stopped:
                        raise ValueError("record after terminal event")
                    want = next(expected, None)
                    if (events and want is not None and actual.get("event") == "stopped"
                            and actual == row("stopped", reason=actual.get("reason"),
                                              checkpoint=actual.get("checkpoint"))
                            and isinstance(actual["reason"], str) and
                            (actual["checkpoint"] is None or (
                                isinstance(actual["checkpoint"], list)
                                and len(actual["checkpoint"]) == 2
                                and all(isinstance(v, str) for v in actual["checkpoint"])))):
                        stopped = True
                    elif must_stop:
                        raise ValueError("expected a stop after failed native replacement")
                    elif want is not None and want["event"] == "owned":
                        sig = actual.get("signature")
                        key = want["step"]
                        if (actual != row("owned", step=key, signature=sig)
                                or not _valid_signature(sig, self.plan["after"][key])):
                            raise ValueError("invalid ownership event")
                        owned[key] = sig
                    elif want is not None and want["event"] == "native_replace":
                        ok, code = actual.get("ok"), actual.get("winerror")
                        if (actual != {**want, "ok": ok, "winerror": code}
                                or type(actual["flags"]) is not int or type(ok) is not bool
                                or type(code) is not int or not 0 <= code <= 0xFFFFFFFF
                                or ok != (code == 0)):
                            raise ValueError("invalid native replacement result")
                        must_stop = not ok
                    elif actual != want:
                        raise ValueError("unexpected journal record or order")
                    events.append(actual)
        except (OSError, ValueError, RecursionError, _Stop) as exc:
            return events, owned, str(exc)
        if self.journal_write_error is not None:
            return events, owned, self.journal_write_error
        return events, owned, None if events else "missing plan"

    def inspect(self):
        """Reopen the local log and all bound names. No repair, resume or cleanup."""
        events, owned, journal_error = self._read_journal()
        plan = events[0] if events else None
        states, evidence, residues = {}, {}, {}
        host_backups = {}
        for key in CATALOGS:
            try:
                intact = (plan is not None and self.fs.signature(f"host/{key}.old")
                          == plan["host_backups"][key])
            except (OSError, _Stop):
                intact = False
            host_backups[key] = "expected" if intact else UNKNOWN
        try:
            bound = _bound(self.fs, self.active, self.plan["binding"])
        except (OSError, _Stop):
            bound = False
        try:
            lock_file = _id(_plain(self.fs.path(_WRITER_LOCK), False))
            writer_lock = "expected" if lock_file == self.plan["writer_lock_id"] else UNKNOWN
        except (OSError, _Stop):
            writer_lock = UNKNOWN
        try:
            claim = self.fs.signature(_ATTEMPT)
            attempt = ("absent" if claim is None else "expected"
                       if _valid_signature(claim, _hash(self.job.encode())) else UNKNOWN)
        except (OSError, _Stop):
            attempt = UNKNOWN
        for key in ORDER:
            state = UNKNOWN
            if bound and plan is not None:
                names = _observe(self.fs, key, inspecting=True)
                evidence[key] = names
                target = names["target"]
                if target == plan["before"][key]:
                    state = ORIGINAL
                elif (target and target == owned.get(key)
                      and target["sha256"] == plan["after"][key]):
                    state = COMMITTED
                for role in ("stage", "backup"):
                    if names.get(role) is not None:
                        expected = owned.get(key) if role == "stage" else plan["before"][key]
                        residues[f"{key}.{role}"] = ("expected" if names[role] == expected
                                                     else UNKNOWN)
            states[key] = state
        success = bool(bound and not journal_error and events and events[-1]["event"] == "success"
                       and attempt == "expected" and writer_lock == "expected"
                       and not residues and all(s == COMMITTED for s in states.values())
                       and all(s == "expected" for s in host_backups.values()))
        return dict(success=success, locked=not success, targets=states, evidence=evidence,
                    residues=residues, host_backups=host_backups, events=events, bound=bound,
                    attempt=attempt, writer_lock=writer_lock, journal_error=journal_error,
                    replacement=self.replacement)


def _hex_token(value, length):
    return (type(value) is str and len(value) == length
            and re.fullmatch(r"[0-9a-f]+", value) is not None)


def _checked_plan(plan, job):
    if (type(plan) is not dict or set(plan) != {
            "before", "after", "binding", "host_backups", "replacement", "writer_lock_id"}
            or plan["replacement"] not in (_MODEL, _NTFS)
            or plan["after"] != {key: _hash(NEW[key]) for key in ORDER}
            or not _valid_id(plan["writer_lock_id"])
            or not _valid_signature(plan["binding"], _hash(job.encode("ascii")))):
        raise _Stop("invalid recovery plan")
    before, backups = plan["before"], plan["host_backups"]
    if (type(before) is not dict or set(before) != set(ORDER)
            or type(backups) is not dict or set(backups) != set(CATALOGS)
            or any(before[key] is not None for key in MEDIA)
            or any(not _valid_signature(entries[key], _hash(OLD[key]))
                   for entries in (before, backups) for key in CATALOGS)):
        raise _Stop("invalid recovery plan identities")


def _reader_from_ticket(ticket):
    if (type(ticket) is not RecoveryTicket or not _hex_token(ticket.fixture, 32)
            or not _hex_token(ticket.receipt_sha256, 64)):
        raise ValueError("expected an opaque laboratory recovery ticket")
    base = _base()
    root = base / (_PREFIX + ticket.fixture)
    dev = base.stat().st_dev
    for directory in (root, root / "host"):
        if _plain(directory, True).st_dev != dev or directory.resolve(strict=True) != directory:
            raise _Stop("recovery directory escaped the OS temporary volume")
    receipt = root / _RECEIPT
    info = _plain(receipt, False)
    if info.st_dev != dev or not 0 < info.st_size <= _RECEIPT_LIMIT:
        raise _Stop("recovery receipt outside size or volume bounds")
    with receipt.open("rb") as stream:
        opened = os.fstat(stream.fileno())
        _verify_open_file(opened)
        if _id(opened) != _id(info):
            raise _Stop("recovery receipt identity changed")
        data = stream.read(_RECEIPT_LIMIT + 1)
    if len(data) != info.st_size or _hash(data) != ticket.receipt_sha256:
        raise _Stop("recovery receipt does not match the trusted ticket")
    try:
        record = json.loads(data, object_pairs_hook=_unique_fields)
    except (ValueError, RecursionError) as exc:
        raise _Stop("invalid recovery receipt JSON") from exc
    if (type(record) is not dict or set(record) != {
            "schema", "fixture", "job", "journal_id", "directories", "ntfs", "plan"}
            or type(record["schema"]) is not int or record["schema"] != 1
            or record["fixture"] != ticket.fixture or not _hex_token(record["job"], 32)
            or not _valid_id(record["journal_id"]) or record["journal_id"][0] != dev):
        raise _Stop("invalid recovery receipt")
    _checked_plan(record["plan"], record["job"])
    if record["plan"]["writer_lock_id"][0] != dev:
        raise _Stop("recovery receipt has a foreign writer lock")
    expected_volume = list(_ntfs_identity(root)) if record["plan"]["replacement"] == _NTFS else None
    if record["ntfs"] != expected_volume:
        raise _Stop("recovery receipt does not match the bound volume")
    paths = {name: root / name for name in (".", *_DIRS)}
    directory_ids = record["directories"]
    if type(directory_ids) is not dict or set(directory_ids) != paths.keys():
        raise _Stop("invalid recovery directory list")
    # Use only the literal paths above, never a relative path read from JSON.
    for name, path in paths.items():
        saved = directory_ids[name]
        if not _valid_id(saved) or saved[0] != dev or _id(_plain(path, True)) != saved:
            raise _Stop("recovery directory identity changed")
    view = _ReadFiles(root, {path: directory_ids[name] for name, path in paths.items()})
    return _Reader(view, record["job"], record["plan"], record["journal_id"], "fixture")


def inspect_recovery(ticket):
    """Observe a lab fixture from a previously retained ticket, never unlock or resume."""
    report = _reader_from_ticket(ticket).inspect()
    report["observed_complete"] = report.pop("success")
    report["locked"] = True
    return report


@contextmanager
def _trial(fault=None, *, replacement=_MODEL):
    _validate(fault, replacement)
    files = _Files(replacement)
    try:
        yield _Trial(files, fault, replacement)
    finally:
        files.close()


def run_lab(*, fault=None):
    """Run once in a new synthetic fixture. Return evidence before fixture disposal."""
    return _run(fault, _MODEL)


def run_ntfs_lab(*, fault=None):
    """Use ReplaceFileW only inside a new synthetic OS-NTFS fixture."""
    return _run(fault, _NTFS)


def _run(fault, replacement):
    with _trial(fault, replacement=replacement) as trial:
        journal_write_error = None
        admission_error = None
        execution_error = None
        try:
            trial.execute(report_failure=True)
        except _Crash:
            pass  # In particular, no failure or completion record after a crash.
        except _JournalError as exc:
            journal_write_error = str(exc)
        except _AdmissionError as exc:
            admission_error = str(exc)
        except (OSError, _Stop) as exc:
            execution_error = str(exc)
        report = trial.inspect()
        if journal_write_error is not None:
            report.update(success=False, locked=True, journal_write_error=journal_write_error)
        if admission_error is not None:
            report.update(success=False, locked=True, admission_error=admission_error)
        if execution_error is not None:
            report.update(success=False, locked=True)
            if not report["events"] or report["events"][-1]["event"] != "stopped":
                report["execution_error"] = execution_error
        if trial.capacity_checks:
            report["capacity_checks"] = trial.capacity_checks
        return report
