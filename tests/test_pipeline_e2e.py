import json
from pathlib import Path

import pytest

from twitch_meme_clipper.ai.openrouter_client import OpenRouterClient
from twitch_meme_clipper.chat.peak_detector import ChatPeak
from twitch_meme_clipper.config import AppConfig
from twitch_meme_clipper.mcp.server import mcp
from twitch_meme_clipper.models import ClipProject, MediaInfo
from twitch_meme_clipper.pipeline.jobs import resume_job
from twitch_meme_clipper.pipeline.service import PipelineService


def build_synthetic_chat_json(
    chat_path: Path, spike_times_sec: list[int] | None = None, duration_sec: int = 1800
):
    """Helper to build synthetic Twitch chat JSON with steady baseline plus distinct laugh spikes."""
    if spike_times_sec is None:
        spike_times_sec = [600, 1200]
    messages = []
    for t in range(0, duration_sec, 5):
        messages.append(
            {
                "content_offset_seconds": t,
                "commenter": {"display_name": f"user_base_{t}"},
                "message": {"body": "hello chat"},
            }
        )

    for st_sec in spike_times_sec:
        for i in range(12):
            messages.append(
                {
                    "content_offset_seconds": st_sec + (i * 0.1),
                    "commenter": {"display_name": f"laugh_user_{st_sec}_{i}"},
                    "message": {"body": "KEKW LUL OMEGA LMAO"},
                }
            )

    chat_data = {"comments": messages}
    with open(chat_path, "w", encoding="utf-8") as f:
        json.dump(chat_data, f)
    return chat_path


@pytest.fixture
def mock_openrouter_transport(monkeypatch):
    stt_calls = 0
    llm_calls = 0

    def mock_transcribe(self, audio_path, **kwargs):
        nonlocal stt_calls
        stt_calls += 1
        from twitch_meme_clipper.models import TranscriptResult, TranscriptSegment
        return TranscriptResult(
            model=self.model,
            text=f"This is a hilarious funny meme moment in stream {stt_calls}.",
            segments=[TranscriptSegment(start_ms=0, end_ms=10000, text=f"Moment {stt_calls}")]
        )

    def mock_analyze(self, context, model=None, **kwargs):
        nonlocal llm_calls
        llm_calls += 1
        from twitch_meme_clipper.models import MemeAnalysis
        return MemeAnalysis(
            model=model or self.model,
            score=90,
            confidence=0.95,
            category="funny",
            title=f"Hilarious Clip {llm_calls}",
            explanation="Epic laugh spike and hilarious joke.",
            start_ms=0,
            end_ms=10000,
            punchline_ms=5000,
            verdict="accept"
        )

    monkeypatch.setattr(OpenRouterClient, "transcribe_audio", mock_transcribe)
    monkeypatch.setattr(OpenRouterClient, "analyze_transcript", mock_analyze)

    return lambda: stt_calls, lambda: llm_calls


def test_pipeline_e2e_offline_and_resume(tmp_path, monkeypatch, mock_openrouter_transport):
    get_stt_count, get_llm_count = mock_openrouter_transport

    proj_dir = tmp_path / "vod_test123"
    proj_dir.mkdir(parents=True, exist_ok=True)
    project_file = proj_dir / "project.clipproj.json"
    chat_file = proj_dir / "chat.json"

    build_synthetic_chat_json(chat_file, spike_times_sec=[600, 1200], duration_sec=1800)

    # Use distinct dummy audio files for each window so their hashes differ and don't share cache!
    dummy_audio_1 = proj_dir / "dummy_1.m4a"
    dummy_audio_1.write_bytes(b"RIFF....WAVEfmt ....data.... 1")
    dummy_audio_2 = proj_dir / "dummy_2.m4a"
    dummy_audio_2.write_bytes(b"RIFF....WAVEfmt ....data.... 2")

    def mock_ensure_audio(*a, **kw):
        return dummy_audio_1

    def mock_extract(project, win, proj_dir, **kw):
        if "1200" in str(win.start_ms) or win.start_ms > 1000000:
            return dummy_audio_2
        return dummy_audio_1

    project = ClipProject(
        vod_id="test123",
        vod_url="https://twitch.tv/videos/test123",
        chat_path=str(chat_file.resolve()),
        media_info=MediaInfo(
            path=str(dummy_audio_1.resolve()),
            duration_ms=1800000,
            width=1920,
            height=1080,
            fps=30.0,
            has_audio=True,
        ),
    )
    with open(project_file, "w", encoding="utf-8") as f:
        f.write(project.model_dump_json())

    monkeypatch.setattr(
        "twitch_meme_clipper.pipeline.service.ensure_audio_window", mock_ensure_audio
    )
    monkeypatch.setattr(
        "twitch_meme_clipper.pipeline.service.extract_snippet_for_window",
        mock_extract,
    )
    monkeypatch.setattr(
        "twitch_meme_clipper.pipeline.service.detect_peaks_from_chat_file",
        lambda *a, **kw: [
            ChatPeak(
                peak_ms=600000,
                window_start_ms=540000,
                window_end_ms=625000,
                score=0.9,
                message_count=12,
                unique_users=10,
                laugh_hits=12,
                sample_messages=["KEKW"],
            ),
            ChatPeak(
                peak_ms=1200000,
                window_start_ms=1140000,
                window_end_ms=1225000,
                score=0.9,
                message_count=12,
                unique_users=10,
                laugh_hits=12,
                sample_messages=["LUL"],
            ),
        ],
    )

    config = AppConfig(cloud_processing_allowed=True, project_root=tmp_path)
    asr_client = OpenRouterClient(api_key="mock-key", model="openai/whisper-large-v3-turbo")

    service = PipelineService(config=config, asr_client=asr_client)
    job = service.run_pipeline(project_file, dry_run=False)

    assert job.state == "succeeded"
    project_reloaded = ClipProject.model_validate_json(
        project_file.read_text(encoding="utf-8")
    )
    assert len(project_reloaded.clips) == 2
    assert get_stt_count() == 2
    assert get_llm_count() == 2

    for clip in project_reloaded.clips:
        assert clip.human_review is not None
        assert clip.human_review.status == "pending"

    job_file = proj_dir / "jobs" / f"{job.job_id}.json"
    assert job_file.exists()

    stt_before = get_stt_count()
    llm_before = get_llm_count()

    resumed_job = resume_job(job_file, config=config)
    assert resumed_job.state == "succeeded"
    assert get_stt_count() == stt_before  # ZERO duplicate requests on resume!
    assert get_llm_count() == llm_before


