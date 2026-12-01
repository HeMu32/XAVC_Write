"""Persisted deletion invariants and permissive enumeration are separate."""
import csv
from datetime import datetime, timezone
import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from list_sd_clips import enumerate_clips, loose_database, uri_path
from plan_sd_delete import selected_assets
from sd_delete_model import delete_movie, remove_material
from sony_db import checksum, fix_checksums, inventory

STAMP = datetime(2026, 11, 14, tzinfo=timezone.utc)
ROOT = Path(__file__).resolve().parents[2]


def fixture():
    data = bytearray(0x10000 + 8 * 160)
    struct.pack_into("<II", data, 0x30, 160, 158)
    struct.pack_into("<I", data, 0x44, 8)
    struct.pack_into("<3I", data, 0x7c80, 2, 0, 2)
    data[0x4000] = 0b1110
    for index in (1, 2):
        offset = 0x10000 + index * 160
        data[offset + 7] = 2
        data[offset + 6] = 0x14
        struct.pack_into("<H", data, offset + 14, (40 + index) << 2)
        struct.pack_into("<H", data, offset + 0x5a, 3)
        data[offset + 0x5d] = (index - 1) << 4
    array = 0x10000 + 3 * 160
    data[array:array + 12] = struct.pack("<IBBHI", 3, 2, 32, 3, 2)
    data[array + 12:array + 76] = bytes(range(64))
    for index in (1, 2, 3):
        offset = 0x10000 + index * 160
        struct.pack_into("<H", data, offset + 158,
                         checksum(bytes(data[offset:offset + 158]), 0xfff1))
    fix_checksums(data)
    return bytes(data)


class DeleteModelTests(unittest.TestCase):
    def test_shared_array_only_loses_a_reference_not_its_slot(self):
        data = fixture()
        result, details = delete_movie(data, 1, STAMP)
        offset = 0x10000 + 3 * 160
        self.assertEqual(struct.unpack_from("<I", result, offset + 8)[0], 1)
        self.assertEqual(result[offset + 6:offset + 8], data[offset + 6:offset + 8])
        self.assertEqual(result[offset + 12:offset + 158], data[offset + 12:offset + 158])
        self.assertEqual(details["deactivated_record_indices"], [1])
        self.assertEqual(result[0x7c40:0x7c80], data[0x7c40:0x7c80])
        self.assertEqual(struct.unpack_from("<3I", result, 0x7c80), (1, 0, 1))
        self.assertEqual({r["index"] for r in inventory(result)}, {2, 3})

    def test_last_owner_erases_entire_array_and_movie(self):
        one, _ = delete_movie(fixture(), 1, STAMP)
        result, details = delete_movie(one, 2, STAMP)
        self.assertEqual(details["deactivated_record_indices"], [2, 3])
        self.assertEqual(result[0x10000 + 3 * 160:0x10000 + 4 * 160], bytes(160))
        self.assertEqual(inventory(result), [])
        self.assertEqual(struct.unpack_from("<3I", result, 0x7c80), (0, 0, 0))
        with self.assertRaises(ValueError):
            delete_movie(result, 2, STAMP)

    def test_invalid_target_and_checksums_cannot_mutate(self):
        data = fixture()
        with self.assertRaises(ValueError):
            delete_movie(data, 3, STAMP)
        damaged = bytearray(data)
        damaged[0x10000 + 160 + 20] ^= 1
        with self.assertRaises(ValueError):
            delete_movie(bytes(damaged), 1, STAMP)
        with self.assertRaises(ValueError):
            delete_movie(data, 1, STAMP.replace(tzinfo=None))

    def test_inconsistent_live_refcount_is_not_silently_repaired(self):
        data = bytearray(fixture())
        offset = 0x10000 + 3 * 160
        struct.pack_into("<I", data, offset + 8, 3)
        struct.pack_into("<H", data, offset + 158,
                         checksum(bytes(data[offset:offset + 158]), 0xfff1))
        with self.assertRaises(ValueError):
            delete_movie(bytes(data), 1, STAMP)

    def test_material_removal_preserves_unrelated_xml_bytes(self):
        target = b'<Material uri="./CLIP/C0010.MP4" note="a > b"><Proxy uri="./SUB/C0010S03.MP4"/></Material>'
        other = b'<Material uri="./CLIP/C0011.MP4" note="keep" />'
        raw = b"<Contents>\r\n\t" + target + b"\r\n\t" + other + b"\r\n</Contents>"
        result, info = remove_material(raw, "C0010")
        self.assertEqual(result, raw.replace(target, b""))
        self.assertTrue(info["all_other_bytes_preserved"])

    def test_self_closed_target_does_not_consume_parent_close(self):
        raw = b'<Contents><Material uri="./CLIP/C0010.MP4"/></Contents>'
        self.assertEqual(remove_material(raw, "C0010")[0], b"<Contents></Contents>")

    def test_ambiguous_materials_entities_and_wildcards_are_rejected(self):
        with self.assertRaises(ValueError):
            remove_material(b'<R><Material uri="./CLIP/C0010.MP4"/><Material uri="./CLIP/C0010.MP4"/></R>',
                            "C0010")
        with self.assertRaises(ValueError):
            remove_material(b'<!DOCTYPE R [<!ENTITY e "x">]><R/>', "C0010")
        with self.assertRaises(ValueError):
            remove_material(b"<R/>", "C*")


