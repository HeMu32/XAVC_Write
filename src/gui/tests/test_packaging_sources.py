"""Verify the pre-freeze snapshot and reopened ZIP checks without a frozen build."""
import hashlib
import io
import os
import sys
import tempfile
import unittest
import warnings
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import build_portable as build
from bundle_notices import matching_frozen_source, reject_lab_modules
from seal_media_kit import check_component_profile, read_source_lock, recipe_stamp


class PackagingSourceTests(unittest.TestCase):
    def test_freeze_does_not_inherit_native_tool_search_paths_or_hook_overrides(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            base, win, cache = (root / name for name in ("python", "windows", "fresh-cache"))
            system = win / "System32"
            inherited = {"Path": "ambient-tools", "QT_PLUGIN_PATH": "ambient-plugins",
                         "PYTHONHOME": "ambient-python", "PYINSTALLER_CONFIG_DIR": "old-cache",
                         "_PYI_APPLICATION_HOME_DIR": "old-frozen-app", "CONDA_PREFIX": "conda",
                         "VIRTUAL_ENV": "old-env", "TCL_LIBRARY": "old-tcl", "TEMP": temp}
            env = build.freeze_environment(inherited, base, system, win, cache)
            self.assertEqual(env, {
                "TEMP": temp,
                "PATH": os.pathsep.join(map(str, (base, base / "DLLs", system, win))),
                "PYINSTALLER_CONFIG_DIR": str(cache),
            })
            self.assertEqual(inherited["Path"], "ambient-tools")

    def test_preview_build_clears_writer_setting_in_corresponding_source(self):
        with tempfile.TemporaryDirectory() as temp:
            project = Path(temp)
            module = project/"xavcui"/"edition.py"
            module.parent.mkdir()
            expected = b"_FROZEN_CARD_WRITE = False\r\n"
            module.write_bytes(expected)
            build.configure_edition(project, True)
            self.assertEqual(module.read_bytes(), expected.replace(b"False", b"True"))
            build.configure_edition(project, False)
            self.assertEqual(module.read_bytes(), expected)
            module.write_bytes(expected * 2)
            with self.assertRaisesRegex(ValueError, "exactly one"):
                build.configure_edition(project, True)

    def make_archive(self, entries):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as output:
            with warnings.catch_warnings():
                warnings.filterwarnings("ignore", message="Duplicate name:", category=UserWarning)
                for name, payload in entries:
                    output.writestr(name, payload)
        return zipfile.ZipFile(buffer)

    def test_project_snapshot_is_independent_and_excludes_non_source_files(self):
        with tempfile.TemporaryDirectory() as temp:
            root, copy = (Path(temp)/name for name in ("source", "staged"))
            root.mkdir()
            for name in build.PROJECT_FILES:
                (root/name).write_text(name, encoding="ascii")
            for name in build.PROJECT_DIRS:
                (root/name).mkdir()
            worker = root/"xavcui"/"frames.py"
            worker.write_bytes(b"before")
            (root/"xavcui"/"private.mp4").write_bytes(b"not source")
            (root/"tests"/"notes.md").write_bytes(b"test documentation")
            hook = "packaging_hooks/hook-PyQt5.QtGui.py"
            (root/hook).write_bytes(b"QtGui hook")
            files = build.snapshot_project(root, copy)
            worker.write_bytes(b"after!")
            self.assertEqual(files["source/gui/xavcui/frames.py"].read_bytes(), b"before")
            self.assertEqual(set(files), {"source/gui/xavcui/frames.py", "source/gui/tests/notes.md",
                                          f"source/gui/{hook}"}
                             | {f"source/gui/{name}" for name in build.PROJECT_FILES})
            with self.assertRaisesRegex(ValueError, "outside the project"):
                build.snapshot_project(root, root/"tests"/"would-recurse")

    def test_source_inventory_checks_valid_crc_archives_for_missing_extra_and_changed_files(self):
        name = "source/gui/xavcui/__main__.py"
        payload = b"abc"
        expected = {name: {"size": len(payload), "sha256": hashlib.sha256(payload).hexdigest()}}
        path = f"{build.APP}/{name}"
        with self.make_archive([(path, payload)]) as archive:
            build.verify_sources(archive, build.archive_members(archive), expected)
        bad_inputs = (
            ([(path, b"xyz")], "source mismatch"),
            ([(path, b"longer")], "source mismatch"),
            ([], "inventory differs"),
            ([(path, payload), (f"{build.APP}/source/gui/rogue.py", b"x")], "inventory differs"),
            ([(path, payload), (f"{build.APP}/Source/gui/rogue.py", b"x")], "inventory differs"),
        )
        for entries, message in bad_inputs:
            with self.subTest(entries=entries), self.make_archive(entries) as archive:
                self.assertIsNone(archive.testzip())
                with self.assertRaisesRegex(ValueError, message):
                    build.verify_sources(archive, build.archive_members(archive), expected)

    def test_zip_rejects_duplicate_and_ambiguous_windows_member_names(self):
        path = f"{build.APP}/source/gui/demo.py"
        for echo in (path, f"{build.APP}/SOURCE/gui/demo.py"):
            with self.subTest(echo=echo), self.make_archive([(path, b"a"), (echo, b"b")]) as archive:
                with self.assertRaisesRegex(ValueError, "Duplicate ZIP"):
                    build.archive_members(archive)
        for name in ("unrelated.exe", f"{build.APP}/source/../tool.exe",
                     f"{build.APP}/source/gui/aux.py", f"{build.APP}/source/gui/demo.py "):
            with self.subTest(name=name), self.make_archive([(name, b"test")]) as archive:
                with self.assertRaises(ValueError):
                    build.archive_members(archive)
        for alias in (path.replace("/demo.py", "\\demo.py"), path.replace("/demo.py", "\0demo.py")):
            with self.subTest(alias=alias), self.make_archive([(path, b"test")]) as original:
                wire = original.fp.getvalue().replace(path.encode("ascii"), alias.encode("ascii"))
                with zipfile.ZipFile(io.BytesIO(wire)) as archive:
                    with self.assertRaisesRegex(ValueError, "Unexpected ZIP member"):
                        build.archive_members(archive)

    def test_media_sources_require_distinct_basenames_and_canonical_hashes(self):
        fingerprint = "1"*64
        media = {"ffmpeg_source": f"ffmpeg.tar.xz sha256:{fingerprint}",
                 "libx264_source": f"x264.tar.xz git:example sha256:{fingerprint}"}
        self.assertEqual(build.media_sources(media), dict.fromkeys(("ffmpeg.tar.xz", "x264.tar.xz"), fingerprint))
        for value in (None, f"../x264.tar.xz sha256:{fingerprint}", "x264.tar.xz sha256:bad",
                      f"FFMPEG.tar.xz sha256:{fingerprint}"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                build.media_sources(dict(media, libx264_source=value))

    def test_archive_lock_and_recipe_stamp_cover_both_archives_and_sealer(self):
        locked = read_source_lock(build.PROJECT)
        self.assertEqual(tuple(locked), ("ffmpeg-8.0.3.tar.xz", "x264-b35605ac.tar.xz"))
        self.assertNotEqual(*locked.values())
        stamp = recipe_stamp(build.PROJECT)
        for name in ("media-sources.lock", "seal_media_kit.py"):
            self.assertIn(f"{name} sha256:{build.digest(build.PROJECT/name)}", stamp)
        with tempfile.TemporaryDirectory() as temp:
            lock = Path(temp)/"media-sources.lock"
            line = f"{locked['ffmpeg-8.0.3.tar.xz']}  ffmpeg-8.0.3.tar.xz\n"
            for raw in (line, line * 2, line + f"{'1'*64}  ../x264-b35605ac.tar.xz\n"):
                lock.write_text(raw, encoding="ascii")
                with self.subTest(raw=raw), self.assertRaises(ValueError):
                    read_source_lock(lock.parent)

    def test_runtime_component_profile_does_not_accept_a_broader_build(self):
        recipe = (build.PROJECT/"build_media_tools.sh").read_text(encoding="ascii")
        options = recipe.split("./configure --arch=x86_64", 1)[1].split("make -j", 1)[0].replace("\\\n", "")
        check_component_profile(options, recipe)
        check_component_profile(options.replace("--enable-protocol=file,pipe", "--enable-protocol='file,pipe'"), recipe)
        for altered in (options.replace("protocol=file,pipe", "protocol=file,pipe,https"),
                        options.replace("pcm_s16be,pcm_s16le,null", "s16be,s16le,null"),
                        options.replace("--disable-network", "--enable-network"),
                        options + " --enable-nonfree",
                        options + " --enable-openssl",
                        options + " --enable-protocol=file,pipe"):
            with self.subTest(altered=altered[-100:]), self.assertRaises(ValueError):
                check_component_profile(altered, recipe)

    def test_no_transaction_lab_module_in_runtime_inventories(self):
        reject_lab_modules(["xavcui.backend"], ["__main__"], ["xavcui/browser.pyc"])
        for name in ("xavcui.txn_lab", "xavcui/write_budget.pyc", r"xavcui\Txn_Lab.pyd", "txn_lab"):
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "laboratory found"):
                reject_lab_modules([], [name])

    def test_frozen_code_must_match_staged_source_including_nested_functions(self):
        source = b"def get_value():\n    return 123\n"
        code = compile(source, "xavcui/demo.py", "exec", dont_inherit=True)
        matching_frozen_source(source, code)
        for actual in (source.replace(b"123", b"456"), source + b"\nflag = 1\n"):
            with self.subTest(actual=actual), self.assertRaisesRegex(ValueError, "does not match"):
                matching_frozen_source(actual, code)


if __name__ == "__main__":
    unittest.main()
