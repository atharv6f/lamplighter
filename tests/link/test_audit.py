"""The audit over the owner link: the week's sample, and your label of a run."""

import asyncio
import fcntl
import os
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from lamplighter.adapters import CountingIds, shown
from lamplighter.adapters.in_memory import InMemoryLedger
from lamplighter.app.link.audit import sample_read
from lamplighter.app.link.audit_parts import AuditParts, LabelGiving
from lamplighter.core import ended_run, packet_text, run_turn, sample_key
from lamplighter.ports import AuditRow, Event, EventLog, Failure
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_records import (
    AuditLabelParams,
    AuditSampleParams,
    AuditSampleReturns,
)
from tests.fake_clock import FakeClock
from tests.ledger_kit import audited
from tests.link.act_kit import Linked, linked, refused, run
from tests.loop_kit import Loop, in_memory, in_order, note_tools
from tests.model_by_request import ModelByRequest
from tests.run_history import SESSION, SPEC, inbound
from tests.test_audit_label import QUESTION, WEEK, ran_once
from tests.test_run_rules import DONE, calls, note
from tests.waiting_clock import JumpingClock


@dataclass
class Audited:
    """A loop after one run that passed, and a link that audits it."""

    loop: Loop
    link: Linked
    ledger: InMemoryLedger
    store: Path
    clock: FakeClock

    def sample(self) -> AuditSampleReturns:
        found = run(sample_read(self.link.context, AuditSampleParams()))
        assert isinstance(found, AuditSampleReturns), found
        return found

    def label(self, label: str, request: str = "r-1", run_id: str = "") -> object:
        params = AuditLabelParams(
            run=run_id or self.run_id(), label=label, request_id=request
        )
        return self.link.act("audit.label", params)

    def labels(self) -> list[AuditRow]:
        rows = run(self.ledger.rows())
        assert not isinstance(rows, Failure)
        return [row for row in rows if isinstance(row, AuditRow)]

    def run_id(self) -> str:
        events = run(self.loop.log.read(SESSION, 0))
        assert not isinstance(events, Failure)
        (end,) = [event for event in events if event.type == "run_end"]
        assert end.run_id is not None
        return end.run_id


def _done(found: object) -> bool:
    # The act's answer, as the runner gives it to the client.
    return isinstance(found, dict) and list(cast(JsonObject, found)) == ["at_pos"]


def audit_of(tmp_path: Path, loop: Loop | None = None) -> Audited:
    loop = loop or ran_once()
    ledger, store, clock = InMemoryLedger(), tmp_path / "store", FakeClock()
    link = linked(
        tmp_path,
        clock,
        AuditParts(ledger, loop.log, store),
        LabelGiving(loop.ledger, CountingIds("label"), "made-up-revision"),
        log=loop.log,
    )
    return Audited(loop, link, ledger, store, clock)


def test_the_sample_shows_a_run_that_passed_with_its_message_and_reply(
    tmp_path: Path,
) -> None:
    made = audit_of(tmp_path)
    sample = made.sample()
    # The clock's day is a Thursday: the week is the Monday before.
    assert sample.week_of == "2026-11-23"
    (shown_run,) = sample.runs
    assert shown_run.run.id == made.run_id()
    assert (shown_run.run.state, shown_run.run.session) == ("ended", SESSION)
    assert shown_run.first_message is not None
    assert (shown_run.first_message.text, shown_run.first_message.source) == (
        QUESTION,
        "you",
    )
    events = run(made.loop.log.read(SESSION, 0))
    assert not isinstance(events, Failure)
    ended = ended_run(events, made.run_id())
    assert ended is not None and ended.reply
    assert (shown_run.reply.text, shown_run.reply.source) == (ended.reply, "model")
    assert shown_run.label is None
    assert (sample.rates, sample.second_look) == ((), ())


def test_a_label_is_kept_with_its_packet_and_shown_in_the_sample(
    tmp_path: Path,
) -> None:
    made = audit_of(tmp_path)
    found = made.label("wrong")
    assert _done(found), found
    (label,) = made.labels()
    body = label.body
    assert (body.run_id, body.answer, body.week) == (made.run_id(), "wrong", WEEK)
    assert (body.sampled, label.code_revision) == (True, "made-up-revision")
    # The packet is the text the terminal's audit would show of the run.
    events = run(made.loop.log.read(SESSION, 0))
    assert not isinstance(events, Failure)
    audited_run = ended_run(events, made.run_id())
    assert audited_run is not None
    text = shown(packet_text(audited_run, ()))
    assert (made.store / body.packet).read_text() == text
    sample = made.sample()
    assert [(one.label, one.run.label) for one in sample.runs] == [("wrong", "wrong")]
    (rate,) = sample.rates
    assert (rate.check, rate.labelled, rate.wrong) == (body.check_id, 1, 1)
    assert [(one.reason, one.labelled) for one in sample.second_look] == [(None, 1)]


def test_the_same_label_again_is_the_act_s_end(tmp_path: Path) -> None:
    made = audit_of(tmp_path)
    assert _done(made.label("right"))
    assert _done(made.label("right", request="r-2"))
    assert len(made.labels()) == 1


