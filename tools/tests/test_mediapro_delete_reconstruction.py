"""Indexed span/padding research model is separate from ordinary XML editing."""
from datetime import datetime
import hashlib
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from reconstruct_sd_mediapro_delete import indexed_layout, reconstruct

ROOT = Path(__file__).resolve().parents[2]
STAMP = datetime.fromisoformat("2026-11-14T16:39:03+08:00")


class IndexedDeletionTests(unittest.TestCase):
    def raw(self):
        return (b'<MediaProfile createdAt="2026-11-14T01:07:03+08:00"><Contents>'
                b'\n\t<Material uri="./CLIP/C0010.MP4"><Proxy uri="./SUB/C0010S03.MP4"/></Material>'
                b'\n\t<Material uri="./CLIP/C0011.MP4"/>'
                b'\n</Contents></MediaProfile>\r\n   ')

    def test_leading_whitespace_is_removed_and_padding_precedes_original_tail(self):
        raw = self.raw()
        layout = indexed_layout(raw)
        first = layout["materials"][0]
        self.assertEqual(raw[first["start"]:first["start"]+2], b"\n\t")
        result, details = reconstruct(raw, ["C0010"], STAMP)
        self.assertEqual(len(result), len(raw))
        self.assertNotIn(b"C0010", result)
        self.assertIn(b"<Contents>\n\t<Material", result)
        self.assertEqual(result[-details["removed_bytes"]-5:],
                         b" " * details["removed_bytes"] + b"\r\n   ")
        self.assertIn(b'createdAt="2026-11-14T16:39:03+08:00"', result)
        self.assertEqual(raw, self.raw())

    def test_sequential_and_combined_normal_span_removal_match(self):
        combined, _ = reconstruct(self.raw(), ["C0010", "C0011"], STAMP)
        once, _ = reconstruct(self.raw(), ["C0010"], STAMP)
        twice, _ = reconstruct(once, ["C0011"], STAMP)
        self.assertEqual(combined, twice)

    def test_ambiguous_targets_entities_and_unmodeled_metadata_are_rejected(self):
        for raw, clips in (
                (self.raw(), ["C0010", "C0010"]),
                (self.raw(), ["C0012"]),
                (self.raw().replace(b"C0011.MP4", b"C0010.MP4"), ["C0010"]),
                (b'<!DOCTYPE R [<!ENTITY e "x">]>' + self.raw(), ["C0010"]),
                (self.raw().replace(b"<Contents>", b"<Contents><Metadata/>"), ["C0010"])):
            with self.assertRaises(ValueError):
                reconstruct(raw, clips, STAMP)
        with self.assertRaises(ValueError):
            reconstruct(self.raw(), ["C0010"], STAMP.replace(tzinfo=None))

    def test_saved_snapshot_reconstruction_is_exact_not_xml_normalization(self):
        report = json.loads((ROOT / "analysis/0036-mediapro-reconstruction.json").read_text("utf-8"))
        self.assertTrue(report["passed"])
        self.assertEqual(report["mismatch_bytes"], 0)
        self.assertEqual(report["model"]["removed_bytes"], 2469)
        self.assertEqual(report["model"]["preserved_original_tail_hex"], "0d0a202020")
        self.assertEqual(report["model"]["physical_size_before_after"], [22528, 22528])
        self.assertEqual(report["reconstructed_sha256"], report["after_sha256"])
        self.assertFalse(report["card_access"])
        self.assertFalse(report["card_writes"])

    def test_independent_relocations_and_recovered_code_are_bound(self):
        report = json.loads((ROOT / "analysis/0036-delete-lifecycle-evidence-v2.json").read_text("utf-8"))
        self.assertTrue(report["passed"])
        self.assertEqual(len(report["mediapro_exports"]), 14)
        self.assertEqual(len(report["mediapro_virtual_targets"]), 11)
        for row in report["mediapro_exports"]:
            self.assertTrue(row["all_exported_instruction_bytes_equal_elf"])
            for prefix in ("assembly", "decompile"):
                self.assertEqual(hashlib.sha256((ROOT / row[prefix]).read_bytes()).hexdigest(),
                                 row[prefix + "_sha256"])
        self.assertTrue(all(r["matches"] for r in report["mediapro_virtual_targets"]))
        self.assertEqual(hashlib.sha256((ROOT / report["mediapro_reconstruction"]).read_bytes()).hexdigest(),
                         report["mediapro_reconstruction_sha256"])


if __name__ == "__main__":
    unittest.main()
