# ADR-0004: Strict Zero-Dollar (`$0.00`) Architecture Constraint

- **Status:** Accepted
- **Date:** 2027-01-01
- **Related:** [ADR-0001](0001-no-headless-davinci.md), [ADR-0003](0003-zero-cost-mock-first-ci.md)

## Context

Wierate is built and operated as a student-led open-source project with a strict requirement: **spend `$0.00` (not a single cent)** on cloud compute or APIs during development and baseline usage.

## Decision

1. **Orchestration & Compilation:** Run locally on the developer's machine (or optionally on an Oracle Cloud Always Free ARM VM — 2 OCPU / 12 GB RAM, zero GPUs) using Python + direct FFmpeg.
2. **AI Brain (Director + Vision Critic):** Use **Google AI Studio Gemini API Free Tier** (no credit card required; Flash / Flash-Lite models). Pipeline requests must remain small and respect strict RPM limits.
3. **Clip Sourcing:** Default to zero-cost adapters:
   - `mock` (offline deterministic / local FFmpeg color cards)
   - `stock` (Pexels Free Video Search API)
   - `phai_worker` (optional Google Colab Free T4 runtime via `RFC-003` async `/jobs`)
4. **Pro Editing & Finishing:** Export `timeline.fcpxml` + `markers.edl` + `captions.srt` for **DaVinci Resolve Free** (no `$295` Studio license).
5. **Paid Serverless GPUs:** Explicitly optional for community users who bring their own compute (e.g., RunPod/Modal for full 22B Phai-M1), never required by default.

## Consequences

- **Positive:** Completely free for students and open-source contributors; forces disciplined engineering (caching, deterministic pre-critic QC, minimal LLM calls, rate-limit resilience).
- **Trade-off:** Free-tier Gemini imposes low RPM caps and may use data to improve Google products; heavy 22B video models cannot run natively on free Oracle or Colab T4 GPUs without quantization or external hardware.
