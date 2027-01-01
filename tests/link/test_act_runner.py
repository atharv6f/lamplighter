"""The act runner's steps, on made-up acts registered only here.

Each act below borrows a real call's name, so the contract's row gives it
its confirmation value and its safe-mode rule, and a made-up handler gives
the plan. The store is the real SQLite one, so a repeat that changed
nothing is seen byte for byte.
"""

import asyncio
import dataclasses
import json
import sqlite3
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, cast

import pytest

from lamplighter.adapters import FakeProofs, made_up_signature
from lamplighter.adapters.counting_ids import CountingIds
from lamplighter.adapters.in_memory import InMemoryInbox
from lamplighter.adapters.sqlite import SqliteActStore, SqliteEventLog
from lamplighter.app.link import (
    ActRow,
    ActRunner,
    HelloFacts,
    LinkContext,
    LinkService,
    Plan,
    Prepared,
    RunnerParts,
    Saved,
    SavedRefusal,
    SignalHub,
    Unchanged,
    Written,
)
from lamplighter.app.link.act_runner import ActLook
from lamplighter.core import NO_KEY, ProofsNow
from lamplighter.core.link import Challenges, Difference, LevelRow
from lamplighter.core.link.challenges import LIFETIME
from lamplighter.core.link.levels_job_edit import sends_level
from lamplighter.core.link.request_hash import request_hash
from lamplighter.core.signed_texts import act_text
from lamplighter.ports import (
    ActChange,
    ActStore,
    Failure,
    NewEvent,
    OutboxRowOpen,
    SavedAct,
    SideLogEvents,
    owner_wire,
)
from lamplighter.ports.clock import utc_text
from lamplighter.ports.folder_store import FolderRow
from lamplighter.ports.json_value import JsonObject, JsonValue
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import (
    CALLS,
    ConfirmLevel,
    Folder,
    FolderCreateReturns,
    JobPauseReturns,
    LinkHelloReturns,
    MarkedText,
    OwnerFacts,
    Status,
)
from tests.fake_clock import FakeClock
from tests.link.feeds import quiet_feed
from tests.link.no_operations import no_long_work
from tests.link.outbox_parts import outbox_parts
from tests.link.settings_kit import settings_parts
from tests.owner_link.greeted import HELLO
from tests.sqlite.helpers import opened

LIMIT = 20_000
LINE = MarkedText(text="The job runs again.", source="harness", unseen=(), cut=False)
TOUCH = {"kind": "presence", "by": "touch_id"}


@dataclass
class World:
    """What the made-up acts read and write outside the store."""

    mode: str = "ask"
    read_outside: bool = False
    draft_hash: str = "d-1"
    paused: list[str] = field(default_factory=list[str])
    handled: list[str] = field(default_factory=list[str])
    repeats: list[JsonObject] = field(default_factory=list[JsonObject])
    after: list[JsonObject] = field(default_factory=list[JsonObject])


def _folder(world: World, params: Any) -> Plan:
    world.handled.append("folder.create")
    row = FolderRow(f"f-{len(world.handled)}", params.name, "2026-11-26T07:35:12.345Z")
    result = FolderCreateReturns(
        folder=Folder(id=row.folder_id, name=row.name, sessions=0), at_pos=0
    )
    return Plan(Saved(ActChange(folders=(row,)), result), state="")


def _pause(world: World, params: Any) -> Plan:
    async def write() -> object:
        if params.job == "j-gone":
            return refusal("no_such", "No such job.")
        world.paused.append(params.job)
        return JobPauseReturns(at_pos=0)

    return Plan(Written(write), state="")


def _send(world: World, params: Any) -> Plan:
    # Illustration only: a message kept at the day's cap.
    row = FolderRow("f-kept", params.text, "2026-11-26T07:35:12.345Z")
    told = refusal("cap_reached", "The day's cap is reached. Your message is kept.")
    return Plan(SavedRefusal(ActChange(folders=(row,)), told), state="")


def _run_now(world: World, params: Any) -> Plan | Refusal:
    world.handled.append("job.run_now")
    if params.job != "j-real":
        return refusal("no_such", "No such job.")
    return Plan(Saved(ActChange(), JobPauseReturns(at_pos=0)), state="")


def _set_mode(world: World, params: Any) -> Plan:
    difference = Difference("mode", world.mode, params.mode)
    return Plan(
        Saved(ActChange(), JobPauseReturns(at_pos=0)),
        state=world.mode,
        differences=(difference,),
        facts={"read_outside": world.read_outside},
        statement=(_line(f"The mode goes to {params.mode}."),),
    )


def _remove_rule(world: World, params: Any) -> Plan:
    # Its level rows are not written, as for any capability not built yet.
    difference = Difference("rule", params.id, None)
    return Plan(
        Saved(ActChange(), JobPauseReturns(at_pos=0)),
        state="rules-1",
        differences=(difference,),
    )


def _resume(world: World, params: Any) -> Plan:
    return Plan(
        Saved(ActChange(), JobPauseReturns(at_pos=0)),
        state=params.job_hash,
        statement=(LINE,),
        # It sends by itself.
        differences=(Difference("sends", [], ["chat__post"]),),
    )


def _save_job(world: World, params: Any) -> Plan:
    return Plan(
        Saved(ActChange(), JobPauseReturns(at_pos=0)),
        state=world.draft_hash,
        shown=params.draft_hash,
    )


def _rename(world: World, params: Any) -> Plan:
    # Holds only while an outbox row that was never enqueued is open: never.
    change = ActChange(holds=(OutboxRowOpen("0" * 64),))
    clash = refusal("not_open", "That chat is no longer open.")
    return Plan(Saved(change, JobPauseReturns(at_pos=0), clash), state="")


def _broken(world: World, params: Any) -> Failure:
    return MADE_UP


def _file(world: World, params: Any) -> Plan:
    # A change that writes an event, so the log's place moves.
    event = NewEvent(
        "session_named",
        1,
        {"session": params.session, "folder": params.folder},
        "2026-11-26T07:35:12.345Z",
    )
    change = ActChange(side_logs=(SideLogEvents(params.session, (event,)),))
    return Plan(
        Saved(change, JobPauseReturns(at_pos=0)), state="", session_id=params.session
    )


