# Add an LRU capacity limit to `Store`

A `Store` currently grows without bound. Add an optional capacity so a store used as a cache keeps only its most recently used keys.

## Interface

- `Store(clock=None, max_keys=None)`. `None` means unbounded (today's behaviour). Otherwise `max_keys` must be an `int` of at least 1; a `bool`, a non-`int`, or a value below 1 raises `ValueError`. The value is exposed as the read-only property `Store.max_keys`.
- New event kind `"evict"`, exported as `kvstore.EVICT` and accepted by `subscribe(kinds=...)` (it must be part of `kvstore.events.EVENT_KINDS`).
- `stats()` gains an `"evicted"` counter.
- Command line: `python -m kvstore --max-keys N`. If `N` is not an integer or is below 1, exit with status 2 and an error message that mentions `--max-keys`.

## Recency

A key becomes the most recently used key when it is written, meaning anything that stores a value under it: `set`, `incr`/`decr`, `mset`, `rpush`, `lpush`, `lpop` when it leaves a non-empty list, and the destination of `rename`. It also becomes most recent when `get` or `mget` hits it (`mget` in argument order).

Nothing else changes recency: a `get` miss, a conditional `set` that does not write, `exists`, `in`, `ttl`, `expire`, `persist`, `keys`, `llen`, `lrange`, `len` and `stats`.

## Eviction

The limit applies to stored entries, including entries that have expired but have not been discovered yet (expiry stays lazy).

When a write adds a **new** key and leaves more than `max_keys` entries (overwriting an existing key never evicts):

1. Remove every expired entry exactly as `purge_expired` does (`expire` events, `expired` counter). If that brings the store within the limit, stop.
2. Otherwise evict the least recently used key. Eviction removes the key, increments `evicted`, and publishes an `evict` event with `value=None` and the store clock's time as `timestamp`. It is not counted in `deletes` or `expired`, and it publishes no `delete` event.

The `set` event of the triggering write is published first, followed by the events caused by enforcement. `mset` behaves as if its keys were set one at a time in iteration order.

## `rename`

`rename` never evicts anything, because moving a key does not increase the number of entries. Its event order (`set` for the destination, then `delete` for the source) and TTL preservation are unchanged, and the destination becomes the most recently used key.

## Snapshots

`snapshot.load` into a store with `max_keys` raises `SnapshotError` when the file holds more entries than `max_keys`, leaving the store untouched. Otherwise it loads as before. Loading replaces all recency information: afterwards, recency follows the order in which entries appear in the file, with the first entry the least recently used.

Everything else keeps its current behaviour.
