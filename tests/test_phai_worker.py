"""Unit tests for sync & async HTTP worker clip providers (100% offline loopback server)."""

from __future__ import annotations

import json
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

from wierate.models import BrandBible, ShotSpec
from wierate.providers.base import ProviderConfigError
from wierate.providers.phai_worker import PhaiWorkerClipProvider, WorkerRequestError

EXPECTED_TOKEN = "test-secret-token"
FAKE_MP4 = b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom"


class _FakeWorkerHandler(BaseHTTPRequestHandler):
    last_payload: dict[str, Any] = {}
    poll_count: int = 0
    force_fail_job: bool = False

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        return

    def _authorized(self) -> bool:
        return self.headers.get("Authorization") == f"Bearer {EXPECTED_TOKEN}"

    def _send_json(self, code: int, payload: dict[str, Any]) -> None:
        encoded = json.dumps(payload).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)

    def _send_mp4(self) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "video/mp4")
        self.send_header("Content-Length", str(len(FAKE_MP4)))
        self.send_header("X-Wierate-Backend", "ffmpeg_brand_card")
        self.send_header("X-Wierate-Has-Audio", "true")
        self.send_header("X-Wierate-Cost-Usd", "0.025")
        self.end_headers()
        self.wfile.write(FAKE_MP4)

    def do_GET(self) -> None:  # noqa: N802
        if self.path == "/health":
            self._send_json(200, {"status": "ok", "backend": "ffmpeg_brand_card", "gpu": "T4"})
            return
        if not self._authorized():
            self.send_response(401)
            self.end_headers()
            return
        if self.path == "/jobs/job_123":
            _FakeWorkerHandler.poll_count += 1
            if _FakeWorkerHandler.force_fail_job:
                self._send_json(200, {"job_id": "job_123", "state": "failed", "error": "OOM"})
                return
            state = "running" if _FakeWorkerHandler.poll_count == 1 else "succeeded"
            self._send_json(200, {"job_id": "job_123", "state": state, "progress": 0.5})
            return
        if self.path == "/jobs/job_123/result":
            self._send_mp4()
            return
        self.send_response(404)
        self.end_headers()

    def do_POST(self) -> None:  # noqa: N802
        if not self._authorized():
            self.send_response(401)
            self.end_headers()
            self.wfile.write(b"unauthorized")
            return
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length)
        _FakeWorkerHandler.last_payload = json.loads(raw.decode("utf-8"))
        if self.path == "/generate":
            self._send_mp4()
            return
        if self.path == "/jobs":
            self._send_json(202, {"job_id": "job_123", "state": "queued"})
            return
        self.send_response(404)
        self.end_headers()


def _sample_shot_and_brand() -> tuple[ShotSpec, BrandBible]:
    brand = BrandBible(
        primary_color="#0F172A",
        accent_color="#22D3EE",
        visual_style="Minimal dark UI",
        tone="Crisp",
        audio_direction="Tight synth pulse",
    )
    shot = ShotSpec(
        shot_id="shot_01",
        order=0,
        title="Hook",
        duration_seconds=4.0,
        visual_prompt="Dark terminal dissolves into clean dashboard",
    )
    return shot, brand


class PhaiWorkerTests(unittest.TestCase):
    def setUp(self) -> None:
        _FakeWorkerHandler.poll_count = 0
        _FakeWorkerHandler.force_fail_job = False
        self.server = HTTPServer(("127.0.0.1", 0), _FakeWorkerHandler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)

    def test_rejects_invalid_scheme(self) -> None:
        with self.assertRaises(ProviderConfigError):
            PhaiWorkerClipProvider("file:///etc/passwd")

    def test_health_and_generate_roundtrip(self) -> None:
        shot, brand = _sample_shot_and_brand()
        client = PhaiWorkerClipProvider(self.url, token=EXPECTED_TOKEN, timeout_seconds=10.0)
        self.assertEqual(client.health()["gpu"], "T4")

        with tempfile.TemporaryDirectory() as tmp:
            asset = client.generate(shot, brand, Path(tmp), attempt=1, fps=30, aspect_ratio="16:9")
            self.assertEqual(asset.provider, "ffmpeg_brand_card")
            self.assertTrue(asset.has_native_audio)
            self.assertAlmostEqual(asset.cost_usd, 0.025)
            self.assertEqual(Path(asset.file_path).read_bytes(), FAKE_MP4)
            self.assertEqual(_FakeWorkerHandler.last_payload["width"], 1920)

    def test_async_job_polling_roundtrip(self) -> None:
        shot, brand = _sample_shot_and_brand()
        client = PhaiWorkerClipProvider(
            self.url,
            token=EXPECTED_TOKEN,
            mode="async",
            poll_interval_seconds=0.01,
            max_wait_seconds=5.0,
        )
        with tempfile.TemporaryDirectory() as tmp:
            asset = client.generate(shot, brand, Path(tmp), attempt=1, fps=30, aspect_ratio="16:9")
            self.assertEqual(Path(asset.file_path).read_bytes(), FAKE_MP4)
        self.assertEqual(_FakeWorkerHandler.poll_count, 2)

    def test_async_job_failure_raises_error(self) -> None:
        _FakeWorkerHandler.force_fail_job = True
        shot, brand = _sample_shot_and_brand()
        client = PhaiWorkerClipProvider(
            self.url,
            token=EXPECTED_TOKEN,
            mode="async",
            poll_interval_seconds=0.01,
            max_wait_seconds=5.0,
        )
        with tempfile.TemporaryDirectory() as tmp, self.assertRaises(WorkerRequestError):
            client.generate(shot, brand, Path(tmp), attempt=1, fps=30, aspect_ratio="16:9")

    def test_wrong_token_raises_worker_error(self) -> None:
        shot, brand = _sample_shot_and_brand()
        client = PhaiWorkerClipProvider(self.url, token="wrong-token", timeout_seconds=10.0)
        with tempfile.TemporaryDirectory() as tmp, self.assertRaises(WorkerRequestError):
            client.generate(shot, brand, Path(tmp), attempt=1, fps=30, aspect_ratio="16:9")
