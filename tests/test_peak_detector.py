from twitch_meme_clipper.chat.normalize import NormalizedChatMessage
from twitch_meme_clipper.chat.peak_detector import (
    build_audio_windows,
    detect_peaks_from_normalized,
)


def test_steady_baseline_and_spike():
    messages = []
    for t in range(0, 300000, 5000):
        messages.append(NormalizedChatMessage(message_id=f"msg_{t}_1", offset_ms=t, user_hash="user1", text="hello"))
        messages.append(NormalizedChatMessage(message_id=f"msg_{t}_2", offset_ms=t + 1000, user_hash="user2", text="hello"))

    spike_time = 150000
    for i in range(12):
        messages.append(
            NormalizedChatMessage(
                message_id=f"spike_{i}",
                offset_ms=spike_time + (i * 100),
                user_hash=f"spike_user_{i}",
                text="KEKW LUL OMEGA",
            )
        )

    peaks = detect_peaks_from_normalized(
        messages=messages,
        vod_id="12345",
        vod_duration_ms=300000,
        window_sec=5,
        min_unique_users=3,
        score_threshold=0.5,
    )

    assert len(peaks) > 0
    assert any(abs(p.peak_ms - spike_time) <= 5000 for p in peaks)


def test_single_spammer_does_not_trigger_peak():
    messages = [
        NormalizedChatMessage(message_id=f"spam_{i}", offset_ms=50000 + i * 10, user_hash="spammer", text="spam spam spam")
        for i in range(100)
    ]

    peaks = detect_peaks_from_normalized(
        messages=messages,
        vod_id="12345",
        vod_duration_ms=100000,
        window_sec=5,
        min_unique_users=3,
    )

    assert len(peaks) == 0


def test_raid_sub_alerts_excluded():
    messages = [
        NormalizedChatMessage(
            message_id=f"sub_{i}",
            offset_ms=50000 + i * 100,
            user_hash=f"sub_user_{i}",
            text="subscribing gifted sub watch streak raided",
        )
        for i in range(20)
    ]

    peaks = detect_peaks_from_normalized(
        messages=messages,
        vod_id="12345",
        vod_duration_ms=100000,
        window_sec=5,
        min_unique_users=3,
    )

    assert len(peaks) == 0


def test_substring_pogoda_does_not_match_pog():
    messages = [
        NormalizedChatMessage(
            message_id=f"pog_{i}",
            offset_ms=50000 + i * 100,
            user_hash=f"user_{i}",
            text="pogoda is nice today",
        )
        for i in range(10)
    ]

    peaks = detect_peaks_from_normalized(
        messages=messages,
        vod_id="12345",
        vod_duration_ms=100000,
        window_sec=5,
        min_unique_users=3,
    )

    for p in peaks:
        assert p.laugh_hits == 0


def test_empty_chat_returns_empty():
    peaks = detect_peaks_from_normalized(messages=[], vod_id="12345", vod_duration_ms=100000)
    assert peaks == []


def test_build_audio_windows_merges_and_splits():
    from twitch_meme_clipper.chat.peak_detector import ChatPeak

    p1 = ChatPeak(
        peak_ms=100000,
        window_start_ms=40000,
        window_end_ms=125000,
        score=0.9,
        message_count=10,
        unique_users=5,
        laugh_hits=5,
        sample_messages=["test"],
        peak_id="peak1",
    )
    p2 = ChatPeak(
        peak_ms=120000,
        window_start_ms=60000,
        window_end_ms=145000,
        score=0.8,
        message_count=8,
        unique_users=4,
        laugh_hits=4,
        sample_messages=["test2"],
        peak_id="peak2",
    )
    p3 = ChatPeak(
        peak_ms=500000,
        window_start_ms=440000,
        window_end_ms=525000,
        score=0.95,
        message_count=15,
        unique_users=8,
        laugh_hits=6,
        sample_messages=["test3"],
        peak_id="peak3",
    )

    windows = build_audio_windows([p1, p2, p3], vod_id="12345", vod_duration_ms=600000, max_window_ms=120000)
    assert len(windows) == 2
    assert set(windows[0].peak_ids) == {"peak1", "peak2"}
    assert windows[1].peak_ids == ["peak3"]
