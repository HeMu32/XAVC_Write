"""Regression of snapshot-only deletion comparisons and exposed exceptions."""
import copy
import hashlib
import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from observe_sd_delete import bind_read_evidence, database_comparison, xml_comparison
from sony_db import fix_checksums

ROOT = Path(__file__).resolve().parents[2]


class DeleteObservationTests(unittest.TestCase):
    def database(self):
        raw = bytearray(0x10000)
        fix_checksums(raw)
        return bytes(raw)

    def test_named_header_difference_is_exposed_not_claimed_exact(self):
        old = self.database()
        new = bytearray(old)
        struct.pack_into("<Q", new, 0x8010, 0x667ec72fbdc00)
        fix_checksums(new)
        report = database_comparison(old, bytes(new))
        self.assertFalse(report["raw_entire_database_equal"])
        self.assertTrue(report["equal_after_observed_8010_and_recomputed_checksums"])
        self.assertGreater(report["raw_mismatch_bytes"], 0)
        self.assertEqual(report["remaining_mismatch_ranges"], [])
        self.assertFalse(report["adjusted_bytes_written_to_card_or_snapshot"])
        self.assertEqual(old, self.database())

    def test_other_header_changes_cannot_hide_under_named_exception(self):
        old = self.database()
        new = bytearray(old)
        new[0x8010] = 1
        new[0x8020] = 1
        fix_checksums(new)
        report = database_comparison(old, bytes(new))
        self.assertFalse(report["equal_after_observed_8010_and_recomputed_checksums"])
        self.assertTrue(any(r["start"] == 0x8020 for r in report["remaining_mismatch_ranges"]))

    def test_different_database_lengths_are_rejected(self):
        with self.assertRaises(ValueError):
            database_comparison(self.database(), self.database() + b"\0")

    def xml(self, note="keep", text=""):
        return (f'<MediaProfile createdAt="old"><Contents>\n'
                f'<Material uri="./CLIP/C0010.MP4"><Proxy uri="./SUB/C0010S03.MP4"/></Material>\n'
                f'<Material uri="./CLIP/C0011.MP4" note="{note}">{text}</Material>\n'
                f'</Contents></MediaProfile>\r\n   ').encode()

    def test_root_time_blank_lines_and_padding_do_not_imply_exact_xml(self):
        old = self.xml()
        new = (b'<MediaProfile createdAt="new"><Contents>\n'
               b'<Material uri="./CLIP/C0011.MP4" note="keep"></Material>\n'
               b'</Contents></MediaProfile>' + b" " * 2048)
        report = xml_comparison(old, new, ["C0010"])
        self.assertFalse(report["raw_equals_span_removal"])
        self.assertFalse(report["equals_after_only_root_createdAt"])
        self.assertTrue(report["equals_after_root_createdAt_and_ignoring_blank_lines"])
        self.assertTrue(report["all_remaining_xml_semantics_except_root_createdAt_match"])
        self.assertEqual(report["after_trailing_whitespace_bytes"], 2048)

    def test_unrelated_xml_attribute_or_text_change_remains_visible(self):
        for new in (self.xml(note="changed"), self.xml(text="changed")):
            report = xml_comparison(self.xml(), new, [])
            self.assertFalse(report["all_remaining_xml_semantics_except_root_createdAt_match"])

    def test_ambiguous_removal_is_not_tolerated(self):
        with self.assertRaises(ValueError):
            xml_comparison(self.xml().replace(b"C0011.MP4", b"C0010.MP4"), self.xml(), ["C0010"])

    def test_camera_evidence_reports_raw_difference_and_inherited_photo_statuses(self):
        path = ROOT / "analysis/0035-camera-delete-observations-v3.json"
        if not path.is_file():
            self.skipTest("Saved local camera observation not yet generated")
        report = json.loads(path.read_text("utf-8"))
        self.assertTrue(report["passed"])
        self.assertFalse(report["card_access"])
        self.assertFalse(report["card_writes"])
        self.assertEqual(report["removed_clips_inferred_from_snapshots"],
                         ["C6352", "C6511", "C6514", "C6517", "C6519", "C6522"])
        self.assertEqual(report["movie_counts"], [58, 52])
        self.assertEqual(report["active_record_counts"], [126, 120])
        db = report["database_model_comparison"]
        self.assertFalse(db["raw_entire_database_equal"])
        self.assertEqual(db["raw_mismatch_bytes"], 11)
        self.assertTrue(db["equal_after_observed_8010_and_recomputed_checksums"])
        self.assertEqual(len(report["remaining_nested_nonzero_statuses"]), 8)
        for row in report["remaining_nested_nonzero_statuses"]:
            self.assertEqual(row["content_type"], 1)
            self.assertTrue(row["before_and_after_returns_identical"])
            self.assertTrue(all(r["return_u32"] == 0x406 for r in row["nonzero_reads"]))
        self.assertEqual(report["actual_camera_deletion_order_or_batch_mode"], "NOT_REPORTED")
        self.assertEqual(report["camera_remaining_listing_or_playback"],
                         "NOT_TESTED_THIS_OBSERVATION")
        self.assertEqual([r["reference_count_before_after"] for r in report["changed_shared_arrays"]],
                         [[31, 30], [4, 2], [4, 2]])
        self.assertTrue(all(r["slot_bitmap_unchanged"] and r["slot_payloads_unchanged"]
                            for r in report["changed_shared_arrays"]))
        reads = report["independent_read_evidence"]
        self.assertEqual(reads["profile_query_count"], 52)
        self.assertEqual(reads["media_count_hashed"], 142)
        self.assertEqual(len(reads["historical_hash_comparisons"]), 137)
        self.assertEqual(len(reads["media_without_historical_hash"]), 5)
        for row in reads["sources"]:
            self.assertEqual(hashlib.sha256(Path(row["path"]).read_bytes()).hexdigest(),
                             row["sha256"])

    def test_wrong_profile_hash_or_media_manifest_binding_is_rejected(self):
        path = ROOT / "analysis/0035-camera-delete-observations-v3.json"
        if not path.is_file():
            self.skipTest("Saved local camera observation not yet generated")
        report = json.loads(path.read_text("utf-8"))
        after = Path(report["after"])
        profile_path = ROOT / "analysis/0035-post-camera-delete-mediapro.json"
        hashes_path = ROOT / "analysis/0035-post-camera-delete-media-hashes.json"
        with tempfile.TemporaryDirectory() as folder:
            profile = json.loads(profile_path.read_text("utf-8"))
            profile["profile_sha256"] = "0" * 64
            wrong_profile = Path(folder) / "profile.json"
            wrong_profile.write_text(json.dumps(profile), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Profile reader"):
                bind_read_evidence(copy.deepcopy(report), after, wrong_profile, hashes_path, [])
            hashes = json.loads(hashes_path.read_text("utf-8"))
            hashes["snapshot_media_manifest_sha256"] = "0" * 64
            wrong_hashes = Path(folder) / "hashes.json"
            wrong_hashes.write_text(json.dumps(hashes), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Media hashes"):
                bind_read_evidence(copy.deepcopy(report), after, profile_path, wrong_hashes, [])

    def test_later_user_feedback_preserves_original_unknown_state(self):
        feedback = json.loads(
            (ROOT / "analysis/0035-camera-delete-user-feedback.json").read_text("utf-8"))
        binding = feedback["binding"]
        raw = (ROOT / binding["observation_report"]).read_bytes()
        self.assertEqual(hashlib.sha256(raw).hexdigest(), binding["observation_report_sha256"])
        original = json.loads(raw)
        self.assertEqual(original["actual_camera_deletion_order_or_batch_mode"], "NOT_REPORTED")
        self.assertEqual(original["other_camera_operations_between_snapshots"], "NOT_REPORTED")
        operation = feedback["operation_feedback"]
        self.assertEqual(operation["deletion_mode"], "ONE_CLIP_AT_A_TIME")
        self.assertIs(operation["batch_deletion"], False)
        self.assertIs(operation["explicit_repair_image_database_executed"], False)
        self.assertIsNone(operation["actual_clip_deletion_order"])
        self.assertIsNone(operation["individual_deletion_times"])
        self.assertEqual(operation["other_camera_operations"], "NOT_REPORTED")
        interpretation = feedback["interpretation"]
        self.assertFalse(interpretation["automatic_internal_consistency_or_load_paths_excluded"])
        self.assertEqual(interpretation["specific_internal_caller_for_header_8010_change"],
                         "NOT_ESTABLISHED")
        self.assertFalse(feedback["card_access_this_recording_turn"])
        self.assertFalse(feedback["card_writes_this_recording_turn"])
        self.assertFalse(feedback["historical_observation_reports_rewritten"])


if __name__ == "__main__":
    unittest.main()
