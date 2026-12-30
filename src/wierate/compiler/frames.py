"""Safe FFmpeg keyframe sampler for multimodal vision critique."""

from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path

from wierate.compiler.ffmpeg import find_ffmpeg


def compute_sample_timestamps(duration_seconds: float, num_frames: int = 3) -> list[float]:
    """Return evenly spaced interior timestamps (avoiding black start/end fade frames)."""
    if duration_seconds <= 0 or num_frames <= 0:
        return []
    step = duration_seconds / (num_frames + 1)
    return [round(step * (idx + 1), 3) for idx in range(num_frames)]


def sample_keyframes(
    video_path: Path,
    duration_seconds: float,
    num_frames: int = 3,
    *,
    max_width: int = 768,
) -> list[bytes]:
    """Extract PNG keyframe bytes from a video clip using direct FFmpeg (`shell=False`).

    Returns an empty list when FFmpeg is unavailable or the file cannot be decoded.
    """
    ffmpeg_bin = find_ffmpeg()
    if ffmpeg_bin is None or not video_path.is_file():
        return []

    timestamps = compute_sample_timestamps(duration_seconds, num_frames=num_frames)
    frames: list[bytes] = []

    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        for idx, ts in enumerate(timestamps):
            out_png = tmp_dir / f"frame_{idx}.png"
            cmd = [
                ffmpeg_bin,
                "-y",
                "-ss",
                f"{ts:.3f}",
                "-i",
                str(video_path),
                "-frames:v",
                "1",
                "-vf",
                f"scale='min({max_width},iw)':-1",
                str(out_png),
            ]
            result = subprocess.run(cmd, capture_output=True, text=True, check=False)
            if result.returncode == 0 and out_png.is_file() and out_png.stat().st_size > 0:
                frames.append(out_png.read_bytes())

    return frames
