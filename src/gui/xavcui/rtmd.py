"""Generate the minimal Rec.709 RTMD candidate, without template bytes."""
import struct


def _label(frame, timescale):
    if type(frame) is not int or frame < 0 or timescale not in (30000, 60000):
        raise ValueError("expected nonnegative frame index and 30000/60000 timescale")
    step = timescale // 30000
    base, half = divmod(frame, step)
    # A ten-minute cycle starts with 1800 labels; the next nine minutes
    # have 1798 each. At 59.94 two frames share a label.
    tens, rest = divmod(base, 17982)
    dropped = 18 * tens + 2 * max(0, (rest - 2) // 1798)
    seconds, ff = divmod(base + dropped, 30)
    minutes, ss = divmod(seconds, 60)
    hours, mm = divmod(minutes, 60)
    return hours % 24, mm, ss, ff, half


def timecode(frame, timescale):
    h, m, s, f, half = _label(frame, timescale)
    bcd = lambda v: (v // 10 << 4) | v % 10
    return bytes((0x40 | bcd(f), half << 7 | bcd(s), bcd(m), bcd(h)))


def _color_set():
    registry = bytes.fromhex("060e2b34")
    camera_set = registry + bytes.fromhex("02530101 0c020101 02010000")
    local = bytearray()
    for tag, version, enumeration in (
        (0x3210, 1, 0x0102), (0x3219, 6, 0x0303), (0x321A, 1, 0x0202)
    ):
        value = registry + struct.pack(">BBBBIHH", 4, 1, 1, version, 0x04010101, enumeration, 0)
        local.extend(struct.pack(">HH", tag, len(value)) + value)
    return camera_set + b"\x83" + len(local).to_bytes(3, "big") + local


_COLOR = _color_set()


def packet(frame, timescale):
    h, m, s, f, half = _label(frame, timescale)
    nominal = timescale // 1000
    tc = struct.pack(">BBBBHH4sI", 1, h, m, s, f * (nominal // 30) + half,
                     nominal, timecode(frame, timescale), 0)
    extension = struct.pack(">HH", 0xF001, len(tc)) + tc
    header_size = 8 + len(extension)
    pad = 1024 - header_size - len(_COLOR)
    return struct.pack(">HBBHH", header_size, 1, 0, len(_COLOR), pad) + extension + _COLOR + bytes(pad)
