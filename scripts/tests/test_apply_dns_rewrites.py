"""Tests for adguard/apply-dns-rewrites.py."""

from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "adguard" / "apply-dns-rewrites.py"

spec = importlib.util.spec_from_file_location("apply_dns_rewrites", SCRIPT)
assert spec and spec.loader
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

parse_desired = mod.parse_desired
render_rewrites = mod.render_rewrites
replace_filtering_rewrites_block = mod.replace_filtering_rewrites_block


class ApplyDnsRewritesTests(unittest.TestCase):
    def test_parse_desired(self) -> None:
        text = (
            "domain: home.example.com\n"
            "target: 10.0.0.1\n"
            "rewrites:\n"
            "  - \"*.home.example.com\"\n"
            "  - sonarr.home.example.com\n"
            "  - radarr\n"
        )
        domain, target, hosts = parse_desired(text)
        self.assertEqual(domain, "home.example.com")
        self.assertEqual(target, "10.0.0.1")
        self.assertEqual(
            hosts,
            [
                ("*.home.example.com", None),
                ("sonarr.home.example.com", None),
                ("radarr", None),
            ],
        )

    def test_parse_desired_with_per_host_answer(self) -> None:
        text = (
            "domain: home.example.com\n"
            "target: 10.0.0.1\n"
            "rewrites:\n"
            "  - \"*.home.example.com\"\n"
            "  - domain: deployer.home.example.com\n"
            "    answer: 10.0.0.5\n"
            "  - sonarr\n"
        )
        _domain, _target, hosts = parse_desired(text)
        self.assertEqual(
            hosts,
            [
                ("*.home.example.com", None),
                ("deployer.home.example.com", "10.0.0.5"),
                ("sonarr", None),
            ],
        )

    def test_render_wildcard_fqdn(self) -> None:
        block = render_rewrites(
            "home.example.com",
            "10.0.0.1",
            [("*.home.example.com", None), ("sonarr", None)],
        )
        self.assertIn('domain: "*.home.example.com"', block)
        self.assertIn("domain: sonarr.home.example.com", block)
        self.assertNotIn("domain: *.home.example.com\n", block)

    def test_render_per_host_answer(self) -> None:
        block = render_rewrites(
            "home.example.com",
            "10.0.0.1",
            [("deployer.home.example.com", "10.0.0.5"), ("sonarr", None)],
        )
        self.assertIn("domain: deployer.home.example.com", block)
        self.assertIn("answer: 10.0.0.5", block)
        self.assertIn("domain: sonarr.home.example.com", block)
        self.assertIn("answer: 10.0.0.1", block)

    def test_render_and_replace_filtering_block(self) -> None:
        block = render_rewrites("home.example.com", "10.0.0.1", [("sonarr", None)])
        config = (
            "filtering:\n"
            "  blocking_mode: default\n"
            "  rewrites: []\n"
            "  safe_fs_patterns:\n"
            "    - /opt/AdGuardHome/userfilters/*\n"
        )
        updated = replace_filtering_rewrites_block(config, block)
        self.assertIn("domain: sonarr.home.example.com", updated)
        self.assertIn("answer: 10.0.0.1", updated)
        self.assertIn("enabled: true", updated)
        self.assertNotIn("rewrites: []", updated)

    def test_replace_existing_block_keeps_next_key_on_own_line(self) -> None:
        existing = render_rewrites(
            "home.example.com",
            "10.0.0.1",
            [("sonarr", None)],
        )
        config = (
            "filtering:\n"
            "  blocking_mode: default\n"
            f"{existing}"
            "  safe_fs_patterns:\n"
            "    - /opt/AdGuardHome/userfilters/*\n"
        )
        new_block = render_rewrites(
            "home.example.com",
            "10.0.0.1",
            [("sonarr", None), ("deployer.home.example.com", "10.0.0.5")],
        )
        updated = replace_filtering_rewrites_block(config, new_block)
        self.assertIn("\n  safe_fs_patterns:\n", updated)
        self.assertNotIn("enabled: true  safe_fs_patterns:", updated)
        self.assertIn("domain: deployer.home.example.com", updated)


if __name__ == "__main__":
    unittest.main()
