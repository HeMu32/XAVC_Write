"""Place one verified, unnamed clip before backing up and updating its catalogs."""
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import time
from uuid import uuid4

from .batch_commit import _absent, _card_scope, _copy_new, _identity, _sha
from .catalog_stage import inspect_append_target, stage_catalog
from .paths import (artifact_version, is_link, occupied_clip_numbers, read_local_artifact,
                    real_root, under, volume_id, volume_path_anchor)
from .snapshot import DB, MAX_ENTRIES, ROOTS

MEDIA_NAMES = ("C0000.MP4", "C0000M01.XML", "C0000T01.JPG")
STAGE_PREFIX = ".xavc-ingest-"
_TRANSACTION_ERRORS = (OSError, ValueError)
if os.name == "nt":
    from pywintypes import error as _Win32Error

    _TRANSACTION_ERRORS += (_Win32Error,)


@dataclass(frozen=True)
class CardTarget:
    root: Path
    mount: tuple
    storage: Path

    @classmethod
    def open(cls, root, expected_volume=None):
        root, mount = _card_scope(root, expected_volume)
        return cls(root, mount, Path(mount[0]))

    def check(self):
        _card_scope(self.root, self.mount)

    def new_stage(self):
        self.check()
        stage = under(self.storage, STAGE_PREFIX + uuid4().hex)
        stage.mkdir()
        if os.name == "nt":
            import win32api
            import win32con
            win32api.SetFileAttributes(str(stage), win32con.FILE_ATTRIBUTE_HIDDEN)
        return stage


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _digest(data):
    return len(data), sha256(data).hexdigest()


def _durable_new(path, data):
    with path.open("xb") as out:
        if out.write(data) != len(data):
            raise OSError("Short transaction write")
        out.flush()
        os.fsync(out.fileno())


def _read_catalog(path):
    return read_local_artifact(path, 32 << 20)


def _inventory(storage):
    files, dirs = set(), set()
    def visit(rel, recurse):
        if rel.count("/") > 32 or len(files) + len(dirs) >= 120000:
            raise ValueError("Card inventory exceeds the supported bounds")
        path = under(storage, rel)
        if _absent(path):
            return
        if path.is_dir():
            dirs.add(rel)
            if recurse:
                for item in path.iterdir():
                    visit(f"{rel}/{item.name}", True)
        elif path.is_file():
            files.add(rel)
        else:
            raise ValueError(f"Unexpected entry: {rel}")
    visit("PRIVATE", False)
    visit("PRIVATE/DATABASE", False)
    visit(DB, False)
    for root in ROOTS:
        visit(root, True)
    return files, dirs


def _external_clip_numbers(storage):
    excluded = {root.casefold() for root in ROOTS} | {"system volume information", "$recycle.bin"}
    folders = [(storage, "")]
    seen = 0

    def names():
        nonlocal seen
        while folders:
            parent, prefix = folders.pop()
            # A volume GUID root needs its trailing backslash for enumeration.
            with os.scandir(str(parent).rstrip(os.sep) + os.sep) as entries:
                for entry in entries:
                    seen += 1
                    name = entry.name.casefold()
                    relative = prefix + name
                    _require(seen <= MAX_ENTRIES and relative.count("/") <= 32,
                             "External card inventory exceeds the supported bounds")
                    if relative in excluded:
                        continue
                    if name.startswith("c"):
                        yield name
                    if entry.is_dir(follow_symlinks=False) and not is_link(Path(entry.path)):
                        folders.append((Path(entry.path), relative + "/"))

    return occupied_clip_numbers(names(), ()) - {0}


