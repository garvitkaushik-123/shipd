"""The unit of storage."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional


@dataclass
class Entry:
    """A stored value plus its (optional) absolute expiry time.

    ``expires_at`` is expressed in the store clock's timeline.  An entry is
    expired at the exact instant ``now == expires_at``.
    """

    value: Any
    expires_at: Optional[float] = None

    def is_expired(self, now: float) -> bool:
        return self.expires_at is not None and now >= self.expires_at

    def remaining(self, now: float) -> Optional[float]:
        """Seconds left to live, or ``None`` if the entry never expires."""
        if self.expires_at is None:
            return None
        return max(self.expires_at - now, 0.0)
