#!/usr/bin/env python3
"""Mediamap: WinDirStat-style treemap with Sonarr/Radarr-aware delete."""
from __future__ import annotations

import json
import logging
import mimetypes
import os
import shutil
import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from mediamap_arr import (  # noqa: E402
    ArrClient,
    ArrIndex,
    assert_under_root,
    build_arr_index,
    client_from_env,
    plan_delete,
)
from mediamap_scan import (  # noqa: E402
    annotate_tree,
    largest_items,
    load_scan_cache,
    save_scan_cache,
    scan_tree,
)

log = logging.getLogger("mediamap")

CSRF_HEADER = "X-Mediamap-Confirm"
CSRF_VALUE = "1"
STATIC_DIR = Path(__file__).resolve().parent / "mediamap" / "static"


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


def audit(event: str, **fields: Any) -> None:
    payload = {"ts": _utcnow(), "event": event, **fields}
    sys.stdout.write(json.dumps(payload, sort_keys=True) + "\n")
    sys.stdout.flush()


class MediamapState:
    def __init__(
        self,
        *,
        media_root: Path,
        cache_path: Path,
        client: ArrClient | None,
        jellyfin_url: str = "",
        jellyfin_key: str = "",
        sonarr_ui: str = "",
        radarr_ui: str = "",
    ) -> None:
        self.media_root = media_root
        self.cache_path = cache_path
        self.client = client
        self.jellyfin_url = jellyfin_url.rstrip("/")
        self.jellyfin_key = jellyfin_key
        self.sonarr_ui = sonarr_ui.rstrip("/")
        self.radarr_ui = radarr_ui.rstrip("/")
        self.lock = threading.Lock()
        self.scanning = False
        self.last_error: str | None = None
        self.cache: dict[str, Any] | None = load_scan_cache(cache_path)
        self.index: ArrIndex | None = None

    def status(self) -> dict[str, Any]:
        return {
            "scanning": self.scanning,
            "last_error": self.last_error,
            "scanned_at": (self.cache or {}).get("scanned_at"),
            "root": str(self.media_root),
            "has_cache": self.cache is not None,
            "sonarr_ui": self.sonarr_ui,
            "radarr_ui": self.radarr_ui,
        }


def run_scan(state: MediamapState) -> None:
    with state.lock:
        if state.scanning:
            return
        state.scanning = True
        state.last_error = None
    audit("scan_start", root=str(state.media_root))
    try:
        tree = scan_tree(state.media_root)
        index: ArrIndex | None = None
        if state.client is not None:
            try:
                index = state.client.fetch_index()
            except Exception as exc:  # noqa: BLE001
                state.last_error = f"arr index failed: {exc}"
                audit("scan_arr_error", error=str(exc))
        if index is not None:
            annotate_tree(tree, index, media_root=str(state.media_root))
            state.index = index
        else:
            annotate_tree(
                tree,
                build_arr_index([], [], [], []),
                media_root=str(state.media_root),
            )

        payload = {
            "scanned_at": _utcnow(),
            "root": str(state.media_root),
            "tree": tree,
            "largest": largest_items(tree, limit=100),
        }
        save_scan_cache(state.cache_path, payload)
        state.cache = payload
        audit("scan_done", bytes=tree.get("size", 0), root=str(state.media_root))
    except Exception as exc:  # noqa: BLE001
        state.last_error = str(exc)
        audit("scan_error", error=str(exc))
    finally:
        with state.lock:
            state.scanning = False


def ensure_index(state: MediamapState) -> ArrIndex:
    if state.index is not None:
        return state.index
    if state.client is None:
        return build_arr_index([], [], [], [])
    try:
        index = state.client.fetch_index()
    except Exception as exc:  # noqa: BLE001
        state.last_error = f"arr index failed: {exc}"
        audit("arr_index_error", error=str(exc))
        raise
    state.index = index
    return index


def fs_delete(path: str, media_root: str) -> None:
    target = assert_under_root(path, media_root)
    if not target.exists():
        return
    if target.is_dir():
        shutil.rmtree(target)
    else:
        target.unlink()


def jellyfin_refresh(state: MediamapState) -> None:
    if not state.jellyfin_url or not state.jellyfin_key:
        return
    import urllib.request

    req = urllib.request.Request(
        f"{state.jellyfin_url}/Library/Refresh",
        method="POST",
        headers={"X-Emby-Token": state.jellyfin_key},
    )
    try:
        urllib.request.urlopen(req, timeout=30).read()
        audit("jellyfin_refresh_ok")
    except Exception as exc:  # noqa: BLE001
        audit("jellyfin_refresh_error", error=str(exc))


