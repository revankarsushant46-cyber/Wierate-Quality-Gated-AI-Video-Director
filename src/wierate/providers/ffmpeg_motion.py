"""Zero-extra-install FFmpeg animated motion-graphics clip provider."""

from __future__ import annotations

import subprocess
import tempfile
import textwrap
from pathlib import Path

from wierate.compiler.ffmpeg import find_ffmpeg
from wierate.models import BrandBible, ClipAsset, ShotSpec, resolution_for_aspect
from wierate.providers.base import ProviderConfigError
from wierate.resilience import ensure_within_directory

DEFAULT_FFMPEG_MOTION_TIMEOUT_SECONDS = 120.0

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
    """Escape a file path for FFmpeg `drawtext` options (handles Windows drive colons)."""
    return font_path.replace("\\", "/").replace(":", r"\:").replace("'", r"\'")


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


def _text_source_arg(key: str, text: str, text_files: dict[str, Path] | None) -> str:
    """Prefer `textfile=` (immune to filtergraph escaping issues), else escaped `text=`."""
    if text_files is not None and key in text_files:
        escaped_path = _escape_drawtext_path(text_files[key].as_posix())
        return f"textfile='{escaped_path}':reload=0"
    return f"text='{_escape_drawtext(text)}'"


def _prepare_text_spec(shot: ShotSpec, *, is_portrait: bool) -> dict[str, str]:
    """Collect badge, wrapped title lines, body lines, and footer cue text."""
    spec: dict[str, str] = {
        "badge": (
            f"{shot.shot_id.upper()}  |  {shot.shot_size or 'MS'}  |  {shot.transition_in or 'CUT'}"
        ),
    }
    title_lines = _wrap_text(shot.title, width=26 if is_portrait else 34, max_lines=2)
    for idx, line in enumerate(title_lines):
        spec[f"title_{idx}"] = line

    narration_source = shot.narration.strip() or shot.camera_direction.strip()
    body_lines = _wrap_text(narration_source, width=32 if is_portrait else 48, max_lines=3)
    for idx, line in enumerate(body_lines):
        spec[f"body_{idx}"] = line

    cue = shot.camera_direction.strip() or shot.continuity_anchor.strip()
    if cue:
        spec["cue"] = cue
    return spec


def _write_text_files(text_spec: dict[str, str], temp_dir: Path) -> dict[str, Path]:
    """Write each text layer to its own UTF-8 file so FFmpeg avoids filter escaping."""
    written: dict[str, Path] = {}
    for key, value in text_spec.items():
        path = temp_dir / f"{key}.txt"
        path.write_text(value.replace("\r\n", " ").replace("\r", " ").strip(), encoding="utf-8")
        written[key] = path
    return written


