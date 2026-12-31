#!/usr/bin/env python3
"""Sync Jellyfin LDAP bind password into Authentik's ldap_service_account."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from authentik_ak_shell import sync_ak_shell_remote  # noqa: E402
from identity_oauth import is_placeholder, load_env  # noqa: E402

SHELL_SCRIPT = """
import os
from authentik.core.models import User, Token
from authentik.stages.password.models import PasswordDevice

token = os.environ["LDAP_JELLYFIN_BIND_TOKEN"]
user = User.objects.filter(username="ldap_service_account").first()
if not user:
    raise SystemExit("ldap_service_account missing")
PasswordDevice.set_password(user, token)
Token.objects.update_or_create(
    identifier="jellyfin-ldap-bind",
    defaults={
        "user": user,
        "intent": "app_password",
        "key": token,
    },
)
print("jellyfin ldap bind password synced")
"""


def sync_remote(pve_ssh: str, ct_id: str, compose_dir: str, token: str) -> int:
    return sync_ak_shell_remote(
        pve_ssh,
        ct_id,
        compose_dir,
        "LDAP_JELLYFIN_BIND_TOKEN",
        token,
        SHELL_SCRIPT,
    )


def sync_local(compose_dir: Path, token: str) -> int:
    os.environ["LDAP_JELLYFIN_BIND_TOKEN"] = token
    result = subprocess.run(
        [
            "docker",
            "compose",
            "exec",
            "-T",
            "-e",
            "LDAP_JELLYFIN_BIND_TOKEN",
            "authentik-server",
            "ak",
            "shell",
            "-c",
            SHELL_SCRIPT.strip(),
        ],
        cwd=compose_dir,
        text=True,
        capture_output=True,
    )
    if result.stdout:
        print(result.stdout.strip())
    return result.returncode


def main() -> int:
    parser = argparse.ArgumentParser(description="Sync Jellyfin LDAP bind password into Authentik.")
    parser.add_argument("--identity-env", type=Path, default=ROOT / "identity" / ".env")
    parser.add_argument("--local", action="store_true")
    parser.add_argument("--pve-ssh", default="root@192.168.1.200")
    parser.add_argument("--ct", default="100")
    parser.add_argument("--compose-dir", default="/mnt/config/identity")
    args = parser.parse_args()

    token = load_env(args.identity_env).get("LDAP_JELLYFIN_BIND_TOKEN", "")
    if is_placeholder(token):
        print("skip jellyfin ldap bind sync: LDAP_JELLYFIN_BIND_TOKEN unset")
        return 0

    if args.local:
        return sync_local(ROOT / "identity", token)
    return sync_remote(args.pve_ssh, args.ct, args.compose_dir, token)


if __name__ == "__main__":
    raise SystemExit(main())
