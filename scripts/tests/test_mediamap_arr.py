#!/usr/bin/env python3
"""Tests for mediamap *arr path matching and delete plans."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

from mediamap_arr import (  # noqa: E402
    ArrIndex,
    DeletePlan,
    assert_under_root,
    build_arr_index,
    movie_files_from_movies,
    plan_delete,
)


class PathSafetyTests(unittest.TestCase):
    def test_assert_under_root_accepts_child(self) -> None:
        assert_under_root("/data/media/tv/Show", "/data/media")

    def test_assert_under_root_rejects_escape(self) -> None:
        with self.assertRaises(ValueError):
            assert_under_root("/data/other", "/data/media")

    def test_assert_under_root_rejects_sibling_prefix(self) -> None:
        with self.assertRaises(ValueError):
            assert_under_root("/data/media-backup/x", "/data/media")


class ArrIndexTests(unittest.TestCase):
    def test_match_series_folder(self) -> None:
        index = build_arr_index(
            series=[
                {
                    "id": 1,
                    "title": "Show",
                    "path": "/data/media/tv/Show",
                    "monitored": True,
                    "seasons": [{"seasonNumber": 1, "monitored": True}],
                }
            ],
            episode_files=[
                {
                    "id": 10,
                    "seriesId": 1,
                    "seasonNumber": 1,
                    "path": "/data/media/tv/Show/Season 01/Show - S01E01.mkv",
                    "size": 1000,
                    "episodeIds": [100],
                }
            ],
            movies=[],
            movie_files=[],
        )
        match = index.match("/data/media/tv/Show")
        self.assertIsNotNone(match)
        assert match is not None
        self.assertEqual(match["kind"], "series")
        self.assertEqual(match["seriesId"], 1)
        self.assertEqual(match["title"], "Show")
        self.assertTrue(match["monitored"])

    def test_match_season_folder(self) -> None:
        index = build_arr_index(
            series=[
                {
                    "id": 1,
                    "title": "Show",
                    "path": "/data/media/tv/Show",
                    "monitored": True,
                    "seasons": [{"seasonNumber": 1, "monitored": True}],
                }
            ],
            episode_files=[
                {
                    "id": 10,
                    "seriesId": 1,
                    "seasonNumber": 1,
                    "path": "/data/media/tv/Show/Season 01/Show - S01E01.mkv",
                    "size": 1000,
                    "episodeIds": [100],
                }
            ],
            movies=[],
            movie_files=[],
        )
        match = index.match("/data/media/tv/Show/Season 01")
        self.assertIsNotNone(match)
        assert match is not None
        self.assertEqual(match["kind"], "season")
        self.assertEqual(match["seasonNumber"], 1)
        self.assertEqual(match["seriesId"], 1)

    def test_match_episode_file(self) -> None:
        index = build_arr_index(
            series=[
                {
                    "id": 1,
                    "title": "Show",
                    "path": "/data/media/tv/Show",
                    "monitored": True,
                    "seasons": [{"seasonNumber": 1, "monitored": True}],
                }
            ],
            episode_files=[
                {
                    "id": 10,
                    "seriesId": 1,
                    "seasonNumber": 1,
                    "path": "/data/media/tv/Show/Season 01/Show - S01E01.mkv",
                    "size": 1000,
                    "episodeIds": [100],
                }
            ],
            movies=[],
            movie_files=[],
        )
        match = index.match("/data/media/tv/Show/Season 01/Show - S01E01.mkv")
        self.assertIsNotNone(match)
        assert match is not None
        self.assertEqual(match["kind"], "episodefile")
        self.assertEqual(match["episodeFileId"], 10)
        self.assertEqual(match["episodeIds"], [100])

    def test_match_movie(self) -> None:
        index = build_arr_index(
            series=[],
            episode_files=[],
            movies=[
                {
                    "id": 5,
                    "title": "Film",
                    "path": "/data/media/movies/Film (2020)",
                    "monitored": True,
                }
            ],
            movie_files=[
                {
                    "id": 50,
                    "movieId": 5,
                    "path": "/data/media/movies/Film (2020)/Film (2020).mkv",
                    "size": 5000,
                }
            ],
        )
        match = index.match("/data/media/movies/Film (2020)")
        self.assertIsNotNone(match)
        assert match is not None
        self.assertEqual(match["kind"], "movie")
        self.assertEqual(match["movieId"], 5)

        file_match = index.match("/data/media/movies/Film (2020)/Film (2020).mkv")
        self.assertIsNotNone(file_match)
        assert file_match is not None
        self.assertEqual(file_match["kind"], "moviefile")
        self.assertEqual(file_match["movieFileId"], 50)

    def test_unmanaged_path(self) -> None:
        index = build_arr_index(
            series=[],
            episode_files=[],
            movies=[],
            movie_files=[],
        )
        self.assertIsNone(index.match("/data/media/books/SomeBook"))


class DeletePlanTests(unittest.TestCase):
    def _tv_index(self) -> ArrIndex:
        return build_arr_index(
            series=[
                {
                    "id": 1,
                    "title": "Show",
                    "path": "/data/media/tv/Show",
                    "monitored": True,
                    "seasons": [
                        {"seasonNumber": 0, "monitored": False},
                        {"seasonNumber": 1, "monitored": True},
                        {"seasonNumber": 2, "monitored": True},
                    ],
                }
            ],
            episode_files=[
                {
                    "id": 10,
                    "seriesId": 1,
                    "seasonNumber": 1,
                    "path": "/data/media/tv/Show/Season 01/Show - S01E01.mkv",
                    "size": 1000,
                    "episodeIds": [100],
                },
                {
                    "id": 11,
                    "seriesId": 1,
                    "seasonNumber": 1,
                    "path": "/data/media/tv/Show/Season 01/Show - S01E02.mkv",
                    "size": 2000,
                    "episodeIds": [101],
                },
                {
                    "id": 12,
                    "seriesId": 1,
                    "seasonNumber": 2,
                    "path": "/data/media/tv/Show/Season 02/Show - S02E01.mkv",
                    "size": 3000,
                    "episodeIds": [200],
                },
            ],
            movies=[],
            movie_files=[],
        )

    def _movie_index(self) -> ArrIndex:
        return build_arr_index(
            series=[],
            episode_files=[],
            movies=[
                {
                    "id": 5,
                    "title": "Film",
                    "path": "/data/media/movies/Film (2020)",
                    "monitored": True,
                }
            ],
            movie_files=[
                {
                    "id": 50,
                    "movieId": 5,
                    "path": "/data/media/movies/Film (2020)/Film (2020).mkv",
                    "size": 5000,
                }
            ],
        )

    def test_plan_episode_file(self) -> None:
        plan = plan_delete(
            "/data/media/tv/Show/Season 01/Show - S01E01.mkv",
            self._tv_index(),
            media_root="/data/media",
        )
        self.assertEqual(plan.kind, "arr")
        self.assertEqual(plan.bytes, 1000)
        self.assertIn(
            ("sonarr", "PUT", "/api/v3/episode/monitor", {"episodeIds": [100], "monitored": False}),
            [(a[0], a[1], a[2], a[3]) for a in plan.actions],
        )
        self.assertIn(
            ("sonarr", "DELETE", "/api/v3/episodefile/bulk", {"episodeFileIds": [10]}),
            [(a[0], a[1], a[2], a[3]) for a in plan.actions],
        )

    def test_plan_season_unmonitors_season_and_episodes(self) -> None:
        plan = plan_delete(
            "/data/media/tv/Show/Season 01",
            self._tv_index(),
            media_root="/data/media",
        )
        self.assertEqual(plan.kind, "arr")
        self.assertEqual(plan.bytes, 3000)
        methods = [(a[0], a[1], a[2]) for a in plan.actions]
        self.assertIn(("sonarr", "PUT", "/api/v3/series/1"), methods)
        self.assertIn(("sonarr", "PUT", "/api/v3/episode/monitor"), methods)
        self.assertIn(("sonarr", "DELETE", "/api/v3/episodefile/bulk"), methods)
        # Series PUT should set season 1 monitored=false, keep series monitored
        series_put = next(a for a in plan.actions if a[2] == "/api/v3/series/1")
        body = series_put[3]
        season1 = next(s for s in body["seasons"] if s["seasonNumber"] == 1)
        self.assertFalse(season1["monitored"])
        self.assertTrue(body["monitored"])

    def test_plan_series_unmonitors_series(self) -> None:
        plan = plan_delete(
            "/data/media/tv/Show",
            self._tv_index(),
            media_root="/data/media",
        )
        self.assertEqual(plan.kind, "arr")
        self.assertEqual(plan.bytes, 6000)
        series_put = next(a for a in plan.actions if a[2] == "/api/v3/series/1")
        self.assertFalse(series_put[3]["monitored"])

    def test_plan_movie(self) -> None:
        plan = plan_delete(
            "/data/media/movies/Film (2020)",
            self._movie_index(),
            media_root="/data/media",
        )
        self.assertEqual(plan.kind, "arr")
        self.assertEqual(plan.bytes, 5000)
        self.assertIn(
            ("radarr", "PUT", "/api/v3/movie/editor", {"movieIds": [5], "monitored": False}),
            [(a[0], a[1], a[2], a[3]) for a in plan.actions],
        )
        self.assertIn(
            ("radarr", "DELETE", "/api/v3/moviefile/bulk", {"movieFileIds": [50]}),
            [(a[0], a[1], a[2], a[3]) for a in plan.actions],
        )

    def test_plan_unmanaged_is_fs(self) -> None:
        index = build_arr_index([], [], [], [])
        plan = plan_delete(
            "/data/media/books/SomeBook",
            index,
            media_root="/data/media",
            path_bytes=12345,
            is_dir=True,
        )
        self.assertEqual(plan.kind, "fs")
        self.assertEqual(plan.bytes, 12345)
        self.assertEqual(plan.path, "/data/media/books/SomeBook")
        self.assertEqual(plan.actions, [])

    def test_plan_rejects_outside_root(self) -> None:
        with self.assertRaises(ValueError):
            plan_delete(
                "/etc/passwd",
                build_arr_index([], [], [], []),
                media_root="/data/media",
            )


class MovieFilesFromMoviesTests(unittest.TestCase):
    def test_extracts_nested_movie_file(self) -> None:
        movies = [
            {
                "id": 5,
                "title": "Film",
                "path": "/data/media/movies/Film (2020)",
                "movieFile": {
                    "id": 50,
                    "movieId": 5,
                    "path": "/data/media/movies/Film (2020)/Film (2020).mkv",
                    "size": 5000,
                },
            },
            {"id": 6, "title": "Missing", "path": "/data/media/movies/Missing"},
        ]
        files = movie_files_from_movies(movies)
        self.assertEqual(len(files), 1)
        self.assertEqual(files[0]["id"], 50)
        self.assertEqual(files[0]["movieId"], 5)


class DeletePlanSerializationTests(unittest.TestCase):
    def test_to_dict(self) -> None:
        plan = DeletePlan(
            kind="arr",
            path="/data/media/tv/Show",
            bytes=100,
            title="Show",
            match_kind="series",
            actions=[("sonarr", "PUT", "/api/v3/series/1", {"monitored": False})],
            files=["/data/media/tv/Show/Season 01/a.mkv"],
        )
        d = plan.to_dict()
        self.assertEqual(d["kind"], "arr")
        self.assertEqual(d["bytes"], 100)
        self.assertEqual(len(d["actions"]), 1)
        self.assertEqual(d["actions"][0]["service"], "sonarr")


if __name__ == "__main__":
    unittest.main()
