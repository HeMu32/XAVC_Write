"""Offline two-catalog staging. No filesystem operations or deployment API.

Inputs must originate in one complete, stable, link-checked inventory. This
byte-only layer cannot establish the freshness, physical identity or provenance
of that inventory. MXF is inventory-only, not an appendable representation.
"""
from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
import re
import struct
from xml.etree import ElementTree as ET
from xml.parsers import expat

from . import sidb as s
from .encode_options import codec_name, custom_fields
from .paths import checked_rel, is_mxf_main, occupied_clip_numbers


DB_PATH = "PRIVATE/DATABASE/DATABASE.BIN"
NS = "http://xmlns.sony.net/pro/metadata/mediaprofile"
MODELS = {"ILCE-7M4", "ILCE-7RM5"}
FORMATS = {
    "hd25_5994": ("AVC_1920_1080_HP@L42", "59.94p"),
    "hd50_5994": ("AVC_1920_1080_HP@L42", "59.94p"),
    "hd50_2997": ("AVC_1920_1080_HP@L41", "29.97p"),
    "hd16_2997": ("AVC_1920_1080_HP@L4", "29.97p"),
    "uhd60_2997": ("AVC_3840_2160_HP@L51", "29.97p"),
}
PATHS = ("CLIP/C****.MP4", "CLIP/C****M01.XML", "THMBNL/C****T01.JPG")


def catalog_layout_paths(root):
    directories = ("PRIVATE", "PRIVATE/DATABASE", root,
                   *(f"{root}/{name}" for name in ("CLIP", "THMBNL", "SUB", "TAKE", "GENERAL")))
    return directories, (DB_PATH, f"{root}/MEDIAPRO.XML")


def _format(preset):
    if preset in FORMATS:
        return FORMATS[preset]
    w, h, fps, _, level, _ = custom_fields(preset)
    return codec_name(w, h, level), {30000: "29.97p", 60000: "59.94p"}[fps]


@dataclass(frozen=True)
class ClipSpec:
    preset: str
    frames: int
    umid: str
    mp4_size: int
    thumbnail_size: int
    created: datetime
    modified: datetime


@dataclass(frozen=True)
class StagedCatalog:
    database: bytes
    mediapro: bytes
    number: int
    report: dict


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _spec(c):
    _format(c.preset)
    _require(all(type(v) is int and 0 < v < 2**32 for v in
                 (c.mp4_size, c.thumbnail_size, c.frames)), "invalid size/frame count")
    _require(isinstance(c.umid, str) and re.fullmatch("[a-fA-F0-9]{64}", c.umid)
             and int(c.umid, 16), "invalid UMID")
    for t in (c.created, c.modified):
        _require(isinstance(t, datetime) and t.utcoffset() is not None and
                 1900 <= t.year <= 2155 and t.microsecond % 1000 == 0 and
                 t.utcoffset().total_seconds() % 1800 == 0, "unrepresentable catalog date")


