"""Optional Manim motion-graphics adapter (code-driven vector & kinetic animation)."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from wierate.models import BrandBible, ClipAsset, ShotSpec, resolution_for_aspect
from wierate.providers.base import ProviderConfigError
from wierate.resilience import ensure_within_directory

DEFAULT_MANIM_TIMEOUT_SECONDS = 300.0


def find_manim() -> str | None:
    """Locate the `manim` CLI binary on PATH."""
    return shutil.which("manim")


def generate_manim_script(
    shot: ShotSpec,
    brand: BrandBible,
    *,
    fps: int = 30,
    aspect_ratio: str = "16:9",
) -> str:
    """Generate a self-contained Manim scene Python module for a single shot.

    Uses `repr()` for every dynamic field so arbitrary brief text cannot inject code.
    """
    width, height = resolution_for_aspect(aspect_ratio)  # type: ignore[arg-type]
    dur = max(1.0, float(shot.duration_seconds))
    badge = f"{shot.shot_id.upper()} | {shot.shot_size or 'MS'} | {shot.transition_in or 'CUT'}"
    subtitle = shot.narration.strip() or shot.camera_direction.strip()
    anchor = shot.continuity_anchor.strip()

    return (
        '"""Auto-generated Wierate Manim scene."""\n\n'
        "from manim import (\n"
        "    DOWN,\n"
        "    LEFT,\n"
        "    RIGHT,\n"
        "    UP,\n"
        "    Create,\n"
        "    FadeIn,\n"
        "    Line,\n"
        "    Rectangle,\n"
        "    RoundedRectangle,\n"
        "    Scene,\n"
        "    Text,\n"
        "    VGroup,\n"
        "    linear,\n"
        "    smooth,\n"
        ")\n\n"
        f"DURATION = {dur:.3f}\n"
        f"TARGET_WIDTH = {width}\n"
        f"TARGET_HEIGHT = {height}\n"
        f"TARGET_FPS = {fps}\n"
        f"PRIMARY_COLOR = {brand.primary_color!r}\n"
        f"ACCENT_COLOR = {brand.accent_color!r}\n"
        f"BADGE_TEXT = {badge!r}\n"
        f"TITLE_TEXT = {shot.title!r}\n"
        f"BODY_TEXT = {subtitle!r}\n"
        f"ANCHOR_TEXT = {anchor!r}\n\n\n"
        "class WierateShotScene(Scene):\n"
        '    """Brand-consistent kinetic card rendered by Manim."""\n\n'
        "    def construct(self) -> None:\n"
        "        self.camera.background_color = PRIMARY_COLOR\n"
        "        card = RoundedRectangle(\n"
        "            width=11.0, height=5.2, corner_radius=0.18,\n"
        "            fill_color='#FFFFFF', fill_opacity=0.06,\n"
        "            stroke_color=ACCENT_COLOR, stroke_opacity=0.35, stroke_width=2,\n"
        "        )\n"
        "        rail = Rectangle(\n"
        "            width=0.10, height=4.4,\n"
        "            fill_color=ACCENT_COLOR, fill_opacity=1.0, stroke_width=0,\n"
        "        ).align_to(card, LEFT).shift(RIGHT * 0.28)\n"
        "        badge = Text(BADGE_TEXT, font_size=22, color=ACCENT_COLOR)\n"
        "        title = Text(TITLE_TEXT, font_size=44, color='#FFFFFF', weight='BOLD')\n"
        "        body = Text(BODY_TEXT[:120], font_size=24, color='#CBD5E1')\n"
        "        group = VGroup(badge, title, body).arrange(DOWN, aligned_edge=LEFT, buff=0.35)\n"
        "        group.next_to(rail, RIGHT, buff=0.55)\n"
        "        if ANCHOR_TEXT:\n"
        "            cue = Text(ANCHOR_TEXT[:72], font_size=18, color='#94A3B8')\n"
        "            cue.next_to(card, DOWN, buff=0.25).align_to(card, LEFT)\n"
        "        else:\n"
        "            cue = None\n"
        "        bar_start = card.get_bottom() + DOWN * 0.55 + LEFT * 5.5\n"
        "        bar_end = card.get_bottom() + DOWN * 0.55 + RIGHT * 5.5\n"
        "        progress = Line(bar_start, bar_end, color=ACCENT_COLOR, stroke_width=6)\n"
        "        self.play(FadeIn(card, scale=0.96), Create(rail), run_time=0.55)\n"
        "        self.play(FadeIn(group, shift=UP * 0.25), run_time=0.55)\n"
        "        if cue is not None:\n"
        "            self.play(FadeIn(cue), run_time=0.25)\n"
        "        hold = max(0.4, DURATION - (1.35 if cue is not None else 1.10))\n"
        "        self.play(Create(progress), run_time=hold, rate_func=linear)\n"
        "        self.wait(0.05)\n"
        "        _ = smooth\n"
    )


def build_manim_command(
    manim_bin: str,
    script_path: Path,
    media_dir: Path,
    output_name: str,
    *,
    fps: int = 30,
    aspect_ratio: str = "16:9",
) -> list[str]:
    """Build a safe argument-list `manim render` invocation (`shell=False`)."""
    width, height = resolution_for_aspect(aspect_ratio)  # type: ignore[arg-type]
    return [
        manim_bin,
        "render",
        "--disable_caching",
        "--media_dir",
        str(media_dir),
        "-r",
        f"{width},{height}",
        "--fps",
        str(fps),
        "-o",
        output_name,
        str(script_path),
        "WierateShotScene",
    ]


class ManimClipProvider:
    """Renders vector motion-graphics clips via an opt-in local `manim` installation."""

    name = "manim"

    def __init__(
        self,
        cost_per_clip_usd: float = 0.0,
        timeout_seconds: float = DEFAULT_MANIM_TIMEOUT_SECONDS,
    ) -> None:
        self._cost_per_clip_usd = cost_per_clip_usd
        self._timeout_seconds = timeout_seconds

    def generate(
        self,
        shot: ShotSpec,
        brand: BrandBible,
        output_dir: Path,
        attempt: int,
        fps: int,
        aspect_ratio: str,
    ) -> ClipAsset:
        manim_bin = find_manim()
        if manim_bin is None:
            raise ProviderConfigError(
                "Manim is not installed on PATH. Install it (pip install manim) to use "
                "--clip manim, or use --clip ffmpeg_motion for zero-install motion graphics."
            )

        output_dir.mkdir(parents=True, exist_ok=True)
        script_path = ensure_within_directory(
            output_dir, output_dir / f"scene_{shot.shot_id}_attempt_{attempt}.py"
        )
        media_dir = ensure_within_directory(output_dir, output_dir / "_manim_media")
        clip_path = ensure_within_directory(
            output_dir, output_dir / f"{shot.shot_id}_attempt_{attempt}.mp4"
        )
        tmp_name = f"{shot.shot_id}_attempt_{attempt}.tmp.mp4"
        script_path.write_text(
            generate_manim_script(shot, brand, fps=fps, aspect_ratio=aspect_ratio),
            encoding="utf-8",
        )

        cmd = build_manim_command(
            manim_bin,
            script_path,
            media_dir,
            tmp_name,
            fps=fps,
            aspect_ratio=aspect_ratio,
        )
        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                check=False,
                timeout=self._timeout_seconds,
            )
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError(
                f"Manim render timed out after {self._timeout_seconds:.0f}s for {shot.shot_id}."
            ) from exc
        if result.returncode != 0:
            err = result.stderr.strip()[-400:]
            raise RuntimeError(
                f"Manim render failed for {shot.shot_id} (exit {result.returncode}): {err}"
            )

        matches = sorted(media_dir.rglob(tmp_name))
        if not matches:
            raise RuntimeError(f"Manim succeeded but did not produce {tmp_name} under {media_dir}.")
        matches[-1].replace(clip_path)

        return ClipAsset(
            shot_id=shot.shot_id,
            attempt=attempt,
            file_path=str(clip_path),
            duration_seconds=shot.duration_seconds,
            provider=self.name,
            prompt_used=shot.visual_prompt,
            cost_usd=self._cost_per_clip_usd,
            has_native_audio=False,
            is_synthetic_placeholder=False,
        )
