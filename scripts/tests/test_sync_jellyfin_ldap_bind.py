"""Tests for Jellyfin LDAP bind password sync into Authentik."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

from sync_jellyfin_ldap_bind import SHELL_SCRIPT  # noqa: E402


class SyncJellyfinLdapBindTests(unittest.TestCase):
    def test_sets_password_through_password_device(self) -> None:
        self.assertIn("PasswordDevice.set_password(user, token)", SHELL_SCRIPT)
        self.assertNotIn("user.set_password(token)", SHELL_SCRIPT)

    def test_still_upserts_app_password_token(self) -> None:
        self.assertIn('identifier="jellyfin-ldap-bind"', SHELL_SCRIPT)
        self.assertIn('"intent": "app_password"', SHELL_SCRIPT)


if __name__ == "__main__":
    unittest.main()