class _XML:
    """Expat supplies trustworthy byte positions; old XML is never reserialized."""
    def __init__(self, data):
        _require(0 < len(data) <= 16 * 1024**2, "MEDIAPRO size outside supported range")
        self.data = data
        parser = expat.ParserCreate(namespace_separator="|")
        tree = ET.TreeBuilder()
        self.spans = {}
        level = 0

        def reject(*_):
            raise ValueError("unsupported XML declaration, namespace or node")

        def start(name, attrs):
            nonlocal level
            _require(level < 12 and name.startswith(NS + "|"), "unexpected XML namespace/depth")
            tag = name[len(NS) + 1:]
            if tag in ("Contents", "MediaProfile"):
                _require(tag not in self.spans, "ambiguous XML structure")
                self.spans[tag] = [parser.CurrentByteIndex]
            level += 1
            tree.start(tag, attrs)

        def end(name):
            nonlocal level
            level -= 1
            tag = name[len(NS) + 1:]
            if tag in self.spans:
                self.spans[tag].append(parser.CurrentByteIndex)
            tree.end(tag)

        parser.StartDoctypeDeclHandler = parser.EntityDeclHandler = reject
        parser.ExternalEntityRefHandler = reject
        parser.XmlDeclHandler = lambda v, enc, standalone: (
            None if v == "1.0" and (enc or "UTF-8").upper() == "UTF-8" else reject())
        parser.StartElementHandler, parser.EndElementHandler = start, end
        parser.CharacterDataHandler = tree.data
        try:
            data.decode("utf-8")
            _require(b"\0" not in data, "unsupported XML encoding or padding")
            parser.Parse(data, True)
        except (UnicodeError, expat.ExpatError) as exc:
            raise ValueError("invalid MEDIAPRO XML") from exc
        self.root = tree.close()
        _require(self.root.tag == "MediaProfile" and self.root.get("version") == "2.30"
                 and [x.tag for x in self.root] == ["Properties", "Contents"],
                 "unmodeled MediaProfile structure/version")
        props, self.contents = self.root
        _require([e.tag for e in props] == ["System", "Attached"] and
                 all(not len(e) for e in props) and
                 props[0].get("masterVersion") == "XAVC-M4@2.00.00" and
                 props[1].get("mediaKind") == "AffordableMemoryCard", "unknown Properties structure")
        self.model = props[0].get("systemKind")
        # Only the observed unprefixed UTF-8 tag spelling is editable. Tokenize
        # attributes so apparent attribute names inside quoted values cannot match.
        p, close = self.spans["MediaProfile"]
        _require(data[p:].startswith(b"<MediaProfile "), "unsupported root spelling")
        p += len(b"<MediaProfile")
        stamp = None
        while m := re.compile(rb"""\s+([\w:.-]+)\s*=\s*(["'])(.*?)\2""", re.S).match(data, p):
            if m[1] == b"createdAt":
                stamp = m.span(3)
            p = m.end()
        _require(stamp and re.match(rb"\s*>", data[p:p + 64]), "missing root createdAt")
        self.stamp = stamp
        try:
            old_stamp = datetime.fromisoformat(self.root.attrib["createdAt"])
            _require(old_stamp.utcoffset() is not None, "root date missing offset")
        except ValueError as exc:
            raise ValueError("invalid MEDIAPRO createdAt") from exc
        _require(data[close:].startswith(b"</MediaProfile>"), "unknown root ending")
        self.body_end = close + len(b"</MediaProfile>")
        self.tail = data[self.body_end:]
        _require(not self.tail.strip(b" \r\n\t"), "unknown trailing XML bytes")
        a, b = self.spans["Contents"]
        tag = re.compile(rb"<Contents\s*(/?)>").match(data, a)
        _require(tag, "unknown Contents spelling")
        self.empty = bool(tag[1])
        self.open_end = tag.end()
        self.insert = b
        _require(self.empty or data[b:].startswith(b"</Contents>"), "unknown Contents ending")


def _names(items):
    result = set()
    for name in items:
        _require(isinstance(name, str) and checked_rel(name) == name and
                 not re.search(r"~[0-9]+(?:[./]|$)", name), "ambiguous inventory path")
        key = name.upper()
        _require(key not in result, "duplicate inventory path")
        result.add(key)
    return result


