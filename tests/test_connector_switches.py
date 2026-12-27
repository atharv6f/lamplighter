"""The tools you switched off: kept beside the approved copy, left out of a run."""

from pathlib import Path

import pytest

from lamplighter.app.connector_limits import connector_limits
from lamplighter.app.connector_servers import ready_servers
from lamplighter.app.connector_switches import (
    Answers,
    never_used,
    read_answers,
    switched_on,
    switches_path,
    write_answers,
)
from tests.test_chat_connectors import with_folders
from tests.test_connector_approval import copy_text


def test_with_no_file_every_tool_is_on(tmp_path: Path) -> None:
    assert read_answers(str(tmp_path), "notes") == {}


def test_your_answers_read_back_as_written(tmp_path: Path) -> None:
    answers: Answers = {"notes__x": "never", "notes__list_notes": "allow"}
    write_answers(str(tmp_path), "notes", answers)
    assert read_answers(str(tmp_path), "notes") == answers
    assert never_used(answers) == {"notes__x"}
    # Written again whole: the answers are what was given last.
    write_answers(str(tmp_path), "notes", {"notes__x": "ask"})
    assert switches_path(str(tmp_path), "notes").read_text() == (
        '{"answers":{"notes__x":"ask"},"v":2}'
    )


def test_a_file_of_switches_reads_as_tools_never_to_be_used(tmp_path: Path) -> None:
    path = switches_path(str(tmp_path), "notes")
    path.parent.mkdir(parents=True)
    path.write_text('{"off":["notes__x"],"v":1}')
    assert read_answers(str(tmp_path), "notes") == {"notes__x": "never"}


@pytest.mark.parametrize(
    "text",
    [
        b"",
        b"\xff",
        b"[]",
        b'{"v": 1}',
        b'{"v": 2, "off": []}',
        b'{"v": 1, "off": [1]}',
        b'{"v": true, "off": []}',
        b'{"v": 1, "off": {}}',
        b'{"v": 2, "answers": []}',
        b'{"v": 2, "answers": {"notes__x": "maybe"}}',
        b'{"v": 3, "answers": {}}',
    ],
)
def test_a_file_that_does_not_read_holds_the_server_back(
    tmp_path: Path, text: bytes
) -> None:
    path = switches_path(str(tmp_path), "notes")
    path.parent.mkdir(parents=True)
    path.write_bytes(text)
    assert read_answers(str(tmp_path), "notes") == (
        "notes: which of its tools are switched off could not be read"
    )


def test_a_tool_switched_off_is_left_out_and_a_set_with_none_on_too(
    tmp_path: Path,
) -> None:
    config = with_folders(tmp_path, copy_text())
    limits = connector_limits(config)
    own, store = config.context.own_dir, config.store.dir
    [server] = ready_servers(own, store, limits).servers
    write_answers(store, "notes", {"notes__add_note": "never"})
    [one_off] = ready_servers(own, store, limits).servers
    assert one_off == switched_on(server, frozenset({"notes__add_note"}))
    assert [row.model_name for row in one_off.rows] == ["notes__list_notes"]
    assert one_off.sets == server.sets
    # The approved definitions stay, so an earlier change's undo is sent.
    assert one_off.hashes == server.hashes
    write_answers(
        store, "notes", {"notes__add_note": "never", "notes__list_notes": "never"}
    )
    [all_off] = ready_servers(own, store, limits).servers
    assert (all_off.rows, all_off.sets) == ((), ())


def test_a_server_whose_switches_do_not_read_is_left_out(tmp_path: Path) -> None:
    config = with_folders(tmp_path, copy_text())
    path = switches_path(config.store.dir, "notes")
    path.write_bytes(b"cut")
    ready = ready_servers(
        config.context.own_dir, config.store.dir, connector_limits(config)
    )
    assert ready.servers == ()
    assert ready.left_out == (
        "notes: which of its tools are switched off could not be read",
    )


def test_switches_that_cannot_be_read_hold_the_server_back(tmp_path: Path) -> None:
    # A path that cannot be read as a file, as root reads any file.
    config = with_folders(tmp_path, copy_text())
    switches_path(config.store.dir, "notes").mkdir()
    ready = ready_servers(
        config.context.own_dir, config.store.dir, connector_limits(config)
    )
    assert ready.servers == ()
    assert ready.left_out == (
        "notes: its file, copy or switches not read: Is a directory",
    )
