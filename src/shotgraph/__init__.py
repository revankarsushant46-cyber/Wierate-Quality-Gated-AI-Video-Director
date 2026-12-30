"""ShotGraph: self-critiquing AI video director for developers."""

from shotgraph.config import BudgetGuardrails, Settings
from shotgraph.models import (
    BrandBible,
    ClipAsset,
    CriticScore,
    ProjectBrief,
    RunReport,
    ShotAttempt,
    ShotExecution,
    ShotSpec,
    Storyboard,
)
from shotgraph.pipeline import run_pipeline

__version__ = "0.1.0"

__all__ = [
    "BrandBible",
    "BudgetGuardrails",
    "ClipAsset",
    "CriticScore",
    "ProjectBrief",
    "RunReport",
    "Settings",
    "ShotAttempt",
    "ShotExecution",
    "ShotSpec",
    "Storyboard",
    "__version__",
    "run_pipeline",
]
