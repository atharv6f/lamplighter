"""The request book: the app's recorded requests, replayed on the whole service."""

import json
import shutil
from pathlib import Path

from lamplighter.ports.json_value import JsonObject
from tests.owner_link.record import path_of
from tests.owner_link.request_book import (
    ANSWERED,
    connections_of,
    main,
    own_request_ids,
    replayed_on_a_new_service,
    report,
)

HELLO: JsonObject = {"protocols": [1], "client": {"name": "test", "version": "0.0.1"}}


def recording(folder: Path, calls: list[tuple[str, JsonObject]]) -> Path:
    # The app's lines, each followed by a made-up answer that the replay
    # must pass over, since it asks the service again.
    path = folder / "made-up.jsonl"
    lines: list[str] = []
    for number, (method, params) in enumerate(calls, start=1):
        sent: JsonObject = {
            "jsonrpc": "2.0",
            "id": number,
            "method": method,
            "params": params,
        }
        answer: JsonObject = {"jsonrpc": "2.0", "id": number, "result": {}}
        lines += [
            json.dumps({"from": "client", "line": sent}),
            json.dumps({"from": "service", "line": answer}),
        ]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def test_the_apps_requests_are_cut_into_connections_at_each_hello(
    tmp_path: Path,
) -> None:
    path = recording(
        tmp_path,
        [("link.hello", HELLO), ("status.get", {}), ("link.hello", HELLO)],
    )
    cut = connections_of(path)
    assert [[request.method for request in each] for each in cut] == [
        ["link.hello", "status.get"],
        ["link.hello"],
    ]
    # Each place is the request's line in the file, answers counted.
    assert [request.place for request in cut[0]] == [
        "made-up.jsonl:1",
        "made-up.jsonl:3",
    ]


def test_requests_the_service_takes_pass_and_the_rest_are_named(
    tmp_path: Path,
) -> None:
    started = {"request_id": "made-up-request", "text": "Hello", "private": False}
    path = recording(
        tmp_path,
        [
            ("link.hello", HELLO),
            # The stream's own messages come between the answers after it.
            ("watch.open", {"after_pos": 0}),
            ("status.get", {}),
            ("session.start", started),
            # The same request id again, for other params.
            ("session.start", {**started, "text": "Bye"}),
        ],
    )
    answers = replayed_on_a_new_service(connections_of(path))
    assert [answer.outcome for answer in answers] == [
        ANSWERED,
        ANSWERED,
        ANSWERED,
        ANSWERED,
        "same_request_differs",
    ]
    assert [answer.wrong for answer in answers] == [False] * 4 + [True]
    found = report(answers)
    assert found[0].startswith(
        "WRONG session.start at made-up.jsonl:9: same_request_differs."
    )
    assert "never sent: status.get" not in found
    assert "never sent: memory.list" in found


def test_the_recorded_conversations_fail_only_where_the_client_was_wrong() -> None:
    names = ["first_call", "before_hello", "refusals"]
    connections = [each for name in names for each in connections_of(path_of(name))]
    answers = replayed_on_a_new_service(connections)
    assert [(a.request.place, a.outcome) for a in answers if a.wrong] == [
        ("before_hello.jsonl:1", "bad_request"),
        ("refusals.jsonl:5", "not_offered"),
        ("refusals.jsonl:7", "bad_request"),
    ]
    # A hello for a version the service does not speak is the rules at work.
    assert "version_not_spoken" in [answer.outcome for answer in answers]


def test_the_book_exits_one_only_when_an_answer_was_wrong() -> None:
    assert main([str(path_of("first_call"))]) == 0
    assert main([str(path_of("refusals"))]) == 1


def test_a_folder_is_read_for_its_recordings_and_an_empty_one_fails(
    tmp_path: Path,
) -> None:
    assert main([str(tmp_path)]) == 2
    (tmp_path / "notes.txt").write_text("not a recording", encoding="utf-8")
    shutil.copy(path_of("first_call"), tmp_path / "first_call.jsonl")
    assert main([str(tmp_path)]) == 0


def test_two_connections_may_count_their_request_ids_from_the_same_start(
    tmp_path: Path,
) -> None:
    # Two drawings of a fixture, each sending its first act with the same id.
    started = {"request_id": "made-up-id-1", "text": "Hello", "private": False}
    path = recording(
        tmp_path,
        [
            ("link.hello", HELLO),
            ("session.start", started),
            ("link.hello", HELLO),
            ("session.start", {**started, "text": "Bye"}),
        ],
    )
    answers = replayed_on_a_new_service(connections_of(path))
    assert [answer.outcome for answer in answers] == [ANSWERED] * 4


def test_a_request_id_is_made_its_own_but_kept_within_its_connection(
    tmp_path: Path,
) -> None:
    started = {"request_id": "made-up-id-1", "text": "Hello", "private": False}
    path = recording(
        tmp_path,
        [("link.hello", HELLO), ("session.start", started), ("session.start", started)],
    )
    owned = own_request_ids(connections_of(path)[0], 7)
    made_own = {**started, "request_id": "made-up-id-1-7"}
    assert [request.line["params"] for request in owned] == [HELLO, made_own, made_own]
