"""Native commit controls; all targets are newly created OS NTFS replicas."""
from contextlib import contextmanager
import hashlib
import json
import multiprocessing
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from xavcui import batch_commit as commit
from xavcui.snapshot import DB


@contextmanager
def _replica_card_binding(root, mount):
    real_volume_id = commit.volume_id

    def scope(path, expected=None):
        if path != root or expected != mount:
            raise AssertionError("test binding escaped its replica")
        return root, mount

    with patch.object(commit, "_card_scope", side_effect=scope), \
            patch.object(commit, "volume_id", side_effect=lambda p: (
                mount if p == root else real_volume_id(p))):
        yield


def _pause_card_commit(root, home, mount, args, checkpoint, ready):
    replace = commit.os.replace
    xml = root / (args["layout"] + "/MEDIAPRO.XML")
    target, pause_after = {
        "before-db": (root / DB, False),
        "before-xml": (xml, False),
        "after-xml": (xml, True),
    }[checkpoint]

    def replace_and_pause(source, destination):
        if destination != target:
            return replace(source, destination)
        if pause_after:
            replace(source, destination)
        ready.send(checkpoint)
        # The parent kills this process without unwinding the writer stack.
        ready.recv()
        raise AssertionError("writer was resumed instead of killed")

    with ready, _replica_card_binding(root, mount), \
            patch.object(commit.os, "replace", side_effect=replace_and_pause):
        report = commit.commit_card(root, home, expected_volume=mount, **args)
        ready.send(report)


