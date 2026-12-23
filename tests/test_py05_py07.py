
import pytest

from twitch_meme_clipper.ai.asr_service import transcribe_with_cache
from twitch_meme_clipper.ai.context_builder import redact_pii
from twitch_meme_clipper.ai.meme_evaluator import (
    apply_nms_to_clips,
    approve_clip,
    invalidate_approval_if_changed,
    validate_llm_evaluation,
)
from twitch_meme_clipper.ai.openrouter_client import OpenRouterClient
from twitch_meme_clipper.models import (
    ClipSegment,
    MemeAnalysis,
)


@pytest.fixture
def temp_audio(tmp_path):
    p = tmp_path / "test.mp3"
    p.write_bytes(b"dummy audio content")
    return p

def test_transcribe_with_cache(tmp_path, temp_audio):
    client = OpenRouterClient(api_key="sk-test")
    with pytest.raises(PermissionError):
        transcribe_with_cache(temp_audio, tmp_path, client, cloud_processing_allowed=False)

def test_redact_pii():
    text = "Contact user@example.com or phone 123-456-7890 or @operator with token sk-proj-1234567890abcdef and url ?foo=bar&baz=qux"
    redacted = redact_pii(text)
    assert "[EMAIL]" in redacted
    assert "[PHONE]" in redacted
    assert "@user" in redacted
    assert "[TOKEN]" in redacted
    assert "?foo=[REDACTED]" in redacted

def test_validate_llm_evaluation():
    analysis = MemeAnalysis(
        model="test",
        verdict="accept",
        score=90,
        confidence=0.9,
        start_ms=1000,
        end_ms=4000, # 3s - too short (<5s)
        evidence_ids=["seg_123"]
    )
    valid, errors = validate_llm_evaluation(analysis, 0, 10000, {"seg_456"})
    assert not valid
    assert any("out of range" in e for e in errors)
    assert any("Unknown evidence ID" in e for e in errors)

def test_approval_lifecycle():
    clip = ClipSegment(title="Test Clip", start_ms=0, end_ms=10000)
    vod_id = "vod_123"
    approve_clip(clip, vod_id, reviewer="operator")
    assert clip.human_review.status == "approved"
    assert clip.status == "approved"

    # Change title
    clip.title = "Modified Title"
    invalidate_approval_if_changed(clip, vod_id)
    assert clip.human_review.status == "pending"
    assert clip.status == "draft"

def test_apply_nms_to_clips():
    c1 = ClipSegment(title="A", start_ms=0, end_ms=10000, analysis=MemeAnalysis(model="m", score=90, confidence=0.9))
    c2 = ClipSegment(title="B", start_ms=2000, end_ms=8000, analysis=MemeAnalysis(model="m", score=80, confidence=0.8))
    clips = [c1, c2]
    apply_nms_to_clips(clips, iou_threshold=0.5)
    assert c2.duplicate_of == c1.id