class ListingTests(unittest.TestCase):
    def root(self, folder):
        root = Path(folder)
        (root / "PRIVATE/M4ROOT/CLIP").mkdir(parents=True)
        return root

    def test_malformed_media_is_kept_without_catalogs(self):
        with tempfile.TemporaryDirectory() as folder:
            root = self.root(folder)
            (root / "PRIVATE/M4ROOT/CLIP/C0010.MP4").write_bytes(b"broken")
            report = enumerate_clips(root, inspect=True)
            self.assertEqual(report["clip_count"], 1)
            row, = report["clips"]
            self.assertEqual(row["clip"], "C0010")
            self.assertIn("NO_ACTIVE_DATABASE_MOVIE_RECORD", row["listing_risks"])
            self.assertFalse(row["media_inspection"]["narrow_parser_completed"])
            self.assertEqual(row["camera_playback"], "NOT_DETERMINED")

    def test_database_bad_checksum_does_not_hide_movie_records(self):
        data = bytearray(fixture())
        data[0x10000 + 160 + 20] ^= 1
        records, _ = loose_database(data)
        self.assertIn(1, records)
        self.assertFalse(records[1]["checksum_valid"])

    def test_union_keeps_database_only_and_mediapro_only_entries(self):
        with tempfile.TemporaryDirectory() as folder:
            root = self.root(folder)
            (root / "PRIVATE/DATABASE").mkdir()
            (root / "PRIVATE/DATABASE/DATABASE.BIN").write_bytes(fixture())
            (root / "PRIVATE/M4ROOT/CLIP/C0010.MP4").write_bytes(b"media")
            (root / "PRIVATE/M4ROOT/MEDIAPRO.XML").write_bytes(
                b'<R><Material uri="./CLIP/C0050.MP4" /></R>')
            rows = {r["clip"]: r for r in enumerate_clips(root)["clips"]}
            self.assertEqual(set(rows), {"C0010", "C0041", "C0042", "C0050"})
            self.assertEqual(rows["C0041"]["sources"], ["database"])
            self.assertEqual(rows["C0050"]["sources"], ["mediapro"])

    def test_nonstandard_main_path_is_one_entry_even_if_xml_also_mentions_it(self):
        with tempfile.TemporaryDirectory() as folder:
            root = self.root(folder)
            (root / "PRIVATE/M4ROOT/CLIP/custom.MP4").write_bytes(b"media")
            (root / "PRIVATE/M4ROOT/MEDIAPRO.XML").write_bytes(
                b'<R><Material uri="./CLIP/custom.MP4"/></R>')
            report = enumerate_clips(root)
            self.assertEqual(report["clip_count"], 1)
            self.assertEqual(set(report["clips"][0]["sources"]), {"files", "mediapro"})

    def test_partial_xml_preserves_discovered_material_and_file_candidates(self):
        with tempfile.TemporaryDirectory() as folder:
            root = self.root(folder)
            (root / "PRIVATE/M4ROOT/CLIP/C0020.MP4").write_bytes(b"media")
            (root / "PRIVATE/M4ROOT/MEDIAPRO.XML").write_bytes(
                b'<R><Material uri="./CLIP/C0010.MP4">')
            report = enumerate_clips(root)
            self.assertEqual({r["clip"] for r in report["clips"]}, {"C0010", "C0020"})
            self.assertTrue(any("MEDIAPRO_PARTIAL" in error for error in report["global_diagnostics"]))

    def test_snapshot_inventory_is_not_reported_as_missing_physical_media(self):
        with tempfile.TemporaryDirectory() as folder:
            root = self.root(folder)
            (root / "_snapshot.json").write_text("{}")
            for filename, names in (("_metadata_manifest.csv", []),
                                    ("_skipped_media_manifest.csv", ["PRIVATE/M4ROOT/CLIP/C0010.MP4"])):
                with (root / filename).open("w", newline="") as stream:
                    writer = csv.DictWriter(stream, fieldnames=["relative_path", "size", "last_write_time_ns"])
                    writer.writeheader()
                    for name in names:
                        writer.writerow({"relative_path": name, "size": 100, "last_write_time_ns": 1})
            row, = enumerate_clips(root)["clips"]
            self.assertNotIn("MAIN_MEDIA_MISSING_OR_UNRESOLVED", row["listing_risks"])
            self.assertEqual(row["assets"][0]["presence_basis"], "SAVED_CAPTURE_NOT_CURRENT_CARD")

    def test_unsafe_uri_is_visible_but_never_resolved_for_io(self):
        for name in ("../file.MP4", "https://example.test/file.MP4", "./CLIP/%2e%2e/secret"):
            with self.assertRaises(ValueError):
                uri_path(name)

    def test_proxy_is_related_to_main_not_a_second_clip(self):
        with tempfile.TemporaryDirectory() as folder:
            root = self.root(folder)
            (root / "PRIVATE/M4ROOT/SUB").mkdir()
            (root / "PRIVATE/M4ROOT/CLIP/C0010.MP4").write_bytes(b"main")
            (root / "PRIVATE/M4ROOT/SUB/C0010S03.MP4").write_bytes(b"proxy")
            self.assertEqual(enumerate_clips(root)["clip_count"], 1)

    def test_mutation_planner_refuses_duplicate_records_even_though_listing_keeps_them(self):
        report = {"clips": [{"clip": "C0010", "database_records": [{}, {}],
                             "materials": [{}], "listing_risks": [], "assets": []}]}
        with self.assertRaises(ValueError):
            selected_assets(report, "C0010")

    def test_playback_rejection_does_not_disqualify_a_consistent_cleanup_target(self):
        row = {"clip": "C0010", "database_records": [{}], "materials": [{"status": "none"}],
               "listing_risks": [], "repair_rebuild_risks": ["bad_codec_name"],
               "playback_risks": ["reader_rejected"],
               "assets": [{"path": "PRIVATE/M4ROOT/CLIP/C0010.MP4",
                           "captured_or_present": True}]}
        selected, assets = selected_assets({"clips": [row]}, "C0010")
        self.assertEqual(selected, row)
        self.assertEqual(len(assets), 1)

    def test_bad_header_checksum_still_yields_bounded_movie_candidates(self):
        data = bytearray(fixture())
        data[0x7ffc] ^= 1
        records, warnings = loose_database(data)
        self.assertIn("DATABASE_HEADER_CHECKSUM_INVALID", warnings)
        self.assertEqual({r["clip_number"] for r in records.values()
                          if r["type"] == 0}, {41, 42})