def _preflight(database, mediapro, root, model, files, directories, clip, reserved_numbers=()):
    _spec(clip)
    reserved_numbers = tuple(reserved_numbers)
    _require(all(type(n) is int and 1 <= n <= 9999 for n in reserved_numbers),
             "invalid reserved clip number")
    _require(root in s.ROOTS and model in MODELS, "unknown layout/model")
    fs, dirs = _names(files), _names(directories)
    _require(not fs.intersection(dirs), "file/directory alias")
    preserve_gaps = root == "M4ROOT"
    other = next(r for r in s.ROOTS if r != root)
    _require(not any(x == other or x.startswith(other + "/") for x in fs | dirs),
             "conflicting media roots")
    required_dirs, required_files = catalog_layout_paths(root)
    _require(set(required_dirs) <= dirs and set(required_files) <= fs,
             "incomplete XAVC initialization")
    xml = _XML(mediapro)
    _require(model == xml.model, "model differs from MEDIAPRO systemKind")
    db = s.Database(database)
    _require(not db.issues, "invalid SIDB: " + "; ".join(db.issues[:5]))
    # The observed profiles have zero free slots. Scan gaps in C, including
    # holes behind the cursor that allocation itself would never encounter.
    pos = s.BASE
    for i, record in db.records.items():
        end = s.BASE + i * 160
        _require(database.count(b"\0", pos, end) == end - pos, "nonzero free slot")
        pos = end + 160
        if record[0] == 0:
            flags = {1: (0x10, 0x14, 0x18, 0x20, 0x30), 2: (0x14, 0x18, 0x90)}
            _require(record[6] in flags.get(record[7], ()) and
                     not (s.u32(record, 16) & 0xff000f00), "unknown content/date flags")
    _require(database.count(b"\0", pos) == len(database) - pos, "nonzero free slot")
    templates = ["/" + root + "/" + p for p in PATHS]
    for p in db.payloads.values():
        if isinstance(p, str):
            _require(p in templates or p in ("/" + root + "/SUB/C****S03.MP4",
                     "/DCIM/***MSDCF/DSC0****.JPG", "/DCIM/***MSDCF/DSC0****.ARW",
                     "/DCIM/***MSDCF/DSC0****.HIF"),
                     "unknown or conflicting path template")
        else:
            _require(len(p) in (36, 40), "unknown binary support shape")
    mains = {p for p in fs if p.startswith(root + "/CLIP/") and not p.endswith(".XML")
             and not is_mxf_main(p, root)}
    entries, identities = {}, set()
    for entry in xml.contents:
        _require(entry.tag == "Material" and entry.get("type") == "MP4",
                 "unsupported material (MXF is inventory only)")
        umid = entry.get("umid", "").upper()
        _require(re.fullmatch("[0-9A-F]{64}", umid) and umid not in identities,
                 "invalid or ambiguous existing UMID")
        identities.add(umid)
        related = []
        for e in (entry, *entry):
            uri = e.get("uri", "")
            _require(uri.startswith("./") and checked_rel(uri) == uri[2:] and
                     (e is entry or (e.tag in ("RelevantInfo", "Proxy") and not len(e))),
                     "unknown related element or URI")
            path = root + "/" + uri[2:].upper()
            _require(not path.endswith(".MXF"), "unsupported MXF catalog reference")
            _require(path not in dirs and path not in related and (preserve_gaps or path in fs),
                     "missing/duplicate XML resource")
            if e is not entry:
                role = ("Proxy", "MP4") if "/SUB/" in path else (
                    "RelevantInfo", "XML" if path.endswith(".XML") else "JPG")
                _require((e.tag, e.get("type")) == role, "XML resource role mismatch")
                _require(e.get("umid", "").upper() != clip.umid.upper(), "UMID already present")
            related.append(path)
        main = related[0]
        _require(main not in entries, "duplicate XML material")
        if preserve_gaps:
            match = re.fullmatch(rf"{root}/CLIP/(C[0-9]{{4}})\.MP4", main)
            _require(match and match[1] != "C0000", "unknown CFexpress main path")
            stem = match[1]
            allowed = {f"{root}/{v.replace('C****', stem)}" for v in PATHS}
            allowed.add(f"{root}/SUB/{stem}S03.MP4")
            _require(set(related) <= allowed, "CFexpress XML contains a cross-clip or unknown reference")
        entries[main] = set(related)
    _require(clip.umid.upper() not in identities, "UMID already present")
    cataloged = {}
    for movie in db.movies:
        key = movie["path"]
        expected = [p[1:].replace("****", f"{movie['number']:04d}") for p in templates]
        proxy = f"{root}/SUB/C{movie['number']:04d}S03.MP4"
        paths = set(filter(None, movie["paths"]))
        _require(movie["paths"][:3] == expected and movie["paths"][3] in (None, proxy)
                 and key not in cataloged and not paths.intersection(dirs)
                 and ((preserve_gaps and key not in entries) or entries.get(key) == paths),
                 "DB/XML movie paths conflict")
        cataloged[key] = paths
    if not preserve_gaps:
        _require(mains == cataloged.keys() == entries.keys(), "file/DB/XML primary inventory conflict")
    else:
        _require(all(re.fullmatch(rf"{root}/CLIP/C(?!0000)[0-9]{{4}}\.MP4", p) for p in mains),
                 "unknown file-only CFexpress main path")
    missing = sorted({p for paths in (*cataloged.values(), *entries.values()) for p in paths} - fs)
    gaps = dict(missing_resources=missing,
                without_xml=sorted((mains | cataloged.keys()) - entries.keys()),
                without_database=sorted((mains | entries.keys()) - cataloged.keys()))
    used = occupied_clip_numbers(fs | dirs | cataloged.keys() | entries.keys(), (root,))
    used.update(reserved_numbers)
    number = next((i for i in range(1, 10000) if i not in used), None)
    _require(number is not None, "no free clip number")
    return db, xml, number, gaps


