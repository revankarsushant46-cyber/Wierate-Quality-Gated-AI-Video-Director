"""Tests for DaVinci Resolve-native CMX 3600 Marker EDL output."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from wierate.models import ProjectBrief
from wierate.pipeline import run_pipeline
from wierate.providers.mock import MockClipProvider, MockCritic, MockDirector


def _sample_brief() -> ProjectBrief:
    return ProjectBrief.model_validate(
        {
            "project_name": "EDL Test",
            "product_name": "EdlCLI",
            "tagline": "Markers everywhere.",
            "aspect_ratio": "16:9",
            "fps": 30,
            "target_duration_seconds": 8,
            "brand_bible": {
                "primary_color": "#0F172A",
                "accent_color": "#22D3EE",
                "visual_style": "Clean geometric motion",
                "tone": "Minimal",
                "audio_direction": "Synth pulse",
            },
            "key_beats": ["Hook", "CTA"],
        }
    )


class MarkerEdlTests(unittest.TestCase):
    def test_pipeline_emits_resolve_marker_edl(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            report = run_pipeline(
                brief=_sample_brief(),
                output_dir=Path(tmp),
                director=MockDirector(),
                clip_provider=MockClipProvider(),
                critic=MockCritic(always_fail_shots={"shot_02"}),
                render_mp4=False,
            )
            edl_path = Path(report.artifacts["markers_edl"])
            self.assertTrue(edl_path.is_file())

            text = edl_path.read_text(encoding="utf-8")
            self.assertIn("TITLE: EDL Test", text)
            self.assertIn("FCM: NON-DROP FRAME", text)
            self.assertIn("00:00:00:00 00:00:00:01", text)
            self.assertIn("00:00:04:00 00:00:04:01", text)
            self.assertIn("|C:ResolveColorGreen |M:[AI PASS] Hook", text)
            self.assertIn("|C:ResolveColorRed |M:[AI REVIEW] CTA", text)
            # Pipe characters inside message body should be sanitized.
            self.assertEqual(text.splitlines()[4].count("|"), 3)
