"""Optional zero-cost voiceover synthesis providers (`mock` and `edge-tts`).

Uses lazy imports so offline dev and CI never require optional network/TTS deps.
"""

from __future__ import annotations

import asyncio
import importlib.util
from collections.abc import Callable, Coroutine
from pathlib import Path
from typing import Any

from wierate.models import ShotSpec
from wierate.providers.base import ProviderConfigError
from wierate.resilience import ensure_within_directory

DEFAULT_EDGE_VOICE = "en-US-AndrewNeural"

AsyncSynthesizer = Callable[[str, str, Path], Coroutine[Any, Any, None]]


class MockVoiceoverProvider:
    """Offline no-op voiceover provider for zero-cost local dev and CI."""

    name = "mock"

    def synthesize(self, shot: ShotSpec, output_dir: Path) -> Path | None:
        return None


async def _default_edge_synthesize(text: str, voice: str, out_path: Path) -> None:
    try:
        import edge_tts
    except ImportError as exc:
        raise ProviderConfigError(
            "Optional package 'edge-tts' is not installed. Run: pip install -e '.[tts]'"
        ) from exc

    communicate = edge_tts.Communicate(text=text, voice=voice)
    await communicate.save(str(out_path))


def _edge_tts_installed() -> bool:
    try:
        return importlib.util.find_spec("edge_tts") is not None
    except Exception:
        return False


class EdgeTTSVoiceoverProvider:
    """Synthesizes natural neural speech for `$0.00` via Microsoft Edge TTS."""

    name = "edge"

    def __init__(
        self,
        voice: str = DEFAULT_EDGE_VOICE,
        *,
        synthesizer: AsyncSynthesizer | None = None,
    ) -> None:
        if synthesizer is None and not _edge_tts_installed():
            raise ProviderConfigError(
                "Optional package 'edge-tts' is not installed. Run: pip install -e '.[tts]'"
            )
        self._voice = voice
        self._synthesizer: AsyncSynthesizer = synthesizer or _default_edge_synthesize

    def synthesize(self, shot: ShotSpec, output_dir: Path) -> Path | None:
        narration = " ".join((shot.narration or "").split())
        if not narration:
            return None

        output_dir.mkdir(parents=True, exist_ok=True)
        dest = ensure_within_directory(output_dir, output_dir / f"{shot.shot_id}.mp3")
        tmp = dest.with_suffix(".mp3.tmp")

        try:
            asyncio.run(self._synthesizer(narration, self._voice, tmp))
            if not tmp.is_file() or tmp.stat().st_size == 0:
                raise ProviderConfigError(
                    f"EdgeTTS produced empty audio for {shot.shot_id} ({self._voice})."
                )
            tmp.replace(dest)
        except BaseException:
            if tmp.exists():
                tmp.unlink()
            raise

        return dest


def edge_tts_status() -> str:
    """Human-readable status string for `wierate doctor`."""
    if _edge_tts_installed():
        return "installed (ready for --voiceover edge)"
    return "missing (optional; run pip install -e '.[tts]')"


def build_voiceover_metadata(path: Path | None) -> dict[str, Any]:
    """Return structured metadata safe for `trace.jsonl`."""
    if path is None:
        return {"generated": False}
    return {
        "generated": True,
        "file_path": str(path),
        "size_bytes": path.stat().st_size if path.is_file() else 0,
    }
