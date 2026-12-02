"""Prepare or compare witnesses for an unattached, synthetic VMDK; never manage disks."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import secrets
import stat
import struct
import subprocess
from pathlib import Path
from uuid import UUID


CAPACITY = 1021 * 1024**2
SLOT = "sata0:2"
VMDK = "scratch.vmdk"
RECEIPT = "scratch-plan.json"
LIMIT = 16 * 1024**2
SHA256 = re.compile(r"[0-9a-f]{64}")
NONCE = re.compile(r"[0-9a-f]{32}")


def need(condition, message):
    if not condition:
        raise ValueError(message)


def plain(path, *, single_name=True):
    path = Path(path)
    need(path.is_absolute() and path == path.resolve(strict=True), "Expected a canonical local path")
    if os.name == "nt":
        need(re.match(r"^[A-Za-z]:\\", str(path)), "Expected a plain local drive path")
    for parent in (*path.parents, path):
        info = parent.lstat()
        need(not stat.S_ISLNK(info.st_mode) and not getattr(info, "st_file_attributes", 0) & 0x400,
             "Link or reparse point in the selected path")
    need(path.is_file() and (not single_name or path.stat().st_nlink == 1), "Expected a regular input file")
    return path


def version(info):
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def vpd_id(value):
    need(isinstance(value, str) and re.fullmatch(r"[0-9a-fA-F -]+", value),
         "Missing or noncanonical virtual-disk identifier")
    token = value.replace(" ", "").replace("-", "").lower()
    need(NONCE.fullmatch(token) and int(token, 16) != 0, "Unexpected virtual-disk identifier length")
    return token


def descriptor(data):
    need(len(data) >= 512, "Short sparse VMDK header")
    magic, ver, flags, capacity, grain, offset, count = struct.unpack_from("<4sIIQQQQ", data)
    need((magic, ver, flags, capacity * 512, grain) == (b"KDMV", 1, 3, CAPACITY, 128),
         "Unexpected sparse VMDK type or capacity")
    need(0 < offset < 64 and 0 < count < 64 and (offset + count) * 512 <= len(data),
         "Descriptor falls outside the bounded backing file")
    area = data[offset*512:(offset+count)*512]
    body, padding, rest = area.partition(b"\x00")
    need(padding and not rest.strip(b"\0"), "Malformed sparse descriptor padding")
    rows = [line.strip() for line in body.decode("ascii").splitlines()]
    settings, extents = {}, []
    for line in rows:
        if not line or line.startswith("#"):
            continue
        parts = re.fullmatch(r"([A-Za-z0-9.]+)\s*=\s*(.*)", line)
        if parts:
            key, value = parts.groups()
            key = key.lower()
            need(key not in settings and (key.startswith("ddb.") or key in
                 {"version", "encoding", "cid", "parentcid", "createtype"}), "Unexpected descriptor setting")
            settings[key] = value
        else:
            extents.append(line)
    need(settings.get("version") == "1" and settings.get("parentcid") == "ffffffff" and
         settings.get("createtype") == '"monolithicSparse"' and
         extents == [f'RW {capacity} SPARSE "{VMDK}"'], "Expected one self-contained local sparse extent")
    need(all("parent" not in key and "raw" not in key for key in settings if key.startswith("ddb.")),
         "External backing metadata is not allowed")
    raw_uuid = settings.get("ddb.uuid", "")
    need(raw_uuid.startswith('"') and raw_uuid.endswith('"'), "Missing quoted VMDK identifier")
    return {"descriptor_sha256": hashlib.sha256(body).hexdigest(), "expected_vpd": vpd_id(raw_uuid[1:-1])}


def read_backing(path):
    path = plain(path)
    need(path.name == VMDK, "Use only the separately created scratch.vmdk")
    before = version(path.stat())
    need(0 < before[2] <= LIMIT, "Expected a small fresh sparse backing file")
    with path.open("rb") as stream:
        need(before == version(os.fstat(stream.fileno())), "Backing changed before reading")
        data = stream.read(LIMIT + 1)
        need(len(data) == before[2] and before == version(os.fstat(stream.fileno())) == version(path.stat()),
             "Backing changed during reading")
    return {"capacity_bytes": CAPACITY, "backing": str(path), "backing_size": len(data),
            "file_device": before[0], "file_inode": before[1], "file_mtime_ns": before[3],
            "backing_sha256": hashlib.sha256(data).hexdigest(), **descriptor(data)}


def verify_zero_stream(backing, tool):
    tool = plain(tool, single_name=False)
    need(tool.name.lower() == "7z.exe", "Select the existing local 7z.exe")
    path = Path(backing["backing"])
    with subprocess.Popen([str(tool), "x", "-so", "-bd", str(path)], stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)) as reader:
        count, digest = 0, hashlib.sha256()
        try:
            while (chunk := reader.stdout.read(4 * 1024**2)):
                count += len(chunk)
                need(count <= CAPACITY and not chunk.strip(b"\0"), "Scratch logical image is not entirely zero")
                digest.update(chunk)
            need(reader.wait(timeout=20) == 0 and count == CAPACITY, "Incomplete scratch logical reread")
        finally:
            if reader.poll() is None:
                reader.kill()
                reader.wait()
    need(read_backing(path) == backing, "Backing changed during logical reread")
    return digest.hexdigest()


def make_receipt(path, tool):
    before = read_backing(path)
    receipt = {"format": "xavc-scratch-plan-v1", "state": "unattached-plan", **before,
               "logical_zero_sha256": verify_zero_stream(before, tool), "slot_requested": SLOT,
               "nonce": secrets.token_hex(16), "write_authorized": False}
    output = Path(path).parent / RECEIPT
    with output.open("x", encoding="utf-8") as stream:
        json.dump(receipt, stream, indent=2)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    return output


def validate_inventory(data, phase, nonce, count):
    need(isinstance(data, dict) and data.get("format") == "xavc-scratch-guest-v1" and
         data.get("phase") == phase and data.get("nonce") == nonce and
         data.get("network_operational") is False and data.get("write_authorized") is False,
         "Unmatched inventory or unexpected authorization claim")
    guest = UUID(data["guest_uuid"])
    need(guest.int not in (0, (1 << 128) - 1) and str(guest) == data["guest_uuid"], "Unexpected guest identity")
    disks = data.get("disks")
    need(isinstance(disks, list) and len(disks) == count, "Unexpected inventory size")
    rows, numbers = {}, set()
    text = ("bus", "location", "unique_id", "unique_id_format", "serial", "pnp_id", "pnp_serial", "partition_style")
    ints = ("number", "size", "partitions", "logical_sector")
    flags = ("boot", "system", "offline", "read_only")
    expected = set((*text, *ints, *flags, "scsi_port", "scsi_target"))
    for disk in disks:
        need(isinstance(disk, dict) and disk.keys() == expected and
             all(isinstance(disk[name], str) and len(disk[name]) <= 2048 for name in text) and
             all(type(disk[name]) is int and disk[name] >= 0 for name in ints) and
             all(type(disk[name]) is bool for name in flags) and
             all(disk[name] is None or type(disk[name]) is int and disk[name] >= 0
                 for name in ("scsi_port", "scsi_target")), "Malformed disk record")
        token = disk["unique_id"].strip().casefold()
        need(token and disk["pnp_id"] and disk["location"] and disk["number"] not in numbers and token not in rows,
             "Missing or ambiguous observed disk identity")
        numbers.add(disk["number"])
        rows[token] = disk
    return str(guest), rows


def validate_receipt(receipt):
    need(isinstance(receipt, dict) and receipt.get("format") == "xavc-scratch-plan-v1" and
         receipt.get("state") == "unattached-plan" and receipt.get("write_authorized") is False and
         receipt.get("slot_requested") == SLOT and type(receipt.get("capacity_bytes")) is int and
         receipt["capacity_bytes"] == CAPACITY, "Invalid scratch preparation receipt")
    nonce = receipt.get("nonce", "")
    need(isinstance(nonce, str) and NONCE.fullmatch(nonce) and all(
         isinstance(receipt.get(k), str) and SHA256.fullmatch(receipt[k]) for k in
         ("backing_sha256", "descriptor_sha256", "logical_zero_sha256")), "Missing retained preparation evidence")
    return nonce


def assess_attachment(receipt, baseline, attachment, *, witnessed_location):
    nonce = validate_receipt(receipt)
    before_guest, before = validate_inventory(baseline, "baseline", nonce, 1)
    after_guest, after = validate_inventory(attachment, "attachment", nonce, 2)
    need(before_guest == after_guest and set(before) < set(after), "Guest or baseline disk identity changed")
    original = next(iter(before))
    need(before[original]["boot"] and before[original]["system"], "Baseline is not the isolated system disk")
    stable = tuple(k for k in before[original] if k != "number")
    need(all(before[original][k] == after[original][k] for k in stable), "Baseline disk state drifted")
    candidate = after[next(iter(set(after) - set(before)))]
    need(isinstance(witnessed_location, str) and witnessed_location and
         candidate["location"] == witnessed_location and candidate["location"] != before[original]["location"] and
         candidate["pnp_id"].casefold() != before[original]["pnp_id"].casefold(),
         "Independent controller location did not match or overlaps the baseline device")
    need(candidate["bus"].casefold() in ("sata", "11") and
         not candidate["pnp_id"].upper().startswith(("USB\\", "USBSTOR\\")) and candidate["size"] == CAPACITY and
         candidate["partition_style"].casefold() == "raw" and candidate["partitions"] == 0 and
         not any(candidate[k] for k in ("boot", "system", "offline", "read_only")) and
         candidate["logical_sector"] in (512, 4096), "Added disk is not the expected uninitialized SATA fixture")
    need(vpd_id(candidate["unique_id"]) == vpd_id(receipt["expected_vpd"]), "Observed VPD did not match the backing")
    return {"format": "xavc-scratch-comparison-v1", "recorded_checks_agree": True,
            "guest_uuid": before_guest, "capacity_bytes": candidate["size"], "slot_requested": SLOT,
            "recorded_controller_location": witnessed_location, "vpd": vpd_id(candidate["unique_id"]),
            "backing_sha256": receipt["backing_sha256"], "disk_number_observed_only": candidate["number"],
            "virtual_backing_attested": False, "write_authorized": False}


def assess_formatted(receipt, baseline, attachment, formatted, *, witnessed_location):
    result = assess_attachment(receipt, baseline, attachment, witnessed_location=witnessed_location)
    guest, raw = validate_inventory(attachment, "attachment", receipt["nonce"], 2)
    examined_guest, examined = validate_inventory(formatted, "formatted", receipt["nonce"], 2)
    need(guest == examined_guest and raw.keys() == examined.keys(), "Guest or disk identities changed after formatting")
    key, = [token for token in raw if token.replace(" ", "").replace("-", "") == result["vpd"]]
    for name in raw:
        ignore = {"number"}
        if name == key:
            ignore |= {"partition_style", "partitions"}
        need(all(raw[name][k] == examined[name][k] for k in raw[name].keys() - ignore),
             "The system disk or scratch hardware identity drifted")
    disk = examined[key]
    need(disk["partition_style"].casefold() == "gpt" and 1 <= disk["partitions"] <= 2,
         "Expected a GPT scratch disk with at most one extra reserved partition")
    volumes = formatted.get("volumes")
    need(isinstance(volumes, list) and len(volumes) == 1 and isinstance(volumes[0], dict) and
         type(volumes[0].get("disk_number")) is int and volumes[0]["disk_number"] == disk["number"],
         "Expected exactly one mounted volume witness on the observed scratch disk")
    volume = volumes[0]
    need(type(volume.get("partition_number")) is int and volume["partition_number"] > 0,
         "Missing scratch partition number in provider witness")
    root = volume.get("guid")
    need(isinstance(root, str) and re.fullmatch(
        r"\\\\\?\\Volume\{[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\}\\", root, flags=re.I) and
        isinstance(volume.get("partition_access_paths"), list) and
        any(isinstance(p, str) and p.casefold() == root.casefold() for p in volume["partition_access_paths"]),
        "Provider volume GUID did not occur under that disk's partition")
    need(volume.get("filesystem") == "exFAT" and volume.get("label") == "XAVCLAB" and
         type(volume.get("cluster_bytes")) is int and volume["cluster_bytes"] == 131072,
         "Unexpected scratch filesystem, label or cluster size")
    serial = volume.get("serial")
    need(isinstance(serial, str) and re.fullmatch(r"[0-9a-f]{8}", serial) and int(serial, 16) != 0,
         "Missing scratch filesystem serial")
    result.update(format="xavc-scratch-formatted-comparison-v1",
                  disk_number_at_attachment=result["disk_number_observed_only"],
                  disk_number_observed_only=disk["number"], volume_guid_observed_only=root,
                  volume_serial_observed_only=serial, cluster_bytes=131072,
                  remount_attested=False)
    return result


def witness_bytes(path):
    with Path(path).open("rb") as file:
        data = file.read(256 * 1024 + 1)
    need(len(data) <= 256 * 1024, "Evidence file size exceeded")
    return data


def json_report(data):
    return json.loads(data.decode("utf-16" if data.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"))


def vmx_settings(raw):
    rows = {}
    for line in raw.decode("utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        fields = re.fullmatch(r'([\w.:-]+)\s*=\s*"([^"\x00-\x1f]*)"', line, flags=re.ASCII)
        need(fields, "Unrecognized VMX settings syntax")
        key, value = fields.groups()
        key = key.lower()
        need(key not in rows, "Duplicate VMX setting")
        rows[key] = value
    return rows


def assess_vmx(receipt, baseline_raw, proposed_raw, *, baseline_digest):
    need(SHA256.fullmatch(baseline_digest) and hashlib.sha256(baseline_raw).hexdigest() == baseline_digest,
         "VMX baseline did not match the independent digest")
    validate_receipt(receipt)
    backing = receipt.get("backing")
    need(isinstance(backing, str) and re.fullmatch(r"[A-Za-z]:\\(?:[A-Za-z0-9][A-Za-z0-9 _.-]*\\)+scratch\.vmdk", backing)
         and all(part.rstrip(" .") == part for part in backing[3:].split("\\")),
         "VMX comparison needs the exact recorded local scratch backing")
    baseline, proposed = map(vmx_settings, (baseline_raw, proposed_raw))
    required = {"sata0.present": "TRUE", "sata0:1.present": "TRUE", "disk.enableuuid": "TRUE",
                "usb.present": "FALSE", "usb_xhci.present": "FALSE", "ethernet0.present": "FALSE",
                "usb.generic.autoconnect": "FALSE", "sharedfolder.maxnum": "0",
                "isolation.tools.hgfs.disable": "TRUE"}
    need(all(baseline.get(key) == value for key, value in required.items()) and
         not any(key.startswith(SLOT + ".") for key in baseline), "VMX baseline lacks prerequisites or slot is occupied")
    attached = {"sata0.present", "sata0:0.present", "sata0:1.present"}
    device = re.compile(r"(?:(?:ethernet|floppy|vmci|serial|parallel)\d+|usb[\w]*|ehci|"
                        r"(?:sata|ide|scsi|nvme)\d+(?::\d+)?)\.present")
    need(all(key in attached or value == "FALSE" for key, value in baseline.items() if device.fullmatch(key)),
         "VMX baseline contains another enabled disk, network or passthrough device")
    additions = {SLOT + ".present": "TRUE", SLOT + ".filename": backing}
    need(proposed == baseline | additions, "VMX change does not exclusively add the recorded SATA backing")
    return {"format": "xavc-scratch-vmx-comparison-v1", "recorded_checks_agree": True,
            "baseline_sha256": baseline_digest, "proposed_sha256": hashlib.sha256(proposed_raw).hexdigest(),
            "slot_requested": SLOT, "virtual_backing_attested": False, "write_authorized": False}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli_sub = cli.add_subparsers(dest="action", required=True)
    prepare = cli_sub.add_parser("prepare")
    prepare.add_argument("backing", type=Path)
    prepare.add_argument("sevenzip", type=Path)
    compare = cli_sub.add_parser("compare")
    compare.add_argument("receipt", type=Path)
    compare.add_argument("baseline", type=Path)
    compare.add_argument("attachment", type=Path)
    compare.add_argument("--formatted", type=Path)
    compare.add_argument("--witnessed-location", required=True)
    compare.add_argument("--receipt-sha256", required=True)
    vmx = cli_sub.add_parser("compare-vmx")
    vmx.add_argument("receipt", type=Path)
    vmx.add_argument("baseline", type=Path)
    vmx.add_argument("proposed", type=Path)
    vmx.add_argument("--receipt-sha256", required=True)
    vmx.add_argument("--baseline-sha256", required=True)
    args = cli.parse_args()
    if args.action == "prepare":
        print(make_receipt(args.backing, args.sevenzip))
    else:
        retained = witness_bytes(args.receipt)
        need(SHA256.fullmatch(args.receipt_sha256) and hashlib.sha256(retained).hexdigest() == args.receipt_sha256,
             "Preparation receipt did not match the independently retained digest")
        receipt = json_report(retained)
        if args.action == "compare-vmx":
            result = assess_vmx(receipt, witness_bytes(args.baseline), witness_bytes(args.proposed),
                                baseline_digest=args.baseline_sha256)
        else:
            names = {"baseline": args.baseline, "attachment": args.attachment}
            if args.formatted:
                names["formatted"] = args.formatted
            raw = {name: witness_bytes(path) for name, path in names.items()}
            reports = [json_report(data) for data in raw.values()]
            method = assess_formatted if args.formatted else assess_attachment
            result = method(receipt, *reports, witnessed_location=args.witnessed_location)
            result["inventory_sha256"] = {name: hashlib.sha256(data).hexdigest() for name, data in raw.items()}
        result["receipt_sha256"] = args.receipt_sha256
        print(json.dumps(result, indent=2))
