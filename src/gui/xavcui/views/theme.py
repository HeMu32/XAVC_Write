from __future__ import annotations

import ctypes
import os
import re
from pathlib import Path
from typing import Iterable, Optional

from PyQt5.QtCore import QStandardPaths, Qt
from PyQt5.QtWidgets import QFileDialog, QLabel, QToolButton, QWidget

_DIM_RE = re.compile(r"(\d+)\s*[xX×]\s*(\d+)")
_FRAC_RE = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*/\s*(\d+(?:\.\d+)?)\s*$")
_NUM_RE = re.compile(r"(\d+(?:\.\d+)?)")


def settings_file_path() -> Path:
    """Return local-appdata path for UI settings. Never writes to external volumes."""
    base = os.environ.get("LOCALAPPDATA")
    if not base:
        base = QStandardPaths.writableLocation(QStandardPaths.AppLocalDataLocation)
    if not base:
        base = str(Path.home() / ".xavc_writer")
    return Path(base) / "XAVCWriter" / "ui_settings.ini"


def list_logical_drive_roots() -> list[str]:
    """Enumerate Windows logical drive letters via kernel bitmask without touching media."""
    if os.name != "nt":
        return []
    try:
        mask = int(ctypes.windll.kernel32.GetLogicalDrives())
    except Exception:
        return []
    roots: list[str] = []
    for index in range(26):
        if mask & (1 << index):
            letter = chr(ord("A") + index)
            roots.append(f"{letter}:\\")
    return roots


def _harden_readonly_dialog(dialog: QFileDialog) -> None:
    """Disable folder creation controls in read-only Qt file/folder dialogs."""
    dialog.setAcceptMode(QFileDialog.AcceptOpen)
    dialog.setOption(QFileDialog.ReadOnly, True)
    dialog.setOption(QFileDialog.DontUseNativeDialog, True)
    new_folder_btn = dialog.findChild(QToolButton, "newFolderButton")
    if new_folder_btn is not None:
        new_folder_btn.setEnabled(False)
        new_folder_btn.setVisible(False)


def open_readonly_directory_dialog(
    parent: Optional[QWidget],
    title: str,
    start_dir: str = "",
) -> str:
    """Open a read-only folder picker that disallows creating folders."""
    dialog = QFileDialog(parent, title)
    dialog.setFileMode(QFileDialog.Directory)
    dialog.setOption(QFileDialog.ShowDirsOnly, True)
    _harden_readonly_dialog(dialog)
    if start_dir:
        dialog.setDirectory(start_dir)
    else:
        home = QStandardPaths.writableLocation(QStandardPaths.HomeLocation)
        if home:
            dialog.setDirectory(home)
    if dialog.exec_() == QFileDialog.Accepted:
        selected = dialog.selectedFiles()
        if selected:
            return selected[0]
    return ""


def open_readonly_file_dialog(
    parent: Optional[QWidget],
    title: str,
    name_filter: str,
    start_dir: str = "",
) -> str:
    """Open a read-only existing-file picker that disallows creating files/folders."""
    dialog = QFileDialog(parent, title)
    dialog.setFileMode(QFileDialog.ExistingFile)
    dialog.setNameFilter(name_filter)
    _harden_readonly_dialog(dialog)
    if start_dir:
        dialog.setDirectory(start_dir)
    else:
        home = QStandardPaths.writableLocation(QStandardPaths.HomeLocation)
        if home:
            dialog.setDirectory(home)
    if dialog.exec_() == QFileDialog.Accepted:
        selected = dialog.selectedFiles()
        if selected:
            return selected[0]
    return ""


def make_plain_label(
    text: str = "",
    *,
    word_wrap: bool = False,
    selectable: bool = False,
    object_name: str = "",
    parent: Optional[QWidget] = None,
) -> QLabel:
    """Create a QLabel strictly locked to Qt.PlainText so untrusted data is never rendered as HTML."""
    label = QLabel(parent)
    label.setTextFormat(Qt.PlainText)
    label.setText(text)
    label.setWordWrap(word_wrap)
    if selectable:
        label.setTextInteractionFlags(Qt.TextSelectableByMouse | Qt.TextSelectableByKeyboard)
    if object_name:
        label.setObjectName(object_name)
    return label


def safe_tooltip_text(text: str) -> str:
    """Return text for QToolTip only when guaranteed not to be parsed as rich text/HTML."""
    if not text:
        return ""
    if "<" in text or Qt.mightBeRichText(text):
        return ""
    return text


