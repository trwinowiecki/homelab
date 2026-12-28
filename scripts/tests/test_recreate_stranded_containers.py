#!/usr/bin/env python3
"""Detect Docker containers left with no network after a failed start."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

from recreate_stranded_containers import is_stranded, stranded_names  # noqa: E402


def inspect(
    name: str,
    mode: str,
    networks: dict | None,
    *,
    status: str = "running",
) -> dict:
    return {
        "Name": f"/{name}",
        "HostConfig": {"NetworkMode": mode},
        "NetworkSettings": {"Networks": networks if networks is not None else {}},
        "State": {"Status": status},
    }


class StrandedContainerTests(unittest.TestCase):
    def test_named_network_with_empty_attachments_is_stranded(self) -> None:
        self.assertTrue(is_stranded(inspect("seerr", "mediastack", {})))

    def test_named_network_with_attachment_is_not_stranded(self) -> None:
        self.assertFalse(
            is_stranded(inspect("sonarr", "mediastack", {"mediastack": {"IPAddress": "172.28.10.8"}}))
        )

    def test_shared_netns_container_is_not_stranded(self) -> None:
        self.assertFalse(is_stranded(inspect("qbittorrent", "container:abc123", {})))

    def test_host_network_is_not_stranded(self) -> None:
        self.assertFalse(is_stranded(inspect("newt", "host", {"host": {}})))

    def test_bridge_mode_is_not_stranded(self) -> None:
        self.assertFalse(is_stranded(inspect("legacy", "bridge", {})))

    def test_stranded_names_returns_container_names(self) -> None:
        names = stranded_names(
            [
                inspect("seerr", "mediastack", {}),
                inspect("sonarr", "mediastack", {"mediastack": {}}),
                inspect("qbittorrent", "container:gluetun", {}),
                inspect("authentik-server", "identity", {}),
            ]
        )
        self.assertEqual(names, ["seerr", "authentik-server"])


if __name__ == "__main__":
    unittest.main()
