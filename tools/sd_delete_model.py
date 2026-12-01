"""Model observed M4 sidb deletion in host memory, never on a live card.

This is a persisted-byte model of libmpr 6.02 ELF 0x291834/0x291718.
Runtime dirty queues, notifications and filesystem deletion are separate.
Shared array slot payloads/bitmap remain until the entire refcount reaches zero.
"""
from collections import Counter
import re
import struct
from xml.parsers import expat

from sony_db import check_regions, checksum, fix_checksums, inventory
from stage_sd_catalog import packed_header_time


def movie_array_reference(row):
    raw = bytes.fromhex(row["hex"])
    return struct.unpack_from("<H", raw, 0x5a)[0] | ((raw[0x5c] >> 5 & 1) << 16)


def array_owners(records):
    owners = Counter()
    for row in records.values():
        if row["type"] != 0:
            continue
        raw = bytes.fromhex(row["hex"])
        kind = raw[7] & 15
        if kind in (2, 3):
            reference = movie_array_reference(row)
            if reference:
                owners[reference] += 1
        elif kind == 1:
            for offset, flag, bit in ((0x4a, 0x4c, 5), (0x58, 0x5a, 3)):
                reference = struct.unpack_from("<H", raw, offset)[0] | ((raw[flag] >> bit & 1) << 16)
                if reference:
                    owners[reference] += 1
    return owners


def delete_movie(data, index, stamp):
    """Strict mutation preconditions; permissive listing belongs elsewhere."""
    if stamp.utcoffset() is None:
        raise ValueError("Deletion time must have a timezone")
    if len(data) < 0x10000 or not all(row["valid"] for row in check_regions(data)):
        raise ValueError("Database header checksum failure")
    records = {row["index"]: row for row in inventory(data)}
    if any(not row["checksum_valid"] for i, row in records.items() if i):
        raise ValueError("Active record checksum failure")
    row = records.get(index)
    if not row or row["type"] != 0 or row.get("content_type") != 2:
        raise ValueError("Target is not an active movie record")
    content = [r for r in records.values() if r["type"] == 0]
    expected = (len(content), sum(r["content_type"] == 1 for r in content),
                sum(r["content_type"] in (2, 3) for r in content))
    if tuple(struct.unpack_from("<3I", data, 0x7c80)) != expected:
        raise ValueError("Header content counts do not match active records")
    out = bytearray(data)
    changed, deactivated = [index], [index]
    reference = movie_array_reference(row)
    if reference:
        array = records.get(reference)
        if not array or array["type"] != 3:
            raise ValueError("Missing identity array")
        raw = bytes.fromhex(array["hex"])
        count = struct.unpack_from("<I", raw, 8)[0]
        slot = bytes.fromhex(row["hex"])[0x5d] >> 4
        if (raw[4:6] != b"\x02\x20" or slot >= 4 or
                not struct.unpack_from("<H", raw, 6)[0] >> slot & 1):
            raise ValueError("Unsupported or unoccupied movie identity slot")
        if count == 0 or count != array_owners(records)[reference]:
            raise ValueError("Identity array reference count disagrees with live owners")
        offset = 0x10000 + reference * 160
        changed.append(reference)
        if count == 1:
            out[offset:offset + 160] = bytes(160)
            out[0x4000 + reference // 8] &= ~(1 << (reference % 8))
            deactivated.append(reference)
        else:
            struct.pack_into("<I", out, offset + 8, count - 1)
            struct.pack_into("<H", out, offset + 158,
                             checksum(bytes(out[offset:offset + 158]), 0xfff1))
    offset = 0x10000 + index * 160
    out[offset:offset + 160] = bytes(160)
    out[0x4000 + index // 8] &= ~(1 << (index % 8))
    struct.pack_into("<I", out, 0x7c80, expected[0] - 1)
    struct.pack_into("<I", out, 0x7c88, expected[2] - 1)
    struct.pack_into("<Q", out, 0x8018, packed_header_time(stamp))
    fix_checksums(out)
    return bytes(out), {
        "record": index, "clip": f"C{row['clip_number']:04d}",
        "identity_array_reference": reference,
        "modified_or_cleared_record_indices": sorted(changed),
        "deactivated_record_indices": sorted(deactivated),
        "shared_array_slot_cleared": False,
        "path_and_video_supports_garbage_collected": False,
        "allocation_cursors_changed": False,
        "runtime_flush_and_events_modeled": False,
    }


def remove_material(data, clip):
    """Remove exactly one Material byte span; preserve all other XML bytes."""
    if not re.fullmatch(r"C\d{4}", clip):
        raise ValueError("Expected explicit Cnnnn clip")
    parser = expat.ParserCreate(namespace_separator="|")
    spans, stack = [], []

    def reject(*args):
        raise ValueError("DTD/entity declarations are not admitted for editing")

    parser.StartDoctypeDeclHandler = reject
    parser.EntityDeclHandler = reject
    parser.ExternalEntityRefHandler = reject

    def start(name, attrs):
        first = parser.CurrentByteIndex
        end, quote = first, None
        while end < len(data):
            byte = data[end]
            if quote is not None:
                if byte == quote:
                    quote = None
            elif byte in (34, 39):
                quote = byte
            elif byte == 62:
                break
            end += 1
        if end == len(data):
            raise ValueError("Unterminated opening tag")
        target = (name.rsplit("|", 1)[-1] == "Material" and
                  attrs.get("uri", "").lower() == f"./clip/{clip}.mp4".lower())
        stack.append((first, target, end + 1 if data[end - 1:end] == b"/" else None))

    def end(name):
        first, target, self_closed = stack.pop()
        if not target:
            return
        last = self_closed if self_closed is not None else parser.CurrentByteIndex
        if self_closed is None:
            last = data.index(b">", last) + 1
        spans.append((first, last))

    parser.StartElementHandler, parser.EndElementHandler = start, end
    parser.Parse(data, True)
    if len(spans) != 1:
        raise ValueError("Expected exactly one unambiguous target Material")
    first, last = spans[0]
    result = data[:first] + data[last:]
    expat.ParserCreate().Parse(result, True)
    return result, {"removed_byte_span": [first, last],
                    "all_other_bytes_preserved": True}