def format_size(
    size: Optional[int],
    *,
    present: bool = True,
    captured: bool = False,
) -> str:
    if size is not None and size >= 0:
        units = ("B", "KB", "MB", "GB", "TB")
        value = float(size)
        unit_idx = 0
        while value >= 1024.0 and unit_idx < len(units) - 1:
            value /= 1024.0
            unit_idx += 1
        if unit_idx == 0:
            return f"{int(value)} B"
        if value >= 100:
            return f"{value:.1f} {units[unit_idx]}"
        return f"{value:.2f} {units[unit_idx]}"
    if not present:
        return "未复制" if captured else "缺文件"
    return "—"


def format_db_mbps(db_mbps: Optional[int]) -> str:
    if db_mbps is None:
        return "DB 未记录"
    return f"{db_mbps} Mbps"


def format_header_kbps(
    header_kbps: Optional[int],
    *,
    present: bool = True,
    captured: bool = False,
    inspect_state: str = "done",
    detailed: bool = False,
) -> str:
    if header_kbps is not None:
        mbps = header_kbps / 1000.0
        if detailed:
            if header_kbps >= 1000:
                return f"{mbps:.2f} Mbps ({header_kbps} kbps)"
            return f"{header_kbps} kbps"
        if header_kbps >= 1000:
            if header_kbps % 1000 == 0:
                return f"{header_kbps // 1000} Mbps"
            return f"{mbps:.1f} Mbps"
        return f"{header_kbps} kbps"
    if not present:
        return "未复制" if captured else "缺文件"
    if inspect_state == "loading":
        return "检查中…"
    if inspect_state == "done":
        return "不可用"
    if inspect_state == "error":
        return "探测失败"
    return "未探测"


def format_actual_bps(
    actual_bps: Optional[int],
    *,
    present: bool,
    captured: bool,
    inspect_state: str,
) -> str:
    if actual_bps is not None:
        mbps = actual_bps / 1_000_000.0
        if mbps >= 100.0:
            return f"{mbps:.1f} Mbps"
        return f"{mbps:.2f} Mbps"
    if not present:
        return "未复制" if captured else "缺文件"
    if inspect_state == "loading":
        return "检查中…"
    if inspect_state == "done":
        return "不可用"
    if inspect_state == "error":
        return "探测失败"
    return "未探测"


def parse_dimensions_sort_key(dimensions: str) -> tuple[int, int, int]:
    if not dimensions:
        return (-1, -1, -1)
    match = _DIM_RE.search(dimensions)
    if not match:
        return (-1, -1, -1)
    w = int(match.group(1))
    h = int(match.group(2))
    return (w * h, w, h)


def parse_fps_sort_key(fps: str) -> float:
    if not fps:
        return -1.0
    frac = _FRAC_RE.match(fps)
    if frac:
        num = float(frac.group(1))
        den = float(frac.group(2))
        return num / den if den > 0 else -1.0
    num = _NUM_RE.search(fps)
    if num:
        try:
            return float(num.group(1))
        except ValueError:
            return -1.0
    return -1.0


def format_audio_inline(audio: str) -> str:
    """Keep per-stream audio descriptions intact without collapsing dual-mono into stereo."""
    if not audio:
        return "—"
    parts = [part.strip() for part in audio.replace("\r\n", "\n").split("\n") if part.strip()]
    return " | ".join(parts) if parts else "—"


def format_audio_lines(audio: str) -> list[str]:
    if not audio:
        return []
    return [part.strip() for part in audio.replace("\r\n", "\n").split("\n") if part.strip()]


def format_card_layout(layout: str) -> str:
    raw = (layout or "").strip()
    if not raw:
        return "未识别"
    norm = raw.replace("\\", "/").lower()
    mapping = {
        "sd": "SD（PRIVATE/M4ROOT）",
        "sd_xavcs": "SD（PRIVATE/M4ROOT）",
        "private/m4root": "SD（PRIVATE/M4ROOT）",
        "cfexpress": "CFexpress（M4ROOT）",
        "cfexpress_a": "CFexpress（M4ROOT）",
        "cfe": "CFexpress（M4ROOT）",
        "m4root": "CFexpress（M4ROOT）",
        "m4root + private/m4root": "双布局冲突（M4ROOT + PRIVATE/M4ROOT）",
        "private/m4root + m4root": "双布局冲突（PRIVATE/M4ROOT + M4ROOT）",
        "dual_conflict": "双布局冲突",
        "unknown": "未知布局",
        "uninitialized": "未初始化",
    }
    return mapping.get(norm, raw)


