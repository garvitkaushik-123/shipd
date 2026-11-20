import pytest

from kvstore import KeyNotFoundError, WrongTypeError


def test_rpush_and_lrange(store):
    assert store.rpush("l", 1, 2) == 2
    assert store.rpush("l", 3) == 3
    assert store.lrange("l") == [1, 2, 3]


def test_lpush_reverses_argument_order(store):
    store.lpush("l", 1, 2, 3)
    assert store.lrange("l") == [3, 2, 1]


def test_lrange_bounds(store):
    store.rpush("l", *range(5))
    assert store.lrange("l", 1, 3) == [1, 2, 3]
    assert store.lrange("l", -2, -1) == [3, 4]
    assert store.lrange("l", 3, 1) == []
    assert store.lrange("l", 0, 100) == [0, 1, 2, 3, 4]
    assert store.lrange("l", -100, 1) == [0, 1]
    assert store.lrange("missing") == []


def test_lpop_and_empty_list_removes_key(store):
    store.rpush("l", "a", "b")
    assert store.lpop("l") == "a"
    assert store.lpop("l") == "b"
    assert not store.exists("l")
    with pytest.raises(KeyNotFoundError):
        store.lpop("l")


def test_llen(store):
    assert store.llen("l") == 0
    store.rpush("l", 1, 1, 1)
    assert store.llen("l") == 3


def test_list_ops_on_non_list(store):
    store.set("s", "text")
    with pytest.raises(WrongTypeError):
        store.rpush("s", 1)
    with pytest.raises(WrongTypeError):
        store.llen("s")
    with pytest.raises(WrongTypeError):
        store.lpop("s")


def test_push_preserves_ttl(store, clock):
    store.rpush("l", 1)
    store.expire("l", 10)
    clock.advance(3)
    store.rpush("l", 2)
    assert store.ttl("l") == pytest.approx(7)


def test_nested_values_in_lists_are_copied(store):
    inner = {"a": 1}
    store.rpush("l", inner)
    inner["a"] = 2
    assert store.lrange("l") == [{"a": 1}]
