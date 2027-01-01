"""Security, adaptive streaming, rate-limit, self-review, and resume tests."""

from __future__ import annotations

import io
import json
import tempfile
import unittest
import urllib.request
from contextlib import redirect_stderr
from pathlib import Path
from types import SimpleNamespace

from pydantic import ValidationError

from wierate.cli import main
from wierate.models import ProjectBrief, ShotSpec
from wierate.pipeline import run_pipeline
from wierate.planner_review import review_storyboard
from wierate.providers.base import ProviderConfigError
from wierate.providers.gemini import GeminiDirector
from wierate.providers.mock import MockClipProvider, MockCritic, MockDirector
from wierate.resilience import (
    ABSOLUTE_MAX_DOWNLOAD_BYTES,
    MIN_DYNAMIC_CAP_BYTES,
    DownloadLimitError,
    RateLimitPacer,
    SafeRedirectHandler,
    UnsafeRedirectError,
    call_with_backoff,
    compute_dynamic_download_cap,
    ensure_within_directory,
    stream_download_to_file,
)


class _ChunkedResponse:
    """Fake streaming HTTP response tracking requested AIMD chunk sizes."""

    def __init__(self, total_bytes: int, headers: dict[str, str] | None = None) -> None:
        self._remaining = total_bytes
        self.headers = headers or {}
        self.read_sizes: list[int] = []

    def read(self, size: int = -1) -> bytes:
        self.read_sizes.append(size)
        if self._remaining <= 0:
            return b""
        take = self._remaining if size < 0 else min(size, self._remaining)
        self._remaining -= take
        return b"x" * take


class _FakeClock:
    def __init__(self, step: float) -> None:
        self._t = 0.0
        self._step = step

    def __call__(self) -> float:
        val = self._t
        self._t += self._step
        return val


def _sample_brief() -> ProjectBrief:
    return ProjectBrief.model_validate(
        {
            "project_name": "Hardening Test",
            "product_name": "SafeCLI",
            "tagline": "Fast and secure.",
            "aspect_ratio": "16:9",
            "fps": 30,
            "target_duration_seconds": 8,
            "brand_bible": {
                "primary_color": "#0F172A",
                "accent_color": "#22D3EE",
                "visual_style": "Clean geometric motion",
                "tone": "Minimal",
                "audio_direction": "Synth pulse",
            },
            "key_beats": ["Hook: fast setup", "CTA: install now"],
        }
    )