def format_card_state(state: str) -> tuple[str, str, str]:
    """Return (concise_pill_label, severity, explanatory_hint) where severity is ok|warn|error|info."""
    raw = (state or "").strip()
    if not raw:
        return ("未扫描", "info", "请选择目录后点击「扫描」")
    lower = raw.lower()
    mapping = {
        "healthy": ("编录一致", "ok", "目录与两份编录一致（只读）"),
        "ok": ("编录一致", "ok", "目录与两份编录一致（只读）"),
        "healthy_empty": ("健康空库", "ok", "零电影记录的健康空库（只读）"),
        "empty": ("健康空库", "ok", "零电影记录的健康空库（只读）"),
        "uninitialized": ("未初始化", "warn", "需在相机完成 XAVC 初始化或录一段以建立编录"),
        "partial": ("半初始化", "warn", "编录不完整，仅支持只读浏览"),
        "half_initialized": ("半初始化", "warn", "编录不完整，仅支持只读浏览"),
        "conflicting_layouts": ("双布局冲突", "error", "检测到冲突的媒体根目录，仅支持只读浏览"),
        "dual_conflict": ("双布局冲突", "error", "检测到冲突的媒体根目录，仅支持只读浏览"),
        "inconsistent": ("编录不一致", "warn", "编录与媒体存在差异，勿由本工具修复"),
        "damaged": ("编录受损", "error", "编录受损或未知，仅支持只读浏览"),
        "corrupt": ("编录受损", "error", "编录受损或未知，仅支持只读浏览"),
        "unknown": ("未知状态", "warn", "未知结构，仅支持只读浏览"),
        "error": ("扫描异常", "error", "扫描过程出现错误"),
    }
    if lower in mapping:
        return mapping[lower]
    if any(tok in raw for tok in ("损坏", "冲突", "失败", "错误", "异常")):
        return (raw, "error", raw)
    if any(tok in raw for tok in ("不一致", "未初始化", "缺失", "警告", "未知", "半")):
        return (raw, "warn", raw)
    if any(tok in raw for tok in ("健康", "一致", "正常")):
        return (raw, "ok", raw)
    return (raw, "info", raw)


def format_issues_block(issues: Iterable[str]) -> str:
    cleaned = [str(item).strip() for item in issues if str(item).strip()]
    if not cleaned:
        return ""
    return "\n".join(f"• {item}" for item in cleaned)


