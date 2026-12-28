#!/usr/bin/env python3
"""Delete orphaned Jellyfin HLS transcode files older than a few hours.

Jellyfin segment deletion still misses some remux/direct-stream leftovers.
This is a backstop so CT 104's 32G rootfs cannot fill with stale segments.
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

DEFAULT_DIR = Path("/arrstack/jellyfin/config/cache/transcodes")
DEFAULT_MAX_AGE_SECS = 3 * 3600
KEEP_NAMES = {".jellyfin-transcode"}


def cleanup_transcodes(root: Path, *, max_age_secs: int = DEFAULT_MAX_AGE_SECS) -> int:
    if not root.is_dir():
        return 0
    cutoff = time.time() - max_age_secs
    removed = 0
    for path in root.iterdir():
        if not path.is_file() or path.name in KEEP_NAMES:
            continue
        try:
            mtime = path.stat().st_mtime
        except OSError:
            continue
        if mtime > cutoff:
            continue
        try:
            path.unlink()
        except OSError as exc:
            print(f"WARN: could not delete {path}: {exc}", file=sys.stderr)
            continue
        removed += 1
    return removed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dir", type=Path, default=DEFAULT_DIR)
    parser.add_argument("--max-age-secs", type=int, default=DEFAULT_MAX_AGE_SECS)
    args = parser.parse_args(argv)
    removed = cleanup_transcodes(args.dir, max_age_secs=args.max_age_secs)
    print(f"jellyfin-transcode-cleanup: removed {removed} stale file(s) from {args.dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
