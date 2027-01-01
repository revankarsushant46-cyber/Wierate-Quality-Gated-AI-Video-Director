"""Typed Pydantic v2 data contracts shared across all Wierate stages."""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, Field, field_validator

HEX_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
SHOT_ID_RE = re.compile(r"^[a-zA-Z0-9_-]{1,48}$")

AspectRatio = Literal["16:9", "9:16", "1:1"]
RunStatus = Literal["completed", "partial", "budget_exceeded"]


def resolution_for_aspect(aspect_ratio: AspectRatio) -> tuple[int, int]:
    """Return canonical HD dimensions for a supported aspect ratio."""
    mapping: dict[AspectRatio, tuple[int, int]] = {
        "16:9": (1920, 1080),
        "9:16": (1080, 1920),
        "1:1": (1080, 1080),
    }
    return mapping[aspect_ratio]


class BrandBible(BaseModel):
    """Global visual and sonic identity inherited by every shot for continuity."""

    primary_color: str = "#0F172A"
    accent_color: str = "#22D3EE"
    visual_style: str = Field(min_length=3)
    tone: str = Field(min_length=2)
    audio_direction: str = Field(min_length=2)

    @field_validator("primary_color", "accent_color")
    @classmethod
    def validate_hex_color(cls, value: str) -> str:
        if not HEX_COLOR_RE.match(value):
            raise ValueError(f"Expected 6-digit hex color like #22D3EE, got {value!r}")
        return value.upper()


class ProjectBrief(BaseModel):
    """Developer-authored input describing a brand or product-showcase video."""

    project_name: str = Field(min_length=1)
    product_name: str = Field(min_length=1)
    tagline: str = Field(min_length=1)
    audience: str = Field(default="Developers")
    goal: str = Field(default="product_launch")
    aspect_ratio: AspectRatio = "16:9"
    fps: int = Field(default=30, ge=24, le=60)
    target_duration_seconds: float = Field(default=16.0, gt=0.0, le=300.0)
    brand_bible: BrandBible
    key_beats: list[str] = Field(min_length=1)


class ShotSpec(BaseModel):
    """Atomic shot node inside the continuity storyboard graph."""

    shot_id: str = Field(min_length=1, max_length=48)
    order: int = Field(ge=0)
    title: str = Field(min_length=1)
    duration_seconds: float = Field(gt=0.0, le=30.0)
    visual_prompt: str = Field(min_length=5)
    shot_size: str = Field(default="MS")
    camera_direction: str = Field(default="Locked-off medium frame")
    lighting_mood: str = Field(default="")
    transition_in: str = Field(default="cut")
    pacing_note: str = Field(default="")
    audio_cue: str = Field(default="")
    narration: str = Field(default="")
    continuity_anchor: str = Field(default="")
    visual_anchor_ref: str = Field(default="")
    depends_on: list[str] = Field(default_factory=list)

    @field_validator("shot_id")
    @classmethod
    def validate_safe_shot_id(cls, value: str) -> str:
        if not SHOT_ID_RE.match(value):
            raise ValueError(
                f"Invalid shot_id {value!r}: only letters, digits, '_' and '-' are allowed (1-48)."
            )
        return value


class Storyboard(BaseModel):
    """Structured director plan consumed by generators, critics, and compilers."""

    project_name: str
    product_name: str
    aspect_ratio: AspectRatio = "16:9"
    fps: int = Field(default=30, ge=24, le=60)
    brand_bible: BrandBible
    shots: list[ShotSpec] = Field(min_length=1)

    @field_validator("shots")
    @classmethod
    def validate_unique_shot_ids(cls, shots: list[ShotSpec]) -> list[ShotSpec]:
        seen: set[str] = set()
        for shot in shots:
            if shot.shot_id in seen:
                raise ValueError(f"Duplicate shot_id in storyboard: {shot.shot_id!r}")
            seen.add(shot.shot_id)
        return shots

    @property
    def total_duration_seconds(self) -> float:
        return round(sum(s.duration_seconds for s in self.shots), 3)


class ClipAsset(BaseModel):
    """Metadata describing a generated or mocked clip artifact on disk."""

    shot_id: str
    attempt: int = Field(ge=1)
    file_path: str
    duration_seconds: float = Field(gt=0.0)
    provider: str
    prompt_used: str
    cost_usd: float = Field(default=0.0, ge=0.0)
    has_native_audio: bool = False
    is_synthetic_placeholder: bool = False


class CriticScore(BaseModel):
    """Structured multimodal QA judgment for a single clip attempt."""

    match: float = Field(ge=0.0, le=1.0)
    visual_quality: float = Field(ge=0.0, le=1.0)
    continuity: float = Field(ge=0.0, le=1.0)
    passed: bool
    feedback: str
    refined_prompt: str | None = None

    @property
    def overall_score(self) -> float:
        return round((self.match + self.visual_quality + self.continuity) / 3.0, 3)


class ShotAttempt(BaseModel):
    """One generate-and-critique iteration for a shot."""

    attempt: int = Field(ge=1)
    asset: ClipAsset
    critic: CriticScore
    critic_cost_usd: float = Field(default=0.0, ge=0.0)
    latency_ms: float = Field(default=0.0, ge=0.0)


class ShotExecution(BaseModel):
    """Full audit record for a single shot including selected best attempt."""

    shot: ShotSpec
    attempts: list[ShotAttempt] = Field(min_length=1)
    selected_attempt: int = Field(ge=1)
    passed_qc: bool
    flagged_for_review: bool = False
    review_note: str | None = None

    @property
    def selected(self) -> ShotAttempt:
        for item in self.attempts:
            if item.attempt == self.selected_attempt:
                return item
        return self.attempts[-1]

    @property
    def total_cost_usd(self) -> float:
        return round(sum(a.asset.cost_usd + a.critic_cost_usd for a in self.attempts), 6)


class RunReport(BaseModel):
    """Machine-readable run summary emitted at the end of every build."""

    project_name: str
    status: RunStatus
    director_provider: str
    clip_provider: str
    critic_provider: str
    total_shots: int
    passed_shots: int
    flagged_shots: int
    total_attempts: int
    total_cost_usd: float
    director_cost_usd: float
    duration_seconds: float
    elapsed_ms: float
    artifacts: dict[str, str] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)
    executions: list[ShotExecution] = Field(default_factory=list)
