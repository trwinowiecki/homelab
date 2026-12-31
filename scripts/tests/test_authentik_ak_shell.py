"""Tests for remote Authentik ak shell invocation."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

from authentik_ak_shell import remote_ak_shell_inner  # noqa: E402


class RemoteAkShellInnerTests(unittest.TestCase):
    def test_uses_compose_env_passthrough_not_env_file(self) -> None:
        inner = remote_ak_shell_inner(
            "/mnt/config/identity",
            "LDAP_JELLYFIN_BIND_TOKEN",
            "print('ok')",
        )
        self.assertIn("docker compose exec -T -e LDAP_JELLYFIN_BIND_TOKEN", inner)
        self.assertNotIn("--env-file", inner)

    def test_reads_token_from_stdin_and_keeps_it_out_of_the_script_text(self) -> None:
        inner = remote_ak_shell_inner(
            "/mnt/config/identity",
            "LDAP_OUTPOST_TOKEN",
            "print('ok')",
        )
        self.assertIn("read -r envline", inner)
        self.assertIn('export "$key=$val"', inner)
        self.assertNotIn("super-secret-token", inner)

    def test_quotes_compose_dir(self) -> None:
        inner = remote_ak_shell_inner(
            "/mnt/config/identity dir",
            "LDAP_OUTPOST_TOKEN",
            "print('ok')",
        )
        self.assertIn("cd '/mnt/config/identity dir'", inner)
