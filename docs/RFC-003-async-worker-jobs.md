# RFC-003: Async GPU Worker Job Protocol (Phai-M1 / Slow Diffusion Backends)

- **Status:** Accepted (`v0.3.0`)
- **Date:** 2026-12-31
- **Extends:** [RFC-002](RFC-002-worker-contract.md)

---

## 1. Problem

Fast smoke renders (`ffmpeg_brand_card`) finish in 1–3 seconds, so synchronous `POST /generate` works cleanly. Real generative video models such as **Phai-M1 (LTX-2.5)** take **30–180+ seconds per shot** and routinely trigger HTTP proxy / Cloudflare quick-tunnel timeouts (`524` / `504`).

## 2. Solution: Backward-Compatible Async Job Endpoints

Keep `POST /generate` for fast sync renders (`mode="sync"`), and add three async endpoints (`mode="async"`):

### `POST /jobs`
- **Auth:** `Authorization: Bearer <PHAI_WORKER_TOKEN>`
- **Body:** Same JSON payload as `POST /generate`.
- **Response (`202 Accepted`):**
  ```json
  { "job_id": "job_a1b2c3d4", "state": "queued" }
  ```

### `GET /jobs/{job_id}`
- **Auth:** `Authorization: Bearer <PHAI_WORKER_TOKEN>`
- **Response (`200 OK`):**
  ```json
  {
    "job_id": "job_a1b2c3d4",
    "state": "running",
    "progress": 0.45,
    "error": null,
    "backend": "phai_m1",
    "has_audio": true,
    "cost_usd": 0.08
  }
  ```
- Valid terminal states: `succeeded`, `failed`.

### `GET /jobs/{job_id}/result`
- **Auth:** `Authorization: Bearer <PHAI_WORKER_TOKEN>`
- **Response (`200 OK`):** Raw `video/mp4` bytes with the same `X-Wierate-*` headers as `POST /generate`.
- Returns `409 Conflict` if the job is not yet `succeeded`.

## 3. Client Guardrails (`PhaiWorkerClipProvider`)

- Bounded polling loop with configurable `poll_interval_seconds` (default `2.0s`) and `max_wait_seconds` (default `600.0s`).
- Immediate `WorkerRequestError` on `state == "failed"` (never silently retries forever).
- Atomic `.mp4.tmp` → `.mp4` download write.
- Tested offline against a real loopback `http.server` simulating `queued -> running -> succeeded` and `failed`.
