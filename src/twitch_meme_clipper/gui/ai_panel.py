from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from twitch_meme_clipper.ai.openrouter_client import DEFAULT_LLM_MODELS, DEFAULT_STT_MODELS
from twitch_meme_clipper.models import MemeAnalysis, TranscriptResult


class AiPanel(QWidget):
    transcribe_requested = Signal(bool)  # run_analysis
    apply_ai_range_requested = Signal(int, int, str)  # start_ms, end_ms, title
    save_result_requested = Signal()
    open_setup_requested = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._current_transcript: TranscriptResult | None = None
        self._current_analysis: MemeAnalysis | None = None
        self._config: dict = {
            "api_key": None,
            "stt_model": DEFAULT_STT_MODELS[0],
            "llm_model": DEFAULT_LLM_MODELS[0],
            "language": "pl",
            "provider_order": None,
        }

        layout = QVBoxLayout(self)

        group_config = QGroupBox("Aktywna konfiguracja (z zakładki Setup)", self)
        group_config_layout = QVBoxLayout(group_config)
        self.lbl_config = QLabel()
        self.lbl_config.setWordWrap(True)
        group_config_layout.addWidget(self.lbl_config)
        self.btn_open_setup = QPushButton("Zmień w Setup")
        self.btn_open_setup.clicked.connect(self.open_setup_requested.emit)
        group_config_layout.addWidget(self.btn_open_setup)
        layout.addWidget(group_config)
        self._update_config_label()

        btn_layout = QHBoxLayout()
        self.transcribe_btn = QPushButton("Transkrybuj fragment")
        self.analyze_btn = QPushButton("Transkrybuj + Analizuj AI")
        btn_layout.addWidget(self.transcribe_btn)
        btn_layout.addWidget(self.analyze_btn)
        layout.addLayout(btn_layout)

        action_layout = QHBoxLayout()
        self.apply_btn = QPushButton("Zastosuj cięcie AI")
        self.apply_btn.setEnabled(False)
        self.save_btn = QPushButton("Zapisz wynik do pliku")
        self.save_btn.setEnabled(False)
        action_layout.addWidget(self.apply_btn)
        action_layout.addWidget(self.save_btn)
        layout.addLayout(action_layout)

        self.status_label = QLabel("Gotowy")
        layout.addWidget(self.status_label)

        self.progress_bar = QProgressBar()
        self.progress_bar.setVisible(False)
        self.progress_bar.setTextVisible(True)
        layout.addWidget(self.progress_bar)

        self.output_view = QPlainTextEdit()
        self.output_view.setReadOnly(True)
        layout.addWidget(self.output_view)

        # Connections
        self.transcribe_btn.clicked.connect(lambda: self.transcribe_requested.emit(False))
        self.analyze_btn.clicked.connect(lambda: self.transcribe_requested.emit(True))
        self.apply_btn.clicked.connect(self._on_apply_clicked)
        self.save_btn.clicked.connect(self.save_result_requested.emit)

    def get_settings(self) -> dict:
        return dict(self._config)

    def apply_settings(self, cfg: dict) -> None:
        if not cfg:
            return
        for k in ["api_key", "stt_model", "llm_model", "language"]:
            if k in cfg and cfg[k] is not None:
                self._config[k] = cfg[k]
        if "provider" in cfg:
            p = cfg["provider"]
            if p and p != "auto":
                self._config["provider_order"] = [p] if isinstance(p, str) else p
            else:
                self._config["provider_order"] = None
        if "provider_order" in cfg:
            self._config["provider_order"] = cfg["provider_order"]
        self._update_config_label()

    def _update_config_label(self) -> None:
        stt = self._config.get("stt_model", "unknown")
        llm = self._config.get("llm_model", "unknown")
        lang = self._config.get("language", "pl")
        self.lbl_config.setText(f"STT: {stt} | LLM: {llm} | Język: {lang}")

    def set_busy(self, busy: bool) -> None:
        self.transcribe_btn.setEnabled(not busy)
        self.analyze_btn.setEnabled(not busy)
        if not busy:
            self.progress_bar.setVisible(False)
        if busy:
            self.apply_btn.setEnabled(False)
            self.save_btn.setEnabled(False)
        else:
            self.save_btn.setEnabled(
                self._current_transcript is not None or self._current_analysis is not None
            )
            self.apply_btn.setEnabled(self._current_analysis is not None)

    def set_progress(self, busy: bool, step: int = 0, total: int = 0, message: str = "") -> None:
        self.progress_bar.setVisible(busy)
        if message:
            self.status_label.setText(message)
        if busy:
            self.progress_bar.setRange(0, 0)
            if total > 0:
                self.progress_bar.setFormat(f"Krok {step}/{total}")
        else:
            self.progress_bar.setRange(0, 100)
            self.progress_bar.setValue(100 if not message.startswith("Błąd") else 0)

    def set_transcript(self, transcript: TranscriptResult) -> None:
        self._current_transcript = transcript
        self.save_btn.setEnabled(True)
        self._refresh_output()

    def set_analysis(self, analysis: MemeAnalysis) -> None:
        self._current_analysis = analysis
        self.save_btn.setEnabled(True)
        self.apply_btn.setEnabled(
            analysis.start_ms is not None and analysis.end_ms is not None
        )
        self._refresh_output()

    def current_transcript(self) -> TranscriptResult | None:
        return self._current_transcript

    def current_analysis(self) -> MemeAnalysis | None:
        return self._current_analysis

    def _refresh_output(self) -> None:
        lines = []
        if self._current_analysis:
            a = self._current_analysis
            lines.append("=== ANALIZA AI ===")
            lines.append(f"Tytuł: {a.title}")
            lines.append(f"Werdykt: {a.verdict.upper()} (Wynik: {a.score}/100, Pewność: {a.confidence:.2f})")
            lines.append(f"Kategoria: {a.category}")
            if a.start_ms is not None and a.end_ms is not None:
                lines.append(f"Sugerowany zakres: {a.start_ms}ms - {a.end_ms}ms")
            lines.append(f"Wyjaśnienie: {a.explanation}")
            lines.append("")

        if self._current_transcript:
            lines.append("=== TRANSKRYPT ===")
            if self._current_transcript.segments:
                for seg in self._current_transcript.segments:
                    lines.append(f"[{seg.start_ms}ms - {seg.end_ms}ms] {seg.text}")
            elif self._current_transcript.text:
                lines.append(self._current_transcript.text)

        self.output_view.setPlainText("\n".join(lines))

    def _on_apply_clicked(self) -> None:
        if self._current_analysis and self._current_analysis.start_ms is not None and self._current_analysis.end_ms is not None:
            self.apply_ai_range_requested.emit(
                self._current_analysis.start_ms,
                self._current_analysis.end_ms,
                self._current_analysis.title,
            )
