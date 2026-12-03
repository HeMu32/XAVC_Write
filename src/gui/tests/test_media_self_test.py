"""The portable self-tests must exercise the same preparation route as the GUI."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from test_encode_local import FF, FP


PROJECT = Path(__file__).resolve().parents[1]
COMMAND = """
from pathlib import Path
import sys
from unittest.mock import patch
from xavcui import backend
from xavcui.__main__ import main

work, ffmpeg, ffprobe = map(Path, sys.argv[1:4])
sys.argv = [sys.argv[0], sys.argv[4]]
with patch.object(backend, '_confirmed_local', return_value=work), \\
        patch.object(backend, 'tools', return_value=(ffmpeg, ffprobe)), \\
        patch.object(backend, 'prepare_local', side_effect=AssertionError('legacy preparation')), \\
        patch.object(backend, 'scan_card', side_effect=AssertionError('card read')), \\
        patch.object(backend, 'commit_transfer', side_effect=AssertionError('card write')):
    sys.exit(main())
"""


@unittest.skipUnless(sys.platform == "win32" and FF.is_file() and FP.is_file(),
                     "Windows Qt and local media tools required")
class TransferSelfTestTests(unittest.TestCase):
    def result(self, flag):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        run = subprocess.run([sys.executable, "-B", "-c", COMMAND, str(root),
                              str(FF), str(FP), flag], cwd=PROJECT,
                             env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
                             capture_output=True, timeout=40)
        self.assertEqual(run.returncode, 0, run.stderr.decode(errors="replace"))
        report_path, = root.glob("job-*/report.json")
        report = json.loads(report_path.read_text(encoding="utf-8"))
        self.assertEqual(report["destination"], "temp")
        self.assertIs(report["writable"], False)
        self.assertNotIn("write_target", report)
        self.assertNotIn("offline_review", report)
        return report_path.parent, report

    def test_success_returns_unallocated_media_and_a_bounded_probe_report(self):
        job, r = self.result("--self-test-media")
        self.assertEqual(r["status"], "media_candidate")
        self.assertEqual(r["media"]["clip"], "C0000")
        self.assertEqual(r["media"]["audio_samples"], 16016)
        self.assertEqual(r["media"]["decoder_video_frames"], 10)
        self.assertEqual(r["input_video_sample"]["packet_limit"], 32)
        self.assertGreater(r["input_video_sample"]["frames_sampled"], 0)
        self.assertLessEqual(r["input_video_sample"]["frames_sampled"], 32)
        self.assertEqual({p.name for p in job.iterdir()}, {"media", "report.json"})
        for name, key in (("C0000.MP4", "mp4_fingerprint"), ("C0000M01.XML", "xml_fingerprint"),
                          ("C0000T01.JPG", "thumbnail_fingerprint")):
            data = (job / "media" / name).read_bytes()
            self.assertEqual(r["media"][key], {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()})

    def test_failed_input_leaves_only_the_new_route_report(self):
        job, r = self.result("--self-test-media-errors")
        self.assertEqual(r["status"], "failed")
        self.assertTrue(any(msg.startswith("ffprobe.exe failed:") for msg in r["issues"]))
        self.assertEqual({p.name for p in job.iterdir()}, {"report.json"})
