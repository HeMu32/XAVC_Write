"""Exercise the portable edition guard without accessing any card."""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from xavcui import backend, batch_commit, edition


class EditionTests(unittest.TestCase):
    def test_source_mode_needs_no_marker(self):
        with patch.object(sys, "frozen", False, create=True):
            self.assertTrue(edition.card_write_enabled())

    def test_frozen_write_requires_the_baked_in_edition(self):
        with patch.object(sys, "frozen", True, create=True):
            with patch.object(edition, "_FROZEN_CARD_WRITE", False):
                self.assertFalse(edition.card_write_enabled())
            with patch.object(edition, "_FROZEN_CARD_WRITE", True):
                self.assertTrue(edition.card_write_enabled())

    def test_preview_refuses_physical_mutations_before_resolving_paths(self):
        with patch.object(sys, "frozen", True, create=True), \
                patch.object(edition, "_FROZEN_CARD_WRITE", False), \
                patch.object(backend, "real_root") as job_path, \
                patch.object(batch_commit, "_card_scope") as card_path:
            for call in (
                lambda: backend.commit_prepared(None, None, None, None),
                lambda: batch_commit.commit_card(None, None, expected_volume=None, layout=None,
                                                clips=None, payloads=None, before=None),
                lambda: batch_commit.discard_failed_staging(None, None, None),
            ):
                with self.assertRaisesRegex(ValueError, "disabled in this preview"):
                    call()
            job_path.assert_not_called()
            card_path.assert_not_called()

    def test_preview_refuses_transfer_before_path_resolution_or_tool_lookup(self):
        with patch.object(sys, "frozen", True, create=True), \
                patch.object(edition, "_FROZEN_CARD_WRITE", False), \
                patch.object(backend, "real_root") as job_path, \
                patch.object(backend, "_confirmed_local") as local_path, \
                patch.object(backend, "tools") as tools:
            for call in (
                lambda: backend.prepare_transfer("clip.mov", "hd16_2997", None, "X:/",
                                                 destination="card"),
                lambda: backend.commit_transfer(None, None, "X:/", None),
            ):
                with self.assertRaisesRegex(ValueError, "disabled in this preview"):
                    call()
            job_path.assert_not_called()
            local_path.assert_not_called()
            tools.assert_not_called()
