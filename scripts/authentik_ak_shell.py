"""Run Authentik `ak shell` on CT 100 without putting tokens in argv."""

from __future__ import annotations

import shlex
import subprocess
import sys


def remote_ak_shell_inner(compose_dir: str, env_name: str, shell_script: str) -> str:
    """Return a bash -lc script that reads KEY=value on stdin and runs ak shell.

    Docker Compose v5 `exec` has no `--env-file`. `-e VAR` copies VAR from the
    CT 100 process environment, so the token never appears in ssh/pct/docker argv.
    """
    return (
        "set -euo pipefail && "
        "IFS= read -r envline && "
        'key=${envline%%=*} && val=${envline#*=} && '
        'export "$key=$val" && '
        f"cd {shlex.quote(compose_dir)} && "
        f"docker compose exec -T -e {shlex.quote(env_name)} "
        "authentik-server ak shell -c "
        + shlex.quote(shell_script.strip())
    )


def sync_ak_shell_remote(
    pve_ssh: str,
    ct_id: str,
    compose_dir: str,
    env_name: str,
    token: str,
    shell_script: str,
) -> int:
    inner = remote_ak_shell_inner(compose_dir, env_name, shell_script)
    result = subprocess.run(
        ["ssh", pve_ssh, f"pct exec {ct_id} -- bash -lc {shlex.quote(inner)}"],
        input=f"{env_name}={token}\n",
        text=True,
        capture_output=True,
    )
    if result.stdout:
        print(result.stdout.strip())
    if result.returncode != 0:
        err = result.stderr or ""
        if token:
            err = err.replace(token, "<token>")
        if err.strip():
            print(err.strip(), file=sys.stderr)
    return result.returncode
