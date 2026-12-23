import logging
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QGroupBox,
    QHBoxLayout,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from twitch_meme_clipper.gui.playback_controls import format_hms
from twitch_meme_clipper.models import ClipProject
from twitch_meme_clipper.storage.project_io import load_project

logger = logging.getLogger(__name__)


def build_project_tooltip(proj: ClipProject, proj_path: Path) -> str:
    dur = 0
    if proj.media_info and proj.media_info.duration_ms:
        dur = proj.media_info.duration_ms
    elif proj.vod_duration_ms:
        dur = proj.vod_duration_ms

    approved = sum(1 for c in proj.clips if c.status == "approved")
    exported = sum(1 for c in proj.clips if c.status == "exported")

    if proj.media_info and proj.media_info.has_video:
        w = proj.media_info.width
        h = proj.media_info.height
        fps = proj.media_info.fps
        video_str = f"{w}x{h} @ {fps:.1f} fps" if w and h and fps else "Wideo Dostępne"
    elif proj.media_info and proj.media_info.has_audio and not proj.media_info.has_video:
        video_str = "Tylko audio"
    else:
        video_str = "Brak mediów"

    chat_str = "Dostępny" if proj.chat_path and Path(proj.chat_path).exists() else "Brak"
    header = f"VOD {proj.vod_id}" if proj.vod_id else proj_path.parent.name

    lines = [
        f"<b>{header}</b>",
        f"<b>URL:</b> {proj.vod_url or '-'}",
        f"<b>Broadcaster ID:</b> {proj.broadcaster_id or '-'}",
        f"<b>Czas trwania:</b> {format_hms(dur) if dur else 'nieznany'}",
        f"<b>Wideo:</b> {video_str}",
        f"<b>Klipy:</b> {len(proj.clips)} (zatwierdzone: {approved}, wyeksportowane: {exported})",
        f"<b>Czat:</b> {chat_str}",
        f"<b>Plik:</b> {proj_path!s}"
    ]
    return "<br>".join(lines)


