"""kvstore: a small in-memory key-value store with TTLs, events and snapshots."""

from .clock import Clock, ManualClock, SystemClock
from .errors import (
    CommandError,
    InvalidKeyError,
    InvalidTTLError,
    InvalidValueError,
    KeyNotFoundError,
    KVError,
    SnapshotError,
    WrongTypeError,
)
from .events import DELETE, EXPIRE, SET, Event
from .snapshot import dump, load
from .store import Store

__version__ = "0.3.0"

__all__ = [
    "Clock",
    "CommandError",
    "DELETE",
    "EXPIRE",
    "Event",
    "InvalidKeyError",
    "InvalidTTLError",
    "InvalidValueError",
    "KVError",
    "KeyNotFoundError",
    "ManualClock",
    "SET",
    "SnapshotError",
    "Store",
    "SystemClock",
    "WrongTypeError",
    "dump",
    "load",
]
