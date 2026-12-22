from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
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

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._current_transcript: TranscriptResult | None = None
        self._current_analysis: MemeAnalysis | None = None

        layout = QVBoxLayout(self)

        form_layout = QFormLayout()
        
        self.api_key_edit = QLineEdit()
        self.api_key_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.api_key_edit.setPlaceholderText("OPENROUTER_API_KEY (opcjonalnie z env)")
        form_layout.addRow("Klucz API:", self.api_key_edit)

        self.stt_combo = QComboBox()
        self.stt_combo.setEditable(True)
        self.stt_combo.addItems(DEFAULT_STT_MODELS)
        form_layout.addRow("Model STT:", self.stt_combo)

        self.language_combo = QComboBox()
        self.language_combo.addItems(["pl", "en", "auto"])
        form_layout.addRow("Język:", self.language_combo)

        self.provider_combo = QComboBox()
        self.provider_combo.addItems(["auto", "groq", "deepinfra"])
        form_layout.addRow("Dostawca STT:", self.provider_combo)

        self.llm_combo = QComboBox()
        self.llm_combo.setEditable(True)
        self.llm_combo.addItems(DEFAULT_LLM_MODELS)
        form_layout.addRow("Model LLM:", self.llm_combo)

        layout.addLayout(form_layout)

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
        key = self.api_key_edit.text().strip()
        provider_choice = self.provider_combo.currentText().strip()
        provider_order = None if provider_choice == "auto" else [provider_choice]

        return {
            "api_key": key if key else None,
            "stt_model": self.stt_combo.currentText().strip(),
            "llm_model": self.llm_combo.currentText().strip(),
            "language": self.language_combo.currentText().strip(),
            "provider": provider_choice,
            "provider_order": provider_order,
        }

    def apply_settings(self, cfg: dict) -> None:
        if "api_key" in cfg:
            val = cfg["api_key"]
            self.api_key_edit.setText(str(val) if val else "")
        if "stt_model" in cfg:
            self.stt_combo.setCurrentText(str(cfg["stt_model"]))
        if "language" in cfg:
            self.language_combo.setCurrentText(str(cfg["language"]))
        if "provider" in cfg:
            self.provider_combo.setCurrentText(str(cfg["provider"]))
        if "llm_model" in cfg:
            self.llm_combo.setCurrentText(str(cfg["llm_model"]))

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