def _looser(difference: Difference, facts: JsonObject) -> ConfirmLevel:
    # Illustration only: a move to auto is strong after outside text, else
    # a press challenge; any other move is done.
    if difference.after != "auto":
        return "none"
    return "strong" if facts.get("read_outside") is True else "press"


LEVELS: Mapping[str, LevelRow] = {
    "session.set_mode": {"mode": _looser},
    "job.resume": {"sends": sends_level},
}


def _line(text: str) -> MarkedText:
    return MarkedText(text=text, source="harness", unseen=(), cut=False)


class FlakyActs:
    """The SQLite act store, whose `find` or `note` a test can make fail."""

    def __init__(self, inner: ActStore) -> None:
        self.inner = inner
        self.find_fails = False
        self.note_fails = False
        self.save_fails = False

    async def save(self, act: SavedAct | None, change: ActChange) -> int | Failure:
        return MADE_UP if self.save_fails else await self.inner.save(act, change)

    async def note(self, act: SavedAct) -> int | Failure:
        return MADE_UP if self.note_fails else await self.inner.note(act)

    async def find(self, request_id: str) -> SavedAct | None | Failure:
        return MADE_UP if self.find_fails else await self.inner.find(request_id)

    async def drop_before(self, at: str) -> int | Failure:
        return await self.inner.drop_before(at)


MADE_UP = Failure(kind="unavailable", effect="none", message="made up", source="t")


@dataclass
class Bench:
    runner: ActRunner
    world: World
    clock: FakeClock
    connection: sqlite3.Connection
    reading: list[bool]
    context: LinkContext
    parts: RunnerParts
    rows: dict[str, ActRow]
    acts: FlakyActs
    log: SqliteEventLog
    # One entry for each time the runner said the store saved a change.
    saves: list[None]
    # What a strong yes is taken with now, which a test sets at [0].
    proofs: list[ProofsNow]
    # Each use of a key counted, by its id and when, or what counting gives.
    keys_used: list[tuple[str, str]]
    key_file_fails: list[Failure]

    def with_row(self, call: str, row: ActRow) -> None:
        """Run `call` with `row` from now on."""
        self.rows[call] = row
        self.runner = ActRunner(self.context, self.parts, self.rows, LEVELS)

    def act(self, call: str, **params: JsonValue) -> JsonObject | Refusal | Failure:
        record = owner_wire.read_request(CALLS[call].params, params)
        assert not isinstance(record, owner_wire.Unfit), record
        return asyncio.run(self.runner.run(call, record, "test"))

    def dump(self) -> list[str]:
        return list(self.connection.iterdump())


def _row(handler: Callable[[World, Any], object], world: World, **more: Any) -> ActRow:
    async def handle(context: LinkContext, params: Any, client: str) -> Any:
        return handler(world, params)

    return ActRow(handler=handle, **more)


async def _no_status() -> Status | Failure:
    raise AssertionError("no act reads the status")


class CountingHub(SignalHub):
    """A hub that counts how often it is told every mark may have moved."""

    def __init__(self) -> None:
        super().__init__()
        self.every_changed = 0

    def every_collection_changed(self) -> None:
        self.every_changed += 1
        super().every_collection_changed()


def _bench(folder: Path, safe: bool = False) -> Bench:
    connection = opened(folder / "state.db")
    clock = FakeClock()
    world = World()
    reading = [False]
    saves: list[None] = []
    log = SqliteEventLog(connection, {}, LIMIT)
    hub = CountingHub()
    proofs = [NO_KEY]
    keys_used: list[tuple[str, str]] = []
    key_file_fails: list[Failure] = []

    async def key_used(key_id: str, at: str) -> Failure | None:
        if key_file_fails:
            return key_file_fails[0]
        keys_used.append((key_id, at))
        return None

    context = LinkContext(
        log=log,
        status=_no_status,
        inbox=InMemoryInbox(200_000),
        feed=quiet_feed(log),
        signals=hub,
        ahead=lambda: {},
        **vars(outbox_parts(log, clock)),
        settings=settings_parts(),
        operations=no_long_work(hub),
        proofs=lambda: proofs[0],
        key_used=key_used,
    )
    acts = FlakyActs(SqliteActStore(connection, clock, LIMIT))
    parts = RunnerParts(
        acts=acts,
        challenges=Challenges(clock, CountingIds("ch")),
        clock=clock,
        safe=safe,
        reading=lambda: reading[0],
        saved=lambda: saves.append(None),
        lock=asyncio.Lock(),
        ids=CountingIds("op"),
    )
    rows = {
        "folder.create": _row(_folder, world),
        "job.pause": _row(_pause, world),
        "session.send": _row(_send, world),
        "job.run_now": _row(_run_now, world),
        "session.set_mode": _row(_set_mode, world),
        "job.resume": _row(_resume, world),
        "rule.remove": _row(_remove_rule, world),
        "job.save": _row(_save_job, world),
        "session.rename": _row(_rename, world),
        "session.stop": _row(_broken, world),
        "session.file": _row(_file, world),
    }
    runner = ActRunner(context, parts, rows, LEVELS)
    return Bench(
        runner,
        world,
        clock,
        connection,
        reading,
        context,
        parts,
        rows,
        acts,
        log,
        saves,
        proofs,
        keys_used,
        key_file_fails,
    )


@pytest.fixture
def bench(tmp_path: Path) -> Bench:
    return _bench(tmp_path)


def _answer(found: object) -> JsonObject:
    assert isinstance(found, dict), found
    return cast(JsonObject, found)


def _refused(found: object, reason: str) -> Refusal:
    assert isinstance(found, Refusal), found
    assert found.reason == reason, found
    return found


def _challenge(found: object) -> str:
    refused = _refused(found, "confirmation_needed")
    assert refused.challenge is not None
    return refused.challenge.id


# An act for a chat, on the yes you gave there.


def _given(bench: Bench, call: str, level: ConfirmLevel, **params: JsonValue) -> object:
    record = owner_wire.read_request(CALLS[call].params, params)
    return asyncio.run(bench.runner.run_on_your_yes(call, record, "chat", level))


