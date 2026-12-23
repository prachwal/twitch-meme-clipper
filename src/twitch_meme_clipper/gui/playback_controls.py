from PySide6.QtCore import Qt, QTime, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QStyle,
    QTimeEdit,
    QVBoxLayout,
    QWidget,
)


def ms_to_qtime(ms: int) -> QTime:
    clamped = max(0, min(86399999, int(ms)))
    total_sec = clamped // 1000
    msecs = clamped % 1000
    hours = total_sec // 3600
    minutes = (total_sec % 3600) // 60
    seconds = total_sec % 60
    return QTime(hours, minutes, seconds, msecs)


def qtime_to_ms(t: QTime) -> int:
    if not t.isValid():
        return 0
    return (t.hour() * 3600 + t.minute() * 60 + t.second()) * 1000 + t.msec()


def format_hms(ms: int) -> str:
    clamped = max(0, int(ms))
    total_sec = clamped // 1000
    hours = total_sec // 3600
    minutes = (total_sec % 3600) // 60
    seconds = total_sec % 60
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}"


class PlaybackControlsWidget(QWidget):
    play_toggled = Signal()
    seek_requested = Signal(int)  # absolute ms
    seek_relative_requested = Signal(int)  # delta ms
    volume_changed = Signal(int)  # 0..100
    loop_toggled = Signal(bool)
    set_in_clicked = Signal()
    set_out_clicked = Signal()
    range_changed = Signal(int, int)  # in_ms, out_ms

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._duration_ms: int = 0
        self._is_scrubbing: bool = False
        self._updating_times: bool = False

        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(4, 4, 4, 4)

        # Row 1 — Native Seek Bar
        row1 = QHBoxLayout()
        self.lbl_current = QLabel("00:00:00", self)
        self.seek_slider = QSlider(Qt.Orientation.Horizontal, self)
        self.seek_slider.setRange(0, 0)
        self.lbl_duration = QLabel("00:00:00", self)

        row1.addWidget(self.lbl_current)
        row1.addWidget(self.seek_slider)
        row1.addWidget(self.lbl_duration)
        main_layout.addLayout(row1)

        # Row 2 — Transport Controls
        row2 = QHBoxLayout()
        self.btn_play = QPushButton("Play", self)
        self.btn_play.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_MediaPlay))

        self.btn_m10s = QPushButton("-10s", self)
        self.btn_m5s = QPushButton("-5s", self)
        self.btn_m1s = QPushButton("-1s", self)
        self.btn_p1s = QPushButton("+1s", self)
        self.btn_p5s = QPushButton("+5s", self)
        self.btn_p10s = QPushButton("+10s", self)

        self.chk_loop = QCheckBox("Pętla A–B", self)

        self.volume_slider = QSlider(Qt.Orientation.Horizontal, self)
        self.volume_slider.setRange(0, 100)
        self.volume_slider.setValue(100)
        self.volume_slider.setMaximumWidth(110)
        self.lbl_volume = QLabel("100%", self)

        row2.addWidget(self.btn_play)
        row2.addWidget(self.btn_m10s)
        row2.addWidget(self.btn_m5s)
        row2.addWidget(self.btn_m1s)
        row2.addWidget(self.btn_p1s)
        row2.addWidget(self.btn_p5s)
        row2.addWidget(self.btn_p10s)
        row2.addStretch()
        row2.addWidget(self.chk_loop)
        row2.addWidget(QLabel("Głośność:"))
        row2.addWidget(self.volume_slider)
        row2.addWidget(self.lbl_volume)
        main_layout.addLayout(row2)

        # Row 3 — Range Selection
        group_range = QGroupBox("Zakres klipu (In / Out)", self)
        row3 = QHBoxLayout(group_range)

        row3.addWidget(QLabel("Start (In):"))
        self.in_time_edit = QTimeEdit(self)
        self.in_time_edit.setDisplayFormat("HH:mm:ss")
        row3.addWidget(self.in_time_edit)

        self.btn_set_in = QPushButton("Ustaw In (I)", self)
        row3.addWidget(self.btn_set_in)

        row3.addSpacing(15)

        row3.addWidget(QLabel("Koniec (Out):"))
        self.out_time_edit = QTimeEdit(self)
        self.out_time_edit.setDisplayFormat("HH:mm:ss")
        row3.addWidget(self.out_time_edit)

        self.btn_set_out = QPushButton("Ustaw Out (O)", self)
        row3.addWidget(self.btn_set_out)

        row3.addStretch()

        self.lbl_range_dur = QLabel("Czas: 5.0s", self)
        self.lbl_range_dur.setToolTip("Zielony: 5–60 s (limit klipu Twitch) | Pomarańczowy: poza zakresem 5–60 s")
        row3.addWidget(self.lbl_range_dur)

        main_layout.addWidget(group_range)

        # Connect internal signals
        self.btn_play.clicked.connect(self.play_toggled)
        self.btn_m10s.clicked.connect(lambda: self.seek_relative_requested.emit(-10000))
        self.btn_m5s.clicked.connect(lambda: self.seek_relative_requested.emit(-5000))
        self.btn_m1s.clicked.connect(lambda: self.seek_relative_requested.emit(-1000))
        self.btn_p1s.clicked.connect(lambda: self.seek_relative_requested.emit(1000))
        self.btn_p5s.clicked.connect(lambda: self.seek_relative_requested.emit(5000))
        self.btn_p10s.clicked.connect(lambda: self.seek_relative_requested.emit(10000))

        self.chk_loop.toggled.connect(self.loop_toggled)

        self.volume_slider.valueChanged.connect(self._on_volume_changed)

        self.seek_slider.sliderPressed.connect(self._on_slider_pressed)
        self.seek_slider.sliderReleased.connect(self._on_slider_released)
        self.seek_slider.sliderMoved.connect(self._on_slider_moved)

        self.btn_set_in.clicked.connect(self.set_in_clicked)
        self.btn_set_out.clicked.connect(self.set_out_clicked)

        self.in_time_edit.timeChanged.connect(self._on_time_edit_changed)
        self.out_time_edit.timeChanged.connect(self._on_time_edit_changed)

    def set_duration_ms(self, ms: int) -> None:
        self._duration_ms = max(0, ms)
        self.seek_slider.setRange(0, self._duration_ms)
        self.lbl_duration.setText(format_hms(self._duration_ms))

    def set_position_ms(self, ms: int) -> None:
        clamped = max(0, ms)
        self.lbl_current.setText(format_hms(clamped))
        if not self._is_scrubbing:
            self.seek_slider.blockSignals(True)
            self.seek_slider.setValue(clamped)
            self.seek_slider.blockSignals(False)

    def set_playing(self, is_playing: bool) -> None:
        if is_playing:
            self.btn_play.setText("Pauza")
            self.btn_play.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_MediaPause))
        else:
            self.btn_play.setText("Play")
            self.btn_play.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_MediaPlay))

    def set_range_ms(self, in_ms: int, out_ms: int) -> None:
        self._updating_times = True
        self.in_time_edit.setTime(ms_to_qtime(in_ms))
        self.out_time_edit.setTime(ms_to_qtime(out_ms))
        self._updating_times = False

        dur = max(0, out_ms - in_ms)
        dur_sec = dur / 1000.0
        self.lbl_range_dur.setText(f"Czas: {dur_sec:.1f}s")
        if 5000 <= dur <= 60000:
            self.lbl_range_dur.setStyleSheet("color: #a6e3a1; font-weight: bold;")
        else:
            self.lbl_range_dur.setStyleSheet("color: #fab387; font-weight: bold;")

    def set_loop_checked(self, checked: bool) -> None:
        self.chk_loop.setChecked(checked)

    def _on_volume_changed(self, val: int) -> None:
        self.lbl_volume.setText(f"{val}%")
        self.volume_changed.emit(val)

    def _on_slider_pressed(self) -> None:
        self._is_scrubbing = True

    def _on_slider_released(self) -> None:
        self._is_scrubbing = False
        val = self.seek_slider.value()
        self.seek_requested.emit(val)

    def _on_slider_moved(self, val: int) -> None:
        self.lbl_current.setText(format_hms(val))
        self.seek_requested.emit(val)

    def _on_time_edit_changed(self) -> None:
        if self._updating_times:
            return
        in_ms = qtime_to_ms(self.in_time_edit.time())
        out_ms = qtime_to_ms(self.out_time_edit.time())
        out_ms = max(out_ms, in_ms)
        dur = max(0, out_ms - in_ms)
        dur_sec = dur / 1000.0
        self.lbl_range_dur.setText(f"Czas: {dur_sec:.1f}s")
        if 5000 <= dur <= 60000:
            self.lbl_range_dur.setStyleSheet("color: #a6e3a1; font-weight: bold;")
        else:
            self.lbl_range_dur.setStyleSheet("color: #fab387; font-weight: bold;")
        self.range_changed.emit(in_ms, out_ms)
