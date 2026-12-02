"""Offline controls for identifier availability, collision and name placement."""
import hashlib
import unittest

from identity_evidence import CHANNELS, compare_names, observe_placement


def sample(identifier, raw, *, scope=42, legacy=None, extended=None):
    python = {"status": "ok", "device": scope, "inode": identifier}
    return {
        "bytes": len(raw),
        "sha256": hashlib.sha256(raw).hexdigest(),
        "python_path": dict(python),
        "python_handle": dict(python),
        "legacy": {"status": "ok", "volume_serial": scope,
                   "file_index": f"{identifier if legacy is None else legacy:016x}"},
        "file_id_info": ({"status": "unavailable", "winerror": 87} if extended is None else
                         {"status": "ok", "volume_serial": scope, "file_id": f"{extended:032x}"}),
    }


def names(target, stage, backup):
    return {"target": target, "stage": stage, "backup": backup}


class IdentityEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.original = sample(10, b"original")
        self.stage = sample(11, b"incoming")
        self.before = names(self.original, self.stage, None)

    def test_all_three_labeled_payload_placements(self):
        for label, after in (
            ("unchanged", self.before),
            ("old_moved_aside", names(None, self.stage, self.original)),
            ("incoming_installed", names(self.stage, None, self.original)),
        ):
            with self.subTest(label=label):
                result = observe_placement(self.before, after)
                self.assertEqual(result["payload_layout"], label)
                self.assertEqual(result["by_channel"], dict.fromkeys(CHANNELS[:3], "consistent")
                                 | {"file_id_info": "unavailable"})
                self.assertEqual(result["preflight"]["api_errors"],
                                 {"left": {"file_id_info": 87}, "right": {"file_id_info": 87}})

    def test_replacement_shaped_bytes_do_not_prove_new_object_at_old_name(self):
        shape_only = names(sample(10, b"incoming"), None, sample(12, b"original"))
        result = observe_placement(self.before, shape_only)
        self.assertEqual(result["payload_layout"], "incoming_installed")
        self.assertEqual(result["by_channel"]["legacy"], "contradicts")
        self.assertTrue(result["role_pairs"]["target"]["same_bytes"])
        self.assertEqual(result["role_pairs"]["target"]["identities"]["legacy"], "different")
        self.assertEqual(result["by_channel"]["file_id_info"], "unavailable")

    def test_collision_is_reported_even_with_distinct_original_payloads(self):
        stage = sample(11, b"incoming", legacy=10)
        result = observe_placement(names(self.original, stage, None), names(stage, None, self.original))
        self.assertEqual(result["by_channel"]["legacy"], "source_collision")
        self.assertEqual(result["by_channel"]["python_path"], "consistent")
        self.assertFalse(result["preflight"]["same_bytes"])
        self.assertEqual(result["preflight"]["legacy_family"], ["agrees", "disagrees"])

    def test_equal_bytes_cannot_supply_an_identity(self):
        same_content = sample(11, b"original")
        before = names(self.original, same_content, None)
        result = observe_placement(before, names(self.original, None, same_content))
        self.assertEqual(result["payload_layout"], "incoming_installed")
        self.assertTrue(result["preflight"]["same_bytes"])
        self.assertEqual(result["by_channel"]["legacy"], "contradicts")
        missing = {**self.original,
                   **dict.fromkeys(CHANNELS[:2], {"status": "unavailable", "device": 42, "inode": 0}),
                   **dict.fromkeys(CHANNELS[2:], {"status": "unavailable", "winerror": 87})}
        result = observe_placement(names(missing, same_content, None), names(same_content, None, missing))
        self.assertEqual(result["by_channel"], dict.fromkeys(CHANNELS, "unavailable"))

    def test_name_reuse_and_reopen_with_different_scope_are_distinct(self):
        known_new = sample(14, b"original")
        compared = compare_names(self.original, known_new)
        self.assertTrue(compared["same_bytes"])
        self.assertEqual(compared["identities"]["legacy"], "different")
        other_scope = sample(10, b"original", scope=73)
        compared = compare_names(self.original, other_scope)
        self.assertTrue(compared["same_bytes"])
        self.assertEqual(compared["identities"]["legacy"], "different_scope")
        compared = compare_names(self.original, sample(14, b"original", legacy=10))
        self.assertEqual(compared["identities"]["legacy"], "match")
        self.assertEqual(compared["identities"]["python_handle"], "different")

    def test_both_native_interfaces_and_python_are_reported_independently(self):
        first = sample(10, b"original", extended=20)
        second = sample(10, b"original", extended=21)
        second["python_path"]["inode"] = 15
        result = compare_names(first, second)
        self.assertEqual(result["identities"],
                         {"python_path": "different", "python_handle": "match",
                          "legacy": "match", "file_id_info": "different"})
        self.assertEqual(result["python_agreement"], ["match", "different"])
        self.assertEqual(result["legacy_family"], ["agrees", "disagrees"])

    def test_unmodeled_layout_is_unknown_and_incomplete_report_is_invalid(self):
        after = names(self.stage, self.stage, None)
        result = observe_placement(self.before, after)
        self.assertEqual(result["payload_layout"], "unknown")
        observed = result["unmatched_comparisons"]
        self.assertEqual(set(observed), {"target", "stage"})
        self.assertFalse(observed["target"]["target"]["same_bytes"])
        self.assertEqual(observed["stage"]["stage"]["identities"]["legacy"], "match")
        self.assertEqual(observed["stage"]["stage"]["api_errors"]["right"], {"file_id_info": 87})
        with self.assertRaisesRegex(ValueError, "explicitly observe"):
            observe_placement(self.before, {"target": None})
        with self.assertRaisesRegex(ValueError, "backup absent"):
            observe_placement(after | {"backup": self.original}, after)
        for field, error in (("sha256", "fingerprint"), ("python_handle", "Missing or invalid identity")):
            incomplete = {k: v for k, v in self.original.items() if k != field}
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, error):
                compare_names(self.original, incomplete)

    def test_malformed_status_and_zero_identifiers_are_checked_individually(self):
        baseline = sample(10, b"original", extended=20)
        for channel, change, error in (
            ("legacy", {"volume_serial": True}, "Invalid ok identity"),
            ("legacy", {"file_index": "0"*16}, "Invalid ok identity"),
            ("file_id_info", {"file_id": "0"*32}, "Invalid ok identity"),
            ("python_path", {"device": 0}, "Invalid ok identity"),
            ("python_handle", {"inode": 0}, "Invalid ok identity"),
            ("file_id_info", {"winerror": 87}, "Unexpected identity fields"),
            ("legacy", {"status": "unavailable"}, "Invalid unavailable identity"),
        ):
            malformed = baseline | {channel: baseline[channel] | change}
            with self.subTest(channel=channel, change=change), self.assertRaisesRegex(ValueError, error):
                compare_names(baseline, malformed)
        for code in (0, -1, True, 1 << 32):
            malformed = baseline | {"file_id_info": {"status": "unavailable", "winerror": code}}
            with self.subTest(code=code), self.assertRaisesRegex(ValueError, "Invalid identity API error"):
                compare_names(baseline, malformed)

    def test_zero_fields_reported_unavailable_never_match_each_other(self):
        unavailable = self.original | {
            "legacy": {"status": "unavailable", "volume_serial": 42, "file_index": "0"*16},
            "file_id_info": {"status": "unavailable", "volume_serial": 0, "file_id": f"{99:032x}"},
        }
        result = compare_names(unavailable, unavailable)
        self.assertTrue(result["same_bytes"])
        self.assertEqual(result["identities"]["legacy"], "unavailable")
        self.assertEqual(result["identities"]["file_id_info"], "unavailable")
        self.assertEqual(result["legacy_family"], ["incomplete", "incomplete"])
