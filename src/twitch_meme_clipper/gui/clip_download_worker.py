import logging
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QThread, Signal

from twitch_meme_clipper.media.twitch_downloader import (
    build_trimmed_media_download_command,
    extract_progress_percent,
    run_download_command,
)

logger = logging.getLogger(__name__)


@dataclass
class ClipDownloadJob:
    vod_id: str
    clip_id: str
    clip_title: str
    output_path: Path
    start_ms: int
    end_ms: int


class ClipDownloadBatchWorker(QThread):
    progress = Signal(int, int, int, str)  # idx_1based, total, overall_percent, detail
    clip_downloaded = Signal(str, str)     # clip_id, output_path_str
    clip_error = Signal(str, str)          # clip_id, error_msg
    finished_batch = Signal(int, int)      # ok, failed

    def __init__(
        self,
        jobs: list[ClipDownloadJob],
        cli_bin: str = "TwitchDownloaderCLI",
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.jobs = jobs
        self.cli_bin = cli_bin
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True

    def run(self) -> None:
        logger.info("Starting ClipDownloadBatchWorker with %d jobs", len(self.jobs))
        total = len(self.jobs)
        ok_count = 0
        failed_count = 0

        for idx, job in enumerate(self.jobs, start=1):
            if self._cancelled:
                logger.info("ClipDownloadBatchWorker cancelled")
                break

            detail = f"Pobieranie: {job.clip_title} [{idx}/{total}]"
            self.progress.emit(idx, total, int(((idx - 1) / total) * 100), detail)

            try:
                job.output_path.parent.mkdir(parents=True, exist_ok=True)
                cmd = build_trimmed_media_download_command(
                    job.vod_id,
                    job.output_path,
                    job.start_ms,
                    job.end_ms,
                    cli_bin=self.cli_bin,
                )

                current_idx = idx
                current_job = job

                def handle_output(line: str, curr_i=current_idx, j=current_job) -> None:
                    pct = extract_progress_percent(line)
                    job_weight = 100.0 / total
                    base_pct = ((curr_i - 1) / total) * 100.0
                    current_overall = int(
                        base_pct + (pct * job_weight / 100.0)
                        if pct is not None and pct >= 0
                        else base_pct
                    )
                    self.progress.emit(
                        curr_i, total, current_overall, f"{j.clip_title} — {line.strip()}"
                    )

                run_download_command(cmd, on_output=handle_output)
                self.clip_downloaded.emit(job.clip_id, str(job.output_path.resolve()))
                ok_count += 1
                logger.info("Successfully downloaded job %d/%d for clip %s", idx, total, job.clip_id)
            except Exception as exc:
                logger.exception("Failed download job for clip %s", job.clip_id)
                self.clip_error.emit(job.clip_id, str(exc))
                failed_count += 1

        self.finished_batch.emit(ok_count, failed_count)
        logger.info("ClipDownloadBatchWorker finished batch: ok=%d, failed=%d", ok_count, failed_count)


# Thin compatibility wrapper
class ClipDownloadWorker(QThread):
    progress_text = Signal(str)
    finished_clip = Signal(str, str)
    error = Signal(str)

    def __init__(
        self,
        vod_id: str,
        clip_id: str,
        output_path: Path,
        start_ms: int,
        end_ms: int,
        cli_bin: str = "TwitchDownloaderCLI",
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.batch_worker = ClipDownloadBatchWorker(
            [
                ClipDownloadJob(
                    vod_id=vod_id,
                    clip_id=clip_id,
                    clip_title="Clip",
                    output_path=output_path,
                    start_ms=start_ms,
                    end_ms=end_ms,
                )
            ],
            cli_bin=cli_bin,
            parent=parent,
        )
        self.batch_worker.progress.connect(lambda idx, tot, pct, det: self.progress_text.emit(det))
        self.batch_worker.clip_downloaded.connect(self.finished_clip.emit)
        self.batch_worker.clip_error.connect(lambda cid, err: self.error.emit(err))

    def run(self) -> None:
        self.batch_worker.run()
