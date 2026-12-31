"""Tests for the standalone HTML Run Report dashboard and XSS escaping."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from wierate.compiler.report_html import build_report_html
from wierate.models import ProjectBrief
from wierate.pipeline import run_pipeline
from wierate.providers.mock import MockClipProvider, MockCritic, MockDirector


def _xss_brief() -> ProjectBrief:
    return ProjectBrief.model_validate(
        {
            "project_name": "<script>alert(1)</script> Launch",
            "product_name": "SafeCLI",
            "tagline": "No XSS here.",
            "aspect_ratio": "16:9",
            "fps": 30,
            "target_duration_seconds": 4,
            "brand_bible": {
                "primary_color": "#0F172A",
                "accent_color": "#22D3EE",
                "visual_style": "Clean geometric motion",
                "tone": "Minimal",
                "audio_direction": "Synth pulse",
            },
            "key_beats": ["Hook: <b>bold</b>"],
        }
    )


class ReportHtmlTests(unittest.TestCase):
    def test_report_html_emits_and_escapes_untrusted_text(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            report = run_pipeline(
                brief=_xss_brief(),
                output_dir=Path(tmp),
                director=MockDirector(),
                clip_provider=MockClipProvider(),
                critic=MockCritic(),
                render_mp4=False,
            )
            html_path = Path(report.artifacts["report_html"])
            self.assertTrue(html_path.is_file())
            rendered = build_report_html(report)
            self.assertNotIn("<script>alert(1)</script>", rendered)
            self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", rendered)
            self.assertIn("timeline.fcpxml", rendered)
            self.assertIn("markers.edl", rendered)
            self.assertIn("captions.srt", rendered)
