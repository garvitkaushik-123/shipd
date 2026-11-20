"""Validation of keys and values.

Values must be JSON-compatible (``None``, ``bool``, ``int``, finite ``float``,
``str``, and lists/dicts of those; dict keys must be strings).  This keeps
snapshots lossless.  Validation returns a deep copy so the store never shares
mutable state with callers.
"""

from __future__ import annotations

import math
from typing import Any

from .errors import InvalidKeyError, InvalidValueError

MAX_KEY_LENGTH = 512
_MAX_DEPTH = 32


def validate_key(key: Any) -> str:
    if not isinstance(key, str):
        raise InvalidKeyError(f"key must be a string, got {type(key).__name__}")
    if not key:
        raise InvalidKeyError("key must not be empty")
    if len(key) > MAX_KEY_LENGTH:
        raise InvalidKeyError(f"key longer than {MAX_KEY_LENGTH} characters")
    return key


def validate_value(value: Any) -> Any:
    """Return a deep, validated copy of ``value``."""
    return _copy(value, 0)


def _copy(value: Any, depth: int) -> Any:
    if depth > _MAX_DEPTH:
        raise InvalidValueError("value is nested too deeply")
    if value is None or isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, float):
        if not math.isfinite(value):
            raise InvalidValueError("floats must be finite")
        return value
    if isinstance(value, list):
        return [_copy(item, depth + 1) for item in value]
    if isinstance(value, dict):
        result = {}
        for k, v in value.items():
            if not isinstance(k, str):
                raise InvalidValueError("dict keys must be strings")
            result[k] = _copy(v, depth + 1)
        return result
    raise InvalidValueError(f"unsupported value type: {type(value).__name__}")
