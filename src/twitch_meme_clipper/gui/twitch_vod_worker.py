import logging
from pathlib import Path

from PySide6.QtCore import QThread, Signal

from twitch_meme_clipper.media.twitch_downloader import (
    build_chat_download_command,
    build_media_download_command,
    extract_progress_percent,
    run_download_command,
)

logger = logging.getLogger(__name__)


class TwitchDownloadWorker(QThread):
    progress_percent = Signal(int)
    progress_text = Signal(str)
    finished_downloads = Signal(dict)
    error = Signal(str)

    def __init__(
        self,
        vod_id: str,
        project_dir: Path,
        download_chat: bool,
        download_audio: bool,
        download_video: bool,
        cli_bin: str = "TwitchDownloaderCLI",
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.vod_id = vod_id
        self.project_dir = project_dir
        self.download_chat = download_chat
        self.download_audio = download_audio
        self.download_video = download_video
        self.cli_bin = cli_bin
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True
        logger.info("Cancellation requested for TwitchDownloadWorker VOD %s", self.vod_id)

    def run(self) -> None:
        logger.info("Starting TwitchDownloadWorker for VOD %s in %s", self.vod_id, self.project_dir)
        try:
            self.project_dir.mkdir(parents=True, exist_ok=True)
            results: dict[str, str | None] = {
                "chat_path": None,
                "audio_path": None,
                "video_path": None,
            }

            steps = []
            if self.download_chat:
                chat_path = self.project_dir / f"{self.vod_id}_chat.json"
                steps.append(("chat", chat_path, build_chat_download_command(self.vod_id, chat_path, self.cli_bin)))
            if self.download_audio:
                audio_path = self.project_dir / f"{self.vod_id}_audio.m4a"
                steps.append(("audio", audio_path, build_media_download_command(self.vod_id, audio_path, self.cli_bin)))
            if self.download_video:
                video_path = self.project_dir / f"{self.vod_id}_video.mp4"
                steps.append(("video", video_path, build_media_download_command(self.vod_id, video_path, self.cli_bin)))

            total_steps = len(steps)
            if total_steps == 0:
                if not self._cancelled:
                    self.finished_downloads.emit(results)
                return

            for step_idx, (step_type, target_path, cmd) in enumerate(steps):
                if self._cancelled:
                    logger.info("TwitchDownloadWorker cancelled before step %s", step_type)
                    return

                self.progress_percent.emit(-1)
                step_name_map = {"chat": "czatu", "audio": "audio", "video": "wideo"}
                step_desc = step_name_map.get(step_type, step_type)
                self.progress_text.emit(f"[{step_idx + 1}/{total_steps}] Pobieranie {step_desc} do {target_path.name}...")

                def make_on_output(s_idx: int, t_steps: int):
                    def on_output(line: str) -> None:
                        if self._cancelled:
                            return
                        pct = extract_progress_percent(line)
                        if pct is not None:
                            overall = int(((s_idx + pct / 100.0) / t_steps) * 100)
                            self.progress_percent.emit(overall)
                        if line:
                            self.progress_text.emit(line)
                    return on_output

                run_download_command(cmd, on_output=make_on_output(step_idx, total_steps))

                if self._cancelled:
                    logger.info("TwitchDownloadWorker cancelled during step %s", step_type)
                    return

                if step_type == "chat":
                    results["chat_path"] = str(target_path)
                elif step_type == "audio":
                    results["audio_path"] = str(target_path)
                elif step_type == "video":
                    results["video_path"] = str(target_path)

            if self._cancelled:
                logger.info("TwitchDownloadWorker cancelled at finish")
                return

            self.progress_percent.emit(100)
            logger.info("TwitchDownloadWorker finished successfully: %s", results)
            self.finished_downloads.emit(results)
        except Exception as exc:
            if self._cancelled:
                logger.info("TwitchDownloadWorker encountered exception after cancellation: %s", exc)
                return
            logger.exception("TwitchDownloadWorker failed")
            self.error.emit(str(exc))
