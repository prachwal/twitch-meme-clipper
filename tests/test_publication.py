import httpx
import pytest

from twitch_meme_clipper.ai.meme_evaluator import compute_approval_hash
from twitch_meme_clipper.auth.twitch_oauth import (
    build_authorize_url,
    generate_pkce_pair,
)
from twitch_meme_clipper.models import ClipProject, ClipSegment, MediaInfo
from twitch_meme_clipper.pipeline.publication import (
    compute_request_hash,
    publish_clip_to_twitch,
    quantize_clip_bounds,
)


def test_generate_pkce_pair():
    verifier, challenge = generate_pkce_pair()
    assert len(verifier) >= 30
    assert len(challenge) >= 30


def test_build_authorize_url():
    url = build_authorize_url("my_client_id", "http://localhost", "mystate", "mychallenge", ["editor:manage:clips"])
    assert "client_id=my_client_id" in url
    assert "code_challenge=mychallenge" in url
    assert "scope=editor:manage:clips" in url


def test_quantize_clip_bounds():
    # Test bounds around 581250..608100
    q = quantize_clip_bounds(581250, 608100, vod_duration_ms=1000000, punchline_ms=600000)
    assert q.end_sec == 609
    assert 5.0 <= q.duration_s <= 60.0
    assert q.effective_start_ms >= 0


def test_publish_clip_unapproved_raises():
    project = ClipProject(vod_id="12345")
    clip = ClipSegment(clip_id="c1", start_ms=0, end_ms=10000, title="Test")
    project.clips.append(clip)

    with pytest.raises(PermissionError):
        publish_clip_to_twitch(
            project,
            clip,
            broadcaster_id="b1",
            editor_id="e1",
            client_id="cid",
            access_token="token",
            confirm=True,
            dry_run=False,
        )


def test_publish_clip_mock_transport():
    project = ClipProject(vod_id="12345", media_info=MediaInfo(path="test", duration_ms=100000))
    clip = ClipSegment(clip_id="c1", start_ms=0, end_ms=15000, title="Test Clip")
    
    # Approve clip properly
    clip.human_review.status = "approved"
    clip.human_review.approved_content_hash = compute_approval_hash("12345", 0, 15000, "Test Clip")
    project.clips.append(clip)

    # 1. Dry run / confirm=False -> zero POST requests
    rec = publish_clip_to_twitch(
        project,
        clip,
        broadcaster_id="111",
        editor_id="222",
        client_id="cid",
        access_token="token",
        confirm=False,
        dry_run=True,
    )
    assert rec.status == "none"

    # 2. Successful POST with 202 and delayed GET /helix/clips
    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            return httpx.Response(202, json={"data": [{"id": "clip_abc", "edit_url": "https://clips.twitch.tv/edit"}]})
        elif request.method == "GET" and "/helix/clips" in request.url.path:
            return httpx.Response(200, json={"data": [{"id": "clip_abc", "url": "https://clips.twitch.tv/abc"}]})
        return httpx.Response(404)

    transport = httpx.MockTransport(handler)
    rec_conf = publish_clip_to_twitch(
        project,
        clip,
        broadcaster_id="111",
        editor_id="222",
        client_id="cid",
        access_token="token",
        confirm=True,
        dry_run=False,
        transport=transport,
        poll_delays=[0.0, 0.0],
    )
    assert rec_conf.status == "confirmed"
    assert rec_conf.clip_id == "clip_abc"


def test_publish_clip_401_refresh():
    project = ClipProject(vod_id="12345", media_info=MediaInfo(path="test", duration_ms=100000))
    clip = ClipSegment(clip_id="c1", start_ms=0, end_ms=15000, title="Test Clip")
    clip.human_review.status = "approved"
    clip.human_review.approved_content_hash = compute_approval_hash("12345", 0, 15000, "Test Clip")
    project.clips.append(clip)

    calls = 0
    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if "oauth2/token" in request.url.path:
            return httpx.Response(200, json={"access_token": "new_token", "refresh_token": "new_ref", "expires_in": 3600})
        if request.method == "POST":
            if calls == 1:
                return httpx.Response(401, json={"message": "Unauthorized"})
            return httpx.Response(202, json={"data": [{"id": "clip_refreshed", "edit_url": "https://edit"}]})
        return httpx.Response(200, json={"data": [{"id": "clip_refreshed", "url": "https://url"}]})

    transport = httpx.MockTransport(handler)
    rec = publish_clip_to_twitch(
        project,
        clip,
        broadcaster_id="111",
        editor_id="222",
        client_id="cid",
        access_token="old_token",
        refresh_token="old_ref",
        confirm=True,
        dry_run=False,
        transport=transport,
        poll_delays=[0.0],
    )
    assert rec.status == "confirmed"
    assert rec.clip_id == "clip_refreshed"


def test_publish_clip_uncertain_retry_refusal():
    project = ClipProject(vod_id="12345", media_info=MediaInfo(path="test", duration_ms=100000))
    clip = ClipSegment(clip_id="c1", start_ms=0, end_ms=15000, title="Test Clip")
    clip.human_review.status = "approved"
    clip.human_review.approved_content_hash = compute_approval_hash("12345", 0, 15000, "Test Clip")
    
    # Set existing publication status to uncertain with matching request hash
    q = quantize_clip_bounds(0, 15000, 100000)
    req_hash = compute_request_hash("12345", "111", "222", q.effective_start_ms, q.effective_end_ms, "Test Clip")
    from twitch_meme_clipper.models import PublicationRecord
    clip.publication = PublicationRecord(status="uncertain", request_hash=req_hash)
    project.clips.append(clip)

    with pytest.raises(RuntimeError, match="Publication uncertain"):
        publish_clip_to_twitch(
            project,
            clip,
            broadcaster_id="111",
            editor_id="222",
            client_id="cid",
            access_token="token",
            confirm=True,
            dry_run=False,
        )
