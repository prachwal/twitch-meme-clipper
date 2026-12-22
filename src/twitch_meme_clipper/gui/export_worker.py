import logging
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QThread, Signal

from twitch_meme_clipper.media.ffmpeg_cutter import cut_clip
from twitch_meme_clipper.models import ClipSegment

logger = logging.getLogger(__name__)


@dataclass
class ExportJob:
    clip: ClipSegment
    input_path: Path
    output_path: Path
    accurate: bool


class ExportWorker(QThread):
    progress = Signal(int, int, str)  # current, total, title
    clip_exported = Signal(str, str)  # clip_id, output_path
    error = Signal(str)
    finished_all = Signal()

    def __init__(self, jobs: list[ExportJob], parent=None) -> None:
        super().__init__(parent)
        self.jobs = jobs
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True

    def run(self) -> None:
        logger.info("Starting ExportWorker with %d jobs", len(self.jobs))
        total = len(self.jobs)
        for idx, job in enumerate(self.jobs, start=1):
            if self._cancelled:
                logger.info("ExportWorker cancelled by user")
                break
            self.progress.emit(idx, total, job.clip.title)
            try:
                cut_clip(
                    input_path=job.input_path,
                    output_path=job.output_path,
                    start_ms=job.clip.start_ms,
                    end_ms=job.clip.end_ms,
                    accurate=job.accurate,
                )
                self.clip_exported.emit(job.clip.id, str(job.output_path))
            except Exception as e:
                logger.exception("Export job failed for '%s'", job.clip.title)
                self.error.emit(f"Błąd eksportu '{job.clip.title}': {e}")
        logger.info("ExportWorker finished all jobs")
        self.finished_all.emit()
