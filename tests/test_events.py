from kvstore import DELETE, EXPIRE, SET, Event


def kinds(events):
    return [(e.kind, e.key) for e in events]


def test_set_and_delete_events(store, recorder):
    store.set("a", [1])
    store.delete("a")
    assert kinds(recorder) == [(SET, "a"), (DELETE, "a")]
    assert recorder[0].value == [1]
    assert recorder[1].value is None


def test_event_carries_clock_timestamp(store, recorder, clock):
    clock.advance(5)
    store.set("a", 1)
    assert recorder[0].timestamp == 1005.0


def test_event_value_is_a_copy(store, recorder):
    store.set("a", [1])
    recorder[0].value.append(2)
    assert store.get("a") == [1]


def test_no_event_for_failed_conditional_set(store, recorder):
    store.set("a", 1)
    recorder.clear()
    store.set("a", 2, nx=True)
    store.delete("missing")
    assert recorder == []


def test_expire_event_emitted_once_on_discovery(store, recorder, clock):
    store.set("a", 1, ttl=1)
    recorder.clear()
    clock.advance(2)
    store.exists("a")
    store.exists("a")
    assert kinds(recorder) == [(EXPIRE, "a")]


def test_purge_emits_expire_events(store, recorder, clock):
    store.set("a", 1, ttl=1)
    store.set("b", 1, ttl=1)
    recorder.clear()
    clock.advance(1)
    store.purge_expired()
    assert sorted(kinds(recorder)) == [(EXPIRE, "a"), (EXPIRE, "b")]


def test_incr_emits_set(store, recorder):
    store.incr("n")
    assert recorder == [Event(SET, "n", 1, 1000.0)]


def test_kind_filter(store):
    seen = []
    store.subscribe(seen.append, kinds=[DELETE])
    store.set("a", 1)
    store.delete("a")
    assert kinds(seen) == [(DELETE, "a")]


def test_unsubscribe(store):
    seen = []
    off = store.subscribe(seen.append)
    store.set("a", 1)
    off()
    store.set("b", 1)
    assert kinds(seen) == [(SET, "a")]


def test_failing_subscriber_does_not_break_store(store):
    def boom(event):
        raise RuntimeError("nope")

    seen = []
    store.subscribe(boom)
    store.subscribe(seen.append)
    assert store.set("a", 1) is True
    assert store.get("a") == 1
    assert kinds(seen) == [(SET, "a")]


def test_unknown_kind_rejected(store):
    import pytest

    with pytest.raises(ValueError):
        store.subscribe(lambda e: None, kinds=["explode"])


def test_rename_events(store, recorder):
    store.set("a", 1)
    recorder.clear()
    store.rename("a", "b")
    assert kinds(recorder) == [(SET, "b"), (DELETE, "a")]


def test_lpop_last_element_emits_delete(store, recorder):
    store.rpush("l", 1)
    recorder.clear()
    store.lpop("l")
    assert kinds(recorder) == [(DELETE, "l")]
