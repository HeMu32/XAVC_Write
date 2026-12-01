"""Compare saved camera-deletion snapshots without accessing a live card.

Usage: python tools/observe_sd_delete.py --before SNAP --after SNAP
    --output analysis/NEW.json.
Replays inferred targets in sorted and reverse order in host memory and runs
original sidb Delete instructions. The actual deletion order is not inferred.
Header 0x8010 is an explicitly separate observation, never silently normalized.
"""
import argparse
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import struct
from xml.etree import ElementTree as ET

from analyze_sd_repair import array_inventory, changed_ranges, verify_saved_metadata
from compare_sd_snapshots import compare, read_manifest
from emulate_sidb_converter import RecordConverter
from emulate_sidb_delete import DeleteEngine
from investigate_repair_time import MASK
from list_sd_clips import enumerate_clips
from plan_sd_delete import selected_assets
from sd_catalog_evidence import header_time
from sd_delete_model import delete_movie, remove_material
from sony_db import fix_checksums, inventory
from sony_umid import creation_time
from stage_sd_catalog import packed_header_time


ROOT = Path(__file__).resolve().parents[1]
DB = "PRIVATE/DATABASE/DATABASE.BIN"
MP = "PRIVATE/M4ROOT/MEDIAPRO.XML"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def decoded_stamp(data, offset):
    value = header_time(data, offset)
    return datetime(value["year"], value["month"], value["day"], value["hour"],
                    value["minute"], value["second"], value["millisecond"] * 1000,
                    tzinfo=timezone(timedelta(minutes=value["timezone_minutes"])))


def database_comparison(expected, actual):
    """Expose raw mismatches first; isolate only the named header field."""
    raw_ranges = changed_ranges(expected, actual)
    adjusted = bytearray(expected)
    adjusted[0x8010:0x8018] = actual[0x8010:0x8018]
    fix_checksums(adjusted)
    return {
        "raw_entire_database_equal": expected == actual,
        "raw_mismatch_ranges": raw_ranges,
        "raw_mismatch_bytes": sum(x != y for x, y in zip(expected, actual)),
        "isolated_observed_header_field": {"start": "0x8010", "length": 8,
                                         "expected_hex": expected[0x8010:0x8018].hex(),
                                         "actual_hex": actual[0x8010:0x8018].hex()},
        "equal_after_observed_8010_and_recomputed_checksums": bytes(adjusted) == actual,
        "remaining_mismatch_ranges": changed_ranges(bytes(adjusted), actual),
        "adjusted_bytes_written_to_card_or_snapshot": False,
    }


def xml_comparison(before, after, clips):
    """Separate exact byte equality from XML meaning and whitespace changes."""
    projected = before
    spans = []
    for clip in clips:
        projected, details = remove_material(projected, clip)
        spans.append({"clip": clip, **details})
    old_tree, new_tree = ET.fromstring(projected), ET.fromstring(after)
    old_stamp, new_stamp = old_tree.get("createdAt"), new_tree.get("createdAt")
    if old_stamp is None or new_stamp is None:
        raise ValueError("Expected explicit MediaProfile createdAt attributes")
    old_token = ('createdAt="' + old_stamp + '"').encode()
    new_token = ('createdAt="' + new_stamp + '"').encode()
    if projected.count(old_token) != 1 or after.count(new_token) != 1:
        raise ValueError("Ambiguous MediaProfile root time byte token")
    stamp_adjusted = projected.replace(old_token, new_token, 1)

    def semantic(node, root=False):
        attrs = dict(node.attrib)
        if root:
            attrs.pop("createdAt", None)
        return {"tag": node.tag, "attributes": attrs,
                "text": (node.text or "").strip(),
                "tail": (node.tail or "").strip(),
                "children": [semantic(child) for child in node]}

    def nonblank_lines(data):
        return b"".join(line for line in data.rstrip().splitlines() if line.strip())

    return {
        "removed_material_spans_in_successive_buffers": spans,
        "raw_equals_span_removal": projected == after,
        "equals_after_only_root_createdAt": stamp_adjusted == after,
        "equals_after_root_createdAt_and_ignoring_blank_lines":
            nonblank_lines(stamp_adjusted) == nonblank_lines(after),
        "all_remaining_xml_semantics_except_root_createdAt_match":
            semantic(old_tree, True) == semantic(new_tree, True),
        "root_createdAt_before_after": [old_stamp, new_stamp],
        "projected_size": len(projected), "actual_size": len(after),
        "before_size": len(before),
        "before_trailing_whitespace_bytes": len(before) - len(before.rstrip()),
        "after_trailing_whitespace_bytes": len(after) - len(after.rstrip()),
    }


