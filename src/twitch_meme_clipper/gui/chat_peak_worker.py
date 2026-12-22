import logging
from pathlib import Path

from PySide6.QtCore import QThread, Signal

from twitch_meme_clipper.chat.peak_detector import detect_peaks_from_chat_file

logger = logging.getLogger(__name__)


class ChatPeakWorker(QThread):
    peaks_ready = Signal(list)
    error = Signal(str)

    def __init__(
        self,
        chat_path: Path,
        window_sec: int = 5,
        min_unique_users: int = 3,
        max_peaks: int = 20,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.chat_path = chat_path
        self.window_sec = window_sec
        self.min_unique_users = min_unique_users
        self.max_peaks = max_peaks

    def run(self) -> None:
        logger.info("Starting ChatPeakWorker for %s", self.chat_path)
        try:
            peaks = detect_peaks_from_chat_file(
                self.chat_path,
                window_sec=self.window_sec,
                min_unique_users=self.min_unique_users,
                max_peaks=self.max_peaks,
            )
            logger.info("ChatPeakWorker found %d peaks", len(peaks))
            self.peaks_ready.emit(peaks)
        except Exception as e:
            logger.exception("ChatPeakWorker failed")
            self.error.emit(str(e))
