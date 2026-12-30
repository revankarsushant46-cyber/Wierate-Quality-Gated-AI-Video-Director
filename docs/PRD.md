# PRD: ShotGraph (`v0.1` — Developer-First Edition)

| Field | Value |
| :--- | :--- |
| **Status** | Approved for Sprint 1 |
| **Owner** | Product Owner (User) |
| **Working Name** | `shotgraph` |
| **Target Release** | `v0.1.0` (Vertical Slice) |

---

## 1. Problem Statement

Developers, indie hackers, and technical founders regularly need **short brand and product-showcase videos** (launch teasers, feature demos, changelog reels). Today they face two bad options:

1. **Manual editing** in an NLE (DaVinci Resolve, Premiere) takes hours for repeatable launch/brand videos.
2. **Existing open-source AI generators** (e.g. `MoneyPrinterTurbo`) are one-way stock-footage pipelines that:
   - produce generic, visually mismatched B-roll ("AI slop"),
   - never inspect or critique generated clips before stitching,
   - ignore cross-shot visual/brand continuity and native audio cues, and
   - output a baked `.mp4` dead-end instead of an editable timeline.

## 2. Target User

- **Primary (v1 — Option B):** Developers and technical founders building **brand / product-showcase videos** who want a **CLI + Python SDK** with typed schemas, reproducible runs, CI-friendly mock modes, hard cost caps, and clean exports.
- **Secondary (v2+ — Option A):** Solo creators and editors who want a lightweight web UI / visual storyboard studio layered on top of the exact same core engine.

## 3. Product Vision

> **Write a product brief once. Let a self-critiquing AI director plan, generate, verify, and assemble a brand-consistent video — and hand you both a preview MP4 and a clean, editable DaVinci Resolve Free timeline with AI review markers.**

## 4. Core User Journey (`v0.1`)

1. Developer defines a brief (`examples/product_launch.json`) with brand colors, tone, target aspect ratio, duration, and key product beats.
2. Runs `shotgraph build examples/product_launch.json --out runs/launch`.
3. `shotgraph` executes a deterministic, traced pipeline:
   - **Plan:** Director produces a typed `Storyboard` (`BrandBible` + ordered `ShotSpec` graph).
   - **Generate + Critique Loop:** Each shot runs through a pluggable `ClipProvider`, is scored by a `CriticProvider`, and retries with refined prompts if below quality threshold (bounded by `max_retries_per_shot` and `max_cost_usd`).
   - **Compile:** Emits an organized media folder, **FCPXML 1.10 timeline** (DaVinci Resolve Free compatible) with review markers, direct **FFmpeg** preview render (when installed), `run_report.json`, and `trace.jsonl`.
4. Developer opens `timeline.fcpxml` in DaVinci Resolve Free for optional finishing, or ships `preview.mp4` directly.

## 5. Success Metrics

| Metric | `v0.1` Target | `v0.3` Target (Live AI + GPU) |
| :--- | :--- | :--- |
| Zero-cost local dev & CI run | 100% offline, < 5s test suite | 100% offline CI retained |
| End-to-end artifact completeness | Storyboard JSON + FCPXML + Report + Trace | + Real MP4 + Native Audio |
| Critic loop determinism | Simulated fail→refine→pass verified in tests | ≥ 80% pass rate within 2 retries on golden set |
| Cost safety | Hard `max_cost_usd` & retry caps enforced | Zero runaway runs |
| DaVinci Resolve handoff | Valid FCPXML 1.10 XML schema + markers | Verified round-trip import in Resolve Free |

## 6. Strict `v0.1` Non-Goals (Out of Scope)

- ❌ Running DaVinci Resolve headless in the cloud (blocked by licensing & OS constraints; see ADR-0001).
- ❌ Hosting a free public GPU cluster on Google Colab T4.
- ❌ Building a full web UI / timeline canvas (deferred to Option A phase after CLI/SDK stabilizes).
- ❌ Using MoviePy for compositing (direct FFmpeg + timeline XML only).
- ❌ Social auto-posting integrations (YouTube/TikTok uploaders).

## 7. Phased Roadmap

- **`v0.1.0` (Sprint 1):** PRD/RFC/ADRs, repo + CI, Pydantic contracts, `mock` providers, critic retry + cost guardrails, FCPXML 1.10 + FFmpeg builder, CLI (`doctor`, `plan`, `build`).
- **`v0.2.0` (Sprint 2):** Live `google-genai` Director & Vision Critic, golden eval harness, structured cost/latency benchmarking, GitHub release.
- **`v0.3.0` (Sprint 3):** FastAPI remote GPU worker adapter for **Phai-M1** (character/product anchors, first/last frame conditioning, native audio).
- **`v0.4.0+` (Sprint 4):** Optional Pexels/stock fallback provider, Docker Compose, minimal Web UI (Option A).