def _date(t):
    low = t.day << 27 | t.hour << 22 | t.minute << 16 | t.second << 10 | t.microsecond // 1000
    ym = (t.year - 1900) << 4 | t.month
    zone = int(t.utcoffset().total_seconds() // 1800)
    return struct.pack("<II", ym << 12 | (zone & 127) << 1, low), (
        (zone + 96) << 44 | ym << 32 | low)


def _append(old, db, root, n, c):
    out = bytearray(old)
    cursor = s.u32(old, 0x7c44)

    def reserve():
        nonlocal cursor
        while cursor + 1 < s.CAP:
            cursor += 1
            if cursor not in db.records:
                _require(s.slot(old, cursor) == bytes(160), "nonzero free slot")
                out[0x4000 + cursor // 8] |= 1 << (cursor % 8)
                return cursor
        raise ValueError("no safe forward slot")

    def put(i, record):
        struct.pack_into("<H", record, 158, s.checksum(record[:158], 0xfff1))
        pos = s.BASE + i * s.STRIDE
        out[pos:pos + s.STRIDE] = record

    def support(value):
        matches = [i for i, v in db.payloads.items() if v == value]
        _require(len(matches) < 2, "ambiguous support record")
        if matches:
            if isinstance(value, bytes):
                _require(s.u32(db.records[matches[0]], 4) == s.END, "noncanonical video chain")
            return matches[0]
        kind = 1 if isinstance(value, str) else 2
        payload = value.encode("ascii") if kind == 1 else value
        chunks = [payload[p:p + 148] for p in range(0, len(payload), 148)]
        indices = [reserve() for _ in chunks]
        for j, (i, chunk) in enumerate(zip(indices, chunks)):
            r = bytearray(160)
            struct.pack_into("<IIH", r, 0, kind, (indices + [s.END])[j + 1],
                             len(chunk) * 2 + (j == 0))
            r[10:10 + len(chunk)] = chunk
            put(i, r)
        return indices[0]

    index = reserve()
    paths = [support("/" + root + "/" + p) for p in PATHS]
    video = support(bytes(40))
    movie = bytearray(160)
    struct.pack_into("<HBB", movie, 4, 2 * s.u32(old, 0x7c40), 0x18, 2)
    struct.pack_into("<H", movie, 14, n << 2)
    for off, header, stamp in ((16, 0x8010, c.created), (24, 0x8018, c.modified)):
        raw, packed = _date(stamp)
        movie[off:off + 8] = raw
        struct.pack_into("<Q", out, header, packed)
    struct.pack_into("<5H", movie, 0x50, *paths, 0, video)
    struct.pack_into("<III", movie, 0x70, 0, c.mp4_size, c.thumbnail_size)
    put(index, movie)
    struct.pack_into("<I", out, 0x7c44, index)
    for off in (0x7c80, 0x7c88):
        struct.pack_into("<I", out, off, s.u32(old, off) + 1)
    for a, b, p in s.REGIONS:
        struct.pack_into("<I", out, p, s.checksum(out[a:b]))
    return bytes(out)


def _xml_stamp(clip):
    t = clip.modified
    return t.isoformat(timespec="milliseconds" if t.microsecond else "seconds")


def _extend_xml(xml, n, c, root):
    name = f"C{n:04d}"
    video, fps = _format(c.preset)
    el = ET.Element("Material", uri=f"./CLIP/{name}.MP4", type="MP4", videoType=video,
                    audioType="LPCM16", fps=fps, dur=str(c.frames), ch="2",
                    aspectRatio="16:9", offset="0", umid=c.umid.upper(), status="none")
    for uri, typ in ((f"./CLIP/{name}M01.XML", "XML"), (f"./THMBNL/{name}T01.JPG", "JPG")):
        ET.SubElement(el, "RelevantInfo", uri=uri, type=typ)
    raw = ET.tostring(el, encoding="utf-8")
    a, b = xml.stamp
    body = xml.data[:xml.body_end]
    if xml.empty:
        p = xml.open_end - 2
        body = body[:p] + b">" + raw + b"</Contents>" + body[xml.open_end:]
    else:
        body = body[:xml.insert] + raw + body[xml.insert:]
    body = body[:a] + _xml_stamp(c).encode("ascii") + body[b:]
    if root == "M4ROOT":
        return body + xml.tail  # Offline candidate only: preserve observed suffix verbatim.
    # Reuse only the longest space padding run, not a subsequent CR/LF or
    # unrelated trailing bytes (notably in the post-delete snapshot).
    run = max(re.finditer(b" +", xml.tail), key=lambda m: len(m[0]), default=None)
    p, q = run.span() if run else (len(xml.tail), len(xml.tail))
    length = len(body) + len(xml.tail) - (q - p)
    target = max(len(xml.data), ((length + 1023) // 1024) * 1024)
    return body + xml.tail[:p] + b" " * (target - length) + xml.tail[q:]


def _header_date(data, p):
    v = struct.unpack_from("<Q", data, p)[0]
    return (1900 + ((v >> 36) & 255), (v >> 32) & 15, (v >> 27) & 31,
            (v >> 22) & 31, (v >> 16) & 63, (v >> 10) & 63, (v & 1023) * 1000,
            ((v >> 44) - 96) * 1800)


def _verify_db(old, new, before, root, n, c):
    after = s.Database(new)
    _require(not after.issues, "invalid staged DB: " + "; ".join(after.issues[:5]))
    added = sorted(after.records.keys() - before.records.keys())
    _require(added and len(new) == len(old), "no append or changed database size")
    idx = added[0]
    candidate = next((m for m in after.movies if m["index"] == idx), None)
    values = tuple("/" + root + "/" + p for p in PATHS) + (bytes(40),)
    _require(candidate and candidate["number"] == n and not candidate["db_mbps"]
             and candidate["paths"] == [v[1:].replace("****", f"{n:04d}") for v in values[:3]]
             + [None], "unexpected new movie")
    r = after.records[idx]
    # Independent expected fields. Everything not described must be zero,
    # including the omitted identity, proxy, timecodes and high size word.
    _require(r[:4] == bytes(4) and s.u16(r, 4) == s.u32(old, 0x7c40) * 2
             and r[6:14] == b"\x18\x02" + bytes(6) and s.u16(r, 14) == n * 4
             and not any(r[32:80] + r[90:112] + r[124:158])
             and struct.unpack_from("<III", r, 112) == (0, c.mp4_size, c.thumbnail_size),
             "unmodeled sparse descriptor fields")
    for off, h, t in ((16, 0x8010, c.created), (24, 0x8018, c.modified)):
        read = s.record_time(r, off)
        _require(not (s.u32(r, off) & 0xff000f01) and read.isoformat() == t.isoformat()
                 and _header_date(new, h) == (t.year, t.month, t.day, t.hour, t.minute,
                     t.second, t.microsecond, t.utcoffset().total_seconds()), "staged date mismatch")
    next_free = (i for i in range(s.u32(old, 0x7c44) + 1, s.CAP) if i not in before.records)
    _require(idx == next(next_free, None), "wrong movie allocation order")
    expected = [idx]
    for ref, val in zip((*s.refs(r, 80)[:3], s.refs(r, 80)[4]), values):
        prior = [i for i, p in before.payloads.items() if p == val]
        _require(after.payloads.get(ref) == val and len(prior) <= 1, "wrong/ambiguous support")
        if prior:
            _require(ref == prior[0], "existing support not reused")
        else:
            _require(ref == next(next_free, None), "wrong support allocation order")
            support = after.records[ref]
            length = len(val)
            _require(s.u32(support, 0) == (1 if isinstance(val, str) else 2)
                     and s.u32(support, 4) == s.END and s.u16(support, 8) == length * 2 + 1
                     and not any(support[10 + length:158]), "unexpected support bytes")
            expected.append(ref)
    _require(added == expected and s.u32(new, 0x7c44) == idx, "unexpected allocated slots")
    # Compare every byte outside independently derived field ranges. Do not
    # trust the generator to supply a list of changes or a reconstruction.
    bitmap = bytearray(old[0x4000:0x7c00])
    spans = [(0x4000, 0x7c00), (0x7c44, 0x7c48), (0x8010, 0x8020),
             (0x7ffc, 0x8000), (0xbffc, 0xc000)]
    for off in (0x7c80, 0x7c88):
        _require(s.u32(new, off) == s.u32(old, off) + 1, "unexpected counter change")
        spans.append((off, off + 4))
    for i in added:
        _require(not any(s.slot(old, i)), "overwrote nonzero free slot")
        bitmap[i // 8] |= 1 << (i % 8)
        check = 0x7c00 + (i // 8192) * 4
        pos = s.BASE + i * 160
        spans.extend(((check, check + 4), (pos, pos + 160)))
    _require(bitmap == new[0x4000:0x7c00], "unexpected bitmap changes")
    end = 0
    old_view, new_view = memoryview(old), memoryview(new)
    for a, b in sorted(set(spans)):
        _require(old_view[end:a] == new_view[end:a], "unexpected database byte changes")
        end = b
    _require(old_view[end:] == new_view[end:], "existing or inactive record changed")
    return added


def _verify_xml(old, new_data, root, n, c):
    new = _XML(new_data)
    _require(len(new.contents) == len(old.contents) + 1 and
             new.root.get("createdAt") == _xml_stamp(c), "incorrect material count/root date")
    clip = f"C{n:04d}"
    video, fps = _format(c.preset)
    el = new.contents[-1]
    _require(el.tag == "Material" and el.attrib == {
        "uri": f"./CLIP/{clip}.MP4", "type": "MP4", "videoType": video, "fps": fps,
        "dur": str(c.frames), "audioType": "LPCM16", "ch": "2", "aspectRatio": "16:9",
        "offset": "0", "umid": c.umid.upper(), "status": "none"}, "incorrect Material")
    _require([(e.tag, e.attrib, len(e)) for e in el] == [
        ("RelevantInfo", {"uri": f"./CLIP/{clip}M01.XML", "type": "XML"}, 0),
        ("RelevantInfo", {"uri": f"./THMBNL/{clip}T01.JPG", "type": "JPG"}, 0)],
        "incorrect RelevantInfo")
    a, b = old.stamp
    x, y = new.stamp
    _require(old.data[:a] == new_data[:x], "unrelated XML prefix changed")
    stop = old.open_end - 2 if old.empty else old.insert
    start = y + stop - b
    _require(new_data[y:start] == old.data[b:stop], "Properties or prior materials changed")
    if old.empty:
        _require(new_data[start:start + 1] == b">", "unexpected empty Contents expansion")
        start += 1
    added = new_data[start:new.insert]
    _require(re.fullmatch(rb"<Material\s+[^<>]+>\s*<RelevantInfo\s+[^<>]+/>\s*"
                          rb"<RelevantInfo\s+[^<>]+/>\s*</Material>", added),
             "extraneous inserted XML bytes")
    old_end = old.open_end if old.empty else old.insert
    new_end = new.insert + (len(b"</Contents>") if old.empty else 0)
    _require(old.data[old_end:old.body_end] == new_data[new_end:new.body_end],
             "existing XML suffix changed")
    if root == "M4ROOT":
        _require(old.tail == new.tail, "changed CFexpress tail")
    else:
        # Only the original padding run may shrink/grow. Preserve every byte
        # on either side, including a second run following a line ending.
        runs = list(re.finditer(b" +", old.tail))
        cut = max(runs, key=lambda m: m.end() - m.start()).span() if runs else (len(old.tail),) * 2
        prefix, suffix = old.tail[:cut[0]], old.tail[cut[1]:]
        free = len(new.tail) - len(prefix) - len(suffix)
        needed = new.body_end + len(prefix) + len(suffix)
        _require(free >= 0 and new.tail == prefix + bytes([32]) * free + suffix and
                 len(new_data) == max(len(old.data), (needed + 1023) // 1024 * 1024),
                 "unexpected SD padding/growth")


def _report(database, mediapro, after_db, after_xml, root, number, clip, db, xml, gaps):
    added = _verify_db(database, after_db, db, root, number, clip)
    _verify_xml(xml, after_xml, root, number, clip)
    # Wall-clock ordering is diagnostic; it is not a structural invariant.
    dates = dict(created=clip.created.isoformat(), modified=clip.modified.isoformat(),
                 header_creation_policy="new_clip", local_order="empty",
                 prior_latest=None)
    if db.dates:
        slot, prior = max(db.dates.items(), key=lambda item: item[1].replace(tzinfo=None))
        stamp, limit = clip.created.replace(tzinfo=None), prior.replace(tzinfo=None)
        dates.update(local_order="earlier" if stamp < limit else "later" if stamp > limit else "equal",
                     prior_latest=dict(slot=slot, created=prior.isoformat()))
    return dict(number=number, new_slots=added, movie_slot=added[0], offline_only=True,
                dates=dates, existing_catalog_gaps=gaps,
                before_sha256=[sha256(v).hexdigest() for v in (database, mediapro)],
                after_sha256=[sha256(v).hexdigest() for v in (after_db, after_xml)])


def verify_catalog(before_db, before_xml, after_db, after_xml, *, root, model, files,
                   directories, clip, reserved_numbers=()) -> dict:
    """Re-read input and proposed bytes. Does not invoke the append generators."""
    db, xml, n, gaps = _preflight(before_db, before_xml, root, model, files, directories, clip,
                                  reserved_numbers)
    return _report(before_db, before_xml, after_db, after_xml, root, n, clip, db, xml, gaps)


def inspect_append_target(database, mediapro, *, root, files, directories, clip, reserved_numbers=()):
    """Validate the original catalog and reserve a number without changing it."""
    model = _XML(mediapro).model
    _, _, number, _ = _preflight(database, mediapro, root, model, files, directories, clip,
                                   reserved_numbers)
    return model, number


def stage_catalog(database: bytes, mediapro: bytes, *, root: str, model: str,
                  files, directories, clip: ClipSpec, reserved_numbers=()) -> StagedCatalog:
    db, xml, n, gaps = _preflight(database, mediapro, root, model, files, directories, clip,
                                  reserved_numbers)
    binary = _append(database, db, root, n, clip)
    markup = _extend_xml(xml, n, clip, root)
    report = _report(database, mediapro, binary, markup, root, n, clip, db, xml, gaps)
    return StagedCatalog(binary, markup, n, report)
