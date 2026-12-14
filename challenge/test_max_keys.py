import io
import json

import pytest

from kvstore import DELETE, EVICT, EXPIRE, SET, ManualClock, SnapshotError, Store, dump, load
from kvstore.__main__ import main
from kvstore.cli import execute
from kvstore.events import EVENT_KINDS


@pytest.fixture
def small(clock):
    return Store(clock=clock, max_keys=3)


@pytest.fixture
def recorder(small):
    seen = []
    small.subscribe(seen.append)
    return seen


def kinds(events):
    return [(e.kind, e.key) for e in events]


def fill(store, *keys):
    for key in keys:
        store.set(key, key)


# --- construction ---------------------------------------------------------


def test_default_is_unbounded(store):
    assert store.max_keys is None
    for i in range(200):
        store.set(f"k{i}", i)
    assert len(store) == 200
    assert store.stats()["evicted"] == 0


def test_max_keys_property(small):
    assert small.max_keys == 3


@pytest.mark.parametrize("bad", [0, -1, True, False, 2.5, "3"])
def test_invalid_max_keys(bad):
    with pytest.raises(ValueError):
        Store(max_keys=bad)


def test_evict_kind_is_exported():
    assert EVICT == "evict"
    assert EVICT in EVENT_KINDS


def test_can_subscribe_to_evict_only(small):
    seen = []
    small.subscribe(seen.append, kinds=[EVICT])
    fill(small, "a", "b", "c", "d")
    assert kinds(seen) == [(EVICT, "a")]


# --- basic eviction order -------------------------------------------------


def test_evicts_least_recently_written(small):
    fill(small, "a", "b", "c", "d")
    assert small.keys() == ["b", "c", "d"]
    assert not small.exists("a")


def test_size_never_exceeds_cap(small):
    for i in range(50):
        small.set(f"k{i}", i)
        assert len(small) <= 3
    assert small.keys() == ["k47", "k48", "k49"]
    assert small.stats()["evicted"] == 47


def test_overwriting_existing_key_never_evicts(small):
    fill(small, "a", "b", "c")
    small.set("a", "new")
    small.set("b", "new")
    assert small.keys() == ["a", "b", "c"]
    assert small.stats()["evicted"] == 0


def test_overwrite_refreshes_recency(small):
    fill(small, "a", "b", "c")
    small.set("a", "again")
    small.set("d", 1)
    assert small.keys() == ["a", "c", "d"]


def test_cap_of_one(clock):
    store = Store(clock=clock, max_keys=1)
    store.set("a", 1)
    store.set("b", 2)
    assert store.keys() == ["b"]
    store.incr("c")
    assert store.keys() == ["c"]
    assert store.stats()["evicted"] == 2


def test_failed_conditional_set_changes_nothing(small):
    fill(small, "a", "b", "c")
    assert small.set("a", 1, xx=False, nx=True) is False
    small.set("d", 1)
    assert small.keys() == ["b", "c", "d"]


def test_failed_xx_set_does_not_evict(small):
    fill(small, "a", "b", "c")
    assert small.set("zzz", 1, xx=True) is False
    assert small.keys() == ["a", "b", "c"]


# --- what counts as use ---------------------------------------------------


def test_get_hit_refreshes_recency(small):
    fill(small, "a", "b", "c")
    small.get("a")
    small.set("d", 1)
    assert small.keys() == ["a", "c", "d"]


def test_get_miss_with_default_has_no_effect(small):
    fill(small, "a", "b", "c")
    small.get("nope", None)
    small.set("d", 1)
    assert small.keys() == ["b", "c", "d"]


def test_mget_refreshes_only_hits_in_argument_order(small):
    fill(small, "a", "b", "c")
    small.mget(["b", "missing", "a"])
    small.set("d", 1)
    # recency before d: c (oldest), b, a ; d evicts c
    assert small.keys() == ["a", "b", "d"]
    small.set("e", 1)
    assert small.keys() == ["a", "d", "e"]


