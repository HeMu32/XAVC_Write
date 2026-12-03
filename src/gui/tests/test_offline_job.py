"""Run the complete app service on repository-independent synthetic volumes."""
from __future__ import annotations

import hashlib
import json
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from test_catalog_stage import CF, DB, SD, args, empty_db, empty_xml
from test_encode_local import FF, fixture, luma, probe, run
from xavcui import backend, mux, thumbnail
from xavcui.mux_read import Movie
from xavcui.paths import tools
from xavcui.preview_manifest import REVIEW_PATH, SNAPSHOT_KEYS, verify_review
from xavcui.sidb import inspect_db


def sha(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source,"sha256").hexdigest()


class LocalJobTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            cls.ff, _=tools()
        except FileNotFoundError:
            raise unittest.SkipTest("Local FFmpeg tools unavailable")

    def test_mxf_is_refused_before_any_external_or_local_process(self):
        with patch.object(backend,"_confirmed_local",side_effect=AssertionError):
            with self.assertRaisesRegex(ValueError,"inventory-only"):
                backend.prepare_local("C0001.MXF","hd25_5994",None)

    def test_dual_mono_channels_keep_their_offsets_in_final_mp4(self):
        with tempfile.TemporaryDirectory() as tmp:
            lab = Path(tmp)
            picture, source = lab/"picture.mov", lab/"dual mono.mov"
            fixture(picture, frames=15)
            run(FF, "-v", "error", "-itsoffset", "0.125", "-i", picture,
                "-f", "lavfi", "-i", "sine=frequency=500:sample_rate=48000:duration=0.35",
                "-itsoffset", "0.375", "-f", "lavfi", "-i",
                "sine=frequency=1000:sample_rate=44100:duration=0.15",
                "-map", "0:v:0", "-map", "1:a:0", "-map", "2:a:0", "-c:v", "copy",
                "-c:a", "pcm_s16le", source)
            self.assertEqual([(track["channels"], track["sample_rate"]) for track in probe(source)[1:]],
                             [(1, "48000"), (1, "44100")])
            with patch.object(backend, "_confirmed_local", return_value=lab):
                report = backend.prepare_local(str(source), "hd16_2997", None)
            self.assertEqual(report["status"], "media_candidate", report["issues"])
            self.assertFalse(report["writable"])
            self.assertEqual(report["input_audio"], {"mode": "dual_mono", "source_track_indices": [1, 2],
                                                    "first_video_pts_seconds": "1/8"})
            media = report["media"]
            self.assertEqual(media["audio_samples"], 24024)
            with Movie(Path(media["mp4"])) as movie:
                payload = b"".join(movie.tracks[1].samples())
            self.assertEqual(hashlib.sha256(payload).hexdigest(), media["decoder_pcm_sha256"])
            pairs = list(struct.iter_unpack(">hh", payload))
            self.assertEqual(len(pairs), 24024)
            self.assertTrue(any(left for left, _ in pairs[100:4800]))
            self.assertFalse(any(right for _, right in pairs[:11500]))
            self.assertFalse(any(left or right for left, right in pairs[11100:11700]))
            self.assertFalse(any(left for left, _ in pairs[14000:17000]))
            self.assertTrue(any(right for _, right in pairs[14000:17000]))
            self.assertFalse(any(left or right for left, right in pairs[20000:]))

    def test_stereo_with_a_second_audio_track_is_not_silently_dropped(self):
        with tempfile.TemporaryDirectory() as tmp:
            lab = Path(tmp)
            picture, source = lab/"picture.mov", lab/"alternate tracks.mov"
            fixture(picture, frames=3)
            run(FF, "-v", "error", "-i", picture, "-f", "lavfi", "-i", "sine=sample_rate=48000:duration=0.1",
                "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo:duration=0.1", "-map", "0:v:0", "-map",
                "1:a:0", "-map", "2:a:0", "-c:v", "copy", "-c:a", "pcm_s16le", source)
            with patch.object(backend, "_confirmed_local", return_value=lab):
                report = backend.prepare_local(str(source), "hd16_2997", None)
            self.assertEqual(report["status"], "failed")
            self.assertIn("Multiple audio tracks", report["issues"][0])
            self.assertEqual([Path(f).name for f in report["files"]], ["report.json"])

    def test_video_to_independently_checked_dual_catalog_jobs(self):
        with tempfile.TemporaryDirectory() as tmp:
            lab=Path(tmp)
            source=lab/"input.mov"
            fixture(source,frames=19)
            jobs=lab/"host"/"jobs"
            jobs.mkdir(parents=True)
            for base in (SD,CF):
                with self.subTest(base=base):
                    volume=lab/("sd" if base==SD else "cf")
                    for directory in args(base)["directories"]:
                        (volume/directory).mkdir(parents=True,exist_ok=True)
                    xml=f"{base}/MEDIAPRO.XML"
                    (volume/DB).write_bytes(empty_db())
                    (volume/xml).write_bytes(empty_xml())
                    old={n:sha(volume/n) for n in (DB,xml)}
                    with patch.object(backend,"_confirmed_local",return_value=jobs):
                        report=backend.prepare_local(str(source),"hd16_2997",None,str(volume),True)
                    self.assertEqual(report["status"],"catalog_candidate",report["issues"])
                    self.assertFalse(report["writable"])
                    self.assertEqual(report["clip"],"C0001")
                    out=Path(report["job_dir"])
                    saved=json.loads((out/"report.json").read_text(encoding="utf-8"))
                    self.assertEqual(saved["catalog"]["before_sha256"],list(old.values()))
                    self.assertEqual(saved["catalog"]["after_sha256"],[sha(out/"catalog-after"/n) for n in (DB,xml)])
                    receipt = saved["offline_review"]
                    self.assertEqual(Path(receipt["path"]), out/REVIEW_PATH)
                    self.assertIn(receipt["path"], saved["files"])
                    candidate = verify_review(out, receipt["sha256"])
                    self.assertEqual(candidate["layout"],base)
                    self.assertEqual(candidate["snapshot"]["basis"], "captured")
                    snapshot = jobs.parent/"snapshots"/candidate["snapshot"]["name"]
                    self.assertEqual(candidate["snapshot"]["evidence_sha256"],
                                     {name:sha(snapshot/name) for name in SNAPSHOT_KEYS})
                    self.assertEqual([r["target"] for r in candidate["entries"]], [
                        f"{base}/CLIP/C0001.MP4", f"{base}/CLIP/C0001M01.XML",
                        f"{base}/THMBNL/C0001T01.JPG", xml, DB,
                    ])
                    self.assertEqual([r["action"] for r in candidate["entries"]], ["create"]*3+["replace"]*2)
                    self.assertEqual([r["before"] for r in candidate["entries"][:3]], [None]*3)
                    self.assertEqual([r["after"] for r in candidate["entries"][:3]],
                                     [saved["media"][k+"_fingerprint"] for k in ("mp4", "xml", "thumbnail")])
                    for item, target in zip(candidate["entries"][3:], (xml,DB)):
                        self.assertEqual(item["before"], {"sha256":old[target], "size":(volume/target).stat().st_size})
                    self.assertEqual(inspect_db((out/"catalog-after"/DB).read_bytes())["movies"][0]["path"],
                                     f"{base}/CLIP/C0001.MP4")
                    self.assertEqual({n:sha(volume/n) for n in (DB,xml)},old)
                    self.assertFalse(list((volume/base/"CLIP").iterdir()))

                    if base == CF:
                        worker = """
import json, os, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from xavcui.preview_manifest import verify_review

job = Path(sys.argv[2])
def guard(event, args):
    if event == 'open':
        path, _, flags = args
        if (not isinstance(path, str) or not Path(path).is_relative_to(job)
                or flags & (os.O_WRONLY|os.O_RDWR|os.O_TRUNC|os.O_CREAT|os.O_APPEND)):
            raise AssertionError('Verifier attempted out-of-job access or a write')
    if event in ('os.rename','os.remove','os.mkdir','os.rmdir','subprocess.Popen'):
        raise AssertionError('Verifier attempted a side effect')

sys.addaudithook(guard)
print(json.dumps(verify_review(job, sys.argv[3]), sort_keys=True))
"""
                        independent = subprocess.run(
                            [sys.executable,"-I","-B","-c",worker,
                             str(Path(__file__).resolve().parents[1]),str(out),receipt["sha256"]],
                            cwd=lab, capture_output=True, check=True, timeout=30,
                        )
                        self.assertEqual(json.loads(independent.stdout), candidate)

    def test_two_layouts_allow_offline_append_beside_unreferenced_mxf_without_opening_it(self):
        open_path = Path.open

        def refuse_mxf(path, *args, **kwargs):
            if path.suffix.casefold() == ".mxf":
                raise AssertionError("append opened an MXF payload")
            return open_path(path, *args, **kwargs)

        with tempfile.TemporaryDirectory() as tmp:
            lab = Path(tmp)
            source = lab/"input.mov"
            fixture(source, frames=4)
            jobs = lab/"host"/"jobs"
            jobs.mkdir(parents=True)
            for base in (SD, CF):
                with self.subTest(base=base):
                    volume = lab/("sd" if base == SD else "cf")
                    for directory in args(base)["directories"]:
                        (volume/directory).mkdir(parents=True, exist_ok=True)
                    xml = f"{base}/MEDIAPRO.XML"
                    (volume/DB).write_bytes(empty_db())
                    (volume/xml).write_bytes(empty_xml())
                    mxf = volume/base/"CLIP/c0001.MxF"
                    mxf.write_bytes(b"opaque inventory, not a decodable file")
                    staged = volume/base/"TAKE/c0002_staged.bin"
                    staged.write_bytes(b"reserved under the layout")
                    other = volume/"DCIM/C0003.TXT"
                    other.parent.mkdir()
                    other.write_bytes(b"reserved canonical name outside the layout")
                    originals = {p: sha(p) for p in (mxf, staged, other, volume/DB, volume/xml)}
                    with patch.object(backend, "_confirmed_local", return_value=jobs), \
                            patch.object(Path, "open", autospec=True, side_effect=refuse_mxf):
                        report = backend.prepare_local(str(source), "hd16_2997", None, str(volume))
                    self.assertEqual((report["status"], report["clip"]), ("catalog_candidate", "C0004"),
                                     report["issues"])
                    self.assertFalse(report["writable"])
                    self.assertIn("Inventory-only MXF files excluded from append: 1", report["issues"])
                    out = Path(report["job_dir"])
                    receipt = verify_review(out, report["offline_review"]["sha256"])
                    self.assertTrue(all(".mxf" not in row["target"].casefold() for row in receipt["entries"]))
                    self.assertEqual({p: sha(p) for p in originals}, originals)
                    self.assertEqual(list(mxf.parent.iterdir()), [mxf])

    def test_commit_rejects_number_newly_reserved_by_unreferenced_mxf(self):
        with tempfile.TemporaryDirectory() as tmp:
            lab = Path(tmp)
            volume, jobs = lab/"card", lab/"host"/"jobs"
            for directory in args(CF)["directories"]:
                (volume/directory).mkdir(parents=True, exist_ok=True)
            jobs.mkdir(parents=True)
            (volume/DB).write_bytes(empty_db())
            (volume/CF/"MEDIAPRO.XML").write_bytes(empty_xml())
            source = lab/"input.mov"
            fixture(source, frames=4)
            expected_volume = ("disposable fixture", 1)
            with patch.object(backend, "_confirmed_local", return_value=jobs), \
                    patch.object(backend, "_card_scope", return_value=(volume, expected_volume)), \
                    patch.object(backend, "commit_card") as commit:
                report = backend.prepare_local(str(source), "hd16_2997", None, str(volume))
                self.assertEqual((report["status"], report.get("clip")), ("catalog_candidate", "C0001"),
                                 report["issues"])
                same_number = volume/CF/"CLIP/C0001.MXF"
                same_number.write_bytes(b"unreferenced MXF; never open it")
                self.assertFalse((volume/CF/"CLIP/C0001.MP4").exists())
                with self.assertRaisesRegex(ValueError, "clip allocation changed"):
                    backend.commit_prepared(report["job_dir"], report["offline_review"]["sha256"],
                                            str(volume), expected_volume)
                commit.assert_not_called()
                self.assertEqual(same_number.read_bytes(), b"unreferenced MXF; never open it")

    def test_changed_published_mp4_and_xml_fail_even_before_version_baseline(self):
        with tempfile.TemporaryDirectory() as tmp:
            lab = Path(tmp)
            source = lab / "input.mov"
            fixture(source, frames=3)
            original = mux.build_candidate
            for field, name in (("mp4", "C0001.MP4"), ("xml", "C0001M01.XML")):
                with self.subTest(field=field):
                    def changed(*args, **kwargs):
                        media = original(*args, **kwargs)
                        path = Path(media[field])
                        raw = bytearray(path.read_bytes())
                        # This leaves stream decoding alone but disagrees with structural readback.
                        raw[20 if field == "mp4" else -2] ^= 1
                        path.write_bytes(raw)
                        return media

                    with patch.object(backend, "_confirmed_local", return_value=lab), \
                         patch.object(mux, "build_candidate", side_effect=changed):
                        report = backend.prepare_local(str(source), "hd16_2997", None)
                    self.assertEqual(report["status"], "failed", report["issues"])
                    self.assertIn(f"Prepared artifact differs from validated bytes: {name}", report["issues"])
                    self.assertFalse((Path(report["job_dir"]) / "catalog-after").exists())

    def test_thumbnail_is_rechecked_after_the_external_decoder_runs(self):
        with tempfile.TemporaryDirectory() as tmp:
            lab = Path(tmp)
            source = lab / "input.mov"
            fixture(source, frames=3)
            original = backend._pcm_signature

            def after_decode(ffmpeg, media):
                digest = original(ffmpeg, media)
                if media.name == "C0001.MP4":
                    path = media.with_name("C0001T01.JPG")
                    raw = path.read_bytes()
                    path.write_bytes(raw[:-1] + b"\0")
                return digest

            with patch.object(backend, "_confirmed_local", return_value=lab), \
                 patch.object(thumbnail, "validate_thumbnail", wraps=thumbnail.validate_thumbnail) as validate, \
                 patch.object(backend, "_pcm_signature", side_effect=after_decode):
                report = backend.prepare_local(str(source), "hd16_2997", None)
            validate.assert_called_once()
            self.assertEqual(report["status"], "failed", report["issues"])
            self.assertTrue(any("C0001T01.JPG" in issue for issue in report["issues"]), report["issues"])
            self.assertFalse((Path(report["job_dir"]) / "catalog-after").exists())

    def test_offline_staging_rejects_changed_snapshot_marker(self):
        with tempfile.TemporaryDirectory() as tmp:
            lab = Path(tmp)
            volume = lab / "synthetic-card"
            for directory in args(SD)["directories"]:
                (volume / directory).mkdir(parents=True, exist_ok=True)
            (volume / DB).write_bytes(empty_db())
            (volume / SD / "MEDIAPRO.XML").write_bytes(empty_xml())
            scan = backend.scan_card(str(volume), backup_dir=lab / "snapshots")
            snapshot = Path(scan["snapshot"])
            marker = snapshot / "_snapshot.json"
            marker.write_bytes(marker.read_bytes() + b"\n")
            with self.assertRaisesRegex(ValueError, "Snapshot marker changed"):
                backend._stage_catalogs(scan, lab, None, "C0001", {}, {}, {})
            self.assertFalse((lab / "catalog-after").exists())

    def test_offline_staging_rejects_excluded_catalog_ancestor_and_bad_csv(self):
        with tempfile.TemporaryDirectory() as tmp:
            lab = Path(tmp)
            volume = lab / "synthetic-card"
            for directory in args(SD)["directories"]:
                (volume / directory).mkdir(parents=True, exist_ok=True)
            (volume / DB).write_bytes(empty_db())
            (volume / SD / "MEDIAPRO.XML").write_bytes(empty_xml())
            for filename, replace, message in (
                ("_snapshot.json", lambda raw: raw.replace(b'"excluded": []', b'"excluded": ["PRIVATE"]'),
                 "excluded catalog paths"),
                ("_metadata_manifest.csv", lambda raw: raw.replace(b"relative_path,", b"wrong_path,", 1),
                 "Unexpected snapshot inventory columns"),
                ("_dir_state.csv", lambda raw: raw + b"spurious,record\r\n", "Malformed snapshot inventory row"),
            ):
                with self.subTest(filename=filename):
                    scan = backend.scan_card(str(volume), backup_dir=lab / "snapshots")
                    file = Path(scan["snapshot"]) / filename
                    old = file.read_bytes()
                    new = replace(old)
                    self.assertNotEqual(new, old)
                    file.write_bytes(new)
                    scan["snapshot_evidence"][filename] = sha(file)
                    with self.assertRaisesRegex(ValueError, message):
                        backend._stage_catalogs(scan, lab, None, "C0001", {}, {}, {})
                    self.assertFalse((lab / "catalog-after").exists())

    def test_interlaced_anamorphic_601_silent_source_to_final_mp4(self):
        with tempfile.TemporaryDirectory() as tmp:
            lab = Path(tmp)
            source = lab / "interlaced 601.mov"
            filters = ("drawbox=x=80:y=80:w=160:h=160:color=red:t=fill,"
                       "tinterlace=interleave_top,setsar=8/9,"
                       "setparams=colorspace=smpte170m:color_primaries=bt709:color_trc=bt709:range=limited")
            run(FF, "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=720x480:r=60000/1001",
                "-vf", filters, "-frames:v", "5", "-c:v", "libx264", "-threads", "2",
                "-flags", "+ilme+ildct", "-x264-params", "tff=1", "-color_range", "tv",
                "-colorspace", "smpte170m", "-color_trc", "bt709", "-color_primaries", "bt709", source)
            original, = probe(source)
            self.assertEqual((original["sample_aspect_ratio"], original["display_aspect_ratio"],
                              original["color_space"], original["color_primaries"], original["color_transfer"],
                              original["field_order"], original["nb_frames"]),
                             ("8:9", "4:3", "smpte170m", "bt709", "bt709", "tt", "5"))
            self.assertAlmostEqual(luma(source)[160*720+160], 16+219*.299, delta=2)

            jobs = lab / "jobs"
            jobs.mkdir()
            with patch.object(backend, "_confirmed_local", return_value=jobs):
                report = backend.prepare_local(str(source), "hd25_5994", None)
            self.assertEqual(report["status"], "media_candidate", report["issues"])
            self.assertFalse(report["writable"])
            self.assertEqual(report["input_video_sample"], {"field_mode": "tff", "frames_sampled": 5,
                                                          "packet_limit": 32,
                                                          "deinterlace_format": "yuv420p"})
            media = report["media"]
            self.assertEqual((media["frames"], media["decoder_video_frames"], media["audio_samples"]),
                             (10, 10, 8008))
            self.assertEqual(media["camera_playback"], "untested")
            candidate = Path(media["mp4"])
            video = next(stream for stream in probe(candidate) if stream["codec_type"] == "video")
            self.assertEqual((video["field_order"], video["sample_aspect_ratio"], video["avg_frame_rate"],
                              video["color_space"], video["color_range"]),
                             ("progressive", "1:1", "60000/1001", "bt709", "tv"))
            y = luma(candidate)
            self.assertEqual(len(y), 1920*1080)
            row = y[360*1920:361*1920]
            self.assertAlmostEqual(row[120], 16, delta=2)
            self.assertAlmostEqual(row[1800], 16, delta=2)
            self.assertAlmostEqual(row[560], 16+219*.2126, delta=2)
            silent_pcm = hashlib.sha256(bytes(8008*4)).hexdigest()
            self.assertEqual(media["decoder_pcm_sha256"], silent_pcm)

            frame_log = Path(report["job_dir"]) / "candidate.framemd5"
            video_hashes = [line.rsplit(",", 1)[-1].strip()
                            for line in frame_log.read_text(encoding="ascii").splitlines()
                            if not line.startswith("#") and line.split(",", 1)[0].strip() == "0"]
            self.assertEqual(len(video_hashes), 10)
            self.assertGreaterEqual(len(set(video_hashes)), 9)

    def test_untagged_source_requires_explicit_profile_for_final_mp4(self):
        with tempfile.TemporaryDirectory() as tmp:
            lab = Path(tmp)
            source = lab / "input.mov"
            fixture(source, frames=3, matrix="unknown", primary="unknown", transfer="unknown",
                    signal_range="unknown")
            with patch.object(backend, "_confirmed_local", return_value=lab):
                rejected = backend.prepare_local(str(source), "hd16_2997", None)
                self.assertEqual(rejected["status"], "failed")
                self.assertIn("Select an input color assumption", rejected["issues"][0])
                self.assertEqual([Path(f).name for f in rejected["files"]], ["report.json"])
                report = backend.prepare_local(str(source), "hd16_2997", "bt601_625_tv")
            self.assertEqual(report["status"], "media_candidate", report["issues"])
            self.assertFalse(report["writable"])
            stored = json.loads((Path(report["job_dir"]) / "report.json").read_text(encoding="utf-8"))
            self.assertEqual(stored["requested_input_color_assumption"], "bt601_625_tv")
            self.assertEqual(stored["resolved_input_color"], {
                "effective": {"color_space": "bt470bg", "color_primaries": "bt470bg",
                              "color_transfer": "smpte170m", "color_range": "tv"},
                "assumed_fields": ["color_space", "color_primaries", "color_transfer", "color_range"],
            })
            self.assertEqual(report["media"]["frames"], 3)

    def test_color_report_distinguishes_partially_assumed_and_unused_profiles(self):
        with tempfile.TemporaryDirectory() as tmp:
            lab = Path(tmp)
            with patch.object(backend, "_confirmed_local", return_value=lab):
                for transfer, fields in (("bt709", []), ("unknown", ["color_transfer"])):
                    with self.subTest(transfer=transfer):
                        source = lab / f"{transfer}.mov"
                        fixture(source, frames=3, matrix="smpte170m", transfer=transfer)
                        report = backend.prepare_local(str(source), "hd16_2997", "rec709_tv")
                        self.assertEqual(report["status"], "media_candidate", report["issues"])
                        self.assertEqual(report["resolved_input_color"], {
                            "effective": {"color_space": "smpte170m", "color_primaries": "bt709",
                                          "color_transfer": "bt709", "color_range": "tv"},
                            "assumed_fields": fields,
                        })
