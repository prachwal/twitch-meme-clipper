import logging
import sys

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication

from twitch_meme_clipper import __version__
from twitch_meme_clipper.gui.main_window import MainWindow
from twitch_meme_clipper.gui.splash import create_startup_splash
from twitch_meme_clipper.logging_config import install_exception_hook, setup_logging

logger = logging.getLogger(__name__)


def apply_dark_palette(app: QApplication) -> None:
    app.setStyle("Fusion")
    palette = QPalette()
    palette.setColor(QPalette.ColorRole.Window, QColor("#1e1e2e"))
    palette.setColor(QPalette.ColorRole.WindowText, QColor("#cdd6f4"))
    palette.setColor(QPalette.ColorRole.Base, QColor("#181825"))
    palette.setColor(QPalette.ColorRole.AlternateBase, QColor("#1e1e2e"))
    palette.setColor(QPalette.ColorRole.ToolTipBase, QColor("#cdd6f4"))
    palette.setColor(QPalette.ColorRole.ToolTipText, QColor("#1e1e2e"))
    palette.setColor(QPalette.ColorRole.Text, QColor("#cdd6f4"))
    palette.setColor(QPalette.ColorRole.Button, QColor("#313244"))
    palette.setColor(QPalette.ColorRole.ButtonText, QColor("#cdd6f4"))
    palette.setColor(QPalette.ColorRole.BrightText, QColor("#f38ba8"))
    palette.setColor(QPalette.ColorRole.Link, QColor("#89b4fa"))
    palette.setColor(QPalette.ColorRole.Highlight, QColor("#89b4fa"))
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor("#1e1e2e"))
    app.setPalette(palette)


def main() -> int:
    log_file = setup_logging()
    install_exception_hook()
    logger.info("Starting Twitch Meme Clipper GUI v%s (log=%s)", __version__, log_file)

    app = QApplication.instance()
    if app is None:
        app = QApplication(sys.argv)

    app.setApplicationName("Twitch Meme Clipper")
    app.setApplicationVersion(__version__)
    apply_dark_palette(app)

    splash = create_startup_splash(f"Ładowanie Twitch Meme Clipper v{__version__}...")
    app.processEvents()

    window = MainWindow()
    splash.showMessage(
        "  Gotowe",
        Qt.AlignmentFlag.AlignBottom | Qt.AlignmentFlag.AlignLeft,
        QColor("#a6e3a1"),
    )
    app.processEvents()

    orig_excepthook = sys.excepthook
    def gui_excepthook(exc_type, exc_value, exc_traceback):
        if issubclass(exc_type, KeyboardInterrupt):
            orig_excepthook(exc_type, exc_value, exc_traceback)
            return
        logger.critical("Uncaught exception", exc_info=(exc_type, exc_value, exc_traceback))
        window.error_handler.report("Nieoczekiwany błąd", exc_value, show_dialog=True)
    sys.excepthook = gui_excepthook

    window.show()
    splash.finish(window)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
