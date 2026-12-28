#!/usr/bin/env python3
"""Quality profiles declared in Recyclarr and kept by the prune allowlist."""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

from prune_arr_quality_profiles import ALLOWLISTS  # noqa: E402


class LowProfileTests(unittest.TestCase):
    def test_recyclarr_declares_low_720p_on_both_apps(self) -> None:
        text = (ROOT / "arrstack" / "recyclarr.yml").read_text()
        self.assertGreaterEqual(text.count("name: Low (720p)"), 2)
        self.assertIn("until_quality: Bluray-720p", text)
        self.assertIn("WEBDL-720p", text)
        self.assertIn("47435ece6b99a0b477caf360e79ba0bb", text)  # Sonarr x265 (HD)
        self.assertIn("dc98083864ea246d05a42df0d05f81cc", text)  # Radarr x265 (HD)

    def test_prune_allowlist_keeps_low_720p(self) -> None:
        self.assertIn("Low (720p)", ALLOWLISTS["sonarr"])
        self.assertIn("Low (720p)", ALLOWLISTS["radarr"])


class AnimeProfileTests(unittest.TestCase):
    def test_recyclarr_declares_anime_dual_audio_variants(self) -> None:
        text = (ROOT / "arrstack" / "recyclarr.yml").read_text()
        self.assertIn("name: WEB-1080p (Anime)", text)
        self.assertIn("name: HD Bluray + WEB (Anime)", text)
        self.assertIn("418f50b10f1907201b6cfdf881f467b7", text)  # Sonarr Dual Audio
        self.assertIn("9c14d194486c4014d422adc64092d794", text)  # Sonarr Dubs Only
        self.assertIn("4a3b087eea2ce012fcc1ce319259a3be", text)  # Radarr Dual Audio
        self.assertIn("b23eae459cc960816f2d6ba84af45055", text)  # Radarr Dubs Only
        self.assertIn("homelab-anime-dual-audio-untagged-groups", text)
        self.assertEqual(text.count("homelab-anime-dual-audio-untagged-groups"), 2)
        self.assertIn("score: 2000", text)

    def test_local_untagged_groups_cf_files_exist(self) -> None:
        for app in ("sonarr", "radarr"):
            path = (
                ROOT
                / "arrstack"
                / "recyclarr"
                / "custom-formats"
                / app
                / "anime-dual-audio-untagged-groups.json"
            )
            self.assertTrue(path.is_file(), path)
            data = json.loads(path.read_text())
            self.assertEqual(data["trash_id"], "homelab-anime-dual-audio-untagged-groups")
            self.assertEqual(data["name"], "Anime Dual Audio (Untagged Groups)")
            groups = {
                spec["fields"]["value"]
                for spec in data["specifications"]
                if spec["implementation"] == "ReleaseGroupSpecification"
            }
            self.assertIn("^(LostYears)$", groups)

    def test_recyclarr_settings_declare_local_cf_providers(self) -> None:
        text = (ROOT / "arrstack" / "recyclarr" / "settings.yml").read_text()
        self.assertIn("homelab-sonarr-cfs", text)
        self.assertIn("homelab-radarr-cfs", text)
        self.assertIn("custom-formats/sonarr", text)
        self.assertIn("custom-formats/radarr", text)

    def test_prune_allowlist_keeps_anime_variants(self) -> None:
        self.assertIn("WEB-1080p (Anime)", ALLOWLISTS["sonarr"])
        self.assertIn("HD Bluray + WEB (Anime)", ALLOWLISTS["radarr"])


if __name__ == "__main__":
    raise SystemExit(unittest.main())