def time_provenance(data, records):
    rows = []
    target = struct.unpack_from("<Q", data, 0x8010)[0]
    for row in records.values():
        if row["type"] != 0:
            continue
        stamp = creation_time(bytes.fromhex(row["hex"]))
        packed = packed_header_time(stamp)
        rows.append({"record": row["index"], "content_type": row["content_type"],
                     "number": row["clip_number"], "creation": stamp.isoformat(),
                     "packed_creation": hex(packed), "masked_key": packed & MASK,
                     "equals_header_8010": target == packed})
    maximum = max(row["masked_key"] for row in rows) if rows else None
    return {"header": header_time(data, 0x8010),
            "matching_content_creation_times": [r for r in rows if r["equals_header_8010"]],
            "masked_maximum_content_creation_times":
                [r for r in rows if r["masked_key"] == maximum],
            "mask": hex(MASK),
            "scope": "Value provenance only; not proof which camera caller updated the header, a repair operation, or a camera-clock change"}


def bind_read_evidence(report, after, profile_path, hashes_path, reference_paths):
    """Bind independent reads without turning historical hashes into a new baseline."""
    sources = []

    def read(path):
        data = path.read_bytes()
        sources.append({"path": str(path), "sha256": digest(data)})
        return json.loads(data)

    profile, hashes = read(profile_path), read(hashes_path)
    if (Path(profile["snapshot"]).resolve() != after or
            profile["profile_sha256"] != digest((after / MP).read_bytes()) or
            profile["firmware_sha256"] != report["firmware_sha256"]):
        raise ValueError("Profile reader report is not bound to observed metadata/firmware")
    captured = read_manifest(after, "_skipped_media_manifest.csv")
    entries = {r["relative_path"]: r for r in hashes["entries"]}
    if (Path(hashes["snapshot"]).resolve() != after or
            hashes["snapshot_media_manifest_sha256"] != digest(
                (after / "_skipped_media_manifest.csv").read_bytes()) or
            len(entries) != len(hashes["entries"]) or set(entries) != set(captured) or
            any((int(captured[name]["size"]), int(captured[name]["last_write_time_ns"])) !=
                (row["size"], row["last_write_time_ns"]) for name, row in entries.items())):
        raise ValueError("Media hashes are not bound to observed capture inventory")
    refs = {}
    for path in reference_paths:
        value = read(path)
        rows = value["entries"] if "entries" in value else value["selected_media"]
        for row in rows:
            refs[row["relative_path"]] = {**row, "reference_report": str(path)}
    matched = []
    for name, row in sorted(entries.items()):
        if name in refs:
            matched.append({"path": name, "sha256": row["sha256"],
                            "reference_sha256": refs[name]["sha256"],
                            "reference_report": refs[name]["reference_report"],
                            "matches": row["sha256"] == refs[name]["sha256"]})
    result = profile["result"]
    checks = {
        "observed_profile_original_load_and_all_queries_succeed":
            result["initialized_return"] == result["load_return"] == 0 and
            result["original_executable_sections_unchanged"] and
            len(result["materials"]) == report["movie_counts"][1] and
            all(r["original_find_return"] == r["original_clip_info_return"] == 0
                for r in result["materials"]),
        "observed_profile_original_query_set_matches_remaining_movies":
            {r["clip"] for r in result["materials"]} ==
            {f"C{r['number']:04d}" for r in report["remaining_original_content_conversions"]
             if r["content_type"] == 2},
        "all_captured_media_hashes_completed":
            hashes["passed"] and not hashes["errors"] and
            hashes["media_count"] == hashes["expected_media_count"] == len(entries),
        "all_available_historical_media_hashes_match":
            bool(matched) and all(r["matches"] for r in matched),
    }
    report["independent_read_evidence"] = {
        "sources": sources, "profile_query_count": len(result["materials"]),
        "media_count_hashed": len(entries), "bytes_hashed": hashes["bytes_hashed"],
        "historical_hash_comparisons": matched,
        "media_without_historical_hash": sorted(entries.keys() - refs.keys()),
        "card_writes": False,
        "scope": "Prior reports are historical references, not a full immediate pre-delete media hash baseline. Read-side success is not camera playback."}
    report["checks"].update(checks)
    report["passed"] = all(report["checks"].values())


