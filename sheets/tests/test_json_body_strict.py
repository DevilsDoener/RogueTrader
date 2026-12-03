"""Duplicate keys in a JSON request body are refused with 400."""
from __future__ import annotations

import pytest

from sheets.jsonbody import DuplicateKeyError, loads_strict


def test_loads_strict_reads_ordinary_json():
    parsed = loads_strict('{"a": 1, "b": {"a": [1, {"c": 2}]}}')
    assert parsed == {"a": 1, "b": {"a": [1, {"c": 2}]}}
    assert loads_strict("null") is None


@pytest.mark.parametrize(
    "raw",
    ['{"a": 1, "a": 2}', '{"x": {"a": 1, "a": 1}}', '[{"a": 1, "a": 2}]', r'{"a": 1, "\u0061": 2}'],
)
def test_loads_strict_rejects_duplicates_at_any_depth(raw):
    with pytest.raises(DuplicateKeyError):
        loads_strict(raw)