class DeleteEvidenceTests(unittest.TestCase):
    def test_saved_original_delete_matrix_and_controls_are_not_camera_tests(self):
        report = json.loads((ROOT / "analysis/0034-original-delete-v2.json").read_text("utf-8"))
        self.assertTrue(report["passed"])
        self.assertFalse(report["card_access"])
        self.assertFalse(report["card_writes"])
        self.assertEqual(len(report["cases"]), 8)
        self.assertEqual(len(report["shared_array_sequence"]), 4)
        self.assertEqual(len(report["negative_controls"]), 3)
        for row in report["cases"] + report["shared_array_sequence"]:
            self.assertTrue(row["host_model_entire_database_equals_original_delete"])
            self.assertTrue(row["original_executable_sections_unchanged"])
        for row in report["negative_controls"]:
            self.assertEqual(row["return_u32"], row["expected_status"])
            self.assertTrue(row["entire_database_unchanged"])

    @unittest.skipUnless((ROOT / "firmware/m4-v602/usr/lib/libmpr.so").is_file(),
                         "Requires identified local firmware")
    def test_original_delete_matches_model_on_synthetic_shared_array(self):
        from emulate_sidb_delete import DeleteEngine
        engine = DeleteEngine(ROOT / "firmware/m4-v602/usr/lib/libmpr.so")
        data = fixture()
        for index in (1, 2):
            expected, _ = delete_movie(data, index, STAMP)
            actual, result = engine.delete(data, index, STAMP)
            self.assertEqual(result["return_u32"], 0)
            self.assertEqual(actual, expected)
            data = actual

    def test_sandbox_tool_refuses_sources_outside_workspace(self):
        from exercise_sd_delete import exercise
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            with self.assertRaises(ValueError):
                exercise(root / "plan", root / "assets", root / "copy")
            self.assertFalse((root / "copy").exists())


if __name__ == "__main__":
    unittest.main()
