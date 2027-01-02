"""Optional Remotion (React/TypeScript) motion-graphics clip adapter."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

from wierate.models import BrandBible, ClipAsset, ShotSpec, resolution_for_aspect
from wierate.providers.base import ProviderConfigError
from wierate.resilience import ensure_within_directory

DEFAULT_REMOTION_TIMEOUT_SECONDS = 300.0


def find_npx() -> str | None:
    """Locate the `npx` binary on PATH."""
    return shutil.which("npx")


def find_node() -> str | None:
    """Locate the `node` binary on PATH."""
    return shutil.which("node")


def find_local_remotion_bin(project_dir: Path) -> Path | None:
    """Return the local `node_modules/.bin/remotion` executable if installed."""
    bin_dir = project_dir / "node_modules" / ".bin"
    for name in ("remotion.cmd", "remotion"):
        candidate = bin_dir / name
        if candidate.is_file():
            return candidate
    return None


def build_remotion_props(
    shot: ShotSpec,
    brand: BrandBible,
    *,
    fps: int = 30,
    aspect_ratio: str = "16:9",
) -> dict[str, Any]:
    """Serialize typed ShotSpec + BrandBible props for a Remotion composition."""
    width, height = resolution_for_aspect(aspect_ratio)  # type: ignore[arg-type]
    duration_in_frames = max(1, round(shot.duration_seconds * fps))
    return {
        "shotId": shot.shot_id,
        "order": shot.order,
        "title": shot.title,
        "narration": shot.narration,
        "visualPrompt": shot.visual_prompt,
        "shotSize": shot.shot_size,
        "cameraDirection": shot.camera_direction,
        "lightingMood": shot.lighting_mood,
        "transitionIn": shot.transition_in,
        "pacingNote": shot.pacing_note,
        "audioCue": shot.audio_cue,
        "continuityAnchor": shot.continuity_anchor,
        "visualAnchorRef": shot.visual_anchor_ref,
        "dependsOn": list(shot.depends_on),
        "durationSeconds": shot.duration_seconds,
        "durationInFrames": duration_in_frames,
        "fps": fps,
        "width": width,
        "height": height,
        "aspectRatio": aspect_ratio,
        "brand": {
            "primaryColor": brand.primary_color,
            "accentColor": brand.accent_color,
            "visualStyle": brand.visual_style,
            "tone": brand.tone,
            "audioDirection": brand.audio_direction,
        },
    }


def build_remotion_command(
    runner_bin: str,
    composition_id: str,
    props_path: Path,
    output_path: Path,
    *,
    is_local_bin: bool = False,
) -> list[str]:
    """Build a safe argument-list Remotion render command (`shell=False`, no auto-install).

    Never passes `npx --yes` so an unpinned npm package cannot be downloaded at runtime.
    """
    prefix = [runner_bin] if is_local_bin else [runner_bin, "--no-install", "remotion"]
    return [
        *prefix,
        "render",
        composition_id,
        str(output_path),
        f"--props={props_path}",
        "--codec=h264",
        "--pixel-format=yuv420p",
    ]


class RemotionClipProvider:
    """Renders React/TypeScript motion-graphics compositions via local Remotion CLI."""

    name = "remotion"

    def __init__(
        self,
        project_dir: str | Path | None = None,
        composition_id: str = "WierateShot",
        cost_per_clip_usd: float = 0.0,
        timeout_seconds: float = DEFAULT_REMOTION_TIMEOUT_SECONDS,
    ) -> None:
        raw_dir = project_dir if project_dir is not None else os.environ.get("WIERATE_REMOTION_DIR")
        self._project_dir = Path(raw_dir).expanduser() if raw_dir else None
        self._composition_id = composition_id
        self._cost_per_clip_usd = cost_per_clip_usd
        self._timeout_seconds = timeout_seconds

    def _validate_environment(self) -> tuple[str, bool, Path]:
        if self._project_dir is None or not self._project_dir.is_dir():
            npx_bin = find_npx()
            if npx_bin is None:
                raise ProviderConfigError(
                    "Node/npx is not installed on PATH. Install Node.js to use --clip remotion."
                )
            raise ProviderConfigError(
                "WIERATE_REMOTION_DIR is not set or does not exist. Point it to your "
                "Remotion project directory to use --clip remotion."
            )
        local_bin = find_local_remotion_bin(self._project_dir)
        if local_bin is not None:
            return str(local_bin), True, self._project_dir
        npx_bin = find_npx()
        if npx_bin is None:
            raise ProviderConfigError(
                "Node/npx is not installed on PATH and no local node_modules/.bin/remotion "
                "was found. Run `npm install` in WIERATE_REMOTION_DIR."
            )
        return npx_bin, False, self._project_dir

    def generate(
        self,
        shot: ShotSpec,
        brand: BrandBible,
        output_dir: Path,
        attempt: int,
        fps: int,
        aspect_ratio: str,
    ) -> ClipAsset:
        runner_bin, is_local_bin, project_dir = self._validate_environment()
        output_dir.mkdir(parents=True, exist_ok=True)
        props_path = ensure_within_directory(
            output_dir, output_dir / f"props_{shot.shot_id}_attempt_{attempt}.json"
        )
        clip_path = ensure_within_directory(
            output_dir, output_dir / f"{shot.shot_id}_attempt_{attempt}.mp4"
        )
        tmp_path = ensure_within_directory(output_dir, clip_path.with_suffix(".tmp.mp4"))

        props = build_remotion_props(shot, brand, fps=fps, aspect_ratio=aspect_ratio)
        props_path.write_text(json.dumps(props, indent=2), encoding="utf-8")

        cmd = build_remotion_command(
            runner_bin,
            self._composition_id,
            props_path,
            tmp_path,
            is_local_bin=is_local_bin,
        )
        try:
            result = subprocess.run(
                cmd,
                cwd=str(project_dir),
                capture_output=True,
                text=True,
                check=False,
                timeout=self._timeout_seconds,
            )
        except subprocess.TimeoutExpired as exc:
            if tmp_path.exists():
                tmp_path.unlink()
            raise RuntimeError(
                f"Remotion render timed out after {self._timeout_seconds:.0f}s for {shot.shot_id}."
            ) from exc
        if result.returncode != 0:
            if tmp_path.exists():
                tmp_path.unlink()
            err = result.stderr.strip()[-400:]
            raise RuntimeError(
                f"Remotion render failed for {shot.shot_id} (exit {result.returncode}): {err}"
            )
        tmp_path.replace(clip_path)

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
