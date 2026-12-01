"""Permissive SD clip union: files/inventories, DATABASE and MEDIAPRO.

Usage: python tools/list_sd_clips.py --snapshot SAVED --output REPORT.json
   or --card F:/ (captures a new metadata snapshot first).
No entry is hidden for checksum, metadata or media-inspection failures.
Warnings describe possible listing/playback/rebuild risks, not camera verdicts.
"""
import argparse
import csv
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import struct
import subprocess
import sys
from urllib.parse import unquote, urlsplit
from xml.parsers import expat

from sony_db import check_regions, checksum
from sony_mp4 import MP4
from sd_catalog_evidence import restore_path_template


BASE = "PRIVATE/M4ROOT"
CLIP_RE = re.compile(r"^C(\d{4})(?:\.MP4|M\d{2}\.XML|T\d{2}\.JPG|S\d{2}\.MP4)$", re.I)


def uri_path(uri):
    parsed = urlsplit(uri)
    value = unquote(parsed.path)
    if (parsed.scheme or parsed.netloc or parsed.query or parsed.fragment or
            "\\" in value or "\0" in value or ".." in PurePosixPath(value).parts):
        raise ValueError("Unsafe/nonlocal metadata URI")
    result = PurePosixPath(value.lstrip("/")) if value.startswith("/") else PurePosixPath(BASE) / value
    if not result.is_relative_to(PurePosixPath(BASE)):
        raise ValueError("URI outside M4ROOT")
    return result.as_posix()


def safe_xml(raw, start, end=None):
    parser = expat.ParserCreate(namespace_separator="|")
    parser.StartElementHandler = lambda name, attrs: start(name.rsplit("|", 1)[-1], attrs)
    if end is not None:
        parser.EndElementHandler = lambda name: end(name.rsplit("|", 1)[-1])

    def reject(*args):
        raise ValueError("DTD/external entities not inspected")

    parser.StartDoctypeDeclHandler = reject
    parser.ExternalEntityRefHandler = reject
    parser.EntityDeclHandler = reject
    parser.Parse(raw.rstrip(b" \0"), True)


