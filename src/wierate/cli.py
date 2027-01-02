"""Developer-first CLI entrypoint for Wierate (`doctor`, `plan`, `build`)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from pydantic import ValidationError

from wierate.compiler.ffmpeg import find_ffmpeg
from wierate.config import BudgetGuardrails, Settings
from wierate.evals import load_golden_briefs, run_eval_suite
from wierate.models import ProjectBrief
from wierate.pipeline import run_pipeline
from wierate.planner_review import review_storyboard
from wierate.providers.base import (
    ClipProvider,
    CriticProvider,
    DirectorProvider,
    ProviderConfigError,
    VoiceoverProvider,
)
from wierate.providers.ffmpeg_motion import FFmpegMotionClipProvider
from wierate.providers.gemini import GeminiCritic, GeminiDirector
from wierate.providers.manim import ManimClipProvider, find_manim
from wierate.providers.mock import MockClipProvider, MockCritic, MockDirector
from wierate.providers.pexels import PexelsStockClipProvider
from wierate.providers.phai_worker import PhaiWorkerClipProvider, WorkerRequestError
from wierate.providers.remotion import RemotionClipProvider, find_node, find_npx
from wierate.providers.voiceover import (
    DEFAULT_EDGE_VOICE,
    EdgeTTSVoiceoverProvider,
    edge_tts_status,
)
from wierate.qc import find_ffprobe


def _load_brief(path: Path) -> ProjectBrief:
    if not path.is_file():
        raise ProviderConfigError(f"Brief file not found: {path}")
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ProviderConfigError(f"Invalid JSON in brief {path}: {exc}") from exc
    try:
        return ProjectBrief.model_validate(raw)
    except ValidationError as exc:
        raise ProviderConfigError(f"Brief validation failed ({path}):\n{exc}") from exc


def _resolve_director(name: str, settings: Settings) -> DirectorProvider:
    if name == "mock":
        return MockDirector()
    if name == "gemini":
        return GeminiDirector(api_key=settings.gemini_api_key, model=settings.gemini_model)
    raise ProviderConfigError(f"Unknown director provider: {name!r}")


def _resolve_clip_provider(
    name: str, settings: Settings, *, worker_mode: str = "sync"
) -> ClipProvider:
    if name == "mock":
        return MockClipProvider()
    if name == "ffmpeg_motion":
        return FFmpegMotionClipProvider()
    if name == "manim":
        return ManimClipProvider()
    if name == "remotion":
        return RemotionClipProvider()
    if name == "stock":
        return PexelsStockClipProvider(api_key=settings.pexels_api_key)
    if name == "phai_worker":
        mode = "async" if worker_mode == "async" else "sync"
        return PhaiWorkerClipProvider(
            worker_url=settings.phai_worker_url,
            token=settings.phai_worker_token,
            mode=mode,  # type: ignore[arg-type]
        )
    raise ProviderConfigError(f"Unknown clip provider: {name!r}")


def _resolve_critic(
    name: str,
    settings: Settings,
    simulate_retry: bool = False,
) -> CriticProvider:
    if name == "mock":
        fail_once = {"shot_02"} if simulate_retry else set()
        return MockCritic(fail_shots_on_attempt_1=fail_once)
    if name == "gemini":
        return GeminiCritic(api_key=settings.gemini_api_key, model=settings.gemini_model)
    raise ProviderConfigError(f"Unknown critic provider: {name!r}")


def _resolve_voiceover(name: str, voice: str) -> VoiceoverProvider | None:
    if name == "none":
        return None
    if name == "edge":
        return EdgeTTSVoiceoverProvider(voice=voice)
    raise ProviderConfigError(f"Unknown voiceover provider: {name!r}")


def _cmd_doctor(settings: Settings) -> int:
    ffmpeg_path = find_ffmpeg()
    ffprobe_path = find_ffprobe()
    manim_path = find_manim()
    node_path = find_node()
    npx_path = find_npx()
    checks = {
        "python": sys.version.split()[0],
        "ffmpeg": ffmpeg_path or "missing (optional for FCPXML; required for preview.mp4)",
        "ffprobe": ffprobe_path or "missing (optional; enables pre-critic media stream QC)",
        "manim": manim_path or "missing (optional; enables --clip manim)",
        "node": node_path or "missing (optional; enables --clip remotion)",
        "npx": npx_path or "missing (optional; enables --clip remotion)",
        "edge_tts": edge_tts_status(),
        "gemini_api_key": "configured" if settings.gemini_api_key else "unset (mock mode active)",
        "pexels_api_key": "configured" if settings.pexels_api_key else "unset (optional stock)",
        "phai_worker_url": "configured" if settings.phai_worker_url else "unset (mock mode active)",
        "budget": settings.budget.model_dump(),
    }
    print(json.dumps(checks, indent=2))
    return 0


def _cmd_plan(args: argparse.Namespace, settings: Settings) -> int:
    brief = _load_brief(Path(args.brief))
    director = _resolve_director(args.director, settings)
    storyboard, cost = director.plan(brief)
    plan_review = review_storyboard(storyboard, brief)
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(storyboard.model_dump_json(indent=2), encoding="utf-8")
        print(
            f"Wrote storyboard ({len(storyboard.shots)} shots, ${cost:.4f}, "
            f"review={'PASS' if plan_review.passed else 'WARN'}) -> {out_path}"
        )
    else:
        print(storyboard.model_dump_json(indent=2))
    return 0


def _cmd_build(args: argparse.Namespace, settings: Settings) -> int:
    brief = _load_brief(Path(args.brief))
    director = _resolve_director(args.director, settings)
    clip_provider = _resolve_clip_provider(
        args.clip, settings, worker_mode=getattr(args, "worker_mode", "sync")
    )
    critic = _resolve_critic(args.critic, settings, simulate_retry=args.simulate_retry)
    voiceover = _resolve_voiceover(args.voiceover, args.voice)
    budget = BudgetGuardrails(
        max_retries_per_shot=args.max_retries
        if args.max_retries is not None
        else settings.budget.max_retries_per_shot,
        max_total_cost_usd=args.max_cost
        if args.max_cost is not None
        else settings.budget.max_total_cost_usd,
        min_pass_score=settings.budget.min_pass_score,
    )

    report = run_pipeline(
        brief=brief,
        output_dir=Path(args.out),
        director=director,
        clip_provider=clip_provider,
        critic=critic,
        budget=budget,
        render_mp4=not args.no_render,
        resume=args.resume,
        voiceover_provider=voiceover,
    )
    summary = {
        "status": report.status,
        "shots": f"{report.passed_shots}/{report.total_shots} passed",
        "attempts": report.total_attempts,
        "total_cost_usd": report.total_cost_usd,
        "elapsed_ms": report.elapsed_ms,
        "artifacts": report.artifacts,
        "warnings": report.warnings,
    }
    print(json.dumps(summary, indent=2))
    return 0


def _cmd_eval(args: argparse.Namespace, settings: Settings) -> int:
    briefs = load_golden_briefs(Path(args.briefs))
    director = _resolve_director(args.director, settings)
    clip_provider = _resolve_clip_provider(
        args.clip, settings, worker_mode=getattr(args, "worker_mode", "sync")
    )
    critic = _resolve_critic(args.critic, settings)
    summary = run_eval_suite(
        briefs=briefs,
        output_dir=Path(args.out),
        director=director,
        clip_provider=clip_provider,
        critic=critic,
        budget=settings.budget,
    )
    print(summary.model_dump_json(indent=2))
    return 0 if summary.passed_cases == summary.total_cases else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="wierate",
        description="Self-critiquing AI video director & DaVinci Resolve Free FCPXML compiler.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("doctor", help="Check local toolchain and optional provider configuration.")

    plan_parser = sub.add_parser("plan", help="Generate a typed Storyboard JSON from a brief.")
    plan_parser.add_argument("brief", help="Path to ProjectBrief JSON file.")
    plan_parser.add_argument("--director", default="mock", choices=["mock", "gemini"])
    plan_parser.add_argument("--out", default=None, help="Optional output file path.")

    build_parser_cmd = sub.add_parser(
        "build",
        help="Run full pipeline: plan -> generate/critique -> FCPXML + optional FFmpeg preview.",
    )
    build_parser_cmd.add_argument("brief", help="Path to ProjectBrief JSON file.")
    build_parser_cmd.add_argument(
        "--out", required=True, help="Output directory for run artifacts."
    )
    build_parser_cmd.add_argument("--director", default="mock", choices=["mock", "gemini"])
    build_parser_cmd.add_argument(
        "--clip",
        default="mock",
        choices=["mock", "ffmpeg_motion", "manim", "remotion", "stock", "phai_worker"],
    )
    build_parser_cmd.add_argument(
        "--worker-mode",
        default="sync",
        choices=["sync", "async"],
        help="Use async /jobs polling for slow diffusion workers (RFC-003).",
    )
    build_parser_cmd.add_argument("--critic", default="mock", choices=["mock", "gemini"])
    build_parser_cmd.add_argument("--voiceover", default="none", choices=["none", "edge"])
    build_parser_cmd.add_argument(
        "--voice",
        default=DEFAULT_EDGE_VOICE,
        help="Edge TTS voice name when using --voiceover edge.",
    )
    build_parser_cmd.add_argument("--max-retries", type=int, default=None)
    build_parser_cmd.add_argument("--max-cost", type=float, default=None)
    build_parser_cmd.add_argument("--no-render", action="store_true")
    build_parser_cmd.add_argument(
        "--resume",
        action="store_true",
        help="Skip already-passed shots cached in shot_cache.json (crash-safe resume).",
    )
    build_parser_cmd.add_argument(
        "--simulate-retry",
        action="store_true",
        help="With mock critic, fail shot_02 once so you can inspect the refine->retry loop.",
    )

    eval_parser = sub.add_parser(
        "eval",
        help="Run the golden brief eval harness and output a scored rubric summary.",
    )
    eval_parser.add_argument("briefs", help="Path to JSON array of golden ProjectBrief items.")
    eval_parser.add_argument("--out", required=True, help="Output directory for eval artifacts.")
    eval_parser.add_argument("--director", default="mock", choices=["mock", "gemini"])
    eval_parser.add_argument(
        "--clip",
        default="mock",
        choices=["mock", "ffmpeg_motion", "manim", "remotion", "stock", "phai_worker"],
    )
    eval_parser.add_argument("--critic", default="mock", choices=["mock", "gemini"])
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    settings = Settings.from_env()
    try:
        if args.command == "doctor":
            return _cmd_doctor(settings)
        if args.command == "plan":
            return _cmd_plan(args, settings)
        if args.command == "build":
            return _cmd_build(args, settings)
        if args.command == "eval":
            return _cmd_eval(args, settings)
        parser.error(f"Unknown command: {args.command}")
    except (ProviderConfigError, WorkerRequestError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
