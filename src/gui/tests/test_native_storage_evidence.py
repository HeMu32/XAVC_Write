"""Validate the report adapter with non-native fixture evidence."""
import hashlib
import tempfile
import unittest
from pathlib import Path

from native_storage_evidence import CASES, ROLES, assess, parse, read_report


def file_row(case, phase, role, raw, identifier):
    line = ["file", case, phase, role]
    if raw is None:
        return line + ["absent"]
    return line + ["present", str(len(raw)), hashlib.sha256(raw).hexdigest(),
                   "1", "0", "13579bdf", f"{identifier:016x}", "0", "87", "0"*16, "0"*32]


def transcript(*, reopened=False, nonce="a"*32, raw_error="1177", reuse_id=13):
    phase = "reopened" if reopened else "after"
    volume = r"\\?\Volume{11111111-2222-3333-4444-555555555555}\XAVC-Probe-" + nonce
    rows = [["format", "xavc-synthetic-storage-probe-v2"],
            ["scope", "guest-exfat", "reopen-only" if reopened else "single-run", volume,
             "13579bdf", "512", "256", "00080000" if reopened else "00000002"]]
    for case in CASES:
        before = ((b"old", 10), (b"incoming", 11), (b"reserved", 12) if case == "occupied" else (None, 0))
        installed = case in ("same", "cross", "held_target")
        after = (before[1], (None, 0), before[0]) if installed else before
        snapshots = ((phase, after),) if reopened else (("before", before), (phase, after))
        for label, samples in snapshots:
            rows.extend(file_row(case, label, role, *sample) for role, sample in zip(ROLES, samples))
            for place in (("root", "incoming", "saved") if case in ("cross", "denied") else ("root",)):
                rows.append(["directory", case, label, place])
        if not reopened:
            if case == "occupied":
                rows.append(["replace_skipped", case, "backup_exists"])
            else:
                result = {"same": ("0", raw_error), "cross": ("1", "0"), "held_target": ("1", "0")}.get(case, ("0", "32"))
                rows.append(["replace", case, *result])
    if not reopened:
        rows.append(file_row("reuse", "before", "target", b"old", 10))
    rows.append(file_row("reuse", phase, "target", b"old", reuse_id))
    rows.append(file_row("reuse", phase, "former", b"old", 10))
    rows.extend((["observation_complete", "1"], ["write_authorized", "0"]))
    return "\n".join("\t".join(row) for row in rows) + "\n"


class NativeStorageEvidenceTests(unittest.TestCase):
    def test_native_error_does_not_imply_rollback(self):
        result = assess(parse(transcript()))
        case = result["cases"]["same"]
        self.assertEqual(case["native_call"], {"called": True, "return": 0, "error": 1177})
        self.assertEqual(case["evidence"]["payload_layout"], "incoming_installed")
        self.assertEqual(case["evidence"]["by_channel"], {
            "python_path": "unavailable", "python_handle": "unavailable",
            "legacy": "consistent", "file_id_info": "unavailable",
        })
        self.assertEqual(case["file_observations"]["after"]["target"]["raw_native"]["file_id_info"]["error"], 87)
        self.assertFalse(result["write_authorized"])
        self.assertEqual(result["name_reuse"]["target"]["identities"]["legacy"], "different")

    def test_reopen_keeps_volume_flag_and_does_not_attest_remount(self):
        result = assess(parse(transcript()), parse(transcript(reopened=True, reuse_id=101)))
        self.assertEqual(result["cases"]["same"]["reopened_evidence"]["payload_layout"], "incoming_installed")
        self.assertEqual(result["cases"]["same"]["directories"]["reopened"], {"root": []})
        self.assertEqual(result["cases"]["same"]["reopen_relative_to_after"]["stage"],
                         {"presence": "unchanged_absent"})
        reuse = result["reopened_name_reuse_relative_to_after"]["target"]
        self.assertTrue(reuse["same_bytes"])
        self.assertEqual(reuse["identities"]["legacy"], "different")
        raw = result["name_reuse_observations"]["reopened"]["target"]["raw_native"]
        self.assertEqual(raw["file_id_info"]["error"], 87)
        self.assertFalse(result["volume_read_only"])
        self.assertTrue(result["reopened_volume_read_only"])
        self.assertFalse(result["remount_attested"])
        with self.assertRaisesRegex(ValueError, "Incompatible reopen scope"):
            assess(parse(transcript()), parse(transcript(reopened=True, nonce="b"*32)))

    def test_invalid_or_missing_rows_refuse_interpretation(self):
        good = transcript()
        for broken in (good.replace("write_authorized\t0", "write_authorized\t1"),
                       good.replace("observation_complete\t1", "observation_complete\t0"),
                       good.replace("directory\tsame\tafter\troot\n", ""),
                       good.replace("\t512\t256\t", "\t512\t1\t"),
                       good.replace("\t00000002\n", "\t00080002\n"),
                       transcript(raw_error="0")):
            with self.subTest(broken=broken[-250:]), self.assertRaises(ValueError):
                parse(broken)

    def test_powershell_utf16_record_can_be_read(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "observation.tsv"
            path.write_bytes(transcript().encode("utf-16"))
            self.assertEqual(read_report(path)["cluster_bytes"], 131072)
