"""Offline unit tests for pluggable motion-engine clip providers."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from wierate.models import BrandBible, ShotSpec
from wierate.providers.base import ProviderConfigError
from wierate.providers.ffmpeg_motion import (
    FFmpegMotionClipProvider,
    _escape_drawtext,
    _escape_drawtext_path,
    build_ffmpeg_motion_command,
)
from wierate.providers.manim import (
    ManimClipProvider,
    build_manim_command,
    generate_manim_script,
)
from wierate.providers.remotion import (
    RemotionClipProvider,
    build_remotion_command,
    build_remotion_props,
)


def _sample_brand() -> BrandBible:
    return BrandBible(
        primary_color="#0A0A0A",
        accent_color="#FACC15",
        visual_style="High-contrast dark studio kinetic typography",
        tone="Crisp, developer-first",
        audio_direction="Minimal synth pulse",
    )


def _sample_shot() -> ShotSpec:
    return ShotSpec(
        shot_id="shot_01",
        order=0,
        title="Ship Faster: 100% Local",
        duration_seconds=4.0,
        visual_prompt="Kinetic title reveal with yellow accent rail.",
        shot_size="ECU",
        camera_direction="Fast push-in macro",
        lighting_mood="Low-key rim light",
        transition_in="fade_black",
        pacing_note="Snap open",
        audio_cue="Sub hit",
        narration="Build quality-gated brand videos: zero cloud bills, 100% local.",
        continuity_anchor="Wierate yellow rail",
        visual_anchor_ref="hero_seed",
    )


def test_escape_drawtext_and_windows_font_path() -> None:
    escaped = _escape_drawtext("Speed: 100% 'fast', a;b\\c\nnext")
    assert r"\:" in escaped
    assert r"\%" in escaped
    assert r"\'" in escaped
    assert r"\," in escaped
    assert r"\;" in escaped
    assert "\n" not in escaped
    assert _escape_drawtext_path(r"C:\Windows\Fonts\segoeuib.ttf") == (
        r"C\:/Windows/Fonts/segoeuib.ttf"
    )


def test_build_ffmpeg_motion_command_with_and_without_fonts(tmp_path: Path) -> None:
    shot = _sample_shot()
    brand = _sample_brand()
    out = tmp_path / "out.mp4"

    cmd_with_font = build_ffmpeg_motion_command(
        "ffmpeg",
        shot,
        brand,
        out,
        fps=30,
        aspect_ratio="16:9",
        bold_font="C:/Windows/Fonts/segoeuib.ttf",
        regular_font="C:/Windows/Fonts/segoeui.ttf",
    )
    assert cmd_with_font[0] == "ffmpeg"
    assert "-hide_banner" in cmd_with_font
    assert "error" in cmd_with_font
    assert cmd_with_font[-1] == str(out)
    fc_idx = cmd_with_font.index("-filter_complex")
    graph = cmd_with_font[fc_idx + 1]
    assert "overlay=" in graph
    assert "drawtext=" in graph
    assert "[card_final]" in graph
    assert "sin(t" not in graph
    assert "0xFACC15" in " ".join(cmd_with_font)

    text_file = tmp_path / "title_0.txt"
    text_file.write_text("Bracket [test]: 100%", encoding="utf-8")
    cmd_textfile = build_ffmpeg_motion_command(
        "ffmpeg",
        shot,
        brand,
        out,
        fps=30,
        aspect_ratio="16:9",
        bold_font="C:/Windows/Fonts/segoeuib.ttf",
        text_files={"title_0": text_file},
    )
    graph_tf = cmd_textfile[cmd_textfile.index("-filter_complex") + 1]
    assert "textfile=" in graph_tf
    assert "reload=0" in graph_tf

    cmd_no_font = build_ffmpeg_motion_command(
        "ffmpeg",
        shot,
        brand,
        out,
        fps=30,
        aspect_ratio="9:16",
        bold_font=None,
    )
    graph_no_font = cmd_no_font[cmd_no_font.index("-filter_complex") + 1]
    assert "overlay=" in graph_no_font
    assert "drawtext=" not in graph_no_font


def test_ffmpeg_motion_provider_missing_binary(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr("wierate.providers.ffmpeg_motion.find_ffmpeg", lambda: None)
    provider = FFmpegMotionClipProvider()
    with pytest.raises(ProviderConfigError, match="FFmpeg"):
        provider.generate(_sample_shot(), _sample_brand(), tmp_path, 1, 30, "16:9")


def test_generate_manim_script_is_valid_python_and_injection_safe() -> None:
    shot = _sample_shot().model_copy(update={"title": "Hello \"'); import os; #"})
    script = generate_manim_script(shot, _sample_brand(), fps=30, aspect_ratio="16:9")
    tree = ast.parse(script)
    class_names = [node.name for node in tree.body if isinstance(node, ast.ClassDef)]
    assert "WierateShotScene" in class_names
    assert "PRIMARY_COLOR = '#0A0A0A'" in script
    assert "ACCENT_COLOR = '#FACC15'" in script

    cmd = build_manim_command(
        "manim",
        Path("scene.py"),
        Path("media"),
        "shot_01.tmp.mp4",
        fps=30,
        aspect_ratio="9:16",
    )
    assert cmd[0] == "manim"
    assert "1080,1920" in cmd
    assert "WierateShotScene" in cmd


def test_manim_provider_missing_binary(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr("wierate.providers.manim.find_manim", lambda: None)
    provider = ManimClipProvider()
    with pytest.raises(ProviderConfigError, match="Manim"):
        provider.generate(_sample_shot(), _sample_brand(), tmp_path, 1, 30, "16:9")


def test_remotion_props_command_and_guards(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    props = build_remotion_props(_sample_shot(), _sample_brand(), fps=30, aspect_ratio="1:1")
    assert props["shotId"] == "shot_01"
    assert props["durationInFrames"] == 120
    assert props["width"] == 1080
    assert props["height"] == 1080
    assert props["brand"]["accentColor"] == "#FACC15"

    cmd = build_remotion_command("npx", "WierateShot", tmp_path / "p.json", tmp_path / "o.mp4")
    assert cmd[:4] == ["npx", "--no-install", "remotion", "render"]
    assert "--yes" not in cmd
    assert f"--props={tmp_path / 'p.json'}" in cmd

    local_cmd = build_remotion_command(
        str(tmp_path / "node_modules/.bin/remotion"),
        "WierateShot",
        tmp_path / "p.json",
        tmp_path / "o.mp4",
        is_local_bin=True,
    )
    assert local_cmd[1] == "render"
    assert "--no-install" not in local_cmd

    monkeypatch.setattr("wierate.providers.remotion.find_npx", lambda: "npx")
    monkeypatch.delenv("WIERATE_REMOTION_DIR", raising=False)
    provider = RemotionClipProvider(project_dir=None)
    with pytest.raises(ProviderConfigError, match="WIERATE_REMOTION_DIR"):
        provider.generate(_sample_shot(), _sample_brand(), tmp_path, 1, 30, "16:9")
