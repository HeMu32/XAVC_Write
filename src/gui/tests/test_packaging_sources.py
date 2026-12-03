"""Verify the pre-freeze snapshot and reopened ZIP checks without a frozen build."""
import hashlib
import inspect
import io
import os
import sys
import tempfile
import unittest
import warnings
import zipfile
from pathlib import Path
from unittest.mock import patch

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

    def test_compact_source_archive_is_readable_and_hash_bound(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            files = {"source/gui/demo.py": root/"demo.py",
                     "source/media/archive.tar.xz": root/"archive.tar.xz"}
            files["source/gui/demo.py"].write_bytes(b"print('demo')\n")
            files["source/media/archive.tar.xz"].write_bytes(b"archive")
            archive = build.compact_source_archive(root/"source.zip", files)
            with zipfile.ZipFile(archive) as output:
                self.assertEqual(output.testzip(), None)
                self.assertEqual(set(output.namelist()), set(files))
                self.assertEqual(output.read("source/gui/demo.py"), b"print('demo')\n")
            files["source/gui/demo.py"].write_bytes(b"changed\n")
            self.assertTrue(build.compact_source_archive(root/"changed.zip", files).is_file())

    def test_compact_runtime_rejects_windows_ucrt_and_api_set_names(self):
        for name in ("ucrtbase.dll", "api-ms-win-crt-runtime-l1-1-0.dll"):
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "Windows"):
                build.reject_windows_runtime(name)

    def test_compact_filter_handles_windows_paths_before_onefile_linking(self):
        entries = [
            ("PyQt5\\Qt5\\bin\\Qt5Core.dll", "PyQt5/Qt5/bin"),
            ("ucrtbase.dll", "."),
            ("API-MS-WIN-CRT-RUNTIME-L1-1-0.DLL", "."),
            ("media-tools\\ffmpeg.exe", "media-tools"),
        ]
        kept, removed = build.filter_windows_runtime_entries(entries)
        self.assertEqual(kept, [entries[0], entries[3]])
        self.assertEqual(removed, ["ucrtbase.dll", "API-MS-WIN-CRT-RUNTIME-L1-1-0.DLL"])

    def test_onefile_spec_filters_analysis_and_disables_unreviewed_upx(self):
        spec = build.onefile_spec(Path("C:/staged/project"), Path("C:/staged/media/kit"),
                                  ["win32ui"])
        self.assertIn("a.binaries, _removed_binaries", spec)
        self.assertIn("a.datas, _removed_datas", spec)
        self.assertIn("upx=False", spec)
        self.assertIn("media-tools", spec)
        self.assertIn("win32ui", spec)

    def test_manifest_records_its_own_size_without_oscillation(self):
        versions = {"compact": {"runtime_bytes": 0}}
        payload, size = build.stable_manifest(versions, 1234)
        self.assertEqual(size, 1234 + len(payload))
        self.assertEqual(versions["runtime_uncompressed_bytes"], size)
        self.assertEqual(versions["compact"]["runtime_bytes"], size)

    def test_compact_manifest_records_the_entire_unpacked_runtime(self):
        versions = {"compact_onedir": {"runtime_zip_uncompressed_bytes": 0}}
        payload, size = build.stable_compact_manifest(versions, 1234)
        self.assertEqual(size, 1234 + len(payload))
        self.assertEqual(versions["runtime_uncompressed_bytes"], size)
        self.assertEqual(
            versions["compact_onedir"]["runtime_zip_uncompressed_bytes"], size)
        with tempfile.TemporaryDirectory() as temp:
            runtime = Path(temp)/"runtime.bin"
            runtime.write_bytes(b"runtime")
            notices = {"NOTICE.txt": b"notice"}
            payload, size = build.compact_manifest_bytes(
                versions, {"_internal/runtime.bin": runtime}, notices)
            self.assertEqual(
                size,
                runtime.stat().st_size + len(notices["NOTICE.txt"]) + len(payload))

    def test_retained_onedir_candidate_comes_after_both_size_gates(self):
        source = inspect.getsource(build.main)
        size_gate = source.index("require(internal_bytes <= arg.max_onedir_bytes")
        zip_gate = source.index("zip_uncompressed_bytes <= arg.max_onedir_bytes")
        write_manifest = source.index('(frozen/"BUILD-MANIFEST.json").write_bytes(manifest_bytes)')
        retain_candidate = source.index(
            "retain_onedir_candidate(frozen, retained)", write_manifest)
        self.assertLess(size_gate, write_manifest)
        self.assertLess(write_manifest, retain_candidate)

    def test_retained_candidate_is_the_runtime_only(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            frozen = root/"frozen"
            source = root/"staged.py"
            frozen.mkdir()
            (frozen/"_internal").mkdir()
            (frozen/"XAVCWriter.exe").write_bytes(b"exe")
            (frozen/"_internal"/"runtime.dll").write_bytes(b"runtime")
            source.write_bytes(b"source")
            files = {"source/gui/xavcui/demo.py": source}
            notices = {"CARD-WRITER.txt": b"notice"}
            target = root/"candidate"
            build.retain_onedir_candidate(frozen, target)
            self.assertEqual((target/"XAVCWriter.exe").read_bytes(), b"exe")
            self.assertFalse((target/"source/gui/xavcui/demo.py").exists())
            self.assertFalse((target/"CARD-WRITER.txt").exists())

    def test_compact_onedir_profile_keeps_qt_plugins_and_excludes_openssl(self):
        self.assertEqual(build.DEFAULT_ONEDIR_BUDGET, 50_000_000)
        self.assertIn("PyQt5/Qt5/bin/opengl32sw.dll", build.ONEDIR_UPX_FILES)
        self.assertIn("PyQt5/QtWidgets.pyd", build.ONEDIR_UPX_FILES)
        for name in ("qwindows.dll", "qoffscreen.dll",
                     "qwindowsvistastyle.dll", "ffmpeg.exe", "ffprobe.exe"):
            self.assertFalse(any(path.casefold().endswith(name) for path in build.ONEDIR_UPX_FILES))
        self.assertIn("PyQt5/Qt5/plugins/imageformats/qjpeg.dll", build.ONEDIR_UPX_FILES)
        self.assertEqual(build.UNUSED_OPENSSL_FILES,
                         {"_hashlib.pyd", "_ssl.pyd",
                          "libcrypto-3-x64.dll", "libssl-3-x64.dll"})
        for name in ("Qt5DBus.dll", "Qt5Network.dll", "Qt5Svg.dll",
                     "libcrypto-1_1-x64.dll", "libeay32.dll",
                     "libssl-1_1-x64.dll", "ssleay32.dll"):
            self.assertNotIn(f"PyQt5/Qt5/bin/{name}", build.UNUSED_QT_FILES)

    def test_compact_onedir_keeps_chinese_qt_and_drops_unused_modules(self):
        self.assertEqual(build.CHINESE_QT_TRANSLATIONS,
                         {"qt_zh_cn.qm", "qt_zh_tw.qm", "qt_help_zh_cn.qm",
                          "qt_help_zh_tw.qm", "qtbase_zh_tw.qm"})
        for name in ("qwindows.dll", "qoffscreen.dll", "qjpeg.dll",
                     "qwindowsvistastyle.dll", "Qt5Core.dll", "Qt5Gui.dll",
                     "Qt5Widgets.dll", "opengl32sw.dll", "_imaging.cp311-win_amd64.pyd"):
            self.assertFalse(any(path.casefold().endswith(name.casefold())
                                for path in build.UNUSED_QT_FILES))
        self.assertNotIn("PyQt5/Qt5/plugins/platforms/qminimal.dll", build.UNUSED_QT_FILES)
        self.assertIn("PyQt5/Qt5/plugins/imageformats/qwebp.dll", build.UNUSED_QT_FILES)

    def test_compact_onedir_requires_a_pinned_upx_and_new_source_zip(self):
        base = ["build_portable.py", "--output", "runtime.zip", "--pyqt5-source",
                "PyQt5-5.15.11.tar.gz", "--media-kit", "kit"]
        with patch.object(sys, "argv", [*base, "--compact-onedir",
                                       "--source-output", "source.zip"]):
            with self.assertRaises(SystemExit):
                build.main()

    def test_upx_environment_drops_ambient_packer_configuration(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            upx = root/"upx.exe"
            upx.write_bytes(b"reviewed packer")
            inherited = {"PATH": "ambient", "UPX_EXTRA": "ambient",
                         "UPX_TMPDIR": "ambient", "TEMP": temp}
            with patch.object(build, "UPX_SHA256", build.digest(upx)):
                environment = build.upx_environment(upx, root/"cache")
            self.assertEqual(environment["PATH"], str(root))
            self.assertEqual(environment["UPX_TMPDIR"], str(root/"cache"))
            self.assertNotIn("UPX_EXTRA", environment)

    def test_upx_profile_has_only_the_reviewed_jpeg_plugin(self):
        for name in build.ONEDIR_UPX_FILES:
            self.assertNotIn("media-tools/", name.casefold())
            if "/plugins/" in name.casefold():
                self.assertEqual(name.casefold(),
                                 "pyqt5/qt5/plugins/imageformats/qjpeg.dll")

    def test_qt_hook_keeps_the_full_verified_runtime(self):
        hook = (build.PROJECT/"packaging_hooks"/"hook-PyQt5.QtGui.py").read_text(encoding="utf-8")
        self.assertIn('collect_extra_binaries()', hook)
        self.assertIn('qwebgl.dll', hook)
        self.assertNotIn('KEEP_IMAGE_PLUGINS', hook)

    def test_source_inventory_checks_valid_crc_archives_for_missing_extra_and_changed_files(self):
        name = "source/gui/xavcui/__main__.py"
        payload = b"abc"
        expected = {name: {"size": len(payload), "sha256": hashlib.sha256(payload).hexdigest()}}
        path = name
        with self.make_archive([(path, payload)]) as archive:
            build.verify_sources(
                archive,
                build.archive_members(archive, allowed_roots=("source",)),
                expected,
                prefix="",
            )
        bad_inputs = (
            ([(path, b"xyz")], "source mismatch"),
            ([(path, b"longer")], "source mismatch"),
            ([], "inventory differs"),
            ([(path, payload), ("source/gui/rogue.py", b"x")], "inventory differs"),
            ([(path, payload), ("Source/gui/rogue.py", b"x")], "Unexpected ZIP member root"),
        )
        for entries, message in bad_inputs:
            with self.subTest(entries=entries), self.make_archive(entries) as archive:
                self.assertIsNone(archive.testzip())
                with self.assertRaisesRegex(ValueError, message):
                    build.verify_sources(
                        archive,
                        build.archive_members(archive, allowed_roots=("source",)),
                        expected,
                        prefix="",
                    )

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

    def test_media_recipe_uses_a_temp_file_windres_without_changing_archives(self):
        recipe = (build.PROJECT/"build_media_tools.sh").read_text(encoding="ascii")
        self.assertIn('export PATH=', recipe)
        self.assertIn('WINDRES="$windres --use-temp-file"', recipe)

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
