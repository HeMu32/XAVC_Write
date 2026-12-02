"""Journal verified XAVC-S appends to a mounted card or disposable NTFS replica."""
from __future__ import annotations

import ctypes
import hashlib
import json
import os
import re
import shutil
import stat
import tempfile
import time
import uuid
from datetime import datetime, timezone
from dataclasses import dataclass
from pathlib import Path

from .edition import require_card_write
from .paths import artifact_version, is_link, limited, real_root, under, volume_id
from .snapshot import DB, ROOTS

PREFIX = "xavc-batch-control-"
CHUNK = 1 << 20
PENDING = "commit.intent"


@dataclass(frozen=True)
class Payload:
    path: Path
    size: int
    sha256: str


def _need(condition, message):
    if not condition:
        raise ValueError(message)


def _sha(path):
    before = artifact_version(path)
    _need(all(before[:2]), "file identity unavailable")
    with path.open("rb") as stream:
        _need(artifact_version(path, stream) == before, "file changed at open")
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
        _need(artifact_version(path, stream) == artifact_version(path) == before,
              "file changed during readback")
    return before[:2], before[2], digest


def _identity(path):
    info = path.lstat()
    _need(stat.S_ISDIR(info.st_mode) and info.st_ino
          and not getattr(info, "st_file_attributes", 0) & 0x400, "unbound directory")
    return info.st_dev, info.st_ino


def _scope(root):
    import win32api

    root = real_root(root)
    os_tmp = real_root(Path(win32api.GetWindowsDirectory())/"Temp")
    _need(root.parent == os_tmp and root.name.startswith(PREFIX),
          "target must be a private replica under Windows Temp")
    value = volume_id(root)
    _need(volume_id(os_tmp) == value and win32api.GetVolumeInformation(value[0])[-1].casefold() == "ntfs",
          "native control only accepts the OS NTFS volume")
    return root, value


def new_ntfs_replica():
    import win32api

    parent = real_root(Path(win32api.GetWindowsDirectory())/"Temp")
    return _scope(Path(tempfile.mkdtemp(prefix=PREFIX, dir=parent)))[0]


def _absent(path):
    try:
        path.lstat()
    except FileNotFoundError:
        return True
    return False


def _copy_new(source, dest, expected, *, source_version=None, progress=None,
              attempt=None, block_size=CHUNK):
    """Copy and flush an exclusive file; never delete a partial result."""
    version = artifact_version(source)
    _need(version[2] == expected[0] and (source_version is None or source_version == version),
          "source changed before copy")
    digest = hashlib.sha256()
    size = remaining = expected[0]
    written = 0
    last_report = time.monotonic()
    with source.open("rb") as inp:
        _need(artifact_version(source, inp) == version, "source changed at copy open")
        with dest.open("xb", buffering=0) as out:
            while remaining:
                current_size = min(block_size, remaining)
                offset = size-remaining
                if attempt:
                    attempt(offset, current_size)
                try:
                    block = inp.read(current_size)
                except OSError as exc:
                    raise OSError(f"Reading {source.name}: {exc}") from exc
                if not block:
                    raise OSError("short read or write")
                try:
                    count = out.write(block)
                except OSError as exc:
                    raise OSError(f"Writing {dest.name}: {exc}") from exc
                if count != len(block):
                    raise OSError(f"Short write to {dest.name}")
                digest.update(block)
                remaining -= len(block)
                written += len(block)
                now = time.monotonic()
                if progress and (block_size < CHUNK or now-last_report >= 1 or written == size):
                    progress(written, size)
                    last_report = now
            _need(not inp.read(1) and artifact_version(source, inp) == artifact_version(source) == version
                  and digest.hexdigest() == expected[1], "source changed during copy")
            try:
                os.fsync(out.fileno())
            except OSError as exc:
                raise OSError(f"Flushing {dest.name}: {exc}") from exc
    observed = _sha(dest)
    _need(observed[1:] == expected, "copy readback mismatch")
    return observed


def _replace_windows(target, stage, backup):
    from ctypes import wintypes

    api = ctypes.WinDLL("kernel32", use_last_error=True).ReplaceFileW
    api.argtypes = [wintypes.LPCWSTR]*3 + [wintypes.DWORD, wintypes.LPVOID, wintypes.LPVOID]
    api.restype = wintypes.BOOL
    if not api(str(target), str(stage), str(backup), 0, None, None):
        raise ctypes.WinError(ctypes.get_last_error())


def _product(path):
    return _sha(path)[1:]


