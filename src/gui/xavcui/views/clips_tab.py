from __future__ import annotations

from typing import Any, Callable, Optional

from PyQt5.QtCore import QModelIndex, QPoint, QSettings, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QImage
from PyQt5.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMenu,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QStyle,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from .clip_model import (
    COL_NAME,
    COL_THUMB,
    COLUMN_HEADERS,
    DEFAULT_COLUMN_WIDTHS,
    KEY_ROLE,
    MIN_COLUMN_WIDTHS,
    ClipRecord,
    ClipSortFilterProxyModel,
    ClipTableModel,
    render_letterboxed_pixmap,
    render_placeholder_pixmap,
)
from .theme import (
    format_actual_bps,
    format_audio_lines,
    format_card_layout,
    format_card_state,
    format_db_mbps,
    format_header_kbps,
    format_issues_block,
    format_size,
    list_logical_drive_roots,
    make_plain_label,
    open_readonly_directory_dialog,
    safe_tooltip_text,
)
from .workers import BoundedTaskRunner

MAX_INFLIGHT_INSPECT = 6
MAX_INFLIGHT_THUMB = 8
VIEWPORT_DEBOUNCE_MS = 50
VIEWPORT_OVERSCAN = 4
INITIAL_FALLBACK_WINDOW = 20
DETAIL_THUMB_W = 224
DETAIL_THUMB_H = 126
MAX_DECODED_THUMB_W = 480
MAX_DECODED_THUMB_H = 270


def _decode_thumbnail_bytes(raw: Any) -> Optional[QImage]:
    """Decode thumbnail bytes to a memory-bounded QImage inside a worker thread."""
    if not raw or not isinstance(raw, (bytes, bytearray, memoryview)):
        return None
    img = QImage()
    if not img.loadFromData(bytes(raw)):
        return None
    if img.isNull():
        return None
    if img.width() > MAX_DECODED_THUMB_W or img.height() > MAX_DECODED_THUMB_H:
        img = img.scaled(
            MAX_DECODED_THUMB_W,
            MAX_DECODED_THUMB_H,
            Qt.KeepAspectRatio,
            Qt.SmoothTransformation,
        )
    return img


def _set_widget_severity(widget: QWidget, severity: str) -> None:
    widget.setProperty("severity", severity)
    style = widget.style()
    if style is not None:
        style.unpolish(widget)
        style.polish(widget)
    widget.updateGeometry()
    widget.update()


def _set_pill(pill: QLabel, text: str, severity: str, tooltip: str = "") -> None:
    pill.setText(text)
    pill.setToolTip(safe_tooltip_text(tooltip))
    _set_widget_severity(pill, severity)
    pill.adjustSize()
    pill.updateGeometry()


