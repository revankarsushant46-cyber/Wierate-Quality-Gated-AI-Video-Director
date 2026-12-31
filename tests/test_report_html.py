"""Tests for the multi-page Wierate HTML report suite and XSS escaping."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from wierate.compiler.report_html import build_report_pages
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
    def test_report_emits_four_linked_pages_and_escapes_untrusted_text(self) -> None:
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
            out_dir = html_path.parent

            for page in (
                "report.html",
                "report_shots.html",
                "report_audit.html",
                "report_deliverables.html",
            ):
                self.assertTrue((out_dir / page).is_file(), f"Missing {page}")

            pages = build_report_pages(report)
            for content in pages.values():
                self.assertNotIn("<script>alert(1)</script>", content)
                self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", content)
                self.assertIn("report_shots.html", content)
                self.assertIn("report_audit.html", content)
                self.assertIn("report_deliverables.html", content)

            self.assertIn("timeline.fcpxml", pages["report_deliverables.html"])
            self.assertIn("markers.edl", pages["report_deliverables.html"])
            self.assertIn("captions.srt", pages["report_deliverables.html"])
            # Should NOT leak Wierate's internal UI palette labels into client deliverables.
            self.assertNotIn("Signature Yellow", pages["report_deliverables.html"])
            self.assertNotIn("Canvas Light Grey", pages["report_deliverables.html"])
