"""Prepare a strictly checked deletion transaction, offline only.

Usage: python tools/plan_sd_delete.py --snapshot SAVED --clip Cnnnn
    --output output/NEW_DIRECTORY.
Creates post-delete catalogs and an explicit file-removal list. No apply option:
this stage cannot delete media or overwrite catalogs on a real card.
"""
import argparse
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import re

from analyze_sd_repair import verify_saved_metadata
from compare_sd_snapshots import read_manifest
from emulate_mediapro import MediaProfileEmulator
from emulate_sidb_converter import RecordConverter
from emulate_sidb_delete import DeleteEngine
from list_sd_clips import enumerate_clips
from sd_delete_model import delete_movie, remove_material
from sony_db import inventory


ROOT = Path(__file__).resolve().parents[1]
DB = "PRIVATE/DATABASE/DATABASE.BIN"
MP = "PRIVATE/M4ROOT/MEDIAPRO.XML"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def selected_assets(listing, clip):
    matches = [row for row in listing["clips"] if row["clip"] == clip]
    if len(matches) != 1:
        raise ValueError("Select exactly one enumerated clip")
    row = matches[0]
    if len(row["database_records"]) != 1 or len(row["materials"]) != 1:
        raise ValueError("Automatic deletion requires one DB record and one Material")
    if row["materials"][0].get("status", "none") not in ("", "none"):
        raise ValueError("Non-default status/protection requires investigation")
    if row["listing_risks"]:
        raise ValueError("Listing inconsistencies require manual investigation before mutation")
    pattern = re.compile(
        rf"PRIVATE/M4ROOT/(?:CLIP/{clip}(?:\.MP4|M\d{{2}}\.XML)|"
        rf"THMBNL/{clip}T\d{{2}}\.JPG|SUB/{clip}S\d{{2}}\.MP4)", re.I)
    assets = [asset for asset in row["assets"] if asset["captured_or_present"]]
    def order(asset):
        name = asset["path"].upper()
        return (0 if name.endswith("/" + clip + ".MP4") else
                1 if "/CLIP/" in name else 2 if "/SUB/" in name else 3, name)
    assets.sort(key=order)
    for asset in assets:
        if not pattern.fullmatch(asset["path"]):
            raise ValueError("Unmodeled resource; do not guess deletion scope: " + asset["path"])
        owners = [other["clip"] for other in listing["clips"] if other["clip"] != clip and
                  any(item["path"].casefold() == asset["path"].casefold()
                      for item in other["assets"])]
        if owners:
            raise ValueError("Resource shared by other clips: " + str(owners))
    return row, assets


