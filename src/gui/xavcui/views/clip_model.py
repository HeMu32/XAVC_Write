from __future__ import annotations

import re
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any, Optional

from PyQt5.QtCore import (
    QAbstractTableModel,
    QModelIndex,
    QRectF,
    QSize,
    QSortFilterProxyModel,
    Qt,
)
from PyQt5.QtGui import QBrush, QColor, QFont, QImage, QPainter, QPen, QPixmap

from .theme import (
    format_actual_bps,
    format_audio_inline,
    format_db_mbps,
    format_header_kbps,
    format_size,
    parse_dimensions_sort_key,
    parse_fps_sort_key,
    safe_tooltip_text,
)

COL_THUMB = 0
COL_NAME = 1
COL_FORMAT = 2
COL_SIZE = 3
COL_DIMENSIONS = 4
COL_FPS = 5
COL_DB_MBPS = 6
COL_HEADER_KBPS = 7
COL_ACTUAL_BPS = 8
COL_AUDIO = 9
COL_STATUS = 10

COLUMN_HEADERS: tuple[str, ...] = (
    "缩略图",
    "名称",
    "格式",
    "大小",
    "分辨率",
    "帧率",
    "DB 声明",
    "文件头声明",
    "实际码率",
    "音频",
    "状态",
)

COLUMN_HEADER_TOOLTIPS: tuple[str, ...] = (
    "编录引用缩略图（缺失或快照未复制时显示稳定占位）",
    "片段文件名",
    "编录或容器报告的视频格式",
    "文件大小（快照模式下显示快照清单记录的大小）",
    "视频分辨率（仅本地可读媒体可探测）",
    "视频帧率",
    "数据库记录声明的视频码率（空属性显示 DB 未记录）",
    "文件头 PROF/VPRF 声明码率（与 DB 声明分开显示）",
    "ffprobe 主视频流实际码率（绝不以容器总码率代替）",
    "音频流格式（逐流显示，不合并双单声道）",
    "片段状态（区分仅快照未复制与实际缺文件）",
)

DEFAULT_COLUMN_WIDTHS: tuple[int, ...] = (
    78,   # 缩略图
    98,   # 名称
    118,  # 格式
    74,   # 大小
    76,   # 分辨率
    58,   # 帧率
    78,   # DB 声明
    78,   # 文件头声明
    78,   # 实际码率
    104,  # 音频
    94,   # 状态
)

MIN_COLUMN_WIDTHS: tuple[int, ...] = (
    74,   # 缩略图
    76,   # 名称
    82,   # 格式
    64,   # 大小
    62,   # 分辨率
    50,   # 帧率
    68,   # DB 声明
    68,   # 文件头声明
    68,   # 实际码率
    76,   # 音频
    74,   # 状态
)

SORT_ROLE = Qt.UserRole + 1
KEY_ROLE = Qt.UserRole + 2

THUMB_LOGICAL_W = 68
THUMB_LOGICAL_H = 38
MAX_THUMB_CACHE = 128

_NATURAL_RE = re.compile(r"(\d+)")
_UNAVAILABLE_THUMB_ISSUES = frozenset(
    {
        "referenced thumbnail absent",
        "unsafe thumbnail",
        "conflicting thumbnail references",
    }
)


def _natural_key(text: str) -> tuple[Any, ...]:
    parts = _NATURAL_RE.split((text or "").lower())
    out: list[Any] = []
    for part in parts:
        if part.isdigit():
            out.append((0, int(part)))
        else:
            out.append((1, part))
    return tuple(out)


def _as_optional_int(value: Any) -> Optional[int]:
    if value is None or isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _as_str_list(value: Any) -> list[str]:
    if not value:
        return []
    if isinstance(value, str):
        return [value] if value.strip() else []
    out: list[str] = []
    for item in value:
        text = str(item).strip()
        if text:
            out.append(text)
    return out


def render_letterboxed_pixmap(
    image: QImage,
    logical_w: int,
    logical_h: int,
    dpr: float,
) -> QPixmap:
    """Render QImage onto a DPR-aware 16:9 letterboxed QPixmap preserving aspect ratio."""
    scale = max(1.0, float(dpr))
    phys_w = max(1, int(round(logical_w * scale)))
    phys_h = max(1, int(round(logical_h * scale)))

    pixmap = QPixmap(phys_w, phys_h)
    pixmap.fill(QColor("#0F172A"))
    if not image.isNull():
        scaled = image.scaled(
            phys_w,
            phys_h,
            Qt.KeepAspectRatio,
            Qt.SmoothTransformation,
        )
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.SmoothPixmapTransform, True)
        x = (phys_w - scaled.width()) // 2
        y = (phys_h - scaled.height()) // 2
        painter.drawImage(x, y, scaled)
        painter.end()
    pixmap.setDevicePixelRatio(scale)
    return pixmap


