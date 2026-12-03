"""Bounded readers for the encoder's progressive, single-SPS/PPS AVC subset."""

from dataclasses import dataclass

from .encode_options import custom_fields


class AvcError(ValueError):
    pass


# Non-IDR slice, IDR slice, SEI, AUD, filler; SPS/PPS live in avcC.
SAMPLE_NAL_TYPES = frozenset((1, 5, 6, 9, 12))


def require(condition, message):
    if not condition:
        raise AvcError(message)


PRESETS = {
    # width, height, cadence numerator (/1001), level_idc, HRD rate=capacity, GOP
    "hd25_5994": (1920, 1080, 60000, 42, 25_000_000, 30),
    "hd50_5994": (1920, 1080, 60000, 42, 50_000_000, 30),
    "hd50_2997": (1920, 1080, 30000, 41, 50_000_000, 15),
    "hd16_2997": (1920, 1080, 30000, 40, 16_000_000, 30),
    "uhd60_2997": (3840, 2160, 30000, 51, 60_000_000, 15),
}


def preset_fields(name):
    if name in PRESETS:
        return PRESETS[name]
    w, h, fps, mbps, level, gop = custom_fields(name)
    return w, h, fps, level, mbps * 1_000_000, gop


class Bits:
    def __init__(self, data):
        self.bits = "".join(f"{v:08b}" for v in data)
        self.pos = 0

    def u(self, n):
        end = self.pos + n
        require(end <= len(self.bits), "Truncated bit field")
        start, self.pos = self.pos, end
        return int(self.bits[start:end], 2) if n else 0

    def ue(self):
        end = self.bits.find("1", self.pos, self.pos + 32)
        require(end >= 0, "Invalid unsigned Exp-Golomb field")
        width = end - self.pos
        self.pos = end + 1
        return (1 << width) - 1 + self.u(width)

    def end(self, rbsp=False):
        rest = self.bits[self.pos:]
        if rbsp or rest:
            require(0 < len(rest) <= (8 if rbsp else 7) and rest == "1" + "0" * (len(rest)-1),
                    "Invalid trailing alignment bits")


def unescape(src):
    out = bytearray()
    zeros = 0
    for i, b in enumerate(src):
        if zeros == 2 and b <= 3:
            require(b == 3 and i+1 < len(src) and src[i+1] <= 3,
                    "Invalid emulation prevention")
            zeros = 0
            continue
        zeros = zeros + 1 if b == 0 else 0
        out.append(b)
    return bytes(out)


def units(sample, width):
    require(0 < len(sample) <= 32 << 20, "Empty or oversized AVC access unit")
    pos = 0
    view = memoryview(sample)
    while pos < len(view):
        require(pos + width <= len(view), "Truncated NAL length")
        n = int.from_bytes(view[pos:pos+width], "big")
        pos += width
        require(n > 0 and pos+n <= len(view), "Invalid NAL span")
        nal = view[pos:pos+n]
        require(nal[0] & 0x80 == 0 and nal[0] & 31 in SAMPLE_NAL_TYPES,
                "Unsupported in-band NAL (parameter sets belong in avcC)")
        yield nal
        pos += n


def sei_messages(nal):
    require(len(nal) <= 1 << 20 and nal[0] == 6, "Invalid SEI NAL")
    body = unescape(nal[1:])
    require(body.endswith(b"\x80"), "Missing SEI rbsp_trailing_bits")
    pos, limit = 0, len(body)-1
    while pos < limit:
        fields = []
        for _ in range(2):
            start = pos
            while pos < limit and body[pos] == 255:
                pos += 1
            require(pos < limit, "Incomplete SEI type/length")
            fields.append(255 * (pos-start) + body[pos])
            pos += 1
        kind, size = fields
        require(pos+size <= limit, "Truncated SEI payload")
        yield kind, body[pos:pos+size]
        pos += size


@dataclass(frozen=True)
class Hrd:
    rate: int
    capacity: int
    initial: int
    removal: int
    output: int
    time_offset: int


def read_hrd(r):
    require(r.ue() == 0, "Only one CPB per HRD supported")
    rs, cs = r.u(4), r.u(4)
    rate = (r.ue()+1) << (6+rs)
    capacity = (r.ue()+1) << (4+cs)
    require(r.u(1), "Non-CBR HRD")
    return Hrd(rate, capacity, r.u(5)+1, r.u(5)+1, r.u(5)+1, r.u(5))


