"""Direct FFmpeg command builder and safe subprocess runner (no MoviePy)."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from wierate.models import AspectRatio, resolution_for_aspect

DEFAULT_FFMPEG_TIMEOUT_SECONDS = 180.0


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
    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            check=False,
            timeout=DEFAULT_FFMPEG_TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired:
        return None, (
            f"FFmpeg render timed out after {DEFAULT_FFMPEG_TIMEOUT_SECONDS:.0f}s; "
            "skipped preview.mp4."
        )
    if result.returncode != 0:
        err = result.stderr.strip()[-400:]
        return None, f"FFmpeg render failed (exit {result.returncode}): {err}"
    return output_path, None


def build_mux_voiceover_command(
    ffmpeg_bin: str,
    video_path: Path,
    audio_tracks: list[tuple[Path, float]],
    output_path: Path,
) -> list[str]:
    """Build a safe argument-list FFmpeg command mixing delayed voiceovers onto a video.

    Each item in `audio_tracks` is `(audio_path, start_offset_seconds)`.
    Video stream is stream-copied (`-c:v copy`) for near-instant muxing.
    """
    if not audio_tracks:
        raise ValueError("Cannot build mux command with zero audio tracks.")

    cmd: list[str] = [ffmpeg_bin, "-y", "-i", str(video_path)]
    filter_parts: list[str] = []
    mix_labels: list[str] = []

    for idx, (audio_path, offset_s) in enumerate(audio_tracks, start=1):
        cmd.extend(["-i", str(audio_path)])
        delay_ms = max(0, round(offset_s * 1000))
        filter_parts.append(f"[{idx}:a]adelay={delay_ms}|{delay_ms}[a{idx}]")
        mix_labels.append(f"[a{idx}]")

    if len(mix_labels) == 1:
        filter_complex = filter_parts[0].replace("[a1]", "[outa]")
    else:
        filter_complex = (
            ";".join(filter_parts)
            + ";"
            + "".join(mix_labels)
            + f"amix=inputs={len(mix_labels)}:duration=longest:normalize=0[outa]"
        )

    cmd.extend(
        [
            "-filter_complex",
            filter_complex,
            "-map",
            "0:v",
            "-map",
            "[outa]",
            "-c:v",
            "copy",
            "-c:a",
            "aac",
            "-shortest",
            "-movflags",
            "+faststart",
            str(output_path),
        ]
    )
    return cmd


def mux_voiceovers(
    video_path: Path,
    audio_tracks: list[tuple[Path, float]],
    output_path: Path,
) -> tuple[Path | None, str | None]:
    """Overlay timed per-shot narration files onto `video_path` atomically."""
    if not audio_tracks:
        return video_path, None
    ffmpeg_bin = find_ffmpeg()
    if ffmpeg_bin is None:
        return None, "FFmpeg is not installed on PATH; skipped voiceover muxing."

    tmp_path = output_path.with_suffix(".mux.mp4")
    cmd = build_mux_voiceover_command(ffmpeg_bin, video_path, audio_tracks, tmp_path)
    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            check=False,
            timeout=DEFAULT_FFMPEG_TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired:
        if tmp_path.exists():
            tmp_path.unlink()
        return None, f"FFmpeg voiceover mux timed out after {DEFAULT_FFMPEG_TIMEOUT_SECONDS:.0f}s."
    if result.returncode != 0:
        if tmp_path.exists():
            tmp_path.unlink()
        err = result.stderr.strip()[-400:]
        return None, f"FFmpeg voiceover mux failed (exit {result.returncode}): {err}"

    tmp_path.replace(output_path)
    return output_path, None