class ProjectsPanel(QWidget):
    project_selected = Signal(str)  # project_path_str
    new_project_requested = Signal()
    redownload_project_requested = Signal(str)  # project_path_str
    delete_project_requested = Signal(str)  # project_path_str

    def __init__(self, parent=None) -> None:
        super().__init__(parent)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)

        group = QGroupBox("Projekty VOD", self)
        group_layout = QVBoxLayout(group)
        group_layout.setContentsMargins(4, 4, 4, 4)

        # Top row of compact buttons
        top_row = QHBoxLayout()
        self.btn_new = QPushButton("Nowy", self)
        self.btn_new.setToolTip("Utwórz nowy projekt z Twitch VOD")
        
        self.btn_redownload = QPushButton("Pobierz", self)
        self.btn_redownload.setEnabled(False)
        self.btn_redownload.setToolTip(
            "Pobierz ponownie lub uzupełnij czat / audio / wideo dla zaznaczonego projektu"
        )
        
        self.btn_refresh = QPushButton("Odśwież", self)
        
        self.btn_delete = QPushButton("Usuń", self)
        self.btn_delete.setEnabled(False)
        self.btn_delete.setToolTip("Usuwa zaznaczony projekt")

        top_row.addWidget(self.btn_new)
        top_row.addWidget(self.btn_redownload)
        top_row.addWidget(self.btn_refresh)
        top_row.addWidget(self.btn_delete)
        group_layout.addLayout(top_row)

        self.list_widget = QListWidget(self)
        self.list_widget.setAlternatingRowColors(True)
        self.list_widget.setMinimumWidth(210)
        # Removed maximumWidth(280) so it stretches cleanly inside left splitter
        self.list_widget.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.list_widget.customContextMenuRequested.connect(self._on_context_menu)
        group_layout.addWidget(self.list_widget)

        layout.addWidget(group)

        # Connections
        self.btn_new.clicked.connect(self.new_project_requested)
        self.btn_redownload.clicked.connect(self._on_redownload_clicked)
        self.btn_refresh.clicked.connect(self._on_refresh_clicked)
        self.btn_delete.clicked.connect(self._on_delete_clicked)

        self.list_widget.itemSelectionChanged.connect(self._on_selection_changed)
        self.list_widget.itemDoubleClicked.connect(self._on_item_activated)
        self.list_widget.itemActivated.connect(self._on_item_activated)
        self.list_widget.itemClicked.connect(self._on_item_clicked)

        self._projects_dir: Path | None = None
        self._active_path: Path | None = None

    def _selected_project_path(self) -> str | None:
        item = self.list_widget.currentItem()
        if not item:
            return None
        return item.data(Qt.ItemDataRole.UserRole)

    def _on_selection_changed(self) -> None:
        has_sel = self._selected_project_path() is not None
        self.btn_redownload.setEnabled(has_sel)
        self.btn_delete.setEnabled(has_sel)

    def _on_redownload_clicked(self) -> None:
        path_str = self._selected_project_path()
        if path_str:
            self.redownload_project_requested.emit(path_str)

    def _on_delete_clicked(self) -> None:
        path_str = self._selected_project_path()
        if path_str:
            self.delete_project_requested.emit(path_str)

    def _on_context_menu(self, pos) -> None:
        item = self.list_widget.itemAt(pos)
        if not item:
            return
        self.list_widget.setCurrentItem(item)
        path_str = item.data(Qt.ItemDataRole.UserRole)
        if not path_str:
            return

        menu = QMenu(self)
        act_load = menu.addAction("Wczytaj projekt")
        act_redownload = menu.addAction("Pobierz / uzupełnij audio, wideo, czat...")
        menu.addSeparator()
        act_delete = menu.addAction("Usuń projekt...")

        chosen = menu.exec(self.list_widget.viewport().mapToGlobal(pos))
        if chosen == act_load:
            self.project_selected.emit(path_str)
        elif chosen == act_redownload:
            self.redownload_project_requested.emit(path_str)
        elif chosen == act_delete:
            self.delete_project_requested.emit(path_str)

    def _on_refresh_clicked(self) -> None:
        if self._projects_dir:
            self.refresh(self._projects_dir, self._active_path)

    def _on_item_activated(self, item: QListWidgetItem) -> None:
        path_str = item.data(Qt.ItemDataRole.UserRole)
        if path_str:
            self.project_selected.emit(path_str)

    def _on_item_clicked(self, item: QListWidgetItem) -> None:
        path_str = item.data(Qt.ItemDataRole.UserRole)
        if path_str:
            self.project_selected.emit(path_str)

    def refresh(self, projects_dir: Path, active_project_path: Path | None = None) -> int:
        self._projects_dir = projects_dir
        self._active_path = active_project_path
        self.list_widget.clear()

        if not projects_dir.exists() or not projects_dir.is_dir():
            return 0

        count = 0
        resolved_active = active_project_path.resolve() if active_project_path else None

        for p in sorted(projects_dir.rglob("*.clipproj.json"), key=lambda x: x.stat().st_mtime, reverse=True):
            try:
                proj = load_project(p)
            except Exception as exc:  # noqa: BLE001
                logger.warning("Failed to load project %s: %s", p, exc)
                continue

            vod_label = proj.vod_id if proj.vod_id else p.parent.name
            approved = sum(1 for c in proj.clips if c.status == "approved")
            display_text = f"VOD {vod_label} ({len(proj.clips)} klipów, zatw: {approved})"
            
            item = QListWidgetItem(display_text, self.list_widget)
            item.setData(Qt.ItemDataRole.UserRole, str(p.resolve()))
            item.setToolTip(build_project_tooltip(proj, p))

            if resolved_active and p.resolve() == resolved_active:
                item.setSelected(True)
                self.list_widget.setCurrentItem(item)

            count += 1

        self._on_selection_changed()
        return count
