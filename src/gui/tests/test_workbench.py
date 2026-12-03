"""Qt integration with local fixtures; never enumerates media from a real card."""
from contextlib import ExitStack
from hashlib import sha256
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from PyQt5.QtCore import QPoint, QRect, Qt, QTimer
from PyQt5.QtGui import QGuiApplication
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication, QComboBox, QMessageBox
from xavcui import backend, transfer, window
from xavcui.paths import volume_id
from xavcui.sidb import inspect_db
from xavcui.views import transcode_tab
from test_catalog_stage import CF as CF_LAYOUT, DB, SD as SD_LAYOUT, args, assets, empty_db, empty_xml
from test_encode_local import FF, FP, fixture

REPO = Path(__file__).resolve().parents[3]
SD = REPO/"backup/snap_20261202T001412_e402ccb62d"
CF = REPO/"backup/snap_20261202T001412_cd03400494"


class WorkbenchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        QApplication.setAttribute(Qt.AA_EnableHighDpiScaling)
        QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps)
        QGuiApplication.setHighDpiScaleFactorRoundingPolicy(
            Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
        cls.app=QApplication.instance() or QApplication([])

    def setUp(self):
        self.directory=tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        mock=patch.object(window,"settings_file_path",return_value=Path(self.directory.name)/"ui.ini")
        mock.start()
        self.addCleanup(mock.stop)
        self.w=window.Window()
        self.w.show()
        self.addCleanup(self.w.close)
        self.app.processEvents()

    def _until(self,predicate, seconds=4):
        until=time.monotonic()+seconds
        while not predicate() and time.monotonic()<until:
            self.app.processEvents()
            time.sleep(.01)
        self.assertTrue(predicate())

    def test_launch_tabs_and_write_control(self):
        tab = self.w.transcode_tab
        self.assertEqual(self.w.tabs.count(),2)
        self.assertEqual(len(backend.PRESETS),5)
        self.assertEqual(tab._preset_combo.count(), len(backend.PRESETS) + 1)
        self.assertIn("__custom__", [tab._preset_combo.itemData(i) for i in range(tab._preset_combo.count())])
        self.assertEqual(tab._card_root_edit.text(), "")
        self.assertEqual(tab.selected_destination(), "temp")
        self.assertIsNone(tab.selected_temp_dir())
        self.assertFalse(tab.writing)
        self.assertFalse(tab._commit_btn.isEnabled())
        self.w.tabs.setCurrentIndex(1)
        self.app.processEvents()
        self.assertTrue(tab._commit_btn.isVisible())
        self.assertFalse(tab._commit_btn.isEnabled())
        self.w.resize(996,650)
        self.app.processEvents()
        self.assertFalse(self.w.grab().isNull())

    def test_encode_container_layout_confinement_and_cbr_fields(self):
        tab = self.w.transcode_tab
        self.w.tabs.setCurrentWidget(tab)
        self.w.resize(996, 650)
        self.app.processEvents()

        # Visually distinct container isolates encoding controls from source/card/temp/other settings
        group = tab._encode_group
        self.assertEqual(group.objectName(), "EncodeSection")
        encode_controls = (
            tab._preset_combo,
            tab._resolution_combo,
            tab._fps_combo,
            tab._x264_preset_combo,
            tab._bitrate_combo,
            tab._min_bitrate_edit,
            tab._max_bitrate_edit,
        )
        for ctrl in encode_controls:
            self.assertTrue(group.isAncestorOf(ctrl))
        for other in (
            tab._input_edit,
            tab._color_assumption_combo,
            tab._card_root_edit,
            tab._destination_combo,
            tab._temp_dir_edit,
            tab._detailed_cb,
        ):
            self.assertFalse(group.isAncestorOf(other))

        # 2 columns per row: (resolution+fps), (x264+average bitrate), (min+max Mbps)
        grid = tab._params_grid
        self.assertEqual(grid.rowCount(), 3)
        self.assertEqual(grid.itemAtPosition(0, 1).widget(), tab._resolution_combo)
        self.assertEqual(grid.itemAtPosition(0, 3).widget(), tab._fps_combo)
        self.assertEqual(grid.itemAtPosition(1, 1).widget(), tab._x264_preset_combo)
        self.assertEqual(grid.itemAtPosition(1, 3).widget(), tab._bitrate_combo)
        self.assertEqual(grid.itemAtPosition(2, 1).widget(), tab._min_bitrate_edit)
        self.assertEqual(grid.itemAtPosition(2, 3).widget(), tab._max_bitrate_edit)
        self.assertEqual(tab.selected_x264_preset(), "slow")

        # Min/max controls are read-only synchronized CBR indicators with explicit tooltip
        for field in (tab._min_bitrate_edit, tab._max_bitrate_edit):
            self.assertTrue(field.isReadOnly())
            self.assertIn("CBR", field.toolTip())
            self.assertIn("VBR", field.toolTip())

        # Every encode control is strictly confined inside _encode_group without overlapping siblings
        group_rect = group.rect()
        rects = []
        for ctrl in encode_controls:
            top_left = ctrl.mapTo(group, QPoint(0, 0))
            rect = QRect(top_left, ctrl.size())
            self.assertTrue(rect.width() > 0 and rect.height() > 0)
            self.assertTrue(
                group_rect.contains(rect),
                f"{ctrl.accessibleName()} rect {rect} overflows encode container {group_rect}",
            )
            for prev_name, prev_rect in rects:
                self.assertFalse(
                    rect.intersects(prev_rect),
                    f"{ctrl.accessibleName()} overlaps {prev_name}",
                )
            rects.append((ctrl.accessibleName(), rect))

    def test_builtin_preset_options_custom_combos_and_min_max_kwargs(self):
        tab = self.w.transcode_tab
        self.w.tabs.setCurrentWidget(tab)
        self.app.processEvents()
        tab._input_edit.setText("clip.mov")

        preset_options = {
            "hd25_5994": (1080, 60000, 25),
            "hd50_5994": (1080, 60000, 50),
            "hd16_2997": (1080, 30000, 16),
            "hd50_2997": (1080, 30000, 50),
            "uhd60_2997": (2160, 30000, 60),
        }
        with patch.object(backend, "PRESET_OPTIONS", preset_options, create=True):
            # Built-in preset displays actual values and locks res/fps/avg while keeping x264 active
            tab._preset_combo.setCurrentIndex(tab._preset_combo.findData("uhd60_2997"))
            self.assertFalse(tab.is_custom_preset())
            self.assertFalse(tab._resolution_combo.isEnabled())
            self.assertFalse(tab._fps_combo.isEnabled())
            self.assertFalse(tab._bitrate_combo.isEnabled())
            self.assertTrue(tab._x264_preset_combo.isEnabled())
            self.assertEqual(tab.selected_resolution(), 2160)
            self.assertEqual(tab.selected_frame_rate(), 30000)
            self.assertEqual(tab.selected_bitrate(), 60)
            self.assertEqual(tab._min_bitrate_edit.text(), "60 Mbps")
            self.assertEqual(tab._max_bitrate_edit.text(), "60 Mbps")

            tab._x264_preset_combo.setCurrentIndex(tab._x264_preset_combo.findData("fast"))
            with patch.object(backend, "prepare_transfer", return_value={"status": "media_candidate"}, create=True) as svc:
                tab._prepare_btn.click()
                self._until(lambda: svc.called and not tab._is_busy)
                self.assertEqual(svc.call_args.args, ("clip.mov", "uhd60_2997", None, None, False))
                self.assertEqual(
                    svc.call_args.kwargs,
                    {"x264_preset": "fast", "destination": "temp", "temp_dir": None, "min_mbps": 60, "max_mbps": 60},
                )

            # Switch to Custom: independent combos, invalid combo rejection, synchronized CBR min/max
            tab._preset_combo.setCurrentIndex(tab._preset_combo.findData("__custom__"))
            self.assertTrue(tab.is_custom_preset())
            self.assertTrue(tab._resolution_combo.isEnabled())
            self.assertTrue(tab._fps_combo.isEnabled())
            self.assertTrue(tab._bitrate_combo.isEnabled())

            tab._resolution_combo.setCurrentIndex(tab._resolution_combo.findData(2160))
            self.assertEqual([tab._fps_combo.itemData(i) for i in range(tab._fps_combo.count())], [30000, 60000])
            tab._fps_combo.setCurrentIndex(tab._fps_combo.findData(60000))
            self.assertEqual(tab.selected_preset_id(), "")
            self.assertFalse(tab._prepare_btn.isEnabled())
            self.assertTrue(tab._inline_banner.isVisible())

            tab._resolution_combo.setCurrentIndex(tab._resolution_combo.findData(1080))
            tab._fps_combo.setCurrentIndex(tab._fps_combo.findData(30000))
            tab._bitrate_combo.setCurrentIndex(tab._bitrate_combo.findData(60))
            self.assertEqual(tab.selected_preset_id(), "")
            self.assertFalse(tab._prepare_btn.isEnabled())

            tab._fps_combo.setCurrentIndex(tab._fps_combo.findData(60000))
            tab._bitrate_combo.setCurrentIndex(tab._bitrate_combo.findData(35))
            expected_id = backend.custom_preset_id(1080, 60000, 35)
            self.assertEqual(tab.selected_preset_id(), expected_id)
            self.assertEqual(tab._min_bitrate_edit.text(), "35 Mbps")
            self.assertEqual(tab._max_bitrate_edit.text(), "35 Mbps")
            self.assertTrue(tab._prepare_btn.isEnabled())
            self.assertFalse(tab._inline_banner.isVisible())

            with patch.object(backend, "prepare_transfer", return_value={"status": "media_candidate"}, create=True) as svc:
                tab._prepare_btn.click()
                self._until(lambda: svc.called and not tab._is_busy)
                self.assertEqual(svc.call_args.args, ("clip.mov", expected_id, None, None, False))
                self.assertEqual(
                    svc.call_args.kwargs,
                    {"x264_preset": "fast", "destination": "temp", "temp_dir": None, "min_mbps": 35, "max_mbps": 35},
                )

            # Switching to built-in displays built-in values without clobbering saved custom selections
            tab._preset_combo.setCurrentIndex(tab._preset_combo.findData("hd25_5994"))
            self.assertEqual(tab._min_bitrate_edit.text(), "25 Mbps")
            tab._preset_combo.setCurrentIndex(tab._preset_combo.findData("__custom__"))
            self.assertEqual((tab.selected_resolution(), tab.selected_frame_rate(), tab.selected_bitrate()),
                             (1080, 60000, 35))
            self.assertEqual(tab._min_bitrate_edit.text(), "35 Mbps")

        # Built-in preset omitted from PRESET_OPTIONS omits min_mbps/max_mbps kwargs cleanly
        with patch.object(backend, "PRESET_OPTIONS", {}, create=True):
            tab._preset_combo.setCurrentIndex(tab._preset_combo.findData("hd25_5994"))
            self.assertEqual(tab._min_bitrate_edit.text(), "—")
            self.assertEqual(tab._max_bitrate_edit.text(), "—")
            with patch.object(backend, "prepare_transfer", return_value={"status": "media_candidate"}, create=True) as svc:
                tab._prepare_btn.click()
                self._until(lambda: svc.called and not tab._is_busy)
                self.assertNotIn("min_mbps", svc.call_args.kwargs)
                self.assertNotIn("max_mbps", svc.call_args.kwargs)

    def test_color_assumption_is_explicit_and_resets_on_source_change(self):
        tab = self.w.transcode_tab
        self.w.tabs.setCurrentWidget(tab)
        self.app.processEvents()
        expected = {"rec709_tv", "rec709_pc", "bt601_525_tv", "bt601_625_tv", "srgb_pc"}
        combo, = [c for c in tab.findChildren(QComboBox)
                  if any(c.itemData(i) == "bt601_625_tv" for i in range(c.count()))]
        self.assertEqual({combo.itemData(i) for i in range(combo.count())}, expected | {None})
        self.assertIsNone(combo.currentData())
        tab._input_edit.setText("first clip.mov")
        combo.setFocus()
        QTest.keyClick(combo, Qt.Key_End)
        self.assertIn(combo.currentData(), expected)
        tab._input_edit.setText("second clip.mov")
        self.assertIsNone(combo.currentData())
        combo.setCurrentIndex(combo.findData("bt601_625_tv"))
        ready, release = threading.Event(), threading.Event()

        def prepare(*args, **kwargs):
            ready.set()
            release.wait(4)
            return {"status": "failed", "writable": False}

        with patch.object(backend, "prepare_transfer", side_effect=prepare, create=True) as service:
            try:
                tab._prepare_btn.click()
                self._until(ready.is_set)
                self.assertFalse(combo.isEnabled())
                self.assertFalse(tab.writing)
                self.assertEqual(service.call_args.args,
                                 ("second clip.mov", tab.selected_preset_id(), "bt601_625_tv", None, False))
                self.assertEqual(service.call_args.kwargs["x264_preset"], "slow")
                self.assertEqual(service.call_args.kwargs["destination"], "temp")
                self.assertIsNone(service.call_args.kwargs["temp_dir"])
                self.assertFalse(tab._commit_btn.isEnabled())
            finally:
                release.set()
                self._until(combo.isEnabled)

        tab._input_edit.setText("third clip.mov")
        with patch.object(backend, "prepare_transfer", return_value={"status": "failed"}, create=True) as service:
            tab._prepare_btn.click()
            self._until(lambda: service.called and combo.isEnabled())
            self.assertIsNone(service.call_args.args[2])

    def test_catalog_candidate_does_not_enable_card_writing(self):
        tab = self.w.transcode_tab
        self.w.tabs.setCurrentWidget(tab)
        tab._input_edit.setText("candidate source.mov")
        tab._card_root_edit.setText("X:\\")
        with patch.object(backend, "prepare_transfer", return_value={
            "status": "catalog_candidate", "job_dir": self.directory.name, "writable": True,
            "write_target": {"root": "X:\\", "volume": ("fixture", 1)},
            "offline_review": {"sha256": "a" * 64},
        }, create=True) as service:
            tab._prepare_btn.click()
            self._until(lambda: tab._job_dir_edit.text() == self.directory.name)
            self.assertTrue(service.called)
            self.assertFalse(tab._commit_btn.isEnabled())

    def test_pinned_job_requires_matching_form_and_confirmation(self):
        tab = self.w.transcode_tab
        self.w.tabs.setCurrentWidget(tab)
        tab._input_edit.setText("candidate.mov")
        tab._card_root_edit.setText("X:\\")
        tab._temp_dir_edit.setText(self.directory.name)
        volume = ("fixture", 1)
        prepared = {"status": "transfer_ready", "job_dir": self.directory.name, "clip": "",
                    "write_target": {"root": "X:\\", "volume": volume},
                    "offline_review": {"sha256": "a"*64}}
        with patch.object(backend, "prepare_transfer", return_value=prepared, create=True) as svc:
            tab._prepare_btn.click()
            self._until(tab._commit_btn.isEnabled)
            self.assertEqual(svc.call_args.kwargs["temp_dir"], self.directory.name)
            self.assertEqual(svc.call_args.kwargs["destination"], "temp")

        # Every option change revokes stale write confirmation
        for apply_change, revert_change in (
            (lambda: tab._card_root_edit.setText("Y:\\"), lambda: tab._card_root_edit.setText("X:\\")),
            (lambda: tab._x264_preset_combo.setCurrentIndex(tab._x264_preset_combo.findData("fast")),
             lambda: tab._x264_preset_combo.setCurrentIndex(tab._x264_preset_combo.findData("slow"))),
            (lambda: tab._preset_combo.setCurrentIndex(tab._preset_combo.findData("uhd60_2997")),
             lambda: tab._preset_combo.setCurrentIndex(0)),
            (lambda: tab._color_assumption_combo.setCurrentIndex(tab._color_assumption_combo.findData("rec709_tv")),
             lambda: tab._color_assumption_combo.setCurrentIndex(0)),
            (lambda: tab._detailed_cb.setChecked(True), lambda: tab._detailed_cb.setChecked(False)),
            (lambda: tab._destination_combo.setCurrentIndex(tab._destination_combo.findData("card")),
             lambda: tab._destination_combo.setCurrentIndex(tab._destination_combo.findData("temp"))),
            (lambda: tab._temp_dir_edit.setText(""), lambda: tab._temp_dir_edit.setText(self.directory.name)),
            (lambda: tab._input_edit.setText("other.mov"), lambda: tab._input_edit.setText("candidate.mov")),
        ):
            apply_change()
            self.assertFalse(tab._commit_btn.isEnabled())
            revert_change()
            self.assertTrue(tab._commit_btn.isEnabled())

        prompts = []
        with patch.object(backend, "commit_transfer",
                          return_value={"status": "verified", "clip": "C0042", "journal": "j.json"},
                          create=True) as commit:
            with patch.object(QMessageBox, "question",
                              side_effect=lambda *a: (prompts.append(a[2]), QMessageBox.No)[1]):
                tab._commit_btn.click()
            commit.assert_not_called()
            self.assertIn("编码与离线校验已完成", prompts[0])
            self.assertIn("读取目标卡当前编录", prompts[0])
            self.assertIn("备份现有两份编录", prompts[0])
            self.assertIn("残留临时文件", prompts[0])
            self.assertNotIn("C0042", prompts[0])
            with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
                tab._commit_btn.click()
                self._until(lambda: commit.called and not tab.writing)
            commit.assert_called_once_with(self.directory.name, "a"*64, "X:\\", volume)
            self.assertIn("读回核对通过", tab._job_status_pill.text())
            self.assertEqual(tab._clip_label.text(), "C0042")
            self.assertFalse(tab._commit_btn.isEnabled())
            self.assertEqual(tab._files_list.count(), 0)

    def test_unconfirmed_commit_does_not_keep_or_publish_media_paths(self):
        tab = self.w.transcode_tab
        self.w.tabs.setCurrentWidget(tab)
        tab._input_edit.setText("candidate.mov")
        tab._card_root_edit.setText("X:\\")
        staged = "X:\\.xavc-ingest-fixture\\C0000.MP4"
        prepared = {"status": "transfer_ready", "job_dir": self.directory.name, "files": [staged],
                    "write_target": {"root": "X:\\", "volume": ("fixture", 1)},
                    "offline_review": {"sha256": "c" * 64}}
        with patch.object(backend, "prepare_transfer", return_value=prepared):
            tab._prepare_btn.click()
            self._until(tab._commit_btn.isEnabled)
        self.assertEqual(tab._files_list.item(0).text(), staged)
        failure = {"status": "unconfirmed", "clip": "C0042", "error": "injected readback failure",
                   "journal": "X:\\transfer.jsonl", "committed_files": ["X:\\unverified.MP4"]}
        with patch.object(backend, "commit_transfer", return_value=failure) as service, \
                patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            tab._commit_btn.click()
            self.assertEqual(tab._files_list.count(), 0)
            self._until(lambda: service.called and not tab.writing)
        self.assertEqual(tab._files_list.count(), 0)
        self.assertIn("未确认", tab._job_status_pill.text())
        self.assertIn("injected readback failure", tab._issues_edit.toPlainText())
        self.assertIn(failure["journal"], tab._issues_edit.toPlainText())
        self.assertNotIn(failure["committed_files"][0], tab._issues_edit.toPlainText())

    def test_stopped_before_publication_separates_catalog_state_from_retained_files(self):
        tab = self.w.transcode_tab
        stage = "\\\\?\\Volume{aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa}\\.xavc-ingest-" + "b" * 32
        pending = str(Path(self.directory.name) / ("c" * 64 + ".pending"))
        journal = str(Path(self.directory.name) / ("transfer-" + "d" * 32 + ".jsonl"))
        for stage_path, claim_path in ((stage, pending), (None, None)):
            with self.subTest(retains_stage=bool(stage_path), retains_claim=bool(claim_path)):
                tab._files_list.addItem("old job result")
                tab.writing = True
                tab._on_commit_result(
                    tab._prepare_generation, None,
                    dict(status="stopped", publication_started=False, journal=journal,
                         error="unsupported MXF catalog reference",
                         retained_stage=stage_path, pending_claim=claim_path),
                )
                detail = tab._issues_edit.toPlainText()
                self.assertIn("提交已停止", tab._job_status_pill.text())
                self.assertIn("未公布正式片段", detail)
                self.assertIn("未更新编录", detail)
                self.assertIn("unsupported MXF catalog reference", detail)
                self.assertIn(journal, detail)
                self.assertNotIn("可能已部分写入", detail)
                self.assertEqual(stage in detail, bool(stage_path))
                self.assertEqual(pending in detail, bool(claim_path))
                if stage_path:
                    self.assertIn(f"卡上可能留有私有暂存：{stage_path}", detail)
                if claim_path:
                    self.assertIn(f"未决写入记录（报告路径）：{claim_path}", detail)
                self.assertEqual(tab._files_list.count(), 0)
                self.assertFalse(tab.writing)
                self.assertFalse(tab._reveal_catalog_report_btn.isEnabled())

    def test_stopped_result_without_explicit_boolean_does_not_claim_catalogs_unchanged(self):
        tab = self.w.transcode_tab
        for result in (None, dict(status="stopped"), dict(status="stopped", publication_started=True),
                       dict(status="stopped", publication_started=0),
                       dict(status="stopped", publication_started="false"),
                       dict(status="unconfirmed", publication_started=False)):
            with self.subTest(result=result):
                tab._on_commit_result(tab._prepare_generation, None, result)
                detail = tab._issues_edit.toPlainText()
                self.assertEqual(tab._job_status_pill.text(), "写入未确认")
                self.assertNotIn("未更新编录", detail)
                self.assertFalse(tab._reveal_catalog_report_btn.isEnabled())

    def test_catalog_report_reveal_requires_verified_matching_local_file(self):
        tab = self.w.transcode_tab
        self.w.tabs.setCurrentWidget(tab)
        base = Path(self.directory.name)
        name = "transfer-" + "a" * 32
        journal, report = base / (name + ".jsonl"), base / (name + "-catalog.json")
        journal.touch()
        report.write_text("{}", encoding="ascii")
        verified = dict(status="verified", clip="C0002", journal=str(journal),
                        catalog_report=str(report))

        def show(result):
            tab._on_commit_result(tab._prepare_generation, None, result)

        with patch.object(transcode_tab, "_reveal_local_report_file") as reveal:
            show(verified)
            button = tab._reveal_catalog_report_btn
            self.assertTrue(button.isEnabled())
            self.assertEqual(tab._catalog_report_edit.text(), str(report))
            button.click()
            reveal.assert_called_once_with(report)
            for result in (dict(verified, status="unconfirmed"),
                           dict(verified, catalog_report=str(base / "another.txt")),
                           dict(verified, journal=""),
                           dict(verified, journal=str(base / "bad.jsonl")),
                           dict(verified, journal=str(base / ("transfer-" + "b" * 32 + ".jsonl"))),
                           dict(verified, catalog_report_error="injected report error")):
                with self.subTest(result=result):
                    show(result)
                    self.assertFalse(button.isEnabled())
                    self.assertFalse(tab._catalog_report_row.isVisible())
            self.assertIn("读回核对通过", tab._job_status_pill.text())
            self.assertIn("injected report error", tab._issues_edit.toPlainText())
            show(verified)
            with patch.object(transcode_tab._paths, "real_root", side_effect=ValueError("reparse")):
                button.click()
            self.assertFalse(button.isEnabled())
            self.assertTrue(tab._catalog_report_note.isVisible())
            show(verified)
            report.unlink()
            button.click()
            self.assertFalse(button.isEnabled())
            self.assertTrue(tab._catalog_report_note.isVisible())
            reveal.assert_called_once()

    def test_custom_option_changes_revoke_stale_confirmation(self):
        tab = self.w.transcode_tab
        self.w.tabs.setCurrentWidget(tab)
        tab._input_edit.setText("candidate.mov")
        tab._card_root_edit.setText("X:\\")
        tab._preset_combo.setCurrentIndex(tab._preset_combo.findData("__custom__"))
        tab._resolution_combo.setCurrentIndex(tab._resolution_combo.findData(1080))
        tab._fps_combo.setCurrentIndex(tab._fps_combo.findData(30000))
        tab._bitrate_combo.setCurrentIndex(tab._bitrate_combo.findData(25))
        prepared = {"status": "transfer_ready", "job_dir": self.directory.name, "clip": "C0009",
                    "write_target": {"root": "X:\\", "volume": ("fixture", 1)},
                    "offline_review": {"sha256": "b"*64}}
        with patch.object(backend, "prepare_transfer", return_value=prepared, create=True):
            tab._prepare_btn.click()
            self._until(tab._commit_btn.isEnabled)

        captured = []
        with patch.object(QMessageBox, "question",
                          side_effect=lambda *a: (captured.append(a[2]), QMessageBox.No)[1]):
            tab._commit_btn.click()
        self.assertNotIn("C0009", captured[0])

        for combo, alt, orig in (
            (tab._resolution_combo, 2160, 1080),
            (tab._fps_combo, 60000, 30000),
            (tab._bitrate_combo, 50, 25),
        ):
            combo.setCurrentIndex(combo.findData(alt))
            self.assertFalse(tab._commit_btn.isEnabled())
            combo.setCurrentIndex(combo.findData(orig))
            self.assertTrue(tab._commit_btn.isEnabled())

    def test_card_destination_requires_confirmation_and_sets_writing(self):
        tab = self.w.transcode_tab
        self.w.tabs.setCurrentWidget(tab)
        tab._input_edit.setText("candidate.mov")
        tab._destination_combo.setCurrentIndex(tab._destination_combo.findData("card"))
        self.assertFalse(tab._temp_dir_edit.isEnabled())
        self.assertFalse(tab._prepare_btn.isEnabled())
        tab._card_root_edit.setText("X:\\")
        self.assertTrue(tab._prepare_btn.isEnabled())

        with patch.object(backend, "prepare_transfer", create=True) as svc:
            with patch.object(QMessageBox, "question", return_value=QMessageBox.No):
                tab._prepare_btn.click()
            svc.assert_not_called()
            self.assertFalse(tab.writing)

        ready, release = threading.Event(), threading.Event()

        def prepare(*args, **kwargs):
            ready.set()
            release.wait(4)
            return {"status": "transfer_ready", "job_dir": "X:\\.staging", "clip": "",
                    "write_target": {"root": "X:\\", "volume": ("fixture", 1)},
                    "offline_review": {"sha256": "c"*64}}

        with patch.object(backend, "prepare_transfer", side_effect=prepare, create=True) as svc:
            with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
                try:
                    tab._prepare_btn.click()
                    self._until(ready.is_set)
                    self.assertTrue(tab.writing)
                    self.assertEqual(svc.call_args.kwargs["destination"], "card")
                    self.assertIsNone(svc.call_args.kwargs["temp_dir"])
                finally:
                    release.set()
                    self._until(lambda: not tab._is_busy)
            self.assertFalse(tab.writing)
            self.assertTrue(tab._commit_btn.isEnabled())

    def _answer_question(self, button, choice):
        self.assertTrue(button.isEnabled())
        if self.app.platformName() != "windows":
            # Windows Qt's offscreen plugin cannot run a modal message box.
            with patch.object(QMessageBox, "question", return_value=choice) as question:
                button.click()
            question.assert_called_once()
            self.assertEqual(question.call_args.args[-1], QMessageBox.No)
            return question.call_args.args[1]

        timer = QTimer()
        seen = []

        def answer():
            dialog = QApplication.activeModalWidget()
            if not isinstance(dialog, QMessageBox):
                return
            timer.stop()
            seen.append((dialog.windowTitle(), dialog.standardButton(dialog.defaultButton())))
            response = dialog.button(choice)
            if response is None:
                dialog.reject()
            else:
                response.click()

        timer.timeout.connect(answer)
        timer.start(5)
        try:
            button.click()
        finally:
            timer.stop()
        self.assertEqual(len(seen), 1, "Expected one real confirmation dialog")
        self.assertEqual(seen[0][1], QMessageBox.No)
        return seen[0][0]

    def _exercise_real_transfer(self, layout, direct):
        base = Path(self.directory.name)
        self.assertNotIn(base.drive.casefold(), ("f:", "g:"))
        card_root, jobs, journal, selected = (base / name for name in
                                              ("disposable-card", "jobs", "journal", "selected-temp"))
        for path in (card_root, jobs, journal, selected):
            path.mkdir()
        root = volume_id(card_root)
        storage = Path(root[0]).joinpath(*card_root.parts[1:])
        mount = root[0], root[1] + 1
        card = transfer.CardTarget(card_root, mount, storage)

        def open_fixture(path, expected_volume=None):
            self.assertEqual(Path(path), card_root)
            if expected_volume is not None:
                self.assertEqual(tuple(expected_volume), mount)
            return card

        def check_fixture(target):
            self.assertIs(target, card)
            self.assertEqual(volume_id(target.root), root)

        catalogs = (card_root / DB, card_root / layout / "MEDIAPRO.XML")
        originals = empty_db(), empty_xml()
        for rel in args(layout)["directories"]:
            (card_root / rel).mkdir(parents=True, exist_ok=True)
        for path, data in zip(catalogs, originals):
            path.write_bytes(data)
        existing = card_root / layout / "CLIP/C0001.MXF"
        existing.write_bytes(b"synthetic inventory entry")
        source = base / "in.mov"
        fixture(source)

        tab = self.w.transcode_tab
        self.w.tabs.setCurrentWidget(tab)
        tab._input_edit.setText(str(source))
        tab._card_root_edit.setText(str(card_root))
        tab._detailed_cb.setChecked(True)
        dest = "card" if direct else "temp"
        tab._destination_combo.setCurrentIndex(tab._destination_combo.findData(dest))
        if direct:
            tab._preset_combo.setCurrentIndex(tab._preset_combo.findData("hd16_2997"))
            preset, speed, rate = "hd16_2997", "slow", 16
        else:
            tab._temp_dir_edit.setText(str(selected))
            tab._preset_combo.setCurrentIndex(tab._preset_combo.findData("__custom__"))
            tab._resolution_combo.setCurrentIndex(tab._resolution_combo.findData(1080))
            tab._fps_combo.setCurrentIndex(tab._fps_combo.findData(60000))
            tab._bitrate_combo.setCurrentIndex(tab._bitrate_combo.findData(35))
            preset, speed, rate = backend.custom_preset_id(1080, 60000, 35), "fast", 35
            tab._x264_preset_combo.setCurrentIndex(tab._x264_preset_combo.findData(speed))
        self.assertFalse(tab._commit_btn.isEnabled())

        with ExitStack() as stack:
            for target, method, options in (
                (transfer.CardTarget, "open", {"side_effect": open_fixture}),
                (transfer.CardTarget, "check", {"autospec": True, "side_effect": check_fixture}),
                (backend, "_confirmed_local", {"return_value": jobs}),
                (backend, "write_journal_dir", {"return_value": journal}),
                (backend, "tools", {"return_value": (FF, FP)}),
                (backend, "scan_card", {"side_effect": AssertionError("unexpected scan")}),
            ):
                stack.enter_context(patch.object(target, method, **options))
            with patch.object(transfer, "_read_catalog", side_effect=AssertionError("early catalog read")):
                if direct:
                    title = self._answer_question(tab._prepare_btn, QMessageBox.No)
                    self.assertIn("暂存候选", title)
                    self.assertEqual(list(jobs.iterdir()), [])
                    self.assertFalse(tab.writing)
                    self.assertIn("暂存候选", self._answer_question(tab._prepare_btn, QMessageBox.Yes))
                    self.assertTrue(tab.writing)
                else:
                    tab._prepare_btn.click()
                self._until(lambda: not tab._is_busy, seconds=40)
            self.assertFalse(tab.writing)
            self.assertTrue(tab._commit_btn.isEnabled(), tab._issues_edit.toPlainText())
            self.assertFalse(tab._inline_banner.isVisible())
            self.assertIn("待写入", tab._clip_label.text())
            job_dir = Path(tab._job_dir_edit.text())
            self.assertEqual(job_dir.parent, jobs)
            prep = json.loads((job_dir / "report.json").read_text(encoding="utf-8"))
            self.assertEqual(prep["status"], "transfer_ready")
            self.assertEqual(prep["issues"], [])
            self.assertEqual(prep["destination"], dest)
            self.assertEqual(prep["encoding"], dict(profile=preset, x264_preset=speed,
                                                     average_mbps=rate, min_mbps=rate, max_mbps=rate))
            self.assertEqual(tuple(path.read_bytes() for path in catalogs), originals)
            self.assertEqual(list(journal.iterdir()), [])
            stage = Path(prep["asset_dir"])
            self.assertEqual(stage.parent, storage if direct else selected)
            self.assertIn("确认写入", self._answer_question(tab._commit_btn, QMessageBox.No))
            self.assertTrue(tab._commit_btn.isEnabled())
            self.assertEqual(list(journal.iterdir()), [])
            late = card_root / "C0002.JPG"
            late.touch()
            self.assertIn("确认写入", self._answer_question(tab._commit_btn, QMessageBox.Yes))
            self.assertTrue(tab.writing)
            self._until(lambda: not tab.writing, seconds=40)

        self.assertIn("读回核对通过", tab._job_status_pill.text(), tab._issues_edit.toPlainText())
        self.assertEqual(tab._clip_label.text(), "C0003")
        self.assertFalse(tab._commit_btn.isEnabled())
        self.assertEqual([tab._files_list.item(i).text() for i in range(tab._files_list.count())],
                         [str(card_root / name) for name in assets(layout, 3)])
        self.assertEqual(inspect_db(catalogs[0].read_bytes())["movies"][0]["number"], 3)
        self.assertEqual({path.read_bytes() for path in journal.glob("*.old")}, set(originals))
        self.assertNotEqual(catalogs[1].read_bytes(), originals[1])
        self.assertEqual(existing.read_bytes(), b"synthetic inventory entry")
        self.assertTrue(late.is_file())
        self.assertEqual(stage.exists(), not direct)
        self.assertFalse(list(card_root.glob(transfer.STAGE_PREFIX + "*")))
        self.assertFalse(list(journal.glob("*.pending")))
        for path, key in zip(assets(layout, 3), ("mp4_fingerprint", "xml_fingerprint", "thumbnail_fingerprint")):
            data = (card_root / path).read_bytes()
            self.assertEqual(prep["media"][key], dict(size=len(data), sha256=sha256(data).hexdigest()))
        log, = journal.glob("transfer-*.jsonl")
        report, = journal.glob("transfer-*-catalog.json")
        self.assertTrue(tab._reveal_catalog_report_btn.isEnabled())
        self.assertEqual(tab._catalog_report_edit.text(), str(report))
        self.assertEqual(json.loads(report.read_bytes())["clip"], "C0003")
        text = tab._issues_edit.toPlainText()
        self.assertIn(str(log), text)
        for backup in journal.glob("*.old"):
            self.assertIn(str(backup), text)
        events = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
        self.assertEqual([e["event"] for e in events], [
            "intent", "catalog-read", "stage-owned", "place", "placed", "place", "placed",
            "place", "placed", "backup", "backed-up", "backup", "backed-up",
            "replace", "replaced", "replace", "replaced", "complete",
        ])

    @unittest.skipUnless(os.name == "nt", "Windows bound-volume fixture")
    def test_real_transfer_from_ui_direct_to_cf_fixture(self):
        self._exercise_real_transfer(CF_LAYOUT, True)

    @unittest.skipUnless(os.name == "nt", "Windows bound-volume fixture")
    def test_real_transfer_from_ui_selected_temp_to_sd_fixture(self):
        self._exercise_real_transfer(SD_LAYOUT, False)

    def test_preview_edition_only_allows_local_output(self):
        with patch.object(backend, "card_write_enabled", return_value=False):
            preview_win = window.Window()
            self.addCleanup(preview_win.close)
            tab = preview_win.transcode_tab
            self.assertEqual([tab._destination_combo.itemData(i) for i in range(tab._destination_combo.count())],
                             ["temp"])
            self.assertEqual(tab.selected_destination(), "temp")
            self.assertFalse(tab._destination_combo.isEnabled())
            self.assertTrue(tab._temp_dir_edit.isEnabled())

            tab._input_edit.setText("candidate.mov")
            tab._card_root_edit.setText("X:\\")
            with patch.object(backend, "prepare_transfer", return_value={
                "status": "transfer_ready", "job_dir": self.directory.name, "clip": "",
                "write_target": {"root": "X:\\", "volume": ("fixture", 1)},
                "offline_review": {"sha256": "d"*64},
            }, create=True) as svc:
                tab._prepare_btn.click()
                self._until(lambda: svc.called and not tab._is_busy)
                self.assertEqual(svc.call_args.kwargs["destination"], "temp")
                self.assertFalse(tab._commit_btn.isEnabled())

    @unittest.skipUnless(SD.exists() and CF.exists(),"local card snapshots not present")
    def test_snapshot_switch_uses_the_real_backend(self):
        tab=self.w.clips_tab
        for root,count in ((SD,52),(CF,29)):
            tab._root_edit.setText(str(root))
            tab._scan_btn.click()
            self._until(lambda: tab.scanned_root()==str(root) and tab._table.model().rowCount()==count)
            self.assertEqual(tab._table.model().columnCount(),11)
            self.assertFalse(self.w.transcode_tab._commit_btn.isEnabled())
        pictures=os.environ.get("XAVC_UI_CAPTURE_DIR")
        if pictures:
            target=Path(pictures)
            target.mkdir(parents=True,exist_ok=True)
            browser = self.w.grab()
            self.assertTrue(browser.save(str(target / f"browser-dpr-{browser.devicePixelRatioF():g}.png")))
            self.w.tabs.setCurrentIndex(1)
            self.app.processEvents()
            prepare = self.w.grab()
            self.assertTrue(prepare.save(str(target / f"prepare-dpr-{prepare.devicePixelRatioF():g}.png")))


if __name__=="__main__":
    unittest.main()