@dataclass(frozen=True)
class Sps:
    sid: int
    mbs: int
    frame_width: int
    poc_width: int
    hrd: Hrd
    dual: bool
    tick: int
    scale: int
    bits: str
    timing_pos: int
    hrd_start: int
    nal_end: int
    vcl_end: int
    syntax_end: int


def read_sps(nal, preset):
    width, height, fps, level, rate, _ = preset_fields(preset)
    require(nal and nal[0] == 0x67, "Expected encoder SPS")
    r = Bits(unescape(nal[1:]))
    require((r.u(8), r.u(8), r.u(8)) == (100, 0, level), "Wrong High profile/level")
    sid = r.ue()
    require(sid <= 31 and (r.ue(), r.ue(), r.ue(), r.u(1), r.u(1)) ==
            (1, 0, 0, 0, 0), "Expected 8-bit 4:2:0 without scaling lists")
    fw = r.ue()+4
    require(fw <= 16 and r.ue() == 0, "Unsupported frame_num/POC mode")
    pw = r.ue()+4
    require(pw <= 16, "Invalid POC width")
    r.ue()  # max_num_ref_frames
    require(not r.u(1), "Frame number gaps unsupported")
    cols, rows = r.ue()+1, r.ue()+1
    require(r.u(1), "Expected progressive frames")
    r.u(1)
    crop = [r.ue() for _ in range(4)] if r.u(1) else [0]*4
    require((16*cols-2*sum(crop[:2]), 16*rows-2*sum(crop[2:])) == (width, height),
            "Wrong SPS dimensions")
    require(r.u(1), "Missing VUI")
    if r.u(1) and r.u(8) == 255:
        r.u(32)
    if r.u(1):
        r.u(1)
    require(r.u(1), "Missing video signal type")
    r.u(3)
    require((r.u(1), r.u(1), r.u(24)) == (0, 1, 0x010101), "Expected limited BT.709")
    if r.u(1):
        r.ue()
        r.ue()
    require(r.u(1), "Missing VUI timing")
    timing = r.pos
    tick, scale, fixed = r.u(32), r.u(32), r.u(1)
    require(tick and scale*1001 == 2*tick*fps and fixed, "Unexpected VUI cadence")
    require(r.u(1), "Missing NAL HRD")
    hstart = r.pos
    h = read_hrd(r)
    require((h.rate, h.capacity) == (rate, rate), "Unexpected CPB rate/capacity")
    nend = r.pos
    dual = bool(r.u(1))
    if dual:
        require(read_hrd(r) == h and r.bits[hstart:nend] == r.bits[nend+1:r.pos],
                "Unequal NAL and VCL HRD")
    vend = r.pos
    require((r.u(1), r.u(1)) == (0, 0), "Unsupported low-delay or pic_struct")
    if r.u(1):
        r.u(1)
        for _ in range(6):
            r.ue()
    end = r.pos
    r.end(rbsp=True)
    return Sps(sid, cols*rows, fw, pw, h, dual, tick, scale, r.bits, timing,
               hstart, nend, vend, end)


@dataclass(frozen=True)
class Config:
    length: int
    sps: Sps
    pps_id: int
    pps: bytes
    suffix: bytes
    sps_end: int


def read_config(data, preset):
    require(12 <= len(data) <= 131100 and data[0] == 1 and data[4] & 0xfc == 0xfc
            and data[5] == 0xe1, "Invalid single-SPS avcC")
    end = 8+int.from_bytes(data[6:8], "big")
    require(end+3 <= len(data) and data[end] == 1, "Expected one PPS")
    sps = read_sps(data[8:end], preset)
    require(data[1:4] == data[9:12], "avcC profile does not match SPS")
    stop = end+3+int.from_bytes(data[end+1:end+3], "big")
    require(stop <= len(data), "Truncated PPS")
    pps = data[end+3:stop]
    require(pps and pps[0] == 0x68, "Expected encoder PPS")
    p = Bits(unescape(pps[1:]))
    pid = p.ue()
    require(pid <= 255 and p.ue() == sps.sid, "Invalid PPS/SPS reference")
    p.u(1)  # entropy_coding_mode_flag
    require((p.u(1), p.ue()) == (0, 0), "Unsupported PPS field POC or slice groups")
    require(data[stop:] in (b"", b"\xfd\xf8\xf8\x00"), "Unsupported avcC extension")
    return Config((data[4]&3)+1, sps, pid, pps, data[stop:], end)


def read_bp(payload, s):
    r = Bits(payload)
    require(r.ue() == s.sid, "Unknown BP SPS identifier")
    pairs = tuple((r.u(s.hrd.initial), r.u(s.hrd.initial)) for _ in range(1+s.dual))
    r.end()
    return pairs
