import logging
import re
import shutil
import subprocess
import sys
import uuid
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QAction, QDesktopServices, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QSplitter,
    QStyle,
    QTabWidget,
    QToolBar,
    QVBoxLayout,
    QWidget,
)

from twitch_meme_clipper import __version__
from twitch_meme_clipper.ai.meme_evaluator import approve_clip, invalidate_approval_if_changed
from twitch_meme_clipper.gui.active_tasks_panel import ActiveTasksPanel
from twitch_meme_clipper.gui.ai_panel import AiPanel
from twitch_meme_clipper.gui.ai_worker import AiBatchWorker, AiWorker
from twitch_meme_clipper.gui.chat_panel import ChatPanel
from twitch_meme_clipper.gui.chat_peak_worker import ChatPeakWorker
from twitch_meme_clipper.gui.clip_download_worker import (
    ClipDownloadBatchWorker,
    ClipDownloadJob,
)
from twitch_meme_clipper.gui.clips_panel import ClipsPanel
from twitch_meme_clipper.gui.error_handler import CentralErrorHandler
from twitch_meme_clipper.gui.export_worker import ExportJob, ExportWorker
from twitch_meme_clipper.gui.media_probe_worker import MediaProbeWorker
from twitch_meme_clipper.gui.playback_controls import PlaybackControlsWidget
from twitch_meme_clipper.gui.player_widget import PlayerWidget
from twitch_meme_clipper.gui.setup_panel import SetupPanel
from twitch_meme_clipper.gui.splash import (
    GITHUB_REPO_URL,
    AboutDialog,
    create_startup_splash,
    resolve_doc_path,
)
from twitch_meme_clipper.gui.twitch_publish_worker import TwitchPublishWorker
from twitch_meme_clipper.gui.twitch_vod_dialog import TwitchVodDialog
from twitch_meme_clipper.gui.twitch_vod_worker import TwitchDownloadWorker
from twitch_meme_clipper.models import (
    ClipProject,
    ClipSegment,
    MediaInfo,
    MemeAnalysis,
    TranscriptResult,
)
from twitch_meme_clipper.pipeline.publication import quantize_clip_bounds
from twitch_meme_clipper.storage.analysis_io import save_analysis_bundle
from twitch_meme_clipper.storage.project_io import load_project, save_project

logger = logging.getLogger(__name__)


