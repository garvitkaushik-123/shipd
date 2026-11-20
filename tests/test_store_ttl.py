import pytest

from kvstore import InvalidTTLError, KeyNotFoundError


def test_key_expires_exactly_at_deadline(store, clock):
    store.set("k", "v", ttl=10)
    clock.advance(9.999)
    assert store.get("k") == "v"
    clock.advance(0.001)
    assert not store.exists("k")
    with pytest.raises(KeyNotFoundError):
        store.get("k")


def test_ttl_accepts_duration_strings(store):
    store.set("k", 1, ttl="1m30s")
    assert store.ttl("k") == pytest.approx(90)


def test_ttl_reports_remaining(store, clock):
    store.set("k", 1, ttl=10)
    clock.advance(3)
    assert store.ttl("k") == pytest.approx(7)


def test_ttl_none_without_expiry(store):
    store.set("k", 1)
    assert store.ttl("k") is None


def test_ttl_of_missing_key(store):
    with pytest.raises(KeyNotFoundError):
        store.ttl("nope")


@pytest.mark.parametrize("bad", [0, -3, "0s", "nonsense", True, float("inf")])
def test_invalid_ttl_rejected_without_side_effects(store, bad):
    store.set("k", "old")
    with pytest.raises(InvalidTTLError):
        store.set("k", "new", ttl=bad)
    assert store.get("k") == "old"


def test_plain_set_clears_expiry(store):
    store.set("k", 1, ttl=10)
    store.set("k", 2)
    assert store.ttl("k") is None


def test_keep_ttl_preserves_expiry(store, clock):
    store.set("k", 1, ttl=10)
    clock.advance(4)
    store.set("k", 2, keep_ttl=True)
    assert store.ttl("k") == pytest.approx(6)
    assert store.get("k") == 2


def test_keep_ttl_on_new_key_means_no_expiry(store):
    store.set("k", 1, keep_ttl=True)
    assert store.ttl("k") is None


def test_expire_and_persist(store, clock):
    store.set("k", 1)
    assert store.expire("k", 5) is True
    assert store.ttl("k") == pytest.approx(5)
    assert store.persist("k") is True
    assert store.persist("k") is False
    assert store.ttl("k") is None
    assert store.expire("missing", 5) is False


def test_expire_validates_ttl(store):
    store.set("k", 1)
    with pytest.raises(InvalidTTLError):
        store.expire("k", -1)


def test_incr_preserves_ttl(store, clock):
    store.set("n", 1, ttl=10)
    clock.advance(2)
    store.incr("n")
    assert store.ttl("n") == pytest.approx(8)


def test_incr_on_expired_key_starts_from_zero(store, clock):
    store.set("n", 41, ttl=1)
    clock.advance(5)
    assert store.incr("n") == 1
    assert store.ttl("n") is None


def test_nx_succeeds_over_expired_key(store, clock):
    store.set("k", "old", ttl=1)
    clock.advance(2)
    assert store.set("k", "new", nx=True) is True
    assert store.get("k") == "new"


def test_xx_fails_over_expired_key(store, clock):
    store.set("k", "old", ttl=1)
    clock.advance(2)
    assert store.set("k", "new", xx=True) is False


def test_keys_and_len_ignore_expired(store, clock):
    store.set("live", 1)
    store.set("dead", 1, ttl=1)
    clock.advance(1)
    assert store.keys() == ["live"]
    assert len(store) == 1


def test_purge_expired(store, clock):
    store.set("a", 1, ttl=1)
    store.set("b", 1, ttl=2)
    store.set("c", 1)
    clock.advance(1.5)
    assert store.purge_expired() == 1
    assert store.purge_expired() == 0
    assert store.stats()["expired"] == 1


def test_rename_onto_expired_destination(store, clock):
    store.set("a", 1)
    store.set("b", 2, ttl=1)
    clock.advance(2)
    store.rename("a", "b")
    assert store.get("b") == 1
