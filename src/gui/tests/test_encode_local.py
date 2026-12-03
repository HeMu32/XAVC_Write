"""Synthetic offline vectors. Run with test311: unittest discover -s src/gui/tests -p test_encode*.py."""

import json
import os
import re
import struct
import subprocess
import sys
import tempfile
import unittest
from fractions import Fraction
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from xavcui import encode


FF = Path(os.environ.get("XAVC_TEST_FFMPEG", r"D:\MultiMediaTools\Bin\ffmpeg.exe"))
FP = Path(os.environ.get("XAVC_TEST_FFPROBE", r"D:\MultiMediaTools\Bin\ffprobe.exe"))


def run(*args):
    return subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True, check=True).stdout


def fixture(dest, frames=6, matrix="bt709", transfer="bt709", primary="bt709", vf=None, signal_range="tv"):
    filters = (f"setsar=4/3,setparams=colorspace={matrix}:color_primaries={primary}:"
               f"color_trc={transfer}:range={signal_range}" + ("," + vf if vf else ""))
    run(FF, "-nostdin", "-v", "error", "-f", "lavfi", "-i", "color=red:s=96x96:r=30000/1001",
        "-frames:v", str(frames), "-vf", filters, "-c:v", "libx264", "-threads", "2",
        "-color_range", signal_range, "-colorspace", matrix, "-color_trc", transfer, "-color_primaries",
        primary, "-f", "mov", dest)
    stream = probe(dest)[0]
    for field, value in (("color_space", matrix), ("color_transfer", transfer), ("color_primaries", primary)):
        if stream.get(field, "unknown") != value:
            raise AssertionError(f"Invalid synthetic fixture: expected {field}={value}, got {stream.get(field)}")


def probe(path):
    return json.loads(run(FP, "-v", "error", "-show_streams", "-of", "json", path))["streams"]


def pcm(path):
    return run(FF, "-v", "error", "-i", path, "-map", "0:a", "-c:a", "copy", "-f", "s16be", "-")


def luma(path):
    return run(FF, "-v", "error", "-i", path, "-map", "0:v", "-frames:v", "1", "-vf",
               "extractplanes=y", "-f", "rawvideo", "-")


class EncodeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.src = self.root / "source clip.mov"
        self.job = self.root / "job"

    def encode(self, key="hd16_2997", input_color=None):
        return encode.encode_local(self.src, self.job, key, input_color, FF, FP).path

    def test_all_five_silent_presets_and_actual_samples(self):
        fixture(self.src)
        for name, w, h, fps, level in (
            ("hd25_5994", 1920, 1080, 60000, 42), ("hd50_5994", 1920, 1080, 60000, 42),
            ("hd16_2997", 1920, 1080, 30000, 40), ("hd50_2997", 1920, 1080, 30000, 41),
            ("uhd60_2997", 3840, 2160, 30000, 51),
        ):
            with self.subTest(name=name):
                self.job = self.root / name
                result = self.encode(name)
                self.assertEqual(result, self.job / "base.mov")
                v, a = probe(result)
                self.assertEqual((v["codec_name"], v["profile"], v["width"], v["height"], v["level"]),
                                 ("h264", "High", w, h, level))
                self.assertEqual((v["pix_fmt"], v["color_range"], v["color_primaries"], v["color_space"],
                                  v["color_transfer"], v["sample_aspect_ratio"], v["field_order"]),
                                 ("yuv420p", "tv", "bt709", "bt709", "bt709", "1:1", "progressive"))
                n = 6 * (fps // 30000)
                self.assertEqual((v["avg_frame_rate"], int(v["nb_frames"]), v["duration_ts"]),
                                 (f"{fps}/1001", n, n * 1001))
                samples = n * 48000 * 1001 // fps
                self.assertEqual((a["codec_name"], a["sample_rate"], a["channels"], a["duration_ts"]),
                                 ("pcm_s16be", "48000", 2, samples))
                self.assertEqual(pcm(result), bytes(samples * 4))
                # 4:3 DAR from non-square input pixels: exactly one-eighth is black per side.
                y = luma(result)
                self.assertEqual(len(y), w*h)
                row = y[w*(h//2):w*(h//2+1)]
                self.assertLess(abs(row[w//8-8] - 16), 3)
                self.assertGreater(row[w//8+8], 45)

    def test_gop_and_cbr_from_bitstream_for_each_preset(self):
        fixture(self.src, frames=32)
        for name, mbps, gop in (("hd16_2997", 16, 30), ("hd50_2997", 50, 15),
                                ("uhd60_2997", 60, 15), ("hd25_5994", 25, 30), ("hd50_5994", 50, 30)):
            with self.subTest(preset=name):
                self.job = self.root / name
                result = self.encode(name)
                frames = json.loads(run(FP, "-v", "error", "-select_streams", "v:0", "-show_frames",
                                        "-show_entries", "frame=key_frame,pict_type", "-of", "json", result))["frames"]
                self.assertEqual([i for i, f in enumerate(frames) if f["key_frame"]],
                                 list(range(0, len(frames), gop)))
                self.assertEqual([f["pict_type"] for f in frames[:4]], ["I", "B", "B", "P"])
                trace = subprocess.run([FF, "-v", "info", "-i", result, "-map", "0:v", "-frames:v",
                                        "1", "-c", "copy", "-bsf:v", "trace_headers", "-f", "null", "-"],
                                       capture_output=True, check=True).stderr.decode("utf-8", "replace")

                def field(name):
                    found = re.search(r"\s"+re.escape(name)+r"\s+[01]+\s+=\s+(\d+)", trace)
                    self.assertIsNotNone(found, name)
                    return int(found[1])

                self.assertEqual(field("nal_hrd_parameters_present_flag"), 1)
                self.assertEqual(field("cbr_flag[0]"), 1)
                for key, shift in (("bit_rate", 6), ("cpb_size", 4)):
                    value = (field(key+"_value_minus1[0]")+1) << (shift+field(key+"_scale"))
                    self.assertAlmostEqual(value, mbps*1000000, delta=1024)

    def test_delayed_short_audio_preserves_leading_gap_and_pads_tail(self):
        picture = self.root / "picture.mov"
        fixture(picture, frames=16)
        run(FF, "-v", "error", "-i", picture, "-itsoffset", "0.1", "-f", "lavfi", "-i",
            "sine=frequency=1000:sample_rate=44100:duration=0.15", "-map", "0:v", "-map", "1:a",
            "-c:v", "copy", "-c:a", "pcm_s16le", self.src)
        data = pcm(self.encode())
        self.assertEqual(len(data), (16*48000*1001//30000)*4)
        self.assertEqual(data[:4500*4], bytes(4500*4))
        self.assertTrue(any(data[5000*4:10000*4]))
        self.assertEqual(set(data[13000*4:]), {0})
        self.assertTrue(all(l == r for l, r in struct.iter_unpack(">hh", data)))

    def test_long_audio_trim(self):
        picture = self.root / "picture.mov"
        fixture(picture, frames=5)
        run(FF, "-v", "error", "-i", picture, "-f", "lavfi", "-i",
            "sine=sample_rate=48000:duration=0.8", "-map", "0:v", "-map", "1:a",
            "-c:v", "copy", "-c:a", "pcm_s16le", self.src)
        data = pcm(self.encode())
        self.assertEqual(len(data), (5*48000*1001//30000)*4)
        self.assertTrue(any(data[-1000:]))

    def test_audio_uses_first_decoded_video_timestamp_not_stream_start(self):
        picture = self.root / "picture.mov"
        fixture(picture, frames=12)
        run(FF, "-v", "error", "-itsoffset", "0.25", "-i", picture,
            "-itsoffset", "0.125", "-f", "lavfi", "-i", "sine=frequency=1000:sample_rate=48000:duration=0.2",
            "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "pcm_s16le", self.src)
        frames = json.loads(run(FP, "-v", "error", "-select_streams", "v:0", "-show_frames",
                                "-show_entries", "frame=best_effort_timestamp", "-of", "json", self.src))["frames"]
        origin = int(frames[0]["best_effort_timestamp"]) * Fraction(probe(self.src)[0]["time_base"])
        self.assertEqual(origin, Fraction(1, 4))
        unpatched = encode._probe

        def wrong_start(tool, path):
            result = unpatched(tool, path)
            if path == self.src:
                result["streams"][0].update(start_pts=0, start_time="0")
            return result

        with patch.object(encode, "_probe", side_effect=wrong_start):
            result = encode.encode_local(self.src, self.job, "hd16_2997", None, FF, FP)
        self.assertEqual(result.source.first_pts, origin)
        samples = pcm(result.path)
        self.assertTrue(any(samples[:200*4]))
        self.assertFalse(any(samples[4100*4:]))
        self.assertEqual(len(samples), (12*48000*1001//30000)*4)

    def test_audio_entirely_outside_video_window_produces_exact_silence(self):
        picture = self.root / "picture.mov"
        fixture(picture, frames=7)
        for label, video_offset, audio_offset in (("before", "3", "0"), ("after", "0", "14400")):
            with self.subTest(label=label):
                self.src, self.job = self.root / f"{label}.mov", self.root / label
                run(FF, "-v", "error", "-itsoffset", video_offset, "-i", picture,
                    "-itsoffset", audio_offset, "-f", "lavfi", "-i", "sine=sample_rate=48000:duration=0.05",
                    "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "pcm_s16le", self.src)
                self.assertEqual(pcm(self.encode()), bytes((7*48000*1001//30000)*4))

    def test_audio_policy_rejects_alternate_tracks_instead_of_guessing(self):
        track = dict(codec_type="audio", channels=1, disposition={"default": 1})
        self.assertEqual(encode._select_audio([dict(track, index=8), dict(track, index=3)]).tracks, (3, 8))
        for left, right in (
                (dict(track, index=1), dict(track, index=2, channels=2)),
                (dict(track, index=1), dict(track, index=2, disposition={"comment": 1})),
                (dict(track, index=1, tags={"language": "eng"}), dict(track, index=2, tags={"language": "fra"})),
                (dict(track, index=1), dict(track, index=1)),
        ):
            with self.subTest(right=right), self.assertRaisesRegex(ValueError, "Multiple audio tracks"):
                encode._select_audio([left, right])
        with self.assertRaisesRegex(ValueError, "Multiple audio tracks"):
            encode._select_audio([dict(track, index=i) for i in (1, 2, 3)])
        with self.assertRaisesRegex(ValueError, "first decoded video timestamp"):
            encode._audio_options(encode._select_audio([dict(track, index=1)]), self.src, None, 100)

    def test_known_601_is_transformed_not_retagged(self):
        fixture(self.src, matrix="smpte170m", transfer="smpte170m", primary="smpte170m")
        before = luma(self.src)[48*96+48]
        after = luma(self.encode())[540*1920+960]
        self.assertNotEqual(before, after)
        # Isolate the matrix change. For limited-range red, Y' = 16+219*Kr.
        self.src.unlink()
        self.job = self.root / "matrix-only"
        fixture(self.src, matrix="smpte170m")
        self.assertAlmostEqual(luma(self.src)[48*96+48], 16+219*.299, delta=2)
        self.assertAlmostEqual(luma(self.encode())[540*1920+960], 16+219*.2126, delta=2)

    def test_prores_frame_color_matrix_survives_absent_container_tag(self):
        run(FF, "-v", "error", "-f", "lavfi", "-i", "color=red:s=96x96:r=30000/1001",
            "-frames:v", "3", "-c:v", "prores_ks", "-profile:v", "0", "-threads", "2",
            "-colorspace", "smpte170m", self.src)
        frames = json.loads(run(FP, "-v", "error", "-show_frames", "-show_entries",
                                "frame=color_space", "-of", "json", self.src))["frames"]
        self.assertEqual([frame["color_space"] for frame in frames], ["smpte170m"]*3)
        with self.assertRaisesRegex(encode.ColorConfirmationRequired, "color_primaries, color_transfer"):
            self.encode()
        self.assertAlmostEqual(luma(self.encode(input_color="rec709_tv"))[540*1920+960],
                               16+219*.2126, delta=2)

    def test_color_scan_preserves_known_tags_from_either_scope_and_rejects_conflicts(self):
        color = {"index": 0, "pix_fmt": "yuv420p", "color_primaries": "bt709",
                 "color_transfer": "bt709", "color_range": "tv"}

        def scan(stream, *matrices):
            lines = [f"frame|interlaced_frame=0|color_space={matrix}\n".encode() for matrix in matrices]
            def read(*args, reader, **kwargs):
                return reader(lines)
            with patch.object(encode, "_run", side_effect=read):
                return encode._scan_video(FP, self.src, stream, None, self.root, 30, None).color

        frame_only = scan(color, "smpte170m", "smpte170m")
        self.assertEqual(frame_only.effective.matrix, "smpte170m")
        stream_only = scan(dict(color, color_space="smpte170m"), "unknown", "smpte170m")
        self.assertEqual(stream_only, frame_only)
        with self.assertRaisesRegex(ValueError, "Conflicting stream and frame color_space"):
            scan(dict(color, color_space="smpte170m"), "bt709")
        with self.assertRaisesRegex(ValueError, "Changing color interpretation"):
            scan(color, "smpte170m", "bt709")

    def test_decoded_scan_and_display_order_must_be_consistent(self):
        known = {"index": 0, "pix_fmt": "yuv420p", "color_primaries": "bt709",
                 "color_transfer": "bt709", "color_space": "bt709", "color_range": "tv"}
        p = b"frame|interlaced_frame=0|top_field_first=0\n"
        t = b"frame|interlaced_frame=1|top_field_first=1|pix_fmt=yuv420p\n"
        b = b"frame|interlaced_frame=1|top_field_first=0|pix_fmt=yuv420p\n"

        def scan(declared, rows, side=()):
            def read(*args, reader, **kwargs):
                return reader(rows)
            with patch.object(encode, "_run", side_effect=read):
                return encode._scan_video(FP, self.src, dict(known, field_order=declared, side_data_list=side),
                                          None, self.root, 30, None)

        for declaration, row, mode in (("tt", t, "tff"), ("bt", t, "tff"),
                                       ("bb", b, "bff"), ("tb", b, "bff"),
                                       ("unknown", p, "progressive")):
            with self.subTest(declaration=declaration):
                evidence = scan(declaration, (row, row))
                self.assertEqual((evidence.field_mode, evidence.decoded_frames), (mode, 2))
        for declaration, rows, error in (("tt", (p,), "Conflicting stream"),
                                           ("progressive", (t,), "Conflicting stream"),
                                           ("bb", (t,), "Conflicting stream"),
                                           ("unknown", (p, t), "Mixed frame scan"),
                                           ("unknown", (t, b), "changing field order"),
                                           ("unknown", (b"frame|interlaced_frame=1\n",), "invalid decoded"),
                                           ("garbled", (p,), "Unsupported stream field")):
            with self.subTest(declaration=declaration, rows=rows), self.assertRaisesRegex(ValueError, error):
                scan(declaration, rows)
        with self.assertRaisesRegex(ValueError, "display-matrix orientation"):
            scan("bb", (b,), ({"side_data_type": "Display Matrix"},))
        with self.assertRaisesRegex(ValueError, "display-matrix orientation"):
            scan("tt", (t.rstrip()+b"|side_data_type=Display Matrix\n",))
        for pix in (b"nv12", b"yuyv422", b"uyvy422"):
            with self.subTest(pix=pix), self.assertRaisesRegex(ValueError, "not native to BWDIF"):
                scan("tt", (t.replace(b"yuv420p", pix),))
        with self.assertRaisesRegex(ValueError, "Changing interlaced pixel format"):
            scan("tt", (t, t.replace(b"yuv420p", b"yuv422p10le")))

    def test_stream_marked_interlaced_but_progressive_decode_never_publishes(self):
        fixture(self.src)
        unpatched = encode._probe

        def probe_conflict(tool, path):
            result = unpatched(tool, path)
            if path == self.src:
                result["streams"][0]["field_order"] = "tt"
            return result

        with patch.object(encode, "_probe", side_effect=probe_conflict):
            with self.assertRaisesRegex(ValueError, "Conflicting stream field order"):
                self.encode()
        self.assertFalse((self.job/"base.mov").exists())

    def test_interlaced_fields_become_distinct_progressive_frames(self):
        codec = (FF, "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=320x240:r=60000/1001",
                 "-vf", "tinterlace=interleave_top", "-frames:v", "5", "-c:v", "mpeg2video",
                 "-flags", "+ilme+ildct", "-top", "1", "-color_trc", "bt709", "-colorspace", "bt709",
                 "-color_primaries", "bt709")
        mov = self.src
        self.src = self.root / "consistent.ts"
        run(*codec, self.src)
        self.assertEqual(probe(self.src)[0]["field_order"], "tt")
        hashes = run(FF, "-v", "error", "-i", self.encode("hd25_5994", "rec709_tv"), "-map", "0:v",
                     "-f", "framemd5", "-").splitlines()
        hashes = [row.split(b",")[-1] for row in hashes if not row.startswith(b"#")]
        self.assertEqual(len(hashes), 10)
        self.assertGreaterEqual(len(set(hashes)), 9)

        # The developer tool's MOV mux declares tb here despite decoded TFF.
        run(*codec, mov)
        self.assertEqual(probe(mov)[0]["field_order"], "tb")
        self.src, self.job = mov, self.root / "conflicting"
        with self.assertRaisesRegex(ValueError, "Conflicting stream field order.*tb vs tff"):
            self.encode("hd25_5994", "rec709_tv")
        self.assertFalse((self.job/"base.mov").exists())

    def test_bottom_field_first_material_is_deinterlaced_at_both_rates(self):
        vf = ("drawbox=x=48:y=48:w=224:h=144:color=white:t=fill:enable='mod(n,2)',"
              "tinterlace=interleave_bottom,"
              "setparams=colorspace=bt709:color_primaries=bt709:color_trc=bt709:range=limited")
        run(FF, "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=320x240:r=60000/1001",
            "-vf", vf, "-frames:v", "5", "-c:v", "libx264", "-threads", "2",
            "-flags", "+ilme+ildct", "-x264-params", "bff=1", self.src)
        original, = probe(self.src)
        self.assertEqual(original["field_order"], "bb")
        input_y = luma(self.src)
        top, bottom = (input_y[120*320+160], input_y[121*320+160])
        self.assertGreater(top - bottom, 100)
        for preset, frames in (("hd25_5994", 10), ("hd16_2997", 5)):
            with self.subTest(preset=preset):
                self.job = self.root / preset
                job = encode.encode_local(self.src, self.job, preset, None, FF, FP)
                self.assertEqual((job.source.field_mode, job.source.decoded_frames), ("bff", 5))
                self.assertEqual(job.source.deinterlace_format, "yuv420p")
                video, _ = probe(job.path)
                self.assertEqual((video["field_order"], int(video["nb_frames"])), ("progressive", frames))
                hashes = run(FF, "-v", "error", "-i", job.path, "-map", "0:v",
                             "-f", "framemd5", "-").splitlines()
                self.assertEqual(len({row.split(b",")[-1] for row in hashes
                                      if not row.startswith(b"#")}), frames)
                if frames == 10:
                    raw = run(FF, "-v", "error", "-i", job.path, "-map", "0:v", "-frames:v", "2",
                              "-vf", "extractplanes=y", "-f", "rawvideo", "-")
                    first, second = (raw[540*1920+960], raw[(1080+540)*1920+960])
                    self.assertLess(abs(first-bottom), abs(first-top))
                    self.assertLess(abs(second-top), abs(second-bottom))

        rotated = self.root / "rotated interlaced.mov"
        run(FF, "-v", "error", "-display_rotation", "90", "-i", self.src, "-c", "copy", rotated)
        self.assertEqual(probe(rotated)[0]["side_data_list"][0]["rotation"], 90)
        self.src, self.job = rotated, self.root / "rotated"
        with self.assertRaisesRegex(ValueError, "display-matrix orientation"):
            self.encode()
        self.assertFalse((self.job/"base.mov").exists())

    def test_unknown_requires_confirmation_and_does_not_publish_on_failure(self):
        fixture(self.src, matrix="unknown", primary="unknown", transfer="unknown")
        with self.assertRaises(encode.ColorConfirmationRequired):
            self.encode()
        self.assertTrue(self.encode(input_color="rec709_tv").is_file())
        with self.assertRaises(FileExistsError):
            self.encode(input_color="rec709_tv")

    def test_untagged_601_assumptions_match_explicitly_tagged_inputs(self):
        untagged = self.src
        fixture(untagged, matrix="unknown", primary="unknown", transfer="unknown")
        with self.assertRaises(encode.ColorConfirmationRequired):
            self.encode()
        self.job = self.root / "rec709"
        center = 540*1920+960
        rec709 = luma(self.encode(input_color="rec709_tv"))[center]
        for profile, color in (("bt601_525_tv", "smpte170m"), ("bt601_625_tv", "bt470bg")):
            with self.subTest(profile=profile):
                self.src, self.job = untagged, self.root / profile
                assumed = luma(self.encode(input_color=profile))
                self.src, self.job = self.root / f"{profile}.mov", self.root / (profile + "-tagged")
                fixture(self.src, matrix=color, primary=color, transfer="smpte170m")
                tagged = luma(self.encode())
                self.assertEqual(len(assumed), len(tagged))
                diff = [abs(a-b) for a, b in zip(assumed, tagged)]
                self.assertLessEqual(max(diff), 4)
                self.assertLess(sum(diff)/len(diff), 0.2)
                self.assertGreater(abs(assumed[center] - rec709), 5)

    def test_assumption_never_overrides_known_tags_or_crosses_pixel_models(self):
        tagged = {"pix_fmt": "yuv420p", "color_space": "smpte170m", "color_primaries": "bt709",
                  "color_transfer": "bt709", "color_range": "pc"}
        self.assertEqual(encode._color(tagged, "bt601_625_tv"), encode._color(tagged, None))
        partial = {**tagged, "color_range": "unknown"}
        selection = encode._color(partial, "rec709_pc")
        self.assertEqual(selection.effective, encode._color(tagged, None).effective)
        self.assertEqual(selection.assumed_fields, ("color_range",))
        self.assertEqual(encode._color(dict(partial, pix_fmt="yuvj420p"), "rec709_tv"),
                         encode._color(tagged, None))
        for pix, profile in (("yuv420p", "srgb_pc"), ("0rgb", "rec709_tv")):
            with self.subTest(pix=pix), self.assertRaisesRegex(ValueError, "RGB/YUV"):
                encode._color({"pix_fmt": pix}, profile)
        rgb = encode._color({"pix_fmt": "0rgb"}, "srgb_pc").effective
        self.assertTrue(rgb.rgb)
        self.assertEqual(rgb.signal_range, "pc")
        self.assertIn("itrc=iec61966-2-1", rgb.conversion_filter())
        self.assertTrue(encode._color({"pix_fmt": "x2rgb10le"}, "srgb_pc").effective.rgb)
        for metadata, profile in ((tagged, "srgb_pc"),
                                  (dict(tagged, pix_fmt="rgb24", color_space="gbr"), "rec709_pc")):
            with self.subTest(metadata=metadata), self.assertRaisesRegex(ValueError, "RGB/YUV"):
                encode._color(metadata, profile)
        for pix in ("pal8", "xyz12le"):
            with self.subTest(pix=pix), self.assertRaisesRegex(ValueError, "pixel format"):
                encode._color({"pix_fmt": pix}, "rec709_tv")
        for bad in (True, False, "", "guessed_by_resolution", []):
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, "Unsupported input color"):
                self.encode(input_color=bad)

    def test_hdr_and_audio_only(self):
        for trc in ("smpte2084", "arib-std-b67"):
            with self.subTest(trc=trc):
                fixture(self.src, transfer=trc, primary="bt2020", matrix="bt2020nc")
                with self.assertRaisesRegex(ValueError, "HDR"):
                    self.encode(input_color="rec709_tv")
                self.src.unlink()
        fixture(self.src, transfer="unknown", primary="unknown", matrix="bt2020nc")
        with self.assertRaisesRegex(ValueError, "unknown transfer"):
            self.encode(input_color="rec709_tv")
        self.src.unlink()
        run(FF, "-v", "error", "-f", "lavfi", "-i", "sine=duration=0.1", "-c:a", "pcm_s16le", self.src)
        with self.assertRaisesRegex(ValueError, "No primary video"):
            self.encode()

    def test_mxf_is_inventory_only_even_with_mov_filename(self):
        run(FF, "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=720x576:r=25",
            "-frames:v", "2", "-c:v", "mpeg2video", "-f", "mxf", self.src)
        with self.assertRaisesRegex(ValueError, "whitelist"):
            self.encode(input_color="rec709_tv")
        self.assertFalse((self.job/"base.mov").exists())
        with self.assertRaisesRegex(ValueError, "inventory-only"):
            encode.encode_local(self.root/"clip.MXF", self.job, "hd16_2997", None, FF, FP)

    def test_full_range_rgb_to_limited_sdr(self):
        self.src = self.root / "black-white.mkv"
        run(FF, "-v", "error", "-f", "lavfi", "-i", "color=black:s=96x96:r=30",
            "-vf", "format=bgr0,drawbox=x=48:y=0:w=48:h=96:color=white:t=fill,"
            "setparams=colorspace=gbr:color_primaries=bt709:color_trc=iec61966-2-1:range=full",
            "-frames:v", "3", "-c:v", "ffv1", self.src)
        v = probe(self.src)[0]
        self.assertEqual((v["color_space"], v["color_range"], v["color_transfer"]), ("gbr", "pc", "iec61966-2-1"))
        y = luma(self.encode())
        self.assertAlmostEqual(y[540*1920+600], 16, delta=2)
        self.assertAlmostEqual(y[540*1920+1200], 235, delta=2)

    def test_late_hdr_is_refused(self):
        segments = []
        for index, trc in enumerate(("bt709", "smpte2084")):
            segment = self.root / f"part{index}.mov"
            fixture(segment, frames=12, transfer=trc)
            segments.append(run(FF, "-v", "error", "-i", segment, "-map", "0:v", "-c:v", "copy",
                                "-bsf:v", "h264_mp4toannexb", "-f", "h264", "-"))
        raw = self.root / "switch.h264"
        raw.write_bytes(b"".join(segments))
        run(FF, "-v", "error", "-framerate", "30000/1001", "-i", raw, "-c:v", "copy", self.src)
        with self.assertRaisesRegex(ValueError, "HDR"):
            self.encode(input_color="rec709_tv")
        self.assertFalse((self.job/"base.mov").exists())

    def test_bounds_local_tools_and_bad_inputs(self):
        for duration in (0, -1, 3000):
            with self.assertRaises(ValueError):
                encode.estimate_bounds(Fraction(duration), "uhd60_2997")
        est = encode.estimate_bounds(Fraction(1), "hd25_5994")
        self.assertGreater(est.workspace_bytes, 3*est.product_bytes)
        with self.assertRaises(ValueError):
            self.encode("4M")
        with self.assertRaises(FileNotFoundError):
            self.encode()
        for exe in (Path("ffmpeg.exe"), FP, Path(r"\\server\share\ffmpeg.exe")):
            with self.assertRaises(ValueError):
                encode.encode_local(self.src, self.job, "hd16_2997", None, exe, FP)
        with self.assertRaises(FileNotFoundError):
            encode.encode_local(self.src, self.job, "hd16_2997", None, self.root/"ffmpeg.exe", FP)
        fixture(self.src)
        with patch.object(encode.shutil, "disk_usage") as usage:
            usage.return_value.free = 1
            with self.assertRaisesRegex(OSError, "the local workspace"):
                self.encode()
        self.assertEqual(list(self.job.iterdir()), [])
        with self.assertRaisesRegex(ValueError, "failed"):
            encode._run([FF, "-invalid_test_flag"])
        with self.assertRaisesRegex(ValueError, "output"):
            encode._run([FF, "-version"], output_limit=1)
        with self.assertRaises(TimeoutError):
            encode._run([FF, "-version"], timeout=-1)
        with self.assertRaisesRegex(ValueError, "size bound"):
            encode._guard(self.job, encode.Estimate(1, 1, 1), [self.src])

    def test_completed_tool_failure_keeps_diagnostic_but_success_checks_storage(self):
        start = subprocess.Popen
        guard = Mock(side_effect=OSError("Storage changed"))

        def wait_before_poll(*args, **kwargs):
            child = start(*args, **kwargs)
            child.wait(timeout=20)
            return child

        with patch.object(encode.subprocess, "Popen", side_effect=wait_before_poll):
            with self.assertRaisesRegex(ValueError, "tool failure"):
                encode._run([sys.executable, "-c",
                             "import sys; sys.stderr.write('tool failure'); sys.exit(2)"], guard=guard)
            guard.assert_not_called()
            with self.assertRaisesRegex(ValueError, "strict probe failure"):
                encode._run([sys.executable, "-c",
                             "import sys; sys.stderr.write('strict probe failure')"],
                            guard=guard, reject_stderr=True)
            guard.assert_not_called()
            with self.assertRaisesRegex(OSError, "Storage changed"):
                encode._run([sys.executable, "-c", "pass"], guard=guard)
            guard.assert_called_once()

    def test_postflight_failure_never_publishes_or_removes_unrelated_files(self):
        fixture(self.src, frames=1)
        self.job.mkdir()
        keep = self.job / "keep.txt"
        keep.write_bytes(b"unrelated")
        probe_func = encode._probe

        def bad_probe(tool, path):
            info = probe_func(tool, path)
            if path.name == "complete.mov":
                info["streams"][1]["duration_ts"] += 1
            return info

        with patch.object(encode, "_probe", side_effect=bad_probe), self.assertRaisesRegex(ValueError, "postflight"):
            self.encode()
        self.assertEqual(list(self.job.iterdir()), [keep])
        self.assertEqual(keep.read_bytes(), b"unrelated")

    def test_color_and_stream_policy(self):
        src = {"color_space": "bt709", "color_primaries": "bt709", "color_transfer": "bt709",
               "color_range": "tv", "pix_fmt": "yuv420p"}
        for key in ("color_space", "color_range", "color_primaries", "color_transfer"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                encode._color(dict(src, **{key: "made-up"}), "rec709_tv")
        for side in ("Mastering display metadata", "DOVI configuration record", "HDR10+"):
            with self.assertRaisesRegex(ValueError, "HDR"):
                encode._color(dict(src, side_data_list=[side]), "rec709_tv")
        with self.assertRaisesRegex(ValueError, "RGB"):
            encode._color(dict(src, pix_fmt="rgb24"), "rec709_tv")
        streams = [{"index": i, "codec_type": "video", "disposition": d}
                   for i, d in enumerate([{"attached_pic": 1, "default": 1}, {}, {"default": 1}])]
        self.assertEqual(encode._pick(streams, "video")["index"], 2)


if __name__ == "__main__":
    unittest.main()
