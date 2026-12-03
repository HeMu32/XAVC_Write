"""Local staging only: construct compact three-track XAVC candidates from fields."""
from __future__ import annotations

import os
import re
import shutil
import struct
import tempfile
import uuid
from datetime import datetime
from pathlib import Path
from xml.etree import ElementTree as ET

from . import rtmd
from .encode import resolve_preset
from .mux_read import Movie, require
from .paths import real_root, under

LIMIT = 1 << 32
UUID_TAIL = bytes.fromhex("21d24fce bb88695c fac9c740")
MATRIX = struct.pack(">9I", 65536, 0, 0, 0, 65536, 0, 0, 0, 1 << 30)


def pack(fmt, *values):
    return struct.pack(">" + fmt, *values)


def atom(kind, payload):
    return pack("I4s", 8 + len(payload), kind) + payload


def full(kind, payload=b"", flags=0):
    return atom(kind, pack("I", flags) + payload)


def table(kind, fmt, rows):
    row = struct.Struct(">" + fmt)
    return full(kind, pack("I", len(rows)) + b"".join(row.pack(*r) for r in rows))


def profile(p):
    fps = {60000: 0x003BF0A6, 30000: 0x001DF853}[p.fps_num]
    kbps = p.mbps * 1000
    descriptor = full(b"FPRF", pack("II", 1 << 29, 0))
    descriptor += full(b"VPRF", pack("I4s4B2H4I4H", 1, b"avc1", 1, 100, 0, p.level,
                                     3, 2, kbps, kbps, fps, fps, p.width, p.height, 1, 1))
    descriptor += full(b"APRF", pack("I4s6I", 2, b"twos", 0, 0, 1536, 1536, 48000, 2))
    return atom(b"uuid", b"PROF" + UUID_TAIL + pack("II", 0, 3) + descriptor)


def handler(code, name):
    return full(b"hdlr", pack("I4s", 0, code) + bytes(12) + name + b"\0")


def entries(p, avcc):
    ref = pack("6xH", 1)
    visual = ref + pack("16xHHIIIH32pHh", p.width, p.height, 72 << 16, 72 << 16, 0, 1,
                        b"AVC Coding", 24, -1)
    audio = ref + pack("8xHH4xI", 2, 16, 48000 << 16)
    return atom(b"avc1", visual + atom(b"avcC", avcc)), atom(b"twos", audio), atom(b"rtmd", ref)


def track(track_id, p, entry, stamp, movie_duration, edit, chunks, count, sizes, unit, ctts, sync):
    is_video = track_id == 1
    audio = track_id == 2
    clock = 48000 if audio else p.fps_num
    delta = 1 if audio else 1001
    tkhd = full(b"tkhd", pack("5I8x4H", stamp, stamp, track_id, 0, movie_duration,
                               0, 0, 256 if audio else 0, 0)
                + MATRIX + pack("II", p.width << 16 if is_video else 0,
                                p.height << 16 if is_video else 0), 7)
    edits = atom(b"edts", full(b"elst", pack("IIiI", 1, movie_duration, edit, 65536)))
    mdhd = full(b"mdhd", pack("4IHH", stamp, stamp, clock, count * delta, 0x55C4, 0))
    code, name, header = (
        (b"vide", b"Video Media Handler", full(b"vmhd", bytes(8), 1)),
        (b"soun", b"Sound Media Handler", full(b"smhd", bytes(4))),
        (b"meta", b"Timed Metadata Media Handler", full(b"nmhd"))
    )[track_id - 1]
    dinf = atom(b"dinf", full(b"dref", pack("I", 1) + full(b"url ", flags=1)))
    stbl = full(b"stsd", pack("I", 1) + entry) + table(b"stts", "II", [(count, delta)])
    if ctts:
        stbl += table(b"ctts", "II", ctts)
    runs = [(i + 1, n, 1) for i, (_, n) in enumerate(chunks) if not i or chunks[i-1][1] != n]
    stbl += table(b"stsc", "III", runs)
    stbl += full(b"stsz", pack("II", unit, count) + b"".join(pack("I", s) for s in sizes))
    stbl += table(b"stco", "I", [(pos,) for pos, _ in chunks])
    if sync is not None:
        stbl += table(b"stss", "I", [(s,) for s in sync])
    media = atom(b"mdia", mdhd + handler(code, name) + atom(b"minf", header + dinf + atom(b"stbl", stbl)))
    tref = atom(b"tref", atom(b"cdsc", pack("I", 1))) if track_id == 3 else b""
    # MTDT: one typed record, language und, binary value. Track class
    # values are observed conventions, not claimed mandatory flags.
    record = pack("HHIHHII", 1, 18, 10, 0x55C4, 0, 16 if track_id == 3 else 1, 0)
    usmt = atom(b"uuid", b"USMT" + UUID_TAIL + atom(b"MTDT", record))
    return atom(b"trak", tkhd + tref + edits + media + usmt)


