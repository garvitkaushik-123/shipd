"""Clock abstractions.

The store never calls :func:`time.time` directly.  Every time-dependent
decision goes through a :class:`Clock`, which makes expiry fully
deterministic in tests (see :class:`ManualClock`).
"""

from __future__ import annotations

import time
from typing import Protocol


class Clock(Protocol):
    """Anything with a ``now()`` method returning seconds as a float."""

    def now(self) -> float:  # pragma: no cover - protocol
        ...


class SystemClock:
    """Wall clock backed by :func:`time.time`."""

    def now(self) -> float:
        return time.time()


class ManualClock:
    """A clock that only moves when told to.

    >>> clock = ManualClock(100.0)
    >>> clock.advance(2.5)
    >>> clock.now()
    102.5
    """

    def __init__(self, start: float = 0.0) -> None:
        self._now = float(start)

    def now(self) -> float:
        return self._now

    def advance(self, seconds: float) -> None:
        if seconds < 0:
            raise ValueError("a clock cannot move backwards")
        self._now += seconds

    def set(self, value: float) -> None:
        self._now = float(value)
