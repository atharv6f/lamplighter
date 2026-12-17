"""`run.changes`: a run's actions as the action ledger has them."""

import dataclasses
from dataclasses import dataclass

from lamplighter.adapters.in_memory import (
    InMemoryBlobStore,
    InMemoryEffectLedger,
    InMemoryEventLog,
)
from lamplighter.app.link import LinkContext, OwnParts
from lamplighter.app.link.run_changes import run_changes
from lamplighter.app.link.run_record_parts import RunRecordParts
from lamplighter.ports import (
    RUN_END,
    Action,
    ChangeSet,
    Effect,
    Entry,
    Event,
    Failure,
    PathChange,
    PutBack,
    Undoer,
    effect_key,
)
from lamplighter.ports import owner_records as records
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_link import Refusal
from tests.link.feeds import save_made
from tests.link.made_events import SESSION, Log
from tests.link.test_notices import context_of
from tests.link.test_session_reads import run
from tests.waiting_clock import JumpingClock

_DONE: JsonObject = {"reason": "done", "detail": "", "second_look": []}
_SHELL_LINE = "rm notes.txt"


def _action(reply_seq: int, tool: str, target: str, args: JsonObject) -> Action:
    return Action(
        session_id=SESSION,
        reply_seq=reply_seq,
        call_index=0,
        attempt=0,
        tool=tool,
        args=args,
        action_class="reversible_write",
        target=target,
        effect_key=effect_key(SESSION, reply_seq, 0, 0),
        action_hash="a" * 64,
        outward=False,
        seen_by_others=False,
    )


# An argument named `command` is a command line only for the shell.
_WRITE = _action(2, "write_file", "file:notes.txt", {"command": "not a command"})
_SHELL = _action(4, "shell", "folder:.", {"command": _SHELL_LINE})
_LATER = _action(7, "write_file", "file:later.txt", {"path": "later.txt"})


@dataclass
class _Record:
    """A saved log and ledger, and the context that reads them."""

    log: Log
    events: list[Event]
    ledger: InMemoryEffectLedger


def _intent(log: Log, effect_id: int, run_id: str) -> Event:
    payload: JsonObject = {"name": "made-up", "effect_id": effect_id}
    return log.in_run("tool_intent", payload, run_id=run_id)


def _record(*actions: tuple[Action, str]) -> _Record:
    # Each action is begun in the ledger, and its intent saved in its run.
    log = Log()
    ledger = InMemoryEffectLedger(JumpingClock(), 200_000)
    events = [log.started(), log.run("run-1")]
    for action, run_id in actions:
        begun = run(ledger.begin(action, None, None))
        assert not isinstance(begun, Failure), begun
        if run_id == "run-2" and not any(e.run_id == "run-2" for e in events):
            events += [log.in_run(RUN_END, _DONE), log.run("run-2")]
        events.append(_intent(log, begun.effect.effect_id, run_id))
    return _Record(log, events, ledger)


def _context(
    record: _Record, undoer: Undoer | None = None, head_at: int | None = None
) -> LinkContext:
    store = _HeldHead(head_at) if head_at else InMemoryEventLog({}, 200_000)
    run(save_made(store, *record.events))
    parts = RunRecordParts(
        effects=record.ledger,
        blobs=InMemoryBlobStore(1_000),
        undoer=undoer,
    )
    return dataclasses.replace(context_of(store), own=OwnParts([parts]))


class _HeldHead(InMemoryEventLog):
    """A log whose head was read before the events after it were saved."""

    def __init__(self, head: int) -> None:
        super().__init__({}, 200_000)
        self._head = head

    async def head(self) -> int | Failure:
        return self._head


@dataclass
class _Paths:
    """An undoer whose change sets are made up, by effect id. Satisfies Undoer."""

    by_effect: dict[int, ChangeSet | Failure]

    async def changes(self, effect: Effect) -> ChangeSet | Failure:
        return self.by_effect[effect.effect_id]

    async def now(self) -> dict[str, Entry] | Failure:
        return {}

    async def entry_of(self, path: str) -> Entry | None:
        return None

    async def put_back(
        self, path: str, after: Entry | None, before: Entry | None
    ) -> PutBack | Failure:
        return PutBack("failed", "made up")


def _changes(context: LinkContext, run_id: str) -> records.RunChangesReturns:
    found = run(run_changes(context, records.RunChangesParams(run=run_id)))
    assert isinstance(found, records.RunChangesReturns), found
    return found


def test_a_runs_actions_are_given_oldest_first_from_the_ledger() -> None:
    record = _record((_WRITE, "run-1"), (_SHELL, "run-1"))
    rows = _changes(_context(record), "run-1").changes
    assert [row.effect for row in rows] == [1, 2]
    write, shell = rows
    assert (write.step, write.tool, write.state) == (
        f"{SESSION}/2/0",
        "write_file",
        "intended",
    )
    assert (write.target.text, write.target.source) == ("file:notes.txt", "model")
    assert write.command is None
    assert shell.command is not None
    assert (shell.command.text, shell.command.source) == (_SHELL_LINE, "model")


def test_an_action_of_another_run_of_the_session_is_left_out() -> None:
    record = _record((_WRITE, "run-1"), (_LATER, "run-2"))
    first = _changes(_context(record), "run-1").changes
    second = _changes(_context(record), "run-2").changes
    assert [row.effect for row in first] == [1]
    assert [row.effect for row in second] == [2]


def test_an_intent_saved_after_the_head_read_is_left_out() -> None:
    record = _record((_WRITE, "run-1"), (_SHELL, "run-1"))
    head = record.events[-2].pos
    found = _changes(_context(record, head_at=head), "run-1")
    assert [row.effect for row in found.changes] == [1]
    assert found.at_pos == head


def test_paths_are_counted_from_the_undo_recipe() -> None:
    record = _record((_WRITE, "run-1"), (_SHELL, "run-1"))
    two = ChangeSet(
        changes=(
            PathChange("a.txt", None, Entry("file")),
            PathChange("b.txt", Entry("file"), None),
        )
    )
    undoer = _Paths({1: two, 2: ChangeSet(reason="Made-up reason.")})
    rows = _changes(_context(record, undoer), "run-1").changes
    assert [row.paths for row in rows] == [2, 0]


def test_no_work_folder_counts_no_path() -> None:
    record = _record(
        (_WRITE, "run-1"),
    )
    assert [row.paths for row in _changes(_context(record), "run-1").changes] == [0]


def test_a_change_set_that_cannot_be_read_fails_the_read() -> None:
    record = _record(
        (_WRITE, "run-1"),
    )
    failure = Failure("unavailable", "none", "Made-up read failure.", "test")
    context = _context(record, _Paths({1: failure}))
    found = run(run_changes(context, records.RunChangesParams(run="run-1")))
    assert found == failure


def test_a_run_never_saved_is_no_such() -> None:
    record = _record(
        (_WRITE, "run-1"),
    )
    params = records.RunChangesParams(run="run-none")
    found = run(run_changes(_context(record), params))
    assert isinstance(found, Refusal) and found.reason == "no_such", found


def test_a_run_saved_after_the_head_read_is_no_such() -> None:
    record = _record((_WRITE, "run-1"), (_LATER, "run-2"))
    run_two_starts = next(e.pos for e in record.events if e.run_id == "run-2")
    context = _context(record, head_at=run_two_starts - 1)
    params = records.RunChangesParams(run="run-2")
    found = run(run_changes(context, params))
    assert isinstance(found, Refusal) and found.reason == "no_such", found