def render_placeholder_pixmap(
    logical_w: int,
    logical_h: int,
    dpr: float,
    label: str,
    *,
    tone: str = "neutral",
) -> QPixmap:
    """Render a crisp DPI-scaled placeholder frame (tone: neutral|snapshot|error)."""
    scale = max(1.0, float(dpr))
    phys_w = max(1, int(round(logical_w * scale)))
    phys_h = max(1, int(round(logical_h * scale)))

    pixmap = QPixmap(phys_w, phys_h)
    pixmap.setDevicePixelRatio(scale)
    if tone == "error":
        bg = QColor("#FEF2F2")
        border = QColor("#F3B4B4")
        fg = QColor("#991B1B")
    elif tone == "snapshot":
        bg = QColor("#F1F5F9")
        border = QColor("#CBD5E1")
        fg = QColor("#475569")
    else:
        bg = QColor("#EEF2F6")
        border = QColor("#CBD5E1")
        fg = QColor("#64748B")
    pixmap.fill(bg)

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing, True)
    pen = QPen(border)
    pen.setWidthF(1.0)
    painter.setPen(pen)
    painter.drawRoundedRect(QRectF(0.5, 0.5, logical_w - 1.0, logical_h - 1.0), 3.0, 3.0)

    font = QFont()
    font.setPointSizeF(7.2 if logical_w <= 90 else 8.5)
    painter.setFont(font)
    painter.setPen(fg)
    painter.drawText(QRectF(2.0, 2.0, logical_w - 4.0, logical_h - 4.0), Qt.AlignCenter, label)
    painter.end()
    return pixmap


@dataclass
class ClipRecord:
    key: str
    raw: dict[str, Any]
    inspect_state: str = "idle"  # idle | loading | done | error
    inspect_error: str = ""
    thumb_state: str = "idle"  # idle | loading | loaded | missing | snapshot | error
    merged_issues: list[str] = field(default_factory=list)

    @property
    def name(self) -> str:
        return str(self.raw.get("name") or "")

    @property
    def path(self) -> str:
        return str(self.raw.get("path") or "")

    @property
    def present(self) -> bool:
        return bool(self.raw.get("present", False))

    @property
    def captured(self) -> bool:
        return bool(self.raw.get("captured", False))

    @property
    def is_snapshot_only(self) -> bool:
        """Recorded in snapshot manifest, but media file was not copied locally."""
        return (not self.present) and self.captured

    @property
    def is_truly_missing(self) -> bool:
        """Not physically readable here AND not present in snapshot manifest (e.g. XML-only missing)."""
        return (not self.present) and (not self.captured)

    @property
    def size(self) -> Optional[int]:
        return _as_optional_int(self.raw.get("size"))

    @property
    def format(self) -> str:
        return str(self.raw.get("format") or "")

    @property
    def dimensions(self) -> str:
        return str(self.raw.get("dimensions") or "")

    @property
    def fps(self) -> str:
        return str(self.raw.get("fps") or "")

    @property
    def audio(self) -> str:
        return str(self.raw.get("audio") or "")

    @property
    def db_mbps(self) -> Optional[int]:
        return _as_optional_int(self.raw.get("db_mbps"))

    @property
    def header_kbps(self) -> Optional[int]:
        return _as_optional_int(self.raw.get("header_kbps"))

    @property
    def actual_bps(self) -> Optional[int]:
        return _as_optional_int(self.raw.get("actual_bps"))

    @property
    def thumbnail(self) -> Optional[str]:
        val = self.raw.get("thumbnail")
        if val is None:
            return None
        text = str(val).strip()
        return text or None

    @property
    def issues(self) -> list[str]:
        return list(self.merged_issues)

    def status_summary(self) -> tuple[str, int, str]:
        """Return (display_text, severity_rank, tone) cleanly separating snapshot-only from missing."""
        if self.is_truly_missing:
            if self.merged_issues:
                return (f"缺文件 ({len(self.merged_issues)})", 3, "error")
            return ("缺文件", 3, "error")
        if self.is_snapshot_only:
            if self.merged_issues:
                return (f"仅快照·提示({len(self.merged_issues)})", 2, "warn")
            return ("仅快照", 1, "info")
        if self.merged_issues:
            return (f"有提示 ({len(self.merged_issues)})", 2, "warn")
        return ("正常", 0, "ok")


