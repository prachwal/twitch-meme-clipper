from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtCore import QThread, Signal

from twitch_meme_clipper.media.ffprobe import probe_media

logger = logging.getLogger(__name__)


class MediaProbeWorker(QThread):
    """Background worker that probes media duration/streams with ffprobe without blocking GUI."""

    probed = Signal(object)  # MediaInfo
    error = Signal(str)

    def __init__(self, path: Path, ffprobe_bin: str = "ffprobe", parent=None) -> None:
        super().__init__(parent)
        self.path = path
        self.ffprobe_bin = ffprobe_bin

    def run(self) -> None:
        try:
            logger.info("MediaProbeWorker probing %s", self.path)
            info = probe_media(self.path, ffprobe_bin=self.ffprobe_bin)
            if not self.isInterruptionRequested():
                self.probed.emit(info)
        except Exception as exc:
            logger.exception("MediaProbeWorker failed for %s", self.path)
            if not self.isInterruptionRequested():
                self.error.emit(str(exc))