def commit_ntfs_replica(replica, journal_dir, *, layout, clips, payloads, before, fault=None):
    """Exercise ReplaceFileW with a disposable NTFS replica."""
    root, mount = _scope(replica)
    return _commit(root, mount, root, journal_dir, layout, clips, payloads, before, fault=fault)


def _card_scope(value, expected_volume=None):
    import win32api

    root = real_root(value)
    _need(root == Path(root.anchor) and re.fullmatch(r"[A-Za-z]:\\", root.anchor),
          "Select the mounted camera card's drive root")
    mount = volume_id(root)
    _need(expected_volume is None or mount == tuple(expected_volume), "Selected card volume changed")
    _need(re.fullmatch(r"\\\\\?\\Volume\{[0-9A-Fa-f-]{36}\}\\", mount[0])
          and win32api.GetVolumeInformation(mount[0])[-1].casefold() == "exfat"
          and os.stat(mount[0]).st_dev == mount[1], "Expected a mounted Windows exFAT card")
    return root, mount


def commit_card(card, journal_dir, *, expected_volume, layout, clips, payloads, before):
    """Append verified payloads. Bind I/O to the volume GUID, not the drive letter."""
    require_card_write()
    root, mount = _card_scope(card, expected_volume)
    return _commit(root, mount, Path(mount[0]), journal_dir, layout, clips, payloads, before,
                   physical=True)


