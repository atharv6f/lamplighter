"""The Mac app's fixtures: every record in one must be one the service could send.

The app reads what the service sends leniently, so a field the service would
never send could sit in a fixture unnoticed. The service's strict reader
refuses it here, and so does a part of a fixture the app does not read.
"""

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any, cast

from lamplighter.ports import owner_records as r
from lamplighter.ports.owner_wire import Unfit, read_request

FIXTURES = Path(__file__).resolve().parents[2] / "mac" / "Fixtures"

# The parts of a fixture, as the app's fixture loader reads them.
PARTS = frozenset(
    {
        "screen",
        "route",
        "now",
        "source",
        "watcher",
        "hello",
        "records",
        "reads",
        "acts",
        "steps",
        "local",
        "second_source",
        "app",
    }
)

# Each table of a fixture's records, with what the contract says it holds.
TABLES: dict[str, Any] = {
    "status": r.Status,
    "sessions": tuple[r.Session, ...],
    "folders": tuple[r.Folder, ...],
    "runs": tuple[r.Run, ...],
    "questions": tuple[r.Question, ...],
    "attention": tuple[r.AttentionEntry, ...],
    "waiting": tuple[r.WaitingMessage, ...],
    "timelines": Mapping[str, tuple[r.Item, ...]],
    "notices": tuple[r.Notice, ...],
    "operations": tuple[r.Operation, ...],
    "keys": tuple[r.SigningKey, ...],
    "signals": tuple[r.Signal, ...],
}


def fixture_problems(fixture: dict[str, Any]) -> list[str]:
    """Say what in a fixture the service could never send, or the app never reads."""
    problems = [
        f"{part} is not a part of a fixture" for part in sorted(set(fixture) - PARTS)
    ]
    problems += _fits("hello", r.LinkHelloReturns, fixture.get("hello"))
    problems += _records_problems("records", fixture.get("records", {}))
    second = fixture.get("second_source")
    if second is not None:
        problems += _fits(
            "second_source.hello", r.LinkHelloReturns, second.get("hello")
        )
        problems += _records_problems(
            "second_source.records", second.get("records", {})
        )
    for index, read in enumerate(fixture.get("reads", [])):
        problems += _answer_problems(f"reads[{index}]", read)
    for index, act in enumerate(fixture.get("acts", [])):
        problems += _answer_problems(f"acts[{index}]", act)
        for line, message in enumerate(act.get("then", [])):
            problems += _message_problems(f"acts[{index}].then[{line}]", message)
    return problems


def _records_problems(where: str, records: dict[str, Any]) -> list[str]:
    problems: list[str] = []
    for table, rows in records.items():
        if table not in TABLES:
            problems.append(f"{where}.{table} is not a table of the store")
        else:
            problems += _fits(f"{where}.{table}", TABLES[table], rows)
    return problems


def _answer_problems(where: str, answered: dict[str, Any]) -> list[str]:
    """A call's params and its answer, by the contract's row for the call."""
    row = r.CALLS.get(answered.get("method", ""))
    if row is None:
        return [f"{where}.method is not a call"]
    problems: list[str] = []
    if "params" in answered:
        problems += _fits(f"{where}.params", row.params, answered["params"])
    answer = answered.get("answer")
    if isinstance(answer, dict) and "error" in answer:
        problems += _fits(f"{where}.answer.error", r.ErrorData, answer["error"])
    elif isinstance(answer, dict) and "result" in answer:
        problems += _fits(f"{where}.answer.result", row.returns, answer["result"])
    elif answer != "never":
        problems.append(f"{where}.answer is not a result, an error or never")
    return problems


def _message_problems(where: str, message: dict[str, Any]) -> list[str]:
    params = r.MESSAGES.get(message.get("method", ""))
    if params is None:
        return [f"{where}.method is not a message of the stream"]
    return _fits(f"{where}.params", params, message.get("params"))


def _fits(where: str, hint: Any, data: Any) -> list[str]:
    found = read_request(hint, data)
    if isinstance(found, Unfit):
        # The reader names a place inside the data: a field, or a list's item.
        inside = found.where if found.where.startswith("[") else f".{found.where}"
        return [f"{where}{inside if found.where else ''}: {found.problem}"]
    return []


def test_every_fixture_holds_only_what_the_service_could_send() -> None:
    problems: list[str] = []
    for path in sorted(FIXTURES.rglob("*.json")):
        fixture = cast(dict[str, Any], json.loads(path.read_text()))
        problems += [f"{path.name}: {problem}" for problem in fixture_problems(fixture)]
    assert problems == []


def _made_up_fixture() -> dict[str, Any]:
    hello: dict[str, Any] = {
        "protocol": 1,
        "minor": 0,
        "role": "service",
        "capabilities": ["link"],
        "limits": {"frame_bytes": 1048576, "page": 200, "text_chars": 16000},
        "owner": {"phone_paired": False},
        "proofs": [],
        "code_revision": "made-up",
    }
    notice: dict[str, Any] = {
        "id": "n1",
        "at": "2026-12-09T22:15:04Z",
        "notice_kind": "safe_mode",
        "text": {"source": "harness", "text": "made-up", "cut": False, "unseen": []},
        "needs_you": False,
        "to_phone": False,
    }
    return {
        "screen": "Notices",
        "route": "notices",
        "now": "2026-12-09T22:15:04Z",
        "source": "main",
        "watcher": "serving",
        "hello": hello,
        "records": {"notices": [notice]},
        "reads": [{"method": "job.list", "answer": "never"}],
        "acts": [
            {
                "method": "delivery.shown",
                "answer": {"result": {"at_pos": 2}},
                "then": [{"method": "watch.caught_up", "params": {"pos": 2}}],
            }
        ],
        "app": {"width": 1440, "height": 1012},
    }


def test_a_made_up_fixture_fits() -> None:
    assert fixture_problems(_made_up_fixture()) == []


def test_a_field_the_service_never_sends_is_found() -> None:
    fixture = _made_up_fixture()
    fixture["records"]["notices"][0]["colour"] = "blue"
    fixture["hello"]["mood"] = "calm"
    assert fixture_problems(fixture) == [
        "hello.mood: is not a field here",
        "records.notices[0].colour: is not a field here",
    ]


def test_a_value_the_contract_does_not_list_is_found() -> None:
    fixture = _made_up_fixture()
    fixture["records"]["notices"][0]["notice_kind"] = "made_up_kind"
    [problem] = fixture_problems(fixture)
    assert problem.startswith(
        "records.notices[0].notice_kind: 'made_up_kind' is not one of"
    )


def test_an_unknown_part_table_call_or_message_is_found() -> None:
    fixture = _made_up_fixture()
    fixture["extra"] = {}
    fixture["records"]["moods"] = []
    fixture["reads"].append({"method": "mood.get", "answer": "never"})
    fixture["acts"][0]["then"].append({"method": "watch.mood", "params": {}})
    assert fixture_problems(fixture) == [
        "extra is not a part of a fixture",
        "records.moods is not a table of the store",
        "reads[1].method is not a call",
        "acts[0].then[1].method is not a message of the stream",
    ]


def test_an_answer_is_read_as_the_calls_own_result() -> None:
    fixture = _made_up_fixture()
    fixture["acts"][0]["answer"] = {"result": {"at_pos": 2, "extra": 1}}
    fixture["reads"][0]["answer"] = "later"
    assert fixture_problems(fixture) == [
        "reads[0].answer is not a result, an error or never",
        "acts[0].answer.result.extra: is not a field here",
    ]
