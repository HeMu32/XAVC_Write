"""End-to-end transfer controls confined to fresh disposable directories."""
import errno
import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from test_catalog_stage import CF, DB, SD, args, assets, empty_db, empty_xml, headers, record, support
from test_encode_local import FF, FP, fixture
from xavcui import backend, browser, encode, transfer
from xavcui.catalog_stage import stage_catalog
from xavcui.paths import volume_id
from xavcui.sidb import inspect_db


class TransferTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.assertNotIn(self.home.drive.casefold(), ("f:", "g:"))
        self.jobs = self.home / "jobs"
        self.journal = self.home / "journal"
        self.dest = self.home / "disposable-card"
        self.selected = self.home / "selected-temp"
        for path in (self.jobs, self.journal, self.dest, self.selected):
            path.mkdir()
        mount = volume_id(self.dest)
        storage = Path(mount[0]).joinpath(*self.dest.parts[1:]) if os.name == "nt" else self.dest
        self.card = transfer.CardTarget(self.dest, (*mount[:-1], mount[-1] + 1), storage)
        for obj, meth, kw in (
            (transfer.CardTarget, "check", {"return_value": None}),
            (transfer.CardTarget, "open", {"return_value": self.card}),
            (backend, "_confirmed_local", {"return_value": self.jobs}),
            (backend, "write_journal_dir", {"return_value": self.journal}),
            (backend, "tools", {"return_value": (FF, FP)}),
        ):
            fake = patch.object(obj, meth, **kw)
            fake.start()
            self.addCleanup(fake.stop)
        self.source = self.home / "source.mov"

    def catalogs(self, root):
        k = args(root)
        for directory in k["directories"]:
            (self.dest / directory).mkdir(parents=True, exist_ok=True)
        self.db, self.xml = empty_db(), empty_xml()
        (self.dest / DB).write_bytes(self.db)
        (self.dest / root / "MEDIAPRO.XML").write_bytes(self.xml)
        (self.dest / root / "CLIP/C0001.MXF").write_bytes(b"not a media input")

    def prepare(self, root, direct, *, profile="hd16_2997", speed="slow", frames=6, detailed=False):
        self.catalogs(root)
        fixture(self.source, frames=frames)
        with patch.object(transfer, "_read_catalog", side_effect=AssertionError("read before encoding")), \
                patch.object(backend, "scan_card", side_effect=AssertionError("snapshot before encoding")):
            result = backend.prepare_transfer(self.source, profile, None, self.dest, detailed,
                                              x264_preset=speed,
                                              destination="card" if direct else "temp",
                                              temp_dir=None if direct else self.selected)
        self.assertEqual(result["status"], "transfer_ready", result["issues"])
        self.assertFalse(list(self.journal.iterdir()))
        self.assertFalse((self.dest / root / "CLIP/C0000.MP4").exists())
        self.assertEqual((self.dest / DB).read_bytes(), self.db)
        return result

    def commit(self, prepared):
        return backend.commit_transfer(prepared["job_dir"], prepared["offline_review"]["sha256"],
                                       self.dest, self.card.mount)

    def test_space_preflight_identifies_actual_encode_destination(self):
        self.catalogs(CF)
        fixture(self.source)
        for direct, expected in ((True, "the target card"), (False, "the local workspace")):
            with self.subTest(direct=direct), \
                    patch.object(encode.shutil, "disk_usage") as usage, \
                    patch.object(transfer, "_read_catalog") as reads:
                usage.return_value.free = 0
                result = backend.prepare_transfer(self.source, "hd16_2997", None, self.dest,
                                                  destination="card" if direct else "temp",
                                                  temp_dir=None if direct else self.selected)
                self.assertEqual(result["status"], "failed")
                self.assertIn(expected, result["issues"][0])
                self.assertNotIn("asset_dir", result)
                reads.assert_not_called()
                self.assertEqual((self.dest / DB).read_bytes(), self.db)
                self.assertEqual((self.dest / CF / "MEDIAPRO.XML").read_bytes(), self.xml)
                self.assertFalse(list(self.journal.iterdir()))
                self.assertFalse(list(self.dest.glob(transfer.STAGE_PREFIX + "*")))
                self.assertFalse(list(self.selected.iterdir()))

    def test_temp_copy_uses_late_allocation_and_backups_follow_publication(self):
        result = self.prepare(SD, False, profile=backend.custom_preset_id(1080, 30000, 35),
                              speed="fast", frames=39)
        self.assertEqual(Path(result["asset_dir"]).parent, self.selected)
        self.assertEqual(result["issues"], [])
        self.assertLessEqual(result["input_video_sample"]["frames_sampled"], 32)
        self.assertEqual(result["media"]["decoder_video_frames"], 39)
        (self.dest / SD / "CLIP/C0002M01.XML").write_bytes(b"late occupied number")
        final = self.commit(result)
        self.assertEqual((final["status"], final["clip"]), ("verified", "C0003"), final)
        rows = [json.loads(line) for line in Path(final["journal"]).read_text().splitlines()]
        self.assertEqual(final["committed_files"], [str(self.dest / name) for name in assets(SD, 3)])
        self.assertNotIn("catalog", final)
        self.assertNotIn("catalog_report", final)
        self.assertFalse(list(self.journal.glob("*-catalog.json")))
        self.assertEqual(final["catalog_backups"],
                         {row["target"]: row["path"] for row in rows if row["event"] == "backup"})
        self.assertEqual(list(final["catalog_backups"]), [DB, SD + "/MEDIAPRO.XML"])
        for backup, data in zip(final["catalog_backups"].values(), (self.db, self.xml)):
            path = Path(backup)
            self.assertEqual((path.parent, path.suffix), (self.journal, ".old"))
            self.assertEqual(path.read_bytes(), data)
        phases = [row["event"] for row in rows]
        self.assertLess(phases.index("catalog-read"), phases.index("place"))
        self.assertGreater(phases.index("backup"), max(i for i, phase in enumerate(phases) if phase == "placed"))
        self.assertGreater(phases.index("replace"), max(i for i, phase in enumerate(phases) if phase == "backed-up"))
        self.assertEqual(phases[-1], "complete")
        self.assertEqual([row["target"] for row in rows if row["event"] == "replace"],
                         [DB, SD + "/MEDIAPRO.XML"])
        self.assertEqual((self.dest / SD / "CLIP/C0001.MXF").read_bytes(), b"not a media input")
        self.assertEqual(inspect_db((self.dest/DB).read_bytes())["movies"][0]["number"], 3)
        self.assertTrue((Path(result["asset_dir"]) / "C0000.MP4").is_file())

    @unittest.skipUnless(os.name == "nt", "Windows volume GUID staging")
    def test_direct_encode_renames_bound_stage_without_copying_video(self):
        result = self.prepare(CF, True, detailed=True)
        direct = Path(result["asset_dir"])
        self.assertEqual(direct.parent, self.card.storage)
        mp4 = (direct / "C0000.MP4").read_bytes()
        old_file = self.dest / CF / "CLIP/C0019.MP4"
        old_file.write_bytes(b"existing file without an entry")
        original_copy = transfer._copy_new

        def catalogs_only(source, *a, **kw):
            self.assertNotEqual(source.suffix.casefold(), ".mp4")
            return original_copy(source, *a, **kw)

        with patch.object(transfer, "_copy_new", side_effect=catalogs_only):
            final = self.commit(result)
        self.assertEqual((final["status"], final["clip"]), ("verified", "C0002"), final)
        self.assertEqual(final["committed_files"], [str(self.dest / name) for name in assets(CF, 2)])
        self.assertEqual(list(final["catalog_backups"]), [DB, CF + "/MEDIAPRO.XML"])
        self.assertIs(final["catalog"]["offline_only"], False)
        self.assertEqual(final["catalog"]["after_sha256"], [
            hashlib.sha256((self.dest / name).read_bytes()).hexdigest()
            for name in (DB, CF + "/MEDIAPRO.XML")
        ])
        journal, report = Path(final["journal"]), Path(final["catalog_report"])
        self.assertEqual(report, journal.with_name(journal.stem + "-catalog.json"))
        self.assertNotIn("catalog_report_error", final)
        saved = json.loads(report.read_bytes())
        self.assertEqual((saved["status"], saved["clip"], saved["layout"]), ("verified", "C0002", CF))
        self.assertEqual(saved["verification_scope"], "same_mount_host_readback")
        self.assertEqual(saved["camera_playback"], "untested")
        self.assertEqual(saved["volume"], list(self.card.mount))
        self.assertEqual(saved["committed_files"], final["committed_files"])
        self.assertEqual(saved["catalog_order"], [DB, CF + "/MEDIAPRO.XML"])
        self.assertEqual(saved["catalog_backups"], final["catalog_backups"])
        self.assertEqual(saved["catalog"], final["catalog"])
        self.assertEqual(saved["catalog"]["existing_catalog_gaps"]["without_xml"], [
            f"{CF}/CLIP/C0019.MP4",
        ])
        self.assertEqual(old_file.read_bytes(), b"existing file without an entry")
        self.assertEqual((self.dest / CF / "CLIP/C0002.MP4").read_bytes(), mp4)
        self.assertFalse(direct.exists())
        self.assertTrue(all((self.dest / path).is_file() for path in assets(CF, 2)))

    def test_second_replace_fault_preserves_mixed_state_and_both_backups(self):
        result = self.prepare(CF, False, detailed=True)
        replace = os.replace

        def fail_second(source, dest):
            if dest.name == "MEDIAPRO.XML":
                raise OSError("Injected second catalog failure")
            replace(source, dest)

        with patch.object(transfer.os, "replace", side_effect=fail_second):
            final = self.commit(result)
        self.assertEqual(final["status"], "stopped", final)
        self.assertNotIn("committed_files", final)
        self.assertNotIn("catalog_backups", final)
        self.assertNotIn("catalog_report", final)
        self.assertFalse(list(self.journal.glob("*-catalog.json*")))
        self.assertTrue(final["publication_started"])
        self.assertNotEqual((self.dest / DB).read_bytes(), self.db)
        self.assertEqual((self.dest / CF / "MEDIAPRO.XML").read_bytes(), self.xml)
        self.assertEqual({p.read_bytes() for p in self.journal.glob("*.old")}, {self.db, self.xml})
        self.assertEqual(len(list(self.journal.glob("*.pending"))), 1)
        failure = json.loads(Path(final["journal"]).read_text().splitlines()[-1])
        self.assertEqual(failure["event"], "failure")
        self.assertEqual(failure["after"], dict(event="replace", target=CF + "/MEDIAPRO.XML"))
        self.assertEqual(failure["errors"][0]["message"], "Injected second catalog failure")
        with self.assertRaisesRegex(ValueError, "unresolved"):
            self.commit(result)

    def test_wrapped_media_copy_failure_retains_native_error_without_publication(self):
        result = self.prepare(CF, False)

        def fail_copy(*a, **kw):
            native = OSError(5, "Injected device I/O error")
            native.winerror = 1117
            raise OSError("Writing C0000.MP4") from native

        with patch.object(transfer, "_copy_new", side_effect=fail_copy):
            final = self.commit(result)
        self.assertEqual(final["status"], "stopped")
        self.assertFalse(final["publication_started"])
        self.assertIsNone(final["pending_claim"])
        self.assertTrue(Path(final["retained_stage"]).is_dir())
        events = [json.loads(line) for line in Path(final["journal"]).read_text().splitlines()]
        self.assertEqual(events[-1]["after"], dict(event="stage-owned", target=None))
        self.assertEqual(events[-1]["errors"][1]["errno"], 5)
        self.assertEqual(events[-1]["errors"][1]["winerror"], 1117)
        self.assertEqual([row["monotonic_ns"] for row in events],
                         sorted(row["monotonic_ns"] for row in events))
        self.assertEqual((self.dest / DB).read_bytes(), self.db)
        self.assertEqual((self.dest / CF / "MEDIAPRO.XML").read_bytes(), self.xml)

    def test_short_media_write_leaves_partial_stage_without_publication(self):
        result = self.prepare(SD, False)
        original = Path.open
        prefix = []

        class PartialWriter:
            def __init__(self, stream):
                self.stream = stream

            def __enter__(self):
                return self

            def __exit__(self, *_):
                self.stream.close()

            def write(self, data):
                prefix.append(data[:64])
                return self.stream.write(prefix[0])

        def open_stage(path, mode="r", *a, **kw):
            stream = original(path, mode, *a, **kw)
            if (mode == "xb" and path.name == "C0000.MP4"
                    and path.parent.name.startswith(transfer.STAGE_PREFIX)):
                return PartialWriter(stream)
            return stream

        with patch.object(Path, "open", new=open_stage):
            final = self.commit(result)
        self.assertEqual((final["status"], final["publication_started"]), ("stopped", False))
        self.assertIsNone(final["pending_claim"])
        self.assertEqual(len(prefix), 1)
        stage = Path(final["retained_stage"])
        self.assertEqual((stage / "C0000.MP4").read_bytes(), prefix[0])
        self.assertEqual(len(prefix[0]), 64)
        self.assertFalse(any((self.dest / name).exists() for name in assets(SD, 2)))
        self.assertEqual((self.dest / DB).read_bytes(), self.db)
        self.assertEqual((self.dest / SD / "MEDIAPRO.XML").read_bytes(), self.xml)
        self.assertFalse(list(self.journal.glob("*.old")))
        rows = [json.loads(line) for line in Path(final["journal"]).read_text().splitlines()]
        self.assertEqual([r["event"] for r in rows], ["intent", "catalog-read", "stage-owned", "failure"])
        self.assertEqual(rows[-1]["errors"][0]["message"], "Short write to C0000.MP4")

    def test_catalog_stage_disk_full_retains_new_media_and_old_catalogs(self):
        result = self.prepare(CF, False, detailed=True)
        open_file = Path.open

        class FullWriter:
            def __init__(self, stream):
                self.stream = stream

            def __enter__(self):
                return self

            def __exit__(self, *_):
                self.stream.close()

            def write(self, _data):
                raise OSError(errno.ENOSPC, "Injected disk full during catalog staging")

        def fail_catalog_stage(path, mode="r", *a, **kw):
            stream = open_file(path, mode, *a, **kw)
            return FullWriter(stream) if mode == "xb" and path.name == "catalog-1.new" else stream

        with patch.object(Path, "open", new=fail_catalog_stage):
            final = self.commit(result)
        self.assertEqual((final["status"], final["publication_started"]), ("stopped", True))
        self.assertTrue(Path(final["pending_claim"]).is_file())
        self.assertTrue(all((self.dest / name).is_file() for name in assets(CF, 2)))
        self.assertEqual((self.dest / DB).read_bytes(), self.db)
        self.assertEqual((self.dest / CF / "MEDIAPRO.XML").read_bytes(), self.xml)
        self.assertEqual({p.read_bytes() for p in self.journal.glob("*.old")}, {self.db, self.xml})
        self.assertFalse(list(self.journal.glob("*-catalog.json*")))
        staged = Path(final["retained_stage"])
        self.assertGreater((staged / "catalog-0.new").stat().st_size, 0)
        self.assertEqual((staged / "catalog-1.new").stat().st_size, 0)
        rows = [json.loads(line) for line in Path(final["journal"]).read_text().splitlines()]
        self.assertEqual([r["event"] for r in rows[-2:]], ["backed-up", "failure"])
        self.assertNotIn("replace", [r["event"] for r in rows])
        self.assertEqual(rows[-1]["errors"][0]["errno"], errno.ENOSPC)
        with self.assertRaisesRegex(ValueError, "unresolved"):
            self.commit(result)

    def test_claim_sync_failure_does_not_block_a_safe_retry(self):
        result = self.prepare(SD, False)
        with patch.object(transfer.os, "fsync", side_effect=OSError(errno.ENOSPC, "Local claim sync failed")), \
                patch.object(transfer, "_read_catalog", side_effect=AssertionError("read before acquiring claim")):
            final = self.commit(result)
        self.assertEqual((final["status"], final["publication_started"]), ("stopped", False))
        self.assertIsNone(final["journal"])
        self.assertIsNone(final["pending_claim"])
        self.assertIn("Local claim sync failed", final["error"])
        draft, = self.journal.glob("*.claim.new")
        self.assertIn(str(draft), final["error"])
        self.assertFalse(list(self.journal.glob("*.pending")))
        self.assertFalse(list(self.journal.glob("*.jsonl")))
        self.assertFalse(any((self.dest / name).exists() for name in assets(SD, 2)))
        self.assertEqual((self.dest / DB).read_bytes(), self.db)
        self.assertEqual((self.dest / SD / "MEDIAPRO.XML").read_bytes(), self.xml)
        retry = self.commit(result)
        self.assertEqual((retry["status"], retry["clip"]), ("verified", "C0002"), retry)

    def test_competing_claim_is_not_overwritten_or_removed(self):
        result = self.prepare(CF, False)
        claim = transfer.claim_path(self.journal, self.card.mount)
        original_link = os.link

        def competing_claim(source, dest):
            self.assertEqual(dest, claim)
            claim.write_bytes(b"other transaction")
            return original_link(source, dest)

        with patch.object(transfer.os, "link", side_effect=competing_claim), \
                patch.object(transfer, "_read_catalog", side_effect=AssertionError("read after losing claim")):
            final = self.commit(result)
        self.assertEqual((final["status"], final["publication_started"]), ("stopped", False))
        self.assertIsNone(final["journal"])
        self.assertIsNone(final["pending_claim"])
        self.assertEqual(claim.read_bytes(), b"other transaction")
        self.assertFalse(any((self.dest / name).exists() for name in assets(CF, 2)))
        with self.assertRaisesRegex(ValueError, "unresolved"):
            self.commit(result)

    def test_claim_cleanup_failure_records_unconfirmed_after_completed_readback(self):
        result = self.prepare(CF, False, detailed=True)
        unlink = Path.unlink

        def fail_claim(path, *a, **kw):
            if path.suffix == ".pending":
                raise OSError("Injected claim cleanup failure")
            return unlink(path, *a, **kw)

        with patch.object(Path, "unlink", new=fail_claim):
            final = self.commit(result)
        self.assertEqual(final["status"], "unconfirmed")
        for key in ("committed_files", "catalog_backups", "catalog", "catalog_report"):
            self.assertNotIn(key, final)
        self.assertFalse(list(self.journal.glob("*-catalog.json*")))
        self.assertIn("Injected claim cleanup failure", final["error"])
        self.assertTrue(final["publication_started"])
        self.assertTrue(Path(final["pending_claim"]).is_file())
        self.assertIsNone(final["retained_stage"])
        events = [json.loads(line) for line in Path(final["journal"]).read_text().splitlines()]
        self.assertEqual([row["event"] for row in events[-2:]], ["complete", "failure"])
        self.assertEqual(events[-1]["after"]["event"], "complete")
        self.assertEqual(events[-1]["errors"][0]["message"], "Injected claim cleanup failure")

    def test_mount_change_during_final_readback_suppresses_verified_paths(self):
        result = self.prepare(SD, False, detailed=True)
        sha = transfer._sha
        changed = False

        def hash_then_detach(path):
            nonlocal changed
            fingerprint = sha(path)
            if path.parent == self.journal and path.name.endswith("-catalog-1.old"):
                changed = True
            return fingerprint

        def check_mount():
            if changed:
                raise ValueError("Injected drive letter remap")

        with patch.object(transfer, "_sha", side_effect=hash_then_detach), \
                patch.object(transfer.CardTarget, "check", side_effect=check_mount):
            final = self.commit(result)
        self.assertTrue(changed)
        self.assertEqual(final["status"], "unconfirmed")
        self.assertIn("Injected drive letter remap", final["error"])
        self.assertTrue(Path(final["pending_claim"]).is_file())
        for key in ("committed_files", "catalog_backups", "catalog", "catalog_report"):
            self.assertNotIn(key, final)
        events = [json.loads(line) for line in Path(final["journal"]).read_text().splitlines()]
        self.assertEqual([row["event"] for row in events[-2:]], ["replaced", "failure"])
        self.assertEqual(events[-1]["after"]["target"], SD + "/MEDIAPRO.XML")
        self.assertFalse(list(self.journal.glob("*-catalog.json*")))

    def test_optional_report_publish_failure_does_not_mask_verified_write(self):
        result = self.prepare(SD, False, detailed=True)
        publish = transfer._no_clobber

        def deny_report(source, dest):
            if dest.suffix == ".json":
                self.assertEqual(dest.parent, self.journal)
                raise OSError("Injected report publication failure")
            return publish(source, dest)

        with patch.object(transfer, "_no_clobber", side_effect=deny_report):
            final = self.commit(result)
        self.assertEqual(final["status"], "verified", final)
        self.assertIn("Injected report publication failure", final["catalog_report_error"])
        self.assertNotIn("catalog_report", final)
        self.assertEqual(final["committed_files"], [str(self.dest / name) for name in assets(SD, 2)])
        self.assertEqual(list(final["catalog_backups"]), [DB, SD + "/MEDIAPRO.XML"])
        self.assertEqual(final["catalog"]["number"], 2)
        self.assertFalse(list(self.journal.glob("*-catalog.json")))
        self.assertFalse(list(self.journal.glob("*.pending")))
        self.assertEqual(inspect_db((self.dest / DB).read_bytes())["movies"][0]["number"], 2)

    def _check_direct_rejects_missing_directories(self, layout):
        self.catalogs(layout)
        for name in ("CLIP", "THMBNL", "SUB", "TAKE", "GENERAL"):
            with self.subTest(layout=layout, name=name):
                folder = self.dest / layout / name
                moved = self.home / "renamed-fixture-directory"
                folder.rename(moved)
                try:
                    with patch.object(transfer.CardTarget, "new_stage") as new_stage, \
                            patch.object(transfer, "_read_catalog") as read_catalog, \
                            patch.object(backend, "encode_local") as encode_local:
                        with self.assertRaisesRegex(ValueError, name):
                            backend.prepare_transfer(self.source, "hd16_2997", None, self.dest,
                                                     destination="card")
                        new_stage.assert_not_called()
                        read_catalog.assert_not_called()
                        encode_local.assert_not_called()
                finally:
                    moved.rename(folder)
        self.assertFalse(list(self.jobs.iterdir()))
        self.assertFalse(list(self.journal.iterdir()))
        self.assertEqual((self.dest / DB).read_bytes(), self.db)

    def test_direct_rejects_partial_sd_initialization_without_staging(self):
        self._check_direct_rejects_missing_directories(SD)

    def test_direct_rejects_partial_cf_initialization_without_staging(self):
        self._check_direct_rejects_missing_directories(CF)

    def test_direct_rejects_conflicting_layouts_and_pending_claim_without_staging(self):
        self.catalogs(SD)
        other = self.dest / CF
        other.touch()  # A file named like the other media root is also a conflict.
        with patch.object(transfer.CardTarget, "new_stage") as new_stage:
            with self.assertRaisesRegex(ValueError, "Initialize the card"):
                backend.prepare_transfer(self.source, "hd16_2997", None, self.dest,
                                         destination="card")
            other.unlink()
            claim = transfer.claim_path(self.journal, self.card.mount)
            claim.write_bytes(b"retained attempt")
            with self.assertRaisesRegex(ValueError, "unresolved"):
                backend.prepare_transfer(self.source, "hd16_2997", None, self.dest,
                                         destination="card")
            new_stage.assert_not_called()
        self.assertEqual(claim.read_bytes(), b"retained attempt")
        self.assertFalse(list(self.jobs.iterdir()))

    def test_journal_sync_failure_does_not_replace_original_error(self):
        journal = self.journal / "sync.jsonl"
        primary = OSError("Original disk I/O failure")
        with patch.object(transfer.os, "fsync", side_effect=(None, OSError("Local log sync failed"))):
            with self.assertRaises(OSError) as raised:
                with transfer._transaction_journal(journal) as event:
                    event("intent")
                    raise primary
        self.assertIs(raised.exception, primary)
        self.assertIn("Local log sync failed", primary.__notes__[0])

    def test_failed_journal_intent_does_not_attempt_to_append_afterward(self):
        journal = self.journal / "sync.jsonl"
        with patch.object(transfer.os, "fsync", side_effect=OSError("Local log sync failed")) as sync:
            with self.assertRaisesRegex(OSError, "Local log sync failed"):
                with transfer._transaction_journal(journal) as event:
                    event("intent")
        sync.assert_called_once()
        self.assertEqual(len(journal.read_text().splitlines()), 1)

    def test_journal_close_error_cannot_mask_primary_error(self):
        log = Mock()
        log.write.side_effect = len
        log.close.side_effect = OSError("Local log close failed")
        primary = OSError("Injected original I/O error")
        with patch.object(Path, "open", return_value=log), patch.object(transfer.os, "fsync"):
            with self.assertRaises(OSError) as raised:
                with transfer._transaction_journal(self.journal / "close.jsonl") as event:
                    event("intent")
                    raise primary
        self.assertIs(raised.exception, primary)
        self.assertEqual(log.write.call_count, 2)
        self.assertIn("Local log close failed", primary.__notes__[0])

    @unittest.skipUnless(os.name == "nt", "native Win32 exception")
    def test_win32_commit_error_records_device_code(self):
        from pywintypes import error

        result = self.prepare(CF, False)
        exc = error(1117, "GetDiskFreeSpace", "Injected device I/O error")
        with patch.object(transfer, "_round_space", side_effect=exc):
            final = self.commit(result)
        self.assertEqual(final["status"], "stopped")
        self.assertFalse(final["publication_started"])
        failure = json.loads(Path(final["journal"]).read_text().splitlines()[-1])
        self.assertEqual(failure["event"], "failure")
        self.assertEqual(failure["after"]["event"], "catalog-read")
        self.assertEqual(failure["errors"][0]["winerror"], 1117)
        self.assertIsNone(final["pending_claim"])

    def test_late_same_stem_mxf_blocks_publication_without_touching_catalogs(self):
        result = self.prepare(SD, False)
        colliding = self.dest / SD / "CLIP/C0002.MXF"
        original_copy = transfer._copy_new

        def introduce_mxf(*a, **kw):
            result = original_copy(*a, **kw)
            if not colliding.exists():
                colliding.write_bytes(b"late collision")
            return result

        with patch.object(transfer, "_copy_new", side_effect=introduce_mxf):
            final = self.commit(result)
        self.assertEqual(final["status"], "stopped", final)
        self.assertFalse(final["publication_started"])
        self.assertIn(final["retained_stage"], final["error"])
        self.assertTrue(Path(final["retained_stage"]).is_dir())
        self.assertIsNone(final["pending_claim"])
        self.assertFalse((self.dest / SD / "CLIP/C0002.MP4").exists())
        self.assertEqual(colliding.read_bytes(), b"late collision")
        self.assertEqual((self.dest / DB).read_bytes(), self.db)
        self.assertFalse(list(self.journal.glob("*.old")))

    def assert_cataloged_mxf_stops_commit(self, root, direct, *, in_database=True):
        prepared = self.prepare(root, direct, detailed=True)
        first = stage_catalog(self.db, self.xml, **args(root))
        # The unsupported material arrives after encoding, when the live
        # catalogs must be read again. It is not merely a stray file.
        db_path, xml_path = (self.dest / p for p in (DB, root + "/MEDIAPRO.XML"))
        if in_database:
            db = bytearray(first.database)
            record(db, 2, support(f"/{root}/CLIP/C****.MXF".encode("ascii"), 1))
            db_path.write_bytes(headers(db))
        xml_path.write_bytes(first.mediapro.replace(b'C0001.MP4" type="MP4"', b'C0001.MXF" type="MXF"'))
        mxf = self.dest / root / "CLIP/C0001.MXF"
        stage = Path(prepared["asset_dir"])

        def inventory(directory):
            return {p.relative_to(directory).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                    for p in directory.rglob("*") if p.is_file()}

        before, staged = inventory(self.dest), inventory(stage)
        mxf_stat = mxf.stat()
        native_open = Path.open

        def no_mxf_payload(path, *pos, **kw):
            self.assertNotEqual(path.suffix.casefold(), ".mxf", "MXF payload must not be opened")
            return native_open(path, *pos, **kw)

        with patch.object(Path, "open", new=no_mxf_payload):
            row = next(r for r in browser.scan_card(str(self.dest))["rows"]
                       if r["path"] == f"{root}/CLIP/C0001.MXF")
            self.assertTrue(row["present"])
            self.assertEqual(set(row["sources"]), {"file", "DB", "XML"} if in_database else {"file", "XML"})
            with patch.object(browser, "tools", side_effect=AssertionError("MXF is not probed")):
                self.assertIsNone(browser.inspect_clip(str(self.dest), row)["actual_bps"])
            with patch.object(transfer, "_no_clobber") as publish, \
                    patch.object(transfer, "_copy_new") as copy, \
                    patch.object(transfer.os, "replace") as replace:
                final = self.commit(prepared)
                publish.assert_not_called()
                copy.assert_not_called()
                replace.assert_not_called()

        self.assertEqual(final["status"], "stopped", final)
        self.assertFalse(final["publication_started"])
        self.assertIsNone(final["clip"])
        self.assertIsNone(final["pending_claim"])
        expected_error = "unknown or conflicting path template" if in_database else "unsupported material"
        self.assertIn(expected_error, final["error"])
        self.assertFalse({"committed_files", "catalog_backups", "catalog", "catalog_report"} & final.keys())
        self.assertEqual(final["retained_stage"], str(stage) if direct else None)
        journal = Path(final["journal"])
        self.assertEqual(list(self.journal.iterdir()), [journal])
        self.assertEqual([json.loads(line)["event"] for line in journal.read_text().splitlines()],
                         ["intent", "failure"])
        self.assertEqual(inventory(self.dest), before)
        self.assertEqual(inventory(stage), staged)
        self.assertEqual(mxf.stat().st_mtime_ns, mxf_stat.st_mtime_ns)

    def test_temp_commit_leaves_cataloged_mxf_untouched(self):
        self.assert_cataloged_mxf_stops_commit(SD, False)

    @unittest.skipUnless(os.name == "nt", "Windows volume GUID staging")
    def test_direct_commit_retains_candidate_without_touching_cataloged_mxf(self):
        self.assert_cataloged_mxf_stops_commit(CF, True)

    @unittest.skipUnless(os.name == "nt", "Windows volume GUID staging")
    def test_direct_commit_refuses_xml_only_mxf_with_unmodified_database(self):
        self.assert_cataloged_mxf_stops_commit(CF, True, in_database=False)

    def test_card_root_dcim_and_other_names_reserve_numbers_without_affecting_catalogs(self):
        result = self.prepare(CF, False)
        root_clip = self.dest / "C0002.MXF"
        photos = self.dest / "DCIM/100MSDCF"
        photos.mkdir(parents=True)
        other = self.dest / "User # files"
        other.mkdir()
        root_clip.write_bytes(b"inventory only")
        (photos / "c0003.jpg").write_bytes(b"inventory only")
        (other / "C0004").mkdir()
        final = self.commit(result)
        self.assertEqual((final["status"], final["clip"]), ("verified", "C0005"), final)
        self.assertEqual(root_clip.read_bytes(), b"inventory only")
        self.assertEqual((photos / "c0003.jpg").read_bytes(), b"inventory only")
        self.assertTrue((other / "C0004").is_dir())

    def test_external_collision_after_allocation_stops_before_any_publication(self):
        result = self.prepare(SD, False)
        photos = self.dest / "DCIM/100MSDCF"
        photos.mkdir(parents=True)
        late = photos / "c0002.jpg"
        original_copy = transfer._copy_new

        def introduce_name(*a, **kw):
            copied = original_copy(*a, **kw)
            if not late.exists():
                late.write_bytes(b"new name")
            return copied

        with patch.object(transfer, "_copy_new", side_effect=introduce_name):
            final = self.commit(result)
        self.assertEqual(final["status"], "stopped", final)
        self.assertIn("C0002 became occupied", final["error"])
        self.assertFalse(final["publication_started"])
        self.assertEqual((self.dest / DB).read_bytes(), self.db)
        self.assertEqual((self.dest / SD / "MEDIAPRO.XML").read_bytes(), self.xml)
        self.assertEqual(late.read_bytes(), b"new name")
        self.assertFalse(list(self.journal.glob("*.old")))

    def test_deleting_external_reservation_does_not_change_allocated_number(self):
        result = self.prepare(SD, False)
        external = self.dest / "C0002.JPG"
        external.touch()
        copy = transfer._copy_new

        def drop_reservation(*a, **kw):
            external.unlink(missing_ok=True)
            return copy(*a, **kw)

        with patch.object(transfer, "_copy_new", side_effect=drop_reservation):
            final = self.commit(result)
        self.assertEqual((final["status"], final["clip"]), ("verified", "C0003"), final)

    def test_external_scan_reserves_reparse_name_without_descending(self):
        self.catalogs(SD)
        for relative in ("C0002", "System Volume Information", "$RECYCLE.BIN"):
            directory = self.dest / relative
            directory.mkdir()
            (directory / "C0003.MXF").touch()
        with patch.object(transfer, "is_link", side_effect=lambda p: p.name == "C0002"):
            self.assertEqual(transfer._external_clip_numbers(self.card.storage), {2})

    def test_changed_published_media_prevents_both_catalog_replacements(self):
        result = self.prepare(SD, False)
        stage = transfer.stage_catalog

        def change_media(*a, **kw):
            candidate = stage(*a, **kw)
            with (self.dest / SD / "CLIP/C0002.MP4").open("ab") as media:
                media.write(b"changed")
            return candidate

        with patch.object(transfer, "stage_catalog", side_effect=change_media):
            final = self.commit(result)
        self.assertIn("Published media changed", final["error"])
        self.assertEqual((self.dest / DB).read_bytes(), self.db)
        self.assertEqual((self.dest / SD / "MEDIAPRO.XML").read_bytes(), self.xml)
        self.assertTrue(final["publication_started"])
        self.assertEqual(len(list(self.journal.glob("*.pending"))), 1)

    def test_receipt_and_cbr_constraints_are_checked_before_actions(self):
        with self.assertRaisesRegex(ValueError, "equal average"):
            backend.prepare_transfer("source.mp4", "hd16_2997", None, min_mbps=25)
        result = self.prepare(SD, False)
        receipt = Path(result["offline_review"]["path"])
        original = receipt.read_bytes()
        receipt.write_bytes(original + b"\n")
        self.assertNotEqual(hashlib.sha256(original).hexdigest(), hashlib.sha256(receipt.read_bytes()).hexdigest())
        with self.assertRaisesRegex(ValueError, "receipt changed"):
            self.commit(result)
        self.assertFalse(list(self.journal.iterdir()))

    def test_invalid_detailed_flag_stops_before_opening_card(self):
        result = self.prepare(SD, False)
        receipt = Path(result["offline_review"]["path"])
        payload = json.loads(receipt.read_bytes())
        del payload["detailed"]
        for malformed in (payload, dict(payload, detailed="false"), dict(payload, detailed=0)):
            with self.subTest(payload=malformed.get("detailed")):
                data = json.dumps(malformed).encode("utf-8")
                receipt.write_bytes(data)
                result["offline_review"]["sha256"] = hashlib.sha256(data).hexdigest()
                with patch.object(transfer.CardTarget, "open") as open_card:
                    with self.assertRaisesRegex(ValueError, "boolean detailed"):
                        self.commit(result)
                    open_card.assert_not_called()
        self.assertFalse(list(self.journal.iterdir()))
        self.assertEqual((self.dest / DB).read_bytes(), self.db)

    def test_invalid_backup_directory_stops_before_transaction(self):
        result = self.prepare(SD, False)
        for invalid, message in ((Path("relative-journal"), "absolute local"),
                                 (self.dest, "overlaps the card"),
                                 (self.home, "overlaps the card")):
            with self.subTest(directory=invalid), \
                    patch.object(backend, "write_journal_dir", return_value=invalid):
                with self.assertRaisesRegex(ValueError, message):
                    self.commit(result)
        if os.name == "nt":
            with patch.object(transfer, "volume_id", return_value=self.card.mount):
                with self.assertRaisesRegex(ValueError, "separate local NTFS"):
                    self.commit(result)
        self.assertFalse(list(self.journal.iterdir()))
        self.assertEqual((self.dest / DB).read_bytes(), self.db)
        self.assertFalse((self.dest / SD / "CLIP/C0002.MP4").exists())

    @unittest.skipUnless(os.name == "nt", "Windows volume GUID staging")
    def test_failed_direct_prepare_removes_only_its_own_empty_stage(self):
        self.catalogs(SD)
        other = self.card.new_stage()
        protected = other / "pre-existing.MP4"
        protected.write_bytes(b"do not touch")
        self.source.write_bytes(b"invalid input")
        result = backend.prepare_transfer(self.source, "hd16_2997", None, self.dest,
                                          destination="card")
        self.assertEqual(result["status"], "failed")
        self.assertNotIn("asset_dir", result)
        self.assertEqual(tuple(self.card.storage.glob(transfer.STAGE_PREFIX + "*")), (other,))
        self.assertEqual(protected.read_bytes(), b"do not touch")
        self.assertEqual((self.dest / DB).read_bytes(), self.db)

    def test_unsupported_combinations_do_not_resolve(self):
        for values in ((2160, 60000, 25), (1080, 30000, 60), (720, 30000, 35)):
            with self.assertRaises(ValueError):
                backend.custom_preset_id(*values)
        self.assertEqual(encode.resolve_preset("custom-2160-30000-35").width, 3840)
