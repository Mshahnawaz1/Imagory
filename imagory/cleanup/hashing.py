"""Hash workers for files the scanner doesn't read (other files and JSON). Picklable, no SQL."""

from __future__ import annotations

import os

from imagory.thumbs import hash_file


def hash_batch(root: str, rels: list[str]) -> list[tuple[str, str | None, str | None]]:
    """Worker entry point: ``(relative path, hash or None, error or None)`` per file."""
    out: list[tuple[str, str | None, str | None]] = []
    for rel in rels:
        try:
            out.append((rel, hash_file(os.path.join(root, *rel.split("/"))), None))
        except OSError as exc:
            out.append((rel, None, f"{type(exc).__name__}: {exc.strerror or exc}"))
    return out
