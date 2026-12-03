"""The undo of a connector change: one call that makes up for it, sent at most once."""

from dataclasses import replace
from pathlib import Path

import pytest

from lamplighter.adapters import FakeCompensator
from lamplighter.core.run_view import view_of
from lamplighter.core.undo_offer import undo_offered
from lamplighter.core.undo_plan import NOT_KNOWN, UNDO_TOOL, UndoPlan
from lamplighter.core.undo_step import NO_CONNECTORS, finish_undo
from lamplighter.ports import (
    Action,
    Compensated,
    Compensator,
    Effect,
    EffectResult,
    Failure,
    JsonObject,
    effect_key,
)
from tests.kill_kit import Killed
from tests.run_history import SESSION
from tests.test_undo_kills import Countdown, KilledLedger
from tests.undo_kit import RUN, Undoing, run, undoing

DELETE: JsonObject = {
    "kind": "compensate",
    "v": 1,
    "server": "notes",
    "tool": "delete_note",
    "arguments": {"id": "n-7"},
    "note": "Made up: the note the call made.",
}


def connector_change(
    undo: Undoing, recipe: JsonObject = DELETE, seq: int = 200
) -> Effect:
    """Save a done row of a connector change, of the reply at `seq`, with `recipe`."""
    action = Action(
        session_id=SESSION,
        reply_seq=seq,
        call_index=0,
        attempt=0,
        tool="notes__add_note",
        args={"title": "Made-up title"},
        action_class="compensable",
        target="notes__add_note",
        effect_key=effect_key(SESSION, seq, 0, 0),
        action_hash="b" * 64,
        outward=True,
        seen_by_others=False,
    )
    begun = run(undo.loop.ledger.begin(action, None, None))
    assert not isinstance(begun, Failure), begun
    done = EffectResult("done", {"text": "Made up: added."}, undo=recipe)
    finished = run(undo.loop.ledger.finish(begun.effect.effect_id, done))
    assert finished is None, finished
    return undo.row(begun.effect.effect_id)


def said_yes(tmp_path: Path, fake: Compensator | None) -> tuple[Undoing, Effect]:
    """A session with one connector change, and your yes to its undo, saved."""
    undo = undoing(tmp_path)
    undo.compensator = fake
    change = connector_change(undo)
    plan = undo.plan()
    assert [item.compensate for item in plan.items] == [DELETE]
    undo.saved(plan)
    return undo, change


def undo_rows(undo: Undoing) -> list[Effect]:
    return [row for row in undo.rows() if row.action.tool == UNDO_TOOL]


def approved(answer: Compensated | Failure | None = None) -> FakeCompensator:
    return FakeCompensator({"notes": ["delete_note"]}, answer)


def test_a_yes_sends_the_one_call_and_marks_the_change_undone(
    tmp_path: Path,
) -> None:
    fake = approved()
    undo, change = said_yes(tmp_path, fake)
    assert undo.finish() is None
    assert fake.calls == [DELETE]
    (row,) = undo_rows(undo)
    assert row.state == "done"
    assert row.result is not None
    assert row.result.output == {"said": "Made up: put back."}
    assert undo.row(change.effect_id).state == "undone"
    assert len(undo.of_type("effects_undone")) == 1


def test_the_undo_s_row_is_a_call_out_of_this_mac(tmp_path: Path) -> None:
    undo, _ = said_yes(tmp_path, approved())
    assert undo.finish() is None
    (row,) = undo_rows(undo)
    action = row.action
    assert (action.action_class, action.target) == ("compensable", "notes/delete_note")
    assert (action.outward, action.seen_by_others) == (True, True)


def test_a_server_that_says_the_undo_failed_leaves_the_change(
    tmp_path: Path,
) -> None:
    words = "Made up: no such note. " + "x" * 300
    undo, change = said_yes(tmp_path, approved(Compensated(True, words)))
    assert undo.finish() is None
    (row,) = undo_rows(undo)
    assert row.state == "failed"
    assert row.result is not None
    assert row.result.output["why"] == words[:200]
    assert undo.row(change.effect_id).state == "done"
    assert len(undo.of_type("effects_undone")) == 1
    # A change that says it failed may have done part of it.
    assert [item.unsure_before for item in undo.plan().items] == [True]


def test_a_failure_that_sent_nothing_ends_the_undo_with_its_words(
    tmp_path: Path,
) -> None:
    refused = Failure("unavailable", "none", "Made up: notes was not reached.", "t")
    undo, change = said_yes(tmp_path, approved(refused))
    assert undo.finish() is None
    (row,) = undo_rows(undo)
    assert row.result is not None
    assert row.result.output["why"] == refused.message
    assert undo.row(change.effect_id).state == "done"
    # Nothing may have run, so a later undo asks without a warning.
    assert [item.unsure_before for item in undo.plan().items] == [False]


