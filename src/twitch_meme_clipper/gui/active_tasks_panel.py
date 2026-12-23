import logging

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

logger = logging.getLogger(__name__)


class ActiveTasksPanel(QWidget):
    cancel_task_requested = Signal(str)  # task_id

    def __init__(self, parent=None) -> None:
        super().__init__(parent)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)

        group = QGroupBox("Zadania w toku", self)
        group_layout = QVBoxLayout(group)
        group_layout.setContentsMargins(4, 4, 4, 4)

        self.empty_label = QLabel("Brak aktywnych zadań", self)
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_label.setStyleSheet("color: #6c7086; font-style: italic;")
        group_layout.addWidget(self.empty_label)

        self.tasks_list = QListWidget(self)
        self.tasks_list.setAlternatingRowColors(True)
        self.tasks_list.setVisible(False)
        group_layout.addWidget(self.tasks_list)

        layout.addWidget(group)

        self._task_items: dict[str, QListWidgetItem] = {}
        self._task_widgets: dict[str, QWidget] = {}

    @property
    def task_widgets(self) -> dict[str, QWidget]:
        return self._task_widgets

    def add_task(
        self,
        task_id: str,
        title: str,
        total: int = 0,
        cancellable: bool = True,
        detail: str = "",
    ) -> None:
        if task_id in self._task_items:
            self.update_task(task_id, 0, total, detail=detail)
            return

        widget = QWidget()
        vbox = QVBoxLayout(widget)
        vbox.setContentsMargins(4, 4, 4, 4)

        top_row = QHBoxLayout()
        title_lbl = QLabel(title)
        title_lbl.setStyleSheet("font-weight: bold;")
        top_row.addWidget(title_lbl)
        top_row.addStretch()

        if cancellable:
            btn_cancel = QPushButton("Przerwij")
            btn_cancel.setMaximumWidth(70)
            btn_cancel.clicked.connect(lambda: self.cancel_task_requested.emit(task_id))
            top_row.addWidget(btn_cancel)

        vbox.addLayout(top_row)

        detail_lbl = QLabel(detail)
        detail_lbl.setStyleSheet("color: #a6adc8; font-size: 11px;")
        vbox.addWidget(detail_lbl)

        pbar = QProgressBar()
        if total > 0:
            pbar.setRange(0, total)
            pbar.setValue(0)
        else:
            pbar.setRange(0, 0)  # busy indicator
        vbox.addWidget(pbar)

        item = QListWidgetItem(self.tasks_list)
        item.setSizeHint(widget.sizeHint())
        item.setData(Qt.ItemDataRole.UserRole, task_id)

        self.tasks_list.addItem(item)
        self.tasks_list.setItemWidget(item, widget)

        self._task_items[task_id] = item
        self._task_widgets[task_id] = widget

        self.empty_label.setVisible(False)
        self.tasks_list.setVisible(True)
        logger.info("Added active task: %s (%s)", task_id, title)

    def update_task(
        self,
        task_id: str,
        current: int = 0,
        total: int = 0,
        detail: str = "",
        percent: int | None = None,
        progress: int | None = None,
    ) -> None:
        widget = self._task_widgets.get(task_id)
        if not widget:
            return

        vbox = widget.layout()
        if not vbox:
            return

        effective_current = progress if progress is not None else current

        detail_item = vbox.itemAt(1)
        if detail_item and detail_item.widget():
            if detail:
                detail_item.widget().setText(detail)
                detail_item.widget().setVisible(True)
            else:
                detail_item.widget().setVisible(False)

        pbar_item = vbox.itemAt(2)
        if pbar_item and pbar_item.widget():
            pbar: QProgressBar = pbar_item.widget()
            if total > 0:
                pbar.setRange(0, total)
                pbar.setValue(effective_current)
            elif percent is not None:
                pbar.setRange(0, 100)
                pbar.setValue(percent)
            elif progress is not None:
                pbar.setRange(0, 100)
                pbar.setValue(progress)
            else:
                pbar.setRange(0, 0)

    def finish_task(self, task_id: str) -> None:
        item = self._task_items.pop(task_id, None)
        widget = self._task_widgets.pop(task_id, None)
        if item:
            row = self.tasks_list.row(item)
            if row >= 0:
                self.tasks_list.takeItem(row)

        if widget:
            widget.deleteLater()

        if self.active_count() == 0:
            self.tasks_list.setVisible(False)
            self.empty_label.setVisible(True)
        logger.info("Finished active task: %s", task_id)

    def active_count(self) -> int:
        return len(self._task_items)
