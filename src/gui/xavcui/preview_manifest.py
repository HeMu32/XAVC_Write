"""An offline five-file receipt and read-only verifier; never resolves card paths."""
from __future__ import annotations

import hashlib
import json
import os
import re

from .encode import PRESETS
from .paths import artifact_version, checked_rel, read_local_artifact, real_root, under, volume_id
from .snapshot import DB, ROOTS


REVIEW_PATH = "catalog-after/offline-review.json"
REVIEW_LIMIT = 64 * 1024
SNAPSHOT_KEYS = {"_snapshot.json", "_dir_state.csv", "_metadata_manifest.csv",
                 "_skipped_media_manifest.csv"}
_SCOPE = {"schema": 1, "purpose": "offline-candidate-review",
          "card_write_authorized": False, "camera_acceptance": "untested"}
_LIMITS = {".mp4": (1 << 32) - 1, ".xml": 16 << 20, ".jpg": 4 << 20, ".bin": 32 << 20}


def _need(ok, message):
    if not ok:
        raise ValueError(message)


def planned_paths(layout, clip):
    """Only describe canonical destinations, without resolving any of them."""
    _need(layout in ROOTS and isinstance(clip, str) and re.fullmatch(r"C[0-9]{4}", clip)
          and clip != "C0000", "Invalid offline review layout or clip")
    media = (
        (f"{layout}/CLIP/{clip}.MP4", f"{clip}.MP4"),
        (f"{layout}/CLIP/{clip}M01.XML", f"{clip}M01.XML"),
        (f"{layout}/THMBNL/{clip}T01.JPG", f"{clip}T01.JPG"),
    )
    catalogs = (f"{layout}/MEDIAPRO.XML", DB)
    return tuple(("create", dest, local) for dest, local in media) + tuple(
        ("replace", dest, f"catalog-after/{dest}") for dest in catalogs)


def fingerprint(root, relative, *, expected_version=None):
    path = under(root, relative)
    before = artifact_version(path)
    count = before[2]
    _need(0 < count <= _LIMITS[path.suffix.casefold()], f"Unexpected artifact size: {relative}")
    _need(expected_version is None or expected_version == before,
          f"Verified artifact changed before receipt: {relative}")
    digest = hashlib.sha256()
    with path.open("rb") as file:
        _need(artifact_version(path, file) == before, f"Artifact changed before open: {relative}")
        remaining = count
        while remaining:
            chunk = file.read(min(remaining, 1 << 20))
            _need(chunk, f"Artifact truncated during inspection: {relative}")
            digest.update(chunk)
            remaining -= len(chunk)
        _need(not file.read(1) and artifact_version(path, file) == before
              and artifact_version(path) == before, f"Artifact changed during inspection: {relative}")
    return {"size": count, "sha256": digest.hexdigest()}


def _hash(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def _check_record(record, local):
    _need(isinstance(record, dict) and record.keys() == {"size", "sha256"}
          and type(record["size"]) is int and 0 < record["size"] <= _LIMITS[os.path.splitext(local)[1].lower()]
          and _hash(record["sha256"]), f"Invalid artifact fingerprint: {local}")


def _check(review):
    _need(isinstance(review, dict) and review.keys() == (
          _SCOPE.keys() | {"layout", "clip", "preset_id", "snapshot", "entries"}),
          "Unrecognized offline review")
    _need(type(review["schema"]) is int and review["schema"] == 1
          and review["card_write_authorized"] is False
          and review["purpose"] == _SCOPE["purpose"]
          and review["camera_acceptance"] == _SCOPE["camera_acceptance"],
          "Offline review cannot authorize writing or claim camera acceptance")
    _need(isinstance(review["preset_id"], str) and review["preset_id"] in PRESETS, "Unknown review preset")
    paths = planned_paths(review["layout"], review["clip"])
    snapshot = review["snapshot"]
    _need(isinstance(snapshot, dict)
          and snapshot.keys() == {"basis", "name", "catalog_system_kind", "evidence_sha256"}
          and snapshot["basis"] in ("saved", "captured")
          and isinstance(snapshot["name"], str) and "/" not in snapshot["name"]
          and checked_rel(snapshot["name"]) == snapshot["name"]
          and isinstance(snapshot["catalog_system_kind"], str)
          and 0 < len(snapshot["catalog_system_kind"]) <= 128
          and isinstance(snapshot["evidence_sha256"], dict)
          and snapshot["evidence_sha256"].keys() == SNAPSHOT_KEYS
          and all(_hash(value) for value in snapshot["evidence_sha256"].values()),
          "Invalid snapshot evidence")
    entries = review["entries"]
    _need(isinstance(entries, list) and len(entries) == len(paths), "Expected exactly five review entries")
    for row, (action, target, local) in zip(entries, paths):
        _need(isinstance(row, dict) and row.keys() == {"action", "target", "local", "before", "after"}
              and (row["action"], row["target"], row["local"]) == (action, target, local),
              "Noncanonical action, target or local artifact in review")
        _check_record(row["after"], local)
        if action == "create":
            _need(row["before"] is None, "New assets cannot have an original fingerprint")
        else:
            _check_record(row["before"], local)
            _need(row["before"]["sha256"] != row["after"]["sha256"], "Catalog did not change")
    return entries


def review_bytes(*, layout, clip, preset_id, snapshot, entries):
    review = {**_SCOPE, "layout": layout, "clip": clip, "preset_id": preset_id,
              "snapshot": snapshot, "entries": entries}
    _check(review)
    return json.dumps(review, indent=2, sort_keys=True).encode("utf-8") + b"\n"


def _unique_object(items):
    result = dict(items)
    _need(len(result) == len(items), "Duplicate key in offline review")
    return result


def verify_review(job, expected_sha256):
    """Verify a local receipt against a separately retained digest, never a card."""
    _need(_hash(expected_sha256), "Expected the retained review SHA-256")
    job = real_root(job)
    if os.name == "nt":
        import win32api
        _need(win32api.GetVolumeInformation(volume_id(job)[0])[-1].casefold() == "ntfs",
              "Offline receipts may only be verified on a local NTFS volume")
    raw = read_local_artifact(under(job, REVIEW_PATH), REVIEW_LIMIT)
    _need(hashlib.sha256(raw).hexdigest() == expected_sha256, "Offline review fingerprint mismatch")
    try:
        review = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_object)
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError) as exc:
        raise ValueError("Unreadable offline review") from exc
    for row in _check(review):
        _need(fingerprint(job, row["local"]) == row["after"], f"Local artifact differs: {row['local']}")
    return review
