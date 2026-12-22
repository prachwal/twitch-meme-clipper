import json

from twitch_meme_clipper.models import MemeAnalysis, TranscriptResult, TranscriptSegment
from twitch_meme_clipper.storage.analysis_io import save_analysis_bundle


def test_save_analysis_bundle_json(tmp_path):
    out_path = tmp_path / "bundle.json"
    transcript = TranscriptResult(
        model="whisper", text="Test transkryptu", segments=[TranscriptSegment(start_ms=0, end_ms=1000, text="Test")]
    )
    analysis = MemeAnalysis(
        model="gemini", verdict="accept", score=90, confidence=0.9, title="Klip testowy"
    )

    saved = save_analysis_bundle(out_path, "source.mp4", 0, 5000, transcript, analysis)
    assert saved == out_path
    assert out_path.exists()

    data = json.loads(out_path.read_text(encoding="utf-8"))
    assert data["source_path"] == "source.mp4"
    assert data["transcript"]["text"] == "Test transkryptu"
    assert data["analysis"]["title"] == "Klip testowy"


def test_save_analysis_bundle_txt(tmp_path):
    out_path = tmp_path / "bundle.txt"
    transcript = TranscriptResult(
        model="whisper", text="Test transkryptu", segments=[TranscriptSegment(start_ms=0, end_ms=1000, text="Test")]
    )
    analysis = MemeAnalysis(
        model="gemini", verdict="review", score=75, confidence=0.8, title="Inny klip", explanation="Cos tam"
    )

    saved = save_analysis_bundle(out_path, "source.mp4", 1000, 6000, transcript, analysis)
    assert saved == out_path
    assert out_path.exists()

    content = out_path.read_text(encoding="utf-8")
    assert "RAPORT ANALIZY MEM CLIPA" in content
    assert "Inny klip" in content
    assert "REVIEW" in content
    assert "[0ms - 1000ms] Test" in content
