"""The one line of JSON a command prints for the app."""

import json

from lamplighter.app.json_line import failed, worked


def test_a_line_that_worked_gives_ok_and_the_command_s_fields() -> None:
    line = worked({"running": True, "heartbeat_at": None})
    assert line == '{"ok":true,"running":true,"heartbeat_at":null}\n'


def test_a_line_that_failed_gives_its_reason_and_words_as_written() -> None:
    line = failed("not_loaded", "Le service n’est pas chargé.")
    assert line.count("\n") == 1 and line.endswith("\n")
    assert "n’est" in line
    assert json.loads(line) == {
        "ok": False,
        "reason": "not_loaded",
        "message": "Le service n’est pas chargé.",
    }
