"""The check of the trial app's acts against the trial copy's saved acts."""

import json
import sqlite3
from pathlib import Path

from lamplighter.adapters.sqlite.database import LINK_LAYOUT
from lamplighter.ports.json_value import JsonObject
from scripts.trial.app_requests_check import acts_saved, acts_sent, main, problems

HELLO: JsonObject = {"protocols": [1], "client": {"name": "test", "version": "0.0.1"}}
STARTED: JsonObject = {"request_id": "made-up-1", "text": "Hello", "kept_here": False}


def recording(folder: Path, lines: list[tuple[str, JsonObject]]) -> Path:
    path = folder / "made-up.jsonl"
    path.write_text(
        "".join(json.dumps({"from": end, "line": line}) + "\n" for end, line in lines),
        encoding="utf-8",
    )
    return path


def request(number: int, method: str, params: JsonObject) -> tuple[str, JsonObject]:
    return "client", {
        "jsonrpc": "2.0",
        "id": number,
        "method": method,
        "params": params,
    }


def answered(number: int) -> tuple[str, JsonObject]:
    return "service", {"jsonrpc": "2.0", "id": number, "result": {}}


def refused(number: int) -> tuple[str, JsonObject]:
    return "service", {"jsonrpc": "2.0", "id": number, "error": {"code": -32000}}


def store(folder: Path, saved: list[tuple[str, str]]) -> Path:
    (folder / "store").mkdir()
    connection = sqlite3.connect(folder / "store" / "state.db")
    connection.execute(LINK_LAYOUT[0])
    connection.executemany(
        "INSERT INTO act_requests VALUES (?, ?, 'h', '{}', NULL, NULL, 't', 1)", saved
    )
    connection.commit()
    connection.close()
    return folder / "store"


def test_a_repeat_after_a_cut_on_a_new_connection_is_the_same_act(
    tmp_path: Path,
) -> None:
    path = recording(
        tmp_path,
        [
            request(1, "link.hello", HELLO),
            request(2, "session.start", STARTED),
            # Cut before the answer; the app links again and repeats it.
            request(1, "link.hello", HELLO),
            request(2, "session.start", {**STARTED, "confirm": {"made": "up"}}),
            answered(2),
            request(3, "status.get", {}),
            answered(3),
        ],
    )
    sent = acts_sent(path)
    assert [(act.call, act.done) for act in sent] == [
        ("session.start", False),
        ("session.start", True),
    ]
    assert problems(sent, {"made-up-1": "session.start"}) == []


def test_each_broken_rule_is_named_once(tmp_path: Path) -> None:
    path = recording(
        tmp_path,
        [
            request(1, "link.hello", HELLO),
            request(2, "session.start", STARTED),
            answered(2),
            request(3, "session.start", {**STARTED, "text": "Bye"}),
            refused(3),
            request(4, "session.start", {**STARTED, "text": "Bye"}),
            request(5, "folder.add", {"request_id": "made-up-2", "name": "Trips"}),
            answered(5),
        ],
    )
    found = problems(acts_sent(path), {"made-up-2": "folder.remove"})
    assert found == [
        "session.start made-up-1 was answered done but is not saved",
        "session.start made-up-1 was sent again with other params",
        "folder.add made-up-2 is saved as folder.remove",
    ]


def test_the_store_is_read_and_a_clean_session_exits_zero(tmp_path: Path) -> None:
    folder = store(tmp_path, [("made-up-1", "session.start")])
    assert acts_saved(folder) == {"made-up-1": "session.start"}
    path = recording(
        tmp_path,
        [
            request(1, "link.hello", HELLO),
            request(2, "session.start", STARTED),
            answered(2),
        ],
    )
    assert main([str(path), str(folder)]) == 0
    (tmp_path / "other").mkdir()
    assert main([str(path), str(store(tmp_path / "other", []))]) == 1


def test_an_answer_on_a_new_connection_is_not_taken_for_an_act_cut_before(
    tmp_path: Path,
) -> None:
    path = recording(
        tmp_path,
        [
            request(1, "link.hello", HELLO),
            request(2, "session.start", STARTED),
            # Cut, and the app never repeated it: the service did not save it.
            request(1, "link.hello", HELLO),
            request(2, "status.get", {}),
            answered(2),
        ],
    )
    assert [act.done for act in acts_sent(path)] == [False]
    assert problems(acts_sent(path), {}) == []
