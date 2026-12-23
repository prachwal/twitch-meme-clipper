import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSettings, Qt
from PySide6.QtWidgets import QApplication

from twitch_meme_clipper.gui.active_tasks_panel import ActiveTasksPanel
from twitch_meme_clipper.gui.ai_panel import AiPanel
from twitch_meme_clipper.gui.app import apply_dark_palette
from twitch_meme_clipper.gui.chat_panel import ChatPanel
from twitch_meme_clipper.gui.clips_panel import ClipsPanel, format_ms
from twitch_meme_clipper.gui.main_window import MainWindow
from twitch_meme_clipper.gui.playback_controls import (
    PlaybackControlsWidget,
    format_hms,
    ms_to_qtime,
    qtime_to_ms,
)
from twitch_meme_clipper.gui.setup_panel import SetupPanel
from twitch_meme_clipper.gui.twitch_vod_dialog import TwitchVodDialog
from twitch_meme_clipper.models import ClipProject, ClipSegment, MemeAnalysis, TranscriptResult


@pytest.fixture(scope="session")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    apply_dark_palette(app)
    yield app


def test_format_ms():
    assert format_ms(500) == "00:00.500"
    assert format_ms(5000) == "00:05.000"
    assert format_ms(65000) == "01:05.000"
    assert format_ms(3661000) == "01:01:01.000"


def test_playback_controls(qapp):
    assert format_hms(5000) == "00:00:05"
    qtime = ms_to_qtime(125000)
    assert qtime_to_ms(qtime) == 125000

    widget = PlaybackControlsWidget()
    widget.set_duration_ms(60000)
    widget.set_position_ms(15000)
    widget.set_range_ms(2000, 12000)
    widget.set_playing(True)
    widget.set_loop_checked(True)
    assert widget.chk_loop.isChecked()


def test_clips_panel(qapp):
    panel = ClipsPanel()
    panel.update_selection(1000, 6000)
    assert panel.btn_update_bounds is not None
    
    clip1 = ClipSegment(
        id="test1",
        title="Test Clip Approved",
        start_ms=1000,
        end_ms=6000,
        status="approved",
        notes="Important note here",
    )
    clip2 = ClipSegment(
        id="test2",
        title="Test Clip Rejected",
        start_ms=7000,
        end_ms=10000,
        status="rejected",
    )
    panel.set_clips([clip1, clip2])
    assert panel.table.rowCount() == 2
    assert panel.table.contextMenuPolicy() == Qt.ContextMenuPolicy.CustomContextMenu
    assert panel.btn_prune_rejected is not None

    panel.show_clip_details(clip1)
    assert "Important note here" in panel.details_view.toPlainText()


def test_clips_panel_analyzing_spinner(qapp):
    panel = ClipsPanel()
    clip1 = ClipSegment(id="test1", title="Clip 1", start_ms=0, end_ms=5000, status="draft")
    clip2 = ClipSegment(id="test2", title="Clip 2", start_ms=6000, end_ms=11000, status="approved")
    panel.set_clips([clip1, clip2])

    panel.set_analyzing_clips({clip1.id}, {clip1.id: "AI 2/3"})
    assert panel._spin_timer.isActive() is True
    panel._on_spin_tick()
    assert panel.table.item(0, 4).text() == "AI 2/3"

    panel.set_analyzing_clips(set())
    assert not panel._spin_timer.isActive()
    assert panel.table.item(0, 4).text() == clip1.status

    # Test ExtendedSelection and selected_clip_ids()
    panel.table.clearSelection()
    from PySide6.QtCore import QItemSelectionModel
    panel.table.selectionModel().select(
        panel.table.model().index(0, 0),
        QItemSelectionModel.SelectionFlag.Select | QItemSelectionModel.SelectionFlag.Rows
    )
    panel.table.selectionModel().select(
        panel.table.model().index(1, 0),
        QItemSelectionModel.SelectionFlag.Select | QItemSelectionModel.SelectionFlag.Rows
    )
    selected_ids = panel.selected_clip_ids()
    assert selected_ids == ["test1", "test2"]

    # Test TaskProgressWidget
    from twitch_meme_clipper.gui.task_progress_widget import TaskProgressWidget
    tp = TaskProgressWidget()
    assert not tp.isVisible()
    tp.start_task("Test Task", total=10, cancellable=True, detail="Starting...")
    assert tp.isVisible()
    assert tp.lbl_task.text() == "Test Task"
    assert tp.progress_bar.maximum() == 10
    tp.update_progress(5, 10, detail="Halfway", percent=50)
    assert tp.progress_bar.value() == 50
    assert tp.lbl_detail.text() == "Halfway"
    
    cancelled = [False]
    tp.cancel_requested.connect(lambda: cancelled.__setitem__(0, True))
    tp.btn_cancel.click()
    assert cancelled[0] is True

    tp.finish_task()
    assert not tp.isVisible()


