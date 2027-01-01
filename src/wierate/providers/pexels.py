"""Optional Pexels stock B-roll clip provider (stdlib HTTP, zero extra deps).

Lets developers compare Wierate's quality-gated loop on free stock footage
(similar to MoneyPrinterTurbo) before switching to generative GPU workers.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

import wierate
from wierate.models import BrandBible, ClipAsset, ShotSpec, resolution_for_aspect
from wierate.providers.base import ProviderConfigError
from wierate.providers.phai_worker import WorkerRequestError
from wierate.resilience import (
    DownloadLimitError,
    UnsafeRedirectError,
    build_safe_opener,
    compute_dynamic_download_cap,
    ensure_within_directory,
    stream_download_to_file,
)

PEXELS_SEARCH_URL = "https://api.pexels.com/videos/search"


def _orientation_for_aspect(aspect_ratio: str) -> str:
    if aspect_ratio == "9:16":
        return "portrait"
    if aspect_ratio == "1:1":
        return "square"
    return "landscape"


def select_best_video_file(video: dict[str, Any], aspect_ratio: str) -> str | None:
    """Choose the highest-quality MP4 download URL matching target orientation."""
    files = video.get("video_files")
    if not isinstance(files, list):
        return None
    mp4s = [f for f in files if isinstance(f, dict) and f.get("file_type") == "video/mp4"]
    if not mp4s:
        return None

    def _matches_orientation(item: dict[str, Any]) -> bool:
        w = int(item.get("width") or 0)
        h = int(item.get("height") or 0)
        if aspect_ratio == "9:16":
            return h > w
        if aspect_ratio == "16:9":
            return w >= h
        return w > 0 and h > 0

    candidates = [f for f in mp4s if _matches_orientation(f)] or mp4s
    best = max(candidates, key=lambda f: int(f.get("width") or 0) * int(f.get("height") or 0))
    link = best.get("link")
    return link if isinstance(link, str) and link.startswith("https://") else None


class PexelsStockClipProvider:
    """Fetches royalty-free stock clips from the Pexels Video Search API."""

    name = "stock"

    def __init__(self, api_key: str | None, timeout_seconds: float = 60.0) -> None:
        if not api_key:
            raise ProviderConfigError(
                "PEXELS_API_KEY is not set. Export PEXELS_API_KEY or use --clip mock."
            )
        self._api_key = api_key
        self._timeout = timeout_seconds
        self._opener = build_safe_opener()

    def _search(self, query: str, aspect_ratio: str, per_page: int = 5) -> dict[str, Any]:
        params = urllib.parse.urlencode(
            {
                "query": query[:80],
                "orientation": _orientation_for_aspect(aspect_ratio),
                "per_page": per_page,
            }
        )
        req = urllib.request.Request(
            url=f"{PEXELS_SEARCH_URL}?{params}",
            headers={
                "Authorization": self._api_key,
                "User-Agent": f"wierate/{wierate.__version__}",
            },
            method="GET",
        )
        try:
            with self._opener.open(req, timeout=self._timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            try:
                body = exc.read().decode("utf-8", errors="replace")[:300]
            finally:
                exc.close()
            raise WorkerRequestError(f"Pexels search failed ({exc.code}): {body}") from exc
        except (urllib.error.URLError, TimeoutError, UnsafeRedirectError) as exc:
            raise WorkerRequestError(f"Could not reach Pexels API: {exc}") from exc
        if not isinstance(data, dict):
            raise WorkerRequestError("Pexels API returned non-object JSON payload.")
        return data

    def _download(self, url: str, dest: Path, *, max_bytes: int) -> None:
        req = urllib.request.Request(
            url=url, headers={"User-Agent": f"wierate/{wierate.__version__}"}
        )
        try:
            with self._opener.open(req, timeout=self._timeout) as resp:
                stream_download_to_file(resp, dest, max_bytes=max_bytes)
        except urllib.error.HTTPError as exc:
            exc.close()
            raise WorkerRequestError(f"Pexels download failed ({exc.code}).") from exc
        except (
            urllib.error.URLError,
            TimeoutError,
            DownloadLimitError,
            UnsafeRedirectError,
        ) as exc:
            raise WorkerRequestError(f"Could not download Pexels clip: {exc}") from exc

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
        query = shot.title if attempt == 1 else shot.visual_prompt
        data = self._search(query, aspect_ratio)
        videos = data.get("videos", [])
        if not isinstance(videos, list) or not videos:
            raise WorkerRequestError(f"No Pexels videos found for shot {shot.shot_id} ({query!r}).")

        # Rotate across returned videos on retries so attempts fetch distinct candidates.
        chosen = videos[(attempt - 1) % len(videos)]
        download_url = select_best_video_file(chosen, aspect_ratio)
        if not download_url:
            raise WorkerRequestError(f"No MP4 download URL available for shot {shot.shot_id}.")

        width, height = resolution_for_aspect(aspect_ratio)  # type: ignore[arg-type]
        clip_path = ensure_within_directory(
            output_dir, output_dir / f"{shot.shot_id}_attempt_{attempt}.mp4"
        )
        max_bytes = compute_dynamic_download_cap(
            shot.duration_seconds, width, height, fps, dest_dir=output_dir
        )
        self._download(download_url, clip_path, max_bytes=max_bytes)
        return ClipAsset(
            shot_id=shot.shot_id,
            attempt=attempt,
            file_path=str(clip_path),
            duration_seconds=shot.duration_seconds,
            provider=self.name,
            prompt_used=query,
            cost_usd=0.0,
            has_native_audio=False,
            is_synthetic_placeholder=False,
        )
