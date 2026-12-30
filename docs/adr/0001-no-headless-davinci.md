# ADR-0001: Export FCPXML Timelines Instead of Running Headless DaVinci Resolve

- **Status:** Accepted
- **Date:** 2026-12-30

## Context

The initial idea was to automate **DaVinci Resolve** headlessly on a cloud GPU server (e.g., free Google Colab T4) so an AI agent could edit directly inside Resolve.

## Findings

1. **Licensing blocker:** DaVinci Resolve Free removes external Python scripting and headless/remote rendering; those require **DaVinci Resolve Studio (\$295)**.
2. **OS & Codec blocker:** On Linux, Free lacks native hardware H.264/H.265 decode/encode and targets RHEL/Rocky dependencies rather than Ubuntu.
3. **Cloud host blocker:** Free Google Colab T4 (16 GB VRAM) enforces idle/12h timeouts, non-guaranteed GPUs, ephemeral disks, and ToS restrictions against continuous media serving.

## Decision

We will **not** run DaVinci Resolve in the cloud. Instead:
- Our server/CLI pipeline renders rough previews using **direct FFmpeg** (argument-list invocations, no MoviePy).
- Our compiler exports **FCPXML 1.10 (`timeline.fcpxml`)** with video clips, audio cues, and AI review markers that open directly inside **local DaVinci Resolve Free** with zero license cost.

## Consequences

- **Positive:** 100% free, reproducible on Linux/macOS/Windows, CI-testable as plain XML, non-destructive handoff to human editors.
- **Trade-off:** Automated color-node graphs / Fusion effects are not applied inside cloud Resolve; finishing polish happens locally in Resolve Free (or via future Resolve MCP plugins).
