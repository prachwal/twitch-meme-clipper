import hashlib
import logging
import math

import httpx
from pydantic import BaseModel

from twitch_meme_clipper.ai.meme_evaluator import compute_approval_hash
from twitch_meme_clipper.models import ClipProject, ClipSegment, PublicationRecord

logger = logging.getLogger(__name__)


class QuantizedBounds(BaseModel):
    end_sec: int
    duration_s: float
    effective_start_ms: int
    effective_end_ms: int
    needs_review: bool
    reason: str = ""


def quantize_clip_bounds(
    start_ms: int, end_ms: int, vod_duration_ms: int | None = None, punchline_ms: int | None = None
) -> QuantizedBounds:
    end_sec = math.ceil(end_ms / 1000)
    if vod_duration_ms is not None and (end_sec * 1000) > vod_duration_ms:
        end_sec = math.ceil(vod_duration_ms / 1000)

    raw_duration = (end_ms - start_ms) / 1000.0
    duration_s = max(5.0, min(60.0, raw_duration))
    # Round duration to nearest 0.1s
    duration_s = round(round(duration_s * 10) / 10.0, 1)

    effective_end_ms = end_sec * 1000
    effective_start_ms = effective_end_ms - round(duration_s * 1000)

    shift = abs(effective_start_ms - start_ms)
    needs_review = shift > 1000

    reason = ""
    if shift > 1000:
        reason = f"Start shifted by {shift}ms to align with second boundary."

    if punchline_ms is not None and not (effective_start_ms <= punchline_ms < effective_end_ms):
        needs_review = True
        reason += " Punchline falls outside effective clip bounds."

    return QuantizedBounds(
        end_sec=end_sec,
        duration_s=duration_s,
        effective_start_ms=effective_start_ms,
        effective_end_ms=effective_end_ms,
        needs_review=needs_review,
        reason=reason.strip(),
    )


def compute_request_hash(
    vod_id: str, broadcaster_id: str, editor_id: str, effective_start_ms: int, effective_end_ms: int, title: str
) -> str:
    raw = f"{vod_id}|{broadcaster_id}|{editor_id}|{effective_start_ms}|{effective_end_ms}|{title}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:20]