@unittest.skipUnless(sys.platform == "win32", "Windows native replacement")
class BatchCommitTests(unittest.TestCase):
    def setup_replica(self, directory):
        root = commit.new_ntfs_replica()
        identity = commit._identity(root)

        def remove_fixture():
            path, _ = commit._scope(root)
            self.assertEqual((path.resolve(strict=True), commit._identity(path)), (root, identity))
            shutil.rmtree(path)

        self.addCleanup(remove_fixture)
        catalogs = (DB, "M4ROOT/MEDIAPRO.XML")
        targets = ("M4ROOT/CLIP/C0002.MP4", "M4ROOT/CLIP/C0002M01.XML",
                   "M4ROOT/THMBNL/C0002T01.JPG", *catalogs)
        payloads = {}
        before = {}
        for i,name in enumerate(targets):
            source = directory/f"payload-{i}"
            source.write_bytes(f"candidate {name}\n".encode())
            payloads[name] = commit.Payload(source, source.stat().st_size, commit._sha(source)[2])
            target = root/name
            target.parent.mkdir(parents=True, exist_ok=True)
            if name in catalogs:
                data = f"original {name}\n".encode()
                target.write_bytes(data)
                before[name] = hashlib.sha256(data).hexdigest()
        args = dict(layout="M4ROOT", clips=("C0002",), payloads=payloads, before=before)
        return root, catalogs, args

    def test_success_records_complete_and_keeps_both_old_catalogs(self):
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            root, catalogs, args = self.setup_replica(directory)
            report = commit.commit_ntfs_replica(root, directory, **args)
            self.assertEqual(report["status"], "verified", report)
            for name,spec in args["payloads"].items():
                self.assertEqual(commit._sha(root/name)[1:], (spec.size,spec.sha256))
            rows = [json.loads(line) for line in report["journal"].read_text().splitlines()]
            self.assertEqual([r["target"] for r in rows if r["event"] == "replace"], list(catalogs))
            self.assertEqual(rows[-1]["event"], "complete")
            for i,name in enumerate(catalogs):
                self.assertEqual(commit._sha(Path(rows[0]["stage"])/f"catalog-{i}.old")[2],
                                 args["before"][name])
                self.assertEqual(commit._sha(directory/rows[0]["host_backups"][name])[2],
                                 args["before"][name])

    def test_denied_second_catalog_is_not_reported_complete_or_repaired(self):
        import win32con
        import win32file

        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            root, catalogs, args = self.setup_replica(directory)
            held = []

            def refuse_second(name, target):
                if name == catalogs[1]:
                    held.append(win32file.CreateFile(str(target), win32con.GENERIC_READ,
                                                     win32con.FILE_SHARE_READ, None,
                                                     win32con.OPEN_EXISTING, 0, None))

            try:
                report = commit.commit_ntfs_replica(root, directory, fault=refuse_second, **args)
            finally:
                for handle in held:
                    handle.Close()
            self.assertEqual(report["status"], "stopped", report)
            self.assertTrue(held)
            rows = [json.loads(line) for line in report["journal"].read_text().splitlines()]
            self.assertEqual(rows[-1]["event"], "replace")
            first = next(r for r in rows if r["event"] == "replaced")
            self.assertEqual(commit._sha(root/catalogs[0])[2], args["payloads"][catalogs[0]].sha256)
            self.assertEqual(commit._sha(root/catalogs[1])[2], args["before"][catalogs[1]])
            _,n,digest = first["readback"]
            self.assertEqual(commit.classify_file(root/catalogs[0], None, first["readback"]), "candidate")
            self.assertEqual(commit.classify_file(root/catalogs[0], None, ((4,5),n,digest)), "unknown")
            self.assertEqual(commit._sha(Path(rows[0]["stage"])/"catalog-0.old")[2],
                             args["before"][catalogs[0]])
            with self.assertRaisesRegex(ValueError, "catalog baseline mismatch"):
                commit.commit_ntfs_replica(root, directory, **args)

    def test_collision_refusal_keeps_original_bytes(self):
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            root, _, args = self.setup_replica(directory)
            occupied = root/"M4ROOT/CLIP/C0002.MP4"
            occupied.write_bytes(b"pre-existing")
            with self.assertRaisesRegex(ValueError, "occupied"):
                commit.commit_ntfs_replica(root, directory, **args)
            self.assertEqual(occupied.read_bytes(), b"pre-existing")
            self.assertFalse((root/commit.PENDING).exists())

    def test_changed_input_never_appears_as_final_media(self):
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            root, catalogs, args = self.setup_replica(directory)
            copy_new = commit._copy_new

            def changed(incoming, target, expected, **kwargs):
                if target.name == "media-0.new":
                    incoming.write_bytes(b"!"*expected[0])
                return copy_new(incoming, target, expected, **kwargs)

            with patch.object(commit, "_copy_new", side_effect=changed):
                report = commit.commit_ntfs_replica(root, directory, **args)
            self.assertEqual(report["status"], "stopped", report)
            self.assertIn("source changed before copy", report["error"])
            self.assertFalse((root/"M4ROOT/CLIP/C0002.MP4").exists())
            self.assertEqual([commit._sha(root/x)[2] for x in catalogs],
                             [args["before"][x] for x in catalogs])
            with self.assertRaisesRegex(ValueError, "already been claimed"):
                # Restore the local input; the incomplete experiment must not be resumed.
                source = args["payloads"]["M4ROOT/CLIP/C0002.MP4"].path
                source.write_bytes(b"candidate M4ROOT/CLIP/C0002.MP4\n")
                commit.commit_ntfs_replica(root, directory, **args)

    def test_card_strategy_uses_python_replace_with_separate_backups(self):
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            root, catalogs, args = self.setup_replica(directory)
            actual_volume_id = commit.volume_id
            real_mount = actual_volume_id(root)
            mount = (real_mount[0], real_mount[1]+1)
            # Exercise the Windows filesystem calls on a disposable directory.
            with patch.object(commit, "volume_id", side_effect=lambda p: (
                mount if p == root else actual_volume_id(p)
            )), patch.object(commit, "_card_scope", return_value=(root, mount)), \
                patch.object(commit, "_replace_windows", side_effect=AssertionError("wrong API")):
                result = commit._commit(root, mount, root, directory, physical=True, **args)
            self.assertEqual(result["status"], "verified", result)
            rows = [json.loads(line) for line in result["journal"].read_text().splitlines()]
            self.assertEqual(rows[0]["method"], "os.replace")
            self.assertIn("T", rows[0]["at"])
            self.assertFalse(Path(rows[0]["stage"]).exists())
            self.assertEqual(rows[-1]["event"], "complete")
            self.assertFalse(list(directory.glob("*.pending")))
            for name in catalogs:
                self.assertEqual(commit._sha(root/name)[2], args["payloads"][name].sha256)
                self.assertEqual(commit._sha(directory/rows[0]["host_backups"][name])[2],
                                 args["before"][name])

    def test_card_strategy_keeps_claim_and_backup_on_second_replace_failure(self):
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            root, catalogs, args = self.setup_replica(directory)
            actual_volume_id = commit.volume_id
            real_mount = actual_volume_id(root)
            mount = (real_mount[0], real_mount[1]+1)
            replace = commit.os.replace

            def fail_second(stage, destination):
                if destination == root/catalogs[1]:
                    raise PermissionError("replacement blocked")
                replace(stage, destination)

            with patch.object(commit, "volume_id", side_effect=lambda p: (
                mount if p == root else actual_volume_id(p)
            )), patch.object(commit, "_card_scope", return_value=(root, mount)), \
                patch.object(commit.os, "replace", side_effect=fail_second):
                result = commit._commit(root, mount, root, directory, physical=True, **args)
            self.assertEqual(result["status"], "stopped", result)
            rows = [json.loads(line) for line in result["journal"].read_text().splitlines()]
            self.assertEqual(rows[-1]["event"], "replace")
            self.assertEqual(rows[-1]["target"], catalogs[1])
            self.assertTrue(Path(rows[0]["stage"]).is_dir())
            self.assertTrue(list(directory.glob("*.pending")))
            self.assertEqual(commit._sha(root/catalogs[0])[2], args["payloads"][catalogs[0]].sha256)
            self.assertEqual(commit._sha(root/catalogs[1])[2], args["before"][catalogs[1]])

    def test_card_strategy_survives_hard_kill_without_rollback_or_false_success(self):
        import win32api
        import win32file

        for folder in (Path(win32api.GetWindowsDirectory()) / "Temp",
                       Path(tempfile.gettempdir())):
            folder = folder.resolve(strict=True)
            self.assertNotIn(folder.drive.casefold(), ("", "f:", "g:"))
            self.assertEqual(win32file.GetDriveType(folder.anchor), 3)  # DRIVE_FIXED
            self.assertEqual(win32api.GetVolumeInformation(folder.anchor)[-1], "NTFS")

        ctx = multiprocessing.get_context("spawn")
        for checkpoint, new_count, pending_catalogs in (
            ("before-db", 0, {"catalog-0.new", "catalog-1.new"}),
            ("before-xml", 1, {"catalog-1.new"}),
            ("after-xml", 2, set()),
        ):
            with self.subTest(checkpoint=checkpoint), tempfile.TemporaryDirectory() as temp:
                home = Path(temp).resolve(strict=True)
                root, catalogs, args = self.setup_replica(home)
                # Only the binding is synthetic; publication uses the real OS calls.
                mount = (str(root), commit.volume_id(root)[1] + 1)
                before = {name: (root / name).read_bytes() for name in catalogs}
                parent, child = ctx.Pipe()
                with parent, child:
                    process = ctx.Process(target=_pause_card_commit,
                                          args=(root, home, mount, args, checkpoint, child))
                    process.start()
                    child.close()
                    try:
                        self.assertTrue(parent.poll(30), "writer did not reach the barrier")
                        self.assertEqual(parent.recv(), checkpoint)
                    finally:
                        if process.is_alive():
                            process.kill()
                        process.join(15)
                    self.assertIsNotNone(process.exitcode, "terminated writer did not exit")
                    self.assertNotEqual(process.exitcode, 0)
                    process.close()

                journal, = home.glob("batch-*.jsonl")
                rows = [json.loads(line) for line in journal.read_text().splitlines()]
                intent = rows[0]
                self.assertEqual(intent["method"], "os.replace")
                self.assertEqual(rows[-1]["event"], "replace")
                self.assertEqual(rows[-1]["target"], catalogs[int(checkpoint != "before-db")])
                self.assertNotIn("complete", {r["event"] for r in rows})
                self.assertEqual([r["target"] for r in rows if r["event"] == "replaced"],
                                 list(catalogs[:min(new_count, 1)]))
                claim, = home.glob("*.pending")
                self.assertEqual(claim.read_text(), intent["transaction"])
                self.assertEqual({p.name for p in Path(intent["stage"]).iterdir()},
                                 pending_catalogs)
                for i, name in enumerate(catalogs):
                    self.assertEqual((home / intent["host_backups"][name]).read_bytes(),
                                     before[name])
                    expected = args["payloads"][name].path.read_bytes() if i < new_count else before[name]
                    self.assertEqual((root / name).read_bytes(), expected)
                for name, payload in args["payloads"].items():
                    if name not in catalogs:
                        self.assertEqual((root / name).read_bytes(), payload.path.read_bytes())

                # Use unused media names and correct current baselines so it is the
                # retained claim that prevents another public commit.
                retry = {
                    "layout": args["layout"], "clips": ("C0003",),
                    "before": {name: commit._sha(root / name)[2] for name in catalogs},
                    "payloads": {},
                }
                for name, payload in args["payloads"].items():
                    if name not in catalogs:
                        retry["payloads"][name.replace("C0002", "C0003")] = payload
                    else:
                        source = home / (payload.path.name + "-retry")
                        data = b"another candidate"
                        source.write_bytes(data)
                        retry["payloads"][name] = commit.Payload(
                            source, len(data), hashlib.sha256(data).hexdigest())
                with _replica_card_binding(root, mount):
                    with self.assertRaisesRegex(ValueError, "already been claimed"):
                        commit.commit_card(root, home, expected_volume=mount, **retry)
                self.assertEqual(list(home.glob("batch-*.jsonl")), [journal])
                self.assertFalse(any((root / name).exists() for name in retry["payloads"]
                                     if name not in catalogs))

    def test_discard_removes_only_verified_precommit_staging(self):
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            root, catalogs, args = self.setup_replica(directory)
            actual_volume_id = commit.volume_id
            real_mount = actual_volume_id(root)
            mount = (real_mount[0], real_mount[1]+1)
            replace = commit.os.replace

            def fail_first(_stage, _destination):
                if _stage.name == "media-0.new":
                    raise PermissionError("placement blocked")
                replace(_stage, _destination)

            with patch.object(commit, "volume_id", side_effect=lambda p: (
                mount if p == root else actual_volume_id(p)
            )), patch.object(commit, "_card_scope", return_value=(root, mount)), \
                patch.object(commit.os, "rename", side_effect=fail_first):
                result = commit._commit(root, mount, root, directory, physical=True, **args)
            rows = [json.loads(line) for line in result["journal"].read_text().splitlines()]
            transaction = rows[0]["transaction"]
            stage = Path(rows[0]["stage"])
            with patch.object(commit, "_card_scope", return_value=(root, mount)):
                removed = commit.discard_failed_staging(root, directory, transaction)
            self.assertEqual(removed["transaction"], transaction)
            self.assertFalse(stage.exists())
            self.assertFalse(list(directory.glob("*.pending")))
            for name in catalogs:
                self.assertEqual(commit._sha(root/name)[2], args["before"][name])

    def test_discard_refuses_after_publication(self):
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            root, catalogs, args = self.setup_replica(directory)
            actual_volume_id = commit.volume_id
            real_mount = actual_volume_id(root)
            mount = (real_mount[0], real_mount[1]+1)
            with patch.object(commit, "volume_id", side_effect=lambda p: (
                mount if p == root else actual_volume_id(p)
            )), patch.object(commit, "_card_scope", return_value=(root, mount)):
                result = commit._commit(root, mount, root, directory, physical=True, **args)
                transaction = json.loads(result["journal"].read_text().splitlines()[0])["transaction"]
                with self.assertRaisesRegex(ValueError, "already reached publication"):
                    commit.discard_failed_staging(root, directory, transaction)
