"""A saved run with actions in the ledger, and the run record's parts that read it."""

import dataclasses
from dataclasses import dataclass

from lamplighter.adapters.in_memory import (
    InMemoryBlobStore,
    InMemoryEffectLedger,
    InMemoryEventLog,
)
from lamplighter.app.link import LinkContext, OwnParts
from lamplighter.app.link.run_record_parts import RunRecordParts
from lamplighter.ports import (
    RUN_END,
    Action,
    ChangeSet,
    Effect,
    Entry,
    Event,
    Failure,
    PutBack,
    Undoer,
    effect_key,
)
from lamplighter.ports.json_value import JsonObject
from tests.link.feeds import save_made
from tests.link.made_events import SESSION, Log
from tests.link.test_notices import context_of
from tests.link.test_session_reads import run
from tests.waiting_clock import JumpingClock

DONE_RUN: JsonObject = {"reason": "done", "detail": "", "second_look": []}
SHELL_LINE = "rm notes.txt"


def made_action(reply_seq: int, tool: str, target: str, args: JsonObject) -> Action:
    """Give a made-up action of the session's reply, at its first call."""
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
WRITE = made_action(2, "write_file", "file:notes.txt", {"command": "not a command"})
SHELL = made_action(4, "shell", "folder:.", {"command": SHELL_LINE})
LATER = made_action(7, "write_file", "file:later.txt", {"path": "later.txt"})


@dataclass
class SavedRecord:
    """A saved log and ledger, and the context that reads them."""

    log: Log
    events: list[Event]
    ledger: InMemoryEffectLedger


def intent(log: Log, effect_id: int, run_id: str) -> Event:
    """Give the run's `tool_intent` that names a ledger row."""
    payload: JsonObject = {"name": "made-up", "effect_id": effect_id}
    return log.in_run("tool_intent", payload, run_id=run_id)


def saved_record(*actions: tuple[Action, str]) -> SavedRecord:
    """Begin each action in the ledger, and save its intent in its run."""
    log = Log()
    ledger = InMemoryEffectLedger(JumpingClock(), 200_000)
    events = [log.started(), log.run("run-1")]
    for action, run_id in actions:
        begun = run(ledger.begin(action, None, None))
        assert not isinstance(begun, Failure), begun
        if run_id == "run-2" and not any(e.run_id == "run-2" for e in events):
            events += [log.in_run(RUN_END, DONE_RUN), log.run("run-2")]
        events.append(intent(log, begun.effect.effect_id, run_id))
    return SavedRecord(log, events, ledger)


def record_context(
    record: SavedRecord, undoer: Undoer | None = None, head_at: int | None = None
) -> LinkContext:
    """Give a context that reads the record, with these run record parts."""
    store = HeldHead(head_at) if head_at else InMemoryEventLog({}, 200_000)
    run(save_made(store, *record.events))
    parts = RunRecordParts(
        effects=record.ledger,
        blobs=InMemoryBlobStore(1_000),
        undoer=undoer,
        summarized_by=frozenset(),
    )
    return dataclasses.replace(context_of(store), own=OwnParts([parts]))


class HeldHead(InMemoryEventLog):
    """A log whose head was read before the events after it were saved."""

    def __init__(self, head: int) -> None:
        super().__init__({}, 200_000)
        self._head = head

    async def head(self) -> int | Failure:
        return self._head


@dataclass
class MadeUpPaths:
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