def test_a_look_says_what_an_act_takes_and_does_nothing(bench: Bench) -> None:
    before = bench.dump()

    def look(call: str, **params: JsonValue) -> object:
        record = owner_wire.read_request(CALLS[call].params, params)
        return asyncio.run(bench.runner.look(call, record, "chat"))

    mode = {"session": "s-1", "request_id": "r-1"}
    assert look("session.set_mode", mode="auto", **mode) == ActLook(
        "press", ("The mode goes to auto.",)
    )
    assert look("session.set_mode", mode="read_only", **mode) == ActLook(
        "none", ("The mode goes to read_only.",)
    )
    found = look("job.run_now", job="j-none", request_id="r-1")
    assert _refused(found, "no_such")
    assert bench.dump() == before and bench.saves == []


def test_an_act_runs_on_the_yes_given_and_never_on_less(bench: Bench) -> None:
    params: dict[str, JsonValue] = {"session": "s-1", "mode": "auto"}
    call = "session.set_mode"
    less = _given(bench, call, "none", request_id="r-1", **params)
    _refused(less, "challenge_gone")
    assert bench.saves == []
    _answer(_given(bench, call, "press", request_id="r-2", **params))
    bench.world.read_outside = True
    # It takes a touch now, since the look and the yes.
    more = _given(bench, call, "press", request_id="r-3", **params)
    _refused(more, "challenge_gone")
    _answer(_given(bench, call, "strong", request_id="r-4", **params))


def test_a_strong_act_done_for_a_chat_never_takes_the_key(bench: Bench) -> None:
    params: dict[str, JsonValue] = {"id": "rule-1", "draft_hash": "a" * 64}
    _answer(_given(bench, "rule.remove", "strong", request_id="r-1", **params))
    assert len(bench.saves) == 1


# A repeat changes nothing and gives the first result.


def test_an_act_is_saved_once_and_answers_with_the_log_s_place(bench: Bench) -> None:
    found = _answer(bench.act("folder.create", name="Trips", request_id="r-1"))
    assert found["folder"] == {"id": "f-1", "name": "Trips", "sessions": 0}
    assert isinstance(found["at_pos"], int)


def test_a_repeat_changes_nothing_and_gives_the_first_result(bench: Bench) -> None:
    first = _answer(bench.act("folder.create", name="Trips", request_id="r-1"))
    before = bench.dump()
    again = _answer(bench.act("folder.create", name="Trips", request_id="r-1"))
    assert again == first
    assert bench.dump() == before
    # The handler was not asked again.
    assert bench.world.handled == ["folder.create"]


def test_a_repeat_with_a_confirmation_it_did_not_need_is_the_same_act(
    bench: Bench,
) -> None:
    first = _answer(bench.act("folder.create", name="Trips", request_id="r-1"))
    confirmed = bench.act(
        "folder.create", name="Trips", request_id="r-1", confirm={"challenge": "x"}
    )
    assert confirmed == first


def test_a_request_id_reused_for_another_act_is_refused(bench: Bench) -> None:
    bench.act("folder.create", name="Trips", request_id="r-1")
    before = bench.dump()
    _refused(
        bench.act("folder.create", name="Work", request_id="r-1"),
        "same_request_differs",
    )
    assert bench.dump() == before


def test_a_file_act_is_noted_after_its_write_and_not_written_again(
    bench: Bench,
) -> None:
    first = _answer(bench.act("job.pause", job="j-1", request_id="r-1"))
    again = _answer(bench.act("job.pause", job="j-1", request_id="r-1"))
    assert again == first
    assert bench.world.paused == ["j-1"]


def test_a_file_act_whose_write_refuses_is_not_remembered(bench: Bench) -> None:
    before = bench.dump()
    _refused(bench.act("job.pause", job="j-gone", request_id="r-1"), "no_such")
    assert bench.dump() == before


def test_a_saved_refusal_tells_the_truth_and_is_given_again(bench: Bench) -> None:
    first = _refused(
        bench.act("session.send", session="s-1", text="Hello", request_id="r-1"),
        "cap_reached",
    )
    assert first.effect == "done"
    rows = bench.connection.execute("SELECT name FROM folders").fetchall()
    assert rows == [("Hello",)]
    again = bench.act("session.send", session="s-1", text="Hello", request_id="r-1")
    assert again == first


def test_the_feed_is_told_of_each_saved_change_and_of_nothing_else(
    bench: Bench,
) -> None:
    # A saved result and a saved refusal append events; a refusal before
    # the save, a repeat and a file act's note append none.
    bench.act("folder.create", name="Trips", request_id="r-1")
    bench.act("session.send", session="s-1", text="Hello", request_id="r-2")
    assert len(bench.saves) == 2
    bench.act("folder.create", name="Trips", request_id="r-1")
    bench.act("session.rename", session="s-1", name="x", request_id="r-3")
    bench.act("job.pause", job="j-1", request_id="r-4")
    bench.act("session.stop", session="s-1", run="run-1", request_id="r-5")
    assert len(bench.saves) == 2


def test_every_mark_is_gathered_again_after_each_change_and_nothing_else(
    bench: Bench,
) -> None:
    # A saved result, a saved refusal and a file written may each move a
    # collection's mark; a refusal before any change, a repeat, and a
    # write that refused move none.
    hub = bench.context.signals
    assert isinstance(hub, CountingHub)
    bench.act("folder.create", name="Trips", request_id="r-1")
    bench.act("session.send", session="s-1", text="Hello", request_id="r-2")
    bench.act("job.pause", job="j-1", request_id="r-3")
    assert hub.every_changed == 3
    bench.act("folder.create", name="Trips", request_id="r-1")
    bench.act("session.rename", session="s-1", name="x", request_id="r-4")
    bench.act("job.pause", job="j-gone", request_id="r-5")
    bench.act("session.stop", session="s-1", run="run-1", request_id="r-6")
    assert hub.every_changed == 3


# Safe mode and the reading of cut-off runs.


def test_an_act_that_runs_work_is_refused_in_safe_mode(tmp_path: Path) -> None:
    bench = _bench(tmp_path, safe=True)
    _refused(bench.act("job.run_now", job="j-1", request_id="r-1"), "safe_mode")
    assert bench.world.handled == []