class _ClipDetailPanel(QFrame):
    """Read-only plain-text clip inspector for the selected row."""

    reveal_requested = pyqtSignal(str)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("PanelCard")
        self._current_key: Optional[str] = None
        self._current_record: Optional[ClipRecord] = None
        self._current_image: Optional[QImage] = None
        self._dpr: float = 1.0

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        outer.addWidget(scroll)

        body = QWidget(scroll)
        layout = QVBoxLayout(body)
        layout.setContentsMargins(11, 10, 11, 10)
        layout.setSpacing(8)

        title_row = QHBoxLayout()
        title_row.setSpacing(8)
        self._title_label = make_plain_label("片段详情", object_name="SectionTitle")
        self._status_pill = make_plain_label("未选择", object_name="StatusPill")
        self._status_pill.setSizePolicy(QSizePolicy.Minimum, QSizePolicy.Fixed)
        _set_widget_severity(self._status_pill, "info")
        title_row.addWidget(self._title_label)
        title_row.addStretch(1)
        title_row.addWidget(self._status_pill)
        layout.addLayout(title_row)

        self._preview_label = QLabel(body)
        self._preview_label.setTextFormat(Qt.PlainText)
        self._preview_label.setAlignment(Qt.AlignCenter)
        self._preview_label.setMinimumHeight(DETAIL_THUMB_H + 6)
        layout.addWidget(self._preview_label)

        self._name_label = make_plain_label(
            "请选择左侧列表中的片段",
            word_wrap=True,
            selectable=True,
            object_name="SectionTitle",
        )
        layout.addWidget(self._name_label)

        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignLeft | Qt.AlignTop)
        form.setFormAlignment(Qt.AlignTop)
        form.setHorizontalSpacing(8)
        form.setVerticalSpacing(5)

        self._fields: dict[str, QLabel] = {}
        field_specs = (
            ("availability", "文件存在性"),
            ("path", "相对路径"),
            ("format", "格式"),
            ("dimensions", "分辨率"),
            ("fps", "帧率"),
            ("size", "文件大小"),
            ("db_mbps", "DB 声明码率"),
            ("header_kbps", "文件头声明"),
            ("actual_bps", "实际视频码率"),
            ("audio", "音频流"),
            ("thumbnail", "缩略图引用"),
        )
        for key, caption in field_specs:
            caption_lbl = make_plain_label(f"{caption}：", object_name="MutedText")
            value_lbl = make_plain_label("—", word_wrap=True, selectable=True)
            value_lbl.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
            self._fields[key] = value_lbl
            form.addRow(caption_lbl, value_lbl)
        layout.addLayout(form)

        self._issues_frame = QFrame(body)
        self._issues_frame.setObjectName("BannerBox")
        _set_widget_severity(self._issues_frame, "warn")
        issues_layout = QVBoxLayout(self._issues_frame)
        issues_layout.setContentsMargins(8, 7, 8, 7)
        issues_layout.setSpacing(4)
        issues_layout.addWidget(make_plain_label("片段提示 / 问题", object_name="BannerTitle"))
        self._issues_text = make_plain_label("", word_wrap=True, selectable=True)
        issues_layout.addWidget(self._issues_text)
        self._issues_frame.setVisible(False)
        layout.addWidget(self._issues_frame)

        self._reveal_btn = QPushButton("打开文件位置", body)
        self._reveal_btn.setIcon(self.style().standardIcon(QStyle.SP_DirOpenIcon))
        self._reveal_btn.setEnabled(False)
        self._reveal_btn.setToolTip("在资源管理器中定位该文件（不会打开或播放媒体）")
        self._reveal_btn.clicked.connect(self._on_reveal_clicked)
        layout.addWidget(self._reveal_btn)

        layout.addStretch(1)
        scroll.setWidget(body)
        self._refresh_preview()

    def set_device_pixel_ratio(self, dpr: float) -> None:
        clamped = max(1.0, float(dpr))
        if abs(clamped - self._dpr) < 0.01:
            return
        self._dpr = clamped
        self._refresh_preview()

    def clear(self) -> None:
        self._current_key = None
        self._current_record = None
        self._current_image = None
        self._name_label.setText("请选择左侧列表中的片段")
        _set_pill(self._status_pill, "未选择", "info")
        for lbl in self._fields.values():
            lbl.setText("—")
        self._issues_frame.setVisible(False)
        self._issues_text.setText("")
        self._reveal_btn.setEnabled(False)
        self._reveal_btn.setToolTip("在资源管理器中定位该文件（不会打开或播放媒体）")
        self._refresh_preview()

    def show_record(
        self,
        rec: Optional[ClipRecord],
        image: Optional[QImage],
        *,
        can_reveal: bool,
    ) -> None:
        if rec is None:
            self.clear()
            return
        self._current_key = rec.key
        self._current_record = rec
        self._current_image = image

        self._name_label.setText(rec.name or rec.path or rec.key)
        status_text, _, tone = rec.status_summary()
        _set_pill(self._status_pill, status_text, tone)

        if rec.present:
            self._fields["availability"].setText("本地可读")
        elif rec.is_snapshot_only:
            self._fields["availability"].setText("仅快照记录（媒体未复制到本地）")
        else:
            self._fields["availability"].setText("缺文件（编录引用但未见媒体）")

        self._fields["path"].setText(rec.path or "—")
        self._fields["format"].setText(rec.format or "—")

        if rec.dimensions:
            self._fields["dimensions"].setText(rec.dimensions)
        elif rec.is_snapshot_only:
            self._fields["dimensions"].setText("未复制（快照未含媒体）")
        elif rec.is_truly_missing:
            self._fields["dimensions"].setText("缺文件")
        elif rec.inspect_state == "loading":
            self._fields["dimensions"].setText("检查中…")
        else:
            self._fields["dimensions"].setText("—")

        self._fields["fps"].setText(rec.fps or "—")
        self._fields["size"].setText(
            format_size(rec.size, present=rec.present, captured=rec.captured)
        )
        self._fields["db_mbps"].setText(format_db_mbps(rec.db_mbps))
        self._fields["header_kbps"].setText(
            format_header_kbps(
                rec.header_kbps,
                present=rec.present,
                captured=rec.captured,
                inspect_state=rec.inspect_state,
                detailed=True,
            )
        )

        self._fields["actual_bps"].setText(
            format_actual_bps(
                rec.actual_bps,
                present=rec.present,
                captured=rec.captured,
                inspect_state=rec.inspect_state,
            )
        )

        audio_lines = format_audio_lines(rec.audio)
        self._fields["audio"].setText("\n".join(audio_lines) if audio_lines else "—")
        self._fields["thumbnail"].setText(rec.thumbnail or "无")

        issues = list(rec.issues)
        if rec.inspect_error:
            issues.append(f"媒体信息探测异常：{rec.inspect_error}")
        if issues:
            _set_widget_severity(self._issues_frame, "error" if rec.is_truly_missing else "warn")
            self._issues_text.setText(format_issues_block(issues))
            self._issues_frame.setVisible(True)
        else:
            self._issues_frame.setVisible(False)
            self._issues_text.setText("")

        allow_reveal = bool(can_reveal and rec.present)
        self._reveal_btn.setEnabled(allow_reveal)
        if allow_reveal:
            self._reveal_btn.setToolTip("在资源管理器中定位该文件（不会打开或播放媒体）")
        elif rec.is_snapshot_only:
            self._reveal_btn.setToolTip("当前为元数据快照记录，媒体文件未复制到本地")
        else:
            self._reveal_btn.setToolTip("文件不存在，无法定位")

        self._refresh_preview()

    def _refresh_preview(self) -> None:
        if self._current_image is not None and not self._current_image.isNull():
            pix = render_letterboxed_pixmap(self._current_image, DETAIL_THUMB_W, DETAIL_THUMB_H, self._dpr)
            self._preview_label.setPixmap(pix)
            return
        if self._current_record is None:
            label, tone = "无预览", "neutral"
        elif self._current_record.thumb_state == "loading":
            label, tone = "缩略图载入中…", "neutral"
        elif self._current_record.thumb_state == "snapshot":
            label, tone = "快照未复制缩略图", "snapshot"
        elif self._current_record.is_truly_missing and self._current_record.thumb_state == "missing":
            label, tone = "文件缺失", "error"
        elif self._current_record.thumbnail and self._current_record.thumb_state == "missing":
            label, tone = "引用缩略图不可用", "neutral"
        elif self._current_record.thumbnail:
            label, tone = "无预览", "neutral"
        else:
            label, tone = "无编录缩略图", "neutral"
        pix = render_placeholder_pixmap(
            DETAIL_THUMB_W,
            DETAIL_THUMB_H,
            self._dpr,
            label,
            tone=tone,
        )
        self._preview_label.setPixmap(pix)

    def _on_reveal_clicked(self) -> None:
        if self._current_key:
            self.reveal_requested.emit(self._current_key)


