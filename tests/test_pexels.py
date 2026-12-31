"""Offline unit tests for the Pexels stock B-roll clip provider."""

from __future__ import annotations

import unittest

from wierate.providers.base import ProviderConfigError
from wierate.providers.pexels import PexelsStockClipProvider, select_best_video_file


class PexelsProviderTests(unittest.TestCase):
    def test_missing_api_key_raises_config_error(self) -> None:
        with self.assertRaises(ProviderConfigError):
            PexelsStockClipProvider(api_key=None)

    def test_select_best_video_file_prefers_matching_orientation_and_resolution(self) -> None:
        video = {
            "video_files": [
                {
                    "file_type": "video/mp4",
                    "width": 720,
                    "height": 1280,
                    "link": "https://cdn.example.com/portrait-hd.mp4",
                },
                {
                    "file_type": "video/mp4",
                    "width": 1280,
                    "height": 720,
                    "link": "https://cdn.example.com/landscape-720.mp4",
                },
                {
                    "file_type": "video/mp4",
                    "width": 1920,
                    "height": 1080,
                    "link": "https://cdn.example.com/landscape-1080.mp4",
                },
            ]
        }
        self.assertEqual(
            select_best_video_file(video, "16:9"),
            "https://cdn.example.com/landscape-1080.mp4",
        )
        self.assertEqual(
            select_best_video_file(video, "9:16"),
            "https://cdn.example.com/portrait-hd.mp4",
        )

    def test_rejects_non_https_links(self) -> None:
        video = {
            "video_files": [
                {
                    "file_type": "video/mp4",
                    "width": 1920,
                    "height": 1080,
                    "link": "http://insecure.example.com/clip.mp4",
                }
            ]
        }
        self.assertIsNone(select_best_video_file(video, "16:9"))
