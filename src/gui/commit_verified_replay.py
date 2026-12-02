"""Deploy an already verified NTFS batch replay via the GUI card writer.

Defaults to read-only card preflight. Use --apply for the two pinned volumes.
The report and journals must be separately pinned; no legacy code is invoked.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path

from xavcui.backend import capture_write_target, write_journal_dir
from xavcui.batch_commit import Payload, _scope, commit_card
from xavcui.paths import read_local_artifact, real_root, under
from xavcui.preview_manifest import fingerprint, planned_paths
from xavcui.snapshot import DB


def _pinned(path, checksum):
    raw = read_local_artifact(path, 4 << 20)
    if hashlib.sha256(raw).hexdigest() != checksum:
        raise ValueError(f"Fingerprint mismatch: {path}")
    return raw


def _plan(row, journal_hash, drive, layout, backups, replay_dir, label, date,
          candidates_dir):
    old_capture = real_root(under(backups, row["snapshot"]))
    marker = json.loads(read_local_artifact(under(old_capture, "_snapshot.json"), 4 << 20))
    mount = tuple(marker["volume_id"])
    if marker["card"].casefold() != str(drive).casefold():
        raise ValueError("Card drive differs from the pinned capture")
    scan = capture_write_target(drive, mount, backup_dir=backups)
    clips = tuple(profile["clip"] for profile in row["profiles"])
    targets = {target for clip in clips for _,target,_ in planned_paths(layout, clip)}
    if scan["layout"] != layout:
        raise ValueError("Card layout changed")
    occupied = set(scan["occupied"])
    conflicts = sorted({clip for clip in clips if int(clip[1:]) in occupied})
    if conflicts:
        raise ValueError("Clip allocation changed: " + ", ".join(conflicts))
    journal = Path(row["journal"])
    if journal.parent != under(replay_dir, label):
        raise ValueError("Unexpected replay journal location")
    events = list(map(json.loads, _pinned(journal, journal_hash).splitlines()))
    intent = events[0]
    if events[-1]["event"] != "complete":
        raise ValueError("Local replay was not verified")
    try:
        source, _ = _scope(row["replica"])
    except (FileNotFoundError, ValueError):
        # The NTFS replica is only a temporary source. The pinned media and
        # catalog candidates below are the authoritative inputs.
        source = None
    snapshot = real_root(scan["snapshot"])
    catalogs = (DB, layout+"/MEDIAPRO.XML")
    if set(intent["targets"]) != targets or set(intent["before"]) != set(catalogs):
        raise ValueError("Unexpected replay targets")
    candidates = real_root(replay_dir.parent/"camera-cf-rebuild-20261202")
    candidate_names = {DB: "DATABASE.BIN", layout+"/MEDIAPRO.XML": "MEDIAPRO.XML"}
    before = {}
    for i, item in enumerate(catalogs):
        before[item] = row["profiles"][0]["stage"]["before_sha256"][i]
        if (fingerprint(snapshot, item)["sha256"] != before[item]
                or intent["before"][item][2] != before[item]
                or row["profiles"][-1]["stage"]["after_sha256"][i] != intent["targets"][item][1]):
            raise ValueError(f"Catalog baseline or candidate changed: {item}")
        if fingerprint(candidates, candidate_names[item])["sha256"] != intent["targets"][item][1]:
            raise ValueError(f"Catalog candidate changed: {item}")
    current = [before[k] for k in catalogs]
    for profile in row["profiles"]:
        step = profile["stage"]
        if (step["before_sha256"] != current
                or step["dates"]["created"][:10] != date
                or step["dates"]["modified"][:10] != date
                or profile["mp4"] != intent["targets"][f"{layout}/CLIP/{profile['clip']}.MP4"][1]):
            raise ValueError("Catalog steps or test clip metadata changed")
        current = step["after_sha256"]
    payloads = {}
    for target, (size, digest) in intent["targets"].items():
        if target in candidate_names:
            local = candidates/candidate_names[target]
        else:
            clip = Path(target).name[:5]
            source_root = real_root(Path(os.environ.get(
                "XAVC_BATCH_SOURCE", "output/camera-batch-20261202-offline-a4o8cjxf"
            )).absolute())
            source_folder = next((source_root/"clips").glob(clip+"-*"))
            local = source_folder/Path(target).name
        if fingerprint(real_root(local.parent), local.name) != {
                "size": size, "sha256": digest}:
            raise ValueError(f"Replay artifact changed: {target}")
        payloads[target] = Payload(local, size, digest)
    return str(snapshot), dict(expected_volume=mount, layout=layout, clips=clips,
                               payloads=payloads, before=before)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--report-sha", required=True)
    parser.add_argument("--cf-journal-sha", required=True)
    parser.add_argument("--sd-journal-sha", required=True)
    parser.add_argument("--cf-drive", type=Path, required=True)
    parser.add_argument("--sd-drive", type=Path, required=True)
    parser.add_argument("--backup-dir", type=Path, required=True)
    parser.add_argument("--date", required=True)
    parser.add_argument("--only", choices=("CFexpress", "SD"))
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    parent = real_root(args.report.absolute().parent)
    report = json.loads(_pinned(under(parent, args.report.name), args.report_sha))
    if report["mode"] != "native_ntfs_control_only" or report["date"] != args.date:
        raise ValueError("Unexpected replay mode or date")
    backups = real_root(args.backup_dir.absolute())
    plans = []
    for label, digest, drive, layout in (
        ("CFexpress", args.cf_journal_sha, args.cf_drive, "M4ROOT"),
        ("SD", args.sd_journal_sha, args.sd_drive, "PRIVATE/M4ROOT"),
    ):
        if args.only and label != args.only:
            continue
        snap, plan = _plan(report["results"][label], digest, drive, layout,
                           backups, parent, label, args.date,
                           candidates_dir=parent/label)
        print(json.dumps(dict(card=label, drive=drive, snapshot=snap, clips=plan["clips"],
                              phase="preflight"), default=str), flush=True)
        plans.append((label, drive, snap, plan))
    if len({plan["expected_volume"] for _, _, _, plan in plans}) != len(plans):
        raise ValueError("Expected distinct card volumes")
    if args.apply:
        for label, drive, snap, plan in plans:
            result = commit_card(drive, write_journal_dir(drive), **plan)
            print(json.dumps(dict(card=label, snapshot=snap, **result), default=str), flush=True)
            if result["status"] != "verified":
                return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