def test_main_window_approve_and_update_bounds(qapp, tmp_path):
    w = MainWindow()
    clip = ClipSegment(
        id="c1",
        title="Smoke Clip",
        start_ms=1000,
        end_ms=6000,
        status="draft",
    )
    w.clips = [clip]
    w.current_project = ClipProject(vod_id="123456", clips=w.clips)
    w.clips_panel.set_clips(w.clips)

    # 1. Approve clip -> verify status and approved_content_hash
    w.set_clips_status_batch(["c1"], "approved")
    assert clip.human_review.status == "approved"
    assert clip.human_review.approved_content_hash is not None

    # 2. Change in_ms/out_ms and update bounds -> verify hash invalidated and status draft/pending
    w.in_ms = 2000
    w.out_ms = 8000
    w.update_clip_bounds("c1")
    assert clip.start_ms == 2000
    assert clip.end_ms == 8000
    assert clip.status == "draft"
    assert clip.human_review.status == "pending"
    w.close()


def test_ai_panel(qapp):
    panel = AiPanel()
    panel.apply_settings({"stt_model": "test-stt", "llm_model": "test-llm", "language": "en"})
    assert "STT: test-stt" in panel.lbl_config.text()
    settings = panel.get_settings()
    assert "stt_model" in settings
    assert "llm_model" in settings

    panel.set_progress(True, 2, 3, "Krok 2/3")
    assert not panel.progress_bar.isHidden()
    panel.set_progress(False, message="Gotowe")
    assert panel.progress_bar.isHidden()
    assert panel.status_label.text() == "Gotowe"

    transcript = TranscriptResult(model="openai/whisper-large-v3-turbo", text="Test transcript", segments=[])
    panel.set_transcript(transcript)
    assert panel.current_transcript() == transcript

    analysis = MemeAnalysis(
        title="Test Meme",
        start_ms=1000,
        end_ms=4000,
        verdict="accept",
        score=85,
        confidence=0.9,
        category="humor",
        explanation="Very funny",
        model="test-model",
    )
    panel.set_analysis(analysis)
    assert panel.current_analysis() == analysis


def test_export_approved_only(qapp, tmp_path, monkeypatch):
    window = MainWindow()
    c_draft = ClipSegment(id="d1", title="Draft", start_ms=0, end_ms=5000, status="draft")
    c_rejected = ClipSegment(id="r1", title="Rejected", start_ms=6000, end_ms=11000, status="rejected")
    c_approved = ClipSegment(id="a1", title="Approved", start_ms=12000, end_ms=17000, status="approved")
    window.clips = [c_draft, c_rejected, c_approved]
    window.clips_panel.set_clips(window.clips)

    info_called = []
    monkeypatch.setattr("PySide6.QtWidgets.QMessageBox.information", lambda *args, **kwargs: info_called.append(args))

    queued_batches = []
    monkeypatch.setattr(window, "export_clips_batch", lambda clip_ids, accurate: queued_batches.append(clip_ids))

    window.export_all_clips(False)
    assert queued_batches == [["a1"]]
    window.close()


def test_setup_panel(qapp, tmp_path):
    ini_path = tmp_path / "test.ini"
    settings = QSettings(str(ini_path), QSettings.Format.IniFormat)
    
    panel1 = SetupPanel(settings=settings)
    panel1.api_key_edit.setText("sk-or-v1-testkey123")
    panel1.stt_combo.setCurrentText("openai/whisper-large-v3")
    panel1.language_combo.setCurrentText("en")
    panel1.provider_combo.setCurrentText("groq")
    panel1.llm_combo.setCurrentText("anthropic/claude-3.5-sonnet")
    panel1.cli_edit.setText("C:/tools/TwitchDownloaderCLI.exe")
    panel1.ffmpeg_edit.setText("C:/tools/ffmpeg.exe")
    panel1.projects_dir_edit.setText(str(tmp_path / "my_projects"))
    
    saved_cfg = panel1.save_settings()
    assert saved_cfg["api_key"] == "sk-or-v1-testkey123"

    panel2 = SetupPanel(settings=settings)
    cfg2 = panel2.get_settings()
    assert cfg2["api_key"] == "sk-or-v1-testkey123"
    assert cfg2["stt_model"] == "openai/whisper-large-v3"
    assert cfg2["language"] == "en"
    assert cfg2["provider"] == "groq"
    assert cfg2["llm_model"] == "anthropic/claude-3.5-sonnet"
    assert cfg2["twitch_downloader_cli"] == "C:/tools/TwitchDownloaderCLI.exe"
    assert cfg2["ffmpeg_bin"] == "C:/tools/ffmpeg.exe"
    assert cfg2["default_projects_dir"] == str(tmp_path / "my_projects")


