"""Tests for SubRip (`captions.srt`) subtitle compiler."""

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
            "project_name": "SRT Test",
            "product_name": "SrtCLI",
            "tagline": "Captions built in.",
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
            "key_beats": ["Hook: fast builds", "CTA: install now"],
        }
    )


class SrtTests(unittest.TestCase):
    def test_pipeline_emits_valid_srt_timestamps(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            report = run_pipeline(
                brief=_sample_brief(),
                output_dir=Path(tmp),
                director=MockDirector(),
                clip_provider=MockClipProvider(),
                critic=MockCritic(),
                render_mp4=False,
            )
            srt_path = Path(report.artifacts["captions_srt"])
            self.assertTrue(srt_path.is_file())
            text = srt_path.read_text(encoding="utf-8")
            self.assertIn("00:00:00,000 --> 00:00:04,000", text)
            self.assertIn("00:00:04,000 --> 00:00:08,000", text)
            self.assertIn("Hook: fast builds", text)
            self.assertIn("Captions built in.", text)
