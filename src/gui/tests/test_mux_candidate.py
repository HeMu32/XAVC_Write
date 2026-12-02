"""Offline synthetic integration vectors; no camera media or historical tools required."""
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from xavcui import mux, rtmd
from xavcui.encode import encode_local
from xavcui.mux_read import Movie
from xavcui.mux_validate import inspect_rtmd, validate_candidate

FF = Path(os.environ.get("XAVC_TEST_FFMPEG", r"D:\MultiMediaTools\Bin\ffmpeg.exe"))
FP = Path(os.environ.get("XAVC_TEST_FFPROBE", r"D:\MultiMediaTools\Bin\ffprobe.exe"))
STAMP = datetime(2026, 2, 22, 12, 34, 56, tzinfo=timezone.utc)


def run(*argv):
    return subprocess.run(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, check=True, timeout=180).stdout


class RtmdFields(unittest.TestCase):
    def test_label_boundaries_and_rollover(self):
        for i, scale, text in ((0,30000,"40000000"), (1,60000,"40800000"),
                               (3599,60000,"69D90000"), (3600,60000,"42000100"),
                               (1799,30000,"69590000"), (1800,30000,"42000100"),
                               (17981,30000,"69590900"), (17982,30000,"40001000"),
                               (2589408,30000,"40000000"), (5178817,60000,"40800000")):
            with self.subTest(i=i, scale=scale):
                self.assertEqual(inspect_rtmd(rtmd.packet(i,scale),i,scale), text)

    def test_observed_whole_run_digests_without_reference_files(self):
        for scale, start, n, ref in (
            (60000,0,14170,"a05726bdc50ea8f81c448b75aa840c15ff5deee0d872a666a42534054900ad19"),
            (30000,2229,90,"d7fc2dd50b4d9648f3fac040f9928602b970f910b9b5d5bd98e63279bd4ee6d5")):
            h = hashlib.sha256()
            for i in range(start,start+n):
                h.update(rtmd.packet(i,scale))
            self.assertEqual(h.hexdigest(), ref)

    def test_bad_tag_length_bcd_padding_and_timestamp(self):
        for pos in (0,4,7,10,13,17,19,21,28,44,47,49,51,65,1023):
            with self.subTest(offset=pos), self.assertRaises(ValueError):
                b = bytearray(rtmd.packet(0,30000)); b[pos] ^= 1
                inspect_rtmd(b,0,30000)
        with self.assertRaises(ValueError):
            inspect_rtmd(rtmd.packet(0,30000),1,30000)


class MuxIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        cls.root = Path(cls.temp.name)
        cls.source = cls.root / "synthetic.mov"
        run(FF, "-v","error","-nostdin","-f","lavfi","-i","testsrc2=s=96x64:r=30000/1001",
            "-f","lavfi","-i","aevalsrc=0.25*sin(440*2*PI*t)|0.2*sin(660*2*PI*t):s=48000",
            "-t","1.068","-map","0:v","-map","1:a","-c:v","libx264","-c:a","pcm_s16be",
            "-pix_fmt","yuv420p","-colorspace","bt709","-color_range","tv","-color_trc","bt709",
            "-color_primaries","bt709",cls.source)
        cls.cached = {}

    def candidate(self, preset):
        if preset not in self.cached:
            job = self.root / preset
            base = job / "base.mov"
            if not base.exists():
                encode_local(self.source, job, preset, "rec709_tv", FF, FP)
            info = mux.build_candidate(base,job,preset,"C0042",STAMP)
            self.cached[preset] = (base,Path(info["mp4"]),Path(info["xml"]),info)
        return self.cached[preset]

    def test_all_five_decode_streams_payloads_and_tail_groups(self):
        for preset, scale, gop, w, h in (
            ("hd25_5994",60000,30,1920,1080), ("hd50_5994",60000,30,1920,1080),
            ("hd16_2997",30000,30,1920,1080), ("hd50_2997",30000,15,1920,1080),
            ("uhd60_2997",30000,15,3840,2160)):
            with self.subTest(preset=preset):
                base, mp4, xml, info = self.candidate(preset)
                streams = json.loads(run(FP,"-v","error","-show_streams","-of","json",mp4))["streams"]
                self.assertEqual([s["codec_tag_string"] for s in streams],["avc1","twos","rtmd"])
                n = int(streams[0]["nb_frames"])
                self.assertEqual((streams[0]["width"],streams[0]["height"],n),(w,h,info["frames"]))
                self.assertGreater(n,gop)
                self.assertNotEqual(n%gop,0)
                samples = n*48000*1001//scale
                self.assertEqual((streams[1]["codec_name"],int(streams[1]["nb_frames"])),
                                 ("pcm_s16be",samples))
                with Movie(mp4) as output:
                    self.assertEqual([c[1] for c in output.tracks[2].chunks],
                                     [gop]*(n//gop) + [n%gop])
                    self.assertEqual(output.tracks[2].count,n)
                # Stream externally with independent demux/decoders. Per-frame
                # records include timestamps, duration, decoded size and MD5.
                def decode(path):
                    return run(FF,"-v","error","-xerror","-i",path,"-map","0:v",
                               "-fps_mode","passthrough","-threads","2","-f","framemd5","-")
                self.assertEqual(decode(base),decode(mp4))
                def pcm(path):
                    return run(FF,"-v","error","-xerror","-i",path,"-map","0:a","-c:a","pcm_s16be",
                               "-f","s16be","-")
                audio = pcm(mp4)
                self.assertEqual(audio,pcm(base))
                self.assertEqual(len(audio),4*samples)
                self.assertNotEqual(audio,bytes(len(audio)))
                self.assertEqual(info["pcm_sha256"],hashlib.sha256(audio).hexdigest())
                self.assertFalse(info["card_write_authorized"])
                self.assertEqual(info["camera_playback"],"untested")
                self.assertEqual(info["avc"]["frames"],n)

    def test_no_clobber_and_fresh_identity(self):
        base, mp4, xml, info = self.candidate("hd16_2997")
        for target in (mp4,xml):
            before = target.read_bytes()
            with self.assertRaises(FileExistsError):
                mux.build_candidate(base,mp4.parent,"hd16_2997","C0042",STAMP)
            self.assertEqual(before,target.read_bytes())
        other = mux.build_candidate(base,mp4.parent,"hd16_2997","C0043",STAMP)
        self.assertNotEqual(other["umid"],info["umid"])
        for stem in ("../C1234","C0000","C1234.MXF","c0001"):
            with self.assertRaises(ValueError):
                mux.build_candidate(base,mp4.parent,"hd16_2997",stem,STAMP)

    def test_mxf_inventory_only_and_four_gib_boundary(self):
        # No need to allocate a 4-GiB file. The writer must reject the byte
        # that reaches the limit before attempting the underlying write.
        sink = Mock()
        sink.tell.return_value = 2**32-2
        sink.write.return_value = 1
        mux._write(sink,b"x")
        with self.assertRaisesRegex(ValueError,"4 GiB"):
            mux._write(sink,b"xx")
        sink.write.assert_called_once_with(b"x")
        with patch.object(mux,"Movie",side_effect=AssertionError("must not inspect MXF")):
            with self.assertRaisesRegex(ValueError,"MOV"):
                mux.build_candidate(self.root/"C0001.MXF",self.root,"hd25_5994","C0001",STAMP)

    def test_corrupt_tables_payloads_identity_and_l40(self):
        preset = "hd16_2997"
        base, mp4, side, _ = self.candidate(preset)
        blob, xml = mp4.read_bytes(), side.read_bytes()
        corrupt = self.root / "mutated.MP4"
        other = self.root / "mutated.XML"
        with Movie(mp4) as m:
            v,a,r = m.tracks
            prof = m.child(m.top[1],b"VPRF",24)
            cdsc = m.child(m.child(r.box,b"tref"),b"cdsc")
            edits = m.child(m.child(v.box,b"edts"),b"elst")
            locations = [("VPRF",prof.data+24), ("PCM",a.chunks[-1][0]+9),
                         ("RTMD",r.chunks[-1][0]+23), ("tref",cdsc.data+3),
                         ("edit",edits.data+15), ("stco",a.tables[b"stco"].data+11),
                         ("stsc",r.tables[b"stsc"].data+15), ("stsz",v.tables[b"stsz"].data+15),
                         ("MDHD",a.mdhd.data+15), ("AVC",v.chunks[0][0]+1),
                         ("avcC",m.child(v.entry,b"avcC",78).data+4)]
        other.write_bytes(xml)
        for label, pos in locations:
            with self.subTest(label=label), self.assertRaises(ValueError):
                altered = bytearray(blob); altered[pos] ^= 1; corrupt.write_bytes(altered)
                validate_candidate(corrupt,other,base,preset)
        other.write_bytes(xml.replace(b"L4\"",b"L40\""))
        with self.assertRaisesRegex(ValueError,"differ"):
            validate_candidate(mp4,other,base,preset)
        # Same-sized, internally matching but invalid declaration, not just differing copies.
        wrong = xml.replace(b'L4"',b'L40"').replace(b"\n ",b"\n",1)
        other.write_bytes(wrong); corrupt.write_bytes(blob.replace(xml,wrong))
        with self.assertRaisesRegex(ValueError,"NRT video format"):
            validate_candidate(corrupt,other,base,preset)

    def test_short_long_pcm_floor_and_exclusive_failure(self):
        preset = "hd16_2997"
        base, _, _, _ = self.candidate(preset)
        for duration, pad in (("0.7",True),("1.5",False)):
            job = self.root / ("pcm-"+duration); job.mkdir()
            alt = job / "base.mov"
            run(FF,"-v","error","-i",base,"-f","lavfi","-i","sine=r=48000:d="+duration,
                "-map","0:v:0","-map","1:a:0","-c:v","copy","-c:a","pcm_s16be","-ac","2",
                "-video_track_timescale","30000",alt)
            info = mux.build_candidate(alt,job,preset,"C0100",STAMP)
            source, result = [run(FF,"-v","error","-i",p,"-map","0:a","-c:a","copy","-f","s16be","-")
                              for p in (alt,info["mp4"])]
            self.assertEqual(len(source)<len(result),pad)
            self.assertEqual(result,(source + bytes(max(0,len(result)-len(source))))[:len(result)])
        with patch.object(mux,"LIMIT",1024), self.assertRaisesRegex(ValueError,"size|4 GiB"):
            mux.build_candidate(base,self.root,preset,"C5678",STAMP)
        self.assertFalse((self.root/"C5678.MP4").exists())
        self.assertFalse((self.root/"C5678M01.XML").exists())


if __name__ == "__main__":
    unittest.main()
