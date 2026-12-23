import re

import httpx
from pydantic import BaseModel


def parse_twitch_duration_ms(duration_str: str) -> int:
    if not duration_str or not isinstance(duration_str, str):
        raise ValueError(f"Invalid duration string: {duration_str}")
    
    match = re.match(r"^(?:(\d+)h)?(?:(\d+)m)?(?:(\d+)s)?$", duration_str.strip())
    if not match or not any(match.groups()):
        raise ValueError(f"Invalid duration format: {duration_str}")
    
    hours = int(match.group(1) or 0)
    minutes = int(match.group(2) or 0)
    seconds = int(match.group(3) or 0)
    
    return ((hours * 3600) + (minutes * 60) + seconds) * 1000


class VodMetadata(BaseModel):
    id: str
    user_id: str
    user_login: str = ""
    title: str = ""
    duration_ms: int
    created_at: str = ""
    url: str = ""
    language: str = ""


class VodNotFoundError(Exception):
    pass


class TwitchHelixClient:
    def __init__(
        self,
        client_id: str = "",
        access_token: str = "",
        base_url: str = "https://api.twitch.tv/helix",
        transport: httpx.BaseTransport | None = None,
    ):
        self.client_id = client_id
        self.access_token = access_token
        self.base_url = base_url.rstrip("/")
        self.transport = transport

    def _get_headers(self) -> dict[str, str]:
        headers = {}
        if self.client_id:
            headers["Client-Id"] = self.client_id
        if self.access_token:
            headers["Authorization"] = f"Bearer {self.access_token}"
        return headers

    def get_video_metadata(self, vod_id: str) -> VodMetadata:
        url = f"{self.base_url}/videos"
        params = {"id": vod_id}
        with httpx.Client(transport=self.transport) as client:
            response = client.get(url, params=params, headers=self._get_headers())
            if response.status_code in (401, 403, 404, 429):
                if response.status_code == 404:
                    raise VodNotFoundError(f"VOD {vod_id} not found")
                response.raise_for_status()
            response.raise_for_status()
            data = response.json().get("data", [])
            if not data:
                raise VodNotFoundError(f"VOD {vod_id} not found")
            item = data[0]
            duration_str = item.get("duration", "0s")
            duration_ms = parse_twitch_duration_ms(duration_str)
            return VodMetadata(
                id=item.get("id", vod_id),
                user_id=item.get("user_id", ""),
                user_login=item.get("user_login", ""),
                title=item.get("title", ""),
                duration_ms=duration_ms,
                created_at=item.get("created_at", ""),
                url=item.get("url", f"https://twitch.tv/videos/{vod_id}"),
                language=item.get("language", ""),
            )

    def list_channel_videos(
        self, user_id: str, limit: int = 100, cursor: str | None = None
    ) -> tuple[list[VodMetadata], str | None]:
        url = f"{self.base_url}/videos"
        params: dict[str, str | int] = {"user_id": user_id, "first": min(limit, 100)}
        if cursor:
            params["after"] = cursor
        with httpx.Client(transport=self.transport) as client:
            response = client.get(url, params=params, headers=self._get_headers())
            response.raise_for_status()
            body = response.json()
            data = body.get("data", [])
            pagination = body.get("pagination", {})
            next_cursor = pagination.get("cursor")
            
            videos = []
            for item in data:
                duration_str = item.get("duration", "0s")
                try:
                    duration_ms = parse_twitch_duration_ms(duration_str)
                except ValueError:
                    duration_ms = 0
                videos.append(
                    VodMetadata(
                        id=item.get("id", ""),
                        user_id=item.get("user_id", user_id),
                        user_login=item.get("user_login", ""),
                        title=item.get("title", ""),
                        duration_ms=duration_ms,
                        created_at=item.get("created_at", ""),
                        url=item.get("url", ""),
                        language=item.get("language", ""),
                    )
                )
            return videos, next_cursor

    def get_clips(
        self,
        broadcaster_id: str,
        clip_id: str | None = None,
        started_at: str | None = None,
        ended_at: str | None = None,
    ) -> list[dict]:
        url = f"{self.base_url}/clips"
        params: dict[str, str] = {"broadcaster_id": broadcaster_id}
        if clip_id:
            params["id"] = clip_id
        if started_at:
            params["started_at"] = started_at
        if ended_at:
            params["ended_at"] = ended_at
        with httpx.Client(transport=self.transport) as client:
            response = client.get(url, params=params, headers=self._get_headers())
            response.raise_for_status()
            return response.json().get("data", [])
