"""HTTP client adapter for the remote Wierate GPU worker (Colab T4 / Phai-M1)."""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from wierate.models import BrandBible, ClipAsset, ShotSpec, resolution_for_aspect
from wierate.providers.base import ProviderConfigError


class WorkerRequestError(RuntimeError):
    """Raised when the remote GPU worker fails or returns an invalid response."""


class PhaiWorkerClipProvider:
    """HTTP adapter targeting a self-hosted Wierate / Phai-M1 inference worker."""

    name = "phai_worker"

    def __init__(
        self,
        worker_url: str | None,
        token: str | None = None,
        timeout_seconds: float = 300.0,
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

    def _headers(self, *, content_type: str | None = None) -> dict[str, str]:
        headers: dict[str, str] = {"User-Agent": "wierate/0.1.0"}
        if content_type:
            headers["Content-Type"] = content_type
        if self._token:
            headers["Authorization"] = f"Bearer {self._token}"
        return headers

    def health(self) -> dict[str, Any]:
        """Query `GET /health` to verify worker readiness and GPU telemetry."""
        req = urllib.request.Request(
            url=f"{self._worker_url}/health",
            headers=self._headers(),
            method="GET",
        )
        try:
            with urllib.request.urlopen(req, timeout=min(self._timeout, 15.0)) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            try:
                body = exc.read().decode("utf-8", errors="replace")[:300]
            finally:
                exc.close()
            raise WorkerRequestError(f"Worker /health failed ({exc.code}): {body}") from exc
        except (urllib.error.URLError, TimeoutError) as exc:
            raise WorkerRequestError(f"Could not reach worker /health: {exc}") from exc
        if not isinstance(data, dict):
            raise WorkerRequestError("Worker /health returned non-object JSON payload.")
        return data

    def generate(
        self,
        shot: ShotSpec,
        brand: BrandBible,
        output_dir: Path,
        attempt: int,
        fps: int,
        aspect_ratio: str,
    ) -> ClipAsset:
        output_dir.mkdir(parents=True, exist_ok=True)
        width, height = resolution_for_aspect(aspect_ratio)  # type: ignore[arg-type]
        payload = {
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
        req = urllib.request.Request(
            url=f"{self._worker_url}/generate",
            data=json.dumps(payload).encode("utf-8"),
            headers=self._headers(content_type="application/json"),
            method="POST",
        )

        try:
            with urllib.request.urlopen(req, timeout=self._timeout) as resp:
                video_bytes = resp.read()
                backend = resp.headers.get("X-Wierate-Backend", self.name)
                has_audio = resp.headers.get("X-Wierate-Has-Audio", "false").lower() == "true"
                raw_cost = resp.headers.get("X-Wierate-Cost-Usd", "0.0")
        except urllib.error.HTTPError as exc:
            try:
                body = exc.read().decode("utf-8", errors="replace")[:400]
            finally:
                exc.close()
            raise WorkerRequestError(
                f"Worker /generate failed for {shot.shot_id} ({exc.code}): {body}"
            ) from exc
        except (urllib.error.URLError, TimeoutError) as exc:
            raise WorkerRequestError(
                f"Could not reach worker /generate for {shot.shot_id}: {exc}"
            ) from exc

        if not video_bytes:
            raise WorkerRequestError(f"Worker returned empty body for {shot.shot_id}.")

        try:
            cost_usd = max(0.0, float(raw_cost))
        except ValueError:
            cost_usd = 0.0

        clip_path = output_dir / f"{shot.shot_id}_attempt_{attempt}.mp4"
        tmp_path = clip_path.with_suffix(".mp4.tmp")
        tmp_path.write_bytes(video_bytes)
        tmp_path.replace(clip_path)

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
