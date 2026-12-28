#!/usr/bin/env python3
"""Sonarr/Radarr path matching and delete-plan builder for mediamap."""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


def assert_under_root(path: str, root: str) -> Path:
    """Raise ValueError if path is not under root (after resolve)."""
    target = Path(path).resolve()
    base = Path(root).resolve()
    try:
        target.relative_to(base)
    except ValueError as exc:
        raise ValueError(f"path {path!r} is outside media root {root!r}") from exc
    return target


def _norm(path: str) -> str:
    return str(Path(path)).rstrip("/") or "/"


@dataclass
class DeletePlan:
    kind: str  # "arr" | "fs"
    path: str
    bytes: int
    title: str = ""
    match_kind: str = ""
    actions: list[tuple[str, str, str, dict[str, Any]]] = field(default_factory=list)
    files: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "path": self.path,
            "bytes": self.bytes,
            "title": self.title,
            "match_kind": self.match_kind,
            "files": list(self.files),
            "actions": [
                {
                    "service": service,
                    "method": method,
                    "path": api_path,
                    "body": body,
                }
                for service, method, api_path, body in self.actions
            ],
        }


@dataclass
class ArrIndex:
    by_path: dict[str, dict[str, Any]]
    series_by_id: dict[int, dict[str, Any]]
    movies_by_id: dict[int, dict[str, Any]]
    episode_files_by_series: dict[int, list[dict[str, Any]]]
    movie_files_by_movie: dict[int, list[dict[str, Any]]]

    def match(self, path: str) -> dict[str, Any] | None:
        return self.by_path.get(_norm(path))


