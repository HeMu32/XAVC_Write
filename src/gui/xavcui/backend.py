"""UI service boundary for local preparation and explicit card commits."""
from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path

from .batch_commit import Payload, _absent, _card_scope, commit_card
from .browser import inspect_clip, reveal_clip, scan_card, thumbnail_bytes
from .edition import card_write_enabled, require_card_write
from .encode import (PRESETS as VIDEO_PRESETS, PROBE_PACKETS, encode_local, resolve_preset,
                     validate_input_color)
from .encode_options import (CUSTOM_BITRATES, CUSTOM_FRAME_RATES, CUSTOM_RESOLUTIONS,
                             X264_PRESETS, custom_preset_id)
from .paths import (app_data, artifact_version, checked_rel, limited, read_local_artifact,
                    real_root, tools, under, volume_id)

PRESETS = {
    key: f"{p.width} × {p.height} · {p.fps_num / 1001:.2f}p · {p.mbps} Mbps"
    for key, p in VIDEO_PRESETS.items()
}
PRESET_OPTIONS = {key: (p.height, p.fps_num, p.mbps) for key, p in VIDEO_PRESETS.items()}
_PRESERVABLE_CF_GAPS = {"Media file absent", "No XML Material", "No DB record",
                        "Referenced thumbnail absent"}


def _can_stage_catalogs(scan):
    if scan["state"] in {"healthy", "healthy_empty"}:
        return True
    return (scan["layout"] == "M4ROOT" and scan["state"] == "inconsistent" and not scan["issues"]
            and all(set(row["issues"]) <= _PRESERVABLE_CF_GAPS for row in scan["rows"]))


