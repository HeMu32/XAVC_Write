"""Bounded sample-table reader for the nonfragmented local staging MOV/MP4."""
import mmap
import struct
from dataclasses import dataclass


def require(condition, message):
    if not condition:
        raise ValueError(message)


@dataclass(frozen=True)
class Box:
    kind: bytes
    start: int
    data: int
    end: int


class Movie:
    def __init__(self, path):
        self.path = path

    def __enter__(self):
        self.file = self.path.open("rb")
        try:
            self.buf = mmap.mmap(self.file.fileno(), 0, access=mmap.ACCESS_READ)
            self.top = self.boxes(0, len(self.buf))
            self.mdat = self.one(self.top, b"mdat")
            self.moov = self.one(self.top, b"moov")
            require(self.moov.end - self.moov.start <= 32 << 20, "oversize moov")
            ts = [b for b in self.children(self.moov) if b.kind == b"trak"]
            require(1 <= len(ts) <= 3, "unsupported track count")
            self.tracks = [Track(self, b) for b in ts]
            return self
        except BaseException:
            self.__exit__(None, None, None)
            raise

    def __exit__(self, *args):
        if hasattr(self, "buf"):
            self.buf.close()
        self.file.close()

    def boxes(self, p, end):
        out = []
        while p < end:
            require(p + 8 <= end and len(out) < 4096, "invalid box header")
            size, kind = struct.unpack_from(">I4s", self.buf, p)
            head = 8
            if size == 1:
                require(p + 16 <= end, "truncated extended size")
                size, = struct.unpack_from(">Q", self.buf, p + 8)
                head = 16
            require(head <= size <= end - p, "invalid box extent")
            out.append(Box(kind, p, p + head, p + size))
            p += size
        return out

    @staticmethod
    def one(boxes, kind):
        hits = [x for x in boxes if x.kind == kind]
        require(len(hits) == 1, f"expected one {kind!r}")
        return hits[0]

    def children(self, box, skip=0):
        return self.boxes(box.data + skip, box.end)

    def child(self, box, kind, skip=0):
        return self.one(self.children(box, skip), kind)

    def raw(self, box, cap=1 << 20):
        require(box.end - box.data <= cap, "oversize box payload")
        return self.buf[box.data:box.end]

    def fields(self, box, fmt, offset=0):
        fmt = ">" + fmt
        require(0 <= offset <= box.end - box.data - struct.calcsize(fmt), "truncated field")
        return struct.unpack_from(fmt, self.buf, box.data + offset)


