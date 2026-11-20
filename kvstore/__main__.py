"""``python -m kvstore [--snapshot PATH]``: read commands from stdin."""

from __future__ import annotations

import argparse
import os
import sys
from typing import List, Optional, TextIO

from . import snapshot
from .cli import run
from .errors import SnapshotError
from .store import Store


def main(
    argv: Optional[List[str]] = None,
    stdin: Optional[TextIO] = None,
    stdout: Optional[TextIO] = None,
) -> int:
    parser = argparse.ArgumentParser(prog="kvstore", description="In-memory key-value store")
    parser.add_argument("--snapshot", help="load this file at start and save it on exit")
    options = parser.parse_args(argv)
    stdin = stdin if stdin is not None else sys.stdin
    stdout = stdout if stdout is not None else sys.stdout

    store = Store()
    if options.snapshot and os.path.exists(options.snapshot):
        try:
            snapshot.load(store, options.snapshot)
        except SnapshotError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2

    run(store, stdin, stdout)

    if options.snapshot:
        try:
            snapshot.dump(store, options.snapshot)
        except SnapshotError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