@pytest.mark.parametrize(
    "touch",
    [
        lambda s: s.exists("a"),
        lambda s: "a" in s,
        lambda s: s.ttl("a"),
        lambda s: s.expire("a", 100),
        lambda s: s.persist("a"),
        lambda s: s.keys(),
        lambda s: len(s),
        lambda s: s.stats(),
    ],
    ids=["exists", "contains", "ttl", "expire", "persist", "keys", "len", "stats"],
)
def test_inspection_does_not_refresh(small, touch):
    fill(small, "a", "b", "c")
    touch(small)
    small.set("d", 1)
    assert small.keys() == ["b", "c", "d"]


def test_list_reads_do_not_refresh(clock):
    store = Store(clock=clock, max_keys=3)
    store.rpush("l", 1, 2)
    fill(store, "b", "c")
    store.llen("l")
    store.lrange("l", 0, -1)
    store.set("d", 1)
    assert store.keys() == ["b", "c", "d"]


@pytest.mark.parametrize(
    "initial,write",
    [
        (0, lambda s: s.incr("a")),
        (0, lambda s: s.decr("a")),
        (0, lambda s: s.mset({"a": 1})),
        ([0], lambda s: s.rpush("a", 1)),
        ([0], lambda s: s.lpush("a", 1)),
    ],
    ids=["incr", "decr", "mset", "rpush", "lpush"],
)
def test_every_write_refreshes(clock, initial, write):
    store = Store(clock=clock, max_keys=3)
    store.set("a", initial)
    fill(store, "b", "c")
    write(store)
    store.set("d", 1)
    assert store.keys() == ["a", "c", "d"]


def test_lpop_with_remainder_refreshes(small):
    small.rpush("l", 1, 2)
    fill(small, "b", "c")
    small.lpop("l")
    small.set("d", 1)
    assert small.keys() == ["c", "d", "l"]


# --- expiry interaction ---------------------------------------------------


def test_expired_entries_are_purged_before_live_keys_are_evicted(small, clock, recorder):
    small.set("a", 1, ttl=10)
    small.set("b", 2)
    small.set("c", 3)
    clock.advance(11)
    recorder.clear()
    small.set("d", 4)
    assert small.keys() == ["b", "c", "d"]
    assert kinds(recorder) == [(SET, "d"), (EXPIRE, "a")]
    assert small.stats()["evicted"] == 0
    assert small.stats()["expired"] == 1


def test_only_as_many_live_keys_evicted_as_needed(small, clock):
    small.set("a", 1, ttl=10)
    small.set("b", 2)
    small.set("c", 3)
    clock.advance(11)
    small.set("d", 4)
    small.set("e", 5)
    assert small.keys() == ["c", "d", "e"]
    assert small.stats()["evicted"] == 1
    assert small.stats()["expired"] == 1


def test_stale_entries_are_dropped_to_make_room(small, clock):
    small.set("a", 1, ttl=10)
    small.set("b", 2, ttl=10)
    small.set("c", 3, ttl=10)
    clock.advance(11)
    fill(small, "x", "y", "z")
    assert small.keys() == ["x", "y", "z"]
    assert small.stats()["evicted"] == 0
    assert small.stats()["expired"] == 3


def test_no_purge_when_within_capacity(small, clock, recorder):
    small.set("a", 1, ttl=10)
    small.set("b", 2)
    clock.advance(11)
    recorder.clear()
    small.set("c", 3)
    # two live keys + one stale entry = 3 stored entries: within the cap, no purge yet
    assert kinds(recorder) == [(SET, "c")]
    assert small.stats()["expired"] == 0


def test_eviction_removes_ttl_with_the_key(small, clock):
    small.set("a", 1, ttl=100)
    fill(small, "b", "c", "d")
    assert "a" not in small
    small.set("a", 2)
    assert small.ttl("a") is None


# --- events ---------------------------------------------------------------


def test_evict_event_shape(small, recorder, clock):
    fill(small, "a", "b", "c")
    recorder.clear()
    clock.advance(7)
    small.set("d", 1)
    assert kinds(recorder) == [(SET, "d"), (EVICT, "a")]
    evict = recorder[1]
    assert evict.value is None
    assert evict.timestamp == 1007.0


