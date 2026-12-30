"""Zero-dependency OpenTimelineIO (`Timeline.1`) JSON compiler with AI QC markers."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from wierate.models import ShotExecution, Storyboard, resolution_for_aspect


def _rational_time(value_seconds: float, rate: int) -> dict[str, Any]:
    frames = round(value_seconds * rate)
    return {
        "OTIO_SCHEMA": "RationalTime.1",
        "rate": float(rate),
        "value": float(frames),
    }


def _time_range(start_seconds: float, duration_seconds: float, rate: int) -> dict[str, Any]:
    return {
        "OTIO_SCHEMA": "TimeRange.1",
        "start_time": _rational_time(start_seconds, rate),
        "duration": _rational_time(duration_seconds, rate),
    }


def build_otio(storyboard: Storyboard, executions: list[ShotExecution]) -> dict[str, Any]:
    """Build an OpenTimelineIO-compatible JSON dict with video clips and review markers."""
    width, height = resolution_for_aspect(storyboard.aspect_ratio)
    fps = storyboard.fps
    clips: list[dict[str, Any]] = []

    for ex in executions:
        shot = ex.shot
        selected_attempt = ex.selected
        selected_asset = selected_attempt.asset
        status_label = "REVIEW" if ex.flagged_for_review else "PASS"
        marker_color = "RED" if ex.flagged_for_review else "GREEN"
        comment = (
            ex.review_note
            or f"score={selected_attempt.critic.overall_score} attempts={len(ex.attempts)} "
            f"| {selected_attempt.critic.feedback}"
        )

        clips.append(
            {
                "OTIO_SCHEMA": "Clip.2",
                "name": f"{shot.shot_id} - {shot.title}",
                "source_range": _time_range(0.0, shot.duration_seconds, fps),
                "media_references": {
                    "DEFAULT_MEDIA": {
                        "OTIO_SCHEMA": "ExternalReference.1",
                        "target_url": Path(selected_asset.file_path).resolve().as_uri(),
                        "available_range": _time_range(0.0, selected_asset.duration_seconds, fps),
                        "metadata": {
                            "wierate": {
                                "provider": selected_asset.provider,
                                "attempt": selected_asset.attempt,
                                "has_native_audio": selected_asset.has_native_audio,
                                "cost_usd": selected_asset.cost_usd,
                            }
                        },
                    }
                },
                "active_media_reference_key": "DEFAULT_MEDIA",
                "markers": [
                    {
                        "OTIO_SCHEMA": "Marker.2",
                        "name": f"[AI {status_label}] {shot.title}",
                        "marked_range": _time_range(0.0, 1.0 / fps, fps),
                        "color": marker_color,
                        "comment": comment,
                        "metadata": {
                            "wierate": {
                                "passed_qc": ex.passed_qc,
                                "overall_score": selected_attempt.critic.overall_score,
                                "attempts": len(ex.attempts),
                            }
                        },
                    }
                ],
                "metadata": {
                    "wierate": {
                        "shot_id": shot.shot_id,
                        "continuity_anchor": shot.continuity_anchor,
                        "camera_direction": shot.camera_direction,
                        "audio_cue": shot.audio_cue,
                    }
                },
            }
        )

    return {
        "OTIO_SCHEMA": "Timeline.1",
        "name": storyboard.project_name,
        "global_start_time": _rational_time(0.0, fps),
        "tracks": {
            "OTIO_SCHEMA": "Stack.1",
            "name": "tracks",
            "children": [
                {
                    "OTIO_SCHEMA": "Track.1",
                    "name": "V1",
                    "kind": "Video",
                    "children": clips,
                }
            ],
        },
        "metadata": {
            "wierate": {
                "product_name": storyboard.product_name,
                "aspect_ratio": storyboard.aspect_ratio,
                "resolution": f"{width}x{height}",
                "fps": fps,
                "brand_bible": storyboard.brand_bible.model_dump(),
            }
        },
    }


def write_otio(
    storyboard: Storyboard,
    executions: list[ShotExecution],
    output_path: Path,
) -> Path:
    """Write a pretty-printed OpenTimelineIO (`timeline.otio`) file to disk."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    data = build_otio(storyboard, executions)
    output_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return output_path