def test_a_message_is_still_taken_in_safe_mode(tmp_path: Path) -> None:
    bench = _bench(tmp_path, safe=True)
    _refused(
        bench.act("session.send", session="s-1", text="Hi", request_id="r-1"),
        "cap_reached",
    )


def test_an_act_that_runs_work_waits_until_cut_off_runs_are_read(
    bench: Bench,
) -> None:
    bench.reading[0] = True
    _refused(bench.act("job.run_now", job="j-1", request_id="r-1"), "not_ready")
    bench.reading[0] = False
    _refused(bench.act("job.run_now", job="j-1", request_id="r-1"), "no_such")


def test_a_saved_act_sent_again_in_safe_mode_gets_its_first_result(
    tmp_path: Path,
) -> None:
    # The request id is looked up before the state of the service is, so
    # an act safe mode refuses still gets its first result.
    saved = _bench(tmp_path).act("job.run_now", job="j-real", request_id="r-1")
    later = _bench(tmp_path, safe=True)
    assert later.act("job.run_now", job="j-real", request_id="r-1") == saved
    assert later.world.handled == []


# A refusal before the change saves nothing and is not remembered.


def test_a_handler_s_refusal_is_not_remembered(bench: Bench) -> None:
    before = bench.dump()
    _refused(bench.act("job.run_now", job="j-1", request_id="r-1"), "no_such")
    _refused(bench.act("job.run_now", job="j-1", request_id="r-1"), "no_such")
    assert bench.world.handled == ["job.run_now", "job.run_now"]
    assert bench.dump() == before


def test_a_clash_with_what_must_hold_is_the_plan_s_refusal(bench: Bench) -> None:
    before = bench.dump()
    _refused(
        bench.act("session.rename", session="s-1", name="x", request_id="r-1"),
        "not_open",
    )
    assert bench.dump() == before


def test_a_store_s_failure_is_given_back_as_a_failure(bench: Bench) -> None:
    found = bench.act("session.stop", session="s-1", run="run-1", request_id="r-1")
    assert isinstance(found, Failure)


# The mark the client saw.


def test_an_act_on_a_thing_changed_since_shown_is_refused(bench: Bench) -> None:
    bench.world.draft_hash = "d-2"
    before = bench.dump()
    _refused(
        bench.act("job.save", draft="x", draft_hash="d-1", request_id="r-1"),
        "changed_since_shown",
    )
    assert bench.dump() == before
    _answer(bench.act("job.save", draft="x", draft_hash="d-2", request_id="r-2"))


# Confirmations.


def test_an_act_the_service_finds_tighter_is_done_at_once(bench: Bench) -> None:
    bench.world.mode = "auto"
    _answer(bench.act("session.set_mode", session="s-1", mode="ask", request_id="r-1"))


def test_a_change_with_no_level_row_is_strong_and_says_what_changed(
    bench: Bench,
) -> None:
    asked = bench.act("rule.remove", id="rule-1", draft_hash="a" * 64, request_id="r-1")
    refused = _refused(asked, "confirmation_needed")
    assert refused.challenge is not None
    assert refused.challenge.level == "strong"
    assert [line.text for line in refused.challenge.statement] == ["rule changes."]


def test_a_press_challenge_is_confirmed_by_sending_it_back(bench: Bench) -> None:
    asked = bench.act("session.set_mode", session="s-1", mode="auto", request_id="r-1")
    refused = _refused(asked, "confirmation_needed")
    assert refused.challenge is not None
    assert refused.challenge.level == "press"
    assert refused.challenge.accepts == ()
    assert [line.text for line in refused.challenge.statement] == [
        "The mode goes to auto."
    ]
    confirm: JsonValue = {"challenge": refused.challenge.id}
    _answer(
        bench.act(
            "session.set_mode",
            session="s-1",
            mode="auto",
            request_id="r-1",
            confirm=confirm,
        )
    )


def test_a_strong_challenge_needs_presence(bench: Bench) -> None:
    bench.world.read_outside = True
    asked = bench.act("session.set_mode", session="s-1", mode="auto", request_id="r-1")
    refused = _refused(asked, "confirmation_needed")
    assert refused.challenge is not None
    assert (refused.challenge.level, refused.challenge.why) == ("strong", "adds_power")
    assert refused.challenge.accepts == ("presence",)
    challenge = refused.challenge.id

    def confirm(proof: JsonValue) -> JsonObject | Refusal | Failure:
        given: dict[str, JsonValue] = {"challenge": challenge}
        if proof is not None:
            given["proof"] = proof
        return bench.act(
            "session.set_mode",
            session="s-1",
            mode="auto",
            request_id="r-1",
            confirm=given,
        )

    _refused(confirm(None), "proof_refused")
    _refused(confirm({"kind": "code", "code": "1234"}), "proof_refused")
    # A refused proof leaves the challenge for the owner to try again.
    _answer(confirm(TOUCH))
    saved = bench.connection.execute("SELECT proof FROM act_requests").fetchone()
    assert "touch_id" in saved[0]


# A made-up key, anchored and enrolled.
KEY_ID = "1" * 64
PUBLIC_KEY = "made-up-public-key"
ENROLLED = ProofsNow(
    anchored=True, keys={KEY_ID: PUBLIC_KEY}, check=FakeProofs(PUBLIC_KEY)
)


def _resume_job(
    bench: Bench, confirm: JsonValue = None
) -> JsonObject | Refusal | Failure:
    given: dict[str, JsonValue] = {"job": "j-1", "job_hash": "h-1"}
    if confirm is not None:
        given["confirm"] = confirm
    return bench.act("job.resume", request_id="r-1", **given)


def _saved_acts(bench: Bench) -> int:
    (count,) = bench.connection.execute("SELECT COUNT(*) FROM act_requests").fetchone()
    return int(count)


def _resume_hash() -> str:
    params = {"job": "j-1", "job_hash": "h-1", "request_id": "r-1"}
    record = owner_wire.read_request(CALLS["job.resume"].params, params)
    assert not isinstance(record, owner_wire.Unfit), record
    return request_hash("job.resume", owner_wire.to_wire(record))


def _signature(text: str, key: str = KEY_ID) -> JsonObject:
    signature = made_up_signature(PUBLIC_KEY, text)
    return {"kind": "signature", "key": key, "signature": signature}