def observe(before, after, firmware):
    integrity = [verify_saved_metadata(path) for path in (before, after)]
    if not all(row["passed"] for row in integrity):
        raise ValueError("Snapshot metadata integrity failure")
    delta = compare(before, after)
    old, new = [(path / DB).read_bytes() for path in (before, after)]
    old_records, new_records = [{r["index"]: r for r in inventory(data)}
                                for data in (old, new)]
    old_movies, new_movies = [{r["clip_number"]: r for r in rows.values()
                               if r.get("content_type") == 2}
                              for rows in (old_records, new_records)]
    numbers = sorted(old_movies.keys() - new_movies.keys())
    if not numbers or new_movies.keys() - old_movies.keys():
        raise ValueError("Expected removed movies and no added movies")
    clips = [f"C{number:04d}" for number in numbers]
    listing = enumerate_clips(before)
    metadata, media = [read_manifest(before, filename) for filename in
                       ("_metadata_manifest.csv", "_skipped_media_manifest.csv")]
    resources, expected_metadata, expected_media = [], [], []
    for clip in clips:
        row, assets = selected_assets(listing, clip)
        for asset in assets:
            name = asset["path"]
            if (name in metadata) == (name in media):
                raise ValueError("Resource must have one capture manifest entry")
            (expected_metadata if name in metadata else expected_media).append(name)
            resources.append({"clip": clip, "path": name,
                              "size": int((metadata if name in metadata else media)[name]["size"])})
    stamp = decoded_stamp(new, 0x8018)
    engine = DeleteEngine(firmware)
    working, reverse = old, old
    steps = []
    for number in numbers:
        index = old_movies[number]["index"]
        expected, details = delete_movie(working, index, stamp)
        actual, result = engine.delete(working, index, stamp)
        steps.append({**details, **result, "host_entire_database_equals_original": actual == expected,
                      "result_sha256": digest(actual)})
        if result["return_u32"] or actual != expected:
            raise ValueError("Original deletion disagrees with model")
        working = actual
    for number in reversed(numbers):
        reverse, _ = delete_movie(reverse, old_movies[number]["index"], stamp)
    database = database_comparison(working, new)
    xml = xml_comparison((before / MP).read_bytes(), (after / MP).read_bytes(), clips)
    before_arrays, after_arrays = [array_inventory(rows)
                                   for rows in (old_records, new_records)]
    changed_arrays = []
    for index in sorted(old_records.keys() & new_records.keys()):
        row, updated = old_records[index], new_records[index]
        if row["type"] == 3 and row["hex"] != updated["hex"]:
            a, b = bytes.fromhex(row["hex"]), bytes.fromhex(updated["hex"])
            changed_arrays.append({
                "record": index, "reference_count_before_after":
                    [struct.unpack_from("<I", raw, 8)[0] for raw in (a, b)],
                "slot_bitmap_unchanged": a[6:8] == b[6:8],
                "slot_payloads_unchanged": a[12:158] == b[12:158],
                "changed_ranges": changed_ranges(a, b)})
    converter = RecordConverter(firmware)
    conversions = []
    for index, row in sorted(new_records.items()):
        if row["type"] != 0:
            continue
        converter.load(old)
        baseline = converter.convert(index)
        converter.load(new)
        result = converter.convert(index)
        conversions.append({"record": index, "content_type": row["content_type"],
                            "number": row["clip_number"], "return_u32": result["return_u32"],
                            "nested_returns": result["original_reader_returns"],
                            "before_return_u32": baseline["return_u32"],
                            "before_nested_returns": baseline["original_reader_returns"],
                            "full_converted_output_unchanged":
                                result["record_info_hex"] == baseline["record_info_hex"],
                            "nested_returns_unchanged":
                                result["original_reader_returns"] == baseline["original_reader_returns"],
                            "paths": result["restored_paths"]})
    surviving_content = [index for index, row in old_records.items()
                          if row["type"] == 0 and index in new_records]
    supports = [index for index, row in old_records.items() if row["type"] in (1, 2)]
    checks = {
        "only_expected_metadata_removed_and_two_catalogs_changed": delta["metadata"] == {
            "added": [], "removed": sorted(expected_metadata), "changed": [DB, MP]},
        "only_expected_media_removed_no_remaining_size_mtime_changes":
            delta["media_size_mtime_inventory"] == {
                "added": [], "removed": sorted(expected_media), "changed": []},
        "same_targets_removed_from_mediapro_no_survivor_material_changes":
            delta["mediapro"]["removed"] == [f"./CLIP/{clip}.MP4" for clip in clips] and
            not delta["mediapro"]["added"] and not delta["mediapro"]["modified_existing"],
        "original_replay_steps_match_model": all(
            r["host_entire_database_equals_original"] and
            r["original_executable_sections_unchanged"] and r["return_u32"] == 0
            for r in steps),
        "sorted_and_reverse_model_orders_equal_at_same_supplied_final_time": working == reverse,
        "database_matches_deletion_except_explicit_8010_and_checksum":
            database["equal_after_observed_8010_and_recomputed_checksums"],
        "remaining_xml_semantics_except_root_createdAt_unchanged":
            xml["all_remaining_xml_semantics_except_root_createdAt_match"],
        "all_surviving_content_records_unchanged": all(
            old_records[i]["hex"] == new_records[i]["hex"] for i in surviving_content),
        "all_path_and_video_support_records_preserved": all(
            i in new_records and old_records[i]["hex"] == new_records[i]["hex"] for i in supports),
        "all_array_refcounts_and_occupied_owners_valid": all(
            a["reference_count_matches"] and a["owners_point_to_occupied_slots"]
            for view in (before_arrays, after_arrays) for a in view["arrays"]),
        "all_remaining_original_content_top_level_conversions_succeed": all(
            r["return_u32"] == 0 for r in conversions),
        "all_remaining_movie_nested_reads_succeed": all(
            all(n["return_u32"] == 0 for n in r["nested_returns"])
            for r in conversions if r["content_type"] == 2),
        "all_remaining_original_outputs_and_nested_returns_unchanged": all(
            r["full_converted_output_unchanged"] and r["nested_returns_unchanged"]
            for r in conversions),
        "header_and_remaining_record_checksums_valid":
            all(delta["database"][key] for key in (
                "before_header_checksums_pass", "after_header_checksums_pass",
                "non_root_record_checksums_pass")),
    }
    return {
        "observation_schema": 1, "before": str(before), "after": str(after),
        "saved_metadata_integrity": integrity, "card_access": False, "card_writes": False,
        "firmware_sha256": digest(firmware.read_bytes()),
        "source_database_sha256": digest(old), "after_database_sha256": digest(new),
        "removed_clips_inferred_from_snapshots": clips,
        "actual_camera_deletion_order_or_batch_mode": "NOT_REPORTED",
        "other_camera_operations_between_snapshots": "NOT_REPORTED",
        "removed_resources": resources, "removed_resource_bytes": sum(r["size"] for r in resources),
        "movie_counts": [len(old_movies), len(new_movies)],
        "content_counts": [list(struct.unpack_from("<3I", raw, 0x7c80)) for raw in (old, new)],
        "active_record_counts": [len(old_records), len(new_records)],
        "changed_database_bytes": delta["database"]["changed_byte_count"],
        "replay_clock_from_observed_final_8018": stamp.isoformat(),
        "replay_time_is_not_claimed_as_each_actual_deletion_time": True,
        "original_replay_steps": steps, "database_model_comparison": database,
        "header_8010_provenance": time_provenance(new, new_records),
        "changed_shared_arrays": changed_arrays,
        "array_inventory_before": before_arrays, "array_inventory_after": after_arrays,
        "mediapro_comparison": xml,
        "remaining_original_content_conversions": conversions,
        "remaining_nested_nonzero_statuses": [
            {"record": row["record"], "content_type": row["content_type"],
             "number": row["number"], "before_and_after_returns_identical":
                 row["nested_returns_unchanged"],
             "nonzero_reads": [r for r in row["nested_returns"] if r["return_u32"]]}
            for row in conversions if any(r["return_u32"] for r in row["nested_returns"])],
        "checks": checks, "passed": all(checks.values()),
        "camera_remaining_listing_or_playback": "NOT_TESTED_THIS_OBSERVATION",
        "limitations": [
            "Actual deletion order, batch mode and additional camera operations were not supplied.",
            "Six deletion steps use the same observed final time; this does not recover intermediate times.",
            "Raw predicted database may differ: isolated 0x8010 is displayed, not attributed to sidb Delete.",
            "Media snapshots inventory size/mtime, not contents. Independent hash comparisons are separate.",
            "No last-reference release occurred unless shown in original_replay_steps.",
            "Observed camera deletion is not a successful test of a host real-card deletion executor.",
        ],
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--before", required=True)
    ap.add_argument("--after", required=True)
    ap.add_argument("--firmware", default="firmware/m4-v602/usr/lib/libmpr.so")
    ap.add_argument("--output", required=True)
    ap.add_argument("--profile-reader-report")
    ap.add_argument("--media-hashes")
    ap.add_argument("--reference-hashes", action="append", default=[])
    args = ap.parse_args()
    before, after, firmware, output = [Path(value).resolve() for value in
                                      (args.before, args.after, args.firmware, args.output)]
    if (any(not p.is_relative_to(ROOT / "backup") for p in (before, after)) or
            not firmware.is_relative_to(ROOT / "firmware") or
            not output.is_relative_to(ROOT / "analysis") or output.exists()):
        raise ValueError("Use saved workspace snapshots, local firmware and a fresh analysis report")
    report = observe(before, after, firmware)
    if bool(args.profile_reader_report) != bool(args.media_hashes):
        raise ValueError("Supply both independent reader and media hash reports")
    if args.profile_reader_report:
        reports = [Path(value).resolve() for value in
                   (args.profile_reader_report, args.media_hashes, *args.reference_hashes)]
        if any(not path.is_relative_to(ROOT / "analysis") for path in reports):
            raise ValueError("Independent reports must be saved workspace analysis files")
        bind_read_evidence(report, after, reports[0], reports[1], reports[2:])
    with output.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(report, stream, indent=2)
    print(json.dumps({key: report[key] for key in (
        "removed_clips_inferred_from_snapshots", "movie_counts", "content_counts",
        "changed_database_bytes", "checks", "passed")}, indent=2))
    if not report["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
