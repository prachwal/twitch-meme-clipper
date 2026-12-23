from __future__ import annotations

import logging

from PySide6.QtCore import QThread, Signal

from twitch_meme_clipper.models import ClipProject, ClipSegment
from twitch_meme_clipper.pipeline.publication import publish_clip_to_twitch

logger = logging.getLogger(__name__)


class TwitchPublishWorker(QThread):
    """Background worker that creates a native Twitch clip via Helix API."""

    published = Signal(str, object)  # clip_id, PublicationRecord
    error = Signal(str)

    def __init__(
        self,
        *,
        project: ClipProject,
        clip: ClipSegment,
        broadcaster_id: str,
        editor_id: str,
        client_id: str,
        access_token: str,
        refresh_token: str | None = None,
        allowed_channels: list[str] | None = None,
        dry_run: bool = False,
        confirm: bool = True,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.project = project
        self.clip = clip
        self.broadcaster_id = broadcaster_id
        self.editor_id = editor_id
        self.client_id = client_id
        self.access_token = access_token
        self.refresh_token = refresh_token
        self.allowed_channels = allowed_channels
        self.dry_run = dry_run
        self.confirm = confirm

    def run(self) -> None:
        try:
            rec = publish_clip_to_twitch(
                project=self.project,
                clip=self.clip,
                broadcaster_id=self.broadcaster_id,
                editor_id=self.editor_id,
                client_id=self.client_id,
                access_token=self.access_token,
                refresh_token=self.refresh_token,
                allowed_channels=self.allowed_channels,
                dry_run=self.dry_run,
                confirm=self.confirm,
            )
            if not self.isInterruptionRequested():
                self.published.emit(self.clip.id, rec)
        except Exception as exc:
            logger.exception("TwitchPublishWorker failed for clip %s", self.clip.id)
            if not self.isInterruptionRequested():
                self.error.emit(str(exc))
