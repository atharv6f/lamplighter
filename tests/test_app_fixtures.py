"""Every record in the Mac app's fixtures is one the service could send.

A fixture puts one screen of the app into one state, with records written
by hand. Each is read here by the service's own strict reader, which
refuses a field or a value the contract does not have, so a fixture cannot
show the app something the service would never send.
"""

import json
from pathlib import Path

import pytest

from lamplighter.ports import owner_records
from lamplighter.ports.json_value import JsonValue
from lamplighter.ports.owner_wire import Unfit, read_request

FIXTURES = Path(__file__).parent.parent / "mac" / "Fixtures"

# The record each of the stream's messages carries.
STREAM: dict[str, type[object]] = {
    "watch.changes": owner_records.WatchChangesParams,
    "watch.caught_up": owner_records.WatchCaughtUpParams,
    "watch.signal": owner_records.WatchSignalParams,
}

# The record each of a fixture's tables holds.
TABLES: dict[str, type[object]] = {
    "sessions": owner_records.Session,
    "folders": owner_records.Folder,
    "runs": owner_records.Run,
    "questions": owner_records.Question,
    "attention": owner_records.AttentionEntry,
    "waiting": owner_records.WaitingMessage,
    "notices": owner_records.Notice,
    "operations": owner_records.Operation,
    "keys": owner_records.SigningKey,
}


def fixture_files() -> list[Path]:
    """Every fixture file, in a fixed order."""
    return sorted(FIXTURES.rglob("*.json"))


def records_of(
    fixture: dict[str, JsonValue],
) -> list[tuple[str, type[object], JsonValue]]:
    """Each record a fixture holds: where it is, its record type, its JSON."""
    found: list[tuple[str, type[object], JsonValue]] = [
        ("hello", owner_records.LinkHelloReturns, fixture["hello"])
    ]
    records = fixture["records"]
    assert isinstance(records, dict)
    if records.get("status") is not None:
        found.append(("status", owner_records.Status, records["status"]))
    for table, record_type in TABLES.items():
        rows = records.get(table) or []
        assert isinstance(rows, list)
        found += [(f"{table}[{at}]", record_type, row) for at, row in enumerate(rows)]
    timelines = records.get("timelines") or {}
    assert isinstance(timelines, dict)
    for session, items in timelines.items():
        assert isinstance(items, list)
        # An item is a case of a union, read inside the change that carries
        # one, as the watch would send it.
        found += [
            (
                f"timelines.{session}[{at}]",
                owner_records.ItemChange,
                {"kind": "item", "session": session, "item": item},
            )
            for at, item in enumerate(items)
        ]
    return found


def act_answers_of(
    fixture: dict[str, JsonValue],
) -> list[tuple[str, type[object], JsonValue]]:
    """Each answer the scripted link gives to an act: a refusal is read as
    the service's refusal, a result as the result of the act it names, and
    each stream message after it as that message's record."""
    acts = fixture.get("acts") or []
    assert isinstance(acts, list)
    found: list[tuple[str, type[object], JsonValue]] = []
    for at, act in enumerate(acts):
        assert isinstance(act, dict)
        answer = act["answer"]
        if answer == "never":
            continue
        assert isinstance(answer, dict)
        if "error" in answer:
            found.append(
                (f"acts[{at}].error", owner_records.ErrorData, answer["error"])
            )
        else:
            method = act["method"]
            assert isinstance(method, str)
            returns = owner_records.CALLS[method].returns
            found.append((f"acts[{at}].result", returns, answer["result"]))
        then = act.get("then") or []
        assert isinstance(then, list)
        for step, message in enumerate(then):
            assert isinstance(message, dict)
            method = message["method"]
            assert isinstance(method, str)
            found.append(
                (f"acts[{at}].then[{step}]", STREAM[method], message["params"])
            )
    return found


def test_there_are_fixtures_to_read() -> None:
    assert fixture_files()


@pytest.mark.parametrize("path", fixture_files(), ids=lambda path: path.name)
def test_every_record_in_a_fixture_fits_the_contract(path: Path) -> None:
    fixture = json.loads(path.read_text(encoding="utf-8"))
    for where, record_type, data in records_of(fixture) + act_answers_of(fixture):
        read = read_request(record_type, data)
        assert not isinstance(read, Unfit), f"{path.name} {where}: {read}"


def test_a_field_the_contract_lacks_is_refused() -> None:
    session = json.loads((FIXTURES / "screens" / "Main.json").read_text())["records"][
        "sessions"
    ][0]
    session["made_up_field"] = True
    assert isinstance(read_request(owner_records.Session, session), Unfit)
