#!/usr/bin/env python3
"""Unmonitor anime items that already have JA/ZH/KO + EN audio tracks.

TRaSH Anime Dual Audio scores release titles only. A dual-audio file whose
title lacks the tag scores 0 and can be replaced by a Japanese-only WEB Tier
release. Once mediaInfo confirms English plus an original-language track, stop
monitoring so Sonarr/Radarr leave the file alone.

Re-monitor an episode/movie in the UI if you want Sonarr/Radarr to search again.
"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.error
from pathlib import Path

def _scripts_dirs() -> list[Path]:
    here = Path(__file__).resolve()
    candidates = [
        here.parent,  # /mnt/config/scripts when run from the synced copy
        Path("/mnt/config/scripts"),
        here.parents[1] / "scripts",  # repo checkout: <root>/scripts/<file>
    ]
    seen: set[Path] = set()
    out: list[Path] = []
    for path in candidates:
        if path in seen:
            continue
        seen.add(path)
        if (path / "bootstrap" / "common.py").is_file():
            out.append(path)
    return out


_SCRIPTS = _scripts_dirs()
if not _SCRIPTS:
    raise SystemExit(
        "lock_dual_audio: cannot find scripts/bootstrap (expected /mnt/config/scripts)"
    )
sys.path.insert(0, str(_SCRIPTS[0]))

from bootstrap.common import request_json, request_raw, resolved_api_keys, service_url  # noqa: E402


ANIME_PROFILE_SUFFIX = "(Anime)"
ORIGINAL_AUDIO = frozenset({"jpn", "zho", "kor", "chi", "cmn"})
ENGLISH_AUDIO = frozenset({"eng"})


def audio_codes(media_info: dict | None) -> set[str]:
    """Normalize mediaInfo.audioLanguages (e.g. 'eng/eng/jpn') into ISO codes."""
    if not media_info:
        return set()
    raw = media_info.get("audioLanguages") or ""
    if isinstance(raw, list):
        parts = raw
    else:
        parts = str(raw).replace(",", "/").split("/")
    return {p.strip().lower() for p in parts if p and str(p).strip()}


def is_dual_audio(media_info: dict | None) -> bool:
    codes = audio_codes(media_info)
    return bool(codes & ENGLISH_AUDIO) and bool(codes & ORIGINAL_AUDIO)


def anime_profile_ids(profiles: list[dict]) -> set[int]:
    return {
        int(p["id"])
        for p in profiles
        if isinstance(p.get("id"), int)
        and str(p.get("name") or "").endswith(ANIME_PROFILE_SUFFIX)
    }


def get_json(base: str, api_key: str, path: str) -> object:
    return request_json("GET", f"{base}{path}", api_key=api_key)


def put_json(base: str, api_key: str, path: str, body: dict | list) -> tuple[int, str]:
    status, raw = request_raw(
        "PUT",
        f"{base}{path}",
        headers={"X-Api-Key": api_key, "Content-Type": "application/json"},
        body=json.dumps(body).encode(),
    )
    text = raw.decode("utf-8", errors="replace") if isinstance(raw, (bytes, bytearray)) else str(raw)
    return status, text



def lock_sonarr(base: str, api_key: str, *, dry_run: bool) -> int:
    profiles = get_json(base, api_key, "/api/v3/qualityprofile")
    if not isinstance(profiles, list):
        print("sonarr: no quality profiles", file=sys.stderr)
        return 0
    anime_ids = anime_profile_ids(profiles)
    if not anime_ids:
        print("sonarr: no (Anime) quality profiles")
        return 0

    series = get_json(base, api_key, "/api/v3/series")
    if not isinstance(series, list):
        print("sonarr: no series", file=sys.stderr)
        return 0

    locked = 0
    for show in series:
        if show.get("qualityProfileId") not in anime_ids:
            continue
        series_id = show.get("id")
        title = show.get("title") or f"series:{series_id}"
        if series_id is None:
            continue
        episodes = get_json(base, api_key, f"/api/v3/episode?seriesId={series_id}")
        files = get_json(base, api_key, f"/api/v3/episodefile?seriesId={series_id}")
        if not isinstance(episodes, list) or not isinstance(files, list):
            continue
        by_file = {f["id"]: f for f in files if isinstance(f.get("id"), int)}
        to_lock: list[int] = []
        for ep in episodes:
            if not ep.get("monitored") or not ep.get("hasFile"):
                continue
            fid = ep.get("episodeFileId")
            f = by_file.get(fid) if isinstance(fid, int) else None
            if not f or not is_dual_audio(f.get("mediaInfo")):
                continue
            eid = ep.get("id")
            if not isinstance(eid, int):
                continue
            season = ep.get("seasonNumber")
            number = ep.get("episodeNumber")
            audio = (f.get("mediaInfo") or {}).get("audioLanguages")
            label = f"{title} S{season:02}E{number:02} audio={audio}"
            if dry_run:
                print(f"sonarr: would unmonitor {label}")
            else:
                print(f"sonarr: unmonitor {label}")
            to_lock.append(eid)
        if not to_lock:
            continue
        if dry_run:
            locked += len(to_lock)
            continue
        status, raw = put_json(
            base,
            api_key,
            "/api/v3/episode/monitor",
            {"episodeIds": to_lock, "monitored": False},
        )
        if status not in (200, 202):
            print(
                f"sonarr: ERROR unmonitor {title} HTTP {status}: {raw[:200]}",
                file=sys.stderr,
            )
            continue
        locked += len(to_lock)
    return locked


def lock_radarr(base: str, api_key: str, *, dry_run: bool) -> int:
    profiles = get_json(base, api_key, "/api/v3/qualityprofile")
    if not isinstance(profiles, list):
        print("radarr: no quality profiles", file=sys.stderr)
        return 0
    anime_ids = anime_profile_ids(profiles)
    if not anime_ids:
        print("radarr: no (Anime) quality profiles")
        return 0

    movies = get_json(base, api_key, "/api/v3/movie")
    if not isinstance(movies, list):
        print("radarr: no movies", file=sys.stderr)
        return 0

    to_lock: list[int] = []
    for movie in movies:
        if movie.get("qualityProfileId") not in anime_ids:
            continue
        if not movie.get("monitored") or not movie.get("hasFile"):
            continue
        movie_file = movie.get("movieFile") or {}
        # /api/v3/movie may omit mediaInfo; fetch file when needed.
        media_info = movie_file.get("mediaInfo")
        if media_info is None and isinstance(movie_file.get("id"), int):
            detail = get_json(base, api_key, f"/api/v3/moviefile/{movie_file['id']}")
            if isinstance(detail, dict):
                media_info = detail.get("mediaInfo")
        if not is_dual_audio(media_info):
            continue
        mid = movie.get("id")
        if not isinstance(mid, int):
            continue
        title = movie.get("title") or f"movie:{mid}"
        audio = (media_info or {}).get("audioLanguages")
        label = f"{title} audio={audio}"
        if dry_run:
            print(f"radarr: would unmonitor {label}")
        else:
            print(f"radarr: unmonitor {label}")
        to_lock.append(mid)

    if not to_lock:
        return 0
    if dry_run:
        return len(to_lock)

    status, raw = put_json(
        base,
        api_key,
        "/api/v3/movie/editor",
        {"movieIds": to_lock, "monitored": False},
    )
    if status not in (200, 202):
        print(f"radarr: ERROR movie/editor HTTP {status}: {raw[:200]}", file=sys.stderr)
        return 0
    return len(to_lock)


def run(env_file: Path, *, dry_run: bool) -> int:
    keys = resolved_api_keys(env_file)
    total = 0

    sonarr_key = keys.get("SONARR_API_KEY", "")
    if sonarr_key:
        base = service_url(env_file, "WEBUI_PORT_SONARR", 8989)
        try:
            total += lock_sonarr(base, sonarr_key, dry_run=dry_run)
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, json.JSONDecodeError) as exc:
            print(f"sonarr: ERROR {exc}", file=sys.stderr)
    else:
        print("skip sonarr: missing SONARR_API_KEY")

    radarr_key = keys.get("RADARR_API_KEY", "")
    if radarr_key:
        base = service_url(env_file, "WEBUI_PORT_RADARR", 7878)
        try:
            total += lock_radarr(base, radarr_key, dry_run=dry_run)
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, json.JSONDecodeError) as exc:
            print(f"radarr: ERROR {exc}", file=sys.stderr)
    else:
        print("skip radarr: missing RADARR_API_KEY")

    action = "would lock" if dry_run else "locked"
    print(f"{action} {total} item(s)")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--env-file",
        type=Path,
        default=Path("/mnt/config/.env"),
        help="Path to compose .env (default: /mnt/config/.env)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print what would be unmonitored without changing anything",
    )
    args = parser.parse_args(argv)
    return run(args.env_file, dry_run=args.dry_run)


if __name__ == "__main__":
    raise SystemExit(main())
