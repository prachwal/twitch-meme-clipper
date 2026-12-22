import logging
from pathlib import Path

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
)

from twitch_meme_clipper.gui.twitch_vod_worker import TwitchDownloadWorker
from twitch_meme_clipper.media.twitch_downloader import (
    parse_twitch_vod_id,
    resolve_twitch_downloader_cli,
)
from twitch_meme_clipper.models import ClipProject
from twitch_meme_clipper.storage.project_io import save_project

logger = logging.getLogger(__name__)


class TwitchVodDialog(QDialog):
    def __init__(self, parent=None, initial_vod_url: str = "") -> None:
        super().__init__(parent)
        self.setWindowTitle("Nowy projekt z Twitch VOD" if not initial_vod_url else "Pobierz ponownie VOD / zasoby")
        self.setModal(True)
        self.setMinimumWidth(520)

        self._result_project: tuple[ClipProject, Path] | None = None
        self._worker: TwitchDownloadWorker | None = None

        self._init_ui(initial_vod_url)

    def _init_ui(self, initial_vod_url: str = "") -> None:
        layout = QVBoxLayout(self)

        grid = QGridLayout()

        grid.addWidget(QLabel("Twitch VOD URL / ID:"), 0, 0)
        self.url_edit = QLineEdit(initial_vod_url)
        self.url_edit.setPlaceholderText(
            "https://www.twitch.tv/videos/1234567890 lub ID VOD"
        )
        grid.addWidget(self.url_edit, 0, 1, 1, 2)

        grid.addWidget(QLabel("Katalog projektu:"), 1, 0)
        settings = QSettings("TwitchMemeClipper", "App")
        default_proj = settings.value("default_projects_dir", str(Path.cwd() / "projects"))
        self.dir_edit = QLineEdit(str(default_proj))
        grid.addWidget(self.dir_edit, 1, 1)
        self.browse_dir_btn = QPushButton("Przeglądaj...")
        self.browse_dir_btn.clicked.connect(self._browse_dir)
        grid.addWidget(self.browse_dir_btn, 1, 2)

        self.chk_chat = QCheckBox("Pobierz czat (chat.json)")
        self.chk_chat.setChecked(True)
        grid.addWidget(self.chk_chat, 2, 1, 1, 2)

        self.chk_audio = QCheckBox("Pobierz audio (audio.m4a)")
        self.chk_audio.setChecked(True)
        grid.addWidget(self.chk_audio, 3, 1, 1, 2)

        self.chk_video = QCheckBox("Pobierz wideo (video.mp4)")
        self.chk_video.setChecked(False)
        grid.addWidget(self.chk_video, 4, 1, 1, 2)

        grid.addWidget(QLabel("TwitchDownloaderCLI:"), 5, 0)
        settings = QSettings("TwitchMemeClipper", "App")
        saved_cli = settings.value("twitch_downloader_cli", "")
        default_cli = resolve_twitch_downloader_cli(saved_cli if isinstance(saved_cli, str) else None)
        self.cli_edit = QLineEdit(default_cli)
        grid.addWidget(self.cli_edit, 5, 1)
        self.browse_cli_btn = QPushButton("Przeglądaj...")
        self.browse_cli_btn.clicked.connect(self._browse_cli)
        grid.addWidget(self.browse_cli_btn, 5, 2)

        layout.addLayout(grid)

        self.status_label = QLabel("Gotowy")
        layout.addWidget(self.status_label)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setTextVisible(True)
        layout.addWidget(self.progress_bar)

        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setMaximumHeight(140)
        layout.addWidget(self.log_view)

        btn_layout = QHBoxLayout()
        self.btn_start = QPushButton("Utwórz projekt i pobierz")
        self.btn_cancel = QPushButton("Anuluj")
        btn_layout.addStretch()
        btn_layout.addWidget(self.btn_start)
        btn_layout.addWidget(self.btn_cancel)
        layout.addLayout(btn_layout)

        self.btn_start.clicked.connect(self._on_start)
        self.btn_cancel.clicked.connect(self.reject)
        logger.info("TwitchVodDialog initialized")

    def created_project(self) -> tuple[ClipProject, Path] | None:
        return self._result_project

    def _browse_dir(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Wybierz katalog projektów")
        if d:
            self.dir_edit.setText(d)
            logger.info("Selected project directory: %s", d)

    def _browse_cli(self) -> None:
        f, _ = QFileDialog.getOpenFileName(
            self, "Wybierz TwitchDownloaderCLI", "", "Executables (*.exe);;All Files (*)"
        )
        if f:
            self.cli_edit.setText(f)
            settings = QSettings("TwitchMemeClipper", "App")
            settings.setValue("twitch_downloader_cli", f)
            logger.info("Selected and saved TwitchDownloaderCLI path in QSettings: %s", f)

    def _on_start(self) -> None:
        url_text = self.url_edit.text()
        try:
            vod_id = parse_twitch_vod_id(url_text)
        except ValueError as exc:
            logger.warning("Invalid VOD URL/ID entered: %r", url_text)
            QMessageBox.warning(self, "Błąd", str(exc))
            return

        cli_bin = self.cli_edit.text().strip() or "TwitchDownloaderCLI"
        if Path(cli_bin).is_file() or resolve_twitch_downloader_cli(cli_bin):
            settings = QSettings("TwitchMemeClipper", "App")
            settings.setValue("twitch_downloader_cli", cli_bin)
            logger.info("Saved valid TwitchDownloaderCLI path to QSettings: %s", cli_bin)

        base_dir = Path(self.dir_edit.text().strip() or "projects")
        vod_dir = base_dir / f"vod_{vod_id}"
        project_file = vod_dir / "project.clipproj.json"

        project = ClipProject(
            vod_id=vod_id,
            vod_url=f"https://www.twitch.tv/videos/{vod_id}",
            source_media_path="",
        )
        try:
            vod_dir.mkdir(parents=True, exist_ok=True)
            save_project(project, project_file)
            logger.info("Created project file for VOD %s at %s", vod_id, project_file)
        except Exception as exc:
            logger.exception("Failed to save project %s", project_file)
            QMessageBox.warning(self, "Błąd", f"Nie można zapisać projektu: {exc}")
            return

        self._result_project = (project, project_file)
        self.log_view.appendPlainText(f"Utworzono projekt: {project_file}")

        do_chat = self.chk_chat.isChecked()
        do_audio = self.chk_audio.isChecked()
        do_video = self.chk_video.isChecked()

        if not (do_chat or do_audio or do_video):
            logger.info("No downloads requested, accepting dialog for VOD %s", vod_id)
            self.accept()
            return

        self.btn_start.setEnabled(False)
        self.url_edit.setEnabled(False)
        self.dir_edit.setEnabled(False)
        self.cli_edit.setEnabled(False)
        self.progress_bar.setRange(0, 0)
        self.status_label.setText("Uruchamianie pobierania...")

        logger.info("Starting TwitchDownloadWorker for VOD %s", vod_id)
        self._worker = TwitchDownloadWorker(
            vod_id=vod_id,
            project_dir=vod_dir,
            download_chat=do_chat,
            download_audio=do_audio,
            download_video=do_video,
            cli_bin=cli_bin,
            parent=self,
        )
        self._worker.progress_text.connect(self._on_progress_text)
        self._worker.progress_percent.connect(self._on_progress_percent)
        self._worker.finished_downloads.connect(
            lambda res: self._on_downloads_finished(project, project_file, res)
        )
        self._worker.error.connect(self._on_download_error)
        self._worker.start()

    def _on_progress_percent(self, val: int) -> None:
        if val < 0:
            self.progress_bar.setRange(0, 0)
        else:
            self.progress_bar.setRange(0, 100)
            self.progress_bar.setValue(val)

    def _on_progress_text(self, text: str) -> None:
        self.status_label.setText(text[:80])
        self.log_view.appendPlainText(text)

    def _on_downloads_finished(
        self, project: ClipProject, project_file: Path, results: dict
    ) -> None:
        logger.info("TwitchVodDialog downloads finished successfully for VOD %s", project.vod_id)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(100)
        self.status_label.setText("Zakończono")
        project.chat_path = results.get("chat_path")
        project.audio_path = results.get("audio_path")
        project.video_path = results.get("video_path")
        project.source_media_path = (
            results.get("video_path") or results.get("audio_path") or ""
        )

        try:
            save_project(project, project_file)
        except Exception as exc:
            logger.exception("Failed to save updated project %s", project_file)
            QMessageBox.warning(self, "Błąd", f"Nie można zapisać zaktualizowanego projektu: {exc}")

        self._result_project = (project, project_file)
        self.log_view.appendPlainText(f"Pobieranie zakończone pomyślnie. Zapisano: {project_file}")
        self.accept()

    def _on_download_error(self, err_msg: str) -> None:
        logger.exception("TwitchVodDialog download error: %s", err_msg)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.status_label.setText("Błąd pobierania")
        self.btn_start.setEnabled(True)
        self.url_edit.setEnabled(True)
        self.dir_edit.setEnabled(True)
        self.cli_edit.setEnabled(True)
        self.log_view.appendPlainText(f"Błąd: {err_msg}")
        QMessageBox.warning(self, "Błąd pobierania", err_msg)