def _find_size(node: dict[str, Any], path: str) -> int | None:
    if node.get("path") == path:
        return int(node.get("size") or 0)
    for child in node.get("children") or []:
        found = _find_size(child, path)
        if found is not None:
            return found
    return None


def start_scan_thread(state: MediamapState) -> bool:
    with state.lock:
        if state.scanning:
            return False
    threading.Thread(target=run_scan, args=(state,), daemon=True).start()
    return True


class MediamapHandler(BaseHTTPRequestHandler):
    state: MediamapState
    server_version = "mediamap/1.0"

    def log_message(self, fmt: str, *args: Any) -> None:
        path = urlparse(self.path).path
        sys.stderr.write("%s - %s %s\n" % (self.address_string(), self.command, path))

    def _send(self, status: int, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_json(self, status: int, payload: Any) -> None:
        body = (json.dumps(payload) + "\n").encode("utf-8")
        self._send(status, body, "application/json; charset=utf-8")

    def _read_json(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b"{}"
        if not raw:
            return {}
        data = json.loads(raw.decode("utf-8"))
        if not isinstance(data, dict):
            raise ValueError("JSON body must be an object")
        return data

    def _csrf_ok(self) -> bool:
        return self.headers.get(CSRF_HEADER) == CSRF_VALUE

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if path == "/":
            index = STATIC_DIR / "index.html"
            data = index.read_bytes()
            self._send(200, data, "text/html; charset=utf-8")
            return
        if path.startswith("/static/"):
            rel = path[len("/static/") :]
            if ".." in rel or rel.startswith("/"):
                self._send_json(400, {"error": "bad path"})
                return
            file_path = (STATIC_DIR / rel).resolve()
            try:
                file_path.relative_to(STATIC_DIR.resolve())
            except ValueError:
                self._send_json(400, {"error": "bad path"})
                return
            if not file_path.is_file():
                self._send_json(404, {"error": "not found"})
                return
            ctype = mimetypes.guess_type(str(file_path))[0] or "application/octet-stream"
            self._send(200, file_path.read_bytes(), ctype)
            return
        if path == "/api/status":
            self._send_json(200, self.state.status())
            return
        if path == "/api/tree":
            if self.state.cache is None:
                self._send_json(
                    503,
                    {"error": "no scan cache yet", "status": self.state.status()},
                )
                return
            self._send_json(
                200,
                {
                    "scanned_at": self.state.cache.get("scanned_at"),
                    "root": self.state.cache.get("root"),
                    "tree": self.state.cache.get("tree"),
                    "largest": self.state.cache.get("largest") or [],
                    "status": self.state.status(),
                },
            )
            return
        self._send_json(404, {"error": "not found"})

    def do_POST(self) -> None:
        path = urlparse(self.path).path
        if path == "/api/rescan":
            if not self._csrf_ok():
                self._send_json(403, {"error": "missing confirm header"})
                return
            queued = start_scan_thread(self.state)
            audit("rescan_requested", queued=queued)
            self._send_json(200, {"status": self.state.status(), "queued": queued})
            return

        if path == "/api/preview":
            try:
                body = self._read_json()
            except (ValueError, json.JSONDecodeError) as exc:
                self._send_json(400, {"error": str(exc)})
                return
            target = body.get("path")
            if not target or not isinstance(target, str):
                self._send_json(400, {"error": "path required"})
                return
            try:
                assert_under_root(target, str(self.state.media_root))
            except ValueError as exc:
                self._send_json(400, {"error": str(exc)})
                return
            try:
                index = ensure_index(self.state)
                path_bytes = 0
                is_dir = Path(target).is_dir() if Path(target).exists() else False
                if self.state.cache and self.state.cache.get("tree"):
                    cached = _find_size(self.state.cache["tree"], target)
                    if cached is not None:
                        path_bytes = cached
                plan = plan_delete(
                    target,
                    index,
                    media_root=str(self.state.media_root),
                    path_bytes=path_bytes,
                    is_dir=is_dir,
                )
            except ValueError as exc:
                self._send_json(400, {"error": str(exc)})
                return
            except Exception as exc:  # noqa: BLE001
                audit("preview_error", path=target, error=str(exc))
                self._send_json(500, {"error": str(exc)})
                return
            self._send_json(200, plan.to_dict())
            return

        if path == "/api/delete":
            if not self._csrf_ok():
                self._send_json(403, {"error": "missing confirm header"})
                return
            try:
                body = self._read_json()
            except (ValueError, json.JSONDecodeError) as exc:
                self._send_json(400, {"error": str(exc)})
                return
            target = body.get("path")
            if not target or not isinstance(target, str):
                self._send_json(400, {"error": "path required"})
                return
            try:
                index = ensure_index(self.state)
                plan = plan_delete(
                    target,
                    index,
                    media_root=str(self.state.media_root),
                    path_bytes=int(body.get("bytes") or 0),
                    is_dir=bool(body.get("is_dir")),
                )
            except ValueError as exc:
                self._send_json(400, {"error": str(exc)})
                return
            except Exception as exc:  # noqa: BLE001
                audit("delete_plan_error", path=target, error=str(exc))
                self._send_json(500, {"error": str(exc)})
                return

            audit(
                "delete_start",
                path=plan.path,
                kind=plan.kind,
                match_kind=plan.match_kind,
                bytes=plan.bytes,
                title=plan.title,
            )
            try:
                if plan.kind == "arr":
                    if self.state.client is None:
                        self._send_json(500, {"error": "arr client not configured"})
                        return
                    self.state.client.execute_plan(plan)
                else:
                    if body.get("confirm_fs") is not True:
                        self._send_json(
                            400,
                            {
                                "error": "unmanaged path requires confirm_fs: true",
                                "plan": plan.to_dict(),
                            },
                        )
                        return
                    fs_delete(plan.path, str(self.state.media_root))
            except Exception as exc:  # noqa: BLE001
                audit("delete_error", path=plan.path, error=str(exc))
                self._send_json(500, {"error": str(exc)})
                return

            audit("delete_done", path=plan.path, kind=plan.kind, bytes=plan.bytes)
            jellyfin_refresh(self.state)
            start_scan_thread(self.state)
            self._send_json(200, {"ok": True, "plan": plan.to_dict()})
            return

        self._send_json(404, {"error": "not found"})


def nightly_loop(state: MediamapState, hour: int = 3) -> None:
    while True:
        now = datetime.now().astimezone()
        target = now.replace(hour=hour, minute=0, second=0, microsecond=0)
        if target <= now:
            target = target + timedelta(days=1)
        time.sleep(max(1.0, (target - now).total_seconds()))
        start_scan_thread(state)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    media_root = Path(os.environ.get("MEDIAMAP_MEDIA_ROOT", "/data"))
    cache_path = Path(os.environ.get("MEDIAMAP_CACHE", "/config/scan.json"))
    host = os.environ.get("MEDIAMAP_HOST", "0.0.0.0")
    port = int(os.environ.get("MEDIAMAP_PORT", "9927"))
    scan_on_start = os.environ.get("MEDIAMAP_SCAN_ON_START", "1") not in (
        "0",
        "false",
        "False",
    )

    client: ArrClient | None
    try:
        client = client_from_env()
        if not client.sonarr_key or not client.radarr_key:
            log.warning("SONARR_API_KEY/RADARR_API_KEY missing; arr matching disabled")
            client = None
    except Exception as exc:  # noqa: BLE001
        log.warning("arr client init failed: %s", exc)
        client = None

    state = MediamapState(
        media_root=media_root,
        cache_path=cache_path,
        client=client,
        jellyfin_url=os.environ.get("JELLYFIN_URL", ""),
        jellyfin_key=os.environ.get("JELLYFIN_API_KEY", ""),
        sonarr_ui=os.environ.get("SONARR_UI_URL", ""),
        radarr_ui=os.environ.get("RADARR_UI_URL", ""),
    )
    MediamapHandler.state = state

    if scan_on_start or state.cache is None:
        start_scan_thread(state)
    threading.Thread(target=nightly_loop, args=(state,), daemon=True).start()

    audit("server_start", host=host, port=port, media_root=str(media_root))
    httpd = ThreadingHTTPServer((host, port), MediamapHandler)
    log.info("mediamap listening on %s:%s", host, port)
    httpd.serve_forever()


if __name__ == "__main__":
    main()
