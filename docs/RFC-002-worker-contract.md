# RFC-002: Remote GPU Worker Contract (Colab T4 / Phai-M1)

- **Status:** Accepted (`v0.2` bridge)
- **Date:** 2026-12-31
- **Related:** [RFC-001](RFC-001-pipeline.md), [ADR-0001](adr/0001-no-headless-davinci.md), [ADR-0003](adr/0003-zero-cost-mock-first-ci.md)

---

## 1. Goal

Let the local `shotgraph` CLI orchestrate a **remote GPU worker** (starting with a free Google Colab T4 notebook, later swappable with Modal/RunPod/local ComfyUI) over a tiny, secure HTTPS contract.

## 2. Why a Clean HTTP Contract?

1. **Zero lock-in:** Your laptop stays lightweight; Colab T4, RunPod, Modal, or a desktop RTX card all implement the exact same two endpoints.
2. **Real-world T4 guardrail:** Phai-M1 (22B LTX-2.5 fine-tune) normally requires **35–60+ GB VRAM** at BF16/FP8, while a free Colab T4 only has **16 GB VRAM**. The worker checks free VRAM at startup and defaults to an instant `ffmpeg_brand_card` backend (real HD MP4 + silent stereo track with brand colors & beat text) to verify the full pipeline end-to-end before plugging in quantized/remote video generation.
3. **Offline CI:** Tested locally against Python's stdlib `http.server` — zero cloud credits or tunnels needed in CI.

## 3. Endpoints

### `GET /health`
Returns worker readiness, active backend, and GPU telemetry:

```json
{
  "status": "ok",
  "backend": "ffmpeg_brand_card",
  "gpu": "Tesla T4",
  "vram_total_gb": 15.0,
  "vram_free_gb": 14.8,
  "ffmpeg": true
}
```

### `POST /generate`
- **Auth:** `Authorization: Bearer <PHAI_WORKER_TOKEN>` (required on public tunnels; constant-time comparison).
- **Body (JSON):**
  ```json
  {
    "shot_id": "shot_01",
    "attempt": 1,
    "visual_prompt": "...",
    "camera_direction": "Fast push-in macro",
    "audio_cue": "Tight synth pulse",
    "narration": "...",
    "duration_seconds": 4.0,
    "fps": 30,
    "width": 1920,
    "height": 1080,
    "brand_primary": "#0F172A",
    "brand_accent": "#22D3EE",
    "continuity_anchor": "..."
  }
  ```
- **Response (`200 OK`):** Raw `video/mp4` bytes with metadata headers:
  - `X-ShotGraph-Backend`: backend identifier (e.g., `ffmpeg_brand_card`, `phai_m1`)
  - `X-ShotGraph-Has-Audio`: `"true"` or `"false"`
  - `X-ShotGraph-Cost-Usd`: float string (e.g., `"0.0"`)
  - `X-ShotGraph-Latency-Ms`: server-side render latency

## 4. Security & Failure Guardrails

- Client enforces `http://` or `https://` schemes only (rejects `file://` etc.) and configurable timeout (default `300s`).
- Writes downloaded MP4s atomically (`.tmp` → final path) so interrupted downloads never corrupt clip folders.
- Worker generates a random `secrets.token_urlsafe(24)` token on startup so ephemeral tunnel URLs cannot be abused.
- **Note on Colab ToS:** Use free Colab strictly for interactive prototyping/testing, not as a 24/7 production media server.
