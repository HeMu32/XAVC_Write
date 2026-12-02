"""Standalone: python -I -B src/gui/tests/test_txn_lab.py -v"""

import copy
import errno
import json
import multiprocessing as mp
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from xavcui import txn_lab as lab


def _writer_process(trial, endpoint, pause_at):
    """Only receives the parent test's already-initialized private trial."""
    checkpoint = trial.point

    def pause(point):
        if point == pause_at:
            endpoint.send((os.getpid(), point))
            threading.Event().wait()  # Parent closes this process, not the transaction.

    def observe(step, name):
        checkpoint(step, name)
        pause((step, name))

    with endpoint, patch.object(trial, "point", observe):
        trial.execute()
        pause(("transaction", "success"))
        endpoint.send((os.getpid(), ("transaction", "returned")))


def _stopping_writer(trial, endpoint, release):
    append = trial.log

    def pause_append(event, **fields):
        if event == "stopped":
            endpoint.send(os.getpid())
            if not release.wait(20):
                raise AssertionError("stop-log test did not release its writer")
        return append(event, **fields)

    with endpoint, patch.object(trial, "log", pause_append):
        try:
            trial.execute(report_failure=True)
        except OSError as exc:
            if exc.errno != errno.ENOSPC:
                raise
        else:
            raise AssertionError("writer did not stop at its injected ENOSPC")


def _forge_journal_row(trial, event, **fields):
    """Exercise a foreign writer; normal log() requires the real lock."""
    with trial.fs.path("host/events").open("ab") as stream:
        stream.write(json.dumps(dict(job=trial.job, event=event, **fields)).encode() + b"\n")


