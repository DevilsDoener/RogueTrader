"""Strict JSON parsing for request bodies.

``json.loads`` silently keeps the last of several equal keys, so a body such as
``{"value": "a", "value": "b"}`` would be read differently by this server and
by any proxy, log or client that keeps the first one. Every endpoint that
parses a JSON request body goes through :func:`loads_strict`, which refuses
duplicate keys at any nesting depth.
"""
from __future__ import annotations

import json


class DuplicateKeyError(ValueError):
    """A JSON object repeats a key."""


def _reject_duplicates(pairs: list[tuple[str, object]]) -> dict:
    result: dict = {}
    for key, value in pairs:
        if key in result:
            raise DuplicateKeyError(f"Duplicate key {key!r}")
        result[key] = value
    return result


def loads_strict(text: str):
    """``json.loads`` that raises :class:`DuplicateKeyError` on a repeated key."""
    return json.loads(text, object_pairs_hook=_reject_duplicates)
