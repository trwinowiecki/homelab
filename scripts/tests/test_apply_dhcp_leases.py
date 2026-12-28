"""Tests for adguard/apply-dhcp-leases.py."""

from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "adguard" / "apply-dhcp-leases.py"

spec = importlib.util.spec_from_file_location("apply_dhcp_leases", SCRIPT)
assert spec and spec.loader
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

parse_desired = mod.parse_desired
merge_static_leases = mod.merge_static_leases
apply_leases = mod.apply_leases


DESIRED = """\
leases:
  - hostname: deployer
    mac: BC:24:11:3C:A7:38
    ip: 192.168.1.205
  - hostname: arrstack
    mac: BC:24:11:BD:59:9B
    ip: 192.168.1.201
"""


class ApplyDhcpLeasesTests(unittest.TestCase):
    def test_parse_desired_normalizes_mac(self) -> None:
        leases = parse_desired(DESIRED)
        self.assertEqual(len(leases), 2)
        self.assertEqual(leases[0]["mac"], "bc:24:11:3c:a7:38")
        self.assertEqual(leases[0]["hostname"], "deployer")
        self.assertEqual(leases[1]["ip"], "192.168.1.201")

    def test_parse_rejects_duplicate_ip(self) -> None:
        with self.assertRaises(SystemExit):
            parse_desired(
                "leases:\n"
                "  - hostname: a\n"
                "    mac: AA:BB:CC:DD:EE:01\n"
                "    ip: 10.0.0.1\n"
                "  - hostname: b\n"
                "    mac: AA:BB:CC:DD:EE:02\n"
                "    ip: 10.0.0.1\n"
            )

    def test_merge_promotes_dynamic_and_drops_stale_static(self) -> None:
        existing = [
            {
                "expires": "2026-11-26T11:04:55-05:00",
                "ip": "192.168.1.167",
                "hostname": "deployer",
                "mac": "bc:24:11:3c:a7:38",
                "static": False,
            },
            {
                "expires": "",
                "ip": "192.168.1.203",
                "hostname": "jellyfin",
                "mac": "bc:24:11:cf:32:17",
                "static": True,
            },
            {
                "expires": "2026-11-26T12:00:00-05:00",
                "ip": "192.168.1.150",
                "hostname": "phone",
                "mac": "11:22:33:44:55:66",
                "static": False,
            },
            {
                "expires": "",
                "ip": "192.168.1.201",
                "hostname": "arrstack",
                "mac": "bc:24:11:bd:59:9b",
                "static": True,
            },
        ]
        desired = parse_desired(DESIRED)
        # Also manage jellyfin-docker so stale "jellyfin" hostname is not pruned by hostname
        # unless listed — stale static with unmanaged hostname stays unless MAC/IP conflicts.
        merged, stats = merge_static_leases(existing, desired)
        hostnames = {x["hostname"] for x in merged}
        self.assertIn("deployer", hostnames)
        self.assertIn("arrstack", hostnames)
        self.assertIn("phone", hostnames)
        self.assertIn("jellyfin", hostnames)  # unmanaged static preserved
        deployer = next(x for x in merged if x["hostname"] == "deployer")
        self.assertEqual(deployer["ip"], "192.168.1.205")
        self.assertTrue(deployer["static"])
        self.assertEqual(deployer["expires"], "")
        self.assertEqual(stats["removed_dynamic"], 1)
        self.assertEqual(stats["removed_static"], 1)  # old arrstack replaced

    def test_merge_removes_stale_static_by_managed_hostname(self) -> None:
        existing = [
            {
                "expires": "",
                "ip": "192.168.1.203",
                "hostname": "jellyfin-docker",
                "mac": "bc:24:11:cf:32:17",
                "static": True,
            }
        ]
        desired = [
            {
                "hostname": "jellyfin-docker",
                "mac": "bc:24:11:a4:10:04",
                "ip": "192.168.1.204",
            }
        ]
        merged, stats = merge_static_leases(existing, desired)
        self.assertEqual(len(merged), 1)
        self.assertEqual(merged[0]["mac"], "bc:24:11:a4:10:04")
        self.assertEqual(merged[0]["ip"], "192.168.1.204")
        self.assertEqual(stats["removed_static"], 1)

    def test_apply_writes_leases_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "leases.json"
            path.write_text(
                json.dumps(
                    {
                        "version": 1,
                        "leases": [
                            {
                                "expires": "2026-11-26T11:04:55-05:00",
                                "ip": "192.168.1.167",
                                "hostname": "deployer",
                                "mac": "bc:24:11:3c:a7:38",
                                "static": False,
                            }
                        ],
                    }
                )
            )
            rc = apply_leases(DESIRED, path, dry_run=False)
            self.assertEqual(rc, 0)
            data = json.loads(path.read_text())
            self.assertEqual(data["version"], 1)
            by_host = {x["hostname"]: x for x in data["leases"]}
            self.assertTrue(by_host["deployer"]["static"])
            self.assertEqual(by_host["deployer"]["ip"], "192.168.1.205")
            self.assertEqual(by_host["arrstack"]["ip"], "192.168.1.201")


if __name__ == "__main__":
    unittest.main()
