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
    QPushButton,
    QVBoxLayout,
)

from twitch_meme_clipper.media.twitch_downloader import (
    parse_twitch_vod_id,
    resolve_twitch_downloader_cli,
)
from twitch_meme_clipper.models import ClipProject
from twitch_meme_clipper.storage.project_io import load_project, save_project

logger = logging.getLogger(__name__)


class TwitchVodDialog(QDialog):
    def __init__(
        self,
        parent=None,
        initial_vod_url: str = "",
        existing_project_path: Path | None = None,
    ) -> None:
        super().__init__(parent)
        self.setModal(True)
        self.setMinimumWidth(520)

        self._existing_project_path = existing_project_path
        self._result_project: tuple[ClipProject, Path] | None = None
        self._download_request_dict: dict | None = None

        self._init_ui(initial_vod_url, existing_project_path)

    def _init_ui(self, initial_vod_url: str, existing_project_path: Path | None) -> None:
        layout = QVBoxLayout(self)

        is_update = existing_project_path is not None
        has_existing_chat = False
        has_existing_audio = False
        has_existing_video = False
        if is_update and existing_project_path is not None:
            self.setWindowTitle("Pobierz / uzupełnij zasoby projektu")
            try:
                proj = load_project(existing_project_path)
                if proj.vod_url and not initial_vod_url:
                    initial_vod_url = proj.vod_url
                elif proj.vod_id and not initial_vod_url:
                    initial_vod_url = proj.vod_id
                has_existing_chat = bool(proj.chat_path and Path(proj.chat_path).exists())
                has_existing_audio = bool(proj.audio_path and Path(proj.audio_path).exists())
                has_existing_video = bool(proj.video_path and Path(proj.video_path).exists())
            except Exception as exc:  # noqa: BLE001
                logger.debug("Failed reading existing project: %s", exc)
        else:
            self.setWindowTitle("Nowy projekt z Twitch VOD")

        grid = QGridLayout()

        grid.addWidget(QLabel("Twitch VOD URL / ID:"), 0, 0)
        self.url_edit = QLineEdit(initial_vod_url)
        self.url_edit.setPlaceholderText(
            "https://www.twitch.tv/videos/1234567890 lub ID VOD"
        )
        if is_update and initial_vod_url:
            # If editing existing project with known VOD ID, can keep editable or read-only; requirement says: "pre-fill url_edit (read-only or editable if empty)"
            self.url_edit.setReadOnly(False)
        grid.addWidget(self.url_edit, 0, 1, 1, 2)

        grid.addWidget(QLabel("Katalog projektu:"), 1, 0)
        settings = QSettings("TwitchMemeClipper", "App")
        default_proj = settings.value("default_projects_dir", str(Path.cwd() / "projects"))
        
        if is_update and existing_project_path:
            default_proj = existing_project_path.parent.parent

        self.dir_edit = QLineEdit(str(default_proj))
        if is_update:
            self.dir_edit.setEnabled(False)
        grid.addWidget(self.dir_edit, 1, 1)

        self.browse_dir_btn = QPushButton("Przeglądaj...")
        self.browse_dir_btn.clicked.connect(self._browse_dir)
        if is_update:
            self.browse_dir_btn.setEnabled(False)
        grid.addWidget(self.browse_dir_btn, 1, 2)

        self.chk_chat = QCheckBox("Pobierz czat (chat.json)")
        self.chk_chat.setChecked(not has_existing_chat if is_update else True)
        grid.addWidget(self.chk_chat, 2, 1, 1, 2)

        self.chk_audio = QCheckBox("Pobierz audio (audio.m4a)")
        self.chk_audio.setChecked(not has_existing_audio if is_update else True)
        grid.addWidget(self.chk_audio, 3, 1, 1, 2)

        self.chk_video = QCheckBox("Pobierz wideo (video.mp4)")
        self.chk_video.setChecked((not has_existing_video) if is_update else False)
        grid.addWidget(self.chk_video, 4, 1, 1, 2)

        grid.addWidget(QLabel("TwitchDownloaderCLI:"), 5, 0)
        saved_cli = settings.value("twitch_downloader_cli", "")
        default_cli = resolve_twitch_downloader_cli(saved_cli if isinstance(saved_cli, str) else None)
        self.cli_edit = QLineEdit(default_cli)
        grid.addWidget(self.cli_edit, 5, 1)

        self.browse_cli_btn = QPushButton("Przeglądaj...")
        self.browse_cli_btn.clicked.connect(self._browse_cli)
        grid.addWidget(self.browse_cli_btn, 5, 2)

        layout.addLayout(grid)

        btn_layout = QHBoxLayout()
        self.btn_start = QPushButton(
            "Uruchom pobieranie w tle" if is_update else "Utwórz projekt i pobierz w tle"
        )
        self.btn_cancel = QPushButton("Anuluj")
        btn_layout.addStretch()
        btn_layout.addWidget(self.btn_start)
        btn_layout.addWidget(self.btn_cancel)
        layout.addLayout(btn_layout)

        self.btn_start.clicked.connect(self._on_start)
        self.btn_cancel.clicked.connect(self.reject)
        logger.info("TwitchVodDialog initialized (non-blocking mode, update=%s)", is_update)

    def created_project(self) -> tuple[ClipProject, Path] | None:
        return self._result_project

    def download_request(self) -> dict | None:
        return self._download_request_dict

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

        base_dir = Path(self.dir_edit.text().strip() or "projects")
        
        if self._existing_project_path:
            project_file = self._existing_project_path
            vod_dir = project_file.parent
            try:
                project = load_project(project_file)
                project.vod_id = vod_id
                project.vod_url = f"https://www.twitch.tv/videos/{vod_id}"
                save_project(project, project_file)
                logger.info("Updated existing project %s for VOD %s", project_file, vod_id)
            except Exception as exc:
                logger.exception("Failed to update project %s", project_file)
                QMessageBox.warning(self, "Błąd", f"Nie można zaktualizować projektu: {exc}")
                return
        else:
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
                logger.info("Created new project file for VOD %s at %s", vod_id, project_file)
            except Exception as exc:
                logger.exception("Failed to save project %s", project_file)
                QMessageBox.warning(self, "Błąd", f"Nie można zapisać projektu: {exc}")
                return

        self._result_project = (project, project_file)
        self._download_request_dict = {
            "project": project,
            "project_path": project_file,
            "vod_id": vod_id,
            "project_dir": vod_dir,
            "download_chat": self.chk_chat.isChecked(),
            "download_audio": self.chk_audio.isChecked(),
            "download_video": self.chk_video.isChecked(),
            "cli_bin": cli_bin,
        }

        self.accept()