def test_another_label_is_refused_as_a_label_is_never_changed(tmp_path: Path) -> None:
    made = audit_of(tmp_path)
    assert _done(made.label("right"))
    found = refused(made.label("wrong", request="r-2"), "already_labelled")
    assert (
        found.message.text
        == "The run was labelled right already. A label is never changed."
    )
    assert [row.body.answer for row in made.labels()] == ["right"]


def test_a_label_that_is_not_right_or_wrong_is_refused(tmp_path: Path) -> None:
    made = audit_of(tmp_path)
    refused(made.label("maybe"), "bad_request")
    assert made.labels() == []


def test_a_run_never_saved_is_refused(tmp_path: Path) -> None:
    made = audit_of(tmp_path)
    refused(made.label("right", run_id="made-up-run"), "no_such")
    assert made.labels() == []


def test_a_label_of_a_run_out_of_the_sample_counts_in_no_rate(tmp_path: Path) -> None:
    made = audit_of(tmp_path)
    at = "2026-11-26T07:00:00.000Z"
    for number in range(10):
        made_up = audited(f"other-run-{number}", at=at)
        assert run(made.ledger.append(made_up)) is None
    before = made.sample()
    # The week's 10 places are taken, by runs whose sessions are not here.
    assert before.runs == ()
    assert _done(made.label("wrong"))
    mine = [row for row in made.labels() if row.body.run_id == made.run_id()]
    assert [row.body.sampled for row in mine] == [False]
    assert made.sample().rates == before.rates


def test_the_sample_leaves_out_a_labelled_run_whose_session_is_gone(
    tmp_path: Path,
) -> None:
    made = audit_of(tmp_path)
    gone = audited("gone-run", session_id="gone-session", at="2026-11-26T07:00:00.000Z")
    assert run(made.ledger.append(gone)) is None
    sample = made.sample()
    assert [one.run.id for one in sample.runs] == [made.run_id()]
    # Its label still counts.
    assert [rate.labelled for rate in sample.rates] == [1]


def test_a_label_waits_while_the_terminal_keeps_one(tmp_path: Path) -> None:
    made = audit_of(tmp_path)
    folder = made.store / "audit-lock"
    folder.mkdir(parents=True)
    params = AuditLabelParams(run=made.run_id(), label="right", request_id="r-1")

    async def scenario() -> tuple[int, object]:
        held = os.open(folder / "lock", os.O_RDWR | os.O_CREAT, 0o600)
        fcntl.flock(held, fcntl.LOCK_EX)
        act = asyncio.create_task(
            made.link.runner.run("audit.label", params, "Made-up Mac app")
        )
        await asyncio.sleep(0.2)
        rows = await made.ledger.rows()
        assert not isinstance(rows, Failure)
        kept_while_held = len(rows)
        os.close(held)
        return kept_while_held, await act

    kept_while_held, found = asyncio.run(scenario())
    assert kept_while_held == 0
    assert _done(found), found
    assert len(made.labels()) == 1


def ran_twice() -> Loop:
    """Give the loop after two runs of one session, each passed by its check."""

    async def scenario() -> Loop:
        clock = JumpingClock()
        turns = in_order(calls(note("c1")), DONE, calls(note("c2")), DONE)
        loop = in_memory(ModelByRequest(turns, clock, 0.0), clock, note_tools(clock))
        for inbound_id in ("n1", "n2"):
            await loop.inbox.accept(inbound(inbound_id, QUESTION))
            await run_turn(SESSION, SPEC, loop.deps)
        return loop

    return asyncio.run(scenario())


def test_labelled_runs_and_runs_to_label_come_in_the_week_s_order(
    tmp_path: Path,
) -> None:
    made = audit_of(tmp_path, ran_twice())
    order = [one.run.id for one in made.sample().runs]
    assert order == sorted(order, key=lambda run_id: sample_key(WEEK, run_id))
    # The first in the order is labelled: it keeps its place.
    assert _done(made.label("right", run_id=order[0]))
    after = made.sample()
    assert [(one.run.id, one.label) for one in after.runs] == [
        (order[0], "right"),
        (order[1], None),
    ]


class _GoneOnLookAgain:
    """A log whose session is deleted after the run is found, before its label."""

    def __init__(self, log: EventLog) -> None:
        self._log = log

    def __getattr__(self, name: str) -> object:
        return getattr(self._log, name)

    async def tail(self, after_pos: int, limit: int) -> tuple[Event, ...] | Failure:
        # The look again reads the run's end alone; the read of the week's
        # runs reads many at once.
        if limit == 1:
            return ()
        return await self._log.tail(after_pos, limit)


def test_a_run_whose_session_is_deleted_before_its_label_keeps_none(
    tmp_path: Path,
) -> None:
    loop = ran_once()
    made = audit_of(tmp_path, loop)
    parts = AuditParts(
        made.ledger, cast(EventLog, _GoneOnLookAgain(loop.log)), made.store
    )
    made.link = linked(
        tmp_path / "again",
        made.clock,
        parts,
        LabelGiving(loop.ledger, CountingIds("label"), "made-up-revision"),
        log=loop.log,
    )
    found = refused(made.label("right"), "no_such")
    assert found.message.text == "The run's session was deleted, so no label is kept."
    assert made.labels() == []
    assert not (made.store / "audit" / SESSION).exists()
