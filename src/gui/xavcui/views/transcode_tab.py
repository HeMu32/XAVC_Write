from __future__ import annotations

import os
import re
import stat
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, Callable, Optional

from PyQt5.QtCore import QSettings, Qt, pyqtSignal
from PyQt5.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFormLayout,
    QFrame,
    QGridLayout,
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

from .. import paths as _paths
from ..edition import card_write_enabled as _default_card_write_enabled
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

_CUSTOM_PRESET_MODE = "__custom__"
_DEST_TEMP = "temp"
_DEST_CARD = "card"

_FALLBACK_CUSTOM_RESOLUTIONS: tuple[int, ...] = (1080, 2160)
_FALLBACK_CUSTOM_FRAME_RATES: tuple[int, ...] = (30000, 60000)
_FALLBACK_CUSTOM_BITRATES: tuple[int, ...] = (16, 25, 35, 50, 60)
_FALLBACK_X264_PRESETS: tuple[str, ...] = (
    "ultrafast",
    "superfast",
    "veryfast",
    "faster",
    "fast",
    "medium",
    "slow",
    "slower",
    "veryslow",
    "placebo",
)
_DEFAULT_X264_PRESET = "slow"
_FALLBACK_PRESET_OPTIONS: dict[str, tuple[int, int, int]] = {
    "hd25_5994": (1080, 60000, 25),
    "hd50_5994": (1080, 60000, 50),
    "hd16_2997": (1080, 30000, 16),
    "hd50_2997": (1080, 30000, 50),
    "uhd60_2997": (2160, 30000, 60),
}
_CBR_BITRATE_TOOLTIP = (
    "当前 XAVC-S 规范采用恒定码率（CBR），最小与最大码率绑定等于平均码率；"
    "后端会拒绝不等值，暂不支持独立 VBR 设置。"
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

_CATALOG_REPORT_NAME_RE = re.compile(r"^transfer-([0-9a-f]{32})-catalog\.json$")
_TRANSFER_JOURNAL_NAME_RE = re.compile(r"^transfer-([0-9a-f]{32})\.jsonl$")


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


def _format_resolution_label(height: int) -> str:
    if height == 1080:
        return "1080p (1920×1080)"
    if height == 2160:
        return "2160p (3840×2160)"
    return f"{height}p"


def _format_fps_label(fps_num: int) -> str:
    return f"{fps_num / 1001:.2f}p"


def _format_bitrate_label(mbps: int) -> str:
    return f"{mbps} Mbps"


def _format_x264_label(preset: str) -> str:
    if preset == _DEFAULT_X264_PRESET:
        return f"{preset}（默认）"
    return preset


def _fallback_custom_preset_id(height: int, fps_num: int, mbps: int) -> str:
    if height == 2160 and fps_num == 60000:
        raise ValueError("不支持 2160p 59.94p 组合。")
    if height == 1080 and fps_num == 30000 and mbps == 60:
        raise ValueError("不支持 1080p 29.97p 60 Mbps 组合。")
    prefix = "uhd" if height == 2160 else "hd"
    fps_tag = "5994" if fps_num == 60000 else "2997"
    return f"{prefix}{mbps}_{fps_tag}"


def _configure_compact_combo(combo: QComboBox, *, min_chars: int = 7) -> None:
    combo.setEditable(False)
    combo.setFocusPolicy(Qt.StrongFocus)
    combo.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
    combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
    combo.setMinimumContentsLength(min_chars)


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
    if lower == "transfer_ready":
        return ("转码校验完成（待写卡）", "warn" if issues else "ok")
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


def _positive_int(value: Any) -> Optional[int]:
    if type(value) is int and value > 0:
        return value
    return None


def _coerce_plain_text(value: Any) -> str:
    if isinstance(value, str):
        return value.strip()
    return ""


def _coerce_path_text(value: Any) -> str:
    if isinstance(value, os.PathLike):
        try:
            value = os.fspath(value)
        except TypeError:
            return ""
    if not isinstance(value, str):
        return ""
    cleaned = value.strip()
    if not cleaned or any(ord(ch) < 32 or ord(ch) == 127 for ch in cleaned):
        return ""
    return cleaned


def _is_valid_abs_path_text(value: Any) -> Optional[str]:
    cleaned = _coerce_path_text(value)
    if not cleaned or not os.path.isabs(cleaned) or not Path(cleaned).name:
        return None
    return cleaned


def _extract_string_list(raw: Any, *, allow_pathlike: bool = False) -> list[str]:
    if not isinstance(raw, Sequence) or isinstance(raw, (str, bytes, bytearray)):
        return []
    items: list[str] = []
    for entry in raw:
        text = _coerce_path_text(entry) if allow_pathlike else _coerce_plain_text(entry)
        if text:
            items.append(text)
    return items


def _extract_committed_files(raw: Any) -> list[str]:
    if not isinstance(raw, Sequence) or isinstance(raw, (str, bytes, bytearray)):
        return []
    paths: list[str] = []
    for entry in raw:
        valid = _is_valid_abs_path_text(entry)
        if valid is None:
            return []
        paths.append(valid)
    return paths


def _extract_catalog_backups(raw: Any) -> list[tuple[str, str]]:
    if not isinstance(raw, Mapping):
        return []
    backups: list[tuple[str, str]] = []
    for key, value in raw.items():
        if not isinstance(key, str):
            return []
        rel_name = key.strip()
        if (
            not rel_name
            or "\x00" in rel_name
            or "\n" in rel_name
            or "\r" in rel_name
            or os.path.isabs(rel_name)
            or bool(Path(rel_name).drive)
        ):
            return []
        abs_path = _is_valid_abs_path_text(value)
        if abs_path is None:
            return []
        backups.append((rel_name, abs_path))
    return backups


def _validate_plain_local_path(value: Any) -> Optional[str]:
    if isinstance(value, os.PathLike):
        value = os.fspath(value)
    if not isinstance(value, str):
        return None
    if not value or value != value.strip() or any(ord(ch) < 32 for ch in value):
        return None
    if "://" in value or value.startswith(("\\\\", "//")):
        return None
    raw_segments = re.split(r"[\\/]", value)
    if ".." in raw_segments or "." in raw_segments:
        return None
    if os.name == "nt":
        if (
            len(value) < 4
            or not (value[0].isascii() and value[0].isalpha())
            or value[1] != ":"
            or value[2] not in ("\\", "/")
            or any(ch in '<>:"|?*' for ch in value[2:])
        ):
            return None
    else:
        if not value.startswith("/") or ":" in Path(value).name:
            return None
    path = Path(value)
    if not path.is_absolute() or not path.name:
        return None
    return value


def _validate_local_catalog_report_path(value: Any) -> Optional[str]:
    cleaned = _validate_plain_local_path(value)
    if cleaned is None:
        return None
    path = Path(cleaned)
    if _CATALOG_REPORT_NAME_RE.fullmatch(path.name) is None:
        return None
    return os.path.normpath(cleaned)


def _extract_catalog_report_path(
    raw_report: Any,
    *,
    raw_journal: Any = None,
) -> Optional[str]:
    """Validate catalog_report against a required companion journal purely syntactically."""
    report_text = _validate_local_catalog_report_path(raw_report)
    if report_text is None:
        return None
    journal_text = _validate_plain_local_path(raw_journal)
    if journal_text is None:
        return None
    report_path = Path(report_text)
    journal_path = Path(os.path.normpath(journal_text))
    report_match = _CATALOG_REPORT_NAME_RE.fullmatch(report_path.name)
    journal_match = _TRANSFER_JOURNAL_NAME_RE.fullmatch(journal_path.name)
    if report_match is None or journal_match is None:
        return None
    if (
        report_match.group(1) != journal_match.group(1)
        or os.path.normcase(str(report_path.parent)) != os.path.normcase(str(journal_path.parent))
    ):
        return None
    return report_text


def _check_local_report_drive(path: Path) -> Optional[str]:
    """Return an error message if path points to a mapped network or non-local drive."""
    if os.name != "nt":
        return None
    anchor = path.anchor
    if not anchor:
        return "编录验证报告路径缺少本地驱动器，已拒绝定位。"
    import win32file

    drive_type = win32file.GetDriveType(anchor)
    if drive_type == win32file.DRIVE_REMOTE:
        return "编录验证报告位于网络映射驱动器，已拒绝定位。"
    if drive_type not in (
        win32file.DRIVE_FIXED,
        win32file.DRIVE_RAMDISK,
        win32file.DRIVE_NO_ROOT_DIR,
    ):
        return "编录验证报告不在本地固定磁盘上，已拒绝定位。"
    return None


def _reveal_local_report_file(path: Path) -> None:
    """Reveal a validated local catalog verification report in Windows Explorer."""
    if os.name != "nt":
        raise OSError("当前平台不支持在资源管理器中定位文件。")
    import pythoncom
    from win32com.shell import shell

    target = os.path.normpath(str(path))
    pythoncom.CoInitialize()
    try:
        pidl = shell.SHParseDisplayName(target, 0)[0]
        if not pidl or len(pidl) < 2:
            raise OSError("无法解析本地报告文件路径。")
        shell.SHOpenFolderAndSelectItems(pidl[:-1], [pidl[-1:]], 0)
    finally:
        pythoncom.CoUninitialize()


def _format_prep_verification_note(result: dict[str, Any]) -> str:
    """Return a concise neutral note describing bounded input sampling and whole output verification."""
    parts: list[str] = []
    sample = result.get("input_video_sample")
    if isinstance(sample, Mapping):
        packet_limit = _positive_int(sample.get("packet_limit"))
        frames_sampled = _positive_int(sample.get("frames_sampled"))
        if packet_limit is not None:
            if frames_sampled is not None:
                parts.append(f"输入仅探测前 {packet_limit} 个视频包（采样 {frames_sampled} 帧）")
            else:
                parts.append(f"输入仅探测前 {packet_limit} 个视频包")
    media = result.get("media")
    if isinstance(media, Mapping):
        decoded_frames = _positive_int(media.get("decoder_video_frames"))
        if decoded_frames is not None:
            parts.append(f"成品已完整解码校验（{decoded_frames} 帧视频与音频）")
    if not parts:
        return ""
    return "；".join(parts) + "。"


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
        self._write_job: Optional[tuple[str, str, str, tuple[Any, Any], str]] = None
        self._prepare_context: Optional[tuple[Any, ...]] = None
        self._prepare_card_root: str = ""
        self._prepare_destination: str = _DEST_TEMP
        self._last_job_dir: str = ""
        self._catalog_report_path: str = ""
        self._catalog_report_journal_path: str = ""
        self._last_source_key: str = ""
        self._showing_validation_banner: bool = False
        self._custom_values: tuple[Optional[int], Optional[int], Optional[int]] = (None, None, None)
        self._min_mbps: Optional[int] = None
        self._max_mbps: Optional[int] = None

        self._build_ui()
        self._connect_option_signals()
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
        gate_pill = make_plain_label("工程测试版", object_name="StatusPill")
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

        # --- Main two-pane splitter (Config left, Job Result right) ---
        splitter = QSplitter(Qt.Horizontal, page)
        splitter.setChildrenCollapsible(False)

        # Left card: Transcode preparation form
        form_card = QFrame(splitter)
        form_card.setObjectName("PanelCard")
        form_card_layout = QVBoxLayout(form_card)
        form_card_layout.setContentsMargins(14, 12, 14, 12)
        form_card_layout.setSpacing(10)

        form_card_layout.addWidget(make_plain_label("转码与写卡准备", object_name="SectionTitle"))

        # Source & input interpretation (separate from encode settings container)
        source_form = QFormLayout()
        source_form.setLabelAlignment(Qt.AlignLeft | Qt.AlignTop)
        source_form.setFormAlignment(Qt.AlignTop)
        source_form.setHorizontalSpacing(12)
        source_form.setVerticalSpacing(9)

        # Input video file
        input_row = QHBoxLayout()
        input_row.setSpacing(6)
        self._input_edit = QLineEdit(form_card)
        self._input_edit.setPlaceholderText("选择待编码的源视频文件…")
        self._input_edit.setClearButtonEnabled(True)
        self._input_edit.setAccessibleName("输入视频")
        self._input_edit.textChanged.connect(self._on_input_text_changed)
        self._input_browse_btn = QPushButton("选择视频…", form_card)
        self._input_browse_btn.setIcon(self.style().standardIcon(QStyle.SP_FileIcon))
        self._input_browse_btn.setToolTip("只读选择源视频文件（禁止在对话框中新建文件/目录）")
        self._input_browse_btn.clicked.connect(self._on_browse_input)
        input_row.addWidget(self._input_edit, 1)
        input_row.addWidget(self._input_browse_btn)
        source_form.addRow(make_plain_label("输入视频："), input_row)

        # Color assumption (applies only to missing tags; never overrides known tags)
        self._color_assumption_combo = QComboBox(form_card)
        _configure_compact_combo(self._color_assumption_combo, min_chars=14)
        for data_value, label_text in _COLOR_ASSUMPTION_OPTIONS:
            self._color_assumption_combo.addItem(label_text, data_value)
        self._color_assumption_combo.setCurrentIndex(0)
        self._color_assumption_combo.setToolTip(_COLOR_ASSUMPTION_TOOLTIP)
        self._color_assumption_combo.setAccessibleName("未知色彩假设")
        self._color_assumption_combo.setAccessibleDescription(_COLOR_ASSUMPTION_TOOLTIP)
        color_label = make_plain_label("未知色彩假设：")
        color_label.setToolTip(_COLOR_ASSUMPTION_TOOLTIP)
        color_label.setBuddy(self._color_assumption_combo)
        source_form.addRow(color_label, self._color_assumption_combo)
        form_card_layout.addLayout(source_form)

        # Visually distinct unframed section for encoding preset and all encode controls
        encode_top_divider = QFrame(form_card)
        encode_top_divider.setObjectName("ThinDivider")
        encode_top_divider.setFrameShape(QFrame.HLine)
        form_card_layout.addWidget(encode_top_divider)

        self._encode_group = QFrame(form_card)
        self._encode_group.setObjectName("EncodeSection")
        self._encode_group.setFrameShape(QFrame.NoFrame)
        encode_layout = QVBoxLayout(self._encode_group)
        encode_layout.setContentsMargins(0, 4, 0, 4)
        encode_layout.setSpacing(8)
        encode_layout.addWidget(make_plain_label("编码设置", object_name="SectionTitle", parent=self._encode_group))

        # Output preset (backend.PRESETS + Custom choice)
        preset_row = QHBoxLayout()
        preset_row.setContentsMargins(0, 0, 0, 0)
        preset_row.setSpacing(8)
        self._preset_combo = QComboBox(self._encode_group)
        _configure_compact_combo(self._preset_combo, min_chars=14)
        self._preset_combo.setAccessibleName("输出预设")
        preset_label = make_plain_label("输出预设：", parent=self._encode_group)
        preset_label.setBuddy(self._preset_combo)
        preset_row.addWidget(preset_label)
        preset_row.addWidget(self._preset_combo, 1)
        encode_layout.addLayout(preset_row)

        # Compact 2-columns-per-row encoding parameter grid:
        # Row 0: resolution, fps
        # Row 1: x264 speed preset, average bitrate
        # Row 2: minimum Mbps, maximum Mbps (synchronized CBR)
        self._params_grid_widget = QWidget(self._encode_group)
        self._params_grid = QGridLayout(self._params_grid_widget)
        self._params_grid.setContentsMargins(0, 0, 0, 0)
        self._params_grid.setHorizontalSpacing(8)
        self._params_grid.setVerticalSpacing(6)
        self._params_grid.setColumnStretch(1, 1)
        self._params_grid.setColumnStretch(3, 1)

        self._resolution_combo = QComboBox(self._params_grid_widget)
        _configure_compact_combo(self._resolution_combo, min_chars=8)
        self._resolution_combo.setAccessibleName("分辨率")
        self._resolution_combo.setToolTip("选择「自定义」时独立选择输出分辨率；内置预设显示其实际分辨率")
        res_label = make_plain_label("分辨率：", parent=self._params_grid_widget)
        res_label.setBuddy(self._resolution_combo)

        self._fps_combo = QComboBox(self._params_grid_widget)
        _configure_compact_combo(self._fps_combo, min_chars=5)
        self._fps_combo.setAccessibleName("帧率")
        self._fps_combo.setToolTip("选择「自定义」时独立选择输出帧率；内置预设显示其实际帧率")
        fps_label = make_plain_label("帧率：", parent=self._params_grid_widget)
        fps_label.setBuddy(self._fps_combo)

        self._x264_preset_combo = QComboBox(self._params_grid_widget)
        _configure_compact_combo(self._x264_preset_combo, min_chars=6)
        self._x264_preset_combo.setAccessibleName("x264 预设")
        self._x264_preset_combo.setToolTip("x264 编码速度预设（内置预设与自定义组合均生效，默认 slow）")
        x264_label = make_plain_label("x264 预设：", parent=self._params_grid_widget)
        x264_label.setBuddy(self._x264_preset_combo)

        self._bitrate_combo = QComboBox(self._params_grid_widget)
        _configure_compact_combo(self._bitrate_combo, min_chars=5)
        self._bitrate_combo.setAccessibleName("平均码率")
        self._bitrate_combo.setToolTip("选择「自定义」时独立选择平均码率；内置预设显示其实际码率")
        bitrate_label = make_plain_label("平均码率：", parent=self._params_grid_widget)
        bitrate_label.setBuddy(self._bitrate_combo)

        self._min_bitrate_edit = QLineEdit(self._params_grid_widget)
        self._min_bitrate_edit.setReadOnly(True)
        self._min_bitrate_edit.setMinimumWidth(0)
        self._min_bitrate_edit.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self._min_bitrate_edit.setToolTip(_CBR_BITRATE_TOOLTIP)
        self._min_bitrate_edit.setAccessibleName("最小码率")
        self._min_bitrate_edit.setAccessibleDescription(_CBR_BITRATE_TOOLTIP)
        min_bitrate_label = make_plain_label("最小码率：", parent=self._params_grid_widget)
        min_bitrate_label.setToolTip(_CBR_BITRATE_TOOLTIP)
        min_bitrate_label.setBuddy(self._min_bitrate_edit)

        self._max_bitrate_edit = QLineEdit(self._params_grid_widget)
        self._max_bitrate_edit.setReadOnly(True)
        self._max_bitrate_edit.setMinimumWidth(0)
        self._max_bitrate_edit.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self._max_bitrate_edit.setToolTip(_CBR_BITRATE_TOOLTIP)
        self._max_bitrate_edit.setAccessibleName("最大码率")
        self._max_bitrate_edit.setAccessibleDescription(_CBR_BITRATE_TOOLTIP)
        max_bitrate_label = make_plain_label("最大码率：", parent=self._params_grid_widget)
        max_bitrate_label.setToolTip(_CBR_BITRATE_TOOLTIP)
        max_bitrate_label.setBuddy(self._max_bitrate_edit)

        self._params_grid.addWidget(res_label, 0, 0)
        self._params_grid.addWidget(self._resolution_combo, 0, 1)
        self._params_grid.addWidget(fps_label, 0, 2)
        self._params_grid.addWidget(self._fps_combo, 0, 3)
        self._params_grid.addWidget(x264_label, 1, 0)
        self._params_grid.addWidget(self._x264_preset_combo, 1, 1)
        self._params_grid.addWidget(bitrate_label, 1, 2)
        self._params_grid.addWidget(self._bitrate_combo, 1, 3)
        self._params_grid.addWidget(min_bitrate_label, 2, 0)
        self._params_grid.addWidget(self._min_bitrate_edit, 2, 1)
        self._params_grid.addWidget(max_bitrate_label, 2, 2)
        self._params_grid.addWidget(self._max_bitrate_edit, 2, 3)

        self._params_hint = make_plain_label(
            "x264 预设对内置与自定义均生效；当前 XAVC-S 采用 CBR，最小/最大码率自动与平均码率同步。",
            word_wrap=True,
            object_name="MutedText",
            parent=self._encode_group,
        )
        encode_layout.addWidget(self._params_grid_widget)
        encode_layout.addWidget(self._params_hint)
        form_card_layout.addWidget(self._encode_group)

        encode_bottom_divider = QFrame(form_card)
        encode_bottom_divider.setObjectName("ThinDivider")
        encode_bottom_divider.setFrameShape(QFrame.HLine)
        form_card_layout.addWidget(encode_bottom_divider)

        # Target card, staging destination and validation settings (separate from encode settings)
        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignLeft | Qt.AlignTop)
        form.setFormAlignment(Qt.AlignTop)
        form.setHorizontalSpacing(12)
        form.setVerticalSpacing(9)

        # Target card root (never auto-filled or touched on startup)
        card_box = QVBoxLayout()
        card_box.setSpacing(4)
        card_row = QHBoxLayout()
        card_row.setSpacing(6)
        self._card_root_edit = QLineEdit(form_card)
        self._card_root_edit.setPlaceholderText("可选：选择目标卡根目录（本地仅转码可留空）")
        self._card_root_edit.setClearButtonEnabled(True)
        self._card_root_edit.setAccessibleName("目标卡目录")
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
            "未初始化的卡须先在相机中初始化；启动时不会自动访问任何存储卡。",
            word_wrap=True,
            object_name="MutedText",
        )
        card_box.addLayout(card_row)
        card_box.addWidget(card_hint)
        form.addRow(make_plain_label("目标卡目录："), card_box)

        # Destination selector: temp (default, optional temp_dir) or card (when card writes enabled)
        dest_box = QVBoxLayout()
        dest_box.setContentsMargins(0, 0, 0, 0)
        dest_box.setSpacing(4)

        self._destination_combo = QComboBox(form_card)
        _configure_compact_combo(self._destination_combo, min_chars=14)
        self._destination_combo.setAccessibleName("暂存位置")
        dest_label = make_plain_label("暂存位置：")
        dest_label.setBuddy(self._destination_combo)

        self._temp_dir_row_widget = QWidget(form_card)
        temp_dir_row = QHBoxLayout(self._temp_dir_row_widget)
        temp_dir_row.setContentsMargins(0, 0, 0, 0)
        temp_dir_row.setSpacing(6)
        self._temp_dir_edit = QLineEdit(self._temp_dir_row_widget)
        self._temp_dir_edit.setPlaceholderText("可选：指定临时目录（留空则使用默认应用作业目录）")
        self._temp_dir_edit.setClearButtonEnabled(True)
        self._temp_dir_edit.setAccessibleName("自定义临时目录")
        self._temp_dir_browse_btn = QPushButton("选择临时目录…", self._temp_dir_row_widget)
        self._temp_dir_browse_btn.setIcon(self.style().standardIcon(QStyle.SP_DirOpenIcon))
        self._temp_dir_browse_btn.setToolTip("选择本地临时工作目录（留空使用默认应用作业目录）")
        self._temp_dir_browse_btn.clicked.connect(self._on_browse_temp_dir)
        temp_dir_row.addWidget(self._temp_dir_edit, 1)
        temp_dir_row.addWidget(self._temp_dir_browse_btn)

        self._dest_hint = make_plain_label(
            "",
            word_wrap=True,
            object_name="MutedText",
        )
        dest_box.addWidget(self._destination_combo)
        dest_box.addWidget(self._temp_dir_row_widget)
        dest_box.addWidget(self._dest_hint)
        form.addRow(dest_label, dest_box)

        # Optional local catalog verification report (base verification always runs)
        val_box = QVBoxLayout()
        val_box.setSpacing(3)
        self._detailed_cb = QCheckBox("保存本地编录验证报告（写入核对通过后生成 JSON）", form_card)
        self._detailed_cb.setChecked(False)
        self._detailed_cb.setToolTip(
            "仅在写入并读回核对通过后保存本地编录验证报告（JSON），"
            "记录已核验追加结果、编录哈希与保留的既有编录缺口；不逐个扫描现有片段媒体。"
            "不可关闭的基础验证始终执行。"
        )
        val_hint = make_plain_label(
            "基础验证始终执行且不可关闭；勾选后仅在写入核对通过时保存本地编录验证报告（JSON），"
            "包含已核验追加、编录哈希及保留的既有编录缺口，不逐个扫描现有片段媒体。",
            word_wrap=True,
            object_name="MutedText",
        )
        val_box.addWidget(self._detailed_cb)
        val_box.addWidget(val_hint)
        form.addRow(make_plain_label("编录报告："), val_box)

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

        self._prepare_btn = QPushButton("开始转码与校验", form_card)
        self._prepare_btn.setObjectName("PrimaryButton")
        self._prepare_btn.setIcon(self.style().standardIcon(QStyle.SP_DialogApplyButton))
        self._prepare_btn.setEnabled(False)
        self._prepare_btn.clicked.connect(self._on_start_prepare)
        actions_row.addWidget(self._prepare_btn)

        self._commit_btn = QPushButton("写入存储卡…", form_card)
        self._commit_btn.setEnabled(False)
        self._commit_btn.setToolTip("仅可写入已完成转码校验且参数未变更的目标卡")
        self._commit_btn.clicked.connect(self._on_start_commit)
        actions_row.addWidget(self._commit_btn)
        actions_row.addStretch(1)
        form_card_layout.addLayout(actions_row)

        form_card_layout.addStretch(1)

        # Right card: Job Output
        result_card = QFrame(splitter)
        result_card.setObjectName("PanelCard")
        result_layout = QVBoxLayout(result_card)
        result_layout.setContentsMargins(14, 12, 14, 12)
        result_layout.setSpacing(8)

        res_header = QHBoxLayout()
        res_header.setSpacing(8)
        res_header.addWidget(make_plain_label("作业结果", object_name="SectionTitle"))
        self._job_status_pill = make_plain_label("未执行", object_name="StatusPill")
        self._job_status_pill.setSizePolicy(QSizePolicy.Minimum, QSizePolicy.Fixed)
        self._job_status_pill.setAccessibleName("作业状态")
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

        result_layout.addWidget(make_plain_label("作业 / 暂存目录：", object_name="MutedText"))
        job_dir_row = QHBoxLayout()
        job_dir_row.setSpacing(6)
        self._job_dir_edit = QLineEdit(result_card)
        self._job_dir_edit.setReadOnly(True)
        self._job_dir_edit.setPlaceholderText("执行转码准备后在此显示作业或暂存目录…")
        self._job_dir_edit.setAccessibleName("作业与暂存目录")
        self._copy_dir_btn = QPushButton("复制路径", result_card)
        self._copy_dir_btn.setEnabled(False)
        self._copy_dir_btn.clicked.connect(self._on_copy_job_dir)
        job_dir_row.addWidget(self._job_dir_edit, 1)
        job_dir_row.addWidget(self._copy_dir_btn)
        result_layout.addLayout(job_dir_row)

        clip_row = QHBoxLayout()
        clip_row.setSpacing(6)
        clip_row.addWidget(make_plain_label("片段编号：", object_name="MutedText"))
        self._clip_label = make_plain_label("—", word_wrap=True, selectable=True, parent=result_card)
        self._clip_label.setAccessibleName("片段编号")
        clip_row.addWidget(self._clip_label, 1)
        result_layout.addLayout(clip_row)

        result_layout.addWidget(make_plain_label("产出与暂存文件：", object_name="MutedText"))
        self._files_list = QListWidget(result_card)
        self._files_list.setMinimumHeight(110)
        self._files_list.setAlternatingRowColors(True)
        self._files_list.setAccessibleName("产出与暂存文件")
        result_layout.addWidget(self._files_list, 1)

        self._catalog_report_row = QWidget(result_card)
        self._catalog_report_row.setObjectName("CatalogReportRow")
        report_box = QVBoxLayout(self._catalog_report_row)
        report_box.setContentsMargins(0, 0, 0, 0)
        report_box.setSpacing(4)
        report_box.addWidget(
            make_plain_label("编录验证报告：", object_name="MutedText", parent=self._catalog_report_row)
        )
        report_action_row = QHBoxLayout()
        report_action_row.setContentsMargins(0, 0, 0, 0)
        report_action_row.setSpacing(6)
        self._catalog_report_edit = QLineEdit(self._catalog_report_row)
        self._catalog_report_edit.setObjectName("CatalogReportPathEdit")
        self._catalog_report_edit.setReadOnly(True)
        self._catalog_report_edit.setAccessibleName("编录验证报告路径")
        self._reveal_catalog_report_btn = QPushButton("打开报告位置", self._catalog_report_row)
        self._reveal_catalog_report_btn.setObjectName("CompactButton")
        self._reveal_catalog_report_btn.setIcon(self.style().standardIcon(QStyle.SP_DirOpenIcon))
        self._reveal_catalog_report_btn.setEnabled(False)
        self._reveal_catalog_report_btn.setAccessibleName("在资源管理器中显示编录验证报告")
        self._reveal_catalog_report_btn.setToolTip("在资源管理器中定位本地编录验证报告（不会自动启动外部编辑器）")
        self._reveal_catalog_report_btn.clicked.connect(self._on_reveal_catalog_report)
        report_action_row.addWidget(self._catalog_report_edit, 1)
        report_action_row.addWidget(self._reveal_catalog_report_btn)
        report_box.addLayout(report_action_row)
        self._catalog_report_row.setVisible(False)
        result_layout.addWidget(self._catalog_report_row)

        self._catalog_report_note = make_plain_label(
            "",
            word_wrap=True,
            selectable=True,
            object_name="MutedText",
            parent=result_card,
        )
        self._catalog_report_note.setAccessibleName("编录验证报告提示")
        self._catalog_report_note.setVisible(False)
        result_layout.addWidget(self._catalog_report_note)

        result_layout.addWidget(make_plain_label("校验与提示记录：", object_name="MutedText"))
        self._issues_edit = QPlainTextEdit(result_card)
        self._issues_edit.setReadOnly(True)
        self._issues_edit.setMinimumHeight(110)
        self._issues_edit.setPlaceholderText("暂无校验输出。")
        self._issues_edit.setAccessibleName("校验与提示记录")
        result_layout.addWidget(self._issues_edit, 1)

        splitter.addWidget(form_card)
        splitter.addWidget(result_card)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)
        splitter.setSizes([640, 460])

        page_layout.addWidget(splitter, 1)
        scroll.setWidget(page)

    def _connect_option_signals(self) -> None:
        self._preset_combo.currentIndexChanged.connect(self._on_preset_changed)
        self._resolution_combo.currentIndexChanged.connect(self._on_custom_param_changed)
        self._fps_combo.currentIndexChanged.connect(self._on_custom_param_changed)
        self._bitrate_combo.currentIndexChanged.connect(self._on_custom_param_changed)
        self._x264_preset_combo.currentIndexChanged.connect(self._update_action_states)
        self._color_assumption_combo.currentIndexChanged.connect(self._update_action_states)
        self._card_root_edit.textChanged.connect(self._update_action_states)
        self._destination_combo.currentIndexChanged.connect(self._update_action_states)
        self._temp_dir_edit.textChanged.connect(self._update_action_states)
        self._detailed_cb.toggled.connect(self._update_action_states)

    def _preset_options_map(self) -> dict[str, tuple[int, int, int]]:
        backend_mod = self._get_backend()
        raw = getattr(backend_mod, "PRESET_OPTIONS", None)
        if isinstance(raw, dict):
            mapped: dict[str, tuple[int, int, int]] = {}
            for key, spec in raw.items():
                if isinstance(spec, (tuple, list)) and len(spec) == 3:
                    mapped[str(key)] = (int(spec[0]), int(spec[1]), int(spec[2]))
            return mapped
        video_presets = getattr(backend_mod, "VIDEO_PRESETS", None)
        if isinstance(video_presets, dict) and video_presets:
            return {
                str(key): (int(p.height), int(p.fps_num), int(p.mbps))
                for key, p in video_presets.items()
            }
        return dict(_FALLBACK_PRESET_OPTIONS)

    def _sync_encode_fields_for_preset(self) -> None:
        if self.is_custom_preset():
            cur_res, cur_fps, cur_mbps = self._custom_values
            for combo, saved in (
                (self._resolution_combo, cur_res),
                (self._fps_combo, cur_fps),
                (self._bitrate_combo, cur_mbps),
            ):
                if saved is not None:
                    idx = combo.findData(saved)
                    if idx >= 0 and combo.currentIndex() != idx:
                        combo.blockSignals(True)
                        combo.setCurrentIndex(idx)
                        combo.blockSignals(False)
            self._custom_values = (
                self.selected_resolution(),
                self.selected_frame_rate(),
                self.selected_bitrate(),
            )
        else:
            mode = self._preset_combo.currentData()
            spec = self._preset_options_map().get(str(mode)) if mode else None
            if spec is not None:
                height, fps_num, mbps = spec
                for combo, value in (
                    (self._resolution_combo, height),
                    (self._fps_combo, fps_num),
                    (self._bitrate_combo, mbps),
                ):
                    idx = combo.findData(value)
                    if idx >= 0 and combo.currentIndex() != idx:
                        combo.blockSignals(True)
                        combo.setCurrentIndex(idx)
                        combo.blockSignals(False)
        self._sync_cbr_bounds()

    def _sync_cbr_bounds(self) -> None:
        if self.is_custom_preset():
            avg_mbps = self.selected_bitrate()
        else:
            mode = self._preset_combo.currentData()
            spec = self._preset_options_map().get(str(mode)) if mode else None
            avg_mbps = spec[2] if spec is not None else None
        self._min_mbps = avg_mbps
        self._max_mbps = avg_mbps
        text = _format_bitrate_label(avg_mbps) if avg_mbps is not None else "—"
        if self._min_bitrate_edit.text() != text:
            self._min_bitrate_edit.setText(text)
        if self._max_bitrate_edit.text() != text:
            self._max_bitrate_edit.setText(text)

    def _on_preset_changed(self) -> None:
        self._sync_encode_fields_for_preset()
        self._update_action_states()

    def _on_custom_param_changed(self) -> None:
        if self.is_custom_preset():
            self._custom_values = (
                self.selected_resolution(),
                self.selected_frame_rate(),
                self.selected_bitrate(),
            )
        self._sync_cbr_bounds()
        self._update_action_states()

    # --- Backend capability & preset helpers ---

    def _card_write_enabled(self) -> bool:
        backend_mod = self._get_backend()
        fn = getattr(backend_mod, "card_write_enabled", None)
        if callable(fn):
            return bool(fn())
        return bool(_default_card_write_enabled())

    def _sync_destination_availability(self) -> None:
        allow_card = self._card_write_enabled()
        desired: list[tuple[str, str]] = [
            (_DEST_TEMP, "本地临时目录（默认应用作业目录）"),
        ]
        if allow_card:
            desired.append((_DEST_CARD, "目标存储卡（直接暂存候选媒体，不修改编录）"))

        current_keys = [
            self._destination_combo.itemData(i)
            for i in range(self._destination_combo.count())
        ]
        desired_keys = [key for key, _ in desired]
        if current_keys != desired_keys:
            previous = self._destination_combo.currentData()
            self._destination_combo.blockSignals(True)
            self._destination_combo.clear()
            for key, label in desired:
                self._destination_combo.addItem(label, key)
            idx = self._destination_combo.findData(previous)
            self._destination_combo.setCurrentIndex(idx if idx >= 0 else 0)
            self._destination_combo.blockSignals(False)

        if not allow_card and self._destination_combo.currentData() != _DEST_TEMP:
            self._destination_combo.blockSignals(True)
            idx = self._destination_combo.findData(_DEST_TEMP)
            self._destination_combo.setCurrentIndex(idx if idx >= 0 else 0)
            self._destination_combo.blockSignals(False)

    def _populate_combo_preserving(
        self,
        combo: QComboBox,
        items: list[tuple[Any, str]],
        *,
        default_data: Any = None,
    ) -> None:
        previous = combo.currentData()
        combo.blockSignals(True)
        combo.clear()
        for value, label in items:
            combo.addItem(label, value)
        target_idx = combo.findData(previous) if previous is not None else -1
        if target_idx < 0 and default_data is not None:
            target_idx = combo.findData(default_data)
        if target_idx < 0 and combo.count() > 0:
            target_idx = 0
        if target_idx >= 0:
            combo.setCurrentIndex(target_idx)
        combo.blockSignals(False)

    def refresh_presets(self) -> None:
        backend_mod = self._get_backend()
        previous_mode = self._preset_combo.currentData()

        self._preset_combo.blockSignals(True)
        self._preset_combo.clear()
        presets = getattr(backend_mod, "PRESETS", None)
        has_builtin = isinstance(presets, dict) and bool(presets)
        if has_builtin:
            for preset_id, label in presets.items():
                self._preset_combo.addItem(str(label), str(preset_id))
            self._preset_combo.addItem("自定义（手动组合参数）", _CUSTOM_PRESET_MODE)
            if previous_mode:
                idx = self._preset_combo.findData(previous_mode)
                if idx >= 0:
                    self._preset_combo.setCurrentIndex(idx)
            self._hide_inline_banner()
        else:
            self._preset_combo.addItem("（无可用预设）", "")
            self._preset_combo.addItem("自定义（手动组合参数）", _CUSTOM_PRESET_MODE)
            if previous_mode == _CUSTOM_PRESET_MODE:
                idx = self._preset_combo.findData(_CUSTOM_PRESET_MODE)
                if idx >= 0:
                    self._preset_combo.setCurrentIndex(idx)
            self._show_inline_banner("warn", "预设列表为空", "后端未提供可用的 PRESETS 定义。", is_validation=False)
        self._preset_combo.blockSignals(False)

        resolutions = tuple(getattr(backend_mod, "CUSTOM_RESOLUTIONS", None) or _FALLBACK_CUSTOM_RESOLUTIONS)
        frame_rates = tuple(getattr(backend_mod, "CUSTOM_FRAME_RATES", None) or _FALLBACK_CUSTOM_FRAME_RATES)
        bitrates = tuple(getattr(backend_mod, "CUSTOM_BITRATES", None) or _FALLBACK_CUSTOM_BITRATES)
        x264_presets = tuple(getattr(backend_mod, "X264_PRESETS", None) or _FALLBACK_X264_PRESETS)

        self._populate_combo_preserving(
            self._resolution_combo,
            [(int(h), _format_resolution_label(int(h))) for h in resolutions],
        )
        self._populate_combo_preserving(
            self._fps_combo,
            [(int(f), _format_fps_label(int(f))) for f in frame_rates],
        )
        self._populate_combo_preserving(
            self._bitrate_combo,
            [(int(b), _format_bitrate_label(int(b))) for b in bitrates],
        )
        self._populate_combo_preserving(
            self._x264_preset_combo,
            [(str(p), _format_x264_label(str(p))) for p in x264_presets],
            default_data=_DEFAULT_X264_PRESET,
        )

        if any(v is None for v in self._custom_values):
            self._custom_values = (
                self.selected_resolution(),
                self.selected_frame_rate(),
                self.selected_bitrate(),
            )
        self._sync_encode_fields_for_preset()
        self._sync_destination_availability()
        self._update_action_states()

    # --- Public selection getters ---

    def is_custom_preset(self) -> bool:
        return self._preset_combo.currentData() == _CUSTOM_PRESET_MODE

    def selected_resolution(self) -> Optional[int]:
        data = self._resolution_combo.currentData()
        return int(data) if data is not None else None

    def selected_frame_rate(self) -> Optional[int]:
        data = self._fps_combo.currentData()
        return int(data) if data is not None else None

    def selected_bitrate(self) -> Optional[int]:
        data = self._bitrate_combo.currentData()
        return int(data) if data is not None else None

    def selected_min_bitrate(self) -> Optional[int]:
        return self._min_mbps

    def selected_max_bitrate(self) -> Optional[int]:
        return self._max_mbps

    def selected_x264_preset(self) -> str:
        data = self._x264_preset_combo.currentData()
        return str(data) if data else _DEFAULT_X264_PRESET

    def selected_destination(self) -> str:
        if not self._card_write_enabled():
            return _DEST_TEMP
        data = self._destination_combo.currentData()
        return _DEST_CARD if data == _DEST_CARD else _DEST_TEMP

    def selected_temp_dir(self) -> Optional[str]:
        if self.selected_destination() != _DEST_TEMP:
            return None
        cleaned = self._temp_dir_edit.text().strip()
        return cleaned if cleaned else None

    def _resolve_selected_preset(self) -> tuple[str, str]:
        """Return (preset_id, error_message). Empty preset_id means invalid/unavailable."""
        mode = self._preset_combo.currentData()
        if not mode:
            return ("", "后端未提供可用的输出预设。")
        if mode != _CUSTOM_PRESET_MODE:
            return (str(mode), "")
        height = self.selected_resolution()
        fps_num = self.selected_frame_rate()
        mbps = self.selected_bitrate()
        if height is None or fps_num is None or mbps is None:
            return ("", "请选择完整的自定义分辨率、帧率与码率。")
        resolver = getattr(self._get_backend(), "custom_preset_id", None)
        try:
            if callable(resolver):
                resolved = resolver(height, fps_num, mbps)
            else:
                resolved = _fallback_custom_preset_id(height, fps_num, mbps)
        except ValueError as exc:
            return ("", str(exc) or "不支持当前的自定义参数组合。")
        if not resolved:
            return ("", "不支持当前的自定义参数组合。")
        return (str(resolved), "")

    def selected_preset_id(self) -> str:
        preset_id, _ = self._resolve_selected_preset()
        return preset_id

    def selected_color_assumption(self) -> Optional[str]:
        return self._color_assumption_combo.currentData()

    def _reset_color_assumption(self) -> None:
        if self._color_assumption_combo.currentIndex() != 0:
            self._color_assumption_combo.setCurrentIndex(0)

    # --- Settings persistence (never restores card root or card destination on startup) ---

    def save_state(self, settings: QSettings) -> None:
        mode = self._preset_combo.currentData()
        if mode:
            settings.setValue("transcode/preset_mode", str(mode))
            if mode != _CUSTOM_PRESET_MODE:
                settings.setValue("transcode/preset_id", str(mode))
        res, fps_num, mbps = self._custom_values
        if res is not None:
            settings.setValue("transcode/custom_resolution", res)
        if fps_num is not None:
            settings.setValue("transcode/custom_fps_num", fps_num)
        if mbps is not None:
            settings.setValue("transcode/custom_bitrate", mbps)
        settings.setValue("transcode/x264_preset", self.selected_x264_preset())
        settings.setValue("transcode/detailed", self._detailed_cb.isChecked())

    def restore_state(self, settings: QSettings) -> None:
        restored: list[Optional[int]] = list(self._custom_values)
        for pos, (key, combo) in enumerate((
            ("transcode/custom_resolution", self._resolution_combo),
            ("transcode/custom_fps_num", self._fps_combo),
            ("transcode/custom_bitrate", self._bitrate_combo),
        )):
            raw = settings.value(key, None)
            if raw not in (None, ""):
                try:
                    val = int(raw)
                    idx = combo.findData(val)
                except (TypeError, ValueError):
                    idx = -1
                if idx >= 0:
                    restored[pos] = val
                    combo.blockSignals(True)
                    combo.setCurrentIndex(idx)
                    combo.blockSignals(False)
        self._custom_values = (restored[0], restored[1], restored[2])

        x264_val = settings.value("transcode/x264_preset", "")
        if x264_val:
            idx = self._x264_preset_combo.findData(str(x264_val))
            if idx >= 0:
                self._x264_preset_combo.setCurrentIndex(idx)

        preset_mode = settings.value("transcode/preset_mode", "") or settings.value("transcode/preset_id", "")
        if preset_mode:
            idx = self._preset_combo.findData(str(preset_mode))
            if idx >= 0:
                self._preset_combo.setCurrentIndex(idx)

        detailed_val = settings.value("transcode/detailed", False)
        if isinstance(detailed_val, str):
            detailed = detailed_val.lower() in ("true", "1", "yes")
        else:
            detailed = bool(detailed_val)
        self._detailed_cb.setChecked(detailed)

        # Preserve no card during startup: always start on local temp destination with empty card root.
        self._sync_encode_fields_for_preset()
        self._sync_destination_availability()
        temp_idx = self._destination_combo.findData(_DEST_TEMP)
        if temp_idx >= 0:
            self._destination_combo.setCurrentIndex(temp_idx)
        self._reset_color_assumption()
        self._update_action_states()

    def invalidate_pending_work(self) -> None:
        self._prepare_generation += 1
        self._clear_catalog_report_state()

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
            "只读选择目标卡根目录",
            start_dir=self._card_root_edit.text().strip(),
        )
        if selected:
            self._card_root_edit.setText(selected)

    def _on_browse_temp_dir(self) -> None:
        selected = open_readonly_directory_dialog(
            self,
            "选择本地临时工作目录",
            start_dir=self._temp_dir_edit.text().strip(),
        )
        if selected:
            self._temp_dir_edit.setText(selected)

    def _on_sync_browsed_root(self) -> None:
        browsed = (self._get_browsed_root() or "").strip()
        if browsed:
            self._card_root_edit.setText(browsed)
            self._hide_inline_banner()
            self.status_message.emit(f"已填入目标卡目录：{browsed}")
        else:
            self._show_inline_banner(
                "info",
                "暂无浏览目录",
                "请先在「卡上片段」中选择目录，或直接手动选择。",
                is_validation=False,
            )

    def _context(self) -> tuple[Any, ...]:
        is_custom = self.is_custom_preset()
        destination = self.selected_destination()
        return (
            _normalize_source_path(self._input_edit.text()),
            self._preset_combo.currentData(),
            self.selected_preset_id(),
            self.selected_resolution() if is_custom else None,
            self.selected_frame_rate() if is_custom else None,
            self.selected_bitrate() if is_custom else None,
            self.selected_min_bitrate(),
            self.selected_max_bitrate(),
            self.selected_x264_preset(),
            self.selected_color_assumption(),
            _normalize_source_path(self._card_root_edit.text()),
            self._detailed_cb.isChecked(),
            destination,
            _normalize_source_path(self._temp_dir_edit.text()) if destination == _DEST_TEMP else "",
        )

    def _update_action_states(self) -> None:
        self._sync_cbr_bounds()
        self._sync_destination_availability()

        allow_card = self._card_write_enabled()
        is_custom = self.is_custom_preset()
        destination = self.selected_destination()
        is_temp_dest = destination == _DEST_TEMP
        raw_input = self._input_edit.text().strip()
        raw_card_root = self._card_root_edit.text().strip()
        is_mxf = _is_mxf_input(raw_input)
        preset_id, preset_error = self._resolve_selected_preset()

        # Sync mode-dependent widget enablement / visibility (respecting busy state)
        self._resolution_combo.setEnabled((not self._is_busy) and is_custom)
        self._fps_combo.setEnabled((not self._is_busy) and is_custom)
        self._bitrate_combo.setEnabled((not self._is_busy) and is_custom)
        self._x264_preset_combo.setEnabled(not self._is_busy)

        self._destination_combo.setEnabled((not self._is_busy) and allow_card)
        self._temp_dir_row_widget.setVisible(is_temp_dest)
        self._temp_dir_edit.setEnabled((not self._is_busy) and is_temp_dest)
        self._temp_dir_browse_btn.setEnabled((not self._is_busy) and is_temp_dest)

        if not allow_card:
            self._destination_combo.setToolTip("预览版仅允许本地临时输出，禁用存储卡写入。")
            self._dest_hint.setText("预览版仅允许本地临时输出（留空临时目录将使用默认应用作业目录），不向存储卡写入。")
        elif is_temp_dest:
            self._destination_combo.setToolTip("选择转码候选媒体的暂存位置：本地临时目录或直接暂存到目标存储卡。")
            self._dest_hint.setText("编码候选将保存在本地临时目录（留空则使用默认应用作业目录）；不会在转码阶段写入存储卡。")
        else:
            self._destination_combo.setToolTip("选择转码候选媒体的暂存位置：本地临时目录或直接暂存到目标存储卡。")
            self._dest_hint.setText(
                "将在确认后直接把临时编码候选写入所选存储卡（此阶段不修改两份编录）；"
                "转码期间请勿拔卡，中断可能残留临时文件。"
            )

        if is_custom:
            if preset_id:
                self._params_hint.setText(
                    f"自定义组合可用（预设：{preset_id}，x264：{self.selected_x264_preset()}）；CBR 下最小/最大码率自动等于平均码率。"
                )
            else:
                self._params_hint.setText(preset_error or "当前自定义参数组合不受支持，请调整分辨率、帧率或码率。")
        else:
            self._params_hint.setText(
                f"内置预设显示实际参数；x264 预设（{self.selected_x264_preset()}）均生效，CBR 下最小/最大码率自动同步。"
            )

        self._prepare_btn.setText("在卡上转码暂存并校验…" if destination == _DEST_CARD else "开始转码与校验")

        # Form-level inline validation banner
        validation_issue: Optional[tuple[str, str, str]] = None
        if is_mxf:
            validation_issue = (
                "error",
                "不支持 MXF 作为转码输入",
                "MXF 仅支持在「卡上片段」只读浏览，不能提交转码准备。",
            )
        elif is_custom and not preset_id:
            validation_issue = (
                "error",
                "不支持的自定义参数组合",
                preset_error or "当前分辨率、帧率与码率组合不受支持。",
            )
        elif destination == _DEST_CARD and not raw_card_root:
            validation_issue = (
                "warn",
                "请选择目标卡目录",
                "选择将暂存候选直接写入存储卡时，必须先指定已初始化的目标卡根目录。",
            )

        if validation_issue is not None:
            self._show_inline_banner(*validation_issue, is_validation=True)
        elif self._showing_validation_banner:
            self._hide_inline_banner()

        has_input = bool(raw_input) and (not is_mxf)
        has_preset = bool(preset_id)
        has_required_card = (destination != _DEST_CARD) or bool(raw_card_root)
        self._prepare_btn.setEnabled(
            (not self._is_busy) and has_input and has_preset and has_required_card
        )
        self._commit_btn.setEnabled(
            (not self._is_busy)
            and allow_card
            and self._write_job is not None
            and self._prepare_context == self._context()
        )
        self._reveal_catalog_report_btn.setEnabled(
            (not self._is_busy) and bool(self._catalog_report_path)
        )

    def _set_busy(self, busy: bool) -> None:
        self._is_busy = busy
        self._busy_bar.setVisible(busy)
        self._input_edit.setEnabled(not busy)
        self._input_browse_btn.setEnabled(not busy)
        self._preset_combo.setEnabled(not busy)
        self._min_bitrate_edit.setEnabled(not busy)
        self._max_bitrate_edit.setEnabled(not busy)
        self._color_assumption_combo.setEnabled(not busy)
        self._card_root_edit.setEnabled(not busy)
        self._sync_root_btn.setEnabled(not busy)
        self._card_browse_btn.setEnabled(not busy)
        self._detailed_cb.setEnabled(not busy)
        self._update_action_states()

    def _on_start_prepare(self) -> None:
        if self._is_busy:
            return
        raw_dest = self._destination_combo.currentData()
        allow_card = self._card_write_enabled()
        if raw_dest == _DEST_CARD and not allow_card:
            self._sync_destination_availability()
            self._update_action_states()
            self._show_inline_banner(
                "error",
                "预览版仅允许本地输出",
                "当前预览版禁用存储卡写入，仅可使用本地临时目录。",
                is_validation=False,
            )
            return

        self._sync_destination_availability()
        input_file = self._input_edit.text().strip()
        if not input_file:
            self._show_inline_banner("error", "缺少输入视频", "请先选择一个源视频文件。", is_validation=False)
            return
        if _is_mxf_input(input_file):
            self._update_action_states()
            return
        preset_id, preset_error = self._resolve_selected_preset()
        if not preset_id:
            self._show_inline_banner(
                "error",
                "不支持的输出参数",
                preset_error or "请选择一个有效的输出预设或受支持的自定义参数组合。",
                is_validation=True,
            )
            return

        destination = self.selected_destination()
        raw_card_root = self._card_root_edit.text().strip()
        card_root: Optional[str] = raw_card_root if raw_card_root else None
        if destination == _DEST_CARD and not card_root:
            self._show_inline_banner(
                "error",
                "缺少目标卡目录",
                "选择将暂存候选写入存储卡时，必须先指定已初始化的目标卡根目录。",
                is_validation=True,
            )
            return

        temp_dir = self.selected_temp_dir()
        x264_preset = self.selected_x264_preset()
        min_mbps = self.selected_min_bitrate()
        max_mbps = self.selected_max_bitrate()
        color_assumption = self.selected_color_assumption()
        detailed = self._detailed_cb.isChecked()

        if destination == _DEST_CARD:
            if QMessageBox.question(
                self,
                "确认向存储卡写入暂存候选",
                f"即将直接向存储卡 {card_root} 写入临时转码候选媒体（此阶段尚未修改两份编录）。\n\n"
                "转码与写入期间请勿拔卡或关闭程序；若过程被中断，不会自动回滚，卡上可能残留临时文件。\n"
                "编码与离线校验完成后，仍需再次确认才会读取当前编录、分配最终片段编号并更新编录。确认继续？",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            ) != QMessageBox.Yes:
                return

        self._prepare_generation += 1
        gen = self._prepare_generation
        self._write_job = None
        self._prepare_context = self._context()
        self._prepare_card_root = _normalize_source_path(raw_card_root)
        self._prepare_destination = destination
        self._hide_inline_banner()
        if destination == _DEST_CARD:
            self.writing = True
        self._set_busy(True)

        if destination == _DEST_CARD:
            self._job_status_pill.setText("卡上转码暂存中…")
            self._issues_edit.setPlainText("正在向目标存储卡写入临时编码候选并校验，请勿拔卡…")
            self.status_message.emit(f"正在目标卡暂存转码（预设：{preset_id}，x264：{x264_preset}）…")
        else:
            self._job_status_pill.setText("准备中…")
            self._issues_edit.setPlainText("正在临时目录生成与校验，请稍候…")
            self.status_message.emit(f"正在本地准备作业（预设：{preset_id}，x264：{x264_preset}）…")
        _set_widget_severity(self._job_status_pill, "info")
        self._job_status_pill.adjustSize()
        self._job_dir_edit.clear()
        self._copy_dir_btn.setEnabled(False)
        self._clip_label.setText("待分配")
        self._files_list.clear()
        self._clear_catalog_report_state()

        backend_mod = self._get_backend()
        transfer_kwargs: dict[str, Any] = {
            "x264_preset": x264_preset,
            "destination": destination,
            "temp_dir": temp_dir,
        }
        if min_mbps is not None:
            transfer_kwargs["min_mbps"] = min_mbps
        if max_mbps is not None:
            transfer_kwargs["max_mbps"] = max_mbps
        self._runner.submit_op(
            generation=gen,
            token=(preset_id, destination),
            fn=lambda: backend_mod.prepare_transfer(
                input_file,
                preset_id,
                color_assumption,
                card_root,
                detailed,
                **transfer_kwargs,
            ),
            is_stale=lambda g=gen: g != self._prepare_generation,
            on_success=self._on_prepare_succeeded,
            on_error=self._on_prepare_failed,
            priority=1,
        )

    def _on_prepare_succeeded(self, gen: int, token: Any, result: Any) -> None:
        if gen != self._prepare_generation:
            return
        self.writing = False
        self._clear_catalog_report_state()
        self._set_busy(False)
        prep_dest = token[1] if isinstance(token, tuple) and len(token) >= 2 else self._prepare_destination
        if not isinstance(result, dict):
            self._clip_label.setText("—")
            self._job_status_pill.setText("返回异常")
            _set_widget_severity(self._job_status_pill, "error")
            self._job_status_pill.adjustSize()
            self._show_inline_banner(
                "error",
                "转码准备返回格式异常",
                "后端 prepare_transfer 未返回字典结果。",
                is_validation=False,
            )
            self._issues_edit.setPlainText("后端 prepare_transfer 未返回字典结果。")
            self.status_message.emit("转码准备失败：返回结构无效。")
            return

        job_dir = _coerce_path_text(result.get("job_dir"))
        raw_status = _coerce_plain_text(result.get("status"))
        issues = _extract_string_list(result.get("issues"))
        files = _extract_string_list(result.get("files"), allow_pathlike=True)
        display_clip = _coerce_plain_text(result.get("clip"))
        prep_note = (
            _format_prep_verification_note(result)
            if raw_status.lower() in ("transfer_ready", "media_candidate", "catalog_candidate")
            else ""
        )

        self._last_job_dir = job_dir
        self._job_dir_edit.setText(job_dir)
        self._copy_dir_btn.setEnabled(bool(job_dir))

        self._files_list.clear()
        for item in files:
            self._files_list.addItem(item)

        if raw_status == "transfer_ready":
            if display_clip:
                self._clip_label.setText(f"{display_clip}（暂存显示；最终编号于写入时分配）")
            else:
                self._clip_label.setText("待写入时由当前编录分配")
        elif raw_status == "media_candidate":
            self._clip_label.setText(f"{display_clip}（仅本地候选）" if display_clip else "仅本地候选")
        else:
            self._clip_label.setText(display_clip if display_clip else "—")

        display_status, severity = _describe_job_status(raw_status, issues)
        target = result.get("write_target")
        receipt = result.get("offline_review")
        if (
            raw_status == "transfer_ready"
            and self._card_write_enabled()
            and isinstance(target, dict)
            and isinstance(receipt, dict)
        ):
            root, vol, digest = target.get("root"), target.get("volume"), receipt.get("sha256")
            if (
                job_dir
                and isinstance(root, str)
                and isinstance(vol, (tuple, list))
                and len(vol) == 2
                and isinstance(digest, str)
                and len(digest) == 64
                and self._prepare_context is not None
                and self._prepare_card_root == _normalize_source_path(root)
            ):
                self._write_job = (job_dir, digest, root, tuple(vol), display_clip)

        self._update_action_states()
        self._job_status_pill.setText(display_status)
        _set_widget_severity(self._job_status_pill, severity)
        self._job_status_pill.adjustSize()

        if issues:
            issues_text = format_issues_block(issues)
            self._issues_edit.setPlainText(f"{issues_text}\n{prep_note}" if prep_note else issues_text)
        elif not raw_status:
            self._issues_edit.setPlainText("后端未返回作业状态，请勿视为成功。")
        elif raw_status == "transfer_ready":
            if prep_dest == _DEST_CARD:
                ready_text = (
                    "编码与离线校验已完成，暂存候选媒体已放置于目标卡，尚未修改两份编录。"
                    "最终片段编号将在确认写入时根据当前卡编录分配（不代表实机回放保证）。"
                )
            else:
                ready_text = (
                    "编码与离线校验已完成，候选媒体位于临时目录（尚未写入存储卡或修改编录）。"
                    "最终片段编号将在确认写入时根据当前卡编录分配（不代表实机回放保证）。"
                )
            self._issues_edit.setPlainText(f"{ready_text}\n{prep_note}" if prep_note else ready_text)
        elif raw_status.lower() == "catalog_rejected":
            self._issues_edit.setPlainText("编录暂存未通过校验；生成的媒体候选可能仍保留在作业目录中。")
        elif raw_status.lower() == "catalog_candidate":
            ready_text = "本地媒体与编录候选均已通过离线校验（未写入存储卡，不代表实机回放保证）。"
            self._issues_edit.setPlainText(f"{ready_text}\n{prep_note}" if prep_note else ready_text)
        elif raw_status.lower() == "media_candidate":
            ready_text = "仅生成本地媒体候选（未生成或写入卡编录，不代表实机回放保证）。"
            self._issues_edit.setPlainText(f"{ready_text}\n{prep_note}" if prep_note else ready_text)
        else:
            self._issues_edit.setPlainText("无额外提示记录。")

        if not raw_status:
            self._show_inline_banner(
                "error",
                "准备状态缺失",
                format_issues_block(issues) if issues else "后端未返回有效状态，请勿视为成功。",
                is_validation=False,
            )
        elif raw_status.lower() == "catalog_rejected":
            self._show_inline_banner(
                "warn",
                "编录阶段被拒（媒体候选可能仍保留）",
                format_issues_block(issues) if issues else "编录未通过校验，请检查右侧作业目录与记录。",
                is_validation=False,
            )
        elif severity == "error":
            self._show_inline_banner(
                "error",
                f"准备未通过：{display_status}",
                format_issues_block(issues) if issues else "请查看右侧校验与提示记录。",
                is_validation=False,
            )
        elif issues:
            self._show_inline_banner(
                "warn",
                f"{display_status}，存在 {len(issues)} 条提示",
                format_issues_block(issues),
                is_validation=False,
            )
        elif not self._showing_validation_banner:
            self._hide_inline_banner()

        if prep_dest == _DEST_CARD:
            self.status_message.emit(f"卡上暂存状态：{display_status}（产出 {len(files)} 个文件，尚未修改编录）")
        else:
            self.status_message.emit(f"作业状态：{display_status}（产出 {len(files)} 个文件，未写入存储卡）")

    def _on_start_commit(self) -> None:
        if not self._commit_btn.isEnabled() or self._write_job is None or not self._card_write_enabled():
            return
        job, digest, root, volume, _display_clip = self._write_job
        if QMessageBox.question(
            self,
            "确认写入存储卡",
            f"编码与离线校验已完成，即将写入存储卡 {root}。\n\n"
            "本次提交将按以下顺序执行：\n"
            "1. 读取目标卡当前编录，分配最终片段编号并先命名与放置媒体文件；\n"
            "2. 备份现有两份编录并更新编录。\n\n"
            "写入期间请勿拔卡或关闭程序；若过程被中断，不会自动回滚，且可能残留临时文件。确认继续写入？",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        ) != QMessageBox.Yes:
            return

        self._write_job = None
        self._prepare_generation += 1
        gen = self._prepare_generation
        self.writing = True
        self._set_busy(True)
        self._hide_inline_banner()
        self._job_status_pill.setText("写入中…")
        _set_widget_severity(self._job_status_pill, "info")
        self._job_status_pill.adjustSize()
        self._clip_label.setText("正在读取当前编录并分配…")
        self._files_list.clear()
        self._clear_catalog_report_state()
        self._issues_edit.setPlainText("正在向目标存储卡放置媒体并更新编录，请勿拔卡…")
        self.status_message.emit(f"正在向 {root} 放置媒体并更新编录…")
        backend_mod = self._get_backend()
        self._runner.submit_op(
            generation=gen,
            token=root,
            fn=lambda: backend_mod.commit_transfer(job, digest, root, volume),
            is_stale=lambda g=gen: g != self._prepare_generation,
            on_success=self._on_commit_result,
            on_error=self._on_commit_error,
            priority=1,
        )

    def _on_commit_result(self, gen: int, _token: Any, result: Any) -> None:
        if gen != self._prepare_generation:
            return
        self.writing = False
        self._clear_catalog_report_state()
        self._set_busy(False)
        self._files_list.clear()
        if not isinstance(result, dict):
            self._clip_label.setText("未确认")
            self._job_status_pill.setText("写入未确认")
            _set_widget_severity(self._job_status_pill, "error")
            self._job_status_pill.adjustSize()
            self._issues_edit.setPlainText(
                "后端 commit_transfer 未返回字典结果。\n"
                "可能已部分写入或残留临时文件；请先检查日志，勿重复提交。"
            )
            self.status_message.emit("写入未确认")
            return

        raw_status = result.get("status")
        ok = raw_status == "verified"
        stopped_before_publication = (
            raw_status == "stopped" and result.get("publication_started") is False
        )
        if ok:
            label = "写入并读回核对通过"
            severity = "ok"
        elif stopped_before_publication:
            label = "提交已停止"
            severity = "warn"
        else:
            label = "写入未确认"
            severity = "error"
        final_clip = _coerce_plain_text(result.get("clip"))
        raw_journal = result.get("journal")
        journal_text = _coerce_path_text(raw_journal)
        error_text = _coerce_plain_text(result.get("error"))
        if stopped_before_publication:
            clip_display = f"未公布（原拟 {final_clip}）" if final_clip else "未公布"
            self._clip_label.setText(clip_display)
            detail = [
                f"最终片段：{clip_display}",
                f"日志：{journal_text or '未创建'}",
                "阶段状态：未公布正式片段，未更新编录。",
            ]
        else:
            self._clip_label.setText(final_clip if final_clip else "未返回")
            detail = [
                f"最终片段：{final_clip}" if final_clip else "最终片段：未返回",
                f"日志：{journal_text or '未创建'}",
            ]
        report_error = ""
        if ok:
            committed_files = _extract_committed_files(result.get("committed_files"))
            for item in committed_files:
                self._files_list.addItem(item)
            catalog_backups = _extract_catalog_backups(result.get("catalog_backups"))
            if catalog_backups:
                detail.append("编录本地备份：")
                for rel_name, backup_path in catalog_backups:
                    detail.append(f"• {rel_name}：{backup_path}")
            report_error = _coerce_plain_text(result.get("catalog_report_error"))
            report_path = (
                None
                if report_error
                else _extract_catalog_report_path(
                    result.get("catalog_report"),
                    raw_journal=raw_journal,
                )
            )
            if report_error:
                detail.append(f"编录验证报告未保存（写卡已核对通过）：{report_error}")
                self._show_catalog_report_note(
                    f"可选编录验证报告未保存（写卡已核对通过）：{report_error}"
                )
            elif report_path:
                detail.append(f"编录验证报告：{report_path}")
                self._set_catalog_report_action(
                    report_path,
                    os.path.normpath(os.fspath(raw_journal)),
                )
        else:
            retained_stage = _coerce_path_text(result.get("retained_stage"))
            pending_claim = _coerce_path_text(result.get("pending_claim"))
            if retained_stage:
                detail.append(f"卡上可能留有私有暂存：{retained_stage}")
            if pending_claim:
                detail.append(f"未决写入记录（报告路径）：{pending_claim}")
        if error_text:
            detail.append(error_text)
        if stopped_before_publication:
            detail.append(
                "程序不会自动清理或定位任何路径，若此前已写入，卡上可能留有私有暂存。"
                "请先检查日志与上方报告的路径（如有），确认停止原因后再决定后续操作。"
            )
        elif not ok:
            detail.append("可能已部分写入或残留临时文件；请先检查日志，勿重复提交。")
        self._job_status_pill.setText(label)
        _set_widget_severity(self._job_status_pill, severity)
        self._job_status_pill.adjustSize()
        self._issues_edit.setPlainText("\n".join(detail))
        if ok and report_error:
            status_note = f"{label}（{final_clip}；编录验证报告未保存）" if final_clip else f"{label}（编录验证报告未保存）"
            self.status_message.emit(status_note)
        elif stopped_before_publication:
            self.status_message.emit(f"{label}（未公布正式片段，未更新编录）")
        else:
            self.status_message.emit(f"{label}（{final_clip}）" if (ok and final_clip) else label)

    def _on_commit_error(self, gen: int, token: Any, message: str) -> None:
        self._on_commit_result(gen, token, {"status": "stopped", "error": message})

    def _on_prepare_failed(self, gen: int, token: Any, error_message: str) -> None:
        if gen != self._prepare_generation:
            return
        self.writing = False
        self._clear_catalog_report_state()
        self._set_busy(False)
        prep_dest = token[1] if isinstance(token, tuple) and len(token) >= 2 else self._prepare_destination
        self._clip_label.setText("—")
        self._job_status_pill.setText("执行失败")
        _set_widget_severity(self._job_status_pill, "error")
        self._job_status_pill.adjustSize()
        detail = error_message
        if prep_dest == _DEST_CARD:
            detail = f"{error_message}\n（若在写卡暂存阶段中断，目标卡上可能残留临时文件。）"
        self._show_inline_banner("error", "转码准备与验证失败", detail, is_validation=False)
        self._issues_edit.setPlainText(detail)
        self.status_message.emit(f"转码准备失败：{error_message}")

    def _on_copy_job_dir(self) -> None:
        if not self._last_job_dir:
            return
        clipboard = QApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(self._last_job_dir)
            self.status_message.emit("已复制当前作业目录路径到剪贴板。")

    def _clear_catalog_report_action(self) -> None:
        self._catalog_report_path = ""
        self._catalog_report_journal_path = ""
        self._catalog_report_edit.clear()
        self._reveal_catalog_report_btn.setEnabled(False)
        self._catalog_report_row.setVisible(False)

    def _clear_catalog_report_state(self) -> None:
        self._clear_catalog_report_action()
        self._catalog_report_note.setText("")
        self._catalog_report_note.setVisible(False)

    def _set_catalog_report_action(self, report_path: str, journal_path: str) -> None:
        self._catalog_report_path = report_path
        self._catalog_report_journal_path = journal_path
        self._catalog_report_edit.setText(report_path)
        self._reveal_catalog_report_btn.setEnabled(not self._is_busy)
        self._catalog_report_row.setVisible(True)
        self._catalog_report_note.setText("")
        self._catalog_report_note.setVisible(False)

    def _show_catalog_report_note(self, message: str) -> None:
        self._catalog_report_note.setText(message)
        self._catalog_report_note.setVisible(bool(message))

    def _on_reveal_catalog_report(self) -> None:
        if self._is_busy:
            return
        valid_path = _extract_catalog_report_path(
            self._catalog_report_path,
            raw_journal=self._catalog_report_journal_path,
        )
        if valid_path is None:
            self._clear_catalog_report_action()
            note = "编录验证报告路径无效，已取消定位。"
            self._show_catalog_report_note(note)
            self.status_message.emit(note)
            return
        report_file = Path(valid_path)
        drive_issue = _check_local_report_drive(report_file)
        if drive_issue is not None:
            self._clear_catalog_report_action()
            self._show_catalog_report_note(drive_issue)
            self.status_message.emit(drive_issue)
            return
        try:
            validated_parent = _paths.real_root(report_file.parent)
        except FileNotFoundError:
            self._catalog_report_path = ""
            self._catalog_report_journal_path = ""
            self._reveal_catalog_report_btn.setEnabled(False)
            note = "未找到本地编录验证报告文件，可能已被移动或删除。"
            self._show_catalog_report_note(note)
            self.status_message.emit(note)
            return
        except (OSError, ValueError):
            self._clear_catalog_report_action()
            note = "编录验证报告所在目录不是受支持的常规本地目录，已拒绝定位。"
            self._show_catalog_report_note(note)
            self.status_message.emit(note)
            return
        validated_file = validated_parent / report_file.name
        try:
            info = validated_file.lstat()
        except OSError:
            self._catalog_report_path = ""
            self._catalog_report_journal_path = ""
            self._reveal_catalog_report_btn.setEnabled(False)
            note = "未找到本地编录验证报告文件，可能已被移动或删除。"
            self._show_catalog_report_note(note)
            self.status_message.emit(note)
            return
        if not stat.S_ISREG(info.st_mode) or bool(getattr(info, "st_file_attributes", 0) & 0x400):
            self._clear_catalog_report_action()
            note = "编录验证报告不是常规本地文件，已拒绝定位。"
            self._show_catalog_report_note(note)
            self.status_message.emit(note)
            return
        try:
            _reveal_local_report_file(validated_file)
        except Exception as exc:
            msg = _coerce_plain_text(str(exc)) or exc.__class__.__name__
            note = f"无法在资源管理器中定位编录验证报告：{msg}"
            self._show_catalog_report_note(note)
            self.status_message.emit(note)
            return
        self._catalog_report_note.setText("")
        self._catalog_report_note.setVisible(False)
        self.status_message.emit(f"已在资源管理器中定位编录验证报告：{validated_file.name}")

    def _show_inline_banner(
        self,
        severity: str,
        title: str,
        body: str,
        *,
        is_validation: bool = False,
    ) -> None:
        self._showing_validation_banner = is_validation
        _set_widget_severity(self._inline_banner, severity)
        self._inline_banner_title.setText(title)
        self._inline_banner_body.setText(body)
        self._inline_banner.setVisible(True)

    def _hide_inline_banner(self) -> None:
        self._showing_validation_banner = False
        self._inline_banner.setVisible(False)
        self._inline_banner_title.setText("")
        self._inline_banner_body.setText("")
