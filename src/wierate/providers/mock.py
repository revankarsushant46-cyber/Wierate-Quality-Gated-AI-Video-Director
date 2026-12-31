"""Deterministic zero-cost mock providers for local dev, demos, and CI."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from wierate.compiler.ffmpeg import find_ffmpeg
from wierate.models import (
    BrandBible,
    ClipAsset,
    CriticScore,
    ProjectBrief,
    ShotSpec,
    Storyboard,
    resolution_for_aspect,
)


class MockDirector:
    """Builds a clean, brand-consistent storyboard deterministically with zero API cost."""

    name = "mock"

    def plan(self, brief: ProjectBrief) -> tuple[Storyboard, float]:
        beat_count = len(brief.key_beats)
        per_shot = round(brief.target_duration_seconds / beat_count, 2)
        shots: list[ShotSpec] = []
        anchor = f"{brief.product_name} hero motif in {brief.brand_bible.accent_color}"

        # Commercial shot progression (size, camera move, lighting, transition, pacing)
        archetypes: list[tuple[str, str, str, str, str]] = [
            (
                "ECU",
                "Fast push-in macro",
                f"Low-key chiaroscuro with crisp {brief.brand_bible.accent_color} rim light",
                "fade_black",
                "Snap open within 0.3s to earn retention",
            ),
            (
                "MS",
                "Smooth lateral dolly left-to-right",
                "High-contrast key light with subtle dark-glass specular reflections",
                "match_cut",
                "Hold hero action long enough to read clearly",
            ),
            (
                "CU",
                "Controlled tilt-up tracking reveal",
                f"Clean directional studio key accented by {brief.brand_bible.accent_color} glow",
                "whip_pan",
                "Build momentum on proof beat before CTA",
            ),
            (
                "WS",
                "Slow confident pull-back to locked end card",
                "Balanced dark studio wash isolating product wordmark and tagline",
                "cross_dissolve",
                "Settle 1.0s on final frame for clean read",
            ),
        ]

        for idx, beat in enumerate(brief.key_beats):
            shot_id = f"shot_{idx + 1:02d}"
            if idx == beat_count - 1:
                shot_size, camera, lighting, transition, pacing = archetypes[-1]
            else:
                shot_size, camera, lighting, transition, pacing = archetypes[
                    idx % (len(archetypes) - 1)
                ]
            prev_id = f"shot_{idx:02d}" if idx > 0 else ""
            shots.append(
                ShotSpec(
                    shot_id=shot_id,
                    order=idx,
                    title=beat.split(":")[0].strip()[:48],
                    duration_seconds=max(1.0, per_shot),
                    visual_prompt=(
                        f"[{shot_size}] {brief.brand_bible.visual_style}. "
                        f"Product: {brief.product_name}. Beat: {beat}. "
                        f"Lighting: {lighting}. Camera: {camera}. "
                        f"Background {brief.brand_bible.primary_color} with restrained "
                        f"{brief.brand_bible.accent_color} highlights. Zero generic stock tropes."
                    ),
                    shot_size=shot_size,
                    camera_direction=camera,
                    lighting_mood=lighting,
                    transition_in=transition,
                    pacing_note=pacing,
                    audio_cue=brief.brand_bible.audio_direction,
                    narration=beat if idx < beat_count - 1 else brief.tagline,
                    continuity_anchor=anchor,
                    visual_anchor_ref=f"{prev_id}:last_frame" if prev_id else "hero_seed",
                    depends_on=[prev_id] if prev_id else [],
                )
            )

        storyboard = Storyboard(
            project_name=brief.project_name,
            product_name=brief.product_name,
            aspect_ratio=brief.aspect_ratio,
            fps=brief.fps,
            brand_bible=brief.brand_bible,
            shots=shots,
        )
        return storyboard, 0.0


class MockClipProvider:
    """Creates real color-card MP4 clips via FFmpeg when available, or placeholder descriptors."""

    name = "mock"

    def __init__(self, cost_per_clip_usd: float = 0.0) -> None:
        self._cost_per_clip_usd = cost_per_clip_usd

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
        ffmpeg_bin = find_ffmpeg()

        if ffmpeg_bin is not None:
            clip_path = output_dir / f"{shot.shot_id}_attempt_{attempt}.mp4"
            width, height = resolution_for_aspect(aspect_ratio)  # type: ignore[arg-type]
            color_hex = "0x" + brand.primary_color.lstrip("#")
            cmd = [
                ffmpeg_bin,
                "-y",
                "-f",
                "lavfi",
                "-i",
                f"color=c={color_hex}:s={width}x{height}:r={fps}:d={shot.duration_seconds}",
                "-f",
                "lavfi",
                "-i",
                f"anullsrc=channel_layout=stereo:sample_rate=48000:d={shot.duration_seconds}",
                "-c:v",
                "libx264",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                "-shortest",
                str(clip_path),
            ]
            subprocess.run(cmd, check=True, capture_output=True, text=True)
            is_placeholder = False
        else:
            clip_path = output_dir / f"{shot.shot_id}_attempt_{attempt}.mp4.placeholder.json"
            payload = {
                "placeholder": True,
                "shot_id": shot.shot_id,
                "attempt": attempt,
                "duration_seconds": shot.duration_seconds,
                "fps": fps,
                "aspect_ratio": aspect_ratio,
                "prompt": shot.visual_prompt,
                "brand_primary": brand.primary_color,
                "brand_accent": brand.accent_color,
            }
            clip_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
            is_placeholder = True

        return ClipAsset(
            shot_id=shot.shot_id,
            attempt=attempt,
            file_path=str(clip_path),
            duration_seconds=shot.duration_seconds,
            provider=self.name,
            prompt_used=shot.visual_prompt,
            cost_usd=self._cost_per_clip_usd,
            has_native_audio=not is_placeholder,
            is_synthetic_placeholder=is_placeholder,
        )


class MockCritic:
    """Deterministic critic supporting simulated fail->refine->pass retry demos."""

    name = "mock"

    def __init__(
        self,
        fail_shots_on_attempt_1: set[str] | None = None,
        always_fail_shots: set[str] | None = None,
        cost_per_eval_usd: float = 0.0,
    ) -> None:
        self._fail_once = fail_shots_on_attempt_1 or set()
        self._always_fail = always_fail_shots or set()
        self._cost_per_eval_usd = cost_per_eval_usd

    def evaluate(
        self,
        shot: ShotSpec,
        brand: BrandBible,
        asset: ClipAsset,
        attempt: int,
        min_pass_score: float,
    ) -> tuple[CriticScore, float]:
        if shot.shot_id in self._always_fail:
            score = CriticScore(
                match=0.45,
                visual_quality=0.52,
                continuity=0.50,
                passed=False,
                feedback=(
                    f"Attempt {attempt} still drifts off brand palette "
                    f"({brand.accent_color}); flagging for human review."
                ),
                refined_prompt=(
                    f"{shot.visual_prompt} Ensure sharp framing and strict "
                    f"{brand.accent_color} rim lighting."
                ),
            )
            return score, self._cost_per_eval_usd

        if shot.shot_id in self._fail_once and attempt == 1:
            score = CriticScore(
                match=0.58,
                visual_quality=0.64,
                continuity=0.60,
                passed=False,
                feedback=(
                    "Subject framing too wide and accent contrast weaker than BrandBible; "
                    "tightening framing and lighting cue for retry."
                ),
                refined_prompt=(
                    f"{shot.visual_prompt} Tighter hero framing, higher contrast "
                    f"{brand.accent_color} highlights, crisp motion."
                ),
            )
            return score, self._cost_per_eval_usd

        match_score = round(min(0.98, max(min_pass_score + 0.12, 0.88)), 2)
        quality_score = round(min(0.98, max(min_pass_score + 0.14, 0.90)), 2)
        continuity_score = round(min(0.98, max(min_pass_score + 0.10, 0.86)), 2)
        score = CriticScore(
            match=match_score,
            visual_quality=quality_score,
            continuity=continuity_score,
            passed=True,
            feedback=(
                f"Passed automated QA on attempt {attempt}: matches beat, pacing, "
                f"and {brand.primary_color}/{brand.accent_color} BrandBible."
            ),
            refined_prompt=None,
        )
        return score, self._cost_per_eval_usd