def test_multiple_evictions_are_oldest_first_after_set(clock):
    store = Store(clock=clock, max_keys=2)
    seen = []
    store.subscribe(seen.append)
    fill(store, "a", "b")
    seen.clear()
    store.mset({"c": 1, "d": 2})
    assert kinds(seen) == [(SET, "c"), (EVICT, "a"), (SET, "d"), (EVICT, "b")]


def test_purge_makes_room_so_no_live_key_is_evicted(clock):
    store = Store(clock=clock, max_keys=2)
    seen = []
    store.subscribe(seen.append)
    store.set("old", 1, ttl=5)
    store.set("b", 2)
    clock.advance(6)
    seen.clear()
    store.set("c", 3)
    assert kinds(seen) == [(SET, "c"), (EXPIRE, "old")]
    assert store.keys() == ["b", "c"]
    assert store.stats()["evicted"] == 0


def test_every_stale_entry_is_purged_when_over_capacity(small, clock, recorder):
    small.set("s1", 1, ttl=5)
    small.set("s2", 2, ttl=5)
    small.set("keep", 3)
    clock.advance(6)
    recorder.clear()
    small.set("new", 4)
    assert kinds(recorder)[0] == (SET, "new")
    assert sorted(kinds(recorder)[1:]) == [(EXPIRE, "s1"), (EXPIRE, "s2")]
    assert small.keys() == ["keep", "new"]
    assert small.stats()["expired"] == 2
    assert small.stats()["evicted"] == 0


def test_live_key_evicted_when_nothing_is_stale(small, clock, recorder):
    small.set("a", 1, ttl=100)
    fill(small, "b", "c")
    recorder.clear()
    small.set("d", 4)
    assert kinds(recorder) == [(SET, "d"), (EVICT, "a")]
    assert small.stats()["expired"] == 0


def test_eviction_is_not_a_delete(small, recorder):
    fill(small, "a", "b", "c", "d")
    assert DELETE not in [e.kind for e in recorder]
    stats = small.stats()
    assert stats["deletes"] == 0
    assert stats["evicted"] == 1
    assert stats["sets"] == 4
    assert stats["keys"] == 3


def test_failing_subscriber_does_not_break_eviction(small):
    def boom(event):
        raise RuntimeError("nope")

    small.subscribe(boom, kinds=[EVICT])
    fill(small, "a", "b", "c", "d")
    assert small.keys() == ["b", "c", "d"]


# --- rename ---------------------------------------------------------------


def test_rename_to_new_key_at_capacity_evicts_nothing(small, recorder):
    fill(small, "a", "b", "c")
    recorder.clear()
    small.rename("a", "z")
    assert small.keys() == ["b", "c", "z"]
    assert kinds(recorder) == [(SET, "z"), (DELETE, "a")]
    assert small.stats()["evicted"] == 0


def test_rename_over_existing_key_at_capacity(small):
    fill(small, "a", "b", "c")
    small.rename("a", "b")
    assert small.keys() == ["b", "c"]
    assert small.get("b") == "a"
    assert small.stats()["evicted"] == 0


def test_rename_target_becomes_most_recent(small):
    fill(small, "a", "b", "c")
    small.rename("b", "z")
    small.set("d", 1)
    assert small.keys() == ["c", "d", "z"]


def test_rename_keeps_ttl_at_capacity(small, clock):
    small.set("a", 1, ttl=50)
    fill(small, "b", "c")
    small.rename("a", "z")
    assert small.ttl("z") == 50


# --- bookkeeping stays consistent ----------------------------------------


def test_deleted_keys_free_room(small):
    fill(small, "a", "b", "c")
    small.delete("a")
    small.set("d", 1)
    assert small.keys() == ["b", "c", "d"]
    assert small.stats()["evicted"] == 0


def test_lpop_to_empty_frees_room(small):
    small.rpush("l", 1)
    fill(small, "b", "c")
    small.lpop("l")
    small.set("d", 1)
    assert small.keys() == ["b", "c", "d"]
    assert small.stats()["evicted"] == 0


def test_clear_then_refill(small):
    fill(small, "a", "b", "c")
    small.clear()
    fill(small, "x", "y", "z", "w")
    assert small.keys() == ["w", "y", "z"]


