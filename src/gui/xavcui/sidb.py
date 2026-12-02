"""Offline SIDB reader for the observed 160-byte allocation, not a card driver.

Little-endian field map: Load/ConvRecordInfo2RecordStructure, experiments
0033/0036 and the gui-writer-plan. Slot 0 is a reserved unchecked sentinel.
Path/binary heads have bit 0 at +8 set; continuation slots do not. Movie
references (+50h..+5ah) use one extra bit each at +5ch. Photos use +40h/+4ch.
"""
import re
import struct
from collections import Counter
from datetime import datetime, timedelta, timezone


MAGIC = bytes.fromhex("9c0cdd8b900254017f91efcaebe3df05")
BASE, STRIDE, CAP = 0x10000, 160, 60032
SIZE = BASE + STRIDE * CAP
END = 0xffffffff
ROOTS = ("PRIVATE/M4ROOT", "M4ROOT")
SENTINEL = b"\x01\0\0\0" + b"\xff" * 4 + bytes(152)
REGIONS = ([(i, i + 1024, 0x7c00 + (i - 0x4000) // 256)
            for i in range(0x4000, 0x7c00, 1024)]
           + [(0, 0x3ffc, 0x3ffc), (0x7c40, 0x7ffc, 0x7ffc),
              (0x8000, 0xbffc, 0xbffc), (0xc000, 0xfffc, 0xfffc)])


def u16(data, offset):
    return struct.unpack_from("<H", data, offset)[0]


def u32(data, offset):
    return struct.unpack_from("<I", data, offset)[0]


def checksum(data, modulus=0xfffffffb):
    padded = bytes(data) + bytes(-len(data) % 8)
    words = struct.unpack(f"<{len(padded) // 8}Q", padded)
    return (sum(words) & 0xffffffffffffffff) % modulus


def record_time(record, offset=16):
    high, low = struct.unpack_from("<II", record, offset)
    half = (high >> 1) & 127
    half -= 128 if half >= 64 else 0
    return datetime(1900 + ((high >> 16) & 255), (high >> 12) & 15,
                    low >> 27, (low >> 22) & 31, (low >> 16) & 63,
                    (low >> 10) & 63, (low & 1023) * 1000,
                    timezone(timedelta(minutes=30 * half)))


def refs(record, base):
    flags = record[base + 12]
    return tuple(u16(record, base + 2 * i) | ((flags >> i & 1) << 16)
                 for i in range(6))


def slot(data, index):
    pos = BASE + STRIDE * index
    return data[pos:pos + STRIDE]


def _movie_path(template, number, field):
    parent = ("CLIP", "CLIP", "THMBNL", "SUB")[field]
    endings = (r"\.(?:MP4|MXF|MOV)", r"M[0-9]{2}\.XML",
               r"T[0-9]{2}\.JP(?:E)?G", r"S[0-9]{2}\.(?:MP4|MXF)")[field]
    for root in ROOTS:
        prefix = f"/{root}/{parent}/"
        if template.upper().startswith(prefix):
            name = template[len(prefix):].upper().replace("C****", f"C{number:04d}")
            if re.fullmatch(f"C{number:04d}" + endings, name):
                return prefix[1:] + name
    raise ValueError("unmodeled movie path")


class Database:
    def __init__(self, data):
        self.issues, self.movies, self.unresolved = [], [], []
        self.records, self.payloads, self.dates = {}, {}, {}
        self.bad = set()
        if len(data) < BASE or u32(data, 0x30) != STRIDE:
            self.issues.append("truncated header or unsupported stride")
            return
        geometry = struct.unpack_from("<8I", data, 0x28)
        if (data[:16] != MAGIC or geometry != (0x20001, SIZE, STRIDE, 158,
                                               148, 148, 146, CAP) or len(data) != SIZE):
            self.issues.append("unknown SIDB magic, version, length or geometry")
        for a, b, p in REGIONS:
            if checksum(data[a:b]) != u32(data, p):
                self.issues.append(f"region checksum at {p:#x}")
        if any(data[0x4000 + CAP // 8:0x7c00]):
            self.issues.append("bitmap outside capacity")
        trust_header = not self.issues
        limit = min(CAP, (len(data) - BASE) // STRIDE)
        for byte, mask in enumerate(data[0x4000:0x4000 + (limit + 7) // 8]):
            while mask:
                bit = mask & -mask
                i = byte * 8 + bit.bit_length() - 1
                mask ^= bit
                if i >= limit:
                    continue
                r = self.records[i] = slot(data, i)
                if i and checksum(r[:158], 0xfff1) != u16(r, 158):
                    self.bad.add(i)
                    self.issues.append(f"record {i}: checksum")
        if self.records.get(0) != SENTINEL:
            self.issues.append("invalid reserved slot")
        if not 0 < u32(data, 0x7c40) < 32768 or u32(data, 0x7c44) >= CAP:
            self.issues.append("invalid generation or allocation cursor")

        covered = set()
        for i, r in self.records.items():
            if not i:
                continue
            kind = r[0]
            if kind not in (0, 1, 2, 3):
                self.issues.append(f"record {i}: unknown type")
            if kind in (1, 2) and r[8] & 1:
                try:
                    value, chain = self._chain(i, kind)
                    if covered.intersection(chain):
                        raise ValueError("shared chain fragment")
                    covered.update(chain)
                    self.payloads[i] = value.decode("ascii") if kind == 1 else value
                except ValueError as exc:
                    self.issues.append(f"record {i}: {exc}")
        if any(i and r[0] in (1, 2) and i not in covered for i, r in self.records.items()):
            self.issues.append("unreadable or orphan support fragment")
        roots = {root for p in self.payloads.values() if isinstance(p, str)
                 for root in ROOTS if p.upper().startswith("/" + root + "/")}
        counts, owners = Counter(), Counter()
        for i, r in self.records.items():
            if r[0] & 15 or not i:
                continue
            issues = []
            if not u16(r, 4) >> 1:
                issues.append("zero content generation")
            kind = r[7] & 15
            counts[kind] += 1
            if kind not in (1, 2, 3):
                self.issues.append(f"record {i}: unknown content kind")
                continue
            try:
                self.dates[i] = record_time(r)
            except ValueError:
                issues.append("invalid creation date")
            if i in self.bad:
                issues.append("descriptor checksum")
            base = 0x40 if kind == 1 else 0x50
            ref = refs(r, base)
            for j, n in enumerate(ref[:5]):
                if n and not isinstance(self.payloads.get(n), str if j < 4 else bytes):
                    issues.append(f"bad support reference {j}")
            arrays = [(ref[5], r[base + 13] >> 4, 2)]
            if kind == 1:
                arrays.append((u16(r, 0x58) | ((r[0x5a] >> 3 & 1) << 16), r[0x5a] >> 4, 3))
                props = u16(r, 0x6c) | ((r[0x4c] >> 6 & 1) << 16)
                if props and not isinstance(self.payloads.get(props), bytes):
                    issues.append("bad photo property reference")
            for n, position, subtype in arrays:
                if n:
                    a = self.records.get(n)
                    if (not a or n in self.bad or a[0] != 3 or a[4] != subtype
                            or not (u16(a, 6) >> position & 1)):
                        issues.append("bad identity array reference")
                    owners[n] += 1
            if kind != 1:
                number = u16(r, 14) >> 2
                paths = []
                for j, n in enumerate(ref[:4]):
                    p = None
                    if n:
                        try:
                            p = _movie_path(self.payloads.get(n, ""), number, j)
                        except (ValueError, TypeError):
                            issues.append(f"unresolved movie path {j}")
                    paths.append(p)
                rate = None
                v = self.records.get(ref[4])
                if not (v and ref[4] not in self.bad and v[0] == 2 and
                        u32(v, 4) == END and u16(v, 8) == 81):
                    issues.append("unmodeled video attribute")
                elif v[10] & 1 and i not in self.bad and trust_header:
                    rate = u16(v, 12) or None
                if kind != 2 or not 1 <= number <= 9999:
                    issues.append("unmodeled movie numbering")
                path = paths[0]
                root = next((root for root in ROOTS if path and path.startswith(root + "/")), None)
                if root and any(p and not p.startswith(root + "/") for p in paths):
                    issues.append("conflicting movie path roots")
                if not path:
                    issues.append("missing primary path; number-only candidate")
                    if len(roots) == 1 and kind == 2 and 1 <= number <= 9999:
                        path = f"{next(iter(roots))}/CLIP/C{number:04d}.MP4"
                trusted = trust_header and i not in self.bad
                if not trust_header:
                    issues.append("untrusted header; candidate only")
                movie = dict(index=i, number=number, path=path, paths=paths if trusted else [None]*4,
                             thumbnail=paths[2] if trusted and not issues else None,
                             db_mbps=rate, issues=issues)
                (self.movies if path else self.unresolved).append(movie)
            self.issues.extend(f"record {i}: {msg}" for msg in issues)
        if struct.unpack_from("<3I", data, 0x7c80) != (
                sum(counts.values()), counts[1], counts[2] + counts[3]):
            self.issues.append("content count mismatch")
        for i, r in self.records.items():
            if r[0] == 3 and ((r[4], r[5]) not in ((2, 32), (3, 16)) or
                              u16(r, 6).bit_length() * r[5] > 146 or
                              owners[i] != u32(r, 8)):
                self.issues.append(f"record {i}: invalid array shape/count")

    def _chain(self, head, kind):
        chain, parts = set(), bytearray()
        i = head
        while i != END:
            r = self.records.get(i)
            if (not i or not r or i in self.bad or i in chain or r[0] != kind
                    or bool(r[8] & 1) != (i == head)):
                raise ValueError("invalid support chain")
            size = u16(r, 8) >> 1
            if not 0 < size <= 148 or len(parts) + size > (262 if kind == 1 else 4096):
                raise ValueError("unsupported fragment size")
            parts.extend(r[10:10 + size])
            chain.add(i)
            i = u32(r, 4)
        return bytes(parts), chain


def inspect_db(data: bytes) -> dict:
    """Inspect bytes without disk I/O. `issues` prevent staging, not enumeration."""
    db = Database(data)
    return {"movies": db.movies, "issues": db.issues, "unresolved": db.unresolved,
            "active_slots": len(db.records)}
