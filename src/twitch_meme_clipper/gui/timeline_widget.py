from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QBrush, QColor, QMouseEvent, QPainter, QPen, QWheelEvent
from PySide6.QtWidgets import QWidget

from twitch_meme_clipper.models import ClipSegment


def _format_ruler_ms(ms: int) -> str:
    total_ms = max(0, ms)
    total_sec = total_ms // 1000
    secs = total_sec % 60
    total_min = total_sec // 60
    mins = total_min % 60
    hours = total_min // 60

    if total_ms >= 3600000:
        return f"{hours:02d}:{mins:02d}:{secs:02d}"
    else:
        return f"{mins:02d}:{secs:02d}"


class TimelineWidget(QWidget):
    seek_requested = Signal(int)
    range_changed = Signal(int, int)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setMinimumHeight(110)
        self.setMouseTracking(True)

        self._duration_ms: int = 0
        self._position_ms: int = 0
        self._in_ms: int = 0
        self._out_ms: int = 0
        self._view_start_ms: int = 0
        self._view_end_ms: int = 0
        self._waveform: list[float] = []
        self._clips: list[ClipSegment] = []
        self._drag_mode: str | None = None  # "seek", "in", "out"

    def set_duration_ms(self, ms: int) -> None:
        self._duration_ms = max(0, ms)
        self._view_start_ms = 0
        self._view_end_ms = self._duration_ms
        self.update()

    def set_position_ms(self, ms: int) -> None:
        self._position_ms = max(0, ms)
        self.update()

    def set_range_ms(self, in_ms: int, out_ms: int) -> None:
        self._in_ms = max(0, in_ms)
        self._out_ms = max(self._in_ms, out_ms)
        self.update()

    def set_waveform(self, samples: list[float]) -> None:
        self._waveform = samples
        self.update()

    def set_clips(self, clips: list[ClipSegment]) -> None:
        self._clips = clips
        self.update()

    def _ms_to_x(self, ms: int, width: int) -> int:
        span = self._view_end_ms - self._view_start_ms
        if span <= 0 or width <= 0:
            return 0
        return int(((ms - self._view_start_ms) / span) * width)

    def _x_to_ms(self, x: int, width: int) -> int:
        span = self._view_end_ms - self._view_start_ms
        if width <= 0 or span <= 0:
            return self._view_start_ms
        ratio = max(0.0, min(1.0, x / width))
        return int(self._view_start_ms + ratio * span)

    def wheelEvent(self, event: QWheelEvent) -> None:
        if self._duration_ms <= 0:
            return
        w = self.width()
        if w <= 0:
            return

        cursor_x = event.position().x()
        cursor_ms = self._x_to_ms(int(cursor_x), w)

        span = self._view_end_ms - self._view_start_ms
        if span <= 0:
            span = self._duration_ms

        angle = event.angleDelta().y()
        if angle == 0:
            return

        factor = 0.75 if angle > 0 else 1.33
        new_span = int(span * factor)
        new_span = max(5000, min(new_span, self._duration_ms))

        # Keep cursor_ms at the same relative position
        ratio = cursor_x / w if w > 0 else 0.5
        new_start = int(cursor_ms - ratio * new_span)
        new_end = new_start + new_span

        if new_start < 0:
            new_start = 0
            new_end = min(self._duration_ms, new_span)
        if new_end > self._duration_ms:
            new_end = self._duration_ms
            new_start = max(0, self._duration_ms - new_span)

        self._view_start_ms = new_start
        self._view_end_ms = new_end
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w = self.width()
        h = self.height()

        # Dark background #1e1e2e
        painter.fillRect(0, 0, w, h, QColor("#1e1e2e"))

        if self._duration_ms <= 0:
            painter.setPen(QColor("#6c7086"))
            painter.drawText(
                0,
                0,
                w,
                h,
                Qt.AlignmentFlag.AlignCenter,
                "Wczytaj plik wideo/audio lub projekt VOD, aby zobaczyć oś czasu",
            )
            return

        # Top 20px: ruler bar #181825
        painter.fillRect(0, 0, w, 20, QColor("#181825"))
        painter.setPen(QPen(QColor("#45475a"), 1))
        painter.drawLine(0, 20, w, 20)

        span = self._view_end_ms - self._view_start_ms
        if span > 0:
            num_ticks = 7
            for i in range(num_ticks + 1):
                tick_x = int(i * (w / num_ticks))
                tick_ms = self._x_to_ms(tick_x, w)
                painter.setPen(QPen(QColor("#6c7086"), 1))
                painter.drawLine(tick_x, 15, tick_x, 20)
                
                label = _format_ruler_ms(tick_ms)
                painter.setPen(QColor("#bac2de"))
                painter.drawText(tick_x - 30, 0, 60, 15, Qt.AlignmentFlag.AlignCenter, label)

        # Below 20px (y = 20..h): waveform, clips, selection, playhead
        waveform_rect_h = h - 20

        # Draw clips as semi-transparent #a6e3a1 (alpha 45) rectangles
        clip_brush = QColor("#a6e3a1")
        clip_brush.setAlpha(45)
        painter.setBrush(QBrush(clip_brush))
        painter.setPen(Qt.PenStyle.NoPen)
        for clip in self._clips:
            x_start = self._ms_to_x(clip.start_ms, w)
            x_end = self._ms_to_x(clip.end_ms, w)
            painter.drawRect(x_start, 24, max(2, x_end - x_start), waveform_rect_h - 8)

        # Draw selection range [in_ms, out_ms] in #89b4fa (alpha 70)
        if self._out_ms > self._in_ms:
            x_in = self._ms_to_x(self._in_ms, w)
            x_out = self._ms_to_x(self._out_ms, w)
            sel_color = QColor("#89b4fa")
            sel_color.setAlpha(70)
            painter.fillRect(x_in, 20, max(2, x_out - x_in), waveform_rect_h, QBrush(sel_color))

        # Draw waveform
        if self._waveform:
            num_bars = len(self._waveform)
            bar_width = max(1.0, w / num_bars)
            for i, amp in enumerate(self._waveform):
                x = int(i * bar_width)
                bar_h = int(amp * (waveform_rect_h * 0.7))
                y = int(20 + (waveform_rect_h - bar_h) / 2)
                
                bar_ms = self._x_to_ms(x, w)
                color = QColor("#89b4fa") if self._in_ms <= bar_ms <= self._out_ms else QColor("#585b70")
                painter.setPen(QPen(color, 1))
                painter.drawLine(x, y, x, y + bar_h)

        # Draw active selection range In / Out handles (at least 2px wide)
        x_in = self._ms_to_x(self._in_ms, w)
        x_out = self._ms_to_x(self._out_ms, w)
        
        # In handle #a6e3a1, width 3
        painter.setPen(QPen(QColor("#a6e3a1"), 3))
        painter.drawLine(x_in, 20, x_in, h)
        
        # Out handle #fab387, width 3
        painter.setPen(QPen(QColor("#fab387"), 3))
        painter.drawLine(x_out, 20, x_out, h)

        # Draw playhead line at _position_ms in #f38ba8 (2px)
        x_pos = self._ms_to_x(self._position_ms, w)
        painter.setPen(QPen(QColor("#f38ba8"), 2))
        painter.drawLine(x_pos, 0, x_pos, h)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._duration_ms > 0:
            w = self.width()
            x = event.position().x()
            x_in = self._ms_to_x(self._in_ms, w)
            x_out = self._ms_to_x(self._out_ms, w)

            if abs(x - x_in) <= 8:
                self._drag_mode = "in"
            elif abs(x - x_out) <= 8:
                self._drag_mode = "out"
            else:
                self._drag_mode = "seek"
                pos = self._x_to_ms(int(x), w)
                self.seek_requested.emit(pos)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if event.buttons() & Qt.MouseButton.LeftButton and self._duration_ms > 0:
            w = self.width()
            x = int(event.position().x())
            ms = self._x_to_ms(x, w)

            if self._drag_mode == "in":
                new_in = max(0, min(ms, self._out_ms - 100))
                self.range_changed.emit(new_in, self._out_ms)
            elif self._drag_mode == "out":
                new_out = max(self._in_ms + 100, min(ms, self._duration_ms))
                self.range_changed.emit(self._in_ms, new_out)
            elif self._drag_mode == "seek":
                pos = self._x_to_ms(x, w)
                self.seek_requested.emit(pos)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        self._drag_mode = None
