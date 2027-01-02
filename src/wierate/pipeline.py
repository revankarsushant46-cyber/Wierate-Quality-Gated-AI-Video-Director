"""End-to-end Wierate pipeline orchestrator with bounded critic loop and tracing."""

from __future__ import annotations

import json
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from wierate.compiler.edl import write_markers_edl
from wierate.compiler.fcpxml import write_fcpxml
from wierate.compiler.ffmpeg import mux_voiceovers, render_preview
from wierate.compiler.otio import write_otio
from wierate.compiler.report_html import write_report_html
from wierate.compiler.srt import write_srt
from wierate.config import BudgetGuardrails
from wierate.models import (
    CriticScore,
    ProjectBrief,
    RunReport,
    RunStatus,
    ShotAttempt,
    ShotExecution,
)
from wierate.planner_review import review_storyboard
from wierate.providers.base import (
    ClipProvider,
    CriticProvider,
    DirectorProvider,
    VoiceoverProvider,
)
from wierate.providers.voiceover import build_voiceover_metadata
from wierate.qc import MediaQCPolicy, run_tech_qc
from wierate.resilience import ensure_within_directory


class _TraceWriter:
    """Append-only structured JSONL logger for every pipeline event."""

    def __init__(self, path: Path, *, append: bool = False) -> None:
        self._path = path
        self._path.parent.mkdir(parents=True, exist_ok=True)
        if not append or not self._path.exists():
            self._path.write_text("", encoding="utf-8")

    def emit(self, event: str, **fields: Any) -> None:
        payload = {
            "ts": datetime.now(UTC).isoformat(),
            "event": event,
            **fields,
        }
        with self._path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(payload) + "\n")


def _load_shot_cache(cache_path: Path, output_dir: Path) -> dict[str, ShotExecution]:
    if not cache_path.is_file():
        return {}
    try:
        raw = json.loads(cache_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}
    if not isinstance(raw, dict):
        return {}
    loaded: dict[str, ShotExecution] = {}
    for shot_id, item in raw.items():
        try:
            ex = ShotExecution.model_validate(item)
            asset_path = ensure_within_directory(output_dir, Path(ex.selected.asset.file_path))
        except Exception:
            continue
        if ex.passed_qc and asset_path.is_file():
            loaded[shot_id] = ex
    return loaded


def _save_shot_cache(cache_path: Path, cache: dict[str, ShotExecution]) -> None:
    tmp_path = cache_path.with_suffix(".json.tmp")
    payload = {sid: ex.model_dump() for sid, ex in cache.items()}
    tmp_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    tmp_path.replace(cache_path)


