from pathlib import Path

from PySide6.QtCore import QThread, Signal

from twitch_meme_clipper.media.waveform import extract_waveform


class WaveformWorker(QThread):
    waveform_ready = Signal(list)
    error = Signal(str)

    def __init__(self, path: Path, num_samples: int = 400, parent=None) -> None:
        super().__init__(parent)
        self.path = path
        self.num_samples = num_samples

    def run(self) -> None:
        try:
            samples = extract_waveform(self.path, num_samples=self.num_samples)
            float_samples = [float(s) for s in samples]
            self.waveform_ready.emit(float_samples)
        except Exception as e:  # noqa: BLE001
            self.error.emit(str(e))
