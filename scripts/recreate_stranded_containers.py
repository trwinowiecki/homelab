#!/usr/bin/env python3
"""Remove containers that Docker 29 left running with no network attachments.

A failed start while programming published ports (for example binding
LOCAL_DOCKER_IP before that address exists) can empty NetworkSettings.Networks.
Later starts then succeed with only loopback, so the process looks healthy
while nothing can reach it. Removing the container lets compose recreate it.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from typing import Any

BUILTIN_MODES = {"host", "none", "bridge", "default"}


def is_stranded(inspect: dict[str, Any]) -> bool:
    mode = str((inspect.get("HostConfig") or {}).get("NetworkMode") or "")
    if not mode or mode in BUILTIN_MODES or mode.startswith("container:"):
        return False
    networks = (inspect.get("NetworkSettings") or {}).get("Networks") or {}
    return len(networks) == 0


def container_name(inspect: dict[str, Any]) -> str:
    return str(inspect.get("Name") or "").lstrip("/")


def stranded_names(inspects: list[dict[str, Any]]) -> list[str]:
    return [container_name(item) for item in inspects if is_stranded(item) and container_name(item)]


def docker_inspect_all() -> list[dict[str, Any]]:
    ids = subprocess.check_output(["docker", "ps", "-aq"], text=True).split()
    if not ids:
        return []
    raw = subprocess.check_output(["docker", "inspect", *ids], text=True)
    data = json.loads(raw)
    if not isinstance(data, list):
        return []
    return data


def remove_containers(names: list[str]) -> None:
    if not names:
        return
    subprocess.check_call(["docker", "rm", "-f", *names])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print stranded container names without removing them",
    )
    args = parser.parse_args(argv)

    names = stranded_names(docker_inspect_all())
    if not names:
        print("no stranded containers")
        return 0
    for name in names:
        print(f"stranded: {name}")
    if args.dry_run:
        return 0
    remove_containers(names)
    print(f"removed {len(names)} stranded container(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
