"""Tests for FFmpeg freeze, black-frame, and silent-audio QC parsers and gating."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from wierate.models import ClipAsset, ShotSpec
from wierate.qc import (
    MediaQCPolicy,
    MediaSignalStats,
    ProbeMetadata,
    parse_blackdetect,
    parse_freezedetect,
    parse_mean_volume_db,
    run_tech_qc,
)


class MediaQCParserTests(unittest.TestCase):
    def test_parse_freezedetect_sums_durations(self) -> None:
        sample = (
            "[freezedetect @ 0x1] lavfi.freezedetect.freeze_start: 1.0\n"
            "[freezedetect @ 0x1] lavfi.freezedetect.freeze_duration: 1.25\n"
            "[freezedetect @ 0x1] lavfi.freezedetect.freeze_duration: 0.75\n"
        )
        self.assertAlmostEqual(parse_freezedetect(sample), 2.0)

    def test_parse_blackdetect_sums_durations(self) -> None:
        sample = (
            "[blackdetect @ 0x1] black_start:0 black_end:0.6 black_duration:0.6\n"
            "[blackdetect @ 0x1] black_start:3.1 black_end:3.6 black_duration:0.5\n"
        )
        self.assertAlmostEqual(parse_blackdetect(sample), 1.1)

    def test_parse_mean_volume_db(self) -> None:
        self.assertAlmostEqual(parse_mean_volume_db("mean_volume: -23.4 dB") or 0.0, -23.4)
        self.assertEqual(parse_mean_volume_db("mean_volume: -inf dB"), -120.0)
        self.assertIsNone(parse_mean_volume_db("no volume info"))

    def test_signal_policy_flags_freeze_black_and_silence(self) -> None:
        shot = ShotSpec(
            shot_id="shot_01",
            order=0,
            title="Hook",
            duration_seconds=4.0,
            visual_prompt="Dark UI shot",
        )
        probe = ProbeMetadata(
            codec_name="h264",
            width=1920,
            height=1080,
            duration_seconds=4.0,
            has_audio=True,
        )
        signals = MediaSignalStats(
            total_freeze_seconds=2.5,
            total_black_seconds=2.0,
            mean_volume_db=-70.0,
        )
        policy = MediaQCPolicy(
            check_freeze_frames=True,
            check_black_frames=True,
            check_silent_audio=True,
            min_mean_volume_db=-55.0,
        )
        with tempfile.TemporaryDirectory() as tmp:
            clip = Path(tmp) / "defect.mp4"
            clip.write_bytes(b"mp4-bytes")
            asset = ClipAsset(
                shot_id="shot_01",
                attempt=1,
                file_path=str(clip),
                duration_seconds=4.0,
                provider="phai_worker",
                prompt_used="Dark UI shot",
            )
            with (
                patch("wierate.qc.probe_media", return_value=probe),
                patch("wierate.qc.analyze_media_signals", return_value=signals),
            ):
                result = run_tech_qc(asset, shot, "16:9", policy=policy)

        self.assertFalse(result.passed)
        self.assertFalse(result.checks["no_excessive_freeze"])
        self.assertFalse(result.checks["no_excessive_black"])
        self.assertFalse(result.checks["audio_not_silent"])
        self.assertEqual(len(result.issues), 3)
