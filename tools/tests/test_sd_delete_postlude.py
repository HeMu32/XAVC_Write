"""Original post-delete date selection, including non-UTC and empty controls."""
from datetime import datetime
import hashlib
import json
from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from emulate_sd_delete_postlude import PostludeEngine
from sd_delete_model import delete_movie
from sony_db import fix_checksums
from stage_sd_catalog import packed_header_time, record_checksum, set_date
from test_sd_delete import fixture

ROOT = Path(__file__).resolve().parents[2]
FIRMWARE = ROOT / "firmware/m4-v602/usr/lib/libmpr.so"


def dated_fixture(first="2026-11-15T00:00:00+14:00",
                  second="2026-11-14T22:00:00-12:00"):
    raw = bytearray(fixture())
    for index, stamp in ((1, first), (2, second)):
        offset = 0x10000 + index * 160
        record = bytearray(raw[offset:offset + 160])
        set_date(record, 0x10, datetime.fromisoformat(stamp))
        set_date(record, 0x18, datetime.fromisoformat(stamp))
        record_checksum(record)
        raw[offset:offset + 160] = record
    fix_checksums(raw)
    return bytes(raw)


@unittest.skipUnless(FIRMWARE.is_file(), "Requires identified Sony firmware")
class OriginalPostludeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = PostludeEngine(FIRMWARE)

    def test_local_date_order_not_clip_number_or_utc(self):
        original = dated_fixture()
        result, details = self.engine.postlude(original)
        self.assertEqual([r["number"] for r in details["ordered_remaining_content"]], [42, 41])
        self.assertEqual(details["selected_last"]["record"], 1)
        self.assertEqual(details["header_after"]["timezone_minutes"], 840)
        expected = packed_header_time(datetime.fromisoformat("2026-11-15T00:00:00+14:00"))
        self.assertEqual(struct.unpack_from("<Q", result, 0x8010)[0], expected)
        self.assertTrue(details["original_executable_sections_unchanged"])
        self.assertTrue(details["header_8010_was_not_copied_from_observed_after_database"])
        self.assertEqual(original, dated_fixture())

    def test_deleting_selected_latest_reselects_other_content(self):
        original = dated_fixture()
        deleted, _ = delete_movie(original, 1, datetime.fromisoformat("2026-11-14T17:00:00+08:00"))
        result, details = self.engine.postlude(deleted)
        self.assertEqual(details["selected_last"]["record"], 2)
        expected = packed_header_time(datetime.fromisoformat("2026-11-14T22:00:00-12:00"))
        self.assertEqual(struct.unpack_from("<Q", result, 0x8010)[0], expected)

    def test_no_contents_writes_zero_header_instead_of_stale_date(self):
        raw = dated_fixture()
        stamp = datetime.fromisoformat("2026-11-14T17:00:00+08:00")
        raw, _ = delete_movie(raw, 1, stamp)
        raw, _ = delete_movie(raw, 2, stamp)
        raw = bytearray(raw)
        struct.pack_into("<Q", raw, 0x8010, packed_header_time(stamp))
        fix_checksums(raw)
        result, details = self.engine.postlude(bytes(raw))
        self.assertEqual(details["ordered_remaining_content"], [])
        self.assertIsNone(details["selected_last"])
        self.assertEqual(struct.unpack_from("<Q", result, 0x8010)[0], 0)
        self.assertTrue(details["original_executable_sections_unchanged"])

    def test_equal_local_dates_do_not_use_timezone_to_order(self):
        raw = dated_fixture("2026-11-15T00:00:00-12:00", "2026-11-15T00:00:00+14:00")
        _, details = self.engine.postlude(raw)
        self.assertEqual([r["number"] for r in details["ordered_remaining_content"]], [41, 42])
        self.assertEqual(details["selected_last"]["record"], 2)
        self.assertEqual(details["header_after"]["timezone_minutes"], 840)


class LifecycleEvidenceTests(unittest.TestCase):
    def test_saved_replay_closes_11_byte_difference_without_header_override(self):
        report = json.loads((ROOT / "analysis/0036-original-delete-postlude.json").read_text("utf-8"))
        self.assertTrue(report["passed"])
        self.assertEqual(len(report["steps"]), 6)
        self.assertEqual(report["reconstructed_after_sha256"],
                         "70dd01c37a957a4c144f2cd77a446751d3cde930a342939db6f1d7edc6f2f680")
        self.assertEqual(report["observed_after_sha256"], report["reconstructed_after_sha256"])
        self.assertEqual(report["remaining_database_differences"], [])
        self.assertFalse(report["card_access"])
        self.assertFalse(report["card_writes"])
        for step in report["steps"]:
            post = step["postlude"]
            self.assertEqual(post["selected_last"]["record"], 53)
            self.assertEqual(post["selected_last"]["number"], 6353)
            self.assertTrue(post["original_executable_sections_unchanged"])
            self.assertTrue(post["header_8010_was_not_copied_from_observed_after_database"])
            self.assertTrue(post["modeled_set_storage_not_modeled_selection_or_comparator"])
        self.assertTrue(report["runtime_onmem_flags_not_recovered_from_camera"])

    def test_static_exports_are_complete_original_symbols_not_decompiler_only(self):
        report = json.loads((ROOT / "analysis/0036-delete-lifecycle-evidence.json").read_text("utf-8"))
        self.assertTrue(report["passed"])
        self.assertEqual(len(report["exports"]), 15)
        for row in report["exports"]:
            self.assertTrue(row["complete_symbol_bytes_equal_original_elf"])
            self.assertEqual(row["symbol_size"], row["exported_instruction_bytes"])
            for prefix in ("assembly", "decompile"):
                self.assertEqual(hashlib.sha256((ROOT / row[prefix]).read_bytes()).hexdigest(),
                                 row[prefix + "_sha256"])
        self.assertEqual(hashlib.sha256((ROOT / report["native_replay"]).read_bytes()).hexdigest(),
                         report["native_replay_sha256"])
        self.assertEqual([r["call_elf_vma"] for r in report["edit_postlude_key_call_sites"]],
                         ["0xad3c4", "0xad3f8", "0xad400", "0xad410"])


if __name__ == "__main__":
    unittest.main()
