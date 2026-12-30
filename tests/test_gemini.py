"""Offline unit tests for Gemini pricing, Director, and Vision Critic adapters."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from wierate.compiler.frames import compute_sample_timestamps
from wierate.models import BrandBible, ClipAsset, ProjectBrief, ShotSpec
from wierate.providers.base import ProviderConfigError
from wierate.providers.gemini import GeminiCritic, GeminiDirector, estimate_gemini_cost


class _FakeModels:
    def __init__(self, payload: dict[str, object], in_tokens: int, out_tokens: int) -> None:
        self._payload = payload
        self._usage = SimpleNamespace(
            prompt_token_count=in_tokens,
            candidates_token_count=out_tokens,
        )
        self.calls: list[dict[str, object]] = []

    def generate_content(self, **kwargs: object) -> SimpleNamespace:
        self.calls.append(kwargs)
        return SimpleNamespace(text=json.dumps(self._payload), usage_metadata=self._usage)


class _FakeClient:
    def __init__(self, models: _FakeModels) -> None:
        self.models = models


def _sample_brief() -> ProjectBrief:
    return ProjectBrief.model_validate(
        {
            "project_name": "Gemini Test",
            "product_name": "TestCLI",
            "tagline": "Fast tests.",
            "aspect_ratio": "16:9",
            "fps": 30,
            "target_duration_seconds": 4,
            "brand_bible": {
                "primary_color": "#0F172A",
                "accent_color": "#22D3EE",
                "visual_style": "Clean dark UI",
                "tone": "Minimal",
                "audio_direction": "Synth pulse",
            },
            "key_beats": ["Hook"],
        }
    )


class GeminiAdapterTests(unittest.TestCase):
    def test_token_cost_estimation(self) -> None:
        usage = SimpleNamespace(prompt_token_count=1_000_000, candidates_token_count=500_000)
        # gemini-2.5-flash: $0.15/1M in + $0.60/1M out => $0.15 + $0.30 = $0.45
        self.assertAlmostEqual(estimate_gemini_cost("gemini-2.5-flash", usage), 0.45)
        self.assertEqual(estimate_gemini_cost("gemini-2.5-flash", None), 0.0)

    def test_sample_timestamps_avoid_edges(self) -> None:
        self.assertEqual(compute_sample_timestamps(4.0, 3), [1.0, 2.0, 3.0])
        self.assertEqual(compute_sample_timestamps(0.0, 3), [])

    def test_gemini_director_parses_storyboard_and_cost(self) -> None:
        brief = _sample_brief()
        storyboard_payload = {
            "project_name": "Gemini Test",
            "product_name": "TestCLI",
            "aspect_ratio": "16:9",
            "fps": 30,
            "brand_bible": brief.brand_bible.model_dump(),
            "shots": [
                {
                    "shot_id": "shot_01",
                    "order": 0,
                    "title": "Hook",
                    "duration_seconds": 4.0,
                    "visual_prompt": "Crisp dark terminal frame",
                    "continuity_anchor": "Cyan terminal cursor",
                }
            ],
        }
        fake_models = _FakeModels(storyboard_payload, in_tokens=1000, out_tokens=500)
        director = GeminiDirector(api_key=None, client=_FakeClient(fake_models))
        storyboard, cost = director.plan(brief)

        self.assertEqual(len(storyboard.shots), 1)
        self.assertEqual(storyboard.shots[0].continuity_anchor, "Cyan terminal cursor")
        self.assertGreater(cost, 0.0)

    def test_gemini_critic_rejects_placeholder_assets(self) -> None:
        fake_models = _FakeModels({}, 100, 50)
        critic = GeminiCritic(api_key=None, client=_FakeClient(fake_models))
        shot = ShotSpec(
            shot_id="shot_01",
            order=0,
            title="Hook",
            duration_seconds=4.0,
            visual_prompt="Crisp dark terminal frame",
        )
        brand = BrandBible(visual_style="Dark UI", tone="Minimal", audio_direction="Synth")
        asset = ClipAsset(
            shot_id="shot_01",
            attempt=1,
            file_path="fake.json",
            duration_seconds=4.0,
            provider="mock",
            prompt_used="Crisp dark terminal frame",
            is_synthetic_placeholder=True,
        )
        with self.assertRaises(ProviderConfigError):
            critic.evaluate(shot, brand, asset, attempt=1, min_pass_score=0.75)

    def test_gemini_critic_sends_sampled_frames_and_returns_score(self) -> None:
        critic_payload = {
            "match": 0.9,
            "visual_quality": 0.85,
            "continuity": 0.88,
            "passed": True,
            "feedback": "Strong alignment with BrandBible.",
            "refined_prompt": None,
        }
        fake_models = _FakeModels(critic_payload, in_tokens=2000, out_tokens=200)
        critic = GeminiCritic(api_key=None, client=_FakeClient(fake_models), num_frames=2)
        shot = ShotSpec(
            shot_id="shot_01",
            order=0,
            title="Hook",
            duration_seconds=4.0,
            visual_prompt="Crisp dark terminal frame",
        )
        brand = BrandBible(visual_style="Dark UI", tone="Minimal", audio_direction="Synth")
        with tempfile.TemporaryDirectory() as tmp:
            clip_path = Path(tmp) / "shot_01.mp4"
            clip_path.write_bytes(b"mp4-bytes")
            asset = ClipAsset(
                shot_id="shot_01",
                attempt=1,
                file_path=str(clip_path),
                duration_seconds=4.0,
                provider="phai_worker",
                prompt_used="Crisp dark terminal frame",
            )
            with (
                patch(
                    "wierate.providers.gemini.sample_keyframes",
                    return_value=[b"png1", b"png2"],
                ),
                patch(
                    "wierate.providers.gemini._build_image_parts",
                    return_value=["part1", "part2"],
                ),
            ):
                score, cost = critic.evaluate(shot, brand, asset, attempt=1, min_pass_score=0.75)

        self.assertTrue(score.passed)
        self.assertAlmostEqual(score.overall_score, 0.877)
        self.assertGreater(cost, 0.0)
        self.assertEqual(len(fake_models.calls), 1)