def test_with_a_key_anchored_a_strong_act_takes_only_its_signature(
    bench: Bench,
) -> None:
    bench.proofs[0] = ENROLLED
    refused = _refused(_resume_job(bench), "confirmation_needed")
    challenge = refused.challenge
    assert challenge is not None
    assert challenge.accepts == ("signature",)
    args_hash = _resume_hash()
    sign = act_text(challenge.id, "job.resume", args_hash, challenge.expires_at)
    assert challenge.sign == sign

    def confirm(proof: JsonObject) -> JsonObject | Refusal | Failure:
        return _resume_job(bench, {"challenge": challenge.id, "proof": proof})

    wrong: list[JsonObject] = [
        TOUCH,
        # Over another challenge's text.
        _signature(act_text("ch-9", "job.resume", args_hash, challenge.expires_at)),
        # By a key that is not enrolled.
        _signature(sign, key="2" * 64),
    ]
    for proof in wrong:
        _refused(confirm(proof), "proof_refused")
    assert bench.keys_used == [] and _saved_acts(bench) == 0
    _answer(confirm(_signature(sign)))
    # The use is counted, and the proof saved with the text it signed.
    assert bench.keys_used == [(KEY_ID, utc_text(bench.clock.now()))]
    (saved,) = bench.connection.execute("SELECT proof FROM act_requests").fetchone()
    assert json.loads(saved) == {
        "kind": "signature",
        "by": None,
        "key": KEY_ID,
        "signature": made_up_signature(PUBLIC_KEY, sign),
        "signed_text": sign,
    }


def test_a_challenge_made_before_the_anchor_changed_is_gone(bench: Bench) -> None:
    # A key anchored after the challenge was made: its presence is not
    # taken. The last key taken out: its signature is not either.
    challenge = _challenge(_resume_job(bench))
    bench.proofs[0] = ENROLLED
    found = _resume_job(bench, {"challenge": challenge, "proof": TOUCH})
    _refused(found, "challenge_gone")
    refused = _refused(_resume_job(bench), "confirmation_needed")
    assert refused.challenge is not None and refused.challenge.sign is not None
    bench.proofs[0] = NO_KEY
    signed = _signature(refused.challenge.sign)
    found = _resume_job(bench, {"challenge": refused.challenge.id, "proof": signed})
    _refused(found, "challenge_gone")
    assert _saved_acts(bench) == 0 and bench.keys_used == []


def test_a_signed_act_whose_use_cannot_be_counted_is_a_failure(
    bench: Bench,
) -> None:
    bench.proofs[0] = ENROLLED
    bench.key_file_fails.append(MADE_UP)
    refused = _refused(_resume_job(bench), "confirmation_needed")
    assert refused.challenge is not None and refused.challenge.sign is not None
    signed = _signature(refused.challenge.sign)
    found = _resume_job(bench, {"challenge": refused.challenge.id, "proof": signed})
    assert found == MADE_UP
    assert _saved_acts(bench) == 0


def test_a_strong_act_is_always_challenged(bench: Bench) -> None:
    asked = bench.act("job.resume", job="j-1", job_hash="h-1", request_id="r-1")
    refused = _refused(asked, "confirmation_needed")
    assert refused.challenge is not None
    assert (refused.challenge.level, refused.challenge.why) == (
        "strong",
        "adds_power",
    )
    assert refused.challenge.statement == (LINE,)


def test_a_challenge_used_once_answers_no_second_act(bench: Bench) -> None:
    challenge = _challenge(
        bench.act("job.resume", job="j-1", job_hash="h-1", request_id="r-1")
    )
    confirm: JsonValue = {"challenge": challenge, "proof": TOUCH}
    _answer(
        bench.act(
            "job.resume", job="j-1", job_hash="h-1", request_id="r-1", confirm=confirm
        )
    )
    _refused(
        bench.act(
            "job.resume", job="j-1", job_hash="h-1", request_id="r-2", confirm=confirm
        ),
        "challenge_gone",
    )


def test_a_challenge_after_its_time_is_gone(bench: Bench) -> None:
    challenge = _challenge(
        bench.act("job.resume", job="j-1", job_hash="h-1", request_id="r-1")
    )
    bench.clock.seconds += LIFETIME.total_seconds()
    confirm: JsonValue = {"challenge": challenge, "proof": TOUCH}
    _refused(
        bench.act(
            "job.resume", job="j-1", job_hash="h-1", request_id="r-1", confirm=confirm
        ),
        "challenge_gone",
    )


def test_a_challenge_made_for_other_arguments_is_a_bad_request(bench: Bench) -> None:
    challenge = _challenge(
        bench.act("job.resume", job="j-1", job_hash="h-1", request_id="r-1")
    )
    confirm: JsonValue = {"challenge": challenge, "proof": TOUCH}
    _refused(
        bench.act(
            "job.resume", job="j-2", job_hash="h-1", request_id="r-1", confirm=confirm
        ),
        "bad_request",
    )


def test_a_challenge_made_for_another_state_is_gone(bench: Bench) -> None:
    challenge = _challenge(
        bench.act("session.set_mode", session="s-1", mode="auto", request_id="r-1")
    )
    bench.world.mode = "read_only"
    confirm: JsonValue = {"challenge": challenge}
    _refused(
        bench.act(
            "session.set_mode",
            session="s-1",
            mode="auto",
            request_id="r-1",
            confirm=confirm,
        ),
        "challenge_gone",
    )


# The act's own steps.


def test_after_save_gives_the_answer_and_runs_outside_the_lock(
    tmp_path: Path,
) -> None:
    bench = _bench(tmp_path)

    async def after(
        context: LinkContext, params: Any, answer: JsonObject
    ) -> JsonObject:
        # Another act can run meanwhile: the lock is not held here.
        inner = await bench.runner.run(
            "job.pause", _params("job.pause", job="j-9", request_id="r-9"), "test"
        )
        bench.world.after.append(answer)
        return {"inner": isinstance(inner, dict), **answer}

    bench.with_row(
        "folder.create",
        dataclasses.replace(bench.rows["folder.create"], after_save=after),
    )
    record = _params("folder.create", name="Trips", request_id="r-1")

    async def bounded() -> object:
        # Bounded: a last step run under the lock would wait for ever.
        return await asyncio.wait_for(
            bench.runner.run("folder.create", record, "test"), 5
        )

    found = _answer(asyncio.run(bounded()))
    assert found["inner"] is True
    assert bench.world.paused == ["j-9"]
    assert len(bench.world.after) == 1


