"""Read back a compact MP4 candidate. Never import the MP4 or RTMD writer."""
from __future__ import annotations

import hashlib
import re
import struct
import uuid
from datetime import datetime
from pathlib import Path
from xml.etree import ElementTree as ET

from .avc_verify import verify_avc
from .encode_options import codec_name, custom_fields
from .mux_read import Movie, require
from .paths import artifact_version, read_local_artifact

# An independent whitelist, including literal XML names (particularly L4, not L40).
EXPECTED = {
    "hd25_5994": (1920, 1080, 60000, 25000, 42, 30, "AVC_1920_1080_HP@L42"),
    "hd50_5994": (1920, 1080, 60000, 50000, 42, 30, "AVC_1920_1080_HP@L42"),
    "hd16_2997": (1920, 1080, 30000, 16000, 40, 30, "AVC_1920_1080_HP@L4"),
    "hd50_2997": (1920, 1080, 30000, 50000, 41, 15, "AVC_1920_1080_HP@L41"),
    "uhd60_2997": (3840, 2160, 30000, 60000, 51, 15, "AVC_3840_2160_HP@L51"),
}


def inspect_rtmd(data, index, scale):
    """Read fixed header, KLV/local set, inverse BCD timecode and sample padding."""
    require(len(data) == 1024 and scale in (30000, 60000), "RTMD size/rate")
    header, version, reserved, metadata, pad, ext, ext_size = struct.unpack_from(">HBB4H", data)
    require((header, version, reserved, ext, ext_size) == (28, 1, 0, 0xf001, 16)
            and header + metadata + pad == 1024, "RTMD header/size")
    flag, hh, mm, ss, ff, nominal, tc, userbits = struct.unpack_from(">4B2H4sI", data, 12)
    require(flag == 1 and userbits == 0 and nominal == scale // 1000, "RTMD time flags/rate")
    require(tc[0] & 0xc0 == 0x40, "RTMD drop-frame flag")
    bcd = [tc[3], tc[2], tc[1] & 127, tc[0] & 63]
    require(all((x & 15) <= 9 and (x >> 4) <= 9 for x in bcd), "RTMD BCD digit")
    h, m, s, f = [(x >> 4) * 10 + (x & 15) for x in bcd]
    half = tc[1] >> 7
    require(h < 24 and m < 60 and s < 60 and f < 30 and (nominal == 60 or half == 0)
            and (not m % 10 or s or f >= 2), "RTMD label out of range or dropped")
    require((hh, mm, ss, ff) == (h, m, s, f * (nominal // 30) + half), "RTMD clocks disagree")
    minutes = h * 60 + m
    ordinal = ((minutes * 60 + s) * 30 + f - 2 * (minutes - minutes // 10)) * (nominal // 30) + half
    require(ordinal == index % (2589408 * (nominal // 30)), "RTMD label/index mismatch")
    at = header
    require(data[at:at+16].hex() == "060e2b34025301010c02010102010000" and data[at+16] == 0x83,
            "RTMD camera set key/BER length type")
    length = int.from_bytes(data[at+17:at+20], "big")
    end = header + metadata
    require(metadata == 80 and length == end - at - 20, "RTMD BER extent")
    at += 20
    fields = {}
    while at < end:
        require(at + 4 <= end, "RTMD truncated tag")
        tag, size = struct.unpack_from(">HH", data, at)
        at += 4
        require(tag not in fields and at + size <= end, "RTMD duplicate/oversize tag")
        fields[tag] = data[at:at+size].hex()
        at += size
    require(fields == {0x3210: "060e2b34040101010401010101020000",
                       0x3219: "060e2b34040101060401010103030000",
                       0x321a: "060e2b34040101010401010102020000"}, "RTMD Rec.709 local set")
    require(not any(data[end:]), "RTMD nonzero padding")
    return tc.hex().upper()


def _prof(m, p):
    w, h, scale, kbps, level, _, _ = p
    b = m.one(m.top, b"uuid")
    require(m.fields(b, "16sII") == (bytes.fromhex("50524f4621d24fcebb88695cfac9c740"), 0, 3),
            "PROF identifier/count")
    f, v, a = _children(m, b, (b"FPRF", b"VPRF", b"APRF"), 24)
    require(m.fields(f, "III") == (0, 0x20000000, 0) and f.end-f.data == 12, "FPRF")
    rate = 0x3bf0a6 if scale == 60000 else 0x1df853
    require(v.end-v.data == 44 and m.fields(v, "II4s4BHH4I4H") ==
            (0, 1, b"avc1", 1, 100, 0, level, 3, 2, kbps, kbps, rate, rate, w, h, 1, 1),
            "VPRF declaration mismatch")
    require(a.end-a.data == 36 and m.fields(a, "II4s6I") ==
            (0, 2, b"twos", 0, 0, 1536, 1536, 48000, 2), "APRF declaration mismatch")


def _children(m, b, kinds, skip=0):
    children = m.children(b, skip)
    require(tuple(c.kind for c in children) == kinds, f"unexpected {b.kind!r} structure")
    return children


def _headers(m, t, i, qt, duration, w, h):
    tk = t.tkhd
    require(tk.end-tk.data == 84 and m.fields(tk, "6I") == (7, qt, qt, i, 0, duration)
            and m.fields(tk, "II", 76) == ((w << 16, h << 16) if i == 1 else (0,0))
            and m.fields(tk, "H", 36) == (256 if i == 2 else 0,), "track header fields")
    require(m.fields(tk,"9I",40) == (65536,0,0,0,65536,0,0,0,1073741824), "track transform")
    require(t.mdhd.end-t.mdhd.data == 24 and m.fields(t.mdhd, "III") == (0, qt, qt)
            and m.fields(t.mdhd, "HH", 20) == (0x55c4,0) and t.edit_duration == duration,
            "track clock or edit duration")
    nodes = [b"tkhd"] + ([b"tref"] if i == 3 else []) + [b"edts", b"mdia", b"uuid"]
    _children(m, t.box, tuple(nodes))
    mdia = m.child(t.box, b"mdia")
    _, hdlr, mi = _children(m, mdia, (b"mdhd",b"hdlr",b"minf"))
    media_header = (b"vmhd",b"smhd",b"nmhd")[i-1]
    mh, _, _ = _children(m, mi, (media_header,b"dinf",b"stbl"))
    require(m.fields(hdlr,"II") == (0,0) and m.raw(mh) ==
            (b"\0\0\0\1"+bytes(8),bytes(8),bytes(4))[i-1], "media header")
    expected_tables = {b"stsd",b"stts",b"stsc",b"stsz",b"stco"}
    if i == 1:
        expected_tables |= {k for k in (b"ctts",b"stss") if k in t.tables}
    require(set(t.tables) == expected_tables, "unexpected timing or auxiliary sample table")


def _xml(m, x, frames, p, endpoints):
    require(frames >= 2, "NRT start/end timecodes must describe distinct frames")
    meta = m.one(m.top, b"meta")
    handler, xml = _children(m, meta, (b"hdlr", b"xml "), 4)
    require(m.fields(meta, "I") == (0,) and m.fields(handler, "4s", 8) == (b"nrtm",),
            "NRT metadata handler")
    raw = m.raw(xml)
    require(raw[:4] == bytes(4) and raw[4:] == x, "embedded and sidecar XML differ")
    require(b"<!" not in x and b"\0" not in x, "unexpected XML declarations or encoding")
    try:
        root = ET.fromstring(x.decode("utf-8"))
    except (ET.ParseError, UnicodeError) as exc:
        raise ValueError("invalid NRT XML") from exc
    ns = "{urn:schemas-professionalDisc:nonRealTimeMeta:ver.2.00}"
    require(root.tag == ns+"NonRealTimeMeta", "NRT namespace")
    tree = {
        "NonRealTimeMeta": ("TargetMaterial","Duration","LtcChangeTable","CreationDate",
                            "TypicalUbit","KeyFrame","VideoFormat","AudioFormat","RecordingMode",
                            "AcquisitionRecord"),
        "LtcChangeTable": ("LtcChange","LtcChange"),
        "VideoFormat": ("VideoRecPort","VideoFrame","VideoLayout"),
        "AudioFormat": ("AudioRecPort","AudioRecPort"),
        "AcquisitionRecord": ("Group",),
        "Group": ("Item","Item","Item"),
    }
    for node in root.iter():
        require(node.tag.startswith(ns) and tuple(ch.tag for ch in node) ==
                tuple(ns + tag for tag in tree.get(node.tag[len(ns):], ())), "unexpected NRT element")

    def attrs(path):
        nodes = root.findall("/".join(ns+t for t in path.split("/")))
        require(len(nodes) == 1, "NRT missing or duplicate " + path)
        return nodes[0].attrib

    umid = attrs("TargetMaterial").get("umidRef", "")
    require(re.fullmatch(r"060A2B340101010501010D2313000000[0-9A-F]{32}", umid)
            and uuid.UUID(hex=umid[32:]).version == 4, "invalid material UMID")
    stamp_text = attrs("CreationDate").get("value", "")
    stamp = datetime.fromisoformat(stamp_text)
    require(stamp.utcoffset() is not None and stamp_text == root.get("lastUpdate"), "NRT creation time")
    require(attrs("Duration") == {"value": str(frames)}, "NRT duration")
    require(attrs("TypicalUbit") == {"value":"0000000000000000"} and attrs("KeyFrame") == {"frameCount":"0"}
            and attrs("VideoFormat/VideoRecPort") == {"port":"OTHERS"} and attrs("RecordingMode") ==
            {"type":"normal","cacheRec":"false"} and attrs("AcquisitionRecord/Group") ==
            {"name":"CameraUnitMetadataSet"}, "NRT recording declarations")
    scale = p[2]
    fps = {60000: "59.94p", 30000: "29.97p"}[scale]
    require(attrs("VideoFormat/VideoFrame") == {"videoCodec": p[-1], "captureFps": fps, "formatFps": fps}
            and attrs("VideoFormat/VideoLayout") == {"pixel": str(p[0]), "numOfVerticalLine": str(p[1]),
                                                    "aspectRatio": "16:9"}, "NRT video format")
    require(attrs("LtcChangeTable") == {"tcFps": "30", "halfStep": str(scale==60000).lower()},
            "NRT LTC cadence")
    labels = root.findall(ns+"LtcChangeTable/"+ns+"LtcChange")
    require([e.attrib for e in labels] == [
        {"frameCount": str(i), "value": tc, "status": status}
        for i, tc, status in [(0, endpoints[0], "increment"), (frames-1, endpoints[1], "end")]],
        "NRT timecode endpoints")
    ports = root.findall(ns+"AudioFormat/"+ns+"AudioRecPort")
    require(attrs("AudioFormat") == {"numOfChannel": "2"} and [e.attrib for e in ports] ==
            [{"audioCodec":"LPCM16", "port":"OTHERS", "trackDst": ch} for ch in ("CH1","CH2")],
            "NRT audio format")
    items = root.findall(ns+"AcquisitionRecord/"+ns+"Group/"+ns+"Item")
    require([e.attrib for e in items] == [{"name": name, "value": "rec709"} for name in
            ("CaptureGammaEquation", "CaptureColorPrimaries", "CodingEquations")], "NRT color declaration")
    return umid, stamp_text, int(stamp.timestamp()) + 2082844800


def _pcm_hash(t, samples, pad):
    """Read original PCM extent directly, trimming or zero-extending at the boundary."""
    digest = hashlib.sha256()
    missing = samples * 4
    for pos, _, length in t.chunks:
        n = min(missing, length)
        for piece in range(0, n, 65536):
            digest.update(t.movie.buf[pos + piece:pos + min(n, piece + 65536)])
        missing -= n
        if not missing:
            break
    require(pad or not missing, "PCM prematurely ended")
    while missing:
        n = min(65536, missing)
        digest.update(bytes(n))
        missing -= n
    return digest.hexdigest()


def validate_candidate(mp4: Path, sidecar: Path, base_mov: Path, preset_id: str) -> dict:
    """Structural, elementary-stream and PCM checks. Not a decode or a deployment permit."""
    version = artifact_version(mp4)
    require(0 < version[2] < 1 << 32, "candidate reaches 4 GiB")
    p = EXPECTED.get(preset_id)
    if p is None:
        w, h, fps, mbps, level, gop = custom_fields(preset_id)
        p = (w, h, fps, mbps * 1000, level, gop, codec_name(w, h, level))
    w, h, scale, _, _, gop, _ = p
    with Movie(mp4) as m, Movie(base_mov) as b:
        require(artifact_version(mp4, m.file) == version and len(m.buf) == version[2],
                "MP4 changed before structural validation")
        require([x.kind for x in m.top] == [b"ftyp", b"uuid", b"mdat", b"moov", b"meta"]
                and m.raw(m.top[0]) == b"XAVC\x01\x00\x1f\xffXAVCmp42iso2"
                and m.mdat.data == 192 and m.mdat.data-m.mdat.start == 16, "compact MP4 layout")
        _prof(m, p)
        require([(t.handler, t.entry.kind) for t in m.tracks] ==
                [(b"vide", b"avc1"), (b"soun", b"twos"), (b"meta", b"rtmd")], "three typed tracks")
        require([(t.handler, t.entry.kind) for t in b.tracks] ==
                [(b"vide", b"avc1"), (b"soun", b"twos")], "base track types")
        v, a, r = m.tracks
        bv, ba = b.tracks
        n, samples = v.count, v.count * 48000 * 1001 // scale
        require(n <= 500000 and n == bv.count == r.count and samples == a.count, "track sample counts")
        require(m.fields(v.entry, "HH", 24) == b.fields(bv.entry, "HH", 24) == (w, h)
                and len(m.children(v.entry, 78)) == 1 and m.raw(a.entry)[8:] ==
                bytes.fromhex("00000000000000000002001000000000bb800000")
                and m.raw(r.entry) == bytes.fromhex("0000000000000001"), "sample entry fields")
        require(ba.unit == 4 and ba.scale == 48000 and ba.edit == 0 and
                b.fields(ba.entry, "HH", 16) == (2,16) and b.fields(ba.entry, "I", 24) == (48000<<16,),
                "base audio format")
        require(v.scale == r.scale == bv.scale == scale and v.stts == bv.stts == r.stts == [(n, 1001)]
                and a.scale == 48000 and a.stts == [(samples, 1)] and a.unit == 4 and r.unit == 1024
                and not a.ctts and not r.ctts and v.ctts == bv.ctts and v.edit == bv.edit
                and a.edit == r.edit == 0 and v.sync == bv.sync, "sample timing or edit mismatch")
        duration = n * 1001
        off = [d for cnt, d in v.ctts for _ in range(cnt)] if v.ctts else [0]*n
        require(sorted(i*1001 + d - v.edit for i, d in enumerate(off)) == list(range(0,duration,1001)),
                "edit/composition does not present every frame exactly once")
        groups = range(0, n, gop)
        require(all(len(t.chunks) == len(groups) for t in m.tracks), "wrong number of interleave groups")
        pos = m.mdat.data
        for i, first in enumerate(groups):
            last = min(n, first + gop)
            pcm = last*48000*1001//scale - first*48000*1001//scale
            for t, expected in ((r,last-first), (v,last-first), (a,pcm)):
                offset, count, length = t.chunks[i]
                require((pos, expected) == (offset, count), "wrong chunk order, offset, or grouping")
                pos += length
        require(pos == m.mdat.end, "unindexed bytes in mdat")
        endpoints = [None, None]
        for i, sample in enumerate(r.samples()):
            tc = inspect_rtmd(sample, i, scale)
            if not i:
                endpoints[0] = tc
            endpoints[1] = tc
        sidecar_bytes = read_local_artifact(sidecar, 65536)
        umid, stamp, qt = _xml(m, sidecar_bytes, n, p, endpoints)
        mv = m.child(m.moov, b"mvhd")
        _children(m, m.moov, (b"mvhd",b"trak",b"trak",b"trak"))
        require(mv.end-mv.data == 100 and m.fields(mv, "5I") == (0, qt, qt, scale, duration)
                and m.fields(mv, "IH", 20) == (65536,256) and m.fields(mv, "9I", 36) ==
                (65536,0,0,0,65536,0,0,0,1073741824) and m.fields(mv, "I", 96) == (4,),
                "movie clock/next track")
        for i, t in enumerate(m.tracks, 1):
            _headers(m, t, i, qt, duration, w, h)
            usmt = m.child(t.box, b"uuid")
            require(m.fields(usmt, "16s")[0].hex() == "55534d5421d24fcebb88695cfac9c740",
                    "USMT identifier")
            item, = _children(m, usmt, (b"MTDT",), 16)
            require(item.end-item.data == 20 and m.fields(item, "HHIHHII") ==
                    (1,18,10,0x55c4,0,16 if i == 3 else 1,0), "USMT track class")
        cdsc, = _children(m, m.child(r.box, b"tref"), (b"cdsc",))
        require(m.raw(cdsc) == b"\0\0\0\1", "wrong RTMD track reference")
        digest = _pcm_hash(a, samples, False)
        require(digest == _pcm_hash(ba, samples, True), "PCM payload differs from aligned base")
        sync = set(v.sync) if v.sync is not None else None
        flags = (sync is None or i in sync for i in range(1, n+1))
        elementary = verify_avc(v.avcc(), v.samples(), preset_id, base_avcc=bv.avcc(),
                                base_samples=bv.samples(), composition_offsets=iter(off), sync_flags=flags)
        mp4_sha256 = hashlib.sha256(m.buf).hexdigest()
        require(artifact_version(mp4, m.file) == artifact_version(mp4) == version,
                "MP4 changed during structural validation")
    return dict(frames=n, duration_ticks=duration, timescale=scale, audio_samples=samples,
                pcm_sha256=digest, groups=len(groups), umid=umid, creation_time=stamp,
                start_timecode=endpoints[0], end_timecode=endpoints[1], avc=elementary,
                mp4_fingerprint={"size": version[2], "sha256": mp4_sha256},
                xml_fingerprint={"size": len(sidecar_bytes),
                                 "sha256": hashlib.sha256(sidecar_bytes).hexdigest()},
                camera_playback="untested", card_write_authorized=False)
