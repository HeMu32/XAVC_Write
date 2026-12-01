"""Reconstruct observed indexed MEDIAPRO deletion in host memory only.

This research model preserves the original physical file length and tail.
It is not a live-card editing API and does not replace strict existing planners.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
from xml.parsers import expat

from analyze_sd_repair import verify_saved_metadata
from observe_sd_delete import decoded_stamp
from sony_db import inventory

ROOT = Path(__file__).resolve().parents[1]
MP = "PRIVATE/M4ROOT/MEDIAPRO.XML"


def indexed_layout(data):
    parser = expat.ParserCreate(namespace_separator="|")
    stack, materials = [], []
    contents_end, previous_end, root_end, root_tag = None, None, None, None

    def reject(*args):
        raise ValueError("DTD/entities not admitted to this bounded model")

    parser.StartDoctypeDeclHandler = reject
    parser.EntityDeclHandler = reject
    parser.ExternalEntityRefHandler = reject

    def start(name, attrs):
        nonlocal contents_end, previous_end, root_tag
        local = name.rsplit("|", 1)[-1]
        first = parser.CurrentByteIndex
        # Attribute values cannot contain a literal '<'; scan quoted '>' safely.
        quote, last = None, first
        while last < len(data):
            byte = data[last]
            if quote is not None:
                if byte == quote:
                    quote = None
            elif byte in (34, 39):
                quote = byte
            elif byte == 62:
                break
            last += 1
        if last == len(data):
            raise ValueError("Unterminated tag")
        direct_material = local == "Material" and stack and stack[-1]["name"] == "Contents"
        if local == "Contents":
            if contents_end is not None:
                raise ValueError("Multiple Contents not modeled")
            contents_end = previous_end = last + 1
        if not stack:
            if local != "MediaProfile":
                raise ValueError("Expected MediaProfile root")
            root_tag = [first, last + 1]
        stack.append({"name": local, "start": first, "attrs": attrs,
                      "direct_material": direct_material,
                      "self_end": last + 1 if data[last - 1:last] == b"/" else None})

    def end(name):
        nonlocal previous_end, root_end
        node = stack.pop()
        last = node["self_end"]
        if last is None:
            last = data.index(b">", parser.CurrentByteIndex) + 1
        if node["direct_material"]:
            if previous_end is None or data[previous_end:node["start"]].strip():
                raise ValueError("Non-whitespace between Material spans requires wider index model")
            uri = node["attrs"].get("uri", "")
            match = re.fullmatch(r"\./CLIP/(C\d{4})\.MP4", uri)
            if not match:
                raise ValueError("Nonstandard Material URI not modeled")
            materials.append({"clip": match[1], "start": previous_end, "end": last,
                              "bytes": last - previous_end})
            previous_end = last
        if not stack:
            root_end = last

    parser.StartElementHandler, parser.EndElementHandler = start, end
    parser.Parse(data, True)
    if root_end is None or contents_end is None or root_tag is None:
        raise ValueError("Missing root/Contents indices")
    return {"materials": materials, "root_end": root_end, "root_tag": root_tag}


def reconstruct(data, clips, final_stamp):
    if not clips or len(set(clips)) != len(clips) or any(
            not re.fullmatch(r"C\d{4}", clip) for clip in clips):
        raise ValueError("Select distinct explicit clips")
    layout = indexed_layout(data)
    spans = [r for r in layout["materials"] if r["clip"] in clips]
    if len(spans) != len(clips) or {r["clip"] for r in spans} != set(clips):
        raise ValueError("Missing or duplicate selected Material")
    chunks, cursor = [], 0
    for span in spans:
        chunks.append(data[cursor:span["start"]])
        cursor = span["end"]
    chunks.append(data[cursor:layout["root_end"]])
    removed = sum(row["bytes"] for row in spans)
    output = b"".join(chunks) + b" " * removed + data[layout["root_end"]:]
    first, last = layout["root_tag"]
    token = b'createdAt="'
    tag = output[first:last]
    if tag.count(token) != 1:
        raise ValueError("Expected one double-quoted root createdAt")
    start = first + tag.index(token) + len(token)
    end = output.index(b'"', start)
    stamp = final_stamp.isoformat(timespec="seconds").encode("ascii")
    if final_stamp.utcoffset() is None or len(stamp) != end - start:
        raise ValueError("In-place root time requires equal-length zoned text")
    old_stamp = output[start:end].decode("ascii")
    output = output[:start] + stamp + output[end:]
    expat.ParserCreate().Parse(output, True)
    return output, {
        "removed_index_spans_in_original_file": spans, "removed_bytes": removed,
        "root_logical_end_before": layout["root_end"],
        "root_logical_end_after": layout["root_end"] - removed,
        "preserved_original_tail_hex": data[layout["root_end"]:].hex(),
        "new_padding_byte": "0x20", "new_padding_bytes": removed,
        "root_createdAt_before_after": [old_stamp, stamp.decode("ascii")],
        "root_createdAt_value_offset": start,
        "physical_size_before_after": [len(data), len(output)],
        "model_scope": "Normal direct Material indexed spans only; not associated Metadata expansion, full library emulation, card editing, or recovery"}


def analyze(before, after):
    integrity = [verify_saved_metadata(path) for path in (before, after)]
    if not all(row["passed"] for row in integrity):
        raise ValueError("Saved snapshot integrity failed")
    databases = [(path / "PRIVATE/DATABASE/DATABASE.BIN").read_bytes() for path in (before, after)]
    numbers = [{r["clip_number"] for r in inventory(raw) if r.get("content_type") == 2}
               for raw in databases]
    if numbers[1] - numbers[0]:
        raise ValueError("Expected deletion-only movie membership")
    clips = [f"C{n:04d}" for n in sorted(numbers[0] - numbers[1])]
    raw, actual = [(path / MP).read_bytes() for path in (before, after)]
    predicted, model = reconstruct(raw, clips, decoded_stamp(databases[1], 0x8018))
    return {"before": str(before), "after": str(after), "card_access": False, "card_writes": False,
            "snapshot_integrity": integrity, "clips": clips, "model": model,
            "time_source": "Observed final DATABASE 0x8018, seconds precision; not copied from after MEDIAPRO",
            "before_sha256": hashlib.sha256(raw).hexdigest(),
            "after_sha256": hashlib.sha256(actual).hexdigest(),
            "reconstructed_sha256": hashlib.sha256(predicted).hexdigest(),
            "mismatch_bytes": sum(a != b for a, b in zip(predicted, actual)) + abs(len(predicted)-len(actual)),
            "entire_file_equal": predicted == actual,
            "passed": predicted == actual,
            "actual_deletion_order_and_individual_times": "NOT_REPORTED"}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--before", required=True)
    ap.add_argument("--after", required=True)
    ap.add_argument("--output", required=True)
    args = ap.parse_args()
    before, after, output = [Path(v).resolve() for v in (args.before, args.after, args.output)]
    if (any(not p.is_relative_to(ROOT / "backup") for p in (before, after)) or
            not output.is_relative_to(ROOT / "analysis") or output.exists()):
        raise ValueError("Saved workspace snapshots and fresh local report only")
    report = analyze(before, after)
    with output.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(report, stream, indent=2)
    print(json.dumps({key: report[key] for key in (
        "clips", "reconstructed_sha256", "mismatch_bytes", "entire_file_equal", "passed")}, indent=2))
    if not report["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
