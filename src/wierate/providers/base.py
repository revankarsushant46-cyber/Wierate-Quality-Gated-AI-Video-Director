"""Protocol contracts for pluggable Director, Clip, and Critic providers."""

from __future__ import annotations

from pathlib import Path
from typing import Protocol

from wierate.models import BrandBible, ClipAsset, CriticScore, ProjectBrief, ShotSpec, Storyboard


class ProviderConfigError(RuntimeError):
    """Raised when an opt-in provider is selected without required deps or env vars."""


class DirectorProvider(Protocol):
    """Plans a typed continuity Storyboard from a ProjectBrief."""

    name: str

    def plan(self, brief: ProjectBrief) -> tuple[Storyboard, float]:
        """Return `(storyboard, estimated_cost_usd)`."""
        ...


class ClipProvider(Protocol):
    """Generates or fetches a single shot clip artifact."""

    name: str

    def generate(
        self,
        shot: ShotSpec,
        brand: BrandBible,
        output_dir: Path,
        attempt: int,
        fps: int,
        aspect_ratio: str,
    ) -> ClipAsset:
        """Create a clip file under `output_dir` and return its metadata."""
        ...


class CriticProvider(Protocol):
    """Evaluates a generated clip against its ShotSpec and BrandBible."""

    name: str

    def evaluate(
        self,
        shot: ShotSpec,
        brand: BrandBible,
        asset: ClipAsset,
        attempt: int,
        min_pass_score: float,
    ) -> tuple[CriticScore, float]:
        """Return `(score, estimated_cost_usd)`."""
        ...


class VoiceoverProvider(Protocol):
    """Synthesizes optional spoken narration for a single shot."""

    name: str

    def synthesize(self, shot: ShotSpec, output_dir: Path) -> Path | None:
        """Create an audio file under `output_dir`, or return `None` if skipped."""
        ...
