"""CLI integration tests for doctor, plan, build, and missing live-key guard."""

from __future__ import annotations

import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from shotgraph.cli import main

EXAMPLE_BRIEF = Path(__file__).resolve().parent.parent / "examples" / "product_launch.json"


class CliTests(unittest.TestCase):
    def test_doctor_outputs_json(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = main(["doctor"])
        self.assertEqual(code, 0)
        data = json.loads(buf.getvalue())
        self.assertIn("python", data)
        self.assertIn("ffmpeg", data)

    def test_build_simulate_retry_emits_artifacts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "run"
            buf = io.StringIO()
            with redirect_stdout(buf):
                code = main(
                    [
                        "build",
                        str(EXAMPLE_BRIEF),
                        "--out",
                        str(out_dir),
                        "--simulate-retry",
                    ]
                )
            self.assertEqual(code, 0)
            summary = json.loads(buf.getvalue())
            self.assertEqual(summary["status"], "completed")
            self.assertEqual(summary["attempts"], 5)
            self.assertTrue((out_dir / "timeline.fcpxml").exists())
            self.assertTrue((out_dir / "storyboard.json").exists())
            self.assertTrue((out_dir / "run_report.json").exists())
            self.assertTrue((out_dir / "trace.jsonl").exists())

    def test_live_gemini_without_key_exits_cleanly(self) -> None:
        err = io.StringIO()
        with (
            patch.dict("os.environ", {"GEMINI_API_KEY": ""}, clear=False),
            redirect_stderr(err),
        ):
            code = main(["plan", str(EXAMPLE_BRIEF), "--director", "gemini"])
        self.assertEqual(code, 2)
        self.assertIn("GEMINI_API_KEY", err.getvalue())
