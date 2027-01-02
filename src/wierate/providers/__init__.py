"""Provider protocols and factory helpers for Wierate."""

from wierate.providers.base import ClipProvider, CriticProvider, DirectorProvider
from wierate.providers.ffmpeg_motion import FFmpegMotionClipProvider
from wierate.providers.manim import ManimClipProvider
from wierate.providers.mock import MockClipProvider, MockCritic, MockDirector
from wierate.providers.remotion import RemotionClipProvider

__all__ = [
    "ClipProvider",
    "CriticProvider",
    "DirectorProvider",
    "FFmpegMotionClipProvider",
    "ManimClipProvider",
    "MockClipProvider",
    "MockCritic",
    "MockDirector",
    "RemotionClipProvider",
]
