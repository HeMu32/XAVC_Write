"""Distributable synthetic SIDB vectors plus optional, read-only local evidence.

Run: python -B -m unittest discover -s src/gui/tests -p "test_catalog*.py"
No historical tool or private fixture is needed for the synthetic tests.
"""
import csv
from dataclasses import replace
from datetime import datetime
from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from xavcui.catalog_stage import ClipSpec, inspect_append_target, stage_catalog, verify_catalog
from xavcui.sidb import inspect_db


REPO = Path(__file__).resolve().parents[3]
SD, CF = "PRIVATE/M4ROOT", "M4ROOT"
DB = "PRIVATE/DATABASE/DATABASE.BIN"
SIZE = 9670656
MODEL = "ILCE-7M4"
T = datetime.fromisoformat("2027-01-01T10:11:12.123+10:30")
CLIP = ClipSpec("hd16_2997", 91, "060A2B34" + "12" * 28, 8192, 2200, T, T)


def check(b, modulus):
    b = bytes(b) + bytes(-len(b) % 8)
    return (sum(w for (w,) in struct.iter_unpack("<Q", b)) % (1 << 64)) % modulus


def headers(d):
    for i in range(15):
        p = 16384 + i * 1024
        struct.pack_into("<I", d, 31744 + i * 4, check(d[p:p + 1024], 4294967291))
    for start, p in ((0, 16380), (31808, 32764), (32768, 49148), (49152, 65532)):
        struct.pack_into("<I", d, p, check(d[start:p], 4294967291))
    return bytes(d)


