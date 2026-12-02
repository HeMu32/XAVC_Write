"""Read-only source capture; compatible CSV manifests, always local destination."""
from __future__ import annotations

import csv
import hashlib
import json
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path

from .paths import app_data, checked_rel, is_link, limited, real_root, under, volume_id

MEDIA = frozenset("""
    .mp4 .mov .mxf .mts .m2ts .avi .mkv .webm .m4v .wmv .asf .3gp .m2v .flv
    .wav .aif .aiff
    .jpg .jpeg .png .hif .heif .heic .arw .cr2 .cr3 .nef .dng .raw .tif .tiff .webp
    .ico .bmp .gif .avif .jxl .tga .psd .svg .thm
""".split())
FIELDS = ["relative_path", "size", "creation_time_ns", "last_write_time_ns",
          "last_access_time_ns", "last_write_utc"]
DB = "PRIVATE/DATABASE/DATABASE.BIN"
ROOTS = ("PRIVATE/M4ROOT", "M4ROOT")
MAX_ENTRIES = 200_000
MAX_CAPTURE = 256 * 1024**2


def _state(path, root, s):
    return dict(zip(FIELDS, (path.relative_to(root).as_posix(), s.st_size, s.st_ctime_ns,
                             s.st_mtime_ns, s.st_atime_ns,
                             datetime.fromtimestamp(s.st_mtime, timezone.utc).isoformat())))


def capture(card: Path, destination: Path | None = None) -> Path:
    card = real_root(card)
    destination = destination or app_data() / "snapshots"
    destination = Path(destination)
    if not destination.is_absolute() or ".." in destination.parts or str(destination).startswith("\\\\"):
        raise ValueError("Choose an absolute local snapshot destination")
    closest = next((p for p in (destination, *destination.parents) if p.exists()), None)
    if closest is None:
        raise ValueError("Snapshot destination volume is not mounted")
    closest = real_root(closest)
    source_id = volume_id(card)
    source_root_stat = card.stat()
    dest_id = volume_id(closest)
    if (destination == card or destination.is_relative_to(card) or card.is_relative_to(destination)
            or (card == Path(card.anchor) and source_id == dest_id)):
        raise ValueError("Snapshot destination overlaps source volume or directory")
    if os.name == "nt":
        import win32api
        if win32api.GetVolumeInformation(dest_id[0])[-1].casefold() != "ntfs":
            raise ValueError("Snapshots require a local NTFS destination")
    if not any(under(card, r + "/CLIP").is_dir() for r in ROOTS):
        raise ValueError("Snapshot source is not a recognized media layout")
    if destination != closest:
        checked_rel(destination.relative_to(closest).as_posix())
    destination.mkdir(parents=True, exist_ok=True)
    destination = real_root(destination)
    snap = destination / ("snap_" + datetime.now().strftime("%Y%m%dT%H%M%S") + "_" + uuid.uuid4().hex[:10])
    snap.mkdir()
    total = 0
    copied, skipped, dirs, excluded, errors = [], [], [], [], []
    for folder, children, files in os.walk(card, followlinks=False,
                                          onerror=lambda e: errors.append(str(e))):
        parent = Path(folder)
        for name in children.copy():
            path = parent / name
            rel = path.relative_to(card).as_posix()
            try:
                dirs.append(_state(path, card, path.lstat()))
                if is_link(path) or (parent == card and name.casefold() in
                                     {"system volume information", "$recycle.bin"}):
                    children.remove(name)
                    excluded.append(rel)
                else:
                    checked_rel(rel)
            except (ValueError, OSError) as exc:
                if name in children:
                    children.remove(name)
                errors.append(f"{rel}: {exc}")
        for name in files:
            path = parent / name
            rel = path.relative_to(card).as_posix()
            try:
                row = _state(path, card, path.lstat())
                checked_rel(rel)
                if is_link(path):
                    excluded.append(rel)
                    continue
                required = rel.casefold() in {DB.casefold(), *(r.casefold()+"/mediapro.xml" for r in ROOTS)}
                cap = 32 * 1024**2 if required else 4 * 1024**2
                if path.suffix.lower() in MEDIA or (not required and row["size"] > cap):
                    skipped.append(row)
                    continue
                data = limited(path, cap)
                total += len(data)
                if total > MAX_CAPTURE:
                    raise ValueError("Metadata capture budget exceeded")
                after = path.lstat()
                if len(data) != row["size"] or after.st_mtime_ns != row["last_write_time_ns"]:
                    raise ValueError("Changed during capture")
                target = under(snap, rel)
                target.parent.mkdir(parents=True, exist_ok=True)
                with target.open("xb") as out:
                    out.write(data)
                digest = hashlib.sha256(data).hexdigest()
                if hashlib.sha256(limited(target, cap)).hexdigest() != digest:
                    raise OSError("Snapshot readback mismatch")
                copied.append(dict(row, sha256=digest))
            except (ValueError, OSError) as exc:
                errors.append(f"{rel}: {exc}")
        if len(dirs)+len(copied)+len(skipped)+len(errors)+len(excluded) > MAX_ENTRIES or total > MAX_CAPTURE:
            errors.append("Capture budget exceeded")
            break
    try:
        final_root_stat = real_root(card).stat()
        if (volume_id(card) != source_id or
                (final_root_stat.st_dev, final_root_stat.st_ino) !=
                (source_root_stat.st_dev, source_root_stat.st_ino)):
            errors.append("Snapshot source identity changed during capture")
    except (ValueError, OSError) as exc:
        errors.append(f"Snapshot source unavailable after capture: {exc}")
    for name, rows, fields in (("_dir_state.csv", dirs, FIELDS),
                               ("_metadata_manifest.csv", copied, FIELDS+["sha256"]),
                               ("_skipped_media_manifest.csv", skipped, FIELDS)):
        with (snap / name).open("x", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(f, fields)
            writer.writeheader()
            writer.writerows(rows)
    with (snap / "_snapshot.json").open("x", encoding="utf-8") as f:
        json.dump(dict(card=str(card), snapshot=str(snap), metadata_files=len(copied),
                       skipped_media=len(skipped), errors=errors, excluded=excluded,
                       volume_id=source_id), f, indent=2)
    return snap
