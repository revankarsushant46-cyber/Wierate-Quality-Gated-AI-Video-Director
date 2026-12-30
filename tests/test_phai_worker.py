"""Unit tests for the remote HTTP worker clip provider (100% offline loopback server)."""

from __future__ import annotations

import json
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

from shotgraph.models import BrandBible, ShotSpec
from shotgraph.providers.base import ProviderConfigError
from shotgraph.providers.phai_worker import PhaiWorkerClipProvider, WorkerRequestError

EXPECTED_TOKEN = "test-secret-token"
FAKE_MP4 = b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom"


class _FakeWorkerHandler(BaseHTTPRequestHandler):
    last_payload: dict[str, Any] = {}

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        return

    def _authorized(self) -> bool:
        return self.headers.get("Authorization") == f"Bearer {EXPECTED_TOKEN}"

    def do_GET(self) -> None:  # noqa: N802
        if self.path != "/health":
            self.send_response(404)
            self.end_headers()
            return
        body = json.dumps({"status": "ok", "backend": "ffmpeg_brand_card", "gpu": "Tesla T4"})
        encoded = body.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)

    def do_POST(self) -> None:  # noqa: N802
        if self.path != "/generate":
            self.send_response(404)
            self.end_headers()
            return
        if not self._authorized():
            self.send_response(401)
            self.end_headers()
            self.wfile.write(b"unauthorized")
            return
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length)
        _FakeWorkerHandler.last_payload = json.loads(raw.decode("utf-8"))
        self.send_response(200)
        self.send_header("Content-Type", "video/mp4")
        self.send_header("Content-Length", str(len(FAKE_MP4)))
        self.send_header("X-ShotGraph-Backend", "ffmpeg_brand_card")
        self.send_header("X-ShotGraph-Has-Audio", "true")
        self.send_header("X-ShotGraph-Cost-Usd", "0.025")
        self.end_headers()
        self.wfile.write(FAKE_MP4)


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
        self.server = HTTPServer(("127.0.0.1", 0), _FakeWorkerHandler)
        port = self.server.server_port
        self.url = f"http://127.0.0.1:{port}"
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

        health = client.health()
        self.assertEqual(health["status"], "ok")
        self.assertEqual(health["gpu"], "Tesla T4")

        with tempfile.TemporaryDirectory() as tmp:
            asset = client.generate(
                shot=shot,
                brand=brand,
                output_dir=Path(tmp),
                attempt=1,
                fps=30,
                aspect_ratio="16:9",
            )
            self.assertEqual(asset.provider, "ffmpeg_brand_card")
            self.assertTrue(asset.has_native_audio)
            self.assertAlmostEqual(asset.cost_usd, 0.025)
            self.assertFalse(asset.is_synthetic_placeholder)
            self.assertEqual(Path(asset.file_path).read_bytes(), FAKE_MP4)
            self.assertEqual(_FakeWorkerHandler.last_payload["width"], 1920)
            self.assertEqual(_FakeWorkerHandler.last_payload["brand_accent"], "#22D3EE")

    def test_wrong_token_raises_worker_error(self) -> None:
        shot, brand = _sample_shot_and_brand()
        client = PhaiWorkerClipProvider(self.url, token="wrong-token", timeout_seconds=10.0)
        with tempfile.TemporaryDirectory() as tmp, self.assertRaises(WorkerRequestError):
            client.generate(
                shot=shot,
                brand=brand,
                output_dir=Path(tmp),
                attempt=1,
                fps=30,
                aspect_ratio="16:9",
            )