def _commit(root, mount, storage, journal_dir, layout, clips, payloads, before,
            *, physical=False, fault=None):
    """Commit a batch using one canonical, case-insensitive key per target."""
    home = real_root(journal_dir)
    _need(not home.is_relative_to(root) and not root.is_relative_to(home),
          "journal overlaps the target")
    if physical:
        import win32api
        local_volume = volume_id(home)
        _need(local_volume != mount and
              win32api.GetVolumeInformation(local_volume[0])[-1].casefold() == "ntfs",
              "Card journals and backups require a separate local NTFS volume")
    _need(layout in ROOTS and isinstance(clips, tuple) and 1 <= len(clips) <= 32
          and len(set(clips)) == len(clips)
          and all(re.fullmatch(r"C(?!0000)[0-9]{4}", c) for c in clips),
          "invalid clip batch")

    def key(name):
        return name.casefold()

    catalogs = (DB, layout + "/MEDIAPRO.XML")
    media = tuple(f"{layout}/{folder}/{clip}{extension}"
                  for clip in clips for folder, extension in
                  (("CLIP", ".MP4"), ("CLIP", "M01.XML"), ("THMBNL", "T01.JPG")))
    catalog_keys = tuple(key(n) for n in catalogs)
    media_keys = tuple(key(n) for n in media)
    target_keys = set(catalog_keys + media_keys)
    payload_by_key = {key(n): spec for n, spec in payloads.items()}
    before_by_key = {key(n): value for n, value in before.items()}
    _need(set(payload_by_key) == target_keys and set(before_by_key) == set(catalog_keys),
          "unexpected transaction targets")

    paths = {key(n): under(storage, n) for n in catalogs + media}
    roots = {d: _identity(d) for path in paths.values()
             for d in path.parents if d != storage and d.is_relative_to(storage)}
    if not physical:
        roots[root] = _identity(root)
    journal_parent = _identity(home)

    def check_binding():
        if physical:
            _card_scope(root, mount)
        _need(volume_id(root) == mount and
              all(_identity(path) == ident for path, ident in roots.items()) and
              _identity(home) == journal_parent,
              "target or journal directory changed")

    expected, sources = {}, {}
    for target_key, spec in payload_by_key.items():
        source = under(real_root(spec.path.parent), spec.path.name)
        _need(not source.is_relative_to(root) and
              (not physical or volume_id(source) != mount) and
              0 < spec.size < 2**32 and
              re.fullmatch(r"[0-9a-f]{64}", spec.sha256), "invalid payload")
        expected[target_key] = spec.size, spec.sha256
        version = artifact_version(source)
        _need(_product(source) == expected[target_key] and
              artifact_version(source) == version, "payload hash mismatch")
        sources[target_key] = source, _identity(source.parent), version

    old = {target_key: _sha(paths[target_key]) for target_key in catalog_keys}
    _need(all(old[target_key][2] == before_by_key[target_key] and
              old[target_key][1:] != expected[target_key]
              for target_key in catalog_keys), "catalog baseline mismatch")
    _need(all(_absent(paths[target_key]) for target_key in media_keys),
          "new media name is occupied")

    lock_key = hashlib.sha256(repr(mount).encode("ascii")).hexdigest()
    claim = home/f"{lock_key}.pending" if physical else root/PENDING
    _need(_absent(claim), f"Target has already been claimed: {claim}")
    backup_bytes = sum(value[1] for value in old.values())
    _need(shutil.disk_usage(root).free >
          sum(size for size, _ in expected.values()) + backup_bytes + 16*CHUNK,
          "insufficient target space")
    _need(shutil.disk_usage(home).free > backup_bytes + 4*CHUNK,
          "insufficient journal volume space")
    check_binding()

    transaction_id = uuid.uuid4().hex
    stage_dir = storage / (".xavc-batch-" + transaction_id)
    stage_names = {
        target_key: stage_dir/f"catalog-{index}.new"
        for index, target_key in enumerate(catalog_keys)
    }
    stage_names.update({
        target_key: stage_dir/f"media-{index}.new"
        for index, target_key in enumerate(media_keys)
    })
    displaced = {
        target_key: stage_dir/f"catalog-{index}.old"
        for index, target_key in enumerate(catalog_keys)
    }
    host_backups = {
        target_key: home/f"{transaction_id}-{displaced[target_key].name}"
        for target_key in catalog_keys
    }
    journal = home / ("batch-" + transaction_id + ".jsonl")
    display = {key(n): n for n in catalogs + media}
    committed, backed_up, owned = {}, {}, {}
    journal_opened = final_check_passed = False
    try:
        with journal.open("xb", buffering=0) as log:
            journal_opened = True

            def event(phase, **data):
                line = json.dumps(dict(
                    event=phase,
                    at=datetime.now(timezone.utc).isoformat(),
                    monotonic_ns=time.monotonic_ns(),
                    **data,
                ), sort_keys=True).encode("ascii") + b"\n"
                if log.write(line) != len(line):
                    raise OSError("short journal write")
                os.fsync(log.fileno())

            event("intent", root=str(root), volume=mount, transaction=transaction_id,
                  method="os.replace" if physical else "ReplaceFileW",
                  targets=expected, before=old, stage=str(stage_dir),
                  displaced={} if physical else {
                      display[k]: path.name for k, path in displaced.items()
                  },
                  host_backups={
                      display[k]: path.name for k, path in host_backups.items()
                  },
                  staged_names={
                      display[k]: path.name for k, path in stage_names.items()
                  })
            check_binding()
            with claim.open("xb", buffering=0) as lock:
                token = transaction_id.encode("ascii")
                if lock.write(token) != len(token):
                    raise OSError("short ownership claim write")
                os.fsync(lock.fileno())
            event("claimed")

            for target_key in catalog_keys:
                check_binding()
                event("copy-old", target=display[target_key])
                _need(_sha(paths[target_key]) == old[target_key],
                      "old catalog changed before backup")
                backed_up[target_key] = _copy_new(
                    paths[target_key], host_backups[target_key], old[target_key][1:])
                event("backed-up", target=display[target_key],
                      readback=backed_up[target_key])

            check_binding()
            stage_dir.mkdir()
            roots[stage_dir] = _identity(stage_dir)
            for target_key in media_keys + catalog_keys:
                check_binding()
                source, parent, version = sources[target_key]
                _need(_identity(real_root(source.parent)) == parent,
                      "payload parent changed")
                event("stage", target=display[target_key])
                owned[target_key] = _copy_new(
                    source, stage_names[target_key], expected[target_key],
                    source_version=version,
                    progress=(lambda done, size, target=display[target_key]:
                              event("copy-progress", target=target,
                                    written=done, size=size))
                    if physical else None,
                    attempt=(lambda offset, length, target=display[target_key]:
                             event("copy-attempt", target=target,
                                   offset=offset, length=length))
                    if physical else None,
                    block_size=256 << 10 if physical else CHUNK)
                event("staged", target=display[target_key],
                      readback=owned[target_key])

            for target_key in media_keys:
                check_binding()
                _need(all(_sha(paths[catalog_key]) == old[catalog_key]
                          for catalog_key in catalog_keys),
                      "baseline changed before media write")
                _need(_sha(stage_names[target_key]) == owned[target_key] and
                      _absent(paths[target_key]), "media placement changed")
                event("create", target=display[target_key],
                      staged=owned[target_key])
                os.rename(stage_names[target_key], paths[target_key])
                committed[target_key] = _sha(paths[target_key])
                _need((committed[target_key][1:] == expected[target_key]
                       if physical else committed[target_key] == owned[target_key])
                      and _absent(stage_names[target_key]),
                      "media readback differs")
                event("created", target=display[target_key],
                      readback=committed[target_key])

            for target_key in catalog_keys:
                check_binding()
                _need(all(_sha(paths[item_key]) ==
                          committed.get(item_key, old.get(item_key))
                          for item_key in media_keys + catalog_keys)
                      and _sha(stage_names[target_key]) == owned[target_key]
                      and (physical or _absent(displaced[target_key])),
                      "catalog replacement precondition changed")
                event("replace", target=display[target_key],
                      staged=owned[target_key], original=old[target_key])
                if fault is not None:
                    fault(display[target_key], paths[target_key])
                if physical:
                    os.replace(stage_names[target_key], paths[target_key])
                else:
                    _replace_windows(paths[target_key],
                                     stage_names[target_key],
                                     displaced[target_key])
                check_binding()
                actual = _sha(paths[target_key])
                landed = (
                    actual[1:] == expected[target_key] if physical else
                    actual == owned[target_key] and
                    _sha(displaced[target_key]) == old[target_key]
                )
                _need(landed and _absent(stage_names[target_key]),
                      "replacement readback differs from its intent")
                committed[target_key] = actual
                event("replaced", target=display[target_key], readback=actual)

            check_binding()
            _need(all(_sha(paths[target_key]) == committed[target_key]
                      for target_key in media_keys + catalog_keys)
                  and all(_absent(stage_names[target_key])
                          for target_key in media_keys + catalog_keys)
                  and all(_sha(host_backups[target_key]) == backed_up[target_key]
                          and (physical or _sha(displaced[target_key]) == old[target_key])
                          for target_key in catalog_keys),
                  "final readback differs")
            final_check_passed = True
            if physical:
                stage_dir.rmdir()
            event("complete")
        if physical:
            _need(_identity(home) == journal_parent,
                  "journal directory changed after commit")
            claim.unlink()
    except (OSError, ValueError) as exc:
        return dict(status="unconfirmed" if final_check_passed else "stopped",
                    journal=journal if journal_opened else None,
                    error=str(exc), replica=root, clips=clips)
    return dict(status="verified", journal=journal, replica=root, clips=clips)


