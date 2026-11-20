"""Exception hierarchy for kvstore.

Every error raised deliberately by this package derives from :class:`KVError`,
so callers can catch the whole family with a single ``except`` clause.
"""

from __future__ import annotations

from typing import Any


class KVError(Exception):
    """Base class for all kvstore errors."""


class KeyNotFoundError(KVError):
    """Raised when a key is missing (or has expired) and no default was given."""

    def __init__(self, key: Any) -> None:
        super().__init__(f"key not found: {key!r}")
        self.key = key


class WrongTypeError(KVError):
    """Raised when an operation is applied to a value of the wrong type."""


class InvalidKeyError(KVError, ValueError):
    """Raised for keys that are not non-empty strings of reasonable length."""


class InvalidValueError(KVError, TypeError):
    """Raised for values that cannot be stored (see ``validation.py``)."""


class InvalidTTLError(KVError, ValueError):
    """Raised for time-to-live values that are not finite and positive."""


class SnapshotError(KVError):
    """Raised when a snapshot file cannot be written or is malformed."""


class CommandError(KVError):
    """Raised by the command line front end for malformed commands."""
