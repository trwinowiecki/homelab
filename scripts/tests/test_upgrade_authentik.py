"""Tests for scripts/upgrade_authentik.py hop planning."""
from __future__ import annotations

import unittest
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

from upgrade_authentik import (  # noqa: E402
    remaining_hops,
    needs_legacy_media_mount,
    parse_version,
)


class TestUpgradeAuthentik(unittest.TestCase):
    def test_parse_version(self) -> None:
        self.assertEqual(parse_version("2025.10.2"), (2025, 10, 2))
        self.assertEqual(parse_version("ghcr.io/goauthentik/server:2026.11.1".split(":")[-1]), (2026, 11, 1))

    def test_hops_from_current_pin(self) -> None:
        self.assertEqual(
            remaining_hops("2025.10.2"),
            ["2025.10.4", "2025.12.6", "2026.2.7", "2026.5.10", "2026.8.7"],
        )

    def test_no_hops_when_already_final(self) -> None:
        self.assertEqual(remaining_hops("2026.11.1"), [])

    def test_fresh_install_skips_hops(self) -> None:
        self.assertEqual(remaining_hops(None), [])

    def test_legacy_media_mount_before_2025_12(self) -> None:
        self.assertTrue(needs_legacy_media_mount("2025.10.4"))
        self.assertFalse(needs_legacy_media_mount("2025.12.6"))
