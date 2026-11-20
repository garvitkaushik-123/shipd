import pytest

from kvstore.durations import normalize_ttl, parse_duration
from kvstore.errors import InvalidTTLError


@pytest.mark.parametrize(
    "text, expected",
    [
        ("90", 90.0),
        ("1.5", 1.5),
        ("250ms", 0.25),
        ("30s", 30.0),
        ("5m", 300.0),
        ("2h", 7200.0),
        ("1d", 86400.0),
        ("1h30m", 5400.0),
        ("1m30s", 90.0),
        ("  10S ", 10.0),
        ("1.5h", 5400.0),
    ],
)
def test_parse_valid(text, expected):
    assert parse_duration(text) == pytest.approx(expected)


@pytest.mark.parametrize(
    "text", ["", "   ", "abc", "10x", "-5", "0", "0s", "nan", "inf", "1h-5m", "s10", "1 h"]
)
def test_parse_invalid(text):
    with pytest.raises(InvalidTTLError):
        parse_duration(text)


def test_normalize_accepts_numbers_and_strings():
    assert normalize_ttl(5) == 5.0
    assert normalize_ttl(0.5) == 0.5
    assert normalize_ttl("1m") == 60.0


@pytest.mark.parametrize("bad", [True, False, 0, -1, float("inf"), float("nan"), None, [1], b"5"])
def test_normalize_rejects(bad):
    with pytest.raises(InvalidTTLError):
        normalize_ttl(bad)
