"""Parsing and validation of time-to-live values."""

from __future__ import annotations

import math
import re
from typing import Union

from .errors import InvalidTTLError

Duration = Union[int, float, str]

_UNITS = {
    "ms": 0.001,
    "s": 1.0,
    "m": 60.0,
    "h": 3600.0,
    "d": 86400.0,
}
_TOKEN = re.compile(r"(\d+(?:\.\d+)?)(ms|s|m|h|d)")


def parse_duration(text: str) -> float:
    """Convert ``"90"``, ``"1.5s"``, ``"1h30m"`` and friends to seconds.

    A bare number means seconds.  Compound values such as ``"1h30m"`` are
    summed.  The result must be finite and strictly positive.
    """
    cleaned = text.strip().lower()
    if not cleaned:
        raise InvalidTTLError("empty duration")

    try:
        seconds = float(cleaned)
    except ValueError:
        seconds = _parse_compound(cleaned)

    return _check_positive(seconds, text)


def _parse_compound(cleaned: str) -> float:
    total = 0.0
    pos = 0
    while pos < len(cleaned):
        match = _TOKEN.match(cleaned, pos)
        if match is None:
            raise InvalidTTLError(f"invalid duration: {cleaned!r}")
        total += float(match.group(1)) * _UNITS[match.group(2)]
        pos = match.end()
    return total


def _check_positive(seconds: float, original: object) -> float:
    if not math.isfinite(seconds) or seconds <= 0:
        raise InvalidTTLError(f"ttl must be a finite positive duration, got {original!r}")
    return seconds


def normalize_ttl(ttl: Duration) -> float:
    """Return ``ttl`` as a number of seconds, validating it on the way.

    Accepts ints, floats and duration strings.  Booleans are rejected because
    ``True`` silently meaning "one second" is never what anyone intended.
    """
    if isinstance(ttl, bool):
        raise InvalidTTLError("ttl must be a number or a duration string, not a bool")
    if isinstance(ttl, str):
        return parse_duration(ttl)
    if isinstance(ttl, (int, float)):
        return _check_positive(float(ttl), ttl)
    raise InvalidTTLError(f"unsupported ttl type: {type(ttl).__name__}")
