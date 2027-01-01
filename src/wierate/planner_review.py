"""Deterministic pre-generation Storyboard self-review gate.

Validates the Director's shot list *before* spending any time, quota, or compute
generating or fetching video clips.
"""

from __future__ import annotations

from pydantic import BaseModel, Field

from wierate.models import ProjectBrief, Storyboard


class StoryboardReviewResult(BaseModel):
    """Structured outcome of the automated pre-generation plan review."""

    passed: bool
    checks: dict[str, bool] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)


def review_storyboard(
    storyboard: Storyboard,
    brief: ProjectBrief,
    *,
    max_hook_seconds: float = 6.0,
    duration_tolerance_ratio: float = 0.25,
) -> StoryboardReviewResult:
    """Audit a Storyboard for hook retention, pacing, continuity, and shot variety."""
    checks: dict[str, bool] = {}
    warnings: list[str] = []

    shots = storyboard.shots
    total = storyboard.total_duration_seconds
    allowed_delta = max(1.5, brief.target_duration_seconds * duration_tolerance_ratio)
    dur_ok = abs(total - brief.target_duration_seconds) <= allowed_delta
    checks["duration_within_target"] = dur_ok
    if not dur_ok:
        warnings.append(
            f"Planned duration {total:.1f}s differs from target "
            f"{brief.target_duration_seconds:.1f}s (±{allowed_delta:.1f}s)."
        )

    hook_ok = shots[0].duration_seconds <= max_hook_seconds
    checks["hook_concise"] = hook_ok
    if not hook_ok:
        warnings.append(
            f"Opening shot {shots[0].shot_id} is {shots[0].duration_seconds:.1f}s "
            f"(recommended <= {max_hook_seconds:.1f}s for retention)."
        )

    anchors_ok = all(bool(s.continuity_anchor.strip()) for s in shots)
    checks["continuity_anchors_present"] = anchors_ok
    if not anchors_ok:
        warnings.append("One or more shots are missing a continuity_anchor.")

    variety_ok = True
    for prev, curr in zip(shots, shots[1:], strict=False):
        if prev.shot_size == curr.shot_size and prev.camera_direction == curr.camera_direction:
            variety_ok = False
            warnings.append(
                f"Shots {prev.shot_id} and {curr.shot_id} repeat identical "
                f"shot_size ({curr.shot_size}) and camera_direction."
            )
    checks["cinematography_variety"] = variety_ok

    direction_ok = all(
        bool(s.lighting_mood.strip()) and bool(s.transition_in.strip()) for s in shots
    )
    checks["direction_complete"] = direction_ok
    if not direction_ok:
        warnings.append("One or more shots lack explicit lighting_mood or transition_in.")

    return StoryboardReviewResult(
        passed=all(checks.values()),
        checks=checks,
        warnings=warnings,
    )
