#!/usr/bin/env python3
"""Tests for mediamap HTTP helpers (path delete + CSRF)."""
from __future__ import annotations

import json
import sys
import tempfile
import threading
import unittest
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

from mediamap_arr import build_arr_index  # noqa: E402
from mediamap_server import (  # noqa: E402
    CSRF_HEADER,
    MediamapHandler,
    MediamapState,
    fs_delete,
)


class FsDeleteTests(unittest.TestCase):
    def test_deletes_file_under_root(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "media"
            root.mkdir()
            f = root / "x.bin"
            f.write_bytes(b"hi")
            fs_delete(str(f), str(root))
            self.assertFalse(f.exists())

    def test_rejects_outside(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "media"
            root.mkdir()
            outside = Path(tmp) / "other.txt"
            outside.write_text("nope")
            with self.assertRaises(ValueError):
                fs_delete(str(outside), str(root))


class AppCsrfTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name) / "media"
        root.mkdir()
        (root / "books").mkdir()
        (root / "books" / "a.epub").write_bytes(b"x" * 10)
        self.state = MediamapState(
            media_root=root,
            cache_path=Path(self.tmp.name) / "scan.json",
            client=None,
        )
        self.state.index = build_arr_index([], [], [], [])
        self.state.cache = {
            "scanned_at": "2026-01-01T00:00:00+00:00",
            "root": str(root),
            "tree": {
                "name": "media",
                "path": str(root),
                "size": 10,
                "is_dir": True,
                "children": [],
            },
            "largest": [],
        }
        MediamapHandler.state = self.state
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), MediamapHandler)
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()
        self.tmp.cleanup()

    def _request(
        self,
        method: str,
        path: str,
        body: dict | None = None,
        headers: dict | None = None,
    ) -> tuple[int, dict]:
        conn = HTTPConnection("127.0.0.1", self.port, timeout=5)
        payload = None if body is None else json.dumps(body).encode("utf-8")
        hdrs = {"Content-Type": "application/json"}
        if headers:
            hdrs.update(headers)
        conn.request(method, path, body=payload, headers=hdrs)
        resp = conn.getresponse()
        data = json.loads(resp.read().decode("utf-8"))
        conn.close()
        return resp.status, data

    def test_rescan_requires_header(self) -> None:
        status, data = self._request("POST", "/api/rescan", {})
        self.assertEqual(status, 403)
        self.assertIn("confirm", data["error"])

    def test_delete_requires_header(self) -> None:
        status, _data = self._request(
            "POST",
            "/api/delete",
            {"path": str(self.state.media_root / "books"), "confirm_fs": True},
        )
        self.assertEqual(status, 403)

    def test_status_ok(self) -> None:
        status, data = self._request("GET", "/api/status")
        self.assertEqual(status, 200)
        self.assertTrue(data["has_cache"])

    def test_rescan_with_header(self) -> None:
        status, data = self._request(
            "POST",
            "/api/rescan",
            {},
            headers={CSRF_HEADER: "1"},
        )
        self.assertEqual(status, 200)
        self.assertIn("queued", data)


if __name__ == "__main__":
    unittest.main()
