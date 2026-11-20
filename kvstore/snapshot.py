"""Persisting a store to disk and loading it back.

The file is JSON.  Expiry is stored as *remaining* seconds rather than an
absolute timestamp, so a snapshot behaves the same no matter which clock (or
machine) loads it: the countdown restarts from the moment of loading.
"""

from __future__ import annotations

import json
import math
import os
import tempfile
from typing import Any, Dict

from .errors import KVError, SnapshotError
from .store import Store
from .validation import validate_key, validate_value

FORMAT_VERSION = 1


def dump(store: Store, path: str) -> int:
    """Write all live entries to ``path`` atomically; returns the entry count."""
    entries: Dict[str, Any] = {}
    for key, value, ttl in store._export():
        entries[key] = {"value": value, "ttl": ttl}
    payload = {"version": FORMAT_VERSION, "entries": entries}

    directory = os.path.dirname(os.path.abspath(path))
    try:
        fd, tmp_path = tempfile.mkstemp(prefix=".kvsnap-", dir=directory)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(payload, handle, sort_keys=True)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp_path, path)
        except BaseException:
            if os.path.exists(tmp_path):
                os.unlink(tmp_path)
            raise
    except OSError as exc:
        raise SnapshotError(f"cannot write snapshot: {exc}") from exc
    return len(entries)


def load(store: Store, path: str) -> int:
    """Replace the contents of ``store`` with the snapshot at ``path``.

    The store is left untouched if the file is missing or malformed.  No
    events are emitted.  Returns the number of entries loaded.
    """
    try:
        with open(path, "r", encoding="utf-8") as handle:
            payload = json.load(handle)
    except OSError as exc:
        raise SnapshotError(f"cannot read snapshot: {exc}") from exc
    except ValueError as exc:
        raise SnapshotError(f"snapshot is not valid JSON: {exc}") from exc

    items = _parse(payload)
    store._replace_all(items)
    return len(items)


def _parse(payload: Any):
    if not isinstance(payload, dict) or payload.get("version") != FORMAT_VERSION:
        raise SnapshotError("unsupported snapshot format")
    entries = payload.get("entries")
    if not isinstance(entries, dict):
        raise SnapshotError("snapshot has no entries table")

    items = []
    for key, record in entries.items():
        if not isinstance(record, dict) or "value" not in record:
            raise SnapshotError(f"malformed entry for key {key!r}")
        ttl = record.get("ttl")
        if ttl is not None:
            if isinstance(ttl, bool) or not isinstance(ttl, (int, float)):
                raise SnapshotError(f"bad ttl for key {key!r}")
            if not math.isfinite(ttl) or ttl < 0:
                raise SnapshotError(f"bad ttl for key {key!r}")
        try:
            items.append((validate_key(key), validate_value(record["value"]), ttl))
        except KVError as exc:
            raise SnapshotError(f"invalid entry for key {key!r}: {exc}") from exc
    return items
