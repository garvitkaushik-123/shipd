import pytest

from kvstore import (
    InvalidKeyError,
    InvalidValueError,
    KeyNotFoundError,
    Store,
    WrongTypeError,
)


def test_set_get_roundtrip(store):
    assert store.set("a", {"x": [1, 2]}) is True
    assert store.get("a") == {"x": [1, 2]}


def test_get_missing_raises_or_defaults(store):
    with pytest.raises(KeyNotFoundError) as info:
        store.get("nope")
    assert info.value.key == "nope"
    assert store.get("nope", None) is None
    assert store.get("nope", 7) == 7


def test_values_are_copied_in_and_out(store):
    payload = {"items": [1]}
    store.set("k", payload)
    payload["items"].append(2)
    assert store.get("k") == {"items": [1]}
    fetched = store.get("k")
    fetched["items"].append(3)
    assert store.get("k") == {"items": [1]}


def test_overwrite_replaces_value(store):
    store.set("k", 1)
    store.set("k", "two")
    assert store.get("k") == "two"


def test_nx_and_xx(store):
    assert store.set("k", 1, nx=True) is True
    assert store.set("k", 2, nx=True) is False
    assert store.get("k") == 1
    assert store.set("other", 1, xx=True) is False
    assert not store.exists("other")
    assert store.set("k", 3, xx=True) is True
    assert store.get("k") == 3


def test_nx_and_xx_together_is_an_error(store):
    with pytest.raises(ValueError):
        store.set("k", 1, nx=True, xx=True)


def test_keep_ttl_conflicts_with_ttl(store):
    with pytest.raises(ValueError):
        store.set("k", 1, ttl=5, keep_ttl=True)


def test_invalid_inputs_do_not_modify_store(store):
    store.set("k", 1)
    with pytest.raises(InvalidKeyError):
        store.set("", 2)
    with pytest.raises(InvalidValueError):
        store.set("k", object())
    assert store.get("k") == 1
    assert len(store) == 1


def test_delete(store):
    store.set("k", 1)
    assert store.delete("k") is True
    assert store.delete("k") is False
    assert not store.exists("k")


def test_len_and_contains(store):
    store.mset({"a": 1, "b": 2})
    assert len(store) == 2
    assert "a" in store
    assert "zzz" not in store
    assert 5 not in store


def test_incr_decr(store):
    assert store.incr("n") == 1
    assert store.incr("n", 10) == 11
    assert store.decr("n", 4) == 7
    assert store.get("n") == 7


def test_incr_wrong_type(store):
    store.set("s", "text")
    store.set("b", True)
    store.set("f", 1.5)
    for key in ("s", "b", "f"):
        with pytest.raises(WrongTypeError):
            store.incr(key)


def test_incr_bad_amount(store):
    for amount in (1.5, True, "1"):
        with pytest.raises(InvalidValueError):
            store.incr("n", amount)


def test_mget_skips_missing(store):
    store.mset({"a": 1, "b": 2})
    assert store.mget(["a", "b", "c"]) == {"a": 1, "b": 2}


def test_mset_is_all_or_nothing_on_validation(store):
    with pytest.raises(InvalidValueError):
        store.mset({"good": 1, "bad": object()})
    assert len(store) == 0


def test_keys_patterns_sorted(store):
    store.mset({"user:2": 1, "user:1": 1, "order:1": 1, "Usr": 1})
    assert store.keys() == ["Usr", "order:1", "user:1", "user:2"]
    assert store.keys("user:*") == ["user:1", "user:2"]
    assert store.keys("user:?") == ["user:1", "user:2"]
    assert store.keys("usr") == []


def test_rename_keeps_value_and_ttl(store, clock):
    store.set("a", [1], ttl=10)
    clock.advance(4)
    store.rename("a", "b")
    assert not store.exists("a")
    assert store.get("b") == [1]
    assert store.ttl("b") == pytest.approx(6)


def test_rename_overwrites_destination(store):
    store.set("a", 1)
    store.set("b", 2, ttl=100)
    store.rename("a", "b")
    assert store.get("b") == 1
    assert store.ttl("b") is None


def test_rename_missing_source(store):
    with pytest.raises(KeyNotFoundError):
        store.rename("ghost", "b")


def test_rename_to_self_is_noop(store):
    store.set("a", 1)
    store.rename("a", "a")
    assert store.get("a") == 1


def test_clear_counts_live_keys(store, clock):
    store.set("a", 1)
    store.set("b", 1, ttl=1)
    clock.advance(2)
    assert store.clear() == 1
    assert len(store) == 0


def test_stats_track_activity(store):
    store.set("a", 1)
    store.get("a")
    store.get("zzz", None)
    store.delete("a")
    stats = store.stats()
    assert stats["hits"] == 1
    assert stats["misses"] == 1
    assert stats["sets"] == 1
    assert stats["deletes"] == 1
    assert stats["keys"] == 0


def test_default_clock_is_wall_clock():
    store = Store()
    store.set("k", 1, ttl=60)
    assert 0 < store.ttl("k") <= 60
