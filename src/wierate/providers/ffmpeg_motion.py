"""Zero-extra-install FFmpeg animated motion-graphics clip provider."""

from __future__ import annotations

import subprocess
import textwrap
from pathlib import Path

from wierate.compiler.ffmpeg import find_ffmpeg
from wierate.models import BrandBible, ClipAsset, ShotSpec, resolution_for_aspect
from wierate.providers.base import ProviderConfigError
from wierate.resilience import ensure_within_directory

_BOLD_FONT_CANDIDATES: tuple[str, ...] = (
    "C:/Windows/Fonts/segoeuib.ttf",
    "C:/Windows/Fonts/arialbd.ttf",
    "C:/Windows/Fonts/calibrib.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "/System/Library/Fonts/Helvetica.ttc",
)

_REGULAR_FONT_CANDIDATES: tuple[str, ...] = (
    "C:/Windows/Fonts/segoeui.ttf",
    "C:/Windows/Fonts/arial.ttf",
    "C:/Windows/Fonts/calibri.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    "/System/Library/Fonts/Helvetica.ttc",
)

_MONO_FONT_CANDIDATES: tuple[str, ...] = (
    "C:/Windows/Fonts/consolab.ttf",
    "C:/Windows/Fonts/consola.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationMono-Bold.ttf",
    "/System/Library/Fonts/Menlo.ttc",
)


def _find_font_file(candidates: tuple[str, ...]) -> str | None:
    """Return the first existing font path from `candidates`, normalized with `/`."""
    for raw in candidates:
        path = Path(raw)
        if path.is_file():
            return path.as_posix()
    return None


def _escape_drawtext_path(font_path: str) -> str:
    """Escape a font path for FFmpeg `drawtext=fontfile=...` (handles Windows drive colons)."""
    return font_path.replace("\\", "/").replace(":", r"\:")


def _escape_drawtext(text: str) -> str:
    """Escape arbitrary text safely for FFmpeg `drawtext=text='...'`."""
    cleaned = text.replace("\r\n", " ").replace("\r", " ").replace("\n", " ").strip()
    return (
        cleaned.replace("\\", r"\\")
        .replace(":", r"\:")
        .replace("'", r"\'")
        .replace("%", r"\%")
        .replace(",", r"\,")
        .replace(";", r"\;")
    )


def _wrap_text(text: str, width: int, max_lines: int = 3) -> list[str]:
    """Wrap narration or title text to fit cleanly inside the motion card."""
    lines = textwrap.wrap(text.strip(), width=width)
    if len(lines) <= max_lines:
        return lines
    trimmed = lines[:max_lines]
    trimmed[-1] = trimmed[-1].rstrip(" .,;:") + "..."
    return trimmed


def _to_ffmpeg_hex(hex_color: str) -> str:
    """Convert `#RRGGBB` to FFmpeg `0xRRGGBB`."""
    return "0x" + hex_color.lstrip("#").upper()


