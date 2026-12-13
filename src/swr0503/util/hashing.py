"""Deterministic input hashing.

The run's `input_hash` is a sha256 over the ordered (path, bytes) of every input
file. It anchors reproducibility: the same inputs must reproduce the same
decision payload.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Iterable


def sha256_bytes(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def sha256_text(text: str) -> str:
    return sha256_bytes(text.encode("utf-8"))


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return "sha256:" + digest.hexdigest()


def hash_inputs(paths: Iterable[Path]) -> str:
    """Hash a set of inputs in a stable, sorted order.

    Each entry contributes its POSIX-style name and content. Sorting by name
    makes the result independent of filesystem enumeration order.
    """
    ordered = sorted((Path(p) for p in paths), key=lambda p: p.as_posix())
    digest = hashlib.sha256()
    for path in ordered:
        digest.update(path.name.encode("utf-8"))
        digest.update(b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\0")
    return "sha256:" + digest.hexdigest()
