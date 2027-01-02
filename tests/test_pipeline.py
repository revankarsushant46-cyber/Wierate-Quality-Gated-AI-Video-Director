"""End-to-end tests for retry refinement, review flagging, and budget guardrails."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from wierate.config import BudgetGuardrails
from wierate.models import ProjectBrief
from wierate.pipeline import _load_shot_cache, run_pipeline
from wierate.providers.mock import MockClipProvider, MockCritic, MockDirector


def _sample_brief() -> ProjectBrief:
    return ProjectBrief.model_validate(
        {
            "project_name": "Retry Test",
            "product_name": "RetryCLI",
            "tagline": "Never ship bad clips.",
            "aspect_ratio": "16:9",
            "fps": 30,
            "target_duration_seconds": 12,
            "brand_bible": {
                "primary_color": "#0F172A",
                "accent_color": "#22D3EE",
                "visual_style": "Dark product cinematography",
                "tone": "Crisp",
                "audio_direction": "Percussive synth",
            },
            "key_beats": ["Hook", "Demo", "CTA"],
        }
    )


class PipelineTests(unittest.TestCase):
    def test_critic_retry_refines_prompt_and_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)
            report = run_pipeline(
                brief=_sample_brief(),
                output_dir=out_dir,
                director=MockDirector(),
                clip_provider=MockClipProvider(),
                critic=MockCritic(fail_shots_on_attempt_1={"shot_02"}),
                budget=BudgetGuardrails(max_retries_per_shot=2, max_total_cost_usd=1.0),
                render_mp4=False,
            )

            self.assertEqual(report.status, "completed")
            self.assertEqual(report.passed_shots, 3)
            self.assertEqual(report.flagged_shots, 0)
            self.assertEqual(report.total_attempts, 4)

            shot_2 = report.executions[1]
            self.assertEqual(len(shot_2.attempts), 2)
            self.assertEqual(shot_2.selected_attempt, 2)
            self.assertIn(
                "Tighter hero framing",
                shot_2.attempts[1].asset.prompt_used,
            )

            trace_events = [
                json.loads(line)["event"]
                for line in (out_dir / "trace.jsonl").read_text(encoding="utf-8").splitlines()
            ]
            self.assertIn("prompt_refined", trace_events)
            self.assertIn("pipeline_finished", trace_events)

    def test_exhausted_retries_flags_shot_and_marks_partial(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            report = run_pipeline(
                brief=_sample_brief(),
                output_dir=Path(tmp),
                director=MockDirector(),
                clip_provider=MockClipProvider(),
                critic=MockCritic(always_fail_shots={"shot_02"}),
                budget=BudgetGuardrails(max_retries_per_shot=1, max_total_cost_usd=1.0),
                render_mp4=False,
            )

            self.assertEqual(report.status, "partial")
            self.assertEqual(report.passed_shots, 2)
            self.assertEqual(report.flagged_shots, 1)
            self.assertTrue(report.executions[1].flagged_for_review)
            self.assertIsNotNone(report.executions[1].review_note)

    def test_budget_cap_halts_paid_retries(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            report = run_pipeline(
                brief=_sample_brief(),
                output_dir=Path(tmp),
                director=MockDirector(),
                clip_provider=MockClipProvider(cost_per_clip_usd=0.60),
                critic=MockCritic(always_fail_shots={"shot_01"}, cost_per_eval_usd=0.10),
                budget=BudgetGuardrails(max_retries_per_shot=3, max_total_cost_usd=0.50),
                render_mp4=False,
            )

            self.assertEqual(report.status, "budget_exceeded")
            self.assertEqual(len(report.executions[0].attempts), 1)
            self.assertTrue(any("Budget cap" in w for w in report.warnings))

    def test_shot_cache_rejects_paths_outside_output_dir(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            out_dir = root / "run"
            out_dir.mkdir()
            outside_clip = root / "outside.mp4"
            outside_clip.write_bytes(b"fake")

            report = run_pipeline(
                brief=_sample_brief(),
                output_dir=out_dir,
                director=MockDirector(),
                clip_provider=MockClipProvider(),
                critic=MockCritic(),
                budget=BudgetGuardrails(max_retries_per_shot=1, max_total_cost_usd=1.0),
                render_mp4=False,
            )
            tampered = report.executions[0].model_dump()
            tampered["attempts"][0]["asset"]["file_path"] = str(outside_clip)
            cache_path = out_dir / "shot_cache.json"
            cache_path.write_text(json.dumps({"shot_01": tampered}), encoding="utf-8")

            loaded = _load_shot_cache(cache_path, out_dir)
            self.assertNotIn("shot_01", loaded)
