from pathlib import Path
from unittest.mock import patch

import numpy as np

from twitch_meme_clipper.media.waveform import extract_waveform


@patch("twitch_meme_clipper.media.waveform.subprocess.run")
def test_extract_waveform_success(mock_run):
    # Create synthetic int16 samples
    samples = np.array([0, 1000, -2000, 3000, -32768, 32767], dtype=np.int16)
    mock_run.return_value.returncode = 0
    mock_run.return_value.stdout = samples.tobytes()

    num_buckets = 3
    result = extract_waveform(Path("dummy.mp4"), num_buckets=num_buckets)

    assert len(result) == num_buckets
    assert all(0.0 <= val <= 1.0 for val in result)
    assert result[-1] == 1.0  # since 32767 is max absolute value


@patch("twitch_meme_clipper.media.waveform.subprocess.run")
def test_extract_waveform_empty_or_error(mock_run):
    # Error returncode
    mock_run.return_value.returncode = 1
    mock_run.return_value.stdout = b""

    result = extract_waveform(Path("dummy.mp4"), num_buckets=10)
    assert result == [0.0] * 10
