"""Deterministic local receipt schema, confinement and file evidence tests."""
import hashlib
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from xavcui import preview_manifest as review


class OfflineReviewTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        layout, clip = "PRIVATE/M4ROOT", "C1234"
        self.entries = []
        for idx, (action, target, name) in enumerate(review.planned_paths(layout, clip)):
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(f"file {idx}".encode("ascii"))
            before = None if action == "create" else {"size": 6, "sha256": "a"*64}
            self.entries.append(dict(action=action, target=target, local=name, before=before,
                                     after=review.fingerprint(self.root, name)))
        raw = review.review_bytes(layout=layout, clip=clip, preset_id="hd16_2997",
                                  snapshot={"basis":"saved", "name":"snap-test",
                                            "catalog_system_kind":"test",
                                            "evidence_sha256":dict.fromkeys(review.SNAPSHOT_KEYS, "b"*64)},
                                  entries=self.entries)
        self.path = self.root / review.REVIEW_PATH
        self.path.write_bytes(raw)
        self.original = raw
        self.sha256 = hashlib.sha256(raw).hexdigest()

    def test_reopens_all_five_without_the_source_snapshot(self):
        found = review.verify_review(self.root, self.sha256)
        self.assertEqual(found["entries"], self.entries)
        self.assertIs(found["card_write_authorized"], False)
        self.assertFalse((self.root / found["snapshot"]["name"]).exists())

    def test_same_size_substitutions_are_detected_for_all_roles(self):
        for row in self.entries:
            with self.subTest(local=row["local"]):
                path = self.root / row["local"]
                before = path.read_bytes()
                path.write_bytes(b"?" * len(before))
                try:
                    with self.assertRaisesRegex(ValueError, "Local artifact differs"):
                        review.verify_review(self.root, self.sha256)
                finally:
                    path.write_bytes(before)

    def test_original_manifest_digest_is_required(self):
        self.path.write_bytes(self.original + b" ")
        with self.assertRaisesRegex(ValueError, "fingerprint mismatch"):
            review.verify_review(self.root, self.sha256)

    @unittest.skipUnless(os.name == "nt", "Windows volume confinement")
    def test_non_ntfs_source_is_refused_before_opening_the_receipt(self):
        with patch("win32api.GetVolumeInformation", return_value=("exFAT",)), \
             patch.object(review, "read_local_artifact", side_effect=AssertionError):
            with self.assertRaisesRegex(ValueError, "local NTFS"):
                review.verify_review(self.root, self.sha256)

    def test_hardlinks_cannot_supply_the_receipt_or_payload(self):
        for path in (self.path, self.root / self.entries[0]["local"]):
            with self.subTest(path=path):
                alias = path.with_name("alias")
                os.link(path, alias)
                try:
                    with self.assertRaisesRegex(ValueError, "single-name"):
                        review.verify_review(self.root, self.sha256)
                finally:
                    alias.unlink()

    def test_schema_is_checked_before_any_local_artifact_read(self):
        def bad_local(m):
            m["entries"][0]["local"] = "../outside.MP4"
        def same_staged_path(m):
            m["entries"][1]["local"] = m["entries"][0]["local"]
        def unsafe_target(m):
            m["entries"][0]["target"] = "F:/PRIVATE/M4ROOT/CLIP/C1234.MXF"
        def bad_source(m):
            m["snapshot"]["name"] = "E:/would-be-card"
        for mutate in (bad_local, same_staged_path, unsafe_target, bad_source,
                       lambda m: m.update(card_write_authorized=True),
                       lambda m: m.update(camera_acceptance="approved"),
                       lambda m: m["snapshot"]["evidence_sha256"].pop("_snapshot.json"),
                       lambda m: m["entries"].reverse()):
            with self.subTest(mutate=mutate), patch.object(review, "fingerprint", side_effect=AssertionError):
                doc = json.loads(self.original)
                mutate(doc)
                raw = json.dumps(doc).encode("utf-8")
                self.path.write_bytes(raw)
                with self.assertRaises(ValueError):
                    review.verify_review(self.root, hashlib.sha256(raw).hexdigest())

    def test_duplicate_fields_cannot_select_the_last_value(self):
        raw = self.original.replace(b'"schema": 1', b'"schema": 2, "schema": 1')
        self.path.write_bytes(raw)
        with self.assertRaisesRegex(ValueError, "Duplicate key"):
            review.verify_review(self.root, hashlib.sha256(raw).hexdigest())

    def test_media_version_fence_rejects_same_size_replacement(self):
        item = self.entries[0]["local"]
        path = self.root / item
        expected = review.artifact_version(path)
        other = path.with_name("substitute.MP4")
        other.write_bytes(path.read_bytes())
        os.replace(other, path)
        with self.assertRaisesRegex(ValueError, "changed before receipt"):
            review.fingerprint(self.root, item, expected_version=expected)
