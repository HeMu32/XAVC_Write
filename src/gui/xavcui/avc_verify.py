"""Read-back gates for finalized AVC samples; never calls the writer."""

from itertools import zip_longest

from .avc_syntax import (
    Bits, preset_fields, read_bp, read_config, require, sei_messages, unescape, units,
)

# UUID of libx264's unregistered encoder-information message. MOV global
# headers can cause this one SEI to precede AU 0's delimiter.
_ENCODER_UUID = bytes.fromhex("dc45e9bde6d948b7962cd820d923eeef")


class _Schedule:
    """Exact extrema across all possible BP restarts, independent of GOP count."""

    def __init__(self, rate, capacity, fps):
        self.rate, self.cap, self.fps = rate, capacity, fps
        self.den = fps*rate
        self.bits = self.starts = self.checks = 0
        self.low = self.high = self.pending = None

    def accept(self, index, size, pair):
        # lead + bias is time available since arrival of this AU's first bit,
        # in units of 1/(rate*fps) of a 90 kHz tick. Each restart adds one bias.
        lead = 90000*(index*1001*self.rate-self.bits*self.fps)
        unit = 90000*self.fps
        if pair is not None:
            delay, offset = pair
            require(delay > 0 and delay+offset == 90000*self.cap//self.rate,
                    "Invalid buffering-period delay/offset sum")
            b = delay*self.den-lead
            if self.starts:
                require(max(abs(b-self.low), abs(b-self.high)) < self.den,
                        f"CPB initial-delay rounding at AU {index}")
                self.low, self.high = min(self.low, b), max(self.high, b)
            else:
                self.low = self.high = b
            self.starts += 1
        require(self.starts > 0, "No initializing BP")
        require(lead+self.low >= size*unit, f"CPB underflow at AU {index}")
        if self.pending is None and lead+self.high > self.cap*unit:
            # Occupancy = min(remaining stream bits, bits arrived). Delay the
            # overflow verdict until enough future data actually exists.
            self.pending = self.bits+self.cap
        self.bits += size
        require(self.pending is None or self.bits <= self.pending, "CPB overflow")
        self.checks += self.starts


def _slice(nal, cfg):
    n = min(len(nal), 81)
    prefix = bytes(nal[1:n])
    if n < len(nal) and prefix.endswith(b"\x00\x00\x03"):
        prefix = prefix[:-1]
    r = Bits(unescape(prefix))
    first, typ, pid = r.ue(), r.ue(), r.ue()
    require(typ <= 9 and pid == cfg.pps_id, "Invalid slice type/PPS")
    kind = nal[0] & 31
    if kind == 5:
        require(typ % 5 == 2 and nal[0] & 0x60, "Expected referenced IDR I slice")
    else:
        require(typ % 5 in (0, 1), "Expected non-IDR P or B slice")
    frame = r.u(cfg.sps.frame_width)
    idr = r.ue() if kind == 5 else None
    poc = r.u(cfg.sps.poc_width)
    return first, (kind, typ % 5, frame, idr, poc, nal[0] >> 5)


def _compare_configs(base, out, fps):
    a, b = base.sps, out.sps
    require(not a.dual and b.dual and out.length == 4, "Expected four-byte dual HRD output")
    require((b.tick, b.scale) == ((2002 if fps == 60000 else 4004), 240000),
            "Output VUI not normalized")
    require((base.pps, base.suffix) == (out.pps, out.suffix), "PPS/avcC extension changed")
    # Ignore exactly the two timing integers and the inserted VCL descriptor.
    for s, t in ((a.bits[:a.timing_pos], b.bits[:b.timing_pos]),
                 (a.bits[a.timing_pos+64:a.nal_end], b.bits[b.timing_pos+64:b.nal_end]),
                 (a.bits[a.vcl_end:a.syntax_end], b.bits[b.vcl_end:b.syntax_end])):
        require(s == t, "Unrelated SPS bits changed")


