"""DaVinci Resolve-native CMX 3600 Marker EDL compiler (`markers.edl`).

FCPXML `<marker>` elements inside `<asset-clip>` import into DaVinci Resolve as
*clip* markers rather than *timeline* markers, so Edit Index -> Markers appears
empty by default. Importing this sidecar via:
  Media Pool -> Right-click Timeline -> Timelines -> Import -> Timeline Markers from EDL...
places color-coded AI QC markers directly on the timeline ruler.
"""

from __future__ import annotations

from pathlib import Path

from wierate.models import ShotExecution, Storyboard


def _seconds_to_tc(seconds: float, fps: int) -> str:
    """Format non-drop-frame SMPTE timecode `HH:MM:SS:FF` for a given fps."""
    total_frames = max(0, round(seconds * fps))
    frames = total_frames % fps
    total_seconds = total_frames // fps
    secs = total_seconds % 60
    total_minutes = total_seconds // 60
    mins = total_minutes % 60
    hours = total_minutes // 60
    return f"{hours:02d}:{mins:02d}:{secs:02d}:{frames:02d}"


def _sanitize_note(text: str) -> str:
    """Replace EDL pipe delimiters and newlines so Resolve preserves the full note."""
    return " ".join(text.replace("|", "-").splitlines()).strip()[:200]


def build_markers_edl(
    storyboard: Storyboard,
    executions: list[ShotExecution],
    *,
    start_tc_seconds: float = 0.0,
) -> str:
    """Build a CMX 3600 marker EDL using Resolve's `|C: |M: |D:` comment format."""
    fps = storyboard.fps
    lines = [
        f"TITLE: {storyboard.project_name}",
        "FCM: NON-DROP FRAME",
        "",
    ]

    cursor = start_tc_seconds
    for index, ex in enumerate(executions, start=1):
        shot = ex.shot
        selected_attempt = ex.selected
        color = "ResolveColorRed" if ex.flagged_for_review else "ResolveColorGreen"
        status_label = "REVIEW" if ex.flagged_for_review else "PASS"
        raw_note = (
            ex.review_note
            or f"score={selected_attempt.critic.overall_score} attempts={len(ex.attempts)} - "
            f"{selected_attempt.critic.feedback}"
        )
        note = _sanitize_note(f"[AI {status_label}] {shot.title} - {raw_note}")

        tc_in = _seconds_to_tc(cursor, fps)
        tc_out = _seconds_to_tc(cursor + (1.0 / fps), fps)
        lines.append(f"{index:03d}  001      V     C        {tc_in} {tc_out} {tc_in} {tc_out}")
        lines.append(f" |C:{color} |M:{note} |D:1")
        cursor += shot.duration_seconds

    return "\n".join(lines) + "\n"


def write_markers_edl(
    storyboard: Storyboard,
    executions: list[ShotExecution],
    output_path: Path,
    *,
    start_tc_seconds: float = 0.0,
) -> Path:
    """Write a DaVinci Resolve-compatible `markers.edl` file to disk."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        build_markers_edl(storyboard, executions, start_tc_seconds=start_tc_seconds),
        encoding="utf-8",
    )
    return output_path