def test_a_call_that_may_have_run_is_not_known_and_a_later_undo_says_so(
    tmp_path: Path,
) -> None:
    broke = Failure("unavailable", "unknown", "Made up: the connection broke.", "t")
    undo, change = said_yes(tmp_path, approved(broke))
    assert undo.finish() is None
    (row,) = undo_rows(undo)
    assert row.result is not None
    assert row.result.output["why"] == broke.message
    assert undo.row(change.effect_id).state == "done"
    # The plan you are shown asks again, and says the call may run twice.
    later = run(undo_offered(SESSION, RUN, undo.undo_deps))
    assert isinstance(later, UndoPlan), later
    assert [(item.compensate, item.unsure_before) for item in later.items] == [
        (DELETE, True)
    ]


def test_a_process_with_no_connectors_ends_the_undo_with_nothing_sent(
    tmp_path: Path,
) -> None:
    undo, change = said_yes(tmp_path, None)
    assert undo.finish() is None
    (row,) = undo_rows(undo)
    assert row.result is not None
    assert row.result.output["why"] == NO_CONNECTORS
    assert undo.row(change.effect_id).state == "done"
    assert len(undo.of_type("effects_undone")) == 1
    # Nothing was sent, so a process with connectors offers it again plainly.
    fake = approved()
    undo.compensator = fake
    again = undo.plan()
    assert [item.unsure_before for item in again.items] == [False]
    undo.saved(again)
    assert undo.finish() is None
    assert fake.calls == [DELETE]
    assert undo.row(change.effect_id).state == "undone"


def test_a_plan_of_a_command_and_a_connector_change_undoes_both(
    tmp_path: Path,
) -> None:
    fake = approved()
    undo = undoing(tmp_path)
    undo.compensator = fake
    (undo.work / "a.txt").write_bytes(b"made-up old\n")
    change = connector_change(undo, seq=150)
    command = undo.command(lambda work: (work / "a.txt").write_bytes(b"new\n"))
    plan = undo.plan()
    assert [item.effect_id for item in plan.items] == [
        command.effect_id,
        change.effect_id,
    ]
    undo.saved(plan)
    assert undo.finish() is None
    assert fake.calls == [DELETE]
    assert (undo.work / "a.txt").read_bytes() == b"made-up old\n"
    (ended,) = undo.of_type("effects_undone")
    assert ended.payload["undone"] == [command.effect_id, change.effect_id]
    assert ended.payload["left"] == 0


class KilledCompensator:
    """Kills the process before or after the call. Satisfies Compensator."""

    def __init__(self, inner: FakeCompensator, after: bool) -> None:
        self.inner = inner
        self.after = after

    async def compensate(self, recipe: JsonObject) -> Compensated | Failure:
        if not self.after:
            raise Killed
        await self.inner.compensate(recipe)
        raise Killed


def finish_on(undo: Undoing, ledger: KilledLedger) -> Failure | None:
    """Carry the pending undo on, as `finish` does, with writes on `ledger`."""
    view = view_of(undo.events())
    assert not isinstance(view, Failure) and view.pending_undo is not None
    deps = replace(undo.deps, ledger=ledger)
    return run(finish_undo(SESSION, view, view.pending_undo, deps))


# Each kill point of the first pass, and how the next pass ends the undo:
# "done" when the row's end was saved, and "not known" when the row was
# begun and its call may have gone.
KILLS = [
    ("before begin", 1, False, "done"),
    ("after begin", 1, True, "not known"),
    ("before finish", 2, False, "not known"),
    ("after finish", 2, True, "done"),
    ("before mark", 3, False, "done"),
    ("after mark", 3, True, "done"),
]


@pytest.mark.parametrize(
    ("at", "after", "end"),
    [kill[1:] for kill in KILLS],
    ids=[kill[0] for kill in KILLS],
)
def test_a_kill_at_any_write_never_sends_the_call_twice(
    tmp_path: Path, at: int, after: bool, end: str
) -> None:
    fake = approved()
    undo, change = said_yes(tmp_path, fake)
    killed = KilledLedger(undo.loop.ledger, Countdown(at, after))
    with pytest.raises(Killed):
        finish_on(undo, killed)
    assert undo.finish() is None
    (row,) = undo_rows(undo)
    assert row.result is not None
    if end == "done":
        assert fake.calls == [DELETE]
        assert row.state == "done"
        assert undo.row(change.effect_id).state == "undone"
    else:
        assert len(fake.calls) == (1 if at == 2 else 0)
        assert row.result.output["why"] == NOT_KNOWN
        assert undo.row(change.effect_id).state == "done"
        assert [item.unsure_before for item in undo.plan().items] == [True]
    assert len(undo.of_type("effects_undone")) == 1


@pytest.mark.parametrize("after", [False, True], ids=["before", "after"])
def test_a_kill_around_the_call_ends_the_undo_not_known(
    tmp_path: Path, after: bool
) -> None:
    fake = approved()
    undo, change = said_yes(tmp_path, KilledCompensator(fake, after))
    with pytest.raises(Killed):
        undo.finish()
    undo.compensator = fake
    assert undo.finish() is None
    assert len(fake.calls) == (1 if after else 0)
    (row,) = undo_rows(undo)
    assert row.result is not None
    assert row.result.output["why"] == NOT_KNOWN
    assert undo.row(change.effect_id).state == "done"