def _round_space(path, sizes):
    cluster = 128 << 10
    if os.name == "nt":
        import win32file
        sectors, size, _, _ = win32file.GetDiskFreeSpace(volume_path_anchor(path) or path.anchor)
        cluster = sectors * size
    return sum(-(-size // cluster) * cluster for size in sizes)


def _no_clobber(source, target):
    if os.name == "nt":
        os.rename(source, target)
    else:
        os.link(source, target)
        source.unlink()


def _stage_identity(path):
    return _identity(path)


def claim_path(journal_dir, mount):
    return journal_dir / (sha256(repr(mount).encode("ascii")).hexdigest() + ".pending")


def _error_chain(exc):
    errors = []
    seen = set()
    while exc is not None and id(exc) not in seen and len(errors) < 4:
        seen.add(id(exc))
        errno = getattr(exc, "errno", None)
        winerror = getattr(exc, "winerror", None)
        errors.append(dict(type=type(exc).__name__, message=str(exc)[:2000],
                           errno=errno if type(errno) is int else None,
                           winerror=winerror if type(winerror) is int else None))
        exc = exc.__cause__ or (None if exc.__suppress_context__ else exc.__context__)
    return errors, exc is not None


@contextmanager
def _transaction_journal(path):
    last = None
    usable = True
    log = path.open("xb", buffering=0)
    try:
        def event(name, **fields):
            nonlocal last, usable
            line = (json.dumps(dict(event=name, at=datetime.now(timezone.utc).isoformat(),
                                    monotonic_ns=time.monotonic_ns(), **fields),
                               sort_keys=True) + "\n").encode("ascii")
            usable = False
            if log.write(line) != len(line):
                raise OSError("Short transaction log write")
            os.fsync(log.fileno())
            usable = True
            last = dict(event=name, target=fields.get("target"))

        try:
            yield event
        except _TRANSACTION_ERRORS as exc:
            # Do not append after a possibly incomplete journal record.
            if usable:
                try:
                    errors, truncated = _error_chain(exc)
                    event("failure", after=last, errors=errors, errors_truncated=truncated)
                except (OSError, ValueError) as log_error:
                    exc.add_note(f"Could not persist the final failure event: {log_error}")
            else:
                exc.add_note("Transaction log write was interrupted; no final failure event was appended.")
            raise
    except BaseException as exc:
        try:
            log.close()
        except OSError as close_error:
            exc.add_note(f"Could not close the transaction journal: {close_error}")
        raise
    else:
        log.close()


def _write_catalog_report(journal, home_id, report):
    home = real_root(journal.parent)
    _require(_identity(home) == home_id, "Backup directory changed")
    target = under(home, journal.stem + "-catalog.json")
    pending = under(home, target.name + ".new")
    body = (json.dumps(report, indent=2, ensure_ascii=True) + "\n").encode("ascii")
    _durable_new(pending, body)
    _require(_sha(pending)[1:] == _digest(body) and _identity(real_root(home)) == home_id,
             "Catalog report readback differs")
    _no_clobber(pending, target)
    return str(target)


def place_and_update(card, journal_dir, asset_dir, asset_identity, fingerprints, spec, *, direct,
                     detailed=False, expected_catalogs=None):
    """Commit a single clip; failures after publication are deliberately not repaired."""
    card.check()
    journal_dir = real_root(journal_dir)
    _require(not journal_dir.is_relative_to(card.root) and not card.root.is_relative_to(journal_dir),
             "Backup directory overlaps the card")
    if os.name == "nt":
        import win32api

        mount = volume_id(journal_dir)
        _require(mount != card.mount and
                 win32api.GetVolumeInformation(mount[0])[-1].casefold() == "ntfs",
                 "Card journals and backups require a separate local NTFS volume")
    _require(tuple(fingerprints) == MEDIA_NAMES and tuple(asset_identity) == _stage_identity(asset_dir),
             "Invalid transfer stage")
    if direct:
        _require(asset_dir.parent == card.storage and
                 re.fullmatch(re.escape(STAGE_PREFIX) + r"[0-9a-f]{32}", asset_dir.name),
                 "Direct sources must use this card's private staging directory")
    else:
        _require(not asset_dir.is_relative_to(card.storage) and
                 not asset_dir.is_relative_to(card.root), "Local source points inside the card")
    home_id = _identity(journal_dir)
    transaction = uuid4().hex
    journal = journal_dir / f"transfer-{transaction}.jsonl"
    claim = claim_path(journal_dir, card.mount)
    _require(_absent(claim), f"An earlier write to this card is unresolved: {claim}")
    claim_token = transaction.encode("ascii")
    claim_draft = journal.with_suffix(".claim.new")
    claim_acquired = False
    entered_publication = False
    final_check = False
    clip = None
    write_stage = asset_dir if direct else None
    stage_removed = False
    claim_released = False
    journal_opened = False
    try:
        # Publish an exclusive local claim only after the token is durable.
        _durable_new(claim_draft, claim_token)
        _require(_identity(journal_dir) == home_id and read_local_artifact(claim_draft, 128) == claim_token,
                 "Local write claim changed before publication")
        os.link(claim_draft, claim)
        claim_acquired = True
        claim_draft.unlink()
        _require(_identity(journal_dir) == home_id and read_local_artifact(claim, 128) == claim_token,
                 "Published local write claim changed")
        with _transaction_journal(journal) as event:
            journal_opened = True
            def guard():
                card.check()
                _require(_identity(journal_dir) == home_id, "Backup directory changed")

            event("intent", volume=card.mount, asset_stage=str(asset_dir), transaction=transaction,
                  direct=direct)
            # The first catalog reads belong to the commit, never the encode.
            guard()
            files, dirs = _inventory(card.storage)
            layouts = set(ROOTS) & dirs
            _require(len(layouts) == 1, "Initialize the card in the camera; expected one XAVC root")
            layout, = layouts
            catalog_names = (DB, f"{layout}/MEDIAPRO.XML")
            catalog_paths = tuple(under(card.storage, name) for name in catalog_names)
            originals = tuple(_read_catalog(path) for path in catalog_paths)
            baseline = tuple(_digest(data) for data in originals)
            if expected_catalogs is not None:
                _require(dict(zip(catalog_names, (digest for _, digest in baseline))) == expected_catalogs,
                         "Live catalogs do not match the authorized preflight")
            reserved = _external_clip_numbers(card.storage)
            model, number = inspect_append_target(*originals, root=layout, files=files,
                                                  directories=dirs, clip=spec, reserved_numbers=reserved)
            clip = f"C{number:04d}"
            media_names = (f"{layout}/CLIP/{clip}.MP4", f"{layout}/CLIP/{clip}M01.XML",
                           f"{layout}/THMBNL/{clip}T01.JPG")
            final = tuple(under(card.storage, name) for name in media_names)
            parents = {path.parent: _identity(path.parent) for path in (*final, *catalog_paths)}
            before_sizes = tuple(size for size, _ in baseline)
            event("catalog-read", targets=media_names,
                  originals=dict(zip(catalog_names, baseline)), clip=clip)
            expected = tuple(fingerprints[name] for name in MEDIA_NAMES)
            _require(shutil.disk_usage(journal_dir).free >=
                     _round_space(journal_dir, before_sizes) + (4 << 20),
                     "Insufficient space for catalog backups")
            _require(shutil.disk_usage(volume_path_anchor(card.storage) or card.storage).free >= _round_space(
                card.storage, before_sizes + (() if direct else tuple(n for n, _ in expected)))
                + (16 << 20), "Insufficient space to finish writing the card")
            write_stage = asset_dir if direct else card.new_stage()
            stage_id = _stage_identity(write_stage)
            event("stage-owned", path=str(write_stage), identity=stage_id)

            def check_paths():
                guard()
                _require(_stage_identity(write_stage) == stage_id and
                         all(_identity(p) == identity for p, identity in parents.items()),
                         "Target directories changed")

            def before_unchanged():
                check_paths()
                _require(tuple(_sha(path)[1:] for path in catalog_paths) == baseline,
                         "Live catalogs changed during transfer")

            from_paths = tuple(under(asset_dir, name) for name in MEDIA_NAMES)
            staged = tuple(under(write_stage, name) for name in MEDIA_NAMES)
            for source, dest, expected_file in zip(from_paths, staged, expected):
                check_paths()
                _require(_stage_identity(asset_dir) == tuple(asset_identity), "Encode stage changed")
                if direct:
                    _require(_sha(source)[1:] == expected_file, "Encoded card artifact changed")
                    with source.open("r+b") as stream:
                        os.fsync(stream.fileno())
                else:
                    _copy_new(source, dest, expected_file, attempt=lambda *_: check_paths())

            def no_number_conflict(placed):
                now_files, now_dirs = _inventory(card.storage)
                _require(set(ROOTS) & now_dirs == {layout}, "The card layout changed")
                already = {name.casefold() for name in media_names[:placed]}
                other_files = {name for name in now_files if name.casefold() not in already}
                used = occupied_clip_numbers(other_files | now_dirs, (layout,))
                _require(number not in used and number not in _external_clip_numbers(card.storage),
                         f"{clip} became occupied")

            versions = []
            for i, (source, dest, expected_file) in enumerate(zip(staged, final, expected)):
                before_unchanged()
                no_number_conflict(i)
                _require(_absent(dest) and _sha(source)[1:] == expected_file, "Media placement changed")
                event("place", target=media_names[i], fingerprint=expected_file)
                entered_publication = True
                _no_clobber(source, dest)
                version = artifact_version(dest)
                _require(_absent(source) and _sha(dest)[1:] == expected_file
                         and artifact_version(dest) == version, "Media readback differs")
                versions.append(version)
                event("placed", target=media_names[i])

            backups = tuple(journal_dir / f"{transaction}-catalog-{i}.old" for i in range(2))
            for name, source, backup, initial in zip(catalog_names, catalog_paths, backups, baseline):
                before_unchanged()
                event("backup", target=name, path=str(backup), fingerprint=initial)
                _copy_new(source, backup, initial, attempt=lambda *_: check_paths())
                event("backed-up", target=name)

            before_unchanged()
            no_number_conflict(3)
            proposal = stage_catalog(*originals, root=layout, model=model, files=files,
                                     directories=dirs, clip=spec, reserved_numbers=reserved)
            _require(proposal.number == number, "Catalog allocation changed during preparation")
            values = proposal.database, proposal.mediapro
            replacements = tuple(_digest(data) for data in values)
            new_paths = tuple(under(write_stage, f"catalog-{i}.new") for i in range(2))
            for dest, body, fingerprint in zip(new_paths, values, replacements):
                check_paths()
                _durable_new(dest, body)
                _require(_sha(dest)[1:] == fingerprint, "Catalog staging failed readback")
            for i, (source, dest, fingerprint) in enumerate(zip(new_paths, catalog_paths, replacements)):
                check_paths()
                no_number_conflict(3)
                _require(tuple(artifact_version(p) for p in final) == tuple(versions),
                         "Published media changed before catalog replacement")
                _require(tuple(_sha(p)[1:] for p in catalog_paths) == replacements[:i] + baseline[i:]
                         and _sha(source)[1:] == fingerprint, "Catalog replacement state changed")
                event("replace", target=catalog_names[i], fingerprint=fingerprint)
                os.replace(source, dest)
                _require(_sha(dest)[1:] == fingerprint and _absent(source), "Catalog readback differs")
                event("replaced", target=catalog_names[i])

            check_paths()
            _require(tuple(_sha(p)[1:] for p in (*final, *catalog_paths, *backups)) ==
                     expected + replacements + baseline, "Final transfer readback differs")
            final_check = True
            check_paths()
            write_stage.rmdir()
            stage_removed = True
            event("complete", clip=clip)
            if _identity(journal_dir) != home_id or read_local_artifact(claim, 128) != claim_token:
                raise ValueError("Write claim changed after commit")
            claim.unlink()
            claim_released = True
    except _TRANSACTION_ERRORS as exc:
        retained_claim = claim_acquired and not claim_released
        if retained_claim and not entered_publication:
            try:
                if _identity(journal_dir) == home_id and read_local_artifact(claim, 128) == claim_token:
                    claim.unlink()
                    retained_claim = False
            except _TRANSACTION_ERRORS:
                pass
        retained_stage = str(write_stage) if write_stage is not None and not stage_removed else None
        detail = "\n".join((str(exc), *getattr(exc, "__notes__", ())))
        try:
            draft_may_remain = not _absent(claim_draft)
        except _TRANSACTION_ERRORS:
            draft_may_remain = True
        if draft_may_remain:
            detail += f"\nLocal claim staging may remain at: {claim_draft}"
        if retained_stage:
            detail += f"\nCard staging artifacts may remain at: {retained_stage}"
        if retained_claim:
            detail += f"\nPending write record retained: {claim}"
        return dict(status="unconfirmed" if final_check else "stopped", clip=clip,
                    journal=str(journal) if journal_opened else None, error=detail,
                    publication_started=entered_publication,
                    retained_stage=retained_stage, pending_claim=str(claim) if retained_claim else None)
    result = dict(status="verified", clip=clip, journal=str(journal), publication_started=True,
                  committed_files=[str(card.root / name) for name in media_names],
                  catalog_backups={name: str(path) for name, path in zip(catalog_names, backups)})
    if detailed:
        report = dict(proposal.report, offline_only=False)
        result["catalog"] = report
        try:
            result["catalog_report"] = _write_catalog_report(
                journal, home_id, dict(schema=1, status="verified", clip=clip, layout=layout,
                                       catalog_model=model, journal=str(journal),
                                       verification_scope="same_mount_host_readback",
                                       camera_playback="untested",
                                       existing_catalog_gaps_scope="pre_append_xavc_inventory",
                                       volume=card.mount, committed_files=result["committed_files"],
                                       catalog_backups=result["catalog_backups"], catalog=report,
                                       catalog_order=list(catalog_names)))
        except (*_TRANSACTION_ERRORS, TypeError) as exc:
            result["catalog_report_error"] = str(exc)[:2000]
    return result
