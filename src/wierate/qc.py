"""Deterministic technical QC gate executed before paid multimodal AI critique."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

from pydantic import BaseModel, Field

from wierate.models import AspectRatio, ClipAsset, ShotSpec, resolution_for_aspect

FREEZE_DUR_RE = re.compile(r"freeze_duration:\s*([0-9]+(?:\.[0-9]+)?)")
BLACK_DUR_RE = re.compile(r"black_duration:\s*([0-9]+(?:\.[0-9]+)?)")
MEAN_VOL_RE = re.compile(r"mean_volume:\s*(-?[0-9]+(?:\.[0-9]+)?|-inf)\s*dB")


class ProbeMetadata(BaseModel):
    """Subset of ffprobe stream/format metadata used for technical gating."""

    codec_name: str | None = None
    width: int | None = None
    height: int | None = None
    duration_seconds: float | None = None
    has_audio: bool = False


class MediaSignalStats(BaseModel):
    """Deterministic FFmpeg filter measurements for freeze, black, and silence defects."""

    total_freeze_seconds: float = 0.0
    total_black_seconds: float = 0.0
    mean_volume_db: float | None = None


class MediaQCPolicy(BaseModel):
    """Configurable thresholds for deterministic pre-critic technical QC."""

    require_audio: bool = False
    duration_tolerance_ratio: float = Field(default=0.2, ge=0.0, le=1.0)
    duration_tolerance_min_s: float = Field(default=0.5, ge=0.0)
    check_freeze_frames: bool = False
    max_freeze_ratio: float = Field(default=0.45, ge=0.0, le=1.0)
    freeze_min_seconds: float = Field(default=0.8, gt=0.0)
    check_black_frames: bool = False
    max_black_ratio: float = Field(default=0.35, ge=0.0, le=1.0)
    black_min_seconds: float = Field(default=0.5, gt=0.0)
    check_silent_audio: bool = False
    min_mean_volume_db: float = Field(default=-55.0, le=0.0)


class TechQCResult(BaseModel):
    """Structured outcome of deterministic pre-critic technical checks."""

    passed: bool
    checks: dict[str, bool] = Field(default_factory=dict)
    issues: list[str] = Field(default_factory=list)
    probe: ProbeMetadata | None = None
    signals: MediaSignalStats | None = None
    skipped_ffprobe: bool = False


def find_ffprobe() -> str | None:
    """Locate the `ffprobe` binary on PATH."""
    return shutil.which("ffprobe")


def _find_ffmpeg() -> str | None:
    return shutil.which("ffmpeg")


def parse_freezedetect(stderr: str) -> float:
    """Sum detected freeze durations in seconds from FFmpeg `freezedetect` stderr."""
    return round(sum(float(m.group(1)) for m in FREEZE_DUR_RE.finditer(stderr)), 3)


def parse_blackdetect(stderr: str) -> float:
    """Sum detected black-frame durations in seconds from FFmpeg `blackdetect` stderr."""
    return round(sum(float(m.group(1)) for m in BLACK_DUR_RE.finditer(stderr)), 3)


def parse_mean_volume_db(stderr: str) -> float | None:
    """Extract `mean_volume` in dB from FFmpeg `volumedetect` stderr."""
    match = MEAN_VOL_RE.search(stderr)
    if not match:
        return None
    raw = match.group(1)
    if raw == "-inf":
        return -120.0
    return float(raw)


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


def analyze_media_signals(
    path: Path,
    policy: MediaQCPolicy,
    *,
    has_audio: bool,
    ffmpeg_bin: str | None = None,
) -> MediaSignalStats | None:
    """Run enabled FFmpeg signal detectors (`freezedetect`, `blackdetect`, `volumedetect`)."""
    binary = ffmpeg_bin or _find_ffmpeg()
    if binary is None:
        return None

    vf_filters: list[str] = []
    if policy.check_freeze_frames:
        vf_filters.append(f"freezedetect=n=0.003:d={policy.freeze_min_seconds}")
    if policy.check_black_frames:
        vf_filters.append(f"blackdetect=d={policy.black_min_seconds}:pix_th=0.10")

    total_freeze = 0.0
    total_black = 0.0
    mean_vol: float | None = None

    if vf_filters:
        v_cmd = [binary, "-i", str(path), "-vf", ",".join(vf_filters), "-an", "-f", "null", "-"]
        v_res = subprocess.run(v_cmd, capture_output=True, text=True, check=False)
        if policy.check_freeze_frames:
            total_freeze = parse_freezedetect(v_res.stderr)
        if policy.check_black_frames:
            total_black = parse_blackdetect(v_res.stderr)

    if policy.check_silent_audio and has_audio:
        a_cmd = [binary, "-i", str(path), "-vn", "-af", "volumedetect", "-f", "null", "-"]
        a_res = subprocess.run(a_cmd, capture_output=True, text=True, check=False)
        mean_vol = parse_mean_volume_db(a_res.stderr)

    return MediaSignalStats(
        total_freeze_seconds=total_freeze,
        total_black_seconds=total_black,
        mean_volume_db=mean_vol,
    )


def run_tech_qc(
    asset: ClipAsset,
    shot: ShotSpec,
    aspect_ratio: AspectRatio,
    *,
    require_audio: bool = False,
    duration_tolerance_ratio: float = 0.2,
    duration_tolerance_min_s: float = 0.5,
    policy: MediaQCPolicy | None = None,
) -> TechQCResult:
    """Validate file integrity and (when real video + ffprobe/ffmpeg exist) stream specs."""
    active_policy = policy or MediaQCPolicy(
        require_audio=require_audio,
        duration_tolerance_ratio=duration_tolerance_ratio,
        duration_tolerance_min_s=duration_tolerance_min_s,
    )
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
            active_policy.duration_tolerance_min_s,
            shot.duration_seconds * active_policy.duration_tolerance_ratio,
        )
        delta = abs(probe.duration_seconds - shot.duration_seconds)
        duration_ok = delta <= allowed_delta
        checks["duration_within_tolerance"] = duration_ok
        if not duration_ok:
            issues.append(
                f"Duration out of bounds: got {probe.duration_seconds:.2f}s, "
                f"expected {shot.duration_seconds:.2f}s (±{allowed_delta:.2f}s)"
            )

    if active_policy.require_audio:
        checks["audio_present"] = probe.has_audio
        if not probe.has_audio:
            issues.append("Expected audio stream, but none was detected.")

    signals: MediaSignalStats | None = None
    needs_signals = (
        active_policy.check_freeze_frames
        or active_policy.check_black_frames
        or (active_policy.check_silent_audio and probe.has_audio)
    )
    if needs_signals:
        signals = analyze_media_signals(path, active_policy, has_audio=probe.has_audio)
        dur = probe.duration_seconds or shot.duration_seconds
        if signals is not None and dur > 0:
            if active_policy.check_freeze_frames:
                freeze_ratio = signals.total_freeze_seconds / dur
                freeze_ok = freeze_ratio <= active_policy.max_freeze_ratio
                checks["no_excessive_freeze"] = freeze_ok
                if not freeze_ok:
                    issues.append(
                        f"Frozen frames detected for {signals.total_freeze_seconds:.2f}s "
                        f"({freeze_ratio:.0%} of clip; max {active_policy.max_freeze_ratio:.0%})"
                    )
            if active_policy.check_black_frames:
                black_ratio = signals.total_black_seconds / dur
                black_ok = black_ratio <= active_policy.max_black_ratio
                checks["no_excessive_black"] = black_ok
                if not black_ok:
                    issues.append(
                        f"Black frames detected for {signals.total_black_seconds:.2f}s "
                        f"({black_ratio:.0%} of clip; max {active_policy.max_black_ratio:.0%})"
                    )
            if active_policy.check_silent_audio and signals.mean_volume_db is not None:
                audio_ok = signals.mean_volume_db >= active_policy.min_mean_volume_db
                checks["audio_not_silent"] = audio_ok
                if not audio_ok:
                    issues.append(
                        f"Audio appears silent (mean {signals.mean_volume_db:.1f} dB; "
                        f"min {active_policy.min_mean_volume_db:.1f} dB)"
                    )

    return TechQCResult(
        passed=all(checks.values()),
        checks=checks,
        issues=issues,
        probe=probe,
        signals=signals,
        skipped_ffprobe=False,
    )