def _decode(ffmpeg, media, digest):
    subprocess.run([str(ffmpeg), "-hide_banner", "-nostdin", "-v", "error", "-xerror",
                    "-protocol_whitelist", "file", "-format_whitelist", "mov",
                    "-i", str(media), "-map", "0:v:0", "-map", "0:a:0", "-c:v",
                    "rawvideo", "-c:a", "pcm_s16be", "-f", "framemd5", str(digest)],
                   check=True, timeout=3600, stdin=subprocess.DEVNULL,
                   stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def _frame_signature(file):
    streams = {0: hashlib.sha256(), 1: hashlib.sha256()}
    counts = {0: 0, 1: 0}
    with file.open(encoding="ascii") as stream:
        for line in stream:
            if line.startswith("#"):
                continue
            index, _dts, pts, duration, length, digest = map(str.strip, line.split(","))
            key = int(index)
            if key == 0:
                streams[key].update(f"{pts},{duration},{length},{digest}\n".encode("ascii"))
            counts[key] += 1
    if not all(counts.values()):
        raise ValueError("The decoder did not produce both video and audio")
    return counts[0], streams[0].hexdigest()


def _pcm_signature(ffmpeg, media):
    result=subprocess.run([str(ffmpeg), "-hide_banner", "-nostdin", "-v", "error", "-xerror",
                          "-protocol_whitelist", "file", "-format_whitelist", "mov",
                          "-i", str(media), "-map", "0:a:0", "-c:a", "pcm_s16be",
                          "-f", "hash", "-hash", "SHA256", "-"], check=True, timeout=3600,
                          stdin=subprocess.DEVNULL, capture_output=True,
                          creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    algorithm, sep, digest=result.stdout.decode("ascii").strip().partition("=")
    if algorithm.upper()!="SHA256" or not sep or len(digest)!=64 or not all(c in "0123456789abcdef" for c in digest):
        raise ValueError("Audio decoder did not supply a SHA-256 signature")
    return digest


def _confirmed_local(selected=None):
    data = app_data()
    existing = real_root(data.parent)
    if sys.platform == "win32":
        import win32api
        mount = volume_id(existing)[0]
        if win32api.GetVolumeInformation(mount)[-1].casefold() != "ntfs":
            raise ValueError("Offline jobs require Windows local app data on NTFS")
    if selected:
        root=real_root(selected)
        if data.is_relative_to(root) or (volume_id(existing)==volume_id(root) and
                (root.parent==root or volume_id(root.parent)!=volume_id(root))):
            raise ValueError("A selected card cannot contain the local jobs directory")
    data.mkdir(exist_ok=True)
    jobs = under(real_root(data), "jobs")
    jobs.mkdir(exist_ok=True)
    return real_root(jobs)


def capture_write_target(card_root, expected_volume, *, backup_dir=None):
    from .snapshot import ROOTS

    root, mount = _card_scope(card_root, expected_volume)
    if backup_dir is None:
        backup_dir = _confirmed_local(root).parent/"snapshots"
    if not any(under(root, r+"/CLIP").is_dir() for r in ROOTS):
        raise ValueError("Initialize the card in the camera first")
    scan = scan_card(str(root), backup_dir=backup_dir)
    if scan["state"] == "uninitialized":
        raise ValueError("Initialize the card in the camera first")
    if not scan["snapshot"] or scan["saved_capture"] or not _can_stage_catalogs(scan):
        raise ValueError("The card needs an initialized, unambiguous XAVC-S catalog")
    _card_scope(root, mount)
    return scan


def write_journal_dir(card_root):
    parent = _confirmed_local(card_root).parent
    folder = under(parent, "card-writes")
    folder.mkdir(exist_ok=True)
    return real_root(folder)


def commit_prepared(job_dir, receipt_sha256, card_root, expected_volume):
    """Legacy verified-replay interface; new GUI jobs use commit_transfer."""
    from .preview_manifest import verify_review

    require_card_write()
    job = real_root(job_dir)
    jobs = _confirmed_local(card_root)
    if job.parent != jobs:
        raise ValueError("Select a job prepared by this application")
    review = verify_review(job, receipt_sha256)
    if review["snapshot"]["basis"] != "captured":
        raise ValueError("A saved capture cannot authorize a card write")
    scan = capture_write_target(card_root, expected_volume)
    clip = review["clip"]
    if (review["layout"] != scan["layout"] or review["snapshot"]["catalog_system_kind"]
            != scan["catalog_system_kind"]):
        raise ValueError("The card or clip allocation changed; prepare a new job")
    if int(clip[1:]) in scan["occupied"]:
        raise ValueError(f"The clip allocation changed: {clip} is reserved; prepare a new job")
    payloads = {r["target"]: Payload(under(job, r["local"]), **r["after"])
                for r in review["entries"]}
    before = {r["target"]: r["before"]["sha256"] for r in review["entries"] if r["before"]}
    result = commit_card(card_root, write_journal_dir(card_root), expected_volume=expected_volume,
                         layout=scan["layout"], clips=(clip,), payloads=payloads, before=before)
    return dict(result, snapshot=scan["snapshot"])


def _transfer_stage(job, destination, temp_dir, card):
    from .transfer import _stage_identity

    if destination == "card":
        stage = card.new_stage()
    elif temp_dir:
        folder = real_root(temp_dir)
        if os.name == "nt":
            import win32file
            if win32file.GetDriveType(folder.anchor) != 3:
                raise ValueError("Choose a temporary directory on a fixed local drive")
        if card and (volume_id(folder) == card.mount or folder.is_relative_to(card.root)):
            raise ValueError("Temporary files cannot use the selected card volume")
        stage = real_root(tempfile.mkdtemp(prefix="xavc-media-", dir=folder))
    else:
        stage = job / "media"
        stage.mkdir()
    return stage, _stage_identity(stage)


def prepare_transfer(input_file, preset_id, input_color, card_root=None, detailed=False, *,
                     x264_preset="slow", destination="temp", temp_dir=None,
                     min_mbps=None, max_mbps=None):
    """Encode and certify media before reading either catalog or allocating a clip."""
    if destination == "card":
        require_card_write()

    from .mux import build_candidate
    from .preview_manifest import fingerprint
    from .thumbnail import make_thumbnail, validate_thumbnail
    from .transfer import CardTarget, MEDIA_NAMES, _durable_new, _stage_identity, claim_path

    profile = resolve_preset(preset_id)
    if any(value is not None and (type(value) is not int or value != profile.mbps)
           for value in (min_mbps, max_mbps)):
        raise ValueError("XAVC-S CBR requires equal average, minimum and maximum bitrates")
    if x264_preset not in X264_PRESETS:
        raise ValueError("Unsupported x264 preset")
    if destination not in {"temp", "card"} or (destination == "card" and (not card_root or temp_dir)):
        raise ValueError("Invalid encode destination")
    if Path(input_file).suffix.casefold() == ".mxf":
        raise ValueError("MXF is inventory-only")
    validate_input_color(input_color)
    jobs = _confirmed_local(card_root)
    ff, probe = tools()
    card = None
    if card_root and card_write_enabled():
        card = CardTarget.open(card_root)
    # Initialization preflight checks names only, never reads or backs up a catalog.
    if destination == "card":
        from .catalog_stage import catalog_layout_paths
        from .snapshot import ROOTS

        roots = [root for root in ROOTS if under(card.storage, root).exists()]
        if len(roots) != 1:
            raise ValueError("Initialize the card in the camera first")
        directories, files = catalog_layout_paths(roots[0])
        for names, check in ((directories, Path.is_dir), (files, Path.is_file)):
            for name in names:
                if not check(under(card.storage, name)):
                    raise ValueError(f"Initialize the card in the camera first: missing or invalid {name}")
        claim = claim_path(write_journal_dir(card.root), card.mount)
        if not _absent(claim):
            raise ValueError(f"An earlier write to this card is unresolved: {claim}")
    stamp = datetime.now().astimezone().replace(microsecond=0)
    if card and (not 1900 <= stamp.year <= 2155
                 or stamp.utcoffset().total_seconds() % 1800
                 or not 0 <= int(stamp.timestamp()) + 2082844800 < (1 << 32)):
        raise ValueError("Current timezone or date is not representable in the camera catalog")
    job = Path(tempfile.mkdtemp(prefix="job-", dir=jobs))
    issues, files = [], []
    result = dict(job_dir=str(job), status="failed", issues=issues, files=files, writable=False,
                  destination=destination, requested_input_color_assumption=input_color,
                  encoding=dict(profile=preset_id, x264_preset=x264_preset,
                                average_mbps=profile.mbps, min_mbps=profile.mbps, max_mbps=profile.mbps))
    stage, identity = None, None
    try:
        stage, identity = _transfer_stage(job, destination, temp_dir, card)
        direct = destination == "card"
        result["asset_dir"] = str(stage)

        def check_stage():
            if direct:
                card.check()
            if _stage_identity(stage) != identity:
                raise ValueError("Encode destination changed")

        with tempfile.TemporaryDirectory(dir=stage, prefix=".encode-work-") as name:
            work = Path(name)
            check_stage()
            encoded = encode_local(Path(input_file), work, preset_id, input_color, ff, probe,
                                   x264_preset=x264_preset, guard_storage=check_stage,
                                   workspace_on_card=direct)
            result["resolved_input_color"] = encoded.source.color.report()
            result["input_audio"] = encoded.audio.report(encoded.source.first_pts)
            result["input_video_sample"] = dict(
                field_mode=encoded.source.field_mode, frames_sampled=encoded.source.decoded_frames,
                packet_limit=PROBE_PACKETS, deinterlace_format=encoded.source.deinterlace_format)
            check_stage()
            media = build_candidate(encoded.path, stage, preset_id, "C0000", stamp,
                                    unallocated=True, bound_volume=direct)
            thumbnail = stage / MEDIA_NAMES[2]
            make_thumbnail(encoded.path, thumbnail, ff, bound_volume=direct)
            expected = (media["mp4_fingerprint"], media["xml_fingerprint"],
                        validate_thumbnail(thumbnail))
            files.extend(str(stage / name) for name in MEDIA_NAMES)
            versions = [artifact_version(stage / name) for name in MEDIA_NAMES]
            signatures = []
            for path, label in ((encoded.path, "base"), (Path(media["mp4"]), "candidate")):
                check_stage()
                digest = work / (label + ".framemd5")
                _decode(ff, path, digest)
                signatures.append(_frame_signature(digest))
                if _pcm_signature(ff, path) != media["pcm_sha256"]:
                    raise ValueError("Decoded PCM differs from the structurally verified payload")
            if signatures[0] != signatures[1]:
                raise ValueError("Decoded video differs from the intermediate")
            check_stage()
            assets = {name: fingerprint(stage, name, expected_version=version)
                      for name, version in zip(MEDIA_NAMES, versions)}
            if tuple(assets.values()) != expected:
                raise ValueError("Encoded assets changed after validation")
        media.update(decoder_video_frames=signatures[0][0], decoder_video_sha256=signatures[0][1],
                     decoder_pcm_sha256=media["pcm_sha256"], thumbnail_fingerprint=expected[2])
        result.update(status="media_candidate", media=media)
        if card:
            card.check()
            raw = json.dumps(dict(schema=1, stage=str(stage), identity=identity,
                                  destination=destination, root=str(card.root), volume=card.mount,
                                  assets=assets, preset_id=preset_id, frames=media["frames"],
                                  umid=media["umid"], created=media["creation_time"],
                                  detailed=bool(detailed)), sort_keys=True).encode("utf-8")
            receipt = job / "transfer.json"
            _durable_new(receipt, raw)
            result.update(status="transfer_ready", write_target=dict(root=str(card.root), volume=card.mount),
                          offline_review=dict(path=str(receipt), sha256=hashlib.sha256(raw).hexdigest()))
            files.append(str(receipt))
        if not card and card_root:
            issues.append("This edition only prepares media, without reading or changing the selected catalog.")
    except (OSError, ValueError, RuntimeError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        result["status"] = "failed"
        issues.append(str(exc)[:4000])
        if stage is not None and identity is not None:
            try:
                check_stage()
                stage.rmdir()  # An owned empty directory only; never delete partial media.
                result.pop("asset_dir", None)
            except (OSError, ValueError):
                issues.append(f"Staging artifacts may remain at: {stage}")
    finally:
        report = job / "report.json"
        files.append(str(report))
        with report.open("x", encoding="utf-8") as stream:
            json.dump(result, stream, ensure_ascii=False, indent=2)
    return result


def commit_transfer(job_dir, receipt_sha256, card_root, expected_volume, *, expected_catalogs=None):
    from .catalog_stage import ClipSpec
    from .transfer import CardTarget, MEDIA_NAMES, place_and_update

    require_card_write()
    job = real_root(job_dir)
    if job.parent != _confirmed_local(card_root):
        raise ValueError("Select a job prepared by this application")
    raw = read_local_artifact(under(job, "transfer.json"), 64 << 10)
    if hashlib.sha256(raw).hexdigest() != receipt_sha256:
        raise ValueError("Transfer receipt changed")
    receipt = json.loads(raw)
    if not isinstance(receipt, dict) or type(receipt.get("detailed")) is not bool:
        raise ValueError("Invalid transfer receipt: expected a boolean detailed flag")
    detailed = receipt["detailed"]
    card = CardTarget.open(card_root, expected_volume)
    if (receipt["schema"] != 1 or receipt["root"] != str(card.root)
            or tuple(receipt["volume"]) != card.mount or receipt["destination"] not in {"card", "temp"}):
        raise ValueError("Card or transfer selection changed")
    direct = receipt["destination"] == "card"
    stage = real_root(receipt["stage"], bound_volume=direct)
    if not direct and (volume_id(stage) == card.mount or stage.is_relative_to(card.root)):
        raise ValueError("Temporary stage is on the target card")
    assets = {name: (receipt["assets"][name]["size"], receipt["assets"][name]["sha256"])
              for name in MEDIA_NAMES}
    spec = ClipSpec(receipt["preset_id"], receipt["frames"], receipt["umid"],
                    assets[MEDIA_NAMES[0]][0], assets[MEDIA_NAMES[2]][0],
                    datetime.fromisoformat(receipt["created"]),
                    datetime.now().astimezone().replace(microsecond=0))
    return place_and_update(card, write_journal_dir(card.root), stage, receipt["identity"],
                            assets, spec, direct=direct, detailed=detailed,
                            expected_catalogs=expected_catalogs)


def prepare_local(input_file, preset_id, input_color, card_root=None, detailed=False):
    from .mux import build_candidate
    from .preview_manifest import fingerprint
    from .thumbnail import make_thumbnail, validate_thumbnail

    if preset_id not in VIDEO_PRESETS:
        raise ValueError("Unknown preset")
    if Path(input_file).suffix.casefold() == ".mxf":
        raise ValueError("MXF is an inventory-only format and cannot be processed by XAVC-S Writer")
    validate_input_color(input_color)
    jobs = _confirmed_local(card_root)
    ff, probe = tools()
    scan = scan_card(card_root, backup_dir=jobs.parent/"snapshots") if card_root else None
    job = Path(tempfile.mkdtemp(prefix="job-", dir=jobs))
    issues = []
    files = []
    result = dict(job_dir=str(job), status="failed", issues=issues, files=files, writable=False,
                  requested_input_color_assumption=input_color)
    try:
        stamp = datetime.now().astimezone().replace(microsecond=0)
        occupied = set(scan.get("occupied", ())) if scan else set()
        clip = next((f"C{i:04d}" for i in range(1,10000) if i not in occupied), None)
        if not clip:
            raise ValueError("No free clip number")
        encoded = encode_local(Path(input_file), job, preset_id, input_color, ff, probe)
        base = encoded.path
        result["resolved_input_color"] = encoded.source.color.report()
        result["input_video_sample"] = dict(
            field_mode=encoded.source.field_mode, frames_sampled=encoded.source.decoded_frames,
            packet_limit=PROBE_PACKETS, deinterlace_format=encoded.source.deinterlace_format)
        result["input_audio"] = encoded.audio.report(encoded.source.first_pts)
        files.append(str(base))
        media = build_candidate(base, job, preset_id, clip, stamp)
        mp4 = Path(media["mp4"])
        sidecar = Path(media["xml"])
        files.extend([str(mp4), str(sidecar)])
        thumb = job / (clip + "T01.JPG")
        make_thumbnail(base, thumb, ff)
        files.append(str(thumb))
        media["thumbnail_fingerprint"] = validate_thumbnail(thumb)
        validated = {mp4.name: media["mp4_fingerprint"], sidecar.name: media["xml_fingerprint"],
                     thumb.name: media["thumbnail_fingerprint"]}
        versions = {path.name: artifact_version(path) for path in (mp4, sidecar, thumb)}
        signatures = []
        for path, label in ((base, "base"), (mp4, "candidate")):
            digest = job / (label + ".framemd5")
            _decode(ff, path, digest)
            signatures.append(_frame_signature(digest))
            files.append(str(digest))
        if signatures[0] != signatures[1]:
            raise ValueError("Decoded video frame hashes differ from the intermediate")
        if any(_pcm_signature(ff, path)!=media["pcm_sha256"] for path in (base, mp4)):
            raise ValueError("Decoded PCM differs from the intermediate or structural verification")
        assets = {}
        for name, expected in validated.items():
            assets[name] = fingerprint(job, name, expected_version=versions[name])
            if assets[name] != expected:
                raise ValueError(f"Prepared artifact differs from validated bytes: {name}")
        media["decoder_video_frames"]=signatures[0][0]
        media["decoder_video_sha256"]=signatures[0][1]
        media["decoder_pcm_sha256"]=media["pcm_sha256"]
        result.update(status="media_candidate", clip=clip, media=media)
        if scan:
            issues.append(f"Catalog state: {scan['state']}")
            if scan["inventory_only"]:
                issues.append(f"Inventory-only MXF files excluded from append: {len(scan['inventory_only'])}")
            if scan["saved_capture"]:
                issues.append("Catalog source is a saved offline fixture; no live card was inspected.")
            if detailed:
                issues.extend(scan["issues"])
                issues.extend(f"{r['name']}: {msg}" for r in scan["rows"] for msg in r["issues"])
            if not _can_stage_catalogs(scan):
                result["status"] = "catalog_rejected"
                issues.append("Catalog staging requires both readable catalogs and unambiguous references")
            else:
                try:
                    _stage_catalogs(scan, job, stamp, clip, media, assets, result)
                except (OSError, ValueError) as exc:
                    result["status"] = "catalog_rejected"
                    issues.append(str(exc)[:4000])
        if (result["status"] == "catalog_candidate" and not scan["saved_capture"]
                and card_write_enabled()):
            try:
                snapshot = real_root(scan["snapshot"])
                info = json.loads(limited(under(snapshot,"_snapshot.json"), 16*1024**2))
                target, mount = _card_scope(card_root, info["volume_id"])
                result["write_target"] = dict(root=str(target), volume=mount)
            except (OSError, ValueError, KeyError) as exc:
                issues.append(f"Write target unavailable: {exc}")
        if scan and scan["state"] == "uninitialized":
            issues.append("Initialize the card in the camera first.")
        issues.append("Nothing was written to a card. Camera playback remains untested.")
    except (OSError, ValueError, RuntimeError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        result["status"] = "failed"
        issues.append(str(exc)[:4000])
    finally:
        report = job / "report.json"
        files.append(str(report))
        with report.open("x", encoding="utf-8") as stream:
            json.dump(result, stream, ensure_ascii=False, indent=2)
    return result


def _stage_catalogs(scan, job, stamp, clip, media, assets, result):
    from .catalog_stage import ClipSpec, stage_catalog
    from .preview_manifest import REVIEW_LIMIT, REVIEW_PATH, fingerprint, planned_paths, review_bytes
    from .snapshot import DB, FIELDS, ROOTS

    root = real_root(scan["snapshot"])
    marker = limited(under(root, "_snapshot.json"), 16*1024**2)
    if scan["snapshot_evidence"].get("_snapshot.json") != hashlib.sha256(marker).hexdigest():
        raise ValueError("Snapshot marker changed after inspection")
    info = json.loads(marker)
    if (not isinstance(info,dict) or info.get("errors")!=[]
            or type(info.get("metadata_files")) is not int or type(info.get("skipped_media")) is not int
            or not isinstance(info.get("excluded"), list)):
        raise ValueError("Catalog staging requires a complete snapshot")
    relevant = tuple(r.casefold() for r in (*ROOTS, "PRIVATE/DATABASE"))
    for item in info["excluded"]:
        omitted = checked_rel(item).casefold()
        if any(omitted == prefix or omitted.startswith(prefix + "/") or prefix.startswith(omitted + "/")
               for prefix in relevant):
            raise ValueError("Catalog staging cannot use a snapshot with excluded catalog paths")

    def manifest(name):
        raw=limited(under(root,name),64*1024**2)
        if scan["snapshot_evidence"].get(name)!=hashlib.sha256(raw).hexdigest():
            raise ValueError("Snapshot inventory changed after inspection")
        reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
        expected = FIELDS + (["sha256"] if name == "_metadata_manifest.csv" else [])
        try:
            if reader.fieldnames != expected:
                raise ValueError(f"Unexpected snapshot inventory columns: {name}")
            for row in reader:
                if None in row or None in row.values():
                    raise ValueError(f"Malformed snapshot inventory row: {name}")
                yield row
        except csv.Error as exc:
            raise ValueError(f"Malformed snapshot inventory: {name}") from exc

    files, hashes = [], {}
    for name in ("_metadata_manifest.csv", "_skipped_media_manifest.csv"):
        count = 0
        for row in manifest(name):
            rel = checked_rel(row["relative_path"])
            if row.get("sha256"):
                hashes[rel.casefold()] = row["sha256"].casefold()
            files.append(rel)
            count += 1
        if count != info["metadata_files" if name=="_metadata_manifest.csv" else "skipped_media"]:
            raise ValueError("Incomplete saved inventory")
    directories = [checked_rel(row["relative_path"])
                   for row in manifest("_dir_state.csv")]
    media_profile = scan["layout"] + "/MEDIAPRO.XML"
    contents = [limited(under(root, target), 32*1024**2) for target in (DB, media_profile)]
    for target, data in zip((DB, media_profile),contents):
        if hashes.get(target.casefold()) != hashlib.sha256(data).hexdigest():
            raise ValueError("Saved catalog does not match its inventory hash")
    paths = planned_paths(scan["layout"], clip)
    local_assets = [local for action, _, local in paths if action == "create"]
    if assets.keys() != set(local_assets):
        raise ValueError("Prepared asset paths differ from the offline review")
    spec = ClipSpec(media["preset_id"], media["frames"], media["umid"],
                    assets[local_assets[0]]["size"], assets[local_assets[2]]["size"], stamp,
                    datetime.now().astimezone().replace(microsecond=0))
    staged = stage_catalog(*contents, root=scan["layout"], model=scan["catalog_system_kind"],
                           files=files, directories=directories, clip=spec)
    if staged.number != int(clip[1:]):
        raise ValueError("Verified catalog identifier differs from the prepared media package")
    if staged.report["before_sha256"] != [hashes[target.casefold()] for target in (DB, media_profile)]:
        raise ValueError("Catalog verification is not bound to the source snapshot")
    catalogs = dict(zip((DB, media_profile), zip(contents, (staged.database, staged.mediapro),
                                                staged.report["before_sha256"], staged.report["after_sha256"])))
    final = under(job, "catalog-after")
    if final.exists():
        raise FileExistsError("Local catalog candidate already exists")
    entries = []
    with tempfile.TemporaryDirectory(prefix=".catalog-",dir=job) as temp:
        out = Path(temp)/"verified"
        for action, target, local in paths:
            if action == "replace":
                before, data, old_sha, new_sha = catalogs[target]
                path = out/target
                path.parent.mkdir(parents=True, exist_ok=True)
                with path.open("xb") as output:
                    output.write(data)
                    output.flush()
                    os.fsync(output.fileno())
                after = fingerprint(out, target)
                if after != {"size": len(data), "sha256": new_sha}:
                    raise ValueError("Local staged catalog readback mismatch")
                original = {"size": len(before), "sha256": old_sha}
            else:
                original, after = None, assets[local]
            entries.append(dict(action=action, target=target, local=local, before=original, after=after))
        snapshot = dict(name=root.name, basis="saved" if scan["saved_capture"] else "captured",
                        catalog_system_kind=scan["catalog_system_kind"],
                        evidence_sha256=scan["snapshot_evidence"])
        raw = review_bytes(layout=scan["layout"], clip=clip, preset_id=media["preset_id"],
                           snapshot=snapshot, entries=entries)
        target = out/Path(REVIEW_PATH).name
        with target.open("xb") as output:
            output.write(raw)
            output.flush()
            os.fsync(output.fileno())
        if read_local_artifact(target, REVIEW_LIMIT) != raw:
            raise ValueError("Local offline review readback mismatch")
        out.rename(final)
    if read_local_artifact(under(job, REVIEW_PATH), REVIEW_LIMIT) != raw:
        raise ValueError("Published offline review differs from the staged receipt")
    result["files"].extend(str(job/row["local"]) for row in entries if row["action"] == "replace")
    receipt = str(job/REVIEW_PATH)
    result["files"].append(receipt)
    result["offline_review"] = dict(path=receipt, sha256=hashlib.sha256(raw).hexdigest())
    result["catalog"] = staged.report
    if any(staged.report["existing_catalog_gaps"].values()):
        result["issues"].append("Existing catalog differences preserved without repair")
    result["status"] = "catalog_candidate"