def movie_files_from_movies(movies: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Radarr GET /api/v3/moviefile without movieId returns 400; use nested movieFile."""
    out: list[dict[str, Any]] = []
    for movie in movies:
        mf = movie.get("movieFile")
        if not isinstance(mf, dict) or not mf.get("id"):
            continue
        entry = dict(mf)
        entry.setdefault("movieId", int(movie["id"]))
        out.append(entry)
    return out


def build_arr_index(
    series: list[dict[str, Any]],
    episode_files: list[dict[str, Any]],
    movies: list[dict[str, Any]],
    movie_files: list[dict[str, Any]],
) -> ArrIndex:
    by_path: dict[str, dict[str, Any]] = {}
    series_by_id = {int(s["id"]): s for s in series}
    movies_by_id = {int(m["id"]): m for m in movies}

    episode_files_by_series: dict[int, list[dict[str, Any]]] = {}
    for ef in episode_files:
        sid = int(ef["seriesId"])
        episode_files_by_series.setdefault(sid, []).append(ef)
        path = _norm(ef["path"])
        by_path[path] = {
            "kind": "episodefile",
            "seriesId": sid,
            "seasonNumber": int(ef.get("seasonNumber", 0)),
            "episodeFileId": int(ef["id"]),
            "episodeIds": list(ef.get("episodeIds") or []),
            "size": int(ef.get("size") or 0),
            "title": series_by_id.get(sid, {}).get("title", ""),
            "monitored": None,
            "path": path,
        }

    movie_files_by_movie: dict[int, list[dict[str, Any]]] = {}
    for mf in movie_files:
        mid = int(mf["movieId"])
        movie_files_by_movie.setdefault(mid, []).append(mf)
        path = _norm(mf["path"])
        by_path[path] = {
            "kind": "moviefile",
            "movieId": mid,
            "movieFileId": int(mf["id"]),
            "size": int(mf.get("size") or 0),
            "title": movies_by_id.get(mid, {}).get("title", ""),
            "monitored": movies_by_id.get(mid, {}).get("monitored"),
            "path": path,
        }

    for s in series:
        sid = int(s["id"])
        series_path = _norm(s["path"])
        by_path[series_path] = {
            "kind": "series",
            "seriesId": sid,
            "title": s.get("title", ""),
            "monitored": bool(s.get("monitored")),
            "path": series_path,
        }
        for season in s.get("seasons") or []:
            sn = int(season["seasonNumber"])
            if sn == 0:
                continue
            # Infer season folder from episode file paths when present.
            season_paths = {
                _norm(str(Path(ef["path"]).parent))
                for ef in episode_files_by_series.get(sid, [])
                if int(ef.get("seasonNumber", -1)) == sn
            }
            for season_path in season_paths:
                by_path[season_path] = {
                    "kind": "season",
                    "seriesId": sid,
                    "seasonNumber": sn,
                    "title": s.get("title", ""),
                    "monitored": bool(season.get("monitored")),
                    "path": season_path,
                }
            # Also register conventional Season NN under series path for empty seasons.
            conventional = _norm(f"{series_path}/Season {sn:02d}")
            if conventional not in by_path:
                by_path[conventional] = {
                    "kind": "season",
                    "seriesId": sid,
                    "seasonNumber": sn,
                    "title": s.get("title", ""),
                    "monitored": bool(season.get("monitored")),
                    "path": conventional,
                }

    for m in movies:
        mid = int(m["id"])
        movie_path = _norm(m["path"])
        by_path[movie_path] = {
            "kind": "movie",
            "movieId": mid,
            "title": m.get("title", ""),
            "monitored": bool(m.get("monitored")),
            "path": movie_path,
        }

    return ArrIndex(
        by_path=by_path,
        series_by_id=series_by_id,
        movies_by_id=movies_by_id,
        episode_files_by_series=episode_files_by_series,
        movie_files_by_movie=movie_files_by_movie,
    )


def plan_delete(
    path: str,
    index: ArrIndex,
    *,
    media_root: str,
    path_bytes: int | None = None,
    is_dir: bool = False,
) -> DeletePlan:
    assert_under_root(path, media_root)
    norm = _norm(path)
    match = index.match(norm)

    if match is None:
        return DeletePlan(
            kind="fs",
            path=norm,
            bytes=int(path_bytes or 0),
            title=Path(norm).name,
            match_kind="unmanaged",
            actions=[],
            files=[norm],
        )

    kind = match["kind"]

    if kind == "episodefile":
        size = int(match.get("size") or 0)
        return DeletePlan(
            kind="arr",
            path=norm,
            bytes=size,
            title=str(match.get("title") or ""),
            match_kind=kind,
            files=[norm],
            actions=[
                (
                    "sonarr",
                    "PUT",
                    "/api/v3/episode/monitor",
                    {
                        "episodeIds": list(match.get("episodeIds") or []),
                        "monitored": False,
                    },
                ),
                (
                    "sonarr",
                    "DELETE",
                    "/api/v3/episodefile/bulk",
                    {"episodeFileIds": [int(match["episodeFileId"])]},
                ),
            ],
        )

    if kind == "season":
        sid = int(match["seriesId"])
        sn = int(match["seasonNumber"])
        series = index.series_by_id[sid]
        efs = [
            ef
            for ef in index.episode_files_by_series.get(sid, [])
            if int(ef.get("seasonNumber", -1)) == sn
        ]
        episode_ids: list[int] = []
        file_ids: list[int] = []
        files: list[str] = []
        total = 0
        for ef in efs:
            file_ids.append(int(ef["id"]))
            episode_ids.extend(int(x) for x in (ef.get("episodeIds") or []))
            files.append(_norm(ef["path"]))
            total += int(ef.get("size") or 0)

        seasons = []
        for s in series.get("seasons") or []:
            entry = {
                "seasonNumber": int(s["seasonNumber"]),
                "monitored": bool(s.get("monitored")),
            }
            if entry["seasonNumber"] == sn:
                entry["monitored"] = False
            seasons.append(entry)

        series_body = {
            **{k: v for k, v in series.items() if k != "seasons"},
            "monitored": bool(series.get("monitored")),
            "seasons": seasons,
        }

        actions: list[tuple[str, str, str, dict[str, Any]]] = [
            ("sonarr", "PUT", f"/api/v3/series/{sid}", series_body),
        ]
        if episode_ids:
            actions.append(
                (
                    "sonarr",
                    "PUT",
                    "/api/v3/episode/monitor",
                    {"episodeIds": episode_ids, "monitored": False},
                )
            )
        if file_ids:
            actions.append(
                (
                    "sonarr",
                    "DELETE",
                    "/api/v3/episodefile/bulk",
                    {"episodeFileIds": file_ids},
                )
            )
        return DeletePlan(
            kind="arr",
            path=norm,
            bytes=total,
            title=str(match.get("title") or ""),
            match_kind=kind,
            files=files,
            actions=actions,
        )

    if kind == "series":
        sid = int(match["seriesId"])
        series = index.series_by_id[sid]
        efs = list(index.episode_files_by_series.get(sid, []))
        episode_ids = []
        file_ids = []
        files = []
        total = 0
        for ef in efs:
            file_ids.append(int(ef["id"]))
            episode_ids.extend(int(x) for x in (ef.get("episodeIds") or []))
            files.append(_norm(ef["path"]))
            total += int(ef.get("size") or 0)

        seasons = [
            {"seasonNumber": int(s["seasonNumber"]), "monitored": False}
            for s in (series.get("seasons") or [])
        ]
        series_body = {
            **{k: v for k, v in series.items() if k != "seasons"},
            "monitored": False,
            "seasons": seasons,
        }
        actions = [
            ("sonarr", "PUT", f"/api/v3/series/{sid}", series_body),
        ]
        if episode_ids:
            actions.append(
                (
                    "sonarr",
                    "PUT",
                    "/api/v3/episode/monitor",
                    {"episodeIds": episode_ids, "monitored": False},
                )
            )
        if file_ids:
            actions.append(
                (
                    "sonarr",
                    "DELETE",
                    "/api/v3/episodefile/bulk",
                    {"episodeFileIds": file_ids},
                )
            )
        return DeletePlan(
            kind="arr",
            path=norm,
            bytes=total,
            title=str(match.get("title") or ""),
            match_kind=kind,
            files=files,
            actions=actions,
        )

    if kind in ("movie", "moviefile"):
        mid = int(match["movieId"])
        mfs = list(index.movie_files_by_movie.get(mid, []))
        if kind == "moviefile":
            mfs = [mf for mf in mfs if int(mf["id"]) == int(match["movieFileId"])]
        file_ids = [int(mf["id"]) for mf in mfs]
        files = [_norm(mf["path"]) for mf in mfs]
        total = sum(int(mf.get("size") or 0) for mf in mfs)
        return DeletePlan(
            kind="arr",
            path=norm,
            bytes=total,
            title=str(match.get("title") or ""),
            match_kind=kind,
            files=files,
            actions=[
                (
                    "radarr",
                    "PUT",
                    "/api/v3/movie/editor",
                    {"movieIds": [mid], "monitored": False},
                ),
                (
                    "radarr",
                    "DELETE",
                    "/api/v3/moviefile/bulk",
                    {"movieFileIds": file_ids},
                ),
            ],
        )

    raise ValueError(f"unsupported match kind {kind!r}")


class ArrClient:
    """Minimal sync HTTP client for Sonarr/Radarr APIs."""

    def __init__(
        self,
        *,
        sonarr_url: str,
        sonarr_key: str,
        radarr_url: str,
        radarr_key: str,
        timeout: float = 60.0,
    ) -> None:
        self.sonarr_url = sonarr_url.rstrip("/")
        self.sonarr_key = sonarr_key
        self.radarr_url = radarr_url.rstrip("/")
        self.radarr_key = radarr_key
        self.timeout = timeout

    def _request(
        self,
        service: str,
        method: str,
        api_path: str,
        body: dict[str, Any] | None = None,
    ) -> Any:
        if service == "sonarr":
            base, key = self.sonarr_url, self.sonarr_key
        elif service == "radarr":
            base, key = self.radarr_url, self.radarr_key
        else:
            raise ValueError(f"unknown service {service!r}")

        url = f"{base}{api_path}"
        data = None if body is None else json.dumps(body).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=data,
            method=method,
            headers={
                "X-Api-Key": key,
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                raw = resp.read()
                if not raw:
                    return None
                return json.loads(raw.decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(
                f"{service} {method} {api_path} failed: HTTP {exc.code}: {detail}"
            ) from exc

    def fetch_index(self) -> ArrIndex:
        series = self._request("sonarr", "GET", "/api/v3/series") or []
        movies = self._request("radarr", "GET", "/api/v3/movie") or []
        episode_files: list[dict[str, Any]] = []
        for s in series:
            sid = int(s["id"])
            efs = (
                self._request(
                    "sonarr",
                    "GET",
                    f"/api/v3/episodefile?seriesId={sid}",
                )
                or []
            )
            # Enrich with episodeIds via episode lookup when missing.
            for ef in efs:
                if "episodeIds" not in ef or ef["episodeIds"] is None:
                    ef["episodeIds"] = []
            episode_files.extend(efs)

        # Sonarr episodefile responses may omit episodeIds; fill from /episode.
        for s in series:
            sid = int(s["id"])
            episodes = (
                self._request("sonarr", "GET", f"/api/v3/episode?seriesId={sid}") or []
            )
            by_file: dict[int, list[int]] = {}
            for ep in episodes:
                efid = ep.get("episodeFileId")
                if efid:
                    by_file.setdefault(int(efid), []).append(int(ep["id"]))
            for ef in episode_files:
                if int(ef["seriesId"]) != sid:
                    continue
                if not ef.get("episodeIds"):
                    ef["episodeIds"] = by_file.get(int(ef["id"]), [])

        # Prefer nested movieFile on /movie (all-files endpoint needs movieId).
        movie_files = movie_files_from_movies(movies)
        if not movie_files:
            for movie in movies:
                mid = int(movie["id"])
                files = (
                    self._request(
                        "radarr",
                        "GET",
                        f"/api/v3/moviefile?movieId={mid}",
                    )
                    or []
                )
                movie_files.extend(files)
        return build_arr_index(series, episode_files, movies, movie_files)

    def execute_plan(self, plan: DeletePlan) -> None:
        for service, method, api_path, body in plan.actions:
            self._request(service, method, api_path, body)


def client_from_env() -> ArrClient:
    return ArrClient(
        sonarr_url=os.environ.get("SONARR_URL", "http://sonarr:8989"),
        sonarr_key=os.environ.get("SONARR_API_KEY", ""),
        radarr_url=os.environ.get("RADARR_URL", "http://radarr:7878"),
        radarr_key=os.environ.get("RADARR_API_KEY", ""),
    )