def _sanitize_filename(name: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", name.strip()).strip("_")
    return cleaned[:60] or "clip"


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        logger.info("Initializing MainWindow")
        self.setWindowTitle(f"Twitch Meme Clipper v{__version__} — Edytor klipów")
        self.setMinimumSize(1180, 760)

        self.error_handler = CentralErrorHandler(self)
        self.error_handler.error_reported.connect(
            lambda t, m: self.statusBar().showMessage(f"{t}: {m.splitlines()[0]}", 8000)
        )

        self.current_media_path: Path | None = None
        self.media_info: MediaInfo | None = None
        self.clips: list[ClipSegment] = []
        self.project_path: Path | None = None
        self.current_project: ClipProject | None = None
        self.in_ms: int = 0
        self.out_ms: int = 5000
        self._previewing_clip_path: Path | None = None

        self._active_worker = None
        self._active_cancel_fn: Callable[[], None] | None = None
        self._active_ai_clip_id: str | None = None
        self.ai_worker: AiWorker | None = None
        self._ai_batch_worker: AiBatchWorker | None = None
        self.export_worker: ExportWorker | None = None

        self._init_ui()
        self._init_shortcuts()

    def _init_ui(self) -> None:
        style = self.style()

        # Menus
        file_menu = self.menuBar().addMenu("Plik")

        act_twitch_vod = QAction(
            style.standardIcon(QStyle.StandardPixmap.SP_DriveNetIcon),
            "Nowy projekt z Twitch VOD...",
            self,
        )
        act_twitch_vod.triggered.connect(self.open_twitch_vod_dialog)
        file_menu.addAction(act_twitch_vod)

        act_redownload = QAction(
            style.standardIcon(QStyle.StandardPixmap.SP_BrowserReload),
            "Pobierz ponownie audio/wideo...",
            self,
        )
        act_redownload.triggered.connect(self.redownload_project_media)
        file_menu.addAction(act_redownload)

        file_menu.addSeparator()

        act_open_file = QAction(
            style.standardIcon(QStyle.StandardPixmap.SP_DialogOpenButton),
            "Otwórz plik wideo/audio",
            self,
        )
        act_open_file.triggered.connect(self.open_file_dialog)
        file_menu.addAction(act_open_file)

        act_load_proj = QAction(
            style.standardIcon(QStyle.StandardPixmap.SP_DirOpenIcon),
            "Wczytaj projekt",
            self,
        )
        act_load_proj.triggered.connect(self.load_project_dialog)
        file_menu.addAction(act_load_proj)

        act_save_proj = QAction(
            style.standardIcon(QStyle.StandardPixmap.SP_DialogSaveButton),
            "Zapisz projekt",
            self,
        )
        act_save_proj.triggered.connect(self.save_project_dialog)
        file_menu.addAction(act_save_proj)

        file_menu.addSeparator()

        act_setup = QAction("Konfiguracja (Setup)", self)
        act_setup.triggered.connect(self.open_setup_tab)
        file_menu.addAction(act_setup)

        act_open_logs = QAction("Otwórz plik logów", self)
        act_open_logs.triggered.connect(self.open_logs_folder)
        file_menu.addAction(act_open_logs)

        help_menu = self.menuBar().addMenu("Pomoc")

        act_user_guide = QAction(
            style.standardIcon(QStyle.StandardPixmap.SP_DialogHelpButton),
            "Instrukcja obsługi (USER_GUIDE.md)",
            self,
        )
        act_user_guide.triggered.connect(self.open_user_guide)
        help_menu.addAction(act_user_guide)

        act_splash = QAction("Pokaż ekran powitalny", self)
        act_splash.triggered.connect(self.show_splash_screen)
        help_menu.addAction(act_splash)

        help_menu.addSeparator()

        act_about = QAction(f"O programie (v{__version__})...", self)
        act_about.triggered.connect(self.show_about_dialog)
        help_menu.addAction(act_about)

        # Toolbar
        toolbar = QToolBar("Główny pasek", self)
        self.addToolBar(toolbar)
        toolbar.addAction(act_twitch_vod)
        toolbar.addAction(act_redownload)
        toolbar.addSeparator()
        toolbar.addAction(act_open_file)
        toolbar.addAction(act_load_proj)
        toolbar.addAction(act_save_proj)

        act_open_folder = QAction(
            style.standardIcon(QStyle.StandardPixmap.SP_DirIcon),
            "Otwórz folder eksportu",
            self,
        )
        act_open_folder.triggered.connect(self.open_export_folder)
        toolbar.addAction(act_open_folder)

        # Central layout
        central_widget = QWidget(self)
        self.setCentralWidget(central_widget)
        outer_layout = QVBoxLayout(central_widget)
        outer_layout.setContentsMargins(6, 6, 6, 6)

        splitter = QSplitter(Qt.Orientation.Horizontal, self)
        outer_layout.addWidget(splitter, stretch=1)

        # Left-most: ProjectsPanel
        from twitch_meme_clipper.gui.projects_panel import ProjectsPanel
        self.projects_panel = ProjectsPanel(self)
        self.projects_panel.project_selected.connect(lambda p: self.load_project_file(Path(p)))
        self.projects_panel.new_project_requested.connect(self.open_twitch_vod_dialog)
        self.projects_panel.redownload_project_requested.connect(self.redownload_project_media)
        self.projects_panel.delete_project_requested.connect(self.delete_project_dialog)

        left_panel_splitter = QSplitter(Qt.Orientation.Vertical, self)
        left_panel_splitter.addWidget(self.projects_panel)
        self.active_tasks_panel = ActiveTasksPanel(self)
        self.active_tasks_panel.cancel_task_requested.connect(self.cancel_task)
        left_panel_splitter.addWidget(self.active_tasks_panel)
        left_panel_splitter.setSizes([560, 140])

        splitter.addWidget(left_panel_splitter)

        # Left side: vertical splitter (top = player + controls, bottom = synchronized chat)
        left_splitter = QSplitter(Qt.Orientation.Vertical, self)

        player_container = QWidget(self)
        player_layout = QVBoxLayout(player_container)
        player_layout.setContentsMargins(0, 0, 0, 0)

        self.btn_back_to_vod = QPushButton("Powrót do pełnego VOD", self)
        self.btn_back_to_vod.setVisible(False)
        self.btn_back_to_vod.clicked.connect(self.back_to_full_vod)
        player_layout.addWidget(self.btn_back_to_vod)

        self.player_widget = PlayerWidget(self)
        player_layout.addWidget(self.player_widget, stretch=1)

        self.controls = PlaybackControlsWidget(self)
        player_layout.addWidget(self.controls)

        self.chat_panel = ChatPanel(self)

        left_splitter.addWidget(player_container)
        left_splitter.addWidget(self.chat_panel)
        left_splitter.setSizes([460, 260])

        splitter.addWidget(left_splitter)

        # Right side: QTabWidget
        self.right_tab_widget = QTabWidget(self)
        self.clips_panel = ClipsPanel(self)
        self.ai_panel = AiPanel(self)
        self.setup_panel = SetupPanel(self)

        self.right_tab_widget.addTab(self.clips_panel, "Klipy")
        self.right_tab_widget.addTab(self.ai_panel, "OpenRouter AI")
        self.right_tab_widget.addTab(self.setup_panel, "Setup")
        splitter.addWidget(self.right_tab_widget)
        splitter.setSizes([220, 620, 460])

        # Global TaskProgressWidget removed in favor of active_tasks_panel
        self._tasks: dict[str, tuple[object, Callable[[], None] | None]] = {}

        self.ai_panel.apply_settings(self.setup_panel.get_settings())
        self.setup_panel.settings_saved.connect(self.on_setup_saved)
        self.refresh_projects_list()

        # Playback & player connections
        self.controls.play_toggled.connect(self.player_widget.toggle_play)
        self.controls.seek_requested.connect(self.player_widget.seek_ms)
        self.controls.seek_relative_requested.connect(self.seek_relative)
        self.controls.volume_changed.connect(self.player_widget.set_volume)
        self.controls.loop_toggled.connect(self.on_main_loop_toggled)
        self.controls.set_in_clicked.connect(self.set_in_at_current)
        self.controls.set_out_clicked.connect(self.set_out_at_current)
        self.controls.range_changed.connect(self.on_range_changed)

        self.player_widget.position_changed.connect(self.controls.set_position_ms)
        self.player_widget.position_changed.connect(self.chat_panel.sync_to_position_ms)
        self.player_widget.duration_changed.connect(self.on_duration_changed)
        self.player_widget.playback_state_changed.connect(self.controls.set_playing)

        # Chat connections
        self.chat_panel.seek_requested.connect(self.player_widget.seek_ms)

        # ClipsPanel connections
        self.clips_panel.update_clip_bounds_requested.connect(self.update_clip_bounds)
        self.clips_panel.add_clip_requested.connect(self.add_clip)
        self.clips_panel.preview_publish_requested.connect(self.preview_publish_clip)
        self.clips_panel.set_clips_status_requested.connect(self.set_clips_status_batch)
        self.ai_panel.open_setup_requested.connect(self.open_setup_tab)
        self.clips_panel.detect_chat_params_requested.connect(self.detect_candidates_from_chat)
        self.clips_panel.clip_selected.connect(self.on_clip_selected)
        self.clips_panel.play_clip_requested.connect(self.play_clip)
        self.clips_panel.analyze_selected_ai_requested.connect(self.analyze_clip_with_ai)
        self.clips_panel.analyze_batch_requested.connect(self.analyze_clips_batch)

        self.clips_panel.download_clips_media_requested.connect(self.download_clips_media_batch)
        self.clips_panel.set_clips_status_requested.connect(self.set_clips_status_batch)
        self.clips_panel.delete_clips_requested.connect(self.delete_clips_batch)
        self.clips_panel.prune_rejected_requested.connect(self.prune_rejected_clips)
        self.clips_panel.export_clips_requested.connect(self.export_clips_batch)
        self.clips_panel.export_all_requested.connect(self.export_all_clips)

        # AI Panel connections
        self.ai_panel.transcribe_requested.connect(self.on_ai_transcribe_requested)
        self.ai_panel.apply_ai_range_requested.connect(self.on_apply_ai_range)
        self.ai_panel.save_result_requested.connect(self.on_save_ai_result)

        self.statusBar().showMessage("Gotowy — wczytaj plik, projekt lub pobierz Twitch VOD.")

    def _init_shortcuts(self) -> None:
        QShortcut(QKeySequence(Qt.Key.Key_Space), self, self.player_widget.toggle_play)
        QShortcut(QKeySequence(Qt.Key.Key_I), self, self.set_in_at_current)
        QShortcut(QKeySequence(Qt.Key.Key_O), self, self.set_out_at_current)
        QShortcut(
            QKeySequence(Qt.Key.Key_L),
            self,
            lambda: self.controls.set_loop_checked(not self.controls.chk_loop.isChecked()),
        )
        QShortcut(QKeySequence(Qt.Key.Key_Left), self, lambda: self.seek_relative(-1000))
        QShortcut(QKeySequence(Qt.Key.Key_Right), self, lambda: self.seek_relative(1000))
        QShortcut(QKeySequence("Shift+Left"), self, lambda: self.seek_relative(-5000))
        QShortcut(QKeySequence("Shift+Right"), self, lambda: self.seek_relative(5000))

    # --- Utility & Navigation ---

    def cancel_active_task(self) -> None:
        if self._active_cancel_fn:
            logger.info("User requested cancellation of active task")
            self._active_cancel_fn()
            self.statusBar().showMessage("Przerywanie bieżącej operacji...", 4000)

    def open_logs_folder(self) -> None:
        log_dir = Path("logs").resolve()
        log_dir.mkdir(parents=True, exist_ok=True)
        logger.info("Opening logs folder: %s", log_dir)
        if sys.platform == "win32":
            subprocess.Popen(["explorer", str(log_dir)])
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(log_dir)])
        else:
            subprocess.Popen(["xdg-open", str(log_dir)])

    def open_export_folder(self) -> None:
        if self.project_path:
            folder = self.project_path.parent / "clips"
        elif self.current_media_path:
            folder = self.current_media_path.parent / "clips"
        else:
            folder = Path("clips")
        folder.mkdir(parents=True, exist_ok=True)
        if sys.platform == "win32":
            subprocess.Popen(["explorer", str(folder.resolve())])

    def open_setup_tab(self) -> None:
        self.right_tab_widget.setCurrentWidget(self.setup_panel)

    def on_setup_saved(self, cfg: dict) -> None:
        self.ai_panel.apply_settings(cfg)
        self.statusBar().showMessage("Zapisano konfigurację", 4000)
        self.refresh_projects_list()

    # --- Media & Project Loading / Saving ---

    def open_file_dialog(self) -> None:
        path_str, _ = QFileDialog.getOpenFileName(
            self,
            "Otwórz plik wideo/audio",
            "",
            "Media Files (*.mp4 *.mkv *.m4a *.wav *.mov *.avi);;Wszystkie pliki (*.*)",
        )
        if path_str:
            self.load_media(Path(path_str))

    def load_media(
        self,
        path: Path,
        is_clip_preview: bool = False,
        cached_info: MediaInfo | None = None,
    ) -> None:
        logger.info("Loading media: %s (preview=%s, cached=%s)", path, is_clip_preview, cached_info is not None)
        if cached_info is not None and cached_info.path == str(path):
            self._apply_loaded_media(path, cached_info, is_clip_preview)
            return

        # Apply immediately with extension-based guess so GUI never freezes on ffprobe
        video_exts = {".mp4", ".mkv", ".mov", ".avi", ".webm", ".ts"}
        guess_video = path.suffix.lower() in video_exts
        placeholder_info = MediaInfo(
            path=str(path),
            duration_ms=0,
            has_video=guess_video,
            has_audio=True,
        )
        self._apply_loaded_media(path, placeholder_info, is_clip_preview)

        probe_task_id = f"probe_{uuid.uuid4().hex[:6]}"
        worker = MediaProbeWorker(path, parent=self)
        self._tasks[probe_task_id] = (worker, worker.requestInterruption)
        self.active_tasks_panel.add_task(
            probe_task_id,
            f"Analiza pliku ({path.name})",
            total=0,
            cancellable=False,
            detail="ffprobe w tle...",
        )

        def on_probed(info: MediaInfo) -> None:
            self.active_tasks_panel.finish_task(probe_task_id)
            self._tasks.pop(probe_task_id, None)
            if is_clip_preview and self._previewing_clip_path != path:
                return
            if not is_clip_preview and self.current_media_path != path:
                return
            self._apply_loaded_media(path, info, is_clip_preview, reload_player=False)
            if not is_clip_preview:
                self._autosave_project()

        def on_probe_err(msg: str) -> None:
            self.active_tasks_panel.finish_task(probe_task_id)
            self._tasks.pop(probe_task_id, None)
            self.error_handler.report("Błąd ffprobe", msg, show_dialog=False)

        worker.probed.connect(on_probed)
        worker.error.connect(on_probe_err)
        worker.finished.connect(worker.deleteLater)
        worker.start()

    def _apply_loaded_media(
        self,
        path: Path,
        info: MediaInfo,
        is_clip_preview: bool,
        reload_player: bool = True,
    ) -> None:
        if is_clip_preview:
            self._previewing_clip_path = path
            self.btn_back_to_vod.setVisible(True)
        else:
            self.current_media_path = path
            self.media_info = info
            self._previewing_clip_path = None
            self.btn_back_to_vod.setVisible(False)

        self.player_widget.set_media_mode(info.has_video, path.name)
        if reload_player:
            self.player_widget.load_file(path)

        dur = info.duration_ms or 60000
        self.controls.set_duration_ms(dur)
        if not is_clip_preview:
            self.in_ms = 0
            self.out_ms = min(5000, dur)
            self.controls.set_range_ms(self.in_ms, self.out_ms)
            self.clips_panel.update_selection(self.in_ms, self.out_ms)
            self.player_widget.set_loop_range(self.in_ms, self.out_ms)

        self.statusBar().showMessage(f"Załadowano: {path.name}", 5000)

    def back_to_full_vod(self) -> None:
        if self.current_media_path and self.current_media_path.exists():
            self.load_media(self.current_media_path, is_clip_preview=False)

    def open_twitch_vod_dialog(self) -> None:
        initial_url = (
            self.current_project.vod_url
            if self.current_project and self.current_project.vod_url
            else ""
        )
        self._run_twitch_vod_dialog(initial_url)

    def redownload_project_media(self, proj_path_str: str | None = None) -> None:
        target_path = Path(proj_path_str) if proj_path_str else self.project_path
        initial_url = ""
        if target_path and target_path.exists():
            try:
                proj = load_project(target_path)
                if proj.vod_url:
                    initial_url = proj.vod_url
            except Exception as exc:  # noqa: BLE001
                logger.debug("Could not read project vod_url: %s", exc)
        if not initial_url and self.current_project and self.current_project.vod_url:
            initial_url = self.current_project.vod_url
        self._run_twitch_vod_dialog(initial_url, existing_project_path=target_path)

    def refresh_projects_list(self) -> int:
        projects_dir_str = self.setup_panel.get_settings().get(
            "default_projects_dir", str(Path.cwd() / "projects")
        )
        projects_dir = Path(projects_dir_str)
        return self.projects_panel.refresh(projects_dir, self.project_path)

    def _run_twitch_vod_dialog(self, initial_url: str, existing_project_path: Path | None = None) -> None:
        logger.info("Opening Twitch VOD dialog (initial_url=%s, existing=%s)", initial_url, existing_project_path)
        dlg = TwitchVodDialog(self, initial_vod_url=initial_url, existing_project_path=existing_project_path)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            req = dlg.download_request()
            if req:
                proj_path = req["project_path"]
                is_already_open = (
                    self.project_path is not None
                    and self.project_path.resolve() == proj_path.resolve()
                )
                if not is_already_open:
                    self.load_project_file(proj_path)
                if req.get("download_chat") or req.get("download_audio") or req.get("download_video"):
                    self._start_vod_download(req)

    def cancel_task(self, task_id: str) -> None:
        if task_id in self._tasks:
            _worker, cancel_fn = self._tasks[task_id]
            if cancel_fn:
                try:
                    cancel_fn()
                except Exception as exc:  # noqa: BLE001
                    logger.debug("Error cancelling task: %s", exc)
            self.statusBar().showMessage(f"Anulowano zadanie {task_id}", 4000)

    def _start_vod_download(self, req: dict) -> None:
        task_id = f"vod_{uuid.uuid4().hex[:6]}"
        worker = TwitchDownloadWorker(
            vod_id=req["vod_id"],
            project_dir=req["project_dir"],
            download_chat=req["download_chat"],
            download_audio=req["download_audio"],
            download_video=req["download_video"],
            cli_bin=req["cli_bin"],
            parent=self,
        )
        self._tasks[task_id] = (worker, worker.cancel)
        self.active_tasks_panel.add_task(
            task_id, f"Pobieranie VOD {req['vod_id']}", total=100, cancellable=True, detail="Uruchamianie..."
        )

        def on_prog(pct: int, msg: str) -> None:
            self.active_tasks_panel.update_task(
                task_id, max(pct, 0), 100, detail=msg, percent=pct
            )

        def on_finished(results: dict) -> None:
            if task_id in self._tasks:
                del self._tasks[task_id]
            self.active_tasks_panel.finish_task(task_id)
            worker.deleteLater()

            proj_path = req["project_path"]
            try:
                proj = load_project(proj_path)
                if req.get("download_chat") and results.get("chat_path"):
                    proj.chat_path = results.get("chat_path")
                if req.get("download_audio") and results.get("audio_path"):
                    proj.audio_path = results.get("audio_path")
                if req.get("download_video") and results.get("video_path"):
                    proj.video_path = results.get("video_path")
                
                new_src = results.get("video_path") or results.get("audio_path")
                if new_src:
                    proj.source_media_path = new_src
                
                save_project(proj, proj_path)
                self.refresh_projects_list()
                if self.project_path and self.project_path.resolve() == proj_path.resolve():
                    self.load_project_file(proj_path)
                self.statusBar().showMessage("Pobieranie VOD zakończone sukcesem.", 5000)
            except Exception as exc:
                logger.exception("Failed to update project after VOD download")
                self.error_handler.report("Błąd zapisu projektu po pobraniu", exc)

        def on_error(msg: str) -> None:
            if task_id in self._tasks:
                del self._tasks[task_id]
            self.active_tasks_panel.finish_task(task_id)
            worker.deleteLater()
            self.error_handler.report("Błąd pobierania VOD", msg)

        worker.progress_percent.connect(lambda p: on_prog(p, getattr(worker, 'current_detail', '')))
        worker.progress_text.connect(lambda txt: self.active_tasks_panel.update_task(task_id, detail=txt))
        worker.finished_downloads.connect(on_finished)
        worker.error.connect(on_error)
        worker.start()

    def load_project_dialog(self) -> None:
        start_dir = self.setup_panel.get_settings().get(
            "default_projects_dir", str(Path.cwd() / "projects")
        )
        path_str, _ = QFileDialog.getOpenFileName(
            self,
            "Wczytaj projekt klipów",
            start_dir,
            "Projekt JSON (*.clipproj.json *.json);;Wszystkie pliki (*.*)",
        )
        if path_str:
            self.load_project_file(Path(path_str))

    def load_project_file(self, proj_path: Path) -> None:
        try:
            logger.info("Loading project from %s", proj_path)
            project = load_project(proj_path)
        except Exception as exc:
            logger.exception("Failed to load project %s", proj_path)
            self.error_handler.report("Błąd projektu", exc)
            return

        self.project_path = proj_path
        self.current_project = project
        self.clips = project.clips
        self.clips_panel.set_clips(self.clips)

        media_candidate = project.source_media_path or project.video_path or project.audio_path
        if media_candidate and Path(media_candidate).exists():
            self.load_media(
                Path(media_candidate),
                is_clip_preview=False,
                cached_info=project.media_info,
            )
        else:
            self.current_media_path = None
            self.player_widget.set_media_mode(False, f"VOD {project.vod_id or ''}")

        if project.chat_path and Path(project.chat_path).exists():
            count = self.chat_panel.load_chat_file(Path(project.chat_path))
            self.statusBar().showMessage(
                f"Wczytano projekt: {proj_path.name} ({len(self.clips)} klipów, {count} wiad. czatu)",
                6000,
            )
        else:
            self.chat_panel.clear()
            self.statusBar().showMessage(
                f"Wczytano projekt: {proj_path.name} ({len(self.clips)} klipów)", 5000
            )
        self.refresh_projects_list()

    def save_project_dialog(self) -> None:
        proj_dir = self.setup_panel.get_settings().get(
            "default_projects_dir", str(Path.cwd() / "projects")
        )
        default_path = (
            str(self.project_path)
            if self.project_path
            else str(Path(proj_dir) / "project.clipproj.json")
        )
        path_str, _ = QFileDialog.getSaveFileName(
            self,
            "Zapisz projekt",
            default_path,
            "Projekt JSON (*.clipproj.json *.json)",
        )
        if path_str:
            self.project_path = Path(path_str)
            self._save_current_project()

    def _save_current_project(self) -> None:
        if not self.project_path:
            return
        if self.current_project is None:
            self.current_project = ClipProject(
                source_media_path=str(self.current_media_path.resolve())
                if self.current_media_path
                else "",
                media_info=self.media_info,
                clips=self.clips,
            )
        else:
            self.current_project.clips = self.clips
            self.current_project.media_info = self.media_info or self.current_project.media_info
            if self.current_media_path:
                self.current_project.source_media_path = str(self.current_media_path.resolve())
        try:
            save_project(self.current_project, self.project_path)
            self.statusBar().showMessage(f"Zapisano projekt: {self.project_path.name}", 4000)
            self.refresh_projects_list()
        except Exception as exc:
            logger.exception("Failed to save project %s", self.project_path)
            self.error_handler.report("Błąd projektu", exc)

    def _autosave_project(self) -> None:
        if self.project_path and self.current_project:
            self._save_current_project()

    def delete_project_dialog(self, proj_path_str: str, mode: str | None = None) -> bool:
        proj_path = Path(proj_path_str)
        if not proj_path.exists():
            self.refresh_projects_list()
            return False

        proj_dir = proj_path.parent
        projects_root = Path(
            self.setup_panel.get_settings().get(
                "default_projects_dir", str(Path.cwd() / "projects")
            )
        ).resolve()
        can_delete_folder = (
            proj_dir.resolve() != projects_root
            and proj_dir.resolve() != Path.cwd().resolve()
        )

        chosen_mode = mode
        if chosen_mode is None:
            box = QMessageBox(self)
            box.setWindowTitle("Usuń projekt")
            box.setIcon(QMessageBox.Icon.Warning)
            box.setText(f"Czy na pewno chcesz usunąć projekt:\n{proj_dir.name} ({proj_path.name})?")
            btn_file = box.addButton("Tylko plik projektu", QMessageBox.ButtonRole.AcceptRole)
            btn_folder = (
                box.addButton("Cały folder z plikami", QMessageBox.ButtonRole.DestructiveRole)
                if can_delete_folder
                else None
            )
            btn_cancel = box.addButton("Anuluj", QMessageBox.ButtonRole.RejectRole)
            box.setDefaultButton(btn_cancel)
            box.exec()
            clicked = box.clickedButton()
            if clicked == btn_file:
                chosen_mode = "file"
            elif btn_folder is not None and clicked == btn_folder:
                chosen_mode = "folder"
            else:
                return False

        is_active = (
            self.project_path is not None
            and self.project_path.resolve() == proj_path.resolve()
        )
        if is_active:
            self.player_widget.clear_media()
            self.project_path = None
            self.current_project = None
            self.current_media_path = None
            self.media_info = None
            self._previewing_clip_path = None
            self.btn_back_to_vod.setVisible(False)
            self.clips = []
            self.clips_panel.set_clips([])
            self.clips_panel.show_clip_details(None)
            self.chat_panel.clear()
            self.controls.set_duration_ms(0)

        try:
            if chosen_mode == "folder" and can_delete_folder:
                shutil.rmtree(proj_dir)
                logger.info("Deleted project folder: %s", proj_dir)
            else:
                proj_path.unlink(missing_ok=True)
                logger.info("Deleted project file: %s", proj_path)
        except Exception as exc:
            logger.exception("Failed to delete project %s", proj_path)
            self.error_handler.report("Błąd usuwania projektu", exc)
            return False

        self.refresh_projects_list()
        self.statusBar().showMessage(f"Usunięto projekt: {proj_dir.name}", 5000)
        return True

    def update_clip_bounds(self, clip_id: str) -> None:
        clip = self._find_clip(clip_id)
        if not clip:
            return
        clip.start_ms = self.in_ms
        clip.end_ms = self.out_ms
        vod_id = self.current_project.vod_id if self.current_project else ""
        invalidate_approval_if_changed(clip, vod_id)
        self.clips_panel.set_clips(self.clips)
        self.clips_panel.show_clip_details(clip)
        self._autosave_project()
        self.statusBar().showMessage(f"Zaktualizowano granice klipu '{clip.title}' na {self.in_ms}ms – {self.out_ms}ms", 4000)

    def seek_relative(self, delta_ms: int) -> None:
        cur = self.player_widget.position_ms()
        self.player_widget.seek_ms(max(0, cur + delta_ms))

    def preview_publish_clip(self, clip_id: str) -> None:
        clip = self._find_clip(clip_id)
        if not clip:
            return
        if clip.status != "approved":
            QMessageBox.information(
                self,
                "Klip niezatwierdzony",
                f"Klip '{clip.title}' nie ma statusu 'approved'. Zatwierdź go przed publikacją na Twitch.",
            )
            return

        if self.current_project is None or not self.current_project.vod_id:
            QMessageBox.warning(
                self,
                "Brak VOD ID",
                "Ten projekt nie ma przypisanego VOD ID z Twitcha.",
            )
            return

        vod_duration_ms = self.media_info.duration_ms if self.media_info else None
        q_bounds = quantize_clip_bounds(clip.start_ms, clip.end_ms, vod_duration_ms, clip.punchline_ms)
        cfg = self.setup_panel.get_settings()
        client_id = cfg.get("twitch_client_id", "")
        access_token = cfg.get("twitch_access_token", "")
        refresh_token = cfg.get("twitch_refresh_token", "")
        editor_id = cfg.get("twitch_user_id", "") or "editor"
        broadcaster_id = (
            self.current_project.broadcaster_id
            or (cfg.get("twitch_allowed_channels") or [""])[0]
            or editor_id
        )

        msg = (
            f"Publikacja klipu na Twitch: {clip.title}\n\n"
            f"• VOD ID: {self.current_project.vod_id}\n"
            f"• Broadcaster ID: {broadcaster_id}\n"
            f"• VOD Offset (end_sec): {q_bounds.end_sec}s\n"
            f"• Czas trwania: {q_bounds.duration_s}s\n"
            f"• Zakres efektywny: {q_bounds.effective_start_ms}ms – {q_bounds.effective_end_ms}ms\n"
            f"• Wymaga przeglądu przesunięcia: {q_bounds.needs_review}\n"
        )
        if q_bounds.reason:
            msg += f"• Uwaga: {q_bounds.reason}\n"

        if not client_id or not access_token:
            box = QMessageBox(self)
            box.setIcon(QMessageBox.Icon.Information)
            box.setWindowTitle("Publikacja na Twitch — Wymagane logowanie")
            box.setText(
                msg
                + "\nAby opublikować klip bezpośrednio z GUI, skonfiguruj Twitch Client ID i zaloguj się przez OAuth PKCE w zakładce Setup."
            )
            btn_setup = box.addButton("Otwórz Setup (Twitch OAuth)", QMessageBox.ButtonRole.AcceptRole)
            box.addButton("Zamknij", QMessageBox.ButtonRole.RejectRole)
            box.exec()
            if box.clickedButton() == btn_setup:
                self.open_setup_tab()
            return

        confirm_box = QMessageBox(self)
        confirm_box.setIcon(QMessageBox.Icon.Question)
        confirm_box.setWindowTitle("Potwierdź publikację na Twitch")
        confirm_box.setText(msg + "\nCzy utworzyć natywny klip na Twitch teraz?")
        btn_pub = confirm_box.addButton("Publikuj na Twitch teraz", QMessageBox.ButtonRole.AcceptRole)
        confirm_box.addButton("Anuluj", QMessageBox.ButtonRole.RejectRole)
        confirm_box.exec()
        if confirm_box.clickedButton() != btn_pub:
            return

        pub_task_id = f"pub_{uuid.uuid4().hex[:6]}"
        worker = TwitchPublishWorker(
            project=self.current_project,
            clip=clip,
            broadcaster_id=broadcaster_id,
            editor_id=editor_id,
            client_id=client_id,
            access_token=access_token,
            refresh_token=refresh_token or None,
            allowed_channels=cfg.get("twitch_allowed_channels") or None,
            dry_run=False,
            confirm=True,
            parent=self,
        )
        self._tasks[pub_task_id] = (worker, worker.requestInterruption)
        self.active_tasks_panel.add_task(
            pub_task_id,
            f"Publikacja Twitch ({clip.title})",
            total=0,
            cancellable=False,
            detail="POST /helix/videos/clips...",
        )

        def on_published(cid: str, rec) -> None:
            self.active_tasks_panel.finish_task(pub_task_id)
            self._tasks.pop(pub_task_id, None)
            target = self._find_clip(cid)
            if target is not None:
                target.publication = rec
                self.clips_panel.show_clip_details(target)
                self._autosave_project()
            if rec.url:
                QMessageBox.information(
                    self,
                    "Klip opublikowany na Twitch",
                    f"Status: {rec.status}\nURL: {rec.url}\nEdycja: {rec.edit_url or '-'}",
                )
            else:
                self.statusBar().showMessage(f"Publikacja Twitch: status={rec.status}", 6000)

        def on_pub_err(err_msg: str) -> None:
            self.active_tasks_panel.finish_task(pub_task_id)
            self._tasks.pop(pub_task_id, None)
            self.error_handler.report("Błąd publikacji na Twitch", err_msg)

        worker.published.connect(on_published)
        worker.error.connect(on_pub_err)
        worker.finished.connect(worker.deleteLater)
        worker.start()

    def on_duration_changed(self, duration_ms: int) -> None:
        if duration_ms > 0:
            self.controls.set_duration_ms(duration_ms)
            if self.media_info and not self._previewing_clip_path:
                self.media_info.duration_ms = duration_ms

    def on_main_loop_toggled(self, checked: bool) -> None:
        self.player_widget.set_loop_enabled(checked)
        if checked:
            self.player_widget.set_loop_range(self.in_ms, self.out_ms)
            pos = self.player_widget.position_ms()
            if pos < self.in_ms or pos > self.out_ms:
                self.player_widget.seek_ms(self.in_ms)
        else:
            self.player_widget.set_loop_range(None, None)

    def on_range_changed(self, in_ms: int, out_ms: int) -> None:
        self.in_ms = in_ms
        self.out_ms = out_ms
        self.clips_panel.update_selection(in_ms, out_ms)
        self.player_widget.set_loop_range(in_ms, out_ms)

    def set_in_at_current(self) -> None:
        pos = self.player_widget.position_ms()
        if pos < self.out_ms:
            self.in_ms = pos
            self.controls.set_range_ms(self.in_ms, self.out_ms)
            self.clips_panel.update_selection(self.in_ms, self.out_ms)
            self.player_widget.set_loop_range(self.in_ms, self.out_ms)

    def set_out_at_current(self) -> None:
        pos = self.player_widget.position_ms()
        if pos > self.in_ms:
            self.out_ms = pos
            self.controls.set_range_ms(self.in_ms, self.out_ms)
            self.clips_panel.update_selection(self.in_ms, self.out_ms)
            self.player_widget.set_loop_range(self.in_ms, self.out_ms)

    # --- Clips CRUD & Playback ---

    def _find_clip(self, clip_id: str) -> ClipSegment | None:
        return next((c for c in self.clips if c.id == clip_id), None)

    def add_clip(self, title: str) -> None:
        if self.out_ms <= self.in_ms:
            QMessageBox.warning(self, "Błędny zakres", "Czas końca musi być większy niż początku.")
            return
        clip = ClipSegment(
            title=title or "Nowy klip",
            start_ms=self.in_ms,
            end_ms=self.out_ms,
            transcript=self.ai_panel.current_transcript(),
            analysis=self.ai_panel.current_analysis(),
        )
        self.clips.append(clip)
        self.clips_panel.set_clips(self.clips)
        self._autosave_project()

    def on_clip_selected(self, clip_id: str) -> None:
        clip = self._find_clip(clip_id)
        if clip:
            self.clips_panel.show_clip_details(clip)
        if not clip:
            return
        if self._previewing_clip_path:
            self.back_to_full_vod()
        self.in_ms = clip.start_ms
        self.out_ms = clip.end_ms
        self.controls.set_range_ms(self.in_ms, self.out_ms)
        self.clips_panel.update_selection(self.in_ms, self.out_ms)
        self.player_widget.set_loop_range(self.in_ms, self.out_ms)
        self.player_widget.seek_ms(clip.start_ms)
        if clip.transcript:
            self.ai_panel.set_transcript(clip.transcript)
        if clip.analysis:
            self.ai_panel.set_analysis(clip.analysis)

    def play_clip(self, clip_id: str, loop: bool) -> None:
        clip = self._find_clip(clip_id)
        if not clip:
            return
        if clip.preview_media_path and Path(clip.preview_media_path).exists():
            self.load_media(Path(clip.preview_media_path), is_clip_preview=True)
            self.controls.set_loop_checked(loop)
            self.player_widget.seek_ms(0)
            self.player_widget.play()
            return
        self.on_clip_selected(clip_id)
        self.controls.set_loop_checked(loop)
        self.player_widget.play()

    def set_clips_status_batch(self, clip_ids: list[str], status: str) -> None:
        changed = 0
        vod_id = self.current_project.vod_id if self.current_project else ""
        for cid in clip_ids:
            clip = self._find_clip(cid)
            if clip:
                if status == "approved":
                    approve_clip(clip, vod_id)
                elif status == "rejected":
                    clip.status = "rejected"
                    clip.human_review.status = "rejected"
                    clip.human_review.approved_content_hash = None
                else:
                    clip.status = status  # type: ignore[assignment]
                    clip.human_review.status = status
                changed += 1
        if changed:
            self.clips_panel.set_clips(self.clips)
            self._autosave_project()
            self.statusBar().showMessage(f"Zmieniono status ({status}) dla {changed} klipów.", 4000)

    def delete_clips_batch(self, clip_ids: list[str]) -> None:
        id_set = set(clip_ids)
        before = len(self.clips)
        self.clips = [c for c in self.clips if c.id not in id_set]
        removed = before - len(self.clips)
        if removed:
            self.clips_panel.set_clips(self.clips)
            self._autosave_project()
            self.statusBar().showMessage(f"Usunięto {removed} klipów.", 4000)

    def prune_rejected_clips(self) -> None:
        before = len(self.clips)
        self.clips = [c for c in self.clips if c.status != "rejected"]
        removed = before - len(self.clips)
        self.clips_panel.set_clips(self.clips)
        self._autosave_project()
        self.statusBar().showMessage(f"Odsiano {removed} odrzuconych fragmentów.", 5000)

    # --- Chat Peak Detection (Background Worker) ---

    def detect_candidates_from_chat(
        self, window_sec: int = 5, min_unique_users: int = 3, max_peaks: int = 20
    ) -> None:
        if self._active_worker is not None and self._active_worker.isRunning():
            self.statusBar().showMessage("Trwa już inna operacja w tle — poczekaj na zakończenie.", 4000)
            return

        if (
            not self.current_project
            or not self.current_project.chat_path
            or not Path(self.current_project.chat_path).exists()
        ):
            QMessageBox.information(
                self,
                "Brak czatu",
                "Najpierw wczytaj projekt z pobranym plikiem czatu (chat.json).",
            )
            return

        chat_path = Path(self.current_project.chat_path)
        self.clips_panel.btn_detect_chat.setEnabled(False)
        task_id = f"chat_{uuid.uuid4().hex[:6]}"
        self.active_tasks_panel.add_task(
            task_id,
            "Detekcja pików czatu",
            total=0,
            cancellable=False,
            detail=f"Skanowanie {chat_path.name}...",
        )
        worker = ChatPeakWorker(
            chat_path,
            window_sec=window_sec,
            min_unique_users=min_unique_users,
            max_peaks=max_peaks,
            parent=self,
        )
        self._active_worker = worker
        self._tasks[task_id] = (worker, None)

        def on_ready(peaks: list) -> None:
            self.clips_panel.btn_detect_chat.setEnabled(True)
            self.active_tasks_panel.finish_task(task_id)
            self._tasks.pop(task_id, None)
            self._active_worker = None
            worker.deleteLater()
            if not peaks:
                QMessageBox.information(
                    self, "Brak pików", "Nie wykryto wyraźnych pików reakcji na czacie."
                )
                return
            max_dur = (
                self.media_info.duration_ms
                if self.media_info and self.media_info.duration_ms > 0
                else 10**9
            )
            first_clip: ClipSegment | None = None
            for idx, p in enumerate(peaks, start=1):
                end_ms = min(max_dur, max(p.window_start_ms + 5000, p.window_end_ms))
                clip = ClipSegment(
                    title=f"Pik #{idx} (score {p.score:.1f})",
                    start_ms=p.window_start_ms,
                    end_ms=end_ms,
                    punchline_ms=p.peak_ms,
                    notes=" | ".join(p.sample_messages[:2]),
                )
                self.clips.append(clip)
                if first_clip is None:
                    first_clip = clip
            self.clips_panel.set_clips(self.clips)
            self._autosave_project()
            if first_clip is not None:
                self.in_ms = first_clip.start_ms
                self.out_ms = first_clip.end_ms
                self.controls.set_range_ms(self.in_ms, self.out_ms)
                self.clips_panel.update_selection(self.in_ms, self.out_ms)
                self.clips_panel.show_clip_details(first_clip)
            self.statusBar().showMessage(f"Wykryto {len(peaks)} kandydatów z czatu.", 5000)

        def on_err(msg: str) -> None:
            self.clips_panel.btn_detect_chat.setEnabled(True)
            self.active_tasks_panel.finish_task(task_id)
            self._tasks.pop(task_id, None)
            self._active_worker = None
            worker.deleteLater()
            self.error_handler.report("Błąd analizy czatu", msg)

        worker.peaks_ready.connect(on_ready)
        worker.error.connect(on_err)
        worker.start()

    # --- Per-Clip Media Download (Multi-Object) ---

    def download_clips_media_batch(self, clip_ids: list[str], media_type: str) -> None:
        if not self.current_project or not self.current_project.vod_id:
            QMessageBox.warning(
                self, "Brak VOD ID", "Projekt musi mieć przypisany adres Twitch VOD."
            )
            return
        targets = [c for c in self.clips if c.id in set(clip_ids)]
        if not targets:
            return

        ext = "mp4" if media_type == "video" else "m4a"
        base_dir = self.project_path.parent if self.project_path else Path("projects")
        previews_dir = base_dir / "previews"
        cli_bin = self.setup_panel.get_settings().get(
            "twitch_downloader_cli", "TwitchDownloaderCLI"
        )

        jobs = [
            ClipDownloadJob(
                vod_id=self.current_project.vod_id,
                clip_id=c.id,
                clip_title=c.title,
                output_path=previews_dir / f"{c.id}.{ext}",
                start_ms=c.start_ms,
                end_ms=c.end_ms,
            )
            for c in targets
        ]

        worker = ClipDownloadBatchWorker(jobs, cli_bin=cli_bin, parent=self)
        dl_task_id = f"dl_{uuid.uuid4().hex[:6]}"
        self._active_worker = worker
        self._tasks[dl_task_id] = (worker, worker.cancel)
        self.active_tasks_panel.add_task(
            dl_task_id,
            f"Pobieranie {media_type} ({len(jobs)})",
            total=100,
            cancellable=True,
            detail="Uruchamianie TwitchDownloaderCLI...",
        )

        last_downloaded_id: list[str] = []
        batch_errors: list[str] = []

        def on_prog(idx: int, total: int, pct: int, detail: str) -> None:
            self.active_tasks_panel.update_task(
                dl_task_id, idx, total, detail=detail, percent=pct
            )

        def on_done_clip(cid: str, out_str: str) -> None:
            clip = self._find_clip(cid)
            if clip:
                clip.preview_media_path = out_str
                last_downloaded_id.append(cid)

        def on_err_clip(cid: str, msg: str) -> None:
            batch_errors.append(f"Klip {cid}: {msg}")
            self.error_handler.report("Błąd pobierania", f"Klip {cid}: {msg}", show_dialog=False)

        def on_finished(ok: int, fail: int) -> None:
            self.active_tasks_panel.finish_task(dl_task_id)
            self._tasks.pop(dl_task_id, None)
            self._active_worker = None
            worker.deleteLater()
            self.clips_panel.set_clips(self.clips)
            self._autosave_project()
            self.statusBar().showMessage(
                f"Pobieranie zakończone: {ok} OK, {fail} błędów.", 6000
            )
            if batch_errors:
                self.error_handler.report_batch_summary("Błędy pobierania klipów", ok, batch_errors)
            if len(jobs) == 1 and last_downloaded_id and not batch_errors:
                self.play_clip(last_downloaded_id[0], False)

        worker.progress.connect(on_prog)
        worker.clip_downloaded.connect(on_done_clip)
        worker.clip_error.connect(on_err_clip)
        worker.finished_batch.connect(on_finished)
        worker.start()

    # --- OpenRouter AI (Single & Multi-Object Batch) ---

    def _apply_ai_result_to_clip(
        self, clip: ClipSegment, transcript: TranscriptResult | None, analysis: MemeAnalysis
    ) -> None:
        if transcript:
            clip.transcript = transcript
        clip.analysis = analysis
        if analysis.title:
            clip.title = analysis.title
        if (
            analysis.start_ms is not None
            and analysis.end_ms is not None
            and 0 <= analysis.start_ms < analysis.end_ms
        ):
            clip.start_ms = analysis.start_ms
            clip.end_ms = analysis.end_ms
        if analysis.punchline_ms is not None:
            clip.punchline_ms = analysis.punchline_ms

        if analysis.is_false_alarm or analysis.verdict == "reject":
            clip.status = "rejected"
        else:
            clip.status = "draft"
        clip.ai_recommendation = analysis.verdict

        flags = f" [{', '.join(analysis.risk_flags)}]" if analysis.risk_flags else ""
        clip.notes = f"AI {analysis.score}/100 ({analysis.verdict}){flags}: {analysis.explanation}"

    def analyze_clip_with_ai(self, clip_id: str) -> None:
        self.on_clip_selected(clip_id)
        self._active_ai_clip_id = clip_id
        self.right_tab_widget.setCurrentWidget(self.ai_panel)
        self.on_ai_transcribe_requested(True)

    def on_ai_transcribe_requested(self, run_analysis: bool) -> None:
        if not self.current_media_path or not self.current_media_path.exists():
            QMessageBox.warning(self, "Brak pliku", "Najpierw wczytaj plik wideo/audio lub projekt.")
            return
        if self.out_ms <= self.in_ms:
            QMessageBox.warning(self, "Błędny zakres", "Wybierz poprawny zakres In < Out.")
            return

        cfg = self.ai_panel.get_settings()
        chat_path = (
            Path(self.current_project.chat_path)
            if self.current_project and self.current_project.chat_path
            else None
        )
        total_steps = 3 if run_analysis else 2

        self.ai_panel.set_busy(True)
        self.ai_panel.set_progress(True, 1, total_steps, "Uruchamianie rozpoznawania audio...")
        if self._active_ai_clip_id:
            self.clips_panel.set_analyzing_clips({self._active_ai_clip_id}, {self._active_ai_clip_id: "AI..."})

        self.ai_worker = AiWorker(
            input_path=self.current_media_path,
            start_ms=self.in_ms,
            end_ms=self.out_ms,
            api_key=cfg["api_key"],
            stt_model=cfg["stt_model"],
            llm_model=cfg["llm_model"],
            language=cfg["language"],
            provider_order=cfg["provider_order"],
            run_analysis=run_analysis,
            chat_path=chat_path,
            clip_id=self._active_ai_clip_id,
            parent=self,
        )
        self._active_worker = self.ai_worker
        self._active_cancel_fn = None

        def on_step(step: int, total: int, msg: str) -> None:
            self.ai_panel.set_progress(True, step, total, msg)
            if self._active_ai_clip_id:
                stage_txt = f"AI {step}/{total}"
                self.clips_panel.set_analyzing_clips({self._active_ai_clip_id}, {self._active_ai_clip_id: stage_txt})
            self.statusBar().showMessage(msg)

        def on_transcribed(transcript: TranscriptResult) -> None:
            self.ai_panel.set_transcript(transcript)

        def on_analyzed(analysis: MemeAnalysis) -> None:
            self.ai_panel.set_analysis(analysis)
            if self._active_ai_clip_id:
                clip = self._find_clip(self._active_ai_clip_id)
                if clip:
                    self._apply_ai_result_to_clip(
                        clip, self.ai_panel.current_transcript(), analysis
                    )
                    self.clips_panel.set_clips(self.clips)
                    self._autosave_project()

        def on_done() -> None:
            self.ai_panel.set_busy(False)
            self.ai_panel.set_progress(False, message="Zakończono — transkrypcja i analiza gotowe.")
            if self._active_ai_clip_id:
                self.clips_panel.set_analyzing_clips(set())
            self._active_worker = None
            self._active_ai_clip_id = None

        def on_err(err: str) -> None:
            self.ai_panel.set_busy(False)
            self.ai_panel.set_progress(False, message=f"Błąd: {err}")
            if self._active_ai_clip_id:
                self.clips_panel.set_analyzing_clips(set())
            self._active_worker = None
            self._active_ai_clip_id = None
            self.error_handler.report("Błąd OpenRouter AI", err)

        self.ai_worker.progress_step.connect(on_step)
        self.ai_worker.transcribed.connect(on_transcribed)
        self.ai_worker.analyzed.connect(on_analyzed)
        self.ai_worker.finished_ok.connect(on_done)
        self.ai_worker.error.connect(on_err)
        self.ai_worker.start()

    def analyze_clips_batch(self, clip_ids: list[str]) -> None:
        if not self.current_media_path or not self.current_media_path.exists():
            QMessageBox.warning(self, "Brak pliku", "Najpierw wczytaj plik wideo/audio lub projekt.")
            return
        targets = [c for c in self.clips if c.id in set(clip_ids)]
        if not targets:
            QMessageBox.information(self, "Brak zaznaczenia", "Zaznacz przynajmniej jeden fragment.")
            return

        cfg = self.ai_panel.get_settings()
        chat_path = (
            Path(self.current_project.chat_path)
            if self.current_project and self.current_project.chat_path
            else None
        )

        worker = AiBatchWorker(
            clips=targets,
            input_path=self.current_media_path,
            api_key=cfg["api_key"],
            stt_model=cfg["stt_model"],
            llm_model=cfg["llm_model"],
            language=cfg["language"],
            provider_order=cfg["provider_order"],
            chat_path=chat_path,
            parent=self,
        )
        self._ai_batch_worker = worker
        self._active_worker = worker
        self._active_cancel_fn = worker.cancel

        remaining_ids = {c.id for c in targets}
        self.clips_panel.set_analyzing_clips(remaining_ids, {cid: "AI..." for cid in remaining_ids})

        def on_prog(cur: int, total: int, detail: str) -> None:
            self.statusBar().showMessage(f"Analiza AI {cur}/{total}: {detail}")

        ai_batch_errors: list[str] = []

        def on_clip_analyzed(cid: str, transcript: TranscriptResult, analysis: MemeAnalysis) -> None:
            clip = self._find_clip(cid)
            if clip:
                self._apply_ai_result_to_clip(clip, transcript, analysis)
                self.clips_panel.set_clips(self.clips)
                self.ai_panel.set_transcript(transcript)
                self.ai_panel.set_analysis(analysis)
                self._autosave_project()
            remaining_ids.discard(cid)
            self.clips_panel.set_analyzing_clips(remaining_ids, {c: "AI..." for c in remaining_ids})

        def on_clip_err(cid: str, msg: str) -> None:
            err_msg = f"Klip {cid}: {msg}"
            ai_batch_errors.append(err_msg)
            self.error_handler.report("Błąd OpenRouter AI", err_msg, show_dialog=False)
            self.statusBar().showMessage(f"Błąd AI dla {cid}: {msg}", 6000)
            remaining_ids.discard(cid)
            self.clips_panel.set_analyzing_clips(remaining_ids, {c: "AI..." for c in remaining_ids})

        def on_finished(ok: int, fail: int) -> None:
            self.clips_panel.set_analyzing_clips(set())
            self._ai_batch_worker = None
            self._active_worker = None
            self._active_cancel_fn = None
            if ai_batch_errors:
                self.error_handler.report_batch_summary("Błędy analizy AI", ok, ai_batch_errors)
            self.statusBar().showMessage(
                f"Analiza wsadowa zakończona: {ok} OK, {fail} błędów.", 7000
            )

        worker.progress.connect(on_prog)
        worker.clip_analyzed.connect(on_clip_analyzed)
        worker.clip_error.connect(on_clip_err)
        worker.finished_batch.connect(on_finished)
        worker.start()

    def on_apply_ai_range(self, start_ms: int, end_ms: int, title: str) -> None:
        max_dur = (
            self.media_info.duration_ms
            if self.media_info and self.media_info.duration_ms > 0
            else end_ms
        )
        clamped_in = max(0, min(start_ms, max_dur))
        clamped_out = max(clamped_in + 1000, min(end_ms, max_dur))
        self.in_ms = clamped_in
        self.out_ms = clamped_out
        self.controls.set_range_ms(self.in_ms, self.out_ms)
        self.clips_panel.update_selection(self.in_ms, self.out_ms)
        self.clips_panel.title_input.setText(title)
        self.player_widget.set_loop_range(self.in_ms, self.out_ms)
        self.player_widget.seek_ms(self.in_ms)

    def on_save_ai_result(self) -> None:
        path_str, _ = QFileDialog.getSaveFileName(
            self,
            "Zapisz wynik AI",
            "analiza_ai.json",
            "JSON (*.json);;Tekst (*.txt)",
        )
        if not path_str:
            return
        try:
            out_path = save_analysis_bundle(
                Path(path_str),
                source_path=str(self.current_media_path or ""),
                start_ms=self.in_ms,
                end_ms=self.out_ms,
                transcript=self.ai_panel.current_transcript(),
                analysis=self.ai_panel.current_analysis(),
            )
            self.statusBar().showMessage(f"Zapisano wynik AI: {out_path.name}", 5000)
        except Exception as exc:
            logger.exception("Failed to save AI result bundle")
            QMessageBox.warning(self, "Błąd", f"Nie udało się zapisać pliku: {exc}")

    # --- Clip Export (Multi-Object) ---

    def export_all_clips(self, accurate: bool) -> None:
        approved_ids = [c.id for c in self.clips if c.status == "approved"]
        if not approved_ids:
            QMessageBox.information(
                self,
                "Brak zatwierdzonych klipów",
                "Eksportować można wyłącznie zatwierdzone klipy. Zaznacz wybrane klipy i kliknij „Zatwierdź”.",
            )
            return
        self.export_clips_batch(approved_ids, accurate)

    def export_clips_batch(self, clip_ids: list[str], accurate: bool) -> None:
        selected = [c for c in self.clips if c.id in set(clip_ids)]
        targets = [c for c in selected if c.status == "approved"]
        if selected and not targets:
            QMessageBox.information(
                self,
                "Wymagane zatwierdzenie",
                "Eksportować można wyłącznie zatwierdzone klipy (zielone). Najpierw kliknij „Zatwierdź”.",
            )
            return
        if not targets:
            targets = [c for c in self.clips if c.id in set(clip_ids)]
        if not targets:
            return
        if len(targets) < len(selected):
            self.statusBar().showMessage(
                f"Pominięto {len(selected) - len(targets)} niezatwierdzonych klipów — eksportuję {len(targets)} zatwierdzonych.",
                6000,
            )

        if not self.current_media_path and not any(c.preview_media_path for c in targets):
            QMessageBox.warning(self, "Brak pliku", "Brak pliku źródłowego do eksportu.")
            return

        base_dir = (
            self.project_path.parent
            if self.project_path
            else (self.current_media_path.parent if self.current_media_path else Path.cwd())
        )
        clips_dir = base_dir / "clips"
        clips_dir.mkdir(parents=True, exist_ok=True)

        jobs: list[ExportJob] = []
        for clip in targets:
            use_preview = (
                clip.preview_media_path
                and Path(clip.preview_media_path).exists()
                and (not self.media_info or not self.media_info.has_video)
            )
            if use_preview:
                src_path = Path(clip.preview_media_path)  # type: ignore[arg-type]
                export_clip = clip.model_copy(update={"start_ms": 0, "end_ms": clip.duration_ms})
            else:
                if not self.current_media_path:
                    continue
                src_path = self.current_media_path
                export_clip = clip

            out_name = f"{_sanitize_filename(clip.title)}_{clip.id}.mp4"
            jobs.append(
                ExportJob(
                    clip=export_clip,
                    input_path=src_path,
                    output_path=clips_dir / out_name,
                    accurate=accurate,
                )
            )

        if not jobs:
            return

        worker = ExportWorker(jobs, parent=self)
        self.export_worker = worker
        exp_task_id = f"exp_{uuid.uuid4().hex[:6]}"
        self._active_worker = worker
        self._tasks[exp_task_id] = (worker, worker.cancel)

        self.active_tasks_panel.add_task(
            exp_task_id,
            f"Eksport klipów ({len(jobs)})",
            total=len(jobs),
            cancellable=True,
            detail="Start eksportu FFmpeg...",
        )

        def on_prog(cur: int, total: int, title: str) -> None:
            self.active_tasks_panel.update_task(
                exp_task_id, cur, total, detail=f"{cur}/{total}: {title}"
            )

        def on_exported(cid: str, out_str: str) -> None:
            clip = self._find_clip(cid)
            if clip:
                clip.status = "exported"
                clip.export_path = out_str
                self.clips_panel.set_clips(self.clips)
                self._autosave_project()

        batch_errors: list[str] = []

        def on_err(msg: str) -> None:
            batch_errors.append(msg)
            self.error_handler.report("Błąd eksportu", msg, show_dialog=False)
            self.statusBar().showMessage(msg, 6000)

        def on_all_done() -> None:
            self.active_tasks_panel.finish_task(exp_task_id)
            self._tasks.pop(exp_task_id, None)
            self.export_worker = None
            self._active_worker = None
            worker.deleteLater()
            self.clips_panel.set_clips(self.clips)
            self._autosave_project()
            exported_ok = len(jobs) - len(batch_errors)
            if batch_errors:
                self.error_handler.report_batch_summary("Błędy eksportu klipów", exported_ok, batch_errors)
            self.statusBar().showMessage(
                f"Eksport zakończony. Pomyślnie wyeksportowano {exported_ok}/{len(jobs)} klipów.",
                6000,
            )

        worker.progress.connect(on_prog)
        worker.clip_exported.connect(on_exported)
        worker.error.connect(on_err)
        worker.finished_all.connect(on_all_done)
        worker.start()

    def open_user_guide(self) -> None:
        guide = resolve_doc_path("USER_GUIDE.md")
        if guide is not None:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(guide)))
        else:
            QDesktopServices.openUrl(QUrl(f"{GITHUB_REPO_URL}/blob/main/USER_GUIDE.md"))

    def show_splash_screen(self) -> None:
        splash = create_startup_splash(f"Wersja {__version__} — Gotowy do pracy")
        self._preview_splash = splash
        QTimer.singleShot(2500, splash.close)

    def show_about_dialog(self) -> None:
        dlg = AboutDialog(self)
        dlg.exec()
