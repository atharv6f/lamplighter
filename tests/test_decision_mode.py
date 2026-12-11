"""The mode a call is decided under: the strictest of the session's and its parents'."""

import asyncio
from collections.abc import Sequence

from lamplighter.adapters.in_memory import InMemoryEventLog
from lamplighter.core.decision_mode import decision_mode
from lamplighter.core.event_types import MODE_CHANGED, READ_VERSION, SESSION_STARTED
from lamplighter.ports import Event, Failure, NewEvent, side_log_id
from lamplighter.ports.json_value import JsonObject, JsonValue

AT = "2026-12-01T09:00:00.000Z"
CHAT = "sess-chat"
HELPER = "sess-helper"
INNER = "sess-inner"


def _log() -> InMemoryEventLog:
    return InMemoryEventLog({}, 20_000)


def _save(log: InMemoryEventLog, stream: str, kind: str, payload: JsonObject) -> None:
    held = asyncio.run(log.read(stream, 0))
    assert not isinstance(held, Failure)
    event = NewEvent(kind, READ_VERSION[kind], payload, AT)
    assert not isinstance(asyncio.run(log.append(stream, [event], len(held))), Failure)


def _started(
    log: InMemoryEventLog, session: str, mode: str, parent: str | None
) -> None:
    payload: dict[str, JsonValue] = {
        "channel": "mac",
        "conversation": session,
        "mode": mode,
    }
    if parent is not None:
        payload["parent"] = {
            "session_id": parent,
            "run_id": "run-1",
            "intent_seq": 2,
            "kind": "explorer",
            "depth": 1,
        }
    _save(log, session, SESSION_STARTED, payload)


def _changed(log: InMemoryEventLog, session: str, to: str, was: str) -> None:
    payload: JsonObject = {
        "session": session,
        "to": to,
        "was": was,
        "by": "you",
        "client": "made-up client",
    }
    _save(log, side_log_id(session), MODE_CHANGED, payload)


def _own(log: InMemoryEventLog, session: str) -> Sequence[Event]:
    found = asyncio.run(log.read(session, 0))
    assert not isinstance(found, Failure)
    return found


def _decided(log: InMemoryEventLog, session: str) -> object:
    return asyncio.run(decision_mode(session, _own(log, session), log))


def test_a_session_with_no_parent_is_decided_under_its_own_mode() -> None:
    log = _log()
    _started(log, CHAT, "ask", None)
    assert _decided(log, CHAT) == "ask"
    _changed(log, CHAT, "auto", "ask")
    assert _decided(log, CHAT) == "auto"


def test_a_parent_s_tighter_mode_holds_over_its_helper_s_own() -> None:
    log = _log()
    _started(log, CHAT, "auto", None)
    _started(log, HELPER, "auto", CHAT)
    _changed(log, CHAT, "read_only", "auto")
    assert _decided(log, HELPER) == "read_only"


def test_a_helper_s_tighter_mode_holds_over_its_parent_s() -> None:
    log = _log()
    _started(log, CHAT, "auto", None)
    _started(log, HELPER, "ask", CHAT)
    assert _decided(log, HELPER) == "ask"


def test_every_parent_up_the_chain_is_read() -> None:
    log = _log()
    _started(log, CHAT, "read_only", None)
    _started(log, HELPER, "auto", CHAT)
    _started(log, INNER, "auto", HELPER)
    assert _decided(log, INNER) == "read_only"


class _FailingSide(InMemoryEventLog):
    """A log whose parent's side log cannot be read."""

    async def read(
        self, session_id: str, after_seq: int
    ) -> tuple[Event, ...] | Failure:
        if session_id == side_log_id(CHAT):
            return Failure("fatal", "none", "made-up fault", "test")
        return await super().read(session_id, after_seq)


def test_a_parent_that_cannot_be_read_gives_the_failure() -> None:
    log = _FailingSide({}, 20_000)
    _started(log, CHAT, "read_only", None)
    _started(log, HELPER, "auto", CHAT)
    assert isinstance(_decided(log, HELPER), Failure)