def nrt(p, umid, stamp, frames):
    root = ET.Element("NonRealTimeMeta", xmlns="urn:schemas-professionalDisc:nonRealTimeMeta:ver.2.00",
                      lastUpdate=stamp)
    child = ET.SubElement
    child(root, "TargetMaterial", umidRef=umid)
    child(root, "Duration", value=str(frames))
    ltc = child(root, "LtcChangeTable", tcFps="30", halfStep=str(p.fps_num == 60000).lower())
    for frame, status in [(0, "increment"), (frames - 1, "end")]:
        child(ltc, "LtcChange", frameCount=str(frame), status=status,
              value=rtmd.timecode(frame, p.fps_num).hex().upper())
    child(root, "CreationDate", value=stamp)
    child(root, "TypicalUbit", value="0000000000000000")
    child(root, "KeyFrame", frameCount="0")
    video = child(root, "VideoFormat")
    child(video, "VideoRecPort", port="OTHERS")
    fps = {30000: "29.97p", 60000: "59.94p"}[p.fps_num]
    name = f"AVC_{p.width}_{p.height}_HP@L{p.level if p.level % 10 else p.level // 10}"
    child(video, "VideoFrame", videoCodec=name, captureFps=fps, formatFps=fps)
    child(video, "VideoLayout", pixel=str(p.width), numOfVerticalLine=str(p.height), aspectRatio="16:9")
    audio = child(root, "AudioFormat", numOfChannel="2")
    for channel in ("CH1", "CH2"):
        child(audio, "AudioRecPort", port="OTHERS", audioCodec="LPCM16", trackDst=channel)
    child(root, "RecordingMode", type="normal", cacheRec="false")
    group = child(child(root, "AcquisitionRecord"), "Group", name="CameraUnitMetadataSet")
    for field in ("CaptureGammaEquation", "CaptureColorPrimaries", "CodingEquations"):
        child(group, "Item", name=field, value="rec709")
    ET.indent(root, space="  ")
    return ET.tostring(root, encoding="utf-8", xml_declaration=True) + b"\n"


class Pcm:
    def __init__(self, track):
        self.chunks = iter(track.chunks)
        self.buf = track.movie.buf
        self.remaining = self.pos = 0

    def take(self, size):
        out = bytearray()
        while size:
            if not self.remaining:
                chunk = next(self.chunks, None)
                if chunk is None:
                    out.extend(bytes(size))
                    break
                self.pos, _, self.remaining = chunk
            n = min(self.remaining, size)
            out.extend(self.buf[self.pos:self.pos + n])
            self.pos += n
            self.remaining -= n
            size -= n
        return out


def _write(out, data):
    require(out.tell() + len(data) < LIMIT, "candidate reaches 4 GiB")
    if out.write(data) != len(data):
        raise OSError("short write")


