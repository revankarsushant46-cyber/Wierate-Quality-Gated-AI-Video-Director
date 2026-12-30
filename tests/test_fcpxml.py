"""Tests for FCPXML 1.10 timeline generation and AI review markers."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from xml.etree import ElementTree as ET

from shotgraph.compiler.fcpxml import build_fcpxml
from shotgraph.models import ProjectBrief
from shotgraph.pipeline import run_pipeline
from shotgraph.providers.mock import MockClipProvider, MockCritic, MockDirector


def _sample_brief() -> ProjectBrief:
    return ProjectBrief.model_validate(
        {
            "project_name": "Test Launch",
            "product_name": "TestCLI",
            "tagline": "Fast tests.",
            "aspect_ratio": "16:9",
            "fps": 30,
            "target_duration_seconds": 8,
            "brand_bible": {
                "primary_color": "#0F172A",
                "accent_color": "#22D3EE",
                "visual_style": "Clean geometric motion",
                "tone": "Minimal",
                "audio_direction": "Tight synth pulse",
            },
            "key_beats": ["Hook: fast setup", "CTA: install now"],
        }
    )


class FcpxmlTests(unittest.TestCase):
    def test_fcpxml_contains_valid_spine_and_review_marker(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)
            brief = _sample_brief()
            report = run_pipeline(
                brief=brief,
                output_dir=out_dir,
                director=MockDirector(),
                clip_provider=MockClipProvider(),
                critic=MockCritic(always_fail_shots={"shot_02"}),
                render_mp4=False,
            )
            storyboard_path = out_dir / "storyboard.json"
            from shotgraph.models import Storyboard

            storyboard = Storyboard.model_validate_json(storyboard_path.read_text(encoding="utf-8"))
            xml_text = build_fcpxml(storyboard, report.executions)
            root = ET.fromstring(xml_text)

            self.assertEqual(root.tag, "fcpxml")
            self.assertEqual(root.attrib["version"], "1.10")

            clips = root.findall(".//spine/asset-clip")
            self.assertEqual(len(clips), 2)
            self.assertEqual(clips[0].attrib["offset"], "0s")
            self.assertEqual(clips[1].attrib["offset"], "4/1s")

            markers = [m.attrib["value"] for m in root.findall(".//marker")]
            self.assertTrue(any("[AI PASS]" in v for v in markers))
            self.assertTrue(any("[AI REVIEW]" in v for v in markers))