@unittest.skipUnless(os.name == "nt", "Windows TerminateProcess / local NTFS evidence")
class ProcessDeathTests(unittest.TestCase):
    def _fresh_reader(self, ticket, writer_pid):
        import_root = str(Path(lab.__file__).resolve().parents[1])
        probe = f"""\
import json, os, sys
sys.path.insert(0, {import_root!r})
from xavcui import paths, txn_lab as lab
def guard(event, args):
    if event in ("os.mkdir", "os.remove", "os.rename", "os.rmdir", "xavc.ntfs_lab.replacefile"):
        raise RuntimeError("observer attempted a filesystem mutation")
    if event == "open" and args[2] & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC):
        raise RuntimeError("observer attempted a writable open")
sys.addaudithook(guard)
print(json.dumps([os.getpid(), lab.inspect_recovery(lab.RecoveryTicket(*sys.argv[1:]))]))
"""
        poison = str(lab._base() / "unused-recovery-temp-override")
        env = {**os.environ, **dict.fromkeys(("TEMP", "TMP", "TMPDIR"), poison)}
        result = subprocess.run([sys.executable, "-I", "-B", "-c", probe, ticket.fixture, ticket.receipt_sha256],
                                cwd=Path(sys.executable).parent, env=env, capture_output=True,
                                close_fds=True, text=True, timeout=20, check=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        pid, report = json.loads(result.stdout)
        self.assertNotIn(pid, (writer_pid, os.getpid()))
        return report

    def _check_terminated_cases(self, scenarios, replacement):
        from win32api import GetVolumeInformation
        from xavcui.paths import volume_id

        if GetVolumeInformation(volume_id(lab._base())[0])[-1] != "NTFS":
            self.skipTest("OS temporary directory does not use NTFS")
        ctx = mp.get_context("spawn")
        for pause_at, key, state, residues, success in scenarios:
            with self.subTest(pause_at=pause_at), lab._trial(replacement=replacement) as parent_view:
                receive, send = ctx.Pipe(duplex=False)
                with receive, send:
                    worker = ctx.Process(target=_writer_process, args=(parent_view, send, pause_at))
                    worker.start()
                    try:
                        send.close()
                        self.assertTrue(receive.poll(20), "writer did not reach checkpoint")
                        pid, point = receive.recv()
                        self.assertEqual((pid, point), (worker.pid, pause_at))
                        self.assertNotEqual(pid, os.getpid())
                        self.assertTrue(worker.is_alive())
                    finally:
                        if worker.is_alive():
                            worker.terminate()
                        worker.join(10)
                        if worker.is_alive():
                            worker.kill()
                            worker.join()
                    self.assertNotEqual(worker.exitcode, 0)
                    writer_pid = worker.pid
                    worker.close()

                # The parent never executed the writer and can only rely on
                # the original plan, persisted events and file identities.
                self.assertFalse(parent_view.started)
                after = parent_view.inspect()
                self.assertEqual(after["targets"][key], state)
                self.assertEqual(after["residues"], residues)
                self.assertEqual(after["success"], success)
                self.assertEqual(after["locked"], not success)
                self.assertIsNone(after["journal_error"])
                self.assertNotIn("stopped", {e["event"] for e in after["events"]})
                if pause_at[1] == "native_returned":
                    self.assertFalse(any(e["event"] == "native_replace" and e["step"] == key
                                         for e in after["events"]))
                self.assertEqual(parent_view.inspect(), after)
                if replacement == lab._NTFS:
                    fresh = self._fresh_reader(parent_view.ticket, writer_pid)
                    expected = dict(after, locked=True, observed_complete=success)
                    del expected["success"]
                    self.assertEqual(fresh, expected)

    def test_terminate_writer_and_reopen_persisted_state(self):
        scenarios = (
            (("MP4", "intent"), lab.MEDIA[0], lab.ORIGINAL, {}, False),
            (("MP4", "created"), lab.MEDIA[0], lab.UNKNOWN, {}, False),
            (("MP4", "written"), lab.MEDIA[0], lab.COMMITTED, {}, False),
            (("MEDIAPRO", "staged"), "MEDIAPRO", lab.ORIGINAL,
             {"MEDIAPRO.stage": "expected"}, False),
            (("MEDIAPRO", "backed-up"), "MEDIAPRO", lab.UNKNOWN,
             {"MEDIAPRO.stage": "expected", "MEDIAPRO.backup": "expected"}, False),
            (("DATABASE", "written"), "DATABASE", lab.COMMITTED,
             {"MEDIAPRO.backup": "expected", "DATABASE.backup": "expected"}, False),
            (("clean:DATABASE", "removed"), "DATABASE", lab.COMMITTED, {}, False),
            (("transaction", "success"), "DATABASE", lab.COMMITTED, {}, True),
        )
        self._check_terminated_cases(scenarios, lab._MODEL)

    def test_terminate_before_and_after_the_real_native_api(self):
        self._check_terminated_cases((
            (("MEDIAPRO", "native_ready"), "MEDIAPRO", lab.ORIGINAL, {"MEDIAPRO.stage": "expected"}, False),
            (("MEDIAPRO", "native_returned"), "MEDIAPRO", lab.COMMITTED,
             {"MEDIAPRO.backup": "expected"}, False),
            (("DATABASE", "native_ready"), "DATABASE", lab.ORIGINAL,
             {"MEDIAPRO.backup": "expected", "DATABASE.stage": "expected"}, False),
            (("DATABASE", "native_returned"), "DATABASE", lab.COMMITTED,
             {"MEDIAPRO.backup": "expected", "DATABASE.backup": "expected"}, False),
            (("transaction", "success"), "DATABASE", lab.COMMITTED, {}, True),
        ), lab._NTFS)

    def test_fresh_reader_checks_the_session_on_disk_not_a_writer_flag(self):
        try:
            lab._ntfs_identity(lab._base())
        except lab._Stop as exc:
            self.skipTest(str(exc))
        with lab._trial(replacement=lab._NTFS) as t:
            t.execute()
            t.fs.path("fixture/session").write_bytes(b"another session")
            report = self._fresh_reader(t.ticket, writer_pid=None)
            self.assertTrue(report["locked"])
            self.assertFalse(report["bound"])
            self.assertFalse(report["observed_complete"])
            self.assertFalse(report["evidence"])
            self.assertEqual(set(report["targets"].values()), {lab.UNKNOWN})

    def test_live_owner_blocks_a_second_process_and_death_does_not_allow_replay(self):
        try:
            lab._ntfs_identity(lab._base())
        except lab._Stop as exc:
            self.skipTest(str(exc))
        ctx = mp.get_context("spawn")
        with lab._trial(replacement=lab._NTFS) as transaction:
            receive, send = ctx.Pipe(duplex=False)
            pause = ("MP4", "before")
            with receive, send:
                owner = ctx.Process(target=_writer_process, args=(transaction, send, pause))
                owner.start()
                try:
                    send.close()
                    self.assertTrue(receive.poll(20), "owner did not claim the fixture")
                    pid, point = receive.recv()
                    self.assertEqual((pid, point), (owner.pid, pause))
                    self.assertNotEqual(pid, os.getpid())
                    self.assertTrue(owner.is_alive())
                    observed = transaction.inspect()
                    self.assertEqual(observed["attempt"], "expected")
                    self.assertEqual(observed["writer_lock"], "expected")
                    self.assertEqual([e["event"] for e in observed["events"]], ["plan"])
                    self.assertEqual(set(observed["targets"].values()), {lab.ORIGINAL})
                    self.assertEqual(self._fresh_reader(transaction.ticket, writer_pid=pid),
                                     {k: v for k, v in
                                      dict(observed, observed_complete=False).items() if k != "success"})
                    with self.assertRaisesRegex(lab._AdmissionError, "cannot acquire the writer lock"):
                        transaction.execute(report_failure=True)
                    self.assertEqual(transaction.inspect(), observed)
                    self.assertFalse(transaction.started)
                    # Independent synthetic fixtures on the same OS volume do not block one another.
                    self.assertTrue(lab.run_ntfs_lab()["success"])
                finally:
                    if owner.is_alive():
                        owner.terminate()
                    owner.join(10)
                    if owner.is_alive():
                        owner.kill()
                        owner.join()
                self.assertNotEqual(owner.exitcode, 0)
                owner.close()
            with transaction.fs.writer_lock(transaction.lock_id):
                pass  # Windows released the kernel lock on process death.
            with self.assertRaisesRegex(lab._AdmissionError, "fixture was already claimed"):
                transaction.execute(report_failure=True)
            self.assertEqual(transaction.inspect(), observed)

    def test_failure_journal_append_holds_the_lock_until_the_writer_stops(self):
        try:
            lab._ntfs_identity(lab._base())
        except lab._Stop as exc:
            self.skipTest(str(exc))
        ctx = mp.get_context("spawn")
        with lab._trial(lab.Fault("MP4", "intent", "full"), replacement=lab._NTFS) as transaction:
            receive, send = ctx.Pipe(duplex=False)
            release = ctx.Event()
            with receive, send:
                writer = ctx.Process(target=_stopping_writer, args=(transaction, send, release))
                writer.start()
                try:
                    send.close()
                    self.assertTrue(receive.poll(20), "writer did not reach failure journal append")
                    self.assertEqual(receive.recv(), writer.pid)
                    before = transaction.inspect()
                    self.assertEqual([e["event"] for e in before["events"]], ["plan", "intent"])
                    with self.assertRaisesRegex(lab._AdmissionError, "cannot acquire the writer lock"):
                        transaction.execute(report_failure=True)
                    self.assertEqual(transaction.inspect(), before)
                finally:
                    release.set()
                    writer.join(20)
                    if writer.is_alive():
                        writer.terminate()
                        writer.join()
                self.assertEqual(writer.exitcode, 0)
                writer.close()
            stopped = transaction.inspect()
            self.assertEqual([e["event"] for e in stopped["events"]], ["plan", "intent", "stopped"])
            self.assertTrue(stopped["locked"])
            with self.assertRaisesRegex(lab._AdmissionError, "already claimed"):
                transaction.execute(report_failure=True)
            self.assertEqual(transaction.inspect(), stopped)


class IsolationTests(unittest.TestCase):
    def test_audited_file_io_only_uses_the_new_root(self):
        base = lab._base()
        roots, operations = [], set()
        enabled = True

        def audit(event, args):
            if not enabled or event not in ("open", "os.mkdir", "os.rename", "os.remove",
                                            "os.rmdir", "os.listdir", "os.scandir"):
                return
            paths = args[:2] if event == "os.rename" else args[:1]
            for raw in paths:
                path = Path(raw)
                if not roots and event == "os.mkdir":
                    self.assertEqual(path.parent, base)
                    self.assertTrue(path.name.startswith("xavc-txn-"))
                    roots.append(path)
                self.assertTrue(roots and path.is_relative_to(roots[0]), event)
                self.assertNotIn("..", path.parts)
            operations.add(event)

        sys.addaudithook(audit)
        try:
            self.assertTrue(lab.run_lab()["success"])
        finally:
            enabled = False
        self.assertTrue({"open", "os.mkdir", "os.rename", "os.remove", "os.rmdir"} <= operations)
        self.assertFalse(roots[0].exists())

    def test_no_target_parameter_or_path_valued_fault(self):
        # Strings only. A rejected input must not even create the lab or probe a path.
        with patch.object(lab, "_base", side_effect=AssertionError("unexpected I/O")):
            for run in (lab.run_lab, lab.run_ntfs_lab):
                for path in (r"F:\\", r"\\.\PhysicalDrive0", r"\\server\share", "../escape"):
                    with self.assertRaises(TypeError):
                        run(root=path)
                    with self.assertRaises(TypeError):
                        run(path)
                    for fault in (path, lab.Fault(path, "intent", "short"),
                                  lab.Fault("MP4", path, "short"), lab.Fault("MP4", "intent", path)):
                        with self.assertRaises(ValueError):
                            run(fault=fault)
            for fault in (lab.Fault("MEDIAPRO", "backed-up", "crash"),
                          lab.Fault("MEDIAPRO", "staged", "1177")):
                with self.assertRaises(ValueError):
                    lab.run_ntfs_lab(fault=fault)

    def test_fresh_root_ignores_temp_overrides_and_cwd(self):
        # Poison values are never stat'ed (including by tempfile's default-dir probe).
        bad = r"F:\not-a-fixture"
        with (patch.dict(os.environ, dict.fromkeys(("TEMP", "TMP", "TMPDIR"), bad)),
              patch.object(tempfile, "tempdir", bad),
              patch.object(tempfile, "gettempdir", side_effect=AssertionError("temp override")),
              lab._trial() as a, lab._trial() as b):
            roots = [a.fs.root, b.fs.root]
            self.assertNotEqual(*roots)
            self.assertNotEqual(a.job, b.job)
            for root in roots:
                self.assertEqual(root.parent, lab._base())
                self.assertNotEqual(root.parent, Path.cwd())
            with patch.object(Path, "lstat", side_effect=AssertionError("probed rejected name")):
                for name in (bad, "fixture/../alternate/session", "fixture/clip.mp4:stream",
                             "fixture/CLIP.MP4", "fixture/clip.mp4.", r"\\?\C:\device"):
                    with self.assertRaises(lab._Stop):
                        a.fs.path(name)
        self.assertFalse(any(p.exists() for p in roots))

    def test_link_and_directory_substitution(self):
        with lab._trial() as t, lab._trial() as other:
            target = t.fs.path("fixture/clip.mp4")
            witness = other.fs.path("alternate/session")
            os.link(witness, target)
            try:
                with self.assertRaises(lab._Stop):
                    t.execute()
                report = t.inspect()
                self.assertTrue(report["locked"])
                self.assertEqual(report["targets"]["MP4"], lab.UNKNOWN)
                self.assertIn("error", report["evidence"]["MP4"]["target"])
                self.assertEqual(report["targets"]["NRT"], lab.ORIGINAL)
            finally:
                target.unlink()
            d = t.fs.root / "fixture" / "work"
            saved = d.with_name("original-work")
            d.rename(saved)
            d.mkdir()
            try:
                with self.assertRaises(lab._Stop):
                    t.fs.path("fixture/work/MEDIAPRO.bak")
            finally:
                d.rmdir()
                saved.rename(d)

    def test_directory_symlink_is_rejected_before_resolving_destination(self):
        with lab._trial() as t, lab._trial() as other:
            work = t.fs.root / "fixture" / "work"
            saved = work.with_name("saved")
            work.rename(saved)
            try:
                try:
                    work.symlink_to(other.fs.root, target_is_directory=True)
                except OSError as exc:
                    self.skipTest(f"no directory symlink privilege: {exc}")
                with patch.object(Path, "resolve", side_effect=AssertionError("followed link")):
                    with self.assertRaises(lab._Stop):
                        t.fs.path("fixture/work/DATABASE.stage")
            finally:
                if work.is_symlink():
                    work.unlink()
                saved.rename(work)


class RecoveryTicketTests(unittest.TestCase):
    def test_invalid_tickets_never_probe_the_filesystem(self):
        with patch.object(lab, "_base", side_effect=AssertionError("unexpected I/O")):
            for ticket in (r"F:\fake", lab.RecoveryTicket(r"F:\fake", "0"*64),
                           lab.RecoveryTicket("a"*32, "../digest"),
                           lab.RecoveryTicket("AA"*16, "0"*64)):
                with self.subTest(ticket=ticket), self.assertRaisesRegex(ValueError, "opaque"):
                    lab.inspect_recovery(ticket)

    def test_wrong_receipt_hash_copied_receipt_and_wrong_plan_are_refused(self):
        with lab._trial() as a, lab._trial() as b:
            receipt = b.fs.path("host/recovery.json")
            original = receipt.read_bytes()
            receipt.write_bytes(original + b"\n")
            with self.assertRaisesRegex(lab._Stop, "trusted ticket"):
                lab.inspect_recovery(b.ticket)
            receipt.write_bytes(a.fs.path("host/recovery.json").read_bytes())
            wrong = lab.RecoveryTicket(b.ticket.fixture, a.ticket.receipt_sha256)
            with self.assertRaisesRegex(lab._Stop, "invalid recovery receipt"):
                lab.inspect_recovery(wrong)
            record = json.loads(original)
            record["plan"]["before"]["MP4"] = record["plan"]["before"]["DATABASE"]
            data = json.dumps(record).encode()
            receipt.write_bytes(data)
            with self.assertRaisesRegex(lab._Stop, "invalid recovery plan identities"):
                lab.inspect_recovery(lab.RecoveryTicket(b.ticket.fixture, lab._hash(data)))

    def test_swapped_directory_and_oversize_receipt_are_rejected(self):
        with lab._trial() as t:
            work = t.fs.root / "fixture" / "work"
            held = work.with_name("saved-recovery-work")
            work.rename(held)
            work.mkdir()
            try:
                with self.assertRaisesRegex(lab._Stop, "directory identity changed"):
                    lab.inspect_recovery(t.ticket)
            finally:
                work.rmdir()
                held.rename(work)
            t.fs.path("host/recovery.json").write_bytes(b"0"*(lab._RECEIPT_LIMIT + 1))
            with self.assertRaisesRegex(lab._Stop, "outside size"):
                lab.inspect_recovery(t.ticket)

    def test_reinspection_does_not_write_or_unlock_even_with_complete_evidence(self):
        with lab._trial() as t:
            t.execute()
            reads = []
            enabled = True

            def audit(event, args):
                if not enabled:
                    return
                self.assertNotIn(event, ("os.mkdir", "os.remove", "os.rename", "os.rmdir",
                                         "xavc.ntfs_lab.replacefile"))
                if event == "open":
                    path, _mode, flags = args
                    if isinstance(path, (bytes, str)) and Path(os.fsdecode(path)).is_relative_to(t.fs.root):
                        self.assertFalse(flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC))
                        reads.append(path)

            sys.addaudithook(audit)
            try:
                report = lab.inspect_recovery(t.ticket)
            finally:
                enabled = False
            self.assertTrue(reads)
            self.assertTrue(report["observed_complete"])
            self.assertTrue(report["locked"])
            self.assertNotIn("success", report)
            self.assertFalse(hasattr(lab._reader_from_ticket(t.ticket).fs, "write"))

    def test_replaced_journal_and_oversize_media_never_look_complete(self):
        with lab._trial() as t:
            t.execute()
            target = t.fs.path("fixture/clip.mp4")
            target.write_bytes(b"0"*(lab._EVIDENCE_LIMIT + 1))
            report = lab.inspect_recovery(t.ticket)
            self.assertFalse(report["observed_complete"])
            self.assertEqual(report["targets"]["MP4"], lab.UNKNOWN)
            self.assertIn("oversize", report["evidence"]["MP4"]["target"]["error"])
            log = t.fs.path("host/events")
            original = log.with_name("saved-journal")
            log.rename(original)
            try:
                log.write_bytes(original.read_bytes())
                report = lab.inspect_recovery(t.ticket)
                self.assertFalse(report["observed_complete"])
                self.assertEqual(report["journal_error"], "foreign journal")
            finally:
                log.unlink(missing_ok=True)
                original.rename(log)

    def test_sealed_receipt_is_not_a_substitute_for_the_journal_plan(self):
        for kind in ("missing", "empty", "torn", "foreign-plan"):
            with self.subTest(kind=kind), lab._trial() as t:
                t.execute()
                log = t.fs.path("host/events")
                if kind == "missing":
                    log.unlink()
                elif kind == "empty":
                    log.write_bytes(b"")
                elif kind == "torn":
                    log.write_bytes(b'{"event":')
                else:
                    plan = json.loads(log.read_bytes().splitlines()[0])
                    plan["binding"]["sha256"] = "0"*64
                    log.write_bytes(json.dumps(plan).encode() + b"\n")
                report = lab.inspect_recovery(t.ticket)
                self.assertTrue(report["locked"])
                self.assertFalse(report["observed_complete"])
                self.assertTrue(report["journal_error"])
                self.assertFalse(report["evidence"])
                self.assertEqual(set(report["targets"].values()), {lab.UNKNOWN})


