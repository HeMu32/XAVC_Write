"""Qt integration with local fixtures; never enumerates media from a real card."""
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
from PyQt5.QtCore import Qt
from PyQt5.QtGui import QGuiApplication
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication, QComboBox, QMessageBox
from xavcui import backend, window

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

    def _until(self,predicate):
        until=time.monotonic()+4
        while not predicate() and time.monotonic()<until:
            self.app.processEvents()
            time.sleep(.01)
        self.assertTrue(predicate())

    def test_launch_tabs_and_write_control(self):
        self.assertEqual(self.w.tabs.count(),2)
        self.assertEqual(len(backend.PRESETS),5)
        self.assertFalse(self.w.transcode_tab._commit_btn.isEnabled())
        self.w.tabs.setCurrentIndex(1)
        self.app.processEvents()
        self.assertTrue(self.w.transcode_tab._commit_btn.isVisible())
        self.assertFalse(self.w.transcode_tab._commit_btn.isEnabled())
        self.w.resize(996,650)
        self.app.processEvents()
        self.assertFalse(self.w.grab().isNull())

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

        def prepare(*args):
            ready.set()
            release.wait(4)
            return {"status": "failed", "writable": False}

        with patch.object(backend, "prepare_local", side_effect=prepare) as service:
            try:
                tab._prepare_btn.click()
                self._until(ready.is_set)
                self.assertFalse(combo.isEnabled())
                self.assertEqual(service.call_args.args,
                                 ("second clip.mov", tab.selected_preset_id(), "bt601_625_tv", None, False))
                self.assertFalse(tab._commit_btn.isEnabled())
            finally:
                release.set()
                self._until(combo.isEnabled)

        tab._input_edit.setText("third clip.mov")
        with patch.object(backend, "prepare_local", return_value={"status": "failed"}) as service:
            tab._prepare_btn.click()
            self._until(lambda: service.called and combo.isEnabled())
            self.assertIsNone(service.call_args.args[2])

    def test_catalog_candidate_does_not_enable_card_writing(self):
        tab = self.w.transcode_tab
        self.w.tabs.setCurrentWidget(tab)
        tab._input_edit.setText("candidate source.mov")
        with patch.object(backend, "prepare_local", return_value={
            "status": "catalog_candidate", "job_dir": self.directory.name, "writable": True,
        }) as service:
            tab._prepare_btn.click()
            self._until(lambda: tab._job_dir_edit.text() == self.directory.name)
            self.assertTrue(service.called)
            self.assertFalse(tab._commit_btn.isEnabled())

    def test_pinned_job_requires_matching_form_and_confirmation(self):
        tab = self.w.transcode_tab
        self.w.tabs.setCurrentWidget(tab)
        tab._input_edit.setText("candidate.mov")
        tab._card_root_edit.setText("X:\\")
        volume = ("fixture", 1)
        prepared = {"status": "catalog_candidate", "job_dir": self.directory.name, "clip": "C0002",
                    "write_target": {"root": "X:\\", "volume": volume},
                    "offline_review": {"sha256": "a"*64}}
        with patch.object(backend, "prepare_local", return_value=prepared):
            tab._prepare_btn.click()
            self._until(tab._commit_btn.isEnabled)

        tab._card_root_edit.setText("Y:\\")
        self.assertFalse(tab._commit_btn.isEnabled())
        tab._card_root_edit.setText("X:\\")
        with patch.object(backend, "commit_prepared", return_value={"status": "verified"}) as commit:
            with patch.object(QMessageBox, "question", return_value=QMessageBox.No):
                tab._commit_btn.click()
            commit.assert_not_called()
            with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
                tab._commit_btn.click()
                self._until(lambda: commit.called and not tab.writing)
            commit.assert_called_once_with(self.directory.name, "a"*64, "X:\\", volume)
            self.assertIn("读回核对通过", tab._job_status_pill.text())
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
            scale=os.environ.get("QT_SCALE_FACTOR","1")
            self.assertTrue(self.w.grab().save(str(target/f"browser-scale-{scale}.png")))
            self.w.tabs.setCurrentIndex(1)
            self.app.processEvents()
            self.assertTrue(self.w.grab().save(str(target/f"prepare-scale-{scale}.png")))


if __name__=="__main__":
    unittest.main()
