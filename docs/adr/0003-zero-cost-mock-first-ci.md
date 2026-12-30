# ADR-0003: Zero-Cost Mock-First Local Dev & CI

- **Status:** Accepted
- **Date:** 2026-12-30

## Context

Live LLM calls (Gemini) and video diffusion models (Phai-M1 / LTX-2.5, ~22B parameters requiring heavy VRAM or paid GPU workers) are slow, non-deterministic, and cost money per run.

## Decision

1. Default providers are deterministic offline implementations (`MockDirector`, `MockClipProvider`, `MockCritic`).
2. Core package dependencies remain minimal (`pydantic>=2.7`); live providers live behind optional extras (`shotgraph[gemini]`, future `shotgraph[worker]`) and require explicit CLI flags + environment variables.
3. GitHub Actions CI runs lint, typecheck, and unit/integration tests **100% offline with zero API keys**.

## Consequences

- **Positive:** Fast (<5s) reproducible test suite, safe for open-source contributors with zero cloud credits, deterministic verification of retry and budget-exceeded edge cases.
- **Trade-off:** Requires a separate opt-in smoke/eval command (`v0.2`) to validate prompt quality against live Gemini and real GPU outputs.
