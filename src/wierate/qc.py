"""Deterministic technical QC gate executed before paid multimodal AI critique."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

from pydantic import BaseModel, Field

from wierate.models import AspectRatio, ClipAsset, ShotSpec, resolution_for_aspect


class ProbeMetadata(BaseModel):
    """Subset of ffprobe stream/format metadata used for technical gating."""

    codec_name: str | None = None
    width: int | None = None
    height: int | None = None
    duration_seconds: float | None = None
    has_audio: bool = False


class TechQCResult(BaseModel):
    """Structured outcome of deterministic pre-critic technical checks."""

    passed: bool
    checks: dict[str, bool] = Field(default_factory=dict)
    issues: list[str] = Field(default_factory=list)
    probe: ProbeMetadata | None = None
    skipped_ffprobe: bool = False


def find_ffprobe() -> str | None:
    """Locate the `ffprobe` binary on PATH."""
    return shutil.which("ffprobe")


def probe_media(path: Path, ffprobe_bin: str | None = None) -> ProbeMetadata | None:
    """Run `ffprobe` safely (`shell=False`) and extract stream/format metadata."""
    binary = ffprobe_bin or find_ffprobe()
    if binary is None:
        return None

    cmd = [
        binary,
        "-v",
        "error",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        str(path),
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        return None

    try:
        raw = json.loads(result.stdout)
    except json.JSONDecodeError:
        return None

    streams = raw.get("streams", [])
    fmt = raw.get("format", {})
    video_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    has_audio = any(s.get("codec_type") == "audio" for s in streams)

    raw_duration = fmt.get("duration") or (video_stream or {}).get("duration")
    try:
        duration = float(raw_duration) if raw_duration is not None else None
    except (TypeError, ValueError):
        duration = None

    return ProbeMetadata(
        codec_name=(video_stream or {}).get("codec_name"),
        width=(video_stream or {}).get("width"),
        height=(video_stream or {}).get("height"),
        duration_seconds=duration,
        has_audio=has_audio,
    )


def run_tech_qc(
    asset: ClipAsset,
    shot: ShotSpec,
    aspect_ratio: AspectRatio,
    *,
    require_audio: bool = False,
    duration_tolerance_ratio: float = 0.2,
    duration_tolerance_min_s: float = 0.5,
) -> TechQCResult:
    """Validate file integrity and (when real video + ffprobe exist) stream specs."""
    path = Path(asset.file_path)
    checks: dict[str, bool] = {}
    issues: list[str] = []

    exists = path.is_file()
    checks["file_exists"] = exists
    if not exists:
        issues.append(f"Clip file does not exist: {path}")
        return TechQCResult(passed=False, checks=checks, issues=issues)

    non_empty = path.stat().st_size > 0
    checks["file_non_empty"] = non_empty
    if not non_empty:
        issues.append(f"Clip file is empty (0 bytes): {path}")
        return TechQCResult(passed=False, checks=checks, issues=issues)

    # Synthetic JSON placeholder descriptors skip ffprobe intentionally (mock mode without FFmpeg).
    if asset.is_synthetic_placeholder:
        return TechQCResult(passed=True, checks=checks, issues=issues, skipped_ffprobe=True)

    probe = probe_media(path)
    if probe is None:
        if find_ffprobe() is None:
            return TechQCResult(passed=True, checks=checks, issues=issues, skipped_ffprobe=True)
        checks["media_readable"] = False
        issues.append(f"ffprobe failed to parse clip container: {path}")
        return TechQCResult(passed=False, checks=checks, issues=issues)

    checks["media_readable"] = True

    if probe.width is not None and probe.height is not None:
        exp_w, exp_h = resolution_for_aspect(aspect_ratio)
        exp_landscape = exp_w > exp_h
        exp_portrait = exp_h > exp_w
        got_landscape = probe.width > probe.height
        got_portrait = probe.height > probe.width
        orientation_ok = (
            (exp_landscape and got_landscape)
            or (exp_portrait and got_portrait)
            or (not exp_landscape and not exp_portrait and probe.width == probe.height)
        )
        checks["orientation_match"] = orientation_ok
        if not orientation_ok:
            issues.append(
                f"Orientation mismatch: got {probe.width}x{probe.height} "
                f"for target aspect_ratio={aspect_ratio}"
            )

    if probe.duration_seconds is not None:
        allowed_delta = max(
            duration_tolerance_min_s,
            shot.duration_seconds * duration_tolerance_ratio,
        )
        delta = abs(probe.duration_seconds - shot.duration_seconds)
        duration_ok = delta <= allowed_delta
        checks["duration_within_tolerance"] = duration_ok
        if not duration_ok:
            issues.append(
                f"Duration out of bounds: got {probe.duration_seconds:.2f}s, "
                f"expected {shot.duration_seconds:.2f}s (±{allowed_delta:.2f}s)"
            )

    if require_audio:
        checks["audio_present"] = probe.has_audio
        if not probe.has_audio:
            issues.append("Expected audio stream, but none was detected.")

    return TechQCResult(
        passed=all(checks.values()),
        checks=checks,
        issues=issues,
        probe=probe,
        skipped_ffprobe=False,
    )
