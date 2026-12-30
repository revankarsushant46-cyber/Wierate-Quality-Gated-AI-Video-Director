"""Unit tests for deterministic pre-critic technical QC gating."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from wierate.models import ClipAsset, ShotSpec
from wierate.qc import ProbeMetadata, run_tech_qc


def _sample_shot(duration: float = 4.0) -> ShotSpec:
    return ShotSpec(
        shot_id="shot_01",
        order=0,
        title="Hook",
        duration_seconds=duration,
        visual_prompt="Clean dark product shot",
    )


def _sample_asset(path: Path, *, placeholder: bool = False) -> ClipAsset:
    return ClipAsset(
        shot_id="shot_01",
        attempt=1,
        file_path=str(path),
        duration_seconds=4.0,
        provider="test",
        prompt_used="Clean dark product shot",
        is_synthetic_placeholder=placeholder,
    )


class TechQCTests(unittest.TestCase):
    def test_missing_file_fails_qc(self) -> None:
        result = run_tech_qc(_sample_asset(Path("/does/not/exist.mp4")), _sample_shot(), "16:9")
        self.assertFalse(result.passed)
        self.assertFalse(result.checks["file_exists"])

    def test_empty_file_fails_qc(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            clip = Path(tmp) / "empty.mp4"
            clip.write_bytes(b"")
            result = run_tech_qc(_sample_asset(clip), _sample_shot(), "16:9")
            self.assertFalse(result.passed)
            self.assertFalse(result.checks["file_non_empty"])

    def test_placeholder_skips_ffprobe(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            clip = Path(tmp) / "shot_01.mp4.placeholder.json"
            clip.write_text("{}", encoding="utf-8")
            result = run_tech_qc(_sample_asset(clip, placeholder=True), _sample_shot(), "16:9")
            self.assertTrue(result.passed)
            self.assertTrue(result.skipped_ffprobe)

    def test_orientation_and_duration_mismatch_fail(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            clip = Path(tmp) / "bad.mp4"
            clip.write_bytes(b"video-bytes")
            bad_probe = ProbeMetadata(
                codec_name="h264",
                width=1080,
                height=1920,
                duration_seconds=9.5,
                has_audio=False,
            )
            with patch("wierate.qc.probe_media", return_value=bad_probe):
                result = run_tech_qc(
                    _sample_asset(clip),
                    _sample_shot(duration=4.0),
                    "16:9",
                    require_audio=True,
                )
            self.assertFalse(result.passed)
            self.assertFalse(result.checks["orientation_match"])
            self.assertFalse(result.checks["duration_within_tolerance"])
            self.assertFalse(result.checks["audio_present"])

    def test_valid_probe_passes_qc(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            clip = Path(tmp) / "good.mp4"
            clip.write_bytes(b"video-bytes")
            good_probe = ProbeMetadata(
                codec_name="h264",
                width=1920,
                height=1080,
                duration_seconds=4.1,
                has_audio=True,
            )
            with patch("wierate.qc.probe_media", return_value=good_probe):
                result = run_tech_qc(
                    _sample_asset(clip),
                    _sample_shot(duration=4.0),
                    "16:9",
                    require_audio=True,
                )
            self.assertTrue(result.passed)
            self.assertEqual(result.issues, [])
