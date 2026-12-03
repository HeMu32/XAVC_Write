"""Synthetic build-time tests; no media, wheels, drives or network required."""
import base64
import hashlib
import sys
import tempfile
import unittest
from importlib.metadata import PackagePath
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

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

    def test_redundant_windows_runtime_is_rejected_regardless_of_its_bundle_location(self):
        for path in ("_internal/ucrtbase.dll",
                     "_internal/PyQt5/Qt5/bin/UCRTBASE.DLL",
                     "_internal/api-ms-win-core-console-l1-1-0.dll",
                     "_internal/PyQt5/Qt5/bin/API-MS-WIN-CRT-RUNTIME-L1-1-0.DLL"):
            with self.subTest(path=path), self.assertRaisesRegex(ValueError, "Do not bundle Windows"):
                bundle._component(path)

    def test_native_input_evidence_requires_exact_wheel_record_or_local_python_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            site, python = root/"site", root/"python"
            site.mkdir()
            python.mkdir()
            item = PackagePath("native.pyd")
            content = b"wheel member"
            data_hash = hashlib.sha256(content).digest()
            item.hash = SimpleNamespace(mode="sha256", value=base64.urlsafe_b64encode(data_hash).decode().rstrip("="))
            item.size = len(content)
            (site/item).write_bytes(content)
            (python/"VCRUNTIME140.dll").write_bytes(b"python input")
            dist = SimpleNamespace(version="1", files=[item], locate_file=lambda path: site/path)
            rows = [
                {"path": "_internal/native.pyd", "sha256": data_hash.hex()},
                {"path": "_internal/VCRUNTIME140.dll", "sha256": bundle.sha256(python/"VCRUNTIME140.dll")},
            ]
            with patch.object(bundle.metadata, "distribution", return_value=dist):
                evidence = bundle.native_input_evidence(root, rows, python, {"demo": "1"}, {})
                self.assertEqual(evidence[rows[0]["path"]]["sources"][0]["member"], "native.pyd")
                self.assertEqual(evidence[rows[1]["path"]]["members"], ["VCRUNTIME140.dll"])
                with self.assertRaisesRegex(ValueError, "No matching native build input"):
                    bundle.native_input_evidence(root, [dict(rows[1], sha256="0"*64)], python, {"demo": "1"}, {})
                (site/item).write_bytes(b"other member")
                with self.assertRaisesRegex(ValueError, "differs from its RECORD"):
                    bundle.native_input_evidence(root, rows, python, {"demo": "1"}, {})

    def test_media_provenance_requires_matching_kit_hash_even_with_a_python_tree_match(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/"ffmpeg.exe").write_bytes(b"not the approved kit binary")
            digest = bundle.sha256(root/"ffmpeg.exe")
            rows = [{"path": "_internal/media-tools/ffmpeg.exe", "sha256": digest}]
            with self.assertRaisesRegex(ValueError, "pinned media kit"):
                bundle.native_input_evidence(root, rows, root, {}, {"ffmpeg.exe": "0"*64})
            self.assertEqual(bundle.native_input_evidence(root, rows, root, {}, {"ffmpeg.exe": digest}),
                             {rows[0]["path"]: {"kind": "media-kit", "sha256": digest}})

    def test_packed_native_evidence_binds_packed_and_original_hashes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root/"source.dll"
            source.write_bytes(b"original input")
            original = bundle.sha256(source)
            rows = [{"path": "_internal/source.dll", "sha256": "p"*64}]
            packed = {"_internal/source.dll": {
                "original_sha256": original,
                "packed_sha256": "p"*64,
            }}
            evidence = bundle.native_input_evidence(
                root, rows, root, {}, {}, packed)
            self.assertEqual(evidence["_internal/source.dll"]["kind"], "python-build-tree")
            with self.assertRaisesRegex(ValueError, "Packed native hash differs"):
                bundle.native_input_evidence(
                    root, rows, root, {}, {}, {"_internal/source.dll": {
                        "original_sha256": original, "packed_sha256": "0"*64}})

    def test_archive_native_input_evidence_uses_the_same_wheel_and_media_binding(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            site, python = root/"site", root/"python"
            site.mkdir()
            python.mkdir()
            item = PackagePath("native.pyd")
            content = b"wheel member"
            data_hash = hashlib.sha256(content).digest()
            item.hash = SimpleNamespace(
                mode="sha256",
                value=base64.urlsafe_b64encode(data_hash).decode().rstrip("="),
            )
            item.size = len(content)
            (site/item).write_bytes(content)
            dist = SimpleNamespace(version="1", files=[item], locate_file=lambda path: site/path)
            rows = {
                "PIL/native.pyd": {"sha256": data_hash.hex()},
                "media-tools/ffmpeg.exe": {"sha256": "1"*64},
            }
            with patch.object(bundle.metadata, "distribution", return_value=dist):
                evidence = bundle.archive_native_input_evidence(
                    rows, python, {"demo": "1"}, {"ffmpeg.exe": "1"*64})
                self.assertEqual(evidence["media-tools/ffmpeg.exe"],
                                 {"kind": "media-kit", "sha256": "1"*64})
                self.assertEqual(evidence["PIL/native.pyd"]["kind"], "installed-wheel-record")
                with self.assertRaisesRegex(ValueError, "pinned media kit"):
                    bundle.archive_native_input_evidence(
                        rows, python, {"demo": "1"}, {"ffmpeg.exe": "0"*64})


if __name__ == "__main__":
    unittest.main()