def test_pipeline_zero_peaks(tmp_path, monkeypatch):
    proj_dir = tmp_path / "vod_zero"
    proj_dir.mkdir(parents=True, exist_ok=True)
    project_file = proj_dir / "project.clipproj.json"
    chat_file = proj_dir / "chat.json"

    chat_file.write_text(json.dumps({"comments": []}), encoding="utf-8")

    dummy_audio = proj_dir / "dummy.m4a"
    dummy_audio.write_bytes(b"RIFF")

    project = ClipProject(
        vod_id="zero123",
        vod_url="https://twitch.tv/videos/zero123",
        chat_path=str(chat_file.resolve()),
        media_info=MediaInfo(
            path=str(dummy_audio.resolve()),
            duration_ms=300000,
            width=1920,
            height=1080,
            fps=30.0,
            has_audio=True,
        ),
    )
    project_file.write_text(project.model_dump_json(), encoding="utf-8")

    monkeypatch.setattr(
        "twitch_meme_clipper.pipeline.service.detect_peaks_from_chat_file",
        lambda *a, **kw: [],
    )

    config = AppConfig(cloud_processing_allowed=True, project_root=tmp_path)
    service = PipelineService(config=config)
    job = service.run_pipeline(project_file)

    assert job.state == "completed_no_candidates"


def test_pipeline_missing_chat(tmp_path):
    proj_dir = tmp_path / "vod_missing"
    proj_dir.mkdir(parents=True, exist_ok=True)
    project_file = proj_dir / "project.clipproj.json"

    dummy_audio = proj_dir / "dummy.m4a"
    dummy_audio.write_bytes(b"RIFF")

    project = ClipProject(
        vod_id="missing123",
        vod_url="https://twitch.tv/videos/missing123",
        chat_path=str((proj_dir / "nonexistent.json").resolve()),
        media_info=MediaInfo(
            path=str(dummy_audio.resolve()),
            duration_ms=300000,
            width=1920,
            height=1080,
            fps=30.0,
            has_audio=True,
        ),
    )
    project_file.write_text(project.model_dump_json(), encoding="utf-8")

    config = AppConfig(cloud_processing_allowed=True, project_root=tmp_path)
    service = PipelineService(config=config)
    job = service.run_pipeline(project_file)

    assert job.state == "blocked_missing_chat"


def test_pipeline_cloud_disabled(tmp_path, monkeypatch):
    proj_dir = tmp_path / "vod_cloud_disabled"
    proj_dir.mkdir(parents=True, exist_ok=True)
    project_file = proj_dir / "project.clipproj.json"
    chat_file = proj_dir / "chat.json"
    build_synthetic_chat_json(chat_file, spike_times_sec=[600], duration_sec=900)

    dummy_audio = proj_dir / "dummy.m4a"
    dummy_audio.write_bytes(b"RIFF")

    project = ClipProject(
        vod_id="cloud123",
        vod_url="https://twitch.tv/videos/cloud123",
        chat_path=str(chat_file.resolve()),
        media_info=MediaInfo(
            path=str(dummy_audio.resolve()),
            duration_ms=900000,
            width=1920,
            height=1080,
            fps=30.0,
            has_audio=True,
        ),
    )
    project_file.write_text(project.model_dump_json(), encoding="utf-8")

    monkeypatch.setattr(
        "twitch_meme_clipper.pipeline.service.detect_peaks_from_chat_file",
        lambda *a, **kw: [
            ChatPeak(
                peak_ms=600000,
                window_start_ms=540000,
                window_end_ms=625000,
                score=0.9,
                message_count=12,
                unique_users=10,
                laugh_hits=12,
                sample_messages=["KEKW"],
            )
        ],
    )

    config = AppConfig(cloud_processing_allowed=False, project_root=tmp_path)
    service = PipelineService(config=config)
    job = service.run_pipeline(project_file)

    assert job.state == "blocked"


@pytest.mark.anyio
async def test_mcp_stdio_e2e(tmp_path):
    tools = await mcp.list_tools()
    tool_names = [t.name for t in tools]
    expected_tools = [
        "start_analysis",
        "get_job",
        "list_candidates",
        "approve_candidate",
        "preview_publication",
        "publish_approved",
        "get_diagnostics",
    ]
    for et in expected_tools:
        assert et in tool_names

    diag = await mcp.call_tool("get_diagnostics", {})
    assert diag is not None

    proj_res = await mcp.call_tool(
        "create_vod_project",
        {"vod_url_or_id": "123456789", "projects_dir": str(tmp_path)},
    )
    res_dict = (
        proj_res.structured_content
        if hasattr(proj_res, "structured_content") and proj_res.structured_content
        else proj_res
    )
    assert "project_path" in res_dict or (
        hasattr(proj_res, "content")
        and any("project_path" in str(c) for c in proj_res.content)
    )
