# RFC-001: ShotGraph Core Pipeline Architecture

- **Status:** Accepted
- **Date:** 2026-12-30
- **Related ADRs:** [ADR-0001](adr/0001-no-headless-davinci.md), [ADR-0002](adr/0002-typed-storyboard-and-critic-loop.md), [ADR-0003](adr/0003-zero-cost-mock-first-ci.md)

---

## 1. System Overview

`shotgraph` separates **probabilistic AI orchestration** from **deterministic media compilation** through strict Pydantic v2 contracts and `typing.Protocol` provider interfaces.

```text
ProjectBrief (JSON)
       │
       ▼
┌──────────────────────┐
│   DirectorProvider   │  (MockDirector | GeminiDirector)
└──────────┬───────────┘
           │  Storyboard (BrandBible + ShotSpec[])
           ▼
┌──────────────────────────────────────────────────────────┐
│  Per-Shot Generation & Critic Loop (bounded by Budget)   │
│                                                          │
│   ClipProvider ──► ClipAsset ──► CriticProvider          │
│        ▲                              │                  │
│        └── refine prompt & retry ◄────┘ (if FAIL &       │
│            (<= max_retries_per_shot)     budget remains) │
└──────────┬───────────────────────────────────────────────┘
           │  ShotResult[] + Best Attempts + Trace Events
           ▼
┌──────────────────────┐
│       Compiler       │
│  • fcpxml.py         │ ──► timeline.fcpxml (DaVinci Resolve Free + AI markers)
│  • ffmpeg.py         │ ──► preview.mp4 (direct FFmpeg, no MoviePy)
│  • reporting         │ ──► run_report.json + trace.jsonl + storyboard.json
└──────────────────────┘
```

## 2. Core Data Contracts (`src/shotgraph/models.py`)

| Model | Purpose | Key Invariants |
| :--- | :--- | :--- |
| `ProjectBrief` | Developer input defining product/brand video intent | `duration_seconds > 0`, `aspect_ratio` in `{16:9, 9:16, 1:1}` |
| `BrandBible` | Global visual, typography, color, and audio identity | Hex colors validated, shared across every shot for continuity |
| `ShotSpec` | Atomic shot node in storyboard graph | Unique `shot_id`, `duration_seconds > 0`, `visual_prompt`, `audio_cue`, optional `depends_on` / `continuity_anchor` |
| `Storyboard` | Full typed plan output by Director | Non-empty `shots`, total duration tracked |
| `ClipAsset` | Artifact metadata produced by a `ClipProvider` | `file_path`, `duration_seconds`, `cost_usd >= 0`, `has_native_audio`, `provider` |
| `CriticScore` | Structured QA judgment for a clip attempt | `match`, `visual_quality`, `continuity` scores in `[0.0, 1.0]`, overall `passed` bool, `feedback`, optional `refined_prompt` |
| `ShotExecution` | Audit record for a single shot across all attempts | Retries, selected best attempt, total cost, latency |
| `RunReport` | Final machine-readable summary of a pipeline run | `status` (`completed` / `budget_exceeded` / `partial`), totals, artifact paths, warnings |

## 3. Provider Abstraction (`src/shotgraph/providers/base.py`)

Every external service sits behind a small `Protocol` so components are swappable and testable offline:

- `DirectorProvider.plan(brief: ProjectBrief) -> tuple[Storyboard, float]` (returns storyboard + USD cost)
- `ClipProvider.generate(shot: ShotSpec, brand: BrandBible, output_path: Path, attempt: int) -> ClipAsset`
- `CriticProvider.evaluate(shot: ShotSpec, brand: BrandBible, asset: ClipAsset, attempt: int) -> tuple[CriticScore, float]`

## 4. Failure Modes & Guardrails

| Failure Mode | Mitigation |
| :--- | :--- |
| Runaway retry / API spend | Hard `BudgetGuardrails(max_retries_per_shot, max_total_cost_usd, min_pass_score)`. Checked *before* every paid/retry call. |
| Weak generated clip passes through | Critic scores every attempt; if retries exhaust without passing, pipeline selects the **highest-scoring attempt** and emits a **DaVinci warning marker** on the timeline (`[AI REVIEW]`) so the human editor fixes only that shot. |
| Missing `ffmpeg` binary locally | `shotgraph doctor` checks prerequisites; compiler always emits valid `timeline.fcpxml` + manifest and records a non-fatal warning when `preview.mp4` cannot be rendered. |
| Missing API key or optional SDK | Live adapters (`gemini`, `phai_worker`) lazy-import optional deps and fail loudly with actionable install/env messages. |
| Unreproducible runs | Every run persists `storyboard.json`, `run_report.json`, and append-only `trace.jsonl` events with UTC timestamps and latency. |

## 5. Security & Secret Handling

- API keys (`GEMINI_API_KEY`, `PHAI_WORKER_URL`, `PHAI_WORKER_TOKEN`) are read exclusively from environment variables — never written into `storyboard.json`, `trace.jsonl`, or `run_report.json`.
- `.env` is gitignored; only `.env.example` is committed.
- FFmpeg commands are always constructed as **argument lists** (`subprocess.run([...], shell=False)`), never shell-interpolated strings, preventing command injection from LLM-generated text.

## 6. Open Questions (Tracked for `v0.2` / `v0.3`)

1. Should `fcpxml.py` also emit an `.otio` sidecar once we add `opentimelineio` as an optional extra?
2. For Phai-M1 (22B LTX-2.5 fine-tune), what async polling contract (job ID + signed object URL + webhook) minimizes serverless GPU idle cost?
3. What golden dataset size (e.g., 5 product briefs × 4 shots) gives reliable regression signal for Gemini Vision Critic prompts?
