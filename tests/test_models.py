"""Contract validation tests for Pydantic v2 models."""

from __future__ import annotations

import unittest

from pydantic import ValidationError

from shotgraph.models import BrandBible, ShotSpec, Storyboard


class ModelValidationTests(unittest.TestCase):
    def test_brand_bible_normalizes_hex_colors(self) -> None:
        brand = BrandBible(
            primary_color="#0f172a",
            accent_color="#22d3ee",
            visual_style="Minimal dark UI",
            tone="Confident",
            audio_direction="Subtle synth pulse",
        )
        self.assertEqual(brand.primary_color, "#0F172A")
        self.assertEqual(brand.accent_color, "#22D3EE")

    def test_brand_bible_rejects_bad_hex_color(self) -> None:
        with self.assertRaises(ValidationError):
            BrandBible(
                primary_color="navy",
                accent_color="#22D3EE",
                visual_style="Minimal dark UI",
                tone="Confident",
                audio_direction="Subtle synth pulse",
            )

    def test_storyboard_rejects_duplicate_shot_ids(self) -> None:
        brand = BrandBible(
            visual_style="Minimal dark UI",
            tone="Confident",
            audio_direction="Pulse",
        )
        shot = ShotSpec(
            shot_id="shot_01",
            order=0,
            title="Hook",
            duration_seconds=4.0,
            visual_prompt="Crisp dark terminal frame",
        )
        with self.assertRaises(ValidationError):
            Storyboard(
                project_name="Demo",
                product_name="DemoCLI",
                brand_bible=brand,
                shots=[shot, shot.model_copy(update={"order": 1})],
            )