def record(d, index, contents, checked=True):
    r = bytearray(contents)
    if checked:
        struct.pack_into("<H", r, 158, check(r[:158], 65521))
    d[65536 + index * 160:65696 + index * 160] = r
    d[16384 + index // 8] |= 1 << (index % 8)


def support(payload, kind, nxt=0xffffffff, head=True):
    r = bytearray(160)
    struct.pack_into("<IIH", r, 0, kind, nxt, 2 * len(payload) + head)
    r[10:10 + len(payload)] = payload
    return r


def empty_db():
    d = bytearray(SIZE)
    d[:16] = bytes.fromhex("9c0cdd8b900254017f91efcaebe3df05")
    struct.pack_into("<8I", d, 40, 131073, SIZE, 160, 158, 148, 148, 146, 60032)
    struct.pack_into("<I", d, 31808, 7)
    record(d, 0, bytes.fromhex("01000000ffffffff") + bytes(152), False)
    return headers(d)


def empty_xml():
    return (b'<?xml version="1.0" encoding="UTF-8"?>\n'
            b'<MediaProfile version="2.30" xmlns="http://xmlns.sony.net/pro/metadata/mediaprofile" '
            b'createdAt="2025-01-01T00:00:00+00:00">\n<Properties>\n'
            b'<System systemKind="ILCE-7M4" masterVersion="XAVC-M4@2.00.00" />'
            b'<Attached mediaKind="AffordableMemoryCard" /></Properties>\n'
            b'<Contents /></MediaProfile>\r\n' + b' ' * 300 + b'\n  ')


def args(root=SD):
    return dict(root=root, model=MODEL, files=[DB, root + "/MEDIAPRO.XML"],
                directories=["PRIVATE", "PRIVATE/DATABASE", root, *(root + "/" + sub
                             for sub in ("CLIP", "THMBNL", "SUB", "TAKE", "GENERAL"))],
                clip=CLIP)


def assets(root, n):
    name = f"C{n:04d}"
    return [f"{root}/CLIP/{name}.MP4", f"{root}/CLIP/{name}M01.XML",
            f"{root}/THMBNL/{name}T01.JPG"]


class SyntheticCatalogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.xml = empty_db(), empty_xml()

    def test_reserved_numbers_match_across_preflight_generator_and_verifier(self):
        for root in (SD, CF):
            with self.subTest(root=root):
                k = args(root)
                inspect = {name: value for name, value in k.items() if name != "model"}
                self.assertEqual(inspect_append_target(
                    self.db, self.xml, **inspect, reserved_numbers=iter((1, 2))), (MODEL, 3))
                candidate = stage_catalog(self.db, self.xml, **k, reserved_numbers=iter((1, 2)))
                self.assertEqual(candidate.number, 3)
                self.assertEqual(candidate.report, verify_catalog(
                    self.db, self.xml, candidate.database, candidate.mediapro, **k,
                    reserved_numbers=iter((1, 2))))
                with self.assertRaises(ValueError):
                    verify_catalog(self.db, self.xml, candidate.database, candidate.mediapro, **k)
        for bad in (True, 0, -1, 10000, "1"):
            with self.assertRaisesRegex(ValueError, "invalid reserved clip number"):
                stage_catalog(self.db, self.xml, **args(), reserved_numbers=(bad,))

    def test_first_and_second_append_on_both_layouts(self):
        for root in (SD, CF):
            with self.subTest(root=root):
                k = args(root)
                k["files"] += [root + "/TAKE/C0001.TAK", root + "/SUB/C0002S03.MP4",
                               root + "/THMBNL/C0003T01.JPG", root + "/CLIP/C0004M01.XML"]
                res = stage_catalog(self.db, self.xml, **k)
                self.assertEqual((res.number, res.report["new_slots"]), (5, [1, 2, 3, 4, 5]))
                self.assertEqual(res.report, verify_catalog(self.db, self.xml, res.database,
                                                           res.mediapro, **k))
                [movie] = inspect_db(res.database)["movies"]
                self.assertEqual(movie["paths"], assets(root, 5) + [None])
                self.assertIsNone(movie["db_mbps"])
                slot = res.database[65696:65856]
                self.assertEqual(slot[4:8].hex(), "0e001802")
                self.assertEqual(slot[0x50:0x5a].hex(), "02000300040000000500")
                self.assertEqual(slot[0x70:0x7c].hex(), "000000000020000098080000")
                self.assertEqual(res.database[0x8010:0x8018],
                                 bytes.fromhex("7b308b0a") + bytes.fromhex("f1570700"))
                self.assertEqual(res.report["dates"]["local_order"], "empty")
                self.assertTrue(res.mediapro.endswith(b"\n  "))
                if root == SD:
                    self.assertEqual(len(res.mediapro) % 1024, 0)
                else:
                    self.assertTrue(res.mediapro.endswith(self.xml.split(b"</MediaProfile>")[1]))
                k["files"] += assets(root, 5)
                k["clip"] = replace(CLIP, created=T.replace(minute=12), umid="CD" * 32)
                again = stage_catalog(res.database, res.mediapro, **k)
                self.assertEqual((again.number, again.report["new_slots"]), (6, [6]))
                self.assertEqual(again.database[65696:66496], res.database[65696:66496])

    def test_xml_profile_declarations_use_published_literal_names(self):
        for preset, level, fps in (("hd16_2997", "1920_1080_HP@L4", "29.97p"),
                                   ("hd50_2997", "1920_1080_HP@L41", "29.97p"),
                                   ("hd25_5994", "1920_1080_HP@L42", "59.94p"),
                                   ("hd50_5994", "1920_1080_HP@L42", "59.94p"),
                                   ("uhd60_2997", "3840_2160_HP@L51", "29.97p")):
            with self.subTest(preset=preset):
                res = stage_catalog(self.db, self.xml, **dict(args(), clip=replace(CLIP, preset=preset)))
                self.assertIn(f'videoType="AVC_{level}"'.encode(), res.mediapro)
                self.assertIn(f'fps="{fps}"'.encode(), res.mediapro)

    def test_dates_include_photos_but_do_not_gate_on_wall_clock_order(self):
        d = bytearray(self.db)
        photo = bytearray(160)
        struct.pack_into("<HBB", photo, 4, 2, 0x14, 1)
        # 2027-01-01 10:11:12.123 at UTC-08:00.
        struct.pack_into("<II", photo, 16, (127 << 16) + (1 << 12) + 224,
                         (1 << 27) + (10 << 22) + (11 << 16) + (12 << 10) + 123)
        struct.pack_into("<H", photo, 64, 2)
        record(d, 1, photo)
        record(d, 2, support(b"/DCIM/***MSDCF/DSC0****.JPG", 1))
        struct.pack_into("<II", d, 0x7c80, 1, 1)
        old = headers(d)
        photo_time = datetime.fromisoformat("2027-01-01T10:11:12.123-08:00")
        rollback = datetime.fromisoformat("2027-01-01T09:11:12.123-10:00")
        forward = T.replace(microsecond=124000)
        self.assertGreater(rollback, photo_time)
        self.assertLess(forward, photo_time)
        for root in (SD, CF):
            for created, relation in ((T, "equal"), (rollback, "earlier"), (forward, "later")):
                with self.subTest(root=root, relation=relation):
                    clip = replace(CLIP, created=created)
                    k = dict(args(root), clip=clip)
                    out = stage_catalog(old, self.xml, **k)
                    self.assertEqual(out.report["dates"], dict(
                        created=created.isoformat(), modified=T.isoformat(),
                        header_creation_policy="new_clip", local_order=relation,
                        prior_latest=dict(slot=1, created=photo_time.isoformat())))
                    self.assertEqual(out.report, verify_catalog(old, self.xml, out.database,
                                                               out.mediapro, **k))
                    self.assertEqual(out.database[65696:66016], old[65696:66016])
        good = replace(CLIP, created=T.replace(microsecond=124000))
        res = stage_catalog(old, self.xml, **dict(args(), clip=good))
        self.assertEqual(res.report["new_slots"], [3, 4, 5, 6, 7])
        self.assertEqual(res.database[65696:66016], old[65696:66016])
        tampered = bytearray(res.database)
        photo[95] ^= 4
        record(tampered, 1, photo)
        with self.assertRaisesRegex(ValueError, "unexpected database byte changes"):
            verify_catalog(old, self.xml, headers(tampered), res.mediapro,
                           **dict(args(), clip=good))
        photo[20:24] = bytes(4)
        record(d, 1, photo)
        with self.assertRaisesRegex(ValueError, "invalid creation date"):
            stage_catalog(headers(d), self.xml, **args())

    def test_readable_alternative_headers_are_not_the_selected_offline_candidate(self):
        for root in (SD, CF):
            with self.subTest(root=root):
                k = args(root)
                first = stage_catalog(self.db, self.xml, **k)
                k["files"] += assets(root, first.number)
                k["clip"] = replace(CLIP, created=T.replace(hour=9), umid="CD" * 32)
                rollback = stage_catalog(first.database, first.mediapro, **k)
                self.assertEqual(rollback.report["dates"]["local_order"], "earlier")
                k["files"] += assets(root, rollback.number)
                k["clip"] = replace(CLIP, created=T.replace(minute=4), umid="EF" * 32)
                third = stage_catalog(rollback.database, rollback.mediapro, **k)
                header = slice(0x8010, 0x8018)
                self.assertEqual(len({x.database[header] for x in (first, rollback, third)}), 3)
                expected = inspect_db(third.database)
                self.assertEqual(expected["issues"], [])
                for alternate_header in (rollback.database[header], first.database[header]):
                    # Preserve previous header versus choose the greatest local creation date.
                    alternate = bytearray(third.database)
                    alternate[header] = alternate_header
                    alternate = headers(alternate)
                    self.assertEqual(inspect_db(alternate), expected)
                    with self.assertRaisesRegex(ValueError, "staged date mismatch"):
                        verify_catalog(rollback.database, rollback.mediapro, alternate,
                                       third.mediapro, **k)

    def test_occupied_chain_is_reused_by_semantics_not_slot_id(self):
        d = bytearray(self.db)
        record(d, 9, support(b"/PRIVATE/M4", 1, nxt=8))
        record(d, 8, support(b"ROOT/CLIP/C****.MP4", 1, head=False))
        old = headers(d)
        result = stage_catalog(old, self.xml, **args())
        self.assertEqual(result.report["new_slots"], [1, 2, 3, 4])
        self.assertEqual(result.database[65696 + 80:65696 + 82], b"\x09\0")
        record(d, 11, support(b"/PRIVATE/M4ROOT/CLIP/C****.MP4", 1))
        with self.assertRaisesRegex(ValueError, "ambiguous support"):
            stage_catalog(headers(d), self.xml, **args())
        record(d, 8, support(b"ROOT/CLIP/C****.MP4", 1, nxt=9, head=False))
        with self.assertRaisesRegex(ValueError, "support chain"):
            stage_catalog(headers(d), self.xml, **args())

    def test_exhaustion_nonzero_free_slots_and_bad_geometry(self):
        for off, value in ((0, 1234), (40, 1), (44, SIZE - 160), (52, 159),
                           (68, 60031), (0x7c40, 0), (0x7c44, 60031),
                           (0x7c88, 1), (0x7900, 1), (SIZE - 100, 1)):
            with self.subTest(offset=off), self.assertRaises(ValueError):
                d = bytearray(self.db)
                struct.pack_into("<I", d, off, value)
                stage_catalog(headers(d), self.xml, **args())
        self.assertTrue(inspect_db(self.db[:100])["issues"])

    def test_xml_and_inventory_rejections(self):
        for xml in (self.xml.replace(b"<Properties>", b"<!DOCTYPE foo><Properties>"),
                    b'<!DOCTYPE foo [<!ENTITY x "bad">]>' + self.xml[self.xml.index(b"<MediaProfile"):],
                    self.xml.replace(b"2.30", b"2.31"), self.xml.replace(b"ILCE-7M4", b"ILCE-1"),
                    self.xml.replace(b"<Contents />", b"<Contents><Material/></Contents>"),
                    self.xml + b"junk", self.xml.replace(b"<Properties>", b"<XProperties>")):
            with self.subTest(xml=xml[:64]), self.assertRaises(ValueError):
                stage_catalog(self.db, xml, **args())
        for changes in (dict(model="ILCE-1"), dict(model="ILCE-7RM5"), dict(root="UNKNOWN"),
                        dict(files=[]), dict(directories=args()["directories"][:-1]),
                        dict(directories=[*args()["directories"], CF]),
                        dict(files=[*args()["files"], SD + "/CLIP/C0000.MXF"]),
                        dict(files=[*args()["files"], SD + "/CLIP/NONSTANDARD.MXF"]),
                        dict(files=[*args()["files"], SD + "/CLIP/../oops"]),
                        dict(files=[*args()["files"], DB.lower()]),
                        dict(clip=replace(CLIP, preset="4M")), dict(clip=replace(CLIP, mp4_size=2**32)),
                        dict(clip=replace(CLIP, created=T.replace(tzinfo=None))),
                        dict(clip=replace(CLIP, created=T.replace(microsecond=1)))):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                stage_catalog(self.db, self.xml, **dict(args(), **changes))
        valid = self.xml.replace(b"ILCE-7M4", b"ILCE-7RM5")
        res = stage_catalog(self.db, valid, **dict(args(), model="ILCE-7RM5"))
        self.assertTrue(res.report["offline_only"])

    def test_file_only_mxf_reserves_number_without_joining_mp4_or_changing_its_records(self):
        for root in (SD, CF):
            with self.subTest(root=root):
                k = args(root)
                first = stage_catalog(self.db, self.xml, **k)
                k["files"] += [root + "/CLIP/C0001.MXF", root + "/CLIP/c0002.mXf", *assets(root, 1)]
                k["clip"] = replace(CLIP, umid="CD" * 32)
                next_clip = stage_catalog(first.database, first.mediapro, **k)
                self.assertEqual(next_clip.number, 3)
                self.assertEqual([m["number"] for m in inspect_db(next_clip.database)["movies"]], [1, 3])
                self.assertNotIn(b".MXF", next_clip.mediapro)
                self.assertEqual(next_clip.report, verify_catalog(
                    first.database, first.mediapro, next_clip.database, next_clip.mediapro, **k))
                collision = dict(k, files=[name for name in k["files"] if name != assets(root, 1)[0]])
                if root == CF:
                    absent = stage_catalog(first.database, first.mediapro, **collision)
                    self.assertEqual(absent.number, 3)
                    self.assertEqual(absent.report["existing_catalog_gaps"]["missing_resources"],
                                     [assets(root, 1)[0]])
                else:
                    with self.assertRaisesRegex(ValueError, "missing/duplicate XML resource"):
                        stage_catalog(first.database, first.mediapro, **collision)
                primary = first.mediapro.replace(b'C0001.MP4" type="MP4"', b'C0001.MXF" type="MXF"')
                with self.assertRaisesRegex(ValueError, "unsupported material"):
                    stage_catalog(first.database, primary, **k)
                related = first.mediapro.replace(b'./THMBNL/C0001T01.JPG', b'./CLIP/C0001.MXF')
                with self.assertRaisesRegex(ValueError, "unsupported MXF catalog reference"):
                    stage_catalog(first.database, related, **k)
                db = bytearray(first.database)
                record(db, 2, support(f"/{root}/CLIP/C****.MXF".encode("ascii"), 1))
                self.assertEqual(inspect_db(headers(db))["movies"][0]["path"], root + "/CLIP/C0001.MXF")
                with self.assertRaisesRegex(ValueError, "unknown or conflicting path template"):
                    stage_catalog(headers(db), first.mediapro, **k)

    def test_salvage_does_not_attest_bad_or_chain_bitrate(self):
        result = stage_catalog(self.db, self.xml, **args())
        for flag, extra, rate in ((1, 0, 60), (4, 0, None), (5, 1, None)):
            d = bytearray(result.database)
            attr = bytearray(40)
            attr[0], attr[2] = flag, 60
            record(d, 5, support(attr, 2, nxt=6 if extra else 0xffffffff))
            if extra:
                record(d, 6, support(bytes(1), 2, head=False))
            m = inspect_db(headers(d))["movies"][0]
            self.assertEqual(m["db_mbps"], rate)
        d = bytearray(result.database)
        i = 65536 + 160
        r = bytearray(d[i:i + 160])
        r[92] = 16  # 17-bit ref; ignoring the high bit would resolve slot 5.
        record(d, 1, r)
        data = headers(d)
        m = inspect_db(data)["movies"][0]
        self.assertTrue(m["issues"])
        self.assertIsNone(m["db_mbps"])
        d[65536 + 2 * 160 + 158] ^= 1
        m = inspect_db(bytes(d))["movies"][0]
        self.assertEqual((m["number"], m["paths"][0]), (1, None))
        self.assertTrue(m["path"].endswith("C0001.MP4"))
        for position in (0x7ffc, 65696 + 158):
            damaged = bytearray(result.database)
            damaged[position] ^= 1
            m = inspect_db(bytes(damaged))["movies"][0]
            self.assertEqual(m["path"], SD + "/CLIP/C0001.MP4")
            self.assertEqual(m["paths"], [None] * 4)
            self.assertIsNone(m["thumbnail"])
            self.assertIsNone(m["db_mbps"])

    def test_independent_diff_rejects_rechecksummed_and_semantic_edits(self):
        k = args()
        result = stage_catalog(self.db, self.xml, **k)
        for offset in (300, 0x7c4c, 0x8018, SIZE - 100, 65696 + 110, 65696 + 118,
                       65536 + 4 * 160 + 144):
            d = bytearray(result.database)
            d[offset] ^= 1
            if 65696 <= offset < 65536 + 6 * 160:
                idx = (offset - 65536) // 160
                pos = 65536 + idx * 160
                record(d, idx, d[pos:pos + 160])
            with self.subTest(offset=offset), self.assertRaises(ValueError):
                verify_catalog(self.db, self.xml, headers(d), result.mediapro, **k)
        for a, b in ((b"L4\"", b"L40\""), (b"<Properties>", b"<Properties >"),
                     (b"</Material>", b"</Material><!--extra-->"),
                     (b"T01.JPG", b"T02.JPG"), (b"\n  ", b"\t  ")):
            altered = result.mediapro.replace(a, b)
            self.assertNotEqual(altered, result.mediapro)
            with self.subTest(a=a), self.assertRaises(ValueError):
                verify_catalog(self.db, self.xml, result.database, altered, **k)


class StoredCatalogTests(unittest.TestCase):
    def stored(self, snapshot, root):
        p = REPO / "backup" / snapshot
        if not p.is_dir():
            self.skipTest("private saved snapshot unavailable")

        def names(name):
            with (p / name).open(encoding="utf-8-sig", newline="") as f:
                return [r["relative_path"] for r in csv.DictReader(f)]

        k = dict(args(root), files=names("_metadata_manifest.csv") + names("_skipped_media_manifest.csv"),
                 directories=names("_dir_state.csv"))
        return (p / DB).read_bytes(), (p / root / "MEDIAPRO.XML").read_bytes(), k

    def test_post_repair_and_post_delete_independent_round_trip(self):
        for snap, count in (("snap_20261114T013129", 58), ("snap_20261114T164015", 52)):
            with self.subTest(snapshot=snap):
                old, xml, k = self.stored(snap, SD)
                db = inspect_db(old)
                self.assertEqual(db["issues"], [])
                self.assertEqual(len(db["movies"]), count)
                rates = {m["number"]: m["db_mbps"] for m in db["movies"]}
                self.assertEqual((rates[6518], rates[10]), (60, 16))
                out = stage_catalog(old, xml, **k)
                self.assertEqual(out.report["new_slots"], [133])
                self.assertEqual(out.number, 2)
                self.assertEqual(out.report, verify_catalog(old, xml, out.database, out.mediapro, **k))
                self.assertEqual(len(inspect_db(out.database)["movies"]), count + 1)

    def test_saved_cf_preserves_existing_inventory_gaps(self):
        old, xml, k = self.stored("snap_20261202T001412_cd03400494", CF)
        db = inspect_db(old)
        self.assertEqual(len(db["movies"]), 26)
        self.assertTrue(all(m["path"].startswith("M4ROOT/CLIP/") for m in db["movies"]))
        out = stage_catalog(old, xml, **k)
        self.assertEqual(out.number, 2)
        self.assertEqual(out.report["existing_catalog_gaps"]["without_xml"], ["M4ROOT/CLIP/C6365.MP4"])
        self.assertEqual(out.report["existing_catalog_gaps"]["without_database"],
                         ["M4ROOT/CLIP/C0001.MP4", "M4ROOT/CLIP/C6364.MP4"])
        self.assertEqual(out.report, verify_catalog(old, xml, out.database, out.mediapro, **k))
        self.assertEqual(len(inspect_db(out.database)["movies"]), 27)

    def test_cf_catalog_only_id_reserved_but_cross_clip_reference_refused(self):
        k = args(CF)
        first = stage_catalog(empty_db(), empty_xml(), **k)
        k["clip"] = replace(CLIP, umid="BD" * 32)
        # XML and DB each reserve clip 1 without any media on disk.
        for old, xml in ((empty_db(), first.mediapro), (first.database, empty_xml())):
            with self.subTest(old_has_movie=old == first.database):
                out = stage_catalog(old, xml, **k)
                self.assertEqual(out.number, 2)
                self.assertTrue(out.report["existing_catalog_gaps"]["missing_resources"])
                self.assertEqual(out.report, verify_catalog(old, xml, out.database, out.mediapro, **k))
        mismatch = first.mediapro.replace(b"/C0001T01.JPG", b"/C0005T01.JPG")
        with self.assertRaisesRegex(ValueError, "cross-clip"):
            stage_catalog(empty_db(), mismatch, **k)

    def test_saved_sd_with_future_dated_entries_accepts_offline_rollback(self):
        old, xml, k = self.stored("snap_20261114T164015", SD)
        stamp = datetime.fromisoformat("2026-12-02T10:35:55+08:00")
        k["clip"] = replace(CLIP, created=stamp, modified=stamp)
        out = stage_catalog(old, xml, **k)
        self.assertEqual(out.report["dates"]["local_order"], "earlier")
        self.assertEqual(out.report["dates"]["prior_latest"],
                         dict(slot=53, created="2026-12-14T11:59:55+03:00"))
        self.assertEqual(len(inspect_db(out.database)["movies"]), 53)
        self.assertEqual(out.report, verify_catalog(old, xml, out.database, out.mediapro, **k))
