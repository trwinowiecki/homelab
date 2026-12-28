#!/usr/bin/env python3
"""Tests for bootstrap HTTP helpers."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

from bootstrap.common import wait_http  # noqa: E402


class WaitHttpTests(unittest.TestCase):
    def test_retries_connection_reset(self) -> None:
        resp = mock.MagicMock()
        resp.status = 200
        resp.__enter__.return_value = resp
        resp.__exit__.return_value = False

        with mock.patch("urllib.request.urlopen") as urlopen:
            urlopen.side_effect = [
                ConnectionResetError(104, "Connection reset by peer"),
                resp,
            ]
            with mock.patch("time.sleep"):
                self.assertTrue(wait_http("http://example.invalid/ping", timeout_s=10))
            self.assertEqual(urlopen.call_count, 2)

    def test_retries_url_error(self) -> None:
        import urllib.error

        resp = mock.MagicMock()
        resp.status = 200
        resp.__enter__.return_value = resp
        resp.__exit__.return_value = False

        with mock.patch("urllib.request.urlopen") as urlopen:
            urlopen.side_effect = [
                urllib.error.URLError("timed out"),
                resp,
            ]
            with mock.patch("time.sleep"):
                self.assertTrue(wait_http("http://example.invalid/ping", timeout_s=10))


if __name__ == "__main__":
    unittest.main()
