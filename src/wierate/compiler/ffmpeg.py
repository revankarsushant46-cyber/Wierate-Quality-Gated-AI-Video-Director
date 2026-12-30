"""Direct FFmpeg command builder and safe subprocess runner (no MoviePy)."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from wierate.models import AspectRatio, resolution_for_aspect


def find_ffmpeg() -> str | None:
    """Locate the `ffmpeg` binary on PATH."""
    return shutil.which("ffmpeg")


def build_concat_command(
    ffmpeg_bin: str,
    clip_paths: list[Path],
    output_path: Path,
    fps: int = 30,
    aspect_ratio: AspectRatio = "16:9",
) -> list[str]:
    """Build a safe argument-list FFmpeg command normalizing and concatenating clips.

    Never interpolates text into a shell string (`shell=False`).
    """
    if not clip_paths:
        raise ValueError("Cannot build FFmpeg concat command with zero clips.")

    width, height = resolution_for_aspect(aspect_ratio)
    cmd: list[str] = [ffmpeg_bin, "-y"]
    for clip in clip_paths:
        cmd.extend(["-i", str(clip)])

    filter_parts: list[str] = []
    concat_inputs: list[str] = []
    for idx in range(len(clip_paths)):
        filter_parts.append(
            f"[{idx}:v]scale={width}:{height}:force_original_aspect_ratio=decrease,"
            f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,fps={fps},format=yuv420p[v{idx}]"
        )
        concat_inputs.append(f"[v{idx}][{idx}:a]")

    filter_complex = ";".join(filter_parts) + ";" + "".join(concat_inputs)
    filter_complex += f"concat=n={len(clip_paths)}:v=1:a=1[outv][outa]"

    cmd.extend(
        [
            "-filter_complex",
            filter_complex,
            "-map",
            "[outv]",
            "-map",
            "[outa]",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-c:a",
            "aac",
            "-movflags",
            "+faststart",
            str(output_path),
        ]
    )
    return cmd


def render_preview(
    clip_paths: list[Path],
    output_path: Path,
    fps: int = 30,
    aspect_ratio: AspectRatio = "16:9",
) -> tuple[Path | None, str | None]:
    """Render a rough-cut MP4 preview when FFmpeg and real video clips are available.

    Returns `(rendered_path, warning_message)`.
    """
    ffmpeg_bin = find_ffmpeg()
    if ffmpeg_bin is None:
        return None, (
            "FFmpeg is not installed on PATH; skipped preview.mp4 render. "
            "Install FFmpeg to enable MP4 previews (timeline.fcpxml was still generated)."
        )

    if any(p.suffix.lower() not in {".mp4", ".mov", ".mkv", ".webm"} for p in clip_paths):
        return None, "One or more clips are synthetic placeholder descriptors; skipped preview.mp4."

    output_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = build_concat_command(
        ffmpeg_bin, clip_paths, output_path, fps=fps, aspect_ratio=aspect_ratio
    )
    result = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        err = result.stderr.strip()[:400]
        return None, f"FFmpeg render failed (exit {result.returncode}): {err}"
    return output_path, None
