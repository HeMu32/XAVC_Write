"""Streaming clean-room AVC framing, SPS VUI and CBR buffering-period retimer."""

from dataclasses import dataclass
from hashlib import sha256
from typing import Callable, Iterable, Iterator

from .avc_syntax import (
    Config, preset_fields, read_bp, read_config, require, sei_messages, units,
)


def _pack(bits, *, trailing):
    if trailing or len(bits) % 8:
        bits += "1"
    bits += "0" * (-len(bits) % 8)
    return int(bits, 2).to_bytes(len(bits)//8, "big")


def _escape(src):
    out = bytearray()
    zeros = 0
    for b in src:
        if zeros == 2 and b <= 3:
            out.append(3)
            zeros = 0
        out.append(b)
        zeros = zeros+1 if not b else 0
    return bytes(out)


def _config_bytes(raw, cfg, fps):
    s = cfg.sps
    require(not s.dual, "Refusing to normalize an already dual-HRD stream")
    b = s.bits
    tick = 2002 if fps == 60000 else 4004
    normalized = (b[:s.timing_pos] + f"{tick:032b}{240000:032b}" +
                  b[s.timing_pos+64:s.nal_end] + "1" + b[s.hrd_start:s.nal_end] +
                  b[s.vcl_end:s.syntax_end])
    nal = b"\x67" + _escape(_pack(normalized, trailing=True))
    return raw[:4]+b"\xff\xe1"+len(nal).to_bytes(2, "big")+nal+raw[cfg.sps_end:]


def _count(sample, cfg):
    counts = [0, 0]
    bp = None
    for nal in units(sample, cfg.length):
        kind = nal[0] & 31
        counts[0] += len(nal)*8
        if kind in (1, 5, 12):
            counts[1] += len(nal)*8
        elif kind == 6:
            for typ, payload in sei_messages(nal):
                if typ == 0:
                    require(bp is None, "Multiple buffering periods in one AU")
                    bp = read_bp(payload, cfg.sps)[0][0]
    return counts, bp


def _add_hash(digest, sample):
    digest.update(len(sample).to_bytes(4, "big"))
    digest.update(sample)


def _sei_field(value):
    q, r = divmod(value, 255)
    return b"\xff"*q + bytes([r])


def _rewrite_sei(nal, s, delays):
    messages = list(sei_messages(nal))
    if not any(k == 0 for k, _ in messages):
        return nal
    prefix = bin(s.sid+1)[2:]
    syntax = "0" * (len(prefix)-1) + prefix
    max_delay = 90000*s.hrd.capacity//s.hrd.rate
    for d in delays:
        off = max_delay-d
        require(0 < d < 1 << s.hrd.initial and 0 <= off < 1 << s.hrd.initial,
                "BP delay/offset outside its signaled field")
        syntax += f"{d:0{s.hrd.initial}b}{off:0{s.hrd.initial}b}"
    bp = _pack(syntax, trailing=False)
    body = bytearray()
    for kind, payload in messages:
        value = bp if kind == 0 else payload
        body.extend(_sei_field(kind) + _sei_field(len(value)) + value)
    body.append(128)
    return b"\x06"+_escape(body)


@dataclass(frozen=True)
class AvcPlan:
    avcc: bytes
    frame_count: int
    _cfg: Config
    _source: Callable[[], Iterable[bytes]]
    _digest: bytes
    _fps: int
    _initial: tuple[int, int]

    def iter_samples(self) -> Iterator[bytes]:
        """Reopen and transform in decode order. Exhaust to verify the source hash."""
        total = [0, 0]
        seen = 0
        digest = sha256()
        h = self._cfg.sps.hrd
        for i, sample in enumerate(self._source()):
            require(i < self.frame_count, "Source frame count changed")
            _add_hash(digest, sample)
            delays = [d+(90000*(i*1001*h.rate-n*self._fps))//(self._fps*h.rate)
                      for d, n in zip(self._initial, total)]
            out = bytearray()
            for nal in units(sample, self._cfg.length):
                kind = nal[0] & 31
                if kind == 6:
                    nal = _rewrite_sei(nal, self._cfg.sps, delays)
                out.extend(len(nal).to_bytes(4, "big"))
                out.extend(nal)
                total[0] += len(nal)*8
                if kind in (1, 5, 12):
                    total[1] += len(nal)*8
            seen += 1
            yield bytes(out)
        require(seen == self.frame_count and digest.digest() == self._digest,
                "Source bytes changed between AVC passes")


def prepare_avc(source_avcc: bytes, sample_factory: Callable[[], Iterable[bytes]],
                preset: str) -> AvcPlan:
    cfg = read_config(source_avcc, preset)
    _, _, fps, _, rate, gop = preset_fields(preset)
    avcc = _config_bytes(source_avcc, cfg, fps)
    totals, frames, periods, preferred = [0, 0], 0, 0, None
    digest = sha256()
    for i, sample in enumerate(sample_factory()):
        counts, bp = _count(sample, cfg)
        require((bp is not None) == (i % gop == 0), f"Unexpected BP cadence at AU {i}")
        if bp is not None:
            periods += 1
            if i == 0:
                preferred = bp
        _add_hash(digest, sample)
        frames += 1
        for j in range(2):
            totals[j] += counts[j]
    require(frames and preferred is not None, "Missing initial buffering period")

    # In units of 1/(fps*rate) of a 90 kHz tick. A BP changes at most 32
    # escaped bytes (four <=32-bit fields plus local alignment/escaping).
    # Bound both signs of the change without retaining any sample table.
    den = fps*rate
    cap = cfg.sps.hrd.capacity
    duration = 90000*cap//rate
    field_max = (1 << cfg.sps.hrd.initial)-1
    lower = [max(1, duration-field_max)*den]*2
    upper = [min(duration, field_max)*den]*2
    before = [0, 0]
    second = sha256()
    for i, sample in enumerate(sample_factory()):
        counts, bp = _count(sample, cfg)
        _add_hash(second, sample)
        elapsed = i*1001*90000*rate
        for j, n in enumerate(counts):
            lead = before[j]*90000*fps - elapsed
            lower[j] = max(lower[j], lead+n*90000*fps)
            # At end-of-stream arrivals are capped by the bytes left.
            if totals[j]-before[j] + (256*periods if j == 0 else 0) > cap:
                upper[j] = min(upper[j], lead+cap*90000*fps)
            if bp is not None:
                lower[j] = max(lower[j], lead+max(1, duration-field_max)*den)
                upper[j] = min(upper[j], lead+min(duration, field_max)*den)
            before[j] += n
    require(digest.digest() == second.digest(), "Source changed during AVC preflight")
    initial = []
    for j in range(2):
        # One tick covers floor rounding when restarting from a later BP.
        guard = 1 + ((256*periods*90000 + rate-1)//rate if j == 0 else 0)
        lo, hi = -(-lower[j]//den)+guard, upper[j]//den-guard
        require(lo <= hi, "No guarded initial-delay interval for fixed CPB")
        initial.append(min(max(preferred, lo), hi))
    return AvcPlan(avcc, frames, cfg, sample_factory, digest.digest(), fps, tuple(initial))