class ClipTableModel(QAbstractTableModel):
    """View-only table model for scanned card clips with bounded LRU thumbnail cache."""

    def __init__(self, parent=None, *, max_thumb_cache: int = MAX_THUMB_CACHE) -> None:
        super().__init__(parent)
        self._records: list[ClipRecord] = []
        self._key_to_row: dict[str, int] = {}
        self._saved_capture: bool = False
        self._max_thumb_cache = max(16, max_thumb_cache)
        self._thumb_images: OrderedDict[str, QImage] = OrderedDict()
        self._thumb_pixmaps: dict[str, QPixmap] = {}
        self._dpr: float = 1.0
        self._placeholders: dict[str, QPixmap] = {}
        self._rebuild_placeholders()

    def _rebuild_placeholders(self) -> None:
        self._placeholders = {
            "missing": render_placeholder_pixmap(
                THUMB_LOGICAL_W, THUMB_LOGICAL_H, self._dpr, "无缩略图", tone="neutral"
            ),
            "snapshot": render_placeholder_pixmap(
                THUMB_LOGICAL_W, THUMB_LOGICAL_H, self._dpr, "快照无图", tone="snapshot"
            ),
            "loading": render_placeholder_pixmap(
                THUMB_LOGICAL_W, THUMB_LOGICAL_H, self._dpr, "载入中…", tone="neutral"
            ),
            "idle": render_placeholder_pixmap(
                THUMB_LOGICAL_W, THUMB_LOGICAL_H, self._dpr, "无预览", tone="neutral"
            ),
            "absent": render_placeholder_pixmap(
                THUMB_LOGICAL_W, THUMB_LOGICAL_H, self._dpr, "缺文件", tone="error"
            ),
        }

    @property
    def is_saved_capture(self) -> bool:
        return self._saved_capture

    def set_device_pixel_ratio(self, dpr: float) -> None:
        clamped = max(1.0, float(dpr))
        if abs(clamped - self._dpr) < 0.01:
            return
        self._dpr = clamped
        self._thumb_pixmaps.clear()
        self._rebuild_placeholders()
        if self._records:
            top = self.index(0, COL_THUMB)
            bottom = self.index(len(self._records) - 1, COL_THUMB)
            self.dataChanged.emit(top, bottom, [Qt.DecorationRole])

    def set_rows(self, rows: list[dict[str, Any]], *, saved_capture: bool = False) -> None:
        self.beginResetModel()
        self._records = []
        self._key_to_row = {}
        self._saved_capture = bool(saved_capture)
        self._thumb_images.clear()
        self._thumb_pixmaps.clear()

        for idx, row in enumerate(rows):
            copied = dict(row)
            key = str(copied.get("key") or copied.get("path") or f"row-{idx}")
            if key in self._key_to_row:
                key = f"{key}#{idx}"
            copied["key"] = key
            issues = _as_str_list(copied.get("issues"))
            thumb_ref = copied.get("thumbnail")
            has_thumb_ref = bool(thumb_ref and str(thumb_ref).strip())
            present = bool(copied.get("present", False))
            thumb_unavailable = any(item.lower() in _UNAVAILABLE_THUMB_ISSUES for item in issues)

            if not has_thumb_ref or thumb_unavailable:
                thumb_state = "missing"
            elif self._saved_capture and not present:
                # Saved snapshots never copy JPEG thumbnails; show stable placeholder and skip backend.
                thumb_state = "snapshot"
            else:
                thumb_state = "idle"

            rec = ClipRecord(
                key=key,
                raw=copied,
                inspect_state="idle" if present else "done",
                thumb_state=thumb_state,
                merged_issues=issues,
            )
            self._key_to_row[key] = len(self._records)
            self._records.append(rec)
        self.endResetModel()

    def clear(self) -> None:
        self.set_rows([], saved_capture=False)

    def record_at(self, row: int) -> Optional[ClipRecord]:
        if 0 <= row < len(self._records):
            return self._records[row]
        return None

    def record_by_key(self, key: str) -> Optional[ClipRecord]:
        row = self._key_to_row.get(key)
        if row is None:
            return None
        return self._records[row]

    def row_index_for_key(self, key: str) -> Optional[int]:
        return self._key_to_row.get(key)

    def thumbnail_image(self, key: str) -> Optional[QImage]:
        img = self._thumb_images.get(key)
        if img is not None:
            self._thumb_images.move_to_end(key)
        return img

    def counts_summary(self) -> tuple[int, int, int, int]:
        """Return (total, truly_missing, snapshot_only, with_issues)."""
        total = len(self._records)
        truly_missing = sum(1 for r in self._records if r.is_truly_missing)
        snapshot_only = sum(1 for r in self._records if r.is_snapshot_only)
        with_issues = sum(1 for r in self._records if r.merged_issues)
        return (total, truly_missing, snapshot_only, with_issues)

    def mark_inspect_loading(self, key: str) -> None:
        row = self._key_to_row.get(key)
        if row is None:
            return
        rec = self._records[row]
        rec.inspect_state = "loading"
        self._emit_row_changed(row, COL_DIMENSIONS, COL_ACTUAL_BPS)

    def mark_inspect_error(self, key: str, message: str) -> None:
        row = self._key_to_row.get(key)
        if row is None:
            return
        rec = self._records[row]
        rec.inspect_state = "error"
        rec.inspect_error = message
        self._emit_row_changed(row, COL_DIMENSIONS, COL_STATUS)

    def apply_inspect_patch(self, key: str, patch: dict[str, Any]) -> bool:
        row = self._key_to_row.get(key)
        if row is None:
            return False
        rec = self._records[row]
        if isinstance(patch, dict):
            for str_field in ("format", "dimensions", "fps", "audio"):
                if str_field in patch and patch[str_field] is not None:
                    val = str(patch[str_field])
                    if val or str_field not in rec.raw:
                        rec.raw[str_field] = val
            for int_field in ("actual_bps", "header_kbps"):
                if int_field in patch:
                    rec.raw[int_field] = _as_optional_int(patch[int_field])
            if "issues" in patch:
                for item in _as_str_list(patch.get("issues")):
                    if item not in rec.merged_issues:
                        rec.merged_issues.append(item)
        rec.inspect_state = "done"
        rec.inspect_error = ""
        self._emit_row_changed(row, COL_FORMAT, COL_STATUS)
        return True

    def mark_thumb_loading(self, key: str) -> None:
        row = self._key_to_row.get(key)
        if row is None:
            return
        rec = self._records[row]
        rec.thumb_state = "loading"
        self._emit_row_changed(row, COL_THUMB, COL_THUMB)

    def set_thumbnail_image(self, key: str, image: Optional[QImage]) -> None:
        row = self._key_to_row.get(key)
        if row is None:
            return
        rec = self._records[row]
        if image is None or image.isNull():
            rec.thumb_state = "snapshot" if (self._saved_capture and not rec.present) else "missing"
            self._thumb_images.pop(key, None)
            self._thumb_pixmaps.pop(key, None)
        else:
            rec.thumb_state = "loaded"
            self._thumb_images[key] = image
            self._thumb_images.move_to_end(key)
            self._thumb_pixmaps.pop(key, None)
            self._evict_overflow_thumbnails()
        self._emit_row_changed(row, COL_THUMB, COL_THUMB)

    def mark_thumb_error(self, key: str) -> None:
        row = self._key_to_row.get(key)
        if row is None:
            return
        rec = self._records[row]
        rec.thumb_state = "missing"
        self._emit_row_changed(row, COL_THUMB, COL_THUMB)

    def _evict_overflow_thumbnails(self) -> None:
        while len(self._thumb_images) > self._max_thumb_cache:
            evicted_key, _ = self._thumb_images.popitem(last=False)
            self._thumb_pixmaps.pop(evicted_key, None)
            evicted_row = self._key_to_row.get(evicted_key)
            if evicted_row is not None:
                rec = self._records[evicted_row]
                if rec.thumb_state == "loaded" and rec.thumbnail and (rec.present or not self._saved_capture):
                    rec.thumb_state = "idle"

    def _emit_row_changed(self, row: int, col_start: int, col_end: int) -> None:
        left = self.index(row, col_start)
        right = self.index(row, col_end)
        self.dataChanged.emit(left, right)

    def _pixmap_for_record(self, rec: ClipRecord) -> QPixmap:
        if rec.thumb_state == "loaded":
            cached = self._thumb_pixmaps.get(rec.key)
            if cached is not None:
                return cached
            image = self._thumb_images.get(rec.key)
            if image is not None and not image.isNull():
                self._thumb_images.move_to_end(rec.key)
                pix = render_letterboxed_pixmap(image, THUMB_LOGICAL_W, THUMB_LOGICAL_H, self._dpr)
                self._thumb_pixmaps[rec.key] = pix
                return pix
        if rec.thumb_state == "loading":
            return self._placeholders["loading"]
        if rec.thumb_state == "snapshot":
            return self._placeholders["snapshot"]
        if rec.is_truly_missing and rec.thumb_state == "missing":
            return self._placeholders["absent"]
        if rec.thumb_state == "idle":
            return self._placeholders["idle"]
        return self._placeholders["missing"]

    # --- QAbstractTableModel interface ---

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:
        if parent.isValid():
            return 0
        return len(self._records)

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:
        if parent.isValid():
            return 0
        return len(COLUMN_HEADERS)

    def headerData(
        self,
        section: int,
        orientation: Qt.Orientation,
        role: int = Qt.DisplayRole,
    ) -> Any:
        if orientation == Qt.Horizontal and 0 <= section < len(COLUMN_HEADERS):
            if role == Qt.DisplayRole:
                return COLUMN_HEADERS[section]
            if role == Qt.ToolTipRole:
                return COLUMN_HEADER_TOOLTIPS[section]
            if role == Qt.TextAlignmentRole:
                if section in (COL_SIZE, COL_DB_MBPS, COL_HEADER_KBPS, COL_ACTUAL_BPS, COL_FPS):
                    return int(Qt.AlignRight | Qt.AlignVCenter)
                if section in (COL_THUMB, COL_STATUS):
                    return int(Qt.AlignCenter)
                return int(Qt.AlignLeft | Qt.AlignVCenter)
        return None

    def data(self, index: QModelIndex, role: int = Qt.DisplayRole) -> Any:
        if not index.isValid():
            return None
        row = index.row()
        col = index.column()
        if row < 0 or row >= len(self._records):
            return None
        rec = self._records[row]

        if role == KEY_ROLE:
            return rec.key

        if role == Qt.DecorationRole and col == COL_THUMB:
            return self._pixmap_for_record(rec)

        if role == Qt.SizeHintRole and col == COL_THUMB:
            return QSize(THUMB_LOGICAL_W + 8, THUMB_LOGICAL_H + 8)

        if role == Qt.TextAlignmentRole:
            if col in (COL_SIZE, COL_DB_MBPS, COL_HEADER_KBPS, COL_ACTUAL_BPS, COL_FPS):
                return int(Qt.AlignRight | Qt.AlignVCenter)
            if col in (COL_THUMB, COL_STATUS):
                return int(Qt.AlignCenter)
            return int(Qt.AlignLeft | Qt.AlignVCenter)

        if role == Qt.DisplayRole:
            if col == COL_THUMB:
                return ""
            if col == COL_NAME:
                return rec.name or rec.path or rec.key
            if col == COL_FORMAT:
                return rec.format or "—"
            if col == COL_SIZE:
                return format_size(rec.size, present=rec.present, captured=rec.captured)
            if col == COL_DIMENSIONS:
                if rec.dimensions:
                    return rec.dimensions
                if rec.is_snapshot_only:
                    return "未复制"
                if rec.is_truly_missing:
                    return "缺文件"
                return "检查中…" if rec.inspect_state == "loading" else "—"
            if col == COL_FPS:
                return rec.fps or "—"
            if col == COL_DB_MBPS:
                return format_db_mbps(rec.db_mbps)
            if col == COL_HEADER_KBPS:
                return format_header_kbps(
                    rec.header_kbps,
                    present=rec.present,
                    captured=rec.captured,
                    inspect_state=rec.inspect_state,
                )
            if col == COL_ACTUAL_BPS:
                return format_actual_bps(
                    rec.actual_bps,
                    present=rec.present,
                    captured=rec.captured,
                    inspect_state=rec.inspect_state,
                )
            if col == COL_AUDIO:
                return format_audio_inline(rec.audio)
            if col == COL_STATUS:
                return rec.status_summary()[0]

        if role == Qt.ForegroundRole:
            if col == COL_STATUS:
                tone = rec.status_summary()[2]
                if tone == "error":
                    return QBrush(QColor("#B91C1C"))
                if tone == "warn":
                    return QBrush(QColor("#B45309"))
                if tone == "info":
                    return QBrush(QColor("#475569"))
                return QBrush(QColor("#15803D"))
            if rec.is_truly_missing and col in (COL_NAME, COL_SIZE, COL_DIMENSIONS, COL_HEADER_KBPS, COL_ACTUAL_BPS):
                return QBrush(QColor("#B91C1C"))
            if rec.is_snapshot_only and col in (COL_DIMENSIONS, COL_HEADER_KBPS, COL_ACTUAL_BPS):
                return QBrush(QColor("#64748B"))
            if col == COL_DB_MBPS and rec.db_mbps is None:
                return QBrush(QColor("#64748B"))
            if col == COL_HEADER_KBPS and rec.header_kbps is None:
                return QBrush(QColor("#64748B"))
            if col == COL_ACTUAL_BPS and rec.actual_bps is None:
                return QBrush(QColor("#64748B"))

        if role == Qt.ToolTipRole:
            if col == COL_NAME:
                return safe_tooltip_text(rec.path or rec.name)
            if col == COL_FORMAT:
                return safe_tooltip_text(rec.format)
            if col == COL_AUDIO:
                return safe_tooltip_text(rec.audio)
            if col == COL_STATUS:
                if rec.merged_issues:
                    return safe_tooltip_text("\n".join(rec.merged_issues))
                if rec.is_snapshot_only:
                    return "快照清单已记录该片段，但媒体文件未复制到快照目录"
            if col == COL_HEADER_KBPS and rec.header_kbps is not None:
                return safe_tooltip_text(f"文件头声明：{format_header_kbps(rec.header_kbps, detailed=True)}")
            if col == COL_DB_MBPS and rec.db_mbps is None:
                return "数据库中未记录有效视频码率属性"
            return None

        if role == SORT_ROLE:
            if col == COL_THUMB:
                return 1 if rec.thumb_state == "loaded" else (0 if rec.thumbnail else -1)
            if col == COL_NAME:
                return (_natural_key(rec.name), rec.path.lower())
            if col == COL_FORMAT:
                return rec.format.lower()
            if col == COL_SIZE:
                return rec.size if rec.size is not None else -1
            if col == COL_DIMENSIONS:
                return parse_dimensions_sort_key(rec.dimensions)
            if col == COL_FPS:
                return parse_fps_sort_key(rec.fps)
            if col == COL_DB_MBPS:
                return rec.db_mbps if rec.db_mbps is not None else -1
            if col == COL_HEADER_KBPS:
                return rec.header_kbps if rec.header_kbps is not None else -1
            if col == COL_ACTUAL_BPS:
                return rec.actual_bps if rec.actual_bps is not None else -1
            if col == COL_AUDIO:
                return rec.audio.lower()
            if col == COL_STATUS:
                return (rec.status_summary()[1], len(rec.merged_issues), _natural_key(rec.name))

        return None


