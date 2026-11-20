"""A line-oriented command interface, loosely modelled on Redis.

``execute`` turns one command line into one response string (raising
:class:`CommandError` or another :class:`KVError` on failure); ``run`` drives
it from a stream and prints ``ERR <message>`` for failures.
"""

from __future__ import annotations

import json
import shlex
from typing import Any, Callable, Dict, Iterable, List, TextIO, Tuple

from . import snapshot
from .errors import CommandError, KVError
from .store import Store

NIL = "(nil)"
EMPTY = "(empty)"


def parse_value(token: str) -> Any:
    """Interpret a token as JSON if it is valid JSON, else as a plain string.

    ``NaN`` and ``Infinity`` are not accepted as numbers; they stay strings.
    """

    def reject(constant: str) -> Any:
        raise ValueError(constant)

    try:
        return json.loads(token, parse_constant=reject)
    except ValueError:
        return token


def render(value: Any) -> str:
    return json.dumps(value, sort_keys=True)


def format_seconds(seconds: float) -> str:
    text = f"{seconds:.3f}".rstrip("0").rstrip(".")
    return text or "0"


def _parse_int(token: str, what: str) -> int:
    try:
        return int(token)
    except ValueError:
        raise CommandError(f"{what} must be an integer, got {token!r}") from None


def _cmd_set(store: Store, args: List[str]) -> str:
    key, value = args[0], parse_value(args[1])
    ttl = None
    nx = xx = keep = False
    rest = args[2:]
    i = 0
    while i < len(rest):
        option = rest[i].upper()
        if option == "EX":
            if i + 1 >= len(rest):
                raise CommandError("EX requires a duration")
            ttl = rest[i + 1]
            i += 1
        elif option == "NX":
            nx = True
        elif option == "XX":
            xx = True
        elif option == "KEEPTTL":
            keep = True
        else:
            raise CommandError(f"unknown SET option: {rest[i]!r}")
        i += 1
    try:
        done = store.set(key, value, ttl=ttl, nx=nx, xx=xx, keep_ttl=keep)
    except ValueError as exc:
        if isinstance(exc, KVError):
            raise
        raise CommandError(str(exc)) from None
    return "OK" if done else NIL


def _cmd_get(store: Store, args: List[str]) -> str:
    sentinel = object()
    value = store.get(args[0], sentinel)
    return NIL if value is sentinel else render(value)


def _cmd_del(store: Store, args: List[str]) -> str:
    return str(sum(1 for key in args if store.delete(key)))


def _cmd_exists(store: Store, args: List[str]) -> str:
    return str(sum(1 for key in args if store.exists(key)))


def _cmd_ttl(store: Store, args: List[str]) -> str:
    if not store.exists(args[0]):
        return "-2"
    remaining = store.ttl(args[0])
    return "-1" if remaining is None else format_seconds(remaining)


def _cmd_expire(store: Store, args: List[str]) -> str:
    return "1" if store.expire(args[0], args[1]) else "0"


def _cmd_persist(store: Store, args: List[str]) -> str:
    return "1" if store.persist(args[0]) else "0"


def _cmd_incr(store: Store, args: List[str]) -> str:
    amount = _parse_int(args[1], "amount") if len(args) > 1 else 1
    return str(store.incr(args[0], amount))


def _cmd_decr(store: Store, args: List[str]) -> str:
    amount = _parse_int(args[1], "amount") if len(args) > 1 else 1
    return str(store.decr(args[0], amount))


def _cmd_keys(store: Store, args: List[str]) -> str:
    found = store.keys(args[0] if args else "*")
    return "\n".join(found) if found else EMPTY


def _cmd_rpush(store: Store, args: List[str]) -> str:
    return str(store.rpush(args[0], *[parse_value(a) for a in args[1:]]))


def _cmd_lpush(store: Store, args: List[str]) -> str:
    return str(store.lpush(args[0], *[parse_value(a) for a in args[1:]]))


def _cmd_lpop(store: Store, args: List[str]) -> str:
    return render(store.lpop(args[0]))


def _cmd_llen(store: Store, args: List[str]) -> str:
    return str(store.llen(args[0]))


def _cmd_lrange(store: Store, args: List[str]) -> str:
    return render(store.lrange(args[0], _parse_int(args[1], "start"), _parse_int(args[2], "stop")))


def _cmd_rename(store: Store, args: List[str]) -> str:
    store.rename(args[0], args[1])
    return "OK"


def _cmd_save(store: Store, args: List[str]) -> str:
    return str(snapshot.dump(store, args[0]))


def _cmd_load(store: Store, args: List[str]) -> str:
    return str(snapshot.load(store, args[0]))


def _cmd_flush(store: Store, args: List[str]) -> str:
    return str(store.clear())


def _cmd_purge(store: Store, args: List[str]) -> str:
    return str(store.purge_expired())


def _cmd_stats(store: Store, args: List[str]) -> str:
    return "\n".join(f"{name}={count}" for name, count in sorted(store.stats().items()))


# name -> (handler, min_args, max_args or None for unbounded)
COMMANDS: Dict[str, Tuple[Callable[[Store, List[str]], str], int, "int | None"]] = {
    "SET": (_cmd_set, 2, None),
    "GET": (_cmd_get, 1, 1),
    "DEL": (_cmd_del, 1, None),
    "EXISTS": (_cmd_exists, 1, None),
    "TTL": (_cmd_ttl, 1, 1),
    "EXPIRE": (_cmd_expire, 2, 2),
    "PERSIST": (_cmd_persist, 1, 1),
    "INCR": (_cmd_incr, 1, 2),
    "DECR": (_cmd_decr, 1, 2),
    "KEYS": (_cmd_keys, 0, 1),
    "RPUSH": (_cmd_rpush, 2, None),
    "LPUSH": (_cmd_lpush, 2, None),
    "LPOP": (_cmd_lpop, 1, 1),
    "LLEN": (_cmd_llen, 1, 1),
    "LRANGE": (_cmd_lrange, 3, 3),
    "RENAME": (_cmd_rename, 2, 2),
    "SAVE": (_cmd_save, 1, 1),
    "LOAD": (_cmd_load, 1, 1),
    "FLUSH": (_cmd_flush, 0, 0),
    "PURGE": (_cmd_purge, 0, 0),
    "STATS": (_cmd_stats, 0, 0),
}


def execute(store: Store, line: str) -> str:
    """Run one command line against ``store`` and return the response text."""
    try:
        tokens = shlex.split(line)
    except ValueError as exc:
        raise CommandError(f"cannot parse command: {exc}") from None
    if not tokens:
        raise CommandError("empty command")

    name = tokens[0].upper()
    spec = COMMANDS.get(name)
    if spec is None:
        raise CommandError(f"unknown command: {tokens[0]!r}")
    handler, low, high = spec
    args = tokens[1:]
    if len(args) < low or (high is not None and len(args) > high):
        raise CommandError(f"wrong number of arguments for {name}")
    return handler(store, args)


def run(store: Store, lines: Iterable[str], out: TextIO) -> None:
    """Execute commands from ``lines`` until exhausted or ``QUIT``."""
    for raw in lines:
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.upper() == "QUIT":
            return
        try:
            out.write(execute(store, line) + "\n")
        except KVError as exc:
            out.write(f"ERR {exc}\n")
