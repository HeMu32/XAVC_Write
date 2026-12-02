from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Callable, Optional

from PyQt5.QtCore import QSettings, Qt, pyqtSignal
from PyQt5.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLineEdit,
    QListWidget,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QStyle,
    QVBoxLayout,
    QWidget,
)

from .theme import (
    format_issues_block,
    make_plain_label,
    open_readonly_directory_dialog,
    open_readonly_file_dialog,
)
from .workers import BoundedTaskRunner

_VIDEO_FILE_FILTER = (
    "视频文件 (*.mp4 *.mov *.mkv *.mts *.m2ts *.avi *.ts *.webm);;"
    "所有文件 (*.*)"
)

_COLOR_ASSUMPTION_OPTIONS: tuple[tuple[Optional[str], str], ...] = (
    (None, "不猜测 / 无假设"),
    ("rec709_tv", "Rec.709（有限范围 / TV）"),
    ("rec709_pc", "Rec.709（全范围 / PC）"),
    ("bt601_525_tv", "BT.601 525 / NTSC（有限范围 / TV）"),
    ("bt601_625_tv", "BT.601 625 / PAL（有限范围 / TV）"),
    ("srgb_pc", "sRGB RGB（全范围 / PC）"),
)

_COLOR_ASSUMPTION_TOOLTIP = (
    "仅用于补全源视频缺失的色彩标签，不会覆盖源视频已声明的色彩标签；默认不猜测。"
)


def _normalize_source_path(path_text: str) -> str:
    cleaned = (path_text or "").strip().strip('"').strip("'")
    if not cleaned:
        return ""
    return os.path.normcase(os.path.normpath(cleaned))


def _is_mxf_input(path_text: str) -> bool:
    cleaned = (path_text or "").strip().strip('"').strip("'")
    if not cleaned:
        return False
    return Path(cleaned).suffix.lower() == ".mxf"


def _set_widget_severity(widget: QWidget, severity: str) -> None:
    widget.setProperty("severity", severity)
    style = widget.style()
    if style is not None:
        style.unpolish(widget)
        style.polish(widget)
    widget.updateGeometry()
    widget.update()


def _describe_job_status(raw_status: str, issues: list[str]) -> tuple[str, str]:
    """Return (display_label, severity). Missing or unknown statuses never report success."""
    cleaned = (raw_status or "").strip()
    if not cleaned:
        return ("状态缺失（未确认）", "error")
    lower = cleaned.lower()
    if lower == "catalog_candidate":
        return ("编录候选已本地验证", "warn" if issues else "ok")
    if lower == "media_candidate":
        return ("仅本地媒体候选", "warn" if issues else "info")
    if lower == "catalog_rejected":
        return ("编录被拒（媒体可能保留）", "warn")
    if lower == "failed":
        return ("准备失败", "error")
    if any(k in lower for k in ("fail", "error", "reject", "blocked", "失败", "拒绝", "错误", "阻断")):
        return (cleaned, "error")
    return (cleaned, "warn")