def test_twitch_vod_dialog(qapp, tmp_path):
    dialog = TwitchVodDialog(existing_project_path=None, initial_vod_url="https://www.twitch.tv/videos/12345678")
    assert hasattr(dialog, "url_edit")
    assert hasattr(dialog, "download_request")
    dialog.dir_edit.setText(str(tmp_path))
    
    # Simulate clicking start / calling _on_start
    dialog._on_start()
    req = dialog.download_request()
    assert req is not None
    assert req["vod_id"] == "12345678"


def test_active_tasks_panel(qapp):
    panel = ActiveTasksPanel()
    assert panel is not None
    
    cancelled = []
    panel.cancel_task_requested.connect(lambda tid: cancelled.append(tid))
    
    panel.add_task("task_1", "Test Task", total=100, cancellable=True, detail="Starting")
    panel.update_task("task_1", progress=50, detail="Running")
    
    # Simulate clicking cancel on task_1
    panel.cancel_task_requested.emit("task_1")
    
    assert "task_1" in cancelled
    panel.finish_task("task_1")


def test_main_window(qapp):
    w = MainWindow()
    assert w.active_tasks_panel is not None
    w.close()


def test_chat_panel(qapp, tmp_path):
    chat_file = tmp_path / "chat.json"
    chat_data = {
        "comments": [
            {"content_offset_seconds": 5.0, "commenter": {"display_name": "Alice"}, "message": {"body": "Hello xD"}},
            {"content_offset_seconds": 15.0, "commenter": {"display_name": "Bob"}, "message": {"body": "KEKW chat"}},
            {"content_offset_seconds": 30.0, "commenter": {"display_name": "Charlie"}, "message": {"body": " PogChamp"}},
        ]
    }
    chat_file.write_text(str(chat_data).replace("'", '"'), encoding="utf-8")

    panel = ChatPanel()
    count = panel.load_chat_file(chat_file)
    assert count == 3

    panel.sync_to_position_ms(16000)
    assert panel._last_synced_row == 1

    panel.search_edit.setText("xD")
    assert panel.table.rowCount() == 1
    assert panel._filtered_entries[0].text == "Hello xD"
    panel.close()


def test_task_progress_widget(qapp):
    from twitch_meme_clipper.gui.task_progress_widget import TaskProgressWidget

    widget = TaskProgressWidget()
    cancelled = []
    widget.cancel_requested.connect(lambda: cancelled.append(True))
    widget.start_task("Eksport klipów", total=3, cancellable=True, detail="Start")
    assert widget.lbl_task.text() == "Eksport klipów"
    assert widget.progress_bar.maximum() == 3
    widget.update_progress(2, 3, detail="2/3: Klip", percent=66)
    assert widget.progress_bar.value() == 66
    widget.btn_cancel.click()
    assert cancelled == [True]
    widget.finish_task()
    assert not widget.isVisible()


def test_main_window_project_roundtrip(qapp, tmp_path):
    from twitch_meme_clipper.models import ClipProject
    from twitch_meme_clipper.storage.project_io import save_project

    chat_file = tmp_path / "chat.json"
    chat_file.write_text(
        '{"comments": [{"content_offset_seconds": 10.0, "commenter": {"display_name": "U1"}, "message": {"body": "KEKW"}}]}',
        encoding="utf-8",
    )
    proj_file = tmp_path / "project.clipproj.json"
    proj = ClipProject(
        vod_id="999",
        vod_url="https://www.twitch.tv/videos/999",
        chat_path=str(chat_file),
        clips=[ClipSegment(title="Test 1", start_ms=5000, end_ms=20000)],
    )
    save_project(proj, proj_file)

    w = MainWindow()
    w.load_project_file(proj_file)
    assert len(w.clips) == 1
    assert w.chat_panel.table.rowCount() == 1
    w.on_duration_changed(60000)
    w.on_main_loop_toggled(True)
    w.set_in_at_current()
    w._save_current_project()
    w.close()


