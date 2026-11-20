# kvstore

A small, dependency-free, in-memory key-value store for Python 3.9+ with
per-key TTLs, change events, list values and JSON snapshots. Licensed under MIT.

```python
from kvstore import Store

store = Store()
store.set("session:42", {"user": "ada"}, ttl="30m")
store.get("session:42")          # {'user': 'ada'}
store.ttl("session:42")          # ~1800.0
store.incr("visits")             # 1
```

## Features

- `set` / `get` / `delete` / `exists`, with `nx`, `xx` and `keep_ttl` options
- Relative TTLs as numbers (`10`) or duration strings (`"250ms"`, `"1h30m"`)
- Counters (`incr`, `decr`), bulk ops (`mget`, `mset`), glob `keys`, `rename`
- List values (`rpush`, `lpush`, `lpop`, `llen`, `lrange`)
- Events (`set`, `delete`, `expire`) via `store.subscribe`
- Atomic JSON snapshots (`kvstore.dump` / `kvstore.load`)
- A Redis-flavoured command line: `python -m kvstore --snapshot state.json`

## Layout

| Module          | Purpose                                                    |
|-----------------|------------------------------------------------------------|
| `store.py`      | The `Store` class and all data operations                  |
| `entry.py`      | `Entry`: a value plus absolute expiry                      |
| `clock.py`      | `SystemClock` and the deterministic `ManualClock`          |
| `durations.py`  | TTL parsing and validation                                 |
| `validation.py` | Key/value validation (values are JSON-compatible, deep-copied) |
| `events.py`     | `Event` and the synchronous `EventBus`                     |
| `snapshot.py`   | Saving/loading to disk                                     |
| `cli.py`        | Command parser and executor                                |
| `errors.py`     | Exception hierarchy rooted at `KVError`                    |

## Design notes

- **Lazy expiry.** There is no background thread. Expired entries are removed
  when touched (emitting one `expire` event) or by `purge_expired()`.
  `Store._live` evicts as a side effect, `Store._peek` does not.
- **One write path.** All mutations go through `Store._put` / `Store._remove`,
  which keep statistics and events consistent.
- **Injected time.** Nothing calls `time.time()` directly; pass a `ManualClock`
  to make tests deterministic.
- **Snapshots store remaining TTL**, not absolute timestamps.

## Development

```bash
pip install -e ".[dev]"
python -m pytest
```
