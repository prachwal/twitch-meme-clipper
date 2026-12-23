from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from twitch_meme_clipper.models import ClipSegment


def format_ms(ms: int) -> str:
    total_ms = max(0, ms)
    millis = total_ms % 1000
    total_sec = total_ms // 1000
    secs = total_sec % 60
    total_min = total_sec // 60
    mins = total_min % 60
    hours = total_min // 60

    if hours > 0:
        return f"{hours:02d}:{mins:02d}:{secs:02d}.{millis:03d}"
    else:
        return f"{mins:02d}:{secs:02d}.{millis:03d}"


def _make_circle_icon(color_hex: str, size: int = 14) -> QIcon:
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setBrush(QBrush(QColor(color_hex)))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.drawEllipse(1, 1, size - 2, size - 2)
    painter.end()
    return QIcon(pixmap)


def _make_pinwheel_icon(angle_deg: int, size: int = 16) -> QIcon:
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    
    colors = ["#a6e3a1", "#f9e2af", "#f38ba8"]
    cx, cy = size / 2.0, size / 2.0
    radius = size / 2.0 - 1.0

    painter.save()
    painter.translate(cx, cy)
    painter.rotate(angle_deg)
    
    for i, hex_c in enumerate(colors):
        start_angle = i * 120
        painter.setBrush(QBrush(QColor(hex_c)))
        painter.setPen(Qt.PenStyle.NoPen)
        # QPainter.drawPie takes angles in 1/16th of a degree
        painter.drawPie(int(-radius), int(-radius), int(radius * 2), int(radius * 2), start_angle * 16, 120 * 16)
        
    painter.restore()

    # Center dark dot
    painter.setBrush(QBrush(QColor("#1e1e2e")))
    painter.setPen(Qt.PenStyle.NoPen)
    dot_r = 3
    painter.drawEllipse(int(cx - dot_r), int(cy - dot_r), dot_r * 2, dot_r * 2)
    
    painter.end()
    return QIcon(pixmap)


