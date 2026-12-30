"""FCPXML 1.10 timeline compiler for non-destructive DaVinci Resolve Free handoff."""

from __future__ import annotations

from fractions import Fraction
from pathlib import Path
from xml.dom import minidom
from xml.etree.ElementTree import Element, SubElement, tostring

from wierate.models import ShotExecution, Storyboard, resolution_for_aspect


def _rational_seconds(seconds: float, fps: int, *, allow_zero: bool = False) -> str:
    """Convert floating seconds to an exact frame-aligned FCPXML rational string."""
    if allow_zero and seconds <= 0.0:
        return "0s"
    frames = max(1, round(seconds * fps))
    frac = Fraction(frames, fps)
    return f"{frac.numerator}/{frac.denominator}s"


def _file_uri(raw_path: str) -> str:
    return Path(raw_path).resolve().as_uri()


def build_fcpxml(storyboard: Storyboard, executions: list[ShotExecution]) -> str:
    """Generate a valid FCPXML 1.10 document with clips and AI review markers."""
    width, height = resolution_for_aspect(storyboard.aspect_ratio)
    fps = storyboard.fps
    frame_duration = f"1/{fps}s"
    total_duration = sum(ex.shot.duration_seconds for ex in executions)

    root = Element("fcpxml", version="1.10")
    resources = SubElement(root, "resources")
    SubElement(
        resources,
        "format",
        id="r1",
        name=f"FFVideoFormat{height}p{fps}",
        frameDuration=frame_duration,
        width=str(width),
        height=str(height),
    )

    asset_ids: dict[str, str] = {}
    for index, ex in enumerate(executions, start=2):
        asset_id = f"r{index}"
        asset_ids[ex.shot.shot_id] = asset_id
        selected_asset = ex.selected.asset
        asset_el = SubElement(
            resources,
            "asset",
            id=asset_id,
            name=ex.shot.shot_id,
            start="0s",
            duration=_rational_seconds(selected_asset.duration_seconds, fps),
            hasVideo="1",
            hasAudio="1" if selected_asset.has_native_audio else "0",
            format="r1",
        )
        SubElement(
            asset_el,
            "media-rep",
            kind="original-media",
            src=_file_uri(selected_asset.file_path),
        )

    library = SubElement(root, "library")
    event = SubElement(library, "event", name="Wierate")
    project = SubElement(event, "project", name=storyboard.project_name)
    sequence = SubElement(
        project,
        "sequence",
        format="r1",
        duration=_rational_seconds(total_duration, fps),
        tcStart="0s",
        tcFormat="NDF",
    )
    spine = SubElement(sequence, "spine")

    timeline_cursor = 0.0
    for ex in executions:
        shot = ex.shot
        selected_attempt = ex.selected
        clip_duration = _rational_seconds(shot.duration_seconds, fps)
        clip_el = SubElement(
            spine,
            "asset-clip",
            name=f"{shot.shot_id} - {shot.title}",
            ref=asset_ids[shot.shot_id],
            offset=_rational_seconds(timeline_cursor, fps, allow_zero=True),
            duration=clip_duration,
            start="0s",
            format="r1",
        )

        # Attach structured AI QC markers directly on the clip for Resolve Free editors.
        status_label = "REVIEW" if ex.flagged_for_review else "PASS"
        note = (
            ex.review_note
            or f"score={selected_attempt.critic.overall_score} attempts={len(ex.attempts)} "
            f"| {selected_attempt.critic.feedback}"
        )
        SubElement(
            clip_el,
            "marker",
            start="0s",
            duration=frame_duration,
            value=f"[AI {status_label}] {shot.title}",
            note=note,
        )
        timeline_cursor += shot.duration_seconds

    raw_xml = tostring(root, encoding="utf-8")
    parsed = minidom.parseString(raw_xml)
    return parsed.toprettyxml(indent="  ", encoding="utf-8").decode("utf-8")


def write_fcpxml(
    storyboard: Storyboard,
    executions: list[ShotExecution],
    output_path: Path,
) -> Path:
    """Write a pretty-printed FCPXML 1.10 timeline to disk."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(build_fcpxml(storyboard, executions), encoding="utf-8")
    return output_path