class AdmissionTests(unittest.TestCase):
    def test_same_byte_foreign_lock_is_refused_without_a_journal_append(self):
        with lab._trial() as t:
            lock = t.fs.path(lab._WRITER_LOCK)
            original = lock.with_name("saved-writer-lock")
            lock.rename(original)
            try:
                lock.write_bytes(original.read_bytes())
                with self.assertRaisesRegex(lab._AdmissionError, "foreign writer lock"):
                    t.execute(report_failure=True)
                report = t.inspect()
                self.assertEqual(report["writer_lock"], lab.UNKNOWN)
                self.assertEqual(report["attempt"], "absent")
                self.assertEqual([e["event"] for e in report["events"]], ["plan"])
            finally:
                lock.unlink(missing_ok=True)
                original.rename(lock)

    def test_marker_flush_error_stops_before_io_and_prevents_replay(self):
        with lab._trial() as t:
            with patch.object(lab.os, "fsync", side_effect=OSError("claim flush failed")):
                with self.assertRaisesRegex(lab._AdmissionError, "claim flush failed"):
                    t.execute(report_failure=True)
            report = t.inspect()
            self.assertFalse(t.started)
            self.assertEqual([e["event"] for e in report["events"]], ["plan"])
            self.assertEqual(set(report["targets"].values()), {lab.ORIGINAL})
            with self.assertRaisesRegex(lab._AdmissionError, "already claimed"):
                t.execute(report_failure=True)
            self.assertEqual(t.inspect(), report)

    def test_receipt_or_used_journal_cannot_start_even_without_an_attempt_marker(self):
        for bad in ("receipt", "journal"):
            with self.subTest(bad=bad), lab._trial() as t:
                if bad == "receipt":
                    t.fs.path(lab._RECEIPT).unlink()
                    message = "receipt unavailable"
                else:
                    _forge_journal_row(t, "stopped", reason="previous stop", checkpoint=None)
                    message = "journal is not an unused plan"
                observed = t.inspect()
                with self.assertRaisesRegex(lab._AdmissionError, message):
                    t.execute(report_failure=True)
                self.assertEqual(t.inspect(), observed)
                self.assertEqual(observed["attempt"], "absent")
                self.assertFalse(t.started)

    def test_missing_claim_marker_cannot_look_complete_to_a_fresh_reader(self):
        with lab._trial() as t:
            t.execute()
            self.assertTrue(t.inspect()["success"])
            t.fs.path(lab._ATTEMPT).unlink()
            report = lab.inspect_recovery(t.ticket)
            self.assertEqual(report["attempt"], "absent")
            self.assertEqual(set(report["targets"].values()), {lab.COMMITTED})
            self.assertFalse(report["observed_complete"])
            self.assertTrue(report["locked"])

    def test_completed_attempt_cannot_be_replayed_or_appended_to(self):
        with lab._trial() as t:
            stale = copy.copy(t)
            t.execute()
            report = t.inspect()
            self.assertTrue(report["success"])
            with self.assertRaisesRegex(lab._AdmissionError, "cannot append without"):
                stale.log("stopped", reason="not my attempt", checkpoint=None)
            with self.assertRaisesRegex(lab._AdmissionError, "already claimed"):
                stale.execute(report_failure=True)
            self.assertEqual(t.inspect(), report)

    def test_report_stays_locked_if_unlock_raises_after_terminal_record(self):
        release_count = 0
        call_lock = lab._file_lock

        def release_then_raise(stream, *, acquire):
            nonlocal release_count
            call_lock(stream, acquire=acquire)
            if not acquire:
                release_count += 1
                if release_count == 2:
                    raise OSError("injected lock release report failure")

        with patch.object(lab, "_file_lock", side_effect=release_then_raise):
            report = lab.run_lab()
        self.assertEqual(report["events"][-1]["event"], "success")
        self.assertFalse(report["success"])
        self.assertTrue(report["locked"])
        self.assertEqual(report["execution_error"], "injected lock release report failure")


