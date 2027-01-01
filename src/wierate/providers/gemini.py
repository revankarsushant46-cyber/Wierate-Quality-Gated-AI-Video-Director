"""Opt-in live Gemini Director & multimodal Vision Critic adapters.

Dependencies (`google-genai`) are imported lazily so zero-cost mock mode and CI
never require optional SDKs or API credentials.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from wierate.compiler.frames import sample_keyframes
from wierate.models import BrandBible, ClipAsset, CriticScore, ProjectBrief, ShotSpec, Storyboard
from wierate.providers.base import ProviderConfigError
from wierate.resilience import RateLimitPacer, call_with_backoff

# Approximate USD per 1M tokens (input, output) for transparent run-cost estimation.
# Override or update as provider pricing changes.
MODEL_PRICING_PER_1M: dict[str, tuple[float, float]] = {
    "gemini-2.5-flash": (0.15, 0.60),
    "gemini-2.5-flash-lite": (0.075, 0.30),
    "gemini-2.5-pro": (1.25, 10.00),
}
DEFAULT_PRICING_PER_1M: tuple[float, float] = (0.30, 2.50)


def estimate_gemini_cost(model: str, usage_metadata: Any) -> float:
    """Compute estimated USD cost from a Gemini response's `usage_metadata`."""
    if usage_metadata is None:
        return 0.0
    prompt_tokens = int(getattr(usage_metadata, "prompt_token_count", 0) or 0)
    output_tokens = int(getattr(usage_metadata, "candidates_token_count", 0) or 0)
    in_rate, out_rate = MODEL_PRICING_PER_1M.get(model, DEFAULT_PRICING_PER_1M)
    cost = (prompt_tokens * in_rate + output_tokens * out_rate) / 1_000_000.0
    return round(cost, 6)


def _parse_model_json(response: Any, label: str) -> Any:
    raw = getattr(response, "text", None)
    if not isinstance(raw, str) or not raw.strip():
        raise ProviderConfigError(f"Gemini {label} returned an empty response body.")
    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ProviderConfigError(f"Gemini {label} returned invalid JSON: {exc}") from exc


def _load_gemini_client(api_key: str | None) -> Any:
    if not api_key:
        raise ProviderConfigError(
            "GEMINI_API_KEY is not set. Export GEMINI_API_KEY or use --director/--critic mock."
        )
    try:
        from google import genai
    except ImportError as exc:
        raise ProviderConfigError(
            "Optional package 'google-genai' is not installed. Run: pip install -e '.[gemini]'"
        ) from exc
    return genai.Client(api_key=api_key)


def _build_image_parts(frame_bytes_list: list[bytes]) -> list[Any]:
    """Convert PNG bytes into `google.genai.types.Part` objects lazily."""
    if not frame_bytes_list:
        return []
    from google.genai import types

    return [types.Part.from_bytes(data=data, mime_type="image/png") for data in frame_bytes_list]


class GeminiDirector:
    """Uses Gemini structured outputs to produce a typed continuity Storyboard."""

    name = "gemini"

    def __init__(
        self,
        api_key: str | None,
        model: str = "gemini-2.5-flash",
        *,
        client: Any | None = None,
        rpm: float = 0.0,
    ) -> None:
        self._client = client if client is not None else _load_gemini_client(api_key)
        self._model = model
        self._pacer = RateLimitPacer(rpm=rpm)

    def plan(self, brief: ProjectBrief) -> tuple[Storyboard, float]:
        prompt = (
            "You are a senior commercial film director planning a developer product-launch video. "
            "Output a strict Storyboard JSON matching the schema.\n"
            "Cinematography rules:\n"
            "1. Vary `shot_size` (ECU, CU, MCU, MS, WS, EWS) and `camera_direction` across "
            "consecutive shots so the edit feels dynamic and intentional.\n"
            "2. Specify concrete `lighting_mood`, `transition_in` (cut, match_cut, whip_pan, "
            "cross_dissolve, fade_black), and `pacing_note` on every shot.\n"
            "3. Keep a shared `continuity_anchor` and chain `visual_anchor_ref` "
            "(e.g. `shot_01:last_frame`) for generative video consistency.\n"
            "4. Use the BrandBible palette with restraint — high-contrast dark surfaces, crisp "
            "accent highlights, zero generic stock-footage clichés.\n"
            "5. Sum of `duration_seconds` must closely match `target_duration_seconds`.\n\n"
            f"Brief JSON:\n{brief.model_dump_json(indent=2)}"
        )
        response = call_with_backoff(
            lambda: self._client.models.generate_content(
                model=self._model,
                contents=prompt,
                config={
                    "response_mime_type": "application/json",
                    "response_schema": Storyboard,
                },
            ),
            pacer=self._pacer,
        )
        storyboard = Storyboard.model_validate(_parse_model_json(response, "Director"))
        cost_usd = estimate_gemini_cost(self._model, getattr(response, "usage_metadata", None))
        return storyboard, cost_usd


class GeminiCritic:
    """Multimodal Gemini Vision critic inspecting sampled PNG keyframes."""

    name = "gemini"

    def __init__(
        self,
        api_key: str | None,
        model: str = "gemini-2.5-flash",
        *,
        client: Any | None = None,
        num_frames: int = 3,
        rpm: float = 0.0,
    ) -> None:
        self._client = client if client is not None else _load_gemini_client(api_key)
        self._model = model
        self._num_frames = num_frames
        self._pacer = RateLimitPacer(rpm=rpm)

    def evaluate(
        self,
        shot: ShotSpec,
        brand: BrandBible,
        asset: ClipAsset,
        attempt: int,
        min_pass_score: float,
    ) -> tuple[CriticScore, float]:
        if asset.is_synthetic_placeholder:
            raise ProviderConfigError(
                "GeminiCritic requires real video frames, not a synthetic JSON placeholder. "
                "Install FFmpeg / connect a worker, or use --critic mock."
            )

        frame_bytes = sample_keyframes(
            Path(asset.file_path),
            duration_seconds=asset.duration_seconds,
            num_frames=self._num_frames,
        )
        if not frame_bytes:
            return (
                CriticScore(
                    match=0.0,
                    visual_quality=0.0,
                    continuity=0.0,
                    passed=False,
                    feedback=(
                        "Could not sample keyframes from clip "
                        "(is FFmpeg installed and clip valid?)."
                    ),
                    refined_prompt=shot.visual_prompt,
                ),
                0.0,
            )

        prompt = (
            "You are a strict commercial video QA critic. Evaluate the sampled keyframes from "
            f"attempt {attempt} against the ShotSpec and BrandBible. Set passed=true only if the "
            f"average of (match, visual_quality, continuity) is >= {min_pass_score:.2f}. "
            "If passed=false, supply a concise improved `refined_prompt` preserving brand style.\n"
            f"\nShotSpec:\n{shot.model_dump_json(indent=2)}\n"
            f"\nBrandBible:\n{brand.model_dump_json(indent=2)}"
        )
        contents: list[Any] = [prompt, *_build_image_parts(frame_bytes)]
        response = call_with_backoff(
            lambda: self._client.models.generate_content(
                model=self._model,
                contents=contents,
                config={
                    "response_mime_type": "application/json",
                    "response_schema": CriticScore,
                },
            ),
            pacer=self._pacer,
        )
        score = CriticScore.model_validate(_parse_model_json(response, "Critic"))
        cost_usd = estimate_gemini_cost(self._model, getattr(response, "usage_metadata", None))
        return score, cost_usd
