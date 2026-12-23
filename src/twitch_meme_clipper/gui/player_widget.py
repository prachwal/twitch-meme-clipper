from pathlib import Path

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtMultimediaWidgets import QVideoWidget
from PySide6.QtWidgets import QFrame, QLabel, QStackedWidget, QVBoxLayout, QWidget


class PlayerWidget(QWidget):
    position_changed = Signal(int)
    duration_changed = Signal(int)
    playback_state_changed = Signal(bool)  # True when playing

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._loop_enabled: bool = False
        self._loop_start_ms: int | None = None
        self._loop_end_ms: int | None = None

        self.player = QMediaPlayer(self)
        self.audio_output = QAudioOutput(self)
        self.player.setAudioOutput(self.audio_output)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self.stack = QStackedWidget(self)
        
        self.placeholder_label = QLabel("Wczytaj plik wideo/audio lub projekt Twitch VOD", self)
        self.placeholder_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.placeholder_label.setWordWrap(True)
        self.placeholder_label.setFrameStyle(QFrame.Shape.StyledPanel | QFrame.Shadow.Raised)
        
        self.video_widget = QVideoWidget(self)
        self.player.setVideoOutput(self.video_widget)

        self.stack.addWidget(self.placeholder_label)  # Index 0
        self.stack.addWidget(self.video_widget)      # Index 1
        self.stack.setCurrentIndex(0)

        layout.addWidget(self.stack)

        # Signals connections
        self.player.positionChanged.connect(self._on_position_changed)
        self.player.durationChanged.connect(lambda dur: self.duration_changed.emit(int(dur)))
        self.player.playbackStateChanged.connect(self._on_playback_state_changed)

    def set_media_mode(self, has_video: bool, title: str = "") -> None:
        if has_video:
            self.stack.setCurrentWidget(self.video_widget)
        else:
            txt = f"Tryb audio\n{title}" if title else "Wczytaj plik wideo/audio lub projekt Twitch VOD"
            self.placeholder_label.setText(txt)
            self.stack.setCurrentWidget(self.placeholder_label)

    def load_file(self, path: Path) -> None:
        self.player.setSource(QUrl.fromLocalFile(str(path)))

    def clear_media(self) -> None:
        self.player.stop()
        self.player.setSource(QUrl())
        self.set_media_mode(False, "")

    def play(self) -> None:
        self.player.play()

    def pause(self) -> None:
        self.player.pause()

    def toggle_play(self) -> None:
        if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.pause()
        else:
            self.play()

    def seek_ms(self, ms: int) -> None:
        clamped = max(0, ms)
        self.player.setPosition(clamped)

    def set_volume(self, percent: int) -> None:
        val = max(0.0, min(1.0, percent / 100.0))
        self.audio_output.setVolume(val)

    def set_loop_enabled(self, enabled: bool) -> None:
        self._loop_enabled = enabled

    def set_loop_range(self, start_ms: int | None, end_ms: int | None) -> None:
        self._loop_start_ms = start_ms
        self._loop_end_ms = end_ms

    def position_ms(self) -> int:
        return self.player.position()

    def duration_ms(self) -> int:
        return self.player.duration()

    def _on_position_changed(self, pos: int) -> None:
        ipos = int(pos)
        if (
            self._loop_enabled
            and self._loop_end_ms is not None
            and ipos >= self._loop_end_ms
        ):
            target = self._loop_start_ms if self._loop_start_ms is not None else 0
            self.player.setPosition(target)
        self.position_changed.emit(ipos)

    def _on_playback_state_changed(self, state: QMediaPlayer.PlaybackState) -> None:
        is_playing = state == QMediaPlayer.PlaybackState.PlayingState
        self.playback_state_changed.emit(is_playing)
