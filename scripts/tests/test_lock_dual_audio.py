#!/usr/bin/env python3
"""Tests for dual-audio monitor lock helper."""
from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def load_lock():
    path = ROOT / "scripts" / "lock_dual_audio.py"
    spec = importlib.util.spec_from_file_location("lock_dual_audio", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class DualAudioDetectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.lock = load_lock()

    def test_eng_jpn_is_dual(self) -> None:
        self.assertTrue(self.lock.is_dual_audio({"audioLanguages": "eng/eng/jpn"}))

    def test_jpn_eng_is_dual(self) -> None:
        self.assertTrue(self.lock.is_dual_audio({"audioLanguages": "jpn/eng"}))

    def test_jpn_only_is_not_dual(self) -> None:
        self.assertFalse(self.lock.is_dual_audio({"audioLanguages": "jpn"}))

    def test_eng_only_is_not_dual(self) -> None:
        self.assertFalse(self.lock.is_dual_audio({"audioLanguages": "eng"}))

    def test_empty_or_missing_is_not_dual(self) -> None:
        self.assertFalse(self.lock.is_dual_audio(None))
        self.assertFalse(self.lock.is_dual_audio({}))
        self.assertFalse(self.lock.is_dual_audio({"audioLanguages": ""}))

    def test_chinese_english_is_dual(self) -> None:
        self.assertTrue(self.lock.is_dual_audio({"audioLanguages": "zho/eng"}))


class AnimeProfileFilterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.lock = load_lock()

    def test_only_anime_suffix_profiles(self) -> None:
        profiles = [
            {"id": 1, "name": "WEB-1080p"},
            {"id": 10, "name": "WEB-1080p (Anime)"},
            {"id": 11, "name": "HD Bluray + WEB (Anime)"},
            {"id": 2, "name": "Any"},
        ]
        self.assertEqual(self.lock.anime_profile_ids(profiles), {10, 11})


if __name__ == "__main__":
    raise SystemExit(unittest.main())