def classify_file(path, original, candidate):
    """Inspect without writing. A hash without the expected identity is ambiguous."""
    def evidence(value):
        if isinstance(value, (tuple, list)) and len(value) == 3 and isinstance(value[0], (tuple, list)):
            return tuple(value[0]), value[1], value[2]
        return None

    try:
        found = _sha(path)
    except FileNotFoundError:
        return "absent" if original is None else "unknown"
    except (OSError, ValueError):
        return "unknown"
    return "original" if found == evidence(original) else "candidate" if found == evidence(candidate) else "unknown"


def discard_failed_staging(card, journal_dir, transaction):
    """Remove only one verified pre-commit staging directory and its local claim."""
    require_card_write()
    root, mount = _card_scope(card)
    home = real_root(journal_dir)
    _need(re.fullmatch(r"[0-9a-f]{32}", transaction), "Invalid transaction")
    journal = under(home, "batch-" + transaction + ".jsonl")
    rows = [json.loads(line) for line in limited(journal, 4 << 20).decode("ascii").splitlines()]
    _need(rows and rows[0]["event"] == "intent" and rows[0]["transaction"] == transaction
          and tuple(rows[0]["volume"]) == mount, "Journal is not bound to this card")
    _need(not any(row["event"] in {"created", "replaced", "complete"} for row in rows),
          "Journal already reached publication")
    catalogs = {name.casefold() for name in (ROOTS[1] + "/MEDIAPRO.XML", DB)}
    _need(set(rows[0]["before"]) == catalogs, "Unexpected catalog set")
    for target, (_, size, digest) in rows[0]["before"].items():
        _need(_sha(under(root, target))[1:] == (size, digest), "Live catalog changed")
    for target in set(rows[0]["targets"]) - catalogs:
        path = under(root, target)
        expected = tuple(rows[0]["targets"][target])
        _need(_absent(path), "Formal path already exists")
    stage = Path(rows[0]["stage"])
    _need(stage.name == ".xavc-batch-" + transaction
          and (stage.parent == root or stage.parent == Path(mount[0]))
          and stage.is_dir(), "Unexpected staging path")
    for child in stage.iterdir():
        info = child.lstat()
        _need(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and not is_link(child),
              "Staging contains a non-regular file")
    claim = home / (hashlib.sha256(repr(mount).encode("ascii")).hexdigest() + ".pending")
    _need(claim.read_text(encoding="ascii") == transaction, "Local claim differs")
    for child in stage.iterdir():
        child.unlink()
    stage.rmdir()
    claim.unlink()
    return dict(transaction=transaction, removed=len(rows[0]["targets"]), stage=str(stage))