def test_purge_expired_frees_room(small, clock):
    small.set("a", 1, ttl=1)
    fill(small, "b", "c")
    clock.advance(2)
    assert small.purge_expired() == 1
    fill(small, "d")
    assert small.keys() == ["b", "c", "d"]
    assert small.stats()["evicted"] == 0


def test_lazily_expired_key_frees_room(small, clock):
    small.set("a", 1, ttl=1)
    fill(small, "b", "c")
    clock.advance(2)
    assert not small.exists("a")
    fill(small, "d")
    assert small.keys() == ["b", "c", "d"]
    assert small.stats()["evicted"] == 0


def test_evicted_key_can_be_set_again(small):
    fill(small, "a", "b", "c", "d")
    small.set("a", "back")
    assert small.keys() == ["a", "c", "d"]


# --- snapshots ------------------------------------------------------------


def test_load_rejects_snapshot_larger_than_cap(clock, tmp_path):
    big = Store(clock=clock)
    fill(big, "a", "b", "c", "d")
    path = str(tmp_path / "s.json")
    dump(big, path)

    small = Store(clock=clock, max_keys=3)
    small.set("keep", 1)
    with pytest.raises(SnapshotError):
        load(small, path)
    assert small.keys() == ["keep"]


def test_load_exactly_at_cap(clock, tmp_path):
    big = Store(clock=clock)
    fill(big, "a", "b", "c")
    path = str(tmp_path / "s.json")
    dump(big, path)
    small = Store(clock=clock, max_keys=3)
    assert load(small, path) == 3
    assert small.stats()["evicted"] == 0


def test_loaded_recency_follows_file_order(clock, tmp_path):
    path = tmp_path / "s.json"
    entries = {k: {"value": k, "ttl": None} for k in ["m", "a", "z"]}
    path.write_text(json.dumps({"version": 1, "entries": entries}))
    store = Store(clock=clock, max_keys=3)
    assert load(store, str(path)) == 3
    store.set("new", 1)
    assert store.keys() == ["a", "new", "z"]


def test_load_into_unbounded_store_unchanged(store, tmp_path):
    path = tmp_path / "s.json"
    entries = {f"k{i}": {"value": i, "ttl": None} for i in range(10)}
    path.write_text(json.dumps({"version": 1, "entries": entries}))
    assert load(store, str(path)) == 10


def test_load_clears_old_recency(clock, tmp_path):
    path = tmp_path / "s.json"
    path.write_text(json.dumps({"version": 1, "entries": {"x": {"value": 1, "ttl": None}}}))
    store = Store(clock=clock, max_keys=2)
    fill(store, "a", "b")
    load(store, str(path))
    fill(store, "c", "d")
    assert store.keys() == ["c", "d"]


# --- command line ---------------------------------------------------------


def test_cli_stats_reports_evicted(small):
    for key in "abcd":
        execute(small, f"SET {key} 1")
    assert "evicted=1" in execute(small, "STATS").splitlines()
    assert execute(small, "GET a") == "(nil)"
    assert execute(small, "KEYS") == "b\nc\nd"


def test_main_max_keys_option():
    out = io.StringIO()
    script = "SET a 1\nSET b 2\nSET c 3\nGET a\nGET b\nGET c\n"
    assert main(["--max-keys", "2"], io.StringIO(script), out) == 0
    assert out.getvalue().splitlines() == ["OK", "OK", "OK", "(nil)", "2", "3"]


@pytest.mark.parametrize("value", ["0", "-4", "abc"])
def test_main_rejects_bad_max_keys(value, capsys):
    with pytest.raises(SystemExit) as info:
        main(["--max-keys", value], io.StringIO(""), io.StringIO())
    assert info.value.code == 2
    assert "max-keys" in capsys.readouterr().err


def test_main_without_option_is_unbounded():
    out = io.StringIO()
    script = "".join(f"SET k{i} 1\n" for i in range(30)) + "GET k0\n"
    assert main([], io.StringIO(script), out) == 0
    assert out.getvalue().splitlines()[-1] == "1"