def run_pipeline(
    brief: ProjectBrief,
    output_dir: Path,
    director: DirectorProvider,
    clip_provider: ClipProvider,
    critic: CriticProvider,
    budget: BudgetGuardrails | None = None,
    render_mp4: bool = True,
    qc_policy: MediaQCPolicy | None = None,
    resume: bool = False,
    voiceover_provider: VoiceoverProvider | None = None,
) -> RunReport:
    """Execute plan -> self-review -> QC/critique loop (resumable) -> compile all artifacts."""
    guardrails = budget or BudgetGuardrails()
    started = time.perf_counter()

    output_dir.mkdir(parents=True, exist_ok=True)
    clips_dir = output_dir / "clips"
    trace_path = output_dir / "trace.jsonl"
    storyboard_path = output_dir / "storyboard.json"
    cache_path = output_dir / "shot_cache.json"
    fcpxml_path = output_dir / "timeline.fcpxml"
    otio_path = output_dir / "timeline.otio"
    markers_edl_path = output_dir / "markers.edl"
    srt_path = output_dir / "captions.srt"
    html_report_path = output_dir / "report.html"
    report_path = output_dir / "run_report.json"

    trace = _TraceWriter(trace_path, append=resume)
    trace.emit(
        "pipeline_started",
        project_name=brief.project_name,
        resume=resume,
        budget=guardrails.model_dump(),
    )

    storyboard, director_cost = director.plan(brief)
    storyboard_path.write_text(storyboard.model_dump_json(indent=2), encoding="utf-8")
    trace.emit(
        "storyboard_planned",
        provider=director.name,
        shot_count=len(storyboard.shots),
        cost_usd=director_cost,
    )

    warnings: list[str] = []
    plan_review = review_storyboard(storyboard, brief)
    trace.emit(
        "storyboard_reviewed",
        passed=plan_review.passed,
        checks=plan_review.checks,
        warnings=plan_review.warnings,
    )
    warnings.extend(f"plan_review: {msg}" for msg in plan_review.warnings)

    shot_cache = _load_shot_cache(cache_path, output_dir) if resume else {}
    total_cost = director_cost
    executions: list[ShotExecution] = []
    status: RunStatus = "completed"

    for shot in storyboard.shots:
        cached = shot_cache.get(shot.shot_id)
        if cached is not None:
            executions.append(cached)
            total_cost += cached.total_cost_usd
            trace.emit("shot_resumed_from_cache", shot_id=shot.shot_id)
            continue

        active_shot = shot.model_copy(deep=True)
        attempts: list[ShotAttempt] = []
        passed = False
        max_attempts = guardrails.max_retries_per_shot + 1

        for attempt_num in range(1, max_attempts + 1):
            if attempt_num > 1 and total_cost >= guardrails.max_total_cost_usd > 0:
                status = "budget_exceeded"
                warnings.append(
                    f"Budget cap ${guardrails.max_total_cost_usd:.2f} reached before retrying "
                    f"{shot.shot_id} (attempt {attempt_num})."
                )
                trace.emit(
                    "budget_cap_hit",
                    shot_id=shot.shot_id,
                    total_cost_usd=round(total_cost, 6),
                    max_total_cost_usd=guardrails.max_total_cost_usd,
                )
                break

            attempt_start = time.perf_counter()
            asset = clip_provider.generate(
                shot=active_shot,
                brand=storyboard.brand_bible,
                output_dir=clips_dir,
                attempt=attempt_num,
                fps=storyboard.fps,
                aspect_ratio=storyboard.aspect_ratio,
            )
            tech_qc = run_tech_qc(
                asset=asset,
                shot=active_shot,
                aspect_ratio=storyboard.aspect_ratio,
                policy=qc_policy,
            )
            trace.emit(
                "tech_qc_evaluated",
                shot_id=shot.shot_id,
                attempt=attempt_num,
                passed=tech_qc.passed,
                skipped_ffprobe=tech_qc.skipped_ffprobe,
                issues=tech_qc.issues,
            )

            if not tech_qc.passed:
                # Fail fast before paying for multimodal AI vision critique.
                score = CriticScore(
                    match=0.0,
                    visual_quality=0.0,
                    continuity=0.0,
                    passed=False,
                    feedback="Technical QC failed: " + "; ".join(tech_qc.issues),
                    refined_prompt=(
                        f"{active_shot.visual_prompt} Ensure valid {storyboard.aspect_ratio} "
                        f"framing and exact {active_shot.duration_seconds}s duration."
                    ),
                )
                critic_cost = 0.0
            else:
                score, critic_cost = critic.evaluate(
                    shot=active_shot,
                    brand=storyboard.brand_bible,
                    asset=asset,
                    attempt=attempt_num,
                    min_pass_score=guardrails.min_pass_score,
                )
            latency_ms = round((time.perf_counter() - attempt_start) * 1000.0, 2)
            total_cost += asset.cost_usd + critic_cost

            attempts.append(
                ShotAttempt(
                    attempt=attempt_num,
                    asset=asset,
                    critic=score,
                    critic_cost_usd=critic_cost,
                    latency_ms=latency_ms,
                )
            )
            trace.emit(
                "shot_evaluated",
                shot_id=shot.shot_id,
                attempt=attempt_num,
                overall_score=score.overall_score,
                passed=score.passed,
                cost_usd=round(asset.cost_usd + critic_cost, 6),
                latency_ms=latency_ms,
            )

            if score.passed and score.overall_score >= guardrails.min_pass_score:
                passed = True
                break

            if attempt_num < max_attempts and score.refined_prompt:
                active_shot = active_shot.model_copy(update={"visual_prompt": score.refined_prompt})
                trace.emit("prompt_refined", shot_id=shot.shot_id, next_attempt=attempt_num + 1)

        best = max(attempts, key=lambda item: item.critic.overall_score)
        flagged = not passed
        review_note = None
        if flagged:
            if status == "completed":
                status = "partial"
            review_note = (
                f"Did not pass QC after {len(attempts)} attempt(s); selected best "
                f"(attempt {best.attempt}, score={best.critic.overall_score}). "
                f"Reason: {best.critic.feedback}"
            )
            warnings.append(f"{shot.shot_id}: {review_note}")

        execution = ShotExecution(
            shot=shot,
            attempts=attempts,
            selected_attempt=best.attempt,
            passed_qc=passed,
            flagged_for_review=flagged,
            review_note=review_note,
        )
        executions.append(execution)
        if passed:
            shot_cache[shot.shot_id] = execution
            _save_shot_cache(cache_path, shot_cache)

    write_fcpxml(storyboard, executions, fcpxml_path)
    write_otio(storyboard, executions, otio_path)
    write_markers_edl(storyboard, executions, markers_edl_path)
    write_srt(executions, srt_path)
    artifacts: dict[str, str] = {
        "storyboard": str(storyboard_path),
        "fcpxml": str(fcpxml_path),
        "otio": str(otio_path),
        "markers_edl": str(markers_edl_path),
        "captions_srt": str(srt_path),
        "report_html": str(html_report_path),
        "trace": str(trace_path),
        "report": str(report_path),
    }

    if render_mp4:
        selected_paths = [Path(ex.selected.asset.file_path) for ex in executions]
        preview_path, render_warning = render_preview(
            clip_paths=selected_paths,
            output_path=output_dir / "preview.mp4",
            fps=storyboard.fps,
            aspect_ratio=storyboard.aspect_ratio,
        )
        if preview_path is not None:
            artifacts["preview_mp4"] = str(preview_path)
        elif render_warning:
            warnings.append(render_warning)
            trace.emit("preview_skipped", reason=render_warning)

    if voiceover_provider is not None:
        audio_dir = output_dir / "audio"
        audio_tracks: list[tuple[Path, float]] = []
        cursor = 0.0
        for ex in executions:
            expected_mp3 = audio_dir / f"{ex.shot.shot_id}.mp3"
            if resume and expected_mp3.is_file() and expected_mp3.stat().st_size > 0:
                audio_path: Path | None = expected_mp3
            else:
                audio_path = voiceover_provider.synthesize(ex.shot, audio_dir)
            trace.emit(
                "voiceover_generated",
                shot_id=ex.shot.shot_id,
                provider=voiceover_provider.name,
                **build_voiceover_metadata(audio_path),
            )
            if audio_path is not None:
                audio_tracks.append((audio_path, cursor))
            cursor += ex.shot.duration_seconds

        if audio_tracks:
            artifacts["audio_dir"] = str(audio_dir)
            preview_target = Path(artifacts["preview_mp4"]) if "preview_mp4" in artifacts else None
            if preview_target is not None and preview_target.is_file():
                muxed, mux_warning = mux_voiceovers(preview_target, audio_tracks, preview_target)
                if muxed is None and mux_warning:
                    warnings.append(mux_warning)
                    trace.emit("voiceover_mux_skipped", reason=mux_warning)

    elapsed_ms = round((time.perf_counter() - started) * 1000.0, 2)
    report = RunReport(
        project_name=storyboard.project_name,
        status=status,
        director_provider=director.name,
        clip_provider=clip_provider.name,
        critic_provider=critic.name,
        total_shots=len(executions),
        passed_shots=sum(1 for ex in executions if ex.passed_qc),
        flagged_shots=sum(1 for ex in executions if ex.flagged_for_review),
        total_attempts=sum(len(ex.attempts) for ex in executions),
        total_cost_usd=round(total_cost, 6),
        director_cost_usd=round(director_cost, 6),
        duration_seconds=storyboard.total_duration_seconds,
        elapsed_ms=elapsed_ms,
        artifacts=artifacts,
        warnings=warnings,
        executions=executions,
    )
    report_path.write_text(report.model_dump_json(indent=2), encoding="utf-8")
    write_report_html(report, html_report_path, brand_bible=storyboard.brand_bible)
    trace.emit(
        "pipeline_finished",
        status=report.status,
        total_cost_usd=report.total_cost_usd,
        passed_shots=report.passed_shots,
        flagged_shots=report.flagged_shots,
        elapsed_ms=elapsed_ms,
    )
    return report
