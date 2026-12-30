# Changelog

All notable changes to `shotgraph` are documented in this file.
Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and [Semantic Versioning](https://semver.org/).

## [0.1.0] - 2026-12-30

### Added
- `docs/RFC-002-worker-contract.md`: `GET /health` and `POST /generate` Bearer-authenticated remote GPU worker specification.
- `notebooks/shotgraph_t4_worker.ipynb`: ready-to-upload Google Colab T4 FastAPI worker with Cloudflared HTTPS tunnel and `ffmpeg_brand_card` backend.
- Working stdlib HTTP client in `PhaiWorkerClipProvider` with URL scheme guard, timeout, atomic MP4 writes, and offline loopback tests.
- Product & architecture docs: `docs/PRD.md`, `docs/RFC-001-pipeline.md`, and ADRs `0001`–`0003`.
- Pydantic v2 contracts (`ProjectBrief`, `BrandBible`, `ShotSpec`, `Storyboard`, `ClipAsset`, `CriticScore`, `ShotExecution`, `RunReport`).
- Provider protocols (`DirectorProvider`, `ClipProvider`, `CriticProvider`) with zero-cost deterministic mock implementations (`mock`), opt-in `gemini` adapter, and `phai_worker` contract stub.
- Bounded self-critiquing pipeline with prompt refinement, retry caps, cost guardrails, best-attempt selection, and append-only `trace.jsonl` observability.
- Deterministic FCPXML 1.10 compiler for **DaVinci Resolve Free** with embedded AI review markers.
- Direct FFmpeg preview command builder and safe runner (no MoviePy).
- Developer CLI: `shotgraph doctor`, `shotgraph plan`, and `shotgraph build`.
- GitHub Actions CI workflow (ruff, mypy, pytest, smoke run) plus PR/issue templates.
