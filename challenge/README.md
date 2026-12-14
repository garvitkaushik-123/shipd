# Challenge package: LRU `max_keys` for `kvstore`

| File | Use |
|------|-----|
| `DESCRIPTION.md` | Problem description to paste into Shipd |
| `tests.patch` / `test_max_keys.py` | Hidden test patch (adds `tests/test_max_keys.py`, 80+ tests) |
| `solution.patch` | Reference solution (source changes only) |
| `Dockerfile` | Image that installs the repo and runs `pytest` |

Verified on a clean checkout of `main`:

- With only `tests.patch` applied, the new tests fail (`EVICT` cannot be imported).
- With `tests.patch` and `solution.patch` applied, the whole suite passes (233 tests).
- The suite is deterministic: it uses `ManualClock` and runs in under a second.

Submit the repo at `main` (without this `challenge/` folder), because it contains the solution.