class ClipsTab(QWidget):
    """Tab 0: Read-only card browser with bounded async inspect & thumbnail loading."""

    status_message = pyqtSignal(str)
    root_changed = pyqtSignal(str)

    def __init__(
        self,
        *,
        get_backend: Callable[[], Any],
        runner: BoundedTaskRunner,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._get_backend = get_backend
        self._runner = runner
        self._scan_generation: int = 0
        self._scanned_root: str = ""
        self._saved_capture: bool = False
        self._is_scanning: bool = False
        self._selected_key: Optional[str] = None
        self._inflight_inspect: set[str] = set()
        self._inflight_thumb: set[str] = set()

        self._model = ClipTableModel(self)
        self._proxy = ClipSortFilterProxyModel(self)
        self._proxy.setSourceModel(self._model)

        self._viewport_timer = QTimer(self)
        self._viewport_timer.setSingleShot(True)
        self._viewport_timer.setInterval(VIEWPORT_DEBOUNCE_MS)
        self._viewport_timer.timeout.connect(self._dispatch_visible_work)

        self._build_ui()
        self._populate_logical_drives()

    def _build_ui(self) -> None:
        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(10, 10, 10, 8)
        root_layout.setSpacing(6)

        # --- Top source / scan bar ---
        bar_frame = QFrame(self)
        bar_frame.setObjectName("SurfaceCard")
        bar_layout = QHBoxLayout(bar_frame)
        bar_layout.setContentsMargins(10, 6, 10, 6)
        bar_layout.setSpacing(7)

        bar_layout.addWidget(make_plain_label("卡根目录：", object_name="SectionTitle"))

        self._drive_combo = QComboBox(bar_frame)
        self._drive_combo.setMinimumWidth(112)
        self._drive_combo.setToolTip("仅读取系统逻辑盘符列表，不自动访问存储卡")
        self._drive_combo.activated.connect(self._on_drive_picked)
        bar_layout.addWidget(self._drive_combo)

        self._refresh_drives_btn = QPushButton(bar_frame)
        self._refresh_drives_btn.setIcon(self.style().standardIcon(QStyle.SP_DriveHDIcon))
        self._refresh_drives_btn.setToolTip("刷新已知逻辑盘符（不访问介质）")
        self._refresh_drives_btn.clicked.connect(self._populate_logical_drives)
        bar_layout.addWidget(self._refresh_drives_btn)

        self._root_edit = QLineEdit(bar_frame)
        self._root_edit.setPlaceholderText("选择存储卡根目录或离线快照目录，点击「扫描」开始只读读取…")
        self._root_edit.setClearButtonEnabled(True)
        self._root_edit.returnPressed.connect(self.start_scan)
        self._root_edit.textChanged.connect(self._on_root_text_changed)
        bar_layout.addWidget(self._root_edit, 1)

        self._browse_btn = QPushButton("选择目录…", bar_frame)
        self._browse_btn.setIcon(self.style().standardIcon(QStyle.SP_DirOpenIcon))
        self._browse_btn.setToolTip("只读选择目录（禁止在对话框中新建文件夹）")
        self._browse_btn.clicked.connect(self._on_browse_root)
        bar_layout.addWidget(self._browse_btn)

        self._scan_btn = QPushButton("扫描", bar_frame)
        self._scan_btn.setObjectName("PrimaryButton")
        self._scan_btn.setIcon(self.style().standardIcon(QStyle.SP_BrowserReload))
        self._scan_btn.setEnabled(False)
        self._scan_btn.clicked.connect(self.start_scan)
        bar_layout.addWidget(self._scan_btn)

        root_layout.addWidget(bar_frame)

        # --- Compact combined summary + filter + column-fit card ---
        toolbar_card = QFrame(self)
        toolbar_card.setObjectName("SurfaceCard")
        toolbar_layout = QVBoxLayout(toolbar_card)
        toolbar_layout.setContentsMargins(10, 6, 10, 6)
        toolbar_layout.setSpacing(5)

        summary_row = QHBoxLayout()
        summary_row.setContentsMargins(0, 0, 0, 0)
        summary_row.setSpacing(8)

        self._state_pill = make_plain_label("待扫描", object_name="StatusPill")
        self._state_pill.setSizePolicy(QSizePolicy.Minimum, QSizePolicy.Fixed)
        _set_widget_severity(self._state_pill, "info")

        self._capture_pill = make_plain_label("元数据快照", object_name="StatusPill")
        self._capture_pill.setSizePolicy(QSizePolicy.Minimum, QSizePolicy.Fixed)
        self._capture_pill.setToolTip("当前读取的是离线元数据快照，媒体文件与缩略图未复制到本地")
        _set_widget_severity(self._capture_pill, "info")
        self._capture_pill.setVisible(False)

        self._layout_label = make_plain_label("布局：未扫描", object_name="MutedText")
        self._counts_label = make_plain_label("片段：0", object_name="MutedText")

        self._busy_bar = QProgressBar(toolbar_card)
        self._busy_bar.setRange(0, 0)
        self._busy_bar.setTextVisible(False)
        self._busy_bar.setMaximumWidth(110)
        self._busy_bar.setMaximumHeight(11)
        self._busy_bar.setVisible(False)

        summary_row.addWidget(self._state_pill)
        summary_row.addWidget(self._capture_pill)
        summary_row.addWidget(self._layout_label)
        summary_row.addWidget(self._counts_label)
        summary_row.addStretch(1)
        summary_row.addWidget(self._busy_bar)
        toolbar_layout.addLayout(summary_row)

        divider = QFrame(toolbar_card)
        divider.setObjectName("ThinDivider")
        divider.setFrameShape(QFrame.HLine)
        toolbar_layout.addWidget(divider)

        filter_row = QHBoxLayout()
        filter_row.setContentsMargins(0, 0, 0, 0)
        filter_row.setSpacing(8)

        self._search_edit = QLineEdit(toolbar_card)
        self._search_edit.setPlaceholderText("筛选名称、相对路径、格式、音频或问题…")
        self._search_edit.setClearButtonEnabled(True)
        self._search_edit.textChanged.connect(self._on_filter_changed)
        filter_row.addWidget(self._search_edit, 1)

        self._issues_only_cb = QCheckBox("仅显示缺文件 / 有提示", toolbar_card)
        self._issues_only_cb.toggled.connect(self._on_filter_changed)
        filter_row.addWidget(self._issues_only_cb)

        self._filter_count_label = make_plain_label("", object_name="MutedText")
        filter_row.addWidget(self._filter_count_label)

        self._scroll_hint_label = make_plain_label("横向滚动查看全部列", object_name="MutedText")
        self._scroll_hint_label.setVisible(False)
        filter_row.addWidget(self._scroll_hint_label)

        self._fit_cols_btn = QPushButton("适配列宽", toolbar_card)
        self._fit_cols_btn.setObjectName("CompactButton")
        self._fit_cols_btn.setToolTip("按当前表格宽度等比调整所有列宽，使全部 11 列一次可见")
        self._fit_cols_btn.clicked.connect(self.fit_columns_to_viewport)
        filter_row.addWidget(self._fit_cols_btn)

        self._reset_cols_btn = QPushButton("默认列宽", toolbar_card)
        self._reset_cols_btn.setObjectName("CompactButton")
        self._reset_cols_btn.setToolTip("恢复默认列宽（可自由拖动或横向滚动）")
        self._reset_cols_btn.clicked.connect(self.reset_default_columns)
        filter_row.addWidget(self._reset_cols_btn)

        toolbar_layout.addLayout(filter_row)
        root_layout.addWidget(toolbar_card)

        # --- Inline error / card issues banner ---
        self._banner_frame = QFrame(self)
        self._banner_frame.setObjectName("BannerBox")
        _set_widget_severity(self._banner_frame, "warn")
        banner_layout = QVBoxLayout(self._banner_frame)
        banner_layout.setContentsMargins(10, 7, 10, 7)
        banner_layout.setSpacing(3)
        self._banner_title = make_plain_label("", object_name="BannerTitle")
        self._banner_body = make_plain_label("", word_wrap=True, selectable=True)
        banner_layout.addWidget(self._banner_title)
        banner_layout.addWidget(self._banner_body)
        self._banner_frame.setVisible(False)
        root_layout.addWidget(self._banner_frame)

        # --- Main splitter: QTableView + Detail panel ---
        self._splitter = QSplitter(Qt.Horizontal, self)
        self._splitter.setChildrenCollapsible(False)
        self._splitter.splitterMoved.connect(self._update_horizontal_affordance)

        self._table = QTableView(self._splitter)
        self._table.setModel(self._proxy)
        self._table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self._table.setSelectionMode(QAbstractItemView.SingleSelection)
        self._table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self._table.setAlternatingRowColors(True)
        self._table.setSortingEnabled(True)
        self._table.setWordWrap(False)
        self._table.setShowGrid(False)
        self._table.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self._table.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
        self._table.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self._table.setContextMenuPolicy(Qt.CustomContextMenu)
        self._table.customContextMenuRequested.connect(self._on_table_context_menu)

        v_header = self._table.verticalHeader()
        v_header.setVisible(False)
        row_h = max(46, self.fontMetrics().height() * 2 + 10)
        v_header.setDefaultSectionSize(row_h)

        h_header = self._table.horizontalHeader()
        h_header.setSectionsMovable(False)
        h_header.setStretchLastSection(False)
        h_header.setHighlightSections(False)
        h_header.setMinimumSectionSize(44)
        h_header.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        h_header.setSectionResizeMode(QHeaderView.Interactive)
        h_header.sortIndicatorChanged.connect(self._on_view_layout_changed)
        h_header.sectionResized.connect(self._update_horizontal_affordance)
        for col, width in enumerate(DEFAULT_COLUMN_WIDTHS):
            self._table.setColumnWidth(col, width)
        self._table.sortByColumn(COL_NAME, Qt.AscendingOrder)

        self._table.verticalScrollBar().valueChanged.connect(self._on_view_layout_changed)
        self._table.verticalScrollBar().rangeChanged.connect(self._on_view_layout_changed)
        self._table.selectionModel().currentRowChanged.connect(self._on_selection_changed)

        self._detail_panel = _ClipDetailPanel(self._splitter)
        self._detail_panel.setMinimumWidth(240)
        self._detail_panel.reveal_requested.connect(self._reveal_clip_by_key)

        self._splitter.addWidget(self._table)
        self._splitter.addWidget(self._detail_panel)
        self._splitter.setStretchFactor(0, 4)
        self._splitter.setStretchFactor(1, 1)
        self._splitter.setSizes([930, 270])

        root_layout.addWidget(self._splitter, 1)

    # --- Public helpers for Window ---

    def current_root(self) -> str:
        return self._root_edit.text().strip()

    def scanned_root(self) -> str:
        return self._scanned_root

    def set_device_pixel_ratio(self, dpr: float) -> None:
        self._model.set_device_pixel_ratio(dpr)
        self._detail_panel.set_device_pixel_ratio(dpr)

    def fit_columns_to_viewport(self) -> None:
        """Fit all columns cleanly into the current table viewport width with readable minimums."""
        avail = max(0, self._table.viewport().width() - 4)
        if avail <= 0:
            return
        min_total = sum(MIN_COLUMN_WIDTHS)
        if avail <= min_total:
            for col, width in enumerate(MIN_COLUMN_WIDTHS):
                self._table.setColumnWidth(col, width)
            self._update_horizontal_affordance()
            return

        default_total = sum(DEFAULT_COLUMN_WIDTHS)
        extra_budget = avail - min_total
        weight_base = [max(1, d - m) for d, m in zip(DEFAULT_COLUMN_WIDTHS, MIN_COLUMN_WIDTHS)]
        weight_sum = sum(weight_base)
        assigned: list[int] = []
        for idx, (min_w, def_w, weight) in enumerate(
            zip(MIN_COLUMN_WIDTHS, DEFAULT_COLUMN_WIDTHS, weight_base)
        ):
            if idx == COL_THUMB:
                # Keep thumbnail column crisp and compact rather than over-stretching it.
                w = min(def_w, max(min_w, int(round(def_w * min(1.0, avail / max(1, default_total))))))
            else:
                share = int(extra_budget * (weight / max(1, weight_sum)))
                w = min_w + share
            assigned.append(w)

        diff = avail - sum(assigned)
        if diff > 0:
            assigned[COL_NAME] += diff
        for col, width in enumerate(assigned):
            self._table.setColumnWidth(col, width)
        self._update_horizontal_affordance()

    def reset_default_columns(self) -> None:
        for col, width in enumerate(DEFAULT_COLUMN_WIDTHS):
            self._table.setColumnWidth(col, width)
        self._update_horizontal_affordance()

    def _update_horizontal_affordance(self, *_args: Any) -> None:
        if not hasattr(self, "_table") or not hasattr(self, "_scroll_hint_label"):
            return
        viewport_w = self._table.viewport().width()
        total_w = sum(self._table.columnWidth(c) for c in range(len(COLUMN_HEADERS)))
        overflow = viewport_w > 0 and total_w > viewport_w + 4
        self._scroll_hint_label.setVisible(overflow)

    def save_state(self, settings: QSettings) -> None:
        widths = [self._table.columnWidth(c) for c in range(len(COLUMN_HEADERS))]
        settings.setValue("clips/column_widths", widths)
        h_header = self._table.horizontalHeader()
        settings.setValue("clips/sort_column", int(h_header.sortIndicatorSection()))
        settings.setValue("clips/sort_order", int(h_header.sortIndicatorOrder()))
        settings.setValue("clips/splitter_sizes", self._splitter.sizes())

    def restore_state(self, settings: QSettings) -> None:
        raw_widths = settings.value("clips/column_widths")
        if isinstance(raw_widths, list) and len(raw_widths) == len(COLUMN_HEADERS):
            for col, val in enumerate(raw_widths):
                try:
                    w = int(val)
                except (TypeError, ValueError):
                    continue
                if w >= 40:
                    self._table.setColumnWidth(col, w)

        try:
            sort_col = int(settings.value("clips/sort_column", COL_NAME))
            sort_ord = Qt.SortOrder(int(settings.value("clips/sort_order", int(Qt.AscendingOrder))))
            if 0 <= sort_col < len(COLUMN_HEADERS):
                self._table.sortByColumn(sort_col, sort_ord)
        except (TypeError, ValueError):
            pass

        raw_sizes = settings.value("clips/splitter_sizes")
        if isinstance(raw_sizes, list) and len(raw_sizes) == 2:
            try:
                sizes = [max(200, int(v)) for v in raw_sizes]
                self._splitter.setSizes(sizes)
            except (TypeError, ValueError):
                pass
        self._update_horizontal_affordance()

    def invalidate_pending_work(self) -> None:
        self._scan_generation += 1
        self._viewport_timer.stop()
        self._inflight_inspect.clear()
        self._inflight_thumb.clear()
        self._runner.clear_pending_media()

    # --- Drive / root selection (no automatic media access) ---

    def _populate_logical_drives(self) -> None:
        self._drive_combo.blockSignals(True)
        self._drive_combo.clear()
        self._drive_combo.addItem("已知盘符…", "")
        for drive in list_logical_drive_roots():
            self._drive_combo.addItem(drive, drive)
        self._drive_combo.setCurrentIndex(0)
        self._drive_combo.blockSignals(False)

    def _on_drive_picked(self, index: int) -> None:
        drive = self._drive_combo.itemData(index)
        if drive:
            self._root_edit.setText(str(drive))
            self.status_message.emit(f"已选择路径 {drive}，点击「扫描」开始只读读取。")

    def _on_browse_root(self) -> None:
        selected = open_readonly_directory_dialog(
            self,
            "只读选择存储卡根目录或离线目录",
            start_dir=self.current_root(),
        )
        if selected:
            self._root_edit.setText(selected)
            self.status_message.emit(f"已选择目录 {selected}，点击「扫描」开始只读读取。")

    def _on_root_text_changed(self, text: str) -> None:
        cleaned = text.strip()
        self._scan_btn.setEnabled(bool(cleaned) and not self._is_scanning)
        self.root_changed.emit(cleaned)

    # --- Explicit scan lifecycle ---

    def start_scan(self) -> None:
        root = self.current_root()
        if not root or self._is_scanning:
            return

        self._scan_generation += 1
        gen = self._scan_generation
        self._viewport_timer.stop()
        self._inflight_inspect.clear()
        self._inflight_thumb.clear()
        self._runner.clear_pending_media()

        self._set_scanning_busy(True)
        self._hide_banner()
        self._capture_pill.setVisible(False)
        _set_pill(self._state_pill, "扫描中…", "info")
        self.status_message.emit(f"正在只读扫描：{root}")

        backend_mod = self._get_backend()
        self._runner.submit_op(
            generation=gen,
            token=root,
            fn=lambda: backend_mod.scan_card(root),
            is_stale=lambda g=gen: g != self._scan_generation,
            on_success=self._on_scan_succeeded,
            on_error=self._on_scan_failed,
            priority=2,
        )

    def _set_scanning_busy(self, busy: bool) -> None:
        self._is_scanning = busy
        self._busy_bar.setVisible(busy)
        self._drive_combo.setEnabled(not busy)
        self._refresh_drives_btn.setEnabled(not busy)
        self._root_edit.setEnabled(not busy)
        self._browse_btn.setEnabled(not busy)
        self._scan_btn.setEnabled((not busy) and bool(self.current_root()))

    def _clear_scan_view(self) -> None:
        """Reset scanned state, table rows, detail panel, and lazy work flags cleanly."""
        self._viewport_timer.stop()
        self._inflight_inspect.clear()
        self._inflight_thumb.clear()
        self._runner.clear_pending_media()
        self._scanned_root = ""
        self._saved_capture = False
        self._selected_key = None
        self._capture_pill.setVisible(False)
        self._layout_label.setText("布局：未扫描")
        self._model.clear()
        self._detail_panel.clear()
        self._update_counts_labels()
        self._update_horizontal_affordance()

    def _on_scan_succeeded(self, gen: int, root: Any, result: Any) -> None:
        if gen != self._scan_generation:
            return
        self._set_scanning_busy(False)

        rows = result.get("rows") if isinstance(result, dict) else None
        if not isinstance(result, dict) or (rows is not None and not isinstance(rows, list)):
            self._clear_scan_view()
            self._show_banner("error", "扫描返回格式异常", "后端 scan_card 未返回有效的字典或片段列表。")
            _set_pill(self._state_pill, "扫描异常", "error")
            self.status_message.emit("扫描失败：返回结构无效。")
            return

        self._scanned_root = str(root)
        layout_str = str(result.get("layout") or "")
        state_str = str(result.get("state") or "")
        saved_capture = bool(result.get("saved_capture", False))
        issues = [str(i) for i in (result.get("issues") or []) if str(i).strip()]
        rows = rows or []

        self._saved_capture = saved_capture
        self._model.set_rows(rows, saved_capture=saved_capture)
        self._selected_key = None
        self._detail_panel.clear()

        state_label, severity, state_hint = format_card_state(state_str)
        _set_pill(self._state_pill, state_label, severity, tooltip=state_hint)
        self._capture_pill.setVisible(saved_capture)
        if saved_capture:
            self._capture_pill.adjustSize()
            self._capture_pill.updateGeometry()

        self._layout_label.setText(f"布局：{format_card_layout(layout_str)}")
        self._update_counts_labels()
        self._update_horizontal_affordance()

        if issues:
            banner_sev = "error" if severity == "error" else "warn"
            self._show_banner(
                banner_sev,
                f"卷级编录提示（{len(issues)} 项）",
                format_issues_block(issues),
            )
        else:
            self._hide_banner()

        if self._proxy.rowCount() > 0:
            first_idx = self._proxy.index(0, COL_NAME)
            self._table.setCurrentIndex(first_idx)

        mode_note = "（元数据快照）" if saved_capture else ""
        self.status_message.emit(f"只读扫描完成{mode_note}：{self._scanned_root}（共 {len(rows)} 条记录）")
        self._viewport_timer.start(VIEWPORT_DEBOUNCE_MS)

    def _on_scan_failed(self, gen: int, root: Any, error_message: str) -> None:
        if gen != self._scan_generation:
            return
        self._set_scanning_busy(False)
        self._clear_scan_view()
        _set_pill(self._state_pill, "扫描失败", "error", tooltip=error_message)
        self._show_banner("error", f"无法扫描目录：{root}", error_message)
        self.status_message.emit(f"只读扫描失败：{error_message}")

    def _show_banner(self, severity: str, title: str, body: str) -> None:
        _set_widget_severity(self._banner_frame, severity)
        self._banner_title.setText(title)
        self._banner_body.setText(body)
        self._banner_frame.setVisible(True)

    def _hide_banner(self) -> None:
        self._banner_frame.setVisible(False)
        self._banner_title.setText("")
        self._banner_body.setText("")

    def _update_counts_labels(self) -> None:
        total, truly_missing, snapshot_only, with_issues = self._model.counts_summary()
        parts = [f"片段：{total}"]
        if snapshot_only:
            parts.append(f"仅快照：{snapshot_only}")
        if truly_missing:
            parts.append(f"缺文件：{truly_missing}")
        if with_issues:
            parts.append(f"有提示：{with_issues}")
        self._counts_label.setText(" · ".join(parts))

        shown = self._proxy.rowCount()
        if shown != total:
            self._filter_count_label.setText(f"显示 {shown}/{total}")
        else:
            self._filter_count_label.setText("")

    # --- Filtering, selection & viewport-bounded async dispatch ---

    def _on_filter_changed(self) -> None:
        self._proxy.set_search_text(self._search_edit.text())
        self._proxy.set_issues_only(self._issues_only_cb.isChecked())
        self._update_counts_labels()
        self._viewport_timer.start()

    def _on_view_layout_changed(self, *_args: Any) -> None:
        self._viewport_timer.start()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if hasattr(self, "_viewport_timer"):
            self._viewport_timer.start()
        self._update_horizontal_affordance()

    def _on_selection_changed(self, current: QModelIndex, _previous: QModelIndex) -> None:
        if not current.isValid():
            self._selected_key = None
            self._detail_panel.clear()
            return
        src = self._proxy.mapToSource(current)
        rec = self._model.record_at(src.row())
        if rec is None:
            self._selected_key = None
            self._detail_panel.clear()
            return
        self._selected_key = rec.key
        self._detail_panel.show_record(
            rec,
            self._model.thumbnail_image(rec.key),
            can_reveal=bool(self._scanned_root),
        )
        self._viewport_timer.start(VIEWPORT_DEBOUNCE_MS)

    def _visible_candidate_keys(self) -> list[str]:
        row_count = self._proxy.rowCount()
        if row_count <= 0:
            return []

        keys: list[str] = []
        seen: set[str] = set()

        if self._selected_key and self._model.record_by_key(self._selected_key) is not None:
            keys.append(self._selected_key)
            seen.add(self._selected_key)

        viewport = self._table.viewport()
        top_idx = self._table.indexAt(QPoint(4, 4))
        bottom_idx = self._table.indexAt(QPoint(4, max(4, viewport.height() - 4)))

        if top_idx.isValid():
            first_row = max(0, top_idx.row() - VIEWPORT_OVERSCAN)
            if bottom_idx.isValid():
                last_row = min(row_count - 1, bottom_idx.row() + VIEWPORT_OVERSCAN)
            else:
                last_row = min(row_count - 1, first_row + INITIAL_FALLBACK_WINDOW - 1)
        else:
            first_row = 0
            last_row = min(row_count - 1, INITIAL_FALLBACK_WINDOW - 1)

        for proxy_row in range(first_row, last_row + 1):
            idx = self._proxy.index(proxy_row, COL_THUMB)
            key = idx.data(KEY_ROLE)
            if key and key not in seen:
                keys.append(str(key))
                seen.add(str(key))
        return keys

    def _dispatch_visible_work(self) -> None:
        if self._is_scanning or not self._scanned_root:
            return
        gen = self._scan_generation
        root = self._scanned_root
        backend_mod = self._get_backend()

        for key in self._visible_candidate_keys():
            rec = self._model.record_by_key(key)
            if rec is None:
                continue

            # Bounded lazy inspect_clip (only for physically readable files)
            if (
                rec.present
                and rec.inspect_state == "idle"
                and key not in self._inflight_inspect
                and len(self._inflight_inspect) < MAX_INFLIGHT_INSPECT
            ):
                self._inflight_inspect.add(key)
                self._model.mark_inspect_loading(key)
                row_snapshot = dict(rec.raw)
                priority = 1 if key == self._selected_key else 0
                self._runner.submit_media(
                    generation=gen,
                    token=key,
                    fn=lambda r=root, snap=row_snapshot: backend_mod.inspect_clip(r, snap),
                    is_stale=lambda g=gen: g != self._scan_generation,
                    on_success=self._on_inspect_succeeded,
                    on_error=self._on_inspect_failed,
                    priority=priority,
                )

            # Bounded lazy thumbnail_bytes:
            # - Never launch on saved snapshots unless the clip is physically present here.
            # - Skip rows without a thumbnail ref or already marked unavailable/snapshot.
            allow_thumb = bool(rec.thumbnail) and (rec.present or not self._saved_capture)
            if (
                allow_thumb
                and rec.thumb_state == "idle"
                and key not in self._inflight_thumb
                and len(self._inflight_thumb) < MAX_INFLIGHT_THUMB
            ):
                self._inflight_thumb.add(key)
                self._model.mark_thumb_loading(key)
                row_snapshot = dict(rec.raw)
                priority = 1 if key == self._selected_key else 0

                def _load_thumb(r: str = root, snap: dict[str, Any] = row_snapshot) -> Optional[QImage]:
                    data = backend_mod.thumbnail_bytes(r, snap)
                    return _decode_thumbnail_bytes(data)

                self._runner.submit_media(
                    generation=gen,
                    token=key,
                    fn=_load_thumb,
                    is_stale=lambda g=gen: g != self._scan_generation,
                    on_success=self._on_thumb_succeeded,
                    on_error=self._on_thumb_failed,
                    priority=priority,
                )

            if (
                len(self._inflight_inspect) >= MAX_INFLIGHT_INSPECT
                and len(self._inflight_thumb) >= MAX_INFLIGHT_THUMB
            ):
                break

    def _on_inspect_succeeded(self, gen: int, key: Any, patch: Any) -> None:
        if gen != self._scan_generation:
            return
        k = str(key)
        self._inflight_inspect.discard(k)
        if isinstance(patch, dict):
            self._model.apply_inspect_patch(k, patch)
        else:
            self._model.apply_inspect_patch(k, {})
        self._update_counts_labels()
        self._refresh_detail_if_selected(k)
        self._viewport_timer.start()

    def _on_inspect_failed(self, gen: int, key: Any, error_message: str) -> None:
        if gen != self._scan_generation:
            return
        k = str(key)
        self._inflight_inspect.discard(k)
        self._model.mark_inspect_error(k, error_message)
        self._refresh_detail_if_selected(k)
        self._viewport_timer.start()

    def _on_thumb_succeeded(self, gen: int, key: Any, image: Any) -> None:
        if gen != self._scan_generation:
            return
        k = str(key)
        self._inflight_thumb.discard(k)
        self._model.set_thumbnail_image(k, image if isinstance(image, QImage) else None)
        self._refresh_detail_if_selected(k)
        self._viewport_timer.start()

    def _on_thumb_failed(self, gen: int, key: Any, _error_message: str) -> None:
        if gen != self._scan_generation:
            return
        k = str(key)
        self._inflight_thumb.discard(k)
        self._model.mark_thumb_error(k)
        self._refresh_detail_if_selected(k)
        self._viewport_timer.start()

    def _refresh_detail_if_selected(self, key: str) -> None:
        if key != self._selected_key:
            return
        rec = self._model.record_by_key(key)
        self._detail_panel.show_record(
            rec,
            self._model.thumbnail_image(key) if rec else None,
            can_reveal=bool(self._scanned_root),
        )

    # --- Context menu & Explorer reveal (never opens media) ---

    def _on_table_context_menu(self, pos: QPoint) -> None:
        proxy_idx = self._table.indexAt(pos)
        if not proxy_idx.isValid():
            return
        src_idx = self._proxy.mapToSource(proxy_idx)
        rec = self._model.record_at(src_idx.row())
        if rec is None:
            return

        menu = QMenu(self)
        action_reveal = menu.addAction(
            self.style().standardIcon(QStyle.SP_DirOpenIcon),
            "打开文件位置",
        )
        action_reveal.setEnabled(bool(self._scanned_root and rec.present))
        chosen = menu.exec_(self._table.viewport().mapToGlobal(pos))
        if chosen is action_reveal and rec.present:
            self._reveal_clip_by_key(rec.key)

    def _reveal_clip_by_key(self, key: str) -> None:
        if not self._scanned_root:
            return
        rec = self._model.record_by_key(key)
        if rec is None or not rec.present:
            return
        try:
            self._get_backend().reveal_clip(self._scanned_root, dict(rec.raw))
        except Exception as exc:
            msg = str(exc) or exc.__class__.__name__
            self._show_banner("error", "无法打开文件位置", msg)
            self.status_message.emit(f"打开文件位置失败：{msg}")
