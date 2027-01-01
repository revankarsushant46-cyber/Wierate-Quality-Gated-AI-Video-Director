"""HTTP client adapter for the remote Wierate GPU worker (Colab T4 / Phai-M1)."""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Literal

import wierate
from wierate.models import BrandBible, ClipAsset, ShotSpec, resolution_for_aspect
from wierate.providers.base import ProviderConfigError
from wierate.resilience import (
    DownloadLimitError,
    UnsafeRedirectError,
    build_safe_opener,
    compute_dynamic_download_cap,
    ensure_within_directory,
    stream_download_to_file,
)

WorkerMode = Literal["sync", "async"]


class WorkerRequestError(RuntimeError):
    """Raised when the remote GPU worker fails or returns an invalid response."""


class PhaiWorkerClipProvider:
    """HTTP adapter supporting sync (`/generate`) and async (`/jobs`) worker contracts."""

    name = "phai_worker"

    def __init__(
        self,
        worker_url: str | None,
        token: str | None = None,
        timeout_seconds: float = 300.0,
        *,
        mode: WorkerMode = "sync",
        poll_interval_seconds: float = 2.0,
        max_wait_seconds: float = 600.0,
    ) -> None:
        if not worker_url:
            raise ProviderConfigError(
                "PHAI_WORKER_URL is not set. Start notebooks/wierate_t4_worker.ipynb "
                "(or deploy a Phai-M1 worker) and export PHAI_WORKER_URL, or use --clip mock."
            )
        parsed = urllib.parse.urlparse(worker_url)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ProviderConfigError(
                f"PHAI_WORKER_URL must be a valid http(s) URL, got {worker_url!r}."
            )
        self._worker_url = worker_url.rstrip("/")
        self._token = token
        self._timeout = timeout_seconds
        self._mode: WorkerMode = mode
        self._poll_interval = poll_interval_seconds
        self._max_wait = max_wait_seconds
        self._opener = build_safe_opener()

    def _headers(self, *, content_type: str | None = None) -> dict[str, str]:
        headers: dict[str, str] = {"User-Agent": f"wierate/{wierate.__version__}"}
        if content_type:
            headers["Content-Type"] = content_type
        if self._token:
            headers["Authorization"] = f"Bearer {self._token}"
        return headers

    def _request_json(
        self,
        method: str,
        path: str,
        payload: dict[str, Any] | None = None,
        *,
        timeout: float | None = None,
    ) -> dict[str, Any]:
        body_bytes = json.dumps(payload).encode("utf-8") if payload is not None else None
        req = urllib.request.Request(
            url=f"{self._worker_url}{path}",
            data=body_bytes,
            headers=self._headers(content_type="application/json" if body_bytes else None),
            method=method,
        )
        try:
            with self._opener.open(req, timeout=timeout or min(self._timeout, 30.0)) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            try:
                body = exc.read().decode("utf-8", errors="replace")[:400]
            finally:
                exc.close()
            raise WorkerRequestError(f"Worker {method} {path} failed ({exc.code}): {body}") from exc
        except (urllib.error.URLError, TimeoutError, UnsafeRedirectError) as exc:
            raise WorkerRequestError(f"Could not reach worker {method} {path}: {exc}") from exc
        if not isinstance(data, dict):
            raise WorkerRequestError(f"Worker {method} {path} returned non-object JSON payload.")
        return data

    def _download_mp4(
        self,
        method: str,
        path: str,
        shot: ShotSpec,
        output_dir: Path,
        attempt: int,
        fps: int,
        aspect_ratio: str,
        payload: dict[str, Any] | None = None,
    ) -> ClipAsset:
        width, height = resolution_for_aspect(aspect_ratio)  # type: ignore[arg-type]
        clip_path = ensure_within_directory(
            output_dir, output_dir / f"{shot.shot_id}_attempt_{attempt}.mp4"
        )
        max_bytes = compute_dynamic_download_cap(
            shot.duration_seconds, width, height, fps, dest_dir=output_dir
        )
        body_bytes = json.dumps(payload).encode("utf-8") if payload is not None else None
        req = urllib.request.Request(
            url=f"{self._worker_url}{path}",
            data=body_bytes,
            headers=self._headers(content_type="application/json" if body_bytes else None),
            method=method,
        )
        try:
            with self._opener.open(req, timeout=self._timeout) as resp:
                backend = resp.headers.get("X-Wierate-Backend", self.name)
                has_audio = resp.headers.get("X-Wierate-Has-Audio", "false").lower() == "true"
                raw_cost = resp.headers.get("X-Wierate-Cost-Usd", "0.0")
                stream_download_to_file(resp, clip_path, max_bytes=max_bytes)
        except urllib.error.HTTPError as exc:
            try:
                body = exc.read().decode("utf-8", errors="replace")[:400]
            finally:
                exc.close()
            raise WorkerRequestError(
                f"Worker {path} failed for {shot.shot_id} ({exc.code}): {body}"
            ) from exc
        except (
            urllib.error.URLError,
            TimeoutError,
            DownloadLimitError,
            UnsafeRedirectError,
        ) as exc:
            raise WorkerRequestError(
                f"Worker download failed for {shot.shot_id} ({path}): {exc}"
            ) from exc

        try:
            cost_usd = max(0.0, float(raw_cost))
        except ValueError:
            cost_usd = 0.0

        return ClipAsset(
            shot_id=shot.shot_id,
            attempt=attempt,
            file_path=str(clip_path),
            duration_seconds=shot.duration_seconds,
            provider=backend,
            prompt_used=shot.visual_prompt,
            cost_usd=cost_usd,
            has_native_audio=has_audio,
            is_synthetic_placeholder=False,
        )

    def _build_payload(
        self,
        shot: ShotSpec,
        brand: BrandBible,
        attempt: int,
        fps: int,
        aspect_ratio: str,
    ) -> dict[str, Any]:
        width, height = resolution_for_aspect(aspect_ratio)  # type: ignore[arg-type]
        return {
            "shot_id": shot.shot_id,
            "attempt": attempt,
            "visual_prompt": shot.visual_prompt,
            "camera_direction": shot.camera_direction,
            "audio_cue": shot.audio_cue,
            "narration": shot.narration,
            "duration_seconds": shot.duration_seconds,
            "fps": fps,
            "width": width,
            "height": height,
            "brand_primary": brand.primary_color,
            "brand_accent": brand.accent_color,
            "continuity_anchor": shot.continuity_anchor,
        }

    def health(self) -> dict[str, Any]:
        """Query `GET /health` to verify worker readiness and GPU telemetry."""
        return self._request_json("GET", "/health", timeout=min(self._timeout, 15.0))

    def generate_async(
        self,
        shot: ShotSpec,
        brand: BrandBible,
        output_dir: Path,
        attempt: int,
        fps: int,
        aspect_ratio: str,
    ) -> ClipAsset:
        """Submit via `POST /jobs`, poll `GET /jobs/{id}`, and download `/result` (RFC-003)."""
        output_dir.mkdir(parents=True, exist_ok=True)
        payload = self._build_payload(shot, brand, attempt, fps, aspect_ratio)
        submitted = self._request_json("POST", "/jobs", payload)
        job_id = submitted.get("job_id")
        if not isinstance(job_id, str) or not job_id:
            raise WorkerRequestError(f"Worker /jobs did not return a valid job_id: {submitted!r}")

        deadline = time.monotonic() + self._max_wait
        while True:
            status = self._request_json("GET", f"/jobs/{job_id}")
            state = status.get("state")
            if state == "succeeded":
                break
            if state == "failed":
                err = status.get("error") or "unknown worker error"
                raise WorkerRequestError(f"Async job {job_id} failed for {shot.shot_id}: {err}")
            if time.monotonic() >= deadline:
                raise WorkerRequestError(
                    f"Async job {job_id} timed out after {self._max_wait:.1f}s for {shot.shot_id}."
                )
            time.sleep(self._poll_interval)

        return self._download_mp4(
            "GET", f"/jobs/{job_id}/result", shot, output_dir, attempt, fps, aspect_ratio
        )

    def generate(
        self,
        shot: ShotSpec,
        brand: BrandBible,
        output_dir: Path,
        attempt: int,
        fps: int,
        aspect_ratio: str,
    ) -> ClipAsset:
        if self._mode == "async":
            return self.generate_async(shot, brand, output_dir, attempt, fps, aspect_ratio)
        output_dir.mkdir(parents=True, exist_ok=True)
        payload = self._build_payload(shot, brand, attempt, fps, aspect_ratio)
        return self._download_mp4(
            "POST", "/generate", shot, output_dir, attempt, fps, aspect_ratio, payload=payload
        )
