"""Tests for the golden-brief evaluation harness and `wierate eval` CLI command."""

from __future__ import annotations

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from wierate.cli import main
from wierate.evals import load_golden_briefs, run_eval_suite
from wierate.providers.mock import MockClipProvider, MockCritic, MockDirector

GOLDEN_BRIEFS_PATH = Path(__file__).resolve().parent.parent / "evals" / "golden_briefs.json"


class EvalSuiteTests(unittest.TestCase):
    def test_golden_briefs_run_passes_all_rubrics(self) -> None:
        briefs = load_golden_briefs(GOLDEN_BRIEFS_PATH)
        self.assertGreaterEqual(len(briefs), 3)

        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "evals"
            summary = run_eval_suite(
                briefs=briefs,
                output_dir=out_dir,
                director=MockDirector(),
                clip_provider=MockClipProvider(),
                critic=MockCritic(),
            )
            self.assertEqual(summary.total_cases, len(briefs))
            self.assertEqual(summary.passed_cases, len(briefs))
            self.assertEqual(summary.pass_rate, 1.0)
            self.assertTrue((out_dir / "eval_summary.json").is_file())

    def test_cli_eval_command_exits_zero(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "eval_cli"
            buf = io.StringIO()
            with redirect_stdout(buf):
                code = main(["eval", str(GOLDEN_BRIEFS_PATH), "--out", str(out_dir)])
            self.assertEqual(code, 0)
            payload = json.loads(buf.getvalue())
            self.assertEqual(payload["pass_rate"], 1.0)