def test_on_repeat_answers_a_repeat_in_place_of_the_saved_result(
    bench: Bench,
) -> None:
    async def repeat(
        context: LinkContext, params: Any, saved: JsonObject
    ) -> JsonObject:
        bench.world.repeats.append(saved)
        return {"as_now": True}

    bench.with_row(
        "folder.create",
        dataclasses.replace(bench.rows["folder.create"], on_repeat=repeat),
    )
    first = _answer(bench.act("folder.create", name="Trips", request_id="r-1"))
    assert bench.act("folder.create", name="Trips", request_id="r-1") == {
        "as_now": True
    }
    assert bench.world.repeats == [{k: v for k, v in first.items() if k != "at_pos"}]


def _params(call: str, **params: JsonValue) -> object:
    record = owner_wire.read_request(CALLS[call].params, params)
    assert not isinstance(record, owner_wire.Unfit), record
    return record


# Through the link: the gates, then the runner.

FACTS = HelloFacts(
    role="service",
    code_revision="rev-1",
    owner=lambda: OwnerFacts(zone=None, phone_paired=False),
    other_version="Another version.",
)


def _service(bench: Bench) -> LinkService:
    offered = ("folders", "sessions", "jobs")
    return LinkService(bench.context, FACTS, offered, bench.runner)


async def _act_on(
    service: LinkService, call: str, params: JsonObject
) -> JsonObject | Refusal:
    connection = service.connect()
    assert isinstance(await connection.hello(HELLO), LinkHelloReturns)
    return await connection.act(call, params)


def test_an_offered_act_runs_through_the_link(bench: Bench) -> None:
    found = asyncio.run(
        _act_on(
            _service(bench), "folder.create", {"name": "Trips", "request_id": "r-1"}
        )
    )
    assert _answer(found)["folder"] == {"id": "f-1", "name": "Trips", "sessions": 0}


def test_a_failed_store_under_an_act_is_a_fault_that_ends_the_service(
    bench: Bench,
) -> None:
    service = _service(bench)
    stop = {"session": "s-1", "run": "run-1", "request_id": "r-1"}

    async def scene() -> tuple[JsonObject | Refusal, Failure]:
        found = await _act_on(service, "session.stop", stop)
        return found, await asyncio.wait_for(service.until_failed(), 5)

    found, failure = asyncio.run(scene())
    assert _refused(found, "service_fault").effect == "none"
    assert failure.message == "made up"


def test_an_exception_under_an_act_is_a_fault_whose_effect_is_unknown(
    bench: Bench,
) -> None:
    async def broken(context: LinkContext, params: Any, client: str) -> Plan:
        raise ValueError("a made-up bug")

    bench.with_row("folder.create", ActRow(handler=broken))
    service = _service(bench)

    async def scene() -> JsonObject | Refusal:
        found = await _act_on(
            service, "folder.create", {"name": "T", "request_id": "r"}
        )
        with pytest.raises(ValueError, match="a made-up bug"):
            await asyncio.wait_for(service.until_failed(), 5)
        return found

    assert _refused(asyncio.run(scene()), "service_fault").effect == "unknown"


# Findings of the review: a level that moved, effects after the change, the
# log's place, the clash filter, and the store failing.


def test_a_press_never_confirms_an_act_that_has_become_strong(bench: Bench) -> None:
    challenge = _challenge(
        bench.act("session.set_mode", session="s-1", mode="auto", request_id="r-1")
    )
    # The mode, which is the state's mark, holds; the session reads outside text.
    bench.world.read_outside = True
    confirm: JsonValue = {"challenge": challenge}
    before = bench.dump()
    _refused(
        bench.act(
            "session.set_mode",
            session="s-1",
            mode="auto",
            request_id="r-1",
            confirm=confirm,
        ),
        "challenge_gone",
    )
    assert bench.dump() == before
    again = bench.act("session.set_mode", session="s-1", mode="auto", request_id="r-1")
    refused = _refused(again, "confirmation_needed")
    assert refused.challenge is not None and refused.challenge.level == "strong"


def test_a_write_made_then_a_failed_note_says_the_change_is_done(
    bench: Bench,
) -> None:
    bench.acts.note_fails = True
    found = bench.act("job.pause", job="j-1", request_id="r-1")
    assert isinstance(found, Failure) and found.effect == "done"
    assert bench.world.paused == ["j-1"]
    # Through the link the client is told the same.
    bench.world.paused.clear()
    service = _service(bench)

    async def scene() -> JsonObject | Refusal:
        return await _act_on(service, "job.pause", {"job": "j-2", "request_id": "r-2"})

    assert _refused(asyncio.run(scene()), "service_fault").effect == "done"


def _paused_then_filed(world: World, params: Any) -> Plan:
    # Illustration only: a write outside the store, then a change built
    # from what the world holds once it is made.
    async def write() -> object:
        world.paused.append(params.job)
        row = FolderRow(
            f"f-{len(world.paused)}", params.job, "2026-11-26T07:35:12.345Z"
        )
        # An event too, so the log's place moves.
        named = NewEvent(
            "session_named",
            1,
            {"session": "s-1", "folder": row.folder_id},
            "2026-11-26T07:35:12.345Z",
        )
        change = ActChange(folders=(row,), side_logs=(SideLogEvents("s-1", (named,)),))
        return Saved(change, JobPauseReturns(at_pos=0))

    return Plan(Written(write), state="")


def _paused_then_clashed(world: World, params: Any) -> Plan:
    async def write() -> object:
        world.paused.append(params.job)
        change = ActChange(holds=(OutboxRowOpen("0" * 64),))
        clash = refusal("not_open", "That chat is no longer open.")
        return Saved(change, JobPauseReturns(at_pos=0), clash)

    return Plan(Written(write), state="")


def _folder_names(bench: Bench) -> list[str]:
    rows = bench.connection.execute("SELECT name FROM folders").fetchall()
    return [name for (name,) in rows]