class ResilienceAndSecurityTests(unittest.TestCase):
    def test_shot_id_rejects_path_traversal(self) -> None:
        with self.assertRaises(ValidationError):
            ShotSpec(
                shot_id="../../evil",
                order=0,
                title="Bad",
                duration_seconds=2.0,
                visual_prompt="Valid prompt text",
            )
        ok = ShotSpec(
            shot_id="shot_01-hero",
            order=0,
            title="Good",
            duration_seconds=2.0,
            visual_prompt="Valid prompt text",
        )
        self.assertEqual(ok.shot_id, "shot_01-hero")

    def test_ensure_within_directory_blocks_escape(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "clips"
            base.mkdir()
            safe = ensure_within_directory(base, base / "shot_01.mp4")
            self.assertEqual(safe.parent, base.resolve())
            with self.assertRaises(ValueError):
                ensure_within_directory(base, base / ".." / "escape.mp4")

    def test_dynamic_cap_scales_and_clamps(self) -> None:
        tiny = compute_dynamic_download_cap(1.0, 640, 360, 24)
        hd_short = compute_dynamic_download_cap(4.0, 1920, 1080, 30)
        hd_long = compute_dynamic_download_cap(20.0, 1920, 1080, 60)
        huge = compute_dynamic_download_cap(30.0, 3840, 2160, 60)

        self.assertGreaterEqual(tiny, MIN_DYNAMIC_CAP_BYTES)
        self.assertGreater(hd_long, hd_short)
        self.assertLessEqual(huge, ABSOLUTE_MAX_DOWNLOAD_BYTES)

    def test_adaptive_stream_doubles_chunks_on_fast_reads(self) -> None:
        resp = _ChunkedResponse(total_bytes=512 * 1024)
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "clip.mp4"
            written = stream_download_to_file(
                resp,
                dest,
                max_bytes=1024 * 1024,
                clock=_FakeClock(step=0.001),
            )
            self.assertEqual(written, 512 * 1024)
            self.assertEqual(dest.stat().st_size, 512 * 1024)
            self.assertGreater(resp.read_sizes[1], resp.read_sizes[0])

    def test_stream_rejects_declared_and_undeclared_oversize_and_cleans_tmp(self) -> None:
        declared = _ChunkedResponse(total_bytes=100, headers={"Content-Length": "999999"})
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "big.mp4"
            with self.assertRaises(DownloadLimitError):
                stream_download_to_file(declared, dest, max_bytes=1024)
            self.assertFalse(dest.exists())

            undeclared = _ChunkedResponse(total_bytes=200 * 1024)
            with self.assertRaises(DownloadLimitError):
                stream_download_to_file(undeclared, dest, max_bytes=100 * 1024)
            self.assertFalse(dest.exists())
            self.assertFalse(dest.with_suffix(".mp4.tmp").exists())

    def test_safe_redirect_strips_auth_cross_origin_and_blocks_file_scheme(self) -> None:
        handler = SafeRedirectHandler()
        req = urllib.request.Request(
            "https://worker.example.com/jobs/1/result",
            headers={"Authorization": "Bearer top-secret"},
        )
        redirected = handler.redirect_request(
            req,
            io.BytesIO(),
            302,
            "Found",
            {},
            "https://evil.example.org/steal",
        )
        assert redirected is not None
        self.assertNotIn("Authorization", redirected.headers)
        self.assertNotIn("Authorization", redirected.unredirected_hdrs)

        same_origin = handler.redirect_request(
            req,
            io.BytesIO(),
            302,
            "Found",
            {},
            "https://worker.example.com/jobs/1/final",
        )
        assert same_origin is not None
        self.assertIn("Authorization", same_origin.headers)

        with self.assertRaises(UnsafeRedirectError):
            handler.redirect_request(req, io.BytesIO(), 302, "Found", {}, "file:///etc/passwd")

    def test_pacer_and_backoff_handle_429(self) -> None:
        now = [100.0]
        sleeps: list[float] = []

        def fake_clock() -> float:
            return now[0]

        def fake_sleep(seconds: float) -> None:
            sleeps.append(seconds)
            now[0] += seconds

        pacer = RateLimitPacer(rpm=6.0, clock=fake_clock, sleep_fn=fake_sleep)
        self.assertEqual(pacer.wait(), 0.0)
        now[0] += 3.0
        self.assertAlmostEqual(pacer.wait(), 7.0)

        attempts = [0]

        def flaky() -> str:
            attempts[0] += 1
            if attempts[0] < 3:
                raise RuntimeError("429 RESOURCE_EXHAUSTED")
            return "ok"

        backoff_sleeps: list[float] = []
        result = call_with_backoff(
            flaky, max_retries=3, base_delay_seconds=0.5, sleep_fn=backoff_sleeps.append
        )
        self.assertEqual(result, "ok")
        self.assertEqual(backoff_sleeps, [0.5, 1.0])

    def test_gemini_director_rejects_malformed_json(self) -> None:
        bad_models = SimpleNamespace(
            generate_content=lambda **_: SimpleNamespace(text="{not-json", usage_metadata=None)
        )
        director = GeminiDirector(api_key=None, client=SimpleNamespace(models=bad_models))
        with self.assertRaises(ProviderConfigError):
            director.plan(_sample_brief())

    def test_storyboard_self_review_and_resume_cache(self) -> None:
        brief = _sample_brief()
        storyboard, _ = MockDirector().plan(brief)
        review = review_storyboard(storyboard, brief)
        self.assertTrue(review.passed)

        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)
            first = run_pipeline(
                brief=brief,
                output_dir=out_dir,
                director=MockDirector(),
                clip_provider=MockClipProvider(),
                critic=MockCritic(),
                render_mp4=False,
            )
            self.assertEqual(first.passed_shots, 2)
            self.assertTrue((out_dir / "shot_cache.json").is_file())

            class _BoomClips:
                name = "mock"

                def generate(self, *args: object, **kwargs: object) -> None:
                    raise AssertionError("Should have resumed from shot_cache.json!")

            second = run_pipeline(
                brief=brief,
                output_dir=out_dir,
                director=MockDirector(),
                clip_provider=_BoomClips(),  # type: ignore[arg-type]
                critic=MockCritic(),
                render_mp4=False,
                resume=True,
            )
            self.assertEqual(second.status, "completed")
            events = [
                json.loads(line)["event"]
                for line in (out_dir / "trace.jsonl").read_text(encoding="utf-8").splitlines()
            ]
            self.assertIn("shot_resumed_from_cache", events)

    def test_cli_reports_missing_brief_cleanly(self) -> None:
        err = io.StringIO()
        with redirect_stderr(err):
            code = main(["build", "does/not/exist.json", "--out", "runs/unused"])
        self.assertEqual(code, 2)
        self.assertIn("Brief file not found", err.getvalue())
