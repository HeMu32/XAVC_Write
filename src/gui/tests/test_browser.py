"""Exercise new browser against synthetic input and available saved card evidence."""
import csv
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from xavcui.browser import _header_bitrate, inspect_clip, reveal_clip, scan_card, thumbnail_bytes
from xavcui.paths import real_root, uri, volume_id
from xavcui.snapshot import capture

REPO = Path(__file__).resolve().parents[3]
CF = REPO / "backup/snap_20261202T001412_cd03400494"
SD = REPO / "backup/snap_20261202T001412_e402ccb62d"
XML_OPEN = '<MediaProfile xmlns="http://xmlns.sony.net/pro/metadata/mediaprofile" version="2.30"><Contents>'
XML_CLOSE = '</Contents></MediaProfile>'


class BrowserTests(unittest.TestCase):
    def test_ambiguous_number_cannot_join_mxf_or_mp4(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            clip = root/"M4ROOT/CLIP"
            database = root/"PRIVATE/DATABASE/DATABASE.BIN"
            database.parent.mkdir(parents=True)
            database.write_bytes(b"database passed to test double")
            clip.mkdir(parents=True)
            (clip/"C0001.MXF").touch()
            (clip/"C0002.MP4").touch()
            (clip.parent/"MEDIAPRO.XML").write_text(XML_OPEN+
                '<Material uri="./CLIP/C0001.MP4"/>'+XML_CLOSE, encoding="utf-8")
            movies = [{"number":2, "index":4, "path":"M4ROOT/CLIP/C0002.MP4", "paths":[None]*4, "issues":["invalid"]}]
            with patch("xavcui.sidb.inspect_db",return_value={"movies":movies,"issues":[],
                      "unresolved":[{"number":3,"index":5}]}):
                scan = scan_card(str(root))
                rows = {r["name"]:r for r in scan["rows"]}
            self.assertEqual(scan["state"], "inconsistent")
            self.assertEqual(rows["C0001.MXF"]["sources"],["file"])
            self.assertEqual(rows["C0001.MP4"]["sources"],["XML"])
            self.assertEqual(rows["C0002.MP4"]["sources"],["file"])
            self.assertEqual(rows["record-4-C0002"]["sources"],["DB"])
            self.assertIn("record-5-C0003",rows)

    def test_mxf_inventory_exception_requires_unreferenced_stable_regular_file(self):
        from test_catalog_stage import DB, empty_db, empty_xml

        with tempfile.TemporaryDirectory() as td:
            root = real_root(Path(td))
            src = root/"source"
            (src/"M4ROOT/CLIP").mkdir(parents=True)
            (src/DB).parent.mkdir(parents=True)
            (src/DB).write_bytes(empty_db())
            xml = src/"M4ROOT/MEDIAPRO.XML"
            xml.write_bytes(empty_xml())
            file = src/"M4ROOT/CLIP/c0001.MxF"
            file.write_bytes(b"inventory only")
            saved = capture(src, root/"local")
            for scan in (scan_card(str(src)), scan_card(str(saved)),
                         scan_card(str(src), _snapshot=saved)):
                self.assertEqual(scan["state"], "healthy_empty")
                self.assertEqual(scan["inventory_only"], ["M4ROOT/CLIP/c0001.MxF"])
                self.assertEqual(scan["occupied"], [1])
                self.assertEqual(scan["rows"][0]["issues"], ["No XML Material", "No DB record"])
            file.write_bytes(b"changed length after capture")
            with self.assertRaisesRegex(ValueError, "Live assets changed since capture"):
                scan_card(str(src), _snapshot=saved)
            for reference in (
                    '<Material uri="./CLIP/C0001.MXF"/>',
                    '<Material uri="./CLIP/C0002.MP4"><Proxy uri="./CLIP/C0001.MXF"/></Material>'):
                xml.write_text(XML_OPEN + reference + XML_CLOSE, encoding="utf-8")
                scan = scan_card(str(src))
                self.assertEqual((scan["state"], scan["inventory_only"]), ("inconsistent", []))

    def test_cf_media_cannot_appear_or_disappear_between_capture_and_scan(self):
        with tempfile.TemporaryDirectory() as td:
            root = real_root(Path(td))
            source = root/"source"
            directory = source/"M4ROOT/CLIP"
            directory.mkdir(parents=True)
            xml = directory.parent/"MEDIAPRO.XML"
            xml.write_text(XML_OPEN+XML_CLOSE, encoding="utf-8")
            media = directory/"C6488.MP4"
            blank = capture(source, root/"local")
            media.write_bytes(b"test")
            with self.assertRaisesRegex(ValueError, "Live assets changed since capture"):
                scan_card(str(source), _snapshot=blank)
            full = capture(source, root/"local")
            media.unlink()
            with self.assertRaisesRegex(ValueError, "Live assets changed since capture"):
                scan_card(str(source), _snapshot=full)

    def test_fixture_with_no_physical_clip_directory(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            src=root/"source"
            (src/"M4ROOT/CLIP").mkdir(parents=True)
            (src/"M4ROOT/THMBNL").mkdir()
            (src/"M4ROOT/CLIP/C0001.MP4").write_bytes(b"only recorded, not copied")
            (src/"M4ROOT/THMBNL/C0001T01.JPG").write_bytes(b"not copied")
            (src/"M4ROOT/MEDIAPRO.XML").write_text(XML_OPEN+'''
                <Material uri="./CLIP/C0001.MP4"><RelevantInfo uri="./THMBNL/C0001T01.JPG" type="JPG"/></Material>'''
                +XML_CLOSE,encoding="utf-8")
            snapshot=capture(src,root/"local")
            self.assertFalse((snapshot/"M4ROOT/CLIP").exists())
            scan=scan_card(str(snapshot))
            self.assertEqual(scan["layout"],"M4ROOT")
            row=scan["rows"][0]
            self.assertTrue(row["captured"])
            self.assertFalse(row["present"])
            self.assertIsNone(thumbnail_bytes(str(snapshot),row))
            self.assertFalse(any("Missing CLIP" in msg for msg in scan["issues"]))

    def test_snapshot_catalog_removal_is_not_read_from_old_copy(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            src=root/"source"
            (src/"M4ROOT/CLIP").mkdir(parents=True)
            xml=src/"M4ROOT/MEDIAPRO.XML"
            xml.write_text(XML_OPEN+XML_CLOSE,encoding="utf-8")
            snapshot=capture(src,root/"local")
            xml.unlink()
            with self.assertRaisesRegex(ValueError,"removed"):
                scan_card(str(src),_snapshot=str(snapshot))

    def test_capture_records_common_image_and_video_types_without_reading_them(self):
        from xavcui.paths import limited

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            src = root / "source"
            (src / "M4ROOT/CLIP").mkdir(parents=True)
            xml = src / "M4ROOT/MEDIAPRO.XML"
            xml.write_text(XML_OPEN + XML_CLOSE, encoding="utf-8")
            media = {"volume.ICO", "photo.BMP", "photo.avif", "animation.GIF", "thumb.THM",
                     "M4ROOT/CLIP/extra.WEBM", "M4ROOT/CLIP/extra.m4v", "M4ROOT/CLIP/C0001.MXF"}
            for name in media:
                (src / name).write_bytes(b"payload must not be opened")
            with patch("xavcui.snapshot.limited", wraps=limited) as read:
                snap = capture(src, root / "local")
            live_reads = {args[0].relative_to(src).as_posix() for args, _ in read.call_args_list
                          if args[0].is_relative_to(src)}
            self.assertEqual(live_reads, {"M4ROOT/MEDIAPRO.XML"})
            self.assertEqual((snap / "M4ROOT/MEDIAPRO.XML").read_bytes(), xml.read_bytes())
            with (snap / "_skipped_media_manifest.csv").open(encoding="utf-8-sig", newline="") as file:
                rows = list(csv.DictReader(file))
            self.assertEqual({row["relative_path"] for row in rows}, media)
            self.assertTrue(all(int(row["last_write_time_ns"]) > 0 for row in rows))
            self.assertTrue(all(not (snap / name).exists() for name in media))

    def test_snapshot_layout_removal_is_not_read_from_old_copy(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            src = root/"source"
            (src/"M4ROOT/CLIP").mkdir(parents=True)
            (src/"M4ROOT/MEDIAPRO.XML").write_text(XML_OPEN+XML_CLOSE, encoding="utf-8")
            snapshot = capture(src, root/"local")
            (src/"M4ROOT").rename(src/"former")
            with self.assertRaisesRegex(ValueError, "removed"):
                scan_card(str(src), _snapshot=str(snapshot))

    def test_live_snapshot_requires_volume_identity_and_matching_saved_catalog(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            src = root/"source"
            (src/"M4ROOT/CLIP").mkdir(parents=True)
            (src/"M4ROOT/MEDIAPRO.XML").write_text(XML_OPEN+XML_CLOSE, encoding="utf-8")
            snapshot = capture(src, root/"local")
            marker = snapshot/"_snapshot.json"
            info = json.loads(marker.read_text(encoding="utf-8"))
            mount = info.pop("volume_id")
            marker.write_text(json.dumps(info), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "missing or different volume identity"):
                scan_card(str(src), _snapshot=str(snapshot))
            info["volume_id"] = mount
            marker.write_text(json.dumps(info), encoding="utf-8")
            (snapshot/"M4ROOT/MEDIAPRO.XML").write_text("different bytes", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Saved catalog does not match"):
                scan_card(str(src), _snapshot=str(snapshot))

    def test_capture_records_a_changed_source_identity(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            src = real_root(root)/"source"
            (src/"M4ROOT/CLIP").mkdir(parents=True)
            original = volume_id(src)
            with patch("xavcui.snapshot.volume_id",
                       side_effect=[original, volume_id(root), (*original, "changed")]):
                snapshot = capture(src, root/"local")
            info = json.loads((snapshot/"_snapshot.json").read_text(encoding="utf-8"))
            self.assertEqual(info["errors"], ["Snapshot source identity changed during capture"])

    def test_physical_proxy_is_reported_without_probing(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root/"M4ROOT/CLIP").mkdir(parents=True)
            (root/"M4ROOT/SUB").mkdir()
            (root/"M4ROOT/SUB/C0001S03.MP4").touch()
            (root/"M4ROOT/SUB/README.TXT").touch()
            result = scan_card(str(root))
            self.assertEqual(result["issues"], ["Unassigned proxy: M4ROOT/SUB/C0001S03.MP4"])
            self.assertFalse(result["writable"])

    def test_xml_rejects_dtd_and_clip_files_still_list(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            clip=root/"M4ROOT/CLIP"
            clip.mkdir(parents=True)
            (clip/"C0001.MP4").touch()
            (clip.parent/"MEDIAPRO.XML").write_text(
                '<!DOCTYPE MediaProfile [<!ENTITY a SYSTEM "file:///x">]>'+XML_OPEN+XML_CLOSE,
                encoding="utf-8")
            scan=scan_card(str(root))
            self.assertEqual([r["name"] for r in scan["rows"]],["C0001.MP4"])
            self.assertTrue(any("DTDForbidden" in s for s in scan["issues"]))

    def test_mxf_inventory_does_not_launch_ffprobe(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            clip=root/"M4ROOT/CLIP"
            clip.mkdir(parents=True)
            (clip/"C0001.MXF").write_bytes(b"ignored")
            [row]=scan_card(str(root))["rows"]
            with patch("xavcui.browser.tools",side_effect=AssertionError):
                self.assertEqual(inspect_clip(str(root),row),
                                 dict(format="MXF", dimensions=None, actual_bps=None, header_kbps=None))

    @unittest.skipUnless(sys.platform=="win32","Windows shell integration")
    def test_explorer_selects_existing_file_and_refuses_missing_file(self):
        from win32com.shell import shell
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            clip=root/"M4ROOT/CLIP"
            clip.mkdir(parents=True)
            file=clip/"C0001.MP4"
            file.write_bytes(b"fixture")
            [row]=scan_card(str(root))["rows"]
            with patch.object(shell,"SHOpenFolderAndSelectItems") as select:
                reveal_clip(str(root),row)
                folder, [child], mode=select.call_args.args
                self.assertTrue(folder and len(child)==1 and mode==0)
                file.unlink()
                with self.assertRaises(FileNotFoundError):
                    reveal_clip(str(root),row)
                self.assertEqual(select.call_count,1)

    def test_path_confines_dots_and_reserved_windows_names(self):
        for path in ("./CLIP/%2e%2e/test.mp4","./CLIP/AUX.mp4","./CLIP/test.mp4:stream",
                     "./CLIP/Trailing. /test","//host/clip.mp4","CLIP/","./CLIP//a.mp4"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                uri(path)
        with self.assertRaises(ValueError):
            real_root(Path("."))

    def test_extended_box_is_skipped_without_reading_payload(self):
        with tempfile.TemporaryDirectory() as td:
            file=Path(td)/"sparse.MP4"
            import struct
            from xavcui.browser import PROF
            v=bytearray(44)
            v[7]=1
            v[8:12]=b"avc1"
            struct.pack_into(">4I2H",v,20,25_000,25_000,3930000,3930000,1920,1080)
            b=PROF+b"\x00"*8+struct.pack(">I4s",52,b"VPRF")+v
            with file.open("wb") as f:
                f.write(struct.pack(">I4sQ",1,b"mdat",1<<31))
                f.seek(1<<31)
                f.write(struct.pack(">I4s",len(b)+8,b"uuid")+b)
            self.assertEqual(_header_bitrate(file),25_000)

    @unittest.skipUnless(SD.exists() and CF.exists(),"private saved card evidence not present")
    def test_real_saved_catalogs(self):
        sd=scan_card(str(SD))
        cf=scan_card(str(CF))
        self.assertEqual((sd["state"],len(sd["rows"])),("healthy",52))
        self.assertEqual((cf["state"],len(cf["rows"])),("inconsistent",29))
        self.assertEqual({r["name"]:r["db_mbps"] for r in sd["rows"]}["C6518.MP4"],60)
        self.assertEqual({r["name"]:r["db_mbps"] for r in sd["rows"]}["C0010.MP4"],16)
        rows={r["name"]:r for r in cf["rows"]}
        self.assertEqual(rows["C0001.MXF"]["sources"],["snapshot"])
        self.assertEqual(rows["C0001.MP4"]["sources"],["XML"])
        self.assertEqual(rows["C6365.MP4"]["sources"],["snapshot","DB"])