class ClipsPanel(QWidget):
    add_clip_requested = Signal(str)  # title
    update_clip_bounds_requested = Signal(str)  # clip_id
    detect_chat_clicked = Signal()
    detect_chat_params_requested = Signal(int, int, int)  # window_sec, min_unique_users, max_peaks
    analyze_selected_ai_requested = Signal(str)  # clip_id
    analyze_batch_requested = Signal(list)       # list[str] of clip IDs
    clip_selected = Signal(str)  # clip_id
    delete_clip_requested = Signal(str)  # clip_id (backward compat)
    play_clip_requested = Signal(str, bool)  # clip_id, loop
    download_clip_media_requested = Signal(str, str)  # clip_id, media_type (backward compat)
    set_clip_status_requested = Signal(str, str)  # clip_id, status (backward compat)
    prune_rejected_requested = Signal()
    export_requested = Signal(str, bool)  # clip_id, accurate (backward compat)
    export_all_requested = Signal(bool)  # accurate

    # Multi-object signals as required
    download_clips_media_requested = Signal(list, str)  # list[str] clip_ids, "video" or "audio"
    export_clips_requested = Signal(list, bool)         # list[str] clip_ids, accurate
    set_clips_status_requested = Signal(list, str)      # list[str] clip_ids, status
    delete_clips_requested = Signal(list)               # list[str] clip_ids
    preview_publish_requested = Signal(str)             # clip_id

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._clips: list[ClipSegment] = []
        self._current_in_ms: int = 0
        self._current_out_ms: int = 0
        self._analyzing_ids: set[str] = set()
        self._analyzing_stage: dict[str, str] = {}
        self._spin_angle: int = 0
        self._spin_timer = QTimer(self)
        self._spin_timer.setInterval(80)
        self._spin_timer.timeout.connect(self._on_spin_tick)

        self._circle_icons = {
            "approved": _make_circle_icon("#a6e3a1"),
            "rejected": _make_circle_icon("#f38ba8"),
            "draft": _make_circle_icon("#f9e2af"),
            "exported": _make_circle_icon("#89b4fa"),
        }

        layout = QVBoxLayout(self)

        # Prominent section: Wyszukiwanie rokujących fragmentów (Czat)
        group_chat_find = QGroupBox("Wyszukiwanie rokujących fragmentów (Czat)", self)
        group_chat_find_layout = QVBoxLayout(group_chat_find)

        params_row = QHBoxLayout()
        params_row.addWidget(QLabel("Okno (s):"))
        self.spin_window = QSpinBox()
        self.spin_window.setRange(2, 30)
        self.spin_window.setValue(5)
        params_row.addWidget(self.spin_window)

        params_row.addWidget(QLabel("Min. osób:"))
        self.spin_min_users = QSpinBox()
        self.spin_min_users.setRange(1, 50)
        self.spin_min_users.setValue(3)
        params_row.addWidget(self.spin_min_users)

        params_row.addWidget(QLabel("Maks. wyników:"))
        self.spin_max_peaks = QSpinBox()
        self.spin_max_peaks.setRange(1, 100)
        self.spin_max_peaks.setValue(20)
        params_row.addWidget(self.spin_max_peaks)

        group_chat_find_layout.addLayout(params_row)

        self.btn_detect_chat = QPushButton("Szukaj rokujących fragmentów (Czat)")
        group_chat_find_layout.addWidget(self.btn_detect_chat)
        layout.addWidget(group_chat_find)

        # Group 1: Dodawanie klipu
        group_add = QGroupBox("Dodawanie klipu", self)
        group_add_layout = QVBoxLayout(group_add)

        title_layout = QHBoxLayout()
        title_layout.addWidget(QLabel("Tytuł klipu:"))
        self.title_input = QLineEdit("Nowy klip")
        title_layout.addWidget(self.title_input)
        group_add_layout.addLayout(title_layout)

        add_clip_row = QHBoxLayout()
        self.btn_add_clip = QPushButton("Dodaj klip")
        self.btn_update_bounds = QPushButton("Aktualizuj granice")
        self.btn_update_bounds.setToolTip("Aktualizuje początek i koniec zaznaczonego klipu na podstawie bieżącego zakresu In/Out.")
        self.btn_update_bounds.setEnabled(False)
        self.btn_update_bounds.clicked.connect(self._on_update_bounds_clicked)
        add_clip_row.addWidget(self.btn_add_clip)
        add_clip_row.addWidget(self.btn_update_bounds)
        group_add_layout.addLayout(add_clip_row)

        layout.addWidget(group_add)

        # Add color legend right above self.table
        legend_label = QLabel(
            "Legenda statusów:  🟢 Zielony = Zatwierdzony (do eksportu)   |   🔴 Czerwony = Odrzucony (fałszywy alarm)   |   ⚪ Domyślny = Szkic / Wyeksportowany",
            self,
        )
        legend_label.setWordWrap(True)
        layout.addWidget(legend_label)

        # Table + details preview in a vertical splitter so there is no dead padding
        table_splitter = QSplitter(Qt.Orientation.Vertical, self)

        # Table widget for clips (6 columns)
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["Tytuł", "Start", "Koniec", "Czas", "Status", "Podgląd / Notatki"])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Interactive)
        self.table.horizontalHeader().setSectionResizeMode(5, QHeaderView.ResizeMode.Stretch)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._on_table_context_menu)
        table_splitter.addWidget(self.table)

        # Add notes & details preview box below self.table
        details_group = QGroupBox("Podgląd notatki i szczegółów klipu", self)
        details_layout = QVBoxLayout(details_group)
        details_layout.setContentsMargins(6, 6, 6, 6)
        self.details_view = QPlainTextEdit(self)
        self.details_view.setReadOnly(True)
        self.details_view.setMinimumHeight(70)
        self.details_view.setPlaceholderText("Kliknij klip na liście, aby zobaczyć pełną notatkę, ocenę AI i szczegóły...")
        details_layout.addWidget(self.details_view)
        table_splitter.addWidget(details_group)
        table_splitter.setSizes([280, 110])
        layout.addWidget(table_splitter, stretch=1)

        # Group 2: Eksport klipów & AI analysis & status buttons
        group_export = QGroupBox("Akcje i eksport", self)
        group_export_layout = QVBoxLayout(group_export)

        row1_layout = QHBoxLayout()
        row2_layout = QHBoxLayout()

        self.btn_approve = QPushButton("Zatwierdź")
        self.btn_reject = QPushButton("Odrzuć")
        self.btn_prune_rejected = QPushButton("Odsiej")
        self.btn_delete = QPushButton("Usuń")
        self.btn_analyze_selected = QPushButton("Oceń AI (wybrane)")
        self.btn_analyze_all = QPushButton("Oceń AI (wszystkie)")

        self.btn_export_fast = QPushButton("Eksport szybki")
        self.btn_export_accurate = QPushButton("Eksport dokładny")
        self.btn_export_all = QPushButton("Eksportuj zatwierdzone")

        # Alias for backward compatibility if inspected/called
        self.btn_analyze_ai = self.btn_analyze_selected

        # Set helpful tooltips
        self.btn_approve.setToolTip("Zatwierdź zaznaczone klipy (Ctrl+klik / Shift+klik pozwala zaznaczyć wiele klipów).")
        self.btn_reject.setToolTip("Odrzuć zaznaczone klipy.")
        self.btn_prune_rejected.setToolTip("Odsiej (usuń z listy) wszystkie odrzucone klipy.")
        self.btn_delete.setToolTip("Usuń zaznaczone klipy z projektu.")
        self.btn_analyze_selected.setToolTip("Uruchom ocenę AI dla zaznaczonych klipów.")
        self.btn_analyze_all.setToolTip("Uruchom ocenę AI dla wszystkich klipów w projekcie.")

        self.btn_export_fast.setToolTip("Eksportuje wyłącznie klipy ze statusem 'approved' (zatwierdzone). Szybki eksport (stream copy) bez ponownego kodowania.")
        self.btn_export_accurate.setToolTip("Eksportuje wyłącznie klipy ze statusem 'approved' (zatwierdzone). Dokładny eksport z ponownym kodowaniem.")
        self.btn_export_all.setToolTip("Eksportuje wyłącznie klipy ze statusem 'approved' (zatwierdzone).")

        row1_layout.addWidget(self.btn_approve)
        row1_layout.addWidget(self.btn_reject)
        row1_layout.addWidget(self.btn_prune_rejected)
        row1_layout.addWidget(self.btn_delete)
        row1_layout.addWidget(self.btn_analyze_selected)
        row1_layout.addWidget(self.btn_analyze_all)

        row2_layout.addWidget(self.btn_export_fast)
        row2_layout.addWidget(self.btn_export_accurate)
        row2_layout.addWidget(self.btn_export_all)

        group_export_layout.addLayout(row1_layout)
        group_export_layout.addLayout(row2_layout)

        layout.addWidget(group_export)

        # Connections
        self.btn_add_clip.clicked.connect(self._on_add_clicked)
        self.btn_detect_chat.clicked.connect(self._on_detect_chat_clicked)
        self.btn_approve.clicked.connect(lambda: self.set_clips_status_requested.emit(self.selected_clip_ids(), "approved"))
        self.btn_reject.clicked.connect(lambda: self.set_clips_status_requested.emit(self.selected_clip_ids(), "rejected"))
        self.btn_delete.clicked.connect(self._on_delete_clicked)
        self.btn_analyze_ai.clicked.connect(self._on_analyze_ai_clicked)
        self.btn_analyze_selected.clicked.connect(lambda: self.analyze_batch_requested.emit(self.selected_clip_ids()))
        self.btn_analyze_all.clicked.connect(lambda: self.analyze_batch_requested.emit([c.id for c in self._clips]))
        self.table.itemSelectionChanged.connect(self._on_selection_changed)
        self.btn_export_fast.clicked.connect(lambda: self._on_export_clicked(False))
        self.btn_export_accurate.clicked.connect(lambda: self._on_export_clicked(True))
        self.btn_export_all.clicked.connect(lambda: self.export_all_requested.emit(False))
        self.btn_prune_rejected.clicked.connect(self.prune_rejected_requested.emit)

    def update_selection(self, in_ms: int, out_ms: int) -> None:
        self._current_in_ms = in_ms
        self._current_out_ms = out_ms

    def set_clips(self, clips: list[ClipSegment]) -> None:
        self._clips = clips
        self._refresh_status_icons()

    def set_analyzing_clips(self, clip_ids: set[str], stage_map: dict[str, str] | None = None) -> None:
        self._analyzing_ids = set(clip_ids)
        self._analyzing_stage = dict(stage_map or {})
        if self._analyzing_ids:
            if not self._spin_timer.isActive():
                self._spin_timer.start()
        else:
            if self._spin_timer.isActive():
                self._spin_timer.stop()
        self._refresh_status_icons()

    def _on_spin_tick(self) -> None:
        self._spin_angle = (self._spin_angle + 30) % 360
        self._refresh_status_icons()

    def _refresh_status_icons(self) -> None:
        from PySide6.QtGui import QBrush, QColor

        self.table.setUpdatesEnabled(False)
        self.table.blockSignals(True)
        try:
            self.table.setRowCount(len(self._clips))
            for row, clip in enumerate(self._clips):
                self.table.setItem(row, 0, QTableWidgetItem(clip.title))
                self.table.setItem(row, 1, QTableWidgetItem(format_ms(clip.start_ms)))
                self.table.setItem(row, 2, QTableWidgetItem(format_ms(clip.end_ms)))
                self.table.setItem(row, 3, QTableWidgetItem(format_ms(clip.duration_ms)))
                
                status_item = QTableWidgetItem(clip.status)
                if clip.id in self._analyzing_ids:
                    status_item.setIcon(_make_pinwheel_icon(self._spin_angle))
                    stage_txt = self._analyzing_stage.get(clip.id, "AI...")
                    status_item.setText(stage_txt)
                else:
                    icon = self._circle_icons.get(clip.status, self._circle_icons["draft"])
                    status_item.setIcon(icon)
                    status_item.setText(clip.status)

                self.table.setItem(row, 4, status_item)
                self.table.setItem(row, 5, QTableWidgetItem(clip.notes))
                self.table.item(row, 0).setData(Qt.ItemDataRole.UserRole, clip.id)

                tooltip_text = clip.notes or clip.title
                for col in range(6):
                    item = self.table.item(row, col)
                    if item:
                        item.setToolTip(tooltip_text)

                if clip.status == "rejected":
                    for col in range(6):
                        item = self.table.item(row, col)
                        if item:
                            item.setForeground(QBrush(QColor("#f38ba8")))
                elif clip.status == "approved":
                    for col in range(6):
                        item = self.table.item(row, col)
                        if item:
                            item.setForeground(QBrush(QColor("#a6e3a1")))
        finally:
            self.table.blockSignals(False)
            self.table.setUpdatesEnabled(True)

    def selected_clip_ids(self) -> list[str]:
        ids = []
        for index in self.table.selectedIndexes():
            if index.column() == 0:
                cid = index.data(Qt.ItemDataRole.UserRole)
                if cid and cid not in ids:
                    ids.append(cid)
        return ids

    def show_clip_details(self, clip: ClipSegment | None) -> None:
        if clip is None:
            self.details_view.clear()
            return
        lines = [
            f"{clip.title}  [{format_ms(clip.start_ms)} – {format_ms(clip.end_ms)}, {clip.duration_ms / 1000.0:.1f}s]  |  Status: {clip.status}"
        ]
        if clip.ai_recommendation:
            lines.append(f"Rekomendacja AI: {clip.ai_recommendation}")
        if clip.notes:
            lines.append(f"Notatka: {clip.notes}")
        if clip.transcript and clip.transcript.text:
            lines.append(f"Transkrypt: {clip.transcript.text[:300]}")
        if clip.publication and clip.publication.status != "none":
            pub_txt = f"Publikacja Twitch ({clip.publication.status})"
            if clip.publication.url:
                pub_txt += f": {clip.publication.url}"
            if clip.publication.edit_url:
                pub_txt += f" | Edycja: {clip.publication.edit_url}"
            if clip.publication.error:
                pub_txt += f" | Błąd: {clip.publication.error}"
            lines.append(pub_txt)
        self.details_view.setPlainText("\n".join(lines))

    def _find_clip(self, clip_id: str) -> ClipSegment | None:
        return next((c for c in self._clips if c.id == clip_id), None)

    def _on_selection_changed(self) -> None:
        ids = self.selected_clip_ids()
        n = len(ids)
        if n > 0:
            clip = self._find_clip(ids[0])
            self.show_clip_details(clip)
            self.clip_selected.emit(ids[0])
        else:
            self.show_clip_details(None)

        # Update button labels with count (N) when N > 1
        suffix = f" ({n})" if n > 1 else ""
        self.btn_delete.setText(f"Usuń{suffix}")
        self.btn_approve.setText(f"Zatwierdź{suffix}")
        self.btn_reject.setText(f"Odrzuć{suffix}")
        self.btn_export_fast.setText(f"Eksport szybki{suffix}")
        self.btn_export_accurate.setText(f"Eksport dokładny{suffix}")

        self.btn_update_bounds.setEnabled(n == 1)

    def _on_update_bounds_clicked(self) -> None:
        ids = self.selected_clip_ids()
        if len(ids) == 1:
            self.update_clip_bounds_requested.emit(ids[0])

    def _on_add_clicked(self) -> None:
        title = self.title_input.text().strip() or "Nowy klip"
        self.add_clip_requested.emit(title)

    def _on_detect_chat_clicked(self) -> None:
        self.detect_chat_clicked.emit()
        self.detect_chat_params_requested.emit(
            self.spin_window.value(),
            self.spin_min_users.value(),
            self.spin_max_peaks.value(),
        )

    def _on_delete_clicked(self) -> None:
        ids = self.selected_clip_ids()
        if ids:
            self.delete_clips_requested.emit(ids)
            for cid in ids:
                self.delete_clip_requested.emit(cid) # backward compat

    def _on_export_clicked(self, accurate: bool) -> None:
        ids = self.selected_clip_ids()
        if ids:
            self.export_clips_requested.emit(ids, accurate)
            for cid in ids:
                self.export_requested.emit(cid, accurate) # backward compat

    def _on_analyze_ai_clicked(self) -> None:
        ids = self.selected_clip_ids()
        if ids:
            self.analyze_selected_ai_requested.emit(ids[0])

    def _on_table_context_menu(self, pos) -> None:
        from PySide6.QtWidgets import QMenu
        menu = QMenu(self)
        ids = self.selected_clip_ids()
        n = len(ids)
        suffix = f" ({n})" if n > 1 else ""

        if len(ids) == 1:
            act_preview_pub = menu.addAction("Publikuj na Twitch...")
            act_preview_pub.triggered.connect(lambda: self.preview_publish_requested.emit(ids[0]))
            menu.addSeparator()

        act_play = menu.addAction(f"Odtwórz w pętli{suffix}")
        act_dl_video = menu.addAction(f"Pobierz fragment wideo (.mp4){suffix}")
        act_dl_audio = menu.addAction(f"Pobierz ścieżkę audio (.mp3){suffix}")
        menu.addSeparator()
        act_approve = menu.addAction(f"Zatwierdź{suffix}")
        act_reject = menu.addAction(f"Odrzuć{suffix}")
        menu.addSeparator()
        act_export_fast = menu.addAction(f"Eksport szybki{suffix}")
        act_export_acc = menu.addAction(f"Eksport dokładny{suffix}")
        menu.addSeparator()
        act_delete = menu.addAction(f"Usuń{suffix}")

        action = menu.exec(self.table.viewport().mapToGlobal(pos))
        if not action or not ids:
            return

        if action == act_play:
            self.play_clip_requested.emit(ids[0], True)
        elif action == act_dl_video:
            self.download_clips_media_requested.emit(ids, "video")
            for cid in ids:
                self.download_clip_media_requested.emit(cid, "video")
        elif action == act_dl_audio:
            self.download_clips_media_requested.emit(ids, "audio")
            for cid in ids:
                self.download_clip_media_requested.emit(cid, "audio")
        elif action == act_approve:
            self.set_clips_status_requested.emit(ids, "approved")
            for cid in ids:
                self.set_clip_status_requested.emit(cid, "approved")
        elif action == act_reject:
            self.set_clips_status_requested.emit(ids, "rejected")
            for cid in ids:
                self.set_clip_status_requested.emit(cid, "rejected")
        elif action == act_export_fast:
            self.export_clips_requested.emit(ids, False)
            for cid in ids:
                self.export_requested.emit(cid, False)
        elif action == act_export_acc:
            self.export_clips_requested.emit(ids, True)
            for cid in ids:
                self.export_requested.emit(cid, True)
        elif action == act_delete:
            self.delete_clips_requested.emit(ids)
            for cid in ids:
                self.delete_clip_requested.emit(cid)