def _render(base, out, preset_id, stamp, qt, umid):
    from .avc import prepare_avc

    p = resolve_preset(preset_id)
    require(len(base.tracks) == 2, "expected video and PCM tracks")
    v, a = base.tracks
    require(v.count >= 2, "At least two complete frames are required for NRT start/end timecodes")
    require(v.handler == b"vide" and v.entry.kind == b"avc1" and v.count <= 500000 and
            v.scale == p.fps_num and v.stts == [(v.count, 1001)] and
            base.fields(v.entry, "HH", 24) == (p.width, p.height), "wrong MOV video description")
    require(a.handler == b"soun" and a.entry.kind == b"twos" and a.scale == 48000 and a.unit == 4 and
            a.stts == [(a.count, 1)] and a.edit == 0 and base.fields(a.entry, "HH", 16) == (2, 16)
            and base.fields(a.entry, "I", 24) == (48000 << 16,), "wrong MOV PCM description")
    avc = prepare_avc(v.avcc(), v.samples, preset_id)
    require(avc.frame_count == v.count, "retimer frame count")
    videos = iter(avc.iter_samples())
    pcm = Pcm(a)
    ftyp = atom(b"ftyp", pack("4sI12s", b"XAVC", 0x01001FFF, b"XAVCmp42iso2"))
    _write(out, ftyp + profile(p))
    start = out.tell()
    _write(out, pack("I4sQ", 1, b"mdat", 0))
    chunks = [[], [], []]
    sizes = []
    pcm_end = 0
    for first in range(0, v.count, p.gop):
        last = min(first + p.gop, v.count)
        n = last - first
        if first % (32 * p.gop) == 0:
            available = shutil.disk_usage(Path(out.name).parent).free
            source_bytes = v.unit * n if v.unit else sum(v.sizes[first:last])
            pcm_bytes = 4 * (last * 48000 * 1001 // p.fps_num - pcm_end)
            require(available > source_bytes + pcm_bytes + 1152*n + (1 << 20),
                    "insufficient space during local mux")
        chunks[2].append((out.tell(), n))
        _write(out, b"".join(rtmd.packet(i, p.fps_num) for i in range(first, last)))
        chunks[0].append((out.tell(), n))
        for _ in range(n):
            sample = next(videos, None)
            require(sample and len(sample) <= 32 << 20, "missing/oversize retimed sample")
            sizes.append(len(sample))
            _write(out, sample)
        target = last * 48000 * 1001 // p.fps_num
        chunks[1].append((out.tell(), target - pcm_end))
        _write(out, pcm.take((target - pcm_end) * 4))
        pcm_end = target
    require(next(videos, None) is None, "excess retimed samples")
    end = out.tell()
    out.seek(start + 8)
    _write(out, pack("Q", end - start))
    out.seek(end)
    duration = v.count * 1001
    moov = full(b"mvhd", pack("5IH10x", qt, qt, p.fps_num, duration, 65536, 256)
                + MATRIX + bytes(24) + pack("I", 4))
    es = entries(p, avc.avcc)
    for i, (count, usizes, unit, edit, ctts, sync) in enumerate((
            (v.count, sizes, 0, v.edit, v.ctts, v.sync),
            (pcm_end, (), 4, 0, (), None), (v.count, (), 1024, 0, (), None))):
        moov += track(i + 1, p, es[i], qt, duration, edit, chunks[i], count, usizes, unit, ctts, sync)
    _write(out, atom(b"moov", moov))
    xml = nrt(p, umid, stamp, v.count)
    _write(out, full(b"meta", handler(b"nrtm", b"Non-Real Time Metadata") + full(b"xml ", xml)))
    return xml


def build_candidate(base_mov: Path, job_dir: Path, preset_id: str, clip: str, stamp: datetime,
                    *, unallocated=False, bound_volume=False) -> dict:
    """Build in an existing job directory, not a catalogued media directory."""
    resolve_preset(preset_id)
    require(re.fullmatch(r"C[0-9]{4}", clip) and (clip == "C0000") == unallocated,
            "invalid clip stem for the selected build mode")
    require(isinstance(stamp, datetime) and stamp.utcoffset() is not None, "timezone required")
    require(Path(base_mov).suffix.casefold() == ".mov", "expected local encoded MOV, not source media")
    stamp = stamp.replace(microsecond=0)
    qt = int(stamp.timestamp()) + 2082844800
    require(0 <= qt < 2**32 and stamp.utcoffset().total_seconds() % 60 == 0, "unsupported timestamp")
    job = real_root(job_dir, bound_volume=bound_volume)
    base_mov = under(real_root(Path(base_mov).parent, bound_volume=bound_volume), Path(base_mov).name)
    mp4, xml_path = under(job, clip + ".MP4"), under(job, clip + "M01.XML")
    if mp4.exists() or xml_path.exists():
        raise FileExistsError("candidate destination already exists")
    require(0 < base_mov.stat().st_size < LIMIT, "unsupported base MOV size")
    stamp_text = stamp.isoformat(timespec="seconds")
    umid = "060A2B340101010501010D2313000000" + uuid.uuid4().hex.upper()
    from .mux_validate import validate_candidate

    with tempfile.TemporaryDirectory(prefix=".mux-", dir=job) as tmp:
        staged = Path(tmp) / mp4.name
        side = Path(tmp) / xml_path.name
        with Movie(base_mov) as base, staged.open("xb") as out:
            reserve = base_mov.stat().st_size + base.tracks[0].count * 1536 + (2 << 20)
            require(shutil.disk_usage(job).free > reserve, "insufficient local staging space")
            xml = _render(base, out, preset_id, stamp_text, qt, umid)
        side.write_bytes(xml)
        checks = validate_candidate(staged, side, base_mov, preset_id)
        require(checks["umid"] == umid and checks["creation_time"] == stamp_text,
                "candidate identity or timestamp mismatch")
        # Publish without replacing existing files. A failure on the second
        # name leaves an inert local MP4 and raises; no card commit is implied.
        for src, dest in ((staged, mp4), (side, xml_path)):
            if os.name == "nt":
                os.rename(src, dest)
            else:
                os.link(src, dest)
    return {**checks, "clip": clip, "mp4": str(mp4), "xml": str(xml_path), "preset_id": preset_id}
