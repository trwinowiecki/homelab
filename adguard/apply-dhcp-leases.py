#!/usr/bin/env python3
"""Merge static DHCP leases from dhcp-leases.yaml into AdGuard leases.json.

Self-contained (stdlib only) — pushed to CT 102 as
/usr/local/sbin/adguard-apply-dhcp-leases.py. AdGuard Home must be stopped
while this runs; otherwise the running process overwrites leases.json.

Desired static leases are upserted by MAC. Conflicting dynamic leases (same
MAC or IP) and obsolete static leases that share a managed hostname or MAC
are removed. Unrelated dynamic leases and unmanaged static leases are kept.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path


_MAC_RE = re.compile(r"^([0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}$")
_IP_RE = re.compile(r"^\d{1,3}(\.\d{1,3}){3}$")


def _norm_mac(mac: str) -> str:
    return mac.strip().lower()


def parse_desired(text: str) -> list[dict[str, str]]:
    """Parse a minimal dhcp-leases.yaml without PyYAML."""
    leases: list[dict[str, str]] = []
    current: dict[str, str] | None = None
    in_leases = False

    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped == "leases:":
            in_leases = True
            continue
        if not in_leases:
            continue
        if stripped.startswith("- "):
            if current:
                leases.append(current)
            current = {}
            rest = stripped[2:].strip()
            if rest and ":" in rest:
                key, _, val = rest.partition(":")
                current[key.strip()] = val.strip().strip("\"'")
            continue
        if current is None:
            raise SystemExit(f"unexpected line outside a lease entry: {stripped}")
        if ":" not in stripped:
            raise SystemExit(f"expected key: value, got: {stripped}")
        key, _, val = stripped.partition(":")
        current[key.strip()] = val.strip().strip("\"'")

    if current:
        leases.append(current)

    if not leases:
        raise SystemExit("dhcp-leases.yaml must list at least one entry under leases:")

    required = ("hostname", "mac", "ip")
    seen_mac: set[str] = set()
    seen_ip: set[str] = set()
    seen_host: set[str] = set()
    out: list[dict[str, str]] = []
    for i, entry in enumerate(leases, start=1):
        missing = [k for k in required if not entry.get(k)]
        if missing:
            raise SystemExit(f"lease #{i} missing fields: {', '.join(missing)}")
        hostname = entry["hostname"].strip()
        mac = _norm_mac(entry["mac"])
        ip = entry["ip"].strip()
        if not _MAC_RE.match(mac):
            raise SystemExit(f"lease #{i} invalid mac: {entry['mac']}")
        if not _IP_RE.match(ip):
            raise SystemExit(f"lease #{i} invalid ip: {ip}")
        if mac in seen_mac:
            raise SystemExit(f"duplicate mac in desired leases: {mac}")
        if ip in seen_ip:
            raise SystemExit(f"duplicate ip in desired leases: {ip}")
        if hostname in seen_host:
            raise SystemExit(f"duplicate hostname in desired leases: {hostname}")
        seen_mac.add(mac)
        seen_ip.add(ip)
        seen_host.add(hostname)
        out.append({"hostname": hostname, "mac": mac, "ip": ip})
    return out


def load_leases_db(path: Path) -> dict:
    if not path.is_file() or path.stat().st_size == 0:
        return {"version": 1, "leases": []}
    data = json.loads(path.read_text())
    if not isinstance(data, dict):
        raise SystemExit(f"{path} is not a leases.json object")
    leases = data.get("leases")
    if leases is None:
        data["leases"] = []
    elif not isinstance(leases, list):
        raise SystemExit(f"{path}: leases must be a list")
    data.setdefault("version", 1)
    return data


def merge_static_leases(
    existing: list[dict],
    desired: list[dict[str, str]],
) -> tuple[list[dict], dict[str, int]]:
    """Return updated leases list and a small stats dict."""
    managed_macs = {d["mac"] for d in desired}
    managed_hosts = {d["hostname"] for d in desired}
    managed_ips = {d["ip"] for d in desired}

    kept: list[dict] = []
    removed_dynamic = 0
    removed_static = 0
    for lease in existing:
        if not isinstance(lease, dict):
            continue
        mac = _norm_mac(str(lease.get("mac", "")))
        ip = str(lease.get("ip", "")).strip()
        hostname = str(lease.get("hostname", "")).strip()
        is_static = bool(lease.get("static"))

        conflicts = (
            mac in managed_macs
            or ip in managed_ips
            or hostname in managed_hosts
        )
        if conflicts:
            if is_static:
                removed_static += 1
            else:
                removed_dynamic += 1
            continue
        kept.append(lease)

    for d in desired:
        kept.append(
            {
                "expires": "",
                "ip": d["ip"],
                "hostname": d["hostname"],
                "mac": d["mac"],
                "static": True,
            }
        )

    kept.sort(key=lambda x: str(x.get("hostname", "")))
    return kept, {
        "desired": len(desired),
        "removed_dynamic": removed_dynamic,
        "removed_static": removed_static,
        "kept_other": len(kept) - len(desired),
    }


def apply_leases(desired_text: str, leases_path: Path, *, dry_run: bool = False) -> int:
    desired = parse_desired(desired_text)
    db = load_leases_db(leases_path)
    merged, stats = merge_static_leases(list(db.get("leases", [])), desired)
    db["leases"] = merged
    payload = json.dumps(db, indent=2) + "\n"

    print(
        "dhcp static leases: "
        f"desired={stats['desired']} "
        f"removed_dynamic={stats['removed_dynamic']} "
        f"removed_static={stats['removed_static']} "
        f"kept_other={stats['kept_other']}"
    )
    for d in desired:
        print(f"  {d['hostname']:16} {d['ip']:15} {d['mac']}")

    if dry_run:
        print(payload)
        return 0

    leases_path.parent.mkdir(parents=True, exist_ok=True)
    leases_path.write_text(payload)
    print(f"Updated {leases_path}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--desired",
        type=Path,
        required=True,
        help="Path to dhcp-leases.yaml",
    )
    parser.add_argument(
        "--leases",
        type=Path,
        required=True,
        help="Path to AdGuard data/leases.json",
    )
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    return apply_leases(args.desired.read_text(), args.leases, dry_run=args.dry_run)


if __name__ == "__main__":
    raise SystemExit(main())
