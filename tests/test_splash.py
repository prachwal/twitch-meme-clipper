import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from twitch_meme_clipper import __version__
from twitch_meme_clipper.gui.splash import (
    AboutDialog,
    create_splash_pixmap,
    create_startup_splash,
    resolve_doc_path,
)


def _ensure_app() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def test_version_and_splash_pixmap() -> None:
    _ensure_app()
    assert __version__ == "0.2.1"
    pixmap = create_splash_pixmap()
    assert not pixmap.isNull()
    assert pixmap.width() == 540
    assert pixmap.height() == 310


def test_startup_splash_and_about_dialog() -> None:
    _ensure_app()
    splash = create_startup_splash("Test...")
    assert splash is not None
    splash.close()

    dlg = AboutDialog()
    assert __version__ in dlg.windowTitle()
    dlg.close()


def test_resolve_doc_path_finds_user_guide() -> None:
    path = resolve_doc_path("USER_GUIDE.md")
    assert path is not None
    assert path.name == "USER_GUIDE.md"
