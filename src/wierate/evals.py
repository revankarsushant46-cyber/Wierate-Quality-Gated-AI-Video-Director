"""Deterministic golden-brief evaluation harness for comparing Directors and prompts."""

from __future__ import annotations

import json
from pathlib import Path

from pydantic import BaseModel, Field

from wierate.config import BudgetGuardrails
from wierate.models import ProjectBrief
from wierate.pipeline import run_pipeline
from wierate.providers.base import ClipProvider, CriticProvider, DirectorProvider


class EvalCaseResult(BaseModel):
    """Scorecard for a single golden brief evaluation."""

    project_name: str
    passed: bool
    checks: dict[str, bool] = Field(default_factory=dict)
    duration_delta_seconds: float
    total_shots: int
    passed_shots: int
    total_cost_usd: float
    status: str


class EvalSummary(BaseModel):
    """Aggregate benchmark summary across all golden briefs."""

    director_provider: str
    clip_provider: str
    critic_provider: str
    total_cases: int
    passed_cases: int
    pass_rate: float
    total_cost_usd: float
    cases: list[EvalCaseResult] = Field(default_factory=list)


def load_golden_briefs(path: Path) -> list[ProjectBrief]:
    """Load and validate a JSON array of golden `ProjectBrief` specs."""
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, list) or not raw:
        raise ValueError(f"Expected a non-empty JSON list of briefs in {path}")
    return [ProjectBrief.model_validate(item) for item in raw]


def run_eval_suite(
    briefs: list[ProjectBrief],
    output_dir: Path,
    director: DirectorProvider,
    clip_provider: ClipProvider,
    critic: CriticProvider,
    budget: BudgetGuardrails | None = None,
    *,
    duration_tolerance_ratio: float = 0.25,
) -> EvalSummary:
    """Execute golden briefs end-to-end and grade them against structural & cost rubrics."""
    guardrails = budget or BudgetGuardrails()
    output_dir.mkdir(parents=True, exist_ok=True)
    case_results: list[EvalCaseResult] = []

    for idx, brief in enumerate(briefs, start=1):
        case_dir = output_dir / f"case_{idx:02d}"
        report = run_pipeline(
            brief=brief,
            output_dir=case_dir,
            director=director,
            clip_provider=clip_provider,
            critic=critic,
            budget=guardrails,
            render_mp4=False,
        )
        duration_delta = round(abs(report.duration_seconds - brief.target_duration_seconds), 3)
        max_delta = max(1.0, brief.target_duration_seconds * duration_tolerance_ratio)
        has_anchors = all(bool(ex.shot.continuity_anchor.strip()) for ex in report.executions)
        direction_complete = all(
            bool(ex.shot.lighting_mood.strip()) and bool(ex.shot.transition_in.strip())
            for ex in report.executions
        )
        variety_ok = True
        for prev, curr in zip(report.executions, report.executions[1:], strict=False):
            same_size = prev.shot.shot_size == curr.shot.shot_size
            same_move = prev.shot.camera_direction == curr.shot.camera_direction
            if same_size and same_move:
                variety_ok = False
                break
        fcpxml_exists = Path(report.artifacts["fcpxml"]).is_file()

        checks = {
            "completed_status": report.status == "completed",
            "all_shots_passed_qc": report.passed_shots == report.total_shots,
            "duration_within_target": duration_delta <= max_delta,
            "continuity_anchors_present": has_anchors,
            "direction_metadata_complete": direction_complete,
            "cinematography_variety": variety_ok,
            "within_budget": report.total_cost_usd <= guardrails.max_total_cost_usd,
            "fcpxml_emitted": fcpxml_exists,
        }
        case_results.append(
            EvalCaseResult(
                project_name=brief.project_name,
                passed=all(checks.values()),
                checks=checks,
                duration_delta_seconds=duration_delta,
                total_shots=report.total_shots,
                passed_shots=report.passed_shots,
                total_cost_usd=report.total_cost_usd,
                status=report.status,
            )
        )

    passed_cases = sum(1 for item in case_results if item.passed)
    total_cases = len(case_results)
    summary = EvalSummary(
        director_provider=director.name,
        clip_provider=clip_provider.name,
        critic_provider=critic.name,
        total_cases=total_cases,
        passed_cases=passed_cases,
        pass_rate=round(passed_cases / total_cases, 3) if total_cases else 0.0,
        total_cost_usd=round(sum(item.total_cost_usd for item in case_results), 6),
        cases=case_results,
    )
    (output_dir / "eval_summary.json").write_text(
        summary.model_dump_json(indent=2), encoding="utf-8"
    )
    return summary