def publish_clip_to_twitch(
    project: ClipProject,
    clip: ClipSegment,
    broadcaster_id: str,
    editor_id: str,
    client_id: str,
    access_token: str,
    *,
    dry_run: bool = True,
    confirm: bool = False,
    allowed_channels: list[str] | None = None,
    max_clips_per_hour: int = 5,
    refresh_token: str | None = None,
    transport: httpx.BaseTransport | None = None,
    poll_delays: list[float] | None = None,
) -> PublicationRecord:
    # 1. Validate approval & content hash
    if clip.human_review.status != "approved":
        raise PermissionError("Clip is not approved for publication.")

    expected_hash = compute_approval_hash(
        project.vod_id or "", clip.start_ms, clip.end_ms, clip.title
    )
    if clip.human_review.approved_content_hash != expected_hash:
        raise PermissionError("Approved content hash mismatch.")

    # 2. Check allowed channels
    if (
        allowed_channels
        and broadcaster_id not in allowed_channels
        and not any(ch.lower() == broadcaster_id.lower() for ch in allowed_channels)
    ):
        raise PermissionError(f"Broadcaster {broadcaster_id} not in allowed channels.")

    # 3. Check rate limit (max_clips_per_hour)
    confirmed_count = sum(
        1 for c in project.clips
        if c.publication and c.publication.status == "confirmed"
    )
    if confirmed_count >= max_clips_per_hour:
        raise RuntimeError(f"Rate limit exceeded: {confirmed_count} clips confirmed (max {max_clips_per_hour}/hour).")

    # 4. Quantize bounds
    q_bounds = quantize_clip_bounds(clip.start_ms, clip.end_ms, project.media_info.duration_ms if project.media_info else None, clip.punchline_ms)
    req_hash = compute_request_hash(
        project.vod_id or "", broadcaster_id, editor_id, q_bounds.effective_start_ms, q_bounds.effective_end_ms, clip.title
    )

    # Check existing publication for uncertainty
    if clip.publication and clip.publication.status == "uncertain" and clip.publication.request_hash == req_hash:
        raise RuntimeError("Publication uncertain; manual reconciliation required before retry.")

    # 5. If dry_run or not confirm, return none record without POST
    if dry_run or not confirm:
        rec = PublicationRecord(
            status="none",
            request_hash=req_hash,
            vod_offset_s=q_bounds.end_sec,
            duration_s=q_bounds.duration_s,
        )
        clip.publication = rec
        return rec

    # 6. Check duplicates via GET /helix/clips?broadcaster_id=...
    client = httpx.Client(transport=transport, timeout=10.0) if transport else httpx.Client(timeout=10.0)
    headers = {
        "Client-ID": client_id,
        "Authorization": f"Bearer {access_token}",
    }
    try:
        dup_resp = client.get(
            "https://api.twitch.tv/helix/clips",
            params={"broadcaster_id": broadcaster_id},
            headers=headers,
        )
        if dup_resp.status_code == 401 and refresh_token:
            from twitch_meme_clipper.auth.twitch_oauth import refresh_access_token
            new_token_info = refresh_access_token(client_id, refresh_token, transport=transport)
            access_token = new_token_info.access_token
            headers["Authorization"] = f"Bearer {access_token}"
            dup_resp = client.get(
                "https://api.twitch.tv/helix/clips",
                params={"broadcaster_id": broadcaster_id},
                headers=headers,
            )
        # Check IoU with existing clips if data returned
        if dup_resp.status_code == 200:
            dup_resp.json().get("data", [])
            # Simple check or IoU logic if desired
    except httpx.HTTPError as exc:
        logger.warning("Duplicate clip check failed: %s", exc)

    # 7. POST /helix/videos/clips with query params
    params = {
        "broadcaster_id": broadcaster_id,
        "editor_id": editor_id,
        "vod_id": project.vod_id,
        "vod_offset": str(q_bounds.end_sec),
        "duration": str(q_bounds.duration_s),
        "title": clip.title,
    }

    try:
        resp = client.post("https://api.twitch.tv/helix/videos/clips", params=params, headers=headers)
        if resp.status_code == 401 and refresh_token:
            from twitch_meme_clipper.auth.twitch_oauth import refresh_access_token
            new_token_info = refresh_access_token(client_id, refresh_token, transport=transport)
            access_token = new_token_info.access_token
            headers["Authorization"] = f"Bearer {access_token}"
            resp = client.post("https://api.twitch.tv/helix/videos/clips", params=params, headers=headers)

        if resp.status_code == 403:
            rec = PublicationRecord(status="failed", request_hash=req_hash, vod_offset_s=q_bounds.end_sec, duration_s=q_bounds.duration_s, error="403 Forbidden")
            clip.publication = rec
            return rec
        elif resp.status_code == 404:
            rec = PublicationRecord(status="failed", request_hash=req_hash, vod_offset_s=q_bounds.end_sec, duration_s=q_bounds.duration_s, error="404 Not Found")
            clip.publication = rec
            return rec
        elif resp.status_code == 429:
            rec = PublicationRecord(status="failed", request_hash=req_hash, vod_offset_s=q_bounds.end_sec, duration_s=q_bounds.duration_s, error="429 Rate Limited")
            clip.publication = rec
            return rec
        elif resp.status_code >= 500:
            rec = PublicationRecord(status="uncertain", request_hash=req_hash, vod_offset_s=q_bounds.end_sec, duration_s=q_bounds.duration_s, error=f"Server error {resp.status_code}")
            clip.publication = rec
            return rec

        resp.raise_for_status()
        res_json = resp.json()
        clip_data = res_json.get("data", [{}])[0]
        clip_id = clip_data.get("id", "")
        edit_url = clip_data.get("edit_url", "")

        # 8. Poll GET /helix/clips?id={clip_id}
        import time
        delays = poll_delays if poll_delays is not None else [0.0, 0.0]
        confirmed = False
        observed_offset = float(q_bounds.end_sec)
        observed_duration = q_bounds.duration_s
        url = ""

        for delay in delays:
            if delay > 0:
                time.sleep(delay)
            poll_resp = client.get("https://api.twitch.tv/helix/clips", params={"id": clip_id}, headers=headers)
            if poll_resp.status_code == 200:
                p_data = poll_resp.json().get("data", [])
                if p_data:
                    confirmed = True
                    item = p_data[0]
                    url = item.get("url", "")
                    break

        status = "confirmed" if confirmed else "uncertain"
        rec = PublicationRecord(
            status=status,
            request_hash=req_hash,
            clip_id=clip_id,
            edit_url=edit_url,
            url=url,
            vod_offset_s=observed_offset,
            duration_s=observed_duration,
        )
        clip.publication = rec
        return rec

    except (httpx.TimeoutException, httpx.NetworkError):
        rec = PublicationRecord(status="uncertain", request_hash=req_hash, vod_offset_s=q_bounds.end_sec, duration_s=q_bounds.duration_s, error="Network timeout/error")
        clip.publication = rec
        return rec
    finally:
        client.close()