class TranscodeTab(QWidget):
    """Prepare, verify and explicitly append a job to its source card."""

    status_message = pyqtSignal(str)

    def __init__(
        self,
        *,
        get_backend: Callable[[], Any],
        runner: BoundedTaskRunner,
        get_browsed_root: Callable[[], str],
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._get_backend = get_backend
        self._runner = runner
        self._get_browsed_root = get_browsed_root
        self._prepare_generation: int = 0
        self._is_busy: bool = False
        self.writing = False
        self._write_job = None
        self._prepare_context = None
        self._last_job_dir: str = ""
        self._last_source_key: str = ""
        self._showing_mxf_guard: bool = False

        self._build_ui()
        self._color_assumption_combo.currentIndexChanged.connect(self._update_action_states)
        self.refresh_presets()

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        outer.addWidget(scroll)

        page = QWidget(scroll)
        page_layout = QVBoxLayout(page)
        page_layout.setContentsMargins(12, 12, 12, 12)
        page_layout.setSpacing(10)

        # --- Explicit compatibility & real-write gate banner ---
        gate_frame = QFrame(page)
        gate_frame.setObjectName("BannerBox")
        _set_widget_severity(gate_frame, "warn")
        gate_layout = QVBoxLayout(gate_frame)
        gate_layout.setContentsMargins(12, 10, 12, 10)
        gate_layout.setSpacing(6)

        gate_header = QHBoxLayout()
        gate_header.setSpacing(8)
        gate_header.addWidget(make_plain_label("当前兼容性与安全边界", object_name="BannerTitle"))
        gate_pill = make_plain_label("实机验证版", object_name="StatusPill")
        gate_pill.setSizePolicy(QSizePolicy.Minimum, QSizePolicy.Fixed)
        _set_widget_severity(gate_pill, "warn")
        gate_header.addStretch(1)
        gate_header.addWidget(gate_pill)
        gate_layout.addLayout(gate_header)

        evidence_text = (
            "兼容性目标：ILCE-7M4、ILCE-7RM5；支持向已初始化的 SD 或 CFexpress Type A 追加 XAVC-S。"
            "本版机身回放尚未验证。BIONZ X 与 BIONZ XR2 未测试。"
        )
        gate_layout.addWidget(make_plain_label(evidence_text, word_wrap=True, selectable=True))
        page_layout.addWidget(gate_frame)

        # --- Main two-pane splitter (Config left, Local Job Result right) ---
        splitter = QSplitter(Qt.Horizontal, page)
        splitter.setChildrenCollapsible(False)

        # Left card: Local preparation form
        form_card = QFrame(splitter)
        form_card.setObjectName("PanelCard")
        form_card_layout = QVBoxLayout(form_card)
        form_card_layout.setContentsMargins(14, 12, 14, 12)
        form_card_layout.setSpacing(10)

        form_card_layout.addWidget(make_plain_label("本地转码与校验准备", object_name="SectionTitle"))

        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignLeft | Qt.AlignTop)
        form.setFormAlignment(Qt.AlignTop)
        form.setHorizontalSpacing(12)
        form.setVerticalSpacing(10)

        # Input video file
        input_row = QHBoxLayout()
        input_row.setSpacing(6)
        self._input_edit = QLineEdit(form_card)
        self._input_edit.setPlaceholderText("选择待编码的源视频文件…")
        self._input_edit.setClearButtonEnabled(True)
        self._input_edit.textChanged.connect(self._on_input_text_changed)
        self._input_browse_btn = QPushButton("选择视频…", form_card)
        self._input_browse_btn.setIcon(self.style().standardIcon(QStyle.SP_FileIcon))
        self._input_browse_btn.setToolTip("只读选择源视频文件（禁止在对话框中新建文件/目录）")
        self._input_browse_btn.clicked.connect(self._on_browse_input)
        input_row.addWidget(self._input_edit, 1)
        input_row.addWidget(self._input_browse_btn)
        form.addRow(make_plain_label("输入视频："), input_row)

        # Output preset (backend.PRESETS)
        self._preset_combo = QComboBox(form_card)
        self._preset_combo.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self._preset_combo.currentIndexChanged.connect(self._update_action_states)
        form.addRow(make_plain_label("输出预设："), self._preset_combo)

        # Color assumption (applies only to missing tags; never overrides known tags)
        self._color_assumption_combo = QComboBox(form_card)
        self._color_assumption_combo.setEditable(False)
        self._color_assumption_combo.setFocusPolicy(Qt.StrongFocus)
        self._color_assumption_combo.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self._color_assumption_combo.setSizeAdjustPolicy(
            QComboBox.AdjustToMinimumContentsLengthWithIcon
        )
        self._color_assumption_combo.setMinimumContentsLength(16)
        for data_value, label_text in _COLOR_ASSUMPTION_OPTIONS:
            self._color_assumption_combo.addItem(label_text, data_value)
        self._color_assumption_combo.setCurrentIndex(0)
        self._color_assumption_combo.setToolTip(_COLOR_ASSUMPTION_TOOLTIP)
        self._color_assumption_combo.setAccessibleName("未知色彩假设")
        self._color_assumption_combo.setAccessibleDescription(_COLOR_ASSUMPTION_TOOLTIP)
        color_label = make_plain_label("未知色彩假设：")
        color_label.setToolTip(_COLOR_ASSUMPTION_TOOLTIP)
        color_label.setBuddy(self._color_assumption_combo)
        form.addRow(color_label, self._color_assumption_combo)

        # Preparation reads the target; a separate confirmation starts the append.
        card_box = QVBoxLayout()
        card_box.setSpacing(4)
        card_row = QHBoxLayout()
        card_row.setSpacing(6)
        self._card_root_edit = QLineEdit(form_card)
        self._card_root_edit.setPlaceholderText("可选：选择目标卡根目录（留空则仅本地转码）")
        self._card_root_edit.setClearButtonEnabled(True)
        self._card_root_edit.textChanged.connect(self._update_action_states)
        self._sync_root_btn = QPushButton("采用当前浏览目录", form_card)
        self._sync_root_btn.setToolTip("使用「卡上片段」中的卡根目录")
        self._sync_root_btn.clicked.connect(self._on_sync_browsed_root)
        self._card_browse_btn = QPushButton("选择目录…", form_card)
        self._card_browse_btn.setIcon(self.style().standardIcon(QStyle.SP_DirOpenIcon))
        self._card_browse_btn.setToolTip("只读选择参考目录（禁止新建目录）")
        self._card_browse_btn.clicked.connect(self._on_browse_card_root)
        card_row.addWidget(self._card_root_edit, 1)
        card_row.addWidget(self._sync_root_btn)
        card_row.addWidget(self._card_browse_btn)
        card_hint = make_plain_label(
            "未初始化的卡须先在相机中初始化。",
            word_wrap=True,
            object_name="MutedText",
        )
        card_box.addLayout(card_row)
        card_box.addWidget(card_hint)
        form.addRow(make_plain_label("目标卡目录："), card_box)

        # Optional detailed validation
        val_box = QVBoxLayout()
        val_box.setSpacing(3)
        self._detailed_cb = QCheckBox("启用编录详细验证（增加现有片段全卡诊断与报告）", form_card)
        self._detailed_cb.setChecked(False)
        val_hint = make_plain_label(
            "不可关闭的基础写前验证始终生效；此选项仅额外增加详细诊断信息。",
            word_wrap=True,
            object_name="MutedText",
        )
        val_box.addWidget(self._detailed_cb)
        val_box.addWidget(val_hint)
        form.addRow(make_plain_label("附加验证："), val_box)

        # Fixed destination notice (NO destination picker)
        dest_notice = make_plain_label(
            "固定保存至本地应用数据目录（%LOCALAPPDATA%），不提供自定义输出路径，且不向任何存储卡写入文件。",
            word_wrap=True,
            object_name="MutedText",
        )
        form.addRow(make_plain_label("本地输出位置："), dest_notice)

        form_card_layout.addLayout(form)

        # Inline error / validation banner
        self._inline_banner = QFrame(form_card)
        self._inline_banner.setObjectName("BannerBox")
        _set_widget_severity(self._inline_banner, "error")
        ib_layout = QVBoxLayout(self._inline_banner)
        ib_layout.setContentsMargins(10, 8, 10, 8)
        ib_layout.setSpacing(3)
        self._inline_banner_title = make_plain_label("", object_name="BannerTitle")
        self._inline_banner_body = make_plain_label("", word_wrap=True, selectable=True)
        ib_layout.addWidget(self._inline_banner_title)
        ib_layout.addWidget(self._inline_banner_body)
        self._inline_banner.setVisible(False)
        form_card_layout.addWidget(self._inline_banner)

        # Action row
        actions_row = QHBoxLayout()
        actions_row.setSpacing(10)

        self._prepare_btn = QPushButton("开始本地准备与验证", form_card)
        self._prepare_btn.setObjectName("PrimaryButton")
        self._prepare_btn.setIcon(self.style().standardIcon(QStyle.SP_DialogApplyButton))
        self._prepare_btn.setEnabled(False)
        self._prepare_btn.clicked.connect(self._on_start_prepare)
        actions_row.addWidget(self._prepare_btn)

        self._commit_btn = QPushButton("写入存储卡…", form_card)
        self._commit_btn.setEnabled(False)
        self._commit_btn.setToolTip("仅可写入已通过本地准备的目标卡")
        self._commit_btn.clicked.connect(self._on_start_commit)
        actions_row.addWidget(self._commit_btn)
        actions_row.addStretch(1)
        form_card_layout.addLayout(actions_row)

        form_card_layout.addStretch(1)

        # Right card: Local Job Output
        result_card = QFrame(splitter)
        result_card.setObjectName("PanelCard")
        result_layout = QVBoxLayout(result_card)
        result_layout.setContentsMargins(14, 12, 14, 12)
        result_layout.setSpacing(8)

        res_header = QHBoxLayout()
        res_header.setSpacing(8)
        res_header.addWidget(make_plain_label("本地作业结果", object_name="SectionTitle"))
        self._job_status_pill = make_plain_label("未执行", object_name="StatusPill")
        self._job_status_pill.setSizePolicy(QSizePolicy.Minimum, QSizePolicy.Fixed)
        _set_widget_severity(self._job_status_pill, "info")
        res_header.addStretch(1)
        res_header.addWidget(self._job_status_pill)
        result_layout.addLayout(res_header)

        self._busy_bar = QProgressBar(result_card)
        self._busy_bar.setRange(0, 0)
        self._busy_bar.setTextVisible(False)
        self._busy_bar.setMaximumHeight(12)
        self._busy_bar.setVisible(False)
        result_layout.addWidget(self._busy_bar)

        result_layout.addWidget(make_plain_label("作业目录（本地 %LOCALAPPDATA%）：", object_name="MutedText"))
        job_dir_row = QHBoxLayout()
        job_dir_row.setSpacing(6)
        self._job_dir_edit = QLineEdit(result_card)
        self._job_dir_edit.setReadOnly(True)
        self._job_dir_edit.setPlaceholderText("执行本地准备后在此显示本地作业目录…")
        self._copy_dir_btn = QPushButton("复制路径", result_card)
        self._copy_dir_btn.setEnabled(False)
        self._copy_dir_btn.clicked.connect(self._on_copy_job_dir)
        job_dir_row.addWidget(self._job_dir_edit, 1)
        job_dir_row.addWidget(self._copy_dir_btn)
        result_layout.addLayout(job_dir_row)

        result_layout.addWidget(make_plain_label("本地产出文件：", object_name="MutedText"))
        self._files_list = QListWidget(result_card)
        self._files_list.setMinimumHeight(110)
        self._files_list.setAlternatingRowColors(True)
        result_layout.addWidget(self._files_list, 1)

        result_layout.addWidget(make_plain_label("校验与提示记录：", object_name="MutedText"))
        self._issues_edit = QPlainTextEdit(result_card)
        self._issues_edit.setReadOnly(True)
        self._issues_edit.setMinimumHeight(110)
        self._issues_edit.setPlaceholderText("暂无校验输出。")
        result_layout.addWidget(self._issues_edit, 1)

        splitter.addWidget(form_card)
        splitter.addWidget(result_card)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)
        splitter.setSizes([640, 460])

        page_layout.addWidget(splitter, 1)
        scroll.setWidget(page)

    # --- Public helpers ---

    def refresh_presets(self) -> None:
        previous_id = self.selected_preset_id()
        self._preset_combo.blockSignals(True)
        self._preset_combo.clear()
        presets = getattr(self._get_backend(), "PRESETS", None)
        if isinstance(presets, dict) and presets:
            for preset_id, label in presets.items():
                self._preset_combo.addItem(str(label), str(preset_id))
            if previous_id:
                idx = self._preset_combo.findData(previous_id)
                if idx >= 0:
                    self._preset_combo.setCurrentIndex(idx)
            self._hide_inline_banner()
        else:
            self._preset_combo.addItem("（无可用预设）", "")
            self._show_inline_banner("warn", "预设列表为空", "后端未提供可用的 PRESETS 定义。")
        self._preset_combo.blockSignals(False)
        self._update_action_states()

    def selected_preset_id(self) -> str:
        data = self._preset_combo.currentData()
        return str(data) if data else ""

    def selected_color_assumption(self) -> Optional[str]:
        return self._color_assumption_combo.currentData()

    def _reset_color_assumption(self) -> None:
        if self._color_assumption_combo.currentIndex() != 0:
            self._color_assumption_combo.setCurrentIndex(0)

    def save_state(self, settings: QSettings) -> None:
        preset_id = self.selected_preset_id()
        if preset_id:
            settings.setValue("transcode/preset_id", preset_id)
        settings.setValue("transcode/detailed", self._detailed_cb.isChecked())

    def restore_state(self, settings: QSettings) -> None:
        preset_id = settings.value("transcode/preset_id", "")
        if preset_id:
            idx = self._preset_combo.findData(str(preset_id))
            if idx >= 0:
                self._preset_combo.setCurrentIndex(idx)
        detailed_val = settings.value("transcode/detailed", False)
        if isinstance(detailed_val, str):
            detailed = detailed_val.lower() in ("true", "1", "yes")
        else:
            detailed = bool(detailed_val)
        self._detailed_cb.setChecked(detailed)
        self._reset_color_assumption()

    def invalidate_pending_work(self) -> None:
        self._prepare_generation += 1

    # --- UI interaction handlers ---

    def _on_input_text_changed(self, _text: str) -> None:
        source_key = _normalize_source_path(self._input_edit.text())
        if source_key != self._last_source_key:
            self._last_source_key = source_key
            self._reset_color_assumption()
        self._update_action_states()

    def _on_browse_input(self) -> None:
        selected = open_readonly_file_dialog(
            self,
            "只读选择源视频文件",
            _VIDEO_FILE_FILTER,
        )
        if selected:
            self._input_edit.setText(selected)

    def _on_browse_card_root(self) -> None:
        selected = open_readonly_directory_dialog(
            self,
            "只读选择参考卡根目录",
            start_dir=self._card_root_edit.text().strip(),
        )
        if selected:
            self._card_root_edit.setText(selected)

    def _on_sync_browsed_root(self) -> None:
        browsed = (self._get_browsed_root() or "").strip()
        if browsed:
            self._card_root_edit.setText(browsed)
            self._hide_inline_banner()
            self.status_message.emit(f"已填入目标卡目录：{browsed}")
        else:
            self._show_inline_banner("info", "暂无浏览目录", "请先在「卡上片段」中选择目录，或直接手动选择。")

    def _context(self):
        return (_normalize_source_path(self._input_edit.text()), self.selected_preset_id(),
                self.selected_color_assumption(), _normalize_source_path(self._card_root_edit.text()))

    def _update_action_states(self) -> None:
        raw_input = self._input_edit.text().strip()
        is_mxf = _is_mxf_input(raw_input)
        if is_mxf:
            self._showing_mxf_guard = True
            self._show_inline_banner(
                "error",
                "不支持 MXF 作为转码输入",
                "MXF 仅支持在「卡上片段」只读浏览，不能提交本地转码准备。",
            )
        elif self._showing_mxf_guard:
            self._showing_mxf_guard = False
            self._hide_inline_banner()

        has_input = bool(raw_input) and (not is_mxf)
        has_preset = bool(self.selected_preset_id())
        self._prepare_btn.setEnabled((not self._is_busy) and has_input and has_preset)
        self._commit_btn.setEnabled(not self._is_busy and self._write_job is not None
                                    and self._prepare_context == self._context())

    def _set_busy(self, busy: bool) -> None:
        self._is_busy = busy
        self._busy_bar.setVisible(busy)
        self._input_edit.setEnabled(not busy)
        self._input_browse_btn.setEnabled(not busy)
        self._preset_combo.setEnabled(not busy)
        self._color_assumption_combo.setEnabled(not busy)
        self._card_root_edit.setEnabled(not busy)
        self._sync_root_btn.setEnabled(not busy)
        self._card_browse_btn.setEnabled(not busy)
        self._detailed_cb.setEnabled(not busy)
        self._update_action_states()

    def _on_start_prepare(self) -> None:
        if self._is_busy:
            return
        input_file = self._input_edit.text().strip()
        preset_id = self.selected_preset_id()
        if not input_file:
            self._show_inline_banner("error", "缺少输入视频", "请先选择一个源视频文件。")
            return
        if _is_mxf_input(input_file):
            self._showing_mxf_guard = True
            self._show_inline_banner(
                "error",
                "不支持 MXF 作为转码输入",
                "MXF 仅支持在「卡上片段」只读浏览，不能提交本地转码准备。",
            )
            return
        if not preset_id:
            self._show_inline_banner("error", "缺少输出预设", "请选择一个有效的输出预设。")
            return

        color_assumption = self.selected_color_assumption()
        raw_card_root = self._card_root_edit.text().strip()
        card_root: Optional[str] = raw_card_root if raw_card_root else None
        detailed = self._detailed_cb.isChecked()

        self._prepare_generation += 1
        gen = self._prepare_generation
        self._write_job = None
        self._prepare_context = self._context()
        self._hide_inline_banner()
        self._set_busy(True)

        self._job_status_pill.setText("准备中…")
        _set_widget_severity(self._job_status_pill, "info")
        self._job_status_pill.adjustSize()
        self._job_dir_edit.clear()
        self._copy_dir_btn.setEnabled(False)
        self._files_list.clear()
        self._issues_edit.setPlainText("正在本地生成与校验，请稍候…")
        self.status_message.emit(f"正在本地准备作业（预设：{preset_id}）…")

        backend_mod = self._get_backend()
        self._runner.submit_op(
            generation=gen,
            token=preset_id,
            fn=lambda: backend_mod.prepare_local(
                input_file,
                preset_id,
                color_assumption,
                card_root,
                detailed,
            ),
            is_stale=lambda g=gen: g != self._prepare_generation,
            on_success=self._on_prepare_succeeded,
            on_error=self._on_prepare_failed,
            priority=1,
        )

    def _on_prepare_succeeded(self, gen: int, _token: Any, result: Any) -> None:
        if gen != self._prepare_generation:
            return
        self._set_busy(False)
        if not isinstance(result, dict):
            self._job_status_pill.setText("返回异常")
            _set_widget_severity(self._job_status_pill, "error")
            self._show_inline_banner("error", "本地准备返回格式异常", "后端 prepare_local 未返回字典结果。")
            self._issues_edit.setPlainText("后端 prepare_local 未返回字典结果。")
            self.status_message.emit("本地准备失败：返回结构无效。")
            return

        job_dir = str(result.get("job_dir") or "")
        raw_status = str(result.get("status") or "").strip()
        issues = [str(i) for i in (result.get("issues") or []) if str(i).strip()]
        files = [str(f) for f in (result.get("files") or []) if str(f).strip()]

        self._last_job_dir = job_dir
        self._job_dir_edit.setText(job_dir)
        self._copy_dir_btn.setEnabled(bool(job_dir))

        self._files_list.clear()
        for item in files:
            self._files_list.addItem(item)

        display_status, severity = _describe_job_status(raw_status, issues)
        target = result.get("write_target")
        receipt = result.get("offline_review")
        if raw_status == "catalog_candidate" and isinstance(target, dict) and isinstance(receipt, dict):
            root, vol, digest = target.get("root"), target.get("volume"), receipt.get("sha256")
            if (job_dir and isinstance(root, str) and isinstance(vol, (tuple, list)) and len(vol) == 2
                    and isinstance(digest, str) and len(digest) == 64 and self._prepare_context
                    and self._prepare_context[-1] == _normalize_source_path(root)):
                self._write_job = (job_dir, digest, root, tuple(vol), str(result.get("clip", "")))
        self._update_action_states()
        self._job_status_pill.setText(display_status)
        _set_widget_severity(self._job_status_pill, severity)
        self._job_status_pill.adjustSize()

        if issues:
            self._issues_edit.setPlainText(format_issues_block(issues))
        elif not raw_status:
            self._issues_edit.setPlainText("后端未返回作业状态，请勿视为成功。")
        elif raw_status.lower() == "catalog_rejected":
            self._issues_edit.setPlainText("编录暂存未通过校验；本地生成的媒体候选可能仍保留在作业目录中。")
        elif raw_status.lower() == "catalog_candidate":
            self._issues_edit.setPlainText("本地媒体与编录候选均已通过离线校验（未写入存储卡，不代表实机回放保证）。")
        elif raw_status.lower() == "media_candidate":
            self._issues_edit.setPlainText("仅生成本地媒体候选（未生成或写入卡编录，不代表实机回放保证）。")
        else:
            self._issues_edit.setPlainText("无额外提示记录。")

        self._showing_mxf_guard = False
        if not raw_status:
            self._show_inline_banner(
                "error",
                "本地准备状态缺失",
                format_issues_block(issues) if issues else "后端未返回有效状态，请勿视为成功。",
            )
        elif raw_status.lower() == "catalog_rejected":
            self._show_inline_banner(
                "warn",
                "编录阶段被拒（本地媒体候选可能仍保留）",
                format_issues_block(issues) if issues else "编录未通过校验，请检查下方作业目录与记录。",
            )
        elif severity == "error":
            self._show_inline_banner(
                "error",
                f"本地准备未通过：{display_status}",
                format_issues_block(issues) if issues else "请查看右侧校验与提示记录。",
            )
        elif issues:
            self._show_inline_banner(
                "warn",
                f"{display_status}，存在 {len(issues)} 条提示",
                format_issues_block(issues),
            )
        else:
            self._hide_inline_banner()

        self.status_message.emit(f"本地作业状态：{display_status}（产出 {len(files)} 个文件，未写入存储卡）")

    def _on_start_commit(self) -> None:
        if not self._commit_btn.isEnabled() or self._write_job is None:
            return
        job, digest, root, volume, clip = self._write_job
        if QMessageBox.question(
            self, "确认写入存储卡",
            f"向 {root} 追加 {clip}，并更新两份编录？\n"
            "会先备份现有编录。写入期间请勿拔卡；中断不会自动回滚。",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
        ) != QMessageBox.Yes:
            return
        self._write_job = None
        self._prepare_generation += 1
        gen = self._prepare_generation
        self.writing = True
        self._set_busy(True)
        self._hide_inline_banner()
        self._job_status_pill.setText("写入中…")
        self.status_message.emit(f"正在写入 {root} {clip}…")
        backend = self._get_backend()
        self._runner.submit_op(
            generation=gen, token=clip,
            fn=lambda: backend.commit_prepared(job, digest, root, volume),
            is_stale=lambda: gen != self._prepare_generation,
            on_success=self._on_commit_result,
            on_error=self._on_commit_error, priority=1,
        )

    def _on_commit_result(self, _gen, clip, result):
        self.writing = False
        self._set_busy(False)
        ok = result.get("status") == "verified"
        label = "写入并读回核对通过" if ok else "写入未确认"
        detail = [f"片段：{clip}", f"日志：{result.get('journal') or '未创建'}"]
        if result.get("error"):
            detail.append(str(result["error"]))
        if not ok:
            detail.append("可能已部分写入；请先检查日志，勿重复提交。")
        self._job_status_pill.setText(label)
        _set_widget_severity(self._job_status_pill, "ok" if ok else "error")
        self._issues_edit.setPlainText("\n".join(detail))
        self.status_message.emit(label)

    def _on_commit_error(self, gen, clip, message):
        self._on_commit_result(gen, clip, {"status": "stopped", "error": message})

    def _on_prepare_failed(self, gen: int, _token: Any, error_message: str) -> None:
        if gen != self._prepare_generation:
            return
        self._set_busy(False)
        self._showing_mxf_guard = False
        self._job_status_pill.setText("执行失败")
        _set_widget_severity(self._job_status_pill, "error")
        self._job_status_pill.adjustSize()
        self._show_inline_banner("error", "本地准备与验证失败", error_message)
        self._issues_edit.setPlainText(error_message)
        self.status_message.emit(f"本地准备失败：{error_message}")

    def _on_copy_job_dir(self) -> None:
        if not self._last_job_dir:
            return
        clipboard = QApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(self._last_job_dir)
            self.status_message.emit("已复制本地作业目录路径到剪贴板。")

    def _show_inline_banner(self, severity: str, title: str, body: str) -> None:
        _set_widget_severity(self._inline_banner, severity)
        self._inline_banner_title.setText(title)
        self._inline_banner_body.setText(body)
        self._inline_banner.setVisible(True)

    def _hide_inline_banner(self) -> None:
        self._inline_banner.setVisible(False)
        self._inline_banner_title.setText("")
        self._inline_banner_body.setText("")
