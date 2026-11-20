import pytest

from kvstore.errors import InvalidKeyError, InvalidValueError
from kvstore.validation import MAX_KEY_LENGTH, validate_key, validate_value


def test_key_ok():
    assert validate_key("user:1") == "user:1"
    assert validate_key("k" * MAX_KEY_LENGTH)


@pytest.mark.parametrize("bad", ["", 1, None, b"k", "k" * (MAX_KEY_LENGTH + 1)])
def test_key_rejected(bad):
    with pytest.raises(InvalidKeyError):
        validate_key(bad)


def test_value_copy_is_deep():
    original = {"a": [1, 2, {"b": 3}]}
    copy = validate_value(original)
    assert copy == original
    copy["a"][2]["b"] = 99
    assert original["a"][2]["b"] == 3


@pytest.mark.parametrize("value", [None, True, 3, 2.5, "x", [], {}, [1, [2, [3]]], {"k": None}])
def test_value_accepts_json_types(value):
    assert validate_value(value) == value


@pytest.mark.parametrize(
    "value",
    [float("nan"), float("inf"), b"bytes", {1: "x"}, object(), {"a": {1, 2}}, (1, 2), {"k": object()}],
)
def test_value_rejects(value):
    with pytest.raises(InvalidValueError):
        validate_value(value)


def test_value_depth_limit():
    value = []
    for _ in range(100):
        value = [value]
    with pytest.raises(InvalidValueError):
        validate_value(value)
