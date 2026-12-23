import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from pathlib import Path

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from twitch_meme_clipper.gui.media_probe_worker import MediaProbeWorker
from twitch_meme_clipper.gui.twitch_publish_worker import TwitchPublishWorker
from twitch_meme_clipper.models import ClipProject, ClipSegment, MediaInfo, PublicationRecord
from twitch_meme_clipper.storage import secret_store


def _ensure_app() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def test_secret_store_migration_from_qsettings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    store: dict[tuple[str, str], str] = {}

    monkeypatch.delenv("MEMECLIP_DISABLE_KEYRING", raising=False)
    monkeypatch.setattr(
        secret_store.keyring,
        "set_password",
        lambda svc, key, val: store.__setitem__((svc, key), val),
    )
    monkeypatch.setattr(
        secret_store.keyring,
        "get_password",
        lambda svc, key: store.get((svc, key)),
    )
    monkeypatch.setattr(
        secret_store.keyring,
        "delete_password",
        lambda svc, key: store.pop((svc, key), None),
    )

    ini_path = tmp_path / "settings.ini"
    qs = QSettings(str(ini_path), QSettings.Format.IniFormat)
    qs.setValue(secret_store.KEY_OPENROUTER_API_KEY, "sk-or-test-123")
    qs.setValue(secret_store.KEY_TWITCH_ACCESS_TOKEN, "tw-tok-456")
    qs.sync()

    migrated = secret_store.migrate_qsettings_secrets(qs)
    assert migrated[secret_store.KEY_OPENROUTER_API_KEY] is True
    assert migrated[secret_store.KEY_TWITCH_ACCESS_TOKEN] is True
    assert secret_store.get_secret(secret_store.KEY_OPENROUTER_API_KEY) == "sk-or-test-123"
    assert secret_store.get_secret(secret_store.KEY_TWITCH_ACCESS_TOKEN) == "tw-tok-456"
    assert qs.value(secret_store.KEY_OPENROUTER_API_KEY, "") == ""
    assert qs.value(secret_store.KEY_TWITCH_ACCESS_TOKEN, "") == ""


def test_media_probe_worker_emits_info(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _ensure_app()
    fake_file = tmp_path / "sample.mp4"
    fake_file.write_bytes(b"00")
    expected = MediaInfo(path=str(fake_file), duration_ms=12345, has_video=True, has_audio=True)

    monkeypatch.setattr(
        "twitch_meme_clipper.gui.media_probe_worker.probe_media",
        lambda path, ffprobe_bin="ffprobe": expected,
    )

    results: list[MediaInfo] = []
    worker = MediaProbeWorker(fake_file)
    worker.probed.connect(results.append)
    worker.run()
    assert results == [expected]


def test_twitch_publish_worker_emits_record(monkeypatch: pytest.MonkeyPatch) -> None:
    _ensure_app()
    proj = ClipProject(vod_id="999", broadcaster_id="b1")
    clip = ClipSegment(id="c1", title="Test Clip", start_ms=1000, end_ms=12000, status="approved")
    expected = PublicationRecord(
        request_hash="abc",
        clip_id="twitch_clip_1",
        url="https://clips.twitch.tv/TestClip",
        status="confirmed",
    )

    monkeypatch.setattr(
        "twitch_meme_clipper.gui.twitch_publish_worker.publish_clip_to_twitch",
        lambda **kwargs: expected,
    )

    out: list[tuple[str, PublicationRecord]] = []
    worker = TwitchPublishWorker(
        project=proj,
        clip=clip,
        broadcaster_id="b1",
        editor_id="e1",
        client_id="cid",
        access_token="tok",
        dry_run=False,
        confirm=True,
    )
    worker.published.connect(lambda cid, rec: out.append((cid, rec)))
    worker.run()
    assert out == [("c1", expected)]
