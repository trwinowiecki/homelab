"""Tests for orphaned Jellyfin transcode cleanup."""

from __future__ import annotations

import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

from jellyfin_transcode_cleanup import cleanup_transcodes  # noqa: E402


class TranscodeCleanupTests(unittest.TestCase):
    def test_deletes_stale_segments_and_keeps_recent_and_marker(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            stale = root / "old.ts"
            recent = root / "new.mp4"
            marker = root / ".jellyfin-transcode"
            stale.write_bytes(b"stale")
            recent.write_bytes(b"recent")
            marker.write_bytes(b"")
            old = time.time() - 4 * 3600
            os.utime(stale, (old, old))
            os.utime(marker, (old, old))

            removed = cleanup_transcodes(root, max_age_secs=3 * 3600)

            self.assertEqual(removed, 1)
            self.assertFalse(stale.exists())
            self.assertTrue(recent.exists())
            self.assertTrue(marker.exists())


if __name__ == "__main__":
    unittest.main()
