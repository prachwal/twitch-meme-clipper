import json

import httpx
import pytest

from twitch_meme_clipper.ai.openrouter_client import (
    OpenRouterClient,
    resolve_api_key,
)
from twitch_meme_clipper.models import MemeAnalysis, TranscriptResult


def test_resolve_api_key(monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    with pytest.raises(ValueError, match="Brak klucza OPENROUTER_API_KEY"):
        resolve_api_key()

    assert resolve_api_key("  sk-12345  ") == "sk-12345"

    monkeypatch.setenv("OPENROUTER_API_KEY", "  env-key-999  ")
    assert resolve_api_key() == "env-key-999"
    assert resolve_api_key("explicit-key") == "explicit-key"


def test_transcribe_audio_parsing(tmp_path, monkeypatch):
    audio_file = tmp_path / "test.mp3"
    audio_file.write_bytes(b"fake audio data")

    mock_response_data = {
        "text": "Cześć twitch chat!",
        "language": "pl",
        "segments": [
            {
                "start": 0.0,
                "end": 2.5,
                "text": "Cześć twitch chat!",
                "words": [
                    {"word": "Cześć", "start": 0.0, "end": 0.5},
                    {"word": "twitch", "start": 0.6, "end": 1.2},
                    {"word": "chat!", "start": 1.3, "end": 2.5},
                ],
            }
        ],
    }

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "POST"
        assert "/audio/transcriptions" in str(request.url)
        assert request.headers["authorization"] == "Bearer test-key"
        return httpx.Response(200, json=mock_response_data)

    client = OpenRouterClient(api_key="test-key")
    orig_client_init = httpx.Client.__init__

    def mock_client_init(self, *args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(handler)
        orig_client_init(self, *args, **kwargs)

    monkeypatch.setattr(httpx.Client, "__init__", mock_client_init)

    res = client.transcribe_audio(audio_file, origin_ms=1000)

    assert isinstance(res, TranscriptResult)
    assert res.text == "Cześć twitch chat!"
    assert res.language == "pl"
    assert res.origin_ms == 1000
    assert len(res.segments) == 1
    seg = res.segments[0]
    assert seg.start_ms == 1000  # 1000 + 0
    assert seg.end_ms == 3500    # 1000 + 2500
    assert len(seg.words) == 3
    assert seg.words[0].word == "Cześć"
    assert seg.words[0].start_ms == 1000
    assert seg.words[0].end_ms == 1500


def test_transcribe_audio_fallback_no_words(tmp_path, monkeypatch):
    audio_file = tmp_path / "test.mp3"
    audio_file.write_bytes(b"fake audio data")

    mock_response_data = {
        "text": "Tylko tekst bez słów.",
        "language": "pl",
    }

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=mock_response_data)

    client = OpenRouterClient(api_key="test-key")
    orig_client_init = httpx.Client.__init__

    def mock_client_init(self, *args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(handler)
        orig_client_init(self, *args, **kwargs)

    monkeypatch.setattr(httpx.Client, "__init__", mock_client_init)

    res = client.transcribe_audio(audio_file, origin_ms=0)
    assert res.text == "Tylko tekst bez słów."
    assert res.segments == []


def test_analyze_transcript(monkeypatch):
    transcript = TranscriptResult(
        model="whisper", text="Ale akcja", origin_ms=0
    )

    mock_llm_response = {
        "choices": [
            {
                "message": {
                    "content": "```json\n{\n  \"verdict\": \"accept\",\n  \"score\": 95,\n  \"confidence\": 0.98,\n  \"category\": \"funny\",\n  \"title\": \"Niesamowity moment\",\n  \"start_ms\": 0,\n  \"end_ms\": 5000,\n  \"punchline_ms\": 2500,\n  \"explanation\": \"Super śmieszne.\",\n  \"is_false_alarm\": false,\n  \"risk_flags\": []\n}\n```"
                }
            }
        ]
    }

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "POST"
        assert "/chat/completions" in str(request.url)
        return httpx.Response(200, json=mock_llm_response)

    client = OpenRouterClient(api_key="test-key")
    orig_client_init = httpx.Client.__init__

    def mock_client_init(self, *args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(handler)
        orig_client_init(self, *args, **kwargs)

    monkeypatch.setattr(httpx.Client, "__init__", mock_client_init)

    chat_ctx = {
        "window_start_ms": 0,
        "window_end_ms": 6000,
        "total_messages": 10,
        "unique_users": 5,
        "laugh_hits": 4,
        "alert_or_bot_hits": 0,
        "messages": [{"offset_ms": 1500, "text": "KEKW"}],
    }

    analysis = client.analyze_transcript(
        transcript,
        model="google/gemini-2.5-flash",
        range_start_ms=0,
        range_end_ms=5000,
        chat_context=chat_ctx,
    )

    assert isinstance(analysis, MemeAnalysis)
    assert analysis.verdict == "accept"
    assert analysis.score == 95
    assert analysis.confidence == 0.98
    assert analysis.title == "Niesamowity moment"
    assert analysis.model == "google/gemini-2.5-flash"
    assert analysis.is_false_alarm is False
    assert analysis.risk_flags == []


def test_analyze_transcript_false_alarm(monkeypatch):
    transcript = TranscriptResult(
        model="whisper", text="!lurk", origin_ms=0
    )

    mock_llm_response = {
        "choices": [
            {
                "message": {
                    "content": "{\n  \"verdict\": \"reject\",\n  \"score\": 5,\n  \"confidence\": 0.99,\n  \"category\": \"bot_command\",\n  \"title\": \"False Alarm Lurk\",\n  \"start_ms\": 0,\n  \"end_ms\": 3000,\n  \"punchline_ms\": null,\n  \"explanation\": \"Bot command / lurk.\",\n  \"is_false_alarm\": true,\n  \"risk_flags\": [\"bot_command\"]\n}"
                }
            }
        ]
    }

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=mock_llm_response)

    client = OpenRouterClient(api_key="test-key")
    orig_client_init = httpx.Client.__init__

    def mock_client_init(self, *args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(handler)
        orig_client_init(self, *args, **kwargs)

    monkeypatch.setattr(httpx.Client, "__init__", mock_client_init)

    analysis = client.analyze_transcript(transcript, model="google/gemini-2.5-flash")
    assert analysis.verdict == "reject"
    assert analysis.is_false_alarm is True
    assert "bot_command" in analysis.risk_flags


def test_analyze_transcript_normalizes_skip_verdict(monkeypatch: pytest.MonkeyPatch) -> None:
    transcript = TranscriptResult(model="test", text="...", segments=[])
    mock_llm_response = {
        "choices": [
            {
                "message": {
                    "content": json.dumps(
                        {
                            "verdict": "skip",
                            "score": 15,
                            "confidence": 0.8,
                            "title": "Nuda",
                            "explanation": "Brak mema",
                        }
                    )
                }
            }
        ]
    }

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=mock_llm_response)

    client = OpenRouterClient(api_key="test-key")
    orig_client_init = httpx.Client.__init__

    def mock_client_init(self, *args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(handler)
        orig_client_init(self, *args, **kwargs)

    monkeypatch.setattr(httpx.Client, "__init__", mock_client_init)
    analysis = client.analyze_transcript(transcript)
    assert analysis.verdict == "reject"