def test_a_write_s_change_is_saved_with_the_request(bench: Bench) -> None:
    bench.with_row("job.pause", _row(_paused_then_filed, bench.world))
    first = _answer(bench.act("job.pause", job="j-1", request_id="r-1"))
    assert first["at_pos"] == asyncio.run(bench.log.head()) != 0
    assert _folder_names(bench) == ["j-1"] and len(bench.saves) == 1
    found = asyncio.run(bench.acts.find("r-1"))
    assert isinstance(found, SavedAct)
    # A repeat finds the request and neither writes nor saves again.
    assert _answer(bench.act("job.pause", job="j-1", request_id="r-1")) == first
    assert bench.world.paused == ["j-1"] and _folder_names(bench) == ["j-1"]


def test_a_failed_save_after_a_write_says_the_change_is_done(bench: Bench) -> None:
    bench.with_row("job.pause", _row(_paused_then_filed, bench.world))
    hub = cast(CountingHub, bench.context.signals)
    bench.acts.save_fails = True
    found = bench.act("job.pause", job="j-1", request_id="r-1")
    assert isinstance(found, Failure) and found.effect == "done"
    assert bench.world.paused == ["j-1"] and _folder_names(bench) == []
    assert asyncio.run(bench.acts.find("r-1")) is None
    # The write stands, so the marks are worked out again.
    assert hub.every_changed == 1 and bench.saves == []


def test_a_repeat_after_a_failed_save_writes_again_and_saves(bench: Bench) -> None:
    bench.with_row("job.pause", _row(_paused_then_filed, bench.world))
    bench.acts.save_fails = True
    bench.act("job.pause", job="j-1", request_id="r-1")
    bench.acts.save_fails = False
    _answer(bench.act("job.pause", job="j-1", request_id="r-1"))
    # The second write built its change from the world as it was then.
    assert bench.world.paused == ["j-1", "j-1"]
    assert _folder_names(bench) == ["j-1"]
    rows = bench.connection.execute("SELECT folder_id FROM folders").fetchall()
    assert rows == [("f-2",)]


def test_a_clash_after_a_write_is_the_plan_s_refusal_and_says_done(
    bench: Bench,
) -> None:
    bench.with_row("job.pause", _row(_paused_then_clashed, bench.world))
    found = _refused(bench.act("job.pause", job="j-1", request_id="r-1"), "not_open")
    assert found.effect == "done"
    assert bench.world.paused == ["j-1"]
    assert asyncio.run(bench.acts.find("r-1")) is None


def test_a_last_step_s_refusal_still_says_the_act_is_saved(bench: Bench) -> None:
    async def after(context: LinkContext, params: Any, answer: JsonObject) -> Refusal:
        return refusal("not_open", "Made up: the lane did not take it.")

    bench.with_row(
        "folder.create",
        dataclasses.replace(bench.rows["folder.create"], after_save=after),
    )
    found = _refused(
        bench.act("folder.create", name="Trips", request_id="r-1"), "not_open"
    )
    assert found.effect == "done"


def test_the_first_answer_has_the_save_s_place_and_a_repeat_the_place_now(
    bench: Bench,
) -> None:
    first = _answer(
        bench.act("session.file", session="s-1", folder="f-1", request_id="r-1")
    )
    head = asyncio.run(bench.log.head())
    assert first["at_pos"] == head and head != 0
    later = NewEvent("note", 1, {"text": "later"}, "2026-11-26T07:36:00.000Z")
    asyncio.run(bench.log.append("s-2", [later], 0))
    again = _answer(
        bench.act("session.file", session="s-1", folder="f-1", request_id="r-1")
    )
    assert again["at_pos"] == asyncio.run(bench.log.head()) != head


def test_the_act_is_saved_with_the_session_it_is_about(bench: Bench) -> None:
    bench.act("session.file", session="s-1", folder="f-1", request_id="r-1")
    found = asyncio.run(bench.acts.find("r-1"))
    assert isinstance(found, SavedAct) and found.session_id == "s-1"


def test_only_a_clash_with_what_must_hold_is_the_plan_s_refusal(bench: Bench) -> None:
    async def bad_hold(context: LinkContext, params: Any, client: str) -> Plan:
        # An out id the store refuses as invalid: a bug, not a clash.
        change = ActChange(holds=(OutboxRowOpen("not a hash"),))
        clash = refusal("not_open", "That chat is no longer open.")
        return Plan(Saved(change, JobPauseReturns(at_pos=0), clash), state="")

    bench.with_row("session.rename", ActRow(handler=bad_hold))
    found = bench.act("session.rename", session="s-1", name="x", request_id="r-1")
    assert isinstance(found, Failure) and found.kind == "invalid_input"


def test_a_failed_lookup_is_a_failure_and_nothing_runs(bench: Bench) -> None:
    bench.acts.find_fails = True
    assert bench.act("folder.create", name="Trips", request_id="r-1") == MADE_UP
    assert bench.world.handled == []


# An act whose end state already holds.


def _unchanged(context: LinkContext, params: Any, client: str) -> Any:
    async def handle() -> Unchanged:
        return Unchanged(JobPauseReturns(at_pos=0), session_id="s-1")

    return handle()


def test_an_act_that_changes_nothing_needs_no_yes_and_saves_only_its_request(
    bench: Bench,
) -> None:
    # A strong act, repeated after a kill with a challenge that died with
    # the process: its end state holds, so it gets the answer.
    bench.with_row("job.resume", ActRow(handler=_unchanged))
    every_changed = cast(CountingHub, bench.context.signals).every_changed
    found = _answer(
        bench.act(
            "job.resume",
            job="j-1",
            job_hash="h-1",
            request_id="r-1",
            confirm={"challenge": "ch-from-before", "proof": TOUCH},
        )
    )
    assert found == {"at_pos": asyncio.run(bench.log.head())}
    saved = asyncio.run(bench.acts.find("r-1"))
    assert isinstance(saved, SavedAct)
    assert (saved.proof, saved.session_id) == (None, "s-1")
    # Nothing changed: no event for the feed, no mark moved.
    assert bench.saves == []
    assert cast(CountingHub, bench.context.signals).every_changed == every_changed


