"""A tiny synchronous publish/subscribe bus for store events."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Callable, Iterable, List, Optional, Tuple

logger = logging.getLogger(__name__)

SET = "set"
DELETE = "delete"
EXPIRE = "expire"
EVENT_KINDS = frozenset({SET, DELETE, EXPIRE})


@dataclass(frozen=True)
class Event:
    """Something that happened to a key.

    ``value`` is only populated for ``set`` events and is a private copy.
    """

    kind: str
    key: str
    value: Any = None
    timestamp: float = 0.0


Callback = Callable[[Event], None]


class EventBus:
    """Delivers events synchronously, in subscription order.

    A misbehaving subscriber must never break the store, so exceptions raised
    by callbacks are logged and swallowed.
    """

    def __init__(self) -> None:
        self._subscribers: List[Tuple[int, Callback, Optional[frozenset]]] = []
        self._next_id = 0

    def subscribe(
        self, callback: Callback, kinds: Optional[Iterable[str]] = None
    ) -> Callable[[], None]:
        """Register ``callback``; returns a function that unsubscribes it."""
        selected = None
        if kinds is not None:
            selected = frozenset(kinds)
            unknown = selected - EVENT_KINDS
            if unknown:
                raise ValueError(f"unknown event kinds: {sorted(unknown)}")
        token = self._next_id
        self._next_id += 1
        self._subscribers.append((token, callback, selected))

        def unsubscribe() -> None:
            self._subscribers[:] = [s for s in self._subscribers if s[0] != token]

        return unsubscribe

    def publish(self, event: Event) -> None:
        for _, callback, kinds in list(self._subscribers):
            if kinds is not None and event.kind not in kinds:
                continue
            try:
                callback(event)
            except Exception:  # noqa: BLE001 - deliberate isolation
                logger.exception("event subscriber failed for %s %r", event.kind, event.key)
