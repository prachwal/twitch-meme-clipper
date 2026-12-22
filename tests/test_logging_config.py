import logging
from pathlib import Path

from twitch_meme_clipper.logging_config import setup_logging
from twitch_meme_clipper.media.twitch_downloader import resolve_twitch_downloader_cli


def test_setup_logging(tmp_path: Path) -> None:
    log_file = setup_logging(log_dir=tmp_path)
    assert log_file.name == "memeclip.log"
    assert log_file.exists()

    logger = logging.getLogger("test_logger")
    logger.info("Test log message")

    content = log_file.read_text(encoding="utf-8")
    assert "Test log message" in content


def test_resolve_twitch_downloader_cli_found(tmp_path: Path) -> None:
    dummy_exe = tmp_path / "TwitchDownloaderCLI.exe"
    dummy_exe.write_text("dummy")

    resolved = resolve_twitch_downloader_cli(extra_search_dirs=[tmp_path])
    assert Path(resolved).resolve() == dummy_exe.resolve()