def build_app_stylesheet() -> str:
    """Compact, crisp, DPI-respecting Windows light workbench QSS (no fixed px font sizes)."""
    return """
QMainWindow {
    background-color: #F4F6F9;
}

QTabWidget::pane {
    border: 1px solid #D5DCE4;
    background-color: #FFFFFF;
    border-radius: 6px;
    top: -1px;
}

QTabBar::tab {
    background-color: #E9EEF4;
    color: #334155;
    border: 1px solid #D5DCE4;
    border-bottom: none;
    border-top-left-radius: 6px;
    border-top-right-radius: 6px;
    padding: 6px 15px;
    margin-right: 4px;
    font-weight: 500;
}

QTabBar::tab:selected {
    background-color: #FFFFFF;
    color: #0F172A;
    font-weight: 600;
    border-bottom: 1px solid #FFFFFF;
}

QTabBar::tab:hover:!selected {
    background-color: #DFE7F0;
}

QFrame#SurfaceCard, QGroupBox#SurfaceCard {
    background-color: #F8FAFC;
    border: 1px solid #DCE3EC;
    border-radius: 6px;
}

QFrame#PanelCard {
    background-color: #FFFFFF;
    border: 1px solid #DCE3EC;
    border-radius: 6px;
}

QFrame#ThinDivider {
    background-color: #E2E8F0;
    max-height: 1px;
}

QFrame#BannerBox[severity="ok"] {
    background-color: #ECFDF3;
    border: 1px solid #A6DFBF;
    border-radius: 6px;
}

QFrame#BannerBox[severity="warn"] {
    background-color: #FFF8EB;
    border: 1px solid #F2CC8F;
    border-radius: 6px;
}

QFrame#BannerBox[severity="error"] {
    background-color: #FEF2F2;
    border: 1px solid #F3B4B4;
    border-radius: 6px;
}

QFrame#BannerBox[severity="info"] {
    background-color: #F1F5F9;
    border: 1px solid #CBD5E1;
    border-radius: 6px;
}

QLabel#StatusPill {
    border-radius: 4px;
    padding: 2px 8px;
    font-weight: 600;
}

QLabel#StatusPill[severity="ok"] {
    background-color: #DCFCE7;
    color: #166534;
    border: 1px solid #BBF7D0;
}

QLabel#StatusPill[severity="warn"] {
    background-color: #FEF3C7;
    color: #92400E;
    border: 1px solid #FDE68A;
}

QLabel#StatusPill[severity="error"] {
    background-color: #FEE2E2;
    color: #991B1B;
    border: 1px solid #FECACA;
}

QLabel#StatusPill[severity="info"] {
    background-color: #E2E8F0;
    color: #334155;
    border: 1px solid #CBD5E1;
}

QLabel#SectionTitle {
    color: #0F172A;
    font-weight: 600;
}

QLabel#MutedText {
    color: #526072;
}

QLabel#BannerTitle {
    font-weight: 600;
    color: #1E293B;
}

QLabel#SafetyPill {
    background-color: #FEF3C7;
    color: #92400E;
    border: 1px solid #F59E0B;
    border-radius: 4px;
    padding: 2px 8px;
    font-weight: 600;
}

QPushButton {
    background-color: #FFFFFF;
    color: #1E293B;
    border: 1px solid #C6D0DC;
    border-radius: 5px;
    padding: 5px 12px;
}

QPushButton#CompactButton {
    padding: 3px 9px;
}

QPushButton:hover:enabled {
    background-color: #F1F5F9;
    border-color: #94A3B8;
}

QPushButton:pressed:enabled {
    background-color: #E2E8F0;
}

QPushButton:disabled {
    background-color: #F1F5F9;
    color: #94A3B8;
    border-color: #DCE3EC;
}

QPushButton#PrimaryButton {
    background-color: #0067C0;
    color: #FFFFFF;
    border: 1px solid #005AA8;
    font-weight: 600;
}

QPushButton#PrimaryButton:hover:enabled {
    background-color: #005AA8;
}

QPushButton#PrimaryButton:pressed:enabled {
    background-color: #004C8F;
}

QPushButton#PrimaryButton:disabled {
    background-color: #93C5FD;
    border-color: #93C5FD;
    color: #F8FAFC;
}

QPushButton#DisabledWriteButton {
    background-color: #F1F5F9;
    color: #64748B;
    border: 1px solid #CBD5E1;
}

QLineEdit, QComboBox {
    background-color: #FFFFFF;
    color: #0F172A;
    border: 1px solid #C6D0DC;
    border-radius: 5px;
    padding: 4px 8px;
}

QLineEdit:focus, QComboBox:focus {
    border-color: #0067C0;
}

QLineEdit:read-only {
    background-color: #F8FAFC;
    color: #334155;
}

QLineEdit:disabled, QComboBox:disabled {
    background-color: #F1F5F9;
    color: #94A3B8;
}

QTableView {
    background-color: #FFFFFF;
    alternate-background-color: #F8FAFC;
    color: #0F172A;
    border: 1px solid #D5DCE4;
    border-radius: 6px;
    gridline-color: #E8EEF4;
    selection-background-color: #DBEAFE;
    selection-color: #0F172A;
    outline: 0;
}

QTableView::item {
    padding: 3px 6px;
}

QHeaderView::section {
    background-color: #F1F5F9;
    color: #334155;
    border: none;
    border-right: 1px solid #DCE3EC;
    border-bottom: 1px solid #CBD5E1;
    padding: 5px 7px;
    font-weight: 600;
}

QHeaderView::section:hover {
    background-color: #E5ECF4;
}

QPlainTextEdit, QListWidget {
    background-color: #FFFFFF;
    color: #0F172A;
    border: 1px solid #D5DCE4;
    border-radius: 5px;
}

QProgressBar {
    border: 1px solid #CBD5E1;
    border-radius: 4px;
    background-color: #EEF2F6;
    text-align: center;
}

QProgressBar::chunk {
    background-color: #0067C0;
    border-radius: 3px;
}

QStatusBar {
    background-color: #EEF2F6;
    border-top: 1px solid #D5DCE4;
    color: #334155;
}

QSplitter::handle {
    background-color: #E2E8F0;
    width: 3px;
}

QSplitter::handle:hover {
    background-color: #94A3B8;
}
"""