def test_central_error_handler(qapp):
    from twitch_meme_clipper.gui.error_handler import CentralErrorHandler, format_user_error

    formatted = format_user_error("HTTP 404: model google/gemini-2.5-flash is no longer available on OpenRouter")
    assert "Wybrany model AI nie jest już dostępny na OpenRouter (404)" in formatted

    handler = CentralErrorHandler()
    handler.set_suppress_dialogs(True)

    events = []
    handler.error_reported.connect(lambda t, m: events.append((t, m)))

    handler.report("Test Title", "HTTP 404: model google/gemini-2.5-flash is no longer available on OpenRouter")
    assert len(events) == 1
    assert events[0][0] == "Test Title"
    assert "Wybrany model AI nie jest już dostępny na OpenRouter (404)" in events[0][1]

    # Test report_batch_summary
    errors = [f"Err {i}" for i in range(7)]
    summary_msg = handler.report_batch_summary("Batch Summary", 3, errors)
    assert "Sukcesów: 3, błędów: 7" in summary_msg
    assert "z 2 więcej" in summary_msg or "więcej" in summary_msg


def test_setup_panel_migration(qapp, tmp_path):
    ini_path = tmp_path / "migration.ini"
    settings = QSettings(str(ini_path), QSettings.Format.IniFormat)
    settings.setValue("openrouter_llm_model", "google/gemini-2.5-flash")

    panel = SetupPanel(settings=settings)
    cfg = panel.get_settings()
    from twitch_meme_clipper.ai.openrouter_client import DEFAULT_LLM_MODELS
    assert cfg["llm_model"] == DEFAULT_LLM_MODELS[0]


def test_projects_panel(qapp, tmp_path):
    from twitch_meme_clipper.gui.projects_panel import ProjectsPanel
    from twitch_meme_clipper.models import ClipProject, MediaInfo
    from twitch_meme_clipper.storage.project_io import save_project

    vod_dir = tmp_path / "vod_777"
    vod_dir.mkdir(parents=True, exist_ok=True)
    proj_path = vod_dir / "project.clipproj.json"

    proj = ClipProject(
        vod_id="777",
        vod_url="https://twitch.tv/videos/777",
        broadcaster_id="12345",
        media_info=MediaInfo(path="dummy.mp4", has_video=True, width=1920, height=1080, fps=60.0, duration_ms=60000),
        clips=[]
    )
    save_project(proj, proj_path)

    panel = ProjectsPanel()
    count = panel.refresh(tmp_path)
    assert count == 1
    assert panel.list_widget.count() == 1

    item = panel.list_widget.item(0)
    tooltip = item.toolTip()
    assert "777" in tooltip
    assert "1920x1080" in tooltip
    assert "Klipy:" in tooltip

    emitted_paths = []
    panel.project_selected.connect(lambda p: emitted_paths.append(p))

    # Simulate click / activation
    panel.list_widget.itemDoubleClicked.emit(item)
    assert len(emitted_paths) == 1
    assert emitted_paths[0] == str(proj_path.resolve())
    panel.close()


def test_delete_project(qapp, tmp_path):
    from twitch_meme_clipper.models import ClipProject
    from twitch_meme_clipper.storage.project_io import save_project

    vod_dir = tmp_path / "vod_888"
    vod_dir.mkdir(parents=True, exist_ok=True)
    proj_file = vod_dir / "project.clipproj.json"
    extra_file = vod_dir / "notes.txt"
    extra_file.write_text("keep or delete", encoding="utf-8")
    save_project(ClipProject(vod_id="888"), proj_file)

    w = MainWindow()
    w.setup_panel.projects_dir_edit.setText(str(tmp_path))
    w.load_project_file(proj_file)
    assert w.project_path == proj_file

    # Delete only project file
    assert w.delete_project_dialog(str(proj_file), mode="file") is True
    assert not proj_file.exists()
    assert extra_file.exists()
    assert w.project_path is None

    # Re-create and delete entire folder
    save_project(ClipProject(vod_id="888"), proj_file)
    w.load_project_file(proj_file)
    assert w.delete_project_dialog(str(proj_file), mode="folder") is True
    assert not vod_dir.exists()
    assert w.project_path is None
    w.close()

