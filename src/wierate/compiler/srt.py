"""SubRip (`captions.srt`) subtitle compiler derived from storyboard narrations."""

from __future__ import annotations

from pathlib import Path

from wierate.models import ShotExecution


def _format_srt_timestamp(seconds: float) -> str:
    """Format floating seconds as `HH:MM:SS,mmm`."""
    total_ms = max(0, round(seconds * 1000))
    ms = total_ms % 1000
    total_seconds = total_ms // 1000
    secs = total_seconds % 60
    total_minutes = total_seconds // 60
    mins = total_minutes % 60
    hours = total_minutes // 60
    return f"{hours:02d}:{mins:02d}:{secs:02d},{ms:03d}"


def build_srt(executions: list[ShotExecution]) -> str:
    """Compile shot narrations (falling back to shot titles) into valid SRT cues."""
    blocks: list[str] = []
    cursor = 0.0
    cue_index = 1

    for ex in executions:
        shot = ex.shot
        text = " ".join((shot.narration or "").split())
        end = cursor + shot.duration_seconds
        if text:
            blocks.append(
                "\n".join(
                    [
                        str(cue_index),
                        f"{_format_srt_timestamp(cursor)} --> {_format_srt_timestamp(end)}",
                        text,
                    ]
                )
            )
            cue_index += 1
        cursor = end

    return "\n\n".join(blocks) + ("\n" if blocks else "")


def write_srt(executions: list[ShotExecution], output_path: Path) -> Path:
    """Write a UTF-8 `captions.srt` file compatible with DaVinci Resolve Free."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(build_srt(executions), encoding="utf-8")
    return output_path