@unittest.skipUnless(os.name == "nt", "native Windows filesystem laboratory")
class NativeTransactionTests(unittest.TestCase):
    def setUp(self):
        try:
            lab._ntfs_identity(lab._base())
        except lab._Stop as exc:
            self.skipTest(str(exc))

    def test_both_catalogs_use_native_call_and_confirm_return_with_readback(self):
        calls = []
        enabled = True

        def audit(event, args):
            if enabled and event == "xavc.ntfs_lab.replacefile":
                calls.append(tuple(map(Path, args)))

        sys.addaudithook(audit)
        try:
            with patch.object(lab._Files, "move", side_effect=AssertionError("unexpected fallback")):
                report = lab.run_ntfs_lab()
        finally:
            enabled = False
        self.assertTrue(report["success"])
        self.assertFalse(report["locked"])
        self.assertEqual(report["replacement"], lab._NTFS)
        self.assertFalse(report["residues"])
        self.assertIsNone(report["journal_error"])
        self.assertEqual(len(calls), 2)
        root = calls[0][0].parent.parent
        self.assertEqual(root.parent, lab._base())
        self.assertTrue(root.name.startswith("xavc-txn-"))
        self.assertFalse(root.exists())
        events = report["events"]
        for key, paths in zip(lab.CATALOGS, calls):
            self.assertEqual(paths, tuple(root/name for name in lab._names(key)))
            intent, owned, status, done = (e for e in events if e.get("step") == key)
            self.assertEqual(status, dict(job=events[0]["job"], event="native_replace",
                                          step=key, api="ReplaceFileW", flags=0, ok=True, winerror=0))
            self.assertEqual(done["observed"], dict(target=owned["signature"], stage=None,
                                                    backup=intent["before"]))

    def test_real_win32_sharing_violation_locks_at_each_catalog(self):
        for key in lab.CATALOGS:
            with self.subTest(key=key):
                report = lab.run_ntfs_lab(fault=lab.Fault(key, "staged", "deny_delete_sharing"))
                self.assertTrue(report["locked"])
                self.assertIsNone(report["journal_error"])
                self.assertEqual(report["targets"][key], lab.ORIGINAL)
                self.assertEqual(report["residues"][key+".stage"], "expected")
                self.assertNotIn(key+".backup", report["residues"])
                status, stopped = report["events"][-2:]
                self.assertEqual((status["event"], status["step"], status["ok"], status["winerror"]),
                                 ("native_replace", key, False, 32))
                self.assertEqual(stopped["event"], "stopped")
                self.assertTrue(all(not e.get("step", "").startswith("clean:") for e in report["events"]))
                self.assertEqual(report["targets"]["MEDIAPRO"],
                                 lab.ORIGINAL if key == "MEDIAPRO" else lab.COMMITTED)
                self.assertEqual(report["targets"]["DATABASE"], lab.ORIGINAL)

    def test_native_preflight_does_not_overwrite_an_occupied_backup(self):
        with lab._trial(replacement=lab._NTFS) as t:
            checkpoint = t.point
            backup = "fixture/work/MEDIAPRO.bak"

            def fill(step, point):
                checkpoint(step, point)
                if (step, point) == ("MEDIAPRO", "staged"):
                    t.fs.write(backup, b"foreign work name")

            with patch.object(t, "point", fill), self.assertRaisesRegex(lab._Stop, "occupied backup"):
                t.execute()
            self.assertEqual(t.fs.path(backup).read_bytes(), b"foreign work name")
            report = t.inspect()
            self.assertEqual(report["targets"]["MEDIAPRO"], lab.ORIGINAL)
            self.assertEqual(report["residues"]["MEDIAPRO.backup"], lab.UNKNOWN)
            self.assertTrue(report["locked"])
            self.assertFalse(any(e["event"] == "native_replace" for e in report["events"]))

    def test_volume_identity_mismatch_stops_before_the_native_call(self):
        with lab._trial(replacement=lab._NTFS) as t:
            work = t.fs.root / "fixture" / "work"
            actual = lab._ntfs_identity

            def mismatch(path):
                identity = actual(path)
                return (identity[0], identity[1] ^ 1) if path == work else identity

            with patch.object(lab, "_ntfs_identity", side_effect=mismatch):
                with self.assertRaisesRegex(lab._Stop, "not on the bound NTFS volume"):
                    t.execute()
            report = t.inspect()
            self.assertTrue(report["locked"])
            self.assertEqual(report["targets"]["MEDIAPRO"], lab.ORIGINAL)
            self.assertEqual(report["residues"], {"MEDIAPRO.stage": "expected"})
            self.assertFalse(any(e["event"] == "native_replace" for e in report["events"]))

    def test_native_space_budget_keeps_backup_and_directory_allowances(self):
        report = lab.run_ntfs_lab()
        self.assertTrue(report["success"])
        measurements = report["capacity_checks"]
        cluster = measurements[0]["cluster"]
        host_sizes = (lab._JOURNAL_LIMIT, lab._RECEIPT_LIMIT, 32, 32)
        headroom = (2 + sum((n+cluster-1)//cluster for n in host_sizes))*cluster
        self.assertTrue(all(m["cluster"] == cluster and m["available"] >= m["required"]
                            for m in measurements))
        expected = {
            "host-preflight": 2, "host-backup:MEDIAPRO": 2, "host-backup:DATABASE": 1,
            "target-preflight": 11, "intent:MP4": 11, "create:MP4": 11,
            "intent:NRT": 10, "create:NRT": 10, "intent:JPG": 9, "create:JPG": 9,
            "intent:MEDIAPRO": 8, "create:MEDIAPRO": 8, "replace:MEDIAPRO": 7,
            "intent:DATABASE": 6, "create:DATABASE": 6, "replace:DATABASE": 5,
            "clean:MEDIAPRO:before-intent": 4, "clean:MEDIAPRO:before-removal": 4,
            "clean:DATABASE:before-intent": 4, "clean:DATABASE:before-removal": 4,
            "terminal:before-success": 4,
        }
        self.assertEqual([(m["phase"], m["required"]) for m in measurements],
                         [(phase, headroom + n*cluster) for phase, n in expected.items()])

    def test_host_budget_fails_before_making_the_local_backup_copies(self):
        with (patch.object(lab._Files, "capacity", return_value=(4096, 31*4096-1)),
              patch.object(lab._Files, "write", side_effect=AssertionError("unexpected fixture file write")),
              self.assertRaisesRegex(lab._Stop, "insufficient caller-available space at host-preflight")):
            lab.run_ntfs_lab()

    def test_native_space_decline_stops_before_media_or_catalog_mutation(self):
        cases = (
            (("NRT", "intent"), "create:NRT", 10, "NRT", {}),
            (("MEDIAPRO", "native_ready"), "replace:MEDIAPRO", 7, "MEDIAPRO",
             {"MEDIAPRO.stage": "expected"}),
        )
        for checkpoint, phase, clusters, key, residues in cases:
            with self.subTest(phase=phase), lab._trial(replacement=lab._NTFS) as t:
                native = t.fs.capacity

                def available():
                    cluster, free = native()
                    return cluster, t.host_headroom + clusters*cluster-1 if t.checkpoint == checkpoint else free

                with patch.object(t.fs, "capacity", available), self.assertRaisesRegex(lab._Stop, phase):
                    t.execute(report_failure=True)
                report = t.inspect()
                self.assertEqual(report["targets"]["MP4"], lab.COMMITTED)
                self.assertEqual(report["targets"][key], lab.ORIGINAL)
                self.assertEqual(report["targets"]["DATABASE"], lab.ORIGINAL)
                self.assertEqual(report["residues"], residues)
                self.assertTrue(report["locked"])
                self.assertEqual(report["events"][-1]["event"], "stopped")
                self.assertFalse(any(e["event"] == "native_replace" for e in report["events"]))
                self.assertEqual(t.capacity_checks[-1]["required"] - t.capacity_checks[-1]["available"], 1)

    def test_same_volume_total_is_required_before_claim_with_exact_boundary(self):
        with lab._trial(replacement=lab._NTFS) as t:
            cluster = t.host_cluster
            combined = 11*cluster + t.host_headroom
            # The synthetic host and target budgets individually fit.
            with patch.object(t.fs, "capacity", return_value=(cluster, combined-1)):
                with self.assertRaisesRegex(lab._AdmissionError, "target-preflight"):
                    t.execute(report_failure=True)
            report = t.inspect()
            self.assertEqual(report["attempt"], "absent")
            self.assertEqual([e["event"] for e in report["events"]], ["plan"])
            self.assertEqual(set(report["targets"].values()), {lab.ORIGINAL})
            with patch.object(t.fs, "capacity", return_value=(cluster, combined)):
                t.execute()
            self.assertTrue(t.inspect()["success"])

    def test_space_decline_at_next_step_does_not_append_its_intent(self):
        with lab._trial(replacement=lab._NTFS) as t:
            cluster, free = t.fs.capacity()

            def sample():
                return cluster, t.host_headroom + 10*cluster-1 if t.checkpoint == ("NRT", "before") else free

            with patch.object(t.fs, "capacity", sample), self.assertRaisesRegex(lab._Stop, "intent:NRT"):
                t.execute(report_failure=True)
            report = t.inspect()
            self.assertEqual(report["targets"]["NRT"], lab.ORIGINAL)
            self.assertFalse(any(e.get("step") == "NRT" for e in report["events"]))
            self.assertEqual(report["events"][-1]["event"], "stopped")

    def test_changed_geometry_after_intent_leaves_the_first_target_absent(self):
        with lab._trial(replacement=lab._NTFS) as t:
            cluster, free = t.fs.capacity()

            def geometry():
                return (cluster*2 if t.checkpoint == ("MP4", "intent") else cluster), free

            with patch.object(t.fs, "capacity", geometry), self.assertRaisesRegex(lab._Stop, "geometry changed"):
                t.execute()
            self.assertEqual(set(t.inspect()["targets"].values()), {lab.ORIGINAL})
            self.assertTrue(t.inspect()["locked"])

    def test_api_error_does_not_imply_rollback_or_permit_a_later_done(self):
        # Test injection: perform a real replacement, then substitute a failure code
        # for its success to exercise an ambiguous API result without claiming it occurs.
        real_call = lab._Files.native_replace_catalog

        def replace_with_error(files, key, *args, **kwargs):
            self.assertEqual(real_call(files, key, *args, **kwargs), (True, 0))
            return False, 1177

        with lab._trial(replacement=lab._NTFS) as t:
            with patch.object(lab._Files, "native_replace_catalog", replace_with_error):
                with self.assertRaisesRegex(lab._Stop, "1177"):
                    t.execute()
            report = t.inspect()
            self.assertTrue(report["locked"])
            self.assertEqual(report["targets"]["MEDIAPRO"], lab.COMMITTED)
            self.assertEqual(report["targets"]["DATABASE"], lab.ORIGINAL)
            self.assertEqual(report["residues"]["MEDIAPRO.backup"], "expected")
            self.assertEqual(report["events"][-1]["winerror"], 1177)
            _forge_journal_row(t, "done", step="MEDIAPRO", observed=t.observe("MEDIAPRO"))
            self.assertEqual(t.inspect()["journal_error"], "expected a stop after failed native replacement")


class TransactionTests(unittest.TestCase):
    def test_order_intents_readbacks_and_success(self):
        r = lab.run_lab()
        self.assertTrue(r["success"])
        self.assertFalse(r["locked"])
        self.assertFalse(r["residues"])
        self.assertEqual(set(r["targets"].values()), {lab.COMMITTED})
        events = r["events"]
        self.assertEqual(events[-1]["event"], "success")
        for event in ("intent", "done"):
            self.assertEqual([e["step"] for e in events if e["event"] == event],
                             ["MP4", "NRT", "JPG", "MEDIAPRO", "DATABASE",
                              "clean:MEDIAPRO", "clean:DATABASE"])
        for k in lab.ORDER:
            intent, owned, done = [e for e in events if e.get("step") == k]
            self.assertEqual(intent["binding"], events[0]["binding"])
            self.assertEqual(intent["before"], events[0]["before"][k])
            self.assertEqual(intent["after"], owned["signature"]["sha256"])
            self.assertEqual(done["observed"]["target"], owned["signature"])
            if k in lab.CATALOGS:
                self.assertEqual(done["observed"]["backup"], intent["before"])
                self.assertIsNone(done["observed"]["stage"])

    def test_crash_matrix_classifies_files_not_last_log(self):
        for index, key in enumerate(lab.ORDER):
            cases = {"before": lab.ORIGINAL, "intent": lab.ORIGINAL,
                     "created": lab.UNKNOWN if key in lab.MEDIA else lab.ORIGINAL,
                     "written": lab.COMMITTED, "done": lab.COMMITTED}
            if key in lab.CATALOGS:
                cases.update({"staged": lab.ORIGINAL, "backed-up": lab.UNKNOWN})
            for point, state in cases.items():
                with self.subTest(key=key, point=point):
                    r = lab.run_lab(fault=lab.Fault(key, point, "crash"))
                    self.assertEqual(list(r["targets"].values()), [lab.COMMITTED]*index
                                     + [state] + [lab.ORIGINAL]*(4-index))
                    self.assertTrue(r["locked"])
                    self.assertNotIn(r["events"][-1]["event"], {"stopped", "success"})
                    self.assertFalse(any(e.get("step") in lab.ORDER[index+1:]
                                         for e in r["events"]))

    def test_short_writes_and_disk_full_at_every_step(self):
        for i, key in enumerate(lab.ORDER):
            for kind in ("short", "full"):
                with self.subTest(key=key, kind=kind):
                    r = lab.run_lab(fault=lab.Fault(key, "intent", kind))
                    state = lab.UNKNOWN if key in lab.MEDIA and kind == "short" else lab.ORIGINAL
                    self.assertEqual(list(r["targets"].values()), [lab.COMMITTED]*i + [state]
                                     + [lab.ORIGINAL]*(4-i))
                    if kind == "short" and key in lab.CATALOGS:
                        self.assertEqual(r["residues"][f"{key}.stage"], lab.UNKNOWN)
                    self.assertTrue(r["locked"])
                    self.assertEqual(r["events"][-1]["event"], "stopped")
                    self.assertIn("short write" if kind == "short" else "full disk",
                                  r["events"][-1]["reason"])

    def test_error_codes_are_not_state(self):
        for code in ("1175", "1176", "1177"):
            for key in lab.CATALOGS:
                for point, state, residual in (
                        ("staged", lab.ORIGINAL, {"stage"}),
                        ("backed-up", lab.UNKNOWN, {"stage", "backup"}),
                        ("written", lab.COMMITTED, {"backup"})):
                    with self.subTest(code=code, key=key, point=point):
                        r = lab.run_lab(fault=lab.Fault(key, point, code))
                        self.assertTrue(r["locked"])
                        self.assertFalse(r["success"])
                        self.assertIn(code, r["events"][-1]["reason"])
                        self.assertEqual(r["targets"][key], state)
                        self.assertEqual({role for role in ("stage", "backup")
                                          if r["evidence"][key][role]}, residual)

    def test_swap_unplug_and_read_only_reinspection(self):
        for key in lab.ORDER:
            for kind in ("swap", "unplug"):
                with self.subTest(key=key, kind=kind), lab._trial(lab.Fault(key, "intent", kind)) as t:
                    alternate = t.fs.root / "alternate"
                    witness = t.fs.signature("alternate/session")
                    with self.assertRaises(lab._Stop):
                        t.execute()
                    self.assertEqual(set(t.inspect()["targets"].values()), {lab.UNKNOWN})
                    self.assertFalse(t.inspect()["evidence"])
                    self.assertEqual(list(alternate.iterdir()), [alternate / "session"])
                    self.assertEqual(t.fs.signature("alternate/session"), witness)
                    t.active = "fixture"  # Test-only reconnection.
                    before = t.inspect()
                    with self.assertRaises(lab._Stop):
                        t.execute()
                    self.assertEqual(t.inspect(), before)
                    self.assertEqual(before["targets"][key], lab.ORIGINAL)

    def test_cleanup_failures_and_lost_success_log(self):
        for key in lab.CATALOGS:
            for point in ("before", "intent", "removed", "done"):
                with self.subTest(key=key, point=point):
                    r = lab.run_lab(fault=lab.Fault("clean:"+key, point, "crash"))
                    self.assertTrue(r["locked"])
                    self.assertEqual(set(r["targets"].values()), {lab.COMMITTED})
                    self.assertEqual(key+".backup" in r["residues"], point in {"before", "intent"})

    def test_equal_hash_foreign_identity_and_torn_journal(self):
        with lab._trial() as t:
            t.execute()
            target = t.fs.path("fixture/clip.mp4")
            saved = target.with_name("saved")
            target.rename(saved)  # Keep the original alive; do not depend on inode reuse.
            try:
                t.fs.write("fixture/clip.mp4", lab.NEW["MP4"])
                self.assertEqual(t.inspect()["targets"]["MP4"], lab.UNKNOWN)
                self.assertTrue(t.inspect()["locked"])
            finally:
                target.unlink()
                saved.rename(target)
            with t.fs.path("host/events").open("ab") as out:
                out.write(b'{"event":')
            r = t.inspect()
            self.assertTrue(r["locked"])
            self.assertTrue(r["journal_error"])

    def test_malformed_complete_rows_cannot_grant_ownership(self):
        for mutation in ("missing-signature", "wrong-step", "early-success", "duplicate-fields",
                         "invalid-identity", "nested-overflow", "oversize"):
            with self.subTest(mutation=mutation), lab._trial(lab.Fault("MP4", "created", "crash")) as t:
                with self.assertRaises(lab._Crash):
                    t.execute()
                sig = t.fs.signature("fixture/clip.mp4")
                entry = {"job": t.job, "event": "owned", "step": "MP4", "signature": sig}
                if mutation == "missing-signature":
                    del entry["signature"]
                if mutation == "wrong-step":
                    entry["step"] = "NRT"
                if mutation == "early-success":
                    entry = {"job": t.job, "event": "success"}
                if mutation == "invalid-identity":
                    entry["signature"]["id"][0] = True
                line = json.dumps(entry).encode()
                if mutation == "duplicate-fields":
                    line = b'{"job":"other", ' + line[1:]
                if mutation == "nested-overflow":
                    line = b"[" * 1100 + b"]" * 1100
                if mutation == "oversize":
                    line = b" " * 5000 + line
                with t.fs.path("host/events").open("ab") as out:
                    out.write(line + b"\n")
                report = t.inspect()
                self.assertTrue(report["journal_error"])
                self.assertTrue(report["locked"])
                self.assertEqual(report["targets"]["MP4"], lab.UNKNOWN)
                self.assertEqual([e["event"] for e in report["events"]], ["plan", "intent"])

    def test_terminal_marker_checks_completion_order_and_journal_identity(self):
        fault = lab.Fault("clean:DATABASE", "removed", "crash")
        with lab._trial(fault) as t:
            with self.assertRaises(lab._Crash):
                t.execute()
            _forge_journal_row(t, "success")
            report = t.inspect()
            self.assertEqual(set(report["targets"].values()), {lab.COMMITTED})
            self.assertFalse(report["residues"])
            self.assertTrue(report["locked"])
            self.assertTrue(report["journal_error"])
        with lab._trial() as t:
            t.execute()
            _forge_journal_row(t, "success")
            self.assertTrue(t.inspect()["locked"])
        with lab._trial() as t:
            path = t.fs.path("host/events")
            replaced = path.with_name("original")
            path.rename(replaced)
            try:
                path.write_bytes(replaced.read_bytes())
                report = t.inspect()
                self.assertTrue(report["locked"])
                self.assertEqual(set(report["targets"].values()), {lab.UNKNOWN})
                self.assertEqual(report["journal_error"], "foreign journal")
            finally:
                path.unlink()
                replaced.rename(path)

    def test_missing_or_empty_journal_cannot_establish_ownership(self):
        for missing in (False, True):
            with self.subTest(missing=missing), lab._trial() as t:
                journal = t.fs.path("host/events")
                if missing:
                    journal.unlink()
                else:
                    journal.write_bytes(b"")
                report = t.inspect()
                self.assertTrue(report["locked"])
                self.assertTrue(report["journal_error"])
                self.assertEqual(report["events"], [])
                self.assertEqual(set(report["targets"].values()), {lab.UNKNOWN})

    def test_stopped_marker_rejects_additional_records(self):
        with lab._trial() as t:
            _forge_journal_row(t, "stopped", reason="test stop", checkpoint=["MP4", "before"])
            _forge_journal_row(t, "success")
            report = t.inspect()
            self.assertTrue(report["locked"])
            self.assertEqual(report["journal_error"], "record after terminal event")
            self.assertEqual([e["event"] for e in report["events"]], ["plan", "stopped"])

    def test_failed_journal_append_never_attempts_a_second_append(self):
        original_log = lab._Trial.log
        calls = []

        def short_log(trial, event, **fields):
            calls.append(event)
            if event == "owned":
                with trial.fs.path("host/events").open("ab") as out:
                    out.write(b'{"event":"own')
                raise lab._JournalError("short journal write")
            return original_log(trial, event, **fields)

        with patch.object(lab._Trial, "log", short_log):
            report = lab.run_lab()
        self.assertEqual(calls, ["plan", "intent", "owned"])
        self.assertEqual(report["journal_write_error"], "short journal write")
        self.assertTrue(report["journal_error"])
        self.assertTrue(report["locked"])
        self.assertEqual(report["targets"]["MP4"], lab.UNKNOWN)

    def test_complete_but_unflushed_row_does_not_grant_ownership_or_success(self):
        for event, committed in (("owned", lab.UNKNOWN), ("success", lab.COMMITTED)):
            with self.subTest(event=event), lab._trial() as t:
                original_log = t.log

                def log(name, **fields):
                    if name != event:
                        return original_log(name, **fields)
                    with patch.object(lab.os, "fsync", side_effect=OSError("flush failed")):
                        return original_log(name, **fields)

                with patch.object(t, "log", log), self.assertRaisesRegex(lab._JournalError, "flush failed"):
                    t.execute()
                journal = t.fs.path("host/events")
                self.assertEqual(json.loads(journal.read_bytes().splitlines()[-1])["event"], event)
                report = t.inspect()
                self.assertTrue(report["locked"])
                self.assertEqual(report["journal_error"], "flush failed")
                self.assertEqual(report["targets"]["MP4"], committed)
                self.assertNotEqual(report["events"][-1]["event"], event)
                reopened = lab.inspect_recovery(t.ticket)
                self.assertTrue(reopened["locked"])
                self.assertEqual(reopened["targets"]["MP4"], lab.COMMITTED)
                self.assertEqual(reopened["observed_complete"], event == "success")
                with self.assertRaisesRegex(lab._JournalError, "flush failed"):
                    t.log("stopped", reason="retry", checkpoint=None)

    def test_stop_record_flush_failure_is_returned_as_locked(self):
        original_log = lab._Trial.log
        calls = []

        def log(trial, event, **fields):
            calls.append(event)
            if event != "stopped":
                return original_log(trial, event, **fields)
            with patch.object(lab.os, "fsync", side_effect=OSError("flush failed")):
                return original_log(trial, event, **fields)

        with patch.object(lab._Trial, "log", log):
            report = lab.run_lab(fault=lab.Fault("MP4", "intent", "full"))
        self.assertEqual(calls, ["plan", "intent", "stopped"])
        self.assertTrue(report["locked"])
        self.assertEqual(report["journal_write_error"], "flush failed")
        self.assertEqual([e["event"] for e in report["events"]], ["plan", "intent"])

    def test_missing_catalog_backup_prevents_next_catalog_write(self):
        with lab._trial() as t:
            checkpoint = t.point

            def remove(step, point):
                checkpoint(step, point)
                if (step, point) == ("MEDIAPRO", "written"):
                    t.fs.path("fixture/work/MEDIAPRO.bak").unlink()

            with patch.object(t, "point", remove), self.assertRaisesRegex(lab._Stop, "readback"):
                t.execute()
            report = t.inspect()
            self.assertTrue(report["locked"])
            self.assertIsNone(report["journal_error"])
            self.assertEqual(report["targets"]["DATABASE"], lab.ORIGINAL)
            self.assertEqual(report["events"][-1]["step"], "MEDIAPRO")
            self.assertEqual(report["events"][-1]["event"], "owned")

    def test_unverified_fixture_setup_aborts_without_a_journal_plan(self):
        original_signature = lab._Files.signature
        for name in ("fixture/session", "fixture/DATABASE.BIN", "host/DATABASE.old", "host/events"):
            with self.subTest(name=name):
                def signature(files, rel):
                    return None if rel == name else original_signature(files, rel)

                with (patch.object(lab._Files, "signature", signature),
                      patch.object(lab._Trial, "log") as log,
                      self.assertRaisesRegex(lab._Stop, "file readback mismatch")):
                    lab.run_lab()
                log.assert_not_called()

    def test_missing_new_media_stops_before_ownership(self):
        with lab._trial() as t:
            checkpoint = t.point

            def remove(step, point):
                checkpoint(step, point)
                if (step, point) == ("MP4", "created"):
                    t.fs.path("fixture/clip.mp4").unlink()

            with patch.object(t, "point", remove), self.assertRaisesRegex(lab._Stop, "readback"):
                t.execute()
            report = t.inspect()
            self.assertTrue(report["locked"])
            self.assertEqual(report["targets"]["MP4"], lab.ORIGINAL)
            self.assertEqual([e["event"] for e in report["events"]], ["plan", "intent"])

    def test_missing_host_backup_stops_cleanup_and_locks_reinspection(self):
        with lab._trial() as t:
            checkpoint = t.point

            def remove(step, point):
                checkpoint(step, point)
                if (step, point) == ("clean:MEDIAPRO", "intent"):
                    t.fs.path("host/MEDIAPRO.old").unlink()

            with patch.object(t, "point", remove), self.assertRaisesRegex(lab._Stop, "backup"):
                t.execute()
            report = t.inspect()
            self.assertTrue(report["locked"])
            self.assertEqual(report["host_backups"]["MEDIAPRO"], lab.UNKNOWN)
            self.assertEqual(report["residues"]["MEDIAPRO.backup"], "expected")

        with lab._trial() as t:
            t.execute()
            self.assertTrue(t.inspect()["success"])
            backup = t.fs.path("host/DATABASE.old")
            saved = backup.with_name("saved")
            backup.rename(saved)
            try:
                t.fs.write("host/DATABASE.old", lab.OLD["DATABASE"])
                self.assertEqual(t.inspect()["host_backups"]["DATABASE"], lab.UNKNOWN)
            finally:
                backup.unlink(missing_ok=True)
                saved.rename(backup)
            backup.write_bytes(b"corrupt")
            report = t.inspect()
            self.assertTrue(report["locked"])
            self.assertEqual(report["host_backups"]["DATABASE"], lab.UNKNOWN)

    def test_cleanup_refuses_foreign_backup_even_with_the_expected_bytes(self):
        with lab._trial() as t:
            backup = t.fs.path("fixture/work/MEDIAPRO.bak")
            saved = backup.with_name("held")
            checkpoint = t.point

            def substitute(step, point):
                checkpoint(step, point)
                if (step, point) == ("clean:MEDIAPRO", "intent"):
                    backup.rename(saved)
                    t.fs.write("fixture/work/MEDIAPRO.bak", lab.OLD["MEDIAPRO"])

            try:
                with patch.object(t, "point", substitute), self.assertRaisesRegex(lab._Stop, "ownership"):
                    t.execute()
                r = t.inspect()
                self.assertEqual(r["residues"]["MEDIAPRO.backup"], lab.UNKNOWN)
                self.assertTrue(r["locked"])
                self.assertEqual(set(r["targets"].values()), {lab.COMMITTED})
            finally:
                if saved.exists():
                    backup.unlink(missing_ok=True)
                    saved.rename(backup)


if __name__ == "__main__":
    unittest.main()
