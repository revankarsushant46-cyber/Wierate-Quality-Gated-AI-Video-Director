"""Tests for zero-dependency OpenTimelineIO (`Timeline.1`) compiler output."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from wierate.models import ProjectBrief
from wierate.pipeline import run_pipeline
from wierate.providers.mock import MockClipProvider, MockCritic, MockDirector


def _sample_brief() -> ProjectBrief:
    return ProjectBrief.model_validate(
        {
            "project_name": "OTIO Launch",
            "product_name": "OtioCLI",
            "tagline": "Open timelines everywhere.",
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


class OtioCompilerTests(unittest.TestCase):
    def test_pipeline_emits_valid_otio_timeline_with_colored_markers(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)
            report = run_pipeline(
                brief=_sample_brief(),
                output_dir=out_dir,
                director=MockDirector(),
                clip_provider=MockClipProvider(),
                critic=MockCritic(always_fail_shots={"shot_02"}),
                render_mp4=False,
            )
            otio_path = Path(report.artifacts["otio"])
            self.assertTrue(otio_path.is_file())

            data = json.loads(otio_path.read_text(encoding="utf-8"))
            self.assertEqual(data["OTIO_SCHEMA"], "Timeline.1")
            clips = data["tracks"]["children"][0]["children"]
            self.assertEqual(len(clips), 2)
            self.assertEqual(clips[0]["OTIO_SCHEMA"], "Clip.2")
            self.assertEqual(clips[0]["markers"][0]["color"], "GREEN")
            self.assertEqual(clips[1]["markers"][0]["color"], "RED")
            self.assertIn("[AI REVIEW]", clips[1]["markers"][0]["name"])