def test_an_act_that_changes_nothing_reads_no_shown_mark(bench: Bench) -> None:
    bench.with_row("job.save", ActRow(handler=_unchanged))
    _answer(bench.act("job.save", draft="x", draft_hash="d-old", request_id="r-1"))


def test_an_act_that_changes_nothing_is_given_again_as_saved(bench: Bench) -> None:
    bench.with_row("job.resume", ActRow(handler=_unchanged))
    first = bench.act("job.resume", job="j-1", job_hash="h-1", request_id="r-1")
    before = bench.dump()
    again = bench.act("job.resume", job="j-1", job_hash="h-1", request_id="r-1")
    assert again == first
    assert bench.dump() == before


def test_an_act_that_changes_nothing_with_a_failed_note_is_a_failure(
    bench: Bench,
) -> None:
    bench.with_row("job.resume", ActRow(handler=_unchanged))
    bench.acts.note_fails = True
    found = bench.act("job.resume", job="j-1", job_hash="h-1", request_id="r-1")
    assert found == MADE_UP


# An act with a slow step before the lock.


@dataclass
class Slow:
    """A slow step that records what it was asked, and what its handler got."""

    steps: list[str] = field(default_factory=list[str])
    handled: list[str] = field(default_factory=list[str])
    refuse: bool = False


def _prepared(slow: Slow, during: Callable[[], Any] | None = None) -> ActRow:
    async def prepare(context: LinkContext, params: Any, client: str) -> Any:
        slow.steps.append(params.name)
        if during is not None:
            await during()
        if slow.refuse:
            return refusal("no_such", "The made-up server has no such thing.")
        found = f"checked {params.name}"

        async def handle(context: LinkContext, params: Any, client: str) -> Plan:
            slow.handled.append(found)
            row = FolderRow("f-1", params.name, "2026-11-26T07:35:12.345Z")
            result = FolderCreateReturns(
                folder=Folder(id=row.folder_id, name=row.name, sessions=0), at_pos=0
            )
            return Plan(Saved(ActChange(folders=(row,)), result), state="")

        return handle

    return ActRow(handler=Prepared(prepare))


def test_a_slow_step_runs_outside_the_lock_and_gives_its_handler_what_it_found(
    bench: Bench,
) -> None:
    async def another_act() -> None:
        # Bounded: run under the lock, this act would wait for ever.
        inner = bench.runner.run(
            "job.pause", _params("job.pause", job="j-9", request_id="r-9"), "test"
        )
        await asyncio.wait_for(inner, 5)

    slow = Slow()
    bench.with_row("folder.create", _prepared(slow, another_act))
    found = _answer(bench.act("folder.create", name="Trips", request_id="r-1"))
    assert found["folder"] == {"id": "f-1", "name": "Trips", "sessions": 0}
    assert slow.handled == ["checked Trips"]
    assert bench.world.paused == ["j-9"]


def test_a_slow_step_is_not_run_for_a_repeat(bench: Bench) -> None:
    slow = Slow()
    bench.with_row("folder.create", _prepared(slow))
    first = bench.act("folder.create", name="Trips", request_id="r-1")
    again = bench.act("folder.create", name="Trips", request_id="r-1")
    assert again == first
    assert slow.steps == ["Trips"]


def test_a_slow_step_s_refusal_saves_nothing_and_is_not_remembered(
    bench: Bench,
) -> None:
    slow = Slow(refuse=True)
    bench.with_row("folder.create", _prepared(slow))
    before = bench.dump()
    _refused(bench.act("folder.create", name="Trips", request_id="r-1"), "no_such")
    assert bench.dump() == before
    slow.refuse = False
    _answer(bench.act("folder.create", name="Trips", request_id="r-1"))
    assert slow.steps == ["Trips", "Trips"]


def test_a_slow_step_is_not_run_for_an_act_safe_mode_refuses(tmp_path: Path) -> None:
    bench = _bench(tmp_path, safe=True)
    slow = Slow()
    bench.with_row("job.run_now", _prepared(slow))
    _refused(bench.act("job.run_now", job="j-1", request_id="r-1"), "safe_mode")
    assert slow.steps == []


def test_a_repeat_saved_while_a_slow_step_ran_wins(bench: Bench) -> None:
    async def same_request_saved() -> None:
        # The same request, sent again by the client, is saved meanwhile
        # through a row with no slow step.
        bench.rows["folder.create"] = _row(_folder, bench.world)
        bench.runner = ActRunner(bench.context, bench.parts, bench.rows, LEVELS)
        record = _params("folder.create", name="Trips", request_id="r-1")
        saved.append(await bench.runner.run("folder.create", record, "test"))

    saved: list[object] = []
    slow = Slow()
    row = _prepared(slow, same_request_saved)
    runner = ActRunner(bench.context, bench.parts, {"folder.create": row}, LEVELS)
    record = _params("folder.create", name="Trips", request_id="r-1")
    found = asyncio.run(runner.run("folder.create", record, "test"))
    assert found == saved[0]
    # The slow step's handler was never run: the saved act answered.
    assert slow.handled == []


def test_a_failed_lookup_before_a_slow_step_runs_nothing(bench: Bench) -> None:
    slow = Slow()
    bench.with_row("folder.create", _prepared(slow))
    bench.acts.find_fails = True
    assert bench.act("folder.create", name="Trips", request_id="r-1") == MADE_UP
    assert slow.steps == []


def test_after_save_runs_after_a_saved_refusal_and_the_refusal_is_given(
    bench: Bench,
) -> None:
    heard: list[JsonObject] = []

    async def after(context: LinkContext, params: Any, answer: JsonObject) -> Failure:
        heard.append(answer)
        # Whatever the step gives, the client gets the saved refusal.
        return MADE_UP

    bench.with_row(
        "session.send",
        dataclasses.replace(bench.rows["session.send"], after_save=after),
    )
    first = _refused(
        bench.act("session.send", session="s-1", text="Hello", request_id="r-1"),
        "cap_reached",
    )
    assert first.effect == "done"
    [answer] = heard
    assert answer == {"refusal": owner_wire.to_wire(first)}
    # A repeat gives the saved refusal and runs no last step again.
    again = bench.act("session.send", session="s-1", text="Hello", request_id="r-1")
    assert again == first
    assert len(heard) == 1
