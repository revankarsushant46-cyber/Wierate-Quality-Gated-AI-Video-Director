"""Tests for enriched cinema direction fields and eval rubrics."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from wierate.evals import load_golden_briefs, run_eval_suite
from wierate.providers.mock import MockClipProvider, MockCritic, MockDirector

GOLDEN_BRIEFS_PATH = Path(__file__).resolve().parent.parent / "evals" / "golden_briefs.json"


class DirectorDirectionTests(unittest.TestCase):
    def test_mock_director_varies_shot_sizes_and_chains_anchors(self) -> None:
        briefs = load_golden_briefs(GOLDEN_BRIEFS_PATH)
        storyboard, _ = MockDirector().plan(briefs[0])

        sizes = [s.shot_size for s in storyboard.shots]
        self.assertEqual(sizes[0], "ECU")
        self.assertEqual(sizes[-1], "WS")
        self.assertEqual(storyboard.shots[0].visual_anchor_ref, "hero_seed")
        self.assertEqual(storyboard.shots[1].visual_anchor_ref, "shot_01:last_frame")
        self.assertTrue(all(s.lighting_mood and s.transition_in for s in storyboard.shots))

    def test_eval_suite_grades_cinematography_variety_and_metadata(self) -> None:
        briefs = load_golden_briefs(GOLDEN_BRIEFS_PATH)
        with tempfile.TemporaryDirectory() as tmp:
            summary = run_eval_suite(
                briefs=briefs,
                output_dir=Path(tmp),
                director=MockDirector(),
                clip_provider=MockClipProvider(),
                critic=MockCritic(),
            )
        self.assertEqual(summary.pass_rate, 1.0)
        for case in summary.cases:
            self.assertTrue(case.checks["direction_metadata_complete"])
            self.assertTrue(case.checks["cinematography_variety"])
