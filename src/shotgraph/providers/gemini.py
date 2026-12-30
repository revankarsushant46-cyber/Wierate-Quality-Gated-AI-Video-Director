"""Opt-in live Gemini Director & Vision Critic adapters (Sprint 2 target).

Dependencies (`google-genai`) are imported lazily so zero-cost mock mode and CI
never require optional SDKs or API credentials.
"""

from __future__ import annotations

import json
from typing import Any

from shotgraph.models import BrandBible, ClipAsset, CriticScore, ProjectBrief, ShotSpec, Storyboard
from shotgraph.providers.base import ProviderConfigError


def _load_gemini_client(api_key: str | None) -> Any:
    if not api_key:
        raise ProviderConfigError(
            "GEMINI_API_KEY is not set. Export GEMINI_API_KEY or use --director mock."
        )
    try:
        from google import genai
    except ImportError as exc:
        raise ProviderConfigError(
            "Optional package 'google-genai' is not installed. Run: pip install -e '.[gemini]'"
        ) from exc
    return genai.Client(api_key=api_key)


class GeminiDirector:
    """Uses Gemini structured outputs to produce a typed Storyboard."""

    name = "gemini"

    def __init__(self, api_key: str | None, model: str = "gemini-2.5-flash") -> None:
        self._client = _load_gemini_client(api_key)
        self._model = model

    def plan(self, brief: ProjectBrief) -> tuple[Storyboard, float]:
        prompt = (
            "You are a senior commercial video director designing a developer product-launch "
            "storyboard. Preserve strict visual continuity across shots using the BrandBible.\n\n"
            f"Brief JSON:\n{brief.model_dump_json(indent=2)}"
        )
        response = self._client.models.generate_content(
            model=self._model,
            contents=prompt,
            config={
                "response_mime_type": "application/json",
                "response_schema": Storyboard,
            },
        )
        storyboard = Storyboard.model_validate(json.loads(response.text))
        # Conservative placeholder estimate; replaced with exact token pricing in Sprint 2.
        return storyboard, 0.002


class GeminiCritic:
    """Placeholder live Gemini Vision critic; full frame-sampling lands in Sprint 2."""

    name = "gemini"

    def __init__(self, api_key: str | None, model: str = "gemini-2.5-flash") -> None:
        self._client = _load_gemini_client(api_key)
        self._model = model

    def evaluate(
        self,
        shot: ShotSpec,
        brand: BrandBible,
        asset: ClipAsset,
        attempt: int,
        min_pass_score: float,
    ) -> tuple[CriticScore, float]:
        raise ProviderConfigError(
            "Live GeminiCritic multimodal frame sampling is scheduled for Sprint 2 (v0.2.0). "
            "Use --critic mock for now."
        )
