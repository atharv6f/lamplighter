"""A fixture made from a recording of the real link holds only what the
service could send, with each read's params and answer as recorded."""

import json
from pathlib import Path
from typing import Any

from scripts.fixture_from_recording import answered_calls, fixture_from
from tests.owner_link.test_app_fixtures import fixture_problems

CONVERSATIONS = Path(__file__).resolve().parent / "conversations"


def _recorded(name: str) -> list[dict[str, Any]]:
    text = (CONVERSATIONS / f"{name}.jsonl").read_text()
    return [json.loads(line) for line in text.splitlines() if line]


def _watch_open(status: dict[str, Any]) -> list[dict[str, Any]]:
    """A made-up watch.open and its answer, holding the recorded status."""
    snapshot: dict[str, Any] = {
        "head_pos": 1,
        "start_over": False,
        "status": status,
        "questions": [],
        "attention": [],
        "waiting": [],
        "revs": {},
    }
    return [
        {
            "from": "client",
            "line": {"jsonrpc": "2.0", "id": 90, "method": "watch.open"},
        },
        {"from": "service", "line": {"jsonrpc": "2.0", "id": 90, "result": snapshot}},
    ]


def test_a_recorded_talk_makes_a_fixture_the_service_could_send() -> None:
    lines = _recorded("first_call")
    answer = lines[3]["line"]["result"]
    fixture = fixture_from(lines + _watch_open(answer["status"]), "Status", "status")
    assert fixture_problems(fixture) == []
    assert fixture["hello"] == lines[1]["line"]["result"]
    assert fixture["records"]["status"] == answer["status"]
    assert fixture["watcher"] == "serving"
    assert [read["method"] for read in fixture["reads"]] == ["status.get"]
    assert fixture["reads"][0]["answer"] == {"result": answer}


def test_a_refused_read_is_kept_as_its_refusal() -> None:
    # The recorded refusal, answered to a read the app could send.
    recorded = _recorded("refusals")
    refusal = recorded[-1]["line"]
    asked: dict[str, Any] = {
        "jsonrpc": "2.0",
        "id": refusal["id"],
        "method": "status.get",
        "params": {},
    }
    # The hello that was taken, then the read.
    lines: list[dict[str, Any]] = recorded[2:4] + [
        {"from": "client", "line": asked},
        {"from": "service", "line": refusal},
    ]
    fixture = fixture_from(lines, "Status", "status")
    assert fixture_problems(fixture) == []
    assert fixture["reads"] == [
        {
            "method": "status.get",
            "params": {},
            "answer": {"error": refusal["error"]["data"]},
        }
    ]
    assert fixture["watcher"] == "connecting"


def test_a_request_never_answered_is_left_out() -> None:
    lines: list[dict[str, Any]] = [
        {"from": "client", "line": {"id": 1, "method": "session.list", "params": {}}},
        {"from": "client", "line": {"id": 2, "method": "status.get", "params": {}}},
        {"from": "service", "line": {"id": 2, "result": {}}},
    ]
    assert [request["id"] for request, _ in answered_calls(lines)] == [2]
