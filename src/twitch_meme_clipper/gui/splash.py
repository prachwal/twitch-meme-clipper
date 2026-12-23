from __future__ import annotations

import platform
import sys
from pathlib import Path

from PySide6 import __version__ as PYSIDE_VERSION
from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import (
    QColor,
    QDesktopServices,
    QFont,
    QLinearGradient,
    QPainter,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSplashScreen,
    QVBoxLayout,
    QWidget,
)

from twitch_meme_clipper import __version__

GITHUB_REPO_URL = "https://github.com/prachwal/twitch-meme-clipper"


def resolve_doc_path(filename: str) -> Path | None:
    """Resolve documentation file path from executable dir, MEIPASS, or repo root."""
    candidates: list[Path] = []
    if getattr(sys, "frozen", False):
        candidates.append(Path(sys.executable).resolve().parent / filename)
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            candidates.append(Path(meipass) / filename)
    candidates.append(Path(__file__).resolve().parents[3] / filename)
    candidates.append(Path.cwd() / filename)
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return None


def create_splash_pixmap(width: int = 540, height: int = 310) -> QPixmap:
    """Render a branded dark-theme splash screen pixmap with version badge."""
    pixmap = QPixmap(width, height)
    pixmap.fill(Qt.GlobalColor.transparent)

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

    grad = QLinearGradient(0, 0, width, height)
    grad.setColorAt(0.0, QColor("#181825"))
    grad.setColorAt(0.6, QColor("#1e1e2e"))
    grad.setColorAt(1.0, QColor("#24273a"))
    painter.setBrush(grad)
    painter.setPen(QPen(QColor("#89b4fa"), 2))
    painter.drawRoundedRect(2, 2, width - 4, height - 4, 14, 14)

    # Top accent bar
    accent = QLinearGradient(0, 0, width, 0)
    accent.setColorAt(0.0, QColor("#cba6f7"))
    accent.setColorAt(0.5, QColor("#89b4fa"))
    accent.setColorAt(1.0, QColor("#a6e3a1"))
    painter.setBrush(accent)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.drawRoundedRect(24, 24, width - 48, 5, 2, 2)

    # Title
    painter.setPen(QColor("#cdd6f4"))
    painter.setFont(QFont("Segoe UI", 22, QFont.Weight.Bold))
    painter.drawText(32, 84, "Twitch Meme Clipper")

    # Subtitle
    painter.setPen(QColor("#a6adc8"))
    painter.setFont(QFont("Segoe UI", 11))
    painter.drawText(32, 114, "Chat-First VOD Meme Detector, AI Evaluator & Clip Editor")

    # Version pill
    version_text = f"v{__version__}"
    painter.setBrush(QColor("#313244"))
    painter.setPen(QPen(QColor("#a6e3a1"), 1.5))
    painter.drawRoundedRect(32, 138, 96, 28, 8, 8)
    painter.setPen(QColor("#a6e3a1"))
    painter.setFont(QFont("Segoe UI", 10, QFont.Weight.Bold))
    painter.drawText(32, 138, 96, 28, Qt.AlignmentFlag.AlignCenter, version_text)

    # Stack summary
    painter.setPen(QColor("#89b4fa"))
    painter.setFont(QFont("Segoe UI", 9))
    painter.drawText(
        142,
        157,
        "PySide6 • FFmpeg • Whisper STT • OpenRouter AI • MCP",
    )

    # Divider
    painter.setPen(QPen(QColor("#313244"), 1))
    painter.drawLine(32, height - 64, width - 32, height - 64)

    # Footer
    painter.setPen(QColor("#6c7086"))
    painter.setFont(QFont("Segoe UI", 8))
    painter.drawText(32, height - 22, f"Python {platform.python_version()} • PySide6 {PYSIDE_VERSION}")

    painter.end()
    return pixmap


def create_startup_splash(message: str = "Uruchamianie aplikacji...") -> QSplashScreen:
    """Create and display the startup splash screen."""
    pixmap = create_splash_pixmap()
    splash = QSplashScreen(pixmap, Qt.WindowType.WindowStaysOnTopHint)
    splash.showMessage(
        f"  {message}",
        Qt.AlignmentFlag.AlignBottom | Qt.AlignmentFlag.AlignLeft,
        QColor("#cdd6f4"),
    )
    splash.show()
    return splash


class AboutDialog(QDialog):
    """Help -> About dialog showing splash graphic, version, and documentation links."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"O programie — Twitch Meme Clipper v{__version__}")
        self.setMinimumWidth(560)
        self._init_ui()

    def _init_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setSpacing(12)

        banner = QLabel(self)
        banner.setPixmap(create_splash_pixmap())
        banner.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(banner)

        info_label = QLabel(
            f"<b>Twitch Meme Clipper</b> — wersja <code>{__version__}</code><br>"
            f"Środowisko: Python {platform.python_version()} ({platform.system()} {platform.machine()}), "
            f"PySide6 {PYSIDE_VERSION}<br>"
            f"Repozytorium: <a href='{GITHUB_REPO_URL}'>{GITHUB_REPO_URL}</a>",
            self,
        )
        info_label.setTextFormat(Qt.TextFormat.RichText)
        info_label.setOpenExternalLinks(True)
        info_label.setWordWrap(True)
        layout.addWidget(info_label)

        btn_row = QHBoxLayout()
        btn_guide = QPushButton("Otwórz instrukcję (USER_GUIDE.md)", self)
        btn_guide.clicked.connect(self._open_guide)
        btn_row.addWidget(btn_guide)

        btn_github = QPushButton("GitHub Releases", self)
        btn_github.clicked.connect(
            lambda: QDesktopServices.openUrl(QUrl(f"{GITHUB_REPO_URL}/releases"))
        )
        btn_row.addWidget(btn_github)

        btn_row.addStretch(1)

        btn_ok = QPushButton("Zamknij", self)
        btn_ok.setDefault(True)
        btn_ok.clicked.connect(self.accept)
        btn_row.addWidget(btn_ok)
        layout.addLayout(btn_row)

    def _open_guide(self) -> None:
        guide = resolve_doc_path("USER_GUIDE.md")
        if guide is not None:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(guide)))
        else:
            QDesktopServices.openUrl(QUrl(f"{GITHUB_REPO_URL}/blob/main/USER_GUIDE.md"))
