"""Native Win32 control using only newly created NTFS fixtures, not exFAT."""
from __future__ import annotations

import ctypes
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from ctypes import wintypes
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))


@unittest.skipUnless(sys.platform=="win32","Windows control only")
class NativeReplacementControl(unittest.TestCase):
    def setUp(self):
        import win32api
        from xavcui.paths import real_root, volume_id
        lib=ctypes.WinDLL("kernel32",use_last_error=True)
        buffer=ctypes.create_unicode_buffer(32768)
        system_windows = lib.GetSystemWindowsDirectoryW
        system_windows.argtypes = (wintypes.LPWSTR, wintypes.UINT)
        system_windows.restype = wintypes.UINT
        length=system_windows(buffer,len(buffer))
        if not 0<length<len(buffer):
            raise ctypes.WinError(ctypes.get_last_error())
        os_root=real_root(Path(buffer.value))
        host=real_root(os_root/"Temp")
        identity=volume_id(host)
        self.assertEqual(identity, volume_id(os_root), "Windows Temp is not on the bound OS volume")
        if win32api.GetVolumeInformation(identity[0])[-1]!="NTFS":
            self.skipTest("Windows-managed temporary directory is not NTFS")
        temporary=tempfile.TemporaryDirectory(prefix="xavc-native-control-", dir=host)
        self.addCleanup(temporary.cleanup)
        root=Path(temporary.name)
        self.assertEqual(volume_id(root),identity)
        self.root, self.volume = root, identity
        self.original=root/"live"/"catalog"
        self.staged=root/"stage"/"candidate"
        self.backup=root/"backup"/"prior"
        self.old=b"old-data"
        self.new=b"new-data"
        self.backup.parent.mkdir()
        self._exclusive(self.original,self.old)
        self._exclusive(self.staged,self.new)
        self.directories = self._directory_binding()
        self.lib=lib
        self.replace=self.lib.ReplaceFileW
        self.replace.argtypes=[wintypes.LPCWSTR]*3+[wintypes.DWORD,wintypes.LPVOID,wintypes.LPVOID]
        self.replace.restype=wintypes.BOOL

    def _exclusive(self,path,data):
        path.parent.mkdir(exist_ok=True)
        with path.open("xb") as file:
            file.write(data)
            file.flush()
            os.fsync(file.fileno())

    def _directory_binding(self):
        from xavcui.paths import real_root, volume_id

        binding = {}
        for path in (self.root, self.original.parent, self.staged.parent, self.backup.parent):
            self.assertEqual(real_root(path), path)
            self.assertEqual(volume_id(path), self.volume, f"Changed fixture volume: {path.name}")
            info = path.stat(follow_symlinks=False)
            self.assertTrue(info.st_dev and info.st_ino, f"Unavailable directory identity: {path.name}")
            binding[path] = (info.st_dev, info.st_ino)
        return binding

    def swap(self):
        self.assertEqual(self._directory_binding(), self.directories, "Changed fixture directory")
        with self.assertRaises(FileNotFoundError):
            self.backup.lstat()
        ctypes.set_last_error(0)
        ok=self.replace(str(self.original),str(self.staged),str(self.backup),0,None,None)
        error = 0 if ok else ctypes.get_last_error()
        self.assertEqual(self._directory_binding(), self.directories, "Changed fixture directory")
        return bool(ok), error

    def _verified_swap(self):
        from identity_evidence import CHANNELS, ROLES, observe_placement
        from win32_identity_probe import observe_path

        paths = (self.original, self.staged, self.backup)
        before = {p: observe_path(p) for p in paths}
        self.assertIsNone(before[self.backup])
        self.assertEqual(before[self.original]["sha256"], hashlib.sha256(self.old).hexdigest())
        self.assertEqual(before[self.staged]["sha256"], hashlib.sha256(self.new).hexdigest())
        self.assertEqual(self.swap(),(True,0))
        after = {p: observe_path(p) for p in paths}
        self.assertEqual(after, dict(zip(paths, (before[self.staged], None, before[self.original]))))
        observed = observe_placement(dict(zip(ROLES, before.values())), dict(zip(ROLES, after.values())))
        self.assertEqual(observed["payload_layout"], "incoming_installed")
        self.assertEqual(observed["by_channel"], dict.fromkeys(CHANNELS, "consistent"))
        self._distinct(before[self.original], before[self.staged])
        return before

    def test_swap_and_readback_with_backup(self):
        from identity_evidence import CHANNELS, ROLES, observe_placement

        before = self._verified_swap()
        worker = """
import json, sys
from pathlib import Path
sys.path[:0] = (sys.argv[1], sys.argv[2])
from win32_identity_probe import observe_path
root = Path(sys.argv[3])
print(json.dumps([observe_path(root / name) for name in
                  ('live/catalog', 'stage/candidate', 'backup/prior')]))
"""
        test_dir = Path(__file__).resolve().parent
        result = subprocess.run(
            [sys.executable, "-I", "-B", "-c", worker, str(test_dir.parent), str(test_dir),
             str(self.root)],
            cwd=self.backup.parent, check=True, capture_output=True, timeout=15,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        reopened = json.loads(result.stdout)
        self.assertEqual(reopened, [before[self.staged], None, before[self.original]])
        independent = observe_placement(dict(zip(ROLES, before.values())), dict(zip(ROLES, reopened)))
        self.assertEqual(independent["payload_layout"], "incoming_installed")
        self.assertEqual(independent["by_channel"], dict.fromkeys(CHANNELS, "consistent"))

    def test_same_directory_positive_control(self):
        self.staged = self.original.with_name("candidate")
        self.backup = self.original.with_name("prior")
        self._exclusive(self.staged, self.new)
        self.directories = self._directory_binding()
        self._verified_swap()

    def test_attribute_probe_cannot_request_data_read_or_mutation(self):
        import ntsecuritycon
        import win32con
        import win32file
        from win32_identity_probe import observe_attributes, observe_path

        expected = observe_path(self.original)
        with patch("win32_identity_probe.win32file.CreateFile", wraps=win32file.CreateFile) as create:
            actual = observe_attributes(self.original)
        create.assert_called_once_with(
            str(self.original), ntsecuritycon.FILE_READ_ATTRIBUTES,
            win32con.FILE_SHARE_READ | win32con.FILE_SHARE_WRITE | win32con.FILE_SHARE_DELETE,
            None, win32con.OPEN_EXISTING, win32file.FILE_FLAG_OPEN_REPARSE_POINT, None,
        )
        self.assertEqual(actual, {k: v for k, v in expected.items() if k not in ("sha256", "python_handle")})

    def _distinct(self, left, right):
        for key in ("python_path", "python_handle"):
            self.assertEqual(left[key]["status"], "ok", left[key])
            self.assertEqual(right[key]["status"], "ok", right[key])
            self.assertEqual(left[key]["device"], right[key]["device"], key)
            self.assertNotEqual(left[key]["inode"], right[key]["inode"], key)
        for key, field in (("legacy", "file_index"), ("file_id_info", "file_id")):
            self.assertEqual(left[key]["status"], "ok", left[key])
            self.assertEqual(right[key]["status"], "ok", right[key])
            self.assertEqual(left[key]["volume_serial"], right[key]["volume_serial"], key)
            self.assertNotEqual(left[key][field], right[key][field], key)

    def test_byte_identical_file_is_not_the_same_object(self):
        from win32_identity_probe import observe_path

        other = self.original.with_name("equal-bytes")
        self._exclusive(other, self.old)
        left, right = observe_path(self.original), observe_path(other)
        self.assertEqual(left["sha256"], right["sha256"])
        self._distinct(left, right)

    def test_recreated_name_while_original_is_preserved_is_a_different_object(self):
        from identity_evidence import CHANNELS, compare_names
        from win32_identity_probe import observe_path

        prior = observe_path(self.original)
        former = self.original.with_name("former-name")
        self.original.rename(former)
        self._exclusive(self.original, self.old)
        current = compare_names(prior, observe_path(self.original))
        preserved = compare_names(prior, observe_path(former))
        self.assertTrue(current["same_bytes"])
        self.assertEqual(current["identities"], dict.fromkeys(CHANNELS, "different"))
        self.assertTrue(preserved["same_bytes"])
        self.assertEqual(preserved["identities"], dict.fromkeys(CHANNELS, "match"))

    def test_hardlinked_and_oversized_samples_are_not_accepted(self):
        from win32_identity_probe import MAX_PAYLOAD, observe_path

        alias = self.original.with_name("alias")
        os.link(self.original, alias)
        large = self.original.with_name("too-large")
        self._exclusive(large, b"x" * (MAX_PAYLOAD + 1))
        with patch("win32_identity_probe._LEGACY", side_effect=AssertionError("unexpected handle query")):
            with self.assertRaisesRegex(ValueError, "additional names"):
                observe_path(self.original)
        with self.assertRaisesRegex(ValueError, "bounded regular file"):
            observe_path(large)

    def test_original_handle_with_delete_sharing_still_identifies_the_backup(self):
        from win32_identity_probe import observe_handle, observe_path, open_sample

        new_object = observe_path(self.staged)
        original = observe_path(self.original)
        self._distinct(original, new_object)
        with open_sample(self.original) as old:
            old_object = observe_handle(old)
            self.assertEqual(old_object, {k: v for k, v in original.items() if k != "python_path"})
            self.assertEqual(self.swap(), (True, 0))
            self.assertEqual(observe_handle(old), old_object)
            old_name = observe_path(self.backup)
            old_name.pop("python_path")
            self.assertEqual(old_object, old_name)
            self.assertEqual(observe_path(self.original), new_object)
            self.assertIsNone(observe_path(self.staged))

    def _directory_entries(self):
        return {path: sorted(item.name for item in path.iterdir())
                for path in (self.original.parent, self.staged.parent, self.backup.parent)}

    def test_holding_stage_even_with_delete_sharing_perturbs_replacement(self):
        from win32_identity_probe import observe_handle, observe_path, open_sample

        before = {p: observe_path(p) for p in (self.original, self.staged, self.backup)}
        entries = self._directory_entries()
        self._distinct(before[self.original], before[self.staged])
        with open_sample(self.staged) as incoming:
            same_handle = observe_handle(incoming)
            self.assertEqual(self.swap(), (False, 32))
            self.assertEqual(observe_handle(incoming), same_handle)
            self.assertEqual({p: observe_path(p) for p in before}, before)
            self.assertEqual(self._directory_entries(), entries)

    def test_denied_delete_sharing_is_not_retried_or_treated_as_success(self):
        import win32con
        import win32file
        from win32_identity_probe import observe_path

        before = {p: observe_path(p) for p in (self.original, self.staged, self.backup)}
        entries = self._directory_entries()
        self._distinct(before[self.original], before[self.staged])
        handle = win32file.CreateFile(
            str(self.original), win32con.GENERIC_READ,
            win32con.FILE_SHARE_READ | win32con.FILE_SHARE_WRITE,
            None, win32con.OPEN_EXISTING, win32file.FILE_FLAG_OPEN_REPARSE_POINT, None,
        )
        try:
            ok,error=self.swap()
            self.assertFalse(ok)
            self.assertEqual(error,32)
            self.assertEqual({p: observe_path(p) for p in before}, before)
            self.assertEqual(self._directory_entries(), entries)
        finally:
            handle.Close()

    def test_different_staging_parent_is_refused_before_the_api(self):
        self.staged.parent.rename(self.root/"former-stage")
        self._exclusive(self.staged, self.new)
        with patch.object(self, "replace") as native:
            with self.assertRaisesRegex(AssertionError, "Changed fixture directory"):
                self.swap()
            native.assert_not_called()
        self.assertEqual(self.original.read_bytes(), self.old)
        self.assertFalse(self.backup.exists())

    def test_unavailable_native_ids_are_not_filled_from_another_api(self):
        from win32_identity_probe import observe_path

        baseline = observe_path(self.original)

        def unsupported(*_):
            ctypes.set_last_error(1)
            return False

        for name, channel in (("_LEGACY", "legacy"), ("_EXTENDED", "file_id_info")):
            with self.subTest(channel=channel), patch("win32_identity_probe."+name, side_effect=unsupported):
                observed = observe_path(self.original)
                expected = dict(baseline, **{channel: {"status": "unavailable", "winerror": 1}})
                self.assertEqual(observed, expected)