def _build_text_filters(
    shot: ShotSpec,
    brand: BrandBible,
    width: int,
    height: int,
    *,
    bold_font: str | None,
    regular_font: str | None,
    mono_font: str | None,
) -> list[str]:
    """Build animated `drawtext` filters when a usable system font is available."""
    if bold_font is None:
        return []

    body_font = regular_font or bold_font
    badge_font = mono_font or bold_font
    bold_esc = _escape_drawtext_path(bold_font)
    body_esc = _escape_drawtext_path(body_font)
    badge_esc = _escape_drawtext_path(badge_font)

    accent = _to_ffmpeg_hex(brand.accent_color)
    scale = min(width, height) / 1080.0
    pad_x = round(width * 0.10)
    card_top = round(height * 0.24)
    text_x = pad_x + round(44 * scale)

    is_portrait = height > width
    title_size = round((62 if not is_portrait else 54) * scale)
    body_size = round((34 if not is_portrait else 30) * scale)
    badge_size = round(22 * scale)
    cue_size = round(20 * scale)

    badge_text = _escape_drawtext(
        f"{shot.shot_id.upper()}  |  {shot.shot_size or 'MS'}  |  {shot.transition_in or 'CUT'}"
    )
    title_lines = _wrap_text(shot.title, width=26 if is_portrait else 34, max_lines=2)
    narration_source = shot.narration.strip() or shot.camera_direction.strip()
    body_lines = _wrap_text(narration_source, width=32 if is_portrait else 48, max_lines=3)
    cue_text = _escape_drawtext(shot.camera_direction.strip() or shot.continuity_anchor.strip())

    filters: list[str] = [
        (
            f"drawtext=fontfile='{badge_esc}':text='{badge_text}':"
            f"fontcolor={accent}:fontsize={badge_size}:"
            f"x={text_x}:y={card_top + round(48 * scale)}:"
            "alpha='if(lt(t,0.08),0,if(lt(t,0.40),(t-0.08)/0.32,1))'"
        )
    ]

    title_y_base = card_top + round(108 * scale)
    title_line_gap = round(title_size * 1.18)
    for idx, line in enumerate(title_lines):
        escaped = _escape_drawtext(line)
        delay = 0.12 + idx * 0.08
        target_y = title_y_base + idx * title_line_gap
        slide = round(28 * scale)
        filters.append(
            f"drawtext=fontfile='{bold_esc}':text='{escaped}':"
            f"fontcolor=0xFFFFFF:fontsize={title_size}:"
            f"x={text_x}:y='{target_y}+{slide}*pow(1-min(1,max(0,(t-{delay:.2f})/0.45)),3)':"
            f"alpha='if(lt(t,{delay:.2f}),0,if(lt(t,{delay + 0.38:.2f}),"
            f"(t-{delay:.2f})/0.38,1))'"
        )

    body_y_base = title_y_base + len(title_lines) * title_line_gap + round(36 * scale)
    body_line_gap = round(body_size * 1.38)
    for idx, line in enumerate(body_lines):
        escaped = _escape_drawtext(line)
        delay = 0.30 + idx * 0.07
        target_y = body_y_base + idx * body_line_gap
        slide = round(18 * scale)
        filters.append(
            f"drawtext=fontfile='{body_esc}':text='{escaped}':"
            f"fontcolor=0xCBD5E1:fontsize={body_size}:"
            f"x={text_x}:y='{target_y}+{slide}*pow(1-min(1,max(0,(t-{delay:.2f})/0.42)),3)':"
            f"alpha='if(lt(t,{delay:.2f}),0,if(lt(t,{delay + 0.36:.2f}),"
            f"(t-{delay:.2f})/0.36,1))'"
        )

    if cue_text:
        filters.append(
            f"drawtext=fontfile='{badge_esc}':text='{cue_text}':"
            f"fontcolor=0xFFFFFF@0.55:fontsize={cue_size}:"
            f"x={text_x}:y={height - round(height * 0.14)}:"
            "alpha='if(lt(t,0.45),0,if(lt(t,0.85),(t-0.45)/0.40,1))'"
        )

    return filters


