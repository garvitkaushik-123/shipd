import json

import pytest

import kvstore
from kvstore import SnapshotError, Store


def test_roundtrip_preserves_values(store, tmp_path):
    store.set("a", {"x": [1, 2.5, None, True]})
    store.set("b", "text")
    path = tmp_path / "snap.json"
    assert kvstore.dump(store, str(path)) == 2

    other = Store()
    assert kvstore.load(other, str(path)) == 2
    assert other.get("a") == {"x": [1, 2.5, None, True]}
    assert other.get("b") == "text"


def test_ttl_restarts_from_remaining_on_load(store, clock, tmp_path):
    store.set("k", 1, ttl=100)
    clock.advance(40)
    path = str(tmp_path / "snap.json")
    kvstore.dump(store, path)

    from kvstore import ManualClock

    new_clock = ManualClock(5_000_000.0)
    other = Store(clock=new_clock)
    kvstore.load(other, path)
    assert other.ttl("k") == pytest.approx(60)
    new_clock.advance(61)
    assert not other.exists("k")


def test_expired_entries_are_not_saved(store, clock, tmp_path):
    store.set("gone", 1, ttl=1)
    store.set("kept", 1)
    clock.advance(2)
    path = str(tmp_path / "snap.json")
    assert kvstore.dump(store, path) == 1
    other = Store()
    kvstore.load(other, path)
    assert other.keys() == ["kept"]


def test_load_replaces_existing_contents(store, tmp_path):
    path = str(tmp_path / "snap.json")
    store.set("a", 1)
    kvstore.dump(store, path)
    other = Store()
    other.set("stale", 1)
    kvstore.load(other, path)
    assert other.keys() == ["a"]


def test_load_emits_no_events(store, tmp_path):
    path = str(tmp_path / "snap.json")
    store.set("a", 1)
    kvstore.dump(store, path)
    other = Store()
    seen = []
    other.subscribe(seen.append)
    kvstore.load(other, path)
    assert seen == []


def test_missing_file(store, tmp_path):
    with pytest.raises(SnapshotError):
        kvstore.load(store, str(tmp_path / "nope.json"))


@pytest.mark.parametrize(
    "content",
    [
        "not json",
        "[]",
        json.dumps({"version": 99, "entries": {}}),
        json.dumps({"version": 1}),
        json.dumps({"version": 1, "entries": {"a": 5}}),
        json.dumps({"version": 1, "entries": {"a": {"ttl": 3}}}),
        json.dumps({"version": 1, "entries": {"a": {"value": 1, "ttl": -1}}}),
        json.dumps({"version": 1, "entries": {"a": {"value": 1, "ttl": "soon"}}}),
        json.dumps({"version": 1, "entries": {"": {"value": 1}}}),
    ],
)
def test_malformed_snapshots_leave_store_untouched(store, tmp_path, content):
    path = tmp_path / "bad.json"
    path.write_text(content)
    store.set("keep", 1)
    with pytest.raises(SnapshotError):
        kvstore.load(store, str(path))
    assert store.keys() == ["keep"]


def test_dump_failure_is_reported_and_leaves_no_temp_files(store, tmp_path):
    store.set("a", 1)
    with pytest.raises(SnapshotError):
        kvstore.dump(store, str(tmp_path / "missing_dir" / "snap.json"))
    assert list(tmp_path.iterdir()) == []


def test_dump_overwrites_atomically(store, tmp_path):
    path = tmp_path / "snap.json"
    store.set("a", 1)
    kvstore.dump(store, str(path))
    store.set("a", 2)
    kvstore.dump(store, str(path))
    assert [p.name for p in tmp_path.iterdir()] == ["snap.json"]
    assert json.loads(path.read_text())["entries"]["a"]["value"] == 2
