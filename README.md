# Wierate

[![CI](https://github.com/revankarsushant46-cyber/Wierate-Quality-Gated-AI-Video-Director/actions/workflows/ci.yml/badge.svg)](https://github.com/revankarsushant46-cyber/Wierate-Quality-Gated-AI-Video-Director/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-cyan.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue.svg)](pyproject.toml)

**Quality-gated AI video director for developers building brand & product-showcase videos.**

Turn a typed product brief into a continuity-aware storyboard, run a **budget-bounded Critic Loop** over generated clips, preview with direct **FFmpeg**, and export an editable **FCPXML 1.10 timeline** with AI review markers directly into **DaVinci Resolve Free**.

> Built with real product-engineering discipline: see [`docs/PRD.md`](docs/PRD.md), [`docs/RFC-001-pipeline.md`](docs/RFC-001-pipeline.md), and [`docs/adr/`](docs/adr/).

---

## Why Wierate?

Unlike linear stock-footage generators (e.g., `MoneyPrinterTurbo`), Wierate is designed around:

1. **Typed Continuity Storyboards** — Pydantic v2 `BrandBible` + `ShotSpec` graph shared across every shot (no disconnected keyword soup).
2. **Bounded Critic Loop** — Evaluates each clip attempt (`match`, `visual_quality`, `continuity`), refines the prompt on failure, and enforces strict `max_retries_per_shot` and `max_total_cost_usd` guardrails.
3. **Editable DaVinci Resolve Free Handoff** — Compiles **FCPXML 1.10** with AI warning markers on borderline shots instead of trapping you in a baked MP4 (no \$295 Studio license required).
4. **Mock-First Zero-Cost Dev & CI** — Run the full pipeline and test suite offline for \$0. Opt into live Gemini or a remote **Phai-M1** GPU worker via env vars.

## Quickstart (`v0.1.0`)

```bash
# 1. Create venv & install (Python 3.11+)
python -m pip install -e ".[dev]"

# 2. Verify local toolchain
wierate doctor

# 3. Run the zero-cost vertical slice end-to-end
wierate build examples/product_launch.json --out runs/pulsecli

# Inspect outputs:
#   runs/pulsecli/storyboard.json    <- typed BrandBible + ShotSpec plan
#   runs/pulsecli/timeline.fcpxml    <- import straight into DaVinci Resolve Free
#   runs/pulsecli/markers.edl        <- Resolve timeline markers (Edit Index -> Markers)
#   runs/pulsecli/timeline.otio      <- OpenTimelineIO (Timeline.1) sidecar + markers
#   runs/pulsecli/captions.srt       <- frame-aligned subtitles for Resolve / YouTube / X
#   runs/pulsecli/report.html        <- standalone dark-mode QC & critic review dashboard
#   runs/pulsecli/run_report.json    <- cost, latency, scores, warnings
#   runs/pulsecli/trace.jsonl        <- structured audit trail of every event
#   runs/pulsecli/preview.mp4        <- rendered via direct FFmpeg when installed
```

Or use the Python SDK directly (see [`examples/sdk_quickstart.py`](examples/sdk_quickstart.py)) or Docker:

```bash
docker build -t wierate .
docker run --rm -v "$PWD/runs:/app/runs" wierate build examples/product_launch.json --out runs/docker
```

To simulate a shot failing critique, auto-refining its prompt, and passing on retry:

```bash
wierate build examples/product_launch.json --out runs/retry-demo --simulate-retry
```

## CLI Commands

| Command | Description |
| :--- | :--- |
| `wierate doctor` | Checks Python, Pydantic, FFmpeg, FFprobe, and optional provider env vars |
| `wierate plan <brief.json>` | Generates and validates `storyboard.json` without generating clips |
| `wierate build <brief.json> --out <dir>` | Executes full plan → tech QC → critic loop → FCPXML + optional FFmpeg preview |
| `wierate eval <golden.json> --out <dir>` | Grades a director/critic combo against golden product briefs & rubrics |

## Remote Colab T4 Worker (`RFC-002`)

Upload [`notebooks/wierate_t4_worker.ipynb`](notebooks/wierate_t4_worker.ipynb) to your Google Colab T4 notebook, run Cells 1–4, then paste the printed URL and token into PowerShell:

```powershell
$env:PHAI_WORKER_URL="https://<your-tunnel>.trycloudflare.com"
$env:PHAI_WORKER_TOKEN="<printed-token>"
python -m wierate.cli build examples/product_launch.json --clip phai_worker --out runs/colab-t4
```

*(Note: Phai-M1 is a 22B LTX-2.5 fine-tune that exceeds 16 GB T4 VRAM at BF16/FP8, so the Colab worker defaults to `ffmpeg_brand_card` to verify real HD MP4 generation and timeline handoff end-to-end.)*

## Opt-In Live Gemini Provider (Sprint 2)

Copy `.env.example` to `.env` (never commit `.env`):

```bash
python -m pip install -e ".[gemini]"
export GEMINI_API_KEY="your-key"
wierate build examples/product_launch.json --director gemini --critic gemini --out runs/live
```

*(Note: Live Gemini and the `phai_worker` HTTP client are staged for Sprint 2/3 — see roadmap in `docs/PRD.md`.)*

## Architecture

```text
brief.json ─► DirectorProvider ─► Storyboard ─► [ClipProvider ⇄ CriticProvider] ─► Compiler
                                                (retry & cost budget guard)       ├─ timeline.fcpxml
                                                                                  ├─ preview.mp4 (FFmpeg)
                                                                                  ├─ run_report.json
                                                                                  └─ trace.jsonl
```

## Development

```bash
ruff check src tests
mypy src/wierate
pytest
```

## License

MIT
