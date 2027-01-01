"""Security, dynamic-cap adaptive streaming, and free-tier rate-limit resilience helpers."""

from __future__ import annotations

import shutil
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any, TypeVar

T = TypeVar("T")

MIN_DYNAMIC_CAP_BYTES = 16 * 1024 * 1024  # 16 MiB floor for short clips
ABSOLUTE_MAX_DOWNLOAD_BYTES = 512 * 1024 * 1024  # 512 MiB outer safety ceiling
DEFAULT_DISK_RESERVE_BYTES = 256 * 1024 * 1024  # Keep at least 256 MiB free on disk
MIN_CHUNK_BYTES = 64 * 1024  # 64 KiB floor
MAX_CHUNK_BYTES = 4 * 1024 * 1024  # 4 MiB ceiling
FAST_READ_SECONDS = 0.025
SLOW_READ_SECONDS = 0.250


class DownloadLimitError(RuntimeError):
    """Raised when a remote media response exceeds its dynamic/safety cap or is empty."""


class UnsafeRedirectError(RuntimeError):
    """Raised when an HTTP redirect targets a disallowed URL scheme."""


def compute_dynamic_download_cap(
    duration_seconds: float,
    width: int,
    height: int,
    fps: int,
    *,
    dest_dir: Path | None = None,
    bits_per_pixel_per_frame: float = 0.35,
    audio_bitrate_bps: int = 320_000,
    safety_multiplier: float = 1.5,
    min_bytes: int = MIN_DYNAMIC_CAP_BYTES,
    absolute_max_bytes: int = ABSOLUTE_MAX_DOWNLOAD_BYTES,
    disk_reserve_bytes: int = DEFAULT_DISK_RESERVE_BYTES,
) -> int:
    """Compute a per-clip byte cap from video geometry, clamped by outer & free-disk ceilings.

    Layer 1 (dynamic): scales linearly with duration, resolution, and frame rate using a
      generous high-bitrate H.264/HEVC budget (`0.35 bpp/frame` × `1.5` headroom + audio).
    Layer 2 (hard safety): clamped to `[min_bytes, absolute_max_bytes]` and further capped
      by available disk space minus `disk_reserve_bytes` when `dest_dir` is provided.
    """
    safe_dur = max(0.5, float(duration_seconds))
    safe_pixels = max(1, int(width) * int(height))
    safe_fps = max(1, int(fps))

    video_bps = safe_pixels * safe_fps * bits_per_pixel_per_frame
    estimated_bytes = int(((video_bps + audio_bitrate_bps) / 8.0) * safe_dur * safety_multiplier)
    cap = max(min_bytes, min(absolute_max_bytes, estimated_bytes))

    if dest_dir is not None:
        check_path = dest_dir if dest_dir.exists() else dest_dir.parent
        if check_path.exists():
            free_bytes = shutil.disk_usage(check_path).free
            usable = max(0, free_bytes - disk_reserve_bytes)
            if usable < min_bytes:
                raise DownloadLimitError(
                    f"Insufficient free disk space ({free_bytes} bytes free; "
                    f"reserve {disk_reserve_bytes} bytes)."
                )
            cap = min(cap, usable)

    return cap


def _origin(url: str) -> tuple[str, str, int]:
    parsed = urllib.parse.urlparse(url)
    scheme = parsed.scheme.lower()
    host = (parsed.hostname or "").lower()
    port = parsed.port if parsed.port is not None else (443 if scheme == "https" else 80)
    return scheme, host, port


class SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Blocks non-http(s) redirects and strips auth headers across origins."""

    def redirect_request(
        self,
        req: urllib.request.Request,
        fp: Any,
        code: int,
        msg: str,
        headers: Any,
        newurl: str,
    ) -> urllib.request.Request | None:
        parsed = urllib.parse.urlparse(newurl)
        if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
            raise UnsafeRedirectError(f"Blocked unsafe redirect target: {newurl!r}")

        new_req = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new_req is None:
            return None

        if _origin(req.full_url) != _origin(newurl):
            for header_name in ("Authorization", "Proxy-authorization"):
                new_req.headers.pop(header_name, None)
                new_req.unredirected_hdrs.pop(header_name, None)
        return new_req


def build_safe_opener() -> urllib.request.OpenerDirector:
    """Create a urllib opener enforcing `SafeRedirectHandler`."""
    return urllib.request.build_opener(SafeRedirectHandler())


def stream_download_to_file(
    resp: Any,
    dest: Path,
    *,
    max_bytes: int = ABSOLUTE_MAX_DOWNLOAD_BYTES,
    initial_chunk_bytes: int = MIN_CHUNK_BYTES,
    clock: Callable[[], float] = time.monotonic,
) -> int:
    """Stream an HTTP response to disk with adaptive AIMD chunk sizing and dynamic byte cap.

    Starts at `initial_chunk_bytes` (64 KiB), doubles up to 4 MiB on fast reads
    (< 25 ms), and halves back toward 64 KiB on slow reads (> 250 ms). Writes to a
    `.tmp` sibling and atomically replaces `dest` on success; cleans up on failure.
    """
    headers = getattr(resp, "headers", None)
    raw_len = headers.get("Content-Length") if headers is not None else None
    if raw_len is not None:
        try:
            declared = int(raw_len)
        except ValueError:
            declared = 0
        if declared > max_bytes:
            raise DownloadLimitError(
                f"Declared Content-Length {declared} bytes exceeds cap of {max_bytes} bytes."
            )

    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = dest.with_suffix(dest.suffix + ".tmp")
    chunk_size = max(MIN_CHUNK_BYTES, min(MAX_CHUNK_BYTES, initial_chunk_bytes))
    total_bytes = 0

    try:
        with tmp_path.open("wb") as fh:
            while True:
                t0 = clock()
                chunk = resp.read(chunk_size)
                elapsed = clock() - t0
                if not chunk:
                    break
                total_bytes += len(chunk)
                if total_bytes > max_bytes:
                    raise DownloadLimitError(
                        f"Download exceeded safety cap of {max_bytes} bytes; aborted."
                    )
                fh.write(chunk)

                # AIMD-style chunk adaptation for high throughput + bounded memory.
                if elapsed < FAST_READ_SECONDS and chunk_size < MAX_CHUNK_BYTES:
                    chunk_size = min(MAX_CHUNK_BYTES, chunk_size * 2)
                elif elapsed > SLOW_READ_SECONDS and chunk_size > MIN_CHUNK_BYTES:
                    chunk_size = max(MIN_CHUNK_BYTES, chunk_size // 2)

        if total_bytes == 0:
            raise DownloadLimitError("Downloaded empty response body.")
        tmp_path.replace(dest)
    except BaseException:
        if tmp_path.exists():
            tmp_path.unlink()
        raise

    return total_bytes


def ensure_within_directory(base_dir: Path, candidate: Path) -> Path:
    """Resolve `candidate` and assert it stays inside `base_dir` (blocks path traversal)."""
    base_resolved = base_dir.resolve()
    cand_resolved = candidate.resolve()
    if cand_resolved != base_resolved and base_resolved not in cand_resolved.parents:
        raise ValueError(f"Unsafe output path escapes {base_resolved}: {cand_resolved}")
    return cand_resolved


class RateLimitPacer:
    """Enforces a minimum spacing between API calls (ideal for 5 RPM free tiers)."""

    def __init__(
        self,
        rpm: float = 0.0,
        *,
        clock: Callable[[], float] = time.monotonic,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        self._min_interval = (60.0 / rpm) if rpm > 0 else 0.0
        self._clock = clock
        self._sleep = sleep_fn
        self._last_call: float | None = None

    def wait(self) -> float:
        """Sleep only as long as needed to honor RPM; return seconds slept."""
        if self._min_interval <= 0.0:
            return 0.0
        now = self._clock()
        slept = 0.0
        if self._last_call is not None:
            remaining = self._min_interval - (now - self._last_call)
            if remaining > 0.0:
                self._sleep(remaining)
                slept = remaining
                now = self._clock()
        self._last_call = now
        return slept


def _is_retryable_rate_limit(exc: BaseException) -> bool:
    if isinstance(exc, urllib.error.HTTPError) and exc.code in {429, 503}:
        return True
    msg = str(exc).lower()
    return any(tok in msg for tok in ("429", "resource_exhausted", "rate limit", "quota"))


def call_with_backoff(
    fn: Callable[[], T],
    *,
    max_retries: int = 3,
    base_delay_seconds: float = 1.0,
    pacer: RateLimitPacer | None = None,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> T:
    """Run `fn` with optional pacing and exponential backoff on 429/rate-limit errors."""
    for attempt in range(max_retries + 1):
        if pacer is not None:
            pacer.wait()
        try:
            return fn()
        except Exception as exc:
            if attempt >= max_retries or not _is_retryable_rate_limit(exc):
                raise
            delay = base_delay_seconds * (2**attempt)
            sleep_fn(delay)
    raise RuntimeError("Unreachable backoff state")