def _build_text_filters(
    shot: ShotSpec,
    brand: BrandBible,
    width: int,
    height: int,
    *,
    bold_font: str | None,
    regular_font: str | None,
    mono_font: str | None,
    text_files: dict[str, Path] | None = None,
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
    card_w = round(width * 0.84)
    card_x = round((width - card_w) / 2)
    card_y = round(height * 0.22)
    text_x = card_x + round(56 * scale)

    is_portrait = height > width
    text_spec = _prepare_text_spec(shot, is_portrait=is_portrait)
    title_keys = sorted(k for k in text_spec if k.startswith("title_"))
    body_keys = sorted(k for k in text_spec if k.startswith("body_"))

    title_size = round((62 if not is_portrait else 54) * scale)
    body_size = round((34 if not is_portrait else 30) * scale)
    badge_size = round(21 * scale)
    cue_size = round(20 * scale)

    badge_src = _text_source_arg("badge", text_spec["badge"], text_files)
    filters: list[str] = [
        (
            f"drawtext=fontfile='{badge_esc}':{badge_src}:"
            f"fontcolor={accent}:fontsize={badge_size}:"
            f"x={text_x}:y={card_y + round(52 * scale)}:"
            "alpha='if(lt(t,0.10),0,if(lt(t,0.42),(t-0.10)/0.32,1))'"
        )
    ]

    title_y_base = card_y + round(128 * scale)
    title_line_gap = round(title_size * 1.18)
    for idx, key in enumerate(title_keys):
        src = _text_source_arg(key, text_spec[key], text_files)
        delay = 0.14 + idx * 0.08
        target_y = title_y_base + idx * title_line_gap
        slide = round(26 * scale)
        filters.append(
            f"drawtext=fontfile='{bold_esc}':{src}:"
            f"fontcolor=0xFFFFFF:fontsize={title_size}:"
            f"x={text_x}:y='{target_y}+{slide}*pow(1-min(1,max(0,(t-{delay:.2f})/0.45)),3)':"
            f"alpha='if(lt(t,{delay:.2f}),0,if(lt(t,{delay + 0.36:.2f}),"
            f"(t-{delay:.2f})/0.36,1))'"
        )

    body_y_base = title_y_base + len(title_keys) * title_line_gap + round(34 * scale)
    body_line_gap = round(body_size * 1.38)
    for idx, key in enumerate(body_keys):
        src = _text_source_arg(key, text_spec[key], text_files)
        delay = 0.30 + idx * 0.07
        target_y = body_y_base + idx * body_line_gap
        slide = round(16 * scale)
        filters.append(
            f"drawtext=fontfile='{body_esc}':{src}:"
            f"fontcolor=0xCBD5E1:fontsize={body_size}:"
            f"x={text_x}:y='{target_y}+{slide}*pow(1-min(1,max(0,(t-{delay:.2f})/0.40)),3)':"
            f"alpha='if(lt(t,{delay:.2f}),0,if(lt(t,{delay + 0.34:.2f}),"
            f"(t-{delay:.2f})/0.34,1))'"
        )

    if "cue" in text_spec:
        cue_src = _text_source_arg("cue", text_spec["cue"], text_files)
        filters.append(
            f"drawtext=fontfile='{badge_esc}':{cue_src}:"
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
    text_files: dict[str, Path] | None = None,
) -> list[str]:
    """Build a safe argument-list FFmpeg command rendering a polished brand motion card.

    Composites the left accent rail, divider hairline, and top-right corner bracket
    *inside* the card surface so every element is cleanly clipped to card bounds.
    """
    width, height = resolution_for_aspect(aspect_ratio)  # type: ignore[arg-type]
    dur = max(0.5, float(shot.duration_seconds))
    primary = _to_ffmpeg_hex(brand.primary_color)
    accent = _to_ffmpeg_hex(brand.accent_color)
    scale = min(width, height) / 1080.0

    card_w = round(width * 0.84)
    card_h = round(height * 0.56)
    card_x = round((width - card_w) / 2)
    card_y = round(height * 0.22)
    rail_w = max(6, round(width * 0.005))
    top_bar_h = max(4, round(height * 0.006))
    prog_h = max(6, round(height * 0.009))

    divider_w = round(card_w - 112 * scale)
    divider_x = round(56 * scale)
    divider_y = round(100 * scale)
    tick_len = round(36 * scale)
    tick_thick = max(2, round(3 * scale))

    slide_sign = -1 if shot.order % 2 == 0 else 1
    slide_offset = round(width * 0.06) * slide_sign

    # Ease-out cubic: 1 - (1 - clamp(t / T))^3
    card_ease = "(1-pow(1-min(1,t/0.52),3))"
    top_ease = "(1-pow(1-min(1,t/0.48),3))"
    rail_ease = "(1-pow(1-min(1,max(0,(t-0.06)/0.45)),3))"
    divider_ease = "(1-pow(1-min(1,max(0,(t-0.16)/0.48)),3))"
    prog_frac = f"(min(1,t/{dur:.3f}))"

    # Composite rail, divider hairline, and corner bracket INSIDE the card surface
    # so nothing ever protrudes past the card boundary during entry animations.
    filter_parts = [
        f"[2:v][3:v]overlay=x=0:y='{card_h}*(1-{rail_ease})'[card1]",
        f"[card1][4:v]overlay=x='-{divider_w}+{divider_w}*{divider_ease}+{divider_x}':"
        f"y={divider_y}[card2]",
        f"[card2][5:v]overlay=x={card_w - tick_len}:y=0[card3]",
        f"[card3][6:v]overlay=x={card_w - tick_thick}:y=0[card_final]",
        f"[0:v][card_final]overlay=x='{card_x}+{slide_offset}*(1-{card_ease})':y={card_y}[bg1]",
        f"[bg1][7:v]overlay=x='-w+w*{top_ease}':y=0[bg2]",
        f"[bg2][8:v]overlay=x='-w+w*{prog_frac}':y={height - prog_h}[bg3]",
    ]

    text_filters = _build_text_filters(
        shot,
        brand,
        width,
        height,
        bold_font=bold_font,
        regular_font=regular_font,
        mono_font=mono_font,
        text_files=text_files,
    )
    if text_filters:
        filter_parts.append(f"[bg3]{','.join(text_filters)},format=yuv420p[outv]")
    else:
        filter_parts.append("[bg3]format=yuv420p[outv]")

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
        f"color=c=0xFFFFFF@0.055:s={card_w}x{card_h}:r={fps}:d={dur:.3f},format=rgba",
        "-f",
        "lavfi",
        "-i",
        f"color=c={accent}:s={rail_w}x{card_h}:r={fps}:d={dur:.3f}",
        "-f",
        "lavfi",
        "-i",
        f"color=c=0xFFFFFF@0.14:s={divider_w}x2:r={fps}:d={dur:.3f},format=rgba",
        "-f",
        "lavfi",
        "-i",
        f"color=c={accent}@0.80:s={tick_len}x{tick_thick}:r={fps}:d={dur:.3f},format=rgba",
        "-f",
        "lavfi",
        "-i",
        f"color=c={accent}@0.80:s={tick_thick}x{tick_len}:r={fps}:d={dur:.3f},format=rgba",
        "-f",
        "lavfi",
        "-i",
        f"color=c={accent}:s={width}x{top_bar_h}:r={fps}:d={dur:.3f}",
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

    def __init__(
        self,
        cost_per_clip_usd: float = 0.0,
        timeout_seconds: float = DEFAULT_FFMPEG_MOTION_TIMEOUT_SECONDS,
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
        width, height = resolution_for_aspect(aspect_ratio)  # type: ignore[arg-type]

        with tempfile.TemporaryDirectory(prefix="wierate_text_") as tmp_text_dir:
            text_files: dict[str, Path] | None = None
            if bold_font is not None:
                text_spec = _prepare_text_spec(shot, is_portrait=height > width)
                text_files = _write_text_files(text_spec, Path(tmp_text_dir))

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
                text_files=text_files,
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
                if tmp_path.exists():
                    tmp_path.unlink()
                raise RuntimeError(
                    f"FFmpeg motion render timed out after {self._timeout_seconds:.0f}s "
                    f"for {shot.shot_id}."
                ) from exc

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
