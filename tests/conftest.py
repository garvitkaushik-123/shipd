import pytest

from kvstore import ManualClock, Store


@pytest.fixture
def clock():
    return ManualClock(1000.0)


@pytest.fixture
def store(clock):
    return Store(clock=clock)


@pytest.fixture
def recorder(store):
    """Subscribe to every event and return the list that collects them."""
    seen = []
    store.subscribe(seen.append)
    return seen