def verify_avc(avcc, samples, preset, *, base_avcc, base_samples, composition_offsets,
               sync_flags):
    """Verify all base/output AUs, or raise ValueError. No sample payloads retained."""
    _, _, fps, _, rate, gop = preset_fields(preset)
    out, base = read_config(avcc, preset), read_config(base_avcc, preset)
    _compare_configs(base, out, fps)
    s = out.sps
    schedules = [_Schedule(rate, s.hrd.capacity, fps) for _ in range(2)]
    anchor = frames = slices = 0
    missing = object()
    items = zip_longest(samples, base_samples, composition_offsets, sync_flags, fillvalue=missing)
    for i, row in enumerate(items):
        require(all(v is not missing for v in row), "Mismatched sample/timing counts")
        sample, original, cto, sync = row
        picture = last_first = bp = timing = None
        aud = num_slices = 0
        pre_aud_seen = False
        nal_bits = vcl_bits = 0
        for left, right in zip_longest(units(original, base.length), units(sample, 4)):
            require(left is not None and right is not None and left[0] == right[0],
                    "NAL count/type/order changed")
            kind = right[0] & 31
            nal_bits += 8*len(right)
            if kind in (1, 5, 12):
                vcl_bits += 8*len(right)
            if kind != 6:
                require(left == right, f"Non-SEI NAL changed at AU {i}")
            if kind == 6:
                require(not num_slices, "SEI after VCL")
                if not aud:
                    require(i == 0 and not pre_aud_seen, "Unexpected SEI before AUD")
                    pre = tuple(sei_messages(right))
                    require(len(pre) == 1 and pre[0][0] == 5 and pre[0][1].startswith(_ENCODER_UUID),
                            "Only first encoder-identification SEI may precede AUD")
                    pre_aud_seen = True
                for a, b in zip_longest(sei_messages(left), sei_messages(right)):
                    require(a is not None and b is not None and a[0] == b[0],
                            "SEI count/type/order changed")
                    typ, payload = b
                    if typ == 0:
                        require(bp is None and timing is None and not num_slices,
                                "Duplicate BP or BP after PT/VCL")
                        read_bp(a[1], base.sps)
                        bp = read_bp(payload, s)
                    else:
                        require(a == b, "Non-BP SEI payload changed")
                        if typ == 1:
                            require(timing is None and not num_slices, "Duplicate or late PT")
                            r = Bits(payload)
                            timing = r.u(s.hrd.removal), r.u(s.hrd.output)
                            r.end()
            elif kind == 9:
                require(not aud and not num_slices, "Duplicate or late AUD")
                require(bytes(right) in (b"\x09\x10", b"\x09\x30", b"\x09\x50"),
                        "Invalid AUD header, primary picture type or trailing bits")
                aud = right[1]
            elif kind in (1, 5):
                require(aud and timing is not None, "VCL before AUD or PT")
                first, identity = _slice(right, out)
                require(aud == {2: 0x10, 0: 0x30, 1: 0x50}[identity[1]],
                        "AUD primary picture type disagrees with slices")
                require((first == 0 if last_first is None else first > last_first)
                        and first < s.mbs, "Slice starts out of order/range")
                require(picture is None or picture == identity, "Mixed pictures in one sample")
                last_first, picture = first, identity
                num_slices += 1
            elif kind == 12:
                require(right[0] == 12 and num_slices == 4, "Filler before completed picture")
        key = i % gop == 0
        require(num_slices == 4 and aud, "Expected four slices and one AUD")
        require((picture[0] == 5) == key and (bp is not None) == key and bool(sync) == key,
                "IDR/BP/container sync disagreement")
        require(timing is not None and timing[0] == (2*(i-anchor)) % (1 << s.hrd.removal),
                "Picture timing disagrees with decode cadence")
        require(type(cto) is int and timing[1]*1001 == cto*2,
                "Picture timing disagrees with composition offset")
        if bp:
            anchor = i
        for j, n in enumerate((nal_bits, vcl_bits)):
            schedules[j].accept(i, n, bp[j] if bp else None)
        frames += 1
        slices += num_slices
    require(frames, "Empty video")
    return {"frames": frames, "slices": slices, "buffering_periods": schedules[0].starts,
            "cpb_au_checks_per_group": schedules[0].checks, "nal_bits": schedules[0].bits,
            "vcl_with_filler_bits": schedules[1].bits}
