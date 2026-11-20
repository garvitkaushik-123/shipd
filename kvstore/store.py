"""The in-memory store.

Design notes worth knowing before you change anything here:

* **Lazy expiry.**  Expired entries are not removed by a background thread.
  They are discovered when touched (``_live``) or when ``purge_expired`` is
  called.  Discovery emits an ``expire`` event exactly once.
* **Two lookups.**  ``_live`` removes an expired entry as a side effect;
  ``_peek`` is the side-effect free variant used by read-only listings.
* **Single write path.**  Every mutation funnels through ``_put`` and
  ``_remove`` so statistics and events can never get out of sync with data.
* **No shared mutable state.**  Values are deep-copied on the way in and on
  the way out.
* **Thread safety.**  A re-entrant lock guards all public methods.
"""

from __future__ import annotations

import copy
import fnmatch
import threading
from typing import Any, Callable, Dict, Iterable, List, Mapping, Optional, Tuple

from .clock import Clock, SystemClock
from .durations import Duration, normalize_ttl
from .entry import Entry
from .errors import InvalidValueError, KeyNotFoundError, WrongTypeError
from .events import DELETE, EXPIRE, SET, Event, EventBus
from .validation import validate_key, validate_value

_MISSING = object()


class Store:
    """A dictionary with TTLs, change events and snapshots."""

    def __init__(self, clock: Optional[Clock] = None) -> None:
        self._clock: Clock = clock if clock is not None else SystemClock()
        self._data: Dict[str, Entry] = {}
        self._lock = threading.RLock()
        self._bus = EventBus()
        self._counters = {"hits": 0, "misses": 0, "sets": 0, "deletes": 0, "expired": 0}

    # ------------------------------------------------------------------
    # Internal primitives
    # ------------------------------------------------------------------
    @property
    def clock(self) -> Clock:
        return self._clock

    def _peek(self, key: str) -> Optional[Entry]:
        """Return the live entry for ``key`` without side effects."""
        entry = self._data.get(key)
        if entry is None or entry.is_expired(self._clock.now()):
            return None
        return entry

    def _live(self, key: str) -> Optional[Entry]:
        """Return the live entry for ``key``, evicting it if it has expired."""
        entry = self._data.get(key)
        if entry is None:
            return None
        if entry.is_expired(self._clock.now()):
            self._evict(key)
            return None
        return entry

    def _evict(self, key: str) -> None:
        del self._data[key]
        self._counters["expired"] += 1
        self._bus.publish(Event(EXPIRE, key, None, self._clock.now()))

    def _put(self, key: str, value: Any, expires_at: Optional[float]) -> None:
        """Store an already validated value and announce it."""
        self._data[key] = Entry(value, expires_at)
        self._counters["sets"] += 1
        self._bus.publish(Event(SET, key, copy.deepcopy(value), self._clock.now()))

    def _remove(self, key: str) -> None:
        """Delete a key that is known to be live and announce it."""
        del self._data[key]
        self._counters["deletes"] += 1
        self._bus.publish(Event(DELETE, key, None, self._clock.now()))

    def _export(self) -> List[Tuple[str, Any, Optional[float]]]:
        """Live entries as ``(key, value, remaining_ttl)`` triples."""
        now = self._clock.now()
        return [
            (key, copy.deepcopy(entry.value), entry.remaining(now))
            for key, entry in sorted(self._data.items())
            if not entry.is_expired(now)
        ]

    def _replace_all(self, items: Iterable[Tuple[str, Any, Optional[float]]]) -> None:
        """Swap the entire contents without emitting events."""
        now = self._clock.now()
        fresh = {
            key: Entry(value, None if ttl is None else now + ttl) for key, value, ttl in items
        }
        self._data = fresh

    # ------------------------------------------------------------------
    # Core operations
    # ------------------------------------------------------------------
    def set(
        self,
        key: str,
        value: Any,
        ttl: Optional[Duration] = None,
        *,
        nx: bool = False,
        xx: bool = False,
        keep_ttl: bool = False,
    ) -> bool:
        """Store ``value`` under ``key``.

        ``ttl`` is relative (seconds or a duration string).  Without ``ttl``
        an existing expiry is cleared unless ``keep_ttl`` is true.  ``nx``
        only writes if the key is absent, ``xx`` only if it is present; when
        the condition fails nothing changes and ``False`` is returned.
        """
        validate_key(key)
        value = validate_value(value)
        if nx and xx:
            raise ValueError("nx and xx are mutually exclusive")
        if keep_ttl and ttl is not None:
            raise ValueError("keep_ttl cannot be combined with ttl")
        seconds = normalize_ttl(ttl) if ttl is not None else None

        with self._lock:
            current = self._live(key)
            if nx and current is not None:
                return False
            if xx and current is None:
                return False
            if seconds is not None:
                expires_at: Optional[float] = self._clock.now() + seconds
            elif keep_ttl and current is not None:
                expires_at = current.expires_at
            else:
                expires_at = None
            self._put(key, value, expires_at)
            return True

    def get(self, key: str, default: Any = _MISSING) -> Any:
        """Return the value for ``key``.

        Raises :class:`KeyNotFoundError` when the key is absent and no
        ``default`` was supplied.
        """
        with self._lock:
            entry = self._live(key)
            if entry is None:
                self._counters["misses"] += 1
                if default is _MISSING:
                    raise KeyNotFoundError(key)
                return default
            self._counters["hits"] += 1
            return copy.deepcopy(entry.value)

    def delete(self, key: str) -> bool:
        """Remove ``key``; returns whether it existed."""
        with self._lock:
            if self._live(key) is None:
                return False
            self._remove(key)
            return True

    def exists(self, key: str) -> bool:
        with self._lock:
            return self._live(key) is not None

    def ttl(self, key: str) -> Optional[float]:
        """Remaining seconds to live, or ``None`` if the key never expires."""
        with self._lock:
            entry = self._live(key)
            if entry is None:
                raise KeyNotFoundError(key)
            return entry.remaining(self._clock.now())

    def expire(self, key: str, ttl: Duration) -> bool:
        """Set a new relative expiry on an existing key."""
        seconds = normalize_ttl(ttl)
        with self._lock:
            entry = self._live(key)
            if entry is None:
                return False
            entry.expires_at = self._clock.now() + seconds
            return True

    def persist(self, key: str) -> bool:
        """Remove the expiry from ``key``; True if there was one to remove."""
        with self._lock:
            entry = self._live(key)
            if entry is None or entry.expires_at is None:
                return False
            entry.expires_at = None
            return True

    # ------------------------------------------------------------------
    # Counters
    # ------------------------------------------------------------------
    def incr(self, key: str, amount: int = 1) -> int:
        """Add ``amount`` to the integer stored at ``key`` and return the result.

        A missing key counts as 0.  The key's expiry, if any, is preserved.
        """
        if isinstance(amount, bool) or not isinstance(amount, int):
            raise InvalidValueError("amount must be an int")
        validate_key(key)
        with self._lock:
            entry = self._live(key)
            if entry is None:
                new_value, expires_at = amount, None
            else:
                if isinstance(entry.value, bool) or not isinstance(entry.value, int):
                    raise WrongTypeError(f"value at {key!r} is not an integer")
                new_value, expires_at = entry.value + amount, entry.expires_at
            self._put(key, new_value, expires_at)
            return new_value

    def decr(self, key: str, amount: int = 1) -> int:
        return self.incr(key, -amount)

    # ------------------------------------------------------------------
    # Bulk and key-space operations
    # ------------------------------------------------------------------
    def mget(self, keys: Iterable[str]) -> Dict[str, Any]:
        """Values for the keys that exist; missing keys are omitted."""
        result: Dict[str, Any] = {}
        with self._lock:
            for key in keys:
                entry = self._live(key)
                if entry is not None:
                    result[key] = copy.deepcopy(entry.value)
        return result

    def mset(self, mapping: Mapping[str, Any]) -> None:
        """Set many keys without expiry.  Invalid input changes nothing."""
        checked = [(validate_key(k), validate_value(v)) for k, v in mapping.items()]
        with self._lock:
            for key, value in checked:
                self._put(key, value, None)

    def keys(self, pattern: str = "*") -> List[str]:
        """Sorted live keys matching a shell-style glob (case sensitive)."""
        with self._lock:
            now = self._clock.now()
            return sorted(
                key
                for key, entry in self._data.items()
                if not entry.is_expired(now) and fnmatch.fnmatchcase(key, pattern)
            )

    def rename(self, src: str, dst: str) -> None:
        """Move ``src`` to ``dst``, keeping the value and expiry."""
        validate_key(dst)
        with self._lock:
            entry = self._live(src)
            if entry is None:
                raise KeyNotFoundError(src)
            if src == dst:
                return
            self._live(dst)
            self._put(dst, entry.value, entry.expires_at)
            self._remove(src)

    def purge_expired(self) -> int:
        """Eagerly evict every expired entry; returns how many were removed."""
        with self._lock:
            now = self._clock.now()
            doomed = [k for k, e in self._data.items() if e.is_expired(now)]
            for key in doomed:
                self._evict(key)
            return len(doomed)

    def clear(self) -> int:
        """Delete every live key; returns how many were deleted."""
        with self._lock:
            removed = 0
            for key in list(self._data):
                if self._live(key) is not None:
                    self._remove(key)
                    removed += 1
            return removed

    def __len__(self) -> int:
        with self._lock:
            now = self._clock.now()
            return sum(1 for e in self._data.values() if not e.is_expired(now))

    def __contains__(self, key: object) -> bool:
        return isinstance(key, str) and self.exists(key)

    # ------------------------------------------------------------------
    # Lists
    # ------------------------------------------------------------------
    def _list_for_update(self, key: str) -> Tuple[List[Any], Optional[float]]:
        entry = self._live(key)
        if entry is None:
            return [], None
        if not isinstance(entry.value, list):
            raise WrongTypeError(f"value at {key!r} is not a list")
        return list(entry.value), entry.expires_at

    def rpush(self, key: str, *values: Any) -> int:
        """Append values to the list at ``key``; returns the new length."""
        validate_key(key)
        checked = [validate_value(v) for v in values]
        with self._lock:
            items, expires_at = self._list_for_update(key)
            items.extend(checked)
            self._put(key, items, expires_at)
            return len(items)

    def lpush(self, key: str, *values: Any) -> int:
        """Prepend values one by one, so the last argument ends up first."""
        validate_key(key)
        checked = [validate_value(v) for v in values]
        with self._lock:
            items, expires_at = self._list_for_update(key)
            for value in checked:
                items.insert(0, value)
            self._put(key, items, expires_at)
            return len(items)

    def lpop(self, key: str) -> Any:
        """Remove and return the first element.

        Popping the last element deletes the key (empty lists are never
        stored).  Raises :class:`KeyNotFoundError` if the key is missing.
        """
        with self._lock:
            if self._live(key) is None:
                raise KeyNotFoundError(key)
            items, expires_at = self._list_for_update(key)
            first = items.pop(0)
            if items:
                self._put(key, items, expires_at)
            else:
                self._remove(key)
            return first

    def llen(self, key: str) -> int:
        with self._lock:
            items, _ = self._list_for_update(key)
            return len(items)

    def lrange(self, key: str, start: int = 0, stop: int = -1) -> List[Any]:
        """Elements from ``start`` to ``stop`` inclusive; negatives count from the end."""
        with self._lock:
            items, _ = self._list_for_update(key)
        size = len(items)
        if start < 0:
            start = max(size + start, 0)
        if stop < 0:
            stop = size + stop
        if stop < start:
            return []
        return copy.deepcopy(items[start : stop + 1])

    # ------------------------------------------------------------------
    # Observability
    # ------------------------------------------------------------------
    def subscribe(
        self, callback: Callable[[Event], None], kinds: Optional[Iterable[str]] = None
    ) -> Callable[[], None]:
        """Listen for ``set``/``delete``/``expire`` events; returns an unsubscribe function."""
        return self._bus.subscribe(callback, kinds)

    def stats(self) -> Dict[str, int]:
        with self._lock:
            return {"keys": len(self), **self._counters}
