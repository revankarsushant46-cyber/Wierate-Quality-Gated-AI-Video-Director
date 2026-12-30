# ADR-0002: Typed Continuity Storyboard & Bounded Critic Loop

- **Status:** Accepted
- **Date:** 2026-12-30

## Context

Open-source script-to-video pipelines such as `MoneyPrinterTurbo` execute a linear one-way chain (`script -> stock keyword search -> TTS -> render`). They have no cross-shot continuity model and never evaluate whether generated media actually matches the intent before rendering.

## Decision

1. Use **Pydantic v2** schemas (`BrandBible`, `ShotSpec`, `Storyboard`) as the single source of truth shared across Director, Generator, Critic, and Compiler.
2. Wrap clip generation inside a **bounded Critic Loop**: every generated clip is scored (`match`, `visual_quality`, `continuity`), refined on failure, and capped by `max_retries_per_shot` and `max_total_cost_usd`.
3. When retries exhaust without passing, pick the **highest-scoring attempt** and attach a warning marker to the exported FCPXML timeline instead of silently shipping garbage or crashing the whole batch.

## Consequences

- **Positive:** True agentic feedback loop, brand/character continuity across shots, predictable cost ceilings, actionable human review markers.
- **Trade-off:** Higher latency and compute cost when clips fail and retry; mitigated by strict budget guardrails.