class ClipSortFilterProxyModel(QSortFilterProxyModel):
    """Typed sorting and plain-text view filtering over ClipTableModel."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._search_text: str = ""
        self._issues_only: bool = False
        self.setSortCaseSensitivity(Qt.CaseInsensitive)
        self.setDynamicSortFilter(True)

    def set_search_text(self, text: str) -> None:
        normalized = (text or "").strip().lower()
        if normalized == self._search_text:
            return
        self._search_text = normalized
        self.invalidateFilter()

    def set_issues_only(self, enabled: bool) -> None:
        flag = bool(enabled)
        if flag == self._issues_only:
            return
        self._issues_only = flag
        self.invalidateFilter()

    def filterAcceptsRow(self, source_row: int, source_parent: QModelIndex) -> bool:
        model = self.sourceModel()
        if not isinstance(model, ClipTableModel):
            return True
        rec = model.record_at(source_row)
        if rec is None:
            return False
        if self._issues_only and (not rec.is_truly_missing) and (not rec.merged_issues):
            return False
        if self._search_text:
            haystack = "\n".join(
                (
                    rec.name,
                    rec.path,
                    rec.format,
                    rec.dimensions,
                    rec.fps,
                    rec.audio,
                    "\n".join(rec.merged_issues),
                )
            ).lower()
            if self._search_text not in haystack:
                return False
        return True

    def lessThan(self, source_left: QModelIndex, source_right: QModelIndex) -> bool:
        left_val = source_left.data(SORT_ROLE)
        right_val = source_right.data(SORT_ROLE)
        if left_val is None and right_val is None:
            return False
        if left_val is None:
            return True
        if right_val is None:
            return False
        try:
            return left_val < right_val
        except TypeError:
            return str(left_val) < str(right_val)
