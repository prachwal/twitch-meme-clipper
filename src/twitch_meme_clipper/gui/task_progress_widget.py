from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
)


class TaskProgressWidget(QFrame):
    cancel_requested = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.setVisible(False)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 4, 8, 4)

        self.lbl_task = QLabel("")
        font = self.lbl_task.font()
        font.setBold(True)
        self.lbl_task.setFont(font)

        self.progress_bar = QProgressBar()
        self.progress_bar.setTextVisible(True)
        self.progress_bar.setMinimumWidth(220)

        self.lbl_detail = QLabel("")

        self.btn_cancel = QPushButton("Przerwij")
        self.btn_cancel.clicked.connect(self.cancel_requested.emit)

        layout.addWidget(self.lbl_task)
        layout.addWidget(self.progress_bar)
        layout.addWidget(self.lbl_detail, stretch=1)
        layout.addWidget(self.btn_cancel)

    def start_task(
        self,
        title: str,
        total: int = 0,
        cancellable: bool = True,
        detail: str = "",
    ) -> None:
        self.lbl_task.setText(title)
        self.btn_cancel.setVisible(cancellable)
        if total > 0:
            self.progress_bar.setRange(0, total)
            self.progress_bar.setValue(0)
        else:
            self.progress_bar.setRange(0, 0)
        self.lbl_detail.setText(detail)
        self.setVisible(True)

    def update_progress(
        self,
        current: int,
        total: int,
        detail: str = "",
        percent: int | None = None,
    ) -> None:
        if percent is not None and percent >= 0:
            self.progress_bar.setRange(0, 100)
            self.progress_bar.setValue(min(100, percent))
        elif total > 0:
            self.progress_bar.setRange(0, total)
            self.progress_bar.setValue(min(total, current))
        else:
            self.progress_bar.setRange(0, 0)

        if detail:
            self.lbl_detail.setText(detail)

    def finish_task(self) -> None:
        self.setVisible(False)