def build_ffmpeg_motion_command(
    ffmpeg_bin: str,
    shot: ShotSpec,
    brand: BrandBible,
    output_path: Path,
    *,
    fps: int = 30,
    aspect_ratio: str = "16:9",
    bold_font: str | None = None,
    regular_font: str | None = None,
    mono_font: str | None = None,
) -> list[str]:
    """Build a safe argument-list FFmpeg command rendering an animated brand motion card.

    Uses `color` sources + per-frame `overlay` expressions for reliable animation across
    FFmpeg 6–9, plus `drawtext` reveals when a system font is available.
    """
    width, height = resolution_for_aspect(aspect_ratio)  # type: ignore[arg-type]
    dur = max(0.5, float(shot.duration_seconds))
    primary = _to_ffmpeg_hex(brand.primary_color)
    accent = _to_ffmpeg_hex(brand.accent_color)

    card_w = round(width * 0.84)
    card_h = round(height * 0.56)
    card_x = round((width - card_w) / 2)
    card_y = round(height * 0.22)
    rail_w = max(6, round(width * 0.005))
    top_bar_h = max(4, round(height * 0.006))
    prog_h = max(6, round(height * 0.009))
    geo_w = round(width * 0.18)
    geo_h = round(height * 0.18)
    geo_y = round(height * 0.68)

    slide_sign = -1 if shot.order % 2 == 0 else 1
    slide_offset = round(width * 0.08) * slide_sign
    geo_start_x = round(width * 0.72) if shot.order % 2 == 0 else round(width * 0.66)
    geo_drift = round(width * 0.05) * (-slide_sign)

    # Ease-out cubic: 1 - (1 - clamp(t / T))^3
    card_ease = "(1-pow(1-min(1,t/0.55),3))"
    top_ease = "(1-pow(1-min(1,t/0.50),3))"
    rail_ease = "(1-pow(1-min(1,max(0,(t-0.08)/0.45)),3))"
    prog_frac = f"(min(1,t/{dur:.3f}))"

    # Build a layered motion compositor graph with zero external asset deps.
    filter_parts = [
        f"[0:v][2:v]overlay=x='{card_x}+{slide_offset}*(1-{card_ease})':y={card_y}[bg1]",
        f"[bg1][3:v]overlay=x='{geo_start_x}+{geo_drift}*(t/{dur:.3f})':"
        f"y='{geo_y}-18*sin(t*1.6)'[bg2]",
        f"[bg2][4:v]overlay=x='-w+w*{top_ease}':y=0[bg3]",
        f"[bg3][5:v]overlay=x={card_x}:y='{card_y}+{card_h}*(1-{rail_ease})':shortest=1[bg4]",
        f"[bg4][6:v]overlay=x='-w+w*{prog_frac}':y={height - prog_h}[bg5]",
    ]

    text_filters = _build_text_filters(
        shot,
        brand,
        width,
        height,
        bold_font=bold_font,
        regular_font=regular_font,
        mono_font=mono_font,
    )
    if text_filters:
        filter_parts.append(f"[bg5]{','.join(text_filters)},format=yuv420p[outv]")
    else:
        filter_parts.append("[bg5]format=yuv420p[outv]")

    return [
        ffmpeg_bin,
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-f",
        "lavfi",
        "-i",
        f"color=c={primary}:s={width}x{height}:r={fps}:d={dur:.3f}",
        "-f",
        "lavfi",
        "-i",
        f"anullsrc=channel_layout=stereo:sample_rate=48000:d={dur:.3f}",
        "-f",
        "lavfi",
        "-i",
        f"color=c=0xFFFFFF@0.06:s={card_w}x{card_h}:r={fps}:d={dur:.3f},format=rgba",
        "-f",
        "lavfi",
        "-i",
        f"color=c={accent}@0.12:s={geo_w}x{geo_h}:r={fps}:d={dur:.3f},format=rgba",
        "-f",
        "lavfi",
        "-i",
        f"color=c={accent}:s={width}x{top_bar_h}:r={fps}:d={dur:.3f}",
        "-f",
        "lavfi",
        "-i",
        f"color=c={accent}:s={rail_w}x{card_h}:r={fps}:d={dur:.3f}",
        "-f",
        "lavfi",
        "-i",
        f"color=c={accent}:s={width}x{prog_h}:r={fps}:d={dur:.3f}",
        "-filter_complex",
        ";".join(filter_parts),
        "-map",
        "[outv]",
        "-map",
        "1:a",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-shortest",
        str(output_path),
    ]


class FFmpegMotionClipProvider:
    """Renders animated motion-graphics brand cards directly with FFmpeg ($0.00, local)."""

    name = "ffmpeg_motion"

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
        ffmpeg_bin = find_ffmpeg()
        if ffmpeg_bin is None:
            raise ProviderConfigError(
                "FFmpeg is not installed on PATH. Install FFmpeg to use --clip ffmpeg_motion."
            )

        output_dir.mkdir(parents=True, exist_ok=True)
        clip_path = ensure_within_directory(
            output_dir, output_dir / f"{shot.shot_id}_attempt_{attempt}.mp4"
        )
        tmp_path = ensure_within_directory(output_dir, clip_path.with_suffix(".tmp.mp4"))

        bold_font = _find_font_file(_BOLD_FONT_CANDIDATES)
        regular_font = _find_font_file(_REGULAR_FONT_CANDIDATES)
        mono_font = _find_font_file(_MONO_FONT_CANDIDATES)

        cmd = build_ffmpeg_motion_command(
            ffmpeg_bin,
            shot,
            brand,
            tmp_path,
            fps=fps,
            aspect_ratio=aspect_ratio,
            bold_font=bold_font,
            regular_font=regular_font,
            mono_font=mono_font,
        )
        result = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if result.returncode != 0:
            if tmp_path.exists():
                tmp_path.unlink()
            err = result.stderr.strip()[-400:]
            raise RuntimeError(
                f"FFmpeg motion render failed for {shot.shot_id} (exit {result.returncode}): {err}"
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
            has_native_audio=True,
            is_synthetic_placeholder=False,
        )
