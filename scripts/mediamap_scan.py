#!/usr/bin/env python3
"""Filesystem tree scanner and JSON cache for mediamap."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from mediamap_arr import ArrIndex

CATEGORY_MAP = {
    "tv": "tv",
    "movies": "movies",
    "movie": "movies",
    "films": "movies",
    "books": "books",
    "audiobooks": "books",
    "music": "music",
    "audio": "music",
    "usenet": "usenet",
    "torrents": "torrents",
    "downloads": "torrents",
}


def scan_tree(root: Path) -> dict[str, Any]:
    """Walk root with os.scandir, skip symlinks, return nested size tree."""
    root = Path(root)

    def walk(path: Path) -> dict[str, Any]:
        node: dict[str, Any] = {
            "name": path.name or str(path),
            "path": str(path),
            "is_dir": True,
            "size": 0,
            "children": [],
        }
        try:
            with os.scandir(path) as it:
                entries = list(it)
        except OSError:
            return node

        children: list[dict[str, Any]] = []
        total = 0
        for entry in entries:
            try:
                if entry.is_symlink():
                    continue
                if entry.is_dir(follow_symlinks=False):
                    child = walk(Path(entry.path))
                    children.append(child)
                    total += int(child["size"])
                elif entry.is_file(follow_symlinks=False):
                    try:
                        size = entry.stat(follow_symlinks=False).st_size
                    except OSError:
                        size = 0
                    children.append(
                        {
                            "name": entry.name,
                            "path": entry.path,
                            "is_dir": False,
                            "size": size,
                            "children": [],
                        }
                    )
                    total += size
            except OSError:
                continue

        children.sort(key=lambda c: (-int(c["size"]), c["name"].lower()))
        node["children"] = children
        node["size"] = total
        return node

    if not root.exists():
        return {
            "name": root.name or str(root),
            "path": str(root),
            "is_dir": True,
            "size": 0,
            "children": [],
        }
    if root.is_file():
        try:
            size = root.stat().st_size
        except OSError:
            size = 0
        return {
            "name": root.name,
            "path": str(root),
            "is_dir": False,
            "size": size,
            "children": [],
        }
    return walk(root)


def _top_category(path: str, media_root: str) -> str:
    try:
        rel = Path(path).resolve().relative_to(Path(media_root).resolve())
    except ValueError:
        return "other"
    parts = rel.parts
    if not parts:
        return "other"
    # Share root layout: /data/{media,usenet,torrents}/... — library types under media/.
    if parts[0].lower() == "media" and len(parts) >= 2:
        return CATEGORY_MAP.get(parts[1].lower(), "other")
    return CATEGORY_MAP.get(parts[0].lower(), "other")


def annotate_tree(node: dict[str, Any], index: ArrIndex, media_root: str | None = None) -> None:
    """Mutate tree in place: add category and optional arr match."""
    if media_root is None:
        media_root = node["path"] if node.get("is_dir") else str(Path(node["path"]).parent)

    match = index.match(node["path"])
    if match is not None:
        node["arr"] = {
            "kind": match["kind"],
            "title": match.get("title"),
            "monitored": match.get("monitored"),
            "seriesId": match.get("seriesId"),
            "seasonNumber": match.get("seasonNumber"),
            "movieId": match.get("movieId"),
            "episodeFileId": match.get("episodeFileId"),
            "movieFileId": match.get("movieFileId"),
        }
    else:
        node["arr"] = None

    node["category"] = _top_category(node["path"], media_root)

    for child in node.get("children") or []:
        annotate_tree(child, index, media_root=media_root)


def save_scan_cache(path: Path, payload: dict[str, Any]) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    tmp.replace(path)


def load_scan_cache(path: Path) -> dict[str, Any] | None:
    path = Path(path)
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def largest_items(tree: dict[str, Any], limit: int = 50) -> list[dict[str, Any]]:
    """Flatten tree and return largest nodes (prefer files / leaf dirs with arr)."""
    items: list[dict[str, Any]] = []

    def walk(node: dict[str, Any], depth: int) -> None:
        if depth > 0:
            items.append(
                {
                    "name": node["name"],
                    "path": node["path"],
                    "size": node["size"],
                    "is_dir": node.get("is_dir", False),
                    "category": node.get("category", "other"),
                    "arr": node.get("arr"),
                }
            )
        for child in node.get("children") or []:
            walk(child, depth + 1)

    walk(tree, 0)
    items.sort(key=lambda x: -int(x["size"]))
    return items[:limit]
