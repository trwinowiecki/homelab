"""Tests for OIDC overlay file placement and merge."""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

from sync_identity_oauth_env import (  # noqa: E402
    default_arr_oauth_path,
    merge_overlay_into_env,
    upsert,
)


class OauthOverlayTests(unittest.TestCase):
    def test_default_arr_oauth_path_is_repo_local(self) -> None:
        self.assertEqual(default_arr_oauth_path(), ROOT / "arrstack.oauth.env")

    def test_merge_overlay_upserts_keys_into_target_env(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / ".env"
            overlay = Path(tmp) / "arrstack.oauth.env"
            target.write_text("MEALIE_OIDC_ENABLED=false\nKEEP=1\n")
            overlay.write_text(
                "MEALIE_OIDC_ENABLED=true\nMEALIE_OIDC_CLIENT_ID=homelab-mealie\n"
            )
            merge_overlay_into_env(overlay, target)
            text = target.read_text()
            self.assertIn("MEALIE_OIDC_ENABLED=true", text)
            self.assertIn("MEALIE_OIDC_CLIENT_ID=homelab-mealie", text)
            self.assertIn("KEEP=1", text)

    def test_merge_overlay_is_noop_when_overlay_missing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / ".env"
            target.write_text("MEALIE_OIDC_ENABLED=false\n")
            merge_overlay_into_env(Path(tmp) / "missing.env", target)
            self.assertEqual(target.read_text(), "MEALIE_OIDC_ENABLED=false\n")

    def test_upsert_replaces_existing_assignment(self) -> None:
        lines = upsert(["A=1", "B=2"], {"A": "9"})
        self.assertEqual(lines, ["A=9", "B=2"])