def loose_database(data):
    """Bound salvage by actual allocation and bitmap, not untrusted counts."""
    warnings, records = [], {}
    if len(data) < 0x10000:
        return {}, ["DATABASE_TRUNCATED_OR_UNSUPPORTED"]
    stride, capacity = struct.unpack_from("<I", data, 0x30)[0], struct.unpack_from("<I", data, 0x44)[0]
    if stride != 160:
        return {}, ["DATABASE_STRIDE_UNSUPPORTED_NO_RECORD_GUESS"]
    limit = min(capacity, (len(data) - 0x10000) // 160, (0x7c00 - 0x4000) * 8)
    if limit != capacity:
        warnings.append("DATABASE_ALLOCATION_TRUNCATED")
    if not all(row["valid"] for row in check_regions(data)):
        warnings.append("DATABASE_HEADER_CHECKSUM_INVALID")
    for index in range(limit):
        if not data[0x4000 + index // 8] >> (index % 8) & 1:
            continue
        raw = data[0x10000 + index * 160:0x10000 + (index + 1) * 160]
        records[index] = {"index": index, "type": raw[0] & 15,
                          "checksum_valid": checksum(raw[:158], 0xfff1) ==
                          struct.unpack_from("<H", raw, 158)[0],
                          "hex": raw.hex(), "content_type": raw[7] & 15,
                          "clip_number": struct.unpack_from("<H", raw, 14)[0] >> 2}
    return records, warnings


def captured_files(root):
    saved = (root / "_snapshot.json").is_file()
    result = {}
    if saved:
        for filename in ("_metadata_manifest.csv", "_skipped_media_manifest.csv"):
            with (root / filename).open(encoding="utf-8-sig", newline="") as stream:
                for row in csv.DictReader(stream):
                    name = row["relative_path"]
                    if (".." in PurePosixPath(name).parts or "\\" in name or
                            ":" in name or name.startswith("/")):
                        raise ValueError("Unsafe saved manifest path")
                    result[name.casefold()] = {
                        "path": name, "bytes": int(row["size"]),
                        "last_write_time_ns": int(row["last_write_time_ns"]),
                        "presence_basis": "SAVED_CAPTURE_NOT_CURRENT_CARD"}
    else:
        for path in (root / BASE).rglob("*"):
            if path.is_file():
                stat = path.stat()
                name = path.relative_to(root).as_posix()
                result[name.casefold()] = {"path": name, "bytes": stat.st_size,
                                          "last_write_time_ns": stat.st_mtime_ns,
                                          "presence_basis": "FILESYSTEM_READ"}
    return saved, result


def inspect_media(path):
    media = None
    result = {"full_software_or_hardware_decode": False}
    try:
        # Own the mapping even when narrow-parser construction fails.
        media = MP4.__new__(MP4)
        media.__init__(path)
        videos = [track for track in media.tracks if track.handler == "vide"]
        result["tracks"] = [{"handler": t.handler, "codec": t.codec,
                             "samples": len(t.sizes)} for t in media.tracks]
        if len(videos) == 1 and videos[0].codec == "avc1":
            avcc = videos[0].avcc()
            result["avc_nal_length_bytes"] = (avcc[4] & 3) + 1
        metadata = next((box for box in media.top if box.kind == "meta"), None)
        if metadata:
            xml = media.child(metadata, "xml ", 4)
            values = {}
            safe_xml(media.payload(xml)[4:], lambda name, attrs:
                     values.update(attrs) if name == "VideoFrame" else None)
            result["embedded_video_frame"] = values
        result["narrow_parser_completed"] = True
    except Exception as error:
        result["narrow_parser_completed"] = False
        result["error_type"] = type(error).__name__
        result["unsupported_or_malformed"] = str(error)
    finally:
        if media is not None:
            if hasattr(media, "buf"):
                media.buf.close()
            if hasattr(media, "file"):
                media.file.close()
    return result


def enumerate_clips(root, inspect=False):
    root = Path(root).resolve()
    saved, files = captured_files(root)
    clips, errors, unassigned = {}, [], []

    def ensure(identity):
        return clips.setdefault(identity, {
            "clip": identity, "sources": [], "assets": [], "database_records": [],
            "materials": [], "listing_risks": [], "playback_risks": [],
            "repair_rebuild_risks": [], "camera_listing": "NOT_DETERMINED",
            "camera_playback": "NOT_DETERMINED"})

    def add_asset(entry, name, source):
        if not any(asset["path"].casefold() == name.casefold() for asset in entry["assets"]):
            captured = files.get(name.casefold())
            entry["assets"].append({**(captured or {"path": name, "bytes": None}),
                                    "captured_or_present": captured is not None,
                                    "association": source})

    for row in files.values():
        name = row["path"]
        if not name.casefold().startswith((BASE + "/").casefold()):
            continue
        match = CLIP_RE.fullmatch(PurePosixPath(name).name)
        if match:
            entry = ensure(f"C{int(match[1]):04d}")
            if "files" not in entry["sources"]:
                entry["sources"].append("files")
            add_asset(entry, name, "filename_number_association_not_deletion_authority")
        elif name.casefold().startswith((BASE + "/CLIP/").casefold()) and name.lower().endswith(".mp4"):
            entry = ensure("path:" + name)
            entry["sources"].append("files")
            entry["listing_risks"].append("NONSTANDARD_CLIP_FILENAME")
            add_asset(entry, name, "main_directory_nonstandard_media")
        elif name.lower().endswith((".mp4", ".mov", ".mxf")):
            unassigned.append(row)
    db_path = root / "PRIVATE/DATABASE/DATABASE.BIN"
    records, db_warnings = {}, []
    database_hash = None
    if db_path.is_file():
        try:
            raw = db_path.read_bytes()
            database_hash = hashlib.sha256(raw).hexdigest()
            records, db_warnings = loose_database(raw)
        except (OSError, ValueError, struct.error) as error:
            db_warnings.append("DATABASE_UNREADABLE: " + str(error))
    else:
        db_warnings.append("DATABASE_MISSING")
    for index, row in records.items():
        if row["type"] != 0 or row["content_type"] not in (2, 3):
            continue
        entry = ensure(f"C{row['clip_number']:04d}")
        if "database" not in entry["sources"]:
            entry["sources"].append("database")
        raw = bytes.fromhex(row["hex"])
        view = {"index": index, "checksum_valid": row["checksum_valid"],
                "flags": hex(raw[6]), "content_type": row["content_type"], "paths": []}
        if not row["checksum_valid"]:
            entry["listing_risks"].append("DATABASE_RECORD_CHECKSUM_INVALID")
        for short, bit, expected_type, label in (
                (0x58, 4, 2, "VIDEO"), (0x5a, 5, 3, "IDENTITY")):
            reference = struct.unpack_from("<H", raw, short)[0] | ((raw[0x5c] >> bit & 1) << 16)
            support = records.get(reference)
            if reference and (not support or support["type"] != expected_type or
                              not support["checksum_valid"]):
                entry["listing_risks"].append("DATABASE_" + label + "_REFERENCE_INVALID")
        for field in range(4):
            reference = struct.unpack_from("<H", raw, 0x50 + 2 * field)[0] | ((raw[0x5c] >> field & 1) << 16)
            if reference == 0:
                continue
            try:
                name = restore_path_template(records, reference).replace(
                    "C****", entry["clip"]).replace("c****", entry["clip"])
                name = uri_path(name)
                add_asset(entry, name, f"database_path_{field}")
                view["paths"].append(name)
            except (ValueError, UnicodeError, KeyError, struct.error) as error:
                entry["listing_risks"].append("DATABASE_PATH_UNRESOLVED: " + str(error))
        entry["database_records"].append(view)
    errors.extend(db_warnings)
    current = None

    def material_start(name, attrs):
        nonlocal current
        if name == "Material":
            uri = attrs.get("uri", "")
            try:
                path = uri_path(uri)
                match = re.fullmatch(r"C(\d{4})\.MP4", PurePosixPath(path).name, re.I)
                path = files.get(path.casefold(), {}).get("path", path)
                identity = f"C{int(match[1]):04d}" if match else "path:" + path
                current = ensure(identity)
                add_asset(current, path, "mediapro_material")
            except ValueError:
                current = ensure("uri:" + uri)
                current["listing_risks"].append("UNSAFE_OR_NONLOCAL_MEDIAPRO_URI")
            if "mediapro" not in current["sources"]:
                current["sources"].append("mediapro")
            current["materials"].append(dict(attrs))
        elif name in ("RelevantInfo", "Proxy") and current is not None and "uri" in attrs:
            try:
                add_asset(current, uri_path(attrs["uri"]), "mediapro_" + name.lower())
            except ValueError:
                current["listing_risks"].append("UNSAFE_RELATED_URI")

    def material_end(name):
        nonlocal current
        if name == "Material":
            current = None
    mediapro = root / (BASE + "/MEDIAPRO.XML")
    if mediapro.is_file():
        try:
            safe_xml(mediapro.read_bytes(), material_start, material_end)
        except (OSError, ValueError, expat.ExpatError) as error:
            errors.append("MEDIAPRO_PARTIAL_OR_UNREADABLE: " + str(error))
    else:
        errors.append("MEDIAPRO_MISSING")
    for entry in clips.values():
        if not entry["database_records"]:
            entry["listing_risks"].append("NO_ACTIVE_DATABASE_MOVIE_RECORD")
        if len(entry["database_records"]) > 1:
            entry["listing_risks"].append("DUPLICATE_ACTIVE_DATABASE_MOVIE_RECORDS")
        if not entry["materials"]:
            entry["listing_risks"].append("NO_MEDIAPRO_MATERIAL_UNCERTAIN_UI_EFFECT")
        if len(entry["materials"]) > 1:
            entry["listing_risks"].append("DUPLICATE_MEDIAPRO_MATERIALS")
        if db_warnings:
            entry["listing_risks"].extend(db_warnings)
        main = next((asset for asset in entry["assets"]
                     if asset["path"].lower().endswith("/" + entry["clip"].lower() + ".mp4")), None)
        if main is None and entry["clip"].startswith("path:"):
            main = entry["assets"][0]
        if main is None or not main["captured_or_present"]:
            entry["listing_risks"].append("MAIN_MEDIA_MISSING_OR_UNRESOLVED")
        codecs = [row.get("videoType") for row in entry["materials"]]
        for asset in entry["assets"]:
            if asset["path"].lower().endswith(".xml") and asset["captured_or_present"]:
                path = root / asset["path"]
                if not path.is_file():
                    continue
                try:
                    safe_xml(path.read_bytes(), lambda name, attrs:
                             codecs.append(attrs.get("videoCodec")) if name == "VideoFrame" else None)
                except (OSError, ValueError, expat.ExpatError) as error:
                    entry["repair_rebuild_risks"].append("SIDECAR_XML_NOT_INSPECTED: " + str(error))
        if inspect and main and (root / main["path"]).is_file():
            details = inspect_media(root / main["path"])
            entry["media_inspection"] = details
            codecs.append(details.get("embedded_video_frame", {}).get("videoCodec"))
            if details.get("avc_nal_length_bytes") not in (None, 4):
                entry["playback_risks"].append("AVC_NAL_LENGTH_DIFFERS_FROM_TESTED_FOUR_BYTE_PATH")
            if not details["narrow_parser_completed"]:
                entry["playback_risks"].append("NARROW_PARSER_UNSUPPORTED_OR_MALFORMED_NOT_A_CAMERA_VERDICT")
        if any(codec == "AVC_1920_1080_HP@L40" for codec in codecs):
            entry["repair_rebuild_risks"].append("KNOWN_NONCANONICAL_L40_NAME_EXPECT_L4")
        for field in ("listing_risks", "playback_risks", "repair_rebuild_risks"):
            entry[field] = sorted(set(entry[field]))
    return {"root": str(root), "saved_snapshot_mode": saved,
            "source_scope": "CAPTURED_STATE_NOT_CURRENT_CARD" if saved else "READ_ONLY_FILESYSTEM",
            "database_sha256": database_hash, "clip_count": len(clips),
            "clips": [clips[key] for key in sorted(clips)],
            "global_diagnostics": errors, "unassigned_media": unassigned,
            "card_writes": False, "validation_policy": "UNION_WITH_WARNINGS_NEVER_HIDE_FAILED_ENTRIES",
            "warnings_are_not_physical_camera_verdicts": True}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    sources = ap.add_mutually_exclusive_group(required=True)
    sources.add_argument("--snapshot")
    sources.add_argument("--card")
    ap.add_argument("--inspect-media", action="store_true")
    ap.add_argument("--output", required=True)
    args = ap.parse_args()
    root = Path(args.snapshot or args.card).resolve()
    if args.snapshot and not (root / "_snapshot.json").is_file():
        raise ValueError("--snapshot requires an actual saved snapshot; use --card for live media")
    output = Path(args.output).resolve()
    if output == root or root in output.parents:
        raise ValueError("Output must not modify source")
    snapshot = None
    if args.card:
        workspace = Path(__file__).resolve().parents[1]
        run = subprocess.run([sys.executable, str(workspace / "tools/card_snapshot.py"),
                              "--card", str(root), "--output", str(workspace / "backup")],
                             check=True, capture_output=True, text=True)
        snapshot = json.loads(run.stdout)["snapshot"]
    report = enumerate_clips(root, args.inspect_media)
    report["fresh_pre_read_snapshot"] = snapshot
    with output.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(report, stream, indent=2)
    print(json.dumps({"clip_count": report["clip_count"],
                      "global_diagnostics": report["global_diagnostics"],
                      "with_listing_risks": [r["clip"] for r in report["clips"] if r["listing_risks"]],
                      "with_rebuild_risks": [r["clip"] for r in report["clips"] if r["repair_rebuild_risks"]]},
                     indent=2))


if __name__ == "__main__":
    main()
