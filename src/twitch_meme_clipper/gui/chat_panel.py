import bisect
import json
import logging
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from twitch_meme_clipper.gui.clips_panel import format_ms

logger = logging.getLogger(__name__)


@dataclass
class ChatEntry:
    offset_ms: int
    author: str
    text: str


def load_chat_entries(chat_path: Path) -> list[ChatEntry]:
    if not chat_path.exists():
        logger.warning("Chat file does not exist: %s", chat_path)
        return []
    try:
        with open(chat_path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        logger.exception("Failed to load chat json from %s", chat_path)
        return []

    comments = []
    if isinstance(data, dict):
        comments = data.get("comments", [])
    elif isinstance(data, list):
        comments = data

    if not comments:
        return []

    entries: list[ChatEntry] = []
    for c in comments:
        if not isinstance(c, dict):
            continue
        offset_sec = c.get("content_offset_seconds")
        if offset_sec is None:
            continue
        try:
            offset_ms = int(float(offset_sec) * 1000)
        except (ValueError, TypeError):
            continue

        if offset_ms < 0:
            continue

        commenter = c.get("commenter") or {}
        if not isinstance(commenter, dict):
            commenter = {}
        author = str(commenter.get("display_name") or commenter.get("name") or c.get("commenter_name") or "anon")

        msg_obj = c.get("message") or {}
        if not isinstance(msg_obj, dict):
            msg_obj = {}
        text = str(msg_obj.get("body") or c.get("text") or "")

        entries.append(ChatEntry(offset_ms=offset_ms, author=author, text=text))

    entries.sort(key=lambda x: x.offset_ms)
    return entries


class ChatPanel(QWidget):
    seek_requested = Signal(int)  # offset_ms

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._all_entries: list[ChatEntry] = []
        self._filtered_entries: list[ChatEntry] = []
        self._filtered_offsets: list[int] = []
        self._last_synced_row: int = -1

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        # Top bar
        top_bar = QHBoxLayout()
        top_bar.addWidget(QLabel("Szukaj w czacie:"))
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("np. xD, KEKW, słowo...")
        top_bar.addWidget(self.search_edit)

        self.chk_autoscroll = QCheckBox("Śledź czas")
        self.chk_autoscroll.setChecked(True)
        top_bar.addWidget(self.chk_autoscroll)

        self.lbl_count = QLabel("Brak czatu")
        top_bar.addWidget(self.lbl_count)
        layout.addLayout(top_bar)

        # Table widget
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Czas", "Autor", "Wiadomość"])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        layout.addWidget(self.table)

        # Connections
        self.search_edit.textChanged.connect(self._on_search_changed)
        self.table.cellClicked.connect(self._on_row_activated)
        self.table.cellDoubleClicked.connect(self._on_row_activated)

    def load_chat_file(self, chat_path: Path) -> int:
        self._all_entries = load_chat_entries(chat_path)
        self._on_search_changed(self.search_edit.text())
        count = len(self._all_entries)
        self.lbl_count.setText(f"{count} wiadomości")
        logger.info("Loaded %d chat entries from %s", count, chat_path)
        return count

    def clear(self) -> None:
        self._all_entries.clear()
        self._filtered_entries.clear()
        self._filtered_offsets.clear()
        self._last_synced_row = -1
        self.table.setRowCount(0)
        self.lbl_count.setText("Brak czatu")

    def sync_to_position_ms(self, pos_ms: int) -> None:
        if not self.chk_autoscroll.isChecked() or not self._filtered_entries:
            return

        idx = bisect.bisect_right(self._filtered_offsets, pos_ms) - 1
        idx = max(idx, 0)
        if idx >= len(self._filtered_entries):
            idx = len(self._filtered_entries) - 1

        if idx != self._last_synced_row and 0 <= idx < self.table.rowCount():
            self._last_synced_row = idx
            self.table.blockSignals(True)
            self.table.clearSelection()
            self.table.selectRow(idx)
            item = self.table.item(idx, 0)
            if item:
                self.table.scrollToItem(item, QAbstractItemView.ScrollHint.PositionAtCenter)
            self.table.blockSignals(False)

    def _on_search_changed(self, text: str) -> None:
        query = text.strip().lower()
        if not query:
            self._filtered_entries = list(self._all_entries)
        else:
            self._filtered_entries = [
                e for e in self._all_entries if query in e.text.lower() or query in e.author.lower()
            ]

        self._filtered_offsets = [e.offset_ms for e in self._filtered_entries]
        self._last_synced_row = -1

        self.table.setUpdatesEnabled(False)
        self.table.setRowCount(len(self._filtered_entries))
        for row, entry in enumerate(self._filtered_entries):
            self.table.setItem(row, 0, QTableWidgetItem(format_ms(entry.offset_ms)))
            self.table.setItem(row, 1, QTableWidgetItem(entry.author))
            self.table.setItem(row, 2, QTableWidgetItem(entry.text))
        self.table.setUpdatesEnabled(True)

    def _on_row_activated(self, row: int, _col: int) -> None:
        if 0 <= row < len(self._filtered_entries):
            self.seek_requested.emit(self._filtered_entries[row].offset_ms)