def prepare(snapshot, clip, output, stamp=None):
    snapshot, output = Path(snapshot).resolve(), Path(output).resolve()
    if (not snapshot.is_relative_to(ROOT / "backup") or
            not output.is_relative_to(ROOT / "output") or output.exists()):
        raise ValueError("Use a saved workspace snapshot and a fresh local output directory")
    if not re.fullmatch(r"C\d{4}", clip):
        raise ValueError("Select explicit Cnnnn; ranges and wildcards are forbidden")
    if not verify_saved_metadata(snapshot)["passed"]:
        raise ValueError("Saved metadata integrity failure")
    listing = enumerate_clips(snapshot)
    row, assets = selected_assets(listing, clip)
    manifest_rows = {}
    for name in ("_metadata_manifest.csv", "_skipped_media_manifest.csv"):
        manifest_rows.update(read_manifest(snapshot, name))
    owned = {asset["path"].casefold() for asset in assets}
    for name in manifest_rows:
        if (re.match(rf"^{clip}(?:[A-Za-z]\d+)?\.", Path(name).name, re.I) and
                name.casefold() not in owned):
            raise ValueError("Additional target-named resource is not modeled: " + name)
    stamp = stamp or datetime.now(timezone(timedelta(hours=8)))
    old_db, old_mp = (snapshot / DB).read_bytes(), (snapshot / MP).read_bytes()
    index = row["database_records"][0]["index"]
    new_db, details = delete_movie(old_db, index, stamp)
    new_mp, xml_details = remove_material(old_mp, clip)
    firmware = ROOT / "firmware/m4-v602/usr/lib/libmpr.so"
    actual, original = DeleteEngine(firmware).delete(old_db, index, stamp)
    if original["return_u32"] or actual != new_db:
        raise ValueError("Original deletion and host persisted-byte model disagree")
    converter = RecordConverter(firmware)
    converter.load(new_db)
    conversions = []
    for record in inventory(new_db):
        if record.get("content_type") == 2:
            result = converter.convert(record["index"])
            conversions.append({
                "clip": f"C{record['clip_number']:04d}", "record": record["index"],
                "return_u32": result["return_u32"],
                "nested_reader_returns": result["original_reader_returns"],
                "restored_paths": result["restored_paths"]})
    profile = MediaProfileEmulator(
        firmware, ROOT / "firmware/m4-v602/usr/lib/libexpat.so.1.6.11",
        snapshot, profile_override=new_mp).run()
    old_numbers = {r["clip"] for r in listing["clips"] if r["database_records"]}
    numbers = {r["clip"] for r in conversions}
    materials = {r["clip"] for r in profile["materials"]}
    checks = {
        "entire_database_equals_original_delete": actual == new_db,
        "original_deletion_executable_bytes_unchanged":
            original["original_executable_sections_unchanged"],
        "only_target_movie_removed": numbers == old_numbers - {clip},
        "all_remaining_original_conversions_and_nested_readers_succeed": all(
            r["return_u32"] == 0 and all(value["return_u32"] == 0
                                         for value in r["nested_reader_returns"])
            for r in conversions),
        "original_mediapro_load_succeeds":
            profile["initialized_return"] == profile["load_return"] == 0,
        "remaining_profile_and_database_movie_sets_match": numbers == materials,
        "all_remaining_original_profile_queries_succeed": all(
            r["original_find_return"] == r["original_clip_info_return"] == 0
            for r in profile["materials"]),
        "profile_original_executable_bytes_unchanged":
            profile["original_executable_sections_unchanged"],
    }
    if not all(checks.values()):
        raise ValueError("Post-delete catalog verification failed: " + str(checks))
    output.mkdir(parents=True)
    (output / "DATABASE.BIN").write_bytes(new_db)
    (output / "MEDIAPRO.XML").write_bytes(new_mp)
    plan = {
        "deletion_plan_schema": 1, "phase": "OFFLINE_PREPARED_NOT_APPLIED",
        "clip": clip, "snapshot": str(snapshot), "stamp": stamp.isoformat(),
        "card_access": False, "card_writes": False, "files_deleted": [],
        "file_removal_candidates": assets, "database": details, "mediapro": xml_details,
        "checks": checks, "passed": True,
        "hashes": {"database_before": digest(old_db), "database_after": digest(new_db),
                   "mediapro_before": digest(old_mp), "mediapro_after": digest(new_mp)},
        "original_delete": original, "remaining_original_conversions": conversions,
        "remaining_original_profile": profile,
        "media_hashes_recomputed": False,
        "requires_before_any_future_real_removal": [
            "Explicit user authorization naming target clips and a fresh current-card snapshot",
            "Replan from current catalogs, validate shared ownership and hash every removed resource",
            "Back up removed media or explicitly resolve irrecoverability; metadata snapshot omits media",
            "Journal and verify each filesystem/catalog operation; failure recovery must not restore an old whole database",
            "Camera verification of remaining clips and repair behavior"],
        "scope": "Strict ordinary Cnnnn SD resource pattern only; no automatic orphan, grouped take, duplicate, protected or malformed-catalog deletion; no live apply implementation"}
    (output / "delete-plan.json").write_text(json.dumps(plan, indent=2), encoding="utf-8", newline="\n")
    return plan


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--snapshot", required=True)
    ap.add_argument("--clip", required=True)
    ap.add_argument("--output", required=True)
    args = ap.parse_args()
    plan = prepare(args.snapshot, args.clip, args.output)
    print(json.dumps({"clip": plan["clip"], "passed": plan["passed"],
                      "candidate_files": [r["path"] for r in plan["file_removal_candidates"]],
                      "remaining_movies": len(plan["remaining_original_conversions"]),
                      "card_writes": False}, indent=2))


if __name__ == "__main__":
    main()
