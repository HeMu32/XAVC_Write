"""Local synthetic libx264 fixtures only. Run with test311 / unittest."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from fractions import Fraction

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from xavcui.avc import prepare_avc
from xavcui.avc_syntax import read_bp, read_config, sei_messages, units
from xavcui.avc_verify import _Schedule, verify_avc


FF = os.environ.get("XAVC_TEST_FFMPEG") or shutil.which("ffmpeg")
FP = os.environ.get("XAVC_TEST_FFPROBE") or shutil.which("ffprobe")


def frame(nals, width=4):
    return b"".join(len(n).to_bytes(width, "big")+bytes(n) for n in nals)


def probe(cmd):
    return subprocess.run(cmd, capture_output=True, timeout=90, check=True).stdout


CASES = {
    "hd25_5994": ("1920x1080", 60000, "4.2", "25M", 30),
    "hd50_5994": ("1920x1080", 60000, "4.2", "50M", 30),
    "hd16_2997": ("1920x1080", 30000, "4.0", "16M", 30),
    "hd50_2997": ("1920x1080", 30000, "4.1", "50M", 15),
    "uhd60_2997": ("3840x2160", 30000, "5.1", "60M", 15),
}


def make_fixture(folder, key):
    size, fps, level, rate, gop = CASES[key]
    path = Path(folder)/f"{key}.mov"
    probe([FF, "-v", "error", "-f", "lavfi", "-i",
           f"color=gray:s={size}:r={fps}/1001", "-frames:v", str(gop+4),
           "-vf", "setparams=range=limited:color_primaries=bt709:color_trc=bt709:colorspace=bt709",
           "-c:v", "libx264", "-preset", "veryfast", "-profile:v", "high", "-level", level,
           "-threads:v", "2", "-b:v", rate, "-maxrate", rate, "-bufsize", rate,
           "-color_range", "tv", "-colorspace", "bt709", "-color_primaries", "bt709",
           "-color_trc", "bt709", "-x264-params",
           f"nal-hrd=cbr:filler=1:force-cfr=1:keyint={gop}:min-keyint={gop}:scenecut=0:"
           "bframes=2:b-adapt=0:b-pyramid=none:ref=2:weightp=0:weightb=0:open-gop=0:"
           "slices=4:aud=1:repeat-headers=0", "-video_track_timescale", str(fps), str(path)])
    exe = FP
    extra = json.loads(probe([exe, "-v", "error", "-show_entries", "stream=extradata",
                              "-show_data", "-of", "json", str(path)]))["streams"][0]["extradata"]
    avcc = bytes.fromhex("".join(l.split(": ")[1][:39] for l in extra.splitlines() if l))
    packets = json.loads(probe([exe, "-v", "error", "-show_entries",
                                "packet=pts,dts,pos,size,flags", "-of", "json", str(path)]))["packets"]
    with path.open("rb") as stream:
        samples = []
        for p in packets:
            stream.seek(int(p["pos"]))
            samples.append(stream.read(int(p["size"])))
    return avcc, samples, [p["pts"]-p["dts"] for p in packets], ["K" in p["flags"] for p in packets]


@unittest.skipUnless(FF and FP and Path(FF).is_file() and Path(FP).is_file(), "FFmpeg pair required")
class AvcIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        cls.key = "hd16_2997"
        cls.avcc, cls.samples, cls.offsets, cls.flags = make_fixture(cls.tmp.name, cls.key)

    def verify(self, plan, out, original=None, **kwargs):
        args = dict(base_avcc=self.avcc, base_samples=self.samples if original is None else original,
                    composition_offsets=self.offsets, sync_flags=self.flags)
        args.update(kwargs)
        return verify_avc(plan.avcc, out, self.key, **args)

    def plan(self):
        return prepare_avc(self.avcc, lambda: iter(self.samples), self.key)

    def test_all_five_presets_and_nonintegral_tail(self):
        for key in CASES:
            with self.subTest(key=key):
                fixture = ((self.avcc, self.samples, self.offsets, self.flags)
                           if key == self.key else make_fixture(self.tmp.name, key))
                avcc, samples, offsets, flags = fixture
                plan = prepare_avc(avcc, lambda: iter(samples), key)
                stats = verify_avc(plan.avcc, plan.iter_samples(), key, base_avcc=avcc,
                                   base_samples=samples, composition_offsets=offsets, sync_flags=flags)
                self.assertEqual(stats["frames"], plan.frame_count)
                self.assertEqual(stats["slices"], len(samples)*4)
                self.assertEqual(stats["buffering_periods"], 2)
                self.assertEqual(stats["cpb_au_checks_per_group"], len(samples)+4)

    def test_three_byte_source_and_refuse_three_byte_result(self):
        avcc = self.avcc[:4]+b"\xfe"+self.avcc[5:]
        source = [frame(units(b, 4), 3) for b in self.samples]
        plan = prepare_avc(avcc, lambda: iter(source), self.key)
        out = list(plan.iter_samples())
        self.assertEqual(out, list(self.plan().iter_samples()))
        self.verify(plan, out, source, base_avcc=avcc)
        with self.assertRaises(ValueError):
            self.verify(plan, [frame(units(b, 4), 3) for b in out], source, base_avcc=avcc)
        with self.assertRaises(ValueError):
            prepare_avc(plan.avcc, lambda: iter(out), self.key)

    def test_input_change_across_passes(self):
        src = list(self.samples)
        plan = prepare_avc(self.avcc, lambda: iter(src), self.key)
        src[-1] = src[-2]
        with self.assertRaisesRegex(ValueError, "Source bytes changed"):
            list(plan.iter_samples())

    def test_stream_counts_and_timestamps(self):
        plan = self.plan()
        with self.assertRaisesRegex(ValueError, "composition offset"):
            self.verify(plan, plan.iter_samples(), composition_offsets=[0]*len(self.samples))
        with self.assertRaisesRegex(ValueError, "counts"):
            self.verify(plan, plan.iter_samples(), sync_flags=self.flags[:-1])

    def mutate_both(self, index, change, error):
        plan = self.plan()
        base, out = list(self.samples), list(plan.iter_samples())
        for items in (base, out):
            nals = [bytes(n) for n in units(items[index], 4)]
            items[index] = frame(change(nals))
        with self.assertRaisesRegex(ValueError, error):
            self.verify(plan, out, original=base)

    def test_forbidden_and_all_unlisted_nal_types(self):
        for kind in set(range(32)) - {1, 5, 6, 9, 12} | {0x85}:
            with self.subTest(kind=kind), self.assertRaisesRegex(ValueError, "Unsupported in-band"):
                list(units(frame([bytes([kind, 128])]), 4))
        self.mutate_both(1, lambda ns: [*ns, b"\x67\x80"], "Unsupported in-band")

    def test_aud_position_identity_exception_and_payload(self):
        self.mutate_both(0, lambda ns: [b"\x06\x05\x01X\x80", *ns[1:]],
                         "encoder-identification")
        self.mutate_both(0, lambda ns: [ns[0], *ns], "before AUD")
        self.mutate_both(1, lambda ns: [ns[1], ns[0], *ns[2:]], "before AUD")
        self.mutate_both(1, lambda ns: [ns[0], *ns], "Duplicate or late AUD")
        self.mutate_both(1, lambda ns: [b"\x29\x30", *ns[1:]], "Invalid AUD header")
        self.mutate_both(1, lambda ns: [b"\x09\x50", *ns[1:]], "primary picture type disagrees")
        self.mutate_both(1, lambda ns: [ns[0], b"\x0c\x80", *ns[1:]], "Filler before")

    def test_bp_pt_order_including_same_sei(self):
        self.mutate_both(30, lambda ns: [ns[0], ns[2], ns[1], *ns[3:]], "BP after PT")
        # Both payloads in one SEI: PTS/DTS bytes encode seamlessly on this
        # fixture; each original NAL has its own RBSP stop byte, not a message.
        self.mutate_both(30, lambda ns: [ns[0], ns[2][:-1]+ns[1][1:], *ns[3:]], "BP after PT")
        self.mutate_both(1, lambda ns: [ns[0], *ns[2:], ns[1]], "before AUD or PT")

    def test_idr_slice_type_and_reference_flag(self):
        def damaged(ns, replacement):
            j = next(i for i, n in enumerate(ns) if n[0] & 31 == 5)
            return [*ns[:j], replacement(ns[j]), *ns[j+1:]]

        # first_mb=0, slice_type=P, pps_id=0. Reject before reading IDR fields.
        self.mutate_both(0, lambda ns: damaged(ns, lambda n: b"\x65\xe0"+n[2:]), "IDR I slice")
        self.mutate_both(0, lambda ns: damaged(ns, lambda n: b"\x05"+n[1:]), "IDR I slice")
        self.mutate_both(1, lambda ns: [*ns[:2], ns[3], ns[2], *ns[4:]], "Slice starts")

    def test_cpb_counts_actual_escaped_nals_and_filler_not_prefixes(self):
        plan = self.plan()
        out = list(plan.iter_samples())
        s = read_config(plan.avcc, self.key).sps
        stats = self.verify(plan, out)
        nal_bytes = filler = vcl = 0
        periods = []
        for sample in out:
            nals = list(units(sample, 4))
            nal_bytes += len(sample)-4*len(nals)
            for n in nals:
                typ = n[0] & 31
                if typ in (1, 5):
                    vcl += len(n)
                if typ == 12:
                    filler += len(n)
                if typ == 6:
                    periods.extend(read_bp(p, s) for k, p in sei_messages(n) if k == 0)
        self.assertGreater(filler, 0)
        self.assertEqual(stats["nal_bits"], nal_bytes*8)
        self.assertEqual(stats["vcl_with_filler_bits"], (vcl+filler)*8)
        self.assertNotEqual(periods[1][0], periods[1][1])

    def test_ffmpeg_decode_base_and_final_identical(self):
        plan = self.plan()

        def decoded(avcc, it):
            cfg = read_config(avcc, self.key)
            with tempfile.NamedTemporaryFile(dir=self.tmp.name, delete=False, suffix=".h264") as f:
                for nal in (avcc[8:cfg.sps_end], cfg.pps):
                    f.write(b"\x00\x00\x00\x01"+nal)
                for b in it:
                    for n in units(b, cfg.length):
                        f.write(b"\x00\x00\x00\x01")
                        f.write(n)
            try:
                return probe([FF, "-v", "error", "-xerror", "-threads", "2",
                              "-f", "h264", "-i", f.name, "-f", "framemd5", "-"])
            finally:
                os.unlink(f.name)

        self.assertEqual(decoded(self.avcc, self.samples), decoded(plan.avcc, plan.iter_samples()))


class CpbOracle(unittest.TestCase):
    @staticmethod
    def brute(rate, cap, fps, sizes, periods):
        for start, (delay, offset) in periods.items():
            if delay <= 0 or delay+offset != 90000*cap//rate:
                return False
            before, total = 0, sum(sizes[start:])
            for i in range(start, len(sizes)):
                time = Fraction(delay, 90000)+Fraction(1001*(i-start), fps)
                lead = rate*time-before
                if lead < sizes[i] or min(total-before, lead) > cap:
                    return False
                if i in periods and abs(periods[i][0]-90000*lead/rate) >= 1:
                    return False
                before += sizes[i]
        return True

    def test_extrema_matches_each_restart_including_eof(self):
        import random
        rng = random.Random(8179)
        passed = rejected = 0
        for _ in range(300):
            rate, cap, fps = 16000, 1600, 30000
            sizes = [rng.randint(440, 625) for _ in range(rng.randint(1, 16))]
            initial = rng.randint(2500, 8800)
            pairs = {}
            for i in range(0, len(sizes), 3):
                delay = initial + (90000*(i*1001*rate-sum(sizes[:i])*fps))//(fps*rate)
                if i and rng.randrange(8) == 0:
                    delay += 1
                pairs[i] = delay, 9000-delay
            expected = self.brute(rate, cap, fps, sizes, pairs)
            schedule = _Schedule(rate, cap, fps)
            try:
                for i, value in enumerate(sizes):
                    schedule.accept(i, value, pairs.get(i))
                actual = True
            except ValueError:
                actual = False
            self.assertEqual(expected, actual)
            passed += actual
            rejected += not actual
        self.assertGreater(passed, 0)
        self.assertGreater(rejected, 0)
