"""Minimal Python SDK quickstart for Wierate (Option B developer workflow)."""

from __future__ import annotations

import json
from pathlib import Path

from wierate import BudgetGuardrails, MediaQCPolicy, ProjectBrief, run_pipeline
from wierate.providers import MockClipProvider, MockCritic, MockDirector


def main() -> None:
    brief_path = Path("examples/product_launch.json")
    brief = ProjectBrief.model_validate(json.loads(brief_path.read_text(encoding="utf-8")))

    report = run_pipeline(
        brief=brief,
        output_dir=Path("runs/sdk-quickstart"),
        director=MockDirector(),
        clip_provider=MockClipProvider(),
        critic=MockCritic(fail_shots_on_attempt_1={"shot_02"}),
        budget=BudgetGuardrails(max_retries_per_shot=2, max_total_cost_usd=2.0),
        qc_policy=MediaQCPolicy(check_freeze_frames=True, check_black_frames=True),
        render_mp4=True,
    )

    print(f"Status: {report.status} ({report.passed_shots}/{report.total_shots} passed)")
    print(f"Total attempts: {report.total_attempts} | Cost: ${report.total_cost_usd:.4f}")
    for key, path in report.artifacts.items():
        print(f"  - {key}: {path}")


if __name__ == "__main__":
    main()