class Track:
    def __init__(self, m, box):
        self.movie, self.box = m, box
        self.tkhd = m.child(box, b"tkhd")
        mdia = m.child(box, b"mdia")
        self.mdhd = m.child(mdia, b"mdhd")
        require(m.fields(self.mdhd, "I")[0] == 0, "unsupported mdhd version")
        self.scale, self.duration = m.fields(self.mdhd, "II", 12)
        self.handler = m.fields(m.child(mdia, b"hdlr"), "4s", 8)[0]
        self.stbl = m.child(m.child(mdia, b"minf"), b"stbl")
        boxes = m.children(self.stbl)
        self.tables = {b.kind: b for b in boxes}
        require(len(boxes) == len(self.tables), "duplicate sample table")
        sd = m.one(boxes, b"stsd")
        require(m.fields(sd, "II") == (0, 1), "expected one sample description")
        entries = m.children(sd, 8)
        require(len(entries) == 1, "extra sample description")
        self.entry = entries[0]
        require(m.fields(self.entry, "H", 6) == (1,), "unexpected data reference")
        data_ref = m.child(m.child(m.child(mdia, b"minf"), b"dinf"), b"dref")
        refs = m.children(data_ref, 8)
        require(m.fields(data_ref, "II") == (0, 1) and len(refs) == 1 and
                refs[0].kind == b"url " and m.raw(refs[0]) == b"\0\0\0\1",
                "external or ambiguous data reference")
        size = m.one(boxes, b"stsz")
        flags, self.unit, self.count = m.fields(size, "III")
        require(flags == 0 and self.count > 0, "invalid sample count")
        require(size.end - size.data == 12 + (0 if self.unit else self.count * 4),
                "sample size extent")
        require(self.unit or self.count <= 500000, "oversize sample index")
        self.sizes = [] if self.unit else [s[0] for s in struct.iter_unpack(
            ">I", m.buf[size.data + 12:size.end])]
        require(not self.sizes or min(self.sizes) > 0, "empty sample")
        chunk_boxes = [b for b in boxes if b.kind in (b"stco", b"co64")]
        require(len(chunk_boxes) == 1, "ambiguous chunk offsets")
        offsets = self.rows(chunk_boxes[0].kind, "I" if chunk_boxes[0].kind == b"stco" else "Q")
        runs = self.rows(b"stsc", "III")
        require(runs and runs[0][0] == 1 and all(0 < a <= len(offsets) and b > 0 and c == 1
                for a, b, c in runs) and all(l[0] < r[0] for l, r in zip(runs, runs[1:])),
                "invalid chunk map")
        self.chunks = []
        ri = seen = 0
        for i, (pos,) in enumerate(offsets, 1):
            if ri + 1 < len(runs) and runs[ri + 1][0] == i:
                ri += 1
            n = runs[ri][1]
            require(seen + n <= self.count, "excess chunk samples")
            nbytes = n * self.unit if self.unit else sum(self.sizes[seen:seen + n])
            require(m.mdat.data <= pos <= m.mdat.end - nbytes, "chunk outside mdat")
            self.chunks.append((pos, n, nbytes))
            seen += n
        require(seen == self.count, "incomplete chunk map")
        self.stts = self.rows(b"stts", "II")
        require(sum(n for n, d in self.stts) == seen and all(n and d for n, d in self.stts)
                and sum(n*d for n, d in self.stts) == self.duration, "invalid decode timeline")
        self.ctts = self.rows(b"ctts", "II") if b"ctts" in self.tables else []
        require(not self.ctts or sum(n for n, _ in self.ctts) == seen and
                all(n > 0 for n, _ in self.ctts), "invalid composition timeline")
        self.sync = [x for x, in self.rows(b"stss", "I")] if b"stss" in self.tables else None
        require(self.sync is None or self.sync == sorted(set(self.sync)) and self.sync and
                self.sync[0] == 1 and self.sync[-1] <= seen, "invalid sync table")
        edts = [b for b in m.children(box) if b.kind == b"edts"]
        require(len(edts) <= 1, "duplicate edit list")
        self.edit = 0
        self.edit_duration = None
        if edts:
            el = m.child(edts[0], b"elst")
            require(el.end - el.data == 20 and m.fields(el, "II") == (0, 1), "unsupported edit list")
            self.edit_duration, self.edit, rate = m.fields(el, "IiI", 8)
            require(rate == 65536 and self.edit >= 0, "unsupported edit")

    def rows(self, kind, fmt):
        b = self.movie.one(self.movie.children(self.stbl), kind)
        flags, n = self.movie.fields(b, "II")
        fmt = ">" + fmt
        require(flags == 0 and n <= 500000 and n * struct.calcsize(fmt) == b.end - b.data - 8,
                "invalid table or unsupported version")
        return list(struct.iter_unpack(fmt, self.movie.buf[b.data + 8:b.end]))

    def samples(self):
        index = 0
        for pos, n, _ in self.chunks:
            for _ in range(n):
                size = self.unit or self.sizes[index]
                require(size <= 32 << 20, "oversize access unit")
                yield self.movie.buf[pos:pos + size]
                index += 1
                pos += size

    def avcc(self):
        return self.movie.raw(self.movie.child(self.entry, b"avcC", 78))
