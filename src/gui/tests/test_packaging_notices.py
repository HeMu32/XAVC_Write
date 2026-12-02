"""Synthetic build-time tests; no media, wheels, drives or network required."""
import base64
import hashlib
import sys
import tempfile
import unittest
from importlib.metadata import PackagePath
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import bundle_notices as bundle


class PackagingNoticesTests(unittest.TestCase):
    def test_unpackaged_source_archive_cannot_supply_a_notice(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp)/bundle.PYQT5_SOURCE
            source.write_bytes(b"not the locked tarball")
            with self.assertRaisesRegex(ValueError, "hash-pinned"):
                bundle.pyqt5_source_license(source)

    def test_wheel_notices_match_record_and_include_nested_licensing_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp)
            entries = []
            expected = {}
            for path, content in (
                    ("demo-0.dist-info/LICENSE", b"root license\n"),
                    ("demo-0.dist-info/licenses/com/README.txt", b"nested attribution\n"),
                    ("demo-0.dist-info/METADATA", b"not a notice\n"),
                    ("demo/LICENSE", b"not an authoritative wheel record\n")):
                entry = PackagePath(path)
                digest = base64.urlsafe_b64encode(hashlib.sha256(content).digest()).decode().rstrip("=")
                entry.hash = SimpleNamespace(mode="sha256", value=digest)
                entries.append(entry)
                destination = source/entry
                destination.parent.mkdir(parents=True, exist_ok=True)
                destination.write_bytes(content)
                if "METADATA" not in path and path.startswith("demo-0.dist-info/"):
                    expected[path.split("/", 1)[1]] = content
            dist = SimpleNamespace(files=entries, locate_file=lambda path: source/path)
            self.assertEqual(bundle._wheel_notices(dist), expected)
            (source/entries[0]).write_bytes(b"different text\n")
            with self.assertRaisesRegex(ValueError, "does not match RECORD"):
                bundle._wheel_notices(dist)

    def test_unknown_binaries_are_not_assigned_a_license_by_extension(self):
        self.assertEqual(bundle._component("_internal/PyQt5/sip.cp311-win_amd64.pyd"), "PyQt5-sip")
        self.assertIn("Microsoft", bundle._component("_internal/PyQt5/Qt5/bin/d3dcompiler_47.dll"))
        for path in ("helper.exe", "_internal/plugin.dll", "_internal/surprise.pyd"):
            with self.subTest(path=path), self.assertRaisesRegex(ValueError, "Unclassified"):
                bundle._component(path)


if __name__ == "__main__":
    unittest.main()
