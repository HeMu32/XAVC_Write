from __future__ import annotations

from typing import Any, Optional

from PyQt5.QtCore import QByteArray, QEvent, QSettings
from PyQt5.QtGui import QCloseEvent, QShowEvent
from PyQt5.QtWidgets import (
    QMainWindow,
    QStatusBar,
    QStyle,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from . import backend
from .views import (
    BoundedTaskRunner,
    ClipsTab,
    TranscodeTab,
    build_app_stylesheet,
    settings_file_path,
)
from .views.theme import make_plain_label


class Window(QMainWindow):
    """Chinese Windows PyQt5 workbench for XAVC browsing, preparation and append."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._screen_connected = False
        self.clips_tab: Optional[ClipsTab] = None
        self.transcode_tab: Optional[TranscodeTab] = None
        self._runner = BoundedTaskRunner(op_threads=2, media_threads=2, parent=self)

        self.setWindowTitle("XAVC Writer 工作台")
        self.setWindowIcon(self.style().standardIcon(QStyle.SP_DriveHDIcon))
        self.setMinimumSize(940, 620)
        self.resize(1220, 760)
        self.setStyleSheet(build_app_stylesheet())

        central = QWidget(self)
        central_layout = QVBoxLayout(central)
        central_layout.setContentsMargins(10, 10, 10, 6)
        central_layout.setSpacing(6)

        self.tabs = QTabWidget(central)
        self.tabs.setDocumentMode(False)

        self.clips_tab = ClipsTab(
            get_backend=self._get_backend,
            runner=self._runner,
            parent=self.tabs,
        )
        self.transcode_tab = TranscodeTab(
            get_backend=self._get_backend,
            runner=self._runner,
            get_browsed_root=self._current_browsed_root,
            parent=self.tabs,
        )

        self.tabs.addTab(
            self.clips_tab,
            self.style().standardIcon(QStyle.SP_DriveHDIcon),
            "卡上片段",
        )
        self.tabs.addTab(
            self.transcode_tab,
            self.style().standardIcon(QStyle.SP_FileDialogDetailedView),
            "转码与写卡",
        )
        central_layout.addWidget(self.tabs, 1)
        self.setCentralWidget(central)

        # Status bar with persistent plain-text status and read-only safety badge
        status_bar = QStatusBar(self)
        status_bar.setSizeGripEnabled(True)
        self._status_label = make_plain_label(
            "就绪：请选择卡目录并手动点击「扫描」，不会自动访问任何存储卡。",
            object_name="MutedText",
        )
        self._safety_pill = make_plain_label("仅追加 · 不初始化", object_name="SafetyPill")
        status_bar.addWidget(self._status_label, 1)
        status_bar.addPermanentWidget(self._safety_pill)
        self.setStatusBar(status_bar)

        self.clips_tab.status_message.connect(self._set_status_text)
        self.transcode_tab.status_message.connect(self._set_status_text)

        self._sync_dpr()
        self._load_settings()

    def _get_backend(self) -> Any:
        return backend

    def _current_browsed_root(self) -> str:
        return self.clips_tab.scanned_root() or self.clips_tab.current_root()

    def _set_status_text(self, message: str) -> None:
        self._status_label.setText(message)

    def _sync_dpr(self) -> None:
        if self.clips_tab is None:
            return
        dpr = float(self.devicePixelRatioF()) if hasattr(self, "devicePixelRatioF") else 1.0
        self.clips_tab.set_device_pixel_ratio(dpr)

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        self._sync_dpr()
        handle = self.windowHandle()
        if handle is not None and not self._screen_connected:
            handle.screenChanged.connect(lambda _screen: self._sync_dpr())
            self._screen_connected = True

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() in (QEvent.FontChange, QEvent.StyleChange, QEvent.PaletteChange):
            self._sync_dpr()

    def _load_settings(self) -> None:
        path = settings_file_path()
        if not path.is_file():
            return
        try:
            settings = QSettings(str(path), QSettings.IniFormat)
            geom = settings.value("window/geometry")
            if isinstance(geom, QByteArray) and not geom.isEmpty():
                self.restoreGeometry(geom)
            self.clips_tab.restore_state(settings)
            self.transcode_tab.restore_state(settings)
        except Exception:
            pass

    def _save_settings(self) -> None:
        path = settings_file_path()
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            settings = QSettings(str(path), QSettings.IniFormat)
            settings.setValue("window/geometry", self.saveGeometry())
            self.clips_tab.save_state(settings)
            self.transcode_tab.save_state(settings)
            settings.sync()
        except Exception:
            pass

    def closeEvent(self, event: QCloseEvent) -> None:
        if self.transcode_tab.writing:
            event.ignore()
            self._set_status_text("正在写入存储卡，请等待读回核对完成后再关闭。")
            return
        self.clips_tab.invalidate_pending_work()
        self.transcode_tab.invalidate_pending_work()
        self._save_settings()
        self._runner.shutdown()
        super().closeEvent(event)
