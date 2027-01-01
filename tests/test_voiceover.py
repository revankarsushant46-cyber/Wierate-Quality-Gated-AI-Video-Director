"""Offline tests for voiceover providers, FFmpeg mux command, and pipeline wiring."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from wierate.compiler.ffmpeg import build_mux_voiceover_command
from wierate.models import ProjectBrief, ShotSpec
from wierate.pipeline import run_pipeline
from wierate.providers.base import ProviderConfigError
from wierate.providers.mock import MockClipProvider, MockCritic, MockDirector
from wierate.providers.voiceover import EdgeTTSVoiceoverProvider, MockVoiceoverProvider


def _sample_brief() -> ProjectBrief:
    return ProjectBrief.model_validate(
        {
            "project_name": "Voiceover Test",
            "product_name": "VoiceCLI",
            "tagline": "Now with real narration.",
            "aspect_ratio": "16:9",
            "fps": 30,
            "target_duration_seconds": 8,
            "brand_bible": {
                "primary_color": "#0F172A",
                "accent_color": "#22D3EE",
                "visual_style": "Clean dark UI",
                "tone": "Crisp",
                "audio_direction": "Synth pulse",
            },
            "key_beats": ["Hook: talk to your timeline", "CTA: ship faster"],
        }
    )


class VoiceoverTests(unittest.TestCase):
    def test_mock_voiceover_returns_none(self) -> None:
        shot = ShotSpec(
            shot_id="shot_01",
            order=0,
            title="Hook",
            duration_seconds=4.0,
            visual_prompt="Clean dark UI frame",
            narration="Hello world",
        )
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(MockVoiceoverProvider().synthesize(shot, Path(tmp)))

    def test_edge_tts_missing_dep_raises_clear_error(self) -> None:
        with (
            patch("wierate.providers.voiceover._edge_tts_installed", return_value=False),
            self.assertRaises(ProviderConfigError),
        ):
            EdgeTTSVoiceoverProvider()

    def test_edge_tts_writes_mp3_atomically_via_synthesizer(self) -> None:
        async def fake_synth(text: str, voice: str, out_path: Path) -> None:
            self.assertEqual(text, "Ship faster")
            self.assertEqual(voice, "en-US-AndrewNeural")
            out_path.write_bytes(b"ID3fake-mp3-bytes")

        shot = ShotSpec(
            shot_id="shot_01",
            order=0,
            title="Hook",
            duration_seconds=4.0,
            visual_prompt="Clean dark UI frame",
            narration="  Ship   faster ",
        )
        provider = EdgeTTSVoiceoverProvider(synthesizer=fake_synth)
        with tempfile.TemporaryDirectory() as tmp:
            dest = provider.synthesize(shot, Path(tmp))
            self.assertIsNotNone(dest)
            assert dest is not None
            self.assertEqual(dest.name, "shot_01.mp3")
            self.assertEqual(dest.read_bytes(), b"ID3fake-mp3-bytes")
            self.assertFalse(dest.with_suffix(".mp3.tmp").exists())

    def test_build_mux_voiceover_command_uses_adelay_and_copy(self) -> None:
        cmd = build_mux_voiceover_command(
            ffmpeg_bin="/usr/bin/ffmpeg",
            video_path=Path("preview.mp4"),
            audio_tracks=[(Path("a1.mp3"), 0.0), (Path("a2.mp3"), 4.0)],
            output_path=Path("out.mp4"),
        )
        self.assertEqual(cmd[0], "/usr/bin/ffmpeg")
        self.assertIn("copy", cmd)
        filter_str = cmd[cmd.index("-filter_complex") + 1]
        self.assertIn("adelay=0|0", filter_str)
        self.assertIn("adelay=4000|4000", filter_str)
        self.assertIn("amix=inputs=2", filter_str)

    def test_pipeline_synthesizes_voiceovers_and_records_audio_dir(self) -> None:
        async def fake_synth(text: str, voice: str, out_path: Path) -> None:
            out_path.write_bytes(b"ID3" + text.encode("utf-8"))

        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)
            report = run_pipeline(
                brief=_sample_brief(),
                output_dir=out_dir,
                director=MockDirector(),
                clip_provider=MockClipProvider(),
                critic=MockCritic(),
                render_mp4=False,
                voiceover_provider=EdgeTTSVoiceoverProvider(synthesizer=fake_synth),
            )
            self.assertIn("audio_dir", report.artifacts)
            self.assertTrue((out_dir / "audio" / "shot_01.mp3").is_file())
            self.assertTrue((out_dir / "audio" / "shot_02.mp3").is_file())
            events = [
                json.loads(line)["event"]
                for line in (out_dir / "trace.jsonl").read_text(encoding="utf-8").splitlines()
            ]
            self.assertEqual(events.count("voiceover_generated"), 2)
