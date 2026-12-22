import subprocess
from pathlib import Path

import numpy as np


def extract_waveform(
    file_path: Path, num_buckets: int = 1200, ffmpeg_bin: str = "ffmpeg"
) -> list[float]:
    cmd = [
        ffmpeg_bin,
        "-v",
        "error",
        "-i",
        str(file_path),
        "-ac",
        "1",
        "-ar",
        "1000",
        "-f",
        "s16le",
        "-",
    ]
    try:
        proc = subprocess.run(cmd, check=False, capture_output=True, timeout=120)
    except (subprocess.SubprocessError, OSError):
        return [0.0] * num_buckets

    if proc.returncode != 0 or not proc.stdout:
        return [0.0] * num_buckets

    try:
        samples = np.frombuffer(proc.stdout, dtype=np.int16)
    except (ValueError, TypeError, BufferError):
        return [0.0] * num_buckets

    if samples.size == 0:
        return [0.0] * num_buckets

    abs_samples = np.abs(samples).astype(np.float32)
    chunks = np.array_split(abs_samples, num_buckets)

    bucket_maxes = [float(np.max(chunk)) if chunk.size > 0 else 0.0 for chunk in chunks]
    global_max = max(bucket_maxes) if bucket_maxes else 0.0

    if global_max > 0:
        normalized = [val / global_max for val in bucket_maxes]
    else:
        normalized = [0.0] * len(bucket_maxes)

    return normalized
