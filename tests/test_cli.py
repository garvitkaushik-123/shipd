import io

import pytest

from kvstore import CommandError, KVError, ManualClock, Store
from kvstore.__main__ import main
from kvstore.cli import execute, parse_value, run


def test_parse_value():
    assert parse_value("5") == 5
    assert parse_value("1.5") == 1.5
    assert parse_value("true") is True
    assert parse_value("null") is None
    assert parse_value("[1,2]") == [1, 2]
    assert parse_value('{"a":1}') == {"a": 1}
    assert parse_value("hello") == "hello"
    assert parse_value("NaN") == "NaN"
    assert parse_value("Infinity") == "Infinity"


def test_set_get(store):
    assert execute(store, "SET greeting hello") == "OK"
    assert execute(store, "GET greeting") == '"hello"'
    assert execute(store, 'SET msg "hello world"') == "OK"
    assert execute(store, "GET msg") == '"hello world"'
    assert execute(store, "SET n 42") == "OK"
    assert execute(store, "GET n") == "42"


def test_get_missing(store):
    assert execute(store, "GET nope") == "(nil)"


def test_commands_are_case_insensitive(store):
    execute(store, "set a 1")
    assert execute(store, "Get a") == "1"


def test_set_options(store):
    assert execute(store, "SET a 1 NX") == "OK"
    assert execute(store, "SET a 2 NX") == "(nil)"
    assert execute(store, "SET b 2 XX") == "(nil)"
    assert execute(store, "SET a 3 EX 1m") == "OK"
    assert execute(store, "TTL a") == "60"
    assert execute(store, "SET a 4 KEEPTTL") == "OK"
    assert execute(store, "TTL a") == "60"


def test_set_option_errors(store):
    with pytest.raises(CommandError):
        execute(store, "SET a 1 EX")
    with pytest.raises(CommandError):
        execute(store, "SET a 1 BOGUS")
    with pytest.raises(CommandError):
        execute(store, "SET a 1 NX XX")
    with pytest.raises(KVError):
        execute(store, "SET a 1 EX nonsense")


def test_ttl_codes(store, clock):
    execute(store, "SET a 1")
    assert execute(store, "TTL a") == "-1"
    assert execute(store, "TTL ghost") == "-2"
    execute(store, "EXPIRE a 10")
    clock.advance(2.5)
    assert execute(store, "TTL a") == "7.5"
    assert execute(store, "PERSIST a") == "1"
    assert execute(store, "PERSIST a") == "0"


def test_counters(store):
    assert execute(store, "INCR n") == "1"
    assert execute(store, "INCR n 5") == "6"
    assert execute(store, "DECR n 2") == "4"
    with pytest.raises(CommandError):
        execute(store, "INCR n abc")


def test_del_exists_multiple(store):
    execute(store, "SET a 1")
    execute(store, "SET b 1")
    assert execute(store, "EXISTS a b c") == "2"
    assert execute(store, "DEL a b c") == "2"


def test_keys(store):
    assert execute(store, "KEYS") == "(empty)"
    execute(store, "SET b 1")
    execute(store, "SET a 1")
    assert execute(store, "KEYS") == "a\nb"
    assert execute(store, "KEYS b*") == "b"


def test_lists(store):
    assert execute(store, "RPUSH l 1 2 3") == "3"
    assert execute(store, "LPUSH l 0") == "4"
    assert execute(store, "LRANGE l 0 -1") == "[0, 1, 2, 3]"
    assert execute(store, "LPOP l") == "0"
    assert execute(store, "LLEN l") == "3"


def test_rename_flush_purge_stats(store, clock):
    execute(store, "SET a 1")
    execute(store, "RENAME a b")
    assert execute(store, "GET b") == "1"
    execute(store, "SET c 1 EX 1")
    clock.advance(2)
    assert execute(store, "PURGE") == "1"
    assert execute(store, "FLUSH") == "1"
    assert "keys=0" in execute(store, "STATS")


def test_save_and_load(store, tmp_path):
    path = str(tmp_path / "s.json")
    execute(store, "SET a 1")
    assert execute(store, f"SAVE {path}") == "1"
    execute(store, "FLUSH")
    assert execute(store, f"LOAD {path}") == "1"
    assert execute(store, "GET a") == "1"


@pytest.mark.parametrize("line", ["", "   ", "FROB x", "GET", "GET a b", "SET a", 'SET a "unterminated'])
def test_bad_commands(store, line):
    with pytest.raises(CommandError):
        execute(store, line)


def test_run_reports_errors_and_stops_at_quit(store):
    out = io.StringIO()
    script = ["# comment", "", "SET a 1", "FROB", "GET a", "QUIT", "GET a"]
    run(store, script, out)
    assert out.getvalue().splitlines() == ["OK", "ERR unknown command: 'FROB'", "1"]


def test_main_loads_and_saves_snapshot(tmp_path):
    snap = str(tmp_path / "state.json")
    out = io.StringIO()
    assert main(["--snapshot", snap], io.StringIO("SET a 1\n"), out) == 0
    out = io.StringIO()
    assert main(["--snapshot", snap], io.StringIO("GET a\n"), out) == 0
    assert out.getvalue() == "1\n"


def test_main_bad_snapshot_exit_code(tmp_path, capsys):
    snap = tmp_path / "bad.json"
    snap.write_text("garbage")
    assert main(["--snapshot", str(snap)], io.StringIO(""), io.StringIO()) == 2
    assert "error:" in capsys.readouterr().err
