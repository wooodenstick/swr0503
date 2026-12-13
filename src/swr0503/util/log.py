"""Minimal stderr logging so stdout stays reserved for the report path."""

from __future__ import annotations

import sys


def info(message: str) -> None:
    print(f"[swr0503] {message}", file=sys.stderr)


def warn(message: str) -> None:
    print(f"[swr0503][warn] {message}", file=sys.stderr)


def error(message: str) -> None:
    print(f"[swr0503][error] {message}", file=sys.stderr)
