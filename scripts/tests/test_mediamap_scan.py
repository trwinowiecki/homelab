#!/usr/bin/env python3
"""Tests for mediamap filesystem scanner and cache."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

from mediamap_arr import build_arr_index  # noqa: E402
from mediamap_scan import (  # noqa: E402
    annotate_tree,
    load_scan_cache,
    save_scan_cache,
    scan_tree,
)


class ScanTreeTests(unittest.TestCase):
    def test_scan_sums_sizes_and_children(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "media"
            (root / "tv" / "Show" / "Season 01").mkdir(parents=True)
            f1 = root / "tv" / "Show" / "Season 01" / "ep1.mkv"
            f2 = root / "tv" / "Show" / "Season 01" / "ep2.mkv"
            f1.write_bytes(b"a" * 100)
            f2.write_bytes(b"b" * 50)
            (root / "movies").mkdir()
            movie = root / "movies" / "film.mkv"
            movie.write_bytes(b"c" * 200)

            tree = scan_tree(root)
            self.assertEqual(tree["name"], "media")
            self.assertEqual(tree["path"], str(root))
            self.assertTrue(tree["is_dir"])
            self.assertEqual(tree["size"], 350)

            names = {c["name"]: c for c in tree["children"]}
            self.assertEqual(names["tv"]["size"], 150)
            self.assertEqual(names["movies"]["size"], 200)

    def test_scan_skips_symlinks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "media"
            root.mkdir()
            real = Path(tmp) / "outside"
            real.mkdir()
            (real / "big.bin").write_bytes(b"x" * 1000)
            (root / "link").symlink_to(real)
            (root / "keep.txt").write_bytes(b"y" * 10)

            tree = scan_tree(root)
            self.assertEqual(tree["size"], 10)
            child_names = [c["name"] for c in tree["children"]]
            self.assertNotIn("link", child_names)
            self.assertIn("keep.txt", child_names)


class AnnotateTests(unittest.TestCase):
    def test_annotate_adds_arr_match(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "media"
            show = root / "tv" / "Show"
            season = show / "Season 01"
            season.mkdir(parents=True)
            ep = season / "Show - S01E01.mkv"
            ep.write_bytes(b"a" * 100)

            index = build_arr_index(
                series=[
                    {
                        "id": 1,
                        "title": "Show",
                        "path": str(show),
                        "monitored": True,
                        "seasons": [{"seasonNumber": 1, "monitored": True}],
                    }
                ],
                episode_files=[
                    {
                        "id": 10,
                        "seriesId": 1,
                        "seasonNumber": 1,
                        "path": str(ep),
                        "size": 100,
                        "episodeIds": [100],
                    }
                ],
                movies=[],
                movie_files=[],
            )
            tree = scan_tree(root)
            annotate_tree(tree, index)

            tv = next(c for c in tree["children"] if c["name"] == "tv")
            show_node = next(c for c in tv["children"] if c["name"] == "Show")
            self.assertEqual(show_node["arr"]["kind"], "series")
            self.assertEqual(show_node["category"], "tv")

            season_node = next(c for c in show_node["children"] if c["name"] == "Season 01")
            self.assertEqual(season_node["arr"]["kind"], "season")

    def test_category_from_top_level(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "media"
            (root / "books" / "Novel").mkdir(parents=True)
            (root / "books" / "Novel" / "a.epub").write_bytes(b"x" * 20)
            tree = scan_tree(root)
            annotate_tree(tree, build_arr_index([], [], [], []))
            books = next(c for c in tree["children"] if c["name"] == "books")
            self.assertEqual(books["category"], "books")
            novel = books["children"][0]
            self.assertEqual(novel["category"], "books")
            self.assertIsNone(novel.get("arr"))

    def test_category_under_share_root_media_prefix(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "data"
            (root / "media" / "tv" / "Show").mkdir(parents=True)
            (root / "media" / "tv" / "Show" / "ep.mkv").write_bytes(b"x" * 10)
            (root / "usenet" / "complete").mkdir(parents=True)
            (root / "usenet" / "complete" / "x.bin").write_bytes(b"y" * 20)
            tree = scan_tree(root)
            annotate_tree(tree, build_arr_index([], [], [], []), media_root=str(root))
            media = next(c for c in tree["children"] if c["name"] == "media")
            tv = next(c for c in media["children"] if c["name"] == "tv")
            self.assertEqual(tv["category"], "tv")
            usenet = next(c for c in tree["children"] if c["name"] == "usenet")
            self.assertEqual(usenet["category"], "usenet")


class CacheTests(unittest.TestCase):
    def test_roundtrip_cache(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp) / "scan.json"
            payload = {
                "scanned_at": "2026-01-01T00:00:00+00:00",
                "root": "/data/media",
                "tree": {"name": "media", "path": "/data/media", "size": 1, "is_dir": True, "children": []},
            }
            save_scan_cache(cache, payload)
            loaded = load_scan_cache(cache)
            self.assertEqual(loaded["scanned_at"], payload["scanned_at"])
            self.assertEqual(loaded["tree"]["size"], 1)

    def test_load_missing_returns_none(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(load_scan_cache(Path(tmp) / "missing.json"))


if __name__ == "__main__":
    unittest.main()
