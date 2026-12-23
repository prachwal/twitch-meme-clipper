import logging
from pathlib import Path

from PySide6.QtCore import QSettings, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from twitch_meme_clipper.ai.openrouter_client import DEFAULT_LLM_MODELS, DEFAULT_STT_MODELS
from twitch_meme_clipper.media.twitch_downloader import resolve_twitch_downloader_cli

logger = logging.getLogger(__name__)


class SetupPanel(QWidget):
    settings_saved = Signal(dict)

    def __init__(self, settings: QSettings | None = None, parent: QWidget | None = None) -> None:
        if isinstance(settings, QWidget) and parent is None:
            parent = settings
            settings = None
        super().__init__(parent)
        self._settings = settings if settings is not None else QSettings("TwitchMemeClipper", "App")

        layout = QVBoxLayout(self)

        # OpenRouter AI Group
        ai_group = QGroupBox("OpenRouter AI")
        ai_layout = QFormLayout(ai_group)

        self.api_key_edit = QLineEdit()
        self.api_key_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.api_key_edit.setPlaceholderText("sk-or-v1-... (lub puste = zmienna OPENROUTER_API_KEY)")
        ai_layout.addRow("Klucz API OpenRouter:", self.api_key_edit)

        self.chk_show_key = QCheckBox("Pokaż klucz")
        self.chk_show_key.toggled.connect(self._toggle_key_visibility)
        ai_layout.addRow("", self.chk_show_key)

        self.stt_combo = QComboBox()
        self.stt_combo.setEditable(True)
        self.stt_combo.addItems(DEFAULT_STT_MODELS)
        ai_layout.addRow("Model VoiceToText (STT):", self.stt_combo)

        self.language_combo = QComboBox()
        self.language_combo.addItems(["pl", "en", "auto"])
        ai_layout.addRow("Język STT:", self.language_combo)

        self.provider_combo = QComboBox()
        self.provider_combo.addItems(["auto", "groq", "deepinfra"])
        ai_layout.addRow("Dostawca STT:", self.provider_combo)

        self.llm_combo = QComboBox()
        self.llm_combo.setEditable(True)
        self.llm_combo.addItems(DEFAULT_LLM_MODELS)
        ai_layout.addRow("Model analityczny LLM:", self.llm_combo)

        layout.addWidget(ai_group)

        # Narzędzia i ścieżki Group
        tools_group = QGroupBox("Narzędzia i ścieżki")
        tools_layout = QFormLayout(tools_group)

        cli_layout = QHBoxLayout()
        self.cli_edit = QLineEdit()
        self.browse_cli_btn = QPushButton("Przeglądaj...")
        self.browse_cli_btn.clicked.connect(self._browse_cli)
        cli_layout.addWidget(self.cli_edit)
        cli_layout.addWidget(self.browse_cli_btn)
        tools_layout.addRow("TwitchDownloaderCLI:", cli_layout)

        ffmpeg_layout = QHBoxLayout()
        self.ffmpeg_edit = QLineEdit()
        self.browse_ffmpeg_btn = QPushButton("Przeglądaj...")
        self.browse_ffmpeg_btn.clicked.connect(self._browse_ffmpeg)
        ffmpeg_layout.addWidget(self.ffmpeg_edit)
        ffmpeg_layout.addWidget(self.browse_ffmpeg_btn)
        tools_layout.addRow("FFmpeg:", ffmpeg_layout)

        proj_layout = QHBoxLayout()
        self.projects_dir_edit = QLineEdit()
        self.browse_projects_btn = QPushButton("Przeglądaj...")
        self.browse_projects_btn.clicked.connect(self._browse_projects)
        proj_layout.addWidget(self.projects_dir_edit)
        proj_layout.addWidget(self.browse_projects_btn)
        tools_layout.addRow("Domyślny katalog projektów:", proj_layout)

        layout.addWidget(tools_group)

        # Buttons and Status
        btn_layout = QHBoxLayout()
        self.save_btn = QPushButton("Zapisz konfigurację")
        self.reset_btn = QPushButton("Przywróć domyślne")
        btn_layout.addWidget(self.save_btn)
        btn_layout.addWidget(self.reset_btn)
        layout.addLayout(btn_layout)

        self.status_label = QLabel("")
        layout.addWidget(self.status_label)
        layout.addStretch(1)

        # Connections
        self.save_btn.clicked.connect(self.save_settings)
        self.reset_btn.clicked.connect(self.reset_defaults)

        # Load initial values
        self.load_settings()

    def _toggle_key_visibility(self, checked: bool) -> None:
        if checked:
            self.api_key_edit.setEchoMode(QLineEdit.EchoMode.Normal)
        else:
            self.api_key_edit.setEchoMode(QLineEdit.EchoMode.Password)

    def _browse_cli(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Wybierz TwitchDownloaderCLI", "", "Executables (*.exe);;All Files (*)")
        if path:
            self.cli_edit.setText(path)

    def _browse_ffmpeg(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Wybierz FFmpeg", "", "Executables (*.exe);;All Files (*)")
        if path:
            self.ffmpeg_edit.setText(path)

    def _browse_projects(self) -> None:
        current = self.projects_dir_edit.text().strip()
        path = QFileDialog.getExistingDirectory(
            self, "Wybierz domyślny katalog projektów", current
        )
        if path:
            self.projects_dir_edit.setText(path)

    def load_settings(self) -> dict:
        api_key = self._settings.value("openrouter_api_key", "")
        stt_model = self._settings.value("openrouter_stt_model", DEFAULT_STT_MODELS[0])
        language = self._settings.value("openrouter_language", "pl")
        provider = self._settings.value("openrouter_stt_provider", "auto")
        llm_model = self._settings.value("openrouter_llm_model", DEFAULT_LLM_MODELS[0])
        
        if llm_model == "google/gemini-2.5-flash":
            llm_model = DEFAULT_LLM_MODELS[0]
            self._settings.setValue("openrouter_llm_model", llm_model)
            logger.info("Migrated retired LLM model google/gemini-2.5-flash -> %s", DEFAULT_LLM_MODELS[0])
        
        saved_cli = self._settings.value("twitch_downloader_cli", "")
        cli_val = str(saved_cli) if saved_cli else resolve_twitch_downloader_cli()
        
        ffmpeg_val = str(self._settings.value("ffmpeg_bin", "ffmpeg"))
        default_proj = str(self._settings.value("default_projects_dir", str(Path.cwd() / "projects")))

        self.api_key_edit.setText(str(api_key) if api_key else "")
        self.stt_combo.setCurrentText(str(stt_model))
        self.language_combo.setCurrentText(str(language))
        self.provider_combo.setCurrentText(str(provider))
        self.llm_combo.setCurrentText(str(llm_model))
        self.cli_edit.setText(cli_val)
        self.ffmpeg_edit.setText(ffmpeg_val)
        self.projects_dir_edit.setText(default_proj)

        return self.get_settings()

    def get_settings(self) -> dict:
        key = self.api_key_edit.text().strip()
        provider_choice = self.provider_combo.currentText().strip()
        provider_order = None if provider_choice == "auto" else [provider_choice]

        return {
            "api_key": key if key else None,
            "stt_model": self.stt_combo.currentText().strip(),
            "language": self.language_combo.currentText().strip(),
            "provider": provider_choice,
            "provider_order": provider_order,
            "llm_model": self.llm_combo.currentText().strip(),
            "twitch_downloader_cli": self.cli_edit.text().strip(),
            "ffmpeg_bin": self.ffmpeg_edit.text().strip(),
            "default_projects_dir": self.projects_dir_edit.text().strip(),
        }

    def save_settings(self) -> dict:
        cfg = self.get_settings()
        
        if cfg["api_key"]:
            self._settings.setValue("openrouter_api_key", cfg["api_key"])
        else:
            self._settings.remove("openrouter_api_key")

        self._settings.setValue("openrouter_stt_model", cfg["stt_model"])
        self._settings.setValue("openrouter_language", cfg["language"])
        self._settings.setValue("openrouter_stt_provider", cfg["provider"])
        self._settings.setValue("openrouter_llm_model", cfg["llm_model"])
        self._settings.setValue("twitch_downloader_cli", cfg["twitch_downloader_cli"])
        self._settings.setValue("ffmpeg_bin", cfg["ffmpeg_bin"])
        self._settings.setValue("default_projects_dir", cfg["default_projects_dir"])

        self._settings.sync()

        has_api_key = bool(cfg["api_key"])
        logger.info("Saved configuration (stt=%s, llm=%s, has_api_key=%s)", cfg["stt_model"], cfg["llm_model"], has_api_key)
        self.status_label.setText("Zapisano konfigurację.")
        self.settings_saved.emit(cfg)
        return cfg

    def reset_defaults(self) -> None:
        self.stt_combo.setCurrentText(DEFAULT_STT_MODELS[0])
        self.language_combo.setCurrentText("pl")
        self.provider_combo.setCurrentText("auto")
        self.llm_combo.setCurrentText(DEFAULT_LLM_MODELS[0])
        self.cli_edit.setText(resolve_twitch_downloader_cli())
        self.ffmpeg_edit.setText("ffmpeg")
        self.projects_dir_edit.setText(str(Path.cwd() / "projects"))
        self.status_label.setText("Przywrócono domyślne (niezapisane).")
