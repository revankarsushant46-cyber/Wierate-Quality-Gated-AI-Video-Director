"""Tests for safe direct FFmpeg command construction and graceful fallback."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from shotgraph.compiler.ffmpeg import build_concat_command, render_preview


class FfmpegTests(unittest.TestCase):
    def test_build_concat_command_uses_argument_list(self) -> None:
        cmd = build_concat_command(
            ffmpeg_bin="/usr/bin/ffmpeg",
            clip_paths=[Path("a.mp4"), Path("b.mp4")],
            output_path=Path("out.mp4"),
            fps=30,
            aspect_ratio="9:16",
        )
        self.assertEqual(cmd[0], "/usr/bin/ffmpeg")
        self.assertIn("-filter_complex", cmd)
        self.assertTrue(any("1080:1920" in arg for arg in cmd))
        self.assertEqual(cmd[-1], "out.mp4")

    def test_render_preview_warns_when_ffmpeg_missing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            clip = Path(tmp) / "shot_01.mp4"
            clip.write_bytes(b"fake")
            with patch("shotgraph.compiler.ffmpeg.find_ffmpeg", return_value=None):
                rendered, warning = render_preview([clip], Path(tmp) / "preview.mp4")
            self.assertIsNone(rendered)
            self.assertIsNotNone(warning)
            assert warning is not None
            self.assertIn("FFmpeg is not installed", warning)

    def test_render_preview_skips_placeholder_descriptors(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            clip = Path(tmp) / "shot_01.mp4.placeholder.json"
            clip.write_text("{}", encoding="utf-8")
            with patch("shotgraph.compiler.ffmpeg.find_ffmpeg", return_value="ffmpeg"):
                rendered, warning = render_preview([clip], Path(tmp) / "preview.mp4")
            self.assertIsNone(rendered)
            self.assertIsNotNone(warning)
            assert warning is not None
            self.assertIn("placeholder", warning)
