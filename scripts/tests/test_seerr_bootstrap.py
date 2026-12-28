#!/usr/bin/env python3
"""Seerr bootstrap instance body helpers."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

from bootstrap.seerr import build_instance_body  # noqa: E402


class SeerrAnimeInstanceTests(unittest.TestCase):
    def test_build_instance_body_sets_anime_profile_and_folder(self) -> None:
        test_result = {
            "profiles": [
                {"id": 1, "name": "WEB-1080p"},
                {"id": 7, "name": "WEB-1080p (Anime)"},
                {"id": 2, "name": "WEB-2160p"},
            ],
            "rootFolders": [
                {"path": "/data/media/tv"},
                {"path": "/data/media/anime"},
            ],
            "languageProfiles": [{"id": 1, "name": "English"}],
        }
        body = build_instance_body(
            "sonarr",
            {
                "name": "Sonarr",
                "quality_profile": "WEB-1080p",
                "root_folder": "/data/media/tv",
                "anime_quality_profile": "WEB-1080p (Anime)",
                "anime_root_folder": "/data/media/anime",
                "is_4k": False,
                "is_default": True,
            },
            {"url": "http://sonarr:8989"},
            "test-key",
            test_result,
        )
        self.assertIsNotNone(body)
        assert body is not None
        self.assertEqual(body["activeProfileId"], 1)
        self.assertEqual(body["activeDirectory"], "/data/media/tv")
        self.assertEqual(body["activeAnimeProfileId"], 7)
        self.assertEqual(body["activeAnimeProfileName"], "WEB-1080p (Anime)")
        self.assertEqual(body["activeAnimeDirectory"], "/data/media/anime")
        self.assertEqual(body["activeAnimeLanguageProfileId"], 1)
        self.assertEqual(body["animeSeriesType"], "anime")

    def test_build_instance_body_without_anime_fields(self) -> None:
        body = build_instance_body(
            "sonarr",
            {
                "name": "Sonarr",
                "quality_profile": "WEB-1080p",
                "root_folder": "/data/media/tv",
            },
            {"url": "http://sonarr:8989"},
            "test-key",
            {
                "profiles": [{"id": 1, "name": "WEB-1080p"}],
                "rootFolders": [{"path": "/data/media/tv"}],
            },
        )
        self.assertIsNotNone(body)
        assert body is not None
        self.assertNotIn("activeAnimeProfileId", body)
        self.assertNotIn("activeAnimeDirectory", body)


if __name__ == "__main__":
    raise SystemExit(unittest.main())
