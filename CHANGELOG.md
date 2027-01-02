# Changelog

All notable changes to `wierate` are documented in this file.
Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and [Semantic Versioning](https://semver.org/).

## [0.9.0] - 2027-01-02

### Changed
- Polished `FFmpegMotionClipProvider` (`src/wierate/providers/ffmpeg_motion.py`):
  - Removed the floating `sin(t*1.6)` translucent rectangle on the right.
  - Composited the rising left accent rail, wiping horizontal divider hairline, and top-right corner bracket *inside* the `card_w × card_h` surface (`[card_final]`) so no element protrudes past card bounds during entry animations.
  - Switched `drawtext` layers to cleaned-up UTF-8 temp files via `textfile=` (`reload=0`), eliminating filtergraph escaping bugs on brackets, quotes, punctuation, and Unicode.

### Security & Reliability
- Hardened `RemotionClipProvider` (`src/wierate/providers/remotion.py`): removed `npx --yes` auto-download risk in favor of local `node_modules/.bin/remotion` (or `npx --no-install remotion`).
- Added explicit subprocess timeouts across local renderers (`ffmpeg_motion`: 120s, `ffmpeg` preview/mux: 180s, `manim`: 300s, `remotion`: 300s) with temp-file cleanup on timeout.
- Hardened `_load_shot_cache` (`src/wierate/pipeline.py`) with `ensure_within_directory(output_dir, ...)` so tampered `shot_cache.json` files cannot load clips outside the run directory.
- Documented data boundary: `--voiceover edge` transmits narration text to Microsoft's online Edge TTS endpoint (`$0.00`); omit `--voiceover edge` for strictly offline runs.
- Added regression tests in `tests/test_motion_providers.py` and `tests/test_pipeline.py`.

## [0.8.0] - 2027-01-02

### Added
- Pluggable motion-engine clip providers implementing `ClipProvider`:
  - `src/wierate/providers/ffmpeg_motion.py` (`--clip ffmpeg_motion`): zero-extra-install animated motion graphics using FFmpeg `overlay` expressions (sliding card, ambient geometric block, top sweep bar, vertical accent rail, progress bar) plus escaped cross-platform `drawtext` reveals with font-free fallback.
  - `src/wierate/providers/manim.py` (`--clip manim`): generates injection-safe (`repr`-escaped) `WierateShotScene` Python scripts and invokes `manim render` safely (`shell=False`), raising `ProviderConfigError` with install hint if missing.
  - `src/wierate/providers/remotion.py` (`--clip remotion`): serializes typed `ShotSpec` + `BrandBible` props JSON and invokes `npx remotion render` against `WIERATE_REMOTION_DIR` (`shell=False`).
- Added `manim`, `node`, and `npx` checks to `wierate doctor`, and expanded `--clip` choices on `build` and `eval`.
- Offline unit tests (`tests/test_motion_providers.py`).

## [0.7.0] - 2027-01-02

### Added
- Optional `$0.00` voiceover synthesis (`src/wierate/providers/voiceover.py`): `VoiceoverProvider` protocol, `MockVoiceoverProvider`, and lazy-imported `EdgeTTSVoiceoverProvider` (`pip install -e ".[tts]"`).
- Safe FFmpeg timed voiceover muxing (`build_mux_voiceover_command` / `mux_voiceovers`) using `adelay` offsets, `amix`, `-c:v copy`, and atomic `.mux.mp4` swap.
- CLI flags `--voiceover none|edge` and `--voice <name>` on `wierate build`, plus `edge_tts` status in `wierate doctor`.
- Resume-safe per-shot MP3 synthesis into `runs/<name>/audio/` (for DaVinci Resolve Free) and `voiceover_generated` trace events.
- Offline unit tests (`tests/test_voiceover.py`).

### Fixed
- FFmpeg `render_preview` now reports the tail of `stderr` (`[-400:]`) instead of the version banner.

## [0.6.0] - 2027-01-01

### Security & Reliability
- Added `src/wierate/resilience.py` with:
  - **Dynamic per-clip download cap** (`compute_dynamic_download_cap`) scaled by duration, resolution, and frame rate, clamped by an outer `512 MiB` ceiling and free disk space reserve.
  - **Adaptive AIMD chunk streaming** (`stream_download_to_file`): starts at `64 KiB`, doubles up to `4 MiB` on fast links, halves on slow links, atomic `.tmp` swap, cleanup on error.
  - **Safe redirect handler** (`SafeRedirectHandler`): blocks non-`http(s)` redirects and strips `Authorization` headers across origins.
  - **Free-tier rate-limit pacer & exponential backoff** (`RateLimitPacer`, `call_with_backoff`) for `429`/`RESOURCE_EXHAUSTED`.
  - **Path containment guard** (`ensure_within_directory`).
- Strict `shot_id` regex (`^[a-zA-Z0-9_-]{1,48}$`) in `ShotSpec` blocking path traversal.
- Safe LLM JSON parser (`_parse_model_json`) in `GeminiDirector`/`GeminiCritic`.
- Clean CLI handling for missing brief files, invalid JSON, and Pydantic `ValidationError` (exit code `2`).
- Single-source `User-Agent` header using `wierate.__version__`.

### Added
- Pre-generation Storyboard self-review gate (`src/wierate/planner_review.py`).
- Crash-safe shot checkpointing (`shot_cache.json`) and `--resume` CLI flag.
- Comprehensive security & resilience tests (`tests/test_resilience.py`).

## [0.5.0] - 2027-01-01

### Changed
- Redesigned `report.html` (`src/wierate/compiler/report_html.py`) as a high-contrast monochrome executive QC sheet (`#000000` canvas, `#FFFFFF` typography, hairline dividers, proportional clickable timeline strip, score breakdown bars, collapsible attempt audit ledger, and clickable deliverable links).
- Upgraded `ShotSpec` with backward-compatible cinema direction fields (`shot_size`, `lighting_mood`, `transition_in`, `pacing_note`, `visual_anchor_ref`).
- Upgraded `MockDirector` and `GeminiDirector` prompts to plan real shot-size progression (`ECU -> MS -> CU -> WS`), lighting moods, transitions, pacing notes, and frame-chaining anchors.
- Added `direction_metadata_complete` and `cinematography_variety` rubrics to `src/wierate/evals.py`.

## [0.4.0] - 2026-12-31

### Added
- SubRip subtitle compiler (`src/wierate/compiler/srt.py`) emitting `captions.srt` compatible with DaVinci Resolve Free and social platforms.
- Self-contained dark-mode HTML Run Report dashboard (`src/wierate/compiler/report_html.py`) with strict `html.escape` XSS protection (`report.html`).
- Optional Pexels stock B-roll clip provider (`src/wierate/providers/pexels.py`, `--clip stock`, `PEXELS_API_KEY`) for zero-GPU comparisons against `MoneyPrinterTurbo`.
- Clean CLI error handling for `WorkerRequestError` (exit code `2`, no raw traceback) and `pexels_api_key` status in `wierate doctor`.
- Offline tests: `tests/test_srt.py`, `tests/test_report_html.py`, and `tests/test_pexels.py`.

## [0.3.0] - 2026-12-31

### Added
- `docs/RFC-003-async-worker-jobs.md`: async GPU worker job protocol (`POST /jobs`, `GET /jobs/{id}`, `GET /jobs/{id}/result`) preventing proxy/tunnel timeouts on slow diffusion models.
- `PhaiWorkerClipProvider` async polling mode (`mode="async"`) + `--worker-mode async` CLI flag.
- Upgraded `notebooks/wierate_t4_worker.ipynb` to serve both RFC-002 sync and RFC-003 async job endpoints.
- Advanced deterministic media QC detectors in `src/wierate/qc.py` (`MediaQCPolicy`, `freezedetect`, `blackdetect`, and `volumedetect` silent-audio parsers).
- Zero-dependency OpenTimelineIO (`timeline.otio`, `Timeline.1`) sidecar compiler with GREEN/RED AI review markers (`src/wierate/compiler/otio.py`).
- `Dockerfile`, `.dockerignore`, and `examples/sdk_quickstart.py`.
- Offline tests: `tests/test_otio.py`, `tests/test_media_qc.py`, and async job polling tests in `tests/test_phai_worker.py`.

## [0.2.0] - 2026-12-31

### Added
- Deterministic pre-critic technical QC gate (`src/wierate/qc.py`) validating file existence, non-empty size, `ffprobe` container readability, orientation match, duration tolerance, and optional audio presence — short-circuiting paid LLM critique on broken clips.
- Safe FFmpeg keyframe sampler (`src/wierate/compiler/frames.py`) extracting evenly spaced interior PNG frames (`shell=False`).
- Live `GeminiDirector` token-cost estimation (`MODEL_PRICING_PER_1M`) and multimodal frame-sampling `GeminiCritic` in `src/wierate/providers/gemini.py`.
- Golden brief evaluation harness (`evals/golden_briefs.json`, `src/wierate/evals.py`) and `wierate eval` CLI command.
- `ffprobe` check added to `wierate doctor`.
- Offline tests for technical QC (`tests/test_qc.py`), Gemini adapters (`tests/test_gemini.py`), and eval suite (`tests/test_evals.py`).

## [0.1.0] - 2026-12-30

### Added
- `docs/RFC-002-worker-contract.md`: `GET /health` and `POST /generate` Bearer-authenticated remote GPU worker specification.
- `notebooks/wierate_t4_worker.ipynb`: ready-to-upload Google Colab T4 FastAPI worker with Cloudflared HTTPS tunnel and `ffmpeg_brand_card` backend.
- Working stdlib HTTP client in `PhaiWorkerClipProvider` with URL scheme guard, timeout, atomic MP4 writes, and offline loopback tests.
- Product & architecture docs: `docs/PRD.md`, `docs/RFC-001-pipeline.md`, and ADRs `0001`–`0003`.
- Pydantic v2 contracts (`ProjectBrief`, `BrandBible`, `ShotSpec`, `Storyboard`, `ClipAsset`, `CriticScore`, `ShotExecution`, `RunReport`).
- Provider protocols (`DirectorProvider`, `ClipProvider`, `CriticProvider`) with zero-cost deterministic mock implementations (`mock`), opt-in `gemini` adapter, and `phai_worker` contract stub.
- Bounded self-critiquing pipeline with prompt refinement, retry caps, cost guardrails, best-attempt selection, and append-only `trace.jsonl` observability.
- Deterministic FCPXML 1.10 compiler for **DaVinci Resolve Free** with embedded AI review markers.
- Direct FFmpeg preview command builder and safe runner (no MoviePy).
- Developer CLI: `wierate doctor`, `wierate plan`, and `wierate build`.
- GitHub Actions CI workflow (ruff, mypy, pytest, smoke run) plus PR/issue templates.
